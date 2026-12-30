# 有償小口リフォーム運用フロー設計

> 状態: 設計（docs のみ・LOW）。運用ルールの設計であり、フォーム・自動化・schema・テナント権限の変更は含まない。根拠: 2026-11-29 PO 決定 Item #39、Refs #60。
> 関連: [商談→工事遷移](opportunity_to_work_transition.md)、[Payments 設計](../payments/payment_management_design.md)、[商談成約→Payments生成](opportunity_to_payments_generation.md)、[AfterService 設計](../roadmap/AFTER_SERVICE_LIST_DESIGN.md)、[AfterService 移行計画](../roadmap/AFTER_SERVICE_MIGRATION_PLAN.md)。

## 1. 目的と範囲

有償小口リフォームとは、既築の `Properties` に対して行う単発または短期の有償リフォーム工事を指す。受付から見積、受注、施工、完了、請求までの工事記録の正本は `WorkHistory`（`WorkClass=小口`）とする。

- 対象外: 新築工事（`WorkClass=通常`、`WorkType=新築`）、引渡後の無償点検・不具合・クレーム・保証対応（`AfterService`）。
- 金額の大小だけで振り分けない。売上・原価・入金を伴う工事として受注するか、引渡後サービスとして対応するかで判定する。
- アフター受付から有償修繕へ発展した場合は `AfterService` の記録を残し、別途 `WorkHistory` を作成して `RelatedWork` / `RelatedWorkCode` で関連付ける。金額を二重計上しない。

## 2. スキーマ上の前提と責務

`provisioning/schema/lists.json` の WorkHistory では `WorkClass` は必須 Choice（`通常` / `小口`）、`WorkStatus` は必須 Choice（`デザイナー打合せ開始`、`図面確定`、`建築確認申請許可済み`、`デザイナー打合せ完了`、`発注会完了`、`着工`、`上棟`、`大工完了`、`引き渡し`）。完了値は現行スキーマの `引き渡し` を使う。`Amount`、`CompletedOn`、`StartDate`、`Property` / `PropertyCode` は任意列であるため、本運用では既築物件の両参照を確認し、受注後に合意金額、着工日、完了引渡日を記録する。

| 領域 | 正本・責任 |
|---|---|
| 受付・工事・売上 | `WorkHistory`。`WorkClass=小口` とし、物件・顧客を正しく関連付ける |
| 見積・承諾 | 営業担当が顧客提示と承諾の事実を記録し、工事担当へ引き継ぐ |
| 引渡後の無償対応 | `AfterService`。`WorkHistory` の工事売上として登録しない |
| 請求・入金 | `Payments`。工事と顧客に紐付け、[Payments 設計](../payments/payment_management_design.md) §5 R1 / R2 に従って工事確定額と照合する |

## 3. 運用フロー

1. **受付**: 顧客から依頼を受けた営業または工事担当は、既存 `Properties` と顧客を特定する。対象物件が未登録または顧客との対応が不一致なら、物件情報を確認するまで受注工事を登録しない。受付内容・希望時期・担当を記録する。
2. **見積**: 工事内容、範囲、金額、条件を見積として作成し、営業担当が顧客へ提示する。承諾日と承諾済みの根拠を社内記録に残す。見積・承諾記録の保存先は既存の承認済み業務記録を使い、スキーマにない列を想定しない。
3. **施工開始準備**: 承諾後、工事担当が `WorkHistory` を新規作成する。`WorkClass=小口`、適切な `WorkType`、顧客、`Property` / `PropertyCode`、担当者を設定し、受注した合意金額を `Amount` に記録する。`WorkStatus` は既存の進捗段階を使い、施工開始時に `着工` とする。進捗管理ボードで状態を追う。
4. **完了**: 工事担当は施工完了・顧客引渡しを確認し、`WorkStatus=引き渡し`、確定した `Amount`、`CompletedOn`（完成引渡日）を記録する。`Amount` は請求対象となる合意済み工事額とし、追加・変更分を反映して顧客合意を確認する。
5. **請求**: 工事完了時点で `Payments` に工事・顧客の関連を設定し、承認済み請求条件に従って単発または分割の請求行を管理する。経理担当は作成・金額・期日・状態を確認し、`WorkHistory.Amount` を基準にする。R1 に従い、取消行と追加工事費行を除いた Payments 合計を `WorkHistory.Amount` と照合し、追加工事費を含む合計の確認は R2 に従う。

### 3.1 商談を経由しない直接受付

既存顧客・物件から直接受ける小口依頼では、`Opportunities` を必須経路としない。商談→工事遷移仕様の Phase 7（契約）を経由せず、営業が承諾の事実を記録した後に工事担当が `WorkHistory` を直接作成する。`Opportunity` / `OpportunityCode` は空欄でよく、顧客・物件の参照と `WorkClass=小口` は省略しない。既存の商談がある場合は重複商談を作らず、関連付け可能な列があれば正しい商談を参照する。

### 3.2 Payments との整合

商談→工事遷移は `WorkClass=小口` を対象外とし、Opportunities の `WorkId` を起点にする商談成約→Payments自動生成も小口直接受付の自動経路ではない。Payments 設計では予定行の自動作成後も金額・期日は担当者が補完する設計であり、小口の導線は未決事項として記載されている。したがって本運用では、経理担当が `WorkHistory` を参照して必要な Payments 行を個別作成・補完する。小口を含む自動生成の追加は別設計・レビュー対象とする。

## 4. AfterService との境界

- 引渡後の保証期間内に行う無償点検・不具合・クレーム・保証対応は `AfterService` で受け付ける。有償小口の見積・施工案件として `WorkHistory` に混ぜない。
- AfterService 案件を受け付けた後、調査の結果として顧客承諾済みの有償修繕に発展した場合に限り、サービス記録を保持したまま別の小口 WorkHistory を作成し、両者をリンクする。
- 有償工事か無償サービスか判断できない場合は、金額やカテゴリだけで確定せず、営業・工事責任者へ確認する。

## 5. 未決・運用上の注意

- `WorkStatus` に小口専用の「見積」「承諾」「完了」段階はない。受付・見積・承諾記録は既存の社内記録で管理し、WorkHistory の進捗は既存値に合わせる。Choice の追加は本設計の範囲外。
- 小口への Payments 自動生成、請求条件テンプレート、金額変更時の自動再計算は未設計。本書では自動処理を約束しない。
- `WorkClass` の値による権限差はない。権限は役割別 runbook の既存マトリクスに従う。
