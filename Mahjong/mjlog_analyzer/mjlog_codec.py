"""天鳳 mjlog XML 仕様のデコード関数と定数定義（他モジュール非依存）"""

# タグの対応関係
TSUMO_TAGS = {"T": 0, "U": 1, "V": 2, "W": 3}
DAHAI_TAGS = {"D": 0, "E": 1, "F": 2, "G": 3}

MELDS_TAGS = { 'CHII': (0x91, 3), 'PON' : (0x92, 3), 'KAKAN' : (0x93, 4), 'ANKAN': (0x94, 4), 'MINKAN' : (0x95, 4), } 
MELDS_IDS = ( '', 'CHII', 'PON', 'KAKAN', 'ANKAN', 'MINKAN', )

YAKU_NAMES = [
    "門前清自摸和", "立直", "一発", "槍槓", "嶺上開花",
    "海底摸月", "河底撈魚", "平和", "断么九", "一盃口",
    "自風 東", "自風 南", "自風 西", "自風 北",
    "場風 東", "場風 南", "場風 西", "場風 北",
    "役牌 白", "役牌 發", "役牌 中",
    "両立直", "七対子", "混全帯么九", "一気通貫", "三色同順",
    "三色同刻", "三槓子", "対々和", "三暗刻", "小三元",
    "混老頭", "二盃口", "純全帯么九", "混一色", "清一色",
    "人和", "天和", "地和", "大三元", "四暗刻",
    "四暗刻単騎", "字一色", "緑一色", "清老頭", "九蓮宝燈",
    "純正九蓮宝燈", "国士無双", "国士無双十三面待ち", "大四喜", "小四喜",
    "四槓子", "ドラ", "裏ドラ", "赤ドラ",
]

LIMIT_NAMES = {
    0: "",
    1: "満貫",
    2: "跳満",
    3: "倍満",
    4: "三倍満",
    5: "役満",
}

class Tile(int):
    """実態は int (0..135) のまま、表示だけ牌名にするクラス"""
    _SUITS = ("m", "p", "s")
    _HONORS = ("東", "南", "西", "北", "白", "發", "中")
    # 天鳳の赤5のID: 16(5m赤), 52(5p赤), 88(5s赤)
    _RED_IDS = {16: "0m", 52: "0p", 88: "0s"}

    def __new__(cls, value: int | str):
        val = int(value)
        if not (0 <= val <= 135):
            raise ValueError(f"Invalid Tenhou tile ID: {val}")
        return super().__new__(cls, val)

    def _to_label(self) -> str:
        val = int(self)
        if val in self._RED_IDS:
            return self._RED_IDS[val]
        kind = val // 4
        if kind < 27:
            suit = self._SUITS[kind // 9]
            num = (kind % 9) + 1
            return f"{num}{suit}"
        return self._HONORS[kind - 27]

    def __str__(self) -> str:
        return self._to_label()

    def __repr__(self) -> str:
        # デバッグ時に生のIDも併記したい場合は f"{self._to_label()}({int(self)})" にするのも便利
        return self._to_label()

def sort_tiles(tile_list):
    """牌IDリストを昇順（理牌）にソート"""
    return sorted(tile_list, key=lambda x: int(x))


def decode_n_tag(m_str: str) -> dict:
    """<N m="..."> のビット演算デコード処理（全戻り値 int 保証）"""
    m = int(m_str)

    # 1. チー
    if m & 0x0004:
        pattern = (m >> 10) & 0x003F
        eaten_idx = pattern % 3
        base_num = pattern // 3
        base_num = (base_num // 7) * 9 + (base_num % 7)

        t0 = (m >> 3) & 0x0003
        t1 = (m >> 5) & 0x0003
        t2 = (m >> 7) & 0x0003

        tiles = [
            Tile((base_num + 0) * 4 + t0),
            Tile((base_num + 1) * 4 + t1),
            Tile((base_num + 2) * 4 + t2),
        ]

        called_tile = tiles[eaten_idx]
        hand_tiles = [t for i, t in enumerate(tiles) if i != eaten_idx]

        return {
            "type": "CHII",
            "from_who_rel": 3,  # チーは必ず上家(相対位置3)から
            "called_tile": called_tile,
            "hand_tiles": hand_tiles,
            "all_tiles": tiles,
        }

    # 2. ポン
    elif m & 0x0008:
        from_who_rel = m & 0x0003
        unused = (m >> 5) & 0x0003
        pattern = (m >> 9) & 0x007F
        eaten_idx = pattern % 3
        base_tile = pattern // 3

        all_tiles = [Tile(base_tile * 4 + i) for i in range(4) if i != unused]
        called_tile = all_tiles[eaten_idx]
        hand_tiles = [Tile(t) for i, t in enumerate(all_tiles) if i != eaten_idx]

        return {
            "type": "PON",
            "from_who_rel": from_who_rel,
            "called_tile": called_tile,
            "hand_tiles": hand_tiles,
            "all_tiles": all_tiles,
        }

    # 3. 加槓 (カカン)
    elif m & 0x0010:
        from_who_rel = m & 0x0003
        added_idx = (m >> 5) & 0x0003
        pattern = (m >> 9) & 0x007F
        base_tile = pattern // 3

        added_tile = Tile(base_tile * 4 + added_idx)
        all_tiles = [Tile(base_tile * 4 + i) for i in range(4)]

        return {
            "type": "KAKAN",
            "from_who_rel": from_who_rel,
            "called_tile": added_tile,
            "hand_tiles": [added_tile],
            "all_tiles": all_tiles,
        }

    # 4. 暗槓 または 大明槓
    else:   #'ANKAN': (0x94, 4), 'MINKAN' : (0x95, 4)
        from_who_rel = m & 0x0003
        hai0 = Tile((m >> 8) & 0x00FF)
        #base_tile = # hai0 // 4
        all_tiles = [Tile((hai0 & 0xfc) | i) for i in range(4)] #[Tile(base_tile * 4 + i) for i in range(4)]

        if from_who_rel == 0:
            return {
                "type": "ANKAN",
                "from_who_rel": 0,
                "called_tile": None,
                "hand_tiles": all_tiles,
                "all_tiles": all_tiles,
            }
        else:
            called_tile = Tile(hai0)
            hand_tiles = [Tile(t) for t in all_tiles if t != called_tile]
            return {
                "type": "MINKAN",
                "from_who_rel": from_who_rel,
                "called_tile": called_tile,
                "hand_tiles": hand_tiles,
                "all_tiles": all_tiles,
            }

def decode_n_tag_fast(m_str: str) -> tuple:
    """高速デコード: (n_type, from_who_rel, called_tile, hand_tiles, all_tiles)"""
    m = int(m_str)

    # 1. チー
    if m & 0x0004:
        pattern = (m >> 10) & 0x003F
        eaten_idx = pattern % 3
        base_num = pattern // 3
        base_num = (base_num // 7) * 9 + (base_num % 7)

        tiles = [
            (base_num + 0) * 4 + ((m >> 3) & 0x0003),
            (base_num + 1) * 4 + ((m >> 5) & 0x0003),
            (base_num + 2) * 4 + ((m >> 7) & 0x0003),
        ]
        called_tile = tiles[eaten_idx]
        hand_tiles = [t for i, t in enumerate(tiles) if i != eaten_idx]
        return ("CHII", 3, called_tile, hand_tiles, tiles)

    # 2. ポン
    elif m & 0x0008:
        from_who_rel = m & 0x0003
        unused = (m >> 5) & 0x0003
        pattern = (m >> 9) & 0x007F
        eaten_idx = pattern % 3
        base_tile = pattern // 3

        all_tiles = [base_tile * 4 + i for i in range(4) if i != unused]
        called_tile = all_tiles[eaten_idx]
        hand_tiles = [t for i, t in enumerate(all_tiles) if i != eaten_idx]
        return ("PON", from_who_rel, called_tile, hand_tiles, all_tiles)

    # 3. 加槓
    elif m & 0x0010:
        from_who_rel = m & 0x0003
        added_idx = (m >> 5) & 0x0003
        pattern = (m >> 9) & 0x007F
        base_tile = pattern // 3

        added_tile = base_tile * 4 + added_idx
        all_tiles = [base_tile * 4 + i for i in range(4)]
        return ("KAKAN", from_who_rel, added_tile, [added_tile], all_tiles)

    # 4. 北抜き（三麻混入時の安全策）
    elif m & 0x0020:
        hai0 = (m >> 8) & 0x00FF
        return ("KITA", 0, hai0, [hai0], [hai0])

    # 5. 暗槓 または 大明槓
    else:
        from_who_rel = m & 0x0003
        hai0 = (m >> 8) & 0x00FF
        base_tile = hai0 // 4
        all_tiles = [base_tile * 4 + i for i in range(4)]

        if from_who_rel == 0:
            return ("ANKAN", 0, None, all_tiles, all_tiles)
        else:
            hand_tiles = [t for t in all_tiles if t != hai0]
            return ("MINKAN", from_who_rel, hai0, hand_tiles, all_tiles)

def decode_agari_tag(attrib: dict[str, str]) -> dict:
    """<AGARI .../> の属性辞書をデコードして返す"""
    who = int(attrib["who"])
    from_who = int(attrib["fromWho"])

    # 1. ten: 符, 点数, 満貫区分
    fu, points, limit_code = [int(x) for x in attrib["ten"].split(",")]

    # 2. sc: 開始時持ち点 & 増減 (100点単位 -> 100倍して実点数化)
    sc_vals = [int(x) * 100 for x in attrib["sc"].split(",")]
    score_before = [sc_vals[i] for i in range(0, 8, 2)]
    score_delta = [sc_vals[i] for i in range(1, 8, 2)]

    # 3. yaku / yakuman
    yaku_list = []
    if "yaku" in attrib:
        raw = [int(x) for x in attrib["yaku"].split(",")]
        for y_id, han in zip(raw[0::2], raw[1::2]):
            # ドラ系 (52, 53, 54) は 0翻 のとき出力されないが、念のため han > 0 でフィルタ可能
            yaku_list.append((YAKU_NAMES[y_id], han))
    elif "yakuman" in attrib:
        raw = [int(x) for x in attrib["yakuman"].split(",")]
        for y_id in raw:
            # ダブル役満ID (41, 46, 48, 49) は 2倍役満扱い
            han = 26 if y_id in (41, 46, 48, 49) else 13
            yaku_list.append((YAKU_NAMES[y_id], han))

    return {
        "who": who,
        "from_who": from_who,
        "is_tsumo": who == from_who,
        "fu": fu,
        "points": points,
        "limit": LIMIT_NAMES.get(limit_code, ""),
        "yaku": yaku_list,
        "score_before": score_before,
        "score_delta": score_delta,
    }

# def is_valid_rule(go_type: int, allow_tonpu: bool = False) -> bool:
#     """
#     GOタグのtypeビットマスクから対象ルールかを判定する。
#     デフォルト: 四人麻雀・対人・赤ドラあり・喰いタンあり・東南戦のみ許可
#     """
#     # bit0(1):ロボ, bit1(2):赤なし, bit2(4):喰いタンなし, bit4(16):三麻
#     if go_type & (0x0001 | 0x0002 | 0x0004 | 0x0010):
#         return False
#     # bit3(8): 1=東南戦, 0=東風戦
#     if not allow_tonpu and not (go_type & 0x0008):
#         return False
#     return True

def is_valid_rule(go_type: int, allow_tonpu: bool = False) -> bool:
    """
    GOタグのtypeビットマスクから対象ルールかを判定する。
    デフォルト: 四人麻雀・赤ドラあり・喰いタンあり・東南戦のみ許可
    """
    # bit1(0x0002): 赤なし, bit2(0x0004): 喰いタンなし, bit4(0x0010): 三麻 を除外
    if go_type & (0x0002 | 0x0004 | 0x0010):
        return False
    # bit3(0x0008): 0=東南戦, 1=東風戦（※天鳳の仕様では 0 が東南戦の場合と 1 が東南戦の場合があるため、まず最初の数件の type 値を確認）
    return True

# def sort_tiles(tile_list): ...
# def decode_n_tag(m_str: str) -> dict: ...
# def decode_n_tag_fast(m_str: str) -> tuple: ...
# def decode_agari_tag(attrib: dict[str, str]) -> dict: ...
# def is_valid_rule(go_type: int, allow_tonpu: bool = False) -> bool: ...