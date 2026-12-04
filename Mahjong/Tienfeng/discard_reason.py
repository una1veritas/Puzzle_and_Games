import gzip
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import Counter
"""
from dataclasses import dataclass

@dataclass(frozen=True, order=True)
class NumTile:
    num: int   # 1..9（第1ソートキー：数値）
    suit: int  # 0:m, 1:p, 2:s（第2ソートキー：スート）

    def __str__(self):
        return f"{self.num}{('m', 'p', 's')[self.suit]}"

class HandAnalyzer:
    #長さ34の counts 配列をラップして、直感的な操作を提供するクラス
    def __init__(self, counts: list[int]):
        self.counts = counts
        # 生成時に「数値メイン・スートサブ」のソート済み数牌リストも作っておく
        self.sorted_num_tiles = [
            NumTile(num + 1, suit)
            for num in range(9)
            for suit in range(3)
            for _ in range(counts[suit * 9 + num])
        ]
"""

# --- 定数・マッピング定義 ---
SUITS = ["m", "p", "s"]
HONORS = ["東", "南", "西", "北", "白", "發", "中"]
HONOR_NAMES = HONORS

# ツモ・打牌タグの接頭辞マッピング
TSUMO_TAGS = {"T": 0, "U": 1, "V": 2, "W": 3}
DAHAI_TAGS = {"D": 0, "E": 1, "F": 2, "G": 3}


# =====================================================================
# シャンテン数計算（一般形・七対子・国士無双）
#   戻り値: -1 = 和了形, 0 = テンパイ, 1 = イーシャンテン, ...
# =====================================================================
KOKUSHI_INDICES = [0, 8, 9, 17, 18, 26, 27, 28, 29, 30, 31, 32, 33]


def ids_to_counts(tile_ids):
    """牌ID(0-135, str/int可)を 34種のカウント配列にする"""
    counts = [0] * 34
    for t in tile_ids:
        counts[int(t) // 4] += 1
    return counts


def _regular(counts, melds):
    """一般形(4面子1雀頭)のシャンテン数。meldsは副露済みの面子数。"""
    c = list(counts)
    best = [8 - 2 * melds]

    def evaluate(m, t, has_pair):
        m += melds
        t = min(t, 4 - m)  # 面子+塔子は4まで
        s = 8 - 2 * m - t - (1 if has_pair else 0)
        if s < best[0]:
            best[0] = s

    def dfs(i, m, t, has_pair):
        while i < 34 and c[i] == 0:
            i += 1
        if i >= 34:
            evaluate(m, t, has_pair)
            return

        # 面子: 刻子
        if c[i] >= 3:
            c[i] -= 3
            dfs(i, m + 1, t, has_pair)
            c[i] += 3
        # 面子: 順子（数牌のみ）
        if i < 27 and i % 9 <= 6 and c[i + 1] and c[i + 2]:
            c[i] -= 1; c[i + 1] -= 1; c[i + 2] -= 1
            dfs(i, m + 1, t, has_pair)
            c[i] += 1; c[i + 1] += 1; c[i + 2] += 1
        # 雀頭（対子は雀頭として1つだけ）
        if c[i] >= 2 and not has_pair:
            c[i] -= 2
            dfs(i, m, t, True)
            c[i] += 2
        # 塔子: 対子
        if c[i] >= 2:
            c[i] -= 2
            dfs(i, m, t + 1, has_pair)
            c[i] += 2
        # 塔子: 両面/辺張
        if i < 27 and i % 9 <= 7 and c[i + 1]:
            c[i] -= 1; c[i + 1] -= 1
            dfs(i, m, t + 1, has_pair)
            c[i] += 1; c[i + 1] += 1
        # 塔子: 嵌張
        if i < 27 and i % 9 <= 6 and c[i + 2]:
            c[i] -= 1; c[i + 2] -= 1
            dfs(i, m, t + 1, has_pair)
            c[i] += 1; c[i + 2] += 1
        # この牌を孤立牌として捨てる
        c[i] -= 1
        dfs(i, m, t, has_pair)
        c[i] += 1

    dfs(0, 0, 0, False)
    return best[0]


def _chiitoitsu(counts):
    pairs = sum(1 for x in counts if x >= 2)
    kinds = sum(1 for x in counts if x >= 1)
    # 7種類に満たない分は対子が作れないので加算
    return 6 - pairs + max(0, 7 - kinds)


def _kokushi(counts):
    kinds = sum(1 for i in KOKUSHI_INDICES if counts[i] >= 1)
    has_pair = any(counts[i] >= 2 for i in KOKUSHI_INDICES)
    return 13 - kinds - (1 if has_pair else 0)

def counts_to_sorted_num_tiles(counts):
    """
    counts (長さ34の頻度配列) から、
    数牌(0..26)を (数値 1..9, スート 0..2) のタプルでソートしたリストに変換する。
    """
    return [
        (num + 1, suit)
        for num in range(9)
        for suit in range(3)
        for _ in range(counts[suit * 9 + num])
    ]

def missing_tiles_by_insertion(sorted_hand, sorted_target):
    """
    ともに (数値, スート) でソート済みのタプル列に対し、
    sorted_target を部分列として成立させる最小の不足枚数（挿入数）を返す。
    """
    i = j = 0
    n, m = len(sorted_hand), len(sorted_target)
    matched = 0

    while i < n and j < m:
        if sorted_hand[i] == sorted_target[j]:
            matched += 1
            i += 1
            j += 1
        elif sorted_hand[i] < sorted_target[j]:
            i += 1
        else:
            j += 1

    return m - matched

def calc_yaku_lacks(counts):
    """一盃口・二盃口・三色同順の成立までの最小不足枚数を返す"""
    hand = counts_to_sorted_num_tiles(counts)

    # 1. 一盃口: 同スート (k, k, k+1, k+1, k+2, k+2) (k=1..7, suit=0..2)
    iipeiko_targets = [
        [(k + d, suit) for d in range(3) for _ in range(2)]
        for suit in range(3)
        for k in range(1, 8)
    ]
    iipeiko_lack = min(missing_tiles_by_insertion(hand, t) for t in iipeiko_targets)

    # 2. 二盃口: 上記一盃口パターン2組の和（(num, suit) 昇順にソートして結合）
    ryanpeiko_lack = min(
        missing_tiles_by_insertion(hand, sorted(t1 + t2))
        for idx, t1 in enumerate(iipeiko_targets)
        for t2 in iipeiko_targets[idx:]
    )

    # 3. 三色同順: 3スート共通で (k, k+1, k+2) (k=1..7)
    sanshoku_targets = [
        [(k + d, suit) for d in range(3) for suit in range(3)]
        for k in range(1, 8)
    ]
    sanshoku_lack = min(missing_tiles_by_insertion(hand, t) for t in sanshoku_targets)

    return iipeiko_lack, ryanpeiko_lack, sanshoku_lack



def summarize_melds(player_melds):
    c = Counter(m["type"] for m in player_melds)
    koutsu = c["PON"] + c["MINKAN"] + c["KAKAN"] + c["ANKAN"]
    shuntsu = c["CHII"]
    is_menzen = int(len(player_melds) == c["ANKAN"])
    return koutsu, shuntsu, is_menzen

def count_melds_by_type(player_melds):
    """副露リストから、鳴きの合計数・刻子系(ポン/カン)数・順子系(チー)数を返す"""
    total_melds = len(player_melds)
    open_koutsu = sum(1 for m in player_melds if m["type"] in ("PON", "MINKAN", "KAKAN"))
    ankan = sum(1 for m in player_melds if m["type"] == "ANKAN")
    open_shuntsu = sum(1 for m in player_melds if m["type"] == "CHII")
    is_menzen = (open_koutsu + open_shuntsu) == 0  # 暗槓のみなら門前扱い
    return {
        "total_melds": total_melds,
        "open_koutsu": open_koutsu,   # 明刻・明槓の数
        "ankan": ankan,               # 暗槓の数
        "open_shuntsu": open_shuntsu, # 明順（チー）の数
        "is_menzen": int(is_menzen),  # 門前フラグ (1:門前, 0:副露あり)
    }

def count_concealed_koutsu(counts):
    """純手牌(counts: 長さ34)の中で3枚以上ある牌（暗刻候補）の個数を返す"""
    return sum(1 for x in counts if x >= 3)

def calc_flush_and_yakuman_lacks(counts):
    """
    清一色・九連宝燈・混一色・緑一色の「成立（14枚完成）までの不足枚数」を返す。
    """
    honors = sum(counts[27:34])  # 字牌の合計枚数
    suit_sums = [sum(counts[s*9 : (s+1)*9]) for s in range(3)]  # 萬・筒・索それぞれの枚数

    # 1. 清一色: 14 - (最も多いスートの枚数)
    chinitsu_lack = 14 - max(suit_sums)

    # 2. 混一色: 14 - (最も多いスートの枚数 + 字牌の枚数)
    honitsu_lack = 14 - (max(suit_sums) + honors)

    # 3. 九連宝燈: 同スートで 1と9を最大3枚ずつ、2..8を最大1枚ずつカウントし、14から引く
    #    （※実際は「1112345678999(13枚) + 同スート任意1枚(14枚目)」なので、
    #       基本13枚の一致数 + 余剰同スート牌が1枚以上あれば+1）
    chuuren_lack = 14
    for s in range(3):
        base_match = (
            min(counts[s*9 + 0], 3)
            + sum(min(counts[s*9 + i], 1) for i in range(1, 8))
            + min(counts[s*9 + 8], 3)
        )
        # 基本13枚以外の「14枚目の同スート牌」をすでに持っているか？
        extra = 1 if suit_sums[s] > base_match else 0
        chuuren_lack = min(chuuren_lack, 14 - (base_match + extra))

    # 4. 緑一色: 2s(19), 3s(20), 4s(21), 6s(23), 8s(25), 發(32) の合計枚数を14から引く
    green_indices = [19, 20, 21, 23, 25, 32]
    ryuuiisou_lack = 14 - sum(counts[i] for i in green_indices)

    return {
        "chinitsu_lack": chinitsu_lack,     # 清一色までの不足枚数
        "chuuren_lack": chuuren_lack,       # 九連宝燈までの不足枚数
        "honitsu_lack": honitsu_lack,       # 混一色までの不足枚数
        "ryuuiisou_lack": ryuuiisou_lack,   # 緑一色までの不足枚数
    }

def calc_shanten(tile_ids, num_melds=0):
    """手牌(副露を除く)のシャンテン数を返す。

    tile_ids : 手牌の牌ID。枚数は 13-3*num_melds か 14-3*num_melds 枚。
    num_melds: 副露(チー/ポン/カン)の数。副露があれば七対子・国士は対象外。
    """
    counts = ids_to_counts(tile_ids)
    result = _regular(counts, num_melds)
    if num_melds == 0:
        result = min(result, _chiitoitsu(counts), _kokushi(counts))
    return result


def shanten_label(s):
    if s < 0:
        return "和了形"
    if s == 0:
        return "テンパイ"
    return f"{s}シャンテン"


def hand_shanten(hand_ids, meld_list):
    """手牌(副露を除く)と副露リストからシャンテン表示文字列を返す"""
    return shanten_label(calc_shanten(hand_ids, num_melds=len(meld_list)))


def mjlog_zip_reader(zip_path: str, pattern=None):
    pattern = pattern if pattern is not None else ".*"
    with zipfile.ZipFile(zip_path, "r") as z:
        # ディレクトリを除外し、実際のファイル（.mjlog/.xml）のみ抽出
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
        sample_filename = file_list[0]
        print(f"処理対象: {sample_filename}")

        compressed_bytes = z.read(sample_filename)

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
    return sample_filename, root


# =====================================================================
# 対局種別（<GO type="..."> のビット）
#   0x01 対人戦 / 0x02 赤なし / 0x04 喰いタンなし / 0x08 半荘戦(なければ東風戦)
#   0x10 三麻 / 0x40 速卓 / 0x20,0x80 卓ランク(なし=一般, 0x20=上級, 0x80=特上, 両方=鳳凰)
# =====================================================================
def parse_game_type(root):
    """牌譜の <GO type="..."> から対局種別を取り出す。タグが無ければ None。"""
    go = root.find("GO")
    if go is None:
        return None
    try:
        t = int(go.attrib.get("type", 0))
    except ValueError:
        return None
    is_hanchan = bool(t & 0x08)
    sanma = bool(t & 0x10)
    name = "半荘戦" if is_hanchan else "東風戦"
    label = f"三麻 {name}" if sanma else name
    return {
        "type": t,
        "is_hanchan": is_hanchan,
        "name": name,
        "label": label,
        "sanma": sanma,
        "aka": not (t & 0x02),
        "kuitan": not (t & 0x04),
    }


def game_label(game):
    """表示用の対局種別ラベル。取得できなければ「種別不明」。"""
    return game["label"] if game else "種別不明"


def parse_tile(tile_id):
    tid = int(tile_id)
    raw = tid // 4
    if raw < 27:
        suit = SUITS[raw // 9]
        num = (raw % 9) + 1
        return f"0{suit}" if tid in (16, 52, 88) else f"{num}{suit}"
    return HONORS[raw - 27]


def sort_tiles(tile_list):
    """手牌を見やすく並び替える(ID順)"""
    return sorted(tile_list, key=lambda x: int(x))


# --- 副露（鳴き）関連 ---
def decode_n_tag(m_str):
    """<N m="..."> のビット列をデコードする。

    天鳳の m フォーマット:
      bit0-1 : 鳴いた相手 (自分から見た相対位置。1:下家 2:対面 3:上家 / 0:暗槓)
      bit2   : チー
      bit3   : ポン
      bit4   : 加槓
      それ以外: 大明槓 / 暗槓
    戻り値の牌IDはすべて int。
    """
    m = int(m_str)
    from_who_rel = m & 0x0003

    # 1. チー
    if m & 0x0004:
        pattern = m >> 10
        called_idx = pattern % 3
        base = pattern // 3
        base = (base // 7) * 9 + (base % 7)  # 牌種(0-26)に変換

        offsets = [(m >> 3) & 0x3, (m >> 5) & 0x3, (m >> 7) & 0x3]
        tiles = [(base + i) * 4 + offsets[i] for i in range(3)]

        called_tile = tiles[called_idx]
        hand_tiles = [t for i, t in enumerate(tiles) if i != called_idx]
        return {
            "type": "CHII",
            "from_who_rel": 3,  # チーは必ず上家から
            "called_tile": called_tile,
            "hand_tiles": hand_tiles,
            "all_tiles": tiles,
        }

    # 2. ポン
    if m & 0x0008:
        pattern = m >> 9
        called_idx = pattern % 3
        base = pattern // 3
        unused = (m >> 5) & 0x3

        tiles = [base * 4 + i for i in range(4) if i != unused]
        called_tile = tiles[called_idx]
        hand_tiles = [t for i, t in enumerate(tiles) if i != called_idx]
        return {
            "type": "PON",
            "from_who_rel": from_who_rel,
            "called_tile": called_tile,
            "hand_tiles": hand_tiles,
            "all_tiles": tiles,
        }

    # 3. 加槓
    if m & 0x0010:
        pattern = m >> 9
        base = pattern // 3
        added_idx = (m >> 5) & 0x3
        added_tile = base * 4 + added_idx
        return {
            "type": "KAKAN",
            "from_who_rel": from_who_rel,
            "called_tile": added_tile,
            "hand_tiles": [added_tile],  # 手牌から1枚減る
            "all_tiles": [base * 4 + i for i in range(4)],
        }

    # 4. 暗槓 / 大明槓
    pattern = m >> 8
    base = pattern // 4
    called_idx = pattern % 4
    all_tiles = [base * 4 + i for i in range(4)]

    if from_who_rel == 0:
        return {
            "type": "ANKAN",
            "from_who_rel": 0,
            "called_tile": None,
            "hand_tiles": all_tiles,
            "all_tiles": all_tiles,
        }

    called_tile = base * 4 + called_idx
    return {
        "type": "MINKAN",
        "from_who_rel": from_who_rel,
        "called_tile": called_tile,
        "hand_tiles": [t for t in all_tiles if t != called_tile],
        "all_tiles": all_tiles,
    }


def apply_naki(who, decoded, hands, melds, rivers):
    """デコード結果を盤面(hands/melds/rivers)に反映する。鳴かれた相手のプレイヤー番号を返す。

    rivers は「表示用の捨て牌」なので、鳴かれた牌はここで取り除かれる。
    現物判定など「実際に切られた牌の履歴」が必要な処理は GameState.discards を使うこと。
    """
    # 手牌から使用した牌を除く
    for t in decoded["hand_tiles"]:
        t_str = str(t)
        if t_str in hands[who]:
            hands[who].remove(t_str)

    from_who = (
        (who + decoded["from_who_rel"]) % 4
        if decoded["from_who_rel"] != 0
        else who
    )

    # 鳴かれた牌は相手の捨て牌から取り除く（直前の打牌）
    if decoded["type"] in ("CHII", "PON", "MINKAN"):
        called_str = str(decoded["called_tile"])
        if rivers[from_who] and rivers[from_who][-1] == called_str:
            rivers[from_who].pop()
        elif called_str in rivers[from_who]:
            rivers[from_who].remove(called_str)

    if decoded["type"] == "KAKAN":
        base = decoded["all_tiles"][0] // 4
        for i, meld in enumerate(melds[who]):
            if meld["type"] == "PON" and meld["all_tiles"][0] // 4 == base:
                new_meld = dict(decoded)
                new_meld["from_who"] = meld.get("from_who", from_who)
                melds[who][i] = new_meld
                break
        else:
            # 対応するポンが見つからない場合も落とさず追加しておく
            new_meld = dict(decoded)
            new_meld["from_who"] = from_who
            melds[who].append(new_meld)
    else:
        new_meld = dict(decoded)
        new_meld["from_who"] = from_who
        melds[who].append(new_meld)

    hands[who] = sort_tiles(hands[who])
    return from_who


def format_melds(meld_list):
    """副露リストを表示用文字列にする"""
    if not meld_list:
        return "なし"
    parts = []
    for m in meld_list:
        tiles = " ".join(parse_tile(t) for t in m["all_tiles"])
        parts.append(f"[{m['type']}:{tiles}]")
    return " ".join(parts)


def new_table():
    """空の 手牌 / 副露 / 捨て牌 / リーチ状態 を作る"""
    hands = {p: [] for p in range(4)}
    melds = {p: [] for p in range(4)}
    rivers = {p: [] for p in range(4)}
    reach = {p: False for p in range(4)}
    return hands, melds, rivers, reach


def reach_mark(flag):
    """リーチ中なら表示用の印を返す"""
    return "  【リーチ】" if flag else ""


# =====================================================================
# ドラ関連
#   INIT の seed の6番目      : 最初のドラ表示牌
#   <DORA hai="..."/>         : カンドラの表示牌が追加されたとき
#   AGARI の doraHai          : 和了時点のドラ表示牌（全部）
#   AGARI の doraHaiUra       : 裏ドラ表示牌（リーチ和了のときのみ付く）
# =====================================================================
def dora_tile_id(indicator_id):
    """ドラ表示牌のIDから、実際のドラ牌の代表ID(赤でない牌)を返す"""
    raw = int(indicator_id) // 4
    if raw < 27:
        base = (raw // 9) * 9
        nxt = base + ((raw % 9) + 1) % 9      # 9 -> 1
    elif raw < 31:
        nxt = 27 + ((raw - 27) + 1) % 4       # 東南西北
    else:
        nxt = 31 + ((raw - 31) + 1) % 3       # 白發中
    return nxt * 4 + 1  # +1 で赤5を避ける


def dora_lines(indicators, ura=None):
    """ドラ・裏ドラの表示行（リスト）を返す。裏ドラは ura がある場合のみ。"""
    lines = []
    if indicators:
        ind = " ".join(parse_tile(t) for t in indicators)
        act = " ".join(parse_tile(dora_tile_id(t)) for t in indicators)
        lines.append(f"ドラ表示牌: {ind}  (ドラ: {act})")
    if ura:
        ind = " ".join(parse_tile(t) for t in ura)
        act = " ".join(parse_tile(dora_tile_id(t)) for t in ura)
        lines.append(f"裏ドラ表示牌: {ind}  (裏ドラ: {act})")
    return lines


def agari_dora(agari_list, fallback=None):
    """和了情報(複数可)から (ドラ表示牌リスト, 裏ドラ表示牌リスト) を返す。"""
    dora = None
    ura = None
    for a in agari_list or []:
        if dora is None and a.get("dora_hai"):
            dora = list(a["dora_hai"])
        if ura is None and a.get("ura_hai"):
            ura = list(a["ura_hai"])  # ダブロンでもリーチ者の分があれば表示
    return (dora if dora else list(fallback or [])), ura


# =====================================================================
# 点数関連
#   INIT の ten="250,250,250,250"        : 局開始時の点数(100点単位)
#   REACH step="2" の ten="249,250,..."  : リーチ棒を出した後の点数
#   AGARI/RYUUKYOKU の sc="点,増減,点,増減,..." (100点単位)
# =====================================================================
def _int_list(s):
    return [int(float(x)) for x in s.split(",") if x.strip() != ""]


def parse_scores(ten_str, default=None):
    """ten="250,250,250,250" 形式(100点単位)から点数辞書(点単位)を作る"""
    if ten_str:
        vals = _int_list(ten_str)
        if len(vals) >= 4:
            return {p: vals[p] * 100 for p in range(4)}
    return dict(default) if default else {p: 25000 for p in range(4)}


def calc_deltas(sc_strings):
    """AGARI/RYUUKYOKU の sc 属性(複数可)から、プレイヤーごとの増減合計を求める"""
    deltas = {p: 0 for p in range(4)}
    for sc_str in sc_strings:
        sc = _int_list(sc_str or "")
        if len(sc) >= 8:
            for p in range(4):
                deltas[p] += sc[p * 2 + 1] * 100
    return deltas


def apply_deltas(scores, deltas):
    """現在の点数に増減を足した点数辞書を返す"""
    return {p: scores[p] + deltas[p] for p in range(4)}


def format_score(score, delta=None):
    """26000(+1000) 形式。deltaがNoneなら点数のみ"""
    if delta is None:
        return f"{score}"
    if delta == 0:
        return f"{score}(±0)"
    return f"{score}({delta:+d})"


def calc_ranks(scores):
    """点数辞書から順位辞書(1位=1)を返す。同点は席順(P0が上位)。"""
    order = sorted(range(4), key=lambda p: (-scores[p], p))
    return {p: i + 1 for i, p in enumerate(order)}


# 四麻で局開始時点の「山の残りツモ枚数」: 136枚 - 王牌14枚 - 配牌52枚 = 70枚
# （カンのたびに王牌が補充されるため、嶺上牌も含めて全ツモ1回につき1枚減る）
WALL_LIVE_AT_START = 70


# <AGARI ten="符,和了点,区分"> の区分
LIMIT_NAMES = {0: "", 1: "満貫", 2: "跳満", 3: "倍満", 4: "三倍満", 5: "役満"}

# 天鳳の役ID
YAKU_NAMES = {
    0: "門前清自摸和", 1: "立直", 2: "一発", 3: "槍槓", 4: "嶺上開花",
    5: "海底摸月", 6: "河底撈魚", 7: "平和", 8: "断幺九", 9: "一盃口",
    10: "自風 東", 11: "自風 南", 12: "自風 西", 13: "自風 北",
    14: "場風 東", 15: "場風 南", 16: "場風 西", 17: "場風 北",
    18: "役牌 白", 19: "役牌 發", 20: "役牌 中",
    21: "両立直", 22: "七対子", 23: "混全帯幺九", 24: "一気通貫",
    25: "三色同順", 26: "三色同刻", 27: "三槓子", 28: "対々和",
    29: "三暗刻", 30: "小三元", 31: "混老頭", 32: "二盃口",
    33: "純全帯幺九", 34: "混一色", 35: "清一色",
    36: "人和", 37: "天和", 38: "地和", 39: "大三元", 40: "四暗刻",
    41: "四暗刻単騎", 42: "字一色", 43: "緑一色", 44: "清老頭",
    45: "九蓮宝燈", 46: "純正九蓮宝燈", 47: "国士無双", 48: "国士無双13面待ち",
    49: "大四喜", 50: "小四喜", 51: "四槓子",
    52: "ドラ", 53: "裏ドラ", 54: "赤ドラ",
}


def format_yaku(yaku_pairs, yakuman_ids):
    """役の一覧を表示用文字列にする"""
    if yakuman_ids:
        return "、".join(YAKU_NAMES.get(i, f"役{i}") for i in yakuman_ids)
    return "、".join(
        f"{YAKU_NAMES.get(i, f'役{i}')}({h}翻)" for i, h in yaku_pairs
    )


def tsumo_payment_text(sc, who, honba):
    """ツモ和了の支払い内訳。sc の増減(100点単位)から、本場の分を引いて求める。

    和了者が親      -> "2600点オール"
    和了者が子      -> "親2000点・子1000点"
    """
    if len(sc) < 8:
        return None
    pays = []
    for p in range(4):
        if p == who:
            continue
        pays.append(-sc[p * 2 + 1] * 100 - honba * 100)
    if len(set(pays)) == 1:
        return f"{pays[0]}点オール"
    return f"親{max(pays)}点・子{min(pays)}点"


def parse_agari(elem):
    """<AGARI> タグから 誰が・誰から・どの牌で・何点で 和了したかを取り出す。"""
    who = int(elem.attrib["who"])
    from_who = int(elem.attrib.get("fromWho", who))
    machi = elem.attrib.get("machi")
    tile = parse_tile(machi) if machi is not None else "?"
    is_tsumo = who == from_who

    # 符・和了点・点数区分
    ten = _int_list(elem.attrib.get("ten", ""))
    fu = ten[0] if len(ten) > 0 else 0
    score = ten[1] if len(ten) > 1 else 0
    limit = ten[2] if len(ten) > 2 else 0

    # 役
    yaku_nums = _int_list(elem.attrib.get("yaku", ""))
    yaku_pairs = list(zip(yaku_nums[0::2], yaku_nums[1::2]))  # (役ID, 翻)
    yakuman_ids = _int_list(elem.attrib.get("yakuman", ""))

    # 本場数 (ba="本場,供託")
    ba = _int_list(elem.attrib.get("ba", "0,0"))
    honba = ba[0] if ba else 0

    # 符・翻・区分の表示
    if yakuman_ids:
        rank = "役満"
        score_line = f"{fu}符 {rank}"
    else:
        han = sum(h for _, h in yaku_pairs)
        rank = "数え役満" if limit == 5 else LIMIT_NAMES.get(limit, "")
        score_line = f"{fu}符 {han}翻" + (f" {rank}" if rank else "")

    # 点数の表示（ツモは内訳つき）
    point_text = f"{score}点"
    if is_tsumo:
        pay = tsumo_payment_text(_int_list(elem.attrib.get("sc", "")), who, honba)
        if pay:
            point_text += f" ({pay})"

    if is_tsumo:
        kind = "ツモ"
        head = f"P{who} がツモ和了 (和了牌: {tile})"
    else:
        kind = "ロン"
        head = f"P{who} が P{from_who} からロン和了 (和了牌: {tile})"

    text = (
        f"{head}\n"
        f"      {score_line} / 和了点: {point_text}\n"
        f"      役: {format_yaku(yaku_pairs, yakuman_ids)}"
    )

    return {
        "who": who,
        "from_who": from_who,
        "tile": tile,
        "tile_id": machi,
        "type": kind,
        "text": text,
        "fu": fu,
        "score": score,
        "limit": limit,
        "yaku": yaku_pairs,
        "yakuman": yakuman_ids,
        "sc": elem.attrib.get("sc", ""),
        "dora_hai": [str(x) for x in _int_list(elem.attrib.get("doraHai", ""))],
        "ura_hai": [str(x) for x in _int_list(elem.attrib.get("doraHaiUra", ""))],
    }


def collect_agari(children, start_idx):
    """start_idx 位置の AGARI から、連続する AGARI（ダブロン・トリプルロン）をすべて集める"""
    result = []
    i = start_idx
    while i < len(children) and children[i].tag == "AGARI":
        result.append(parse_agari(children[i]))
        i += 1
    return result


def apply_agari_tiles(hands, agari_list):
    """ロン和了の場合、和了牌を和了者の手牌に加える（ツモは既に手牌に入っている）"""
    for a in agari_list:
        if a["type"] == "ロン" and a["tile_id"] is not None:
            if a["tile_id"] not in hands[a["who"]]:
                hands[a["who"]].append(a["tile_id"])
                hands[a["who"]] = sort_tiles(hands[a["who"]])


def agari_text(agari_list):
    """和了情報を複数行の文字列にする（ダブロン対応）"""
    return "\n".join(a["text"] for a in agari_list)


def agari_mark(player, agari_list):
    """和了者の行に付ける印"""
    for a in agari_list or []:
        if a["who"] == player:
            return f"  ★{a['type']}和了 (和了牌: {a['tile']})"
    return ""


def format_hand(player, hand_ids, agari_list=None, drawn=None):
    """手牌を表示用文字列にする。

    和了者は和了牌を、それ以外はツモってきた牌(drawn)を、右に少し離して表示する。
    drawn : ツモってきた牌のID(str)。手牌の中に無ければ(ツモ切り済みなど)無視する。
    """
    for a in agari_list or []:
        if a["who"] == player and a["tile_id"] is not None and a["tile_id"] in hand_ids:
            rest = list(hand_ids)
            rest.remove(a["tile_id"])
            return " ".join(parse_tile(t) for t in rest) + "    " + parse_tile(a["tile_id"])
    if drawn is not None and drawn in hand_ids:
        rest = list(hand_ids)
        rest.remove(drawn)
        rest = sort_tiles(rest)
        return " ".join(parse_tile(t) for t in rest) + "    " + parse_tile(drawn)
    return " ".join(parse_tile(t) for t in hand_ids)


def draws_for(draws, actor):
    """手番(直前のアクションを行った)プレイヤー actor のツモ牌だけを残した辞書を返す。

    actor が None のとき、または draws が None のときは、誰のツモ牌も離して表示しない。
    """
    return {p: ((draws or {}).get(p) if p == actor else None) for p in range(4)}


def print_table_state(
    hands, melds, rivers, reach, action_msg="", out_f=None,
    agari_list=None, scores=None, deltas=None, draws=None,
):
    """現在の全員の手牌・副露・捨て牌・点数・リーチ状態を出力する

    scores : 現在の点数 {player: 点}
    deltas : 局終了時の点数移動 {player: 増減}。指定時のみ 26000(+1000) 形式で表示。
    draws  : 各プレイヤーが直近にツモってきた牌 {player: 牌ID or None}。右端に離して表示する。
    """
    msg_lines = []
    msg_lines.append(f"\n--- {action_msg} ---")
    for p in range(4):
        hand_str = format_hand(p, hands[p], agari_list, (draws or {}).get(p))
        river_str = " ".join([parse_tile(t) for t in rivers[p]])
        msg_lines.append(f"P{p} | 手牌 [{len(hands[p]):2d}枚]: {hand_str}")
        msg_lines.append(f"    | 副露       : {format_melds(melds[p])}")
        msg_lines.append(f"    | 捨て牌     : {river_str}")
        if scores is not None:
            d = deltas[p] if deltas is not None else None
            msg_lines.append(f"    | 点数       : {format_score(scores[p], d)}")
        msg_lines.append(
            f"    | シャンテン : {hand_shanten(hands[p], melds[p])}{reach_mark(reach[p])}{agari_mark(p, agari_list)}"
        )

    output_text = "\n".join(msg_lines) + "\n"
    if out_f:
        out_f.write(output_text)
    else:
        print(output_text, end="")


# =====================================================================
# 牌譜の再生（盤面の復元）
#
#   これまで parse_all_kyoku / explain_discard / get_state の3か所に
#   ほぼ同じ形で書かれていた「タグを1つずつ読んで盤面を更新する処理」を
#   GameState クラスにまとめた。
#
#   使い方:
#     state = GameState()
#     for elem in root:
#         if elem.tag == "INIT":
#             state.start_kyoku(elem)     # 局の開始（配牌・点数・ドラ表示牌など）
#         else:
#             event = state.apply_event(elem)   # ツモ/打牌/リーチ/ドラ/副露を盤面に反映
#
#   apply_event は「何が起きたか」を表す辞書を返す（盤面に関係ないタグは None）:
#     {"kind": "tsumo",           "player": p, "tile": id}
#     {"kind": "dahai",           "player": p, "tile": id}
#     {"kind": "reach_declared",  "who": p}
#     {"kind": "reach_paid",      "who": p}
#     {"kind": "dora",            "tile": id}
#     {"kind": "naki",            "who": p, "decoded": {...}, "from_who": q}
#   各処理（表示・スナップショット作成・打牌理由の推定）は、この戻り値を見て
#   必要な出力だけを行えばよい。
#
#   【巡目の数え方】
#     「第N巡目」は、そのプレイヤー自身のN回目の打牌を指す（discard_count）。
#     P0のツモ回数(turns[0])を全員の巡目に流用すると、親が P1〜P3 の局や、
#     鳴き・嶺上ツモで P0 のツモが増減した局で巡目がズレるため使わない。
#
#   【捨て牌の2種類の履歴】
#     rivers   : 表示用の捨て牌。鳴かれた牌は取り除かれる。
#     discards : 実際に切られた牌の履歴。鳴かれた牌も残す（現物判定用）。
# =====================================================================
def parse_tsumo_tag(tag):
    """ツモタグ(T/U/V/W + 牌ID)なら (プレイヤー番号, 牌ID文字列)、違えば None。"""
    if len(tag) >= 2 and tag[0] in TSUMO_TAGS and tag[1:].isdigit():
        return TSUMO_TAGS[tag[0]], tag[1:]
    return None


def parse_dahai_tag(tag):
    """打牌タグ(D/E/F/G + 牌ID)なら (プレイヤー番号, 牌ID文字列)、違えば None。"""
    if len(tag) >= 2 and tag[0] in DAHAI_TAGS and tag[1:].isdigit():
        return DAHAI_TAGS[tag[0]], tag[1:]
    return None


def parse_init_seed(init_elem):
    """<INIT> の seed から (局番号 0=東1..7=南4, 本場数) を返す。"""
    seed = init_elem.attrib["seed"].split(",")
    return int(seed[0]), int(seed[1])


def calc_kyoku_index(bakaze, kyoku):
    """場風("東"/"南")と局数(1-4)から、局番号(0=東1局 .. 7=南4局)を返す。"""
    return (0 if bakaze == "東" else 4) + (kyoku - 1)


class GameState:
    """1局分の盤面（手牌・副露・捨て牌・リーチ・点数・ドラなど）を牌譜から再現するクラス。

    点数(scores)は局をまたいで引き継ぐため、start_kyoku() では盤面だけを作り直す。
    """

    def __init__(self, scores=None):
        self.scores = dict(scores) if scores else {p: 25000 for p in range(4)}
        self.kyoku_num = None  # 局番号(0=東1局 .. 7=南4局)
        self.honba = 0         # 本場数
        self.kyotaku = 0       # 供託(リーチ棒)の本数
        self._reset_table()

    def _reset_table(self):
        self.hands, self.melds, self.rivers, self.reach = new_table()
        self.turns = {p: 0 for p in range(4)}         # 各プレイヤーのツモ回数（嶺上ツモを含む）
        self.discard_count = {p: 0 for p in range(4)} # 各プレイヤーの打牌回数（巡目の数え方に使う）
        self.discards = {p: [] for p in range(4)}     # 実際に切られた牌の履歴（鳴かれた牌も残す。現物判定用）
        self.draws = {p: None for p in range(4)}      # 直近のツモ牌（手牌に残っているもの）
        self.passed = {p: set() for p in range(4)}    # リーチ後に他家が通した牌種（現物判定用）
        self.declaring = set()                        # リーチ宣言牌を切る直前のプレイヤー
        self.dora = []                                # ドラ表示牌ID
        self.wall_draws = 0                           # この局でこれまでにツモられた回数（嶺上牌を含む）

    # --- 局の開始 ---
    def start_kyoku(self, init_elem):
        """<INIT> タグから局を開始する（盤面を作り直し、配牌・点数・ドラ表示牌を設定）。"""
        seed = init_elem.attrib["seed"].split(",")
        self._reset_table()
        self.kyoku_num = int(seed[0])
        self.honba = int(seed[1])
        self.kyotaku = int(seed[2]) if len(seed) > 2 else 0
        self.scores = parse_scores(init_elem.attrib.get("ten"), self.scores)
        self.dora = [seed[5]] if len(seed) > 5 else []
        for p in range(4):
            hai_str = init_elem.attrib.get(f"hai{p}", "")
            if hai_str:
                self.hands[p] = sort_tiles(hai_str.split(","))

    # --- イベントの反映 ---
    def apply_event(self, elem):
        """ツモ/打牌/リーチ/ドラ/副露のタグを盤面に反映し、起きたことを辞書で返す。

        INIT・AGARI・RYUUKYOKU など、ここで扱わないタグは何もせず None を返す。
        """
        tag = elem.tag

        tsumo = parse_tsumo_tag(tag)
        if tsumo:
            return self._apply_tsumo(*tsumo)

        dahai = parse_dahai_tag(tag)
        if dahai:
            return self._apply_dahai(*dahai)

        if tag == "REACH":
            return self._apply_reach(elem)

        if tag == "DORA":
            tile = elem.attrib.get("hai")
            if tile is None:
                return None
            self.dora.append(tile)
            return {"kind": "dora", "tile": tile}

        if tag == "N":
            return self._apply_naki(elem)

        return None

    def _apply_tsumo(self, player, tile):
        self.turns[player] += 1
        self.wall_draws += 1
        self.hands[player].append(tile)
        self.draws[player] = tile
        return {"kind": "tsumo", "player": player, "tile": tile}

    def _apply_dahai(self, player, tile):
        if tile in self.hands[player]:
            self.hands[player].remove(tile)
        self.rivers[player].append(tile)
        self.discards[player].append(tile)   # 鳴かれても消えない履歴
        self.discard_count[player] += 1      # この打牌が、そのプレイヤーの第N巡目
        self.hands[player] = sort_tiles(self.hands[player])
        # リーチ者から見て、この牌種は「通った牌」になる
        for r in range(4):
            if r != player and self.reach[r]:
                self.passed[r].add(int(tile) // 4)
        self.declaring.discard(player)
        if self.draws[player] == tile:  # ツモ切り: ツモ牌は手牌に残らない
            self.draws[player] = None
        return {"kind": "dahai", "player": player, "tile": tile}

    def _apply_reach(self, elem):
        who = int(elem.attrib["who"])
        step = elem.attrib.get("step")
        # step="1": リーチ宣言 / step="2": 点棒支払い完了（宣言牌が通った）
        if step == "1":
            self.reach[who] = True
            self.declaring.add(who)
            return {"kind": "reach_declared", "who": who}
        if step == "2":
            # リーチ棒を出した後の点数に更新し、供託を1本増やす
            self.scores = parse_scores(elem.attrib.get("ten"), self.scores)
            self.kyotaku += 1
            return {"kind": "reach_paid", "who": who}
        return None

    def _apply_naki(self, elem):
        who = int(elem.attrib["who"])
        decoded = decode_n_tag(elem.attrib["m"])
        from_who = apply_naki(who, decoded, self.hands, self.melds, self.rivers)
        self.draws[who] = None  # 副露後は手牌の構成が変わるのでツモ牌表示を解除
        return {"kind": "naki", "who": who, "decoded": decoded, "from_who": from_who}


def naki_target_info(event):
    """副露イベントの「(Pxから)」表記。暗槓は相手がいないので空文字。"""
    if event["decoded"]["type"] == "ANKAN":
        return ""
    return f" (P{event['from_who']}から)"


# =====================================================================
# 全局(または指定局)の盤面を順に出力する
# =====================================================================
def parse_all_kyoku(root, target_kyoku=None, target_honba=None, out_f=None):
    out_f = out_f or sys.stdout
    in_target_kyoku = False

    state = GameState()
    label = game_label(parse_game_type(root))

    children = list(root)
    for idx, elem in enumerate(children):
        tag = elem.tag

        if tag == "INIT":
            kyoku_num, honba_num = parse_init_seed(elem)

            is_match_kyoku = target_kyoku is None or target_kyoku == kyoku_num
            is_match_honba = target_honba is None or target_honba == honba_num

            if is_match_kyoku and is_match_honba:
                in_target_kyoku = True
                state.start_kyoku(elem)

                bakaze = "東" if kyoku_num < 4 else "南"
                kyoku_in_ba = (kyoku_num % 4) + 1
                out_f.write(
                    f"\n==================== {label} | {bakaze}{kyoku_in_ba}局 {honba_num}本場 開始 ====================\n"
                )
                for line in dora_lines(state.dora):
                    out_f.write(line + "\n")
                print_table_state(
                    state.hands, state.melds, state.rivers, state.reach,
                    action_msg="配牌完了", out_f=out_f,
                    scores=state.scores, draws=state.draws,
                )
            else:
                in_target_kyoku = False
            continue

        if not in_target_kyoku:
            continue

        if tag in ("AGARI", "RYUUKYOKU"):
            out_f.write(f"\n=== 局終了 ({tag}) ===\n")
            if tag == "AGARI":
                # ダブロン・トリプルロンは連続する AGARI タグをまとめて処理する
                agari_list = collect_agari(children, idx)
                apply_agari_tiles(state.hands, agari_list)
                deltas = calc_deltas([a["sc"] for a in agari_list])
                after = apply_deltas(state.scores, deltas)
                print_table_state(
                    state.hands, state.melds, state.rivers, state.reach,
                    action_msg="和了時の盤面", out_f=out_f, agari_list=agari_list,
                    scores=after, deltas=deltas,
                )
                out_f.write(f"{agari_text(agari_list)}\n")
                end_dora, end_ura = agari_dora(agari_list, state.dora)
                for line in dora_lines(end_dora, end_ura):
                    out_f.write(line + "\n")
            else:
                deltas = calc_deltas([elem.attrib.get("sc", "")])
                after = apply_deltas(state.scores, deltas)
                out_f.write(
                    "点数: "
                    + " / ".join(
                        f"P{p} {format_score(after[p], deltas[p])}" for p in range(4)
                    )
                    + "\n"
                )
            in_target_kyoku = False

            if target_kyoku is not None and target_honba is not None:
                break
            continue

        event = state.apply_event(elem)
        if event is None:
            continue

        kind = event["kind"]
        if kind == "tsumo":
            p = event["player"]
            print_table_state(
                state.hands, state.melds, state.rivers, state.reach,
                action_msg=f"P{p} ツモ: [{parse_tile(event['tile'])}]", out_f=out_f,
                scores=state.scores, draws=draws_for(state.draws, p),
            )
        elif kind == "dahai":
            p = event["player"]
            print_table_state(
                state.hands, state.melds, state.rivers, state.reach,
                action_msg=f"P{p} 打牌: {parse_tile(event['tile'])}", out_f=out_f,
                scores=state.scores, draws=draws_for(state.draws, p),
            )
        elif kind == "reach_declared":
            p = event["who"]
            print_table_state(
                state.hands, state.melds, state.rivers, state.reach,
                action_msg=f"P{p} リーチ宣言", out_f=out_f,
                scores=state.scores, draws=draws_for(state.draws, p),
            )
        elif kind == "dora":
            out_f.write(f"\n新ドラ表示牌: {parse_tile(event['tile'])}\n")
            for line in dora_lines(state.dora):
                out_f.write(line + "\n")
        elif kind == "naki":
            p = event["who"]
            msg = f"★ P{p} 副露 [{event['decoded']['type']}]{naki_target_info(event)}"
            print_table_state(
                state.hands, state.melds, state.rivers, state.reach,
                action_msg=msg, out_f=out_f,
                scores=state.scores, draws=draws_for(state.draws, p),
            )


# =====================================================================
# 打牌理由の推定（ルールベース）
#   指定局・指定巡目の対象プレイヤーの打牌について、
#   「なぜその牌を切ったか」を単純な条件分岐で推定する。
#
#   [守備] リーチ者の現物 / 筋 / 字牌 / 手牌内で最も安全な牌
#   [押し] リーチ者に対して危険牌を切っている / より安全な牌があったのに切っていない
#   [攻撃] シャンテン前進・維持・後退 / 受け入れ枚数(と牌の種類)が最大か
#   [形]   七対子・国士寄り、孤立字牌・端牌の整理、役牌/オタ風、ドラ・赤切り
#   [状況] ツモ切り/手出し、リーチ宣言牌(待ち枚数・待ちの種類)、リーチ後の自動ツモ切り、副露直後
#
#   【理由の絞り込み】
#     当てはまる理由は多くなるため、各理由に重要度(大きいほど重要)を付けておき、
#     最後に重要度の高い順で MAX_REASONS 件だけを表示する。
#     重要度の目安は PRI_* 定数にまとめてあるので、好みに合わせて調整できる。
# =====================================================================
MAX_REASONS = 3  # 表示する理由の最大数

# --- 重要度（大きいほど重要） ---
PRI_AUTO_TSUMOGIRI = 100  # リーチ後の自動ツモ切り（理由がこれ1つだけ）
PRI_BETAORI = 95          # シャンテン後退でも現物を選んでいる = ベタオリ傾向
PRI_SAFETY = 90           # リーチ者に対する安全度
PRI_NOT_SAFEST = 85       # より安全な牌があったのに選んでいない
PRI_POSTURE_CLASH = 80    # 順位的な押し引きと実際の打牌の食い違い
PRI_SHANTEN_BACK = 75     # シャンテン後退
PRI_NOT_BEST = 70         # シャンテン数が最善でない切り
PRI_SAFEST_IN_HAND = 70   # 手牌の中で最も安全な牌
PRI_REACH_WAIT = 70       # リーチ宣言牌の待ち
PRI_UKEIRE_LOSS = 65      # 最善シャンテンだが受け入れ最大ではない
PRI_SHANTEN_UP = 60       # シャンテン前進
PRI_DORA = 60             # ドラ切り
PRI_AKA = 55              # 赤5切り
PRI_POSTURE_BODY = 50     # 順位の説明（必要点数・点差など）
PRI_UKEIRE_TOP = 50       # 受け入れ最大
PRI_SPECIAL_HAND = 50     # 七対子寄り・国士寄り
PRI_YAKUHAI = 45          # 役牌切り
PRI_SHANTEN_KEEP = 40     # シャンテン維持
PRI_POSTURE_HEAD = 30     # 局面の見出し行（何位・何点差）
PRI_OTAKAZE = 25          # オタ風・不要字牌の整理
PRI_TERMINAL = 25         # 序盤の孤立端牌の整理
PRI_TSUMOGIRI = 10        # ツモ切り / 手出し / 副露直後


def select_top_reasons(reasons, limit=MAX_REASONS, per_cat=2):
    """(カテゴリ, 文章, 重要度) のリストから、重要度の高い順に limit 件を (カテゴリ, 文章) で返す。

    同じカテゴリばかりにならないよう、1カテゴリあたり per_cat 件までにする（None なら制限なし）。
    重要度が同じ場合は、追加された順（先に出てきた理由）を優先する。
    """
    ranked = sorted(enumerate(reasons), key=lambda x: (-x[1][2], x[0]))
    picked, cat_count = [], {}
    for _, (cat, text, _pri) in ranked:
        if per_cat is not None and cat_count.get(cat, 0) >= per_cat:
            continue
        picked.append((cat, text))
        cat_count[cat] = cat_count.get(cat, 0) + 1
        if len(picked) >= limit:
            break
    return picked


def _shanten(counts, n_meld):
    """34種カウント配列からシャンテン数を求める（七対子・国士は副露なしのみ）"""
    r = _regular(counts, n_meld)
    if n_meld == 0:
        r = min(r, _chiitoitsu(counts), _kokushi(counts))
    return r


def _kind_name(kind):
    """牌種(0-33)の表示名。赤表示を避けるため +1 のIDで表示する。"""
    return parse_tile(kind * 4 + 1)


def _is_honor(k):
    return k >= 27


def _is_terminal(k):
    return k < 27 and k % 9 in (0, 8)


def _danger(k, R, discards, passed, vis_other, counts14):
    """牌種kがリーチ者Rに対してどれだけ危険か。(危険度レベル, 説明) を返す。

    discards : 実際に切られた牌の履歴 {player: [牌ID...]}。鳴かれた牌も含むこと
               （表示用の rivers は鳴かれた牌が消えるため、現物判定には使わない）。

    level 0: 現物 / 完全安全   1: 筋・字牌の残り1枚以下
    level 2: 字牌（残り2枚以上） 3: 無筋の端牌・準端牌   4: 無筋の中張牌
    """
    r_kinds = {int(t) // 4 for t in discards[R]}
    if k in r_kinds or k in passed[R]:
        return 0, "現物"
    if _is_honor(k):
        outside = 4 - vis_other[k] - counts14[k]  # 他家の手の中にあり得る枚数
        if outside <= 0:
            return 0, "字牌(場に4枚見え=完全安全)"
        if outside == 1:
            return 1, "字牌(他家に残り1枚)"
        return 2, f"字牌(他家に残り{outside}枚)"
    i = k % 9
    base = k - i
    if i <= 2 and (base + i + 3) in r_kinds:
        return 1, "筋"
    if i >= 6 and (base + i - 3) in r_kinds:
        return 1, "筋"
    if 3 <= i <= 5 and (base + i - 3) in r_kinds and (base + i + 3) in r_kinds:
        return 1, "筋(両筋)"
    if i in (0, 8):
        return 3, "無筋(端牌)"
    if i in (1, 7):
        return 3, "無筋(2/8)"
    return 4, "無筋(中張牌)"


def _visible_other(ctx):
    """河・副露・ドラ表示牌から見える枚数（自分の手牌は含まない）

    rivers は鳴かれた牌が除かれ、その牌は melds 側で数えるので二重計上にはならない。
    """
    vis = [0] * 34
    for p in range(4):
        for t in ctx["rivers"][p]:
            vis[int(t) // 4] += 1
        for m in ctx["melds"][p]:
            for t in m["all_tiles"]:
                vis[int(t) // 4] += 1
    for t in ctx["dora_ind"]:
        vis[int(t) // 4] += 1
    return vis


def _ukeire(c13, n_meld, remain):
    """13枚形 c13 のシャンテンを進める牌の (残り枚数合計, 牌種リスト) を返す。

    牌種リストは牌種番号(0-33)の昇順（萬子→筒子→索子→字牌）。
    """
    s = _shanten(c13, n_meld)
    total = 0
    kinds = []
    for kk in range(34):
        if remain[kk] <= 0:
            continue
        c13[kk] += 1
        if _shanten(c13, n_meld) < s:
            total += remain[kk]
            kinds.append(kk)
        c13[kk] -= 1
    return total, kinds


def _fmt_ukeire(total, kinds):
    """「9枚(3p,4p,5p)」形式の文字列にする。牌種が無ければ「0枚」。"""
    if not kinds:
        return f"{total}枚"
    return f"{total}枚(" + ",".join(_kind_name(x) for x in kinds) + ")"


# =====================================================================
# 順位・オーラスを踏まえた押し引きの方針（東風戦 / 半荘戦で基準を変える）
#
#   順位を意識する度合い(pressure)
#     半荘戦: 東場=0 / 南1・南2=1 / 南3(準オーラス)=2 / 南4以降(オーラス)=3
#     東風戦: 東1=0   / 東2=1      / 東3(準オーラス)=2 / 東4以降(オーラス)=3
#   → 東風戦は局数が少なく挽回の機会が限られるため、半荘戦より早く順位を意識する。
#
#   方針(posture): push2(押し強め) / push(押し寄り) / neutral / fold(降り寄り) / fold2(逃げ切り)
# =====================================================================
def _need_label(need, is_oya):
    """順位を1つ上げるのに必要な和了点が、どのくらいの手に当たるかの目安ラベル。"""
    m = 12000 if is_oya else 8000  # 満貫
    if need <= 0:
        return "供託・本場分だけで届く"
    if need < m / 2:
        return "軽い手でも届く"
    if need <= m:
        return "満貫前後"
    if need <= m * 1.5:
        return "跳満級"
    if need <= m * 2:
        return "倍満級"
    if need <= m * 3:
        return "三倍満級"
    return "役満級"


_POSTURE_TEXT = {
    "push2": "順位を上げるには和了が必須に近く、多少危険でも押す局面",
    "push": "和了で順位アップを狙える点差で、押し寄りの局面",
    "neutral": "順位面では押し引きのどちらにも大きく傾いていない",
    "fold": "順位（リード・下位との差）を守りたく、放銃回避を優先する降り寄りの局面",
    "fold2": "大きなリードがあり、無理をせず逃げ切りたい局面",
}


def situation_posture(ctx):
    """点数・順位・局面（オーラス等）・東風戦/半荘戦の違いから、押し引きの基本方針を返す。

    戻り値: {"posture": "push2"|"push"|"neutral"|"fold"|"fold2"|"none",
             "pressure": 0-3, "stage": str, "lines": [説明文...]}
    ctx に点数などが無い場合は None。
    """
    if "scores" not in ctx or "kyoku_index" not in ctx:
        return None

    game = ctx.get("game")
    is_hanchan = game["is_hanchan"] if game else True
    game_name = game["name"] if game else "半荘戦(種別不明のため仮定)"
    k = ctx["kyoku_index"]
    last = 7 if is_hanchan else 3  # オーラスの局番号(0始まり)
    label = ctx.get("kyoku_label", "")

    if k > last:
        pressure, stage = 3, "延長戦"
    elif k == last:
        pressure, stage = 3, "オーラス"
    elif k == last - 1:
        pressure, stage = 2, "準オーラス"
    elif (is_hanchan and k >= 4) or (not is_hanchan and k >= 1):
        pressure, stage = 1, ""
    else:
        pressure, stage = 0, ""

    # 順位を意識する段階ではない局面
    if pressure == 0:
        if is_hanchan:
            text = "東場は順位よりも手牌の価値・放銃回避を優先する局面（順位による押し引きの補正なし）"
        else:
            text = "東風戦の序盤で、まだ順位を意識する段階ではない（順位による押し引きの補正なし）"
        return {"posture": "none", "pressure": 0, "stage": stage,
                "lines": [f"局面: {game_name} {label}。{text}"]}

    p = ctx["player"]
    scores, ranks = ctx["scores"], ctx["ranks"]
    rank = ranks[p]
    order = sorted(range(4), key=lambda q: ranks[q])  # 1位..4位の席
    me = scores[p]
    up = scores[order[rank - 2]] - me if rank > 1 else None    # 1つ上の順位との差
    down = me - scores[order[rank]] if rank < 4 else None      # 1つ下の順位との差
    is_oya = bool(ctx.get("is_oya", False))
    m = 12000 if is_oya else 8000                              # 満貫の点数
    bonus = ctx.get("kyotaku", 0) * 1000 + ctx.get("honba", 0) * 300  # 和了者が得る供託・本場

    lines = []
    head = f"局面: {game_name} {label}" + (f"（{stage}）" if stage else "") + f"、{rank}位"
    if rank == 1:
        head += f"（2位と{down}点差）"
    elif rank == 4:
        head += f"（3位まで{up}点差）"
    else:
        head += f"（{rank - 1}位まで{up}点差・{rank + 1}位と{down}点差）"
    lines.append(head)

    # 順位を1つ上げるのに必要な和了点
    need_eff = None
    if rank > 1:
        need_eff = max(max(up, 100) - bonus, 0)
        if pressure >= 2:
            txt = f"順位を1つ上げるには和了点{need_eff}点以上が必要（{_need_label(need_eff, is_oya)}）"
            if bonus:
                txt += f"。供託・本場の{bonus}点分は差し引き済み"
            lines.append(txt)

    # --- 押しの強さ / 降りの強さ ---
    push = fold = 0
    if pressure >= 2:
        if rank == 4:
            push += 2  # ラス目は放銃しても着順は下がらない
        if rank > 1:
            if need_eff <= m:
                push += 2      # 満貫以内で届く
            elif need_eff <= m * 2:
                push += 1      # 倍満以内で届く
            if is_oya:
                push += 1      # 親番は連荘も狙える
            if pressure == 3 and push > 0:
                push += 1      # オーラスは和了の価値が最大
    lead_limit = {1: 24000, 2: 16000, 3: 12000}[pressure]  # 「逃げ切り」とみなすリード
    if rank == 1:
        if down >= lead_limit:
            fold += 3 if pressure >= 2 else 1
        elif pressure >= 2 and down >= lead_limit / 2:
            fold += 1
    elif pressure >= 2 and rank < 4 and down <= 8000:
        fold += 1  # 下位に迫られており、放銃で順位が落ちる距離

    net = push - fold
    if net >= 3:
        posture = "push2"
    elif net >= 1:
        posture = "push"
    elif net <= -3:
        posture = "fold2"
    elif net <= -1:
        posture = "fold"
    else:
        posture = "neutral"
    lines.append(_POSTURE_TEXT[posture])

    # --- 補足 ---
    if rank == 4 and pressure >= 2:
        extra = "ラス目は放銃しても着順は下がらない"
        if me < m:
            extra += "が、持ち点が少なく満貫級の放銃は飛び(0点未満)につながりうる"
        lines.append(extra)
    if rank == 1 and pressure >= 2 and down < 8000:
        lines.append("僅差のトップ: 放銃や親の連荘で順位が入れ替わりやすい")

    return {"posture": posture, "pressure": pressure, "stage": stage, "lines": lines}


def _posture_reasons(sit):
    """situation_posture の説明行を (カテゴリ, 文章, 重要度) にする。見出し行は重要度を低くする。"""
    return [
        ("押し引き", line, PRI_POSTURE_HEAD if i == 0 else PRI_POSTURE_BODY)
        for i, line in enumerate(sit["lines"])
    ]


def _analyze_discard_full(ctx):
    """打牌1回分を分析し、全ての理由（重要度つき）を含む {"verdict", "reasons", ...} を返す。

    reasons は (カテゴリ, 文章, 重要度) のリスト。絞り込みは analyze_discard() で行う。
    """
    p = ctx["player"]
    tile = int(ctx["tile"])
    k = tile // 4
    hand = [int(t) for t in ctx["hand"]]
    n_meld = len(ctx["melds"][p])
    drawn = ctx["drawn"]
    reach = ctx["reach"]
    reasons = []  # (カテゴリ, 文章, 重要度)

    def add(cat, text, pri):
        reasons.append((cat, text, pri))

    counts14 = ids_to_counts(hand)
    vis_other = _visible_other(ctx)
    # 現物判定に使う捨て牌履歴（鳴かれた牌を含む）。無ければ表示用の河で代用する。
    discards = ctx.get("discards", ctx["rivers"])

    # --- 全候補のシャンテン（どの牌を切ったら何シャンテンか）
    after_by_kind = {}
    for kk in range(34):
        if counts14[kk]:
            c = list(counts14)
            c[kk] -= 1
            after_by_kind[kk] = _shanten(c, n_meld)
    best = min(after_by_kind.values())
    after = after_by_kind[k]

    # --- 直前(ツモ前)のシャンテン
    prev = None
    if drawn is not None:
        cp = list(counts14)
        cp[int(drawn) // 4] -= 1
        prev = _shanten(cp, n_meld)

    # --- 受け入れ（最善シャンテンになる候補だけ）: kk -> (枚数, 牌種リスト)
    ukeire = {}
    for kk, s in after_by_kind.items():
        if s != best:
            continue
        c = list(counts14)
        c[kk] -= 1
        remain = [4 - vis_other[x] - c[x] - (1 if x == kk else 0) for x in range(34)]
        ukeire[kk] = _ukeire(c, n_meld, remain)
    top_uke = max((u[0] for u in ukeire.values()), default=0)
    is_top_uke = (after == best and ukeire[k][0] == top_uke)

    tsumogiri = drawn is not None and int(drawn) == tile
    rs = [R for R in range(4) if R != p and reach[R]]
    sit = situation_posture(ctx)  # 順位・オーラスを踏まえた押し引きの方針（ctxに場況が無ければNone）

    # ===== 状況 =====
    # リーチ後の自動ツモ切り
    if reach[p] and not ctx["declaring"]:
        add("状況", "リーチ中のため自動ツモ切り（打牌の意思なし）", PRI_AUTO_TSUMOGIRI)
        return {"verdict": "リーチ後の自動ツモ切り", "reasons": reasons,
                "shanten_before": prev, "shanten_after": after}

    # リーチ宣言牌
    if ctx["declaring"]:
        wait = ukeire.get(k, (0, []))
        add("状況", f"リーチ宣言牌。待ちは{_fmt_ukeire(*wait)}（見えている牌から計算）", PRI_REACH_WAIT)
        if sit and sit["pressure"] >= 2:
            reasons.extend(_posture_reasons(sit))
        return {"verdict": "リーチ宣言", "reasons": reasons,
                "shanten_before": prev, "shanten_after": after}

    if tsumogiri:
        add("状況", "ツモ切り", PRI_TSUMOGIRI)
    elif drawn is not None:
        add("状況", "手出し", PRI_TSUMOGIRI)
    else:
        add("状況", "副露直後の打牌", PRI_TSUMOGIRI)

    # ===== 攻撃（シャンテン推移・受け入れ）=====
    if prev is not None:
        if after < prev:
            add("攻撃", f"シャンテンが進んだ（{shanten_label(prev)} → {shanten_label(after)}）", PRI_SHANTEN_UP)
        elif after == prev:
            add("攻撃", f"シャンテン維持（{shanten_label(after)}のまま）", PRI_SHANTEN_KEEP)
        else:
            add("攻撃", f"シャンテンが後退（{shanten_label(prev)} → {shanten_label(after)}）", PRI_SHANTEN_BACK)
    if after == best:
        if is_top_uke:
            add("攻撃", f"受け入れ最大の打牌（{_fmt_ukeire(*ukeire[k])}）= 牌効率どおり", PRI_UKEIRE_TOP)
        else:
            alts = [kk for kk, u in ukeire.items() if u[0] == top_uke]
            alt_s = "・".join(
                f"{_kind_name(x)}切り{_fmt_ukeire(*ukeire[x])}" for x in alts[:3]
            )
            add(
                "攻撃",
                f"シャンテンは最善だが受け入れ最大ではない（{_fmt_ukeire(*ukeire[k])} / 最大は{alt_s}）"
                "→ 打点・好形・安全度などを優先した可能性",
                PRI_UKEIRE_LOSS,
            )
    else:
        add(
            "攻撃",
            f"シャンテン数が最善ではない切り（最善は{shanten_label(best)}、実際は{shanten_label(after)}）"
            "→ 守備・打点・染め手や役牌狙いなど牌効率以外の理由",
            PRI_NOT_BEST,
        )

    # ===== 順位・オーラスを踏まえた押し引き =====
    if sit:
        reasons.extend(_posture_reasons(sit))

    # ===== 守備 / 押し =====
    verdict = None
    if rs:
        levels = {}
        labels = {}
        for kk in after_by_kind:
            ls = [_danger(kk, R, discards, ctx["passed"], vis_other, counts14) for R in rs]
            levels[kk] = max(l for l, _ in ls)
            labels[kk] = ls
        lv = levels[k]
        min_lv = min(levels.values())
        who_s = "・".join(f"P{R}" for R in rs)
        detail = " / ".join(f"P{R}:{lab}" for R, (_, lab) in zip(rs, labels[k]))
        add("守備", f"リーチ者 {who_s} に対する安全度: {detail}", PRI_SAFETY)

        if lv == 0:
            if after == best and is_top_uke:
                verdict = "現物だが牌効率でも最善手 → 降りとは断定できない"
            else:
                verdict = "降り（リーチ者の現物を切っている）"
        elif lv == 1:
            verdict = "守備寄り（筋・ほぼ安全な牌を選んでいる）"
        elif lv == 2:
            verdict = "字牌切り（比較的安全な牌で手を進めている）"
        else:
            if after <= 1 or (prev is not None and after < prev):
                verdict = "押し（危険牌を切って勝負している）"
            else:
                verdict = "危険牌を押している（手が整っていないので降りきれていない/読み違いの可能性）"

        # 押し引きの方針（順位・オーラス）と実際の打牌の安全度を突き合わせる
        if sit and sit["posture"] != "none":
            post = sit["posture"]
            if post in ("push", "push2") and lv >= 3:
                add(
                    "押し引き",
                    "順位的に和了が欲しい局面のため、リーチ者に対しても危険牌を押した可能性",
                    PRI_POSTURE_CLASH,
                )
            elif post in ("push", "push2") and lv == 0 and not is_top_uke:
                add(
                    "押し引き",
                    "順位的には押したい局面だが現物を切って降りている"
                    " → 手が遠い、または打点が足りないと判断した可能性",
                    PRI_POSTURE_CLASH,
                )
            elif post in ("fold", "fold2") and lv >= 3:
                add(
                    "押し引き",
                    "順位を守りたい局面なのに危険牌を切っている"
                    " → 手がかなり整っている、またはリスクを低く見ている可能性",
                    PRI_POSTURE_CLASH,
                )
            elif post in ("fold", "fold2") and lv <= 1 and "降りとは断定できない" not in verdict:
                verdict += "（順位を守るための降り）"

        if lv > min_lv:
            safer = [kk for kk, l in levels.items() if l == min_lv]
            add(
                "押し",
                f"より安全な牌（{'・'.join(_kind_name(x) for x in safer[:3])}）が手にあったが選んでいない",
                PRI_NOT_SAFEST,
            )
        elif lv == min_lv and lv > 0:
            add("守備", "手牌の中で最も安全な牌を選んでいる", PRI_SAFEST_IN_HAND)
        if lv == 0 and min_lv == 0 and after > best:
            add("守備", "シャンテンを後退させてでも現物を選んでいる = ベタオリ傾向", PRI_BETAORI)

    # ===== 形・牌種 =====
    # ドラ・赤
    dora_kinds = {dora_tile_id(i) // 4 for i in ctx["dora_ind"]}
    if k in dora_kinds:
        add("形", "ドラを切っている → 手が進んでいる（勝負手）か、完全に降りている可能性", PRI_DORA)
    if tile in (16, 52, 88):
        add("形", "赤5を切っている → テンパイ・イーシャンテンなど手が整っているか、降りている可能性", PRI_AKA)

    # 字牌・端牌
    if _is_honor(k):
        yakuhai = {31, 32, 33, 27 + ctx["bakaze"], 27 + ctx["jikaze"]}
        if k in yakuhai:
            add("形", f"役牌（{HONOR_NAMES[k - 27]}）を切っている → 重なり待ちを見ていない/他に好形がある", PRI_YAKUHAI)
        else:
            add("形", f"オタ風・不要字牌（{HONOR_NAMES[k - 27]}）の整理", PRI_OTAKAZE)
    elif _is_terminal(k) and counts14[k] == 1 and ctx["junme"] <= 8:
        add("形", "序盤の孤立した端牌の整理（効率重視）", PRI_TERMINAL)

    # 七対子・国士
    if n_meld == 0:
        reg = _regular(counts14, 0)
        chi = _chiitoitsu(counts14)
        kok = _kokushi(counts14)
        if chi < reg and chi <= kok:
            if counts14[k] == 1:
                add("形", "七対子寄りの手牌で、孤立牌（対子にならない牌）を切っている", PRI_SPECIAL_HAND)
            else:
                add("形", "七対子寄りの手牌（一般形より七対子の方がシャンテンが低い）", PRI_SPECIAL_HAND)
        if kok < reg and kok < chi:
            add("形", "国士無双寄りの手牌", PRI_SPECIAL_HAND)

    if verdict is None:
        if after == best and (prev is None or after <= prev):
            verdict = "手を進める/維持する効率的な打牌（攻め）"
        elif after > best:
            verdict = "牌効率以外の理由（打点・形・守備・染め手など）で効率落ち"
        else:
            verdict = "手を維持する打牌"
        if prev is not None and after < prev:
            verdict = "手を進めた（シャンテン前進）"
    return {"verdict": verdict, "reasons": reasons,
            "shanten_before": prev, "shanten_after": after}


def analyze_discard(ctx, limit=MAX_REASONS, per_cat=2):
    """打牌1回分を分析し、重要な理由を上位 limit 件に絞った {"verdict", "reasons", ...} を返す。

    reasons は (カテゴリ, 文章) のリスト（print_explanation でそのまま表示できる形）。
    """
    result = _analyze_discard_full(ctx)
    result["reasons"] = select_top_reasons(result["reasons"], limit, per_cat)
    return result


def format_situation(ctx):
    """ctx から場況（局・本場・供託・親・山の残り・点数・順位・他家の副露）の表示行を作る。"""
    if "scores" not in ctx:
        return []
    p = ctx["player"]
    lines = [
        f"  場況: {game_label(ctx.get('game'))} {ctx['kyoku_label']} {ctx['honba']}本場 供託{ctx['kyotaku']}本"
        f" / 親 P{ctx['oya']} / 山の残り {ctx['wall_left']}枚"
    ]
    parts = []
    for q in range(4):
        tags = [f"{ctx['ranks'][q]}位"]
        if q == ctx["oya"]:
            tags.append("親")
        if q == p:
            tags.append("打牌者")
        parts.append(f"P{q} {ctx['scores'][q]}({'・'.join(tags)})")
    lines.append("  点数: " + " / ".join(parts))
    melds_txt = [
        f"P{q} {format_melds(ms)}" for q, ms in ctx["others_melds"].items() if ms
    ]
    if melds_txt:
        lines.append("  他家の副露: " + " / ".join(melds_txt))
    return lines


def print_explanation(ctx, result):
    p = ctx["player"]
    print("-" * 75)
    print(f"【打牌理由の推定】 P{p} が {parse_tile(ctx['tile'])} を切った理由")
    print(f"  推定: {result['verdict']}")
    for cat, text in result["reasons"]:
        print(f"   [{cat}] {text}")
    for line in format_situation(ctx):
        print(line)
    print(
        f"  ※ ルールベースの推定です（重要度の高い理由を上位{MAX_REASONS}件まで表示。"
        "点数・順位・局面は押し引きに反映済み。他家の副露は場況として表示のみで未反映）"
    )
    print("-" * 75 + "\n")


def build_discard_context(
    state, player, tile, game, target_bakaze, target_kyoku, target_junme,
):
    """打牌の直前の盤面(GameState)から、analyze_discard に渡す ctx を組み立てる。

    state は、まだその打牌を反映していない（ツモ牌が手牌に入った状態の）盤面。
    """
    calc_kyoku = calc_kyoku_index(target_bakaze, target_kyoku)
    oya = calc_kyoku % 4
    jikaze = (player - oya) % 4
    bakaze = 0 if calc_kyoku < 4 else 1
    return {
        "player": player, "tile": tile,
        "hand": list(state.hands[player]),  # 打牌前（ツモ牌を含む）
        "drawn": state.draws[player],
        "melds": state.melds, "rivers": state.rivers,
        "discards": state.discards,         # 鳴かれた牌も含む打牌履歴（現物判定用）
        "reach": dict(state.reach), "declaring": player in state.declaring,
        "passed": state.passed, "dora_ind": list(state.dora),
        "bakaze": bakaze, "jikaze": jikaze,
        "junme": target_junme,
        # --- 場況 ---
        "game": game,                         # 対局種別(半荘戦/東風戦など)。不明なら None
        "kyoku_index": calc_kyoku,            # 局番号(0=東1局 .. 7=南4局)
        "kyoku_label": f"{target_bakaze}{target_kyoku}局",
        "honba": state.honba,                 # 本場数
        "kyotaku": state.kyotaku,             # 供託(リーチ棒)の本数
        "oya": oya,                           # 親のプレイヤー番号
        "is_oya": player == oya,              # 打牌者が親か
        "jikazes": {q: (q - oya) % 4 for q in range(4)},  # 全員の自風(0=東..3=北)
        "scores": dict(state.scores),         # 全員の現在の点数(点)
        "ranks": calc_ranks(state.scores),    # 全員の現在の順位(1位=1)
        "wall_left": WALL_LIVE_AT_START - state.wall_draws,  # 山の残りツモ枚数
        "others_melds": {                     # 他家の副露
            q: list(state.melds[q]) for q in range(4) if q != player
        },
    }


def explain_discard(
    root, target_bakaze="東", target_kyoku=1, target_honba=0,
    target_junme=1, target_player=3, show=True,
):
    """指定した局・本場・巡目・プレイヤーの打牌を、打牌直前の状態まで再生して理由を推定する。

    巡目は「target_player 自身の第N打目」。
    """
    calc_kyoku = calc_kyoku_index(target_bakaze, target_kyoku)
    game = parse_game_type(root)  # 東風戦/半荘戦の判定に使う（<GO>が無ければ None）

    state = GameState()
    in_target = False

    for elem in list(root):
        tag = elem.tag

        if tag == "INIT":
            kyoku_num, honba_num = parse_init_seed(elem)
            if kyoku_num == calc_kyoku and honba_num == target_honba:
                in_target = True
                state.start_kyoku(elem)
            else:
                if in_target:
                    break
                in_target = False
            continue

        if not in_target:
            continue

        if tag in ("AGARI", "RYUUKYOKU"):
            break

        # 対象の打牌なら、打牌を反映する「前」の盤面で理由を推定する
        # （この時点では discard_count は「これまでの打牌数」なので +1 が今回の巡目）
        dahai = parse_dahai_tag(tag)
        if (
            dahai
            and dahai[0] == target_player
            and state.discard_count[target_player] + 1 == target_junme
        ):
            player, tile = dahai
            ctx = build_discard_context(
                state, player, tile, game,
                target_bakaze, target_kyoku, target_junme,
            )
            result = analyze_discard(ctx)
            if show:
                print_explanation(ctx, result)
            return result

        state.apply_event(elem)

    if show:
        print("⚠️ 指定した巡目・プレイヤーの打牌が見つかりませんでした（その巡目までに局が終了した可能性）")
    return None


class MahjongGameStateAnalyzer:
    """牌譜XML(root)を受け取り、指定した局・巡目・プレイヤーの盤面状態を復元・解析するクラス"""

    def __init__(self, xml_root):
        self.root = xml_root
        self.game = parse_game_type(xml_root)  # 半荘戦 / 東風戦 など

    def get_state(
        self, target_bakaze="東", target_kyoku=1, target_honba=0, target_junme=1, target_player=3
    ):
        """
        指定された 局・本場・巡目・プレイヤー の打牌直後の盤面状態を取得する
        target_player: 0 (P0), 1 (P1), 2 (P2), 3 (P3)
        巡目は「target_player 自身の第N打目」。
        """
        calc_kyoku_num = calc_kyoku_index(target_bakaze, target_kyoku)

        in_target_kyoku = False
        found_target_kyoku = False  # 局・本場が見つかったかのフラグ

        state = GameState()
        last_action = "局開始"

        children = list(self.root)
        for idx, elem in enumerate(children):
            tag = elem.tag

            if tag == "INIT":
                kyoku_num, honba_num = parse_init_seed(elem)

                if kyoku_num == calc_kyoku_num and honba_num == target_honba:
                    in_target_kyoku = True
                    found_target_kyoku = True
                    state.start_kyoku(elem)
                    last_action = "配牌完了"
                else:
                    if in_target_kyoku:
                        break
                    in_target_kyoku = False
                continue

            if not in_target_kyoku:
                continue

            if tag in ("AGARI", "RYUUKYOKU"):
                ura = None
                dora = state.dora
                if tag == "AGARI":
                    # ダブロン・トリプルロンは連続する AGARI タグをまとめて取得
                    agari = collect_agari(children, idx)
                    apply_agari_tiles(state.hands, agari)
                    deltas = calc_deltas([a["sc"] for a in agari])
                    dora, ura = agari_dora(agari, state.dora)  # 和了時のドラ・裏ドラ
                else:
                    agari = None
                    deltas = calc_deltas([elem.attrib.get("sc", "")])
                after = apply_deltas(state.scores, deltas)
                return self._build_snapshot(
                    target_bakaze,
                    target_kyoku,
                    target_honba,
                    state.discard_count[target_player],
                    state.hands,
                    state.melds,
                    state.rivers,
                    f"局終了 ({tag})",
                    reach=state.reach,
                    agari=agari,
                    scores=after,
                    deltas=deltas,
                    dora=dora,
                    ura=ura,
                )

            event = state.apply_event(elem)
            if event is None:
                continue

            kind = event["kind"]
            if kind == "tsumo":
                last_action = f"P{event['player']} ツモ [{parse_tile(event['tile'])}]"
            elif kind == "dahai":
                player = event["player"]
                last_action = f"P{player} 打牌 [{parse_tile(event['tile'])}]"

                # 指定したプレイヤーの第N打目が終わった瞬間でスナップショットを返す
                # （打牌を反映した後なので discard_count がそのまま巡目）
                if player == target_player and state.discard_count[player] == target_junme:
                    return self._build_snapshot(
                        target_bakaze,
                        target_kyoku,
                        target_honba,
                        target_junme,
                        state.hands,
                        state.melds,
                        state.rivers,
                        last_action,
                        reach=state.reach,
                        scores=state.scores,
                        dora=state.dora,
                        draws=draws_for(state.draws, player),
                    )
            elif kind == "reach_declared":
                last_action = f"P{event['who']} リーチ宣言"
            elif kind == "naki":
                last_action = (
                    f"P{event['who']} 副露 [{event['decoded']['type']}]{naki_target_info(event)}"
                )

        # 対象の局・本場が一度も出現しなかった場合
        if not found_target_kyoku:
            raise ValueError(f"指定された局・本場 ({target_bakaze}{target_kyoku}局 {target_honba}本場) はこの牌譜に存在しません。")

        return self._build_snapshot(
            target_bakaze,
            target_kyoku,
            target_honba,
            state.discard_count[target_player],
            state.hands,
            state.melds,
            state.rivers,
            last_action,
            reach=state.reach,
            scores=state.scores,
            dora=state.dora,
        )

    def _build_snapshot(
        self, bakaze, kyoku, honba, junme, hands, melds, rivers, last_action,
        reach=None, agari=None, scores=None, deltas=None, dora=None, ura=None,
        draws=None,
    ):
        reach = reach or {p: False for p in range(4)}
        parsed_hands = {
            p: [parse_tile(t) for t in hands[p]] for p in range(4)
        }
        parsed_rivers = {
            p: [parse_tile(t) for t in rivers[p]] for p in range(4)
        }
        parsed_melds = {
            p: [
                {
                    "type": m["type"],
                    "tiles": [parse_tile(t) for t in m["all_tiles"]],
                    "from_who": m["from_who"],
                }
                for m in melds[p]
            ]
            for p in range(4)
        }

        return {
            "game": self.game,
            "game_label": game_label(self.game),
            "bakaze": bakaze,
            "kyoku": kyoku,
            "honba": honba,
            "junme": junme,
            "last_action": last_action,
            "hands": parsed_hands,
            "melds": parsed_melds,
            "rivers": parsed_rivers,
            "raw_hands": hands,
            "raw_melds": melds,
            "raw_rivers": rivers,
            "reach": dict(reach),
            "agari": agari,
            "scores": dict(scores) if scores is not None else None,
            "score_delta": dict(deltas) if deltas is not None else None,  # 局終了時のみ
            "dora": list(dora) if dora else [],   # ドラ表示牌ID
            "ura": list(ura) if ura else None,    # 裏ドラ表示牌ID（リーチ和了時のみ）
            # 直近のツモ牌ID（手牌に残っているものだけ。ツモ切りなら None）
            "drawn": {
                p: (draws[p] if draws and draws.get(p) in hands[p] else None)
                for p in range(4)
            },
            "shanten": {
                p: calc_shanten(hands[p], num_melds=len(melds[p])) for p in range(4)
            },
        }

    def print_snapshot(self, snapshot):
        print(
            f"\n==================== {snapshot['game_label']} | {snapshot['bakaze']}{snapshot['kyoku']}局 {snapshot['honba']}本場 | 第{snapshot['junme']}巡目 盤面 ===================="
        )
        for line in dora_lines(snapshot.get("dora"), snapshot.get("ura")):
            print(line)
        print(f"直前のアクション: {snapshot['last_action']}")
        if snapshot.get("agari"):
            for a in snapshot["agari"]:
                print(f"和了: {a['text']}")
        print("-" * 75)

        for p in range(4):
            hand_str = format_hand(
                p, snapshot["raw_hands"][p], snapshot.get("agari"),
                (snapshot.get("drawn") or {}).get(p),
            )
            river_str = " ".join(snapshot["rivers"][p])
            meld_str = format_melds(snapshot["raw_melds"][p])
            print(f"P{p} | 手牌 [{len(snapshot['hands'][p]):2d}枚]: {hand_str}")
            print(f"   | 副露       : {meld_str}")
            print(f"   | 捨て牌     : {river_str}")
            if snapshot.get("scores") is not None:
                d = snapshot["score_delta"][p] if snapshot.get("score_delta") else None
                print(f"   | 点数       : {format_score(snapshot['scores'][p], d)}")
            print(
                f"   | シャンテン : {shanten_label(snapshot['shanten'][p])}{reach_mark(snapshot['reach'][p])}{agari_mark(p, snapshot.get('agari'))}"
            )
        print("=" * 75 + "\n")


if __name__ == "__main__":
    # テスト用の手牌（例：三色同順と一盃口が近い手牌）
    # 2m,3m,4m, 2p,3p, 2s,3s,4s, 5s,5s,6s,7s, 東
    test_counts = [0] * 34
    for idx in [1, 2, 3,  10, 11,  19, 20, 21, 22, 22, 23, 24, 27]:
        test_counts[idx] += 1

    print("一盃口・二盃口・三色 不足枚数:", calc_yaku_lacks(test_counts))
    print("染め手・役満 不足枚数:", calc_flush_and_yakuman_lacks(test_counts))
    
    exit(0)

if __name__ == "__main__":
    zip_path = "/Users/sin/Downloads/mjlog_pf4-20_n30.zip"

    if len(sys.argv) > 1:
        zip_path = sys.argv[1]

    filename, xmlroot = mjlog_zip_reader(zip_path)
    analyzer = MahjongGameStateAnalyzer(xmlroot)

    print("\n" + "=" * 50)
    print(" 🎯 天鳳牌譜 インタラクティブ・ビューア（終了するには 'q' を入力）")
    print(f" 対局種別: {game_label(analyzer.game)}")
    print("=" * 50)

    while True:
        bakaze_input = input("\n場風を入力してください (0: 東, 1: 南, q: 終了) [デフォルト: 0]: ").strip()

        # 終了判定
        if bakaze_input.lower() in ["q", "exit", "quit"]:
            print("ビューアを終了します")
            break

        bakaze = "南" if bakaze_input == "1" else "東"

        try:
            kyoku_str = input("何局目を入力してください (1-4) [デフォルト: 1]: ").strip()
            kyoku = int(kyoku_str) if kyoku_str else 1

            honba_str = input("本場数を入力してください [デフォルト: 0]: ").strip()
            honba = int(honba_str) if honba_str else 0

            junme_str = input("巡目（そのプレイヤー自身の第N打目）を入力してください [デフォルト: 1]: ").strip()
            junme = int(junme_str) if junme_str else 1

            player_str = input("プレイヤー番号を入力してください (0-3) [デフォルト: 3]: ").strip()
            player = int(player_str) if player_str else 3

            # 状態を取得して表示
            state = analyzer.get_state(
                target_bakaze=bakaze,
                target_kyoku=kyoku,
                target_honba=honba,
                target_junme=junme,
                target_player=player
            )
            analyzer.print_snapshot(state)

            # 打牌理由の推定（指定プレイヤーの指定巡目の打牌）
            explain_discard(
                xmlroot,
                target_bakaze=bakaze,
                target_kyoku=kyoku,
                target_honba=honba,
                target_junme=junme,
                target_player=player,
            )

        except ValueError as e:
            # 存在しない局・本場や、数値変換エラーをキャッチして表示
            print(f"⚠️ エラー: {e}")
            print("もう一度正しい条件を入力してください。")
            continue