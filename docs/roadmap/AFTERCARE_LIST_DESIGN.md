# Aftercare（アフター管理）List 設計書

- **状態**: 設計案（docs のみ・LOW）。Issue #95 次フェーズ（12月以降）向け
- **追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95) / [Issue #60](https://github.com/tanihidegit/nojima-crm-mock/issues/60)
- **基準**: `origin/main` `cff7c3d`（2026-11-29）
- **関連**: [UI モック](AFTERCARE_UI_MOCK.md) / [移行計画](AFTERCARE_MIGRATION_PLAN.md) / [Opportunities 設計](OPPORTUNITIES_LIST_DESIGN.md) / [Issue #95 Sprint 計画](ISSUE_95_SPRINT_PLAN.md)

> [!CAUTION]
> 本書は設計書であり、List / schema の変更、SharePoint 実機適用、実通信、データ移行、権限変更、実顧客データの記載は一切含まない。schema PR は **HIGH** として独立レビュー（Codex）を受け、マージは PO 判断。本文の例示はすべて架空。

## 1. 背景と目的

Salesforce 実データの棚卸し（item #35）で、アフター管理が **1,183 件**あり実業務のコアであることが判明した。11/30 MVP には含まれないが、現行の `WorkHistory.AfterServiceStatus`（PR #101）は 1 工事につき 1 状態しか持てず、**複数回の点検・修理・クレーム対応の履歴**を表現できない。そこで、1 工事に対し複数件のアフター対応を記録する独立 List `Aftercare` を設計する。

設計原則（`Opportunities` と同様）:

- 親は必ず顧客（`CustomersV1`）かつ工事（`WorkHistory`）。いずれも必須 Lookup。
- 業務キー `AftercareId` を持ち、SharePoint 内部 `Id` と区別する。
- 既存 List の既存列は変更しない（追加のみ）。

## 2. 列定義案

List 名: `Aftercare`（表示名案: `アフター管理`）。

| 内部名 | 表示名案 | 型 | 必須 | 索引 | 備考 |
|---|---|---|:---:|:---:|---|
| `AftercareId` | アフターID | Text（PK 相当） | はい | はい | 一意。採番規則は schema PR で確定（例: `AC-000001` 形式・架空） |
| `Title` | 件名 | 標準 Title | はい | — | SharePoint 標準列。表示用 |
| `CustomerId` | 顧客 | Lookup → `CustomersV1` | はい | はい | 親顧客。`Customer`+`CustomerCode` 方式か `CustomerId` 単一 Lookup かは `Opportunities` §6.1 と同一方針で確定 |
| `WorkId` | 関連工事 | Lookup → `WorkHistory` | はい | はい | 保証・施工内容の起点となる工事 |
| `Status` | 対応状況 | Choice | はい | はい | `未対応` / `対応中` / `完了` / `保留` / `キャンセル` |
| `Category` | 区分 | Choice | はい | — | `定期点検` / `修理` / `クレーム` / `相談` / `保証対応` / `その他` |
| `ReportedOn` | 受付日時 | DateTime | はい | はい | 受付（連絡があった）日時。集計・経過日数の基準 |
| `RespondedOn` | 初回対応日時 | DateTime | いいえ | — | 初回レスポンス日時。平均対応時間の算出に使用 |
| `CompletedOn` | 完了日時 | DateTime | いいえ | — | `Status=完了` で入力。`ReportedOn` 以降であること |
| `AssignedTo` | 担当者 | Person | いいえ | — | 型は `ActivityLogs.AssignedTo`（User）準拠。`CustomersV1.SalesRep`（Text）との整合は要 PO 確認 |
| `WarrantyApplicable` | 保証対象 | Boolean | いいえ | — | 保証期間内の無償対応か。未入力は「不明」として扱い、`いいえ` と区別 |
| `Summary` | 内容 | Note（10,000 字） | いいえ | — | 対応内容・経緯。プレーンテキスト |
| `NextFollowUpDate` | 次回フォロー日 | DateTime | いいえ | — | 再訪・再確認の予定。未完了案件の一覧で使用 |
| `PriorityLevel` | 優先度 | Choice | いいえ | — | `高` / `中` / `低`。未入力時は `中` 扱い |
| `RunId` | 実行ID | Text | いいえ | はい | 移行 dry-run / ロールバック単位（既存 List と同様）。要 PO 確認 |

### 2.1 入力規則・整合性（schema PR 前に確認）

- `CompletedOn` ≥ `ReportedOn`、`RespondedOn` ≥ `ReportedOn`（List 検証式または loader 検証で担保）。
- `Status=完了` なら `CompletedOn` 必須の運用とする（SharePoint 標準で条件必須は不可のため、ビュー／フォームで補助。loader 側では検証）。
- `PriorityLevel` の既定値は設けず、未入力を許容する（集計では `中` 扱い）。
- 要 PO 確認: `Status` の「キャンセル」と「保留」の運用差、`Category` 選択肢の Salesforce 側原文との一致（棚卸し結果の原値は移行計画 §3.1 で突合）。

## 3. 既存 `WorkHistory.AfterServiceStatus` との統合・置換方針

PR #101 で `WorkHistory` に追加済み（実機未適用）の列:

| 列 | 型 | 値 |
|---|---|---|
| `AfterServiceStatus` | Choice | `対応不要` / `対応中` / `完了` / `再訪予定` |
| `AfterCompletedOn` | DateTime | アフター完了日 |

**重複排除の方針（推奨: 併存 → 正本移行 → 非推奨化）**

1. **既存列は変更しない**。`Aftercare` 新設時に `AfterServiceStatus` / `AfterCompletedOn` を削除・改名・型変更・Choice 変更しない（`Opportunities` §3 と同原則）。
2. **正本の切替**: アフター対応の正本は `Aftercare` とする。`AfterServiceStatus` は「工事単位の要約」として互換期間のみ残し、新規入力は停止する（時期は PO が決定）。
3. **意味の整理**: 二重管理を避けるため役割を分ける。

| 観点 | `WorkHistory.AfterServiceStatus` | `Aftercare` |
|---|---|---|
| 粒度 | 工事 1 件につき 1 値 | アフター対応 1 件につき 1 行（工事あたり複数） |
| 役割 | 互換・既存ダッシュボード用の要約 | 正本（履歴・担当・保証・期限を保持） |
| 新規入力 | 互換期間後に停止 | 継続 |

4. **値の対応（互換期間中の参照用・機械変換は行わない）**:

| `AfterServiceStatus`（旧） | `Aftercare.Status`（新）の対応候補 | 備考 |
|---|---|---|
| `対応不要` | 対応する行を作らない | 行なし＝アフター不要。行がなくても工事は成立 |
| `対応中` | `対応中`（または `未対応`） | 受付日が不明なため要確認 |
| `完了` | `完了` | `AfterCompletedOn` → `CompletedOn` |
| `再訪予定` | `対応中` ＋ `NextFollowUpDate` 入力 | 予定日が旧列にないため、日付は移行対象外または要確認 |

5. **要約の再現**: 互換期間中、`WorkHistory` 側の要約が必要な場合は、`Aftercare` の最新行から**集計（ダッシュボード／ビュー）で導出**する案を第一候補とする。自動書き戻しは二重入力・不整合の原因となるため採用しない（Power Automate 等の実装は別途判断）。
6. 非推奨化・削除は別途 PO 判断・独立承認が必要。本書では実施しない。

## 4. Salesforce 1,183 件からの初期データ移行計画（概要）

詳細は [AFTERCARE_MIGRATION_PLAN.md](AFTERCARE_MIGRATION_PLAN.md)。要点のみ:

- 抽出 → 項目マッピング → 顧客／工事の突合 → dry-run（合成データ）→ 本投入、の順。実データ取扱・実通信・実機投入は PO／管理者の個別承認後に別途実施する。
- `CustomerId` / `WorkId` が突合できない行は**取り込まず**保留一覧に出す（必須 Lookup のため推測補完しない）。
- 件数照合（抽出件数＝取込件数＋保留件数＋除外件数）を完了条件とする。

## 5. 未決事項・受入条件

### 5.1 PO 判断が必要な事項

1. `Aftercare` を独立 List とする方針（本書推奨）の承認。
2. `Status` / `Category` の Salesforce 原値との差異（棚卸し結果の選択肢一覧が必要）。
3. `AssignedTo` の型（Person か Text か）と退職者・外部担当者の扱い。
4. 保証期間の管理場所（本 List の `WarrantyApplicable` のみか、`WorkHistory` に保証期限列を別途持つか）。
5. `AfterServiceStatus` の新規入力停止時期。
6. 実装時期: Sprint 3（12/22–12/28）を推奨（理由は移行計画 §2）。

### 5.2 schema PR の受入条件

- 既存 List の既存列・Choice は無変更（追加のみ）。
- `schema_diff`・データ契約検証・オフラインテスト全通過。
- 合成データのみ使用（実顧客データ・実担当者名なし）。
- Codex 独立レビューで BLOCKER / MAJOR 0 件。マージは PO 判断。
