# Canvas CRM v0.1 implementation blueprint

**Status:** design only; no Canvas app or SharePoint changes are included.  
**Evidence date:** 2026-12-03.  
**Scope:** customer search and detail with related properties and work history.

## Purpose and boundaries

This document turns the minimum-screen design from Item #77 into an implementation blueprint, informed by the read-only inventory in [the 2026-12-03 sandbox evidence](../../evidence/powerapps-sandbox-inventory-20261203.md). The inventory observed five SharePoint lists, but this v0.1 app uses only the customer, property, and work-history data sources. Opportunities and after-service are out of scope.

The repository's logical data-source names are `CustomersV1`, `Properties`, and `WorkHistory`. The inventory's observed SharePoint display names and URL segments do not match those logical names in every case. Resolve and verify the actual site/list bindings before connecting a future app; do not infer that the intended sources are already connected.

No real customer records are included here. This is a design artifact, not evidence that an app exists or that any formula, connection, permission, or runtime behavior has been tested.

## v0.1 screen and navigation design

1. **Customer search** — search by customer name and, where appropriate, exact business `CustomerId`. Show the customer name and business ID so that similarly named people can be distinguished.
2. **Customer detail** — show the selected customer's basic identity and business ID. Provide a clear-selection action that returns to search and clears the selected customer state.
3. **Related properties** — filter `Properties` using the selected customer's `CustomerCode`; show `PropertyId` as the business identifier and the related address/description fields only if present and approved for the eventual app.
4. **Work-history timeline** — filter `WorkHistory` using the selected customer's `CustomerCode`, order by `CompletedOn` descending with a stable secondary order such as `WorkId`, and show `WorkId`, work title, status, and relevant dates. A property context may further narrow work history using `PropertyCode` when a property is selected.

The navigation path is **customer search/select → customer detail → related Properties → WorkHistory timeline**. Keep the selected `CustomerId` as the identity anchor. `CustomerCode` is the intended related-record filter key in the minimum design. On clear-selection, clear the selected customer and property context so that stale related rows are not displayed.

## Data sources and relationship assumptions

Use data sources in this order: `CustomersV1` → `Properties` → `WorkHistory`. The inventory recorded required/indexed/unique customer and property/work business keys for the first three observed lists. It also recorded native Customer and Property lookups plus text code columns on related lists. These observations support the proposed design but do not establish that the source list names, lookup targets, or current repository schema are identical.

Before implementation, verify in the target site and against the current schema contract:

- Which actual list corresponds to each logical source (`CustomersV1`, `Properties`, `WorkHistory`), including URL segment and internal column names.
- Whether the Customer lookup points to the intended customer item and whether its configured lookup field is the business `CustomerId` or another field.
- Whether the Property lookup points to the intended `PropertyId` and whether its item relationship agrees with `PropertyCode`.
- Whether `CustomerCode` on Properties and WorkHistory equals the selected customer's `CustomerId` business key, and whether `PropertyCode` on WorkHistory equals the related property's `PropertyId`.
- Whether key required/indexed/unique settings and the relevant source columns remain as observed. Do not use SharePoint numeric item IDs as business identifiers.
- Whether create/update paths keep each native lookup and its corresponding text code aligned. A mismatch should be surfaced and corrected at the owning workflow, not silently hidden by the screen.

Keep native Customer/Property lookups and their `CustomerCode`/`PropertyCode` text fields aligned. Display the business IDs as lookup labels where the actual connector schema permits it. The concrete Power Fx lookup-record shape is unverified and must be inspected in the connected app before using `.Id`, `.Value`, or expanded lookup fields.

Contract-to-WorkHistory creation remains with the existing Flow-Core process. Canvas v0.1 must not duplicate that creation flow. Preserve the selected Property/`PropertyCode` consistency, target status, and `WorkId` when that existing process is used.

## Power Fx filtering and delegation guidance

Treat delegation as a correctness requirement for lists that can grow. Write filters that SharePoint can execute server-side, verify every formula in Power Apps Studio against the actual data types and connector, and resolve all delegation warnings before release. A nondelegable expression may only process the configured local row limit and omit matching rows beyond it; increasing that limit does not establish complete results. See Microsoft's [delegation overview](https://learn.microsoft.com/en-us/power-apps/maker/canvas-apps/delegation-overview) and [SharePoint connector guidance](https://learn.microsoft.com/en-us/power-apps/maker/canvas-apps/connections/connection-sharepoint-online) for the current supported operations.

Illustrative formulas (candidate patterns only; validate names, types, and delegation in the target app):

```powerfx
// Customer name prefix search; StartsWith on a SharePoint text column is
// a candidate delegated pattern. Confirm in Studio for the bound source.
Filter(CustomersV1, StartsWith(Title, txtCustomerSearch.Text))

// Exact business-key match for related properties.
Filter(Properties, CustomerCode = varSelectedCustomer.CustomerId)

// Exact business-key match and descending timeline for a customer.
SortByColumns(
    Filter(WorkHistory, CustomerCode = varSelectedCustomer.CustomerId),
    "CompletedOn",
    SortOrder.Descending
)
```

Guidance for implementation:

- Prefer simple equality filters on verified text business keys and a prefix search (`StartsWith`) on a verified text name column. Confirm the full expression is delegated for the SharePoint connector and column type.
- Avoid `Search`/substring matching, local collection filtering, `ClearCollect` of entire lists, and transforming the source column inside the predicate as the default search strategy. These can move work client-side or prevent delegation.
- Avoid filtering related lists by an assumed complex lookup shape until the actual lookup object and delegation support are verified. Filtering by the agreed text business key is the v0.1 design, subject to key consistency checks above.
- Apply the server-side `Filter` before any local shaping. If combining conditions, validate that each operator and field combination is delegated; a formula is only safe when the whole query delegates.
- Use Studio delegation warnings, representative records beyond the configured row limit, and Monitor/query inspection during implementation. Record the tested formula and source schema; no such runtime validation is claimed by this blueprint.

Microsoft notes that delegation support varies by data source and expression; the official [StartsWith reference](https://learn.microsoft.com/en-us/power-platform/power-fx/reference/function-startswith) also directs makers to check delegation warnings. Recheck current documentation and Studio behavior during implementation.

## Acceptance checks for a later implementation

- All three sources resolve to the verified lists and expected columns; the other two inventory lists are not added to v0.1.
- Search can find matching customers beyond the local row limit, and all customer/property/work-history queries show no delegation warning for the chosen source schema.
- Selecting a customer displays only rows whose verified business relationship matches that customer; selecting a property further narrows timeline rows consistently.
- Clear-selection removes customer and property context and empties related galleries.
- Business IDs are visible and stable; native lookup and text code values agree for displayed relationships.
- WorkHistory creation remains in Flow-Core and preserves Property/`PropertyCode`, target status, and `WorkId` expectations.
- Licensing, permissions, sharing/distribution, and live behavior are established separately for the actual environment before rollout.

## Unverified items

The following are **not established by Items #75 or #77**: whether a Canvas app exists or is connected; actual lookup-record shape in Power Fx; delegation of any final formula; user/service permissions; Power Apps licensing; app distribution/sharing; and live behavior, including writes, refresh, performance, and workflow interaction. These require separate authorized verification. This documentation task did not connect to Power Apps or SharePoint and did not change lists, apps, or permissions.
