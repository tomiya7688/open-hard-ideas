"""作業バッチの台帳(.claude/work-batch.jsonl)を管理する CLI。
  バッチは候補から 8〜12 件を選んで並列に進める単位。項目は開始時に start で登録し、
  完了時に close で done か、理由付きの blocked で閉じる。
  台帳は追記型で、1行1イベント。壊れた行や不明なイベントは無視して続行する。
  サブコマンド: start / close / status。終了コード: 0 成功、1 未完了あり(status のみ)、2 エラー。
"""

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

# 作業候補の七種類（docs/WORKFLOW.md 7.5節）
KINDS = ("pr_handle", "pr_create", "design", "implement", "evaluate", "issue_review", "train")
MIN_ITEMS = 8
MAX_ITEMS = 12
STATUSES = ("done", "blocked")
DEFAULT_LEDGER = Path(__file__).resolve().parent.parent / ".claude" / "work-batch.jsonl"


# {
#   "責務": {"now_iso": "イベントの時刻を UTC の ISO 8601 文字列で作る"},
#   "処理": ["現在の UTC 時刻を取る", "秒単位の ISO 8601 文字列にする"],
#   "引数": {},
#   "戻り値": {"ts": "UTC の時刻文字列"}
# }
def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# {
#   "責務": {"read_events": "台帳から有効なイベントだけを読む"},
#   "処理": ["ファイルが無ければ空の一覧を返す", "空行と JSON として読めない行は無視する", "辞書で event が start か close のものだけ残す"],
#   "引数": {"path": "台帳ファイルのパス"},
#   "戻り値": {"events": "有効なイベントの辞書の一覧（台帳の順）"}
# }
def read_events(path):
    path = Path(path)
    if not path.is_file():
        return []
    events = []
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
            if isinstance(record, dict) and record.get("event") in ("start", "close"):
                events.append(record)
    return events


# {
#   "責務": {"build_state": "イベントの一覧から、バッチごとの項目と完了状態を組み立てる"},
#   "処理": ["start で項目 id の一覧を持つバッチを追加する", "close は batch_id と id が一致する未完了の項目を閉じる", "対応する項目が無い close は無視する"],
#   "引数": {"events": "read_events の戻り値"},
#   "戻り値": {"batches": "バッチの一覧。各要素は batch_id・items(id の一覧)・closed(id から結果への辞書)"}
# }
def build_state(events):
    batches = []
    for event in events:
        if event.get("event") == "start":
            ids = [
                item["id"]
                for item in event.get("items", [])
                if isinstance(item, dict) and isinstance(item.get("id"), str)
            ]
            batches.append({"batch_id": str(event.get("batch_id", "")), "items": ids, "closed": {}})
        elif event.get("event") == "close":
            batch = find_pending(batches, event.get("batch_id"), event.get("id"))
            if batch is not None:
                batch["closed"][event["id"]] = {
                    "status": event.get("status"),
                    "reason": event.get("reason", ""),
                }
    return batches


# {
#   "責務": {"find_pending": "指定の batch_id にある未完了の項目を探す"},
#   "処理": ["バッチを先頭から見る", "batch_id と項目 id が一致し、まだ閉じていないバッチを返す"],
#   "引数": {"batches": "build_state の戻り値", "batch_id": "バッチの id", "item_id": "項目の id"},
#   "戻り値": {"batch": "該当するバッチ。無ければ None"}
# }
def find_pending(batches, batch_id, item_id):
    for batch in batches:
        if batch["batch_id"] == batch_id and item_id in batch["items"] and item_id not in batch["closed"]:
            return batch
    return None


# {
#   "責務": {"latest_owner": "項目 id が未完了のバッチのうち、最新のものを探す"},
#   "処理": ["バッチを後ろから見る", "未完了の項目 id を含む最初のバッチを返す"],
#   "引数": {"batches": "build_state の戻り値", "item_id": "項目の id"},
#   "戻り値": {"batch": "該当するバッチ。無ければ None"}
# }
def latest_owner(batches, item_id):
    for batch in reversed(batches):
        if item_id in batch["items"] and item_id not in batch["closed"]:
            return batch
    return None


# {
#   "責務": {"pending_ids": "全バッチの未完了の項目 id を並べる"},
#   "処理": ["バッチごとに項目を見る", "閉じていない項目の id を台帳の順に集める"],
#   "引数": {"batches": "build_state の戻り値"},
#   "戻り値": {"ids": "未完了の項目 id の一覧"}
# }
def pending_ids(batches):
    ids = []
    for batch in batches:
        for item_id in batch["items"]:
            if item_id not in batch["closed"]:
                ids.append(item_id)
    return ids


# {
#   "責務": {"parse_items": "start に渡された項目の一覧を検査し、正規化する"},
#   "処理": ["一覧であることを確認する", "各項目の id・kind・title を検査する", "同じバッチ内の id の重複を拒否する"],
#   "引数": {"raw": "JSON から読んだ項目の一覧"},
#   "戻り値": {"items": "正規化した項目（id・kind・title だけ）の一覧"},
#   "エラー": "不正な項目があれば ValueError"
# }
def parse_items(raw):
    if not isinstance(raw, list):
        raise ValueError("項目は配列で指定してください")
    items = []
    seen = set()
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValueError("各項目はオブジェクトで指定してください")
        item_id = entry.get("id")
        kind = entry.get("kind")
        title = entry.get("title")
        if not isinstance(item_id, str) or not item_id.strip():
            raise ValueError("項目の id は空でない文字列にしてください")
        if kind not in KINDS:
            raise ValueError(f"項目 {item_id} の kind が不正です: {kind}（使えるのは {', '.join(KINDS)}）")
        if not isinstance(title, str) or not title.strip():
            raise ValueError(f"項目 {item_id} の title は空でない文字列にしてください")
        if item_id in seen:
            raise ValueError(f"項目の id が重複しています: {item_id}")
        seen.add(item_id)
        items.append({"id": item_id, "kind": kind, "title": title})
    return items


# {
#   "責務": {"check_count": "バッチの件数が規則を満たすかを判定する"},
#   "処理": ["0件と上限超過は拒否する", "下限未満は件数不足の理由が無ければ拒否する", "8〜12件は許可する"],
#   "引数": {"count": "項目の件数", "shortfall_reason": "件数不足の理由（無ければ空）"},
#   "戻り値": {"error": "拒否する理由。通す場合は None"}
# }
def check_count(count, shortfall_reason):
    if count == 0:
        return "項目が0件です。バッチを作るには候補を選んでください"
    if count > MAX_ITEMS:
        return f"件数 {count} は上限 {MAX_ITEMS} 件を超えています"
    if count < MIN_ITEMS and not (shortfall_reason or "").strip():
        return f"件数 {count} は下限 {MIN_ITEMS} 件未満です。--shortfall-reason に候補が尽きた理由を1件ずつ書いてください"
    return None


# {
#   "責務": {"load_items": "--items の値から JSON の項目の一覧を読む"},
#   "処理": ["既存のファイルならその内容を読む", "ファイルでなければ文字列として JSON を読む"],
#   "引数": {"value": "ファイルのパス、または JSON の文字列"},
#   "戻り値": {"raw": "JSON を読んだ結果"},
#   "エラー": "JSON として読めなければ ValueError"
# }
def load_items(value):
    if os.path.isfile(value):
        with open(value, encoding="utf-8-sig") as handle:
            text = handle.read()
    else:
        text = value
    try:
        return json.loads(text)
    except ValueError as error:
        raise ValueError(f"項目の JSON を読めません: {error}") from error


# {
#   "責務": {"append_event": "台帳に1行のイベントを追記する"},
#   "処理": ["親フォルダが無ければ作る", "末尾が改行で終わっていなければ改行を足す", "UTF-8 で1行の JSON を追記する"],
#   "引数": {"path": "台帳ファイルのパス", "record": "追記するイベントの辞書"},
#   "戻り値": {},
#   "副作用": {"file": "台帳ファイルに1行追記する"}
# }
def append_event(path, record):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    prefix = ""
    if path.is_file() and path.stat().st_size > 0:
        with path.open("rb") as handle:
            handle.seek(-1, os.SEEK_END)
            if handle.read(1) != b"\n":
                # 壊れた末尾の行に続けて書かないよう、改行で区切る
                prefix = "\n"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(prefix + json.dumps(record, ensure_ascii=False) + "\n")


# {
#   "責務": {"cmd_start": "新しいバッチを開始し、項目を台帳に登録する"},
#   "処理": ["項目を読んで検査する", "未完了の項目があれば拒否する", "件数の規則を確認する", "start イベントを追記する"],
#   "引数": {"args": "argparse の結果（ledger・items・shortfall_reason）"},
#   "戻り値": {"code": "0 成功、2 エラー"},
#   "副作用": {"file": "台帳に start イベントを追記する"}
# }
def cmd_start(args):
    try:
        items = parse_items(load_items(args.items))
    except ValueError as error:
        print(f"エラー: {error}", file=sys.stderr)
        return 2
    batches = build_state(read_events(args.ledger))
    pending = pending_ids(batches)
    if pending:
        print(f"エラー: 開いているバッチがあります。未完了 {len(pending)} 件を先に閉じてください: {', '.join(pending)}", file=sys.stderr)
        return 2
    problem = check_count(len(items), args.shortfall_reason)
    if problem:
        print(f"エラー: {problem}", file=sys.stderr)
        return 2
    batch_id = "b-" + uuid.uuid4().hex[:12]
    append_event(
        args.ledger,
        {
            "event": "start",
            "batch_id": batch_id,
            "ts": now_iso(),
            "items": items,
            "shortfall_reason": (args.shortfall_reason or "").strip(),
        },
    )
    print(f"開始しました: {batch_id}（{len(items)} 件）")
    return 0


# {
#   "責務": {"cmd_close": "項目を done か理由付きの blocked で閉じる"},
#   "処理": ["blocked なら理由が必須であることを確認する", "未完了の項目のうち最新のものを探す", "close イベントを追記する"],
#   "引数": {"args": "argparse の結果（ledger・id・status・reason）"},
#   "戻り値": {"code": "0 成功、2 エラー"},
#   "副作用": {"file": "台帳に close イベントを追記する"}
# }
def cmd_close(args):
    reason = (args.reason or "").strip()
    if args.status == "blocked" and not reason:
        print("エラー: blocked にするには --reason で理由を書いてください", file=sys.stderr)
        return 2
    batches = build_state(read_events(args.ledger))
    owner = latest_owner(batches, args.id)
    if owner is None:
        print(f"エラー: 未完了の項目に id がありません: {args.id}", file=sys.stderr)
        return 2
    append_event(
        args.ledger,
        {
            "event": "close",
            "batch_id": owner["batch_id"],
            "id": args.id,
            "status": args.status,
            "reason": reason,
            "ts": now_iso(),
        },
    )
    print(f"閉じました: {args.id}（{args.status}）")
    return 0


# {
#   "責務": {"cmd_status": "開いているバッチの未完了件数を表示する"},
#   "処理": ["台帳から未完了の項目を集める", "無ければ「開いていない」と出す", "あれば件数と id を出す"],
#   "引数": {"args": "argparse の結果（ledger）"},
#   "戻り値": {"code": "未完了あり 1、無し 0"}
# }
def cmd_status(args):
    pending = pending_ids(build_state(read_events(args.ledger)))
    if not pending:
        print("開いているバッチはありません")
        return 0
    print(f"未完了 {len(pending)} 件: {', '.join(pending)}")
    return 1


# {
#   "責務": {"build_parser": "コマンドの引数の定義を作る"},
#   "処理": ["共通の --ledger を定義する", "start・close・status のサブコマンドを定義する"],
#   "引数": {},
#   "戻り値": {"parser": "argparse のパーサー"}
# }
def build_parser():
    parser = argparse.ArgumentParser(description="作業バッチの台帳を管理する")
    parser.add_argument("--ledger", default=str(DEFAULT_LEDGER), help="台帳ファイル（既定: .claude/work-batch.jsonl）")
    sub = parser.add_subparsers(dest="command", required=True)

    start = sub.add_parser("start", help="バッチを開始して項目を登録する")
    start.add_argument("--items", required=True, help="項目の JSON ファイルのパス、または JSON 文字列")
    start.add_argument("--shortfall-reason", default="", help="件数が8件未満の時の理由")
    start.set_defaults(func=cmd_start)

    close = sub.add_parser("close", help="項目を閉じる")
    close.add_argument("--id", required=True, help="項目の id")
    close.add_argument("--status", required=True, choices=STATUSES, help="done か blocked")
    close.add_argument("--reason", default="", help="blocked の時の理由（必須）")
    close.set_defaults(func=cmd_close)

    status = sub.add_parser("status", help="未完了の件数を表示する")
    status.set_defaults(func=cmd_status)
    return parser


# {
#   "責務": {"main": "コマンドを実行し、終了コードを返す"},
#   "処理": ["引数を読む", "サブコマンドの関数を呼ぶ"],
#   "引数": {"argv": "引数の一覧。None なら sys.argv を使う"},
#   "戻り値": {"code": "終了コード（0 成功、1 未完了あり、2 エラー）"}
# }
def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
