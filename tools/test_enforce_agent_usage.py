"""enforce_agent_usage フックの単体テスト。
  ログは一時フォルダに作り、リポジトリ内のログを書き換えない。
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent
HOOK = REPO_ROOT / ".claude" / "hooks" / "enforce_agent_usage.py"

# フックは tools/check_agent_usage を読むため、フックと同じ経路で読み込む
_spec = importlib.util.spec_from_file_location("enforce_agent_usage", HOOK)
enforce = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(enforce)


# {
#   "責務": {"write_log": "テスト用のログを一時フォルダに書く"},
#   "処理": ["model の一覧を1行1件の JSON にする", "UTF-8 で書き出す"],
#   "引数": {"path": "書き出し先", "models": "model の一覧"},
#   "戻り値": {"path": "書いたファイルのパス"},
#   "副作用": {"file": "ログファイルを作る"}
# }
def write_log(path, models):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for model in models:
            handle.write(json.dumps({"ts": "2026-01-01T00:00:00+00:00", "subagent_type": "implementer", "model": model}) + "\n")
    return path


class DecideTest(unittest.TestCase):
    # {
    #   "責務": {"counts": "テスト用の区分別件数を作る"},
    #   "処理": ["区分ごとの件数を辞書にまとめる"],
    #   "引数": {"haiku": "haiku の件数", "sonnet": "sonnet の件数", "opus": "opus の件数"},
    #   "戻り値": {"counts": "区分別件数の辞書"}
    # }
    def counts(self, haiku=0, sonnet=0, opus=0, other=0):
        return {"haiku": haiku, "sonnet": sonnet, "opus": opus, "その他": other}

    def test_missing_model_is_denied_even_when_pending(self):
        # 件数が20件未満でも、model 未指定は拒否する
        self.assertIsNotNone(enforce.decide(None, self.counts(haiku=5)))

    def test_invalid_model_is_denied_even_when_pending(self):
        # 不正値（inherit や空文字）は件数に関係なく拒否する
        self.assertIsNotNone(enforce.decide("inherit", self.counts(haiku=5)))
        self.assertIsNotNone(enforce.decide("", self.counts()))
        self.assertIsNotNone(enforce.decide("gpt-5", self.counts(haiku=30)))

    def test_pending_below_min_calls_allows_sonnet_and_opus(self):
        # 19件（全部 sonnet）でも判定保留で許可する
        self.assertIsNone(enforce.decide("sonnet", self.counts(sonnet=19)))
        self.assertIsNone(enforce.decide("opus", self.counts(sonnet=19)))

    def test_sonnet_over_limit_is_denied(self):
        # 19 haiku + 1 sonnet に sonnet を加えると 2/21 = 9.5% で、上限 9.0% を超える
        reason = enforce.decide("sonnet", self.counts(haiku=19, sonnet=1))
        self.assertIsNotNone(reason)
        self.assertIn("拒否", reason)

    def test_sonnet_within_limit_is_allowed(self):
        # 20 haiku に sonnet を加えると 1/21 = 4.8% で、上限内
        self.assertIsNone(enforce.decide("sonnet", self.counts(haiku=20)))

    def test_opus_over_limit_is_denied(self):
        # 29 haiku + 1 opus に opus を加えると 2/31 = 6.5% で、上限 6.0% を超える
        self.assertIsNotNone(enforce.decide("opus", self.counts(haiku=29, opus=1)))

    def test_opus_within_limit_is_allowed(self):
        # 20 haiku に opus を加えると 1/21 = 4.8% で、上限内
        self.assertIsNone(enforce.decide("opus", self.counts(haiku=20)))

    def test_haiku_is_always_allowed(self):
        # sonnet が目標を大きく超えていても、haiku は常に許可する
        self.assertIsNone(enforce.decide("haiku", self.counts(sonnet=20)))
        self.assertIsNone(enforce.decide(" Haiku ", self.counts(sonnet=20)))

    def test_sonnet_or_opus_over_limit_denies_both(self):
        # 仕様どおり、sonnet か opus のどちらかが上限を超えるなら、sonnet/opus の呼び出しは拒否する
        counts = self.counts(haiku=18, sonnet=0, opus=2)
        self.assertIsNotNone(enforce.decide("sonnet", counts))


class CountLogTest(unittest.TestCase):
    # {
    #   "責務": {"setUp": "テストごとに一時フォルダを用意する"},
    #   "処理": ["一時フォルダを作る", "終了時に削除する予約をする"],
    #   "引数": {},
    #   "戻り値": [],
    #   "副作用": {"file": "一時フォルダを作る"}
    # }
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def test_missing_log_gives_zero_counts(self):
        counts = enforce.count_log(self.dir / "none.jsonl")
        self.assertEqual(sum(counts.values()), 0)

    def test_broken_lines_are_ignored(self):
        # 壊れた行や JSON でない行は数えず、続行する
        path = self.dir / "broken.jsonl"
        path.write_text(
            '{"model": "haiku"}\n'
            "これは壊れた行です\n"
            "\n"
            '{"model": "sonnet"\n'
            '["配列"]\n'
            '{"model": "sonnet"}\n',
            encoding="utf-8",
        )
        counts = enforce.count_log(path)
        self.assertEqual(counts["haiku"], 1)
        self.assertEqual(counts["sonnet"], 1)
        self.assertEqual(sum(counts.values()), 2)

    def test_broken_lines_do_not_block_the_decision(self):
        # 壊れた行があっても、有効な件数で判定する（19件では判定保留で sonnet を許可）
        path = self.dir / "mixed.jsonl"
        path.write_text("壊れた行\n" + "\n".join(json.dumps({"model": "haiku"}) for _ in range(19)) + "\n{broken\n", encoding="utf-8")
        self.assertIsNone(enforce.decide("sonnet", enforce.count_log(path)))


class HookProcessTest(unittest.TestCase):
    # {
    #   "責務": {"run_hook": "フックを子プロセスで実行し、終了コードと出力を返す"},
    #   "処理": ["一時フォルダを CLAUDE_PROJECT_DIR にする", "入力 JSON を stdin に渡す", "終了コードと標準出力を返す"],
    #   "引数": {"temp": "一時フォルダのパス", "payload": "フックの入力の辞書"},
    #   "戻り値": {"rc": "終了コード", "out": "標準出力の文字列"}
    # }
    def run_hook(self, temp, payload):
        env = dict(os.environ, CLAUDE_PROJECT_DIR=temp)
        result = subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(payload).encode("utf-8"),
            env=env,
            capture_output=True,
            timeout=30,
        )
        return result.returncode, result.stdout.decode("utf-8")

    def test_missing_model_outputs_deny_json(self):
        with tempfile.TemporaryDirectory() as temp:
            rc, out = self.run_hook(temp, {"tool_name": "Agent", "tool_input": {"subagent_type": "implementer"}})
            self.assertEqual(rc, 0)
            output = json.loads(out)
            self.assertEqual(output["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_haiku_outputs_nothing(self):
        with tempfile.TemporaryDirectory() as temp:
            rc, out = self.run_hook(temp, {"tool_name": "Agent", "tool_input": {"model": "haiku"}})
            self.assertEqual(rc, 0)
            self.assertEqual(out, "")

    def test_sonnet_over_limit_outputs_deny_json(self):
        with tempfile.TemporaryDirectory() as temp:
            write_log(Path(temp) / ".claude" / "agent-usage.jsonl", ["haiku"] * 19 + ["sonnet"])
            rc, out = self.run_hook(temp, {"tool_name": "Agent", "tool_input": {"model": "sonnet"}})
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")


if __name__ == "__main__":
    unittest.main()
