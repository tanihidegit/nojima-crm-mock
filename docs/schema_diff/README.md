# schema_diff — offline SharePoint schema diff (read-only)

Compares a JSON **snapshot of the ACTUAL Lists/columns** with every list in `provisioning/schema/lists.json`
(including CustomersV1, Properties, WorkHistory, ActivityLogs and Opportunities, plus future schema lists). It reads two local files. No network, no credentials, no
subprocess, never modifies a list. It never suggests deleting a list or a column.

> Status: verified only against fixtures built from the committed schema. It has **not** been run
> against the real tenant. Field names of the three formats follow the public Graph / SharePoint REST
> documentation; the first real snapshot may reveal differences (the tool then exits 2 or reports
> `*_UNVERIFIABLE`, it does not guess).

```
python tools/schema_diff/schema_diff.py --snapshot snap.json [--schema provisioning/schema/lists.json]
                                        [--fix-plan plan.json] [--json-report report.json] [--allow-unknown]
```

## Exit codes

| code | meaning |
|---|---|
| 0 | match (informational notes allowed) |
| 1 | differences, or a required property the snapshot does not state (unverifiable) |
| 2 | invalid input; nothing was compared |

`--allow-unknown` downgrades *unverifiable* properties to informational. Use it only when you know the
export cannot carry them; unique/indexed are what make seeding idempotent and avoid the 5000-item limit.

## Output (value-free)

Only list/column names, types, flags and schema vocabulary (choice option names, expected defaults from
the schema). No item data, no snapshot values other than internal names and types. Error codes are fixed
strings (`INPUT_NOT_JSON`, `INPUT_TOO_LARGE`, ...) and never echo file content.

Codes: `LIST_MISSING`, `COLUMN_MISSING`, `COLUMN_EXTRA`, `INTERNAL_NAME_MISMATCH`, `TYPE_MISMATCH`,
`CHOICE_MISSING`, `CHOICE_EXTRA`, `LOOKUP_TARGET_MISMATCH`, `LOOKUP_TARGET_UNRESOLVED`, `INDEXED_DIFF`,
`INDEXED_EXTRA`, `UNIQUE_DIFF`, `UNIQUE_UNEXPECTED`, `REQUIRED_DIFF`, `REQUIRED_UNEXPECTED`,
`DEFAULT_DIFF`, and `*_UNVERIFIABLE` (all differences). Column/choice excesses and unexpected indexed flags
are differences too. `LIST_EXTRA` and `DEFAULT_EXTRA` remain informational. The contract is also checked for
more than 20 indexed columns per list, more than 12 Lookup/Person columns in a view, and forbidden `<Neq>`
view query operators (`INDEX_LIMIT_EXCEEDED`, `VIEW_LOOKUP_PERSON_LIMIT_EXCEEDED`, `VIEW_NEQ_FORBIDDEN`).

`INTERNAL_NAME_MISMATCH`: SharePoint encodes non-ASCII display names as `_xNNNN_`. A column whose internal
name is not the one the loader/client uses, but whose display name (or decoded internal name) matches, is
reported with the actual internal name.

## Fix plan (`--fix-plan`)

```json
{"planVersion":1,"destructive":false,"neverDelete":true,"source":{...},
 "actions":[{"action":"add_column","list":"...","column":"...","detail":{...},"destructive":false}],
 "manual":[{"list":"...","column":"...","issue":"TYPE_MISMATCH","advice":"..."}]}
```

Actions: `create_list` (only via the approved provisioning path), `add_column`,
`add_column_with_ascii_internal_name` (the existing column is left in place), `add_choices`, `set_indexed`,
`set_unique`, `set_required`, `set_default`. Type changes, lookup target changes and unverifiable items go
to `manual`. Delete/remove/recreate actions cannot be emitted (guarded by an assertion and a test).
Output files may not overwrite the inputs.

## Snapshot formats and how to produce them read-only

Input: UTF-8 (a BOM is accepted); other encodings are refused. Limits: 5 MiB, depth 24, 200 lists,
1000 columns per list. Duplicate keys, NaN/Infinity are refused.

### (a) Microsoft Graph — `graph`

Graph Explorer (signed in as the operator; permission `Sites.Read.All`), a **GET** only:

```
GET https://graph.microsoft.com/v1.0/sites/{site-id}/lists?$expand=columns
```

Save the response body as is (no `format` key; has `value`). Lists are matched by `name` or by the URL name
in `webUrl`; lookup targets are resolved through `listId`. Facets read: text/choice/dateTime/number/currency/
lookup/boolean/personOrGroup, `indexed`, `enforceUniqueValues`, `required`, `defaultValue.value`.

### (b) SharePoint REST — `sharepoint-rest`

In a browser tab on the site (signed in), open, per list (GET, read-only):

```
https://<tenant>.sharepoint.com/sites/<site>/_api/web/lists/getbyurl('Lists/<ListUrlName>')/fields?$select=InternalName,Title,TypeAsString,Required,Indexed,EnforceUniqueValues,Choices,DefaultValue,LookupList,LookupField,Hidden,ReadOnlyField&$format=json
```

Wrap each response:

```json
{"format":"sharepoint-rest","lists":[{"internalName":"<list url name>","id":"<list guid, for lookups>","fields":{ ...response... }}]}
```

### (c) Simple (PnP / UI export) — `simple`

```json
{"format":"simple","lists":[{"internalName":"Properties","columns":[
  {"internalName":"...","displayName":"...","type":"Text|Note|Choice|DateTime|Number|Currency|Lookup|Boolean|User",
   "required":false,"indexed":true,"unique":false,"choices":["..."],"default":null,
   "lookupList":"...","lookupField":"..."}],"views":[{"name":"...","query":"<Where>...</Where>"}]}]}
```

Produce it from PnP PowerShell (read-only `Get-PnPField -List <list>`), mapping `InternalName`, `Title`,
`TypeAsString`, `Required`, `Indexed`, `EnforceUniqueValues`, `Choices`, `DefaultValue`; include view names and CAML queries when available. Omit a key (or use
`null`) when the export does not know it: it is then reported as unverifiable, never assumed.
In particular, an unknown `required` flag is reported as `REQUIRED_UNVERIFIABLE` even when the contract marks
the column optional; `--allow-unknown` downgrades this to informational.

## Tests

`python -I tools/schema_diff/tests/test_schema_diff.py` — fixtures for each discrepancy class, a clean match
in all three formats, hostile input (huge, deep, non-UTF8, UTF-16, BOM, duplicate keys), AST policy tests
(no network/process imports, sockets blocked) and mutation tests that run mutated copies of the tool and
require the suite's assertions to catch each mutant.
