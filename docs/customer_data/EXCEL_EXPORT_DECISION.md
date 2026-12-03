# Excel-compatible synthetic export: decision

## Decision

Do not map rows from the merged customer workbook into an export yet. PR #193 reviewed only its headers and found no direct header-only match; several plausible fields still need owner decisions about entity, meaning, units, or precision. The current exporter at `tools/backup/export_lists_dryrun.py` already emits UTF-8 JSON from local sample CSVs, but it is a generic list dump, not an Excel-workbook converter. Treating its output as a workbook-derived CRM export would imply unapproved mappings.

The safe current slice is the existing synthetic CRM sample data, exported as list-oriented JSON or opened as UTF-8 CSV in Excel. It contains no workbook rows. Keep values as strings in the JSON dump; do not infer numeric/date conversions from display formatting. No code change is justified until source mappings are approved.

## Decision matrix

| Area | Evidence / current contract | Safe now | Decision needed before workbook-derived export |
| --- | --- | --- | --- |
| Customer identity | Canonical schema makes `CustomersV1.CustomerId` required, unique text. Existing sample uses values such as `C1001`. | Export this existing synthetic key unchanged. | Define how workbook rows identify the same customer; a name match is not a key.
| Property identity and customer link | Schema defines `Properties.PropertyId` and `Properties.Customer` / `CustomerCode`; Excel v2 / Issue #1 evidence explicitly says the source has no property ID or customer-to-property relation. | Export existing synthetic `PropertyId` and sample links unchanged. | Establish a source property key and verified customer relation. Do not generate IDs from row order or address.
| Work identity and property link | Schema defines `WorkHistory.WorkId`, `Property` / `PropertyCode`, and `Customer` / `CustomerCode`; Issue #1 was contract-led and required a confirmed contract-to-customer path. | Export existing synthetic `WorkId` and sample links unchanged. | Confirm workbook row grain and approved contract/customer/property linkage. Do not join by name, amount, or date.
| Workbook name / 顧客名 | PR #193 calls `Title` a likely destination but requires confirmation of person/company naming convention. | None from workbook. | Confirm naming convention and whether the row represents a customer entity.
| Address / phone / postal code | PR #193 marks these not represented or owner decision needed; `Area` is city-level only in the existing v2 mapping. | Do not export these fields to current CRM columns. | Decide whether they are in scope, destination, granularity, access, and retention.
| Work, contract, completion, role, amount, trade, and equipment fields | PR #193 identifies ambiguous meaning, grain, precision, or multi-value structure; Issue #1 defines its own sales measure and completion rules, not equivalence to workbook values. | Do not map them into `WorkType`, `Amount`, `CompletedOn`, or assignee fields. | Approve explicit transformations and entity ownership; trade/equipment data may require a normalized model.
| Blank workbook headers | PR #193 lists A–B, L, N, BL, and BZ as unlabeled and not inspected. | Exclude. | Obtain an approved source definition before considering them.

## Output contract if/when approved

For a later synthetic export, preserve the current simple shape: one UTF-8 CSV per entity using canonical internal field names, plus optional JSON with one object per row and string values. Keep `CustomerId`, `PropertyId`, and `WorkId` stable and deterministic only when the input fixture or an approved key rule supplies them. Represent unresolved source fields in a separate labeled review artifact; never silently coerce them into current schema fields. The existing dry-run exporter provides JSON list dumps but does not implement this future CSV/JSON pair contract.

## Evidence

- Canonical field definitions: [`provisioning/schema/lists.json`](../../provisioning/schema/lists.json).
- Existing synthetic field and key examples: [`provisioning/sample/`](../../provisioning/sample/).
- Header-only workbook assessment and owner decisions: [`CUSTOMER_WORKBOOK_FIELD_MAPPING.md`](CUSTOMER_WORKBOOK_FIELD_MAPPING.md) (merged PR #193).
- Excel v2 / Issue #1 joins, measures, and unresolved property/customer source link: [`EXCEL_TO_LISTS_MAPPING.md`](../dq/EXCEL_TO_LISTS_MAPPING.md) and [`POWERQUERY_SETUP_v2.md`](../../POWERQUERY_SETUP_v2.md).
- Local JSON dump behavior: [`tools/backup/README.md`](../../tools/backup/README.md).

This is a documentation decision only. No workbook binary, workbook row, customer data, live system, schema, exporter, or configuration was changed.
