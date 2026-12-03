# Excel-compatible synthetic export: decision

## Decision

Do not map rows from `顧客データ.xlsx` into an export yet. PR #193 reviewed only the `令和5年度` sheet headers and found no direct header-only match; several plausible fields still need owner decisions about entity, meaning, units, or precision. The current exporter at `tools/backup/export_lists_dryrun.py` already emits UTF-8 JSON from local sample CSVs, but it is a generic list dump, not an Excel-workbook converter. Treating its output as a workbook-derived CRM export would imply unapproved mappings.

The safe current slice is the existing synthetic CRM sample data, exported as list-oriented JSON or opened as UTF-8 CSV in Excel. It contains no workbook rows. Keep values as strings in the JSON dump; do not infer numeric/date conversions from display formatting. No code change is justified until source mappings are approved.

## Decision matrix

| Area | Evidence / current contract | Safe now | Decision needed before workbook-derived export |
| --- | --- | --- | --- |
| Customer identity | Canonical schema makes `CustomersV1.CustomerId` required, unique text. Existing sample uses values such as `C1001`. | Export this existing synthetic key unchanged. | Define how source rows identify the same customer; a name match is not a key. |
| Property identity and customer link | Schema defines `Properties.PropertyId` and `Properties.Customer` / `CustomerCode`; the separate Excel v2 mapping for Issue #1 says that Excel v2 lacks a property ID and customer-to-property relation. | Export existing synthetic `PropertyId` and sample links unchanged. | Establish a source property key and verified customer relation for `顧客データ.xlsx`. Do not generate IDs from row order or address. |
| Work identity and property link | Schema defines `WorkHistory.WorkId`, `Property` / `PropertyCode`, and `Customer` / `CustomerCode`. Issue #1 describes a contract-led Excel v2 workflow; the separate Excel v2 mapping records that the contract-to-customer path needs PO confirmation. | Export existing synthetic `WorkId` and sample links unchanged. | Confirm `顧客データ.xlsx` row grain and approved contract/customer/property linkage. Do not join by name, amount, or date. |
| `氏名` (PR #193, column C) | The header is `氏名`, not `顧客名`; PR #193 identifies `CustomersV1.Title` as the limited likely destination. | No synthetic workbook-derived value yet. | Confirm whether a source row is a customer and the naming convention before mapping the value to `CustomersV1.Title`. |
| Address, postal code, and phone | PR #193 marks customer postal code and phone fields as not represented, and full address ownership as undecided. The current schema defines `Properties.PostalCode`, `Properties.StreetAddress`, and `Properties.AddressNormalized`; all three are blank in the 30-row properties sample. The separate v2 mapping limits `CustomersV1.Area` to city-level. | The current sample emits no property address values; do not map workbook address values into property fields, customer fields, or `Area` until ownership is decided. | Decide whether workbook addresses belong to a property or customer, establish the customer-property relation and permitted granularity, and decide access/retention for contact fields. |
| Work, contract, completion, roles, amount | PR #193 identifies ambiguous meaning, grain, or precision; Issue #1 defines its own contract-led and sales rules, not equivalence to the workbook fields. | Do not map them into `WorkType`, `Amount`, `CompletedOn`, or assignee fields. | Approve explicit transformations and entity ownership. |
| Trade and equipment | Canonical schema includes `Vendors` and `SubcontractAssignments`; `SubcontractAssignments.TradeCategory` has 17 choices. PR #193 columns S–BD contain 38 trade/work-category columns, whose semantics (scope, assignment, ordering, etc.) are unresolved. The paired equipment/specification columns are not modeled by the current schema. No Vendors or SubcontractAssignments CSV/sample rows currently exist. | Do not export vendor or assignment rows from the current sample; schema definitions do not provide synthetic records. No workbook-derived category/equipment mapping is proposed. | Decide row grain, category crosswalk (38 source columns to 17 choices), and whether equipment requires a normalized model. |
| Blank workbook headers | PR #193 lists A–B, L, N, BL, and BZ as unlabeled and not inspected. | Exclude. | Obtain an approved source definition before considering them. |

## Output contract if/when approved

For a later synthetic export, preserve the current simple shape: one UTF-8 CSV per entity using canonical internal field names, plus optional JSON with one object per row and string values. Keep `CustomerId`, `PropertyId`, and `WorkId` stable and deterministic only when the input fixture or an approved key rule supplies them. Represent unresolved source fields in a separate labeled review artifact; never silently coerce them into current schema fields. The existing dry-run exporter provides JSON list dumps but does not implement this future CSV/JSON pair contract.

## Evidence

- Canonical field definitions: [`provisioning/schema/lists.json`](../../provisioning/schema/lists.json).
- Existing synthetic field and key examples: [`provisioning/sample/`](../../provisioning/sample/).
- `顧客データ.xlsx` header-only assessment (`令和5年度` sheet) and owner decisions: [`CUSTOMER_WORKBOOK_FIELD_MAPPING.md`](CUSTOMER_WORKBOOK_FIELD_MAPPING.md) (merged PR #193; header rows only).
- Separate Excel v2 / Issue #1 evidence for its Power Query source, joins, measures, and unresolved property/customer source link: [`EXCEL_TO_LISTS_MAPPING.md`](../dq/EXCEL_TO_LISTS_MAPPING.md) and [`POWERQUERY_SETUP_v2.md`](../../POWERQUERY_SETUP_v2.md). Excel v2 is not the source workbook reviewed in PR #193.
- Local JSON dump behavior: [`tools/backup/README.md`](../../tools/backup/README.md).

This is a documentation decision only. No workbook binary, workbook row, customer data, live system, schema, exporter, or configuration was changed.
