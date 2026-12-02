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
