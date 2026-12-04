# Payments（入金管理）List 設計案

- **状態**: 12月以降の設計案（docs のみ・LOW）。11/30 MVP の範囲外
- **追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)
- **背景**: Salesforce 棚卸しで入金管理が 1,056 件あり、売上と連動する業務コアと判明（件数は PO 提供の棚卸し結果。本書では実データを扱わない）
- **更新**: schema 追加（`Payments`）に伴い、列名・選択肢・遷移規則は [payment_management_design](../payments/payment_management_design.md) と `lists.json` を正とする（`Status`→`PaymentStatus`、`PaidDate`→`ReceivedDate`、`ScheduledDate`→`DueDate`、`Notes`→`Memo`。延滞は保存せず導出）。本書の §4 未決事項は引き続き有効
- **関連**: [Opportunities 設計](OPPORTUNITIES_LIST_DESIGN.md) / [Contracts 設計](CONTRACTS_LIST_DESIGN.md) / [UI モック](PAYMENT_UI_MOCK.md) / [移行計画](PAYMENT_MIGRATION_PLAN.md)

> [!CAUTION]
> 設計案であり、List/schema の変更、実機適用、実通信、データ移行、権限変更は含まない。schema PR は HIGH として独立レビューを受け、実機適用は PO 承認後に別途判断する。例示はすべて架空。

## 1. 目的と設計原則

- 入金は必ず顧客と工事に紐付け、1工事に複数回（契約金/中間金/完成金/追加）の入金を持てるようにする。
- 入金レコードは**請求・入金の事実**を表す。会計の正本（旧 Lists＋Excel v2、PO決定 #6）の代替ではなく、工事単位の入金進捗の参照用とする。売上計上額（`WorkHistory.Amount`）とは別概念として扱う。
- 履歴を上書きしない。キャンセルは行削除ではなく `Status=キャンセル` で表す。
- 契約 List（`Contracts`）は将来 List のため `ContractId` は任意。

## 2. 列定義案

List 名: `Payments`（表示名案: `入金管理`）。

| 内部名 | 表示名案 | 型 | 必須 | 備考 |
|---|---|---|:---:|---|
| `PaymentId` | 入金ID | Text（PK） | はい | 業務キー。一意・索引。採番規則は schema PR で確定 |
| `CustomerId` | 顧客 | Lookup → `CustomersV1.CustomerId` | はい | |
| `WorkId` | 工事 | Lookup → `WorkHistory.WorkId` | はい | |
| `ContractId` | 契約 | Lookup → `Opportunities`（将来 `Contracts`） | いいえ | 現状は商談を参照。`Contracts` 実装後に参照先を切替える（要 PO/レビュー判断） |
| `PaymentType` | 入金区分 | Choice | はい | 契約金／中間金／完成金／追加／その他 |
| `Amount` | 金額 | Number（円） | はい | 税込/税抜は未確定（§4） |
| `ScheduledDate` | 入金予定日 | DateTime（索引） | はい | 月次集計・延滞判定の軸 |
| `PaidDate` | 入金日 | DateTime | いいえ | 未入金は空 |
| `Status` | 入金状況 | Choice | はい | 予定／請求済／入金済／延滞／キャンセル |
| `InvoiceNumber` | 請求書番号 | Text | いいえ | |
| `Notes` | 備考 | Note | いいえ | 個人情報・口座情報は書かない |
| `RecordedBy` | 記録者 | Person | いいえ | |

## 3. 整合規則（案）

| 規則 | 内容 |
|---|---|
| 入金済の条件 | `Status=入金済` なら `PaidDate` 必須。それ以外は `PaidDate` 空 |
| 延滞 | `ScheduledDate < 基準日` かつ `Status` が予定/請求済 → 延滞。自動付与（Flow/ビュー）か手動かは §4 で決定 |
| 参照整合 | `Payments.CustomerId` は `WorkHistory.CustomerId`（`WorkId` の顧客）と一致すること |
| 残債 | 工事の残債＝基準額 − `Status=入金済` の `Amount` 合計。キャンセルは除外。基準額の正本は §4 |
| 削除 | 行削除は不可（キャンセルで表現）。権限設計は schema PR |

## 4. 未決事項（PO 確認）

1. 残債の基準額（契約額か請求総額か。`Contracts.Amount` か `WorkHistory.Amount` か）。
2. 金額は税込か税抜か。消費税・値引・手数料の扱い。
3. Salesforce 入金管理の実項目名・Status の実値（本案の選択肢は設計者の想定。実画面との突合が必要）。
4. 売上計上（`SalesRecordedOn`）との時点関係（[移行計画 §3](PAYMENT_MIGRATION_PLAN.md)）。
5. 延滞の自動判定を行うか、手動か。
6. 1,056 件の工事紐付けの可否（工事に紐付かない入金の扱い）。

## 5. 受入条件（schema PR）

既存 List の列・選択肢は無変更／合成データのみ／Lookup と金額の意味を明記／schema_diff と関連 CI 成功／独立レビューの指摘解消。
