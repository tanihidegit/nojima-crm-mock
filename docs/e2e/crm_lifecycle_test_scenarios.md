# CRM 全体ライフサイクル 統合テストシナリオ（顧客→物件→商談→工事→Payments→アフター）

- **状態**: **docs-only・LOW・テスト計画のみ**。スキーマ・コード・実データ・権限・SharePoint 実機・Power Automate は変更も接続もしない。本書は実機未実施で、**未実施を PASS にしない**。Refs #60 #117
- **基準**: `origin/main` `61897ae`（PR #220〜#226 反映後。以降に merged の #228 `8bc5960`〔Payments ダッシュボード統合〕も本書の整合対象。§10）。正本スキーマは `provisioning/schema/lists.json`（9 リスト: 顧客V1 / 物件 / 工事履歴 / 活動履歴 / 商談 / アフター管理 / 業者マスタ / 協力業者割当 / 入金管理）。
- **実行時期**: Antigravity 復帰（12/9 以降）。実行手順は [runbook](crm_lifecycle_test_runbook.md)、判定基準は [acceptance criteria](crm_lifecycle_acceptance_criteria.md)。
- **既存 E2E との関係**: [`REAL_E2E_PLAN.md`](REAL_E2E_PLAN.md) は旧 V1〜V24 の実機確認計画。本書はその後に設計が揃った商談→工事→Payments→アフターの**業務横断**を対象にし、置き換えない。

## 0. 依頼文との差異（先に明記・本書の扱い）

リポジトリを実読した結果、依頼文の前提と異なる点がある。シナリオは**実態に合わせて**書き、差異は判定でも区別する。

| # | 依頼文の前提 | 実態（根拠） | 本書の扱い |
|---|---|---|---|
| X1 | 「商談成約 → Payments 自動作成（PR #115 新フロー前提）」 | **自動作成の設計は無い**。[Payments 設計 §1.2](../payments/payment_management_design.md): 商談→工事の遷移フローは Payments を**自動作成しない**（分割率が個別契約で異なるため）。行は経理・営業が人手で作成する。PR #115 は `docs(presentations)` の PR で、商談→Payments フローではない（`095e3de`）。 | S1-06 は**人手作成を現行仕様（必須）**とする。自動作成は「将来フローが設計・配備された場合のみ」の**参考項目 R-AUTO**（現状 N/A、FAIL にしない）。自動作成を要望する場合は別途設計 PR が要る |
| X2 | 「商談成約 → 工事レコード自動作成（PR #187 フロー）」 | PR #187 は**商談→工事の入力リンク設計**（`feat/opportunity-work-linkage-sf`）。**Power Automate フロー実体は 0 件**（[#220 §1.1](../architecture/lifecycle_idempotency_recovery_gap_matrix.md) が引く Item #75 の棚卸し）。`tools/opp_to_work/transition.py` は offline ハーネス。 | S1-05 は前提条件 P-FLOW で分岐: **フロー配備済み＝Full PASS（自動作成を確認）**／**未配備＝Partial PASS（人手/ハーネスで WorkHistory を作成し、`OpportunityCode` 等の Lookup/Code を手動設定して整合性を確認。「フロー未配備」と記録。自動作成の PASS にはしない）**。S1-05 がどちらの PASS かを必ず結果に明記する（§2.1） |
| X3 | 「契約解除 → WorkHistory に Abandoned マーク」 | `Opportunity転記(廃棄)` / `-ABANDONED*` は**同時実行の競合（WONRACE）・孤児の後片付け**用で、契約解除用ではない（[遷移仕様 §7.1.2–7.1.3](../flows/opportunity_to_work_transition.md)）。契約解除時、工事は**自動で消さず**、人が `WorkStatus` と `ContractStatus=解約` を更新する（[rollback](../flows/opportunity_to_work_rollback.md) 26 行）。 | S3 は「自動で消えない・廃棄マークが付かない」ことと、**人手の `ContractStatus=解約` 更新**を確認する。Abandoned マークの確認は**競合起因の別シナリオ（本書では S3-X 参考）**に限る |
| X4 | 「PR #220 §3.1.1 の C5 取消手順を契約解除に適用」 | C5 は**アフター由来の有償発展工事**の取消（§3.1.1）。商談の契約解除そのものの取消手順ではない。`Payments` 実名は [#221 マージ後](../payments/payment_management_design.md) に確定し、#220 の「Payments 列名は暫定名・TBD」は**更新待ち**（#220 §2.5, §3 B9, C6 は TBD のまま）。 | S3 は C5 を**アフター派生工事がある場合のみ**適用（S3-06）。それ以外の契約解除は取消手順が**未定義（N）**であることを確認項目にする。Payments の取消は設計 §4.1 の `PaymentStatus=取消` を用いる |
| X5 | 「Payments 入金済がある場合の返金フロー（範囲外）」 | 設計 §9-4: 返金行の表現は未決。#220 §3.1.1 も返金フローは範囲外。 | 本書も範囲外。「取消不可・要 PO」で停止することのみ確認（S3-07） |
| X6 | 「GO/NO-GO CONDITIONAL-GO 残課題 5 件」 | `FINAL_DECISION_1127.md` の承認条件は 3 件（P5 許容 / QA E1・F / ActivityLogs 除外）。「5 件」の一覧はリポジトリ内に**見つからない**。確認できるのは `role_dashboards_spec_v3.md` の「残課題 #1（役割別ダッシュボード）」と `opportunity_webpart_design.md` の「残課題#3（カルテへの商談連携, #109）」のみ。 | §8 の対応表は**確認できた #1・#3 と、本セッションの設計 PR（Payments / 権限 / Excel / Lifecycle）の対応**を示し、5 件の特定は**未確認**として PO に確認を求める |
| X7 | 「Phase 1→2→…→7.契約」 | 実スキーマ: `1.資料請求/問い合わせ` / `2.初回接客` / `3.資金計画` / `4.土地提案/決定` / `5.プラン申込/概算見積り` / `6.プラン修正/本見積り` / `7.契約`。依頼文の「4.見積」は存在しない（ダッシュボード v3 D1 と同じ）。 | 以降は実スキーマ名のみ使用。S2 の「Phase=4.見積」は `5.プラン申込/概算見積り` または `4.土地提案/決定` に読み替え（S2 は **5.プラン申込/概算見積り**を採用） |
| X8 | 顧客の「見込み」「個人」 | `CustomerStatus` は `OB` / `商談中` / `見込み` / `小口のみ`、`CustomerType` は `個人` / `法人`（どちらも存在）。 | 変更なし |
| X9 | 「AfterService 登録時の有償小口」 | `WorkClass` は `通常` / `小口`、`AfterService.IsBillable` は `無償` / `有償発展` の 2 値。`AfterService.RelatedWork`/`RelatedWorkCode` は実機 sandbox で**未適用**（#220 H4・Item #75）。 | S4 は `RelatedWork` 列が実機に無い場合の分岐（P-AS-COL）を持つ。無い場合は S4 を**実施不可（未確認）**とし PASS にしない |

### 0.0 `SCENARIO_*` 記録の保存列（本 PR の範囲）

- 現行スキーマの `ActivityLogs.ActivityType` は**必須 Choice**で、実在する choices は `訪問` / `電話` / `メール` / `商談` / `契約` / `その他` / `PropertyIssue`（`provisioning/schema/lists.json` で確認）。`ErrorCode` は任意 Choice。どちらにも `SCENARIO_*` の値は**存在しない**。choice の追加は**別 HIGH schema PR**（Item #118 と同様の扱い）の対象で、本 PR（docs-only）では行わない。
- 本 PR の範囲では、`SCENARIO_S4_RECORD_OK` を含む `SCENARIO_*` 文字列は**すべて `ActivityLogs.Summary`（Note・自由記述）に `SCENARIO_S4_RECORD_OK: ...` の形で埋め込んで記録**する。**`ActivityType` は必須のため、既存 choices の `その他` を指定**する（例: `ActivityType=その他`、`Summary=SCENARIO_S4_RECORD_OK: ...`。`ErrorCode` は設定しない。`SCENARIO_RECORD` 等の新しい値は作らない）。判定は `ActivityType=その他` かつ `Summary` の前方一致で行う。
- 将来の正規化案: `ActivityType=SCENARIO_RECORD` かつ `ErrorCode=S4_RECORD_OK` の choice 追加（**別 HIGH schema PR** に依存。本 PR はその実施を前提とせず、`schema.json`/`lists.json` も変更せず、前提として注記するのみ。実施後は `ActivityType=その他` の記録を正規化値へ移行する）。

### 0.1 PO 確認キュー

本書の実行前後に PO へ確認する論点。結論は PO が決め、本書は決めない。S4-02 の記録は本キューへ追加する。

| # | 論点 | 関連 |
|---|---|---|
| Q1 | 残課題 5 件（11/30 CONDITIONAL-GO、`docs/go-nogo/FINAL_DECISION_1127.md` §残課題）の各項目について、本 PR マージ時点の正本 PR（例: 役割別ダッシュボード→#222＋#228、商談→工事→#187、カルテ商談連携→#223、Excel v3→#226、Payments→#221、他 3 リストは schema 既存）を列挙し、各々の実機反映状態を回答してください。**回答形式**: 残課題 5 件 × 各 3 列（正本 PR 番号／実機反映状態／実機反映担当者・予定） | X6、§11 |
| Q2a | 商談→工事フロー（PR #187）は SharePoint 検証環境に配備済みか（YES / NO / 部分配備） | P-FLOW、S1-05 |
| Q2b1 | `AfterService.RelatedWork`（Lookup 列）は検証環境に追加済みか（YES / NO） | P-AS-COL、S1-10/11、S4 |
| Q2b2 | `AfterService.RelatedWorkCode`（文字列列）は検証環境に追加済みか（YES / NO） | P-AS-COL、S1-09/10/11、S4 |
|  | **Q2b1・Q2b2 の両列が揃って初めて S1-09/S1-10（および S1-11 のアフター突合）の Full PASS 判定が可能**。片方のみなら列なしケース（Partial PASS）として扱い、揃った時点で再評価する |  |
| Q2c | `Payments` リストは検証環境に作成済みか（YES / NO） | P-LIST、S1-06〜、S5、S8 |
| Q2d | 役割別権限（PR #224）は検証環境で付与済みか（YES / NO / 部分付与） | P-ROLE / P-PAY-PERM、S6 |
| Q2e | Excel v3（PR #226 の前提となる M コード修正の別 PR）はマージ済みか（YES / NO） | P-EXCEL、S8 |
|  | **Q2a〜Q2e の各項目について、「read-only 事前確認済みか」と「PO 承認済みか」を別々に回答してください**（事前確認は承認の代わりにならない） |  |
| Q3 | G5: 有償発展の作成順（AfterService→WorkHistory を自動にするか手動か、そのタイミング） | S4-02 |
| Q4 | 手動再現（Partial PASS）を全体統合合格に含めるか＝Partial PASS を正式合格とするか | §2.1、acceptance §4 |
| Q5a | 契約解除時の返金フロー（入金済 `Payments` の返金処理）は、どの別フローに委ねるか（別フロー名、または新規設計） | S3-07、X5 |
| Q5b | 契約解除後の再商談（同一顧客・同一物件で再度商談化）は、どの `Opportunities` ステータス（`Phase`/`Outcome`）から再開するか | S2-06、S3 |
| Q5c | 契約解除された `WorkHistory` は Abandoned マークを保持するか、物理削除してよいか（PO の承認基準） | S3-02/03、X3 |

## 1. 共通前提・テストデータ方針

### 1.1 環境と安全境界

- 対象は承認された **sandbox（検証）サイトのみ**。本番・実顧客データ・旧デモ環境は対象外（`FINAL_DECISION_1127.md` の安全境界は不変。実機適用・権限変更・初回 live は PO の個別承認が要る）。
- テストデータは**全件架空**。ID は既存サンプルと衝突しない**テスト専用の帯**を使う（下表）。実氏名・電話・住所・口座番号を入れない（Payments 設計 §7: `BankAccount` は呼称のみ、`Memo` に個人情報なし）。
- 書込みを伴う手順は **G6（初回 live 承認 #11）後**に限る。承認前は read-only 項目（権限の見え方、ビュー、件数）のみ実施し、書込み項目は「未実施」と記録する。
- テストで作った行は**削除しない**（廃棄・取消の状態遷移で終える）。後片付けは PO 判断（runbook §6）。

### 1.2 実行前提条件（P 項目）

| ID | 前提 | 満たさない場合 |
|---|---|---|
| P-LIST | sandbox に 9 リストが存在し、`Payments`（入金管理）・`ActivityLogs`・`Opportunities` の列が `lists.json` と一致（`tools/schema_diff` の read-only 比較） | 該当シナリオを**実施不可**とし、未適用の列名を記録（#220 H4: `AfterService.RelatedWork` / `AssignedToPerson` 未適用の既知ドリフト） |
| P-FLOW | 商談→工事の Power Automate フローが sandbox に配備済みか | 未配備なら S1-05 は「フロー未配備」分岐（§0 X2） |
| P-ROLE | 営業 / 工事 / 設計 / 管理者のテスト用アカウント（M365 グループ）が runbook v3 §3.1 のとおり付与済み | S6 を実施不可 |
| P-PAY-PERM | Payments が実機に作成済みで、権限が [runbook v3 T8〜T11](../dashboard/role_dashboards_runbook_v3.md) のとおり付与済み | S6 の Payments 項目を実施不可 |
| P-EXCEL | **Excel v3 の M コード修正の別 PR が main にマージ済み**（[excel_v3_migration_runbook §4.3](../excel/excel_v3_migration_runbook.md)）。未マージで進めると金額・物件名が null 表示になる | S8 を**開始しない** |
| P-DASH | 役割別ダッシュボード 3 ページが管理者のみ公開済み（[migration_plan 段階4](../dashboard/role_dashboards_migration_plan.md)）。ActivityLogs の実機適用は #11 承認後（FINAL_DECISION 条件3） | S1 のログ確認・S5/S6 のダッシュボード項目を実施不可 |
| P-OWNER | `SalesOwnerPerson` / `AssignedToPerson` / `DesignerPerson` / `PlannerPerson`（User 型）がテスト行に入力済み | 「自分担当」パーツの確認（S6）が空に見える（spec O4） |

### 1.3 テスト専用 ID 帯（提案）

| 区分 | ID | 備考 |
|---|---|---|
| 顧客 | `C9001`〜 | 形式は既存 `C番号`（`CustomerId` / `CustomerCode`） |
| 物件 | `P9001`〜 | `PropertyId` |
| 商談 | `OPP-9001`〜 | `OpportunityId` |
| 工事 | `W9001`〜（フロー採番が優先。採番値を記録） | `WorkId` |
| 入金 | `PAY-9001`〜 | `^PAY-[0-9]{4,}$` |
| アフター | `AS-9001`〜 | `^AS-[0-9]{4,}$` |

> 採番はフロー（`WorkId`＝最大値＋1）に従う場合があり、固定値にならない。**実際の ID を結果欄に記録**して以降の手順で使う。実機の既存最大値と帯が衝突する場合は PO が帯を決める（未確認）。

### 1.4 シナリオ一覧と優先度

| ID | シナリオ | 主対象 | 依存設計 | 書込 |
|---|---|---|---|---|
| S1 | 新規顧客→新築→引き渡し→アフター→有償小口 | 全リスト | #187 / #221 / #222 / #220 | 要 |
| S2 | 失注 | Opportunities / ActivityLogs | #187（トリガー条件） | 要 |
| S3 | 契約解除 | Opportunities / WorkHistory / Payments / AfterService | #187 / #220 §3.1.1 / #221 | 要 |
| S4 | アフター→有償発展工事 | AfterService / WorkHistory / Payments | #220 B8・C5 / #221 | 要 |
| S5 | 分割入金の回収・期日超過 | Payments | #221 §4 / §6 / #222 | 要 |
| S6 | 役割別権限 | 全リスト・ダッシュボード | #222 / #224 | read-only |
| S7 | 顧客カルテ連携 | カルテ・商談 Web パーツ | #223 | read-only 中心 |
| S8 | Excel v3 連動 | Power Query | #226 | read-only（Excel 側） |

## 2. S1: 新規顧客 → 新築工事 → 引き渡し → アフター → 有償小口

**目的**: 1 顧客が一巡する業務の鎖（顧客→物件→商談→工事→入金→アフター）が、**参照・状態・金額で切れずに**つながることを確認する。

**入力データ（架空）**: 顧客 `C9001`（個人・見込み）、物件 `P9001`（戸建・新築予定）、商談 `OPP-9001`（`WorkCategory=新築工事`、`EstimatedAmount=30,000,000`）。

| # | ステップ | 操作 | 期待結果（確認列） | 区分 |
|---|---|---|---|---|
| S1-01 | 顧客登録 | `CustomersV1` に `CustomerId=C9001`、`CustomerType=個人`、`CustomerStatus=見込み` を登録 | 行が 1 件。`CustomerId` 一意。`DedupState=通常`（既定）。他顧客に影響なし | 必須 |
| S1-02 | 物件登録 | `Properties` に `PropertyId=P9001`、`Customer`（Lookup）＝C9001、`CustomerCode=C9001`、`BuildingType=戸建` | `Customer` Lookup と `CustomerCode` が一致（ミラー）。`PropertyId` 一意。他顧客の物件に紐づかない | 必須 |
| S1-03 | 商談登録 | `Opportunities` に `OpportunityId=OPP-9001`、`CustomerId`＝C9001、`CustomerCode=C9001`、`Phase=1.資料請求/問い合わせ`、`Outcome=進行中`、`WorkCategory=新築工事`、`Property`＋`PropertyCode=P9001`（成約遷移時は両方必須） | `Outcome=進行中`。`Property` と `PropertyCode` が同じ実在 `PropertyId` を指し、物件の顧客が商談の顧客と一致 | 必須 |
| S1-04 | Phase 遷移 | `Phase` を `1→2→3→4→5→6→7.契約` の順に 1 段ずつ更新。途中で `ExpectedCloseOn` を設定。最後に `Outcome=成約` | 各段で他列が変わらない。`Phase=7.契約` かつ `Outcome=成約` になった時点**だけ**が工事作成の条件（遷移仕様 §3-1）。`1〜6` の途中で工事が作られない | 必須 |
| S1-05 | 成約→工事作成 | 前提 P-FLOW。**フロー配備済み＝自動作成（Full PASS 経路）**。**未配備＝人手/ハーネスで仕様どおりの 1 件を作成し、`Opportunity`/`OpportunityCode` 等の Lookup/Code を手動設定して「フロー未配備」と記録（Partial PASS 経路。手動作成は `OpportunityCode` が空になり得るため、必ず手動で設定する）** | `WorkHistory` が **ちょうど 1 件**（`OpportunityCode=OPP-9001`）。`Source=Opportunity転記`、`Customer`/`CustomerCode`＝C9001、`Property`/`PropertyCode`＝P9001、`Opportunity` Lookup と `OpportunityCode` が一致。商談の `WorkId` に当該工事が書き戻される。`WorkCreationLock` が解放されている。再度 `Outcome` を保存し直しても**2 件目が作られない**（冪等） | 必須。**Full PASS**＝P-FLOW 配備済みで自動作成成功／**Partial PASS**＝未配備で手動/ハーネス作成＋Lookup/Code 手動設定＋整合性チェック PASS（自動作成の PASS は Full PASS のみ） |
| S1-06 | 入金行の作成 | **人手**で `Payments` に `契約金`（`PAY-9001`）・`中間金`（`PAY-9002`）・`最終金`（`PAY-9003`）を作成。`WorkId`＋`WorkCode`＝S1-05 の工事、`CustomerId`＋`CustomerCode`＝C9001、`PaymentStatus=請求前`、`Amount` 合計＝商談 `EstimatedAmount` | §3.2 V1〜V3 のとおり `WorkCode==WorkId`、`CustomerCode==CustomerId`、工事の顧客と一致。1 工事に `契約金`・`最終金` は各 1 件（§3.3）。非取消 `Amount` 合計が R1 で `EstimatedAmount`（工事 `Amount` 未入力のため）と一致。**成約しても Payments が自動で作られていないこと**（現行仕様）を確認 | 必須 |
| S1-07 | 工事進捗 | `WorkStatus` を `図面確定→建築確認申請許可済み→デザイナー打合せ完了→発注会完了→着工→上棟→大工完了→引き渡し` の順に更新。着工時に `StartDate`、引き渡し時に `CompletedOn` と `Amount`（確定額）を入力 | 8 段階を順に更新できる。引き渡し後に工事ダッシュボードの「進行中工事」から外れる（`WorkStatus != 引き渡し`）。`ContractStatus` は `本契約`→引き渡し後 `完了` を人が更新（自動では変えない） | 必須 |
| S1-08 | 入金進捗 | 各回で `請求前→請求中`（`InvoiceDate`・`DueDate` 入力）→`入金済`（`ReceivedAmount=Amount`、`ReceivedDate`、`PaymentMethod`）。**請求前→入金済の直行はしない** | §4.2 の状態別不変条件を満たす。入金済は終端で他状態へ戻せない運用。工事確定額（`WorkHistory.Amount`）と `Σ Payments.Amount` が R1 で一致（不一致は検知のみで自動修正しない） | 必須 |
| S1-09 | アフター発生 | 引き渡し後 `AfterService` に `AfterServiceId=AS-9001`、`Customer`/`CustomerCode`、`Property`/`PropertyCode`、`RelatedWorkCode`＝S1-05 の工事、`Category=定期点検`、`Status=未対応`、`IsBillable=無償` を登録 | `AS-9001` 一意（形式 `^AS-[0-9]{4,}$`）。顧客・物件・工事コードが S1-02/05 と一致。ダッシュボードの「未完了アフター」に出る（`Status` が 完了/クローズ 以外） | 必須。`RelatedWorkCode` 列の有無で §2.1 の判定が分かれる |
| S1-10 | 有償小口 | アフター経由の補修で、`IsBillable=有償発展` に更新し、**別の** `WorkHistory`（`WorkClass=小口`、`WorkType=補修・点検`）を作成。`AfterService.RelatedWork`＋`RelatedWorkCode` に紐付け。`Payments`（`PaymentType=小口`）を 1 件作成 | 小口 `WorkHistory` は商談由来でないため `OpportunityCode` 空（`Source=システム入力`）。`RelatedWork`/`RelatedWorkCode` が実在工事 1 件を指し一致。`有償発展` でリンクなしの状態が残らない（B8 の整合）。同一の費用を元工事の Payments と**二重計上しない**。詳細は S4 | **列あり（Full PASS）**: `RelatedWork`/`RelatedWorkCode` 必須で検証し通常 PASS。**列なし（Partial PASS）**: `AfterService.RelatedWork` 列未適用なら **スキップ（Not Applicable）**。列が追加されたら再評価（§2.1） |
| S1-11 | 鎖の突合 | 管理者で顧客→物件→商談→工事→入金（→アフター）を 1 本につなげて確認（カルテ or ビュー） | **列ありケース（S1-09/S1-10 実施済）**: アフター含む全ての `*Code` と Lookup（`AfterService.RelatedWork` を含む）が一致すれば PASS。**列なしケース（S1-09/S1-10 が N/A）**: `AfterService.RelatedWork` の突合は **N/A**、関連工事リンク以外の鎖（顧客→物件→商談→工事→Payments）のみ突合し、一致すれば **Partial PASS**（§2.1）。共通: 孤児（親なし行）・片側のみの参照が無い。`ActivityLogs`（実機適用済みの場合）に PII が無い | 必須（範囲は列の有無で上記のとおり分岐。N/A 部分を PASS と書かない） |

### 2.1 S1 の PASS 区分（Full PASS / Partial PASS）と S1-05・S1-09・S1-10 の実施境界

3 文書（本書・[runbook](crm_lifecycle_test_runbook.md)・[acceptance](crm_lifecycle_acceptance_criteria.md)）で同一の定義を用いる。

| 区分 | 条件 | S1-05 | S1-09 / S1-10 |
|---|---|---|---|
| **Full PASS** | 商談→工事の自動フロー（PR #187）が sandbox に配備済みで、自動作成が成功し、`AfterService.RelatedWork`/`RelatedWorkCode` 列が適用済み | 自動作成成功（1 件・書戻し・ロック解放・再保存で 2 件目なし） | 必須。`RelatedWorkCode` 必須で検証し通常 PASS |
| **Partial PASS** | フロー未配備、または `RelatedWork` 列未適用。ただし実施可能な必須ステップはすべて PASS で FAIL 0 | 手動/ハーネスで WorkHistory を作成し、`OpportunityCode` 等の Lookup/Code を手動設定。整合性チェック（Lookup と `*Code` の一致、1 件のみ）が PASS。「フロー未配備」を記録 | `RelatedWork` 列未適用なら **スキップ（Not Applicable）**。acceptance に「列が追加されたら再評価」を記録 |

- 手動作成の WorkHistory は `OpportunityCode` が**空になり得る**。空のまま S1-06 以降へ進めず、商談 `OPP-9001` と一致する値を手動設定して整合性を確認する。空のままなら S1-05 は FAIL（Partial PASS にもならない）。
- S1-09 は `RelatedWorkCode` 列がある場合のみ当該列の検証を含める（列がなければ当該列の検証のみスキップし、`AS-9001` の一意性・顧客/物件コード一致は検証する）。
- S1-11 の判定範囲も列の有無で分岐する。列あり＝`AfterService.RelatedWork` を含む全 Lookup/Code 一致で PASS、列なし＝`AfterService.RelatedWork` 突合は N/A とし、顧客→物件→商談→工事→Payments の鎖のみ突合して Partial PASS。
- 結果表には「S1-05: Full PASS / Partial PASS」「S1-09/10: PASS / N/A（列未適用）」を必ず明記する。実施不可を PASS と書かない。

**S1 の観点**: 冪等性（S1-05 の再保存）、フェイルクローズ（物件未設定で成約にした場合は工事が作られず `PROPERTY_REQUIRED` で止まる＝S1 の**負の対照 S1-N1**: 別商談で `PropertyCode` を空にして成約し、工事が作られず `ActivityLogs` に `ActivityType=PropertyIssue`・`ErrorCode=PROPERTY_REQUIRED` が残る。ActivityLogs 未適用なら「ログ確認は実施不可」と記録）。

## 3. S2: 失注フロー

| # | 操作 | 期待結果 | 区分 |
|---|---|---|---|
| S2-01 | 顧客 `C9002`・物件 `P9002`・商談 `OPP-9002` を S1-01〜03 と同様に登録し、`Phase` を `5.プラン申込/概算見積り` まで進める（`Outcome=進行中`） | 工事・入金は**作成されない** | 必須 |
| S2-02 | `Outcome=失注`、`LostReason=競合`（選択肢: 融資不可/競合/家族の反対/計画中止/連絡不通/その他）を設定 | `WorkHistory` に `OpportunityCode=OPP-9002` の行が **0 件**。商談の `WorkId` は空のまま。`Payments`・`AfterService` も作られない（トリガーは `Phase=7.契約` かつ `Outcome=成約` のみ、`失注` は何もしない：遷移仕様 §3） | 必須 |
| S2-03 | `Outcome` を再保存、`Phase` を 5→6 に変更、`LostReason` を編集（複数回の更新） | 何度更新しても工事・入金が作られない（冪等・誤作動なし） | 必須 |
| S2-04 | 経緯を `ActivityLogs`（`ActivityType=商談`、`CustomerId`＝C9002、`Summary` に失注の経緯＝PII なし）に記録 | 活動が顧客に紐づき、`ActivityDateTime` 降順で最新 10 件に出る。**`ActivityLogs` が実機未適用の場合は実施不可（未確認）** | 推奨 |
| S2-05 | 営業ダッシュボードの失注率・LostReason 内訳を確認 | 失注率＝失注÷(成約＋失注＋契約解除)（spec A-1 KPI3）に OPP-9002 が算入。`LostReason` 空欄の失注は「未入力」として別掲 | 推奨 |
| S2-06 | 失注から**再商談**する場合（`Outcome` を 進行中 へ戻す）の挙動を確認 | 仕様上は禁止されていない。工事が作られていないことを確認し、運用ルールが未決なら **PO 確認事項として記録**（本書は結論を出さない） | 参考 |

## 4. S3: 契約解除フロー

**前提**: S1 を完了し `OPP-9001` が成約・工事あり。S3 用に S1-05 まで進めた**別の** 商談 `OPP-9003`（工事 `W-S3`、Payments 状態を下表の 2 パターンで用意）を使う。

| # | 操作 | 期待結果 | 区分 |
|---|---|---|---|
| S3-01 | `OPP-9003` の `Outcome` を `成約`→`契約解除` に変更 | 既存の `WorkHistory` は**自動で削除・変更されない**（遷移仕様 §3「後から契約解除に変わっても既存工事を自動で削除・変更しない」）。商談の `WorkId` は残る。新しい工事も作られない（再保存で重複しない） | 必須 |
| S3-02 | 工事を**人手**で更新: `ContractStatus=解約`、`WorkStatus` を実態に合わせる | `解約` は現行 `ContractStatus` の選択肢に存在（未契約/仮契約/本契約/完了/解約）。**廃棄マーク（`Opportunity転記(廃棄)` / `-ABANDONED*`）は付かない**ことを確認（X3）。`Source` は `Opportunity転記` のまま | 必須 |
| S3-03 | パターン A: Payments がすべて未入金（`請求前`/`請求中`/`未入金`、入金額 0）。各行を `PaymentStatus=取消`（`Memo` に理由）へ更新 | 行は**削除されず**取消で終端（設計 §4.1）。取消後は金額集計（入金予定・未回収残）から除外。取消→他状態に戻せない運用 | 必須 |
| S3-04 | パターン B: `入金済` または `一部入金` の行がある | 取消**しない**。`一部入金` を取消す場合は返金処理を別途確認（設計 §4.1）。**返金フローは本書の範囲外**（X5）として「要 PO・停止」と記録 | 必須（停止の確認） |
| S3-05 | 営業ダッシュボードで `契約解除` が失注率の分母に算入され、`成約` 金額（KPI2）から外れることを確認 | KPI2 は `Outcome=成約` のみ、KPI3 の分母に `契約解除` を含む（spec A-1） | 推奨 |
| S3-06 | **アフター派生の有償発展工事がある場合のみ**: #220 §3.1.1 C5 の判定手順（0 整合性確認 → 1 派生工事特定 → 2 Payments 全件取得 → 3 全件未入金確認 → 4 被参照確認）を**読み取りのみ**で再現 | `LOOKUP_CODE_MISMATCH`（親 `RelatedWork` と `RelatedWorkCode` の不一致）を検出して手動解決へ回せる。Payments 取得失敗は未入金とみなさず停止。入金ありは `AFTERSERVICE_CANCEL_BLOCKED` 相当で取消不可。**これらのエラーコードは現行 `ActivityLogs.ErrorCode` の 11 choices に無く（H3 未実装）、ログは実運用できない**ため、ログ確認は「H3 待ち（未実施）」と記録 | 参考（C5 の実装は未） |
| S3-07 | 取消手順が**未定義（N）**であることの確認 | 商談の契約解除そのものの取消手順（Contracts 未実装、#220 §3.1 C1 は「未確定」）は定義されていない。人手運用で完結することと、本テストで「定義済み」と誤記録しないこと | 必須 |
| S3-X | （参考）競合起因の廃棄マーク | 別設計（`opportunity_to_work_test_plan.md` の WONRACE）。**実機では同時実行を作らない**。offline ハーネスのテストで確認済みの範囲のみ参照 | 参考 |

## 5. S4: アフター → 有償発展工事

**前提**: P-AS-COL（`AfterService.RelatedWork` が実機にある）。無ければ S4 全体を「実施不可（#220 H4）」とする。

| # | 操作 | 期待結果 | 区分 |
|---|---|---|---|
| S4-01 | `AfterService`（`AS-9004`、`Category=不具合・修繕`、`IsBillable=無償`）を登録 | 無償は工事リンク不要。`RelatedWork`/`RelatedWorkCode` は空でよい | 必須 |
| S4-02 | **順序の記録（G5 は未決）**: 有償発展にするとき、(a) 親を先に `有償発展` へ更新、または (b) 工事を先に作成、のどちらで運用するか PO 決定済みかを確認し、実施した順序と中間状態（(a) は参照先なしの `有償発展`、(b) は親未リンクの孤児工事）を `ActivityLogs` に（`ActivityType=その他`〔必須 Choice の既存値〕、`Summary`〔自由記述〕に `SCENARIO_S4_RECORD_OK: <順序と中間状態の要約>`。PII なし）を含めて記録し、PO 確認キュー（§0.1）に追加する | **PASS**: 記録が正しく残り（`ActivityLogs` に `ActivityType=その他` かつ `Summary` が `SCENARIO_S4_RECORD_OK:` で始まる行が 1 件）、PO 確認キューに追加されている。**FAIL**: 記録なし、またはキュー追加漏れ。**保留（Pending）**: G5 の決定前は順序の是非に PASS/FAIL を付けず、PO 回答後に判定する | 必須（PASS 基準＝記録とキュー追加。順序の判定は G5 回答後） |
| S4-03 | 有償発展の `WorkHistory`（`WorkClass=小口` または `通常`、`Source=システム入力`、`OpportunityCode` 空）を作成し、親 `AfterService` の `RelatedWork`＋`RelatedWorkCode` に紐付け、`IsBillable=有償発展` | 親の `RelatedWork`（Lookup）が指す工事の `WorkId` が `RelatedWorkCode` と**文字列一致**。工事は 1 件のみ。商談由来でないため `OpportunityCode` 再検索の対象外 | 必須 |
| S4-04 | `Payments`（`PaymentType=追加工事費` または `小口`）を有償分として作成。`WorkCode`＝S4-03 の工事 | V1〜V3 を満たす。元工事の Payments と**同一の費用を二重計上していない**（#220 設計書の金額二重計上禁止）。`追加工事費` は 1 工事に複数可、`小口` は非取消 1 件まで | 必須 |
| S4-05 | **不整合の再現（read-only 判定）**: 工事を作ったが親が未リンク／親が `有償発展` でリンクなしの行を**テスト用に 1 件ずつ**作り、判定手順を読み取りで確認 | 孤児工事は親キー列が無いため**機械的に特定できない（曖昧）**ことを確認。`BILLABLE_MISSING_RELATED_WORK` は検出対象だが H3 未実装でログに残せない | 参考 |
| S4-06 | **ロールバック（#220 §3.1.1 C5 の読み取り判定）**: Payments が全件未入金の場合の取消可否判定、入金済ありの場合の取消不可判定を、更新前に読み取りだけで実施 | 判定手順 0〜4 を満たし、取消可/不可が一意に決まる。**実際の取消（Payments 取消→工事取消→逆リンク解除）は C5 が H3 待ちのため本書では実行しない**（取消の「書込」確認は H3 マージ後の別計画） | 参考 |
| S4-07 | 取消の順序確認（H3 実装後・別計画で実施）: Payments 取消 → 派生工事の取消扱い → `RelatedWork`/`RelatedWorkCode` を**両方**空・`IsBillable=無償`・`Status=調査中` | 順序を逆にすると工事が孤児化して特定できなくなる。片方だけ空で残さない | 保留（H3 待ち） |

## 6. S5: 分割入金の完全回収・期日超過

| # | 操作 | 期待結果 | 区分 |
|---|---|---|---|
| S5-01 | 工事 `W-S5` に `契約金`・`中間金`・`最終金` を作成（`請求前`）。各行 `DueDate` を過去／今日／未来に設定した 3 パターンを用意 | 種別ごとの件数上限（契約金・最終金は非取消 1 件まで）を満たす。重複（同一 `WorkId`＋`PaymentType`＋`InvoiceDate`＋`Amount`）は登録前に警告対象 | 必須 |
| S5-02 | 状態遷移の正常系: `請求前→請求中→入金済`（全額） | §4.2 の不変条件。`ReceivedAmount=Amount`、`ReceivedDate` あり | 必須 |
| S5-03 | 一部入金: `請求中→一部入金`（`0<ReceivedAmount<Amount`）→ 残額入金で `入金済` | 一部入金は期日を過ぎても `一部入金` のまま（延滞は状態にしない、§4.3）。`ReceivedDate` は直近の入金日 | 必須 |
| S5-04 | 未入金化: `請求中` で `DueDate` 超過・入金ゼロ | `PaymentStatus=未入金`（フロー P3 が配備済みなら自動、未配備なら**手動で更新し「フロー未配備」と記録**。P1〜P5 のフロー実体は別 PR・未配備）。未入金→一部入金／入金済の遷移も確認 | 必須 |
| S5-05 | 禁止遷移の確認: `入金済→他状態`、`取消→他状態`、`請求前→入金済` | 運用で行わない。フロー P5 未配備の間は**システムが拒否しない**可能性が高い（SharePoint 標準列は遷移制御を持たない）。その場合は「手動規律で担保（システム拒否なし）」と記録。**FAIL にせず、制御の有無を事実として記録** | 推奨 |
| S5-06 | 検証ルール V4: `ReceivedAmount>Amount` の行（テスト用） | 過入金は検知対象（R4）。**自動修正されない**。要確認リストに出ること（要確認リストの実装の有無を記録） | 推奨 |
| S5-07 | 期日超過の見え方: 期日順ビュー（`DueDate` 昇順、未回収＝請求中＋未入金＋一部入金）。`入金済`・`取消`・`請求前` は出ない | 設計 §8 のとおり。期日超過行が上位に出る | 必須 |
| S5-08 | ダッシュボード反映: **PR #228（`8bc5960`）で Payments ダッシュボード統合が merged**（[integration_v3](../dashboard/payments_dashboard_integration_v3.md)・[runbook](../dashboard/payments_dashboard_runbook_v3.md)・[test plan](../dashboard/payments_dashboard_test_plan.md)）。検証環境でダッシュボードが反映済みの場合のみ、S5 で作った Payments の状態を各ロールのダッシュボードで確認する。「Payments は範囲外」という旧記述（spec §2・移行計画）は #228 で更新済みのため根拠にしない | **Payments KPI 統合済み（PR #228 merged）の反映済み環境**: 営業＝KPI-P1〜P4、工事＝KPI-P5・P6・P6b、管理者＝A-4 セクション（新設ページ）が**表示**され、S5 の件数・金額（取消除外、延滞は導出）と一致すれば PASS。設計は Payments 権限なしのため KPI-P7（`WorkHistory.Amount` のみ）で、Payments Web パーツ・リンクが**無い**こと。**未反映の環境**は実施不可（理由を記録。PASS にしない）。金額 KPI は参照用で売上報告に使わない（integration_v3 §性格）。「無いこと」を必須とする旧基準は撤回 | 必須（反映済み環境。未反映は実施不可＝部分実施） |
| S5-09 | リマインダー（P1〜P4）: フロー未配備のため**実施不可**。配備後に別途 | 通知本文に `PaymentId`・`WorkCode`・種別・金額・期日のみ（顧客名・口座なし） | 保留（フロー待ち） |
| S5-10 | 回収完了の突合: 全行 `入金済` で `Σ ReceivedAmount = Σ Amount = WorkHistory.Amount` | R1/R4 が一致。未回収残 0 | 必須 |

## 7. S6: 役割別権限（read-only）

マトリクスの正本は [`role_dashboards_runbook_v3.md` §3.1](../dashboard/role_dashboards_runbook_v3.md)・[`role_dashboards_migration_plan.md` §3](../dashboard/role_dashboards_migration_plan.md)。Payments は **営業=Read、工事=Read、設計=未付与、管理者=Full**。本書は付与の**確認のみ**を行い、権限を変更しない。付与が未実施なら S6 は「実施不可」で、**PASS にしない**。

| # | アカウント | 確認 | 期待結果 | 区分 |
|---|---|---|---|---|
| S6-01 | 営業 | 営業ダッシュボード（A-1）、`Opportunities`・`CustomersV1`・`ActivityLogs`・`Properties` | ダッシュボードが**アクセス拒否なし**で開く（ページ Read＋埋め込み先リスト Read が両方必要）。`Opportunities` は編集可（営業）。`[Me]` 系は `SalesOwnerPerson` の行のみ（**`[Me]` はアクセス制御ではない**） | 必須 |
| S6-02 | 営業 | `Payments` | 開ける（Read）。**編集・新規作成ボタンが使えない/保存できない** | 必須 |
| S6-03 | 工事 | 工事ダッシュボード（A-2）、`WorkHistory`・`AfterService` | アクセス拒否なし。`Opportunities` は閲覧のみ（カルテ設計 §8） | 必須 |
| S6-04 | 工事 | `Payments` | 開ける（Read）。**編集不可**（依頼文の「Read のみ」と一致） | 必須 |
| S6-05 | 設計 | 設計ダッシュボード（A-3）、`WorkHistory`・`Opportunities` | アクセス拒否なし。設計 KPI4 は `Opportunities` の Read が前提 | 必須 |
| S6-06 | 設計 | `Payments`（URL 直打ち・検索・カルテ経由） | **開けない・一覧に出ない**（runbook T11）。ダッシュボード・カルテのどの画面にも Payments の件数・金額が出ない | 必須 |
| S6-07 | 管理者 | 3 ダッシュボード・全リスト・`Payments` | Full。全員分ビューが見える。権限状態のスクリーンショットを取る（付与操作は記録しない／変更しない） | 必須 |
| S6-08 | 全アカウント | ボード（Phase/WorkStatus）でドラッグしない | 閲覧者権限ではドラッグ編集が出ない（確認のみ・**ドラッグは実行しない**、runbook §3・§6-5） | 推奨 |
| S6-09 | 工事・設計 | 商談の編集試行（**保存はしない**）／アフター | 営業のみ編集可（カルテ設計 §8）。権限変更の履歴は `docs/ops/PERMISSION_CHANGE_LOG.md`（手動シート）に記録され、**ActivityLogs には記録しない** | 推奨 |

## 8. S7: 顧客カルテ連携（read-only 中心）

設計正本: [`opportunity_webpart_design.md`](../karte/opportunity_webpart_design.md)・[test_plan](../karte/opportunity_webpart_test_plan.md)（T1〜T10）。本書は S1 のデータを使って**業務横断の導線**を確認し、Web パーツ単体の T1〜T10 は再掲しない。

| # | 操作 | 期待結果 | 区分 |
|---|---|---|---|
| S7-01 | 顧客 `C9001` のカルテを開く | 顧客情報→物件→商談→工事履歴の順（推奨配置③）。他顧客の行が出ない | 必須 |
| S7-02 | 物件→工事→商談→アフターへの遷移 | 各 ID リンク（`OpportunityId` は `DispForm.aspx?ID=` へ）で該当行が開き、ID・`*Code` が S1 と一致 | 必須 |
| S7-03 | **Payments への遷移**: カルテ内に Payments の導線が**あるか**を確認 | カルテ設計（#223）の範囲は**商談 Web パーツのみ**で、Payments / アフターのカルテ内表示は設計外。無い場合は「設計外」と記録し FAIL にしない（#95 後の拡張＝`KARTE_MVP_WORKAROUND §5`）。工事ビュー等の別経路で入金を確認 | 必須（有無の記録） |
| S7-04 | 段B（`CustomerCode` 手動フィルター）で C9001 を絞る | 商談がその顧客のみ。顧客切替で和集合にならない（T7）。0 件顧客（`C9004` など）で空状態注記 | 必須 |
| S7-05 | 段A（動的フィルター接続）を実機で試す | **成立しなくても不合格ではない**（段 B で運用、v2 で解消）。成否と型不一致（`CustomerId` Lookup と C 番号 Text）の有無を**記録** | 推奨 |
| S7-06 | Outcome 並び順: `進行中` が上位か | グループ順が選択肢定義順か文字列順かを実機で記録（設計 §4）。合わなければ `ExpectedCloseOn` 降順のみで可 | 推奨 |
| S7-07 | 営業/工事/設計での表示（別 PR 後） | 営業=編集可、工事・設計=閲覧のみ（T10 は別 PR 待ち） | 保留 |

## 9. S8: Excel v3 連動（read-only）

設計・手順・テストの正本は [`docs/excel/`](../excel/)（`excel_v3_differential_plan.md` / `excel_v3_migration_runbook.md` / `excel_v3_test_plan.md` の T1〜T10）。本書は S1〜S5 のデータを使った**SharePoint→Excel の反映確認**のみを行う。**前提 P-EXCEL（M コード修正の別 PR がマージ済み）を満たすまで開始しない**。Excel 側で SharePoint の値を書き換えない。

| # | 操作 | 期待結果 | 区分 |
|---|---|---|---|
| S8-01 | S1〜S5 のテストデータ作成後に Excel v3 で「すべて更新」 | 追加した顧客・物件・工事・入金が反映。`CustomerCode`/`PropertyCode`/`WorkCode`（Text）で結合され、Lookup 列に依存しない。件数が SharePoint（全アイテム・フィルタなし）と一致（excel T1） | 必須 |
| S8-02 | 金額・物件名の表示 | **null 表示になっていない**（M コード修正の効果）。`Amount`/`BuiltYear` 等が型どおり | 必須 |
| S8-03 | Payments 月次サマリピボット | 入金予定（`DueDate` 月別 `Amount`、`取消` 除く）・入金実績（`ReceivedDate` 月別 `ReceivedAmount`）・未回収残が手集計（3 か月分の月合計）と一致。`SalesRecordedOn` 月と `ReceivedDate` 月が別系列（excel T4） | 必須 |
| S8-04 | データ更新の連動 | S5 で入金済に更新後に再更新すると、実績・未回収残が変わる。ピボットも「すべて更新」で追従 | 必須 |
| S8-05 | 工事別入金状況・未入金一覧 | 入金行のない工事も出る（R3）。未入金一覧は `請求中/未入金/一部入金` かつ `DueDate<今日` のみ。`BankAccount`/`Memo`/顧客名が含まれない（excel T5） | 必須 |
| S8-06 | `取消` 行・廃棄行の除外 | `取消` は金額集計に含まれない。`Source=Opportunity転記(廃棄)` の工事は売上に数えない（除外要否は PO 確認事項） | 必須 |
| S8-07 | 認証切れ・権限なし（Payments 権限のないユーザー） | 設計ユーザーは Payments クエリが失敗し、他シートは壊れない（excel T7/T8）。エラーを握りつぶさない | 必須 |
| S8-08 | v1/v2 無変更（回帰） | v1/v2 ファイルが変更されていない（excel T10） | 必須 |
| S8-09 | 選択肢の綴り違い（推奨） | 綴りが違うと**エラーにならず 0 件**になるため、テスト行で `WorkStatus` 等の新値混入時の挙動を確認（excel T9） | 推奨 |

## 10. 設計との整合マップ（カバレッジ）

| 設計 | 参照 | カバーするシナリオ |
|---|---|---|
| PR #187 商談→工事（入力リンク・物件必須ゲート・冪等） | `opportunity_to_work_transition.md` | S1-03〜05、S1-N1、S2-02、S3-01/02 |
| PR #221 Payments（設計・schema） | `payment_management_design.md` | S1-06/08、S3-03/04、S4-04、S5 全般、S8-03〜06 |
| PR #222 役割別ダッシュボード v3 | `role_dashboards_spec_v3.md` | S1-07/09、S2-05、S3-05、S5-08、S6 |
| PR #224 Payments 権限 | runbook v3 §3.1 T8〜T11 | S6-02/04/06/07 |
| PR #220 ライフサイクル冪等性・復旧ギャップ | `lifecycle_idempotency_recovery_gap_matrix.md` | S1-05/10/11、S3-06/07、S4（B8・C5） |
| PR #223 カルテ商談 Web パーツ | `opportunity_webpart_design.md` | S7 |
| PR #226 Excel v3 差分計画 | `docs/excel/` | S8 |
| PR #187 商談→工事 遷移フロー（入力リンク設計。フロー実体は未配備） | `opportunity_to_work_transition.md`・`opportunity_to_work_rollback.md` | S1-04/05/N1、S2、S3-01/02 |
| **PR #228 Payments ダッシュボード統合**（`8bc5960`、merged） | `docs/dashboard/payments_dashboard_integration_v3.md`・`payments_dashboard_runbook_v3.md`・`payments_dashboard_test_plan.md` | S5-05、S5-06、S5-08、S6（役割別権限確認：Payments の見え方）。実機は未検証の設計（要反映） |
| PR #225 `sf_to_crm` Payments 写像 | `tools/migration/sf_to_crm.py` | **対象外**（移行ツールの offline 検証。実機の業務フローではない。S1 の入金は人手作成） |

> **PR #115 について**: 依頼文は「商談→Payments」としているが、`095e3de` は `docs(presentations)` のコミットであり、該当設計ではない（X1）。**商談→Payments の自動作成設計 PR はリポジトリに存在しない**。

## 11. CONDITIONAL-GO 残課題との整合

`docs/go-nogo/FINAL_DECISION_1127.md` の承認条件は 3 件（P5 許容 / QA E1・F / ActivityLogs 除外）で、「残課題 5 件」の一覧は**リポジトリ内で確認できない**（X6）。確認できる 2 件と、本セッションの設計成果物の対応を示す。5 件の特定は **PO 確認事項**。

| 残課題 | 出典 | 設計成果物 | 本書での検証シナリオ | 状態 |
|---|---|---|---|---|
| #1 役割別ダッシュボード更新公開 | `role_dashboards_spec_v3.md` | PR #222 / #224 | S6、S1-07/09、S2-05 | 設計済み・実機未 |
| #3 カルテへの商談連携（#109） | `opportunity_webpart_design.md` | PR #223 | S7 | 設計済み・実機未 |
| #2・#4・#5 | **未確認**（一覧が見つからない） | 候補: Payments（#221）／Excel v3（#226）／ライフサイクル冪等性（#220） | S1〜S5、S8 | PO に残課題 5 件の一覧確認を依頼 |
| ActivityLogs 除外（承認条件3） | FINAL_DECISION §1 | — | S1-N1・S2-04 のログ確認は**実施不可になりうる** | #11 承認後 |
| QA E1・F（閲覧者権限） | FINAL_DECISION §1 | — | S6 は E1/F と重複しうる。結果は Issue #60 に記録し、重複実施を避ける | 実施中 |

## 12. 範囲外・未確認

- 返金フロー、Contracts リスト（未実装）、移行投入のロールバック、`Payments` 自動作成、フロー P1〜P5 の配備、ActivityLogs の新 ErrorCode 追加（H3）。
- 同時実行（WONRACE・ロック fencing）の実機再現（offline ハーネスで検証済みの範囲のみ。実機では同時実行を作らない）。
- 行番号・件数は `61897ae` 時点。スキーマ・コードが変わった場合は本書を再確認する。
