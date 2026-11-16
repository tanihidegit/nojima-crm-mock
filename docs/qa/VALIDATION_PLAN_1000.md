# 1000-record validation plan (Issue #14)

Goal: show the CRM mock (Excel v2/v3 dashboard fed from SharePoint Lists) stays usable and correct at roughly 1000 customers, using FICTIONAL synthetic data only. This plan is documentation; none of the Excel/SharePoint steps have been executed yet (see `SYNTHETIC_TEST_EVIDENCE.md` for what has).

## 0. Rules

- Load synthetic data only into a separate TEST site/list set or a copy of the workbook, never into the production lists or the showcase files.
- Generate: `python -I tools/qa/gen_synthetic.py --out tools/qa/out/defect --customers 1000 --seed 14` (and `--clean`). Output is gitignored.
- Run `python -I tools/qa/check_quality.py <dir>` before any import; import the clean set for performance tests and the defect set for data-handling tests.
- Delete the test lists/copy after the run. Record results in a dated evidence file; do not commit bulk data.

## 1. Data-quality gate (local, scriptable)

| Check | Tool | Pass criterion |
|---|---|---|
| ID uniqueness, required fields, date sanity, referential integrity | `check_quality.py` | Clean set: 0 findings. Defect set: findings equal the injected manifest counts |
| Duplicate candidates | `check_quality.py` (normalised name + city) | All injected duplicates reported, none missed |
| Checker regression | `test_quality.py` | All tests OK |

## 2. SharePoint list view threshold

SharePoint's list view threshold is 5,000 items per view query; 1000 customers is below it, but indexed columns matter once filters/sorts combine with growth.

1. Import the clean set into a TEST Customers list (1015 rows with defect set).
2. Confirm no "list view threshold" warning on the default view, and on filtered views by 顧客状況 (OB / 商談中 / 見込み / 小口のみ) and 担当営業.
3. Index the columns used for filtering/sorting (顧客状況, 担当営業, 登録日) and re-check.
4. Note headroom: 1000 customers with about 880 deals, 600 contracts, 600 projects and 880 todos; all lists stay under 5,000. Re-assess at 4x growth.
5. Lookup columns: SharePoint caps lookup columns per view at 12; confirm Deals/Contracts/Projects views stay at or below that.

Pass: no threshold or lookup-limit error; default view loads under 3 s (stopwatch, 3 runs, median).

## 3. Excel refresh time and Power Query

1. Copy the dashboard workbook (v2 or v3) to a test location. Point the Power Query sources at the TEST lists (or at the generated CSV files).
2. Close Excel, open the copy, Data > Refresh All; time with a stopwatch from click to "Refreshing" indicator disappearing. 3 runs; record median and max. Repeat for a cold start (first refresh after open) and warm refresh.
3. Verify query steps: no row dropped silently (row counts per table before/after load equal the source: 1000/882/600/600/882 for the clean set), column types are Date/Whole Number as intended, and merges (customer-deal-contract-project) do not multiply rows (compare counts).
4. Defect set behaviour: refresh must not error; confirm how bad dates, orphans and blank IDs surface (rows kept with null, or dropped). Record each case; unexplained silent drops are a failure.
5. Check dashboard totals (revenue, deal counts, status mix) equal values computed independently from the CSV with a small script or pivot.
6. Memory/size: record workbook file size before/after; note any "not enough memory" message.

Pass: warm refresh <= 60 s, cold <= 120 s, no errors, counts reconcile exactly, file size < 25 MB.

## 4. View performance (Lists / Home page / Excel viewing)

| Scenario | Method | Pass |
|---|---|---|
| Customers list default view open | Browser dev tools Network, 3 runs | median <= 3 s |
| Filter by status / sort by 登録日 | Same | <= 3 s |
| Search a customer name | List search box | <= 3 s |
| Open dashboard xlsx in Excel for the web (File Viewer on home) | Stopwatch, 3 runs | loads <= 15 s, charts render |
| Excel desktop: scroll/filter a 1000-row table | Manual | no visible lag (> 1 s) |

## 5. Functional spot checks on the defect set

- Duplicates (15 pairs): confirm the team can find them via a name+city filter or a dedupe view.
- Blank ID rows (6) and blank name rows (5): confirm list required-field rules would have blocked them, or that views make them visible.
- Orphans: confirm lookups show blank rather than crashing views.

## 6. Acceptance criteria (all must hold)

1. `test_quality.py` OK; clean set 0 findings; defect set findings equal manifest.
2. No SharePoint threshold/lookup-limit errors with 1000 customers (1015 with defects).
3. Excel warm refresh <= 60 s, cold <= 120 s; no refresh errors; row counts reconcile exactly.
4. Dashboard aggregates equal independently computed values.
5. List and dashboard view timings within the table above.
6. No real customer data used anywhere; test artefacts deleted afterward.

## 7. Risks and open items

- Timings depend on network and PC; record the environment next to each number.
- Real production data may have messier patterns (kana variants, address formats) than the synthetic set; extend `check_quality.py` `norm_name` rules when real duplicates are reviewed.
- Excel/SharePoint steps are manual: owner TBD, estimate 2-3 hours.
