# BuiltAgeBand flow09/flow10 solution パッケージ 取込・検証手順（サンドボックス専用）

> 2027-01-02更新: ETag条件付き単一列更新パッケージ（v1.0.0.3）生成済み・**本版は未インポート**。既存solutionとFlow09/10は実環境に存在し、PO決定で停止中。[1/5再開レビュー資料](built_age_band_restart_20270105.md)の承認/停止ゲートを本手順より優先する。
> 成果物: `dist/flows/NojimaBuiltAgeBandRemediation_1_0_0_3.zip`（unmanaged solution `NojimaBuiltAgeBandRemediation` v1.0.0.3）
> 生成: `python -X utf8 tools/powerapps/built_age_band_package.py --build`（決定的。同入力なら同一 zip）
> 前提 runbook: [built_age_band_flow_remediation_runbook.md](built_age_band_flow_remediation_runbook.md)（Phase 0〜3・PO ゲート B1〜B3 は本手順より先）

## 1. パッケージ内容と保証

| 項目 | 内容 |
|---|---|
| フロー | `CRM自動連携_09_物件築年帯自動振り分け（安全版）` (`a7c1d2e3-0901-4b5a-9c11-6f0a5d3e0901`) / `CRM自動連携_10_物件築年帯年次更新（差分限定・安全版）` (`a7c1d2e3-1001-4b5a-9c11-6f0a5d3e1001`)。本リポジトリの修正版JSONから生成 |
| 初期状態 | 両フロー **Draft（Off）**を指定（`customizations.xml` の `StateCode=0`）。既存環境への取込時挙動は管理者が事前確認し、取込直後の再読取でもOffを照合 |
| 接続 | 接続参照 2 つ（`nojima_sharedsharepointonline_builtageband` / `nojima_sharedoffice365_builtageband`）。接続 ID は埋め込まず、取込時に管理者がサンドボックス用接続を割当 |
| バインド | SharePoint dataset = `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` のみ、table = 既存「物件」リスト GUID `274d16a4-25c7-426c-9df6-236f291cb48e` のみ。リスト/列は作成・変更しない（PostItem/DeleteItem 無し） |
| 既定パラメータ | `dryRun=true` / `allowLegacyValueMigration=false` / `maxUpdatesPerRun=50` |
| OPC Part URI（v1.0.0.1で是正、本版も維持） | ZIP 内パーツ名・`customizations.xml` の `<JsonFileName>` は ASCII のみ（`Workflows/flow09_property_built_age_band_sync-A7C1D2E3-0901-4B5A-9C11-6F0A5D3E0901.json` / `Workflows/flow10_property_built_age_band_annual_sweep-A7C1D2E3-1001-4B5A-9C11-6F0A5D3E1001.json`）。日本語表示名は `<Workflow Name>`・`<LocalizedName>` で保持 |
| バージョン | `1.0.0.3`（初回レビュー版v1.0.0.2からETagスキップ診断・説明修正を追加。同じversionでの内容差替えはしない） |
| SSOT | `provisioning/schema/lists.json`（8 区分）は不変。ビルダーは読取のみ |

制約（正直な注記）:
- 環境変数（`nojima_BuiltAgeBand*`）は**未バインド**。パラメータ切替は §4 の「Off のまま定義編集」で行う。
- 本 zip はオフライン構造検証（Python verifier + .NET `System.IO.Packaging.Package` + `pac solution unpack`/`pack` ラウンドトリップ）を通過済み。**Power Platform への実インポート検証は未実施**（実機操作は本 PR スコープ外）。
- **環境・権限上の未確定事項（要管理者確認）**:
  - Power Automate 上で見える環境は `野島建設株式会社 友道事務所 (default)`（`Default-6688ec74-1f29-4f33-b0d1-95b704a57218`）1 件のみで、テナント共通の Default 環境である（SharePoint 側は `nojima-crm-sandbox` に固定バインドされるが、Power Platform 環境自体は独立 Sandbox ではない）。
  - 現行アカウントでは Power Platform 管理センターの環境一覧が 0 件となり、Power Automate UI 上でも「1 つ以上のコマンドに対して現在の特権が不十分」警告が表示される。再インポート（または旧 v1.0.0.0 の削除・上書き）を実行する前に、テナント管理者または Dataverse System Customizer / System Administrator 権限の有無を確認すること。

## 2. 取込前チェック（リポジトリ側・オフライン）

```powershell
python -X utf8 tools/powerapps/built_age_band_package.py --verify-deployment dist/flows/NojimaBuiltAgeBandRemediation_1_0_0_3.zip
python -X utf8 tools/powerapps/tests/test_built_age_band_package.py
python -X utf8 tools/powerapps/built_age_band_sync.py
python -I tools/ci/run_all_tests.py
```
`OK: NojimaBuiltAgeBandRemediation_1_0_0_3.zip passes BuiltAgeBand package checks` が出ること。

配備前は必ず`--verify-deployment`を使用する。旧v1.0.0.1（PatchItem）とv1.0.0.2（初回レビュー時点）は履歴保持のみ・配備禁止。[配備対象一覧](../../dist/flows/BUILT_AGE_BAND_DEPLOYMENT.md)に記載する最新ZIPだけを明示選択し、旧ZIPの改名や同version別内容では検証を通過できないことを確認する。`--verify`はPAC roundtripの構造検証用。

## 3. 取込手順（管理者・個別PO承認後のみ。実行当日の旧3本と09/10のOff・進行中run停止を確認する）

1. 正しい環境・権限か確認: <https://make.powerautomate.com> 右上の環境が `Default-6688ec74-1f29-4f33-b0d1-95b704a57218`（`野島建設株式会社 友道事務所 (default)`）であり、実行アカウントがソリューション取込・更新に必要な Dataverse 権限（System Customizer / System Administrator 相当）を持つことを確認する。本番 SharePoint サイトや実顧客データ接続には**割当しない**。
2. 対象 zip が `NojimaBuiltAgeBandRemediation_1_0_0_3.zip` であること・SHA-256を確認。既存unmanaged solution `NojimaBuiltAgeBandRemediation`の同一component更新として管理者が照合する。既存solution削除、別名コピー、二重取込は行わない。対応関係が不明なら停止。
3. 左メニュー「ソリューション」→「ソリューションのインポート」→ 上記 v1.0.0.3 zip を選択 → 次へ。
4. 接続参照の割当画面: SharePointとOffice 365 Outlookの既存承認済み接続との一致を確認。接続新規作成、所有者/権限変更が必要なら別承認まで停止する。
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
