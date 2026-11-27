# 顧客ジャーニー可視化 設計（カルテ v3 モック）

**状態**: UI モックと設計案（docs のみ）。List/schema の変更・実機適用・実データ使用は含まない。
**追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)（Sprint 2 向け）
**成果物**: `mocks/karte_v3_unified.html`、`data/customer_journey_C1001.json`、`tests/test_journey.py`、`screenshots/karte_v3_C1001_1366.png`

> Issue #95 の列・List（Opportunities / Contracts / AfterService）は未マージ・未適用。モックの値はすべて dummy（架空）で、`karte_v2_local.html` は無変更のまま併存する。

## 1. 目的

- 商談→契約→工事→アフターを **1顧客のカルテ上で一続きに** 見られるようにする。現状の v2 は工事と活動のみで、商談・契約・アフターは破線の「schema 適用後に反映」表示にとどまる。
- 営業・設計・アフターが同じ画面で「この工事はどの商談から来て、いくらで契約し、引渡後の対応は何日経過しているか」を確認できるようにする。
- Sprint 2 で Opportunities / Contracts が入る前に、表示要件（結合キー・欠損時の見せ方・色分け）を固め、schema PR の列定義にフィードバックする。

## 2. モックの構成

| 領域 | 内容 |
|---|---|
| フロー | **工事を軸**に 商談 → 契約 → 工事 → アフター を矢印で連結（工事ごとに1行）。記録が無い段は破線枠（`⇢`）で表示 |
| 統合時系列 | 商談（開始・終了）・契約・工事（着工・完了）・アフター（受付）・活動を日付降順で1本に統合。基準日より未来は薄色 |
| KPI | 商談件数（成約/失注）、契約件数・金額（解約除く）、工事件数、アフター未完了件数 |
| 色分け | 商談: 成約=緑 / 見込み系（資料請求〜交渉中）=黄 / 失注=赤。契約: 本契約・完了=緑 / 仮契約=黄 / 解約=赤。工事: 計画=青。アフター: 完了=緑 / 対応中・再訪予定=黄 |
| 経過日数 | アフター `ReceivedOn` から `CompletedOn`（未完了は基準日）までの日数 |

C1001 の架空履歴は 商談2→契約2→工事3→アフター1。工事 `WX0002`（2025）は商談・契約が Sprint 2 以前で未移行という想定の「記録なし」例、`W00002` は仮契約・引渡前でアフターなしの例。

## 3. 必要な schema（Sprint 2 設計との整合）

列名・Choice は `docs/roadmap/OPPORTUNITIES_LIST_DESIGN.md`、`CONTRACTS_LIST_DESIGN.md`、`provisioning/schema/lists.json`（PR #101 の WorkHistory 列）に合わせた。**いずれも案**で、PO 確認・schema PR（HIGH・独立レビュー）で確定する。

| モックの要素 | 参照する列 | 出典 |
|---|---|---|
| 商談 | `Opportunities`: `OpportunityId` `Title` `CustomerId` `WorkId`(任意) `Phase` `EstimatedAmount` `Probability` `ExpectedCloseOn` `AssignedTo` `LostReason` | OPPORTUNITIES_LIST_DESIGN §2 |
| 契約 | `Contracts`: `ContractId` `Title` `CustomerId` `WorkId` `OpportunityId`(任意) `ContractType` `Status` `Amount` `SignedOn` | CONTRACTS_LIST_DESIGN §2 |
| 工事 | `WorkHistory`（既存）: `WorkId` `Title` `WorkType` `StartDate` `CompletedOn` `WorkStatus` | 既存 |
| アフター | **AfterService（List 未設計）**: `AfterServiceId` `CustomerId` `WorkId` `Status`（対応不要/対応中/完了/再訪予定）`ReceivedOn` `CompletedOn` | `lists.json` の `AfterServiceStatus` / `AfterCompletedOn` を基にした仮定。`ReceivedOn` は WorkHistory に無く、新規列が必要 |
| 活動 | `ActivityLogs`（既存・11/30 スコープ外記録あり） | 既存 |

モックだけの派生項目（`OpenedOn` `ClosedOn`）は、商談の開始・終了を時系列に出すための仮項目。schema PR で要否を判断する。

### 結合キー

- 契約 → 工事: `Contracts.WorkId`（必須）、契約 → 商談: `Contracts.OpportunityId`（任意）、商談 → 工事: `Opportunities.WorkId`（成約後に任意で設定）、アフター → 工事: `WorkId`。
- 1工事に複数契約（追加・変更契約）や複数商談があり得る。モックは 1 段に複数ノードを縦積みする。
- 工事に紐付かない商談（見込み・失注）は、工事列が「工事未確定」の単独行として末尾に出す。
- **要確認**: 1商談→1工事か複数工事か（OPPORTUNITIES_LIST_DESIGN §5 の未決事項）。複数工事なら商談ノードが複数行に複製表示される。

### 既存列との関係

WorkHistory の `OpportunityPhase` / `ContractStatus` 等は互換期間は併存する案（各 LIST_DESIGN §3）。表示は新 List を優先し、新 List に行が無い工事のみ旧列にフォールバックする方針を案とする（モックには未実装）。

## 4. 実装可能性（SPFx または標準 Web パーツの組合せ）

| 案 | 実現度 | 内容 |
|---|---|---|
| A. 標準 Web パーツのみ | 部分的 | 顧客ページに List ビュー Web パーツを並べ、Opportunities / Contracts / WorkHistory を顧客でフィルタして**別々の表**で表示。縦断の矢印・統合時系列は不可。Sprint 2 の最小構成として即利用可 |
| B. SPFx Web パーツ（推奨・後続） | 可能 | 4 List を顧客 ID でまとめて取得し、本モックの `buildChains` / `buildEvents` / `summarize`（純粋関数、DOM 非依存）をそのまま TypeScript に移植。描画は React ＋ Fluent UI。`docs/roadmap/SPFX_POC_DESIGN.md` の PoC 枠で検証 |
| C. Power Apps / Power BI | 別評価 | 統合時系列はギャラリーで可能だが、矢印コネクタのレイアウトは自由度が低い。比較は `SPFX_VS_POWERAPPS_UPDATE.md` を参照 |

B の留意点（設計時に確認）:

- 取得は List ごとに顧客 ID フィルタの REST/Graph 1 往復。リスト閲覧しきい値と、`CustomerId` Lookup の索引設定を schema PR で確認する。
- ID の突合は文字列キー（業務キー）で行い、SharePoint 内部 `Id` と混同しない。
- 権限は既存の List 権限に従い、SPFx 側で新規権限は要求しない。
- 本モックの JSON は埋め込み・外部通信なし。SPFx 化時のデータ取得は別 PR（HIGH 判断が必要な領域は独立レビュー）。

## 5. スコープ外 / 未決

- 実データ・Salesforce 移行データの表示（個別承認が必要）。
- 編集・登録機能（表示専用）。
- AfterService List の設計（Sprint 2 では後続判断。`ISSUE_95_SPRINT_PLAN.md`）。
- 粗利・原価の表示（本設計の対象外）。

## 6. 検証

```
python -I docs/karte/prototype/tests/test_journey.py
```

データ件数・参照整合・Choice 値・埋め込み JSON との一致・外部参照なし・純粋関数（node 必須、無ければ skip）を検証する。
