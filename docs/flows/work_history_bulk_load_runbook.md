# 工事履歴 一括投入手順書（物件リストから生成）

対象: 物件リスト（Properties）から `WorkHistory`（工事履歴）へ過去工事を一括投入する手順。
生成・検証ツールはオフラインのみ。実投入は `work_history_graph_import`（手順 5-A、既定ドライラン）か Power Automate（手順 5-B）で行う。

## 1. 前提

- SharePoint の `WorkHistory` は現状ほぼ空（1 件）。物件リスト（約 1,027 件）が元データ。
- `provisioning/schema/lists.json` の `WorkHistory` が正本。
- 生成ルール（`tools/crm_intake/work_history_from_properties.py`）:
  - `WorkId` は `W`+5桁。`--existing` の最大値の続きから採番。
  - `CompletedOn` は `BuiltYear-01-01`（年精度のみ）、`StartDate` はその 6 か月前。BuiltYear が無い行は `WorkStatus=着工`・日付空。
  - `WorkType` は BuildingType から推定（戸建/マンション/アパート/店舗/事務所/工場・倉庫=新築、その他=その他）。`Source=過去取込`。`AssignedTo` は空。
  - 既に `--existing` の `PropertyCode` に存在する物件はスキップ（再実行安全）。

## 2. 手順

1. リポジトリに SharePoint の全件エクスポートツールは無い（`tools/sandbox_client` は作成専用で一覧取得不可）。ブラウザで手動エクスポートする: 各リスト → コマンドバー「エクスポート」→「CSVにエクスポート」（または Excel にエクスポート→ CSV UTF-8 保存）。列は内部名（`PropertyId` `Customer` 等）の見出しであることを確認し、表示名の場合は 1 行目を内部名に直す。1,027 件が全て含まれるか（ビューのしきい値 5,000 未満・フィルタ無し）を件数で確認する。
   `Properties` と `WorkHistory`（現状の 1 件）を CSV エクスポートする（`properties.csv` / `work_history_existing.csv`）。
2. 生成:
   ```
   python -m tools.crm_intake.work_history_from_properties --properties properties.csv --existing work_history_existing.csv --out work_history_import.csv
   ```
3. 検証＋分割（ドライラン。エラーが 1 件でもあれば終了コード 1、バッチは出力されない）:
   ```
   python -m tools.crm_intake.work_history_bulk_loader --csv work_history_import.csv --properties properties.csv --existing work_history_existing.csv --report report.json
   ```
   エラー無しなら `--out-dir batches/ --batch-size 200` を付けて `work_history_batch_001.csv …` を出力する。
4. 検証項目: 列名がスキーマに一致 / 必須欠落 / Choice 値 / 日付形式 `YYYY-MM-DD` と着工≦完成 / `WorkId` 形式・重複・既存衝突 / `Customer`=`CustomerCode`、`Property`=`PropertyCode` / `PropertyCode` が Properties に存在 / 物件ごと 1 件 / 引き渡しは `CompletedOn` 必須。診断は行番号・列名・業務IDのみで値を出さない。
5-A. Graph API 経由（`tools/crm_intake/work_history_graph_import.py`）。**既定はドライラン**（ネットワーク・トークン不要）:
   ```
   python -I -m tools.crm_intake.work_history_graph_import --csv work_history_import.csv --properties properties.csv --existing work_history_existing.csv --pin pin.json --approval PO-APPROVED:#<ref>
   ```
   実行は `--execute --pin-sha256 <pin.json の SHA-256>` を付け、`tools/sandbox_client/run_sandbox.py` と同じゲート（`CRM_SANDBOX_LIVE`、非CI、`CRM_SANDBOX_LOCK_PATH`、`CRM_GRAPH_TOKEN`、承認参照、allowlist 内サイト＋GUID ピン）を全て満たす必要がある。事前に全 `WorkId` を読み、同キー・別内容があれば 1 件も書かずに中止、同一内容はスキップ（再実行安全）。Customer/Property は業務ID（`C…`/`B…`）で Lookup 解決し、親が無い行は失敗する。
   注意: allowlist（`tools/provision/allowed_sites.txt`）は `nojima-crm-sandbox` のみで、本番/デモサイトは拒否される。1,027 件の物件が別サイトにある場合は allowlist／承認の見直しが先に必要。
5-B. Power Automate 等で投入する場合: まず先頭バッチ（200 件以内）だけを Power Automate / Excel→SharePoint 取込で投入し、`Customer`・`Property` の Lookup が解決されているか目視確認。問題なければ残りバッチを順に投入。`WorkId` は一意制約があるため再投入は重複エラーで止まる。
6. 投入後確認: 件数（Properties の対象件数と一致）、`顧客別工事履歴` ビュー表示、Lookup 空欄が無いこと。

## 3. ロールバック

`Source=過去取込` かつ `WorkId` が今回の採番範囲の行のみをビューで抽出して削除する。手動入力・Opportunity転記の行は対象にしない。投入前に必ず既存リストをエクスポート保管する。

## 4. 既知の制約・要確認

- 全件が `引き渡し`（築年あり）、工種が `新築`/`その他` のみのため、実態とずれる可能性がある。リフォーム履歴等は別途取込が必要。
- `CompletedOn` は年精度の推定値（1/1）。竣工年月日が得られれば置換する。
- 契約・金額（`Amount` 等）は未設定。
- BuiltYear 欠落物件は `着工` となり「進行中の工事」ビューに現れる。投入前に件数を確認し、扱いをオーナーに確認する。
