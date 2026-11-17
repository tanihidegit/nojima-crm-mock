# E2E 計画文書の参照整合テスト証跡（Issue #22）

実行日: 2026-11-17。CIなし。テナント・SharePoint・M365 には一切アクセスしていない（ローカルの `git` 読み取りのみ。ネットワーク不使用）。Python 3.13、標準ライブラリのみ。
対象: `docs/impl/E2E_SANDBOX_TEST_PLAN.md`、`docs/impl/SYNTHETIC_VERIFICATION_CONDITIONS.md`、`docs/impl/DEPENDENCY_AND_CONSENT_MAP.md`。
チェッカー: `tools/e2e/check_plan_refs.py`、テスト: `tools/e2e/test_check_plan_refs.py`。

チェッカーの検証内容
- 3文書が言及するリポジトリ内パス（`docs/`、`tools/`、`provisioning/`、`mock/` 等）が、この作業ツリー、`origin/main`、または対象PRのブランチのいずれかに存在する（生成物 `.../out/...` とプレースホルダは除外）。
- 依存マップ §1.1 の所有表の全行（`| #N | パス |`）について、そのパスが PR #N のブランチ（またはマージ後の `origin/main`）に存在する。
- 言及される番号がすべて既知で、`PR #N` と書かれた番号が Issue でない（#19 は Issue）。
- 依存マップが #15,#16,#17,#18,#20,#21,#23,#24,#25 と、スタック #5〜#11 のすべてに言及する。
- 対象PR間でファイルの重複が無い。ローカル絶対パスが無い。
- ブランチが未取得なら SKIP を表示して終了コード0（`--strict` なら2）。

## 1. 確認したブランチ（`git fetch` 後）
```
origin/data/model-design-20261116 59b4d51 (merge-base with main b249d03)
origin/ux/home-draft-20261117 ba28f8c (merge-base with main b249d03)
origin/qa/synthetic-1000-20261116 e9d5802 (merge-base with main b249d03)
origin/ui/home-mock-20261117 68cdd16 (merge-base with main b249d03)
origin/ui/home-v2-20261117 2848373 (merge-base with main b249d03)
origin/ui/customer-karte-20261117 5f0039f (merge-base with main b249d03)
origin/impl/feasibility-20261117 4941c70 (merge-base with main b249d03)
origin/impl/provisioning-20261117 a33efed (merge-base with main b249d03)
origin/impl/data-decisions-20261117 c6e8511 (merge-base with main b249d03)
```

## 2. チェッカー実行
```
$ python -I tools/e2e/check_plan_refs.py
docs/impl/E2E_SANDBOX_TEST_PLAN.md: 15 distinct repo paths referenced
docs/impl/SYNTHETIC_VERIFICATION_CONDITIONS.md: 7 distinct repo paths referenced
docs/impl/DEPENDENCY_AND_CONSENT_MAP.md: 26 distinct repo paths referenced
ownership rows checked: 22
numbers referenced: #1, #4, #5, #6, #7, #8, #9, #10, #11, #12, #13, #14, #15, #16, #17, #18, #19, #20, #21, #22, #23, #24, #25
pairwise overlapping files among 9 PRs: 0
OK: all references resolve
exit code: 0
```

## 3. 単体・結合テスト
```
$ python -I -m unittest discover -s tools/e2e -p "test_*.py" -v
test_dependency_map_mentions_all_prs (test_check_plan_refs.IntegrationTests.test_dependency_map_mentions_all_prs) ... ok
test_every_referenced_path_exists (test_check_plan_refs.IntegrationTests.test_every_referenced_path_exists) ... ok
test_full_run_ok (test_check_plan_refs.IntegrationTests.test_full_run_ok) ... ok
test_no_file_overlap_between_prs (test_check_plan_refs.IntegrationTests.test_no_file_overlap_between_prs) ... ok
test_numbers_known (test_check_plan_refs.IntegrationTests.test_numbers_known) ... ok
test_ownership_rows_match_branches (test_check_plan_refs.IntegrationTests.test_ownership_rows_match_branches) ... ok
test_provisioning_runbook_path_discrepancy_still_true (test_check_plan_refs.IntegrationTests.test_provisioning_runbook_path_discrepancy_still_true) ... ok
test_seed_generator_has_no_loader (test_check_plan_refs.IntegrationTests.test_seed_generator_has_no_loader) ... ok
test_abs_path_detection (test_check_plan_refs.UnitTests.test_abs_path_detection) ... ok
test_docs_exist_and_have_no_absolute_paths (test_check_plan_refs.UnitTests.test_docs_exist_and_have_no_absolute_paths) ... ok
test_docs_mark_unverified_behavior (test_check_plan_refs.UnitTests.test_docs_mark_unverified_behavior) ... ok
test_extract_paths (test_check_plan_refs.UnitTests.test_extract_paths) ... ok
test_generated_paths_are_skipped (test_check_plan_refs.UnitTests.test_generated_paths_are_skipped) ... ok
test_number_rules (test_check_plan_refs.UnitTests.test_number_rules) ... ok
test_ownership_rows (test_check_plan_refs.UnitTests.test_ownership_rows) ... ok
test_skip_when_branches_missing (test_check_plan_refs.UnitTests.test_skip_when_branches_missing) ... ok

----------------------------------------------------------------------
Ran 16 tests in 1.178s

OK
```

## 4. マージ衝突の実測
```
$ git merge-tree --write-tree origin/<A> origin/<B>   （上記9ブランチの全36組）
git merge-tree --write-tree pairs: 36 conflicting: 0
```

## 4b. `gen_seed.py --count` の下限の実測（PR #25 のコードをスクラッチ領域で実行）
```
generate(100): IndexError
generate(200): IndexError
generate(250): IndexError
generate(251): IndexError
generate(252): IndexError
generate(253): IndexError
generate(254): IndexError
generate(255): IndexError
generate(256): IndexError
generate(257): IndexError
generate(258): ok customers=266 properties=430 work_history=357
generate(259): ok customers=267 properties=445 work_history=347
generate(260): ok customers=268 properties=448 work_history=344
generate(261): ok customers=269 properties=458 work_history=349
generate(262): ok customers=270 properties=466 work_history=350
generate(263): ok customers=271 properties=466 work_history=350
generate(264): ok customers=272 properties=465 work_history=346
generate(265): ok customers=273 properties=444 work_history=318
generate(266): ok customers=274 properties=445 work_history=318
generate(267): ok customers=275 properties=463 work_history=332
```
結論: 257 以下は `IndexError`、258 以上は生成可。文書の推奨値は余裕をみた 265。

## 5. 注意
- この証跡は文書の**参照整合**を検証したもので、SharePoint の挙動や E2E の期待結果は検証していない（それらは `E2E_SANDBOX_TEST_PLAN.md` で 要検証 としている）。
- ブランチは動く。マージ前・実施前に再実行すること。
- 検証済みの事実の一部は、PR #25 の `tools/seed/gen_seed.py` をスクラッチ領域で実行して得た実測（件数・分布・`--count` の下限など）で、`SYNTHETIC_VERIFICATION_CONDITIONS.md` に記載。これはチェッカーの対象外（再現手順は同文書 §6）。
