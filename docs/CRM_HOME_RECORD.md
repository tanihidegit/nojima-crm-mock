# CRM ホーム整備 記録（2026-11-10、CTO承認の作業）

対象: https://nojimak.sharepoint.com/sites/nojima-crm-mock / ページ SitePages/CollabHome.aspx（ウェルカムページ）
実施主体: Claude Code（サインイン済みChrome経由でSharePoint REST。専用サイトのみ）

## 変更前（docs/home/pre_change_*）
- CollabHome.aspx: 下書き 1.1（未公開、更新 2026-11-06 00:58Z）。標準テンプレート（ニュース／サイト アクティビティ／クイック リンク(Microsoft外部ヘルプ2件)／ドキュメント ライブラリ）。
- Home.aspx: 公開 1.0（空の初期ページ）。ウェルカムページ = SitePages/CollabHome.aspx。
- 左メニュー: ホーム, スレッド, ドキュメント, ノートブック, ページ, 最近使った項目, 顧客, 商談, 契約, 工事, ToDo, サイト コンテンツ。
- 権限: 所有者(フルコントロール)／メンバー(編集)／閲覧者(閲覧、メンバー0)。

## 実施内容
1. ページを編集用にチェックアウト(1.2) → 本文(CanvasContent1)とタイトル「野島建設CRM ホーム」を更新 → 下書きとしてチェックイン(1.2) → 検証後に公開 **2.0**（公開日時 2026-11-10T00:42:58Z）。
2. 本文: 見出し・説明、CRM管理メニュー（顧客／商談／契約／工事／ToDo／売上ダッシュボードv2（Excel））、更新方法、注意書き（ブラウザ版Excel未検証、FY2025〜2027・3名固定、売上は完成引渡済のみ、FY4月〜）。標準のニュース／アクティビティ／外部ヘルプは本文から除去。
3. 左メニューから スレッド / ノートブック / ページ の3項目を削除（顧客〜ToDoの5リンクは維持）。「最近使った項目」「ドキュメント」「サイト コンテンツ」は残置。
4. リンクはすべて実在URLを取得して設定（推測なし）。

## 6リンクの検証（GET、全て200）
顧客 /Lists/List/AllItems.aspx / 商談 /Lists/List1/AllItems.aspx / 契約 /Lists/List2/AllItems.aspx / 工事 /Lists/List3/AllItems.aspx / ToDo /Lists/ToDo/AllItems.aspx / 売上ダッシュボードv2 /Shared Documents/野島建設CRM_売上ダッシュボード_v2.xlsx。いずれも専用サイト内。事務所サイトへのリンクなし。

## 不変確認
- サイト権限: 公開直前に変更前と同一（グループ・ロール・メンバー）。共有設定は操作していない。
- Lists 件数: 顧客5/商談6/契約4/工事4/ToDo5（変更なし。Listsへの書込なし）。
- Excel: 元モック版 40,342B・2026-11-06T05:40:38Z のまま。v2 56,727B・2026-11-10T00:26:51Z のまま。
- 公開後: サイトのルートを開くと CollabHome が表示され、下書き表示なし。

## 復元手順
- ページ: ページのバージョン履歴から 1.1 を復元（または docs/home/pre_change_CollabHome_canvas.html を本文として復元）。
- 左メニュー: 削除した3項目を再追加（スレッド → /sites/nojima-crm-mock/_layouts/15/groupstatus.aspx、ノートブック → /sites/nojima-crm-mock/_layouts/15/Doc.aspx、ページ → /sites/nojima-crm-mock/SitePages/Forms/ByAuthor.aspx。pre_change_state.json に元のID/URLを記録）。

## 未確認・残課題
- 画面の目視: ドラフト表示時のスクリーンショットでヘッダー・メニュー・見出し・リンク一覧・手順冒頭を確認。公開後の画面キャプチャはレンダラーのタイムアウトで取得できず、公開後はDOM/テキストとREST（ページ2.0・公開レベル・下書き表示なし）で確認。
- 他ユーザー視点（メンバー1人のため未確認）、ブラウザ版Excel更新、ExcelのURLクリック時の挙動（ブラウザ版で開く）。
- 幹部デモREADYの判定はCTO。
