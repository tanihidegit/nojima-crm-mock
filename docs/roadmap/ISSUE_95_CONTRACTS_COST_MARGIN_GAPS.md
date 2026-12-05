# Issue #95: Contracts and cost / gross-margin gaps

**Status: proposal for PO review only.** This document specifies remaining gaps; it does not approve a field, list, migration, dashboard, or tenant change. All names, types, requiredness, formulas, and relationships below remain proposals until the PO records decisions. No Salesforce source-field or retention mapping has been verified.

**Baseline:** `origin/main` at `c540b05fc5686ba6df81a4906397445ee2f47181` (2026-12-06). Current schema evidence is `provisioning/schema/lists.json`; related migration evidence is linked below.

## Current boundary and gap

| Current list / field | Current meaning and implication |
|---|---|
| `Opportunities.EstimatedAmount` (`Number`) | Opportunity forecast amount. It is not a signed contract amount or recognized sales. |
| `WorkHistory.Amount` (`Currency`) | Sales-recorded amount for a work row. Do not repurpose it as contract value or cost. |
| `WorkHistory.ContractCode` (`Text`) | Optional single legacy contract identifier on a work row; it cannot represent a contract history or contract attributes. |
| `WorkHistory.ContractStatus`, `ContractSignedOn` | Existing optional work-level summary fields. They do not represent multiple contracts independently; the status vocabulary also includes `完了`. |
| `Payments.Amount`, `ReceivedAmount` (`Currency`) | Payment/invoice amount and received amount; neither is cost nor contract amount. |
| `AfterService.IsBillable`, `RelatedWorkCode` / `RelatedWork` | Service classification and link to a resulting work record. AfterService has no amount or cost field; billable repair revenue/cost belongs on the separate WorkHistory/Payments path, subject to PO confirmation. |

Therefore the remaining specification gap is a contract-grain record and a PO-approved definition/source for cost and gross margin. A margin value cannot safely be inferred from forecast amount, WorkHistory sales, Payments, or AfterService.

## Proposed Contracts record (all unresolved)

The existing [`CONTRACTS_LIST_DESIGN.md`](CONTRACTS_LIST_DESIGN.md) proposes one row per contract, but predates this baseline and does not settle financial semantics or migration. The following is a reconciliation proposal, not a schema decision:

| Proposed field | Proposed type / relationship | Decision still required |
|---|---|---|
| `ContractId` | Text business key; required and unique candidate | Format, source ID versus generated ID, and uniqueness/retention approach. |
| `Title` | Standard SharePoint title | Naming rule and whether required beyond platform default. |
| `Customer` + `CustomerCode` | Lookup to `CustomersV1.CustomerId` plus stable text key | Whether both are needed and how their values must agree. The existing design uses `CustomerId` as the lookup label; align the internal name with repository conventions. |
| `Work` + `WorkCode` | Lookup to `WorkHistory.WorkId` plus stable text key | Whether contract rows must always have a work row. This is a sequencing dependency: the current Opportunity→Work flow creates work at contract phase, while a contract can be the source event. PO must decide whether unassigned/pre-work contracts are allowed. |
| `Opportunity` + `OpportunityCode` | Optional lookup to `Opportunities.OpportunityId` plus stable text key | Whether direct/non-opportunity contracts are allowed; enforce that Opportunity and Contract customer keys agree. |
| `ContractType` | Choice candidate: 本契約 / 追加契約 / 変更契約 | Validate vocabulary, whether amendments are new rows or revisions, and cardinality rules. |
| `Status` | Choice candidate: 未契約 / 仮契約 / 本契約 / 解約 | Reconcile with `WorkHistory.ContractStatus` including `完了`; define cancellation and supersession semantics. |
| `ContractAmount` | Currency candidate; amount for this contract row | Currency/precision, tax basis, positive/negative amendments, cancellations, and whether values are original or revised totals. Do not use `EstimatedAmount` or `WorkHistory.Amount` as an automatic source. |
| `SignedOn` | Date-only candidate | Identify the actual signature date source. `LEGACY_FIELD_MAPPING_SF.md` flags `Contract.ContractEndDate` as a semantic mismatch and must not map it here absent PO approval. |
| `EffectiveFrom`, `EffectiveTo` | Optional date-only candidates | Confirm whether source dates exist, boundaries/inclusivity, and whether periods may overlap. |

The current proposal's `Amount` name should be resolved against the explicit `ContractAmount` proposal before schema work. A contract amount is not recognized sales. WorkHistory's old status/date should remain unchanged during any approved transition until a documented aggregation rule and cutover are approved; do not mechanically copy multiple contracts into a single work-level value.

## Cost and gross-margin proposal

No cost basis or cost source is confirmed in the current schema/migration documents. These fields are only candidates pending answers on source, accounting meaning, grain, and retention:

| Proposed field | Proposed type | Required PO decision |
|---|---|---|
| `CostAmount` | Currency, optional | Is this estimated cost, committed cost, actual cost, or a selected snapshot? Identify cost components, tax basis, timing, and whether cost is contract-, work-, or payment-grain. Do not combine multiple bases in one field. |
| `GrossMarginAmount` | Calculated/reporting value candidate: `ContractAmount - CostAmount` | Confirm that contract amount is the approved denominator/basis, and define missing/zero/cancelled/amended contract treatment. May be derived outside the list if the source platform cannot safely calculate it. |
| `GrossMarginRate` | Calculated/reporting value candidate: `(ContractAmount - CostAmount) / ContractAmount` | Confirm formula, scale/rounding, negative values, and zero or blank denominator handling. Do not persist a duplicate derived value unless a consumer requires it and refresh behavior is defined. |

The Issue #95 phrase “粗利率” does not settle whether the numerator is sales recognized on `WorkHistory.Amount` or contracted amount, nor whether actual cost is available. PO/accounting owner must define the measure before dashboard work. Do not add cost fields to AfterService: paid repair work should follow a separately linked WorkHistory record so service handling is not counted again as a financial transaction.

## Salesforce source and retention mapping: unresolved

[`LEGACY_FIELD_MAPPING_SF.md`](../migration/LEGACY_FIELD_MAPPING_SF.md) identifies Contract status, end date, number and account as tentative standard-object candidates, while contract amount/cost have no destination. [`SCHEMA_ADDITIONS_PLAN.md`](../migration/SCHEMA_ADDITIONS_PLAN.md) says Salesforce's real fields and cost source are unverified. [`SF_EXPORT_PLAN.md`](../migration/SF_EXPORT_PLAN.md) is a plan only and lists Contract to existing WorkHistory fields; it does not establish a field dictionary. No export or org access was performed for this specification.

| Source concept | Candidate destination | Current evidence / open mapping |
|---|---|---|
| Contract record ID | `ContractId` or restricted crosswalk | Source API field, preservation need, uniqueness, and retention period unresolved. |
| Contract number | `ContractCode` / proposed `ContractId` | Legacy mapping tentatively maps `Contract.ContractNumber` to `WorkHistory.ContractCode`; whether the value is stable, unique, sensitive, or suitable as a business key is unverified. |
| Contract status | Proposed `Status`; legacy `WorkHistory.ContractStatus` | `Contract.Status` is only a standard-object hypothesis. Actual API name, values, and approved mapping table unresolved. |
| Signature / effective dates | Proposed date fields | `ContractEndDate` is not a signature date. Actual signature/start/end source fields and timezone/date-only semantics unresolved. |
| Customer / opportunity / work references | Proposed lookups and code fields | Actual relationship fields and deleted/unmatched parent handling unresolved; name-only matching is not acceptable. |
| Contract amount | Proposed `ContractAmount` | No verified Salesforce field or other source; currency, tax, amendment, and retention semantics unresolved. |
| Cost components | Proposed `CostAmount` only if one defined basis is approved | No verified Salesforce field or external source. Identify authoritative system/report, component fields, access owner, and retention policy before any migration mapping. |
| Gross margin | Derived candidate | No source field should be assumed; define formula and whether derived values need archival retention. |

Until PO supplies and approves the source dictionary and retention rules, keep every mapping marked **unresolved** and exclude these values from automated migration. Any later export or data access requires the separately approved process in `SF_EXPORT_PLAN.md`; this document does not authorize it.

## Dependencies and decision gates

1. **PO/business definitions:** confirm one-row grain, contract types, status lifecycle, opportunity optionality, contract/work/customer relationship, amendment and cancellation rules, financial measure, and work-level summary/cutover policy.
2. **Source/retention evidence:** PO and Salesforce administrator provide actual API names, descriptions, choices, relationship fields, currencies/date semantics, authoritative cost source, sensitivity classification, and retention/deletion rules. Document a field-by-field approved mapping without real customer values.
3. **Schema proposal:** only after steps 1–2, prepare a separate HIGH schema PR; settle names/types/requiredness/choices/index budget/lookups and update the generated data contract as applicable. Preserve existing fields and choices unless separately approved.
4. **Independent review and static CI:** schema diff and applicable CI, independent review, and synthetic fixtures only. No schema application is authorized here.
5. **Tenant/data gates:** actual tenant application remains behind the separate live approval (#11). Salesforce export and migration require per-run PO/admin approval, an approved restricted destination, and the migration checks/retention policy in the existing migration plan.
6. **Dashboard:** implement contract/cost/margin measures only after the financial definition, approved source, and non-duplicating aggregation are accepted. Existing mock dashboards are not evidence of actual values.

## Evidence references

- Current schema: [`lists.json`](../../provisioning/schema/lists.json), [`CRM_DATA_CONTRACT.md`](../contract/CRM_DATA_CONTRACT.md).
- Existing contract proposal: [`CONTRACTS_LIST_DESIGN.md`](CONTRACTS_LIST_DESIGN.md).
- Opportunity and AfterService designs: [`OPPORTUNITIES_LIST_DESIGN.md`](OPPORTUNITIES_LIST_DESIGN.md), [`AFTER_SERVICE_LIST_DESIGN.md`](AFTER_SERVICE_LIST_DESIGN.md), [`AFTER_SERVICE_MIGRATION_PLAN.md`](AFTER_SERVICE_MIGRATION_PLAN.md).
- Legacy mappings and migration gates: [`LEGACY_TO_V1_MAPPING.md`](../mapping/LEGACY_TO_V1_MAPPING.md), [`LEGACY_FIELD_MAPPING_SF.md`](../migration/LEGACY_FIELD_MAPPING_SF.md), [`SCHEMA_ADDITIONS_PLAN.md`](../migration/SCHEMA_ADDITIONS_PLAN.md), [`SF_EXPORT_PLAN.md`](../migration/SF_EXPORT_PLAN.md).
