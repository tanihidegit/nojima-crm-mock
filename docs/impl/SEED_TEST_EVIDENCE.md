# 合成データ・スキーマ テスト証跡（Issue #22 / #13）

実行日: 2026-11-17（レビュー指摘MAJOR 2件の修正後に再実行）。CIなし。テナントへはアクセスしていない。Python 3.13.14、標準ライブラリのみ。

## 生成
```
$ python -I tools/seed/gen_seed.py
{'customers': 1008, 'properties': 1692, 'work_history': 1277} sample: {'customers': 12, 'properties': 20, 'work_history': 15}
```

## テスト
```
$ python -I tools/seed/test_seed.py
test_lists_and_fields (__main__.SchemaTests.test_lists_and_fields) ... ok
test_lookups_resolve (__main__.SchemaTests.test_lookups_resolve) ... ok
test_no_builtin_or_existing_columns_declared (__main__.SchemaTests.test_no_builtin_or_existing_columns_declared) ... ok
test_no_neq_in_views (__main__.SchemaTests.test_no_neq_in_views) ... ok
test_top_level (__main__.SchemaTests.test_top_level) ... ok
test_view_sort_filter_columns_indexed (__main__.SchemaTests.test_view_sort_filter_columns_indexed) ... ok
test_views (__main__.SchemaTests.test_views) ... ok
test_committed_sample (__main__.SeedTests.test_committed_sample) ... ok
test_counts (__main__.SeedTests.test_counts) ... ok
test_csv_headers_match_schema (__main__.SeedTests.test_csv_headers_match_schema) ... ok
test_dedup_rule (__main__.SeedTests.test_dedup_rule) ... ok
test_determinism (__main__.SeedTests.test_determinism) ... ok
test_integrity_full (__main__.SeedTests.test_integrity_full) ... ok
test_no_local_absolute_paths_in_deliverables (__main__.SeedTests.test_no_local_absolute_paths_in_deliverables) ... ok
test_no_phone_like_or_street_data (__main__.SeedTests.test_no_phone_like_or_street_data) ... ok

----------------------------------------------------------------------
Ran 15 tests in 0.073s

OK
```

## プランナー(PR #24 tools/provision/provision.py, origin/impl/provisioning-20261117)での検証
スクラッチ領域にコピーして `python -I provision.py --schema provisioning/schema/lists.json --out <plan>` を実行（ネットワークなし）。結果: 検証通過、rc=0、計画 create_list 3 / add_field 30 / set_index 20 / create_view 5。修正前は `REFUSED: Customers: duplicate/reserved field Title`。

検証内容: スキーマJSONの形式、Title/組込み列/OData_系の非宣言、既存「顧客」名との非衝突、Neq不使用、Lookup解決、インデックス、seedの参照整合、顧客ステータスと工事の整合、工事名と工種の整合、重複候補8組、電話/番地/メール様文字列なし、決定性、サンプル、絶対パスなし。
