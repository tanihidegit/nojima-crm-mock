# views_gen — offline generator for standard SharePoint views and column formatting (Refs #22)

Inputs: `provisioning/schema/lists.json` (PR #25) and the views spec (`tools/views_gen/fixtures/spec/*_views.json` + `link_patterns.json`; `docs/impl/views` if present).
Outputs (committed, reviewed by humans): `provisioning/views/views.json`, `provisioning/views/column_formatting/*.json` (there is no `tools/views_gen/fixtures/out/` directory).

```
python -I tools/views_gen/generate.py --schema provisioning/schema/lists.json --spec-dir tools/views_gen/fixtures/spec --out provisioning/views          # write outputs (deterministic)
python -I tools/views_gen/generate.py --schema provisioning/schema/lists.json --spec-dir tools/views_gen/fixtures/spec --out provisioning/views --check  # exit 1 if committed outputs differ from regeneration
python -I tools/views_gen/validate.py            # validate committed outputs against the schema
python -I tools/views_gen/tests/test_views_gen.py
```

- Link URLs are **parameters**: `--pattern NAME=TEMPLATE` where the template is site-relative and starts with
  `{web}/` (placeholders `{ItemId} {Title} {CustomerId} {PropertyId} {CustomerLookupId} {PropertyLookupId} {CurrentField}`). Absolute URLs and tenant hosts are
  rejected; the formatting uses `@currentWeb`. Names: `customer_karte`, `customer_lookup_karte`,
  `customer_code_fallback`, `customer_to_work`, `customer_to_properties`, `customer_id_to_properties`,
  `customer_id_to_work`, `customer_id_to_opportunities`, `property_lookup_detail`, `property_code_fallback`,
  `property_to_work` (e.g., on `nojima-crm-sandbox`
  where the customer list URL is `/Lists/V1`, override `customer_lookup_karte` / `customer_code_fallback` via `--pattern`).
  For `CustomerCode` links, the fallback URL guards `@currentField` with SharePoint v2 `indexOf` checks (rejecting
  empty values and `& # ? % = + / \ space`) and falls back to the unfiltered list URL when unsafe characters are present.
- Every view and format carries `status: unverified`. Unverified SharePoint behaviours: CAML element order/validity in
  a real view, URL filter behaviour (`FilterField1`/`FilterValue1`), formatting on the Title column, list view
  threshold behaviour, Or-filter index use, the 12-lookup-per-view limit, and full conformance with Microsoft's
  column-formatting JSON schema (the validator checks a documented subset only; the schema is not vendored).
- There is no apply/execute code and no network access. Applying views/formatting needs a separate PR with PO approval.
- Board view formatting (`provisioning/views/view_formatting/*.board.json`, e.g. `WorkHistory.ProgressBoard.board.json` for `進捗管理ボード`) and `WorkHistory.PropertyCode.column.json` support `--pattern` overrides `property_lookup_detail`, `property_code_fallback`, and `customer_code_fallback` (using `{PropertyLookupId}` / `{CurrentField}`), with SharePoint v2 `indexOf` query-injection guards and `position: relative; z-index: 2` card-surface links.
- `CustomersV1.CustomerId.column.json` renders `@currentField` as a detail link (`customer_karte`, `DispForm.aspx?ID=[$ID]`) alongside quick-filter links (`物件` / `工事` / `商談`, all guarded by SharePoint v2 `indexOf` checks with unfiltered `AllItems.aspx` fallback). Default SSOT URLs use `/Lists/CustomersV1/`, `/Lists/Properties/`, `/Lists/WorkHistory/`, and `/Lists/Opportunities/` (`FilterField1=CustomerCode&FilterValue1=@currentField&FilterType1=Text`); for `nojima-crm-sandbox` override via `--pattern`:
  - `customer_karte={web}/Lists/V1/DispForm.aspx?ID={ItemId}`
  - `customer_id_to_properties={web}/Lists/List/AllItems.aspx?FilterField1=CustomerCode&FilterValue1={CurrentField}&FilterType1=Text`
  - `customer_id_to_work={web}/Lists/List1/AllItems.aspx?FilterField1=CustomerCode&FilterValue1={CurrentField}&FilterType1=Text`
  - `customer_id_to_opportunities={web}/Lists/Opportunities/AllItems.aspx?FilterField1=CustomerLookup&FilterValue1={Title}&FilterType1=Lookup` (`[$Title]` is automatically wrapped in a full `indexOf` guard and verified by `validate.py`).
