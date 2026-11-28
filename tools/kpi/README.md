# tools/kpi — CRM 利用 KPI 集計(ローカル・dry-run)

`compute_kpi.py` は、ローカル CSV から利用度・業務 KPI を集計して JSON / Markdown を出力する。標準ライブラリのみ。**SharePoint / M365 への通信は一切しない**(通信モジュールを import しないことをテストで検証)。

定義: [docs/kpi/KPI_DEFINITION.md](../../docs/kpi/KPI_DEFINITION.md) / 計画: [docs/kpi/KPI_IMPLEMENTATION_PLAN.md](../../docs/kpi/KPI_IMPLEMENTATION_PLAN.md)

## 使い方

```
# 業務 KPI のみ(provisioning/sample の合成データ)
python -I tools/kpi/compute_kpi.py --from 2026-04-01 --to 2026-07-31

# 利用度 KPI も(アクセスイベント CSV を指定)・ファイル出力
python -I tools/kpi/compute_kpi.py --from 2026-07-01 --to 2026-07-31 \
  --events tools/kpi/sample/access_events_sample.csv --json kpi.json --md kpi.md
```

| 引数 | 内容 |
|---|---|
| `--from` / `--to` | 対象期間(YYYY-MM-DD、両端含む)。必須 |
| `--sample-dir` | `customers.csv` `work_history.csv` `activity_logs.csv` のあるフォルダ(既定 `provisioning/sample`) |
| `--events` | アクセスイベント CSV(`Timestamp,User,EventType`)。省略時、利用度 KPI は未計測 |
| `--json` / `--md` | 出力先。どちらも省略すると JSON を標準出力へ |

終了コード: 0 = 成功、2 = 引数・入力ファイルの誤り。

## 入出力

- `tools/kpi/sample/access_events_sample.csv` は架空の合成データ。実データを置かない。
- 出力 JSON のキー: `meta` / `business` / `activity` / `usage`。
- 実データ CSV を使った出力はコミットしない。

## テスト

```
python -I tools/kpi/tests/test_compute_kpi.py
```

`python tools/ci/run_all_tests.py` の `kpi_compute` として登録済み。
