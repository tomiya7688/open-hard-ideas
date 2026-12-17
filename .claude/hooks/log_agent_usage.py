"""PostToolUse フック: サブエージェントの呼び出しを .claude/agent-usage.jsonl に1行ずつ記録する。
  subagent_type と model を取り、UTC時刻とともに追記する。
  例外が起きても何も出力せず終了コード0で返し、フックの動作を止めない。
"""

import json
import os
import sys
from datetime import datetime, timezone

UNSPECIFIED = "(未指定)"
LOG_RELATIVE = os.path.join(".claude", "agent-usage.jsonl")


# {
#   "責務": {"field_value": "tool_input の項目を文字列で取り出す"},
#   "処理": ["項目が無い、または空なら未指定の表示にする", "文字列に直して前後の空白を除く"],
#   "引数": {"tool_input": "ツールの入力の辞書", "key": "項目名"},
#   "戻り値": {"value": "項目の値。無ければ \"(未指定)\""}
# }
def field_value(tool_input, key):
    value = tool_input.get(key)
    text = str(value).strip() if value is not None else ""
    return text or UNSPECIFIED


# {
#   "責務": {"log_path": "ログファイルの場所を決める"},
#   "処理": ["CLAUDE_PROJECT_DIR を優先し、無ければカレントフォルダを使う", "その下の .claude/agent-usage.jsonl を返す"],
#   "引数": {},
#   "戻り値": {"path": "ログファイルの絶対パス"}
# }
def log_path():
    base = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    return os.path.join(os.path.abspath(base), LOG_RELATIVE)


# {
#   "責務": {"append_record": "サブエージェント1件の記録を追記する"},
#   "処理": ["ログのフォルダが無ければ作る", "UTC時刻のISO8601と項目を1行のJSONにする", "UTF-8 で末尾に追記する"],
#   "引数": {"subagent_type": "サブエージェントの型", "model": "指定されたモデル"},
#   "戻り値": {},
#   "副作用": {"file": "ログファイルに1行追記する"}
# }
def append_record(subagent_type, model):
    path = log_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    record = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "subagent_type": subagent_type,
        "model": model,
    }
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


# {
#   "責務": {"main": "フックの入力を読み、サブエージェント呼び出しを記録する"},
#   "処理": ["stdin を UTF-8 の JSON として読む", "tool_input の subagent_type と model を取り出す", "1件を追記する"],
#   "引数": {},
#   "戻り値": [],
#   "副作用": {"file": "ログファイルに1行追記する"}
# }
def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig", "replace"))
    tool_input = data.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        return
    append_record(field_value(tool_input, "subagent_type"), field_value(tool_input, "model"))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # 記録に失敗してもフックは止めない（何も出力しない）
        pass
    sys.exit(0)
