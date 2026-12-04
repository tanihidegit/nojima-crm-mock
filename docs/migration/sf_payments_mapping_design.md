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

**確認事項（PO／SF 管理者）**: ① 入金オブジェクトの有無と項目一覧、② 商談 `Amount` が税込か税抜か（schema 側も未決）、③ `Payment_Received_Date__c`・`Payment_Method__c` の実在と選択肢値、④ 分割入金の持ち方。

## A-2. マッピング表（推定）

| SF 列（仮） | Payments 列 | 変換ルール | 実装 |
|---|---|---|---|
| 採番（SF ID は流用しない） | `PaymentId` | SF 商談 ID 昇順で `PAY-0001…`。入力順に依存せず冪等。SF 商談 ID は `Memo` に `SF:<ID>` で保持（schema に SF ID 列が無いため） | ○ |
| `Opportunity.Id` | `WorkId`／`WorkCode` | `id_crosswalk.works`（SF 商談→WorkHistory）で解決。未解決は出力せず手動確認 | ○ |
| `Account.Id` | `CustomerId`／`CustomerCode` | `id_crosswalk.customers` で解決。Lookup と冗長コードは同値 | ○ |
| `Opportunity.Amount` | `Amount` | 円整数（カンマ・¥・円を除去）。空・非数・0 以下は出力せず手動確認 | ○ |
| `Opportunity.CloseDate` | `DueDate` | `YYYY-MM-DD`。**推定**（受注日 ≠ 支払期日の可能性、PO 確認）。不正日付は空＋確認 | ○ |
| `Payment_Received_Date__c` | `ReceivedDate` | 列があれば直接。無ければ空 | ○ |
| `Opportunity.StageName` | `PaymentStatus` | **PO 承認済み読替え表**（`--payments-map` の `status`）。未登録は出力せず手動確認（既存 value-map と同方針） | ○ |
| `Payment_Method__c` | `PaymentMethod` | 読替え表（`method`）。未登録は空＋確認 | ○ |
| `Opportunity.Description` | `Memo` | **転記しない**（個人情報混入の恐れ）。依頼案の「一部抜粋」は PO 判断待ち | — |
| （導出） | `ReceivedAmount` | `入金済` のみ `Amount`。`一部入金` は実額が SF から特定できないため空欄＋確認 | ○ |
| — | `InvoiceDate`／`BankAccount` | 空欄（口座情報は移行しない） | ○ |
| — | `RunId` | `--run-id`（ロールバック単位） | ○ |

`StageName` の読替え例（`samples/sample_payments_map.json`、**架空・例示のみ**）: `Closed Won→入金済`、`Negotiation→請求中`、`Collection→未入金`。実運用の表は PO が承認する。「延滞」は選択肢に無く、`DueDate` から導出する（設計書 §4.3）。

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
| `INVALID_DATE` | 日付不正（`YYYY-MM-DD`／`YYYY/M/D`／ISO 時刻付きのみ可） | 該当日付を空にして出力 |
| `RECEIVED_DATE_STATUS_MISMATCH` | 入金日あり、状態が 入金済/一部入金 以外（なお「入金日あり・金額ゼロ」は `AMOUNT_INVALID` で先に除外） | 入金日を空にして出力 |
| `RECEIVED_DATE_MISSING` | 入金済/一部入金 で入金日なし | 出力して確認 |
| `RECEIVED_AMOUNT_UNKNOWN` | 一部入金の入金済額不明 | 空欄で出力して確認 |
| `PAYMENT_TYPE_UNRESOLVED`／`METHOD_UNMAPPED` | 種別・支払方法が読替え不能 | 仮置き／空で出力して確認 |

- **読替え表の変換先**が schema の選択肢に無い場合は中止（`PAYMENT_MAP_TARGET_NOT_IN_CHOICES`。選択肢追加は別 PR）。
- **文字コード**: 入力は既存の `read_input`（UTF-8／BOM 付き／CP932）。金額は NFKC 正規化（全角数字対応）。出力は UTF-8・LF。
- **個人情報**: 既存の `scan_sensitive`（電話・メール・郵便番号）が入力全体に先行し、検出時は出力せず中止（終了コード 3）。
- 状態遷移不変条件（設計書 §4.2）の完全検証は、投入側ローダー（`tools/loader`）に委ね、本ツールは入力起因の矛盾のみ拾う。

## 運用・範囲

- **dry-run のみ**。`--payments` は既定で無効、通信・書込（SF／SharePoint／M365）なし。既存 3 List の出力・レポートは**無変更**（既存 expected_outputs 不変）。
- 本番投入は PO 承認・#11 承認後の別 PR。`schema.json`／`lists.json` は変更しない（contract hash 不変のため sanity の更新も不要）。
- 未決事項: A-1 確認事項 ①〜④、`CloseDate`→`DueDate` の妥当性、`Memo` の扱い、`StageName`／`Type` の読替え表承認。
