"""サブエージェントの使用頻度ログを集計し、推奨割合からの差を判定する。
  使い方: python3 tools/check_agent_usage.py [ログパス] [--min-calls N] [--tolerance points]
  目標: haiku 95% / sonnet 4% / opus 1%。その他(未指定・inherit など)は1件でも不合格。
  判定: 件数不足や無ログは保留で終了コード0、目標からの差が許容を超える、またはその他があれば 1、それ以外は 0。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TARGETS = {"haiku": 95.0, "sonnet": 4.0, "opus": 1.0}
# 判定に必要な最小件数と、目標からの許容差（ポイント）。拒否フックも同じ値を使う
MIN_CALLS = 20
TOLERANCE = 5.0
OTHER = "その他"
DEFAULT_LOG = Path(".claude") / "agent-usage.jsonl"
REPO_ROOT = Path(__file__).resolve().parent.parent


# {
#   "責務": {"bucket": "1件の model を目標の区分に振り分ける"},
#   "処理": ["文字列なら前後の空白を除き小文字にする", "haiku/sonnet/opus なら、その区分を返す", "それ以外や文字列でない値は「その他」にする"],
#   "引数": {"model": "ログの model の値（無い・不正なら None）"},
#   "戻り値": {"key": "haiku, sonnet, opus のいずれか、または「その他」"}
# }
def bucket(model):
    if isinstance(model, str):
        key = model.strip().lower()
        if key in TARGETS:
            return key
    return OTHER


# {
#   "責務": {"read_models": "ログファイルの各行から model を取り出す"},
#   "処理": ["ファイルが無ければ空の一覧を返す", "空行は読み飛ばす", "JSONとして読めない行は model 無しとして扱う"],
#   "引数": {"path": "ログファイルのパス"},
#   "戻り値": {"models": "各行の model の一覧"}
# }
def read_models(path):
    if not path.is_file():
        return []
    models = []
    with path.open(encoding="utf-8-sig", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                models.append(None)
                continue
            models.append(record.get("model") if isinstance(record, dict) else None)
    return models


# {
#   "責務": {"tally": "区分ごとの件数を数える"},
#   "処理": ["全区分を0件で初期化する", "各 model を区分に振り分けて加算する"],
#   "引数": {"models": "model の一覧"},
#   "戻り値": {"counts": "区分名から件数への辞書"}
# }
def tally(models):
    counts = {key: 0 for key in (*TARGETS, OTHER)}
    for model in models:
        counts[bucket(model)] += 1
    return counts


# {
#   "責務": {"evaluate": "件数から判定結果と終了コードを決める"},
#   "処理": ["総件数が0または最小件数未満なら保留で0を返す", "その他が1件以上なら不合格にする", "各区分の割合と目標の差が許容を超えれば不合格にする"],
#   "引数": {"counts": "区分ごとの件数", "min_calls": "判定に必要な最小件数", "tolerance": "許容する差（ポイント）"},
#   "戻り値": {"status": "判定の文言", "rc": "終了コード（0 または 1）"}
# }
def evaluate(counts, min_calls, tolerance):
    total = sum(counts.values())
    if total == 0 or total < min_calls:
        return "判定保留（件数不足）", 0
    failed = counts[OTHER] > 0
    for key, target in TARGETS.items():
        if abs(counts[key] / total * 100 - target) > tolerance:
            failed = True
    return ("不合格" if failed else "合格"), (1 if failed else 0)


# {
#   "責務": {"print_table": "件数・割合・目標・差の表を出力する"},
#   "処理": ["総件数を出す", "各区分の割合と目標との差を計算する", "表を標準出力に書く"],
#   "引数": {"counts": "区分ごとの件数"},
#   "戻り値": [],
#   "副作用": {"stdout": "表を書く"}
# }
def print_table(counts):
    total = sum(counts.values())
    print(f"総件数: {total}")
    print(f"{'区分':<8}{'件数':>6}{'割合(%)':>10}{'目標(%)':>10}{'差':>8}")
    for key in (*TARGETS, OTHER):
        pct = counts[key] / total * 100 if total else 0.0
        target = TARGETS.get(key)
        if target is None:
            print(f"{key:<8}{counts[key]:>6}{pct:>10.1f}{'-':>10}{'-':>8}")
        else:
            print(f"{key:<8}{counts[key]:>6}{pct:>10.1f}{target:>10.1f}{pct - target:>+8.1f}")


# {
#   "責務": {"main": "引数を読み、ログを集計して判定を出力する"},
#   "処理": ["引数を解釈し、ログパスを決める", "ログを読んで区分ごとに数える", "表と判定を出力する", "判定の終了コードを返す"],
#   "引数": {"argv": "コマンドライン引数の一覧（None なら sys.argv）"},
#   "戻り値": {"rc": "終了コード"},
#   "副作用": {"stdout": "表と判定を書く"}
# }
def main(argv=None):
    parser = argparse.ArgumentParser(description="サブエージェントの使用頻度を検査する")
    parser.add_argument("log", nargs="?", help="ログのパス（省略時はリポジトリ直下の .claude/agent-usage.jsonl）")
    parser.add_argument("--min-calls", type=int, default=MIN_CALLS, help=f"判定に必要な最小件数（既定 {MIN_CALLS}）")
    parser.add_argument("--tolerance", type=float, default=TOLERANCE, help=f"目標からの許容差（ポイント、既定 {TOLERANCE}）")
    args = parser.parse_args(argv)

    path = Path(args.log) if args.log else REPO_ROOT / DEFAULT_LOG
    counts = tally(read_models(path))
    print_table(counts)
    status, rc = evaluate(counts, args.min_calls, args.tolerance)
    print(f"判定: {status}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
