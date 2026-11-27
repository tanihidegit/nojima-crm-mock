# CRM ホーム画面 v2 設計（案）

- **状態**: 提案のみ（docs / ローカルHTMLモック）。SharePoint へは何も適用していない。適用は [HOME_V2_APPLY_PROCEDURE_PO_APPROVAL.md](HOME_V2_APPLY_PROCEDURE_PO_APPROVAL.md)（要PO承認・未実施）、段階とロールバックは [HOME_V2_MIGRATION_PLAN.md](HOME_V2_MIGRATION_PLAN.md)。
- **モック**（外部通信・外部CDNなし・架空データ。配色・フォントは PR #92〜#94/#96/#103 のモックと同一）: [mocks/home_v2.html](mocks/home_v2.html)（PC）/ [mocks/home_v2_mobile.html](mocks/home_v2_mobile.html)（スマホ縦）。スクリーンショット: [screenshots/home_v2_1366.png](screenshots/home_v2_1366.png) / [screenshots/home_v2_mobile_375.png](screenshots/home_v2_mobile_375.png)。
- **前提**: 既存ホーム下書き（アイテム4。内容は [../CRM_HOME_RECORD.md](../CRM_HOME_RECORD.md)）、役割別ダッシュボード（[../dashboard/ROLE_DASHBOARDS_PROPOSAL.md](../dashboard/ROLE_DASHBOARDS_PROPOSAL.md)）、追加ダッシュボード（[../dashboard/ADDITIONAL_DASHBOARDS_PROPOSAL.md](../dashboard/ADDITIONAL_DASHBOARDS_PROPOSAL.md)）、カルテ（[../karte/KARTE_V2_DESIGN.md](../karte/KARTE_V2_DESIGN.md)）。これらの定義は複製せず、ホームは**入り口**に徹する。

## 受入基準と現状（2026-11-25、Issue #12/#60、PR #92-#94/#103/#108/#116）

この画面群の受入基準は、POが提示した4画面（ホーム＋営業・工事・設計ランディング）とする。リポジトリ内の対応資料はホームの [1366px screenshot](screenshots/home_v2_1366.png) と [各ランディング画面](LANDING_PAGES_DESIGN.md#2-役割別の情報設計と要求)（PR #108/#116）。画面は実装完了の証拠ではなく、SharePoint適用前の見た目・情報構成の基準である。

| 受入画面 | 主要コンポーネント | 正本・データ源 | 画面内の扱い | 現在の実装状態 |
|---|---|---|---|---|
| ホーム v2 | KPI 4枚、役割/追加ダッシュボード入口、顧客リスト入口、活動、お知らせ | 顧客V1・工事履歴 Lists。完成予定はExcel/手入力。アフターは11/30後 | List由来表示と手入力をラベル・基準日で区別。アフターはプレースホルダー | **設計済み・SharePoint未実装**。sandboxにこのホームの適用を確認した記録なし |
| 営業ランディング | 顧客ステータス別一覧、商談中顧客、訪問予定、活動数、営業ダッシュボード入口 | 顧客V1 List（CustomerStatus、SalesRep、Area、LastContactOn/Note）。訪問予定・一部活動数はExcel/手入力または架空値 | 商談フェーズ・成約は11/30後（OpportunityPhase/ContractStatus） | **設計済み・SharePoint未実装**。既存の顧客ステータス別ボードビューは別成果として適用済み |
| 工事ランディング | 進行中工事、今週完成予定、工事状況ボード、点検入口 | 工事履歴 List（WorkStatus、StartDate、AssignedTo等）＋物件 List（City）。完成予定はExcel/手入力 | アフター点検は11/30後（AfterServiceStatus） | **設計済み・SharePoint未実装**。既存の工事状況別ボードビューは別成果として適用済み |
| 設計ランディング | 担当物件、設計中案件、設計ダッシュボード入口 | 物件 List（BuildingType、BuiltYear等）＋工事履歴（WorkStatus=計画の代用） | 設計担当/設計段階は未整備のため11/30後プレースホルダー | **設計済み・SharePoint未実装**。担当者・設計フェーズList列なし |

**数値の読み方**: 上記4画面のローカルHTML/PNGに表示される件数・氏名・日付はすべて架空サンプルです。モックの「List自動」は実装時に参照する予定のList列を指すラベルで、ライブ接続・実測値・適用済み機能ではありません。実Listsの現行記録は顧客/物件/工事が各2件の合成データです。

### SharePoint 実機との差（最新の記録）

- Issue #60 の2026-11-24記録では、sandboxの `顧客V1(検証用)` に「顧客ステータス別ボード」、`工事履歴` に「工事状況別ボード」が作成済みで、既存2件の合成データで表示確認済み。これは**Listビューの実装済み**を示すが、ランディング画面やホームの公開を示さない。
- 同記録のダッシュボードページは新規 `Page` の下書きで、顧客V1・工事履歴・物件の3つのList Webパーツが1セクションに縦積み。タイトル入力、各Webパーツのビュー指定確認、架空/時点注記、Excel雛形配置、閲覧者 E1/F2 確認が未完了として記録されている。POは11/30向けに縦積みを維持し、分割は後回しと決定。4画面モックとは別物であり、ランディング3ページは含まれない。
- [CRM_HOME_RECORD.md](../CRM_HOME_RECORD.md) の `nojima-crm-mock` は別サイトの `CollabHome.aspx` 公開2.0の履歴。#12の当初案にある `CollabHome_UX_draft.aspx` と、この文書が対象とする sandbox 下書きは同一ページではない。旧デモを編集・受入対象にしない。実機の現況はこのタスクで再接続していないため、上記はIssueの最新記録時点の状態。
- Issue #12 の2026-11-24 Power Apps 計画は設計のみ。そこでは11/30 MVP本線を標準Webパーツ版のままとし、Power Appsはsandboxプロトタイプを並行検討・GO/NO-GO判定対象外としている。Power Appsを4画面の実装済み要件や追加費用不要の確約として扱わない。

### Business Standard 標準機能での実装選択肢と限界

| 選択肢 | 画面に使える内容 | 制約/状態 |
|---|---|---|
| SharePointモダンページ＋標準Webパーツ | Quick Linksで入口、List WebパーツでList/ビュー、Textで注記、ページはレスポンシブ | 今回の標準実装案。動的なKPIカード、複数Listを顧客選択に連動させた統合カルテ、ログイン役割による自動切替は標準ページのみでは実現困難。未適用部分は個別にsandbox検証が必要 |
| Excel Online (Business) | 手入力指標、旧売上ダッシュボードの別資料リンク/ファイル | ExcelはSharePoint Listsの正本ではない。更新者・基準日を表示し、List自動値と混在させない。11/30前の列追加や実顧客データ移行に使わない |
| Power Appsキャンバス＋SharePoint標準コネクタ | 検索・フォーム・関連リストを一画面に配置し、SharePointモダンページへ埋め込み可能 | Business Standardには限定Power Apps利用権が含まれるが、テナントの割当/環境ポリシー/共有と利用者条件は管理者確認が必要。Premium/カスタムコネクタやTeams向け限定権利を超えるDataverse機能は別ライセンス条件。委任できない式は既定500件、設定上限10,000件で結果欠落が起きるため、1,000顧客でも式・件数の検証が必要。11/30 MVPの受入対象外。 |
| SPFx/カスタムWebパーツ | 自由なKPI・検索・関連データ連動 | 標準Webパーツでは不足する範囲をコード実装する選択肢。開発・保守、テナント管理者のアプリカタログ/展開承認が必要。Business Standard標準UIだけの実装ではない |
| Power BI | 高度な集計/グラフ | 今回は対象外。表示・共有に必要なライセンスとテナント設定を別途確認する |

ライセンス判断は公式資料を参照し、テナント側の割当とポリシーを実装前に確認する: [Microsoft Power Platform licensing guidance](https://www.microsoft.com/licensing/guidance/Power-Platform), [Power Apps licensing overview](https://learn.microsoft.com/powerapps/pricing-billing-skus), [Power Apps delegation overview](https://learn.microsoft.com/power-apps/maker/canvas-apps/delegation-overview), [SharePoint list view threshold](https://learn.microsoft.com/en-us/troubleshoot/sharepoint/lists-and-libraries/items-exceeds-list-view-threshold), [Power Apps web part](https://learn.microsoft.com/en-us/power-apps/user/powerapps-web-part)。Business Standardの一般的な利用権はテナント実装可否や追加ライセンス不要の保証ではない。

## 1. 情報設計（IA）: 3階層

```
L1 ホーム（本書）            … 迷わず入口を選ぶ。KPI 4枚だけ見せる
 ├─ L2 役割別ダッシュボード   … 営業 / 工事 / 設計（dash_sales / dash_work / dash_design）
 ├─ L2 追加ダッシュボード     … 全社KPI / 月次売上 / 地域別（dash_company / dash_monthly / dash_area）
 └─ L2 カルテ（顧客検索）      … 顧客リスト（検索）→ L3 カルテ
      └─ L3 詳細リスト         … 顧客V1 / 工事履歴 / ToDo などの標準リストビュー（編集はここ）
```

ルール:
1. **ホームは集計と入口のみ**。入力・編集はしない（編集は L3 のリスト／カルテ）。
2. 戻り導線: 各 L2 ページ先頭に「← ホーム」リンクを置く（既存下書きへの追記は Phase 1 で任意）。
3. 1画面 = 1つの目的。ホームに表を載せない（表は L2/L3）。

ホームの構成（上から。モックと同順）:

| # | 領域 | 内容 | 実現（11/30 MVP） | 11/30後（#95） |
|---|---|---|---|---|
| 1 | ヘッダー | ロゴ文字・ユーザー名・今日の日付 | サイトヘッダー＋ページ見出し。ユーザー名は標準のパーソナル表示（Webパーツ内に出さない） | — |
| 2 | ヒーロー KPI 4枚 | 今月の新規顧客 / 進行中工事 / 完成予定 / アフター対応中 | 前2枚: リスト件数（ビューのフィルター）。完成予定: Excel手入力（基準日を併記）。 | アフター対応中は列が無く**破線淡色・ダミー**（実装後に自動化） |
| 3 | 役割別入口 3枚（大） | 営業 / 工事 / 設計 | クイックリンク（レイアウト「コンパクト」or「ボタン」）→ 各ダッシュボードページ | 設計の担当別表示は #95 |
| 4 | 追加入口 3枚（中） | 全社KPI / 月次売上 / 地域別 | クイックリンク | — |
| 5 | カルテ検索 | 検索ボックス付きバナー | 顧客リスト（`顧客V1(検証用)`）へのリンク。検索ボックス自体は標準Webパーツに無い → §3 | カルテ v2 画面（KARTE_V2_DESIGN） |
| 6 | 最近のアクティビティ 5件 | 更新履歴 | 標準「サイト アクティビティ」or リストWebパーツの「最近更新」ビュー | 商談・アフターの更新も表示 |
| 7 | お知らせ | 手動Note | テキスト Webパーツ（手動更新・静的）。ニュースは使わない（既存下書きの方針） | — |
| 8 | フッター | 問い合わせ先・マニュアル | テキスト＋リンク。マニュアルは [../ops/ROLE_USAGE_GUIDE.md](../ops/ROLE_USAGE_GUIDE.md) の内容を配置（配置先はPOが決定） | — |

#95 の列が必要な表示（アフター対応中・設計の担当別・商談系アクティビティ）は、モックでは**破線・淡色・「11/30後反映予定」**とし、MVP の実ページには載せない（空の枠も作らない: [../dashboard/EXCEL_ROLE_SHEETS_DESIGN.md](../dashboard/EXCEL_ROLE_SHEETS_DESIGN.md) の方針と同じ）。注記1行のみ。

## 2. 役割別の初期表示とパーソナライズ（権限ベース）

SharePoint 標準の範囲では「ログインユーザーの役割で別ページを出す」自動振り分けはできない。以下のとおり **権限と並び順** で近似する。

| 方法 | 内容 | 可否（M365範囲） | 採用 |
|---|---|---|---|
| 全員同じホーム＋役割別入口を3枚並べる | 自分の役割のカードを選ぶだけ | 標準で可 | **採用（MVP）** |
| Webパーツの「対象ユーザー設定」 | Webパーツ単位で Microsoft 365 グループ／SharePoint グループ対象に表示を絞る（例: 営業向けのお知らせ） | モダンページ標準（クイックリンク・テキスト等で利用可。ライブラリ/ニュース等は対象設定に制約があり得る＝**要実機確認**） | Phase 2 で任意 |
| ページ別の権限 | 閲覧者に見せたくないページを権限で分離 | 可だが**権限変更は本提案の範囲外**（PO判断） | 採用しない |
| ユーザー属性で自動リダイレクト（SPFx / Power Automate） | 部署プロパティで遷移 | 開発が必要（本提案の対象外・禁止事項に該当しうる） | 採用しない |

- 役割（営業・工事・設計）に対応する SharePoint グループがあるかは**未確認**。無い場合は「対象ユーザー設定」を使わず、全員同じホームにする（作成は権限変更に当たるためここでは行わない）。
- 初期表示の順序は**全員同じ**: ヒーロー → 役割別入口 → 追加 → カルテ。役割ごとの強調はカードの色（営業=青／工事=緑／設計=紫、色だけに頼らず文字ラベルも併記）。
- 閲覧者権限の確認（E1/F2）は未了（[../go-nogo/JUDGMENT_PACKET_1126.md](../go-nogo/JUDGMENT_PACKET_1126.md)）。閲覧者にもリンクが見えるが、遷移先で権限不足の場合は「アクセス権がありません」になる。その文言をお知らせ欄に1行案内する。

## 3. SharePoint モダンページでの実装方法

| 観点 | A. HTMLエンベッド（モックそのまま） | B. 標準Webパーツ組合せ（推奨） |
|---|---|---|
| 見た目の再現 | 高い（モックのHTML/CSS） | 中（カード風はクイックリンクで近似） |
| 可否 | 「埋め込み」Webパーツはサイトのスクリプト設定・許可ドメイン次第。**HTML直貼りは不可**で、外部URLのiframeが基本。外部CDN・画像ホスティング禁止の制約と相性が悪い | 標準機能のみ。承認済み方針（テーマ・カスタムCSS・外部スクリプト不使用）に合致 |
| KPI の自動更新 | 不可（静的HTML） | 可（リストWebパーツ/クイックチャート） |
| 検索ボックス | HTML内に置けるが、動作は自前実装 | 標準の検索ボックスは**サイト検索**（顧客限定ではない）。顧客リストへのリンク＋リスト内検索で代替 |
| アクセシビリティ | 自前で担保 | 標準Webパーツの担保に乗れる |
| 保守 | HTML保守が属人化 | PO/管理者がUIで更新可 |

**結論**: MVP/Phase 1 は **B（標準Webパーツ）**。Phase 2 で「見た目をモックに寄せる」必要が出た場合のみ、A またはカスタムページ（SPFx 等）を別承認・別Issueで検討する（本提案では実装しない）。

標準Webパーツの対応表:

| 領域 | Webパーツ | 備考 |
|---|---|---|
| ヒーロー（見出し） | ヒーロー or テキスト | 画像は §5 の代替案（外部画像なし） |
| ヒーロー KPI | クイックチャート／リスト Webパーツ（件数） | クイックチャートは手入力でリストと連動しない（既存方針）。基準日を併記 |
| 役割別・追加入口 | クイックリンク（「ボタン」or「コンパクト」） | 各リンク先は既存ダッシュボードページ（§4） |
| カルテ検索 | クイックリンク（顧客リストへ）／リスト Webパーツ（顧客V1・並び替えのみ） | v2 のカルテ画面は #95 後 |
| アクティビティ | サイト アクティビティ | 実データが少ない間は空に近い（要実機確認） |
| お知らせ | テキスト | 手動管理。ニュース Webパーツは使わない |
| フッター | テキスト | 問い合わせ先・マニュアルリンク |

## 4. M365範囲での実現可能性

| 項目 | 判定 | 根拠・条件 |
|---|---|---|
| 入口カード（リンク） | 可 | クイックリンク標準 |
| KPI の件数自動表示 | 一部可 | リスト Webパーツ/ビューの件数。大きい数字カードの見た目は不可 → クイックチャート手入力 or Excel |
| 完成予定（今月） | 手入力 | Excel→手入力（基準日併記）。自動化は #95 後に検討 |
| アフター対応中 | 不可（11/30後） | アフターList/列が無い（#95） |
| 役割別の自動表示切替 | 不可（標準） | §2 |
| 顧客検索ボックス（顧客のみ検索） | 標準では不可 | リストのビュー検索へ誘導。Power Apps/SPFx は対象外 |
| モバイル | 可 | モダンページは自動でレスポンシブ。クイックリンクは縦並びになる。SharePoint アプリでも同様（**実機未確認**） |
| Power BI 埋め込み | 本提案の対象外 | [../dashboard/POWER_BI_EVAL_NOTE.md](../dashboard/POWER_BI_EVAL_NOTE.md) |

「要実機確認」「想定」と書いた項目は、実機で確認できるまで確定扱いにしない。

## 5. 既存の役割別ダッシュボードページとの関係

- ホームは**遷移元**。各ダッシュボードのページ（下書き v0.1。ページ名案: `CRM 営業ダッシュボード（検証用）` / `CRM 工事ダッシュボード（検証用）` / `CRM 設計ダッシュボード（検証用）`、追加: `CRM 全社KPI（検証用）` ほか。[../dashboard/DASHBOARD_APPLY_PROCEDURE_PO_APPROVAL.md](../dashboard/DASHBOARD_APPLY_PROCEDURE_PO_APPROVAL.md) / 追加ダッシュボード各 APPLY 手順）にクイックリンクで飛ぶ。
- ID 対応（モックの `data-nav`）: `dash_sales` / `dash_work` / `dash_design` / `dash_company` / `dash_monthly` / `dash_area` / `karte` / `manual`。実ページ名・URLは適用時にPOが確定する（**ページ未作成・未公開のものはリンクが404になる**ため、リンク配置は対象ページが存在してから）。
- 役割別ダッシュボードは1ページに3役割を載せる案（`CRM 役割別ダッシュボード（検証用）`）もある。その場合、入口3枚は同一ページのセクションアンカーに向けるか、1枚に統合する（POが決定）。
- 既存の docs/dashboard/*・docs/karte/* の定義・数値・ページ名は変更していない。矛盾が見つかった場合は本書ではなく既存側を正とする。
- モックのリンクは相対パスで既存モック（`docs/dashboard/mock*/`・`docs/karte/mocks/`）に飛ぶ。

ヒーロー画像（外部画像ホスティング不可の代替）は [HOME_V2_APPLY_PROCEDURE_PO_APPROVAL.md](HOME_V2_APPLY_PROCEDURE_PO_APPROVAL.md) §4。

## 6. アクセシビリティ（WCAG 2.1 AA を目標）

モックで確認した点と、実装時の確認点。

| 項目 | 方針 |
|---|---|
| 色コントラスト | 本文 #323130 on #faf9f8（約12:1）、補助 #605e5c on 白（約6.5:1）、リンク #005a9e on 白（約7:1）。淡色（11/30後）枠は**文字色を落とさず**枠・背景だけ淡色にし、「11/30後反映予定」の文字で伝える（透明度で文字を薄くしすぎない。モックは opacity .8 のためAA境界 → 実装では文字色 #605e5c 以上を維持） |
| 色だけに依存しない | 役割カードは色＋文字ラベル、実現方法は色＋ラベル文字（リスト自動/Excel手入力/11/30後）、未対応は破線＋文言 |
| キーボード | 入口はすべてリンク（Tab 到達）。フォーカスは 3px の濃色アウトライン。「本文へスキップ」リンクあり |
| 構造 | 見出し h1（ホーム）→ h2（各領域）の階層。入口は `nav` + `aria-labelledby`、検索は `role="search"` |
| ラベル | 検索入力に `label`（視覚的に隠す）。リンク文言は「開く →」でなくカード全体にタイトルを含める |
| タッチターゲット | モバイルのカード/ボタンは高さ 56px 以上（目安 44px 以上） |
| 拡大・リフロー | 400% 拡大でも横スクロールなし（縦1列に折返し。375px で確認） |
| 標準Webパーツ | クイックリンクの代替テキスト（タイトル）を必ず入力。画像には代替テキスト（装飾なら空）を設定 |
| 未確認 | スクリーンリーダー実機・SharePoint 上での実コントラスト（テーマ依存） |

## Quick Search（顧客クイック検索と最近の活動、モック追加）

POの要望「顧客1人の情報をまとまって見たい」に応え、ホームから**顧客を探してカルテ v2 へ直接移動**する導線をモックに追加した（ヒーロー直下）。スクリーンショット: [screenshots/home_v2_quicksearch_1366.png](screenshots/home_v2_quicksearch_1366.png)。従来の「カルテ（顧客検索）」枠（動作しないダミー入力）は、この動くセクションに置き換えた。

| 要素 | 仕様 |
|---|---|
| 検索ボックス | 顧客名（Title）・CustomerId の部分一致。全角/半角・大小文字・半角カナ（ｱｵﾊﾞ=アオバ）の揺れは NFKC 正規化で吸収。ブラウザ標準の `datalist` で CustomerId の候補を表示（外部ライブラリ・CDN なし）。 |
| ステータスのクイックフィルタ | 商談中・OB・見込み・小口のみ（カッコ内は件数）。複数選択は OR、検索語とは AND。`aria-pressed` のトグルボタン。 |
| 検索結果カード | 顧客名・CustomerId・ステータス・エリア・最終連絡日（LastContactOn）。最終連絡の新しい順に最大9件（件数は `role=status` で通知）。 |
| 「カルテを開く」 | `../../karte/prototype/karte_v2_local.html?customer=C1xxx` へ遷移。カルテ側は PR #120 で `?customer=` に対応済み。 |
| 最近の活動 | 下部のパネルを ActivityLogs（PR #143）の最新5件に差し替え。日時・種別・件名・顧客（カルテへのリンク）・担当・結果。 |

- **データ**: 架空30件。SSOT は `provisioning/sample/*.csv`。`python -I docs/home/mocks/data/sync_from_sample.py` で `docs/home/mocks/data/*.json`（customers / properties / work_history / activity_logs）と HTML 内の埋め込み（`id="home-data"`: customers・activity_logs のみ）を再生成する。`--check` で一致検証（`docs/karte/prototype/tools/sync_from_sample.py` と同じ流儀）。
- **実装**: vanilla JS・外部CDNなし・通信なし。検索ロジックは HTML 内 `/*PURE-BEGIN*/…/*PURE-END*/` の純粋関数で、`docs/home/tests/test_quicksearch.py`（検索・絞り込み・並び順・URL・活動5件・SSOT一致の11件）が node で評価する（node が無い環境では skip）。
- **SharePoint 実装時の対応**: 検索は顧客リストの検索ボックス／クイックリンク、活動は ActivityLogs リストの最新5件ビュー。モックの動きは実機の保証ではない（実機適用は従来どおり要PO承認・未実施）。

## 7. 未確認事項（POに確認）

1. 役割別ダッシュボードを3ページに分けるか1ページか（§5）。
2. 役割別の SharePoint グループの有無（§2）。無ければ対象ユーザー設定は使わない。
3. 「完成予定（今月）」の定義（完成予定日が当月の工事。使う列は `工事履歴` の予定日列の有無を実機確認）。
4. 問い合わせ先の担当者名・連絡先、マニュアルの配置先。
5. 既存ホーム下書き（アイテム4）の所在サイト。[../CRM_HOME_RECORD.md](../CRM_HOME_RECORD.md) は `nojima-crm-mock` を対象と記録しているが、以降のdocsは承認済みsandbox（`nojima-crm-sandbox`）のみを適用対象とし旧デモ不可侵としている。**適用前に所在を確認**する（食い違う場合は停止）。
