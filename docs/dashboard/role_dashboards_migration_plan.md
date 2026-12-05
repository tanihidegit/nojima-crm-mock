# 役割別ダッシュボード 移行計画（live-v2 → v3）

- **性格**: 計画（docs のみ・LOW）。実機・本番には何も適用しない。
- **関連**: [仕様 v3](role_dashboards_spec_v3.md) / [runbook v3](role_dashboards_runbook_v3.md) / 旧 [live-v2](live-v2/README.md)。Issue #60 / #110。

## 1. 旧 live-v2 から v3 への移行方針

| 観点 | live-v2 | v3 |
|---|---|---|
| 形態 | ローカル静的 HTML（`provisioning/sample` の CSV を埋込）11画面 | SharePoint ページ3枚（営業/工事/設計）＋標準 Webパーツ／ビュー |
| データ | 合成データ。商談・契約・アフターは**ダミー値**（実 schema と独立） | 実リスト（Opportunities / WorkHistory / AfterService / ActivityLogs 等）を直接参照 |
| 商談の見方 | ダミーのフェーズ・成約率＝成約÷(成約+失注) | 実スキーマの Phase 7段階＋Outcome 4値＋LostReason。失注率＝失注÷(成約+失注+契約解除) |
| 役割 | 営業/工事/設計は画面（タブ）の切替 | ページ分離＋将来はページ権限で絞込 |

- live-v2 は**削除せず参照用に残す**（見た目・レイアウト合意のモック、集計関数の移植元として）。冒頭注記を追加済み。
- 旧 11 画面のうち v3 で直接対応するのは 営業・工事・設計・商談・アフター・活動の要素。会社全体/月次/地域/契約/物件は v3 の対象外（必要なら別途判断。Payments は別途 [payments_dashboard_integration_v3](payments_dashboard_integration_v3.md) で統合。リスト権限は runbook §3.1 で確定）。

## 2. 既存 JSON column formatting の再利用可否

| 既存資産 | 再利用 | 備考 |
|---|---|---|
| `provisioning/views/view_formatting/*.board.json`（Opportunities.SalesPhaseBoard / WorkHistory.ProgressBoard / AfterService.StatusBoard / CustomersV1.StatusBoard） | **そのまま可** | Phase 7段階・WorkStatus 8段階向けに作成済み（schema との選択肢一致は適用前に `tools/views_gen` の検証で再確認する） |
| `provisioning/views/column_formatting/*.column.json`（ID リンク列） | **そのまま可** | 各一覧の ID 列 |
| `tools/views/formatters/`（Choice 列のバッジ書式: customer_status / work_status / opportunity_phase） | **そのまま可** | 選択肢は schema と一致をテストで確認済み。Outcome / LostReason / Priority / AfterService.Status のバッジは**未整備** |
| live-v2 の `src/common.js` 集計・SVG グラフ | **再利用しない（参考のみ）** | 旧スキーマ想定・ダミー値前提。SPFx 化する場合のみ集計関数を移植（live/README §4 B 案、HIGH 領域） |
| 新規が必要 | — | 優先度「高」・期限超過（`ExpectedCloseOn` / `CompletedOn`）の強調列書式、Outcome / LostReason バッジ（実機反映PRで追加） |

## 3. 役割別の権限設計

| 段階 | 設計 |
|---|---|
| 現状（管理者1名） | 追加権限なし。管理者のみ3ページを閲覧。`[Me]` 系パーツは管理者の担当分のみ出るため、管理者用には「全員分」ビューを併置する（spec A-1 のフォローアップ等） |
| 将来（営業/工事/設計） | 役割ごとに M365 グループを作り、**ページ Read＋埋め込み先リストの Read（以上）**を付与する（ページ Read のみではWebパーツがアクセス拒否になる）。付与の一覧は [runbook §3.1 権限マトリクス](role_dashboards_runbook_v3.md)、継承/明示付与の指針と実装手順も runbook に集約。データモデルの変更は不要 |
| 前提となるデータ運用 | User 型の M365 列（`SalesOwnerPerson` / `AssignedToPerson` / `DesignerPerson` / `PlannerPerson`）の入力が前提。未入力行は「自分担当」に出ない（spec O4） |
| Payments | 営業=Read、工事=Read、設計=-、管理者=Full（Payments PR #221 merged、権限確定）。Payments リストが実機に作成された後に付与（手順は [runbook §3.1](role_dashboards_runbook_v3.md) の T8〜T11） |
| 注意 | `[Me]` フィルターはアクセス制御ではない（runbook §3）。役割間で見せたくない情報がある場合はページ／リスト権限で制御する |

## 4. 段階

| 段階 | 内容 | 状態 |
|---|---|---|
| 0 | 仕様 v3・runbook・移行計画（本PR）、Codex 独立レビュー | 本PR |
| 1 | レビュー指摘の反映、PO の open item 回答（spec §3 O1〜O6） | 本PR後 |
| 2 | 実機反映用 PR（views.json 追記・列書式・必要なら schema 追加。schema 追加は HIGH） | 別PR |
| 3 | sandbox へ適用（PO 承認・runbook §2〜§4）、検証（runbook §6） | Antigravity 復帰後 |
| 4 | 管理者のみ公開 → 並行運用 → 旧ページ整理（runbook §5） | 段階3後 |
| 5 | 役割別公開（権限付与） | 将来 |

## 5. Antigravity 復帰後の SharePoint 実機反映タスク一覧

すべて PO 承認ゲート後に実施。実機操作は Antigravity、記録は証跡（日付・実施者・前後状態）を残す。

| # | タスク | 前提 | 備考 |
|---|---|---|---|
| T1 | Opportunities / WorkHistory / AfterService の M365 担当列（`*Person`）の入力率を READ ONLY で確認 | なし | 自分担当パーツの可否判断（O4） |
| T2 | Opportunities の `Outcome` / `LostReason` / `ExpectedCloseOn` / `EstimatedAmount` の入力状況を確認 | なし | 営業 KPI2・3 の妥当性（O2）。LostReason 未入力率を把握 |
| T3 | WorkHistory の `ContractStatus` / `StartDate` / `CompletedOn` / `Source` の入力状況を確認 | なし | 工事 KPI2〜4、設計引継ぎ待ち（D8） |
| T4 | 標準工期（WorkType 別日数）を PO が決定 | O6 | 工事 KPI3 |
| T5 | 追加ビューを `views.json` に反映する PR → sandbox 適用 | 段階2、PO 承認 | 1ビューずつ・適用前バックアップ |
| T6 | 列書式（優先度・期限超過・Outcome / LostReason バッジ）適用 | 段階2、PO 承認 | WCAG AA |
| T7 | 3ページ作成（下書き）→ 管理者のみ公開 | T5・T6 | runbook §2 |
| T7b | runbook §3.1 の権限マトリクスに従い役割グループ・ページ・リストへ付与し、役割アカウントでアクセス拒否が出ないことを確認 | T7、PO 承認 | 付与前に継承状態を記録。対象リストに **Payments を含む**（営業/工事=Read、管理者=Full、設計=未付与。Payments リストが実機に作成済みであること）。**完了条件**: 役割アカウントでのアクセス拒否なしに加え、Payments の役割別アクセス（営業/工事は Read のみ、設計は開けない、管理者は Full）を確認 |
| T8 | ボードの閲覧者権限でドラッグ編集が出ないことを確認（ドラッグはしない） | T7 | runbook §3・§6-5 |
| T9 | 検証（runbook §6 の 1〜6）と結果の証跡化 | T7 | 未確認は「未確認」と記載 |
| T10 | 旧ページ（もしあれば）の案内追記 → 並行運用 → アーカイブ | T9 | 削除は明示承認後のみ |
| T11 | 設計変更履歴の専用 ActivityType 追加の要否判断（HIGH・別PR） | O1 | 要なら schema 変更 PR を別途 |
| T12 | Payments 用ビュー・列書式（状態アイコン・期日色分け・金額書式）の反映 PR → sandbox 適用 | T5・T6、runbook §3.1 の T8〜T11（Payments 権限）完了、Payments リスト実在 | [payments_dashboard_runbook_v3](payments_dashboard_runbook_v3.md) §3・§4。1ビュー／1列ずつ・適用前バックアップ。views.json 追記は別PR（HIGH 側の実機反映と同じ承認） |
| T13 | 営業・工事・設計・管理者ページへ Payments セクションを追加（設計は KPI-P7 のみ、Payments Webパーツなし）。自分担当の結合方式（spec O-P1）を決定 | T7・T12 | [payments_dashboard_integration_v3](payments_dashboard_integration_v3.md) A-1〜A-5。管理者ページは新設・管理者のみ |
| T14 | Payments ダッシュボードの検証（役割別表示・色分け・金額集計）と証跡化 | T13 | [payments_dashboard_test_plan](payments_dashboard_test_plan.md)。未確認は「未確認」と記載 |

## 6. リスク

| リスク | 影響 | 緩和 |
|---|---|---|
| 担当 M365 列の未入力 | 自分担当パーツが空に見える | T1 で先に確認。未入力が多ければ管理者用「全員分」ビューを主にする |
| ExpectedCloseOn が成約日として更新されない | 今月の成約金額がずれる | O2・T2。ContractSignedOn への切替を用意 |
| Modified ベースの設計完了件数の過大 | 設計 KPI2 が実態より多い | 画面注記（spec D3）。厳密化は状態遷移日の列追加（HIGH・別PR） |
| ボードのドラッグによる誤更新 | Phase / WorkStatus の意図しない変更 | Read 権限＋注意書き。止められなければ通常ビューに置換 |
| Payments 統合との競合 | 同じページの構成・列書式が競合 | Payments セクションは各ページ下部に追加し既存 KPI を動かさない（[統合仕様](payments_dashboard_integration_v3.md) A-5.1）。T12〜T14 は T8〜T11 の権限付与後に実施 |
