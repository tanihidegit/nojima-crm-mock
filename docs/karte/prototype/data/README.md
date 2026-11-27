# data/ — カルテ v2 プロトタイプ用データ

`customers.json` `properties.json` `work_history.json` `activity_logs.json`（各30件・全て架空）は **`provisioning/sample/*.csv` が SSOT** です。
手で編集せず、必ず再生成してください。`docs/dashboard/live/data/*.json` とは別系統（karte 独自のデータ設計）です。

| JSON | 元CSV | 変換 |
|---|---|---|
| `customers.json` | `customers.csv` | 8列を抜粋（CustomerId, Title, CustomerType, CustomerStatus, SalesRep, Area, LastContactOn, LastContactNote） |
| `properties.json` | `properties.csv` | `Customer`→`CustomerId`。他は同名 |
| `activity_logs.json` | `activity_logs.csv` | 全列。CSV に ID 列が無いため行順に `ActivityId`(ACT0001..) を採番。HTML には `id="karte-activity"` で埋め込み |
| `work_history.json` | `work_history.csv` | `Customer`→`CustomerId`、`Property`→`PropertyId`、`AssignedTo`→`SalesRep`。`OpportunityPhase` `ContractStatus` `AfterServiceStatus` は CSV の値（現状は空＝schema適用後に反映） |

## 再生成

```
python -I docs/karte/prototype/tools/sync_from_sample.py          # data/*.json と karte_v2_local.html の埋め込み(id="karte-data")を更新
python -I docs/karte/prototype/tools/sync_from_sample.py --check  # 書き込まず SSOT との一致だけ検証(不一致で終了コード1)
python -I docs/karte/prototype/tests/test_data_integrity.py       # 整合性テスト
```

標準ライブラリのみ・通信なし。`provisioning/sample` を更新したら再生成してこの4ファイルとHTMLを同じPRに含めます。

## タイムライン用の補足ダミー（`timeline_extra.json`）

4 JSON は上記のとおり **SSOT は `provisioning/sample`**（`sync_from_sample.py` が再生成）。一方 `timeline_extra.json` は、1顧客に複数年・複数工事の履歴（例: C1001 の 2020新築→2025リフォーム）を見せるための **タイムライン表示確認専用の架空データ**で、`provisioning/sample` には存在せず同期ツールの対象外です（手編集可）。

- WorkId は `WX` 始まり（sample の `W` 系と衝突しない）。顧客・物件は既存の実在ID（架空）に紐づく。
- HTML には `id="karte-timeline-extra"` として埋め込み。`tests/test_timeline.py` が一致を検証。
- 本番/SharePoint への投入対象ではありません。
