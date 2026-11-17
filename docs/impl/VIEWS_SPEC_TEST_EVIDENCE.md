# VIEWS_SPEC テスト記録 — Issue #22

対象: `docs/impl/views/*.json` と `docs/impl/STANDARD_SP_SPEC.md`。オフライン（git showのみ。テナント・M365未使用）。
実行: リポジトリルートで `python -I tools/specs/test_views_spec.py`（引数なし）。`lists.json` は PR #25 のブランチ `origin/impl/data-decisions-20261117` から `git show` で読む（未取得なら `git fetch origin`。ブランチが無い場合はSKIPと表示して終了コード0）。任意でlists.jsonのパスを引数に渡せる。

## 検査内容
1. `views/*.json` がすべて有効なJSON。
2. 参照している列の内部名（`field` / `groupBy` / `fields[]` / `[$X]` / `FilterFieldN=X` / `FieldRef Name="X"`）が、対象Listの `lists.json` に存在する（`Title` `ID` 等の組込列は許可）。URLに `/Lists/<List>/` を含む場合は、その遷移先Listの列として検査する（`[$X]` は常に書式を適用するList）。
3. `list` の値が `lists.json` に存在する。
4. ビュー設計規則: 先頭フィルター列がインデックス列で、Neq/Contains/IsNull等でない。`rowLimit` ≦ 5,000。
5. 書式JSON(`column_format_*`/`form_format_*`)に非スキーマキー(`list` `$comment`)が無く、`format_targets.json` に登録されている(対象Listはそこから解決)。
6. 自己テスト: 存在しない列名が検出されること。

## 実行結果（2026-11-17、HEAD反映後）
```
OK   column_format_customers_CustomerId.json
OK   column_format_workhistory_Customer.json
OK   customers_views.json
OK   form_format_customer_karte.json
OK   format_targets.json
OK   link_patterns.json
OK   permissions_matrix.json
OK   properties_views.json
OK   workhistory_views.json
self-test (bogus field is detected): OK
files=9 references_checked=148 lists=CustomersV1,Properties,WorkHistory
RESULT: PASS
```
経緯: 初回実行で、URL先Listと書式適用Listを区別しない実装のためFAIL（5件）。`[$X]` は書式適用List、`FilterFieldN` は遷移先Listで検査するよう修正し、PASS。

## このテストが保証しないこと
- SharePointが書式JSON・URLフィルターを実際に受け付けること（すべて**要検証**。STANDARD_SP_SPEC.md §8）。
- フォーム書式セクションが全列を網羅していること。
- 権限の実効性。

レビュー対応(M1-M4)後に再実行し PASS。M5(テストの保証範囲)は現状の記載のまま。
