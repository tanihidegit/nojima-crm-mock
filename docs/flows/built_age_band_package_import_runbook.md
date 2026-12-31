# BuiltAgeBand flow09/flow10 solution パッケージ 取込・検証手順（サンドボックス専用）

> 状態: OPC 準拠修正済みパッケージ（v1.0.0.1）生成済み・**未インポート**（実機/テナント/SharePoint データは一切変更していない）。
> 成果物: `dist/flows/NojimaBuiltAgeBandRemediation_1_0_0_1.zip`（unmanaged solution `NojimaBuiltAgeBandRemediation` v1.0.0.1）
> 生成: `python -X utf8 tools/powerapps/built_age_band_package.py --build`（決定的。同入力なら同一 zip）
> 前提 runbook: [built_age_band_flow_remediation_runbook.md](built_age_band_flow_remediation_runbook.md)（Phase 0〜3・PO ゲート B1〜B3 は本手順より先）

## 1. パッケージ内容と保証

| 項目 | 内容 |
|---|---|
| フロー | `CRM自動連携_09_物件築年帯自動振り分け（安全版）` (`a7c1d2e3-0901-4b5a-9c11-6f0a5d3e0901`) / `CRM自動連携_10_物件築年帯年次更新（差分限定・安全版）` (`a7c1d2e3-1001-4b5a-9c11-6f0a5d3e1001`)（PR #360 の flow09/flow10 を無改変で転記） |
| 初期状態 | 両フロー **Draft（Off）**（`customizations.xml` の `StateCode=0`）。取込で自動 ON にならない |
| 接続 | 接続参照 2 つ（`nojima_sharedsharepointonline_builtageband` / `nojima_sharedoffice365_builtageband`）。接続 ID は埋め込まず、取込時に管理者がサンドボックス用接続を割当 |
| バインド | SharePoint dataset = `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` のみ、table = 既存「物件」リスト GUID `274d16a4-25c7-426c-9df6-236f291cb48e` のみ。リスト/列は作成・変更しない（PostItem/DeleteItem 無し） |
| 既定パラメータ | `dryRun=true` / `allowLegacyValueMigration=false` / `maxUpdatesPerRun=50` |
| OPC Part URI（v1.0.0.1 是正） | ZIP 内パーツ名・`customizations.xml` の `<JsonFileName>` は ASCII のみ（`Workflows/flow09_property_built_age_band_sync-A7C1D2E3-0901-4B5A-9C11-6F0A5D3E0901.json` / `Workflows/flow10_property_built_age_band_annual_sweep-A7C1D2E3-1001-4B5A-9C11-6F0A5D3E1001.json`）。日本語表示名は `<Workflow Name>`・`<LocalizedName>` で保持 |
| バージョン | `1.0.0.1`（旧 v1.0.0.0 `fa23792` の非 ASCII Part URI 失敗からの上書き更新・誤選択防止のため版上げ） |
| SSOT | `provisioning/schema/lists.json`（8 区分）は不変。ビルダーは読取のみ |

制約（正直な注記）:
- 環境変数（`nojima_BuiltAgeBand*`）は**未バインド**。パラメータ切替は §4 の「Off のまま定義編集」で行う。
- 本 zip はオフライン構造検証（Python verifier + .NET `System.IO.Packaging.Package` + `pac solution unpack`/`pack` ラウンドトリップ）を通過済み。**Power Platform への実インポート検証は未実施**（実機操作は本 PR スコープ外）。
- **環境・権限上の未確定事項（要管理者確認）**:
  - Power Automate 上で見える環境は `野島建設株式会社 友道事務所 (default)`（`Default-6688ec74-1f29-4f33-b0d1-95b704a57218`）1 件のみで、テナント共通の Default 環境である（SharePoint 側は `nojima-crm-sandbox` に固定バインドされるが、Power Platform 環境自体は独立 Sandbox ではない）。
  - 現行アカウントでは Power Platform 管理センターの環境一覧が 0 件となり、Power Automate UI 上でも「1 つ以上のコマンドに対して現在の特権が不十分」警告が表示される。再インポート（または旧 v1.0.0.0 の削除・上書き）を実行する前に、テナント管理者または Dataverse System Customizer / System Administrator 権限の有無を確認すること。

## 2. 取込前チェック（リポジトリ側・オフライン）

```powershell
python -X utf8 tools/powerapps/built_age_band_package.py --verify dist/flows/NojimaBuiltAgeBandRemediation_1_0_0_1.zip
python -X utf8 tools/powerapps/tests/test_built_age_band_package.py
python -X utf8 tools/powerapps/built_age_band_sync.py
python -I tools/ci/run_all_tests.py
```
`OK: NojimaBuiltAgeBandRemediation_1_0_0_1.zip passes BuiltAgeBand package checks` が出ること。

## 3. 取込手順（管理者・PO 承認後のみ。**2027-01-01 00:05 JST 前に runbook Phase 0（既存 3 フロー OFF）を完了済みであること**）

1. 正しい環境・権限か確認: <https://make.powerautomate.com> 右上の環境が `Default-6688ec74-1f29-4f33-b0d1-95b704a57218`（`野島建設株式会社 友道事務所 (default)`）であり、実行アカウントがソリューション取込・更新に必要な Dataverse 権限（System Customizer / System Administrator 相当）を持つことを確認する。本番 SharePoint サイトや実顧客データ接続には**割当しない**。
2. 対象 zip が `NojimaBuiltAgeBandRemediation_1_0_0_1.zip` であること・SHA-256 を確認する（旧 v1.0.0.0 zip の誤選択防止）。既存の unmanaged ソリューション `NojimaBuiltAgeBandRemediation` v1.0.0.0（Flow 09 失敗・Flow 10 存在/OFF）がある場合は、管理者が削除してから新規取込するか、v1.0.0.1 を上書きインポートして Flow 09 (`a7c1d2e3-0901-4b5a-9c11-6f0a5d3e0901`) が正常登録されることを確認する。
3. 左メニュー「ソリューション」→「ソリューションのインポート」→ 上記 v1.0.0.1 zip を選択 → 次へ。
4. 接続参照の割当画面: SharePoint と Office 365 Outlook それぞれに、**サンドボックス用に作成した接続**を選ぶ（新規作成可）。SharePoint 接続のアカウントは `nojima-crm-sandbox` へのアクセス権を持つこと。
5. 「インポート」。完了後、ソリューション履歴で Flow 09 / Flow 10 ともにエラーが無いこと、およびソリューション内の 2 フローの状態が **オフ** であることを確認。**オンにしない**。
6. 既存 `物件` リストへのバインド確認: 各フローを編集（デザイナー）→ トリガー/アクションのサイト URL がサンドボックス、リストが「物件」であること、接続に警告がないこと。保存のみ（有効化しない）。

## 4. 取込後の検証（すべて Off のまま）

| 確認 | 期待 |
|---|---|
| フロー状態 | flow09 / flow10 とも **オフ** |
| 既存フロー | `物件 築年帯自動振り分け`・`物件 築年帯年次更新` は Phase 0 で OFF、`物件_築年帯自動設定` は OFF のまま |
| 実行履歴 | 取込・保存後も新フローの実行 0 件 |
| SharePoint | `物件` の `Modified` が取込前後で変化しない（取込は SharePoint を書かない） |
| パラメータ | デザイナーで dryRun=true, allowLegacyValueMigration=false（flow10 は maxUpdatesPerRun=50）|

パラメータ切替が必要な場合: フローを Off のまま定義/パラメータの既定値を編集→保存→検証後、必ず既定の安全値へ戻す。

## 5. ここから先（本手順の対象外・個別承認）

PO ゲート B1〜B3 確定 → runbook Phase 2（1 件 dryRun）→ Phase 3。**フローの有効化・dryRun=false 化はこの手順では行わない。**

## 6. ロールバック

ソリューション一覧から `NojimaBuiltAgeBandRemediation` を削除（Off のため SharePoint データへの影響なし）。既存 3 フローの OFF 状態は runbook に従い維持。
