# ダッシュボード → SharePoint モダンページ 移植テンプレ（型）

> [!CAUTION]
> **本書は文書化のみ。実機操作（SharePoint への通信・ページ作成・公開）は未実施で、PO 自身が行う前提。** 本タスクでは何も適用していない。
> 禁止（再掲）: 旧デモ（`nojima-crm-mock`）への適用、実顧客データの投入、権限・共有設定の変更、データ（リスト項目）の追加・変更・削除、承認前の公開。
> 画面のボタン名・並びは標準 SharePoint（モダン UI）の一般的な表記に基づく**想定・未確認**。表記が異なる場合は推測で進めず、画面を保存して PO に報告して止まる。

## 0. 目的と読み方

`docs/dashboard/live/*` の HTML モック（画面イメージ）と同じ見た目を、11/30 以降にオーナー・幹部が**自分で** SharePoint モダンページに作れるようにするための「型」。ページ 1 枚を 5 つの Step で組み立てる。

- 既存の承認付き手順（[DASHBOARD_APPLY_PROCEDURE_PO_APPROVAL.md](DASHBOARD_APPLY_PROCEDURE_PO_APPROVAL.md) など 6 本）は**無変更**。本書はそれらの要点を横断で統合した版で、承認ゲート・停止条件・ロールバックの正本は各既存文書に残る。
- 役割別の実例: [営業](SP_PORT_EXAMPLES/sales.md) / [工事](SP_PORT_EXAMPLES/work.md) / [設計](SP_PORT_EXAMPLES/design.md)。公開前の確認は [SP_PORT_CHECKLIST.md](SP_PORT_CHECKLIST.md)。

### 画面の見本（スクショ代替）

実機スクリーンショットは未取得のため、次のモック HTML をブラウザで開いて見た目の基準とする（ローカルのみ・架空データ）。

| 役割 | 見た目の基準 | 補助 |
|---|---|---|
| 営業 | [live/dash_live_sales.html](live/dash_live_sales.html)（画像: [live/screenshots/dash_live_sales_1366.png](live/screenshots/dash_live_sales_1366.png)） | [mock/dashboard_sales.html](mock/dashboard_sales.html) |
| 工事 | [live/dash_live_work.html](live/dash_live_work.html)（画像: [live/screenshots/dash_live_work_1366.png](live/screenshots/dash_live_work_1366.png)） | [mock/dashboard_work.html](mock/dashboard_work.html) |
| 設計 | [mock/dashboard_design.html](mock/dashboard_design.html)（live 版に設計専用画面は無い。近い画面: [live/dash_live_properties.html](live/dash_live_properties.html)） | 画像: [live/screenshots/dash_live_properties_1366.png](live/screenshots/dash_live_properties_1366.png) |
| 会社全体 | [live/dash_live_company.html](live/dash_live_company.html) | [live/screenshots/dash_live_company_1366.png](live/screenshots/dash_live_company_1366.png) |

## 1. 事前準備（Step 0）

| 項目 | 内容 |
|---|---|
| 対象サイト | 承認済み sandbox `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` のみ（本番・旧デモには作らない） |
| 承認 | PO の明示承認（Issue #22 / #60）。**ビュー作成の承認とページ作成・公開の承認は別々**（[DASHBOARD_APPLY_PROCEDURE_PO_APPROVAL.md](DASHBOARD_APPLY_PROCEDURE_PO_APPROVAL.md) 承認ゲート） |
| ビューの用意 | ページに載せるビューが作成済みであること。顧客ステータス別ボード・進捗管理ボード（旧称: 工事状況別ボード）は [SP_BOARD_VIEW_APPLY_PROCEDURE_PO_APPROVAL.md](SP_BOARD_VIEW_APPLY_PROCEDURE_PO_APPROVAL.md)、その他のビューは [VIEWS_APPLY_PROCEDURE_PO_APPROVAL.md](../qa/VIEWS_APPLY_PROCEDURE_PO_APPROVAL.md) |
| 適用前記録 | 既存ページ一覧、各リストの件数・最終更新日時のスクリーンショット（変更前の状態） |
| 用語 | 画面の文言は [公式用語表](../glossary/CANONICAL_TERMS.md) に合わせる（顧客ステータス: 見込み／商談中／OB／小口のみ、工事状況: 図面確定／…／引き渡し（8フェーズ）） |

## 2. 5 つの Step

### Step 1: ページ作成（モダンページ）

| 操作（想定） | 確認（期待） |
|---|---|
| 1-1 sandbox のサイトホーム →「新規」→「ページ」を選ぶ | ページテンプレート選択が出る |
| 1-2 テンプレートは「空白」を選ぶ | 空のモダンページが開く |
| 1-3 ページ名を入力する（例: `CRM 営業ダッシュボード（検証用）`）。**下書きのまま**進める | タイトル欄に入る。**公開ボタンは押さない** |
| 1-4 レイアウト（セクション）を追加: 1 列／2 列（半々）／2 列（2/3＋1/3）／3 列から、モックの配置に合わせて選ぶ | モックの `c3`（4 列カード）・`c6`（2 列）・`c12`（全幅）の並びに近づく |

- 既存ページ（顧客カルテ（検証用）など）は**編集しない**。
- ページ名は役割ごと。置き方（3 ページ分割／1 ページ 3 セクション）は [DASHBOARD_APPLY_PROCEDURE_PO_APPROVAL.md](DASHBOARD_APPLY_PROCEDURE_PO_APPROVAL.md) の Part 2R に従う（11/30 は 1 ページ 3 セクションを推奨）。
- テーマ・カスタム CSS・外部スクリプトは使わない。

### Step 2: ヒーロー Web パーツ・タイトル設定

| 操作（想定） | 確認（期待） |
|---|---|
| 2-1 最上部のセクションで「＋」→「ヒーロー」を選ぶ | ヒーローが入る |
| 2-2 レイアウトは「タイル」または「レイヤー」。タイル 1〜2 個に絞る | モック先頭の見出し帯に相当 |
| 2-3 タイトルを設定（例: 「営業ダッシュボード」）。画像は標準画像のみ（社外画像・実顧客写真は使わない） | 見出しが読める |
| 2-4 直下に**テキスト Web パーツ**を置き、注記 3 点を入れる | 下記 3 点が見える |

注記 3 点（必須。文言は一字一句でなくてよいが 3 つとも入れる）:

1. **時点**: 「○年○月○日時点（手入力の数値は更新されません）」
2. **架空**: 「合成データ（架空）による検証用です。実顧客のデータではありません」
3. **11/30後**: 「商談フェーズ・粗利率・アフター・プランナー別／デザイナー別は 11/30 後に対応予定です（移行計画: Issue #95）」

### Step 3: 強調されたコンテンツ Web パーツで 3 リストの要約表示

モックの「件数カード（`c3`）」「ボード」に相当する部分。3 リスト（顧客V1・物件・工事履歴）の要約を載せる。

| 操作（想定） | 確認（期待） |
|---|---|
| 3-1 「＋」→「強調されたコンテンツ」を選ぶ | カード枠が出る |
| 3-2 ソースは「リスト」を選び、**顧客V1** を指定。レイアウトはカード／フィルムストリップ／トップ（想定） | リストの項目がカードで見える |
| 3-3 並べ替え・フィルター（例: 顧客ステータス）を設定し、表示件数は上限（想定: 数件〜数十件）内にする | フィルター結果が views.json の定義と矛盾しない |
| 3-4 同様に**物件**・**工事履歴**を指定した強調されたコンテンツを追加 | 3 リストそれぞれの要約が見える |
| 3-5 件数そのものを見せたい場合は、**テキスト Web パーツに件数と時点を手入力**（静的）。元リストの件数と突き合わせる | 一致（時点表示あり） |

- ボードそのもの（ステータス別の列表示）は強調されたコンテンツでは作れないため、**リスト Web パーツで `顧客ステータス別ボード` / `進捗管理ボード`（旧称: `工事状況別ボード`）を指定**する（ビュー選択が出来るかは未確認。出来なければ `ステータス別` 等の通常ビュー）。
- ボードは編集 UI を含む。**閲覧者権限で編集 UI が出ないことを確認するまで幹部に公開しない**（[SP_BOARD_VIEW_APPLY_PROCEDURE_PO_APPROVAL.md](SP_BOARD_VIEW_APPLY_PROCEDURE_PO_APPROVAL.md) 3 章）。
- 数値カードは**リストと連動しない手入力**であることを明記する（モックは自動集計だが、標準ページでは集計 Web パーツが無い。クイックチャートも手入力）。

### Step 4: クイックリンク Web パーツでダッシュボード画面間の遷移

| 操作（想定） | 確認（期待） |
|---|---|
| 4-1 ページ末尾（または上部）に「＋」→「クイック リンク」を選ぶ | リンク枠が出る |
| 4-2 レイアウトは「コンパクト」または「ボタン」。リンクを追加: 営業／工事／設計の各ダッシュボードページ、顧客V1・物件・工事履歴の各リスト | 役割ページ間を 1 クリックで移動できる |
| 4-3 リンク先は **sandbox 内のページ・リストのみ**。旧デモ（`nojima-crm-mock`）へのリンクは置かない | 外部・旧デモへの導線が増えていない |
| 4-4 リンク名は画面名と一致させる（例: 「営業ダッシュボード」「工事ダッシュボード」「設計ダッシュボード」） | モックのナビ（[mock/index.html](mock/index.html)）と同じ並び |

### Step 5: 埋め込み Web パーツで HTML モック（外部 URL が無い場合はスクショ／Excel エクスポート）

モックの**グラフ部分**（ステータス別棒グラフ等）を載せる手段。優先順位と注意:

| 順 | 手段 | 条件 | 備考 |
|---|---|---|---|
| 1 | 埋め込み Web パーツ（外部 URL） | **社内承認済みの https の URL** にモック HTML が配置されている場合のみ | SharePoint は埋め込み先ドメインを許可リストで制限（サイト設定・管理者権限が必要。権限変更は本書の範囲外）。社外サービスに実データを載せない。現時点でモックの公開先 URL は**無い**ため通常は使えない |
| 2 | 画像 Web パーツ（スクリーンショット） | 外部 URL が無い場合の標準手段 | モックを Chrome で開き保存した PNG（例: [live/screenshots/](live/screenshots/)）を使う。画像は**時点固定**で、数字は更新されない旨を画像の下に明記 |
| 3 | ファイルビューアー Web パーツ／リンク（Excel） | Excel 雛形がアップロード済みの場合 | [EXCEL_APPLY_PROCEDURE_PO_APPROVAL.md](EXCEL_APPLY_PROCEDURE_PO_APPROVAL.md)。ブラウザ版 Excel での計算・グラフ表示は未確認。表示できなければリンクのみ |
| 4 | クイックチャート Web パーツ | 手入力で数値を打ち込む | リストと連動しない。時点を表示 |

- 手段 1〜3 のいずれでも、ページに載せる画像・ファイルは**架空データ由来**であること（実顧客名・金額が写っていない）を公開前に確認する。
- 売上は「架空データの見本・正本は v2」と注記する（営業・工事のみ）。

## 3. 既存手順との対応（統合版）

| 本書 | 統合元（無変更・参照のみ） | 内容 |
|---|---|---|
| Step 0・承認 | [DASHBOARD_APPLY_PROCEDURE_PO_APPROVAL.md](DASHBOARD_APPLY_PROCEDURE_PO_APPROVAL.md) 承認ゲート・Part 1 | 承認 5 条件、ビューの用意 |
| Step 1・2 | 同 Part 2・Part 2R | ページ作成、置き方 A/B、共通注記 3 点 |
| Step 3（ボード） | [SP_BOARD_VIEW_APPLY_PROCEDURE_PO_APPROVAL.md](SP_BOARD_VIEW_APPLY_PROCEDURE_PO_APPROVAL.md) | ボードビュー作成、閲覧者権限確認 |
| Step 3（数値） | [COMPANY_KPI_APPLY_PROCEDURE_PO_APPROVAL.md](COMPANY_KPI_APPLY_PROCEDURE_PO_APPROVAL.md)・[MONTHLY_SALES_APPLY_PROCEDURE_PO_APPROVAL.md](MONTHLY_SALES_APPLY_PROCEDURE_PO_APPROVAL.md)・[AREA_APPLY_PROCEDURE_PO_APPROVAL.md](AREA_APPLY_PROCEDURE_PO_APPROVAL.md) | 会社全体・月次売上・エリア別の追加ダッシュボード |
| Step 5（Excel） | [EXCEL_APPLY_PROCEDURE_PO_APPROVAL.md](EXCEL_APPLY_PROCEDURE_PO_APPROVAL.md) | Excel 雛形のアップロードと表示 |
| 公開前確認 | 同 Part 3（P1〜P8）・Part 2R（R1〜R4） | 本書の [SP_PORT_CHECKLIST.md](SP_PORT_CHECKLIST.md) に取り込み |
| 停止・ロールバック | 同 Part 4・停止条件 | 本書の 4 章に要約 |

## 4. 停止条件とロールバック（要約）

- 停止して PO に報告: 想定外のサイト・旧デモが表示された／実顧客データらしき値が見えた／権限昇格・管理者同意を求められた／画面に手順の項目が無い／リストの件数・最終更新日時が変わった。
- ロールバック: 下書きページは削除または未公開のまま保留。公開後は PO 承認のもとでバージョン履歴から戻すか取り下げる。リストのデータ（項目）は本手順で変更しない。
- **公開は別承認**。下書きを PO が確認し、公開の承認コメントを記録してから公開する。

## 5. 未確認事項

- 標準 Web パーツ（強調されたコンテンツ・リスト・クイックチャート）が、sandbox でビュー指定・フィルターをどこまで受け付けるか。
- ボードビューをページ上のリスト Web パーツに指定できるか。
- 埋め込み Web パーツの許可ドメイン設定の有無。
- ブラウザ版 Excel での数式計算・グラフ表示。

いずれも実機で初めて分かる。結果は PASS／FAIL／未確認で #60 に記録し、未確認を PASS として数えない。
