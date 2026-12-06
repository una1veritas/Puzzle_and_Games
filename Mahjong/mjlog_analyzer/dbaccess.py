'''
Created on 2026/12/06

@author: sin
'''

import json
import urllib.parse
import duckdb, sqlite3
# DuckDBを使う場合は import duckdb にして duckdb.connect("mjlog.duckdb") に差し替えるだけで同じSQLが動きます

from mjlog_codec import (
    TSUMO_TAGS,
    DAHAI_TAGS,
    YAKU_NAMES,
    LIMIT_NAMES,
    is_valid_rule,
    decode_n_tag_fast,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS matches (
    match_id        VARCHAR PRIMARY KEY,
    lobby           INTEGER,
    player0_name    VARCHAR,
    player1_name    VARCHAR,
    player2_name    VARCHAR,
    player3_name    VARCHAR,
    final_scores    VARCHAR,
    final_umas      VARCHAR
);

CREATE TABLE IF NOT EXISTS kyokus (
    kyoku_id        INTEGER PRIMARY KEY,
    match_id        VARCHAR NOT NULL,
    kyoku_index     INTEGER NOT NULL,
    round_num       INTEGER NOT NULL,
    honba           INTEGER NOT NULL,
    riichi_sticks   INTEGER NOT NULL,
    oya             INTEGER NOT NULL,
    dora_indicators VARCHAR NOT NULL,
    init_scores     VARCHAR NOT NULL,
    result_type     VARCHAR NOT NULL,
    ryuukyoku_type  VARCHAR
);

CREATE TABLE IF NOT EXISTS actions (
    action_id       INTEGER PRIMARY KEY,
    kyoku_id        INTEGER NOT NULL,
    seq             INTEGER NOT NULL,
    turn_count      INTEGER NOT NULL,
    player          INTEGER NOT NULL,
    action_type     VARCHAR NOT NULL,
    tile_id         INTEGER,
    is_tsumogiri    BOOLEAN,
    is_called       BOOLEAN,
    from_player     INTEGER,
    meld_tiles      VARCHAR,
    hand_snapshot   VARCHAR,
    melds_snapshot  VARCHAR
);

CREATE TABLE IF NOT EXISTS agaris (
    agari_id        INTEGER PRIMARY KEY,
    kyoku_id        INTEGER NOT NULL,
    who             INTEGER NOT NULL,
    from_who        INTEGER NOT NULL,
    is_tsumo        BOOLEAN NOT NULL,
    machi_tile      INTEGER NOT NULL,
    fu              INTEGER NOT NULL,
    points          INTEGER NOT NULL,
    limit_name      VARCHAR,
    yaku_json       VARCHAR NOT NULL,
    score_delta     VARCHAR NOT NULL
);
"""

INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_actions_kyoku ON actions(kyoku_id);
CREATE INDEX IF NOT EXISTS idx_actions_type_player ON actions(action_type, player);
CREATE INDEX IF NOT EXISTS idx_kyokus_match ON kyokus(match_id);
"""


class MjlogDatabaseWriter:
    def __init__(self, db_path: str, use_duckdb: bool = False, batch_size: int = 250):
        self.use_duckdb = use_duckdb
        self.batch_size = batch_size

        if use_duckdb:
            self.conn = duckdb.connect(db_path)
        else:
            self.conn = sqlite3.connect(db_path)
            # SQLite 高速化プラグマ（バルク投入時）
            self.conn.execute("PRAGMA journal_mode = WAL;")
            self.conn.execute("PRAGMA synchronous = NORMAL;")
            self.conn.execute("PRAGMA cache_size = -64000;")  # 64MB

        for stmt in SCHEMA_SQL.strip().split(";"):
            if stmt.strip():
                self.conn.execute(stmt)
        self.conn.commit()

        # 既存 match_id をメモリ上の set にキャッシュ（毎回の SELECT を排除）
        self.existing_ids: set[str] = {
            row[0] for row in self.conn.execute("SELECT match_id FROM matches").fetchall()
        }

        # 連番IDの初期化
        self.next_kyoku_id = (self.conn.execute("SELECT COALESCE(MAX(kyoku_id), 0) FROM kyokus").fetchone()[0]) + 1
        self.next_action_id = (self.conn.execute("SELECT COALESCE(MAX(action_id), 0) FROM actions").fetchone()[0]) + 1
        self.next_agari_id = (self.conn.execute("SELECT COALESCE(MAX(agari_id), 0) FROM agaris").fetchone()[0]) + 1

        # バッチ蓄積バッファ
        self._buf_matches = []
        self._buf_kyokus = []
        self._buf_actions = []
        self._buf_agaris = []

    def is_processed(self, match_id: str) -> bool:
        return match_id in self.existing_ids

    def parse_and_buffer_match(self, match_id: str, root, allow_tonpu: bool = False) -> bool:
        """
        1半荘分をパースしてメモリバッファに積む。
        ルール対象外や重複の場合は False を返してスキップ。
        """
        if match_id in self.existing_ids:
            return False

        go_elem = root.find("GO")
        if go_elem is None:
            return False
        go_type = int(go_elem.attrib.get("type", 0))
        if not is_valid_rule(go_type, allow_tonpu=allow_tonpu):
            return False

        match_row = [match_id, go_type, "", "", "", "", None, None]
        kyoku_rows = []
        action_rows = []
        agari_rows = []

        hands = {p: [] for p in range(4)}
        melds = {p: [] for p in range(4)}
        last_tsumo_tile = {p: None for p in range(4)}
        dora_indicators = []

        current_kyoku = None
        kyoku_index = 0
        seq = 0
        tsumo_count = 0
        last_dahai_idx = None

        # ローカル変数バインドでループ内の属性参照を高速化
        json_dumps = json.dumps
        next_kyoku_id = self.next_kyoku_id
        next_action_id = self.next_action_id
        next_agari_id = self.next_agari_id

        for elem in root:
            tag = elem.tag

            if tag == "UN" and "n0" in elem.attrib:
                for p in range(4):
                    match_row[2 + p] = urllib.parse.unquote(elem.attrib.get(f"n{p}", ""))

            elif tag == "INIT":
                seed = [int(x) for x in elem.attrib["seed"].split(",")]
                dora_indicators = [seed[5]]
                init_scores = [int(x) * 100 for x in elem.attrib["ten"].split(",")]

                hands = {p: [] for p in range(4)}
                melds = {p: [] for p in range(4)}
                last_tsumo_tile = {p: None for p in range(4)}
                for p in range(4):
                    hai_str = elem.attrib.get(f"hai{p}", "")
                    if hai_str:
                        hands[p] = sorted(int(x) for x in hai_str.split(","))

                current_kyoku = [
                    next_kyoku_id, match_id, kyoku_index,
                    seed[0], seed[1], seed[2], int(elem.attrib["oya"]),
                    None, json_dumps(init_scores), "UNKNOWN", None,
                ]
                next_kyoku_id += 1
                kyoku_index += 1
                seq = 0
                tsumo_count = 0
                last_dahai_idx = None

            elif len(tag) >= 2 and tag[0] in TSUMO_TAGS and tag[1:].isdigit():
                p = TSUMO_TAGS[tag[0]]
                tile = int(tag[1:])
                tsumo_count += 1
                hands[p].append(tile)
                last_tsumo_tile[p] = tile

                action_rows.append([
                    next_action_id, current_kyoku[0], seq, tsumo_count,
                    p, "TSUMO", tile, None, None, None, None,
                    json_dumps(sorted(hands[p])),
                    json_dumps(melds[p]),
                ])
                next_action_id += 1
                seq += 1

            elif len(tag) >= 2 and tag[0] in DAHAI_TAGS and tag[1:].isdigit():
                p = DAHAI_TAGS[tag[0]]
                tile = int(tag[1:])
                is_tsumogiri = (last_tsumo_tile[p] == tile)

                hand_before = json_dumps(sorted(hands[p]))
                melds_snap = json_dumps(melds[p])

                hands[p].remove(tile)
                hands[p].sort()
                last_tsumo_tile[p] = None

                last_dahai_idx = len(action_rows)
                action_rows.append([
                    next_action_id, current_kyoku[0], seq, tsumo_count,
                    p, "DAHAI", tile, is_tsumogiri, False, None, None,
                    hand_before,
                    melds_snap,
                ])
                next_action_id += 1
                seq += 1

            elif tag == "N":
                p = int(elem.attrib["who"])
                n_type, from_rel, called_tile, hand_tiles, all_tiles = decode_n_tag_fast(elem.attrib["m"])
                from_p = (p + from_rel) % 4 if from_rel != 0 else p

                if n_type in ("CHII", "PON", "MINKAN") and last_dahai_idx is not None:
                    action_rows[last_dahai_idx][8] = True

                hand_before = json_dumps(sorted(hands[p]))
                for t in hand_tiles:
                    hands[p].remove(t)
                hands[p].sort()

                if n_type == "KAKAN":
                    base_num = all_tiles[0] // 4
                    for m in melds[p]:
                        if m["tiles"][0] // 4 == base_num:
                            m["type"] = "KAKAN"
                            m["tiles"] = all_tiles
                            break
                else:
                    melds[p].append({
                        "type": n_type,
                        "from_who": from_p,
                        "called": called_tile,
                        "tiles": all_tiles,
                    })

                action_rows.append([
                    next_action_id, current_kyoku[0], seq, tsumo_count,
                    p, n_type, called_tile, None, None, from_p,
                    json_dumps(all_tiles),
                    hand_before,
                    json_dumps(melds[p]),
                ])
                next_action_id += 1
                seq += 1

            elif tag == "REACH":
                p = int(elem.attrib["who"])
                step = elem.attrib["step"]
                action_rows.append([
                    next_action_id, current_kyoku[0], seq, tsumo_count,
                    p, f"REACH{step}", None, None, None, None, None,
                    json_dumps(sorted(hands[p])),
                    json_dumps(melds[p]),
                ])
                next_action_id += 1
                seq += 1

            elif tag == "DORA":
                hai = int(elem.attrib["hai"])
                dora_indicators.append(hai)
                action_rows.append([
                    next_action_id, current_kyoku[0], seq, tsumo_count,
                    -1, "DORA", hai, None, None, None, None, None, None,
                ])
                next_action_id += 1
                seq += 1

            elif tag == "AGARI":
                who = int(elem.attrib["who"])
                from_who = int(elem.attrib["fromWho"])
                fu, points, limit_code = [int(x) for x in elem.attrib["ten"].split(",")]
                sc_vals = [int(x) * 100 for x in elem.attrib["sc"].split(",")]
                score_delta = [sc_vals[i] for i in range(1, 8, 2)]

                yaku_list = []
                if "yaku" in elem.attrib:
                    raw = [int(x) for x in elem.attrib["yaku"].split(",")]
                    yaku_list = [[YAKU_NAMES[y_id], han] for y_id, han in zip(raw[0::2], raw[1::2])]
                elif "yakuman" in elem.attrib:
                    raw = [int(x) for x in elem.attrib["yakuman"].split(",")]
                    yaku_list = [[YAKU_NAMES[y_id], 26 if y_id in (41, 46, 48, 49) else 13] for y_id in raw]

                agari_rows.append([
                    next_agari_id, current_kyoku[0], who, from_who, who == from_who,
                    int(elem.attrib["machi"]), fu, points, LIMIT_NAMES.get(limit_code, ""),
                    json_dumps(yaku_list, ensure_ascii=False),
                    json_dumps(score_delta),
                ])
                next_agari_id += 1

                if current_kyoku[9] == "UNKNOWN":
                    current_kyoku[7] = json_dumps(dora_indicators)
                    current_kyoku[9] = "AGARI"
                    kyoku_rows.append(current_kyoku)

                if "owari" in elem.attrib:
                    owari = [float(x) for x in elem.attrib["owari"].split(",")]
                    match_row[6] = json_dumps([int(owari[i] * 100) for i in range(0, 8, 2)])
                    match_row[7] = json_dumps([owari[i] for i in range(1, 8, 2)])

            elif tag == "RYUUKYOKU":
                current_kyoku[7] = json_dumps(dora_indicators)
                current_kyoku[9] = "RYUUKYOKU"
                current_kyoku[10] = elem.attrib.get("type", None)
                kyoku_rows.append(current_kyoku)

                if "owari" in elem.attrib:
                    owari = [float(x) for x in elem.attrib["owari"].split(",")]
                    match_row[6] = json_dumps([int(owari[i] * 100) for i in range(0, 8, 2)])
                    match_row[7] = json_dumps([owari[i] for i in range(1, 8, 2)])

        # 途中切断など不完全な牌譜（owariがない）を弾きたい場合はここで判定可能
        self.next_kyoku_id = next_kyoku_id
        self.next_action_id = next_action_id
        self.next_agari_id = next_agari_id

        self._buf_matches.append(match_row)
        self._buf_kyokus.extend(kyoku_rows)
        self._buf_actions.extend(action_rows)
        self._buf_agaris.extend(agari_rows)
        self.existing_ids.add(match_id)

        if len(self._buf_matches) >= self.batch_size:
            self.flush()

        return True

    def flush(self):
        """バッファに溜まったレコードを一括コミット"""
        if not self._buf_matches:
            return

        self.conn.executemany("INSERT INTO matches VALUES (?, ?, ?, ?, ?, ?, ?, ?)", self._buf_matches)
        if self._buf_kyokus:
            self.conn.executemany("INSERT INTO kyokus VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", self._buf_kyokus)
        if self._buf_actions:
            self.conn.executemany("INSERT INTO actions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", self._buf_actions)
        if self._buf_agaris:
            self.conn.executemany("INSERT INTO agaris VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", self._buf_agaris)
        self.conn.commit()

        self._buf_matches.clear()
        self._buf_kyokus.clear()
        self._buf_actions.clear()
        self._buf_agaris.clear()

    def build_indexes_and_close(self):
        """全件投入完了後にインデックスを作成してクローズ（バルク投入後の作成が最速）"""
        self.flush()
        for stmt in INDEX_SQL.strip().split(";"):
            if stmt.strip():
                self.conn.execute(stmt)
        self.conn.commit()
        self.conn.close()
    
    def parse_and_insert_match(self, match_id: str, root):
        """1半荘分の XML root をパースしてDBに一括格納する"""
        # すでに登録済みならスキップ
        exists = self.conn.execute("SELECT 1 FROM matches WHERE match_id = ?", [match_id]).fetchone()
        if exists:
            return

        match_row = [match_id, None, "", "", "", "", None, None]
        kyoku_rows = []
        action_rows = []
        agari_rows = []

        # 局内の状態変数
        hands = {p: [] for p in range(4)}
        melds = {p: [] for p in range(4)}
        last_tsumo_tile = {p: None for p in range(4)}
        dora_indicators = []

        current_kyoku = None
        kyoku_index = 0
        seq = 0
        tsumo_count = 0
        last_dahai_action_idx = None  # 直前の打牌の action_rows 内インデックス（鳴かれフラグ更新用）

        for elem in root:
            tag = elem.tag

            # --- 卓情報 ---
            if tag == "GO":
                match_row[1] = int(elem.attrib.get("type", 0))

            # --- プレイヤー名（URLエンコードされている） ---
            elif tag == "UN" and "n0" in elem.attrib:
                for p in range(4):
                    raw_name = elem.attrib.get(f"n{p}", "")
                    match_row[2 + p] = urllib.parse.unquote(raw_name)

            # --- 局開始 ---
            elif tag == "INIT":
                seed = [int(x) for x in elem.attrib["seed"].split(",")]
                # seed: [局番号, 本場, 供託棒, サイコロ1, サイコロ2, ドラ表示牌]
                round_num, honba, riichi_sticks = seed[0], seed[1], seed[2]
                dora_indicators = [seed[5]]
                oya = int(elem.attrib["oya"])
                init_scores = [int(x) * 100 for x in elem.attrib["ten"].split(",")]

                hands = {p: [] for p in range(4)}
                melds = {p: [] for p in range(4)}
                last_tsumo_tile = {p: None for p in range(4)}
                for p in range(4):
                    hai_str = elem.attrib.get(f"hai{p}", "")
                    if hai_str:
                        hands[p] = sorted([int(x) for x in hai_str.split(",")])

                current_kyoku = {
                    "kyoku_id": self.next_kyoku_id,
                    "kyoku_index": kyoku_index,
                    "round_num": round_num,
                    "honba": honba,
                    "riichi_sticks": riichi_sticks,
                    "oya": oya,
                    "init_scores": json.dumps(init_scores),
                    "result_type": "UNKNOWN",
                    "ryuukyoku_type": None,
                }
                self.next_kyoku_id += 1
                kyoku_index += 1
                seq = 0
                tsumo_count = 0
                last_dahai_action_idx = None

            # --- ツモ (T, U, V, W) ---
            elif len(tag) >= 2 and tag[0] in TSUMO_TAGS and tag[1:].isdigit():
                p = TSUMO_TAGS[tag[0]]
                tile = int(tag[1:])
                tsumo_count += 1
                hands[p].append(tile)
                last_tsumo_tile[p] = tile

                action_rows.append([
                    self.next_action_id, current_kyoku["kyoku_id"], seq, tsumo_count,
                    p, "TSUMO", tile, None, None, None, None,
                    json.dumps(sorted(hands[p])),
                    json.dumps(melds[p]),
                ])
                self.next_action_id += 1
                seq += 1

            # --- 打牌 (D, E, F, G) ---
            elif len(tag) >= 2 and tag[0] in DAHAI_TAGS and tag[1:].isdigit():
                p = DAHAI_TAGS[tag[0]]
                tile = int(tag[1:])
                is_tsumogiri = (last_tsumo_tile[p] == tile)

                # 打牌「直前」の手牌スナップショットを保存（手役・打牌理由分析に使いやすい）
                hand_before_discard = json.dumps(sorted(hands[p]))
                melds_snapshot = json.dumps(melds[p])

                hands[p].remove(tile)
                hands[p].sort()
                last_tsumo_tile[p] = None

                last_dahai_action_idx = len(action_rows)
                action_rows.append([
                    self.next_action_id, current_kyoku["kyoku_id"], seq, tsumo_count,
                    p, "DAHAI", tile, is_tsumogiri, False, None, None,
                    hand_before_discard,
                    melds_snapshot,
                ])
                self.next_action_id += 1
                seq += 1

            # --- 鳴き (N) ---
            elif tag == "N":
                p = int(elem.attrib["who"])
                decoded = decode_n_tag(elem.attrib["m"])
                n_type = decoded["type"]
                from_p = (p + decoded["from_who_rel"]) % 4 if decoded["from_who_rel"] != 0 else p

                # 他家から鳴いた場合、直前の打牌レコードの is_called を True に更新
                if n_type in ("CHII", "PON", "MINKAN") and last_dahai_action_idx is not None:
                    action_rows[last_dahai_action_idx][8] = True

                hand_before_naki = json.dumps(sorted(hands[p]))

                for t in decoded["hand_tiles"]:
                    hands[p].remove(int(t))
                hands[p].sort()

                all_tiles_int = [int(t) for t in decoded["all_tiles"]]
                if n_type == "KAKAN":
                    base_num = all_tiles_int[0] // 4
                    for m in melds[p]:
                        if m["tiles"][0] // 4 == base_num:
                            m["type"] = "KAKAN"
                            m["tiles"] = all_tiles_int
                            break
                else:
                    melds[p].append({
                        "type": n_type,
                        "from_who": from_p,
                        "called": int(decoded["called_tile"]) if decoded["called_tile"] is not None else None,
                        "tiles": all_tiles_int,
                    })

                called_val = int(decoded["called_tile"]) if decoded["called_tile"] is not None else None
                action_rows.append([
                    self.next_action_id, current_kyoku["kyoku_id"], seq, tsumo_count,
                    p, n_type, called_val, None, None, from_p,
                    json.dumps(all_tiles_int),
                    hand_before_naki,
                    json.dumps(melds[p]),
                ])
                self.next_action_id += 1
                seq += 1

            # --- リーチ宣言・成立 ---
            elif tag == "REACH":
                p = int(elem.attrib["who"])
                step = int(elem.attrib["step"])  # 1: 宣言, 2: 成立（1000点供託）
                action_rows.append([
                    self.next_action_id, current_kyoku["kyoku_id"], seq, tsumo_count,
                    p, f"REACH{step}", None, None, None, None, None,
                    json.dumps(sorted(hands[p])),
                    json.dumps(melds[p]),
                ])
                self.next_action_id += 1
                seq += 1

            # --- 新ドラ表示牌 ---
            elif tag == "DORA":
                hai = int(elem.attrib["hai"])
                dora_indicators.append(hai)
                action_rows.append([
                    self.next_action_id, current_kyoku["kyoku_id"], seq, tsumo_count,
                    -1, "DORA", hai, None, None, None, None, None, None,
                ])
                self.next_action_id += 1
                seq += 1

            # --- 和了（ダブロン時は複数回呼ばれる） ---
            elif tag == "AGARI":
                res = decode_agari_tag(elem.attrib)
                agari_rows.append([
                    self.next_agari_id, current_kyoku["kyoku_id"],
                    res["who"], res["from_who"], res["is_tsumo"],
                    int(elem.attrib["machi"]),
                    res["fu"], res["points"], res["limit"],
                    json.dumps(res["yaku"], ensure_ascii=False),
                    json.dumps(res["score_delta"]),
                ])
                self.next_agari_id += 1

                # 最初のAGARIで局レコードを確定（ダブロン2人目は kyoku_rows を重複追加しない）
                if current_kyoku["result_type"] == "UNKNOWN":
                    current_kyoku["result_type"] = "AGARI"
                    kyoku_rows.append([
                        current_kyoku["kyoku_id"], match_id, current_kyoku["kyoku_index"],
                        current_kyoku["round_num"], current_kyoku["honba"],
                        current_kyoku["riichi_sticks"], current_kyoku["oya"],
                        json.dumps(dora_indicators), current_kyoku["init_scores"],
                        "AGARI", None,
                    ])

                if "owari" in elem.attrib:
                    owari = [float(x) for x in elem.attrib["owari"].split(",")]
                    match_row[6] = json.dumps([int(owari[i] * 100) for i in range(0, 8, 2)])
                    match_row[7] = json.dumps([owari[i] for i in range(1, 8, 2)])

            # --- 流局 ---
            elif tag == "RYUUKYOKU":
                ryu_type = elem.attrib.get("type", None)
                current_kyoku["result_type"] = "RYUUKYOKU"
                kyoku_rows.append([
                    current_kyoku["kyoku_id"], match_id, current_kyoku["kyoku_index"],
                    current_kyoku["round_num"], current_kyoku["honba"],
                    current_kyoku["riichi_sticks"], current_kyoku["oya"],
                    json.dumps(dora_indicators), current_kyoku["init_scores"],
                    "RYUUKYOKU", ryu_type,
                ])

                if "owari" in elem.attrib:
                    owari = [float(x) for x in elem.attrib["owari"].split(",")]
                    match_row[6] = json.dumps([int(owari[i] * 100) for i in range(0, 8, 2)])
                    match_row[7] = json.dumps([owari[i] for i in range(1, 8, 2)])

        # 1半荘分をまとめてトランザクション書き込み
        self.conn.execute("INSERT INTO matches VALUES (?, ?, ?, ?, ?, ?, ?, ?)", match_row)
        if kyoku_rows:
            self.conn.executemany("INSERT INTO kyokus VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", kyoku_rows)
        if action_rows:
            self.conn.executemany("INSERT INTO actions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", action_rows)
        if agari_rows:
            self.conn.executemany("INSERT INTO agaris VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", agari_rows)
        self.conn.commit()


class MjlogDatabaseReader:
    def __init__(self, db_path: str, use_duckdb: bool = False):
        self.use_duckdb = use_duckdb
        if use_duckdb:
            self.conn = duckdb.connect(db_path, read_only=True)
        else:
            self.conn = sqlite3.connect(db_path)
            self.conn.row_factory = sqlite3.Row

    def iter_tedashi_samples(self, limit: int | None = None, min_turn: int = 1, max_turn: int = 18):
        """
        手出し打牌 (action_type='DAHAI', is_tsumogiri=0) と、
        その時点での場況・他家リーチ数・局の和了/放銃結果を結合して 1行ずつ yield する。
        """
        limit_clause = f"LIMIT {int(limit)}" if limit is not None else ""

        sql = f"""
        WITH action_state AS (
            SELECT
                a.action_id,
                a.kyoku_id,
                a.seq,
                a.turn_count,
                a.player,
                a.action_type,
                a.tile_id,
                a.is_tsumogiri,
                a.hand_snapshot,
                a.melds_snapshot,
                -- 各プレイヤーがその時点までにリーチ宣言済みか (0/1)
                MAX(CASE WHEN a.action_type = 'REACH1' AND a.player = 0 THEN 1 ELSE 0 END)
                    OVER (PARTITION BY a.kyoku_id ORDER BY a.seq ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS r0,
                MAX(CASE WHEN a.action_type = 'REACH1' AND a.player = 1 THEN 1 ELSE 0 END)
                    OVER (PARTITION BY a.kyoku_id ORDER BY a.seq ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS r1,
                MAX(CASE WHEN a.action_type = 'REACH1' AND a.player = 2 THEN 1 ELSE 0 END)
                    OVER (PARTITION BY a.kyoku_id ORDER BY a.seq ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS r2,
                MAX(CASE WHEN a.action_type = 'REACH1' AND a.player = 3 THEN 1 ELSE 0 END)
                    OVER (PARTITION BY a.kyoku_id ORDER BY a.seq ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS r3
            FROM actions a
        ),
        kyoku_outcomes AS (
            -- ダブロン対応のため局・プレイヤー単位で集約
            SELECT
                kyoku_id,
                who AS player,
                1 AS did_win,
                MAX(points) AS win_points
            FROM agaris
            GROUP BY kyoku_id, who
        ),
        kyoku_dealin AS (
            SELECT DISTINCT
                kyoku_id,
                from_who AS player,
                1 AS did_deal_in
            FROM agaris
            WHERE who != from_who
        )
        SELECT
            s.action_id,
            k.match_id,
            k.round_num,
            k.honba,
            k.riichi_sticks,
            k.oya,
            k.dora_indicators,
            k.init_scores,
            s.turn_count,
            s.player,
            (s.player - k.oya + 4) % 4 AS jikaze,
            s.tile_id AS discarded_tile,
            s.hand_snapshot,
            s.melds_snapshot,
            -- 自分以外のリーチ人数
            (s.r0 + s.r1 + s.r2 + s.r3)
              - CASE s.player WHEN 0 THEN s.r0 WHEN 1 THEN s.r1 WHEN 2 THEN s.r2 ELSE s.r3 END AS other_riichi_cnt,
            -- 自分がすでにリーチ済みか
            CASE s.player WHEN 0 THEN s.r0 WHEN 1 THEN s.r1 WHEN 2 THEN s.r2 ELSE s.r3 END AS self_riichi,
            COALESCE(ko.did_win, 0) AS did_win,
            COALESCE(ko.win_points, 0) AS win_points,
            COALESCE(kd.did_deal_in, 0) AS did_deal_in
        FROM action_state s
        JOIN kyokus k ON s.kyoku_id = k.kyoku_id
        LEFT JOIN kyoku_outcomes ko ON s.kyoku_id = ko.kyoku_id AND s.player = ko.player
        LEFT JOIN kyoku_dealin kd ON s.kyoku_id = kd.kyoku_id AND s.player = kd.player
        WHERE s.action_type = 'DAHAI'
          AND s.is_tsumogiri = 0
          AND s.turn_count BETWEEN ? AND ?
        {limit_clause}
        """

        cursor = self.conn.execute(sql, (min_turn, max_turn))
        col_names = [desc[0] for desc in cursor.description]
        for row in cursor:
            yield dict(zip(col_names, row))

    def close(self):
        self.conn.close()


#このファイルで閉じたテスト用
if __name__ == "__main__":
    zip_path = "/Volumes/Media_SSD/Downloads/Dataset/mjlog_pf4-20_n30.zip"
    
    # DuckDB を使う場合は use_duckdb=True, db_path="tenhou.duckdb" に変更するだけ
    writer = MjlogDatabaseWriter("tenhou.sqlite", use_duckdb=False)

    for count, (filename, xmlroot) in enumerate(mjlog_zip_reader(zip_path), start=1):
        writer.parse_and_insert_match(filename, xmlroot)
        if count % 100 == 0:
            print(f"{count} 半荘 格納完了...")

    print("全件格納完了")