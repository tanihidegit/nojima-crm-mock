# 合成データ・スキーマ テスト証跡（Issue #22 / #13）

実行日: 2026-11-17。CIなし（ローカル実行のみ）。テナント・Listsへはアクセスしていない。Python 3.13.14、標準ライブラリのみ。

## 生成
```
$ python -I tools/seed/gen_seed.py
{'customers': 1008, 'properties': 1689, 'work_history': 1310} sample: {'customers': 12, 'properties': 20, 'work_history': 17}
```
出力先 `tools/seed/out/`（gitignore）。コミットしたのは `provisioning/sample/` の各20行以下のみ。

## テスト
```
$ python -I tools/seed/test_seed.py
test_lists_and_fields (__main__.SchemaTests.test_lists_and_fields) ... ok
test_lookups_resolve (__main__.SchemaTests.test_lookups_resolve) ... ok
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
Ran 13 tests in 0.070s

OK
```

検証内容: スキーマJSONの形式（キー集合・型の許可値・内部名の一意/ASCII/32文字以下・Choiceの選択肢・unique⇒indexed・インデックス20個以下・Lookupの参照先解決・ビューの列/CAML整形式・ビュー先頭フィルター列のインデックス）、seedの参照整合（ID一意・Lookup解決・物件の所有顧客一致・日付順序・選択肢）、顧客ステータスと工事の整合、重複候補8組、電話/番地/メール様文字列なし、決定性（同seedで同一）、コミット済みサンプル、ローカル絶対パスなし。
