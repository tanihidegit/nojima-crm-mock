# Aftercare UI モック（カルテ v3 統合・アフターダッシュボード統合）

- **状態**: 設計案（docs のみ・LOW）。実装・実データ接続なし
- **追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)
- **関連**: [Aftercare List 設計](AFTERCARE_LIST_DESIGN.md) / [移行計画](AFTERCARE_MIGRATION_PLAN.md) / [カルテ v2 設計](../karte/KARTE_V2_DESIGN.md) / [live ダッシュボード README](../dashboard/live/README.md)

> [!NOTE]
> 本書の氏名・件名・日付はすべて架空。Aftercare List は未作成のため、現時点の画面は破線・淡色の「#95 適用後に反映」表示とする（既存方針に準拠）。

## 1. カルテ v3 への統合 — 「アフター履歴」タブ

### 1.1 配置

カルテ（顧客 1 人の画面）の既存タブ（概要・物件・工事履歴・活動履歴 等）に **「アフター履歴」** を追加する。顧客に紐づく `Aftercare` を `CustomerId` で抽出し、`ReportedOn` の新しい順に表示する。

```
顧客カルテ ─ 山田 太郎（架空）
┌────┬────┬────────┬────────┬──────────┐
│概要│物件│工事履歴│活動履歴│アフター履歴 ◀│
└────┴────┴────────┴────────┴──────────┘
 未完了 2件 / 全 5件   [ 区分▼ ][ 状況▼ ][ 工事▼ ]   [＋新規アフター]
┌────────┬────────┬──────────┬────────┬────────┬────────┐
│受付日  │区分    │件名      │状況    │担当    │次回    │
├────────┼────────┼──────────┼────────┼────────┼────────┤
│12/03   │修理    │水栓不具合│対応中  │担当A   │12/10   │
│11/20   │定期点検│1年点検   │完了    │担当B   │ —      │
└────────┴────────┴──────────┴────────┴────────┴────────┘
 行クリック → 右ペインに Summary・保証対象・関連工事リンク
```

### 1.2 表示項目

| 領域 | 表示内容 | 元列 |
|---|---|---|
| 一覧行 | 受付日・区分・件名・状況・担当・次回フォロー日・優先度（高は強調） | `ReportedOn` / `Category` / `Title` / `Status` / `AssignedTo` / `NextFollowUpDate` / `PriorityLevel` |
| 詳細ペイン | 内容全文、保証対象バッジ、初回対応・完了日時、関連工事（リンク） | `Summary` / `WarrantyApplicable` / `RespondedOn` / `CompletedOn` / `WorkId` |
| 上部サマリ | 未完了件数、直近の次回フォロー日、保証対象の未完了件数 | 集計 |

### 1.3 工事履歴タブとの関係

- 工事履歴の各行に「アフター N 件（未完了 M）」バッジを出し、クリックでアフター履歴タブを当該工事で絞り込む。
- 互換期間中、`Aftercare` 行が 0 件で `WorkHistory.AfterServiceStatus` に値がある工事は、「旧列の値（互換表示）」と注記して従来どおり表示する。`Aftercare` 行がある工事は `Aftercare` を優先し、旧列は表示しない（二重表示の防止）。
- 新規登録は「＋新規アフター」から。`CustomerId` はカルテの顧客で固定、`WorkId` は当該顧客の工事から選択。

### 1.4 空・未接続時の扱い

- `Aftercare` 未作成: 破線・淡色で「アフター管理は Issue #95 適用後に反映」と表示し、エラーにしない。
- `Aftercare` 作成済みで 0 件: 「アフター履歴はありません」。
- 任意列が空欄でも崩れないこと（`RespondedOn` 等は「—」）。

## 2. ダッシュボード `dash_live_after`（PR #137）との統合

現行 `dash_live_after.html` は `data/work_history_with_95.json` の `AfterServiceStatus` / `AfterCompletedOn` から、①アフター対応状況別 ②未完了の経過日数 ③平均対応時間 を集計する（ダミー値）。

### 2.1 指標と参照元の切替

| 現行指標（PR #137） | 現行の参照元 | Aftercare 導入後の参照元 |
|---|---|---|
| アフター対応状況別 | `WorkHistory.AfterServiceStatus`（4 値） | `Aftercare.Status`（5 値） |
| 未完了の経過日数 | `AfterCompletedOn` が空の工事 | `Status ∈ {未対応, 対応中, 保留}` の `ReportedOn` からの経過日数 |
| 平均対応時間 | 工事の日付差（粒度粗い） | `RespondedOn − ReportedOn`（初回対応）、`CompletedOn − ReportedOn`（完了まで） |

### 2.2 追加指標案

| 指標 | 定義 | 元列 |
|---|---|---|
| 区分別件数 | `Category` ごとの件数（期間指定） | `Category` / `ReportedOn` |
| 保証対応比率 | `WarrantyApplicable=はい` の件数／全件数 | `WarrantyApplicable` |
| 期限超過フォロー | `NextFollowUpDate` < 今日 かつ未完了 | `NextFollowUpDate` / `Status` |
| 優先度×経過日数 | `PriorityLevel=高` の未完了と経過日数 | `PriorityLevel` / `ReportedOn` |

### 2.3 切替方針

1. **データ層で吸収**: `src/common95.js` の集計入力を「`Aftercare` 配列」に切り替え、`Aftercare` がない（未適用）場合のみ `AfterServiceStatus` から従来集計へフォールバックする。HTML 側の改修は最小化する。
2. **二重カウント禁止**: 同一工事で `Aftercare` 行がある場合は旧列を集計しない。
3. **Choice 差異の吸収**: 旧 4 値と新 5 値は機械変換せず、旧列は「互換」注記の別系列とするか、移行完了後に旧系列を削除する。
4. **未入力表示**: `RespondedOn` 等が空の場合は平均から除外し、母数を併記する。
5. 本書の範囲では `dash_live_after.html` 自体は変更しない。実装は Sprint 3（ダッシュボード v2）で行う想定。
