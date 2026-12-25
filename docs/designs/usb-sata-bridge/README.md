# USB→SATA 変換器（共通仕様）

> 目的: USB 2.0 から SATA デバイスとして見せる変換器のうち、両案で共有する部分の仕様を定めます。
> 状態: 提案
> 最終確認日: 2026-12-18
> 親ページ: [文書の目次](../../README.md)
> 関連: [設計Issue #12](https://github.com/tomiya7688/open-hard-ideas/issues/12)、[詳細Issue #18](https://github.com/tomiya7688/open-hard-ideas/issues/18)、[元の案 #1](https://github.com/tomiya7688/open-hard-ideas/issues/1)

## 要約

- USB メモリを、PC の SATA ポートに接続した SATA デバイスとして見せます。
- 両案（案A: MCU/SoC + 外付け SATA PHY、案B: FPGA の SerDes + オープンな SATA コア）が、同じ上位ロジックを使います。
- この文書は、USB 側、ATA コマンド処理、起動要件、切り替え境界を定めます。SATA の物理層とリンク層は、案ごとの文書で定めます。

## 背景と範囲

- 解決する問題: SATA ポートしかない PC で、USB メモリを起動環境や作業用ディスクとして使えるようにする。
- 対象: 一般消費者向けの製品。BIOS/UEFI からの起動が必要（#12 で決定）。
- 対象外:
  - SATA の物理層（PHY の信号品質、OOB の動作）。案ごとの文書で定めます。
  - USB 3.x、UAS（USB Attached SCSI）。後段の拡張とします。
  - SATA 3 Gbit/s 以上。後段の拡張とします（#12 の推奨）。

## 要件

- 利用者が達成すること: PC の SATA ポートに接続し、BIOS/UEFI から USB メモリの内容で起動する。OS 起動後は、ディスクとして読み書きする。
- 機能要件:
  - USB 2.0 の Mass Storage Class（Bulk-Only Transport）で、ホスト PC と通信する。
  - SCSI コマンドを受け、ATA コマンドに変換して SATA デバイスとして応答する。
  - IDENTIFY DEVICE に相当する応答を返し、PC が容量と機種を認識できるようにする。
- 品質要件・制約:
  - SATA の転送速度は 1.5 Gbit/s（#12 の推奨）。
  - USB 2.0 の実効速度（約 30〜40 MB/s）が上限になる。
- 前提条件: 両案とも、USB 側の処理は同じ実装を使う。

## 設計

### 構成要素と責務

| 要素 | 責務 | 共通か |
| --- | --- | --- |
| USB デバイス層 | USB 2.0 の列挙、Mass Storage Class の BOT（CBW と CSW の処理） | 共通 |
| SCSI→ATA 変換層 | SCSI コマンドを ATA コマンドに変換する（SAT の規則に従う） | 共通 |
| 起動構造 | USB メモリ内の MBR/GPT と EFI システムパーティションの扱い | 共通 |
| 切り替え境界 | 上位ロジックと、SATA の物理層・リンク層との間の型 | 共通（境界の定義） |
| SATA 物理層・リンク層 | OOB、信号、FIS の送受信、CRC | 案ごと |

### 切り替え境界（案ごとに実装する部分の型）

上位ロジックは、次の型だけを使います。案ごとの実装は、この型を満たします。

| 項目 | 型と意味 |
| --- | --- |
| 送信要求 | FIS（フレーム情報構造）の種類と、ペイロード。上位が作り、下位が送る |
| 受信応答 | FIS の種類と、ペイロード。下位が受け、上位が解釈する |
| リンク状態 | 未接続、接続中、エラー。下位が上位へ通知する |
| 初期化 | 電源投入時のリンク確立の開始。完了を上位へ通知する |

- 型の詳細（ビット幅、フィールド名）は、実装時に決めます。ここでは意味だけを定めます。
- 上位ロジックは、案Aと案Bの下位を切り替えても変更しません。

### 処理範囲（USB 側）

- BOT の CBW（コマンドブロック）を受け、コマンドを実行し、CSW（ステータス）を返します。
- 対応する SCSI コマンドは、次の一覧で定めます（未対応コマンドは、CHECK CONDITION で応答します）。

| SCSI コマンド | 対応 | 備考 |
| --- | --- | --- |
| TEST UNIT READY | 対応 | 準備完了の応答 |
| INQUIRY | 対応 | 製品名と機種の応答 |
| REQUEST SENSE | 対応 | エラー情報の応答 |
| READ CAPACITY(10) | 対応 | 容量の応答 |
| READ(10) | 対応 | ATA の READ DMA/PIO に変換する |
| WRITE(10) | 対応 | ATA の WRITE DMA/PIO に変換する |
| MODE SENSE | 要確認 | 起動に必要か、実機の PC で確認する |
| その他 | 未対応 | CHECK CONDITION で応答する |

### ATA コマンド処理

- SCSI から ATA への変換規則は、SAT（SCSI/ATA Translation）に従います。
- IDENTIFY DEVICE の応答は、SATA デバイスとして必要な項目（容量、機種、転送モードの対応）を返します。詳細は実装時に、ATA/ATAPI 仕様の節番号で確認します。
- READ/WRITE は、DMA を優先し、PIO を後段の対応とします（要確認）。
- FLUSH CACHE は、書き込みの完了を保証するため対応します。

### 起動要件

- BIOS/UEFI から起動できるよう、USB メモリ内に次を置きます。
  - MBR または GPT のパーティション表
  - EFI システムパーティション（FAT32）と、ブートローダ
- 起動の確認は、実機の PC の UEFI で行います（シミュレーションでは確認できません）。
- ブートローダと OS の中身は、この変換器の対象外です（USB メモリの利用者が用意します）。

## 動作フロー

1. 電源投入。案ごとの下位が、SATA のリンクを確立する。
2. 上位が、IDENTIFY DEVICE に相当する応答を返す。
3. PC が、USB メモリの内容を読み書きする。
4. 読み書きのエラーは、SCSI の CHECK CONDITION として PC へ返す。

## インターフェース

- 呼び出し元 / 呼び出し先: USB 側（上位）と、SATA 側の下位（案ごと）。切り替え境界で結ぶ。
- API・イベント・永続化: 永続化はしない。USB メモリの内容は、利用者の USB メモリに置く。
- 互換性: USB 2.0 の Mass Storage Class に従う。SATA は 1.5 Gbit/s で動作する。

## 失敗時・運用

- 失敗パターンと復旧:
  - USB の切断: 次の接続で初期化し直す。
  - SATA のリンク切れ: 下位が上位へ通知し、上位は SCSI のエラーとして返す。
  - 書き込み中の電源断: FLUSH CACHE を完了していないデータは保証しない。
- ログ・監視: 実機の検証時に、USB と SATA の状態を記録する方法を、実装時に決めます。
- 移行・ロールバック: 案Aと案Bを切り替えても、上位ロジックは変えません。

## 検証

- 正常系:
  - USB の列挙と、BOT の CBW と CSW の処理（シミュレーションで確認する）。
  - SCSI から ATA への変換の各コマンド（シミュレーションで確認する）。
  - 起動構造（実機の PC の UEFI で確認する）。
- 異常系:
  - 未対応の SCSI コマンドが CHECK CONDITION を返すこと（シミュレーションで確認する）。
  - 切断と再接続（実機で確認する）。
- 性能・セキュリティ:
  - 転送速度が USB 2.0 の上限に近いこと（実機で測る）。
- 完了条件:
  - 共通部分のシミュレーションが通ること。
  - 起動の確認が、実機の PC で通ること。
  - 案ごとの物理層の確認は、それぞれの案の文書で定めます。

## 未解決事項

- MODE SENSE が起動に必要か（実機の PC で確認する）。
- READ/WRITE の PIO 対応の要否。
- 基板を案Aと案Bで1枚にまとめるか。
- 案Aと案Bの両方を作る方針（利用者の決定）。共通部分（USB BOT、ATA処理、起動構造）はシミュレーションで一度検証し、両案で共有する。物理層（PHY の信号品質、OOB、実機の PC との互換）は、案ごとに実機で検証する。
- 各仕様書の節番号（USB BOT、SAT、ATA/ATAPI、UEFI）の確認。

## 関連資料

- 関連機能: [元の案 #1](https://github.com/tomiya7688/open-hard-ideas/issues/1)、[設計Issue #12](https://github.com/tomiya7688/open-hard-ideas/issues/12)、[詳細Issue #13（PHY の入手性）](https://github.com/tomiya7688/open-hard-ideas/issues/13)
- 参照する規格: USB Mass Storage Class（Bulk-Only Transport）、SAT（SCSI/ATA Translation）、ATA/ATAPI、UEFI 仕様（いずれも節番号は要確認）
- 実装とテストの場所: まだありません。
