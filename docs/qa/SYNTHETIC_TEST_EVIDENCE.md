# Synthetic data test evidence (Issue #14)

All data is FICTIONAL. Names carry the marker `(架空)`, addresses are city level only, no phone numbers or emails exist anywhere in the generated data. Generated bulk data (`tools/qa/out/`) is gitignored and is not committed; only the generators/tests and a 20-row sample (`tools/qa/sample/`) are.

No CI exists in this repository. Everything below was run locally (Windows 11, Python 3.13.14, standard library only, `python -I`), starting from base commit `b249d03` (main). Nothing was run against Excel, SharePoint or SharePoint Lists.

## Commands and real output

```
python -I tools/qa/gen_synthetic.py --out tools/qa/out/defect --customers 1000 --seed 14
  rows: customers 1015, deals 882, contracts 600, projects 600, todos 882
  injected: MISSING_ID 6, MISSING_NAME 5, BAD_DATE 6, DUP_ID 5, DUP_CUSTOMER 15, DATE_ORDER 4,
            ORPHAN_DEAL_CUSTOMER 6, ORPHAN_CONTRACT_DEAL 6, ORPHAN_PROJECT_CONTRACT 6, ORPHAN_TODO 6

python -I tools/qa/gen_synthetic.py --out tools/qa/out/clean --customers 1000 --seed 14 --clean
  rows: customers 1000, deals 882, contracts 600, projects 600, todos 882 (no defects)
```

Customer status mix of the clean 1000 set: OB 391, 見込み 254, 小口のみ 209, 商談中 146.

Defect set (expect FAIL, exit 1):

```
$ python -I tools/qa/check_quality.py tools/qa/out/defect
rows: {'customers': 1015, 'deals': 882, 'contracts': 600, 'projects': 600, 'todos': 882}
findings by code:
  BAD_DATE                   6
  DATE_ORDER                 4
  DUP_CUSTOMER               15
  DUP_ID                     5
  MISSING_ID                 6
  MISSING_NAME               5
  ORPHAN_CONTRACT_DEAL       6
  ORPHAN_DEAL_CUSTOMER       6
  ORPHAN_PROJECT_CONTRACT    6
  ORPHAN_TODO                6
RESULT: FAIL (65 findings)        exit=1
```

Every injected count equals the detected count (65 = 6+4+15+5+6+5+6+6+6+6), with no extra finding codes.

Clean set (expect PASS, exit 0):

```
$ python -I tools/qa/check_quality.py tools/qa/out/clean
rows: {'customers': 1000, 'deals': 882, 'contracts': 600, 'projects': 600, 'todos': 882}
findings by code:
RESULT: PASS (no findings)        exit=0
```

Committed 20-row sample and the existing repo `data/` set both PASS (`RESULT: PASS (no findings)`).

Test script:

```
$ python -I tools/qa/test_quality.py
test_clean_set_passes ... ok
test_committed_sample_is_small_and_clean ... ok
test_deterministic ... ok
test_every_injected_defect_category_detected ... ok
test_exit_codes ... ok
test_no_unexpected_finding_codes ... ok
test_scale_and_status_mix ... ok
Ran 7 tests in 0.289s
OK
```

Determinism: regenerating with the same seed produced a byte-identical `customers.csv` (`cmp`), and `test_deterministic` asserts it.

Python timing, 1000-customer defect set: generation about 0.15 s, quality check about 0.18 s. These are Python figures only and say nothing about Excel/Power Query speed.

## What is NOT proven

- Excel refresh time, Power Query behaviour, SharePoint list view threshold and view rendering at 1000 records have not been measured; see `VALIDATION_PLAN_1000.md` for how to measure them.
- The synthetic set uses the repo's `data/*.csv` column layout plus a `顧客状況` column on customers (the repo CSVs have no status column). Defect rules reflect assumptions listed in `check_quality.py`.
- The clean set is clean only with respect to the implemented rules.
