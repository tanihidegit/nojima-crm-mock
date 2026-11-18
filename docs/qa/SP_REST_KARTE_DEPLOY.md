# SharePoint REST 顧客カルテ デプロイ・実機E2E手順書

- **文書バージョン**: 1.0.0
- **関連Issue**: Issue #60 (Master Issue #22, Lane B, MEDIUM)
- **対象環境**: `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`
- **対象読者**: 技術オペレーター / PO / E2E検証担当者

---

## 1. 概要と目的

本手順書は、SharePoint サンドボックス環境の実 Lists (`CustomersV1`, `Properties`, `WorkHistory`) から READ-ONLY GET でデータを取得・表示する顧客カルテUI (`index.html`) の配置（デプロイ）および実機動作確認の手順を定めたものです。

本機能は、SharePoint の同一オリジン認証 (`credentials: same-origin`) を利用してブラウザ内で直接 REST API (`/_api/web/lists/...`) を呼び出すため、外部サーバーや個別の認証トークン、バックエンドプロキシを一切必要としません。

---

## 2. 安全境界と作業停止条件 (STOP CONDITIONS)

本作業を実施するにあたり、以下の安全境界を厳守してください。

> [!CAUTION]
> **作業停止条件 (STOP CONDITIONS)**
> 1. **配置先URLの制限**:
>    - 配置先は **`https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` のみ** です。
>    - 旧デモサイト (`nojima-crm-mock`)、本番サイト、その他のテナントへの配置は**固く禁止**されています。コード内のセキュリティガードにより即座にアクセスが遮断 (fail-closed) されます。
> 2. **本番顧客データの投入・参照禁止**:
>    - 本番顧客データは一切使用しません。`provisioning/schema/` に準拠した合成データのみで検証を行ってください。
> 3. **書込み操作の禁止**:
>    - クライアントコードには `POST`, `PATCH`, `DELETE`, `PUT` 等の書込みコードは一切含まれていません。リストへの更新・削除が発生することは設計上ありません。
> 4. **異常検知時の停止**:
>    - 想定外の権限昇格要求、テナント管理者同意ダイアログ、他オリジンへの通信が発生した場合は直ちにブラウザを閉じ、作業を停止して報告してください。

---

## 3. デプロイ手順（Site Assets 配置）

本UIは外部依存を持たないスタンドアロンの単一 HTML ファイル（自己完結型）として動作可能です。

### 手順 3.1: ファイルの準備
作業端末のリポジトリ内から以下のファイルを用意します：
- `mock/customer_karte/index.html`
- （任意）`mock/customer_karte/sp_rest_client.js`

### 手順 3.2: Site Assets (サイト資産) への配置
1. 承認済みサンドボックスサイトへアクセスします:
   ```
   https://nojimak.sharepoint.com/sites/nojima-crm-sandbox
   ```
2. サイト右上の歯車アイコン > **「サイト コンテンツ」** を選択します。
3. リスト一覧から **「サイト資産」** (`SiteAssets` または `Site Assets`) ライブラリをクリックして開きます。
4. 「新規」>「フォルダー」をクリックし、フォルダー名 **`crm_karte`** を作成します。
5. 作成した `crm_karte` フォルダーを開き、ローカルの `index.html` をドラッグ＆ドロップしてアップロードします。
   （配置先パス: `/sites/nojima-crm-sandbox/SiteAssets/crm_karte/index.html`）

---

## 4. 動作確認手順 (実機 E2E Smoke Test)

### 手順 4.1: カルテ画面の起動
ブラウザで以下のURLを開きます：
```
https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/SiteAssets/crm_karte/index.html?datasource=sp
```
※ SharePoint ドメインかつサンドボックスサイトパス配下で開かれた場合、`?datasource=sp` パラメータがなくても自動的に SharePoint REST 接続が有効化されます。

### 手順 4.2: 表示確認チェックリスト
| No | 確認項目 | 期待される動作 | 合否 |
|---|---|---|---|
| 1 | **バナー表示** | 最上部のバナーが青色になり、`SharePoint REST 接続中：承認済みサンドボックス Lists から READ-ONLY GET で取得しています。` と表示されること | [ ] |
| 2 | **顧客一覧** | 左側ナビゲーションに `CustomersV1` から取得した顧客リスト（DedupState = '通常'）が表示されること | [ ] |
| 3 | **顧客検索** | 検索窓に文字を入力（全角・半角・大文字小文字対応）した際、即座に顧客一覧がフィルタリングされること | [ ] |
| 4 | **顧客カルテ詳細** | 顧客ボタンをクリックした際、右側メインエリアに該当顧客の基本情報（顧客ID、氏名、担当営業等）が表示されること | [ ] |
| 5 | **物件一覧** | `Properties` リストから当該顧客コード (`CustomerCode`) に紐付く物件情報が表示されること | [ ] |
| 6 | **工事履歴** | `WorkHistory` リストから当該顧客コードに紐付く工事履歴（完成日降順ソート）が表示されること | [ ] |
| 7 | **Lookup 欠損耐性** | 物件や工事履歴が存在しない顧客を選択した場合でも画面がクラッシュせず、正常に 0 件表示されること | [ ] |

### 手順 4.3: セキュリティガード動作確認（ネガティブテスト）
1. ローカル等で URL の末尾に `nojima-crm-mock` を含む形式や別サイトパスで開いた場合、または未承認サイトへ配置された場合：
   - 画面が直ちにクリアされ、赤色バナーで `【アクセス遮断】セキュリティポリシーにより、承認済みサンドボックス外からのアクセスは拒否されました。` と表示され、一切のAPIリクエストが遮断 (fail-closed) されることを確認。

---

## 5. トラブルシューティング

| 症状 | 主な原因 | 対処方法 |
|---|---|---|
| 赤色バナー「アクセス遮断」が表示される | 承認済みオリジン・パス以外で実行されている | アクセス先URLが `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/...` であることを確認してください。 |
| 赤色バナー「データ取得エラー」が表示される | 対象 Lists が未作成、またはリスト権限不足 | `CustomersV1`, `Properties`, `WorkHistory` リストが正常にプロビジョニングされており、アクセス中ユーザーに閲覧権限が付与されているか確認してください。 |
| 顧客リストが0件と表示される | 合成データが未投入、または `DedupState` が '通常' 以外のデータのみ | `CustomersV1` に検証用の合成データ（`DedupState` = '通常'）が投入されているか確認してください。 |
