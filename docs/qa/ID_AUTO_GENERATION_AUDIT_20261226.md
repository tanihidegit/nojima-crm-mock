# CRM ID自動生成 総点検（2026-12-26）

## 結論

ユーザーが新規作成する連番業務IDは、SSOT
`provisioning/schema/lists.json` の `autoNumber` 契約へ統一した。各採番は
既存IDの最大値+1、SharePoint の必須・一意・索引制約、競合時の再読取と最大
3回再試行を前提とする。既存レコードの再採番・補完・更新は行わない。

`autoNumber` は SharePoint の組込み機能ではない。実テナントでは承認済みの
Power Apps/Power Automate アダプターがこの契約を実装するまで、新しい手入力
経路を有効化してはならない。ローカル受入モデル `tools/crm_intake` は空欄のみ
受け付け、手入力IDを拒否し、一意競合を最大3回再試行する。

## 利用者向けID一覧

| 対象（リスト/画面・作成経路） | ID | 形式 | 生成時点 | 今回の状態 |
|---|---|---|---|---|
| 顧客 (`CustomersV1` / 顧客カルテ) | `CustomerId` | `C` + 最低4桁 | 新規顧客作成 | 修正済み（Canvas は採番アダプターへ委譲） |
| 物件 (`Properties` / 顧客カルテ) | `PropertyId` | `B` + 最低4桁 | 新規物件作成 | 修正済み（Canvas は採番アダプターへ委譲） |
| 商談 (`Opportunities` / P1 Screen2) | `OpportunityId` | `OPP-` + 最低4桁 | 新規商談作成 | 修正済み（旧 `OP-` の画面内採番をアダプターへ置換） |
| 工事履歴 (`WorkHistory` / 承認済み入力アダプター) | `WorkId` | `W` + 最低5桁 | 新規工事作成 | 既存（採番契約・再試行モデルあり） |
| アフター (`AfterService` / 承認済み入力アダプター) | `AfterServiceId` | `AS-` + 最低4桁 | 新規アフター作成 | 既存（採番契約・再試行モデルあり） |
| 業者・設備メーカー (`Vendors`) | `VendorId` | `V` + 最低4桁 | 新規業者/メーカー作成 | 修正済み（採番契約・入力ゲート追加） |
| 協力業者割当 (`SubcontractAssignments`) | `AssignmentId` | `SA-` + 最低4桁 | 新規割当作成 | 修正済み（採番契約・入力ゲート追加） |
| 入金 (`Payments`) | `PaymentId` | `PAY-` + 最低4桁 | 新規入金作成 | 修正済み（採番契約・入力ゲート追加） |
| 設備メーカー仕様 (`PropertyEquipment`) | `EquipmentId` | `EQ-` + 最低4桁 | 新規設備仕様作成 | 修正済み（採番契約・入力ゲート追加） |
| 点検記録 (`PropertyInspection`) | `InspectionId` | `IN-` + 最低4桁 | 新規点検作成 | 修正済み（採番契約・入力ゲート追加） |
| 契約 (`Contracts` / 契約登録 v76) | `ContractId` | `CT-` + SharePoint item ID | 仮レコード保存後の確定Patch | 既存（`ClientRequestId` で冪等化、ETag回復あり） |
| 契約再送キー (`Contracts`) | `ClientRequestId` | GUID | 新規契約フォーム開始時 | 既存（ユーザー編集対象ではない） |

## 非連番・技術IDの判定

`MonthlyPaymentsSnapshot.SnapshotId` / `SnapshotLineId`、
`CustomerImportLedger.LedgerId`、`RunId`、`GenerationId` は、人が新規入力する
業務連番ではない。月次処理または取込の決定的な冪等性キーであり、連番採番に
変更すると再実行時の重複検知を壊すため、今回の対象外とした。

## 検証

- `tools/crm_intake/tests/test_intake.py` で10種類の連番業務IDについて、空IDからの生成、手入力拒否、Lookup/Codeミラー、一意競合の最大3回再試行、既存顧客・物件を更新しないことを確認する。さらに `C9999` / `B9999` / `OPP-9999` の同時競合を模し、数値順の再読取後に `10000` / `10001` を採番することを確認する。
- `tools/powerapps/tests/test_id_generation_check.py` で顧客・物件・商談の全Canvas作成経路が採番アダプターを呼び、クライアント側 `Max+1` を含まないこと、契約 v76 の `CT-` + item ID と GUID 冪等性キーを静的検査する。
- 実SharePoint、Power Apps Studio公開、既存行の更新は実施しない。sandboxへの適用は、独立レビュー・PO承認・競合409受入試験後に限る。

公開記録 v40 / export v41 / v42 のソースはアダプター呼出へ更新済みである。Studioで
Flow接続を保存・公開するまでは実テナントへ反映されないため、新規作成は承認済み
アダプターを通す運用を維持する。

## レビュー上の注意

`provisioning/schema/lists.json` を変更しているため HIGH 領域である。マージ前に
スキーマ差分、既存ID形式との互換性、実アダプターの409/一意制約再試行、
Power Apps/Flow の全新規作成経路を独立レビューすること。
