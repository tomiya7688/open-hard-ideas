"""PreToolUse フック: サブエージェントの使用割合(haiku 95% / sonnet 4% / opus 1%)を守らせる。
  1) model が無い、または haiku/sonnet/opus 以外の Agent 呼び出しは件数に関係なく拒否する
  2) sonnet/opus の呼び出しは、加えた後の割合が目標+許容差を超えるなら拒否する（haiku は常に許可）
  件数が MIN_CALLS 未満の間は割合の判定をせず許可する（判定保留）。
  閾値は tools/check_agent_usage.py と共有する。ログの壊れた行は無視する。
  拒否は permissionDecision "deny" の JSON を返す。通す時と例外時は何も出力せず終了コード0。
"""

import json
import sys
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent
TOOLS_DIR = HOOKS_DIR.parent.parent / "tools"
sys.path.insert(0, str(HOOKS_DIR))
sys.path.insert(0, str(TOOLS_DIR))

import check_agent_usage as policy  # noqa: E402
from log_agent_usage import log_path  # noqa: E402

INVALID_REASON = (
    "[enforce_agent_usage] Agent の model は haiku / sonnet / opus のいずれかを必ず指定してください"
    "（未指定や inherit などは使えません）。基本は \"haiku\" です。"
)
LIMIT_REASON = (
    "[enforce_agent_usage] エージェント使用割合の上限を超えるため、この sonnet/opus 呼び出しは拒否します"
    "（目標: haiku 95% / sonnet 4% / opus 1%、許容差 {tolerance} ポイント）。"
    "通常の実装・調査は \"haiku\" で行ってください。"
)


# {
#   "責務": {"count_log": "ログの有効な行から区分ごとの件数を数える"},
#   "処理": ["ログが無ければ0件にする", "空行と JSON として読めない行は無視する", "辞書の行の model を区分に振り分けて数える"],
#   "引数": {"path": "ログファイルのパス"},
#   "戻り値": {"counts": "区分名から件数への辞書"}
# }
def count_log(path):
    if not path.is_file():
        return policy.tally([])
    models = []
    with path.open(encoding="utf-8-sig", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                # 壊れた行は無視して続行する
                continue
            if isinstance(record, dict):
                models.append(record.get("model"))
    return policy.tally(models)


# {
#   "責務": {"exceeds_after_add": "今回の呼び出しを加えた後に、sonnet か opus の割合が上限を超えるかを判定する"},
#   "処理": ["既存の件数に今回の1件を加える", "sonnet と opus それぞれの割合を計算する", "目標+許容差を超えるものがあれば True にする"],
#   "引数": {"counts": "既存の区分別件数", "key": "今回の呼び出しの区分（sonnet または opus）"},
#   "戻り値": {"exceeded": "超える場合は True"}
# }
def exceeds_after_add(counts, key):
    after = dict(counts)
    after[key] += 1
    total = sum(after.values())
    for name in ("sonnet", "opus"):
        if after[name] / total * 100 > policy.TARGETS[name] + policy.TOLERANCE:
            return True
    return False


# {
#   "責務": {"decide": "今回の Agent 呼び出しを通すかを判定する"},
#   "処理": ["model を区分に直す", "その他（未指定・不正値）は件数に関係なく拒否する", "haiku は常に許可する", "件数が MIN_CALLS 未満なら判定保留で許可する", "sonnet/opus は加えた後の割合で拒否を決める"],
#   "引数": {"model": "tool_input の model の値", "counts": "既存ログの区分別件数"},
#   "戻り値": {"reason": "拒否する場合は理由、通す場合は None"}
# }
def decide(model, counts):
    key = policy.bucket(model)
    if key == policy.OTHER:
        return INVALID_REASON
    if key == "haiku":
        return None
    if sum(counts.values()) < policy.MIN_CALLS:
        return None
    if exceeds_after_add(counts, key):
        return LIMIT_REASON.format(tolerance=policy.TOLERANCE)
    return None


# {
#   "責務": {"main": "フックの入力を読み、拒否する場合だけ JSON を出力する"},
#   "処理": ["stdin を UTF-8 の JSON として読む", "tool_input の model を取り出す", "ログを数えて判定する", "拒否の理由があれば出力する"],
#   "引数": {},
#   "戻り値": [],
#   "副作用": {"stdout": "拒否する場合に permissionDecision の JSON を書く"}
# }
def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig", "replace"))
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        tool_input = {}
    reason = decide(tool_input.get("model"), count_log(Path(log_path())))
    if reason:
        output = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }
        sys.stdout.write(json.dumps(output, ensure_ascii=True))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # フック自体の不具合で作業を止めない（何も出力しない）
        pass
    sys.exit(0)
