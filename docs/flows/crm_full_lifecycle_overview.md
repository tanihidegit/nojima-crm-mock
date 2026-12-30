# CRM 完全ライフサイクル 統合設計書（顧客→物件→商談→契約→工事→入金→アフター→有償小口）

- **状態**: 設計（docs のみ・LOW・要 Codex 独立レビュー）。`schema.json` / `lists.json`・コード・SharePoint 実機・Power Automate は変更しない。Refs #60 #123
- **基準**: `origin/main` `c540b05`（PR #231 マージ後）。列・選択肢の根拠は `provisioning/schema/lists.json`。
- **位置づけ**: PR #187〜#231 で個別に整備された設計 docs を**一つの見取り図に束ねる索引兼正本パス**。詳細仕様の正本は各 docs にあり、本書はそれを再定義しない。食い違いを見つけたら**各個別 docs と `lists.json` が優先**する。
- **オーナー確定（2026-12-06）**: CRM の一連フローは「商談入力 → 契約 → 物件作成 → 工事履歴移行 → アフター管理」。各ステージ間は**ルックアップ紐づけ**で連携し、**二重入力はしない**。
- 統合時の注意点・未解決事項・本番展開チェックリストは [crm_full_lifecycle_integration_notes.md](crm_full_lifecycle_integration_notes.md)。

## 0. 依頼文と実態の差異（先に明記）

統合にあたり、依頼文の記述を実スキーマ・既存 docs と突き合わせた。本書は**実態**で書く。

| # | 依頼文の記述 | 実態（根拠） | 本書の扱い |
|---|---|---|---|
| Y1 | Phase「1.資料請求→2.ヒアリング→3.提案→4.見積→5.契約前最終確認→6.最終調整→7.契約」 | `1.資料請求/問い合わせ` / `2.初回接客` / `3.資金計画` / `4.土地提案/決定` / `5.プラン申込/概算見積り` / `6.プラン修正/本見積り` / `7.契約`（SF 7段階。`lists.json` Opportunities.Phase） | 実スキーマ名を使用（[e2e シナリオ X7](../e2e/crm_lifecycle_test_scenarios.md)・[ダッシュボード v3 D1](../dashboard/role_dashboards_spec_v3.md) と同じ） |
| Y2 | 「引き渡し後 AfterService が**自動発生**」 | **自動起票フローは未設計**。AfterService は人手起票（SharePoint 標準フォーム）が現行。起点別イベントキーも未決（[#220 §2.4・G4](../architecture/lifecycle_idempotency_recovery_gap_matrix.md)） | 「**人手起票（自動化は未設計・PO ゲート G4）**」と明記。アーキテクチャ上の接続点だけ示す |
| Y3 | 「`IsBillable=有償発展` で小口 WorkHistory を**自動作成**」 | 自動作成フローは未設計。有償発展は**人手で 1 件ずつ**（[#220 G5](../architecture/lifecycle_idempotency_recovery_gap_matrix.md)）。#220 §3.1.1 は**未入金時の取消手順**であり、作成手順ではない | 「人手作成＋逆リンク（`RelatedWork`/`RelatedWorkCode`）。取消手順は #220 §3.1.1」と明記 |
| Y4 | 「契約」ステージ・`Contracts` リスト | **`Contracts` リストは現行 `lists.json` に存在しない**（#220 H1）。契約の実体は `Opportunities` の `Phase=7.契約` AND `Outcome=成約` と、`WorkHistory.ContractCode` / `ContractStatus` | 「契約」は商談の成約ゲートとして扱い、独立ステージ（独立リスト）としては描かない |
| Y5 | 「Payments.CustomerCode / WorkCode が必須」 | `WorkId`・`CustomerId`（Lookup）が必須。`WorkCode`・`CustomerCode`（Text）は**任意**（`lists.json`）。Payments 設計書の運用上は冗長保持を必ず設定 | 表 §2 で「Lookup 必須／Code 任意（運用で設定）」と区別 |
| Y6 | 「Properties→Customers: Customer/CustomerCode」 | `Customer`(Lookup) と `CustomerCode`(Text) とも**必須** | 一致 |
| Y7 | 「Opportunities.Property は任意」 | 列は任意。**成約遷移時は `Property` と `PropertyCode` の両方が必須**（遷移仕様 §1・§2） | 「列は任意／遷移時必須」と記載 |
| Y8 | 「AfterService→WorkHistory: RelatedWork/RelatedWorkCode」 | 列は `lists.json` にあるが、**sandbox 実機では未適用**（#220 H4・Item #75） | 実機未反映として記載 |
| Y9 | 「Power Automate の OPP2WORK / OPP2PAY」 | 実フローは**0 件**。`tools/opp_to_work/transition.py` は offline ハーネス。OPP2PAY はフロー実体なし・**有効化禁止**（PR #231 の前提が配備されるまで） | 全フローを「設計済み・未配備」と区別 |

**状態の凡例**（本書全体で使用）: **設計済み**＝仕様が docs で確定（実装・配備は別）／**schema 反映済**＝`lists.json` に列あり（実機未適用を含む）／**配備済**＝実機で稼働（現時点で該当なし）／**未設計**＝仕様がない／**人手**＝担当者の操作。

## 1. ライフサイクル全体図

```
 顧客登録 (CustomersV1)                         [人手]
    ↓  Customer / CustomerCode
 物件登録 (Properties)                          [人手・既存物件選択が現行運用]
    ↓
 商談作成 (Opportunities)  CustomerId/CustomerCode 必須、Property/PropertyCode は成約遷移時に必須
    │  Phase 遷移（1 段ずつ・人手）
    │  1.資料請求/問い合わせ → 2.初回接客 → 3.資金計画 → 4.土地提案/決定
    │  → 5.プラン申込/概算見積り → 6.プラン修正/本見積り → 7.契約
    │  Outcome: 進行中 / 成約 / 失注 / 契約解除
    │
    └─ [成約ゲート] Phase=7.契約 AND Outcome=成約   （＝「契約」。独立リストはない：Y4）
         │
         ├─(1) OPP2WORK  WorkHistory 自動作成              [設計済み・フロー未配備]
         │      WorkCreationLock + LockToken(fencing) / 冪等ガード WorkId 設定済みならスキップ
         │      WorkStatus 9段階: デザイナー打合せ開始 → 図面確定 → 建築確認申請許可済み → デザイナー打合せ完了
         │        → 発注会完了 → 着工 → 上棟 → 大工完了 → 引き渡し   [中間工程は手動、着工・引渡は Flow 11 適用時に日付連動]
         │      ※ 小口工事(100万円未満)は対象外（別導線）
         │
         └─(2) OPP2PAY  Payments 予定行 3 件自動作成        [設計済み・schema 反映済(PR #231)・フロー未配備]
                 OPP2WORK 成功（WorkId 確定）後の直列実行。PaymentsCreationLock + PaymentsLockToken
                 契約金 / 中間金 / 最終金。Amount・DueDate 等は空 → 管理者(経理担当)が補完 [人手]
                 PaymentStatus: 請求前 → 請求中 → 入金済 / 一部入金 / 未入金 / 取消

 引き渡し後 (WorkStatus=引き渡し)
    └─ AfterService 起票                                  [人手・自動化は未設計：Y2 / G4]
           Status: 未対応 → 調査中 → 手配中 → 対応中 → 完了 / クローズ
           IsBillable: 無償 / 有償発展
              └─ 有償発展 → WorkHistory(WorkClass=小口) を別途作成し RelatedWork/RelatedWorkCode で逆リンク
                                                           [人手・自動化は未設計：Y3 / G5]
                    └─ Payments(PaymentType=小口) を人手作成。未入金なら #220 §3.1.1 で取消可
                       ＝ 有償小口の再帰（小口工事 → 入金 → 次のアフター）
```

「再帰」は、有償小口の `WorkHistory` もまた `AfterService` の対象になりうる構造を指す。再帰的な自動生成はしない（各段が人手起票）。

## 2. ステージ間ルックアップ紐づけ表

元→先の参照。**Lookup が参照の正本、`*Code`（Text）は突合・ロード用の冗長ミラー**で、両者が食い違わないことを各フローが保証する。

| 元 | 先 | Lookup 列 | 冗長保持 Code 列 | 必須（`lists.json`） | 設計 PR / 根拠 |
|---|---|---|---|---|---|
| Properties | CustomersV1 | `Customer` | `CustomerCode` | Lookup・Code とも必須 | base |
| Opportunities | CustomersV1 | `CustomerId` | `CustomerCode` | 両方必須 | base |
| Opportunities | Properties | `Property` | `PropertyCode` | 列は任意。**成約遷移時は両方必須** | #187 |
| Opportunities | WorkHistory | `WorkId` | （なし） | 任意（遷移後にフローが書き戻す） | #187 |
| WorkHistory | CustomersV1 | `Customer` | `CustomerCode` | 両方必須 | base |
| WorkHistory | Properties | `Property` | `PropertyCode` | 列は旧行互換で任意。**新規自動作成では両方必須** | base / #187 |
| WorkHistory | Opportunities | `Opportunity` | `OpportunityCode` | 任意（過去取込・手動行は空。自動作成行は設定） | #187 |
| Payments | WorkHistory | `WorkId` | `WorkCode` | Lookup 必須・Code 任意（運用で設定：Y5） | #221 |
| Payments | CustomersV1 | `CustomerId` | `CustomerCode` | Lookup 必須・Code 任意（運用で設定：Y5） | #221 |
| Payments | Opportunities | `Opportunity` | `OpportunityCode` | 任意（自動作成行は設定、手動・旧行は空可） | #230 |
| ActivityLogs | CustomersV1 | `CustomerId` | （なし） | 必須 | base |
| ActivityLogs | WorkHistory | `WorkId` | （なし） | 任意 | base |
| AfterService | CustomersV1 / Properties | `Customer` / `Property` | `CustomerCode` / `PropertyCode` | Code は必須、Lookup は任意 | base |
| AfterService | WorkHistory | `RelatedWork` | `RelatedWorkCode` | 任意（有償発展時に設定）。sandbox 実機は未適用（Y8） | #187 系 / #220 |

補足: `SubcontractAssignments`（協力業者割当）は `Property` / `Work` / `Vendor` を参照するが、本ライフサイクルの主経路外（役割ダッシュボードでも不使用）。

## 3. 各遷移のトリガー・制御

| 遷移 | トリガー条件 | 状態 | 詳細の正本 |
|---|---|---|---|
| 商談 → 工事 | `Phase=7.契約` AND `Outcome=成約`、かつ (a) Phase/Outcome が今回の更新で変化 または (b) `WorkId` 未設定、かつ `WorkCategory` が遷移対象（小口工事は対象外）。**`WorkId` 設定済みなら作成せず終了** | 設計済み・フロー未配備 | [opportunity_to_work_transition.md §3](opportunity_to_work_transition.md)、[PA 実装設計](opportunity_to_work_power_automate_design.md) |
| 商談 → Payments | 上記条件に加え **OPP2WORK 成功確認**（`WorkId` 非 null、工事が廃棄マークなし、`WorkHistory.OpportunityCode == OpportunityId`）。起動契機は (a) Phase/Outcome 変化 (b) `WorkId` セット (c) 手動/日次救済。**待機ループなしの直列**（先に起動したら無言スキップし再トリガーを待つ） | 設計済み・schema 反映済・フロー未配備（有効化禁止） | [opportunity_to_payments_generation.md §1](opportunity_to_payments_generation.md) |
| 工事 → アフター | `WorkStatus=引き渡し` 後に担当者が AfterService を起票。**自動発生フローは未設計**（Y2）。定期点検は引渡日から 1・5・10 年で決定的に導出できる可能性があるが起点日列が未確定 | 人手（未設計） | [#220 §2.4](../architecture/lifecycle_idempotency_recovery_gap_matrix.md)、[AFTER_SERVICE_LIST_DESIGN](../roadmap/AFTER_SERVICE_LIST_DESIGN.md) |
| アフター → 有償小口 | `IsBillable=有償発展` に更新し、別の `WorkHistory`（`WorkClass=小口`）を人手作成して `RelatedWork`/`RelatedWorkCode` で逆リンク。金額の二重計上は禁止 | 人手（自動化は未設計・G5） | [#220 §2.4 / B8](../architecture/lifecycle_idempotency_recovery_gap_matrix.md) |
| 取消（有償発展・未入金） | 全 Payments が未入金系で入金額合計 0 のときのみ、Payments 取消 → 派生工事の取消扱い → 親の逆リンク解除（`IsBillable` を `無償` へ戻す案A）。入金ありは取消不可（返金は範囲外） | 設計提案（#220 §3.1.1） | 同左 |

`Outcome` が `失注` / `契約解除` / `進行中` のときフローは何もしない。後から `契約解除` に変わっても**既存工事・Payments を自動削除・変更しない**（人が判断。[工事ロールバック](opportunity_to_work_rollback.md)・[Payments ロールバック](opportunity_to_payments_rollback.md)）。

## 4. 二重入力防止の技術保証

二重入力の防止は「同じ情報を再入力させない（転記・参照）」と「同じ行を二重に作らない（冪等）」の二層で保証する。

| 層 | 保証 | 仕組み | 正本 |
|---|---|---|---|
| 転記 | 商談の顧客・物件・金額情報を工事・入金へ再入力させない | OPP2WORK が顧客・物件・工種を転記し、双方向リンク（`Opportunities.WorkId` ↔ `WorkHistory.Opportunity`）を書き戻す。OPP2PAY は顧客・工事・商談を継承。**金額は自動分割・自動入力しない**（`EstimatedAmount` は `Memo` に参考表示のみ） | 遷移仕様 §4–5、Payments 生成 §2–3 |
| 冪等キー | 同じ成約で工事・入金予定行を二重に作らない | 工事: `Opportunities.WorkId` 設定済みガード。入金: `Opportunity` × `PaymentType` の被覆（有効行 3 種）で判定。取消済み・`-ABANDONED` 行は除外 | 遷移仕様 §3、Payments 生成 §4 |
| 排他ロック | 並行実行（フロー同士・手動ボタン）を直列化 | 工事: `WorkCreationLock` ＋ `LockToken`。入金: `PaymentsCreationLock` ＋ `PaymentsLockToken`。**別ロック列で互いに待たず奪わない** | 遷移仕様 §7.1、Payments 生成 §6 |
| fencing token | 期限切れロックを奪取された旧保持者の遅延書込を無効化 | 保持者ごとの単調増加 token。書込前に再確認し、`GenerationId`（Payments）/ `RunId` で世代を識別。fenced 側は `LOCK_FENCED` で自世代を**廃棄マーク**（物理削除しない） | 遷移仕様 §7.1.1–7.1.3、Payments 生成 §6.3 |
| 補完済み行保護 | 担当者が入力した予定行をフローが上書き・廃棄しない | **F1〜F5 判定**（Amount>0 / DueDate / 請求・入金日・入金額 / `PaymentStatus≠請求前` / 最終更新者がサービスアカウント以外）。該当行は廃棄マークを付けず維持し PO 確認キューへ。廃棄は行 ETag 条件付き更新（412 は再判定） | Payments 生成 §4.1-A |
| 取消後の再作成ガード | 担当者が意図して取消した予定行を自動再作成しない | `取消`（`-ABANDONED` なし）が商談にあれば `PAYMENTS_GENERATION_SKIP`（`CANCELLED_BY_OWNER`）。再作成は手動手順（`PAYMENTS_MANUAL_RECREATE_AFTER_CANCEL`） | Payments 生成 §4.2 |
| 取消時の補完済み保全 | 取消で人の入力を失わない | 有償発展の取消は未入金時のみ。Payments は**取消状態へ更新（物理削除しない）**。入金ありは取消不可（#220 §3.1.1） | #220 §3.1.1 |
| Lookup/Code 整合 | 参照と冗長コードのずれを検出 | Lookup が指す行の ID と Code を文字列比較し、不一致は `LOOKUP_CODE_MISMATCH` で**停止し手動解決キューへ**（自動補正しない）。工事リンク検証は `PAYMENT_WORK_LINK_MISMATCH` | #220 §3.1.1 手順 0、Payments 生成 §6.2 |

**留意（schema 状態）**: `LOOKUP_CODE_MISMATCH` / `BILLABLE_MISSING_RELATED_WORK` / `AFTERSERVICE_CANCEL_BLOCKED` は現行 `ActivityLogs.ErrorCode` choices に**未登録**（#220 H3・HIGH 別 PR）。Payments 系の 6 コード（`PAYMENTS_GENERATION_SKIP` ほか）と `LOCK_FENCED` は PR #231 で登録済み。

## 5. 役割ごとの操作パス

役割別権限の正本は [role_dashboards_runbook_v3.md §3.1](../dashboard/role_dashboards_runbook_v3.md)（PR #224 の Payments 権限：営業=Read・工事=Read・設計=未付与・管理者=Full）。ここでは業務上の操作パスのみ示し、**権限マトリクスで編集権限のない役割には Payments の編集操作を割り当てない**（[payments_dashboard_integration_v3](../dashboard/payments_dashboard_integration_v3.md)の各役割 KPI 表示範囲とも整合）。

**Payments 補完の担当**: 現行設計では管理者（経理担当）が行う。経理ロールの専用グループ化（Payments の編集権限を持つ別グループ）は将来拡張として別 PR で検討する。

| 役割 | 操作パス（誰が何をするか） | Payments の可視性 |
|---|---|---|
| 営業 | 顧客 → 物件 → 商談の作成・編集、Phase 1→7 の 1 段ずつの更新、成約（`Outcome=成約`）の入力。Payments は**参照のみ**（ダッシュボード KPI・未入金アラートの確認）で、補完・状態更新はしない | Read のみ（自分担当の絞込は未確定：O-P1） |
| 工事 | `WorkHistory` の `WorkStatus` 進捗・`StartDate`/`CompletedOn` 更新、引き渡し後のアフター起票。Payments は**参照のみ**（自分担当工事の入金状況の確認）で、入金操作はしない | Read のみ |
| 設計 | `WorkHistory` の設計関連項目（`DesignerPerson` / `PlannerPerson` 等）と `図面確定` 〜 `デザイナー打合せ完了` の更新 | **非表示**（権限マトリクスどおり。設計向けは `WorkHistory.Amount` ベースの軽量 KPI のみ） |
| 管理者（現行は経理担当を兼ねる） | 全操作、権限管理。**Payments の補完**（予定行の `Amount` / `DueDate` / `InvoiceDate` / `PaymentMethod` 入力）、**`PaymentStatus` 遷移操作**（請求前→請求中→入金済 等）、**取消判断**（返金フローは範囲外）、PO 確認キューの解消、`LOCK_FENCED` / `PAYMENTS_PROTECT_FILLED_ROW` の確認 | 全件 Full（Payments の編集は管理者のみ） |

## 6. ダッシュボード統合マップ

| ダッシュボード | 主な内容（Opportunities / WorkHistory / AfterService） | Payments 統合 | 正本 |
|---|---|---|---|
| 営業（PR #222） | 進行中の商談（Phase 別）・今月の成約金額（`EstimatedAmount` の**見込値**・D5）・失注率・アクティブリード・自分担当の商談 | 未入金アラート等（PR #228 A-1） | [role_dashboards_spec_v3 A-1](../dashboard/role_dashboards_spec_v3.md)、[payments_dashboard_integration_v3 A-1](../dashboard/payments_dashboard_integration_v3.md) |
| 工事（PR #222） | 進行中工事（WorkStatus 別）・今月の引き渡し予定・工期遅延・進捗管理ボード | 入金進捗（PR #228 A-2） | 同 A-2 |
| 設計（PR #222） | 設計中案件・建築確認待ち（`図面確定`）・引継ぎ待ち | 軽量のみ（PR #228 A-3） | 同 A-3 |
| 管理者（PR #228・新規ページ） | — | 月次入金サマリ（`PaymentType` 別）・未入金一覧・分割入金進捗・予算達成状況（見込 vs 実績の**参考表示**） | [payments_dashboard_integration_v3 A-4](../dashboard/payments_dashboard_integration_v3.md) |
| 顧客カルテ（PR #223） | 顧客ごとの商談一覧 Webパーツ（Phase バッジ・Outcome アイコン）と工事履歴を並べ、商談→工事を 1 画面で追う | — | [opportunity_webpart_design.md](../karte/opportunity_webpart_design.md) |

注意: Payments は工事単位の入金進捗の**参照用**で、売上の正本ではない（旧 Lists＋Excel v2 が正本。[Payments 設計 §1.1](../payments/payment_management_design.md)）。ダッシュボードの金額 KPI を売上報告に使わない。実機反映（Web パーツ・JSON 書式）は未実施（[統合メモ](crm_full_lifecycle_integration_notes.md)）。

## 7. 既存設計 docs 参照一覧

| 領域 | 文書 | PR | カバー範囲 |
|---|---|---|---|
| 商談→工事 | [opportunity_to_work_transition.md](opportunity_to_work_transition.md) | #187 | 目的・リンク構造、トリガー、転記ルール、書き戻し、排他（WorkCreationLock / fencing）、失敗時運用 |
| 商談→工事 | [opportunity_to_work_power_automate_design.md](opportunity_to_work_power_automate_design.md) | #200 | PA 実装設計（L1–L5、412 分岐、採番リトライ、部分失敗） |
| 商談→工事 | [test_plan](opportunity_to_work_test_plan.md) / [rollback](opportunity_to_work_rollback.md) | #187 系 | テスト計画・ロールバック手順 |
| 商談→Payments | [opportunity_to_payments_generation.md](opportunity_to_payments_generation.md) | #227 | 予定行 3 行の自動作成、世代・補完済み保護（F1–F5）、排他、取消後ガード |
| 商談→Payments | [test_plan](opportunity_to_payments_test_plan.md) / [rollback](opportunity_to_payments_rollback.md) | #227 | テスト計画・ロールバック |
| Payments 設計 | [payment_management_design.md](../payments/payment_management_design.md) | #221 / #230 / #231 | 列定義・状態遷移・不変条件・ビュー（`要補完Payments` ほか） |
| 冪等性・復旧 | [lifecycle_idempotency_recovery_gap_matrix.md](../architecture/lifecycle_idempotency_recovery_gap_matrix.md) | #220 | 契約・物件・工事・アフターの冪等性ギャップ、書込境界別復旧、有償発展の取消（C5）、PO/HIGH ゲート |
| 冪等性・入力監査 | [lifecycle_idempotency_audit.md](lifecycle_idempotency_audit.md) / [opportunity_input_flow_audit.md](opportunity_input_flow_audit.md) | #208 / #217 | 段階別の不足、入力フロー実行可否マトリクス |
| E2E | [crm_lifecycle_test_scenarios.md](../e2e/crm_lifecycle_test_scenarios.md)（＋ [runbook](../e2e/crm_lifecycle_test_runbook.md) / [acceptance](../e2e/crm_lifecycle_acceptance_criteria.md)） | #229 | S1〜S8 統合シナリオ（新築一巡・失注・契約解除・有償発展・分割入金・権限・カルテ・Excel） |
| 顧客カルテ | [opportunity_webpart_design.md](../karte/opportunity_webpart_design.md) | #223 | 商談一覧 Webパーツ・CAML・JSON 書式 |
| ダッシュボード | [role_dashboards_spec_v3.md](../dashboard/role_dashboards_spec_v3.md) | #222 | 営業/工事/設計の KPI・Webパーツ・スキーマ差異（D1〜D8） |
| ダッシュボード | [payments_dashboard_integration_v3.md](../dashboard/payments_dashboard_integration_v3.md) | #228 | Payments の役割別統合・管理者ページ |
| 権限・構築 | [role_dashboards_runbook_v3.md](../dashboard/role_dashboards_runbook_v3.md)（§3.1 T8〜T11）/ [payments_dashboard_runbook_v3.md](../dashboard/payments_dashboard_runbook_v3.md) | #224 / #228 | Payments 権限マトリクス・検証手順 |
| 移行・Excel | [sf_payments_mapping_design.md](../migration/sf_payments_mapping_design.md)（sf_to_crm Payments 写像）/ [EXCEL_V3_POWERQUERY_DESIGN.md](../dashboard/EXCEL_V3_POWERQUERY_DESIGN.md) | #225 / #226 | SF→CRM Payments 列写像、Excel v3 差替え計画 |
| スキーマ | `provisioning/schema/lists.json`（`Payments` 生成前提列は #230 / #231） | #230 / #231 | `Amount` 任意化、`Opportunity`/`OpportunityCode`/`Source`、ロック列、`GenerationId`、ErrorCode choices |
