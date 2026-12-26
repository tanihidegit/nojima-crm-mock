# Sandbox ホーム・上部ナビゲーション「進行中物件」表記変更記録（2026-12-26）

## 対象

- 対象サイト: `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`（sandbox のみ。旧デモ・本番サイトは対象外）
- 対象ページ: `SitePages/TopicHome.aspx`（ウェルカムページ / ホーム）およびサイト上部ナビゲーション（QuickLaunch / 水平ナビゲーション）

## 実施した変更

オーナー依頼に基づき、表示表記のみを以下へ変更した。リンク先 URL・対象 SharePoint リスト（`WorkHistory` / `/Lists/List1`）のリスト名・内部名・列定義・データ・権限・Secrets は一切変更していない。

| 対象箇所 | 項目 | 変更前 | 変更後 | リンク先 URL（不変） |
|---|---|---|---|---|
| 上部ナビゲーション（QuickLaunch Node ID `2008`） | タブ表示名 | `工事履歴` | `進行中物件` | `/sites/nojima-crm-sandbox/Lists/List1/AllItems.aspx` |
| ホーム「野島建設CRM 業務メニュー」カード（Quick links WebPart `afcda7a4-2f68-46ac-8cc1-870489d1612d` / `items[3]`） | カードタイトル | `工事履歴` | `進行中物件` | `/sites/nojima-crm-sandbox/Lists/List1/AllItems.aspx` |
| 同カード | 説明文 | `着工〜施工中・完成引渡しの工事記録` | `契約〜完成引渡しまでの進行記録` | `/sites/nojima-crm-sandbox/Lists/List1/AllItems.aspx` |

## 確認結果

1. **ページ再発行**: `SitePages/TopicHome.aspx` を SharePoint 編集 UI で更新して再発行し、バージョン `15.0` → `16.0`（`Level=1` 公開済、`CheckOutType=2` 未チェックアウト、`TimeLastModified=2026-12-26T01:56:56Z`）を確認。
2. **ホーム内残存旧表記チェック**: 公開後の `TopicHome.aspx` の `CanvasContent1` およびキャッシュ無効リロード後の描画 DOM 全体で、旧文言（`工事履歴` / `着工〜施工中・完成引渡しの工事記録`）の残存が 0 件であることを確認。
3. **リンク先・リスト不変確認**:
   - リンク先 `/sites/nojima-crm-sandbox/Lists/List1/AllItems.aspx` は変更前後で同一、HTTP `200` を確認。
   - 対象リスト `工事履歴`（`Id=37f87192-e9ee-43cc-9260-83211c84a63e`、`EntityTypeName=List1List`、`ItemCount=1027`）のタイトル・内部名・列・データに変更なし。
   - サイト権限・外部共有設定・認証情報・Secrets に変更なし。
4. **リポジトリ整合確認**:
   - リポジトリ内に旧ホーム文言（`野島建設CRM 業務メニュー` / `着工〜施工中・完成引渡しの工事記録`）を保持する設定ファイルは存在しないことを確認（SharePoint のページ・ナビゲーションは外部ブラウザ側の状態であり、本書で記録を同期）。
   - 運用クイックスタート類（`docs/ops/SANDBOX_QUICKSTART_1130.md`、`docs/ops/QUICKSTART_FOR_PO.md`、`docs/ops/CHEAT_SHEET.md`）の `/Lists/List1` 案内箇所に「ホーム・上部ナビ表記: 進行中物件」を追記。

## 証跡スクリーンショット

- 変更前: [sandbox_home_nav_before_20261226.png](screenshots/sandbox_home_nav_before_20261226.png)
- 変更後（再発行・リロード後）: [sandbox_home_nav_after_20261226.png](screenshots/sandbox_home_nav_after_20261226.png)
