# Salesforce → Payments（入金管理）列マッピング設計

- **状態**: 設計案＋dry-run 試作（HIGH・独立レビュー必須）。実データ移行・SharePoint 書込・schema 変更は**含まない**。
- **追跡**: [Issue #60](https://github.com/tanihidegit/nojima-crm-mock/issues/60) / [Issue #114](https://github.com/tanihidegit/nojima-crm-mock/issues/114)。PR #221 Codex Round 1 の「sf_to_crm の入金列写像は別 PR」への対応。
- **正本**: 変換先は `provisioning/schema/lists.json` の `Payments`（[設計書](../payments/payment_management_design.md)）。列名・選択肢は変更しない。
- **実装**: `tools/migration/sf_to_crm.py` の `convert_payments()`（`--payments` 指定時のみ動作、既定は無効）。テスト計画は [sf_to_crm_payments_test_plan.md](sf_to_crm_payments_test_plan.md)。

> [!CAUTION]
> SF 側に入金専用オブジェクトがあるかは**未確認**（棚卸し結果にも入金実体の記録なし）。下表の SF 列は**仮置き**で、実データ項目の提供後に確定する。実データ・口座情報・顧客名は本書にもレポートにも載せない。

> [!NOTE]
> 依頼テキストの列名（`PaymentId` 以外）と schema の差異: 実 schema の列名を正とする。`WorkId` は **Lookup→WorkHistory**、`CustomerId` も必須 Lookup、`WorkCode`/`CustomerCode` は冗長 Text。状態は `PaymentStatus`（請求前/請求中/入金済/一部入金/未入金/取消）で「延滞」は保存しない。`PaymentId` は `^PAY-[0-9]{4,}$`。

## A-1. SF 側ソース候補

| # | 候補 | 状態 | 方針 |
|---|---|---|---|
| 1 | Opportunity（`Amount`／`CloseDate`／`StageName`） | 既存ツールの入力に商談列あり。ただし `Amount` は現状**未使用**（`ALWAYS_MANUAL`） | 試作の既定ソース。1 商談 = 最大 1 Payments 行。分割入金は表せないため PO 確認 |
| 2 | カスタム入金オブジェクト（`入金__c`／`Payment__c` 等） | 存在未確認 | あれば**最優先**（1 入金 = 1 行で schema と粒度が一致）。列は実項目で再定義 |
| 3 | Case／Activity に入金記録 | 存在未確認 | 自動移行しない。自由記述は個人情報混入リスクが高く、手動確認キューへ回す |

**確認事項（PO／SF 管理者）**: ① 入金オブジェクトの有無と項目一覧、② 商談 `Amount` が税込か税抜か（schema 側も未決）、③ `Payment_Received_Date__c`・`Amount_Received__c`・`Payment_Method__c` の実在と選択肢値、④ 分割入金（契約金／中間金／最終金）の SF 側データ構造、⑤ `CloseDate` と `DueDate`（支払期日）の対応関係。

> 上記 ③〜⑤ は**未確認**。確認できるまで本ツールは保守的な既定動作（入金事実を作らない・期日は推定扱い）を取る。

## A-2. マッピング表（推定）

| SF 列（仮） | Payments 列 | 変換ルール | 実装 |
|---|---|---|---|
| 採番（SF ID は流用しない） | `PaymentId` | SF 商談 ID 昇順で `PAY-0001…`。入力順に依存せず冪等。SF 商談 ID は `Memo` に `SF:<ID>` で保持（schema に SF ID 列が無いため） | ○ |
| `Opportunity.Id` | `WorkId`／`WorkCode` | `id_crosswalk.works`（SF 商談→WorkHistory）で解決。未解決は出力せず手動確認 | ○ |
| `Account.Id` | `CustomerId`／`CustomerCode` | `id_crosswalk.customers` で解決。Lookup と冗長コードは同値 | ○ |
| `Opportunity.Amount` | `Amount` | **`Decimal`（float を介さない）**。カンマ・¥・円を除去し NFKC 正規化、`1234567.89` の端数を保持。CSV へも文字列のまま出力（指数表記・丸めなし）。空・非数・0 以下は出力せず手動確認 | ○ |
| `Opportunity.CloseDate` | `DueDate` | `YYYY-MM-DD`（暦日検証あり、後述 §A-5）。**推定**（受注日 ≠ 支払期日の可能性、PO 確認）。不正日付は空＋確認 | ○ |
| `Payment_Received_Date__c` | `ReceivedDate` | 列があれば直接（暦日検証あり）。無ければ空。**単独では入金事実にならない**（`Amount_Received__c` とセットで評価） | ○ |
| `Amount_Received__c`（仮） | `ReceivedAmount` | 明示の入金額。`Decimal`。ステージからは**決して導出しない**（§A-1b） | ○ |
| `Opportunity.StageName` | `PaymentStatus` | **PO 承認済み読替え表**（`--payments-map` の `status`）。未登録は出力せず手動確認（既存 value-map と同方針）。**`Closed Won` は 入金済 にしない**（§A-1b） | ○ |
| `Payment_Method__c` | `PaymentMethod` | 読替え表（`method`）。未登録は空＋確認 | ○ |
| `Opportunity.Description` | `Memo` | **転記しない**（個人情報混入の恐れ）。依頼案の「一部抜粋」は PO 判断待ち | — |
| — | `InvoiceDate`／`BankAccount` | 空欄（口座情報は移行しない） | ○ |
| — | `RunId` | `--run-id`（ロールバック単位） | ○ |

`StageName` の読替え例（`samples/sample_payments_map.json`、**架空・例示のみ**）: `Closed Won→請求前`、`Negotiation→請求中`、`Collection→未入金`。実運用の表は PO が承認する。「延滞」は選択肢に無く、`DueDate` から導出する（設計書 §4.3）。

## A-1b. 入金事実の確認フロー（Codex PR #225 R1 指摘1）

**入金事実は SF 商談ステージ（Closed Won）から自動推定しない。** 明示の SF 入金項目（`Payment_Received_Date__c` と `Amount_Received__c` の**両方**）があればそれを使い、なければ `PaymentStatus` は 請求前／請求中 止まりで `ReceivedAmount`・`ReceivedDate` は**空**にする。

| SF の状態 | CRM `PaymentStatus` | `ReceivedAmount` |
|---|---|---|
| Closed Won（商談成立）のみ | **請求前**（請求済みと分かる別ソースがあれば 請求中）。入金済へは**自動変換しない** | 空（0 にもしない） |
| 読替え表が 入金済／一部入金 を返したが入金項目なし | **請求中へ戻す**＋`RECEIVED_EVIDENCE_MISSING` | 空 |
| 入金日＋入金額あり、入金額＝請求額 | 入金済 | 入金額（`Decimal`） |
| 入金日＋入金額あり、0＜入金額＜請求額 | 一部入金（表が 入金済 でも補正し `RECEIVED_STATUS_AMOUNT_MISMATCH`） | 入金額 |
| 入金額＞請求額 | 請求中へ戻す＋`RECEIVED_AMOUNT_EXCEEDS_AMOUNT`（事実不明） | 空 |
| 入金項目はあるが 入金済／一部入金 以外の状態 | 状態を維持し入金日・額は捨てる＋`RECEIVED_DATE_STATUS_MISMATCH` | 空 |

## A-3. PaymentType の推定

1. `--payments-map` の `type`（SF `Opportunity.Type` → 契約金／中間金／最終金／追加工事費／小口／その他）で読み替える。
2. 未登録・不明は **`その他` で仮置き**し、`PAYMENT_TYPE_UNRESOLVED` として PO 確認キューへ。StageName からの自動推定は**しない**（誤分類が 契約金/最終金 の件数上限ルール（設計書 §3.3）を壊すため）。
3. 1 商談 1 行の制約上、契約金＋中間金＋最終金の分割は復元できない。候補 2（入金オブジェクト）が無い場合は分割行の作成を PO 運用に委ねる。

## A-4. エラーハンドリング

出力しない（`手動確認_PAYMENTS_UNRESOLVED.csv` のみ）／出力して確認の 2 種。キューは件数・行番号・SF 商談 ID・コードのみ（氏名・住所を載せない）。

| コード | 条件 | 扱い |
|---|---|---|
| `LOOKUP_UNRESOLVED` | 商談が工事に、または Account が顧客に未解決（`WorkHistory`／`CustomersV1` 不一致） | 出力しない |
| `AMOUNT_INVALID` | 金額が空・非数・0 以下 | 出力しない |
| `STATUS_UNMAPPED` | 読替え表が未承認／未登録 | 出力しない |
| `DUPLICATE_OPPORTUNITY_ID` | 同一商談 ID で内容が異なる行 | 先頭のみ採用 |
| `INVALID_DATE` | 日付不正（書式違反、または暦日として存在しない日付。§A-5） | 該当日付を空にして出力（手動確認キューへ） |
| `RECEIVED_DATE_STATUS_MISMATCH` | 入金日／入金額あり、状態が 入金済/一部入金 以外 | 入金日・額を空にして出力 |
| `RECEIVED_EVIDENCE_MISSING` | 読替え表が 入金済/一部入金 を返したが、入金日＋入金額がない | 請求中に戻し、`ReceivedAmount` 空で出力して確認 |
| `RECEIVED_AMOUNT_EXCEEDS_AMOUNT` | 入金額が請求額を超過 | 請求中に戻し、`ReceivedAmount` 空で出力して確認 |
| `RECEIVED_STATUS_AMOUNT_MISMATCH` | 読替え状態と入金額の大小が不一致 | 入金額に合わせて 入金済／一部入金 に補正して出力 |
| `PAYMENT_TYPE_UNRESOLVED`／`METHOD_UNMAPPED` | 種別・支払方法が読替え不能 | 仮置き／空で出力して確認 |

- **読替え表の変換先**が schema の選択肢に無い場合は中止（`PAYMENT_MAP_TARGET_NOT_IN_CHOICES`。選択肢追加は別 PR）。
- **文字コード**: 入力は既存の `read_input`（UTF-8／BOM 付き／CP932）。金額は NFKC 正規化（全角数字対応）。出力は UTF-8・LF。
- **個人情報**: 既存の `scan_sensitive`（電話・メール・郵便番号）が入力全体に先行し、検出時は出力せず中止（終了コード 3）。
- 状態遷移不変条件（設計書 §4.2）の完全検証は、投入側ローダー（`tools/loader`）に委ね、本ツールは入力起因の矛盾のみ拾う。

## A-5. 日付フォーマット仕様（Codex PR #225 R1 指摘3）

- 保持形式は **ISO 8601 の日付 `YYYY-MM-DD`**。入力は `YYYY-MM-DD`／`YYYY/M/D`／ISO 日時（`T`・空白以降は無視）。
- **暦日検証**: `datetime.date` で検証し、存在しない日付（`2026-02-30`、`2025-02-29`、4/31 等の月末超過、13 月、0 月・0 日）は `INVALID_DATE`。閏日（`2024-02-29`）は有効。不正値は空にして**手動確認キュー**（Payments は `手動確認_PAYMENTS_UNRESOLVED.csv`、既存 3 List は `migration_report.json` の issues）へ。
- **タイムゾーン**: SF の Date 項目（`CloseDate` 等）は TZ なし。DateTime 項目（`Account.CreatedDate` 等、UTC 保存）は**書かれた日付部分をそのまま採用し JST への換算はしない**（日付が前後する可能性があるため、JST 基準が必要な項目は PO 確認）。

## A-6. 出力順序（Codex PR #225 R1 指摘4）

`--payments` 指定時の CLI は、既存 3 List＋レポート＋Payments を**すべて変換・検証してから**まとめて書く。

1. 入力検証（架空確認・個人情報検出）→ 既存 3 List の変換 → Payments の変換 → `validate_payments()`。
2. 途中でどれかが失敗（読替え表の変換先不正、Payments の整合違反、既存出力ファイルの存在 等）なら**何も書かない**（部分的な出力セットを作らない）。
3. `--check-only` は 1 まで実施して**何も書かずに**終了（dry-run 用の別フラグ）。

`validate_payments()` の検査: 列順、`PaymentId` 形式・一意、選択肢、`Amount`＞0（`Decimal`）、`ReceivedAmount`≦`Amount`、入金済/一部入金 には入金日＋入金額が必須、それ以外の状態に入金日・額が残らないこと、日付の暦日。なお手動確認キューの件数は FAIL 条件ではない（キューは PO 確認用の正規出力）。

## 運用・範囲

- **dry-run のみ**。`--payments` は既定で無効、通信・書込（SF／SharePoint／M365）なし。既存 3 List の出力・レポートは**無変更**（既存 expected_outputs 不変）。
- 本番投入は PO 承認・#11 承認後の別 PR。`schema.json`／`lists.json` は変更しない（contract hash 不変のため sanity の更新も不要）。
- 未決事項: A-1 確認事項 ①〜⑤（`Payment_Received_Date__c`／`Amount_Received__c` の実在、`CloseDate`↔`DueDate`、分割入金の SF 側構造を含む）、`Memo` の扱い、`StageName`／`Type` の読替え表承認。
