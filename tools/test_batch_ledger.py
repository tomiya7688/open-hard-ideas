"""batch_ledger の単体テストと、enforce_batch(Stop フック)の動作テスト。
  台帳は一時フォルダに作り、リポジトリ内の .claude/work-batch.jsonl を書き換えない。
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
HOOK = REPO_ROOT / ".claude" / "hooks" / "enforce_batch.py"
sys.path.insert(0, str(TOOLS_DIR))

import batch_ledger as ledger_tool  # noqa: E402


# {
#   "責務": {"make_items": "テスト用の項目の一覧を作る"},
#   "処理": ["指定件数の id と kind と title を持つ項目を作る", "kind は七種類を順に使う"],
#   "引数": {"count": "件数", "prefix": "id の接頭辞"},
#   "戻り値": {"items": "項目の一覧"}
# }
def make_items(count, prefix="item"):
    kinds = ledger_tool.KINDS
    return [
        {"id": f"{prefix}-{index}", "kind": kinds[index % len(kinds)], "title": f"作業 {index}"}
        for index in range(count)
    ]


# {
#   "責務": {"run": "main を呼び、終了コードと標準出力・標準エラーを返す"},
#   "処理": ["標準出力と標準エラーを捕まえる", "main に引数を渡す"],
#   "引数": {"ledger": "台帳のパス", "argv": "サブコマンドと引数の一覧"},
#   "戻り値": {"code": "終了コード", "out": "標準出力", "err": "標準エラー"}
# }
def run(ledger, argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = ledger_tool.main(["--ledger", str(ledger)] + argv)
    return {"code": code, "out": out.getvalue(), "err": err.getvalue()}


# {
#   "責務": {"start_args": "start サブコマンドの引数を作る"},
#   "処理": ["項目を JSON 文字列にする", "shortfall 理由があれば付ける"],
#   "引数": {"items": "項目の一覧", "reason": "件数不足の理由（省略可）"},
#   "戻り値": {"argv": "引数の一覧"}
# }
def start_args(items, reason=None):
    argv = ["start", "--items", json.dumps(items, ensure_ascii=False)]
    if reason is not None:
        argv += ["--shortfall-reason", reason]
    return argv


# {
#   "責務": {"hook_run": "Stop フックを子プロセスとして実行する"},
#   "処理": ["CLAUDE_PROJECT_DIR を台帳のあるフォルダにする", "stdin に入力の JSON を渡す", "終了コードと stderr を返す"],
#   "引数": {"project": "プロジェクトのフォルダ", "payload": "フックへの入力の辞書"},
#   "戻り値": {"code": "終了コード", "err": "標準エラー"}
# }
def hook_run(project, payload):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(project))
    proc = subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        capture_output=True,
        env=env,
        timeout=60,
    )
    return {"code": proc.returncode, "err": proc.stderr.decode("utf-8", "replace")}


class BatchLedgerTest(unittest.TestCase):
    # {
    #   "責務": {"setUp": "テストごとに一時フォルダと台帳のパスを用意する"},
    #   "処理": ["一時フォルダを作る", "その中の台帳のパスを記録する"],
    #   "引数": {},
    #   "戻り値": {},
    #   "副作用": {"folder": "一時フォルダを作る（tearDown で消す）"}
    # }
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.project = Path(self._tmp.name)
        self.ledger = self.project / ".claude" / "work-batch.jsonl"

    # {
    #   "責務": {"tearDown": "一時フォルダを消す"},
    #   "処理": ["一時フォルダを削除する"],
    #   "引数": {},
    #   "戻り値": {}
    # }
    def tearDown(self):
        self._tmp.cleanup()

    # {
    #   "責務": {"test_shortfall_without_reason_rejected": "件数7で理由が無ければ拒否されることを確認する"},
    #   "処理": ["7件で start する", "終了コード2と台帳が作られないことを確認する"],
    #   "引数": {},
    #   "戻り値": {}
    # }
    def test_shortfall_without_reason_rejected(self):
        result = run(self.ledger, start_args(make_items(7)))
        self.assertEqual(result["code"], 2)
        self.assertFalse(self.ledger.exists())

    # {
    #   "責務": {"test_shortfall_with_reason_allowed": "件数7でも理由があれば許可されることを確認する"},
    #   "処理": ["7件と理由で start する", "終了コード0を確認する"],
    #   "引数": {},
    #   "戻り値": {}
    # }
    def test_shortfall_with_reason_allowed(self):
        result = run(self.ledger, start_args(make_items(7), "利用者の資料待ち"))
        self.assertEqual(result["code"], 0)

    # {
    #   "責務": {"test_size_bounds": "件数8と12は許可し、13は理由があっても拒否することを確認する"},
    #   "処理": ["8件を開始して全件閉じる", "12件を開始して全件閉じる", "13件は理由があっても拒否される"],
    #   "引数": {},
    #   "戻り値": {}
    # }
    def test_size_bounds(self):
        for count in (8, 12):
            with self.subTest(count=count):
                result = run(self.ledger, start_args(make_items(count, f"n{count}")))
                self.assertEqual(result["code"], 0)
                for item in make_items(count, f"n{count}"):
                    self.assertEqual(run(self.ledger, ["close", "--id", item["id"], "--status", "done"])["code"], 0)
        result = run(self.ledger, start_args(make_items(13), "理由"))
        self.assertEqual(result["code"], 2)

    # {
    #   "責務": {"test_status_pending_and_done": "未完了で status が1、全件閉じると0になることを確認する"},
    #   "処理": ["8件を開始する", "status が1を返すことを確認する", "全件を done で閉じ、status が0を返すことを確認する"],
    #   "引数": {},
    #   "戻り値": {}
    # }
    def test_status_pending_and_done(self):
        items = make_items(8)
        self.assertEqual(run(self.ledger, start_args(items))["code"], 0)
        self.assertEqual(run(self.ledger, ["status"])["code"], 1)
        for item in items:
            self.assertEqual(run(self.ledger, ["close", "--id", item["id"], "--status", "done"])["code"], 0)
        self.assertEqual(run(self.ledger, ["status"])["code"], 0)

    # {
    #   "責務": {"test_blocked_requires_reason": "blocked は理由が無いと拒否され、理由があれば閉じられることを確認する"},
    #   "処理": ["8件を開始する", "理由なしの blocked を拒否する", "理由ありの blocked で閉じられることを確認する"],
    #   "引数": {},
    #   "戻り値": {}
    # }
    def test_blocked_requires_reason(self):
        items = make_items(8)
        run(self.ledger, start_args(items))
        self.assertEqual(run(self.ledger, ["close", "--id", items[0]["id"], "--status", "blocked"])["code"], 2)
        self.assertEqual(run(self.ledger, ["status"])["code"], 1)
        result = run(self.ledger, ["close", "--id", items[0]["id"], "--status", "blocked", "--reason", "資料待ち"])
        self.assertEqual(result["code"], 0)

    # {
    #   "責務": {"test_start_rejected_while_open": "未完了の項目があると次のバッチを始められないことを確認する"},
    #   "処理": ["8件を開始する", "2つ目のバッチの start が拒否されることを確認する"],
    #   "引数": {},
    #   "戻り値": {}
    # }
    def test_start_rejected_while_open(self):
        run(self.ledger, start_args(make_items(8, "a")))
        self.assertEqual(run(self.ledger, start_args(make_items(8, "b")))["code"], 2)

    # {
    #   "責務": {"test_broken_lines_ignored": "壊れた行や不明なイベントを無視して続行することを確認する"},
    #   "処理": ["正しいバッチの後に壊れた行を書き足す", "status が未完了 8 件として扱うことを確認する"],
    #   "引数": {},
    #   "戻り値": {}
    # }
    def test_broken_lines_ignored(self):
        run(self.ledger, start_args(make_items(8)))
        with self.ledger.open("a", encoding="utf-8") as handle:
            handle.write("これは壊れた行\n[1, 2]\n{\"event\": \"unknown\"}\n\n")
        result = run(self.ledger, ["status"])
        self.assertEqual(result["code"], 1)
        self.assertIn("未完了 8 件", result["out"])

    # {
    #   "責務": {"test_no_ledger_is_not_open": "台帳が無ければ開いていないとして0を返すことを確認する"},
    #   "処理": ["台帳が無い状態で status を実行する", "終了コード0を確認する"],
    #   "引数": {},
    #   "戻り値": {}
    # }
    def test_no_ledger_is_not_open(self):
        self.assertEqual(run(self.ledger, ["status"])["code"], 0)

    # {
    #   "責務": {"test_hook_blocks_when_pending": "未完了があると Stop フックが終了コード2を返すことを確認する"},
    #   "処理": ["8件を開始する", "フックを実行して終了コード2と stderr の理由を確認する", "全件閉じた後は終了コード0を確認する"],
    #   "引数": {},
    #   "戻り値": {}
    # }
    def test_hook_blocks_when_pending(self):
        items = make_items(8)
        run(self.ledger, start_args(items))
        result = hook_run(self.project, {"stop_hook_active": False})
        self.assertEqual(result["code"], 2)
        self.assertIn("未完了の作業 8 件", result["err"])
        self.assertIn(items[0]["id"], result["err"])
        for item in items:
            run(self.ledger, ["close", "--id", item["id"], "--status", "done"])
        self.assertEqual(hook_run(self.project, {"stop_hook_active": False})["code"], 0)

    # {
    #   "責務": {"test_hook_allows_when_stop_hook_active": "stop_hook_active が真なら未完了でも通すことを確認する"},
    #   "処理": ["8件を開始する", "stop_hook_active を真にしてフックを実行し、終了コード0を確認する"],
    #   "引数": {},
    #   "戻り値": {}
    # }
    def test_hook_allows_when_stop_hook_active(self):
        run(self.ledger, start_args(make_items(8)))
        self.assertEqual(hook_run(self.project, {"stop_hook_active": True})["code"], 0)

    # {
    #   "責務": {"test_hook_allows_without_ledger": "台帳が無ければフックが通すことを確認する"},
    #   "処理": ["台帳の無いフォルダでフックを実行する", "終了コード0を確認する"],
    #   "引数": {},
    #   "戻り値": {}
    # }
    def test_hook_allows_without_ledger(self):
        self.assertEqual(hook_run(self.project, {})["code"], 0)


if __name__ == "__main__":
    unittest.main()
