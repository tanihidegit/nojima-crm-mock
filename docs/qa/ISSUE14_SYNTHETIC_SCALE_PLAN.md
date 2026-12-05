# Issue #14: 合成データ1000件のローカル検証計画

更新日: 2026-12-06 / 基準: `origin/main` `212ab4b`

## 目的と境界

顧客・物件・工事の合成データを最大1000件規模で生成し、スキーマ、ID、参照整合、入力値の品質をローカルで確かめる。実在の顧客データ、外部サービス、SharePoint / Power Platform、Secretsは使わない。生成物は一時ディレクトリに置き、既存のMVPデータや本番コードを変更しない。

## 現行ツールと実行手順

既存の標準ライブラリ製ジェネレーター `tools/seed/gen_seed.py` を使う。既定seedと基準日が固定され、`--count 1000` で再現可能な1000件以上のデータを出力する（固定エッジケースを含むためCustomersは1008件）。このコマンドは `--sample` に指定したCSVも上書きするので、出力先とSample先の両方を一時ディレクトリに置く。

```powershell
$out = Join-Path $env:TEMP 'nojima-issue14-seed'
New-Item -ItemType Directory -Force (Join-Path $out 'sample') | Out-Null
python -I tools/seed/gen_seed.py --out $out --sample (Join-Path $out 'sample') --count 1000
python -I tools/seed/test_seed.py
python -I tools/data_qa/tests/test_synthetic_check.py
python -I tools/data_qa/synthetic_check.py --strict `
  (Join-Path $out 'customers.csv') `
  (Join-Path $out 'properties.csv') `
  (Join-Path $out 'work_history.csv')
```

追加の顧客カルテ表示負荷を確認するときは、既存の `docs/qa/generate_1000_karte.py` が生成する `docs/qa/synthetic_1000_karte.json` を使い、`python -I mock/customer_karte/test_karte.py` の1000件ケースを実行する。このJSONは架空のUI fixtureであり、seed CSVとは異なるデータ契約を持つ。

## 合格基準

- seed生成が終了コード0で完了し、Customersが1000件以上（固定エッジケース分を含む）、Properties / WorkHistoryも1000件規模。
- `tools/seed/test_seed.py` と `tools/data_qa/tests/test_synthetic_check.py` が成功。
- 生成CSVを `synthetic_check.py --strict` で検査してエラー・警告が0件。
- 1000件カルテケースを使う場合は、同名別ID、長文、空値、ゼロ値、0件検索など既存のエッジケースを通す。
- CIは `.github/workflows/tests.yml` のPR時Ubuntu/Windows両方の `python -I tools/ci/run_all_tests.py` を確認する。ローカル成功とCI成功は区別して記録する。

## PR #5〜#11 の状態と依存

2026-12-06にGitHubで確認。全件 `CLOSED`、`mergedAt` は空であり、互いにマージ前提の依存として扱わない。Issue #14の生成・品質検証への依存もないため、推奨マージ順序は**なし（対象PRが閉鎖済み）**。

| PR | 状態 | Issue #14との関係 / 根拠 |
|---|---|---|
| [#5](https://github.com/tanihidegit/nojima-crm-mock/pull/5) | CLOSED・未merge | 11/13デモ資料。検証ツールとの依存なし。 |
| [#6](https://github.com/tanihidegit/nojima-crm-mock/pull/6) | CLOSED・未merge | Dashboard MVP計画と旧Excel差分。検証ツールとの依存なし。 |
| [#7](https://github.com/tanihidegit/nojima-crm-mock/pull/7) | CLOSED・未merge | v3配備Runbook。検証ツールとの依存なし。 |
| [#8](https://github.com/tanihidegit/nojima-crm-mock/pull/8) | CLOSED・未merge | build_v3更新失敗ガード。検証ツールとの依存なし。 |
| [#9](https://github.com/tanihidegit/nojima-crm-mock/pull/9) | CLOSED・未merge | Home統合計画。検証ツールとの依存なし。 |
| [#10](https://github.com/tanihidegit/nojima-crm-mock/pull/10) | CLOSED・未merge | 旧v3候補配備マニフェスト。検証ツールとの依存なし。 |
| [#11](https://github.com/tanihidegit/nojima-crm-mock/pull/11) | CLOSED・未merge | 旧デモE2Eチェックリスト。検証ツールとの依存なし。 |

## 重複確認・依存整理

既存実装として `tools/seed/` (生成とスキーマ品質テスト)、`tools/data_qa/` (架空性検査と単体テスト)、`docs/qa/generate_1000_karte.py` と同JSON、`.github/workflows/tests.yml` (PR時オフラインCI) を確認した。これらを再実装せず、ローカル実行計画とPR状態の記録だけを追加した。

過去のIssue #14関連 [PR #17](https://github.com/tanihidegit/nojima-crm-mock/pull/17) は2026-11-30にCLOSED・未merge。PR本文が挙げた `tools/qa/` の独自ツール群を再導入せず、現mainのseed/data_qa実装を正とする。PR #17の依存マップも対象PRの現状を反映しないため採用しない。
