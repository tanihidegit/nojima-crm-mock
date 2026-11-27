# 旧 Draft PR 棚卸し(2026-11-28 / main @ 9197506)

Refs #60 #22。**提案のみ**。PR の close / rebase / merge は本ドキュメントでは行わない(close は PO 承認後に実施)。

- 取得: `gh pr list --state open`(open 33件)。対象は **#5〜#54 の旧 Draft 29件**(依頼は #6〜#71 の古いもの。#5 は同じ11/13系のため含めた。#55〜#71 の open は無し)。
- 対象外: #151〜#154(11/27作成の新しいPR。Draft ではない)。
- 結果: **close 推奨 24件 / 保留 5件**。マージ検討 0件(旧PRは全て main に後継があるか、base が古く巻き戻りになるため)。
- 既存の整理案 `docs/ci/CI_AND_DRAFT_PR_TRIAGE.md`(11/22)を、main との実ファイル比較で更新した。差分: #44/#34/#23/#53 を close、#47/#54 は保留維持、#8/#15 は保留に分類。
- 全PR共通: 状態は Draft。CIチェックは #35 を除き **未実行**(workflow が当時 main に無かった)。#35 のみ ubuntu/windows とも FAILURE。

## 判定の方法
1. `gh pr view` で本文・変更ファイル・base・mergeable を取得。
2. PR の変更ファイルパスを `origin/main` の tree と照合(同一パスが main にあるか / 差分があるか)。
3. main の後継ディレクトリ(`docs/go-nogo` `docs/home` `docs/dashboard` `tools/loader` 等)を確認。

MVP関連性の定義: **直接** = 11/30 MVP(#60/#22)の経路で今も必要 / **間接** = 後続Sprint(#95)や再開時の参照価値あり / **無関係** = main に統合済み・置換済み・時期超過。直接に該当する旧PRは無し。

## 一覧
| PR | タイトル | 作成日 | HEAD | 状態 | base | 規模 | CI | MVP関連 | 推奨 |
|---|---|---|---|---|---|---|---|---|---|
| [#5](https://github.com/tanihidegit/nojima-crm-mock/pull/5) | Issue #4: 11/13 demo script, fallback, Q&A, rehearsal checklist | 2026-11-10 | `ce47f13` | Draft | `main` | +97/-0 (1f) | なし | 無関係 | **close** |
| [#6](https://github.com/tanihidegit/nojima-crm-mock/pull/6) | Dashboard MVP: plan + Toyama address diff (Refs #4) | 2026-11-13 | `0045a00` | Draft | `main` | +456/-5 (6f) | なし | 無関係 | **close** |
| [#7](https://github.com/tanihidegit/nojima-crm-mock/pull/7) | Docs: v3 deploy runbook + 11/17 demo script update draft (Refs #4) | 2026-11-13 | `25c19b7` | Draft | `feat/dashboard-mvp` | +67/-0 (2f) | なし | 無関係 | **close** |
| [#8](https://github.com/tanihidegit/nojima-crm-mock/pull/8) | Tools: guard build_v3 test against silent refresh failure (Refs #4) | 2026-11-13 | `4ebaf99` | Draft | `feat/dashboard-mvp` | +95/-0 (3f) | なし | 間接 | **保留** |
| [#9](https://github.com/tanihidegit/nojima-crm-mock/pull/9) | Docs: home integration plan (File Viewer) (Refs #4) | 2026-11-15 | `d6fb297` | Draft | `main` | +619/-5 (11f) | なし | 無関係 | **close** |
| [#10](https://github.com/tanihidegit/nojima-crm-mock/pull/10) | Deploy: v3 candidate manifest + PO upload steps (Refs #4) | 2026-11-15 | `cea7a27` | Draft | `home/dashboard-demo-20261117` | +113/-1 (6f) | なし | 無関係 | **close** |
| [#11](https://github.com/tanihidegit/nojima-crm-mock/pull/11) | Docs: 11/17 E2E checklist + integrated demo script (Refs #4) | 2026-11-15 | `c377323` | Draft | `home/dashboard-demo-20261117` | +97/-0 (3f) | なし | 無関係 | **close** |
| [#15](https://github.com/tanihidegit/nojima-crm-mock/pull/15) | Docs: CRM data model design (Refs #13) | 2026-11-16 | `59b4d51` | Draft | `main` | +395/-0 (4f) | なし | 間接 | **保留** |
| [#16](https://github.com/tanihidegit/nojima-crm-mock/pull/16) | Docs: CRM home UX spec/runbook/test plan (Refs #12) | 2026-11-16 | `ba28f8c` | Draft | `main` | +356/-0 (4f) | なし | 無関係 | **close** |
| [#17](https://github.com/tanihidegit/nojima-crm-mock/pull/17) | QA: synthetic 1000-record validation + PR dependency map (Refs #14) | 2026-11-16 | `e9d5802` | Draft | `main` | +742/-0 (12f) | なし | 無関係 | **close** |
| [#18](https://github.com/tanihidegit/nojima-crm-mock/pull/18) | UI: local CRM home mock + screenshots (Refs #12) | 2026-11-17 | `68cdd16` | Draft | `main` | +515/-0 (10f) | なし | 無関係 | **close** |
| [#20](https://github.com/tanihidegit/nojima-crm-mock/pull/20) | UI: home mock v2 information priority (Refs #12, stacked on #18) | 2026-11-17 | `2848373` | Draft | `ui/home-mock-20261117` | +588/-0 (11f) | なし | 無関係 | **close** |
| [#21](https://github.com/tanihidegit/nojima-crm-mock/pull/21) | UI: customer karte local prototype + implementation options (Refs #19, #12, #13) | 2026-11-17 | `5f0039f` | Draft | `main` | +647/-0 (8f) | なし | 無関係 | **close** |
| [#23](https://github.com/tanihidegit/nojima-crm-mock/pull/23) | Docs: implementation feasibility + sandbox env plan (Refs #22) | 2026-11-17 | `4941c70` | Draft | `main` | +231/-0 (2f) | なし | 無関係 | **close** |
| [#26](https://github.com/tanihidegit/nojima-crm-mock/pull/26) | Docs: standard SharePoint views/karte/permissions spec (Refs #22) | 2026-11-17 | `e56a77d` | Draft | `main` | +923/-0 (12f) | なし | 無関係 | **close** |
| [#27](https://github.com/tanihidegit/nojima-crm-mock/pull/27) | Docs: sandbox E2E test plan + dependency/consent map (Refs #22) | 2026-11-17 | `58f9d4b` | Draft | `main` | +1023/-0 (6f) | なし | 無関係 | **close** |
| [#28](https://github.com/tanihidegit/nojima-crm-mock/pull/28) | Docs: guarded synthetic seed loader design | 2026-11-17 | `a3cc5e0` | Draft | `main` | +390/-0 (4f) | なし | 無関係 | **close** |
| [#29](https://github.com/tanihidegit/nojima-crm-mock/pull/29) | Design CRM referential integrity safeguards | 2026-11-17 | `302d11c` | Draft | `main` | +1563/-0 (12f) | なし | 間接 | **保留** |
| [#32](https://github.com/tanihidegit/nojima-crm-mock/pull/32) | Docs/Tools: CRM sandbox execution preflight, prioritized V1-V24 runbook and reconciliation (Refs #22) | 2026-11-17 | `a33b22b` | Draft | `main` | +991/-0 (4f) | なし | 無関係 | **close** |
| [#34](https://github.com/tanihidegit/nojima-crm-mock/pull/34) | Docs: draft PR #23-#32 merge order, conflict analysis, critical path (Refs #22) | 2026-11-17 | `27860c2` | Draft | `main` | +136/-0 (1f) | なし | 無関係 | **close** |
| [#35](https://github.com/tanihidegit/nojima-crm-mock/pull/35) | CI: offline test runner + read-only PR workflow (Refs #22) | 2026-11-17 | `49157bd` | Draft | `main` | +408/-0 (3f) | FAILURE | 無関係 | **close** |
| [#37](https://github.com/tanihidegit/nojima-crm-mock/pull/37) | Tools: loader spec test without git refs (stacked on #28, Refs #22 #28) | 2026-11-17 | `fd450c7` | Draft | `impl/loader-spec-20261117` | +138/-30 (10f) | なし | 無関係 | **close** |
| [#38](https://github.com/tanihidegit/nojima-crm-mock/pull/38) | Tools: views spec test without git refs (stacked on #26, Refs #22) | 2026-11-17 | `cfb6ca1` | Draft | `impl/views-spec-20261117` | +478/-16 (3f) | なし | 無関係 | **close** |
| [#40](https://github.com/tanihidegit/nojima-crm-mock/pull/40) | QA: customer karte local UI verification & accessibility/search fixes (Refs #22) | 2026-11-17 | `a8a0953` | Draft | `ui/customer-karte-20261117` | +51065/-39 (19f) | なし | 無関係 | **close** |
| [#44](https://github.com/tanihidegit/nojima-crm-mock/pull/44) | Docs: PO decision packet for 11/30 limited use milestones and gates (Refs #22) | 2026-11-17 | `558d1b6` | Draft | `tanihidegit/sandbox-qa-runbook` | +126/-0 (1f) | なし | 無関係 | **close** |
| [#45](https://github.com/tanihidegit/nojima-crm-mock/pull/45) | Tools: offline views + column-formatting generator and validator (standard SharePoint, Refs #22) | 2026-11-17 | `88d3d5a` | Draft | `main` | +2483/-0 (14f) | なし | 無関係 | **close** |
| [#47](https://github.com/tanihidegit/nojima-crm-mock/pull/47) | Docs: real SharePoint client design (sandbox, behind PO gates, Refs #22) | 2026-11-17 | `35e25ee` | Draft | `main` | +246/-0 (1f) | なし | 間接 | **保留** |
| [#53](https://github.com/tanihidegit/nojima-crm-mock/pull/53) | Tools: real Graph client P1 + credentials checklist (HIGH, Refs #22, supersedes #47) | 2026-11-18 | `567925e` | Draft | `main` | +2425/-0 (12f) | なし | 無関係 | **close** |
| [#54](https://github.com/tanihidegit/nojima-crm-mock/pull/54) | Docs: sandbox dry-run evidence and first-live-run plan (Refs #22) | 2026-11-18 | `d90f7e8` | Draft | `main` | +133/-0 (1f) | なし | 間接 | **保留** |

## 個別

### #5 Issue #4: 11/13 demo script, fallback, Q&A, rehearsal checklist
- HEAD: `ce47f1347ec5b7bf1080ea14847b7146dd40f1bd` / ブランチ `issue-4-demo-package` / base `main` / mergeable: UNKNOWN
- 概要: 11/13デモ台本・フォールバック・Q&A・リハ確認表(docs 1本)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: 11/13デモは終了済み。現行の判定資料は `docs/go-nogo/`(OLD_DEMO_BASELINE / FINAL_SUMMARY_1127 等)に集約済み。

### #6 Dashboard MVP: plan + Toyama address diff (Refs #4)
- HEAD: `0045a00c77788ae12a99d80bfde41b825ffa8a33` / ブランチ `feat/dashboard-mvp` / base `main` / mergeable: UNKNOWN
- 概要: Dashboard MVP計画 + 富山住所差分(`data/customers.csv` 変更、`tools/build_v3.ps1` 追加)。#7/#8/#9の積み上げ元
- MVP関連: 無関係 / 推奨: **close**
- 根拠: Excel v3 前提の旧計画。顧客データのSSOTは `provisioning/sample`(30件)に移行済みで、`data/customers.csv` 改変は現行方針と衝突。dashboardは `docs/dashboard/`(#92-#149)で後継済み。

### #7 Docs: v3 deploy runbook + 11/17 demo script update draft (Refs #4)
- HEAD: `25c19b71fadf4c7714ab42f761943beca111a02b` / ブランチ `home/dashboard-demo-20261117` / base `feat/dashboard-mvp` / mergeable: MERGEABLE
- 概要: v3デプロイRunbook + 11/17デモ台本更新案(#6の積み上げ)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: v3 xlsx 配備は未実施のまま陳腐化。親の#6をcloseするため孤立する。現行の適用手順は `docs/dashboard/` と `docs/home/*_APPLY_PROCEDURE_PO_APPROVAL.md`。

### #8 Tools: guard build_v3 test against silent refresh failure (Refs #4)
- HEAD: `4ebaf99af458b713402893245174f80a45d761eb` / ブランチ `home/v3-refresh-guard-20261113` / base `feat/dashboard-mvp` / mergeable: MERGEABLE
- 概要: `build_v3` テストが RefreshAll 失敗を握りつぶす偽PASSを防ぐガード(`tools/refresh_guard.ps1` + テスト)
- MVP関連: 間接 / 推奨: **保留**
- 根拠: main に同等の refresh ガードが無い唯一の旧ツール変更。Excel 取込を再開する場合のみ価値があるため、base(#6)を外して rebase する前提で保留。MVP必須ではない。

### #9 Docs: home integration plan (File Viewer) (Refs #4)
- HEAD: `d6fb29752e6bcbdb59c4c794a4ccbcc6f2c051ce` / ブランチ `lane-c-20261115` / base `main` / mergeable: UNKNOWN
- 概要: home統合計画(File Viewer / HOME_EDIT_PLAN / QA状況)。#6/#7を含む積み上げ(11ファイル)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: homeは `docs/home/`(HOME_V2_DESIGN 等)に後継済み。#6/#7のコミットを内包しており、そのままではマージ不可。

### #10 Deploy: v3 candidate manifest + PO upload steps (Refs #4)
- HEAD: `cea7a27f12569bfa35d84c374aab051446a6d23e` / ブランチ `lane-a-20261115` / base `home/dashboard-demo-20261117` / mergeable: MERGEABLE
- 概要: v3候補マニフェスト + POアップロード手順(v3 xlsx バイナリ2本を含む)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: v3 xlsx は Excel雛形 v2(#96/#149)で置換済み。バイナリを含み、取り込むとリポジトリが肥大化する。

### #11 Docs: 11/17 E2E checklist + integrated demo script (Refs #4)
- HEAD: `c3773235d9b8abaf30bc4959a984b51f72ea0875` / ブランチ `lane-b-20261115` / base `home/dashboard-demo-20261117` / mergeable: MERGEABLE
- 概要: 11/17 E2Eチェックリスト(6リンク)・統合デモ台本(全項目 NOT TESTED)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: E2E は `docs/e2e/REAL_E2E_PLAN.md`・`tools/e2e/` と `docs/go-nogo/ROLLOUT_CHECKLIST_1130.md` に後継済み。

### #15 Docs: CRM data model design (Refs #13)
- HEAD: `59b4d518985d14b43f82cb65d62186dd38cc5c6e` / ブランチ `data/model-design-20261116` / base `main` / mergeable: MERGEABLE
- 概要: CRMデータモデル設計案(DATA_MODEL / ID_AND_DEDUP / PERMISSIONS / SALESFORCE_MIGRATION)
- MVP関連: 間接 / 推奨: **保留**
- 根拠: エンティティ・移行は `docs/impl/DATA_MODEL_DECISIONS.md`・`docs/migration/` で後継済みだが、ID重複排除と権限設計の独立文書は main に見当たらない。#95 Sprint で参照する可能性があるため、必要部分のみ新規PRで抽出して close する前提で保留。

### #16 Docs: CRM home UX spec/runbook/test plan (Refs #12)
- HEAD: `ba28f8cbdfa7263a8f253745181d40d4a263919d` / ブランチ `ux/home-draft-20261117` / base `main` / mergeable: MERGEABLE
- 概要: ホームUX仕様・実装Runbook・テスト計画(docs 4本)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: `docs/home/`(HOME_V2_DESIGN・LANDING_PAGES_DESIGN・適用手順)が後継。

### #17 QA: synthetic 1000-record validation + PR dependency map (Refs #14)
- HEAD: `e9d5802f680253bee06ed643b0036ecf3c2e6727` / ブランチ `qa/synthetic-1000-20261116` / base `main` / mergeable: MERGEABLE
- 概要: 合成1000件の生成・検証ツールとPR依存マップ(12ファイル)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: `docs/qa/synthetic_1000_karte.json`・`tools/data_qa/`・`docs/data_qa/SYNTHETIC_DATA_POLICY.md` で後継。依存マップは多数のPRが閉じた現在は無意味。

### #18 UI: local CRM home mock + screenshots (Refs #12)
- HEAD: `68cdd167949d2b6205fa497a6fd359b248e4d9de` / ブランチ `ui/home-mock-20261117` / base `main` / mergeable: MERGEABLE
- 概要: CRMホーム ローカルモックv1 + スクリーンショット(10ファイル)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: `docs/home/mocks/home_v2.html` が後継。v1は #20 の土台でしかない。

### #20 UI: home mock v2 information priority (Refs #12, stacked on #18)
- HEAD: `2848373ef08ad928b6f0354620be5ef9947278a4` / ブランチ `ui/home-v2-20261117` / base `ui/home-mock-20261117` / mergeable: MERGEABLE
- 概要: ホームモックv2(情報優先度)。#18の積み上げ
- MVP関連: 無関係 / 推奨: **close**
- 根拠: 同上(`docs/home/mocks/` に v2 後継あり)。親の#18をcloseするため孤立する。

### #21 UI: customer karte local prototype + implementation options (Refs #19, #12, #13)
- HEAD: `5f0039f6ee36eb2b913892db5858ced3c07bc184` / ブランチ `ui/customer-karte-20261117` / base `main` / mergeable: UNKNOWN
- 概要: 顧客カルテ ローカルプロトタイプ + 実装方式比較(8ファイル)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: 8ファイルすべて main に同一パスで存在し、main 側が新しい(カルテ v0.2〜v0.4 / #102 #109 #120 #144 #150)。PR側が古いだけで、マージすると巻き戻る。

### #23 Docs: implementation feasibility + sandbox env plan (Refs #22)
- HEAD: `4941c70194f94304182850beb64f3d4818af4474` / ブランチ `impl/feasibility-20261117` / base `main` / mergeable: UNKNOWN
- 概要: 実装実現性(READ-ONLY確認)・環境計画(docs 2本)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: 11/17時点の事実確認。以降の実機確認は `docs/go-nogo/OLD_DEMO_P5_READONLY_EVIDENCE_1125.md` / `docs/readiness/` に記録済み。

### #26 Docs: standard SharePoint views/karte/permissions spec (Refs #22)
- HEAD: `e56a77df3eabc7b8d22f8e4e2c72056ab8e5d9b8` / ブランチ `impl/views-spec-20261117` / base `main` / mergeable: UNKNOWN
- 概要: 標準SharePoint限定の views/カルテ/権限仕様(12ファイル)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: `tools/views_gen`・`provisioning/views`(#55)と `docs/qa/VIEWS_APPLY_PROCEDURE_PO_APPROVAL.md` で main 化済み。既存整理案(`docs/ci/CI_AND_DRAFT_PR_TRIAGE.md`)も close。

### #27 Docs: sandbox E2E test plan + dependency/consent map (Refs #22)
- HEAD: `58f9d4b53c8b733fe272d9fdc76850675c19dbdc` / ブランチ `impl/e2e-plan-20261117` / base `main` / mergeable: UNKNOWN
- 概要: サンドボックスE2Eテスト計画・依存/同意マップ・参照チェッカー
- MVP関連: 無関係 / 推奨: **close**
- 根拠: `docs/e2e/REAL_E2E_PLAN.md`・`docs/impl/E2E_RESULT_RECORDING.md`・`tools/e2e/`(#58)で後継済み。

### #28 Docs: guarded synthetic seed loader design
- HEAD: `a3cc5e0ae98d67b53330968d5a449bd8e8ed9035` / ブランチ `impl/loader-spec-20261117` / base `main` / mergeable: MERGEABLE
- 概要: 合成seedローダー設計(docs + 仕様チェッカー)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: ローダー本体が `tools/loader/`(site_guard 含む)として main に実装済み。設計のみの本PRは後追いで不要。

### #29 Design CRM referential integrity safeguards
- HEAD: `302d11c5f3b11e5741b2438223712b12a38d720a` / ブランチ `impl/ref-integrity-20261117` / base `main` / mergeable: MERGEABLE
- 概要: 参照整合性の設計(Restrict削除)とチェッカー(`tools/integrity`)・seed 差分(12ファイル)
- MVP関連: 間接 / 推奨: **保留**
- 根拠: `REFERENTIAL_INTEGRITY_PROPOSAL.md` と `tools/integrity/` は main に無く、同等の整合性設計も見当たらない(既存整理案も保留)。ただし `tools/seed/*` は main が新しく、rebase 時にそこを除外する必要がある。#95 Sprint で要否判断。

### #32 Docs/Tools: CRM sandbox execution preflight, prioritized V1-V24 runbook and reconciliation (Refs #22)
- HEAD: `a33b22ba9ca2f778270d58723d98b850cf9711c1` / ブランチ `tanihidegit/sandbox-readiness-v1` / base `main` / mergeable: UNKNOWN
- 概要: サンドボックス実行プリフライト・V1-V24 Runbook・突合レポート
- MVP関連: 無関係 / 推奨: **close**
- 根拠: V1-V24 Runbook は #48 で置換済み、プリフライトは `tools/sanity/preflight_1130.py`(#110)で後継。

### #34 Docs: draft PR #23-#32 merge order, conflict analysis, critical path (Refs #22)
- HEAD: `27860c2ed45548301703e6c4a4fc89bd3f3a3e7c` / ブランチ `tanihidegit/laneA-merge-plan` / base `main` / mergeable: UNKNOWN
- 概要: Draft PR #23-#32 のマージ順序・競合分析(docs 1本)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: 対象PRの大半が既に main 化または close 対象。時点依存の計画書で、現在は誤解を招く。

### #35 CI: offline test runner + read-only PR workflow (Refs #22)
- HEAD: `49157bd9374327c98db05e1d0b9c20b79549c83d` / ブランチ `tanihidegit/laneA-ci-pr` / base `main` / mergeable: UNKNOWN
- 概要: オフラインテストランナー + PRワークフロー
- MVP関連: 無関係 / 推奨: **close**
- 根拠: 旧14スイート前提で CI は常時 FAILURE(ubuntu/windows)。`tools/ci/run_all_tests.py`・`.github/workflows/tests.yml` は main に後継版が存在し、PR側が巻き戻しになる。

### #37 Tools: loader spec test without git refs (stacked on #28, Refs #22 #28)
- HEAD: `fd450c7e66011b56f96ddebcb9e0184198281420` / ブランチ `tanihidegit/loader-test-localize` / base `impl/loader-spec-20261117` / mergeable: MERGEABLE
- 概要: loader spec テストを git ref 非依存に(#28の積み上げ)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: 親の#28をcloseするため孤立する。

### #38 Tools: views spec test without git refs (stacked on #26, Refs #22)
- HEAD: `cfb6ca1ba49af328c6730a89da8ea10b27eb3348` / ブランチ `tanihidegit/views-test-localize` / base `impl/views-spec-20261117` / mergeable: MERGEABLE
- 概要: views spec テストを git ref 非依存に(#26の積み上げ)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: 親の#26をcloseするため孤立する。

### #40 QA: customer karte local UI verification & accessibility/search fixes (Refs #22)
- HEAD: `a8a0953feb205dd3f45b93effa3994b5ba0588f8` / ブランチ `tanihidegit/laneC-karte-qa` / base `ui/customer-karte-20261117` / mergeable: MERGEABLE
- 概要: カルテQA・1,000件規模検証・サンドボックス条件チェックリスト(19ファイル、+51k行)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: 19ファイルすべて main に同一パスで存在(QA成果は取り込み済み)。`mock/customer_karte` は main が新しく、マージすると巻き戻る。

### #44 Docs: PO decision packet for 11/30 limited use milestones and gates (Refs #22)
- HEAD: `558d1b65749cbf116baa16c2d4b4ac3c84e5b03e` / ブランチ `tanihidegit/po-decision-packet` / base `tanihidegit/sandbox-qa-runbook` / mergeable: MERGEABLE
- 概要: PO決裁パケット(11/30 マイルストーンとゲート、docs 1本)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: baseが `tanihidegit/sandbox-qa-runbook`(非main)。内容は `docs/go-nogo/PO_DECISIONS_2026-11-22.md`・`JUDGMENT_PACKET_1126.md`・`FINAL_SUMMARY_1127.md` に集約済み。

### #45 Tools: offline views + column-formatting generator and validator (standard SharePoint, Refs #22)
- HEAD: `88d3d5a55f97e77e09010268f2b931ab5309d691` / ブランチ `tanihidegit/views-gen-pr` / base `main` / mergeable: UNKNOWN
- 概要: 標準SP向け views + 列書式のオフライン生成/検証(14ファイル)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: 14ファイルすべて main に存在し main との差分なし(#55 で取り込み済み)。マージ価値なし。

### #47 Docs: real SharePoint client design (sandbox, behind PO gates, Refs #22)
- HEAD: `35e25eee681cc9a648b308eb9e33ca463ccfff7a` / ブランチ `tanihidegit/realclient-design` / base `main` / mergeable: UNKNOWN
- 概要: 実クライアント設計書 `REAL_CLIENT_DESIGN.md`(Graph + Sites.Selected、docs 1本)
- MVP関連: 間接 / 推奨: **保留**
- 根拠: 同設計書は main に無い(`docs/realclient/` には ACCESS_CHECKLIST / PNP_STAGE_A_RUNBOOK のみ)。HIGH領域の設計で資格情報ゲート待ち。実クライアント再開時の参照用に保留(#53 は close のため、設計書は本PRにのみ残る)。

### #53 Tools: real Graph client P1 + credentials checklist (HIGH, Refs #22, supersedes #47)
- HEAD: `567925e0c9190ae317fed0f5521d4f412e166ef7` / ブランチ `realclient-p1` / base `main` / mergeable: UNKNOWN
- 概要: Graph実クライアント P1(`tools/realclient`)+ 資格情報チェックリスト(HIGH、12ファイル)
- MVP関連: 無関係 / 推奨: **close**
- 根拠: PR本文に「SUPERSEDED by #56 / do not merge」と明記。main に `tools/sandbox_client`(#52/#56でハードニング済み)があり、これを残すと実通信経路が2本になる。

### #54 Docs: sandbox dry-run evidence and first-live-run plan (Refs #22)
- HEAD: `d90f7e87f1f3479c2d54ba2aeda46bad97f8d151` / ブランチ `readiness-dryrun` / base `main` / mergeable: UNKNOWN
- 概要: サンドボックスdry-run証跡・初回ライブ実行計画(docs 1本)
- MVP関連: 間接 / 推奨: **保留**
- 根拠: コードリーディングによる dry-run 無通信の確認記録は main に無い。11/30前後のライブ実行計画の参考になるため保留(鮮度が落ちたら close)。
