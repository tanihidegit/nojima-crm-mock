# Sandbox ホーム・上部ナビゲーション・リスト表示名「進行中物件」表記変更記録（2026-12-26）

## 対象

- 対象サイト: `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`（sandbox のみ。旧デモ・本番サイトは対象外）
- 対象箇所:
  1. サイト上部ナビゲーション（QuickLaunch / 水平ナビゲーション）
  2. ホーム `SitePages/TopicHome.aspx`（ウェルカムページ）の「野島建設CRM 業務メニュー」カード
  3. SharePoint リスト `WorkHistory`（`/Lists/List1`、`Id=37f87192-e9ee-43cc-9260-83211c84a63e`）のリスト表示名（`Title`）

## 実施した変更

オーナー依頼に基づき、表示表記（タブ名・ホームカード・リスト表示名 `Title`）のみを以下へ変更した。リンク先 URL・リスト URL（`/Lists/List1`）・内部名（`EntityTypeName=List1List` / 設計論理名 `WorkHistory`）・列定義・ビュー・データ・権限・Secrets は一切変更していない。

| 対象箇所 | 項目 | 変更前 | 変更後 | リンク先 / 実体 URL（不変） |
|---|---|---|---|---|
| 上部ナビゲーション（QuickLaunch Node ID `2008`） | タブ表示名 | `工事履歴` | `進行中物件` | `/sites/nojima-crm-sandbox/Lists/List1/AllItems.aspx` |
| ホーム「野島建設CRM 業務メニュー」カード（Quick links WebPart `afcda7a4-2f68-46ac-8cc1-870489d1612d` / `items[3]`） | カードタイトル | `工事履歴` | `進行中物件` | `/sites/nojima-crm-sandbox/Lists/List1/AllItems.aspx` |
| 同カード | 説明文 | `着工〜施工中・完成引渡しの工事記録` | `契約〜完成引渡しまでの進行記録` | `/sites/nojima-crm-sandbox/Lists/List1/AllItems.aspx` |
| SharePoint リスト（`Id=37f87192-e9ee-43cc-9260-83211c84a63e`） | リスト表示名（`Title` / `TitleResource`） | `工事履歴` | `進行中物件` | `/sites/nojima-crm-sandbox/Lists/List1`（既定ビュー: `/Lists/List1/AllItems.aspx`） |

## 確認結果

1. **ページ再発行**: `SitePages/TopicHome.aspx` を SharePoint 編集 UI で更新して再発行し、バージョン `15.0` → `16.0`（`Level=1` 公開済、`CheckOutType=2` 未チェックアウト、`TimeLastModified=2026-12-26T01:56:56Z`）を確認。
2. **ホーム内残存旧表記チェック**: 公開後の `TopicHome.aspx` の `CanvasContent1` およびキャッシュ無効リロード後の描画 DOM 全体で、旧文言（`工事履歴` / `着工〜施工中・完成引渡しの工事記録`）の残存が 0 件であることを確認。
3. **リスト表示名変更と HTTP 200 疎通確認**:
   - SharePoint REST `MERGE`（HTTP `204`）で `Title` のみを `進行中物件` へ変更し、`Title`・`TitleResource(ja-JP)`・`TitleResource(en-US)` がすべて `進行中物件` であることを確認。
   - キャッシュクリア後の `/Lists/List1/AllItems.aspx` でページタイトル・`_spPageContextInfo.listTitle`・リスト見出しがいずれも `進行中物件` と表示されることを確認。
   - サイトコンテンツ（`/_layouts/15/viewlsts.aspx`）で `進行中物件`（種類: リスト、アイテム: `1027`、リンク先: `/Lists/List1/AllItems.aspx`）が表示されることを確認。
   - リストの設定（`/_layouts/15/listedit.aspx?List={37f87192-e9ee-43cc-9260-83211c84a63e}`）で名前 `進行中物件`、Web アドレス `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/Lists/List1/AllItems.aspx` を確認。
   - 変更後の主要 URL すべてが HTTP `200` で応答することを確認:
     - `/sites/nojima-crm-sandbox` (`200`)
     - `/sites/nojima-crm-sandbox/SitePages/TopicHome.aspx` (`200`)
     - `/sites/nojima-crm-sandbox/_layouts/15/viewlsts.aspx` (`200`)
     - `/sites/nojima-crm-sandbox/Lists/List1/AllItems.aspx` (`200`)
     - `/sites/nojima-crm-sandbox/Lists/List1/view.aspx` (`200`)
     - `/sites/nojima-crm-sandbox/Lists/List1/view1.aspx` (`200`)
     - `/sites/nojima-crm-sandbox/Lists/List1/view2.aspx` (`200`)
4. **不変確認**:
   - `RootFolder.ServerRelativeUrl`: `/sites/nojima-crm-sandbox/Lists/List1`（不変）
   - `EntityTypeName`: `List1List`（不変）
   - 非非表示列数: `45` 列（不変）、ビュー数: `4`（不変）
   - `ItemCount`: `1027`（不変）、`HasUniqueRoleAssignments`: `false`（不変）
   - サイト権限・外部共有設定・認証情報・Secrets に変更なし。
5. **リポジトリ整合確認**:
   - 運用クイックスタート類（`docs/ops/SANDBOX_QUICKSTART_1130.md`、`docs/ops/QUICKSTART_FOR_PO.md`、`docs/ops/CHEAT_SHEET.md`）の `/Lists/List1` 案内箇所に「sandbox 表示名・ナビ表記: 進行中物件」を反映。
   - 証跡スクリーンショットは実データ行が映らない画面（ホーム・サイトコンテンツ・リストの設定）のみを収録。

## 証跡スクリーンショット

- ホーム変更前: [sandbox_home_nav_before_20261226.png](screenshots/sandbox_home_nav_before_20261226.png)
- ホーム変更後（再発行・リロード後）: [sandbox_home_nav_after_20261226.png](screenshots/sandbox_home_nav_after_20261226.png)
- サイトコンテンツ（リスト名変更後）: [sandbox_site_contents_after_20261226.png](screenshots/sandbox_site_contents_after_20261226.png)
- リストの設定（名前・Web アドレス不変・列一覧確認）: [sandbox_list_settings_after_20261226.png](screenshots/sandbox_list_settings_after_20261226.png)

## 追記: 表示名の「工事履歴」への戻し（2026-12-27）

12/27 の包括監査で、リスト実体と表示名の不一致（`進行中物件`）が指摘されたため、sandbox のリスト表示名と上部ナビゲーション表記のみを `工事履歴` に戻した。`provisioning/schema/lists.json` の論理名は当初から `工事履歴` のため変更なし。

| 対象 | 変更前 | 変更後 |
|---|---|---|
| SharePoint リスト `Title`（`Id=37f87192-e9ee-43cc-9260-83211c84a63e`） | `進行中物件` | `工事履歴` |
| 上部ナビゲーション QuickLaunch Node ID `2008` | `進行中物件` | `工事履歴` |

- 実施方法: SharePoint REST `MERGE`（HTTP `204`）。データ・URL（`/Lists/List1`）・`EntityTypeName=List1List`・`ItemCount` は不変。
- `docs/ops/` のクイックスタート類は `工事履歴` 表記へ更新済み。
- ホーム「業務メニュー」カードのタイトルは本作業の対象外（未変更）。
