# Contracts List 設計案

**状態**: Sprint 2 の schema PR に向けた設計案（docs のみ）  
**追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)  
**基準**: `origin/main` `fed26a9`（2026-11-27）

> [!CAUTION]
> 本書は設計案であり、List/schema の変更・実機適用・移行・実データの使用は含まない。schema PR は HIGH として独立レビューを受け、実機適用は #11 の初回 live 承認後に別途判断する。

## 1. 目的と設計原則

PR #101 は WorkHistory に契約状況・契約日を持たせたが、1工事につき1組の状態・日付しか記録できない。追加契約や変更契約を独立した契約として履歴管理し、1工事に複数契約を持てるよう `Contracts` List を設ける案である。

- 契約は必ず顧客と工事に紐付ける。商談との紐付けは任意。
- 本契約・追加契約・変更契約を別レコードで表し、変更履歴を上書きしない。
- `Amount` は当該契約レコードの金額。工事全体の確定売上や原価・粗利と同一視しない。
- Salesforce 実項目・契約の業務ルールは未突合。schema PR 前に PO が確認する。

## 2. List と列定義案

List 名: `Contracts`。列型は SharePoint 標準列型を想定する。

| 内部名 | 表示名案 | 型 | 必須 | 備考 |
|---|---|---|:---:|---|
| `ContractId` | 契約ID | Text | はい | 業務キー。採番・一意性の実装方法は schema PR で確定 |
| `Title` | 契約名 | 標準 Title / Text | はい | SharePoint 標準列 |
| `CustomerId` | 顧客 | Lookup → `CustomersV1.CustomerId` | はい | 契約の顧客 |
| `WorkId` | 工事 | Lookup → `WorkHistory.WorkId` | はい | 契約の対象工事 |
| `OpportunityId` | 商談 | Lookup → `Opportunities.OpportunityId` | いいえ | 商談を経由しない契約を許容 |
| `ContractType` | 契約種別 | Choice | はい | 本契約／追加契約／変更契約 |
| `Status` | 契約状況 | Choice | はい | 未契約／仮契約／本契約／解約 |
| `Amount` | 契約金額 | Number（円） | いいえ | 当該契約単位。原価は本設計の対象外 |
| `SignedOn` | 契約日 | DateTime | いいえ | 未署名・移行情報欠損を許容 |
| `EffectiveFrom` | 契約開始日 | DateTime | いいえ | 任意 |
| `EffectiveTo` | 契約終了日 | DateTime | いいえ | 任意 |

## 3. WorkHistory の既存列との関係

PR #101 で WorkHistory に `ContractStatus`（未契約／仮契約／本契約／完了／解約）と `ContractSignedOn` が追加済み（実機未適用）。新 List では `Contracts.Status` と `Contracts.SignedOn` が契約レコードごとの状態・署名日を持ち、WorkHistory 列は工事全体の集約値を表す用途に限る案とする。

**推奨: 移行期間は併存し、集約規則を決めた後に非推奨化する。** `ContractStatus` は「完了」を含み、新 List の指定値とは意味が異なる。単純な値コピーはせず、完了状態を契約状態に写す場合の定義を PO が確認する。`ContractSignedOn` も複数契約の日付を1つに集約できないので、初回本契約日など規則を決めるまで機械移行しない。

移行設計では、(a) 各契約レコードを作る、(b) 顧客・工事・商談との参照整合を確認する、(c) WorkHistory の旧列は照合用に保持する、(d) 集約規則と切替日が承認された後に新規入力を停止する、の順とする。既存値の変更・削除は行わない。削除は将来の別判断とする。

## 4. 未決事項・受入条件

- Salesforce の契約オブジェクト・追加契約／変更契約の関係と実項目（PO 提供待ち）。
- `OpportunityId` Lookup の一貫性（商談の CustomerId が契約と一致するか）をどう検証するか。
- 解約後の金額の扱い、変更契約時に旧契約を維持する Status、期間の重複可否。
- WorkHistory の売上列・`ContractCode` と `Contracts.Amount` の意味の切り分け。確定売上の集約元は別途定義する。
- `EffectiveFrom` が `EffectiveTo` 以下であること等の範囲検証をどこで担保するか。

schema PR の受入条件: 既存 List の列・選択肢は無変更、合成データのみ、Lookup と金額の意味が明記済み、schema_diff と関連 CI が成功、独立レビューの指摘を解消すること。
