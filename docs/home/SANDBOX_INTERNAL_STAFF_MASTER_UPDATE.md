# Sandbox 社内担当者マスタ新設・商談所有者 Lookup 切替・ホーム導線変更記録（2026-12-26）

## 対象

- 対象サイト: `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`（検証環境のみ。本番環境・実顧客データ・権限・Secrets は一切対象外）
- 実施対象:
  1. 新規リスト **社内担当者マスタ**（`/Lists/InternalStaffMaster`、`Id=24d90dc1-b7fc-4513-82c4-04c568552245`）の新設
  2. **商談** リスト（`/Lists/Opportunities`、`Id=a4717e2c-6ae4-4927-abcb-416e927bc396`）の「商談所有者」を社内担当者マスタ参照の Lookup（プルダウン選択）へ非破壊切替
  3. ホーム `SitePages/TopicHome.aspx` の「マスタ・関連資料」Web パーツ（`instanceId=33cd5f88-adbb-48ff-b9c9-6a6910bc2e24`）の導線置換・検証環境内公開（`設備メーカー仕様` リスト本体・データは非削除・不変）

---

## 実施した変更

### 1. 社内担当者マスタの新設

ASCII URL 名 `InternalStaffMaster` で汎用リストを作成後、表示名を `社内担当者マスタ` へ設定した（バージョン履歴有効、`HasUniqueRoleAssignments=false`）。

- URL: `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/Lists/InternalStaffMaster/AllItems.aspx`
- リスト ID: `24d90dc1-b7fc-4513-82c4-04c568552245` / `EntityTypeName=InternalStaffMasterList`

| 内部名 | 表示名 | 型 | 必須 | 設定・選択肢 |
|---|---|---|---|---|
| `Title` | 担当者名 | 1 行テキスト (`Text`) | 必須 | Lookup 表示対象列 |
| `Roles` | 役割 | 選択肢・複数選択可 (`MultiChoice`) | 必須 | `物件所有者` / `営業担当` / `プランナー担当` / `デザイナー担当` / `ディレクター担当`（自由入力不可。兼務に対応し、Lookup 候補の重複を防止） |
| `IsActive` | 有効 | はい/いいえ (`Boolean`) | 任意 | 既定値: `はい`（退職・異動時の非破壊無効化用） |
| `SortOrder` | 表示順 | 数値 (`Number`) | 任意 | 小数点 0 桁。既定ビューは `SortOrder` 昇順 → `ID` 昇順 |
| `Notes` | 備考 | 複数行テキスト (`Note`) | 任意 | 3 行・プレーンテキスト |

- 検証環境でのプルダウン選択確認のため、実在しない合成サンプル 5 名（`小川 美咲（検証サンプル）`［物件所有者・営業担当の兼務例］、`田村 誠（検証サンプル）`［営業担当］、`森本 健太（検証サンプル）`［プランナー担当］、`佐藤 一郎（検証サンプル）`［デザイナー担当］、`鈴木 花子（検証サンプル）`［ディレクター担当］）を投入済み。

### 2. 商談リスト「商談所有者」の Lookup 切替（非破壊）

- 切替前の既存データ確認: `商談` リスト全 4 件（`ID=9, 13, 14, 15`）の `SalesOwner` はすべて空（`null`、非空件数 0 件）であることを事前確認した。既存レコード自体は一切変更していない。
- SharePoint は `Text` 列をインプレースで `Lookup` 型へ変更できず、また既存 Power Apps 連携との破壊的衝突を避けるため、以下の非破壊切替を実施した。

| 項目 | 変更前 | 変更後 |
|---|---|---|
| 旧テキスト列 `SalesOwner`（`Id=aea0e5e9-7e3f-45c7-9989-0449f9329a63`） | 表示名 `商談所有者`、フォーム・ビュー表示 | **削除せず保持**。表示名を `商談所有者(旧テキスト)` へ変更し、`ShowInNewForm/EditForm/DisplayForm=FALSE` でフォーム非表示化 |
| 新 Lookup 列 `SalesOwnerLookup`（`Id=7a2564c9-9b56-45b5-b54d-12b0f70dba95`） | （未存在） | 表示名 `商談所有者`、`Type=Lookup`、参照先 `社内担当者マスタ`（`{24d90dc1-b7fc-4513-82c4-04c568552245}`）の `Title`（担当者名）、`Indexed=TRUE`、任意入力 |
| 入力フォーム列順序（`formEdt.aspx`） | `工事区分` → `商談所有者`(旧) → `ヨミ管理` | `工事区分` → `商談所有者`(`SalesOwnerLookup`) → `ヨミ管理`（6 番目・同位置） |
| ビュー `すべてのアイテム` / `営業フェーズ別ボード` | `SalesOwner` を表示 | 同位置を `SalesOwnerLookup` へ置換。ボード書式 JSON（`CustomFormatter`）も `[$SalesOwnerLookup.lookupValue]` / `[!SalesOwnerLookup.DisplayName]` へ更新 |

### 3. ホーム画面「マスタ・関連資料」導線置換と公開

- 対象 Web パーツ: `SitePages/TopicHome.aspx` の Quick links Web パーツ `マスタ・関連資料`（`instanceId=33cd5f88-adbb-48ff-b9c9-6a6910bc2e24`）

| スロット | 変更前 | 変更後 |
|---|---|---|
| `items[0]`（先頭・同位置） | `設備メーカー仕様（物件設備一覧）`<br>`/sites/nojima-crm-sandbox/Lists/PropertyEquipment/AllItems.aspx`（icon: `settings`） | `社内担当者マスタ`<br>`https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/Lists/InternalStaffMaster/AllItems.aspx`（icon: `people`） |
| `items[1]`（2 番目） | `業者マスタ（協力業者一覧）`<br>`/sites/nojima-crm-sandbox/Lists/Vendors/AllItems.aspx` | 変更なし（不変） |

- SharePoint ページ編集 UI から変更・再発行を実施し、`TopicHome.aspx` バージョン `16.0` → `17.0`（`Level=1` 公開済、`CheckOutType=2` 未チェックアウト、`TimeLastModified=2026-12-26T03:18:01Z`）を確認した。

---

## 確認結果

1. **ホーム公開・導線確認**:
   - キャッシュ無効リロード後の `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` の DOM および `CanvasContent1` にて、`設備メーカー仕様（物件設備一覧）` / `PropertyEquipment` 導線の残存 0 件、同位置に `社内担当者マスタ` 導線が存在することを確認。
   - 公開済みホーム上の `社内担当者マスタ` カードをクリックし、`https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/Lists/InternalStaffMaster/AllItems.aspx` へ正常遷移することを確認。
2. **社内担当者マスタ確認**:
   - 一覧画面で 5 件の検証サンプルと全列（`担当者名`・`役割`・`有効`・`表示順`・`備考`）が表示されることを確認。
   - 新規登録画面（`/Lists/InternalStaffMaster/NewForm.aspx`）で `役割` の 5 選択肢（`物件所有者`・`営業担当`・`プランナー担当`・`デザイナー担当`・`ディレクター担当`）が複数選択できることを確認。
3. **商談作成画面プルダウン確認**:
   - `/Lists/Opportunities/NewForm.aspx` で `商談所有者` が旧テキスト欄の同位置（`工事区分` の直下）に Lookup プルダウンとして表示され、旧テキスト列が表示されないことを確認。
   - プルダウン展開で `社内担当者マスタ` の 5 名が選択候補として表示され、クリック選択できることを確認（テストレコードは保存せずキャンセルし既存件数 4 件を不変維持）。
4. **設備メーカー仕様リスト非削除・不変確認**:
   - `設備メーカー仕様`（`Id=86aabe3d-c38c-4cae-b3db-beb8e3e80077`、`/sites/nojima-crm-sandbox/Lists/PropertyEquipment/AllItems.aspx`）が HTTP `200`・`ItemCount=2134`・`HasUniqueRoleAssignments=false` で無傷であることを確認。
5. **主要 URL HTTP 200 疎通確認**:
   - `/sites/nojima-crm-sandbox` (`200`)
   - `/sites/nojima-crm-sandbox/SitePages/TopicHome.aspx` (`200`)
   - `/sites/nojima-crm-sandbox/Lists/InternalStaffMaster/AllItems.aspx` (`200`)
   - `/sites/nojima-crm-sandbox/Lists/Opportunities/view.aspx` (`200`)
   - `/sites/nojima-crm-sandbox/Lists/Opportunities/AllItems.aspx` (`200`)
   - `/sites/nojima-crm-sandbox/Lists/Opportunities/NewForm.aspx` (`200`)
   - `/sites/nojima-crm-sandbox/Lists/PropertyEquipment/AllItems.aspx` (`200`)
6. **再現スクリプト**:
   - 検証環境限定ガード付き・冪等スクリプトを [apply_internal_staff_master.js](../../tools/sandbox_setup/apply_internal_staff_master.js) として追加。

---

## 未解決リスク・後続対応事項

1. **Power Apps 顧客カルテ（商談登録画面 `Screen2`）の追随未実施**:
   - 現行の公開済み Power Apps 顧客カルテ `Screen2` は `DataField="SalesOwner"`（テキスト入力カード）を参照している。旧 `SalesOwner` 列を非破壊で残したため即時クラッシュは回避しているが、Power Apps 側から登録した商談所有者は新 Lookup 列 `SalesOwnerLookup` に自動反映されない。別タスクで Power Apps の `Screen2` を `SalesOwnerLookup` プルダウン（`InternalStaffMaster` 接続＋`IsActive = true` フィルタ）へ切り替える必要がある。
2. **Lookup プルダウンでの無効担当者（`IsActive=false`）自動除外**:
   - SharePoint 標準 Lookup 列はリスト内の全アイテムを候補表示する仕様のため、`有効=いいえ` の担当者を標準フォームのプルダウンから自動除外はできない（Power Apps フォームやビューでのフィルタが必要）。
3. **検証サンプル担当者の実データ差し替え**:
   - 現在 `社内担当者マスタ` に入っている 5 件は動作確認用の合成サンプル（`（検証サンプル）` 表記）である。運用確認時には実担当者へ差し替え・不要サンプル削除を行うこと。
4. **スキーマ正本 `provisioning/schema/lists.json` への同期**:
   - 本変更は検証環境先行実装のため、契約ハッシュ・テストフィクスチャ・ルックアップ整合仕様（`lookup_integrity_canonical_spec.md`）と連動する `lists.json` 本体の更新は別スキーマ PR で実施する（`provisioning/README.md` に差分を明記済み）。

---

## 証跡スクリーンショット（実顧客データ非含有）

- ホーム「マスタ・関連資料」変更前: [sandbox_home_master_before_20261226.png](screenshots/sandbox_home_master_before_20261226.png)
- ホーム「マスタ・関連資料」変更後（公開・リロード後）: [sandbox_home_master_after_20261226.png](screenshots/sandbox_home_master_after_20261226.png)
- 社内担当者マスタ 一覧（合成サンプル 5 件）: [sandbox_internal_staff_master_list_20261226.png](screenshots/sandbox_internal_staff_master_list_20261226.png)
- 社内担当者マスタ 新規作成画面（役割 5 選択肢）: [sandbox_internal_staff_master_newform_20261226.png](screenshots/sandbox_internal_staff_master_newform_20261226.png)
- 商談 新規作成画面（商談所有者 Lookup プルダウン展開）: [sandbox_opportunities_newform_owner_dropdown_20261226.png](screenshots/sandbox_opportunities_newform_owner_dropdown_20261226.png)
