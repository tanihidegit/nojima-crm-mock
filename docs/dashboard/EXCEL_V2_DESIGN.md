# 役割別 Excel 雛形 v2 設計（活動履歴シート追加）

> 状態: ローカル生成のみ（`dist/dashboard/CRM_役割別ダッシュボードv2_架空.xlsx`）。SharePoint へは**未アップロード**（要PO承認）。架空データのみ・外部通信なし。Refs #95 #60

## 1. v1 → v2 の差分

| 項目 | v1 | v2 |
|---|---|---|
| ファイル | `CRM_役割別ダッシュボードv1_架空.xlsx`（PR #96 で SharePoint にアップロード済み・**保持**） | `CRM_役割別ダッシュボードv2_架空.xlsx`（新規） |
| タブ | 営業 / 工事 / 設計 / データ | 左4つは同一 ＋ `ActivityLogs` ＋ `活動サマリー` |
| 数式 | 191 | 既存191は**無変更**（v1 と数式文字列が完全一致することを検証）＋新規（COUNTIFS/SUMIFS/SUM/COUNTA/IF のみ） |
| グラフ | 7 | 7 ＋ 活動サマリー 3 |
| 1行目バナー | 「…v1」 | 「…v2（v1＋活動履歴）」。文言のみ変更。『売上ダッシュボード_v2.xlsx とは別物』の明記は継続 |
| 色・フォント | 見出し 1F4E79 白太字、警告帯 FFF2CC | 同一（v1 のヘルパーを再利用） |

> 名前の注意: 「v2」は**このブックの版**であり、既存『野島建設CRM_売上ダッシュボード_v2.xlsx』（売上の正本）とは別物。後者は引き続き読まず・変更しない。

## 2. 新シートの意図（活動履歴の可視化）

PO が Excel だけで活動履歴（訪問・電話・商談など）の件数を見られるようにする。Web ダッシュボード `dash_live_activity.html` と同じ ActivityLogs 架空30件（`docs/dashboard/live/data/activity_logs.json`、SSOT は `provisioning/sample/activity_logs.csv`）を出どころにする。

- **ActivityLogs**: 30件の一覧（Excel テーブル `tblActivityLogs`、A5:L35）。右側（N列〜）に **ActivityType×担当者** の件数表（COUNTIFS・合計行列・整合チェック付き）。
- **活動サマリー**: 活動総数・合計所要時間・商談＋契約件数 / ActivityType別 件数と所要時間（縦棒） / 担当者別 件数と所要時間（横棒） / 顧客別 活動件数 Top10（横棒・並びは生成時点で固定、件数は COUNTIFS）。整合チェック2件。

### PivotTable について（正直な記載）
openpyxl は PivotTable を新規作成できない。そのため要求の「PivotTable で ActivityType×担当者 集計」は次で満たす。
1. 集計表は **COUNTIFS による「ピボット相当」表**（v1 の小ピボットと同方式。検証スクリプトで独立再計算できる）。
2. ActivityLogs は **Excel テーブル化済み**。ネイティブ PivotTable が要る場合は、表内を選択 → 挿入 → ピボットテーブル（行=AssignedTo／列=ActivityType／値=件数）の1操作で作れる（実機未確認）。
ネイティブ PivotTable を生成物に埋め込むには別ツール（Excel 実機・Office Scripts 等）が必要で、本 PR の範囲外。

## 3. 生成と検証

```
python docs/dashboard/excel_build/build_role_xlsx_v2.py   # dist/dashboard/…v2_架空.xlsx を生成
python docs/dashboard/excel_build/check_role_xlsx_v2.py   # 検証（結果: excel_build/CHECK_RESULT_V2.txt）
```
- v2 ビルダーは v1 の `build_role_xlsx.main()` をそのまま実行し（`Workbook.save` を横取りしてグラフを保持）、シートを追記する。**v1 の build / check / xlsx は無変更**。
- 検証は 49 項目（要求は 30 項目相当）: 6タブ構成、既存4シートの数式191件が v1 と同一、データシートが v1 と同一、バナー、グラフ数、ActivityLogs 30行・ActivityType 値域・テーブル定義、全数式の評価（独立の最小評価器）、整合チェック全 OK、JSON 原本からの独立再計算（総数・所要時間・種別件数・Top10）、個人情報パターン0、v1 資産の git 上の不変。
- `openpyxl` が必要（v1 と同じ）。現行の CI（`tools/ci/run_all_tests.py`）は openpyxl を入れておらず v1 の check も登録されていないため、v2 の check も同じ扱い（ローカル実行・結果をリポジトリに保存）。

## 4. SharePoint アップロード手順

v1 は PR #96 でアップロード済み。手順・承認ゲートは [EXCEL_APPLY_PROCEDURE_PO_APPROVAL.md](EXCEL_APPLY_PROCEDURE_PO_APPROVAL.md) を**そのまま**参照し、ファイル名だけ `…v2_架空.xlsx` に読み替える。v2 固有の注意:
- 承認コメント（Issue #22 / #60）には v2 のファイル名で記録する。v1 の承認は流用しない。
- **v1 は上書きしない**（同名確認ダイアログが出たらキャンセル）。v2 は別ファイルとして +1 件。
- ブラウザ版では数式が計算前表示になる可能性がある（v1 と同じ未確認事項。`fullCalcOnLoad`）。
- この PR はアップロードを実行しない。

## 5. 制約・未対応
- 活動履歴は架空30件。実データ接続（Power Query 等）は無し。
- Top10 の並び・顧客名は生成時固定（実運用では Lookup／ソート式に置換）。
- ネイティブ PivotTable は未生成（§2）。
