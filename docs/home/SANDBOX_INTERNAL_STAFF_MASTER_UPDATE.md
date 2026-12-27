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
| `Roles` | 役割 | 選択肢・複数選択可 (`MultiChoice`) | 必須 | `物件所有者` / `営業担当` / `プランナー担当` / `デザイナー担当` / `ディレクター担当` / `コンシェルジュ担当`（2026-12-28 スキーマ正本・スクリプトへ追加、実機反映は別途実施。自由入力不可。兼務に対応し、Lookup 候補の重複を防止） |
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

### 4. Power Apps 商談登録画面（Screen2）の Lookup プルダウン化・公開（v76 → v77）

- 対象アプリ: `野島建設CRM_顧客カルテ_検証v01`（App ID: `10158858-4777-463e-9f0d-d21a582b28d3`、環境: `Default-6688ec74-1f29-4f33-b0d1-95b704a57218`、検証環境のみ）
- 公開バージョン: **バージョン 77（ライブ）**（保存・公開: `2026/12/26 12:59:58 JST`、直前公開版: `v76`〔`2026/12/26 6:48:37`〕、ロールバックはアプリ版履歴から `v76` 復元で可能）
- 公開版エクスポート YAML: [Screen2.published-v77-20261226.fx.yaml](../powerapps/screen2_salesowner_v77/Screen2.published-v77-20261226.fx.yaml)
- 実施した変更（`Screen2` のみ、別タスク Item #252 / `scrContractRegister` のロジック・契約統合へは非干渉）:
  - **データソース**: SharePoint `社内担当者マスタ`（`InternalStaffMaster`）を接続追加し、既存の `商談` データソースを最新化（`SalesOwner` → `商談所有者(旧テキスト)`、`SalesOwnerLookup` → `商談所有者` を認識）。
  - **旧テキストカード撤去**: `Form1` から旧 `商談所有者_DataCard1`（`DataField="SalesOwner"`）を削除し、`Form1.Updates` による旧 `SalesOwner` 列への参照・書込を廃止。
  - **新 Lookup カード設置**: `Form1` に SharePoint Lookup 列 `商談所有者`（`DataField="SalesOwnerLookup"`）のカード `商談所有者_DataCard2`（コンボボックス `DataCardValue30`）を配置。
  - **無効担当者の新規選択防止・候補設定**:
    - `DataCardValue30.Items`: `=SortByColumns(Filter(社内担当者マスタ, 有効 = true), "SortOrder", SortOrder.Ascending, "ID", SortOrder.Ascending)`
    - `DataCardValue30.DisplayFields`: `=["Title"]` / `SearchFields`: `=["Title"]`（Studio 右ペイン「フィールド > 編集」から `担当者名`/`Title` を再選択し、内部ルール `SearchItems` が最新 `Items` から再生成されていることを公開版 `.msapp` 展開で確認）
    - `DataCardValue30.DefaultSelectedItems`: `=If(IsBlank(ThisItem.商談所有者.Id), Blank(), LookUp(社内担当者マスタ, ID = ThisItem.商談所有者.Id))`
    - `DataCardValue30.SelectMultiple`: `=false`
    - `商談所有者_DataCard2.Update`: `=If(IsBlank(DataCardValue30.Selected.ID), Blank(), {Id: DataCardValue30.Selected.ID, Value: DataCardValue30.Selected.担当者名})`
  - **既存保存処理の維持**: `Button1.OnSelect` は無変更（`Patch(商談, Defaults(商談), Form1.Updates, {商談ID: _id, '顧客ID(文字列)': _code})` により `Form1.Updates` 経由で `SalesOwnerLookup` に `{Id, Value}` が正しく Patch される）。`scrContractRegister` は `商談` リフレッシュに伴う `Title` → `商談名` 表示名正規化のみで、契約ロジック変更は 0。

---

## 確認結果

1. **ホーム公開・導線確認**:
   - キャッシュ無効リロード後の `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` の DOM および `CanvasContent1` にて、`設備メーカー仕様（物件設備一覧）` / `PropertyEquipment` 導線の残存 0 件、同位置に `社内担当者マスタ` 導線が存在することを確認。
   - 公開済みホーム上の `社内担当者マスタ` カードをクリックし、`https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/Lists/InternalStaffMaster/AllItems.aspx` へ正常遷移することを確認。
2. **社内担当者マスタ確認**:
   - 一覧画面で 5 件の検証サンプルと全列（`担当者名`・`役割`・`有効`・`表示順`・`備考`）が表示されることを確認。
   - 新規登録画面（`/Lists/InternalStaffMaster/NewForm.aspx`）で `役割` の 5 選択肢（`物件所有者`・`営業担当`・`プランナー担当`・`デザイナー担当`・`ディレクター担当`）が複数選択できることを確認。
3. **SharePoint 商談作成画面プルダウン確認**:
   - `/Lists/Opportunities/NewForm.aspx` で `商談所有者` が旧テキスト欄の同位置（`工事区分` の直下）に Lookup プルダウンとして表示され、旧テキスト列が表示されないことを確認。
   - プルダウン展開で `社内担当者マスタ` の 5 名が選択候補として表示され、クリック選択できることを確認（テストレコードは保存せずキャンセルし既存件数 4 件を不変維持）。
4. **Power Apps 検証v01（v77）App Checker・公開版プレイヤー E2E 確認**:
   - **App Checker**: 数式エラー **0 件**（警告 15 件＝既存 `scrContractRegister` 14 件 + `DataCardValue30.SearchItems` の `Search` 委任警告 1 件、ランタイム 0、データソース 0）。
   - **候補表示・無効担当者除外**: 一時的に合成無効担当者（`ID=6`、`[合成試験] 無効担当者テスト`、`IsActive=false`、`SortOrder=5`）を登録した状態で公開版プレイヤー v77 の `Screen2` を開き、`商談所有者` プルダウンが有効な 5 名のみを `SortOrder` 昇順で表示し無効担当者が除外されること（`アイテム数: 5`）を確認。
   - **合成保存・SharePoint Lookup 書込検証**: 合成顧客 `TEST-CUST-0001`（`ID=1071`）を選択し、`商談名=[合成試験] 商談所有者Lookup検証`・`フェーズ=1.資料請求/問い合わせ`・`商談所有者=小川 美咲（検証サンプル）` で登録実行。SharePoint REST API にて作成行（`ID=19`、`OpportunityId=OP-0004`）が `SalesOwnerLookup={Id: 1, Title: "小川 美咲（検証サンプル）"}`・`SalesOwner=null`・`CustomerLookup.Id=1071`・`CustomerCode="TEST-CUST-0001"` で保存されたことを確認。
   - **合成テストデータ後片付け**: 検証完了後、一時作成した合成商談（`ID=19`）および合成無効担当者（`ID=6`）を削除（HTTP `200`）し、`商談` 全 4 件（`ID=9, 13, 14, 15`）・`社内担当者マスタ` 全 5 件（`ID=1..5`）へ原状復帰を確認。
5. **設備メーカー仕様リスト非削除・不変確認**:
   - `設備メーカー仕様`（`Id=86aabe3d-c38c-4cae-b3db-beb8e3e80077`、`/sites/nojima-crm-sandbox/Lists/PropertyEquipment/AllItems.aspx`）が HTTP `200`・`ItemCount=2134`・`HasUniqueRoleAssignments=false` で無傷であることを確認。
6. **主要 URL HTTP 200 疎通確認**:
   - `/sites/nojima-crm-sandbox` (`200`)
   - `/sites/nojima-crm-sandbox/SitePages/TopicHome.aspx` (`200`)
   - `/sites/nojima-crm-sandbox/Lists/InternalStaffMaster/AllItems.aspx` (`200`)
   - `/sites/nojima-crm-sandbox/Lists/Opportunities/view.aspx` (`200`)
   - `/sites/nojima-crm-sandbox/Lists/Opportunities/AllItems.aspx` (`200`)
   - `/sites/nojima-crm-sandbox/Lists/Opportunities/NewForm.aspx` (`200`)
   - `/sites/nojima-crm-sandbox/Lists/PropertyEquipment/AllItems.aspx` (`200`)
7. **再現スクリプト**:
   - 検証環境限定ガード付き・冪等スクリプトを [apply_internal_staff_master.js](../../tools/sandbox_setup/apply_internal_staff_master.js) として追加。

---

## 未解決リスク・後続対応事項

1. **Power Apps 顧客カルテ `Screen1` の商談一覧メタ表示（`lblDealMeta`）**:
   - 商談登録画面 `Screen2` の `SalesOwnerLookup` プルダウン化は **v77 で完了・公開済み**。一方、`Screen1` 側の商談一覧メタ行（`lblDealMeta`）は `商談` リフレッシュにより自動改称された旧テキスト列 `ThisItem.'商談所有者(旧テキスト)'` を参照したままのため、新 Lookup 列の担当者名を顧客カルテ一覧に表示するには別タスクで `Coalesce(ThisItem.商談所有者.Value, ThisItem.'商談所有者(旧テキスト)', "-")` への更新が必要。
2. **Power Apps `DataCardValue30.SearchItems` の委任警告（1 件）**:
   - SharePoint コネクタ仕様上、コンボボックス内検索 `Search(...)` および `Boolean` フィルタは非委任（アプリ上限 2,000 件）。`社内担当者マスタ` は数十名規模の社内マスタのため実運用上の支障はないが、将来 2,000 件を超える想定がある場合は再設計が必要。
3. **SharePoint 標準フォームでの無効担当者（`IsActive=false`）自動除外**:
   - Power Apps `Screen2` では `Filter(社内担当者マスタ, 有効 = true)` により無効担当者を除外済み。一方、SharePoint リスト標準の新規/編集フォームの Lookup 列はリスト内全件を候補表示する仕様のため、標準フォーム側では無効担当者を自動除外できない。
4. **検証サンプル担当者の実データ差し替え**:
   - 現在 `社内担当者マスタ` に入っている 5 件は動作確認用の合成サンプル（`（検証サンプル）` 表記）である。運用確認時には実担当者へ差し替え・不要サンプル削除を行うこと。
5. **スキーマ正本 `provisioning/schema/lists.json` への同期**:
   - `社内担当者マスタ`（`InternalStaffMaster`、役割 6 選択肢＝`コンシェルジュ担当` 含む）自体は 2026-12-28 に `provisioning/schema/lists.json`・`crm_contract.json`・`provision`・`schema_diff` へ同期済み（`tools/sandbox_setup/apply_internal_staff_master.js` も既存 `Roles` 列への不足選択肢追記を冪等化済み）。一方、`商談`（`Opportunities`）側の `SalesOwnerLookup` およびルックアップ整合仕様（`lookup_integrity_canonical_spec.md`）の同期は別スキーマ PR で実施する（`provisioning/README.md` に差分を明記済み）。

---

## 証跡スクリーンショット（実顧客データ非含有）

- ホーム「マスタ・関連資料」変更前: [sandbox_home_master_before_20261226.png](screenshots/sandbox_home_master_before_20261226.png)
- ホーム「マスタ・関連資料」変更後（公開・リロード後）: [sandbox_home_master_after_20261226.png](screenshots/sandbox_home_master_after_20261226.png)
- 社内担当者マスタ 一覧（合成サンプル 5 件）: [sandbox_internal_staff_master_list_20261226.png](screenshots/sandbox_internal_staff_master_list_20261226.png)
- 社内担当者マスタ 新規作成画面（役割 5 選択肢）: [sandbox_internal_staff_master_newform_20261226.png](screenshots/sandbox_internal_staff_master_newform_20261226.png)
- SharePoint 商談 新規作成画面（商談所有者 Lookup プルダウン展開）: [sandbox_opportunities_newform_owner_dropdown_20261226.png](screenshots/sandbox_opportunities_newform_owner_dropdown_20261226.png)
- Power Apps 検証v01（v77 公開版）Screen2 商談所有者プルダウン展開（合成顧客 `TEST-CUST-0001`・有効 5 名のみ表示・無効担当者除外確認）: [powerapps_screen2_salesowner_dropdown_20261226.png](screenshots/powerapps_screen2_salesowner_dropdown_20261226.png)
