# Power Apps「野島建設CRM_顧客カルテ_検証v01」設備メーカー仕様（メーカー／仕入先分離）

対象アプリ: `野島建設CRM_顧客カルテ_検証v01`（App ID: `10158858-4777-463e-9f0d-d21a582b28d3` / 対象画面: `scrPropertyDetail`）  
対象 SharePoint サイト: `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`（検証環境のみ）  
対象リスト: `設備メーカー仕様`（内部名 `PropertyEquipment`）、`業者マスタ`（内部名 `Vendors`）

## 1. オーナー確定ルール

| 項目 | 定義 | 例 | SharePoint 列 |
|---|---|---|---|
| **メーカー（製造元）** | 設備の製品製造元 | タカラスタンダード、TOTO、LIXIL、パナソニック等 | `Manufacturer`（表示名: `メーカー`） |
| **仕入先（販売/仕入業者）** | 設備の販売・仕入業者 | (株)アリタ、ヤマイチ等 | `Vendor`（Lookup → `Vendors.VendorId`、表示名: `メーカーマスタ`）および `VendorCode`（表示名: `業者ID(文字列)`） |

- 販売・仕入業者名を `Manufacturer`（メーカー欄）に入れない。
- 仕様・型番等の記載から製造元メーカーを確定できない場合は、推測で埋めず空欄のまま維持する。
- SharePoint 既存列 `Vendor` の表示名 `メーカーマスタ` は Power Apps バインディング互換のため変更しないが、アプリ UI（ラベル・選択候補・一覧カード・保存内容プレビュー）では「仕入先」として明確に分離表記する。

## 2. 現行アプリで発生していた混同原因

1. **`colMakerOptions` の自動取り込み（`scrPropertyDetail.OnVisible`）**: 選択物件の既存レコードの `ThisRecord.メーカー` を無条件でメーカー候補ドロップダウンへ追加していたため、誤って `メーカー` に入っていた `(株)アリタ` 等がメーカー選択肢として表示されていた。
2. **ラベル・プレースホルダの混同**:
   - フォームラベル `lblEquipVendor` が「仕入先・メーカーマスタ（既存有効Vendor・任意）」
   - 未選択項目が「（仕入先・マスタ未選択）」
   - 一覧カード `lblEquipVendorLine` が「仕入先/マスタ: ...」
   - フォームラベル `lblEquipMaker` に「製造元」の明示がない
3. **保存内容プレビューの不足（`lblEquipPreview`）**: メーカーのみを表示し、選択中の「仕入先」が表示されていなかった。
4. **保存時バリデーションの不足（`btnEquipSave.OnSelect`）**: 手入力等で仕入先業者名を `メーカー` 欄へ保存する操作を検知・抑止していなかった。

## 3. 修正仕様（`scrPropertyDetail`）

- **`OnVisible`**:
  - `colMakerOptions` は固定の標準製造元メーカー候補（`（未選択）`, `LIXIL`, `TOTO`, `パナソニック`, `タカラスタンダード`, `クリナップ`, `トクラス`, `ダイキン`, `三菱電機`, `コロナ`, `日立`, `ノーリツ`, `リンナイ`, `YKK AP`, `三協アルミ`, `ニチハ`, `ケイミュー`, `ダイケン`, `ウッドワン`, `永大産業`, `サンゲツ` 等 ＋ `その他（手入力）`）のみとし、既存レコードの `ThisRecord.メーカー` を自動混入しない。
  - `colEquipVendorOptions` の先頭未選択項目を `（仕入先未選択）` へ統一する。
- **フォームラベル・ヒント**:
  - `lblEquipMaker`: `メーカー（製造元：タカラ・TOTO・LIXIL等・任意）`
  - `txtEquipMakerOther.HintText`: `製造元メーカー名を手入力（例：タカラスタンダード・TOTO ※仕入先は下欄）`
  - `lblEquipVendor`: `仕入先（販売/仕入業者：アリタ・ヤマイチ等・任意）`
  - `txtEquipVendorSearch.HintText`: `仕入先名・業者IDで絞り込み（例：アリタ / ヤマイチ / V0001）`
- **仕入先候補絞り込み（`ddEquipVendor.Items`）**:
  - 大文字小文字を区別しない絞り込み（`Lower`）で `DisplayLabel` / `VendorName` / `VendorId` を検索し、先頭の `（仕入先未選択）` を常に残す。
- **一覧カード（`galPropEquipment`）**:
  - `lblEquipMakerLine`: `メーカー（製造元）: ...`
  - `lblEquipVendorLine`: `仕入先: ... ｜ 工事: ...`（`VendorRecId` に加え `VendorId` からのフォールバック解決を行う）
- **保存内容プレビュー（`lblEquipPreview`）**:
  - `メーカー（製造元）` と `仕入先`（業者名・業者ID）の両方を並記表示する。
- **保存バリデーション・Patch（`btnEquipSave.OnSelect`）**:
  - 解決後のメーカー文字列が `colActiveVendors` 内の仕入先業者名（`VendorRole <> "設備メーカー"`）または選択中の仕入先名と一致する場合はエラー表示し、誤登録を防止する。
  - `メーカー` に製造元、`メーカーマスタ`（Lookup）と `'業者ID(文字列)'` に仕入先を同時に保存し、未選択時は `Blank()` / `""` で整合させる。

## 4. 静的検証

`pac canvas download --name "野島建設CRM_顧客カルテ_検証v01" --extract-to-directory <dir>` で取得した `Src/scrPropertyDetail.pa.yaml` に対し、以下を実行して 0 件違反を確認する。

```powershell
python tools/powerapps/equipment_spec_check.py <dir>\Src\scrPropertyDetail.pa.yaml
```
