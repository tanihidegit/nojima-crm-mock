# 入金管理 移行計画（Salesforce 1,056 件 → Payments）

- **状態**: 計画案（docs のみ・LOW）。移行の実行・実データの記載は含まない
- **追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)
- **前提**: [Payments List 設計](PAYMENT_LIST_DESIGN.md)。Salesforce の実項目名は未突合のため、下表の「SF 項目（想定）」は**仮**。

> [!CAUTION]
> 本書は実データ・実顧客名・口座情報を含まない。移行は PO 承認・HIGH レビュー後の別作業であり、本 PR では実行しない。

## 1. 項目マッピング（案）

| Payments 列 | SF 項目（想定・要突合） | 変換規則 | 欠損時 |
|---|---|---|---|
| `PaymentId` | 入金管理 レコード番号 | 接頭辞付与し一意化（例 `P-` + 連番）。SF ID の保持列は schema PR で検討 | 採番 |
| `CustomerId` | 取引先（顧客番号） | CustomersV1 の移行済 CustomerId で解決 | 取込保留（要確認リスト） |
| `WorkId` | 工事/商談への参照 | WorkHistory.WorkId へ対応表で解決 | 保留。紐付かない入金の扱いは PO 判断（設計 §4-6） |
| `ContractId` | 契約/商談 | 任意。Opportunities 側 ID で解決できる場合のみ | 空 |
| `PaymentType` | 入金種別 | 契約金/中間金/完成金/追加/その他へ写像。写像表は PO 確認 | その他 |
| `Amount` | 金額 | 円整数。税区分は設計 §4-2 の決定に従う | 保留 |
| `ScheduledDate` | 入金予定日 | タイムゾーン（JST）を明示して変換 | 必須のため保留 |
| `PaidDate` | 入金日 | 空許容 | 空 |
| `Status` | 入金状況 | 予定/請求済/入金済/延滞/キャンセルへ写像 | 保留 |
| `InvoiceNumber` | 請求書番号 | そのまま | 空 |
| `Notes` | 備考 | 個人情報・口座情報は除去 | 空 |
| `RecordedBy` | 作成者 | 担当者対応表で解決 | 空 |

## 2. 手順（案）

1. **項目突合**: SF の入金管理の実項目・選択肢値を PO と確認し、本表の「想定」を確定。
2. **キー対応表の作成**: SF 顧客/工事 ID → CustomersV1/WorkHistory の対応表（合成データでリハーサル）。
3. **ドライラン**: 合成データで変換スクリプトを検証。件数突合（1,056 件 = 取込 + 保留 + 除外）。
4. **品質ゲート**: 必須欠損・Lookup 未解決・金額合計差・重複 `PaymentId` を 0 または理由付き保留にする。
5. **本番取込**: PO 承認後、別 PR/手順で実施（本計画の範囲外）。ロールバック用に取込単位の識別子を付ける（schema PR で検討）。

## 3. WorkHistory 売上計上日との整合

既存: `WorkHistory.Amount`（売上計上額）・`SalesRecordedOn`（売上計上日）。

| 論点 | 方針案 |
|---|---|
| 責務 | `SalesRecordedOn`＝売上を計上した日、`Payments.PaidDate`＝入金があった日。**別概念**で、一方から他方を導出しない |
| 時点ずれ | 売上計上月と入金月は一致しないのが通常。月次ダッシュボードは両系列を併記（[UI §2](PAYMENT_UI_MOCK.md)） |
| 金額 | 工事ごとの入金（入金済+請求済+予定）合計と `WorkHistory.Amount` を突合し、差異は「要確認」リスト化。追加工事・値引があり得るため完全一致は強制しない |
| 異常候補の抽出（案） | `SalesRecordedOn` ありで入金合計 0 の工事、入金済合計が `Amount` を超える工事 |
| 運用値の確認 | `SalesRecordedOn` に運用で値が入っているかは未確認（[月次適用手順](../dashboard/MONTHLY_SALES_APPLY_PROCEDURE_PO_APPROVAL.md)）。未入力の間は `CompletedOn` で代替 |
| 既存列 | 変更しない。`SalesRecordedOn` の入力運用ルールは別途 PO 決定 |

## 4. リスク

| リスク | 対策 |
|---|---|
| 工事に紐付かない入金 | 保留リストで PO 判断。暫定の「未分類工事」は作らない |
| 顧客名寄せ未完 | 統合済顧客の CustomerId を移行後 ID に変換する対応表を使う |
| 金額・税区分の誤り | 件数だけでなく金額合計も SF と突合 |
| 二重の「売上」表示 | 売上正本は旧 Lists（PO決定 #6）。入金は参考表示と注記 |

## 5. 未決事項

[設計書 §4](PAYMENT_LIST_DESIGN.md) の 1〜6、および SF 実項目・選択肢値の提供（PO 待ち）。
