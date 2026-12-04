# 役割別ダッシュボード v3 構築 runbook（SharePoint）

- **性格**: 手順案（未実行・要PO承認）。**sandbox / 本番いずれにも適用していない。** 実行は Antigravity 復帰後（[migration_plan](role_dashboards_migration_plan.md) §5）。承認ゲートは既存の `*_APPLY_PROCEDURE_PO_APPROVAL.md` と同じ運用に従う。
- **仕様**: [role_dashboards_spec_v3.md](role_dashboards_spec_v3.md)（KPI・条件の定義はそちらが正。本書は作り方）。
- **対象サイト**: 承認済み sandbox（`nojima-crm-sandbox`）のみ。旧デモ（`nojima-crm-mock`）は触らない。

## 1. 作成するページ

| ページ | 用途 | 初期の閲覧者 |
|---|---|---|
| 営業ダッシュボード（検証用） | spec A-1 + A-4 | 管理者（オーナー）のみ |
| 工事ダッシュボード（検証用） | spec A-2 + A-4 | 同上 |
| 設計ダッシュボード（検証用） | spec A-3 + A-4 | 同上 |

3ページを**別ページに分離**する（1ページに全部載せない）。理由: 将来の役割別公開で、ページ単位に閲覧者を絞れるようにするため。ページ名は既存の「顧客カルテ（検証用）」と同じ命名（末尾「（検証用）」）。

## 2. ページ作成手順（各ページ共通）

1. サイトページで新規ページ（モダン・空白テンプレート）を作成し、ページ名を §1 のとおりにする。**公開前は下書きのまま**。
2. 上部に説明テキスト（「閲覧専用。ボードのカードはドラッグしない」）を置く。
3. KPI 行: 各 KPI 用に「リスト」Webパーツ（または「クイック グラフ」）を配置し、対象ビューを §4 で作ったビューに設定する。件数は「グループ化＋件数表示」ビュー、金額合計・率は spec の定義どおり集計ビュー／Webパーツ側計算（§4）。
4. 一覧・ボード: spec の Webパーツ表に従い、リスト Webパーツでビューを指定して配置。
5. 共通セクション（A-4）は3ページ同一構成。
6. 配置後、**閲覧専用アカウント（または Read 権限）で表示確認**してから公開する（§3・§6）。

## 3. 役割別のページ分離と権限設定の方針

- **現状**: 管理者1名のみ。サイト既定の権限のまま、3ページを管理者だけが見る。**新たな権限付与は行わない。**
- **将来（営業/工事/設計に拡張）**: ページごとにアクセス許可を分け、役割グループに §3.1 の権限マトリクスどおり付与する。**ページ Read だけでは足りない**（下記 §3.1）。
- **ボードのドラッグ編集**: ボードはカードのドラッグで Phase / WorkStatus を書き換える編集操作。閲覧者を Read 権限にし、**確認はドラッグ・値変更をせず、操作が始められるように見えるかまで**（[SP_BOARD_VIEW_APPLY_PROCEDURE](SP_BOARD_VIEW_APPLY_PROCEDURE_PO_APPROVAL.md) §3 と同じ）。Read 権限でも編集 UI が出る／止められない場合は、ボードを置かず Phase / WorkStatus でグループ化した通常ビューに差し替える。
- **自分担当**: `[Me]` フィルターは User 型 M365 列に対して行う（spec §0）。権限ではなくデータ絞り込みであり、**他人の担当分を見せない目的のセキュリティ機能としては使わない**（URL・ビュー切替で見えるため）。見せたくない場合はページ・リスト権限で制御する。

### 3.1 権限マトリクス（ページ＋埋め込み先リスト）

ページに Read を付与しても、埋め込んだリスト Webパーツが読むリストに Read がなければ**アクセス拒否（Webパーツが空／エラー）**になる。ページとリストの両方に付与する。

**権限判断フロー（Payments を含む全リスト共通）**: ①既定は親サイトから継承 → ②役割ごとに閲覧範囲を絞る場合のみ継承を切って役割グループへ明示付与 → ③どちらの場合も変更前の状態（継承/独自権限・付与者）を記録。**Payments も他リストと同じ扱い**で、特別な例外はない（未作成の間は付与しない点のみ異なる）。

| 役割 | 営業ページ | 工事ページ | 設計ページ | CustomersV1 | Properties | WorkHistory | Opportunities | ActivityLogs | AfterService | Payments |
|---|---|---|---|---|---|---|---|---|---|---|
| 営業 | Read | - | - | Read | Read | Read | Read+Edit | Read+Edit | Read | Read |
| 工事 | - | Read | - | Read | Read | Read+Edit | Read | Read+Edit | Read+Edit | Read |
| 設計 | - | - | Read | Read | Read | Read+Edit | Read | Read+Edit | Read | - |
| 管理者 | Full | Full | Full | Full | Full | Full | Full | Full | Full | Full |

- 「Edit」は現行運用（担当者が自分の領域を更新）を変えないための付与で、**新たな編集権限を増やす意図ではない**。現行より広くなる場合は PO 確認のうえ Read に落とす。
**Payments 権限について**: Payments リスト（Payments PR #221 で schema 追加、merged 済み）の権限は、営業=Read、工事=Read、設計=-（未付与）、管理者=Full で確定する。Payments リストが SharePoint 実機に作成された後に、下記の手順（本 runbook 内の T8〜T11。移行計画 §5 のタスク番号とは別）で付与する。**実機にリストが未作成の間は付与を実行しない**（Antigravity 復帰後の実機反映タスク）。
- **T8**: 営業グループに Payments の Read を付与（継承を切って明示付与する場合のみ。上記「継承と明示付与の指針」に従う）。**変更ログ記録**: SharePoint 標準記録（サイトコレクション監査ログ。有効化は別PR、本PRでは参照のみ）＋ [docs/ops/PERMISSION_CHANGE_LOG.md](../ops/PERMISSION_CHANGE_LOG.md) の権限変更履歴シート（手動）で記録。ActivityLogs への記録は schema 変更（ActivityType Choice 追加）が必要なため別PR扱い。操作名は `PERMISSION_GRANT_PAYMENTS_READ_SALES`
- **T9**: 工事グループに Payments の Read を付与（同上）。**変更ログ記録**: SharePoint 標準記録（サイトコレクション監査ログ。有効化は別PR、本PRでは参照のみ）＋ [docs/ops/PERMISSION_CHANGE_LOG.md](../ops/PERMISSION_CHANGE_LOG.md) の権限変更履歴シート（手動）で記録。ActivityLogs への記録は schema 変更（ActivityType Choice 追加）が必要なため別PR扱い。操作名は `PERMISSION_GRANT_PAYMENTS_READ_CONSTRUCTION`
- **T10**: 管理者に Payments の Full を付与。既に Full の場合はスキップ（記録不要、確認のみ。権限状態のスクリーンショットを取る）。新規付与の場合は SharePoint サイト設定 → 権限 → 管理者グループ → Payments に Full を付与する。**変更ログ記録**: SharePoint 標準記録（サイトコレクション監査ログ。有効化は別PR、本PRでは参照のみ）＋ [docs/ops/PERMISSION_CHANGE_LOG.md](../ops/PERMISSION_CHANGE_LOG.md) の権限変更履歴シート（手動）で記録。ActivityLogs への記録は schema 変更（ActivityType Choice 追加）が必要なため別PR扱い。`PERMISSION_GRANT_PAYMENTS_FULL` は操作内容の識別名として履歴シートの「操作名」列にのみ使用し、ActivityLogs には記録しない（スキップ時は付与操作ではないため使用しない）
- **T11**: 設計アカウントで Payments が表示されない（開けない）ことを確認（マトリクスどおり未付与。設計グループへ付与しないこと）。あわせて営業・工事アカウントで Payments が Read のみ（編集 UI が出ない）であることを確認し、結果を履歴シートの備考に記録する（確認のみで権限変更はないため監査ログ対象外、スクリーンショットを証跡とする）。**変更ログ記録**: SharePoint 標準記録（サイトコレクション監査ログ。有効化は別PR、本PRでは参照のみ）＋ [docs/ops/PERMISSION_CHANGE_LOG.md](../ops/PERMISSION_CHANGE_LOG.md) の権限変更履歴シート（手動）で記録。ActivityLogs への記録は schema 変更（ActivityType Choice 追加）が必要なため別PR扱い。

前提: T8〜T10 の前に Payments リストが検証環境に実際に作成されたことを確認する（READ ONLY）。

- **Payments を埋め込むページ・Webパーツは本PRにない**。
- 工事ダッシュボードの `SubcontractAssignments` / `Vendors` は v3 の KPI・パーツに使わないため、付与しない（将来拡張時に追加。spec O5）。
- 各列は「そのダッシュボードのパーツが読むリスト」に対応する: 営業=Opportunities・ActivityLogs・CustomersV1（カルテ検索）、工事=WorkHistory・AfterService・ActivityLogs、設計=WorkHistory・Opportunities（契約前見積件数）・ActivityLogs。Properties は顧客カルテ・一覧リンク先として全役割に Read。

**継承と明示付与の指針**
- 既定は親サイトの権限を**継承**する。サイトの Visitors 等に既に広い Read がある場合、リスト単位の付与は不要（かつ、役割間で見せない設計にはならない）。
- 役割ごとに閲覧範囲を絞る場合のみ、対象ページ／リストで**継承を切って**役割グループへ明示付与する。継承を切ると親の変更が追従しなくなるため、切ったリスト・ページを証跡表に記録する。
- リストの継承を切ると、そのリスト上の既存ビュー・書式は変わらないが、**既存の閲覧者（顧客カルテ等の利用者）の権限も外れる**ため、切る前に現在の付与者を記録する（READ ONLY 確認）。

**実装手順（承認後・sandbox から。適用前に現状を記録）**
1. 役割ごとの SharePoint グループ（例: CRM営業 / CRM工事 / CRM設計）を作成し、メンバーは M365 アカウントで追加する。
2. **現状記録**: 権限変更前に、以下の各対象の現在の権限状態をスクリーンショットまたはエクスポートで記録する（READ ONLY）。
   - ページ3枚（営業・工事・設計）
   - CustomersV1 / Properties / WorkHistory / Opportunities / ActivityLogs / AfterService の各リスト（役割別の Read/Edit/-/Full 状態）
   - **Payments**（リスト実在確認を含む。管理者 Full 前提。リストが未作成なら記録対象外とし、作成後に実施）
   - 各対象について**権限継承状態（親サイトから継承 or 独自権限）と付与者**も記録する。§7 ロールバック時に使用する。
3. 上記マトリクスに従い、ページ → リストの順で各グループに付与する（継承を切る場合は上記の指針に従う）。Payments の付与は上記 T8〜T11。1リスト／1ページずつ実施し、都度、権限変更履歴シート（docs/ops/PERMISSION_CHANGE_LOG.md）に記録する（Full 付与も同様。ActivityLogs には記録しない）。
4. **役割アカウントで動作確認**: 各ダッシュボードページを開き、全 Webパーツがアクセス拒否・空表示にならないこと。ボードの編集 UI の確認は §6-5（ドラッグ・値変更はしない）。マトリクスで `-` のページ／リストが開けないこと。
5. 失敗時は §7 に従い、付与を記録済みの元の状態へ戻す。

**注意**: ページ Read のみでは Webパーツのリストデータは見えない。**必ずリスト側にも Read（以上）を付与する。**

## 4. ビュー（CAML）と JSON formatter の適用手順

### 4.1 ビュー（CAML）

1. 新規ビューは `provisioning/views/views.json` に追記して適用するのが正規ルート（`tools/views_gen` で生成・検証）。**本書では views.json を変更しない**（HIGH 側の変更ではないが、実機反映と同じ PR・承認で行うため別PR）。
2. spec の条件を CAML に落とす際の原則:
   - Choice の値は `<Value Type="Choice">…</Value>`。複数値は `<Or>` の入れ子（既存ビュー `進行中の工事` と同形）。
   - 否定（`!=`）は `<Neq>`、完了系の除外は `<Neq>` 連結または `<Not><In>` を使わず `<And>` で並べる（実機で `<In>` の挙動が未確認のため。sandbox で確認するまで `<Or>` 入れ子を使う）。
   - 日付: `<Today />`、`<Today OffsetDays="7" />` は使える。**ただし「StartDate + 標準工期」のような列同士の日付加算は書けない**ため、工期遅延（工事 KPI3）は Webパーツ側（取得した行を JS で判定）で算出する。
   - 当月: `<Geq>` 月初と `<Leq>` 月末の固定日付、または Webパーツ側で月初・月末を計算して渡す。
   - 現在ユーザー: User 型列に `<Eq><FieldRef Name="SalesOwnerPerson"/><Value Type="Integer"><UserID/></Value></Eq>`。
   - リストをまたぐ条件は書けない（spec D8）。
   - ビューの閾値: 1ビュー `rowLimit` 100（既存どおり）。KPI の件数集計は5,000件閾値内の想定（現状は数十件規模）。
3. 並び順は既存ビューと同じ `<OrderBy>`。

### 4.2 JSON formatter

| 対象 | 再利用元（既存・変更しない） | v3 での扱い |
|---|---|---|
| 商談 Phase ボード | `provisioning/views/view_formatting/Opportunities.SalesPhaseBoard.board.json` | そのまま。Phase 7段階の配色は `tools/views/formatters` の `opportunity_phase.json` 系と同じ |
| 工事 進捗ボード | `view_formatting/WorkHistory.ProgressBoard.board.json` | そのまま（WorkStatus 8段階） |
| アフター 状況ボード | `view_formatting/AfterService.StatusBoard.board.json` | 工事ダッシュボードの緊急対応案件には使わず、通常ビュー＋列書式で表示 |
| 列書式（ID リンク） | `column_formatting/*.column.json`（OpportunityId / AfterServiceId / PropertyCode ほか） | 各一覧の ID 列にそのまま適用 |
| 優先度「高」・期限超過の強調 | なし（新規） | **新規列書式が必要**。`Priority`（高=赤系）と `ExpectedCloseOn` / `CompletedOn`（超過=強調）。実装は別PR（実機反映と同時。WCAG AA 4.5:1、色だけに頼らずテキストを併記する既存ルールを踏襲） |

適用手順: リスト設定 → 列 → 列書式（または ビュー書式）に JSON を貼付 → プレビュー確認 → 保存。**実機適用は承認後・1ビューずつ・適用前にビュー定義をバックアップ**（既存 [VIEWS_APPLY_PROCEDURE_PO_APPROVAL](../qa/VIEWS_APPLY_PROCEDURE_PO_APPROVAL.md) に従う）。

## 5. 旧 live-v2 からの移行手順

live-v2 は SharePoint に置かれていない**ローカルのモック**（`docs/dashboard/live-v2/`、合成データ）。したがって「旧ページ」は SharePoint 上には存在しない前提で、扱いは次のとおり。

| 対象 | 扱い |
|---|---|
| `docs/dashboard/live-v2/`（リポジトリ内） | **削除しない**。参照用として残す。冒頭に「v3へ移行、本ファイルは参照用」の注記（README ほか） |
| SharePoint 上に live-v2 相当の静的 HTML を置いていた場合 | 実機確認が必要（現時点で把握していない）。あれば §5.1 の順で処理 |
| 公開済みの旧ダッシュボード系ページ（もしあれば） | v3 の3ページ公開後に**アーカイブ**（ページを非公開化・フォルダへ移動）。URL の参照元がある場合は案内文を置く |

### 5.1 旧ページがあった場合の順序

1. v3 ページを管理者のみに公開し、spec の KPI が実データと一致することを確認（§6）。
2. 旧ページ冒頭に「新ダッシュボードへ移行しました」と v3 ページへのリンクを追記（**リダイレクトは標準機能では不可**のため案内文＋リンクで代替）。
3. 一定期間（PO決定。推奨: 2週間）並行運用。
4. 旧ページをアーカイブ（非公開化）。**削除は PO の明示承認があるまで行わない。**

## 6. 検証手順（適用後・READ ONLY）

| # | 確認 | 期待 |
|---|---|---|
| 1 | 各 KPI の件数を、対応するリスト標準ビューのフィルターで手計算と突合 | 一致 |
| 2 | 失注率の分母（成約＋失注＋契約解除）と LostReason 内訳の合計 | 失注件数と一致（空欄は「未入力」） |
| 3 | 自分担当パーツ（`[Me]`）を、担当列が入力済みのアカウントで確認 | 自分の行のみ。未入力行は出ない旨を確認 |
| 4 | 工期遅延（Webパーツ側計算）を標準工期パラメータ設定後に突合 | 手計算と一致 |
| 5 | 閲覧者アカウントでボードの編集 UI が出ない | 出ない（ドラッグ・値変更はしない）。編集権限を付与した役割（§3.1 の Read+Edit）では、閲覧用ボードを置かず通常ビューとする |
| 5b | 役割アカウントで自分のページの全 Webパーツがアクセス拒否にならない／マトリクスで `-` のページ・リストは開けない | §3.1 のとおり |
| 6 | 3ページとも外部通信・画像なし、モバイル幅で崩れない | 崩れない |

実機で未確認の項目は結果欄に「未確認」と書き、推測で埋めない。

## 7. ロールバック

- 新規ページは削除ではなく**非公開（下書きに戻す）**。ビュー・列書式は適用前のバックアップに戻す。リストのデータ・スキーマには触れていないため、データのロールバックは不要。
