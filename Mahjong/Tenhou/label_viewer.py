#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
label_viewer.py
特徴量CSV（export_features_csv.py の出力）の打牌を1件ずつ盤面で表示し、
「なぜその牌を切ったか」のラベルと確信度を、その場でCSVに書き込む。

【準備】
  discard_reason.py と export_features_csv.py を、このスクリプトと同じフォルダに置く。

【使い方】
  python label_viewer.py features.csv 牌譜.zip
  python label_viewer.py features.csv '2023021002gm-00a9-0000-9acc6722&tw=0.mjlog'
  python label_viewer.py features.csv 牌譜フォルダ/ a.zip 'b.mjlog'
  python label_viewer.py features.csv 牌譜.zip --labels "ベタオリ,押し,回し打ち,牌効率"

  ※ ファイル名に & などの記号が含まれるとき（例: ...&tw=0.mjlog）は、必ず '...' で囲む。
  ※ 牌譜は、CSVを作ったとき（export_features_csv.py）に使ったものを指定する。
     CSVの game_file 列のファイル名と同じ牌譜を、指定した中から探して開く。

【操作】（ラベル> の入力）
  1〜N   ラベルを選ぶ。確信度は「高」になる            例: 2
  2m     確信度を指定する（h=高 / m=中 / l=低）        例: 2m  3l
  x      判断不能（あとで --exclude-labels 判断不能 で除外できる）
  s      あとで（スキップ。ほかを付け終えたあとに再表示される）
  k      今の記入のまま次へ（付け直しのとき。確信度もそのまま）
  b      1つ前に戻って付け直す
  r      盤面をもう一度表示する
  q      終了（記入は1件ごとに保存済みなので、いつやめてもよい）
  ※ 全角の数字でも入力できる。次に起動すると、未記入の行から再開する。

【表示について（ラベルが引っ張られないように）】
  ・打牌理由の推定や、特徴量の値は表示しない。シャンテン数も出さない。
  ・その打牌の「直前」までの盤面だけを見せる（その後の展開は見えない）。
  ・他家の手牌は、実際の対局で見えないので、既定では行ごと出さない（--show-all-hands で表示）。
  ・副露の行は、副露しているプレイヤーだけに出す。プレイヤーの間は1行あける。
  ・捨て牌は、鳴かれた牌も含めて切った順に全部出す。【5p】=リーチ宣言牌、(5p)=鳴かれた牌。
  ・副露は、鳴いた牌を [ ] で囲み、鳴いた相手を（P1[下家]から）のように出す。
  ・ドラ（ドラ表示牌の次の牌。赤5も同じ種類として扱う）は、黄色い背景で色を付ける。
    対象は、ドラの行・手牌・捨て牌・副露・切った牌。--color never で色なしにできる。
  ・打牌者は、見出しの「▶ 打牌者: Pn」・そのプレイヤーの行頭の「▶」と「◀ 打牌者」・最後の「▶ Pn が切った牌」を、緑の背景で目立たせる。
  ・リーチをしているプレイヤーの名前（P0 など）・点数の行の【リーチ】・そのリーチ宣言牌は、水色の背景で色を付ける。
    宣言牌がドラでもあるときは、【 】だけ水色にして、牌はドラの色にする。

【特定のラベルを付け直す】
  python label_viewer.py features.csv 牌譜.zip --relabel 回し打ち
  python label_viewer.py features.csv 牌譜.zip --relabel 回し打ち,ベタオリ
  python label_viewer.py features.csv 牌譜.zip --relabel all        # 記入済みの全行
    → そのラベルが付いている行だけを順に開く。番号を入力すれば上書きされ、
      k なら今の記入のまま次へ進む。b で戻る・s で後回しも同じように使える。
      終了時に「変更 / そのまま / 未確認」の件数を表示する。-o を付ければ別CSVに書ける。

【2回目のラベル付け（自分との一致度を見るとき）】
  python label_viewer.py features.csv 牌譜.zip --fresh -o second.csv
    → features.csv の reason / confidence を空にした second.csv を作り、そちらに記入する。
      元の features.csv は変更しない。時間を空けてから行うと、一致度の確認に使える。

【CSVへの書き込み】
  reason と confidence の2列だけを更新する（ほかの列はそのまま）。
  UTF-8（BOM付き）で保存する。ExcelでCSVを開いたままにしないこと（保存できなくなる）。
"""
import argparse
import csv
import os
import re
import sys
import tempfile
import unicodedata
from collections import Counter, deque

try:
    import discard_reason as dr
    import export_features_csv as ex
except ImportError as e:
    sys.exit(f"{e.name}.py が見つかりません。このスクリプトと同じフォルダに置いてください。")

if not hasattr(ex, "collect_sources"):
    sys.exit("export_features_csv.py が古い版です（単独mjlog・フォルダに対応する前の版）。\n"
             "最新の export_features_csv.py に置き換えてから、もう一度実行してください。")

# 既定のラベルと、その定義（選ぶときの基準として表示する）。
# 文面は決定したとおり。画面で読みやすいよう、区切りのよいところで行を分けている。
LABEL_DEFS = [
    ("押し返し", [
        "【脅威あり】危険牌を切る／和了を最優先して真っ直ぐ進める",
        "（仮に脅威が無かったとしても同じ牌を切っていると思う場合に選択）",
        "（残しておいた安牌を切る場合は３のベタオリを選択）",
    ]),
    ("回し打ち", [
        "【脅威あり】より安全な牌を切りつつ、和了を見る",
        "（安全のために脅威がなければ切らない牌を切ったが、手の形を残している）",
    ]),
    ("ベタオリ", [
        "【脅威あり】和了を諦めて安牌を切る（手の形を残すよりも安全重視）",
    ]),
    ("安牌確保の先切り", [
        "【平場】将来の危険牌を先に処理する／安牌を抱えるためにスリムに構える",
    ]),
    ("高打点狙い", [
        "【平場】受け入れ枚数を減らしてでも、手役・ドラ・打点上昇を重視する",
        "（テンパイ中の待ち替えやドラを増やす組み換えなども含む）",
    ]),
    ("和了速度優先", [
        "【平場】最も早く和了・テンパイに近づく通常の進行",
        "（テンパイ中の、打点を上げる目的のない待ちの変更や組み換えなども含む）",
    ]),
    ("その他", [
        "どれにも当てはまらない(差し込みなど)",
    ]),
    ("リーチ", [
        "【リーチ宣言牌】リーチを宣言する打牌には、状況に関わらずこれを選択する",
        "（木の学習では --exclude-labels リーチ で除外する）",
    ]),
]
LABEL_DEF_MAP = dict(LABEL_DEFS)
DEFAULT_LABELS = ",".join(name for name, _ in LABEL_DEFS)
UNSURE = "判断不能"
UNSURE_NOTE = "(理由が読み取れない)"

# ラベルを付けるときの共通の判断ルール（l で見直せる）
RULES = [
    "・打牌の直前までに盤面に見えるものすべてを判断材料として使ってよい",
    "・確信度: 高=迷わなかった / 中=2つで迷った / 低=ほぼ推測",
    "・【脅威あり】に関して、",
    "　a．脅威があると判断する条件は、リーチ又は2副露以上の相手がいる場面である",
    "　b．条件に当てはまる場面以外でも、ラベルを付ける人が危ないと判断した場面では",
    "　　選択しても良いものとする(終盤でのドラ切りをためらうなど)",
    "　c．条件に当てはまっても、明らかに脅威でない場合（たとえば、安手が見え見えの2副露）は、",
    "　　平場にしてよい",
    "　d．bやcに当てはまる場合など主観で脅威の有無を変更するときは、確信度を高にしない",
]
CONF_MAP = {"h": "高", "m": "中", "l": "低", "高": "高", "中": "中", "低": "低"}
REQUIRED = ["game_file", "kyoku", "honba", "junme", "player", "tile", "reason", "confidence"]

HELP = """\
  1〜N   ラベルを選ぶ（確信度は高）      例: 2
  2m     確信度を指定する（h=高 m=中 l=低）  例: 2m  3l
  x      判断不能
  s      あとで（スキップ。最後に再表示）
  k      今の記入のまま次へ（付け直しのとき。確信度もそのまま）
  b      1つ前に戻って付け直す
  r      盤面を再表示
  l      ラベル一覧
  q      終了（記入は1件ごとに保存済み）"""


# =====================================================================
# CSVの読み書き
# =====================================================================
def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    missing = [c for c in REQUIRED if c not in fields]
    if missing:
        sys.exit(f"CSVに次の列がありません: {', '.join(missing)}（export_features_csv.py の出力ですか？）")
    return fields, rows


def save_csv(path, fields, rows):
    """途中で止まっても元のファイルが壊れないよう、いったん別ファイルに書いてから置き換える。"""
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
    os.close(fd)
    try:
        with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


# =====================================================================
# 牌譜から該当の打牌を探す
# =====================================================================
def kyoku_num_from_label(text):
    """「東1局」→ 0、「南4局」→ 7。"""
    m = re.fullmatch(r"([東南西北])(\d)局", text.strip())
    if not m:
        raise ValueError(f"局の表記を読めません: {text}")
    return "東南西北".index(m.group(1)) * 4 + int(m.group(2)) - 1


def find_discard(root, row):
    """行が指す打牌を探し、(info, 打牌の直前の盤面 GameState, riichi_at) を返す。見つからなければ None。

    riichi_at : {プレイヤー: そのプレイヤーの何番目の打牌がリーチ宣言牌か(0始まり)}
    対象の局だけを再生するので、局が後ろの方でも速い。
    """
    kn = kyoku_num_from_label(row["kyoku"])
    honba, player, junme = int(row["honba"]), int(row["player"]), int(row["junme"])
    state = dr.GameState()
    in_target = False
    riichi_at = {}
    for elem in list(root):
        tag = elem.tag
        if tag == "INIT":
            if in_target:
                return None   # 対象の局が終わった（打牌が見つからなかった）
            seed_kn, seed_honba = dr.parse_init_seed(elem)
            if seed_kn == kn and seed_honba == honba:
                state.start_kyoku(elem)
                in_target = True
                riichi_at = {}
            continue
        if not in_target:
            continue
        if tag in ("AGARI", "RYUUKYOKU"):
            return None
        dahai = dr.parse_dahai_tag(tag)
        if dahai and dahai[0] == player and state.discard_count[player] + 1 == junme:
            info = {"player": player, "tile": dahai[1], "kyoku_num": kn,
                    "honba": honba, "junme": junme}
            return info, state, dict(riichi_at)   # state は進めない（打牌の直前の盤面）
        if tag == "REACH" and elem.attrib.get("step") == "1":
            who = int(elem.attrib["who"])
            riichi_at[who] = len(state.discards[who])   # 次に切る牌がリーチ宣言牌
        state.apply_event(elem)
    return None


# =====================================================================
# 盤面の表示
# =====================================================================
USE_COLOR = False   # main() が、--color の指定と、出力先が端末かどうかで決める
DORA_ON, DORA_OFF = "\033[30;43m", "\033[0m"   # ドラ: 黄色い背景＋黒い文字（暗い端末でも明るい端末でも読める）
RIICHI_ON = "\033[30;46m"                      # リーチ: 水色の背景＋黒い文字
ACTOR_ON = "\033[30;42m"                       # 打牌者: 緑の背景＋黒い文字


def paint(text):
    """ドラの色を付ける（色なしの設定なら、そのまま返す）。"""
    return f"{DORA_ON}{text}{DORA_OFF}" if USE_COLOR else text


def paint_riichi(text):
    """リーチ関係（リーチ者の名前・リーチ宣言牌）の色を付ける。"""
    return f"{RIICHI_ON}{text}{DORA_OFF}" if USE_COLOR else text


def paint_actor(text):
    """打牌者の目印の色を付ける。"""
    return f"{ACTOR_ON}{text}{DORA_OFF}" if USE_COLOR else text


def paint_if_dora(text, tile_id, dora_kinds):
    """牌 tile_id がドラ（牌の種類が dora_kinds に入っている）なら、text に色を付ける。赤5も同じ種類として扱う。"""
    return paint(text) if int(tile_id) // 4 in dora_kinds else text


def format_hand_colored(hand_ids, drawn, dora_kinds):
    """手牌の表示。ツモってきた牌は右端に離して置く。ドラには色を付ける。"""
    def tile(t):
        return paint_if_dora(dr.parse_tile(t), t, dora_kinds)

    if drawn is not None and drawn in hand_ids:
        rest = list(hand_ids)
        rest.remove(drawn)
        rest = dr.sort_tiles(rest)
        return " ".join(tile(t) for t in rest) + "    " + tile(drawn)
    return " ".join(tile(t) for t in hand_ids)


def format_dora_line(state):
    """「ドラ表示牌: 3p  (ドラ: 4p)」の行。ドラの牌に色を付ける。"""
    ind = " ".join(dr.parse_tile(t) for t in state.dora)
    act = " ".join(paint(dr.parse_tile(dr.dora_tile_id(t))) for t in state.dora)
    return f"ドラ表示牌: {ind}  (ドラ: {act})"


MELD_NAMES = {"CHII": "チー", "PON": "ポン", "MINKAN": "大明槓", "ANKAN": "暗槓", "KAKAN": "加槓"}
REL_NAMES = {1: "下家", 2: "対面", 3: "上家"}


def format_river(state, q, riichi_at, dora_kinds=frozenset()):
    """プレイヤー q の捨て牌を、切った順に全部出す。

    【5p】 = リーチ宣言牌 / (5p) = 他家に鳴かれた牌（表示用の河からは消えるが、現物の判断に使うので残す）
    """
    discards, shown = state.discards[q], state.rivers[q]
    out, j = [], 0
    for i, t in enumerate(discards):
        called = not (j < len(shown) and shown[j] == t)   # 河から消えている = 鳴かれた
        if not called:
            j += 1
        s = dr.parse_tile(t)
        if called:
            s = f"({s})"
        if riichi_at.get(q) == i:
            # リーチ宣言牌は水色。ドラでもあるときは、括弧だけ水色にして、牌はドラの色にする
            if int(t) // 4 in dora_kinds:
                out.append(paint_riichi("【") + paint(s) + paint_riichi("】"))
            else:
                out.append(paint_riichi(f"【{s}】"))
        else:
            out.append(paint_if_dora(s, t, dora_kinds))
    return " ".join(out)


def format_meld_list(q, meld_list, dora_kinds=frozenset()):
    """プレイヤー q の副露を、鳴いた牌と鳴いた相手つきで出す。 例: ポン 7m [7m] 7m（P1[下家]から）"""
    if not meld_list:
        return "なし"
    parts = []
    for m in meld_list:
        called = m.get("called_tile")
        tiles = " ".join(
            paint_if_dora(
                f"[{dr.parse_tile(t)}]" if (called is not None and t == called) else dr.parse_tile(t),
                t, dora_kinds,
            )
            for t in m["all_tiles"]
        )
        text = f"{MELD_NAMES.get(m['type'], m['type'])} {tiles}"
        fw = m.get("from_who")
        if m["type"] != "ANKAN" and fw is not None and fw != q:
            rel = REL_NAMES.get((fw - q) % 4)
            who = f"P{fw}" + (f"[{rel}]" if rel else "")
            text += f"（{who}からポン→加槓）" if m["type"] == "KAKAN" else f"（{who}から）"
        parts.append(text)
    return " / ".join(parts)


def show_board(info, state, game, row, progress, show_all_hands, riichi_at):
    p = info["player"]
    dora_kinds = {dr.dora_tile_id(i) // 4 for i in state.dora}   # ドラの牌の種類（赤5も同じ種類）
    oya = state.kyoku_num % 4
    tile = info["tile"]
    drawn = state.draws[p]

    print("\n" + "=" * 72)
    print(f"{progress}")
    print(f"{dr.game_label(game)} | {row['kyoku']} {row['honba']}本場   (牌譜: {row['game_file']})")
    print(paint_actor(f" ▶ 打牌者: P{p} ") + f"  第{row['junme']}打目"
          + (" （親）" if p == oya else " （子）"))
    if state.dora:
        print(format_dora_line(state))
    print(f"親: P{oya} / 山の残り: {dr.WALL_LIVE_AT_START - state.wall_draws}枚 / 供託: {state.kyotaku}本")
    print("-" * 72)

    for q in range(4):
        if q > 0:
            print()   # プレイヤーの間は1行あける
        tag_s = (" [親]" if q == oya else "")
        if q == p:
            tag_s += "  " + paint_actor(" ◀ 打牌者 ")
        name = paint_riichi(f"P{q}") if state.reach[q] else f"P{q}"   # リーチ者の名前は水色
        reach_s = ("  " + paint_riichi("【リーチ】")) if state.reach[q] else ""   # 点数の行の【リーチ】も水色
        print(("▶ " if q == p else "  ") + f"{name}{tag_s} | 点数 {state.scores[q]}{reach_s}")
        if q == p or show_all_hands:
            hand_str = format_hand_colored(
                state.hands[q], state.draws[q] if q == p else None, dora_kinds)
            print(f"      手牌 [{len(state.hands[q]):2d}枚]: {hand_str}")
        # 他家の手牌は見えないので、行ごと出さない。副露も、あるプレイヤーだけ出す。
        if state.melds[q]:
            print(f"      副露  : {format_meld_list(q, state.melds[q], dora_kinds)}")
        print(f"      捨て牌: {format_river(state, q, riichi_at, dora_kinds)}")

    how = []
    if p in state.declaring:
        how.append("リーチ宣言牌")
    if drawn is None:
        how.append("副露直後の打牌")
    elif drawn == tile:
        how.append("ツモ切り")
    else:
        how.append("手出し")
    print("-" * 72)
    print("凡例: 捨て牌の" + paint_riichi("【 】=リーチ宣言牌")
          + " / ( )=鳴かれた牌 / 副露の[ ]=鳴いた牌"
          + (" / " + paint("色付き=ドラ") if USE_COLOR else ""))
    print(paint_actor(f" ▶ P{p} ") + f" が切った牌: 《{paint_if_dora(dr.parse_tile(tile), tile, dora_kinds)}》  ({' / '.join(how)})")
    if drawn is not None:
        print("  （手牌の右端に離して置いた牌が、ツモってきた牌）")


# =====================================================================
# 入力の解釈
# =====================================================================
def parse_command(text, n_labels):
    """入力を ("label", 番号, 確信度) / ("unsure",) / ("skip",) ... に直す。分からなければ None。"""
    t = unicodedata.normalize("NFKC", text).strip().lower()
    simple = {
        "q": "quit", "quit": "quit", "exit": "quit",
        "b": "back", "s": "skip", "r": "redraw", "l": "labels",
        "x": "unsure", "k": "keep", "?": "help", "h": "help", "help": "help",
    }
    if t in simple:
        return (simple[t],)
    m = re.fullmatch(r"(\d+)\s*([hml高中低]?)", t)
    if m and 1 <= int(m.group(1)) <= n_labels:
        return ("label", int(m.group(1)) - 1, CONF_MAP.get(m.group(2), "高"))
    return None


def print_labels(labels):
    """ラベル一覧を、定義つきで表示する（--labels で自分の名前を指定した場合は、名前だけ）。"""
    print("ラベル:")
    for i, l in enumerate(labels):
        print(f"  [{i + 1}] {l}")
        for line in LABEL_DEF_MAP.get(l, []):
            print(f"        {line}")
    print(f"  [x] {UNSURE}{UNSURE_NOTE}")
    print("\n【判断のルール】")
    for line in RULES:
        print(f"  {line}")


# =====================================================================
# メイン
# =====================================================================
def main():
    global USE_COLOR
    ap = argparse.ArgumentParser(description="特徴量CSVの打牌を盤面で見ながら、ラベルを記入する")
    ap.add_argument("csv_path", help="export_features_csv.py の出力CSV")
    ap.add_argument("sources", nargs="+",
                    help="牌譜: zip / 単独のmjlogファイル / フォルダ（複数可。記号を含む名前は '...' で囲む）")
    ap.add_argument("--labels", default=DEFAULT_LABELS,
                    help=f"ラベルの一覧（カンマ区切り。既定: {DEFAULT_LABELS}）")
    ap.add_argument("-o", "--output", default=None,
                    help="記入先のCSV（既定: 元のCSVを直接更新）。すでにあれば、その続きから再開する")
    ap.add_argument("--fresh", action="store_true",
                    help="-o と一緒に使う。reason / confidence を空にした新しいCSVを作って記入する")
    ap.add_argument("--relabel", default=None, metavar="ラベル名[,ラベル名...]",
                    help="すでに記入済みの行のうち、このラベルの行だけを順に開いて付け直す"
                         "（カンマ区切り。all なら記入済みの全行）。判断不能 も指定できる")
    ap.add_argument("--show-all-hands", action="store_true", help="他家の手牌も表示する")
    ap.add_argument("--color", choices=["auto", "always", "never"], default="auto",
                    help="ドラの色付け（既定 auto: 端末なら色を付ける。環境変数 NO_COLOR があれば付けない）")
    args = ap.parse_args()
    USE_COLOR = args.color == "always" or (
        args.color == "auto" and sys.stdout.isatty() and not os.environ.get("NO_COLOR"))

    labels = [s.strip() for s in args.labels.split(",") if s.strip()]
    if not labels or len(labels) != len(set(labels)):
        sys.exit("--labels が空か、同じ名前が重複しています。")
    if UNSURE in labels:
        sys.exit(f"「{UNSURE}」は x で入力するので、--labels には入れないでください。")
    if args.fresh and not args.output:
        sys.exit("--fresh は -o（記入先のCSV）と一緒に指定してください。元のCSVを空にしないための決まりです。")

    # --- 記入先のCSVを決める（すでにあれば、その続きから）
    work_path = args.output or args.csv_path
    if os.path.exists(work_path):
        fields, rows = read_csv(work_path)
        if work_path != args.csv_path:
            print(f"既存の {work_path} の続きから再開します。")
    else:
        fields, rows = read_csv(args.csv_path)
        if args.fresh:
            for r in rows:
                r["reason"], r["confidence"] = "", ""
        save_csv(work_path, fields, rows)
        print(f"{work_path} を作りました。")

    # --- 牌譜の場所
    try:
        sources = dict(ex.collect_sources(args.sources))
    except FileNotFoundError as e:
        sys.exit(str(e))
    missing = sorted({r["game_file"] for r in rows} - set(sources))
    if missing:
        print(f"⚠️ 次の牌譜が指定した中に無いので、これらの行は飛ばします: {', '.join(missing)}")

    relabel = None
    originals = {}   # 付け直しモード: 行番号 -> (開始時の reason, confidence)
    if args.relabel is not None:
        relabel = {s.strip() for s in args.relabel.split(",") if s.strip()}
        have = Counter(r["reason"].strip() for r in rows if r["reason"].strip())
        if "all" in relabel:
            target = lambda r: bool(r["reason"].strip())
        else:
            target = lambda r: r["reason"].strip() in relabel
        queue = deque(i for i, r in enumerate(rows)
                      if target(r) and r["game_file"] in sources)
        for i in queue:
            originals[i] = (rows[i]["reason"], rows[i]["confidence"])
        if not queue:
            print("該当する行がありません。CSVにあるラベル: "
                  + (" / ".join(f"{l} {n}件" for l, n in have.most_common()) or "なし"))
            return
        print(f"\n【付け直しモード】対象 {len(queue)} 件（{args.relabel}）。"
              "今の記入のままにするなら k、付け直すなら番号。? でヘルプ、q で終了。")
    else:
        queue = deque(
            i for i, r in enumerate(rows)
            if not r["reason"].strip() and r["game_file"] in sources
        )
        if not queue:
            print("記入する行がありません（すべて記入済み、または牌譜が見つかりません）。")
            return
        print(f"\n未記入 {len(queue)} 件 / 全 {len(rows)} 件。? でヘルプ、q で終了。")
    print_labels(labels)

    cache = {}   # 牌譜名 -> (game, root)。直近の数ゲームだけ覚えておく
    history = []
    checked = set()   # 付け直しモードで、見終えた行

    def load_game(name):
        if name not in cache:
            root = ex.decode_mjlog(sources[name]())
            cache[name] = (dr.parse_game_type(root), root)
            while len(cache) > 3:
                cache.pop(next(iter(cache)))
        return cache[name]

    def summary():
        counts = Counter(r["reason"] for r in rows if r["reason"].strip())
        done = sum(counts.values())
        print(f"\n記入済み {done}/{len(rows)} 件: "
              + (" / ".join(f"{l} {n}" for l, n in counts.most_common()) or "なし"))
        print(f"保存先: {work_path}")
        if relabel is not None and originals:
            changed = sum(1 for i, o in originals.items()
                          if (rows[i]["reason"], rows[i]["confidence"]) != o)
            kept = sum(1 for i in checked if (rows[i]["reason"], rows[i]["confidence"]) == originals[i])
            print(f"付け直し: 対象 {len(originals)} 件 / 変更 {changed} 件 / "
                  f"そのまま確認済み {kept} 件 / 未確認 {len(originals) - len(checked)} 件")

    while queue:
        idx = queue[0]
        row = rows[idx]
        try:
            game, root = load_game(row["game_file"])
            found = find_discard(root, row)
        except (ValueError, KeyError, OSError) as e:
            print(f"⚠️ {row['game_file']} を読めないので飛ばします: {e}")
            queue.popleft()
            continue
        if found is None:
            print(f"⚠️ 該当の打牌が牌譜に見つかりません（{row['game_file']} {row['kyoku']} "
                  f"{row['honba']}本場 P{row['player']} 第{row['junme']}打目）。飛ばします。")
            queue.popleft()
            continue
        info, state, riichi_at = found
        if dr.parse_tile(info["tile"]) != row["tile"]:
            print(f"⚠️ CSVの牌（{row['tile']}）と牌譜の牌（{dr.parse_tile(info['tile'])}）が違います。"
                  "別の牌譜を指定していないか確認してください。")

        done = sum(1 for r in rows if r["reason"].strip())
        progress = f"[記入済み {done}/{len(rows)}  残り {len(queue)}件]"
        if relabel is not None:
            progress = f"[付け直し 残り {len(queue)}件]"
        if row["reason"].strip():
            progress += f"  ※現在の記入: {row['reason']}({row['confidence'] or '-'})"
        show_board(info, state, game, row, progress, args.show_all_hands, riichi_at)

        while True:
            try:
                text = input("ラベル> ")
            except (EOFError, KeyboardInterrupt):
                text = "q"
            cmd = parse_command(text, len(labels))
            if cmd is None:
                print("？ 入力が分かりません。? でヘルプを見られます。")
                continue
            kind = cmd[0]
            if kind == "help":
                print(HELP)
                print_labels(labels)
                continue
            if kind == "labels":
                print_labels(labels)
                continue
            if kind == "redraw":
                show_board(info, state, game, row, progress, args.show_all_hands, riichi_at)
                continue
            if kind == "quit":
                summary()
                return
            if kind == "back":
                if not history:
                    print("これ以上戻れません。")
                    continue
                prev = history.pop()
                if prev in queue:
                    queue.remove(prev)
                queue.appendleft(prev)
                break
            if kind == "skip":
                queue.popleft()
                queue.append(idx)
                history.append(idx)
                break
            if kind == "keep":
                if not row["reason"].strip():
                    print("まだ記入がないので k は使えません。番号か x を入力してください。")
                    continue
                checked.add(idx)
                print(f"→ {row['reason']} のまま次へ")
                queue.popleft()
                history.append(idx)
                break
            if kind == "unsure":
                row["reason"], row["confidence"] = UNSURE, ""
            else:   # label
                row["reason"], row["confidence"] = labels[cmd[1]], cmd[2]
            save_csv(work_path, fields, rows)
            checked.add(idx)
            print(f"→ {row['reason']}" + (f"（確信度 {row['confidence']}）" if row["confidence"] else "")
                  + " を記録しました")
            queue.popleft()
            history.append(idx)
            break

    print("\n🎉 付け直しが終わりました。" if relabel is not None else "\n🎉 すべて記入しました。")
    summary()


if __name__ == "__main__":
    main()