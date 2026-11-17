# Excel v2 CSV offline migration (synthetic-only)

`tools/migrate/excel_v2_to_seed.py` is a deterministic local transform from
the Excel-v2-shaped exports documented in
`docs/dq/EXCEL_TO_LISTS_MAPPING.md` to the three Lists seed CSVs. It has no
network, SharePoint, authentication, or real-client path.

## Safety boundary

The default input is `tools/migrate/fixtures/`, which contains synthetic test
data only. An input directory outside that fixture root is refused unless the
operator supplies `--i-confirm-synthetic`; that flag is only an assertion that
the supplied files are synthetic and is **not** permission to use real data.
Real-data migration remains out of scope pending PO approval.

```text
python -I tools/migrate/excel_v2_to_seed.py --out <synthetic-output-dir>
```

The program prints only list counts and safe row numbers/business IDs. It does
not print CSV field values. It writes UTF-8 with BOM and LF line endings, then
runs `tools/dq/validate_seed.py` against the output. Any DQ finding fails the
transform.

## Explicit provisional decisions requiring PO confirmation

`fixtures/migration_config.json` is a synthetic example, not a production
mapping. The following entries are deliberately explicit:

- `contract_customer_property_key_path` is labelled `PROVISIONAL`; contracts
  must carry approved `CustomerId` and `PropertyId` columns. Missing/dangling
  keys stop with `NEEDS_PO_DECISION`.
- `choice_translation` maps source tokens to target Choice values. An unknown
  token stops with `NEEDS_PO_DECISION`; it is never guessed.
- `provisional_defaults.WorkClass` is labelled provisional. Remove it or omit
  a required default to stop with `NEEDS_PO_DECISION`.
- Excel-v2 entities not represented by the three seed lists are not imported.
  Adding an entity requires a PO schema/mapping decision, rather than a silent
  drop or inferred target.

The source fixture columns are `customers_v2.csv` (`CustomerId`, customer name,
type, sales representative, area, registration date), `properties_v2.csv`
(property/customer keys and building attributes), and `contracts_v2.csv`
(work/contract keys, dates, status, amount, assignee). These correspond to the
mapped Excel-v2 columns; the explicit property and contract key columns close
the gaps called out in the DQ mapping as provisional only.
