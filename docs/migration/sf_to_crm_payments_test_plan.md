# sf_to_crm Payments 試作 テスト計画

- **対象**: `tools/migration/sf_to_crm.py` の `convert_payments()`／`write_payments()`／`--payments`。設計は [sf_payments_mapping_design.md](sf_payments_mapping_design.md)。
- **実装**: `tools/migration/tests/test_sf_to_crm.py` の `TestPayments`（オフライン・架空データ・標準ライブラリのみ。`python -m pytest tools/migration`）。

## 1. マッピング単体（列ごと）

| 観点 | 期待 | テスト |
|---|---|---|
| 列順・列名 | 出力列が `lists.json` の Payments と一致（schema 増減を検知） | `test_column_mapping` |
| PaymentId／WorkId／CustomerId | `PAY-0001`／`W00001`／`C001`、Code 列は同値 | 同上 |
| Amount | `1,500,000`→`Decimal`。空・`abc`・`0`・`-5` は出力せず `AMOUNT_INVALID` | `test_amount_invalid_excluded` |
| Amount 精度 | `1234567.89` 等の端数を float なしで保持、CSV も文字列のまま | `test_amount_is_decimal_without_float_loss` |
| DueDate／日付不正 | `2026-01-31` 直接。`2026-13-40` は空＋`INVALID_DATE` | `test_invalid_date_queued` |
| 暦日検証 | `2026-02-30`／4/31／`2025-02-29`／0 月は不正、`2024-02-29` は有効、TZ 換算なし | `test_calendar_invalid_dates_detected` |
| PaymentStatus | 承認表で読替え。未承認（表なし）は出力せず `STATUS_UNMAPPED` | `test_status_unmapped_excluded` |
| PaymentType／Method | 読替え。不明な種別は `その他`＋`PAYMENT_TYPE_UNRESOLVED` | `test_unknown_type_falls_back_and_queues` |
| 変換先の選択肢検査 | 表の変換先が schema に無ければ中止 | `test_payment_map_target_must_be_in_choices` |

## 2. 入金状態の整合

| 入力 | 期待 | テスト |
|---|---|---|
| 請求中で入金日あり | 入金日を空にし `RECEIVED_DATE_STATUS_MISMATCH` | `test_received_consistency` |
| Closed Won／入金済読替えで入金項目なし | **ReceivedAmount 空**・状態は請求中（請求前）＋`RECEIVED_EVIDENCE_MISSING` | `test_closed_won_never_creates_received_amount` |
| 入金日＋入金額あり | 入金済／一部入金（額で補正）。超過は請求中へ戻す | `test_explicit_received_fields_are_used` |

## 3. 冪等性・決定性

- 同じ入力で 2 回実行 → 同一出力（`test_idempotent_and_order_independent`）。
- 入力行の順序を入れ替えても PaymentId は SF 商談 ID 昇順で同じ。行順を逆転しても内容が一致（`test_reversed_input_order_is_semantically_identical`）。
- 空行・完全重複行を混ぜても結果が変わらない（`test_blank_and_duplicate_rows_do_not_change_result`）。
- 顧客だけの行が商談行の後／前のどちらでも Lookup が解決（`test_account_row_after_opportunity_row_resolves`）。
- CLI の 2 回実行で `new_payments.csv`／`手動確認_PAYMENTS_UNRESOLVED.csv` がバイト一致（`test_cli_off_by_default_and_opt_in`）。
- 既存出力があれば `--overwrite` なしで停止（`OUTPUT_EXISTS`）。

## 4. Lookup 不一致・重複の警告

- 工事／顧客の対応表に無い商談 → 出力せず `LOOKUP_UNRESOLVED`（`test_lookup_unresolved`）。
- 同一商談 ID の内容差分行 → 先頭のみ採用＋`DUPLICATE_OPPORTUNITY_ID`（`test_duplicate_opportunity_warned`）。

## 4b. 出力順序（検証 FAIL 時は何も書かない）

- Payments 検証 FAIL → 既存 3 List・レポート・Payments のいずれも作られない（`test_cli_validation_fail_writes_nothing`／`test_cli_payments_error_before_any_write`）。
- `validate_payments()` が不整合行を検出（`test_validate_payments_catches_inconsistent_rows`）。
- `--check-only` は何も書かない（`test_cli_check_only_writes_nothing`）。既存出力があれば Payments 含め全体を停止（`test_cli_existing_output_blocks_all_without_overwrite`）。

## 5. PO 確認キュー出力

- ファイル名 `手動確認_PAYMENTS_UNRESOLVED.csv`、列 `row,code,field,sf_opportunity_id,detail`（氏名・住所を含めない）。
- `--payments` 未指定時は `new_payments.csv` もキューも**作らない**（既存出力不変、`test_cli_off_by_default_and_opt_in`）。
- 同梱ダミー CSV には金額列が無いため、全件 `AMOUNT_INVALID` でキューへ回ることを確認（推測で補わない方針の固定）。

## 6. 回帰・実行

- 既存の `test_sample_matches_expected_outputs`（expected_outputs 不変）が通ること。
- 実通信なし（既存 `test_no_network_calls`）。
- 実データでの突合（件数・金額合計の SF 一致）は本 PR の範囲外。実項目確定後に別途実施。
