# data/ — カルテ v2 プロトタイプ用データ

`customers.json` `properties.json` `work_history.json`（各30件・全て架空）は **`provisioning/sample/*.csv` が SSOT** です。
手で編集せず、必ず再生成してください。`docs/dashboard/live/data/*.json` とは別系統（karte 独自のデータ設計）です。

| JSON | 元CSV | 変換 |
|---|---|---|
| `customers.json` | `customers.csv` | 8列を抜粋（CustomerId, Title, CustomerType, CustomerStatus, SalesRep, Area, LastContactOn, LastContactNote） |
| `properties.json` | `properties.csv` | `Customer`→`CustomerId`。他は同名 |
| `work_history.json` | `work_history.csv` | `Customer`→`CustomerId`、`Property`→`PropertyId`、`AssignedTo`→`SalesRep`。`OpportunityPhase` `ContractStatus` `AfterServiceStatus` は CSV の値（現状は空＝schema適用後に反映） |

## 再生成

```
python -I docs/karte/prototype/tools/sync_from_sample.py          # data/*.json と karte_v2_local.html の埋め込み(id="karte-data")を更新
python -I docs/karte/prototype/tools/sync_from_sample.py --check  # 書き込まず SSOT との一致だけ検証(不一致で終了コード1)
python -I docs/karte/prototype/tests/test_data_integrity.py       # 整合性テスト
```

標準ライブラリのみ・通信なし。`provisioning/sample` を更新したら再生成してこの3ファイルとHTMLを同じPRに含めます。
