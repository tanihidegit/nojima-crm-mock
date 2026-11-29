# Excel v3 セットアップ手順（PO向け・ステップバイステップ）

> [!CAUTION]
> **要PO承認・未実行**。本書は手順書のみ。実行前に [EXCEL_V3_APPLY_PROCEDURE_PO_APPROVAL.md](EXCEL_V3_APPLY_PROCEDURE_PO_APPROVAL.md) の承認ゲートを満たすこと。対象は **sandbox サイトのみ**。本番サイト・実顧客データには使わない。
> 前提: **デスクトップ版 Excel（M365 Apps）**。ブラウザ版では Power Query の更新ができない。所要: 約30分。

用意するもの: `dist/dashboard/CRM_役割別ダッシュボードv3_連動.xlsx`、sandbox サイトの閲覧権限、3リスト（CustomersV1 / Properties / WorkHistory）にデータが入っていること。

## Step 1: v3 を SharePoint ドキュメントライブラリにアップロード
1. 承認された sandbox ライブラリ・フォルダを開く（既存ファイル一覧を記録）。
2. 「アップロード」→「ファイル」→ `…v3_連動.xlsx`。**同名があれば上書きせず中止**。v1/v2 は触らない。
3. 共有・権限は変更しない。
- 確認: ファイル数が +1 のみ。

## Step 2: 初回開くときの SharePoint 認証（SSO）
1. ファイル名の「…」→「開く」→「デスクトップ アプリで開く」。
2. 「保護ビュー」→「編集を有効にする」。「外部データ接続が無効」→「**コンテンツの有効化**」。
3. サインイン画面が出たら**組織アカウント**でサインイン（SSO済みなら自動）。
- 確認: エラーなくブックが開く。この時点ではサンプル30件が見えている（まだ接続していない）。

## Step 3: 接続先 URL を実環境に書き換え
接続先は **サイトURL＋リスト名**。M コード冒頭の `SiteUrl` を書き換える（3クエリとも）。

| クエリ | リスト名（`Title =` の値） | リストURLの例（ブラウザで確認） |
|---|---|---|
| CustomersV1 | CustomersV1 | `https://<テナント>.sharepoint.com/sites/<sandbox>/Lists/CustomersV1/AllItems.aspx` |
| Properties | Properties | `…/Lists/Properties/AllItems.aspx` |
| WorkHistory | WorkHistory | `…/Lists/WorkHistory/AllItems.aspx` |

`SiteUrl` に入れるのは **`/Lists/` の手前まで**（例 `https://<テナント>.sharepoint.com/sites/<sandbox>`）。末尾の `/` や `AllItems.aspx` は付けない。調べ方は [TROUBLESHOOT](EXCEL_V3_TROUBLESHOOT.md) §2。

手順（xlsx内にクエリが認識されている場合）:
1. データ → 「クエリと接続」を開く → `CustomersV1` を右クリック →「編集」（Power Query エディター）。
2. ホーム →「詳細エディター」→ 1行目付近の `SiteUrl = "https://<TENANT>.sharepoint.com/sites/<SANDBOX_SITE>"` を実URLに置換 →「完了」。
3. `Properties` / `WorkHistory` も同様。「閉じて読み込む」は**まだしない**（Step 4 で読込先を指定）。

**代替（クエリが「クエリと接続」に出ない場合）**: データ → データの取得 → 空のクエリ → 詳細エディター → `データ` タブ **AE列**の該当クエリのコードを貼り付け、`SiteUrl` を書換え → クエリ名を `CustomersV1` / `Properties` / `WorkHistory` に変更（`WorkHistory` は `Properties` クエリを参照するため名前が重要）。
- 確認: プレビューに実リストの行が表示される。列が無い旨のエラーは [TROUBLESHOOT](EXCEL_V3_TROUBLESHOOT.md) §3。

## Step 4: 『データの更新』で初回取り込み
1. `データ` タブの **A5:AB35 を選択して Delete**（サンプル30件と見出しを消す。他の列は触らない。行・列の削除はしない）。
2. 「クエリと接続」→ `CustomersV1` 右クリック →「読み込み先」→「テーブル」→「既存のワークシート」→ `=データ!$A$5` → OK。
3. `Properties` → `=データ!$I$5`、`WorkHistory` → `=データ!$P$5` で同様（**順序: Customers → Properties → WorkHistory**）。
4. 各テーブルの見出しが `CustomerId, Title, …` / `PropertyId, …` / `WorkId, … 築年数区分(算出)` であることを確認（数式は列位置で参照するため列の順序が変わると崩れる）。
5. 接続のプロパティ →「ファイルを開くときにデータを更新する」が ON であることを確認。
6. 上書き保存。
- 確認: 3テーブルが A5 / I5 / P5 から縦に並ぶ。

## Step 5: 動作確認
| 確認 | 期待 |
|---|---|
| 営業!B5「顧客数（通常）」 | SharePoint の CustomersV1 の件数（DedupState=通常）と一致 |
| 各整合チェックセル（営業・工事・設計） | すべて `OK` |
| 工事!B5〜B7 | WorkHistory の 計画+施工中 / 施工中 / 完成引渡済 件数と一致 |
| 追加テスト | sandbox の CustomersV1 に**架空の**テスト顧客を1件追加 → Excel で `Ctrl+Alt+F5` → 営業!B5 が +1（テスト行は確認後 PO が削除） |

一致しない場合は [TROUBLESHOOT](EXCEL_V3_TROUBLESHOOT.md) §3。注: 一覧表（最終接点が古い顧客・進行中の工事）は固定表で更新されない既知の制約。

## Step 6: ユーザー向け説明（配布用の文面）
- 開くたびに自動で最新化されます（「コンテンツの有効化」を押してください）。
- 開いたまま最新にしたいとき: **`Ctrl+Alt+F5`（すべて更新）**、または データ →「すべて更新」。（`Alt+F5` は選択中のクエリのみ更新）
- 自動の定期更新（Excelを開いている間のみ）: 接続のプロパティ →「n分ごとに更新」（10分以上推奨）。
- 見える行はご自身の SharePoint 閲覧権限に従います。更新はデスクトップ版 Excel で（ブラウザ版は不可）。
- 数値がおかしい時は編集せず PO へ。『データ』タブのテーブルは手入力しない（更新で上書きされます）。
