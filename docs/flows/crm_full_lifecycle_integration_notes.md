# CRM 完全ライフサイクル 統合メモ（注意点・未解決事項・将来拡張・実機反映・展開チェックリスト）

- **状態**: 設計メモ（docs のみ・LOW・要 Codex 独立レビュー）。[統合設計書](crm_full_lifecycle_overview.md)の補足。スキーマ・コード・実機は変更しない。Refs #60 #123
- 本書の「未配備」「未適用」は、現時点で SharePoint 実機・Power Automate に**何も反映されていない**ことを意味する。配備済みと誤読しないこと。

## 1. 統合時の注意点

1. **フローはすべて未配備**。OPP2WORK / OPP2PAY の Power Automate 実体は 0 件（`tools/opp_to_work/transition.py` は offline ハーネス）。「自動作成」と書かれた箇所は設計上の挙動であり、実機では人手またはハーネスで代替する（E2E S1-05 の Partial PASS 扱い）。
2. **OPP2PAY は前提が揃うまで有効化しない**（フォールバックなし）。前提: `Payments.Amount` 任意化・`Opportunity`/`OpportunityCode`/`Source`（#230）、`PaymentsCreationLock`/`PaymentsLockToken`・`GenerationId`・ErrorCode 6 コード・`要補完Payments` ビュー（#231）の**実機適用**、および OPP2WORK の稼働。
3. **直列順序は不変**: OPP2WORK のコミット（`WorkId` 書き戻し）→ OPP2PAY。待機ループ・Delay を入れない。先行起動は無言スキップし、`WorkId` セットの再トリガーまたは日次救済で収束する。ロック列は互いに別で、相手の列を書かない。
4. **金額は自動分割しない**。予定行の `Amount`・期日等は管理者（経理担当）が補完する（営業・工事は Payments Read のみ）。`EstimatedAmount` は `Memo` の参考表示のみで、ダッシュボードの「今月の成約金額」も**見込値**（実績ではない）。税込/税抜は未決。
5. **Payments は売上の正本ではない**（旧 Lists＋Excel v2 が正本）。入金 KPI を売上報告に流用しない。
6. **物理削除をしない**。廃棄は `Opportunity転記(廃棄)` / `-ABANDONED*` ＋ `取消` のマーク。補完済み行（F1〜F5）には廃棄マークを付けない。契約解除でも工事・Payments は自動で消さず人が判断する。
7. **「契約」は独立リストではない**。`Contracts` が存在しない間は、`Phase=7.契約` AND `Outcome=成約` を契約ゲートとして扱う。1 商談 : N 契約の可否・集約規則は PO 未決（G2）。
8. **Lookup と Code は必ず両方書く**。`Payments.WorkCode`/`CustomerCode` はスキーマ上任意だが、運用では必須（突合・Power Query の正本キー）。不一致は `LOOKUP_CODE_MISMATCH` で停止する（choices は未登録：H3）。
9. **WorkHistory の索引は 19/20（残 1）**。冪等キー・`RunId` 等の新規検索列を足す設計はここで詰まる（#220 H2）。

## 2. 未解決事項

ID は出典 docs のものを保持する。本 PR はいずれも解消しない。

| # | 種別 | 内容 | 出典 |
|---|---|---|---|
| U-1 | PO | 契約の作成順序・物件作成の冪等キーと保存先、1 商談 : N 契約の可否・集約規則（G1–G3） | #220 §4 |
| U-2 | PO | AfterService 起票の起点別イベント ID・既存 `AfterServiceId` 採用条件・`Priority`/`WarrantyType` 値（G4）。**自動起票の可否そのもの**が未決 | #220 §2.4 |
| U-3 | PO | 有償発展時の作成順序（工事先行か親更新先行か）と孤児工事の判定責任（G5）。自動作成の可否 | #220 §4 |
| U-4 | PO | 初回 live 承認（#11）。実機フロー配備・移行投入の前提（G6） | #220 §4 |
| U-5 | HIGH | `Contracts` スキーマ PR（H1）／冪等キー・`RunId` 列追加（H2）／監視ビュー `成約済み(工事未作成)`・`要物件確認` と手動解決キュー、C5 用 ErrorCode choices（H3） | #220 §4 |
| U-6 | HIGH | sandbox 既存リストの実機追従（`AfterService.RelatedWork`/`AssignedToPerson` 未適用、Opportunities の非追加専用ドリフト：H4） | #220 §4 |
| U-7 | 設計 | 税込/税抜、返金行の表現（返金フローは範囲外）、中間金の回数、取消 ID の承認の持ち方 | Payments 設計 §9・生成 §4.2 |
| U-8 | 設計 | 「自分担当の Payments」の結合方式（O-P1）、予算達成状況の対象期間（O-P3）、標準工期の値（D2）、`設計変更` ActivityType の不在（D4） | ダッシュボード v3 / payments 統合 v3 |
| U-9 | 設計 | #220 の Payments 節（§2.5・B9・C6）は #221 マージ後も **TBD のまま**。本ライフサイクルの Payments 取消・復旧判定を #220 へ追補する別 PR が必要 | #220 §2.5 |
| U-10 | 設計 | 担当者通知（補完待ち・LOCK_FENCED）は未設計。当面は ActivityLogs ビューの目視運用 | Payments 生成 §4.1-A |

## 3. 将来拡張（本 PR の範囲外）

- AfterService 自動起票（定期点検の 1・5・10 年導出、受付起点別イベントキー）と、有償発展→小口 WorkHistory の作成補助（PO ゲート G4/G5 の後）。
- `Contracts` リストの新設と、契約を独立ステージとして扱う統合図への更新。
- Payments の担当者通知・督促（Power Automate リマインダー）と、返金フロー。
- 入金額の自動集計列（`WorkHistory` 側）や、成約日列の追加による「今月の成約金額」の実績化。
- 移行投入（loader / graph_client の対象リスト拡張・チェックポイント：H5）と SF→CRM Payments 写像の本番適用。

## 4. Antigravity 復帰後の SharePoint 実機反映タスク一覧

実行は Antigravity 復帰後・**PO 承認後**・承認済み sandbox（`nojima-crm-sandbox`）のみ。旧デモサイトには触らない。各タスクは read-only の確認から始め、書込は G6（初回 live 承認）後に限る。

| # | タスク | 依存 | 根拠 |
|---|---|---|---|
| R-1 | `lists.json` と実機のスキーマ差分を read-only で取得（H4: `AfterService.RelatedWork`/`AssignedToPerson`、Opportunities ドリフト） | なし | #220 §4 |
| R-2 | PR #230/#231 の Payments 生成前提列（`Amount` 任意化、`Opportunity`/`OpportunityCode`/`Source`、Opportunities のロック列、`GenerationId`、ErrorCode choices、`要補完Payments` ビュー）のスコープ付き段階適用 | R-1・PO 承認（`PO-APPROVED:`） | Payments 生成 §0 |
| R-3 | Payments リストの実機作成確認（未作成なら R-4 以降を実施しない） | R-2 | Payments 設計・payments runbook §0 |
| R-4 | Payments 権限付与・確認 T8〜T11（営業=Read・工事=Read・設計=未付与・管理者=Full）と変更記録 | R-3 | role_dashboards_runbook §3.1、`docs/ops/PERMISSION_CHANGE_LOG.md` |
| R-5 | 役割別ダッシュボード 3 ページ（営業/工事/設計）の構築 | 担当 M365 列の入力率確認（migration_plan T1） | role_dashboards_runbook_v3 |
| R-6 | Payments ダッシュボード統合・管理者ページの構築（JSON 書式・CAML 検証） | R-3〜R-5 | payments_dashboard_runbook_v3 |
| R-7 | 顧客カルテの商談一覧 Webパーツ（`カルテ用商談` ビュー）の構築 | なし | opportunity_webpart_runbook |
| R-8 | 監視ビュー `成約済み(工事未作成)`・`要物件確認` と ActivityLogs ErrorCode 追加（H3、HIGH 別 PR） | H3 の PR マージ | #220 §4 |
| R-9 | OPP2WORK の Power Automate 実装・配備（sandbox で E2E S1-05 を Full PASS 経路へ） | R-1・R-8・G6 | 遷移仕様・PA 設計 §10 |
| R-10 | OPP2PAY の実装・配備（OPP2WORK 稼働後のみ有効化） | R-2・R-9 | Payments 生成 §0・§1 |
| R-11 | 実環境確認項目 U1〜U6（一意制約違反時の応答、ごみ箱と一意制約、スロットリング 等） | G6 | #220 §5 |
| R-12 | E2E S1〜S8 の実施と結果記録（SCENARIO 記録の保存列を事前確認） | R-9・R-10 | e2e runbook |

## 5. 本番展開チェックリスト

全項目を満たすまで本番テナントへ適用しない。上から順に評価し、1 つでも未達なら停止する。

**A. 設計・レビュー**
- [ ] 統合設計書・本メモと各個別 docs の記述が一致している（食い違いは個別 docs と `lists.json` を優先）
- [ ] HIGH 領域（Payments 生成・スキーマ）の Codex 独立レビューが完了している
- [ ] PO ゲート G1–G6 のうち本番に必要なものの決定が記録されている（少なくとも G6 初回 live 承認）

**B. スキーマ・権限**
- [ ] 実機スキーマが `lists.json` と一致（R-1 の差分ゼロ。索引残枠を確認）
- [ ] Payments 生成前提（#230/#231）が適用済みで、Payments 権限が営業=Read・工事=Read・設計=未付与・管理者=Full
- [ ] ActivityLogs の ErrorCode choices が使用するコードを網羅（`LOOKUP_CODE_MISMATCH` 等を使う場合は H3 適用済み）

**C. フロー（有効化順）**
- [ ] OPP2WORK を sandbox で E2E 検証し、冪等（再実行で重複なし）・ロック・fencing・書き戻しを確認
- [ ] OPP2PAY は OPP2WORK 稼働後にのみ有効化（直列条件・補完済み保護 F1〜F5・取消後ガードを確認）
- [ ] 失敗時の運用（PO 確認キュー、ロールバック手順）が担当者に周知されている

**D. データ・検証**
- [ ] 移行投入がある場合、dry-run と行単位チェックポイントを確認（H5）
- [ ] E2E S1〜S8 の結果が Full PASS／Partial PASS／実施不可で区別して記録されている（実施不可を PASS に含めない）
- [ ] ダッシュボードの金額 KPI に「見込値・参考表示」の注記があり、売上報告に使わない運用が周知されている

**E. 戻し方**
- [ ] 各フローの停止手順と、廃棄マーク行・孤児行の後片付けスケジュールが確認済み
- [ ] 本番適用前のスナップショット（スキーマ・権限）を取得済み
