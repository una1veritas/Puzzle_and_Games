#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
export_features_csv.py
天鳳の牌譜(mjlog)から、決定木用の「打牌1回 = 1行」の特徴量CSVを書き出すだけのスクリプト。

【準備】
  discard_reason.py と同じフォルダに置く（盤面の再生・シャンテン・受け入れ・危険度の計算を import して使う）。

【使い方】
  python export_features_csv.py 牌譜.zip                     # ランダムに300打牌を features.csv に出力
  python export_features_csv.py '牌譜.mjlog'                  # 単独のmjlogファイルも読める
  python export_features_csv.py 牌譜フォルダ/ a.zip 'b.mjlog' # フォルダ・zip・ファイルを複数指定してもよい
  ※ ファイル名に & などの記号が含まれるとき（例: ...&tw=0.mjlog）は、必ず '...' で囲む。
    囲まないと、シェルが & で命令を区切ってしまい、正しく読めない。
  python export_features_csv.py 牌譜.zip -o out.csv --sample 500 --seed 1
  python export_features_csv.py 牌譜.zip --sample 0           # 全打牌（遅いので注意）
  python export_features_csv.py 牌譜.zip --max-games 5        # 先頭5ゲームだけ使う
  python export_features_csv.py 牌譜.zip --random-games 1000  # ランダムな1000ゲームに絞る（速い。試すときに便利）
  python export_features_csv.py 牌譜.zip --pattern "2024"     # ファイル名が正規表現に合うものだけ

【出力の列】
  ◆ 場所（ビューアで該当の打牌を探すための列）
    game_file  牌譜ファイル名 / game_type  半荘戦・東風戦 / kyoku  局（例: 東1局） / honba  本場
    junme  そのプレイヤー自身の第N打目 / player  打牌者(0-3) / tile  切った牌（例: 5p、赤5は0p）

  ◆ 特徴量（すべて打牌の直前までに分かる情報だけ。結果は使っていない）
    shanten_after  打牌後(13枚)のシャンテン数（0=テンパイ）
    shanten_diff   ツモ前→打牌後の変化。-1=前進 / 0=維持 / +1=後退（副露直後の打牌は空欄）
    shanten_loss   打牌後シャンテン - 最善の打牌のシャンテン（0=最善、1以上=牌効率を崩している）
    riichi_cnt     リーチ者の人数（自分を含めない）
    meld2_cnt      2回以上鳴いている人数（自分を含めない。暗槓は鳴きに数えない）
    tiles_left     山の残りツモ枚数
    kyoku_left     オーラスまであと何局か（半荘: 東1=8 … 南4=1 / 東風: 東1=4 … 東4=1 / 延長戦=0）
    rank           順位（1位=1）
    gap_up         1つ上の順位との点差（1位は0）
    gap_down       1つ下の順位との点差（4位は0）
    is_dealer      親か（1/0）
    safety         切った牌の危険度。リーチ者・2副露以上の他家すべてに対して評価し、一番危険な値。
                   0=現物/完全安全 1=筋・字牌(残り1枚) 2=字牌(残り2枚以上) 3=無筋の端牌・2/8 4=無筋の中張牌
                   （警戒する相手がいなければ0。discard_reason.py の _danger と同じ基準）
    ukeire_gap     受け入れ最大の打牌との差（枚数）。最善シャンテンの打牌どうしで比べる。
                   最善シャンテンでない打牌は0（shanten_loss で区別する）
    is_dora        切った牌がドラか（赤5を含む。1/0）
    hand_dora      打牌後の手牌＋副露に含まれるドラ枚数（赤5を含む）
    tile_kind      切った牌の種類（字牌 / 端牌=1・9 / 中張=2〜8）

  ◆ ラベル（あとで手で記入する列。空欄で出力）
    reason  打牌の理由 / confidence  確信度

【対象から外す打牌】
  ・リーチ後の自動ツモ切り（打牌の意思がないため）
  ・副露直後の打牌（ツモ前のシャンテンが定義できないため）。--keep-naki で残せる（shanten_diff は空欄）
  ・三麻の牌譜（discard_reason.py が四麻前提のため）

CSVは Excel/Numbers で文字化けしないよう UTF-8（BOM付き）で書き出す。
"""
import argparse
import bisect
import csv
import gzip
import itertools
import os
import random
import re
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
import zlib

try:
    import discard_reason as dr
except ImportError:
    sys.exit("discard_reason.py が見つかりません。このスクリプトと同じフォルダに置いてください。")

ACA_IDS = (16, 52, 88)  # 赤5(萬・筒・索)の牌ID

META_COLUMNS = ["game_file", "game_type", "kyoku", "honba", "junme", "player", "tile"]
FEATURE_COLUMNS = [
    "shanten_after", "shanten_diff", "shanten_loss",
    "riichi_cnt", "meld2_cnt",
    "tiles_left", "kyoku_left",
    "rank", "gap_up", "gap_down", "is_dealer",
    "safety", "ukeire_gap",
    "is_dora", "hand_dora", "tile_kind",
    "iso_honor_cnt",
]
LABEL_COLUMNS = ["reason", "confidence"]
ALL_COLUMNS = META_COLUMNS + FEATURE_COLUMNS + LABEL_COLUMNS


# =====================================================================
# 牌譜の読み込み
# =====================================================================
def decode_mjlog(raw):
    """zip内の1ファイル(バイト列)をXMLにして返す。raw deflate → gzip → 無圧縮 の順に試す。"""
    decoders = (
        lambda b: zlib.decompress(b, -zlib.MAX_WBITS),
        gzip.decompress,
        lambda b: b,
    )
    last_err = None
    for decode in decoders:
        try:
            text = decode(raw).decode("utf-8", errors="ignore")
            return ET.fromstring(text)
        except Exception as e:  # 次の方式を試す
            last_err = e
    raise ValueError(f"牌譜を読み込めません: {last_err}")


def collect_sources(inputs, pattern=None):
    """牌譜の入力から [(牌譜名, 読み込み関数)] を作る。

    inputs : zip / 単独の牌譜ファイル / フォルダ（フォルダの中は再帰的に探す）。複数指定できる。
    牌譜名はファイル名だけ（フォルダ名は含まない）。CSVの game_file 列にも、この名前が入る。
    同じ名前の牌譜が複数あるときは、2つ目以降は使わない。
    """
    if isinstance(inputs, str):
        inputs = [inputs]
    regex = re.compile(pattern or ".*")

    zip_cache = {}   # zip は1回だけ開いて使い回す（毎回開き直すと、数万ゲームのzipでは非常に遅い）

    def zip_reader(zpath, inner):
        def read():
            z = zip_cache.get(zpath)
            if z is None:
                z = zip_cache[zpath] = zipfile.ZipFile(zpath, "r")
            return z.read(inner)
        return read

    def file_reader(path):
        def read():
            with open(path, "rb") as f:
                return f.read()
        return read

    found = []
    for inp in inputs:
        if os.path.isdir(inp):
            for dirpath, _dirs, files in sorted(os.walk(inp)):
                for fn in sorted(files):
                    if fn.endswith((".mjlog", ".xml")) and regex.search(fn):
                        found.append((fn, file_reader(os.path.join(dirpath, fn))))
        elif zipfile.is_zipfile(inp):
            with zipfile.ZipFile(inp, "r") as z:
                for n in z.namelist():
                    if not n.endswith("/") and n.endswith((".mjlog", ".xml")) and regex.search(n):
                        found.append((n.split("/")[-1], zip_reader(inp, n)))
        elif os.path.isfile(inp):
            # 単独のファイルは、拡張子がなくても牌譜として読む
            found.append((os.path.basename(inp), file_reader(inp)))
        else:
            raise FileNotFoundError(f"見つかりません: {inp}")

    result, seen = [], set()
    for label, reader in found:
        if label in seen:
            print(f"⚠️ 同じ名前の牌譜があるため、2つ目以降は使いません: {label}", file=sys.stderr)
            continue
        seen.add(label)
        result.append((label, reader))
    if not result:
        raise FileNotFoundError(f"条件に一致する牌譜ファイルがありません: {', '.join(inputs)}")
    return result


def iter_games(inputs, pattern=None, max_games=None):
    """牌譜を順に (牌譜名, XMLのroot) で返す。inputs は collect_sources と同じ。"""
    sources = collect_sources(inputs, pattern)
    if max_games:
        sources = sources[:max_games]
    for name, reader in sources:
        try:
            yield name, decode_mjlog(reader())
        except ValueError as e:
            print(f"⚠️ {name}: {e}（スキップ）", file=sys.stderr)


# =====================================================================
# 牌譜の再生（打牌の直前の盤面を順に返す）
# =====================================================================
def replay_discards(root):
    """牌譜を最初から再生し、各打牌の「直前」の盤面を (info, state) で順に返す。

    state は GameState（discard_reason.py）で、次の打牌に進むと書き換わる。
    特徴量はその場で計算すること（取っておいてあとで使わない）。
    """
    state = dr.GameState()
    in_kyoku = False
    for elem in list(root):
        tag = elem.tag
        if tag == "INIT":
            state.start_kyoku(elem)
            in_kyoku = True
            continue
        if tag in ("AGARI", "RYUUKYOKU"):
            in_kyoku = False
            continue
        if not in_kyoku:
            continue

        dahai = dr.parse_dahai_tag(tag)
        if dahai:
            player, tile = dahai
            info = {
                "player": player,
                "tile": tile,
                "kyoku_num": state.kyoku_num,   # 0=東1局 .. 7=南4局
                "honba": state.honba,
                "junme": state.discard_count[player] + 1,  # そのプレイヤー自身の第N打目
            }
            yield info, state
        state.apply_event(elem)


def skip_reason(info, state, keep_naki):
    """この打牌を特徴量の対象から外す理由。対象なら None。"""
    p = info["player"]
    if info["tile"] not in state.hands[p]:
        return "data"   # 牌譜と盤面が食い違っている（念のため）
    if state.reach[p] and p not in state.declaring:
        return "auto"   # リーチ後の自動ツモ切り
    if state.draws[p] is None and not keep_naki:
        return "naki"   # 副露直後の打牌
    return None


# =====================================================================
# 特徴量の計算
# =====================================================================
def kyoku_label(kyoku_num):
    winds = ["東", "南", "西", "北"]
    return f"{winds[(kyoku_num // 4) % 4]}{kyoku_num % 4 + 1}局"


def open_meld_count(melds):
    """鳴いた回数。暗槓は手牌が閉じたままなので数えない。"""
    return sum(1 for m in melds if m["type"] != "ANKAN")


def tile_kind_name(k):
    if k >= 27:
        return "字牌"
    if k % 9 in (0, 8):
        return "端牌"
    return "中張"


def compute_features(info, state, game):
    """打牌1回分の特徴量を辞書で返す。state は打牌を反映する前の盤面。"""
    p = info["player"]
    tile = int(info["tile"])
    k = tile // 4
    hand = [int(t) for t in state.hands[p]]   # ツモ牌を含む打牌前の手牌
    n_meld = len(state.melds[p])
    drawn = state.draws[p]
    counts14 = dr.ids_to_counts(hand)

    # 打牌後の手牌（孤立字牌の数え上げ用）。孤立字牌 = 同じ字牌が手牌に1枚だけ
    counts_after = list(counts14)
    counts_after[k] -= 1

    # 河・副露・ドラ表示牌から見える枚数（自分の手牌は含まない）
    vis_other = dr._visible_other(
        {"rivers": state.rivers, "melds": state.melds, "dora_ind": state.dora}
    )

    # --- シャンテン: どの牌を切ったら何シャンテンか
    after_by_kind = {}
    for kk in range(34):
        if counts14[kk]:
            c = list(counts14)
            c[kk] -= 1
            after_by_kind[kk] = dr._shanten(c, n_meld)
    best = min(after_by_kind.values())
    after = after_by_kind[k]

    # ツモ前(13枚)のシャンテンとの差
    if drawn is not None:
        cp = list(counts14)
        cp[int(drawn) // 4] -= 1
        shanten_diff = after - dr._shanten(cp, n_meld)
    else:
        shanten_diff = ""   # 副露直後: ツモ前の手牌が定義できない

    # --- 受け入れ（最善シャンテンになる打牌どうしで比べる）
    ukeire = {}
    for kk, s in after_by_kind.items():
        if s != best:
            continue
        c = list(counts14)
        c[kk] -= 1
        remain = [4 - vis_other[x] - c[x] - (1 if x == kk else 0) for x in range(34)]
        ukeire[kk] = dr._ukeire(c, n_meld, remain)[0]
    top_uke = max(ukeire.values(), default=0)
    ukeire_gap = (top_uke - ukeire[k]) if after == best else 0

    # --- 他家の状況
    riichi_players = [q for q in range(4) if q != p and state.reach[q]]
    meld_players = [q for q in range(4) if q != p and open_meld_count(state.melds[q]) >= 2]
    threats = sorted(set(riichi_players) | set(meld_players))

    # 警戒する相手ごとに危険度を出し、一番危険な値を採用する
    if threats:
        safety = max(
            dr._danger(k, R, state.discards, state.passed, vis_other, counts14)[0]
            for R in threats
        )
    else:
        safety = 0

    # --- 局面
    is_hanchan = game["is_hanchan"] if game else True   # <GO>が無ければ半荘とみなす
    last = 7 if is_hanchan else 3                       # オーラスの局番号
    kyoku_left = max(0, last - state.kyoku_num + 1)

    scores = state.scores
    ranks = dr.calc_ranks(scores)
    rank = ranks[p]
    order = sorted(range(4), key=lambda q: ranks[q])
    gap_up = scores[order[rank - 2]] - scores[p] if rank > 1 else 0
    gap_down = scores[p] - scores[order[rank]] if rank < 4 else 0

    # --- ドラ（赤5もドラ扱い。赤なしルールなら赤は数えない）
    aka_on = game["aka"] if game else True
    dora_kinds = [dr.dora_tile_id(i) // 4 for i in state.dora]  # 表示牌ごとに1つ（重なれば2枚分）

    def dora_value(tid):
        v = sum(1 for dk in dora_kinds if dk == tid // 4)
        if aka_on and tid in ACA_IDS:
            v += 1
        return v

    own_melded = [int(t) for m in state.melds[p] for t in m["all_tiles"]]
    hand_after = [t for t in hand if t != tile]
    hand_dora = sum(dora_value(t) for t in hand_after) + sum(dora_value(t) for t in own_melded)

    return {
        "game_type": dr.game_label(game),
        "kyoku": kyoku_label(info["kyoku_num"]),
        "honba": info["honba"],
        "junme": info["junme"],
        "player": p,
        "tile": dr.parse_tile(tile),
        "shanten_after": after,
        "shanten_diff": shanten_diff,
        "shanten_loss": after - best,
        "riichi_cnt": len(riichi_players),
        "meld2_cnt": len(meld_players),
        "tiles_left": dr.WALL_LIVE_AT_START - state.wall_draws,
        "kyoku_left": kyoku_left,
        "rank": rank,
        "gap_up": gap_up,
        "gap_down": gap_down,
        "is_dealer": int(p == state.kyoku_num % 4),
        "safety": safety,
        "ukeire_gap": ukeire_gap,
        "is_dora": int(dora_value(tile) > 0),
        "hand_dora": hand_dora,
        "tile_kind": tile_kind_name(k),
        "iso_honor_cnt": sum(1 for kk in range(27, 34) if counts_after[kk] == 1),
        "reason": "",
        "confidence": "",
    }


# =====================================================================
# メイン
# =====================================================================
def main():
    ap = argparse.ArgumentParser(description="天鳳の牌譜から決定木用の特徴量CSVを書き出す")
    ap.add_argument("inputs", nargs="+",
                    help="牌譜: zip / 単独のmjlogファイル / フォルダ（複数指定できる。記号を含む名前は '...' で囲む）")
    ap.add_argument("-o", "--output", default="features.csv", help="出力CSV（既定: features.csv）")
    ap.add_argument("--sample", type=int, default=300,
                    help="ランダムに選ぶ打牌の数（既定: 300。0なら全部）")
    ap.add_argument("--seed", type=int, default=0, help="ランダムの種（同じ値なら同じ打牌が選ばれる）")
    ap.add_argument("--pattern", default=None, help="対象にする牌譜ファイル名の正規表現")
    ap.add_argument("--max-games", type=int, default=None, help="使う牌譜の最大数（先頭から）")
    ap.add_argument("--random-games", type=int, default=None,
                    help="牌譜をランダムにこの数だけに絞る（数万ゲームあるときに、速く試すため）")
    ap.add_argument("--keep-naki", action="store_true",
                    help="副露直後の打牌も残す（shanten_diff は空欄になる）")
    args = ap.parse_args()

    try:
        sources = collect_sources(args.inputs, args.pattern)
    except FileNotFoundError as e:
        sys.exit(str(e))
    if args.max_games:
        sources = sources[:args.max_games]
    if args.random_games and args.random_games < len(sources):
        sources = random.Random(args.seed).sample(sources, args.random_games)
        print(f"牌譜をランダムに {args.random_games} ゲームに絞りました（seed={args.seed}）", file=sys.stderr)
    print(f"対象の牌譜: {len(sources)} ゲーム", file=sys.stderr)

    def load(name, reader):
        """牌譜を1つ読み込んで (game, root) を返す。読めない・三麻のときは None。"""
        try:
            root = decode_mjlog(reader())
        except ValueError as e:
            print(f"⚠️ {name}: {e}（スキップ）", file=sys.stderr)
            return None
        game = dr.parse_game_type(root)
        if game and game["sanma"]:
            print(f"⚠️ {name}: 三麻のためスキップ", file=sys.stderr)
            return None
        return game, root

    # --- 1回目の再生: 各牌譜に「対象になる打牌」がいくつあるかを数える。
    #     牌譜はメモリに残さず、1つ処理するたびに捨てる（数万ゲームでもメモリが増えない）。
    skipped = {"auto": 0, "naki": 0, "data": 0}
    total = 0
    counts = []
    t0 = time.time()
    for i, (name, reader) in enumerate(sources, 1):
        n = 0
        loaded = load(name, reader)
        if loaded:
            for info, state in replay_discards(loaded[1]):
                total += 1
                why = skip_reason(info, state, args.keep_naki)
                if why:
                    skipped[why] += 1
                    continue
                n += 1
        counts.append(n)
        if i % 500 == 0 or i == len(sources):
            el = time.time() - t0
            eta = el / i * (len(sources) - i)
            print(f"  1回目 {i}/{len(sources)} ゲーム（経過 {el:.0f}秒 / 残り約 {eta:.0f}秒）",
                  file=sys.stderr)
    n_cand = sum(counts)
    print(
        f"全打牌 {total} 件 → 対象 {n_cand} 件"
        f"（除外: リーチ後の自動ツモ切り {skipped['auto']} / 副露直後 {skipped['naki']}"
        f" / 不整合 {skipped['data']}）",
        file=sys.stderr,
    )
    if n_cand == 0:
        sys.exit("対象の打牌がありません。")

    # --- 対象の打牌の中から、ランダムに選ぶ。「全体の何番目か」を、牌譜ごとの番号に直す。
    wanted = {}   # 牌譜の番号 -> 選んだ打牌の番号の集合（None なら全部）
    sampled = 0 < args.sample < n_cand
    if sampled:
        picks = sorted(random.Random(args.seed).sample(range(n_cand), args.sample))
        cum = list(itertools.accumulate(counts))
        for g in picks:
            gi = bisect.bisect_right(cum, g)
            wanted.setdefault(gi, set()).add(g - (cum[gi - 1] if gi else 0))
        print(f"ランダムに {args.sample} 件を選びました（seed={args.seed}）", file=sys.stderr)
    else:
        wanted = {gi: None for gi, n in enumerate(counts) if n}
        if args.sample == 0 and n_cand > 3000:
            print("⚠️ 件数が多いので時間がかかります", file=sys.stderr)

    # --- 2回目の再生: 選んだ打牌がある牌譜だけを読み直し、特徴量を計算する
    rows = []
    for gi in sorted(wanted):
        name, reader = sources[gi]
        loaded = load(name, reader)
        if not loaded:
            continue
        game, root = loaded
        want = wanted[gi]
        k = -1
        for info, state in replay_discards(root):
            if skip_reason(info, state, args.keep_naki):
                continue
            k += 1
            if want is not None and k not in want:
                continue
            row = compute_features(info, state, game)
            row["game_file"] = name
            rows.append(row)
    if sampled:
        # ラベル付けで同じ牌譜が続かないよう、順番をシャッフルする（seed が同じなら同じ順番）
        random.Random(args.seed).shuffle(rows)

    with open(args.output, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=ALL_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"✅ {len(rows)} 行を {args.output} に書き出しました", file=sys.stderr)


if __name__ == "__main__":
    main()