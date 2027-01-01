# views_gen — offline generator for standard SharePoint views and column formatting (Refs #22)

Inputs: `provisioning/schema/lists.json` (PR #25) and the views spec (`tools/views_gen/fixtures/spec/*_views.json` + `link_patterns.json`; `docs/impl/views` if present).
Outputs (committed, reviewed by humans): `provisioning/views/views.json`, `provisioning/views/column_formatting/*.json`, `provisioning/views/view_formatting/*.board.json` (there is no `tools/views_gen/fixtures/out/` directory).

```
python -I tools/views_gen/generate.py --schema provisioning/schema/lists.json --spec-dir tools/views_gen/fixtures/spec --out provisioning/views          # write outputs (deterministic)
python -I tools/views_gen/generate.py --schema provisioning/schema/lists.json --spec-dir tools/views_gen/fixtures/spec --out provisioning/views --check  # exit 1 if committed outputs differ from regeneration
python -I tools/views_gen/validate.py            # validate committed outputs against the schema
python -I tools/views_gen/tests/test_views_gen.py
```

- Link URLs are **parameters**: `--pattern NAME=TEMPLATE` where the template is site-relative and starts with
  `{web}/` (placeholders `{ItemId} {Title} {CustomerId} {PropertyId} {OpportunityId} {CustomerLookupId} {PropertyLookupId} {OppCustomerLookupId} {CurrentField}`). Absolute URLs and tenant hosts are
  rejected; the formatting uses `@currentWeb`. Names: `customer_karte`, `customer_lookup_karte`,
  `customer_code_fallback`, `customer_to_work`, `customer_to_properties`, `customer_id_to_properties`,
  `customer_id_to_work`, `customer_id_to_opportunities`, `customer_id_to_after_service`,
  `property_detail`, `property_id_to_work`, `property_id_to_after_service`, `property_lookup_detail`,
  `property_code_fallback`, `property_to_work`, `opportunity_detail`, `opportunity_customer_lookup`, `after_service_detail` (e.g., on `nojima-crm-sandbox`
  where the customer list URL is `/Lists/V1`, override `customer_lookup_karte` / `customer_code_fallback` via `--pattern`).
  For `CustomerCode` links, the fallback URL guards `@currentField` with SharePoint v2 `indexOf` checks (rejecting
  empty values and `& # ? % = + / \ space`) and falls back to the unfiltered list URL when unsafe characters are present.
- Every view and format carries `status: unverified`. Unverified SharePoint behaviours: CAML element order/validity in
  a real view, URL filter behaviour (`FilterField1`/`FilterValue1`), formatting on the Title column, list view
  threshold behaviour, Or-filter index use, the 12-lookup-per-view limit, and full conformance with Microsoft's
  column-formatting JSON schema (the validator checks a documented subset only; the schema is not vendored).
- There is no apply/execute code and no network access. Applying views/formatting needs a separate PR with PO approval.
- Board view formatting (`provisioning/views/view_formatting/*.board.json`):
  - `WorkHistory` `進捗管理ボード` is Kanban: its CAML deliberately omits `GroupBy` so `RenderListDataAsStream` returns cards; it keeps the 8 active `WorkStatus` values OR `CompletedOn >= Today-730`, ordered by `StartDate` ascending. Read-only live preflight returned 42 cards for this query (31 dated handovers + 11 ongoing); adding `GroupBy WorkStatus` returned only 4 collapsed headers.
  - `WorkHistory.ProgressBoard.board.json` (`進捗管理ボード`) and `WorkHistory.PropertyCode.column.json` support `--pattern` overrides `property_lookup_detail`, `property_code_fallback`, and `customer_code_fallback` (using `{PropertyLookupId}` / `{CurrentField}`), with SharePoint v2 `indexOf` query-injection guards and `position: relative; z-index: 2` card-surface links.
  - `CustomersV1.StatusBoard.board.json` (`顧客ステータス別ボード`): card-surface `sp-card-defaultClickButton` (`customRowAction: defaultClick`) + direct `CustomerId` link (`position: relative; z-index: 2`, `DispForm.aspx?ID=[$ID]`, overridable via `--pattern customer_karte=...`).
  - `Opportunities.SalesPhaseBoard.board.json` (`営業フェーズ別ボード`): card-surface `sp-card-defaultClickButton` + direct `OpportunityId` link (`z-index: 2`, `DispForm.aspx?ID=[$ID]`) + direct Customer Lookup link (`z-index: 2`, SSOT `Opportunities.CustomerId` Lookup → `DispForm.aspx?ID=[$CustomerId.lookupId]` with guarded `[$CustomerCode]` fallback to `CustomersV1/AllItems.aspx`). On `nojima-crm-sandbox` (where the customer list URL is `/Lists/V1` and the Lookup internal name is `CustomerLookup`), override list URLs via `--pattern opportunity_customer_lookup=...` / `--pattern customer_code_fallback=...`.
  - `AfterService.StatusBoard.board.json` (`対応状況別ボード`): card-surface `sp-card-defaultClickButton` + direct `AfterServiceId` detail link (`DispForm.aspx?ID=[$ID]`), grouped by the schema's `Status` choice field.
  - `PropertyInspection.InspectionBoard.board.json` (`点検予定ボード`): card-surface `sp-card-defaultClickButton` displaying `Title` / `InspectionId` / `PropertyCode` / `CustomerCode` / `ScheduledOn` / `InspectionStatus` / `Inspector`, grouped by indexed `InspectionType` and filtered by indexed `ScheduledOn` (`Today+0..Today+730`) AND `InspectionStatus = 予定` to stay under the SharePoint 5,000-item list view threshold.
- Column quick-link formatters (all pill links guarded by SharePoint v2 `indexOf` checks with unfiltered `AllItems.aspx` fallback):
  - `CustomersV1.CustomerId.column.json`: `@currentField` detail link (`customer_karte`, `DispForm.aspx?ID=[$ID]`) + `物件` / `工事` / `商談` / `ｱﾌﾀｰ` pills (`FilterField1=CustomerCode&FilterValue1=@currentField&FilterType1=Text`). For `nojima-crm-sandbox` override via `--pattern`:
    - `customer_karte={web}/Lists/V1/DispForm.aspx?ID={ItemId}`
    - `customer_id_to_properties={web}/Lists/List/AllItems.aspx?FilterField1=CustomerCode&FilterValue1={CurrentField}&FilterType1=Text`
    - `customer_id_to_work={web}/Lists/List1/AllItems.aspx?FilterField1=CustomerCode&FilterValue1={CurrentField}&FilterType1=Text`
    - `customer_id_to_opportunities={web}/Lists/Opportunities/AllItems.aspx?FilterField1=CustomerLookup&FilterValue1={Title}&FilterType1=Lookup` (`[$Title]` is automatically wrapped in a full `indexOf` guard and verified by `validate.py`)
    - `customer_id_to_after_service={web}/Lists/AfterService/AllItems.aspx?FilterField1=CustomerCode&FilterValue1={CurrentField}&FilterType1=Text`
  - `Properties.PropertyId.column.json`: `@currentField` detail link (`property_detail`, `DispForm.aspx?ID=[$ID]`) + `工事` (`property_id_to_work`) / `ｱﾌﾀｰ` (`property_id_to_after_service`) pills (`FilterField1=PropertyCode&FilterValue1=@currentField&FilterType1=Text`, `--pattern` overridable).
  - `Opportunities.OpportunityId.column.json`: `@currentField` detail link (`opportunity_detail`, `DispForm.aspx?ID=[$ID]`, `target="_blank"`).
  - `AfterService.AfterServiceId.column.json`: `@currentField` detail link (`after_service_detail`, `DispForm.aspx?ID=[$ID]`, `target="_blank"`).
