# 役割別ダッシュボード仕様 v3（営業／工事／設計・最新スキーマ整合）

- **性格**: 設計仕様（docs のみ・LOW・要 Codex 独立レビュー）。SharePoint 実機・`provisioning/`・`schema` は変更しない。実機反映は [role_dashboards_migration_plan.md](role_dashboards_migration_plan.md) §5 の別タスク。
- **根拠**: Issue #60 / #110。11/30 MVP CONDITIONAL-GO 残課題 #1（役割別ダッシュボード更新公開）。
- **前提スキーマ**: `provisioning/schema/lists.json`（schemaVersion 1）。CustomersV1 / Properties / WorkHistory（WorkStatus 8段階）/ Opportunities（Phase SF7段階＋Outcome＋LostReason）/ ActivityLogs / AfterService / Vendors＋SubcontractAssignments。**Payments は本書の範囲外**（統合は [payments_dashboard_integration_v3.md](payments_dashboard_integration_v3.md) を参照）。
- **v2 との関係**: [live-v2](live-v2/README.md) は旧スキーマ想定の合成データ・ローカルモック（商談/契約/アフターはダミー値）。本書は列名・選択肢を実スキーマに合わせて再定義したもので、live-v2 の集計定義（例: 成約率＝成約÷(成約+失注)）は本書 A-1 KPI3 で置き換える。
- **対象ユーザー**: 現状は管理者（オーナー）1名が3画面すべてを見る。将来は営業/工事/設計で絞り込む（権限は migration_plan §3）。

## 0. 共通定義

画面表示ID・タイトル表記の正本は [業務ID採番・タイトル表記ルール](../conventions/business_id_naming.md) を参照する。

| 項目 | 定義 |
|---|---|
| 今月 | サイトのタイムゾーン（JST）の当月1日〜末日。CAML では固定日付の範囲で表す（runbook §4） |
| 現在ユーザー | `[Me]`（CAML `<UserID />`）。**User 型の M365 列**（下表）で判定する。Text 列（`SalesOwner` / `AssignedTo` 等）は表記ゆれがあるため絞り込みに使わない |
| 進行中の商談 | `Outcome = 進行中` |
| 進行中の工事 | `WorkStatus != 引き渡し` |
| 完了系アフター | `Status IN (完了, クローズ)`。それ以外を「未完了」とする |

現在ユーザー判定に使う列:

| 役割 | リスト | 列（User 型） | 備考 |
|---|---|---|---|
| 営業 | Opportunities | `SalesOwnerPerson`（商談所有者(M365)） | Text の `SalesOwner` は表示用 |
| 営業 | ActivityLogs | `AssignedTo`（User 型） | |
| 工事 | WorkHistory | `AssignedToPerson`（実績担当者(M365)） | Text の `AssignedTo` は表示用 |
| 工事 | AfterService | `AssignedToPerson`（担当者(M365)） | |
| 設計 | WorkHistory | `DesignerPerson` / `PlannerPerson` | Text の `DesignerName` / `PlannerName` は表示用。**依頼文の `DesignerName=現在ユーザー` は `DesignerPerson` に読み替える**（Text 列は [Me] で絞れないため） |

> M365 列が未入力の行は「自分担当」に出ない。入力運用（Power Automate / 手入力）の状況確認は migration_plan §5 のタスク。

## 1. 依頼内容とスキーマの差異（要確認一覧）

依頼文をそのまま実装できない箇所。本書は下表の「採用」で定義し、レビューで異論があれば直す。

| # | 依頼文 | 実スキーマ | 採用（本書の定義） |
|---|---|---|---|
| D1 | 設計 KPI4「Phase=4.見積 or 5.契約前最終確認」 | Phase は `1.資料請求/問い合わせ` / `2.初回接客` / `3.資金計画` / `4.土地提案/決定` / `5.プラン申込/概算見積り` / `6.プラン修正/本見積り` / `7.契約`。「4.見積」「5.契約前最終確認」は存在しない | **Phase IN (5.プラン申込/概算見積り, 6.プラン修正/本見積り)**（かつ Outcome=進行中）。4.土地提案/決定は設計着手前のため含めない |
| D2 | 工事 KPI3「StartDate＋標準工期 < 今日」 | 標準工期の列は無い | 標準工期は**列を足さず**、工種（WorkType）別の日数パラメータとして Webパーツ設定に持つ（値は PO が決定。未決の間は KPI3 を「要設定」表示）。`StartDate` が空の行は対象外 |
| D3 | 設計 KPI2「WorkStatus=デザイナー打合せ完了 の月内更新件数」 | 状態変更日の列は無い | SharePoint 標準列 `Modified`（更新日時）が当月で `WorkStatus = デザイナー打合せ完了` の件数。**他項目の編集でも Modified が動くため過大になりうる**ことを画面に注記。厳密化は状態遷移日の列追加（HIGH・別PR）が必要 |
| D4 | 設計「設計変更履歴: ActivityType=設計変更」 | ActivityType は 訪問/電話/メール/商談/契約/その他/PropertyIssue。「設計変更」は無い | **スキーマ追加なしでは実装不可**。暫定: 設計中案件（設計 KPI1 対象）に `WorkId` で紐づく ActivityLogs を新しい順に表示（種別は問わない）。専用種別の追加は HIGH・別PR（O1） |
| D5 | 営業 KPI2「今月の成約金額」 | 成約日の列が無い。`EstimatedAmount` は**見込金額** | 月判定は `ExpectedCloseOn`（完了予定日）。金額は `EstimatedAmount` の合計で、**実績ではなく見込値**と画面に注記。契約日が正なら関連 WorkHistory の `ContractSignedOn` に切替可（O2） |
| D6 | 営業 KPI1「Phase != 7.契約」 | Phase=7 でも Outcome は 進行中/成約/失注/契約解除 のいずれもありうる。逆に Phase≠7 で失注済みの行もある | **Phase != 7.契約 AND Outcome = 進行中** とし、Phase 別に内訳。「今月」は期間条件ではなく在庫（現在の進行中）なので、画面ラベルは「進行中の商談件数」とする（O3） |
| D7 | 設計 KPI3「建築確認申請待ち」 | 申請待ちを示す状態は無い。`建築確認申請許可済み` は許可後の状態 | **WorkStatus = 図面確定**（図面確定済みで許可前）。工事 KPI4（本契約・未着工）と対象が重なりうる（同一行が両 KPI に出てよい。役割が異なるため） |
| D8 | 設計「商談から設計引継ぎ待ち」 | 「関連 WorkHistory が図面確定」は他リストをまたぐ条件になる | CAML はリストをまたいで絞れないため、**WorkHistory 側**で `Source = Opportunity転記 AND WorkStatus = 図面確定` を引継ぎ待ちとする（Opportunity転記は商談の成約から作られた工事）。商談側の Phase=7 AND Outcome=成約 は元商談列（`Opportunity`）の参照表示で確認 |

## A-1. 営業ダッシュボード

| KPI | 定義 | 元リスト・条件 |
|---|---|---|
| 1 進行中の商談件数 | Phase 別の件数と合計（D6） | Opportunities: `Phase != 7.契約` AND `Outcome = 進行中`。Phase 1〜6 の6区分で内訳 |
| 2 今月の成約金額 | `EstimatedAmount` 合計（見込値・D5） | Opportunities: `Phase = 7.契約` AND `Outcome = 成約` AND `ExpectedCloseOn` が当月 |
| 3 失注率 | 失注 ÷（成約＋失注＋契約解除）。分母0なら「—」 | Opportunities: `Outcome IN (成約, 失注, 契約解除)`、期間は `ExpectedCloseOn` 当月（月次）と累計の2表示。内訳: `LostReason`（融資不可/競合/家族の反対/計画中止/連絡不通/その他）別の件数。LostReason 空欄の失注は「未入力」として別掲 |
| 4 アクティブリード件数 | Phase 1〜3 の進行中件数 | Opportunities: `Phase IN (1.資料請求/問い合わせ, 2.初回接客, 3.資金計画)` AND `Outcome = 進行中` |

Webパーツ:

| パーツ | 内容 | 備考 |
|---|---|---|
| 商談一覧（Phase別ボード） | Opportunities の既存 `SalesPhaseBoard`（`provisioning/views/view_formatting/Opportunities.SalesPhaseBoard.board.json`）を `Outcome = 進行中` で表示 | **ドラッグ移動は禁止**。ボードのドラッグは Phase を書き換える編集操作のため、閲覧者は Read 権限とし、誤操作防止の注意書きをページ上に置く（runbook §3・[SP_BOARD_VIEW_APPLY_PROCEDURE](SP_BOARD_VIEW_APPLY_PROCEDURE_PO_APPROVAL.md) §3 と同方針）。権限でドラッグを止められない場合は、Phase でグループ化した通常ビュー（`フェーズ別商談`）で代替 |
| 自分担当の商談一覧 | `SalesOwnerPerson = [Me]` AND `Outcome = 進行中`、`ExpectedCloseOn` 昇順 | |
| 今週フォローアップが必要な商談 | `Outcome = 進行中` AND `ExpectedCloseOn <= [Today]+7日`（期限超過を含む。超過は強調） | 管理者は全員分。役割絞込時は `SalesOwnerPerson = [Me]` を追加 |
| 最新 ActivityLogs（自分担当） | `AssignedTo = [Me]`、`ActivityDateTime` 降順 10件 | 顧客（`CustomerId`）・種別・成果・次のアクション予定日を表示 |

## A-2. 工事ダッシュボード

| KPI | 定義 | 元リスト・条件 |
|---|---|---|
| 1 進行中工事件数 | WorkStatus 別の件数と合計 | WorkHistory: `WorkStatus != 引き渡し`（既存ビュー `進行中の工事` は 図面確定〜大工完了の7値を列挙しており同義） |
| 2 今月の引き渡し予定件数 | 当月に `CompletedOn` がある件数。内訳: 引き渡し済／未引き渡し | WorkHistory: `CompletedOn` が当月。`WorkStatus` で済/未を分ける |
| 3 工期遅延件数 | 着工日＋標準工期 < 今日 の件数（D2） | WorkHistory: `WorkStatus != 引き渡し` AND `StartDate` 非空 AND `StartDate + 標準工期(WorkType別) < [Today]`。**日付加算は CAML で書けないため Webパーツ側で算出**（runbook §4） |
| 4 契約済・未着工件数 | 本契約で図面確定のままの件数 | WorkHistory: `ContractStatus = 本契約` AND `WorkStatus = 図面確定` |

Webパーツ:

| パーツ | 内容 | 備考 |
|---|---|---|
| 進捗管理ボード | WorkStatus 8段階（図面確定→建築確認申請許可済み→デザイナー打合せ完了→発注会完了→着工→上棟→大工完了→引き渡し）の既存 `ProgressBoard`（`WorkHistory.ProgressBoard.board.json`） | 営業と同様**ドラッグ禁止**・Read 権限。代替は WorkStatus グループの通常ビュー |
| 自分担当の工事一覧 | `AssignedToPerson = [Me]` AND `WorkStatus != 引き渡し`、`StartDate` 昇順 | |
| 今週完了予定 | `WorkStatus != 引き渡し` AND `CompletedOn <= [Today]+7日`（超過を含む） | |
| アフター管理の緊急対応案件 | AfterService: `Priority = 高` AND `Status NOT IN (完了, クローズ)`、`ReceivedOn` 昇順（古い順） | 担当（`AssignedTo`）・種別（`Category`）・対応予定日を表示。既存ビュー `未完了アフター` を優先度でさらに絞る |

## A-3. 設計ダッシュボード

| KPI | 定義 | 元リスト・条件 |
|---|---|---|
| 1 設計中案件件数 | 3段階の合計と内訳 | WorkHistory: `WorkStatus IN (図面確定, 建築確認申請許可済み, デザイナー打合せ完了)` |
| 2 今月の設計完了件数 | 当月更新（D3 の注記付き） | WorkHistory: `WorkStatus = デザイナー打合せ完了` AND `Modified` が当月 |
| 3 建築確認申請待ち件数 | D7 | WorkHistory: `WorkStatus = 図面確定` |
| 4 契約前見積工事件数 | D1 | Opportunities: `Phase IN (5.プラン申込/概算見積り, 6.プラン修正/本見積り)` AND `Outcome = 進行中` |

Webパーツ:

| パーツ | 内容 | 備考 |
|---|---|---|
| 自分担当の工事設計一覧 | `DesignerPerson = [Me]`（または `PlannerPerson = [Me]`）AND `WorkStatus IN 設計中3値` | 担当列の入力運用は O4 |
| 商談から設計引継ぎ待ち | WorkHistory: `Source = Opportunity転記` AND `WorkStatus = 図面確定`（D8）。元商談（`Opportunity`）を表示し、`DesignerPerson` 未設定の行を強調 | 設計者未割当の見逃し防止 |
| 設計変更履歴 | ActivityLogs: 設計中案件に `WorkId` で紐づく活動、`ActivityDateTime` 降順（D4・暫定） | 専用種別は O1 |

## A-4. 共通セクション（全3役割）

| 項目 | 内容 |
|---|---|
| 最新の全体更新 | ActivityLogs 最新10件（`ActivityDateTime` 降順、全担当） |
| 自分宛のメモ/通知 | **将来の拡張**。v3 では枠のみ（非表示）。通知元（Power Automate / Teams）は別設計 |
| カルテへのクイックリンク | 顧客検索（CustomersV1 の既存ビュー `顧客検索`）と、公開済み顧客カルテ（検証用）ページへのリンク |

## 2. 範囲外・未確認事項

- **Payments**: 本書の範囲外。入金系 KPI・Webパーツ・権限別の見せ方は [payments_dashboard_integration_v3.md](payments_dashboard_integration_v3.md)（手順 [runbook](payments_dashboard_runbook_v3.md)・[テスト計画](payments_dashboard_test_plan.md)）を参照。粗利系 KPI は含めない。
- **Vendors / SubcontractAssignments**: 本書の KPI には使わない。`SubcontractAssignments.Work` から工事ごとの割当有無が取れるため、工事ダッシュボードへの協力業者割当状況は将来拡張（O5）。
- **売上の正本**: 売上は旧 Lists＋Excel v2 が正本（[ROLE_DASHBOARDS_PROPOSAL](ROLE_DASHBOARDS_PROPOSAL.md) §2）。営業 KPI2 は商談の見込金額で、**売上報告には使わない**。
- **実機未検証**: 本書の CAML・書式は sandbox 未検証（runbook §6 の検証手順で確認する）。

## 3. Open items（レビュー・PO確認）

| # | 内容 | 推奨 |
|---|---|---|
| O1 | ActivityType に「設計変更」を追加するか | 追加は HIGH（schema 変更）。当面は D4 の暫定表示 |
| O2 | 成約月の基準（ExpectedCloseOn か ContractSignedOn か） | 運用で ExpectedCloseOn が成約日に更新されるなら現定義、そうでなければ ContractSignedOn |
| O3 | 営業 KPI1 の「今月」の意味 | 在庫（進行中）として定義（D6）。月内新規件数が必要なら Created 列で別KPI |
| O4 | `DesignerPerson` / `PlannerPerson` / `SalesOwnerPerson` / `AssignedToPerson` の入力運用 | 自分担当パーツの前提。未入力率の確認が先 |
| O5 | 協力業者割当の工事ダッシュボード表示 | 将来拡張 |
| O6 | 標準工期（工種別）の値 | PO が決定 |
