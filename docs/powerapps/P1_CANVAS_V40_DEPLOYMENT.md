# P1 Canvas 実装・公開記録（検証v01 バージョン40）

> 対象は検証環境のみ（SharePoint `nojima-crm-sandbox` / Power Apps「野島建設CRM_顧客カルテ_検証v01」、App ID `10158858-4777-463e-9f0d-d21a582b28d3`）。実本番は対象外。PR #294 の設計に対する Canvas 側の実装記録で、本 PR は docs のみ。

## 公開情報

| 項目 | 値 |
|---|---|
| 公開版 | バージョン 40（ライブ） |
| 保存 / 公開 | 2026-12-22 15:32:12 保存、15:34:01 公開（JST） |
| 直前の公開版 | バージョン 38（2026-12-22 10:03:30） |
| 土台 | v38 + 未公開ドラフト（旧v39）。旧v39 はデータソース更新のみ（下記） |

### 旧 v39（14:45 保存の未公開ドラフト）の内容
- 商談データソースに `CustomerCode`（表示名「顧客ID(文字列)」）が追加され、`OpportunityId` が必須になった。
- 顧客V1 の `CustomerStatus` に既定値「見込み」が反映された。
- Power Fx 変更は `NextActionNote` の表示名参照のみ。scrPropertyDetail / scrVendorRegister / App は v38 と差分 0（設備・業者変更なし）。

## v38 → v40 の Canvas 変更（P1 のみ）

差分全文: [`p1_export_v40/p1_canvas_v38_to_published.patch`](p1_export_v40/p1_canvas_v38_to_published.patch)。公開版エクスポート: `p1_export_v40/Screen{1,2,3}.fx.yaml`。

### Screen1
- アプリ設定「データ行の制限」: 500 → **2000**。
- `galCustomers.Items`（検索の上限安全策）:
  ```
  FirstN(SortByColumns(Filter('顧客V1(検証用)', IsBlank(Trim(txtCustomerSearch.Text)) || StartsWith(顧客ID, Trim(txtCustomerSearch.Text)) || StartsWith(タイトル, Trim(txtCustomerSearch.Text))), "CustomerId", SortOrder.Ascending), 2000)
  ```
- `btnPropModalSave.DisplayMode`（物件の Lookup/Code ガード。顧客IDが解決できなければ保存不可）:
  ```
  If(varPropSaving || IsBlank(LookUp('顧客V1(検証用)', ID = galCustomers.Selected.ID).顧客ID), DisplayMode.Disabled, DisplayMode.Edit)
  ```

### Screen2（`Button1.OnSelect`）
顧客必須、商談名必須、`OP-NNNN` 自動採番（既存 `OP-` の最大値 + 1）、`CustomerCode` を顧客IDで自動ミラー、`SubmitForm` を `Patch(商談, Defaults(商談), Form1.Updates, {商談ID: _id, '顧客ID(文字列)': _code})` に置換。解決不能・失敗時は登録しない。全文は `Screen2.fx.yaml` 参照。

### Screen3
- `ComboBox1_1.DefaultSelectedItems`: `If(Form2.Mode = FormMode.New, Table({Value: "見込み"}), If(IsBlank(ThisItem.CustomerStatus), Table(), Table(ThisItem.CustomerStatus)))`
- `RegisteredOn`: 既存の `DefaultDate: =If(Form2.Mode = FormMode.New, Today(), Parent.Default)` を確認（変更なし）。顧客ID採番も既存の `C` + 最大値 + 1（変更なし）。

## 検証結果（検証データのみ）

| 確認 | 結果 |
|---|---|
| 新規商談（Play） | `OP-0003`（SharePoint ID 14）。顧客 Lookup = 顧客 `C1032`（ID 38）、`CustomerCode = C1032`、タイトル「P1検証商談」。既存 `OP-0001/0002` は未変更（CustomerCode は null のまま） |
| 新規顧客（公開版Play） | `C2062`（SharePoint ID 1069）。`CustomerStatus = 見込み`、`RegisteredOn = 2026-12-22`（JST 0時）、名称「【検証】P1テスト顧客」。顧客一覧は 1027 → 1028 件、`C2062` 検索で 1 件表示 |
| 既存連鎖 | `C2061 → B1056 → OP-0002 → W99001 → AS-9001`: 物件B1056 は顧客C2061、AS-9001 は C2061 / B1056 / W99001 を保持 |
| 設備・業者 | scrPropertyDetail / scrVendorRegister / App は v38 と差分 0 |
| App Checker | エラー 0、警告 5（すべて委任警告: 新規 Screen2 `Button1.OnSelect` 1、既存 scrMasterSettings 4） |

検証データ（残置、削除していない）: 商談 `OP-0003`、顧客 `C2062`。いずれも「検証」表記で識別可能。

## 既知の残課題（P2・構造）
1. `WorkHistory` に `OpportunityCode` 列が存在しないため、工事→商談リンク（W99001 ↔ 商談）は未検証。推測での列追加・データ補完はしていない。SSOT（`lists.json`）の `Opportunity` Lookup / `OpportunityCode` と実機の差分として P2 で扱う。
2. Screen3 の新規顧客フォームに `Title`（タイトル）カードがなく、新規顧客は一覧カードの氏名表示が空になる（`NameNormalized` のみ入力される）。既存挙動で、本 PR では変更しない。
3. Screen2 の採番は非委任の `Max/Filter`（商談は小規模前提）。同時登録の一意性は SharePoint 側一意制約の追加後に再評価する（並列409試験は未実施）。

## ロールバック手順
1. Power Apps → アプリ → 検証v01 → バージョン → 「バージョン 38」の「…」→ 復元。
2. 復元で作成された最新版を公開。
3. SharePoint の列定義・既存データは変更していないため戻し不要。検証データ `OP-0003` / `C2062` は必要なら手動で削除（本作業では削除しない）。
4. バックアップ: v38 の `.msapp` を作業環境に保持（`pac canvas download --name 野島建設CRM_顧客カルテ_検証v01 --file-name v38.msapp`、バージョン復元前なら現行公開版がそのまま v40）。

## Git 化の再現手順
```
pac canvas download --name "野島建設CRM_顧客カルテ_検証v01" --file-name x.msapp
pac canvas unpack --msapp x.msapp --sources out
```
`out/Src/Screen{1,2,3}.fx.yaml` を `docs/powerapps/p1_export_v40/` と比較する。
