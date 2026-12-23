# 工事履歴 一括投入手順書（物件リストから生成）

対象: 物件リスト（Properties）から `WorkHistory`（工事履歴）へ過去工事を一括投入する手順。
**本リポジトリのツールはオフラインのみ**で、SharePoint へは接続・書込みしない。実投入（手順 5）は別途オーナー承認のうえ運用担当が実施する。

## 1. 前提

- SharePoint の `WorkHistory` は現状ほぼ空（1 件）。物件リスト（約 1,027 件）が元データ。
- `provisioning/schema/lists.json` の `WorkHistory` が正本。
- 生成ルール（`tools/crm_intake/work_history_from_properties.py`）:
  - `WorkId` は `W`+5桁。`--existing` の最大値の続きから採番。
  - `CompletedOn` は `BuiltYear-01-01`（年精度のみ）、`StartDate` はその 6 か月前。BuiltYear が無い行は `WorkStatus=着工`・日付空。
  - `WorkType` は BuildingType から推定（戸建/マンション/アパート/店舗/事務所/工場・倉庫=新築、その他=その他）。`Source=過去取込`。`AssignedTo` は空。
  - 既に `--existing` の `PropertyCode` に存在する物件はスキップ（再実行安全）。

## 2. 手順

1. SharePoint から `Properties` と `WorkHistory`（現状の 1 件）を CSV エクスポートする（`properties.csv` / `work_history_existing.csv`）。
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
5. 【別承認・本 PR 対象外】実投入: まず先頭バッチ（200 件以内）だけを Power Automate / Excel→SharePoint 取込で投入し、`Customer`・`Property` の Lookup が解決されているか目視確認。問題なければ残りバッチを順に投入。`WorkId` は一意制約があるため再投入は重複エラーで止まる。
6. 投入後確認: 件数（Properties の対象件数と一致）、`顧客別工事履歴` ビュー表示、Lookup 空欄が無いこと。

## 3. ロールバック

`Source=過去取込` かつ `WorkId` が今回の採番範囲の行のみをビューで抽出して削除する。手動入力・Opportunity転記の行は対象にしない。投入前に必ず既存リストをエクスポート保管する。

## 4. 既知の制約・要確認

- 全件が `引き渡し`（築年あり）、工種が `新築`/`その他` のみのため、実態とずれる可能性がある。リフォーム履歴等は別途取込が必要。
- `CompletedOn` は年精度の推定値（1/1）。竣工年月日が得られれば置換する。
- 契約・金額（`Amount` 等）は未設定。
- BuiltYear 欠落物件は `着工` となり「進行中の工事」ビューに現れる。投入前に件数を確認し、扱いをオーナーに確認する。
