# Payments ダッシュボード統合 構築 runbook v3（SharePoint）

- **性格**: 手順案（未実行・要PO承認）。**sandbox / 本番いずれにも適用していない。** 実行は Antigravity 復帰後（[migration_plan](role_dashboards_migration_plan.md) §5 の T12〜T14）。承認ゲートは既存の `*_APPLY_PROCEDURE_PO_APPROVAL.md` と同じ運用。
- **仕様**: [payments_dashboard_integration_v3.md](payments_dashboard_integration_v3.md)（KPI・条件の定義はそちらが正。本書は作り方）。**テスト**: [payments_dashboard_test_plan.md](payments_dashboard_test_plan.md)。
- **対象サイト**: 承認済み sandbox（`nojima-crm-sandbox`）のみ。旧デモ（`nojima-crm-mock`）は触らない。

## 0. 前提（すべて満たすまで着手しない）

1. [role_dashboards_runbook_v3.md](role_dashboards_runbook_v3.md) §2〜§4 で営業／工事／設計の3ページが作成済み（下書き可）。
2. **同 runbook §3.1 の T8〜T11（Payments 権限付与・確認）が完了**していること。営業=Read、工事=Read、設計=未付与、管理者=Full。付与前に Payments Webパーツを置いても空／アクセス拒否になる。
3. **Payments リストが検証環境に実在**する（READ ONLY で確認。未作成なら本書は実施しない）。
4. 担当 M365 列（`SalesOwnerPerson` / `AssignedToPerson`）の入力率確認（migration_plan T1）が済んでいる（自分担当パーツの前提）。
5. 変更前に、対象ページ（営業・工事・設計・管理者）の現状をスクリーンショットで記録する（ロールバック用、§6）。

## 1. 追加するページ・セクション

| ページ | 追加内容 | 閲覧者 |
|---|---|---|
| 営業ダッシュボード（検証用） | spec A-1: KPI-P1〜P4、今週の請求予定、未入金アラート、自分担当のPayments一覧 | 営業（Payments=Read） |
| 工事ダッシュボード（検証用） | spec A-2: KPI-P5・P6、自分担当工事の入金状況、最終金未回収リスト | 工事（同 Read） |
| 設計ダッシュボード（検証用） | spec A-3: KPI-P7 のみ（WorkHistory.Amount）。**Payments Webパーツは置かない** | 設計（Payments=-） |
| 管理者ダッシュボード（検証用）**新設** | spec A-4: 月次入金サマリ・未入金一覧・分割入金進捗・予算達成状況 | 管理者のみ（Full） |

管理者ページは既存3ページと**別ページ**（ページ単位で閲覧者を絞るため）。名前の末尾は「（検証用）」。

## 2. Webパーツ追加手順（各ページ共通）

1. 対象ページを**編集（下書き）**で開く。公開済みの場合は新バージョンとして編集し、確認が済むまで公開しない。
2. 既存の Webパーツの並びは変えず、ページ下部に「入金（Payments）」セクションを追加し、見出しテキストを置く。
3. 注意書きを置く: 「閲覧専用。金額は税区分未確定の参考表示。売上報告には使わない」。
4. KPI 行: 「リスト」Webパーツ（または「クイック グラフ」）を KPI ごとに配置 → リストに `入金管理（Payments）` を選択 → ビューを §3 で作ったものに設定。合計・率は「グループ化＋合計」ビューまたは Webパーツ側計算（§3.3）。
5. 一覧: 「リスト」Webパーツでビューを指定（今週の請求予定・未入金アラート 等）。
6. **「自分担当」パーツ**: 標準パーツでは2段階絞込ができない（spec §0.1）。O-P1 の結論（SPFx／Power Query）が出るまでは**置かない**か、全件ビュー＋検索で代替する（「自分担当」と誤解される表示にしない）。
7. 設計ページには Payments の Webパーツ・リンク・クイックリンクを追加しない（KPI-P7 は WorkHistory リストのみ参照）。
8. 保存（下書き）→ §5 の確認 → 問題なければ公開。

## 3. ビュー（CAML）案

新規ビューは `provisioning/views/views.json` へ追記して適用するのが正規ルート（`tools/views_gen`。**本書・本PRでは変更しない**。実機反映と同じ別PR・承認）。以下は案（sandbox 未検証。`<In>` は未確認のため `<Or>` 入れ子を使う。base: [runbook v3 §4.1](role_dashboards_runbook_v3.md)）。

> **CAML の制約**: クロスリスト結合（Payments×WorkHistory／Opportunities）は SharePoint CAML では不可。結合が要る条件は SPFx または Power Automate 補助フロー（または Power Query）で対応する（spec O-P1）。

日付は固定日付または `<Today />` / `<Today OffsetDays="7" />`。当月は月初・月末の固定日付を適用時に埋める（`<Geq>`/`<Leq>`、`IncludeTimeValue="FALSE"`）。

### 3.1 営業・工事（Read 役割向け）

**今週の請求予定**（`PaymentStatus` が 請求前 or 請求中、`DueDate <= 今日+7日`）:

```xml
<Where><And>
  <Leq><FieldRef Name="DueDate"/><Value Type="DateTime"><Today OffsetDays="7"/></Value></Leq>
  <Or>
    <Eq><FieldRef Name="PaymentStatus"/><Value Type="Choice">請求前</Value></Eq>
    <Eq><FieldRef Name="PaymentStatus"/><Value Type="Choice">請求中</Value></Eq>
  </Or>
</And></Where>
<OrderBy><FieldRef Name="DueDate" Ascending="TRUE"/></OrderBy>
```

**未入金アラート**（未回収3状態 AND `DueDate < 今日`）:

```xml
<Where><And>
  <Lt><FieldRef Name="DueDate"/><Value Type="DateTime"><Today/></Value></Lt>
  <Or>
    <Or>
      <Eq><FieldRef Name="PaymentStatus"/><Value Type="Choice">請求中</Value></Eq>
      <Eq><FieldRef Name="PaymentStatus"/><Value Type="Choice">未入金</Value></Eq>
    </Or>
    <Eq><FieldRef Name="PaymentStatus"/><Value Type="Choice">一部入金</Value></Eq>
  </Or>
</And></Where>
<OrderBy><FieldRef Name="DueDate" Ascending="TRUE"/></OrderBy>
```

（既存ビュー `期日順` は同じ未回収3状態に期日条件なし。流用して `DueDate` 条件のみ追加してもよい。）

**今月の請求予定（KPI-P1/P2）**（`DueDate` 当月 AND `PaymentStatus != 取消`）:

```xml
<Where><And>
  <And>
    <Geq><FieldRef Name="DueDate"/><Value Type="DateTime">2026-12-01</Value></Geq>
    <Leq><FieldRef Name="DueDate"/><Value Type="DateTime">2026-12-31</Value></Leq>
  </And>
  <Neq><FieldRef Name="PaymentStatus"/><Value Type="Choice">取消</Value></Neq>
</And></Where>
```

月初・月末の日付は適用時に置換する（上記は例）。`Amount` / `ReceivedAmount` の合計は ビュー設定の「合計」（Currency 列の集計）を使う。

**最終金未入金（KPI-P6／最終金未回収リスト）**（`PaymentType=最終金` AND `PaymentStatus IN (未入金, 請求中)`。`請求前` は除外。引渡判定 `WorkStatus=引き渡し` は WorkHistory 結合のため Webパーツ側）:

```xml
<Where><And>
  <Eq><FieldRef Name="PaymentType"/><Value Type="Choice">最終金</Value></Eq>
  <Or>
    <Eq><FieldRef Name="PaymentStatus"/><Value Type="Choice">未入金</Value></Eq>
    <Eq><FieldRef Name="PaymentStatus"/><Value Type="Choice">請求中</Value></Eq>
  </Or>
</And></Where>
```

**未起票最終金（KPI-P6b）**: 上記の `PaymentStatus` 条件を `請求前` の `<Eq>` 1つに置き換える（引渡判定は同じく Webパーツ側）。KPI-P6 と行集合は重ならない。

### 3.2 工事・営業の「自分担当」絞込（Payments.WorkId Lookup 経由）

CAML はリストをまたげないため、**元リストで担当分を取得し、`WorkCode` の集合で Payments を絞る**（spec §0.1）。

> クロスリスト結合は CAML では不可。以下は元リストで取得した値を条件に埋め込む方式で、SPFx または Power Automate 補助フローでの結合が本来の解（O-P1）。

1. 工事: WorkHistory に `<Eq><FieldRef Name="AssignedToPerson"/><Value Type="Integer"><UserID/></Value></Eq>` AND `WorkStatus != 引き渡し`（引渡後の最終金を見る場合は条件を外す）で `WorkId` を取得。営業: Opportunities に `SalesOwnerPerson = [Me]` で `WorkId`（商談→工事。成約前で `WorkId` 空の商談は Payments が無いため対象外）を取得。
2. Payments に対し、取得した `WorkId` ごとの条件を `<Or>` で連結: `<Eq><FieldRef Name="WorkCode"/><Value Type="Text">W00001</Value></Eq>`。**Lookup 列（`WorkId`）ではなく Text の `WorkCode` を使う**（design §2・§8 の正本キー。Lookup 値の絞込は `LookupId="TRUE"` と ID 指定になり変わりやすい）。
3. 1 ビューの `<Or>` の入れ子と `rowLimit` 100 に注意（可変長 OR は工事数に比例して式が長くなり、100行を超えるとページングが要る）。担当工事が多い場合は Webパーツ側（SPFx）で結合する（O-P1）。規模検証は test_plan D6。

### 3.3 管理者向け

- 月次入金サマリ・分割入金進捗: 上記ビューに `PaymentType` で「グループ化＋合計」を付ける。`ReceivedDate` 当月の実績は別ビュー（`ReceivedDate` の範囲＋`PaymentStatus IN (入金済, 一部入金)`）。
- 未入金一覧の優先度（超過日数→残額）は Webパーツ側でソート（CAML 不可）。
- 予算達成状況は **Power Query／Excel v3**（[EXCEL_V3_POWERQUERY_DESIGN](EXCEL_V3_POWERQUERY_DESIGN.md)）で `Opportunities` と `Payments` を `WorkCode` 結合して集計し、ページには結果のみ貼る（リスト跨ぎのため）。

## 4. JSON column formatting 草案

既存ルール（WCAG AA 4.5:1、色だけに頼らずテキスト併記）を踏襲。適用: リスト設定 → 列 → 列書式 → JSON 貼付 → プレビュー → 保存。**実機適用は承認後・1列ずつ・適用前にバックアップ**（[VIEWS_APPLY_PROCEDURE_PO_APPROVAL](../qa/VIEWS_APPLY_PROCEDURE_PO_APPROVAL.md)）。ファイル化（`provisioning/views/column_formatting/Payments.*.column.json`）は実機反映の別PR。

**PaymentStatus（アイコン＋テキスト）**:

```json
{
  "$schema": "https://developer.microsoft.com/json-schemas/sp/v2/column-formatting.schema.json",
  "elmType": "span",
  "txtContent": "=if(@currentField=='入金済','✅ ',if(@currentField=='未入金','⚠ ',if(@currentField=='取消','✕ ',if(@currentField=='請求中','⏳ ',if(@currentField=='一部入金','◐ ','○ '))))) + @currentField",
  "style": {
    "text-decoration": "=if(@currentField=='取消','line-through','none')",
    "color": "=if(@currentField=='入金済','#0b6a0b',if(@currentField=='未入金','#a4262c',if(@currentField=='取消','#605e5c','#323130')))"
  }
}
```

**DueDate（期日色分け。同一行の `PaymentStatus` を参照）**:

```json
{
  "$schema": "https://developer.microsoft.com/json-schemas/sp/v2/column-formatting.schema.json",
  "elmType": "span",
  "txtContent": "@currentField",
  "style": {
    "padding": "0 6px",
    "border-radius": "4px",
    "background-color": "=if(@currentField=='' || [$PaymentStatus]=='入金済' || [$PaymentStatus]=='取消' || [$PaymentStatus]=='請求前','transparent',if(@currentField + 86400000 < @now,'#fde7e9',if(@currentField <= @now + 604800000,'#fff4ce','#dff6dd')))",
    "color": "=if(@currentField=='' || [$PaymentStatus]=='入金済' || [$PaymentStatus]=='取消' || [$PaymentStatus]=='請求前','#323130',if(@currentField + 86400000 < @now,'#a4262c',if(@currentField <= @now + 604800000,'#5c4400','#0b6a0b')))"
  }
}
```

注: `DueDate` は日付のみ（当日 0:00）、`@now` は時刻付きのため、素の `@currentField < @now` では当日が赤になる。そこで超過を `@currentField + 86400000 < @now`（期日の翌日 0:00 を過ぎた＝`DueDate < 今日`）で判定し、**当日（`DueDate = 今日`）は黄**（spec A-5.3）。間近は `@currentField <= @now + 604800000`（今日+7日、当日含む）。JST での境界は sandbox で test_plan D5 により確認する。`PaymentStatus` を `[$PaymentStatus]` で参照するため、ビューに `PaymentStatus` 列を含めること。

**Amount / ReceivedAmount（円・3桁区切り）**:

```json
{
  "$schema": "https://developer.microsoft.com/json-schemas/sp/v2/column-formatting.schema.json",
  "elmType": "span",
  "style": { "text-align": "right", "display": "block" },
  "txtContent": "=if(@currentField=='','—','¥' + toLocaleString(@currentField))"
}
```

> 上記3本は草案で実機未検証。`toLocaleString` / `@now` 算術の挙動、`[$Col]` の参照は適用前にプレビューで確認する。

## 5. 動作確認手順（役割別アカウント・READ ONLY）

詳細な期待値と結果記録は [payments_dashboard_test_plan.md](payments_dashboard_test_plan.md)。要点:

1. 営業アカウント: 営業ページの Payments セクションが全 Webパーツ表示（アクセス拒否・空なし）。編集 UI なし（Read のみ）。工事・設計ページは開けない。
2. 工事アカウント: 工事ページの Payments セクションが表示。営業・設計ページは開けない。
3. 設計アカウント: 設計ページに Payments Webパーツ・リンクがない。KPI-P7 は WorkHistory の金額のみ。Payments リストの URL を直接開いてもアクセス拒否（T11）。
4. 管理者: 管理者ページと全セクションが表示。
5. 色分け・アイコン・金額書式が spec A-5 どおり。
6. ドラッグ・値変更・状態変更はしない（確認は表示まで）。

実機で未確認の項目は結果欄に「未確認」と書き、推測で埋めない。

## 6. ロールバック

- 追加した Payments セクション・Webパーツは削除ではなく**ページを前バージョンに戻す**（またはセクションを非表示にして下書きへ）。管理者ページは非公開（下書き）に戻す。
- 列書式・ビューは適用前のバックアップに戻す。リストのデータ・スキーマ・権限には本書では触れない（権限付与の取消は role_dashboards_runbook_v3 の §7・PERMISSION_CHANGE_LOG に従う）。
