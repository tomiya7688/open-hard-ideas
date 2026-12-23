# 文書の目次

> 目的: このリポジトリの文書の入口として、読む文書を1つ選べるようにします。
> 状態: 最新
> 最終確認日: 2026-12-17
> 関連文書: [README](../README.md)、[AGENTS.md](../AGENTS.md)、[CLAUDE.md](../CLAUDE.md)

## このページの使い方

- 製品案の全体像を知りたい: [README](../README.md) の「Levels」を読みます。
- 作業を始める順番と判断基準を知りたい: [実装者の作業の流れ](WORKFLOW.md) を読みます。
- 作業の種類に合う資料を選びたい: [AI作業の入口ガイド](AI_WORK_GUIDE.md) を読みます。
- 文章を書く: [文書ルール](DOCUMENT_RULES.md) を読みます。
- 製品仕様を書く（Lv1）: [製品READMEテンプレート](PRODUCT_SPEC_TEMPLATE.md) を使います。

## 正本と更新ルール

- 文書の正本は、このディレクトリと各製品の `Src/lv*/` 配下です。他の場所には要約とリンクだけを置きます。
- 同じ規則を複数の文書に書きません。正本を1つ決め、他はリンクにします。
- 文書を変えたら、同じ作業でこの目次と該当文書の「最終確認日」を直します。
- 目次の検査は `python3 tools/check_docs.py docs` で行います。リンクの検査は `python3 tools/check_links.py <ファイル...>` で行います。

## 文書一覧

| 文書 | 何が分かるか | 状態 | 最終確認日 |
| --- | --- | --- | --- |
| [実装者の作業の流れ](WORKFLOW.md) | 作業前のPR確認、Issueの優先度と段階（案・設計・詳細）、評価 | 最新 | 2026-12-17 |
| [AI作業の入口ガイド](AI_WORK_GUIDE.md) | 作業の種類ごとに最初に読む資料、探索の止め方 | 最新 | 2026-12-17 |
| [文書ルール](DOCUMENT_RULES.md) | README・Issue・仕様書の書き方 | 最新 | - |
| [製品READMEテンプレート](PRODUCT_SPEC_TEMPLATE.md) | Lv1へ昇格するときの製品README構成 | 最新 | - |
| [USB→SATA変換器（共通仕様）](designs/usb-sata-bridge/README.md) | 両案で共有するUSB側・ATAコマンド処理・起動要件・切り替え境界 | 提案 | 2026-12-18 |
| [再構成型AI半導体の仮想実装（Lv0 仕様）](designs/reconfig-ai-chip/README.md) | 回路の書き換えと推論の整合性（新規性の主張の範囲） | 提案 | 2026-12-23 |

## 関連する規則（リポジトリ直下・`.claude/`）

| 規則 | 何が分かるか |
| --- | --- |
| [README](../README.md) | Lv0〜Lv3の定義、Issueから製品までの流れ、ディレクトリ構成 |
| [CLAUDE.md](../CLAUDE.md) | AIの作業規則（コメント、実装の委譲、レビュー、検査） |
| [Issue運用ルール](../.github/CONTRIBUTING.md) | 優先度（P0〜P4）と Issue の書き方 |
| `.claude/cloud-rules/DESIGN_DOCS_RULES.md` | 設計書の構成と完了条件 |

## 判断記録

- まだ判断記録（ADR）はありません。設計判断を残すときは、`.claude/cloud-rules/ADR_TEMPLATE.md` を使って追加し、ここへ一覧を載せます。

## 検証

- 目次・リンクの検査は `python3 tools/check_docs.py docs` と `python3 tools/check_links.py` で行います。
- CIでは `.github/workflows/ci.yml` が Markdown と JSON の UTF-8 を検査します。
