# CRMホーム 復元点の所在（READ-ONLY確認 / 2026-11-15）

確認方法: repo内ファイルの読取のみ。SharePointへは未アクセス（このレーンではブラウザ・SharePoint手段なし）。**現行ホームの実機状態は未確認。**

| 復元点 | 所在 | 内容 |
|---|---|---|
| 変更前 本文 | `docs/home/pre_change_CollabHome_canvas.html` | CollabHome.aspx 下書き1.1（標準テンプレート）の CanvasContent1 |
| 変更前 状態 | `docs/home/pre_change_state.json` | 左メニュー元ID/URL（スレッド/ノートブック/ページの再追加に使用） |
| 変更後 本文 | `docs/home/post_change_CollabHome_canvas.html` | 公開2.0（2026-11-10T00:42:58Z）の本文 |
| 変更後 状態 | `docs/home/post_change_state.json` | 公開2.0時点の nav と page 情報 |
| 経緯・手順 | `docs/CRM_HOME_RECORD.md` | 実施内容・6リンク検証(GET 200)・復元手順 |
| ページ履歴 | SharePoint側（未確認） | 1.1 / 1.2 / 2.0。ホーム変更時は履歴から復元可能とrunbook §5に記載 |

注意: ホーム統合（v3リンク追加等）の前に、再度 pre_change スナップショットを取得して `docs/home/` に保存する（runbook §4）。本レーンでは未実施。
