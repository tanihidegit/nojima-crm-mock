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
runs `tools/dq/validate_seed.py` against a same-directory staging directory.
Only after that gate passes does it atomically rename the complete directory to
`--out`; a failed transform leaves no seed CSVs or staging directory behind.
For safety, an already-existing `--out` is refused rather than overwritten.

Excel exports accept strict UTF-8, UTF-8 with BOM, and CP932. `--encoding auto`
(the default) tries UTF-8/BOM first and then CP932; use `--encoding utf-8`,
`utf-8-sig`, or `cp932` to require a specific export encoding. Undecodable
bytes fail closed as `INPUT_UNREADABLE`, without echoing source bytes or field
values. The JSON schema and mapping config remain UTF-8 only.

The synthetic acknowledgement also covers a config located outside the input
directory or checked-in fixture root. This keeps an external mapping from being
silently introduced into the default fixture-only mode.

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
