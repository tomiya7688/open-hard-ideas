"""check_agent_usage と log_agent_usage フックの単体テスト。
  ログは一時フォルダに作り、リポジトリ内のログを書き換えない。
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent
HOOK = REPO_ROOT / ".claude" / "hooks" / "log_agent_usage.py"
sys.path.insert(0, str(TOOLS_DIR))

import check_agent_usage  # noqa: E402


# {
#   "責務": {"write_log": "テスト用のログを一時フォルダに書く"},
#   "処理": ["model の一覧を1行1件の JSON にする", "UTF-8 で書き出す"],
#   "引数": {"path": "書き出し先", "models": "model の一覧"},
#   "戻り値": {"path": "書いたファイルのパス"},
#   "副作用": {"file": "ログファイルを作る"}
# }
def write_log(path, models):
    with path.open("w", encoding="utf-8") as handle:
        for model in models:
            handle.write(json.dumps({"ts": "2026-01-01T00:00:00+00:00", "subagent_type": "implementer", "model": model}) + "\n")
    return path


class CheckAgentUsageTest(unittest.TestCase):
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

    # {
    #   "責務": {"run": "check_agent_usage.main を実行し、終了コードと出力を返す"},
    #   "処理": ["標準出力を取り込みながら main を呼ぶ"],
    #   "引数": {"args": "コマンドライン引数の一覧"},
    #   "戻り値": {"rc": "終了コード", "out": "標準出力の文字列"}
    # }
    def run_check(self, args):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            rc = check_agent_usage.main(args)
        return rc, buffer.getvalue()

    def test_missing_log_is_pending_with_zero(self):
        rc, out = self.run_check([str(self.dir / "none.jsonl")])
        self.assertEqual(rc, 0)
        self.assertIn("判定保留（件数不足）", out)

    def test_too_few_calls_is_pending_with_zero(self):
        log = write_log(self.dir / "a.jsonl", ["haiku"] * 5)
        rc, out = self.run_check([str(log), "--min-calls", "20"])
        self.assertEqual(rc, 0)
        self.assertIn("判定保留（件数不足）", out)

    def test_within_targets_is_zero(self):
        # 19件 haiku + 1件 sonnet = 95% / 5%（sonnet は差 1 で許容内）、opus は差 1
        log = write_log(self.dir / "ok.jsonl", ["haiku"] * 19 + ["sonnet"])
        rc, out = self.run_check([str(log), "--min-calls", "20"])
        self.assertEqual(rc, 0)
        self.assertIn("判定: 合格", out)

    def test_outside_targets_is_one(self):
        # 50% / 50% は目標から大きく外れる
        log = write_log(self.dir / "ng.jsonl", ["haiku"] * 10 + ["sonnet"] * 10)
        rc, out = self.run_check([str(log), "--min-calls", "20"])
        self.assertEqual(rc, 1)
        self.assertIn("判定: 不合格", out)

    def test_other_model_is_one(self):
        # 割合は目標内でも、その他が1件あれば不合格
        log = write_log(self.dir / "other.jsonl", ["haiku"] * 19 + ["inherit"])
        rc, out = self.run_check([str(log), "--min-calls", "20"])
        self.assertEqual(rc, 1)
        self.assertIn("その他", out)

    def test_missing_model_counts_as_other(self):
        log = write_log(self.dir / "none_model.jsonl", ["haiku"] * 19 + [None])
        rc, _ = self.run_check([str(log), "--min-calls", "20"])
        self.assertEqual(rc, 1)

    def test_tolerance_option_widens_the_limit(self):
        # 10件中 haiku 9 件 = 90%、目標との差 5 ポイント。許容 10 なら合格
        log = write_log(self.dir / "tol.jsonl", ["haiku"] * 9 + ["sonnet"])
        rc, _ = self.run_check([str(log), "--min-calls", "10", "--tolerance", "10"])
        self.assertEqual(rc, 0)


class LogAgentUsageHookTest(unittest.TestCase):
    # {
    #   "責務": {"test_records_one_line": "フックが1件を一時フォルダのログに追記することを確かめる"},
    #   "処理": ["一時フォルダを CLAUDE_PROJECT_DIR にしてフックを実行する", "出力が空で終了コード0であることを確かめる", "ログが1行の JSON で項目が揃うことを確かめる"],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_records_one_line(self):
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, CLAUDE_PROJECT_DIR=temp)
            payload = json.dumps({"tool_input": {"subagent_type": "implementer", "model": "haiku"}})
            result = subprocess.run(
                [sys.executable, str(HOOK)],
                input=payload.encode("utf-8"),
                env=env,
                capture_output=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b"")
            lines = (Path(temp) / ".claude" / "agent-usage.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            record = json.loads(lines[0])
            self.assertEqual(record["subagent_type"], "implementer")
            self.assertEqual(record["model"], "haiku")
            self.assertIn("ts", record)

    def test_unspecified_fields_and_bad_input_do_not_fail(self):
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, CLAUDE_PROJECT_DIR=temp)
            result = subprocess.run(
                [sys.executable, str(HOOK)],
                input=b'{"tool_input": {}}',
                env=env,
                capture_output=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0)
            record = json.loads((Path(temp) / ".claude" / "agent-usage.jsonl").read_text(encoding="utf-8"))
            self.assertEqual(record["subagent_type"], "(未指定)")
            self.assertEqual(record["model"], "(未指定)")
            bad = subprocess.run([sys.executable, str(HOOK)], input=b"not json", env=env, capture_output=True, timeout=30)
            self.assertEqual(bad.returncode, 0)
            self.assertEqual(bad.stdout, b"")


if __name__ == "__main__":
    unittest.main()
