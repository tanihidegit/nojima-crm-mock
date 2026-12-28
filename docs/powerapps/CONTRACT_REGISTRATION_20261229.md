# Power Apps 契約登録・閲覧・編集機能 拡張レポート（2026-12-29）

## 対象アプリ・SharePoint リスト

- **アプリ**: `野島建設CRM_顧客カルテ_検証v01`（App ID: `10158858-4777-463e-9f0d-d21a582b28d3`）
- **アプリ URL**: https://apps.powerapps.com/play/e/default-6688ec74-1f29-4f33-b0d1-95b704a57218/a/10158858-4777-463e-9f0d-d21a582b28d3
- **SharePoint サイト**: https://nojimak.sharepoint.com/sites/nojima-crm-sandbox
- **対象リスト**: `契約`（`Lists/List4`）— 既存スキーマを維持（`税込金額` および `顧客ID`/`顧客参照`・`商談ID`/`商談参照`・`物件ID`/`物件参照` を使用し、列追加は行わない）

## 実装内容（既存 `scrContractRegister` の拡張）

1. **上部ナビへの「契約登録」ボタン追加（`Screen1`）**
   - `btnOpenContractNav`（Text: `"契約登録"`, Fill: `RGBA(15, 118, 110, 1)`, X=770, W=86, H=36）を `商談登録` と `物件登録` の間に追加。
   - 既存ヘッダーのボタン位置・サイズを再配置し、全8ボタンが1行に重なりなく収まるよう調整。モーダル表示時は `Visible: =!varShowPropModal && !varShowPetModal` で非表示。
   - 押下時は `varContractFormMode = "new"`、新規 `ClientRequestId`（GUID）発行、`varContractInitCustomer = galCustomers.Selected` を設定して `scrContractRegister` へ遷移。

2. **ContractId 自動採番を `CT-0001` 形式（4桁ゼロ埋め）へ修正（`scrContractRegister`）**
   - `Button4.OnSelect`（第2段階確定 Patch）および `btnCtRecoverPending.OnSelect`（Pending 確定回復 Patch）の採番式を `"CT-" & Text(_fresh.ID, "0000")` に更新（SharePoint 自動連番 ID + `ClientRequestId` 冪等キー + ETag/バージョン比較ガードを維持）。
   - 冪等回復・再照会（`Button4`, `btnCtRequery`, `btnCtRecoverPending`）では 4桁ゼロ埋め `CT-0001` 形式および旧 `CT-<ID>` 形式の両方を完了済みとして認識。

3. **顧客カルテからの自動プリセット連携（`scrContractRegister`）**
   - `DataCardValue14`（顧客参照）・`DataCardValue21`（商談参照）・`DataCardValue28`（物件参照）の `DefaultSelectedItems` に `varContractInitCustomer` / `varContractInitOpp` / `varContractInitProp` からの初期選択を追加（既存 Classic ComboBox の `SearchItems` ルールは一切破壊せず維持）。
   - 顧客カルテ（上部ナビ「契約登録」または契約一覧タブ「＋ 契約を追加」）から開いた際に、閲覧中の顧客（例: `C1032 ｜ 銭谷 嘉晃`）が自動的にプリセットされ、`顧客ID` ミラー欄・右パネルへ即時反映される。

4. **顧客カルテの契約一覧タブからの閲覧・編集対応（`Screen1` + `scrContractRegister`）**
   - `galContracts` の操作ボタン `btnContractRowOpen` を `"閲覧・編集"` へ変更し、`varContractFormMode = "edit"`・`varSelectedContract = ThisItem`・各親参照の解決（Lookup 優先＋文字列 ID フォールバック）を設定して `scrContractRegister` を開く。
   - `Form3.DefaultMode = If(varContractFormMode = "edit", FormMode.Edit, FormMode.New)`、`Form3.Item = If(varContractFormMode = "edit", Coalesce(varSavedContract, varSelectedContract), Blank())` を設定。
   - `scrContractRegister.OnVisible` で対象レコードを再取得のうえ `EditForm(Form3); ResetForm(Form3)` を実行し、`Form3.DefaultMode` と組み合わせて既存値（タイトル・契約日・契約状態・税込金額・顧客/商談/物件参照）をフォームへ復元。
   - `Button4` は編集モード時にラベルを `"契約を更新（<ContractId>）"` に切り替え、バージョン競合チェック・親整合性検証を行ったうえで対象レコードを更新（`ContractId` / `ClientRequestId` / `採番回復状態` は不変）。
   - 商談参照・物件参照は未選択でも保存・更新可能とし、選択時は顧客整合性チェックおよび Lookup＋文字列 ID の同時同期を行う。

## 公開・検証結果

- **App Checker**: 数式エラー **0件**（警告 18件は既存の委任警告のみ）、`BindingErrorCount: 0`、`ParserErrorCount: 0`。
- **公開**: Power Apps Studio より公開済み（オーナー一任）。公開版ソースを `pac canvas download` で取得し以下に保存:
  - `docs/powerapps/contract_v1/Screen1.published-20261229.fx.yaml`
  - `docs/powerapps/contract_v1/scrContractRegister.published-20261229.fx.yaml`
- **実機プレイヤー E2E 検証（公開版）**:
  1. 上部ナビ「契約登録」ボタン表示・レイアウト確認: **PASS**
  2. `C1032 ｜ 銭谷 嘉晃` 選択状態で「契約登録」を押下 → `顧客参照` / `顧客ID` / 右パネルに自動プリセット: **PASS**
  3. 契約状態（`起案中` / `契約済` / `取消`）・物件参照（`B0032 ｜ 銭谷 嘉晃様邸`）ドロップダウン候補表示: **PASS**
  4. 新規契約保存 → 4桁ゼロ埋め **`CT-0016`**（ID:16, Ver:2.0, `Completed`, Lookup・文字列ID同期）作成確認: **PASS**
  5. 顧客カルテ「契約一覧（1件）」タブに `CT-0016` と「閲覧・編集」ボタン表示: **PASS**
  6. 「閲覧・編集」クリック → タイトル・契約状態・税込金額・顧客参照・物件参照がフォームに復元され「契約を更新（CT-0016）」で更新（`起案中`→`契約済`, `¥1,500,000`→`¥2,000,000`, Ver:3.0）および再オープン時の反映確認: **PASS**
  7. 検証用テストレコード（ID:16 / `CT-0016`）は SharePoint `契約` リストから削除済み（残件 0 件）。
