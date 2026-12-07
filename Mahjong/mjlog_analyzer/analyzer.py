'''
Created on 2026/12/06

@author: sin
'''
import gzip, zlib, zipfile
import io, re, sys
import xml.etree.ElementTree as ET

from mjlog_codec import (
    TSUMO_TAGS,
    DAHAI_TAGS,
    Tile,
    sort_tiles,
    decode_n_tag,
    decode_agari_tag,
)
from discard_reason import calc_yaku_lacks, calc_flush_and_yakuman_lacks
import dbaccess

#初期のリーダー
def mjlog_zip_reader(zip_path: str, pattern=None):
    pattern = pattern if pattern is not None else ".*"
    with zipfile.ZipFile(zip_path, "r") as z:
        # ディレクトリを除外し、実際のファイル（.mjlog）のみ抽出
        file_list = [
            f
            for f in z.namelist()
            if not f.endswith("/")
            and (f.endswith(".mjlog") or f.endswith(".xml"))
            and re.search(pattern, f)
        ]
        print(f"有効な牌譜ファイル数: {len(file_list)} 件")

        if not file_list:
            raise FileNotFoundError(
                f"条件に一致する牌譜ファイルが見つかりません: {zip_path}"
            )

        # 最初のファイルを取り出してパース
        #sample_filename = file_list[0]
        for filename in file_list:
            print(f"処理対象: {filename}")
    
            compressed_bytes = z.read(filename)
    
            try:
                xml_str = zlib.decompress(compressed_bytes, -zlib.MAX_WBITS).decode(
                    "utf-8", errors="ignore"
                )
            except Exception:
                xml_str = gzip.decompress(compressed_bytes).decode(
                    "utf-8", errors="ignore"
                )
    
            root = ET.fromstring(xml_str)
            print("パース成功！")
            yield filename, root

def ingest_zip_to_db(zip_path: str, db_path: str, use_duckdb: bool = True):
    writer = dbaccess.MjlogDatabaseWriter(db_path, use_duckdb=use_duckdb, batch_size=250)

    inserted = 0
    skipped = 0

    with zipfile.ZipFile(zip_path, "r") as z:
        file_list = [
            f for f in z.namelist()
            if not f.endswith("/") and (f.endswith(".mjlog") or f.endswith(".xml"))
        ]
        total = len(file_list)
        print(f"ZIP内ファイル総数: {total} 件")

        for idx, filename in enumerate(file_list, start=1):
            # 1. 解凍前にメモリキャッシュで重複チェック
            if writer.is_processed(filename):
                skipped += 1
                continue

            compressed_bytes = z.read(filename)
            try:
                xml_str = zlib.decompress(compressed_bytes, -zlib.MAX_WBITS).decode("utf-8", errors="ignore")
            except Exception:
                xml_str = gzip.decompress(compressed_bytes).decode("utf-8", errors="ignore")

            root = ET.fromstring(xml_str)

            # 2. ルールフィルタ＆バッファリング（250半荘ごとに自動 flush）
            if writer.parse_and_buffer_match(filename, root, allow_tonpu=False):
                inserted += 1
            else:
                skipped += 1

            if idx % 1000 == 0:
                print(f"進捗: {idx}/{total} (新規格納: {inserted}, スキップ: {skipped})")

    # 3. 残バッファのフラッシュ＆インデックス一括生成
    print("残バッファの書き込みとインデックス構築中...")
    writer.build_indexes_and_close()
    print(f"完了！ 新規格納: {inserted} 半荘, スキップ: {skipped} 半荘")


def hand_state_str(hand, meld, river):
    hand_str = " ".join([str(t) for t in hand])

    meld_list = []
    for m in meld:
        m_tiles = " ".join([str(t) for t in m["all_tiles"]])
        if m['type'] == 'ANKAN' :
            m_tiles = "# " + " ".join([str(t) for t in m["all_tiles"][1:3] ]) + " #"
            meld_list.append(f"[{m_tiles}]")
        else:
            m_tiles = " ".join([str(t) for t in m["all_tiles"]])
            meld_list.append(f"[{m_tiles}]")
    meld_str = " ".join(meld_list) if meld_list else "" #"なし"

    river_str = " ".join([f"({t})" if called else str(t) for t, called in river])

    res_str = f"手牌 [{len(hand):2d}枚]: {hand_str}"
    if len(meld_str) > 0 :
        res_str += f"  {meld_str}"
    res_str += f"\n  捨て牌 : {river_str}"
    return res_str

def print_table_state(hands, melds, rivers, action_msg=""):
    """現在の全員の手牌、副露、捨て牌を出力"""
    print(f"--- {action_msg} ---")
    for p in range(4):
        print(f"P{p} {hand_state_str(hands[p], melds[p], rivers[p])}")
    print()

def trace_games(root, verbose=True, test=False):
    '''table/taku'''
    hands = {p: [] for p in range(4)}
    melds = {p: [] for p in range(4)}
    rivers = {p: [] for p in range(4)}

    wall_count = 70  # 残りツモ枚数 #ねんのため
    tsumo_count = 0  # 累計ツモ回数 #ねんのため

    for elem in root:
        tag = elem.tag

        # === 局の開始 ===
        if tag == "INIT":
            seed = elem.attrib["seed"].split(",")
            kyoku_hon = ( int(seed[0]), int(seed[1]) ) #局、本場
            if verbose : print(
                f"==================== 開始: {('東', '南', '西', '北')[kyoku_hon[0]//4]}{(kyoku_hon[0]%4)+1}局 {kyoku_hon[1]}本場 ===================="
            )
            
            #init/restart
            hands = {p: [] for p in range(4)}
            melds = {p: [] for p in range(4)}
            rivers = {p: [] for p in range(4)}

            for p in range(4):
                hai_str = elem.attrib.get(f"hai{p}", "")
                if hai_str:
                    hands[p] = sort_tiles([Tile(id_str) for id_str in hai_str.split(",")])
                
            # INIT タグで初期化
            # 四人麻雀（136枚）: 配牌52枚（13枚×4人）と王牌14枚を除くと、ツモ山は70枚
            wall_count = 70  # 残りツモ枚数
            tsumo_count = 0  # 累計ツモ回数
            
            if verbose : print_table_state(hands, melds, rivers, action_msg="配牌完了")
            #continue
        
        # === ツモ ===
        elif len(tag) >= 2 and tag[0] in TSUMO_TAGS and tag[1:].isdigit():
            player_in_turn = TSUMO_TAGS[tag[0]]
            tile = Tile(tag[1:])
            # TSUMO タグを検出するたび
            wall_count -= 1
            tsumo_count += 1

            hands[player_in_turn].append(tile)
            
            msg = f"P{player_in_turn} ツモ: [{tile}] 残り {wall_count}枚, 累計ツモ {tsumo_count}回"
            if verbose : print_table_state(hands, melds, rivers, action_msg=msg)

            if test :
                # ★ 打牌前の手牌 (14枚 or 副露後の枚数) を counts[0..33] に変換
                counts = [0] * 34
                for t in hands[player_in_turn]:
                    counts[int(t) // 4] += 1
    
                # ここで手役の不足枚数をテスト出力
                iipei, ryanpei, sanshoku = calc_yaku_lacks(counts)
                flush_lacks = calc_flush_and_yakuman_lacks(counts)
                if min(iipei, sanshoku, flush_lacks["honitsu_lack"]) <= 2:
                    if verbose : print(
                        f"\n[手役気配 P{player_in_turn}] ツモ:{tile} | "
                        f"一盃口不足:{iipei}, 二盃口不足:{ryanpei}, 三色不足:{sanshoku}, 混一色不足:{flush_lacks['honitsu_lack']}"
                    )

        # === 打牌 ===
        elif len(tag) >= 2 and tag[0] in DAHAI_TAGS and tag[1:].isdigit():
            player_in_turn = DAHAI_TAGS[tag[0]]
            tile = Tile(tag[1:])

            # （既存の打牌処理）
            if tile in hands[player_in_turn]:
                hands[player_in_turn].remove(tile)
            rivers[player_in_turn].append([tile, False])
            hands[player_in_turn] = sort_tiles(hands[player_in_turn])
            
            last_discarded_tile = tile

        # === 副露（鳴き） ===
        elif tag == "N":
            player_in_turn = int(elem.attrib["who"])
            m_val = elem.attrib["m"]
            decoded = decode_n_tag(m_val)
            from_player = (
                (player_in_turn + decoded["from_who_rel"]) % 4
                if decoded["from_who_rel"] != 0
                else player_in_turn
            )
            
            #print(f'player = {player_in_turn}, 手牌 = {hands[player_in_turn]}')
            # print(f"type={decoded['type']} player=P{player_in_turn} called={parse_tile(decoded['called_tile'])} from=P{from_player}", end='')
            # print(f" to make {[parse_tile(t) for t in decoded['all_tiles']]} by adding {parse_tile(decoded['called_tile'])} with {[parse_tile(t) for t in decoded['hand_tiles']]}" )
            
            # 1. 手牌から消費する牌（hand_tiles）が本当に手牌に含まれているか確認
            for tile in decoded["hand_tiles"]:
                assert tile in hands[player_in_turn], (
                    f"手牌にない牌を鳴こうとしています: tile={tile}, hand={hands[player_in_turn]}, attrib m={m_val}"
                )
            
            # 2. 他家から鳴く場合、直前の捨て牌と called_tile が完全一致しているか確認
            if decoded["type"] in ("CHII", "PON", "MINKAN"):
                assert last_discarded_tile == decoded["called_tile"], (
                    f"河の直前の打牌と鳴いた牌が不一致: discarded={last_discarded_tile}, called={decoded['called_tile']}"
                )
                rivers[from_player][-1][1] = True   # 鳴かれた牌にフラグを立てる
            
            for tile in decoded['hand_tiles']:
                hands[player_in_turn].remove(tile)
            
            # print(f'decoded = {decoded}')
            # print(f'tile={tile}, {type(tile).__name__}')
            # print(f'hands in turn ={[str(t) for t in hands[player_in_turn]]}')
            # print(f'hands {hands}')
            # print(f'melds {melds}')
            
            if decoded["type"] == "KAKAN":
                base_tile_num = decoded["all_tiles"][0] // 4
                for m in melds[player_in_turn]:
                    if m["all_tiles"][0] // 4 == base_tile_num:
                        m["type"] = "KAKAN"
                        m["all_tiles"] = decoded["all_tiles"]
                        break
            else:
                melds[player_in_turn].append(decoded)

            hands[player_in_turn] = sort_tiles(hands[player_in_turn])

            target_info = (
                f" (P{from_player}から)" if decoded["type"] != "ANKAN" else ""
            )

            msg = f"★ P{player_in_turn} 鳴き [{decoded['type']}]{target_info}"
            if verbose : print_table_state(hands, melds, rivers, action_msg=msg)

        # # === 局の終了 ===
        # elif tag in ("AGARI", "RYUUKYOKU"):
        #     player_in_turn = int(elem.attrib["who"])
        #     if verbose : print_table_state(hands, melds, rivers, action_msg=f"\n=== 局終了 ({tag}) ===\n\n")
        #     #break
        elif elem.tag == "AGARI":
            who = int(elem.attrib["who"])
            from_who = int(elem.attrib["fromWho"])
            agari_type = "ツモ" if who == from_who else f"ロン (P{from_who}から)"
            machi = Tile(elem.attrib["machi"])
            ten = elem.attrib["ten"].split(",")[1]  # 点数
            if verbose : 
                print(f"=== ★ 和了: P{who} {agari_type} 待ち:[{machi}] {ten}点 ===")
                print_table_state(hands, melds, rivers, action_msg=f"和了: P{who}")

            res = decode_agari_tag(elem.attrib)
            print(res)
            # res["yaku"]  => [('立直', 1), ('門前清自摸和', 1), ('平和', 1), ('ドラ', 1), ('裏ドラ', 1)]
            # res["limit"] => '満貫'
            # res["points"] => 8000
            # res["score_delta"] => [-2000, 8000, -2000, -4000]  (供託・本場込みの実収支)

        elif elem.tag == "RYUUKYOKU":
            ryu_type = elem.attrib.get("type", "荒牌平局")
            if verbose : 
                if ryu_type == 'nm' :
                    ryu_type = '流し満貫'
                print(f"=== ★ 流局 ({ryu_type}) ===")
                print_table_state(hands, melds, rivers, action_msg=f"流局: {ryu_type}")


# analyzer.py に追記
import json
from discard_reason import (
    ids_to_counts,
    calc_shanten,
    calc_yaku_lacks,
    calc_flush_and_yakuman_lacks,
    count_melds_by_type,
    count_concealed_koutsu,
    dora_tile_id,
)
from mjlog_codec import Tile


def extract_features_from_row(row: dict) -> dict:
    """
    DBの1行（手出し打牌＋場況）から、機械学習・統計分析用の特徴量辞書を生成する。
    """
    hand_before = json.loads(row["hand_snapshot"])       # 打牌直前の手牌IDリスト（14枚など）
    melds = json.loads(row["melds_snapshot"])           # 副露リスト
    dora_inds = json.loads(row["dora_indicators"])      # ドラ表示牌IDリスト
    init_scores = json.loads(row["init_scores"])        # 4人の局開始時持ち点
    discarded_id = row["discarded_tile"]

    # 1. 打牌「後」の手牌（13枚・10枚・7枚...）を作成
    hand_after = list(hand_before)
    hand_after.remove(discarded_id)

    counts_before = ids_to_counts(hand_before)
    counts_after = ids_to_counts(hand_after)

    # 2. 副露サマリと門前判定
    meld_info = count_melds_by_type(melds)
    num_melds = meld_info["total_melds"]

    # 3. シャンテン数の変化（打牌前 -> 打牌後）
    shanten_before = calc_shanten(hand_before, num_melds=num_melds)
    shanten_after = calc_shanten(hand_after, num_melds=num_melds)

    # 4. 手役への距離（打牌後の手牌ベース）
    iipei_lack, ryanpei_lack, sanshoku_lack = calc_yaku_lacks(counts_after)
    flush_lacks = calc_flush_and_yakuman_lacks(counts_after)

    # 5. ドラ・赤ドラ保有数と、切った牌がドラ/赤ドラか
    dora_kinds = {dora_tile_id(ind) // 4 for ind in dora_inds}
    dora_in_hand = sum(counts_after[k] for k in dora_kinds)
    aka_in_hand = sum(1 for t in hand_after if t in (16, 52, 88))
    discarded_is_dora = int((discarded_id // 4) in dora_kinds or discarded_id in (16, 52, 88))

    # 6. 切った牌の種類属性（数牌 1..9 / 字牌）
    d_kind = discarded_id // 4
    is_honor = int(d_kind >= 27)
    is_terminal = int(d_kind < 27 and (d_kind % 9) in (0, 8))

    # 7. 局開始時点の自分の順位 (1..4) とトップとの点差
    p = row["player"]
    my_score = init_scores[p]
    rank = 1 + sum(1 for q in range(4) if init_scores[q] > my_score or (init_scores[q] == my_score and q < p))
    diff_from_top = max(init_scores) - my_score

    return {
        # --- 識別・目的変数候補 ---
        "action_id": row["action_id"],
        "discarded_tile_id": discarded_id,
        "discarded_kind": d_kind,
        "discarded_label": str(Tile(discarded_id)),
        "did_win": row["did_win"],
        "did_deal_in": row["did_deal_in"],

        # --- 場況特徴量 ---
        "round_num": row["round_num"],
        "honba": row["honba"],
        "turn_count": row["turn_count"],
        "jikaze": row["jikaze"],
        "init_rank": rank,
        "diff_from_top": diff_from_top,
        "other_riichi_cnt": row["other_riichi_cnt"],

        # --- 手牌・形の特徴量 ---
        "is_menzen": meld_info["is_menzen"],
        "open_koutsu": meld_info["open_koutsu"],
        "open_shuntsu": meld_info["open_shuntsu"],
        "concealed_koutsu": count_concealed_koutsu(counts_after),
        "shanten_before": shanten_before,
        "shanten_after": shanten_after,
        "shanten_delta": shanten_after - shanten_before,  # 0:維持, +1:後退（オリ・手役狙い）

        # --- 手役不足枚数 ---
        "iipei_lack": iipei_lack,
        "ryanpei_lack": ryanpei_lack,
        "sanshoku_lack": sanshoku_lack,
        "honitsu_lack": flush_lacks["honitsu_lack"],
        "chinitsu_lack": flush_lacks["chinitsu_lack"],

        # --- ドラ・打牌属性 ---
        "dora_in_hand": dora_in_hand,
        "aka_in_hand": aka_in_hand,
        "discarded_is_dora": discarded_is_dora,
        "discarded_is_honor": is_honor,
        "discarded_is_terminal": is_terminal,
    }


def run_feature_extraction_sample(db_path: str, sample_limit: int = 20):
    reader = dbaccess.MjlogDatabaseReader(db_path, use_duckdb=False)
    try:
        for i, row in enumerate(reader.iter_tedashi_samples(limit=sample_limit), start=1):
            feats = extract_features_from_row(row)
            hand_tiles = [Tile(t) for t in json.loads(row["hand_snapshot"])]
            melds_tiles = [' '.join([str(Tile(t)) for t in m['tiles']]) for m in json.loads(row["melds_snapshot"])]
            print(
                f"[{i:2d}] 局:{feats['round_num']} 巡目:{feats['turn_count']:2d} P{row['player']}({feats['init_rank']}位) "
                f"| 他家立直:{feats['other_riichi_cnt']} "
                f"| 手牌: {' '.join([str(t) for t in hand_tiles])} -> 打:{feats['discarded_label']} ", end="")
            if len(melds_tiles) > 0 :
                print(f"| 副露: {', '.join(melds_tiles)} ", end="")
            print(f"| シャンテン:{feats['shanten_before']}->{feats['shanten_after']} "
                f"| 混一不足:{feats['honitsu_lack']} 三色不足:{feats['sanshoku_lack']} "
                f"| 結果:和了={feats['did_win']}/放銃={feats['did_deal_in']}"
            )
    finally:
        reader.close()


if __name__ == "__main__":
    if sys.platform == "win32":
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

    zip_path = "/Volumes/Media_SSD/Downloads/Dataset/mjlog_pf4-20_n30.zip"

    if len(sys.argv) > 1:
        zip_path = sys.argv[1]
    
    match_count = 0
    for filename, xmlroot in mjlog_zip_reader(zip_path):
        # 東1局0本場のシミュレーションを実行
        #run_kyoku_simulation(xmlroot, target_kyoku=0, target_honba=0)
        trace_games(xmlroot, verbose=True, test=True )
        match_count += 1
        if match_count >= 3 :
            break
    print(match_count)
