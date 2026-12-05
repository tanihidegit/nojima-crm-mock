# Payments ダッシュボード統合 仕様 v3（営業／工事／設計／管理者）

- **性格**: 設計仕様（docs のみ・LOW・要 Codex 独立レビュー）。SharePoint 実機・`provisioning/`・`schema` は変更しない。実機反映は [payments_dashboard_runbook_v3.md](payments_dashboard_runbook_v3.md) と [migration_plan](role_dashboards_migration_plan.md) §5 の T12〜T14（別タスク・PO 承認後）。
- **根拠**: Issue #60 / #116。Payments schema（PR #221）、ダッシュボード v3 仕様（PR #222）、Payments 権限（PR #224）の merged を前提とする。
- **前提**: [role_dashboards_spec_v3.md](role_dashboards_spec_v3.md)（KPI 共通定義・現在ユーザー判定）、[role_dashboards_runbook_v3.md](role_dashboards_runbook_v3.md) §3.1（権限マトリクス・T8〜T11）、[payment_management_design.md](../payments/payment_management_design.md)（Payments 列・状態遷移・延滞の導出）、`provisioning/schema/lists.json`（`Payments` ＝ 表示名「入金管理」）。
- **テスト計画**: [payments_dashboard_test_plan.md](payments_dashboard_test_plan.md)。
- **正本ではない**: Payments は工事単位の入金進捗の**参照用**（design §1.1）。売上の正本は旧 Lists＋Excel v2。本書の金額 KPI を売上報告に使わない。

## 0. 共通定義（Payments 用）

| 項目 | 定義 |
|---|---|
| 今月 / 今日 | spec v3 §0 と同じ（JST。CAML は固定日付範囲） |
| 有効な請求 | `PaymentStatus != 取消` |
| 未回収（督促対象） | `PaymentStatus IN (請求中, 未入金, 一部入金)`。design §4.3 の「延滞」導出と同じ集合 |
| 期日超過 | 未回収 かつ `DueDate < 今日`（**延滞は保存せず導出**。design §4.3） |
| 入金率 | `Σ ReceivedAmount ÷ Σ Amount`（有効な請求のみ。分母0は「—」） |
| 金額表示 | `Amount` / `ReceivedAmount` は Currency（円整数）。税込／税抜は未決（design §9-1）のため、画面に「税区分は未確定」と注記 |

### 0.1 「自分担当」の判定（Payments に担当者列は無い）

`Payments` に担当者列は追加しない（design §6.1）。依頼文の `SalesOwner` / `AssignedTo` は Payments 上に無く、**CAML はリストをまたげない**（spec D8、runbook §4.1）。そのため担当判定は次の2段階で行う。

1. 担当の工事／商談を**元リストで取得**: 営業=`Opportunities.SalesOwnerPerson = [Me]`（→ `WorkId` / `OpportunityCode` で工事を特定）、工事=`WorkHistory.AssignedToPerson = [Me]`。
2. 取得した `WorkCode` の集合で `Payments.WorkCode IN (…)` を絞る（Webパーツ側 JS／Power Query で結合。`WorkCode` は不変テキストで結合の正本キー。design §2・§8）。

> 標準のリスト Webパーツ単体では2段階絞込ができない。**採用案**: (a) 管理者向けは全員分ビューで足りる、(b) 営業・工事の「自分担当」は SPFx または Power Query 経由のパーツで結合（HIGH 領域・別PR、O-P1）。(c) 暫定: 標準パーツでは「自分担当」を出さず、全件の Read 表示＋検索で代替。いずれも [Me] はセキュリティ機能ではない（runbook §3）。

## 1. 依頼内容とスキーマ／権限の差異（要確認一覧）

| # | 依頼文 | 実スキーマ／運用 | 採用（本書の定義） |
|---|---|---|---|
| P-D1 | KPI-P4・「自分担当のPayments」`SalesOwner=現在ユーザー` | Payments に担当者列なし。`SalesOwner` は Text で [Me] 不可 | §0.1 のとおり `SalesOwnerPerson`（User 型）で商談を引き、`WorkCode` 結合。標準パーツのみでは不可（O-P1） |
| P-D2 | KPI-P5 `AssignedTo=現在ユーザー` | Text の `AssignedTo` は [Me] 不可 | `AssignedToPerson`（spec §0）に読み替え、§0.1 で結合 |
| P-D3 | KPI-P3「未入金 OR 請求中 で DueDate < 今日」 | 延滞の導出集合は `請求中・未入金・一部入金`（design §4.3） | **3状態**（一部入金を含める）で定義。一部入金は残額督促（design P4）の対象のため。依頼文どおり2状態に絞る場合は条件を1つ減らすだけ（レビュー判断、O-P2） |
| P-D4 | KPI-P2 入金予定額 vs 入金済額 | 入金実績は本来 `ReceivedDate` の月で集計（design §8） | 本 KPI は**予定側 `DueDate` 当月の請求に対する入金済額**（`Σ Amount` vs `Σ ReceivedAmount`、同一行集合）。`ReceivedDate` 基準の入金実績は管理者の月次サマリ（A-4）で別掲し、両者を混ぜない |
| P-D5 | KPI-P6 `WorkStatus=引き渡し AND Payments.PaymentType=最終金 AND PaymentStatus != 入金済` | `!= 入金済` だと `請求前`（未起票）・`取消`・`一部入金` まで入り、design R5 と定義が混ざる | **`PaymentStatus IN (未入金, 請求中)` に厳密化**し、`請求前` は KPI-P6b として分離。Payments 側で取得し `WorkCode` で WorkHistory の `WorkStatus = 引き渡し` と結合（Webパーツ側）。結合できない間は Payments 単独で表示し、引渡済の判定は工事列で別掲。`一部入金` の最終金は P6 に含めない（O-P6） |
| P-D6 | KPI-P7（設計）自分担当工事の契約金額 | 設計は **Payments 権限なし**（runbook §3.1: `-`）。Payments の `契約金` 行は読めない | **Payments を読まない**。金額は `WorkHistory.Amount`（工事の確定額）。設計は WorkHistory が Read+Edit のため参照可。`DesignerPerson` / `PlannerPerson = [Me]` の工事。未入力（確定前）は「未確定」表示。**契約金（PaymentType）や入金状況・件数は一切出さない** |
| P-D7 | A-4 予算達成: `Opportunities.EstimatedAmount` 累計 vs `Payments.ReceivedAmount` 累計 | EstimatedAmount は**見込**、ReceivedAmount は入金の事実。照合鎖は商談→工事→入金（design §5。サンプルでは R1 不一致の実例あり） | 「商談見込に対する入金の進捗」として表示し、**達成率＝実績÷見込の参考値**と注記。売上正本や会計上の予算達成とは呼ばない。差異は検知のみ（design §5 R1〜R5）。期間は PO 決定（O-P3）。リスト跨ぎのため管理者向けの Power Query／Excel v3 側集計を推奨 |
| P-D8 | 「PaymentStatus 取消」 | 選択肢は `請求前/請求中/入金済/一部入金/未入金/取消` | 依頼のアイコン3種（✅/⚠/✕）に加え、残り3状態（請求前・請求中・一部入金）のアイコンを §A-5 で追加定義 |

## A-1. 営業ダッシュボードへの統合

権限: Payments **Read**（Edit なし）。書込・状態変更の UI は出さない。

| KPI | 定義 | 元リスト・条件 |
|---|---|---|
| KPI-P1 今月の請求予定額 | `Σ Amount` | Payments: `DueDate` が当月 AND `PaymentStatus != 取消`。種別別（契約金/中間金/最終金/他）の内訳を併記 |
| KPI-P2 今月の入金進捗（請求予定額 vs 入金済額） | 請求予定＝今月 `DueDate` の `Σ Amount`、入金済＝同じ行集合の `Σ ReceivedAmount`。**差額＝請求予定 − 入金済（未達金額）**、入金率＝入金済 ÷ 請求予定。この差額は「未達金額」であり**「未回収」とは呼ばない**（未回収は KPI-P3 で別途カウント） | Payments: KPI-P1 と同一行集合（`DueDate` 当月 AND `PaymentStatus != 取消`、P-D4）。`ReceivedAmount` 空は 0 とみなす |
| KPI-P3 未入金件数 | 件数 | Payments: `PaymentStatus IN (請求中, 未入金, 一部入金)` AND `DueDate < [Today]`（P-D3）。`DueDate` 空の行は対象外（別掲「期日未設定」） |
| KPI-P4 自分担当商談の請求スケジュール | 件数と `Σ Amount`（未回収分）、直近の `DueDate` | Payments を §0.1 の2段階で絞る（営業: `SalesOwnerPerson = [Me]` の商談→工事→`WorkCode`）。結合不可の間は「要設定」表示。`Amount` または `DueDate` が空の非取消行も予定行として件数に含め、Amount 空は合計に加算しない。未補完は `要補完Payments` ビューで確認し、空金額を推定しない。 |

Webパーツ:

| パーツ | 内容 | 備考 |
|---|---|---|
| 今週の請求予定 | Payments: `DueDate <= [Today]+7日` AND `PaymentStatus IN (請求前, 請求中)`、`DueDate` 昇順 | 期日超過（過去日）も含めて表示し超過は強調。`PaymentType`・`Amount`・`WorkCode`・状態アイコン |
| 未入金アラート | Payments: 未回収 AND `DueDate < [Today]`、超過日数の大きい順（Webパーツ側で算出）、`Amount − ReceivedAmount`（残額）を表示 | 日付差の算出は CAML 不可（runbook §4.1）→ Webパーツ側 |
| 自分担当のPayments一覧 | §0.1 の2段階絞込で `DueDate` 昇順 | 管理者は全員分ビューを併置（migration_plan §3） |

## A-2. 工事ダッシュボードへの統合

権限: Payments **Read**（Edit なし）。

| KPI | 定義 | 元リスト・条件 |
|---|---|---|
| KPI-P5 自分担当工事の入金進捗 | 入金率（`Σ ReceivedAmount ÷ Σ Amount`、取消除く）と未回収額 | WorkHistory: `AssignedToPerson = [Me]`（P-D2）→ `WorkCode` で Payments を結合。`WorkStatus != 引き渡し` と引渡済を分けて表示 |
| KPI-P6 工期完了・最終金未入金件数（厳密版） | 件数と `Σ (Amount − ReceivedAmount)` | WorkHistory `WorkStatus = 引き渡し` AND 関連 Payments（`PaymentType = 最終金`）の `PaymentStatus IN (未入金, 請求中)`（P-D5）。**`請求前` は除外**（未起票・未請求の最終金は KPI-P6b）。`WorkCode` 結合。依頼文の「工期完了」は WorkStatus の最終段階「引き渡し」と同義と解釈。最終金未回収リストも同じ定義 |
| KPI-P6b 未起票最終金件数 | 件数 | WorkHistory `WorkStatus = 引き渡し` AND 関連 Payments（`PaymentType = 最終金`）の `PaymentStatus = 請求前`（請求書未発行。design R5 の入口）。KPI-P6 と行集合は重ならない |

Webパーツ:

| パーツ | 内容 | 備考 |
|---|---|---|
| 自分担当工事の入金状況 | 工事ごとに 契約金／中間金／最終金 の入金状態を横並び（状態アイコン＋金額）。追加工事費・小口・その他は「他」にまとめる | 中間金は複数回ありうるため、件数・入金済件数（例 2/3）で表示。工事はWorkHistory側で `AssignedToPerson = [Me]` |
| 最終金未回収リスト | KPI-P6 と**同じ定義**の行一覧（最終金・`未入金`/`請求中`・引渡済）。引渡日（`CompletedOn`）からの経過日数、残額、`DueDate` | 経過日数は Webパーツ側算出。請求前の最終金（design R5）はこのリストに含めず、KPI-P6b の件数と別リストで確認 |

## A-3. 設計ダッシュボードへの統合（軽量）

- 権限: **Payments は未付与（`-`）**。設計ページに Payments Webパーツ・リンクを置かない。
- KPI-P7 自分担当工事の契約金額（ReadOnly・金額のみ）:
  - 元: `WorkHistory.Amount`（P-D6）。条件: `DesignerPerson = [Me]` OR `PlannerPerson = [Me]`、設計中3値（spec A-3 KPI1）。金額の合計と工事ごとの金額のみ。
  - **出さない**: 入金状況・入金率・Payments 件数・支払種別・期日。Payments を読まないため権限上も出せない。
  - 注記: 工事の確定額（引渡後に入る運用、design §5）のため、設計中は未入力が多い。未入力は「未確定」。**売上報告には使わない**。
- 設計アカウントで Payments が見えないことの確認は runbook T11 のとおり（本書で追加の権限付与は不要）。

## A-4. 管理者ダッシュボード（新規セクション）

権限: Payments **Full**（運用では参照のみ。編集操作は Payments リスト本体で行う）。管理者ダッシュボードは現行3ページとは別ページ（「管理者ダッシュボード（検証用）」）として新設し、閲覧者は管理者のみ（runbook §1 の分離方針）。

| セクション | 内容 | 元 |
|---|---|---|
| 月次入金サマリ（全社・PaymentType 別） | 当月の `Σ Amount`（請求予定）、`Σ ReceivedAmount`（入金済）、未回収を `PaymentType` 別に表示 | Payments: `DueDate` 当月、取消除く。入金実績は別行で `ReceivedDate` 当月の `Σ ReceivedAmount`（design §8。売上計上月と混ぜない） |
| 未入金一覧（全社・優先度順） | 未回収 AND `DueDate < [Today]`。**優先度** = 超過日数の降順 → 残額（`Amount − ReceivedAmount`）の降順 | 日数・残額の並べ替えは Webパーツ側（CAML は `DueDate` 昇順まで） |
| 分割入金進捗 | 契約金／中間金／最終金 それぞれの入金率（`Σ ReceivedAmount ÷ Σ Amount`）、状態別件数 | Payments: 種別ごとに取消除く。追加工事費・小口・その他は別掲 |
| 予算達成状況 | `Σ Opportunities.EstimatedAmount`（成約）vs `Σ Payments.ReceivedAmount` の累計と差 | P-D7。見込 vs 実績の**参考表示**。対象商談は `Phase = 7.契約 AND Outcome = 成約`、期間は O-P3。リスト跨ぎのため Power Query／Excel v3 側で集計 |

## A-5. Webパーツ配置図・JSON column formatting

### A-5.1 配置図（各ページの Payments セクション）

```
営業ダッシュボード（Payments=Read）
  [KPI行]  P1 請求予定額 | P2 予定 vs 入金済 | P3 未入金件数 | P4 自分担当の請求
  [一覧]   今週の請求予定 | 未入金アラート
  [一覧]   自分担当のPayments一覧
  ※既存 A-1 セクションの下に「入金（Payments）」見出しで追加

工事ダッシュボード（Payments=Read）
  [KPI行]  P5 自分担当の入金進捗 | P6 最終金未入金件数 | P6b 未起票最終金件数
  [一覧]   自分担当工事の入金状況（契約金/中間金/最終金）
  [一覧]   最終金未回収リスト
  ※既存 A-2 セクションの下に追加

設計ダッシュボード（Payments=- ）
  [KPI行]  P7 自分担当工事の契約金額（WorkHistory.Amount のみ）
  ※Payments Webパーツ・リンクは置かない

管理者ダッシュボード（Payments=Full・新設）
  [サマリ] 月次入金サマリ（PaymentType別）
  [一覧]   未入金一覧（優先度順）
  [進捗]   分割入金進捗 | 予算達成状況
```

共通セクション（spec A-4）は変更しない。Payments セクションは各ページの下部に置き、既存 KPI の並びを動かさない。

### A-5.2 状態アイコン（`PaymentStatus`）

色だけに頼らず**テキストを併記**する（runbook §4.2 の既存ルール、WCAG AA 4.5:1）。

| PaymentStatus | アイコン | 表示 | 備考 |
|---|---|---|---|
| 入金済 | ✅ | 入金済 | 緑系 |
| 未入金 | ⚠ | 未入金 | 赤〜橙系 |
| 取消 | ✕ | 取消 | 灰色・取消線 |
| 請求中 | ⏳ | 請求中 | 青系（依頼文外の追加） |
| 一部入金 | ◐ | 一部入金 | 橙系（同上） |
| 請求前 | ○ | 請求前 | 灰系（同上） |

### A-5.3 期日（`DueDate`）の色分け

| 区分 | 条件 | 色 |
|---|---|---|
| 期日超過 | 未回収 AND `DueDate < 今日` | 赤 |
| **当日** | 未回収 AND `DueDate = 今日`（境界値。超過ではない） | 黄 |
| 期日間近 | 未回収 AND `今日 <= DueDate <= 今日+7日`（当日を含む） | 黄 |
| 通常 | 未回収 AND `DueDate > 今日+7日` | 緑 |
| 色なし | `入金済` / `取消` / `請求前`、または `DueDate` 空 | 既定色（色を付けない） |

> 依頼文の3区分に加え、完了済み（入金済・取消）に赤を出さないため、状態を見て色を付ける。**列書式は同一行の `PaymentStatus` を参照できる**ため単独の列書式で実現可。判定式の草案は runbook §4。

### A-5.4 金額フォーマット

`Amount` / `ReceivedAmount` は円表記・3桁区切り（例 `¥8,418,000`）。空は「—」。合計行は Webパーツ側で同書式。実装は列書式 `txtContent` の `toLocaleString('ja-JP')`（草案は runbook §4）。

## 2. 範囲外・未確認事項

- **実機未検証**: 本書の CAML・書式は sandbox 未検証。Payments リストが実機に未作成のため、権限付与（T8〜T11）より前に本書の実機反映はしない。
- **schema 変更なし**: 担当者列・工事側の集計列は追加しない（design §3.1）。担当判定の結合は O-P1 で別PR。
- **Power Automate リマインダー**（design §6）は本書の範囲外。ダッシュボードは表示のみ。
- **Vendors / SubcontractAssignments**: 使わない（spec O5）。

## 3. Open items（レビュー・PO確認）

| # | 内容 | 推奨 |
|---|---|---|
| O-P1 | 「自分担当の Payments」の結合方式（SPFx／Power Query／暫定で全件表示） | 管理者向けは標準パーツ、営業・工事の自分担当は SPFx（HIGH・別PR）。それまでは全件 Read＋検索 |
| O-P2 | KPI-P3 の対象状態を2状態（依頼文）にするか3状態（design §4.3）にするか | 3状態（本書の採用） |
| O-P3 | 予算達成状況の対象期間・基準（成約月か `ContractSignedOn` か。spec O2 と連動） | PO 決定 |
| O-P4 | 税込／税抜（design §9-1）が決まるまで金額 KPI の注記を残す | 注記を残す |
| O-P6 | 一部入金の最終金を KPI-P6 に含めるか（P6 は 未入金/請求中 のみ。残額督促は未入金アラートで拾う） | 現定義のまま。必要なら別KPI |
| O-P5 設計 KPI-P7 を `WorkHistory.Amount`（確定額）にした点の承認 | 権限マトリクスどおり。承認を依頼 |
