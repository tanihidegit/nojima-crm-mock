# 月次入金スナップショット運用手順

> 本書は `MonthlyPaymentsSnapshot` / `MonthlyPaymentsSnapshotLine` の設計上の操作手順である。SharePoint 実機やフローの設定値、ID採番規則はここでは確定しない。未確定の値は推測せず、オーナー確認事項として扱う。

## 1. 実施時期と対象期間

締め対象月の末日後、翌月初の経理確認・承認後に実施する。月末が休日の場合も対象年月は暦月で固定し、処理日が翌営業日になっても `MonthEndSnapshotDate` は対象月末日 23:59:59（JST）時点を表す。月末時点の値を確保できない場合は推測で補わず、オーナー確認事項として保留する。

## 2. サマリレコードの作成

1. 対象月の `MonthlyPaymentsSnapshot` が存在しないことを `PeriodYearMonth` で検索する。同列は unique のため、既存なら新規作成せず §5 に従う。
2. `PeriodYearMonth` は西暦4桁＋月2桁のテキスト `YYYYMM` とする。例: 2026年12月は `202612`。
3. `SnapshotId` は必須かつ unique。採番規則は未確定のため、承認済み規則をオーナーに確認する。内部 item ID や仮値で代用しない。
4. `SnapshotDate` に作成日時を記録する。対象 `Payments` は設計書 §5.1 の月末時点の値を用い、各対象行の `PaymentId` を明細に保存する。
5. `payment_management_design.md` §5 の定義に従い、当月の請求予定は `DueDate` 対象月の `Amount` 合計（`PaymentStatus=取消` を除外）、入金実績は `ReceivedDate` 対象月の `ReceivedAmount` 合計とする。期末未回収額・件数も同設計に従って確認し、売上額とは扱わない。
6. 追加工事費も Payments の行として同じ条件で集計する。`WorkClass` 別計上の分類方法や税込／税抜はスキーマで定義されていないため、オーナー確認事項とし推測の区分を作らない。
7. `PaymentCount`、`OverduePaymentCount`、各総額を確認し、必要に応じ `GeneratedBy` と `Notes` を記録する。Notes に機微情報を記載しない。

## 3. 明細レコードの起票

対象 Payments ごとに `MonthlyPaymentsSnapshotLine` を1行作成する。`SnapshotId` は親サマリ、`PaymentId` は元 Payments の値とし、次の10凍結フィールドを月末時点の値で保存する（設計書 §5.1）。

| フィールド | 記録する値 |
|---|---|
| `PaymentId` | 元 Payments の `PaymentId` |
| `WorkCode` | 月末時点の値 |
| `CustomerCode` | 月末時点の値 |
| `Amount` | 月末時点の値 |
| `ReceivedAmount` | 月末時点の値 |
| `PaymentStatus` | 月末時点の値 |
| `DueDate` | 月末時点の値 |
| `InvoiceDate` | 月末時点の値 |
| `ReceivedDate` | 月末時点の値 |
| `MonthEndSnapshotDate` | 対象月末日 23:59:59（JST） |

`SnapshotLineId` は必須かつ unique。採番規則が未確定ならオーナー確認とし、機械値・仮値を生成しない。元 Payments が後日更新されても保存済み明細を更新しない。

## 4. 重複確認と締め後検証

- 書込前に対象 `SnapshotId` の明細を検索し、`(SnapshotId, PaymentId)` ペアが重複しないことを確認する。これは application / Power Automate 層の責務であり、`contract.py` は `SnapshotLineId` の単一行検証のみを担う。
- 再実行時は既存ペアを重複挿入せず、保存値を照合する。不一致や競合があれば停止して経理責任者へ確認する。
- 完了後、対象件数、各総額、未回収額、期日超過件数を Payments の対象集合と独立照合する。明細の親子ID、凍結値、件数・合計を確認し、実行日時・対象年月・結果・例外・確認者を記録する。

## 5. 既存スナップショットの参照と修正

- `MonthlyPaymentsSnapshot` を `PeriodYearMonth` または `SnapshotId` で検索し、サマリ値・作成日時を確認する。明細は `MonthlyPaymentsSnapshotLine` を `SnapshotId` で絞り、必要に応じ `PaymentId` で元 Payments と照合する。
- 修正時は原因・対象期間・影響明細を記録し、経理責任者の承認を得る。既存行を削除・上書きして履歴を失わせない。`PeriodYearMonth` は unique のため同じ年月のサマリを追加作成せず、訂正方法と承認記録の置き場所をオーナーに確認する。
- 訂正方式が承認された場合は変更前後の値・理由・実施者・承認者を記録し、サマリ、明細、重複ペア、件数・金額を再検証する。方式が確定するまでは更新を保留する。

## 6. オーナー確認事項

`SnapshotId` / `SnapshotLineId` の採番、WorkClass 別の追加工事費分類、金額の税込／税抜、訂正時の履歴保持・承認記録方法を確定する。業務IDやタイトル表記を追加する場合は [業務ID採番・タイトル表記ルール](../conventions/business_id_naming.md) に従い、不明な値を機械値で補わない。
