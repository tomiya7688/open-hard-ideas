"""Stop フック: 開いている作業バッチに未完了の項目があれば、終了を止める。
  台帳(.claude/work-batch.jsonl)を読み、未完了の項目があれば終了コード2と stderr の理由を返す。
  stop_hook_active が真の時は無限ループ防止のため通す。フック自体の例外は終了コード0で無視する。
  台帳の場所は CLAUDE_PROJECT_DIR を優先し、無ければこのファイルの位置から決める。
"""

import json
import os
import sys
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent
TOOLS_DIR = HOOKS_DIR.parent.parent / "tools"
sys.path.insert(0, str(TOOLS_DIR))

import batch_ledger  # noqa: E402

BLOCK_REASON = "未完了の作業 {count} 件（{ids}）。完了するか、理由付きで blocked にしてください。"


# {
#   "責務": {"ledger_path": "台帳ファイルの場所を決める"},
#   "処理": ["CLAUDE_PROJECT_DIR があればその下の .claude を使う", "無ければこのファイルの位置のプロジェクトを使う"],
#   "引数": {},
#   "戻り値": {"path": "台帳ファイルのパス"}
# }
def ledger_path():
    project = os.environ.get("CLAUDE_PROJECT_DIR") or str(HOOKS_DIR.parent.parent)
    return Path(project) / ".claude" / "work-batch.jsonl"


# {
#   "責務": {"read_input": "フックの入力（stdin の JSON）を読む"},
#   "処理": ["stdin を UTF-8 として読む", "JSON として読めなければ空の辞書にする"],
#   "引数": {},
#   "戻り値": {"data": "入力の辞書。読めなければ空の辞書"}
# }
def read_input():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig", "replace"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


# {
#   "責務": {"main": "未完了の項目があれば終了を止める"},
#   "処理": ["stop_hook_active が真なら通す", "台帳の未完了の項目を集める", "あれば stderr に理由を出して終了コード2を返す", "例外は無視して終了コード0"],
#   "引数": {},
#   "戻り値": {"code": "未完了あり 2、通す場合と例外時は 0"},
#   "副作用": {"stderr": "止める場合に理由を書く"}
# }
def main():
    try:
        data = read_input()
        if data.get("stop_hook_active"):
            return 0
        pending = batch_ledger.pending_ids(batch_ledger.build_state(batch_ledger.read_events(ledger_path())))
        if not pending:
            return 0
        message = BLOCK_REASON.format(count=len(pending), ids=", ".join(pending))
        sys.stderr.write(message + "\n")
        return 2
    except Exception:
        # フック自体の不具合で作業を止めない
        return 0


if __name__ == "__main__":
    sys.exit(main())
