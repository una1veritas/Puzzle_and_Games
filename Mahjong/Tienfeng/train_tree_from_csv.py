#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
train_tree_from_csv.py
export_features_csv.py が出力したCSV（reason 列を手で記入したもの）を読み込み、
C4.5決定木（build_c45_tree）で学習して、ルールと正解率を表示する。

【準備】
  同じフォルダに、C4.5のコード（build_c45_tree / print_tree を含むファイル）を c45_tree.py という名前で置く。
  別の名前にしている場合は --tree-module にファイル名（.py を除く）を指定する。

【使い方】
  python train_tree_from_csv.py features.csv
  python train_tree_from_csv.py features.csv --max-depth 3 --min-samples-split 8
  python train_tree_from_csv.py features.csv --sweep                       # 深さごとの正解率を比べる
  python train_tree_from_csv.py features.csv --exclude-labels 判断不能      # このラベルの行は使わない
  python train_tree_from_csv.py features.csv --confidence 高,中             # 確信度が高・中の行だけ使う
  python train_tree_from_csv.py features.csv --drop gap_up,is_dora          # 特徴量から外す
  python train_tree_from_csv.py features.csv --features shanten_after,safety,riichi_cnt   # 使う特徴量を指定
  python train_tree_from_csv.py features.csv --out tree.txt                # 木とレポートをファイルにも保存
  python train_tree_from_csv.py features.csv --repeat 20                   # 分け方を20通り(seed, seed+1, ...)試して平均を見る
  python train_tree_from_csv.py features.csv --repeat 20 --sweep           # 深さ1〜6それぞれで、同じことをする

【何をするか】
  1. CSVを読む。reason が空の行（まだラベルを付けていない行）は使わない。
  2. 特徴量を連続値(continuous)と離散値(discrete)に変換する。
  3. 行をランダムに「学習用」と「評価用」に分け、学習用だけで木を作る。
  4. 評価用の正解率を出す。比較のため、常に最多のラベルを答えた場合の正解率も出す。

【--repeat（分け方を変えて何度も評価する）】
  評価用が数十件だと、1回の分け方で正解率が大きくぶれる。--repeat N を付けると、
  seed, seed+1, ... の N 通りで「学習用/評価用の分け」→「学習」→「評価」を繰り返し、
  評価用の正解率の平均・ばらつき、基準(最多ラベルを答える)に勝った回数、
  全回をまとめたラベルごとの正解率と混同行列を出す。決定木の表示はしない。

【正解率の見方】
  ・評価用の正解率が、最多ラベルを答えるだけの正解率より十分に高ければ、木が何か学べている。
  ・学習用が高くて評価用が低いときは丸暗記（過学習）。--max-depth を小さく、--min-samples-split を大きくする。
"""
import argparse
import contextlib
import csv
import importlib
import io
import random
import sys
from collections import Counter

# 既定で使う特徴量（export_features_csv.py の列名）と、その型
DEFAULT_SCHEMA = {
    "shanten_after": "continuous",
    "shanten_diff": "continuous",
    "shanten_loss": "continuous",
    "riichi_cnt": "continuous",
    "meld2_cnt": "continuous",
    "tiles_left": "continuous",
    "kyoku_left": "continuous",
    "rank": "continuous",
    "gap_up": "continuous",
    "is_dealer": "discrete",
    "safety": "continuous",
    "ukeire_gap": "continuous",
    "is_dora": "discrete",
}
# 選べる特徴量の型（--features / --drop で使える列）
KNOWN_TYPES = dict(DEFAULT_SCHEMA)
KNOWN_TYPES.update({
    "gap_down": "continuous",
    "hand_dora": "continuous",
    "tile_kind": "discrete",
    "iso_honor_cnt": "continuous",
})
# 既定の特徴量に加えるが、CSVにその列があるときだけ使う（古いCSVでも動くように）
OPTIONAL_DEFAULTS = {"iso_honor_cnt": "continuous"}

TARGET = "reason"


# =====================================================================
# 読み込み
# =====================================================================
def load_rows(path, schema, confidence_keep, exclude_labels):
    """CSVを読み、学習に使える行だけを (records, 除外の内訳) で返す。"""
    records = []
    skipped = Counter()
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        missing = [c for c in list(schema) + [TARGET] if c not in (reader.fieldnames or [])]
        if missing:
            sys.exit(f"CSVに次の列がありません: {', '.join(missing)}")
        for row in reader:
            label = (row.get(TARGET) or "").strip()
            if not label:
                skipped["ラベル未記入"] += 1
                continue
            if label in exclude_labels:
                skipped["除外ラベル"] += 1
                continue
            if confidence_keep is not None and (row.get("confidence") or "").strip() not in confidence_keep:
                skipped["確信度が対象外"] += 1
                continue

            rec = {}
            ok = True
            for col, ftype in schema.items():
                raw = (row.get(col) or "").strip()
                if raw == "":
                    ok = False   # 特徴量が空欄（副露直後の shanten_diff など）
                    break
                if ftype == "continuous":
                    try:
                        rec[col] = float(raw)
                    except ValueError:
                        ok = False
                        break
                else:
                    rec[col] = raw
            if not ok:
                skipped["特徴量が空欄・不正"] += 1
                continue
            rec[TARGET] = label
            records.append(rec)
    return records, skipped


# =====================================================================
# 予測と評価（c45_tree.py には予測関数が無いので、ここで用意する）
# =====================================================================
def predict(node, rec):
    """木をたどって予測ラベルを返す。学習時に無かった値に当たったら、そこまでの多数決を返す。"""
    while node.branches:
        v = rec[node.attribute]
        if node.is_continuous:
            key = (f"<= {node.threshold:.2f}" if v <= node.threshold
                   else f"> {node.threshold:.2f}")
        else:
            key = f"== {v}"
        if key not in node.branches:
            return node.prediction
        node = node.branches[key]
    return node.prediction


def accuracy(node, records):
    if not records:
        return float("nan")
    hit = sum(1 for r in records if predict(node, r) == r[TARGET])
    return hit / len(records)


def split_records(records, test_ratio, seed):
    rows = list(records)
    random.Random(seed).shuffle(rows)
    n_test = max(1, int(round(len(rows) * test_ratio)))
    return rows[n_test:], rows[:n_test]   # 学習用, 評価用


def confusion_matrix_text(node, records):
    labels = sorted({r[TARGET] for r in records} | {predict(node, r) for r in records})
    table = {t: Counter() for t in labels}
    for r in records:
        table[r[TARGET]][predict(node, r)] += 1
    short = {lab: f"{i}" for i, lab in enumerate(labels)}
    lines = ["（行=正解のラベル / 列=木の予測。番号は下の凡例）"]
    lines.append("      " + " ".join(f"{short[l]:>4}" for l in labels) + "   | 件数 正解率")
    for t in labels:
        total = sum(table[t].values())
        rate = (table[t][t] / total) if total else float("nan")
        cells = " ".join(f"{table[t][p]:>4}" for p in labels)
        lines.append(f"  [{short[t]:>2}] {cells}   | {total:>4} {rate:>6.1%}" if total else
                     f"  [{short[t]:>2}] {cells}   | {total:>4}      -")
    lines.append("  凡例: " + " / ".join(f"[{short[l]}]{l}" for l in labels))
    return "\n".join(lines)


def mean_sd(xs):
    m = sum(xs) / len(xs)
    sd = (sum((x - m) ** 2 for x in xs) / len(xs)) ** 0.5
    return m, sd


def run_repeat(records, schema, build_c45_tree, args, out, buf):
    """seed を変えて何度も 分割→学習→評価 し、評価用の正解率の平均とばらつきを出す。"""
    depths = list(range(1, 7)) if args.sweep else [args.max_depth]
    seeds = [args.seed + k for k in range(args.repeat)]
    out(f"\n=== {args.repeat}通りの分け方で評価（seed {seeds[0]}〜{seeds[-1]}, 評価用の割合 {args.test_ratio}）===")
    out("  深さ | 学習用(平均) | 評価用(平均 ± ばらつき) | 基準(平均) | 基準に勝った回数")
    pooled = {}   # 深さ -> (正解ラベル, 予測) のリスト
    for d in depths:
        tr_acc, te_acc, base, wins = [], [], [], 0
        pairs = []
        for sd in seeds:
            train, test = split_records(records, args.test_ratio, sd)
            maj = Counter(r[TARGET] for r in train).most_common(1)[0][0]
            b = sum(1 for r in test if r[TARGET] == maj) / len(test)
            tree = build_c45_tree(train, schema, TARGET, max_depth=d,
                                  min_samples_split=args.min_samples_split)
            a_te = accuracy(tree, test)
            tr_acc.append(accuracy(tree, train))
            te_acc.append(a_te)
            base.append(b)
            wins += a_te > b
            pairs += [(r[TARGET], predict(tree, r)) for r in test]
        pooled[d] = pairs
        m, sdv = mean_sd(te_acc)
        mark = "  ←本番" if d == args.max_depth and args.sweep else ""
        out(f"  {d:>3}  | {mean_sd(tr_acc)[0]:>10.1%}   | {m:>8.1%} ± {sdv:>5.1%}        |"
            f" {mean_sd(base)[0]:>8.1%}  | {wins:>3}/{len(seeds)}{mark}")
    out("  ※ 平均が基準より高く、勝った回数が多いほど、偶然ではなく学べている可能性が高い。")
    out("  ※ ばらつきが大きいときは、データを増やすまで結論を出さない。")

    d = args.max_depth if args.max_depth in pooled else depths[-1]
    pairs = pooled[d]
    labels = sorted({t for t, _ in pairs} | {p for _, p in pairs})
    table = {t: Counter() for t in labels}
    for t, p in pairs:
        table[t][p] += 1
    out(f"\n=== ラベルごとの正解率（深さ {d}、{len(seeds)}回分の評価用をまとめたもの）===")
    out("  ラベル           | 件数(延べ) | 正解率 | 一番多く間違えた答え")
    for t in sorted(labels, key=lambda l: -sum(table[l].values())):
        total = sum(table[t].values())
        if not total:
            continue
        wrong = Counter({p: n for p, n in table[t].items() if p != t})
        top = (f"{wrong.most_common(1)[0][0]}（{wrong.most_common(1)[0][1]}）" if wrong else "-")
        out(f"  {t:<14} | {total:>8}   | {table[t][t] / total:>5.1%} | {top}")
    short = {lab: f"{i}" for i, lab in enumerate(labels)}
    out(f"\n=== 混同行列（深さ {d}、全回まとめ。行=正解 / 列=予測）===")
    out("      " + " ".join(f"{short[l]:>5}" for l in labels))
    for t in labels:
        out(f"  [{short[t]:>2}] " + " ".join(f"{table[t][p]:>5}" for p in labels))
    out("  凡例: " + " / ".join(f"[{short[l]}]{l}" for l in labels))

    text = buf.getvalue()
    print(text, end="")
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"\n✅ {args.out} に保存しました")


# =====================================================================
# メイン
# =====================================================================
def main():
    ap = argparse.ArgumentParser(description="特徴量CSVからC4.5決定木を学習して評価する")
    ap.add_argument("csv_path", help="export_features_csv.py の出力CSV（reason 列を記入済み）")
    ap.add_argument("--tree-module", default="c45_tree",
                    help="build_c45_tree を含むPythonファイル名（.py を除く。既定: c45_tree）")
    ap.add_argument("--features", default=None, help="使う特徴量をカンマ区切りで指定（既定の一覧を置き換える）")
    ap.add_argument("--drop", default=None, help="既定の特徴量から外す列をカンマ区切りで指定")
    ap.add_argument("--exclude-labels", default="", help="使わないラベルをカンマ区切りで指定（例: 判断不能）")
    ap.add_argument("--confidence", default=None, help="使う確信度をカンマ区切りで指定（例: 高,中）")
    ap.add_argument("--max-depth", type=int, default=4, help="木の最大の深さ（既定: 4）")
    ap.add_argument("--min-samples-split", type=int, default=10,
                    help="この件数未満のグループは、それ以上分けない（既定: 10）")
    ap.add_argument("--test-ratio", type=float, default=0.2, help="評価用に分ける割合（既定: 0.2）")
    ap.add_argument("--seed", type=int, default=0, help="分け方の種（既定: 0）")
    ap.add_argument("--repeat", type=int, default=1,
                    help="分け方を変えて N 回評価し、平均とばらつきを出す（seed, seed+1, ... を使う。既定: 1）")
    ap.add_argument("--sweep", action="store_true", help="深さを1〜6に変えて、正解率を比べる")
    ap.add_argument("--out", default=None, help="結果をこのファイルにも保存する")
    args = ap.parse_args()

    # --- 決定木のコードを読み込む
    try:
        tree_mod = importlib.import_module(args.tree_module)
        build_c45_tree = tree_mod.build_c45_tree
        print_tree = tree_mod.print_tree
    except ImportError:
        sys.exit(f"{args.tree_module}.py が見つかりません。C4.5のコードを同じフォルダに置いてください"
                 "（別名なら --tree-module で指定）。")

    # --- 使う特徴量を決める
    if args.features:
        names = [s.strip() for s in args.features.split(",") if s.strip()]
    else:
        names = list(DEFAULT_SCHEMA)
        with open(args.csv_path, newline="", encoding="utf-8-sig") as f:
            header = next(csv.reader(f), [])
        names += [c for c in OPTIONAL_DEFAULTS if c in header]
    if args.drop:
        drop = {s.strip() for s in args.drop.split(",")}
        names = [n for n in names if n not in drop]
    unknown = [n for n in names if n not in KNOWN_TYPES]
    if unknown:
        sys.exit(f"未対応の特徴量です: {', '.join(unknown)}（使える列: {', '.join(KNOWN_TYPES)}）")
    if not names:
        sys.exit("使う特徴量がありません。")
    schema = {n: KNOWN_TYPES[n] for n in names}

    exclude_labels = {s.strip() for s in args.exclude_labels.split(",") if s.strip()}
    confidence_keep = ({s.strip() for s in args.confidence.split(",")} if args.confidence else None)

    records, skipped = load_rows(args.csv_path, schema, confidence_keep, exclude_labels)

    buf = io.StringIO()   # 画面とファイルの両方に出すため、いったんためる
    def out(*a):
        print(*a, file=buf)

    out(f"使う特徴量 ({len(schema)}個): {', '.join(schema)}")
    out(f"学習に使える行: {len(records)} 件"
        + (f"（除外: " + " / ".join(f"{k} {v}件" for k, v in skipped.items()) + "）" if skipped else ""))
    if len(records) < 30:
        print(buf.getvalue(), end="")
        sys.exit("使える行が少なすぎます（30件未満）。ラベルを増やしてから実行してください。")

    label_counts = Counter(r[TARGET] for r in records)
    out("ラベルの内訳: " + " / ".join(f"{l} {n}件" for l, n in label_counts.most_common()))
    rare = [l for l, n in label_counts.items() if n < 5]
    if rare:
        out(f"⚠️ 5件未満のラベル: {', '.join(rare)}（学習用・評価用に分けると、ほとんど当たらなくなります）")

    if args.repeat > 1:
        run_repeat(records, schema, build_c45_tree, args, out, buf)
        return

    train, test = split_records(records, args.test_ratio, args.seed)
    majority_label, _ = Counter(r[TARGET] for r in train).most_common(1)[0]
    baseline = sum(1 for r in test if r[TARGET] == majority_label) / len(test)
    out(f"学習用 {len(train)} 件 / 評価用 {len(test)} 件（seed={args.seed}）")
    out(f"基準: 常に「{majority_label}」と答えたときの評価用の正解率 = {baseline:.1%}")

    def build(depth):
        return build_c45_tree(
            train, schema, TARGET,
            max_depth=depth, min_samples_split=args.min_samples_split,
        )

    # --- 深さごとの比較
    if args.sweep:
        out("\n=== 深さごとの正解率 ===")
        out("  深さ | 学習用  | 評価用")
        for d in range(1, 7):
            t = build(d)
            out(f"  {d:>3}  | {accuracy(t, train):>6.1%} | {accuracy(t, test):>6.1%}")
        out("  ※ 学習用だけが上がって評価用が上がらなくなったら、その深さは丸暗記です。")

    # --- 本番の木
    tree = build(args.max_depth)
    out(f"\n=== 決定木 (max_depth={args.max_depth}, min_samples_split={args.min_samples_split}) ===")
    tree_buf = io.StringIO()
    with contextlib.redirect_stdout(tree_buf):
        print_tree(tree)
    out(tree_buf.getvalue().rstrip())

    out("\n=== 正解率 ===")
    out(f"  学習用: {accuracy(tree, train):.1%}")
    out(f"  評価用: {accuracy(tree, test):.1%}   （基準 {baseline:.1%}）")
    out("\n=== 評価用の混同行列 ===")
    out(confusion_matrix_text(tree, test))

    text = buf.getvalue()
    print(text, end="")
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"\n✅ {args.out} に保存しました")


if __name__ == "__main__":
    main()