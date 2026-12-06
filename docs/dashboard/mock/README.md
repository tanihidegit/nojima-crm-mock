# ローカルダッシュボード PoC

## 商談フェーズ・アフター対応状況

`pipeline_afterservice_poc.html` は、商談フェーズ別件数とアフター対応状況を fixture から集計するローカル専用 PoC です。実行時に `provisioning/schema/lists.json`、`provisioning/sample/opportunities.csv`、`provisioning/sample/after_service.csv` を読み込み、choice の並びと値は schema の `Opportunities.Phase` / `AfterService.Status` から取得します。CSV の各行を1件として数え、choice にない値は別途表示します。

### 起動

リポジトリのルートで次を実行し、ブラウザで表示された URL を開きます。

```powershell
python -m http.server 8000
```

`http://localhost:8000/docs/dashboard/mock/pipeline_afterservice_poc.html`

ローカル HTTP サーバーが必要です（ブラウザの `file://` では相対 fetch が使えません）。Python 標準ライブラリ以外の依存はなく、ページから外部通信は行いません。停止するときはサーバーのターミナルで `Ctrl+C` を押します。

### データと制約

- 読み込むのはリポジトリ内の `provisioning/sample` にある架空サンプルのみです（商談18件、アフター10件）。
- 実顧客データ、Secrets、M365/SharePoint/Power Platform への接続や公開はありません。
- 原価・粗利率の確定列は canonical schema にないため未対応です。見込み金額や確度から推定しません。
- `schema/lists.json`、provisioning、loader、権限の変更は行っていません。
