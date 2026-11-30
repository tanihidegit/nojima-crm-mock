# views_gen — offline generator for standard SharePoint views and column formatting (Refs #22)

Inputs: `provisioning/schema/lists.json` (PR #25), `docs/impl/views/*_views.json` and `link_patterns.json` (PR #26).
Outputs (committed, reviewed by humans): `provisioning/views/views.json`, `provisioning/views/column_formatting/*.json`.

```
python -I tools/views_gen/generate.py            # write outputs (deterministic)
python -I tools/views_gen/generate.py --check    # exit 1 if committed outputs differ from regeneration
python -I tools/views_gen/validate.py            # validate committed outputs against the schema
python -I tools/views_gen/tests/test_views_gen.py
```

- Link URLs are **parameters**: `--pattern NAME=TEMPLATE` where the template is site-relative and starts with
  `{web}/` (placeholders `{ItemId} {CustomerId} {PropertyId} {CustomerLookupId} {CurrentField}`). Absolute URLs and tenant hosts are
  rejected; the formatting uses `@currentWeb`. Names: `customer_karte`, `customer_lookup_karte`,
  `customer_code_fallback`, `customer_to_work`, `customer_to_properties`, `property_to_work` (e.g., on `nojima-crm-sandbox`
  where the customer list URL is `/Lists/V1`, override `customer_lookup_karte` / `customer_code_fallback` via `--pattern`).
- Every view and format carries `status: unverified`. Unverified SharePoint behaviours: CAML element order/validity in
  a real view, URL filter behaviour (`FilterField1`/`FilterValue1`), formatting on the Title column, list view
  threshold behaviour, Or-filter index use, the 12-lookup-per-view limit, and full conformance with Microsoft's
  column-formatting JSON schema (the validator checks a documented subset only; the schema is not vendored).
- There is no apply/execute code and no network access. Applying views/formatting needs a separate PR with PO approval.
