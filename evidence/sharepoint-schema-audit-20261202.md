# SharePoint schema audit evidence — 2026-12-02

## Scope and method

- Target: the `AfterService` (アフター管理) list on `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` only.
- Audit date: 2026-12-02.
- Method: read-only review of the SharePoint UI column list and the `Status` choice settings, compared with the `AfterService` definition in `origin/main:provisioning/schema/lists.json` at audit time.
- No SharePoint data was exported. No user data was recorded.
- This is a partial audit of one list. It does not establish that the other six lists, or the full schema of `AfterService`, were audited.

## Confirmed observations

- The `AfterService` list GUID shown during the audit was `6d279634-c169-4acd-9e54-212dd861bd5a`.
- `RelatedWork` (Lookup → `WorkHistory.WorkId`) and `AssignedToPerson` (User) are present in the `AfterService` schema definition but were not present in the UI column list reviewed.
- The `Status` choice values observed in the UI match the values in the schema definition.

## Not confirmed

- Choice values for other choice columns were not confirmed.
- Lookup targets other than the `RelatedWork` target stated above were not confirmed.
- List item counts were not confirmed.
- No conclusions are recorded here about other lists, complete schema parity, or unobserved settings.

## Read-only follow-up — 2026-12-03

- Recorded at: 2026-12-03 04:24:24 JST. The exact time of the REST request was not retained; its execution date is recorded as 2026-12-03 JST.
- Source: existing local session, direct read-only GET to `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/_api/web/lists(guid'274d16a4-25c7-426c-9df6-236f291cb48e')/fields?$select=Title,InternalName,TypeAsString,Required,Choices,LookupList,LookupField`.
- Properties target: GUID `274d16a4-25c7-426c-9df6-236f291cb48e`; the request returned HTTP 403. No column metadata was obtained, so no comparison against `schema/lists.json` was performed.
- WorkHistory target: GUID `37f87192-e9ee-43cc-9260-83211c84a63e`; no request was made because authenticated REST access was not established.
- Not performed: authentication bypass or renewal, browser interaction, retrieval of list items, item counts, row data, or personal information; any SharePoint write; comparison of these two lists' columns or views. No new Opportunities query was made in this follow-up.
- Remaining unverified: Properties and WorkHistory column names, internal names, types, required flags, choice values, lookup source/field, view definitions, and comparison against the provisioning schema.
