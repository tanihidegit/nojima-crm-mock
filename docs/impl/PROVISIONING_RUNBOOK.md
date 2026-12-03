# Provisioning runbook (Issue #22)

Status: tooling only. It has NOT been executed against any tenant or site.

## Rules that cannot be relaxed

1. Never run against the demo/production site (`/sites/nojima-crm-mock`) or the tenant root. Both are hard-denied in `provision.py` and `Invoke-Provision.ps1`; an allowlist entry or approval cannot override this.
2. Only additive operations: create list, add field, set index, create view. Nothing is deleted; existing objects are skipped.
3. Real runs need `-Execute` and `-ApprovalRef 'PO-APPROVED:<issue/comment ref>'`.

## Components

| File | Role |
|---|---|
| `tools/provision/provision.py` | Stdlib-only planner and guard. Validates a schema, emits a deterministic ordered plan. Never touches the network. |
| `tools/provision/Invoke-Provision.ps1` | PnP.PowerShell executor. Dry-run by default. |
| `tools/provision/allowed_sites.txt` | Allowlist; committed with a placeholder that matches no real site. |
| `tools/provision/test_provision.py` | Unit tests for the guard and planner. |

Plan order: create lists -> add plain fields -> add Lookup fields -> indexes -> views. The phases allow Lookup cycles among lists in one plan.

## Explicit list subsets

The planner still plans the full schema when `--lists` is omitted, preserving the
original behavior. For a bounded rollout, pass a comma-separated allowlist;
only those lists can appear as mutation targets in the plan:

```text
python tools/provision/provision.py --schema provisioning/schema/lists.json --lists Properties,WorkHistory,Opportunities,ActivityLogs,AfterService,Vendors,SubcontractAssignments --out tools/provision/out/subset-plan.json
pwsh tools/provision/Invoke-Provision.ps1 -PlanPath tools/provision/out/subset-plan.json -TargetSiteUrl <approved sandbox URL> -Lists Properties,WorkHistory,Opportunities,ActivityLogs,AfterService,Vendors,SubcontractAssignments
```

Scoped plans declare `scope.lists` and `scope.dependencyOnlyLists`. The executor
requires `-Lists` and requires an exact match with the plan's mutation allowlist;
it rejects steps outside that scope. Dependency-only Lookup targets are never
created or modified by the plan and must already exist on the destination site
with the referenced plain field. For the seven-list example above,
`CustomersV1` is dependency-only. If any referenced dependency is not already
present and verified, stop; do not add it to the execution allowlist without
regenerating and reviewing the plan.

Scoped plans also include `scope.dependencyListTitles`, mapping each
dependency-only internal name to its schema display title. The executor checks
this optional mapping and resolves the existing list by that title before its
internal-name URL fallbacks; older scoped plans may omit the mapping. This
supports sites where list URLs are `/Lists/V1`, `/Lists/List`, or `/Lists/List1`
while their visible titles are Japanese. Lookup `ShowField` targets are limited
to SharePoint `Text`, `Number`, `DateTime`, and `Counter` fields; other types
fail preflight before any plan mutation.

Lookup cycles among selected lists are supported by the phase ordering: all
selected lists are created first, then all plain fields, then all Lookup
fields. This does not permit a dependency-only list to be missing. Stage names
are not inferred from schema order; each explicitly scoped plan is a stage.

Choice fields carry their validated `default` (specifically `CustomersV1.DedupState` default `通常`) into the plan; the executor applies it via standard XML schema (`<Default>...</Default>`) with `Add-PnPFieldFromXml` upon creation. Lookup fields strictly reject `default`.

## Scope and PR #29 Restrict design boundary

This change is strictly confined to carrying and applying valid Choice field defaults in the planner and executor.
1. PR #29 Restrict design: relationship-delete behavior (preventing parent deletion when children exist) stays OUT of this PR and remains documented for a separate future schema v2 Draft PR. Neither the planner nor the executor configures `RelationshipDeleteBehavior`, and `Cascade` is never emitted.
2. Lookup fields reject `default` in both planner schema validation and executor plan validation.

## SharePoint live-validation readiness (V1-V24)

- **V14 Readiness**: `DedupState=通常` filter and default handling (referenced in `docs/impl/STANDARD_SP_SPEC.md` V14 and PR #30 schema) is now fully supported by the guarded planner and executor. Provisioning `CustomersV1` in the sandbox will configure `通常` as the field default, eliminating schema-executor drift and enabling V14 live validation in the sandbox.
- **V1-V24 Status**: All tenant live-validation checks (V1〜V24), Entra admin consent, sandbox creation, and synthetic seed loading remain BLOCKED until formal PO approval. No tenant was connected to during this implementation.

## Prerequisites (before any real run)

- PO approves a dedicated sandbox site and records it on Issue #22 (a comment gives the `PO-APPROVED:` reference).
- 要確認: PnP.PowerShell (7.x on PowerShell 7) installed, and an Entra app registration (`-ClientId`) with admin consent for the delegated SharePoint permissions PnP needs. Who grants consent in this tenant is unconfirmed.
- 要確認: the executing account is owner (or has Manage Lists / Design rights) on the sandbox site.
- Schema file `provision/schema/lists.json` merged (produced separately in Issue #22).

## Procedure (after approval)

1. Plan and validate (no network):
   `python tools/provision/provision.py --schema provision/schema/lists.json --out tools/provision/out/plan.out.json`
2. Only after PO final approval, edit `allowed_sites.txt` (never before). The exact URL is `https://<tenant>.sharepoint.com/sites/nojima-crm-sandbox`; watch the spelling (`nojima`, not `noijma` - a misspelling is refused as not in the allowlist, and a wrongly spelled entry would silently target nothing or a different site). Edit `allowed_sites.txt` in a reviewed commit: replace `<tenant>` with the tenant name. Entries are exact site URLs (wildcards are rejected; the name must contain `sandbox` and not `mock`). Do not add the demo site (it would be denied anyway).
3. Dry run (default, no connection):
   `pwsh tools/provision/Invoke-Provision.ps1 -PlanPath tools/provision/out/plan.out.json -TargetSiteUrl <sandbox url>`
4. Optional gate check in Python: `provision.py --schema ... --check-site <url> --allowlist tools/provision/allowed_sites.txt`.
5. Execute:
   `pwsh tools/provision/Invoke-Provision.ps1 -PlanPath tools/provision/out/plan.out.json -TargetSiteUrl <sandbox url> -ClientId <app id> -Execute -ApprovalRef 'PO-APPROVED:#22-issuecomment-<id>'`
6. Re-run step 5 to confirm idempotency: every step should log `skipped-exists`.
7. Attach the change log (written to `tools/provision/out/provision-changelog-*.jsonl`; the whole `out/` directory is git-ignored, as is the plan output) to Issue #22 after removing anything sensitive.

During `-Execute`, the executor first probes the exact approved site without
automatically following redirects, validates a redirect Location only when it
normalizes to that same approved site, then validates `Get-PnPWeb.Url` after
connection. Any missing, cross-tenant, demo, or path-mismatched URL causes a
disconnect before the first provisioning mutation. This deliberately fails
closed: a SharePoint redirect to a page URL rather than the site root must be
resolved with the tenant owner before execution, not bypassed locally.

## Rollback

The tool never deletes. To roll back, a site owner manually deletes the lists listed as `created` in the change log (sandbox site only), then empties them from the site Recycle Bin if required. Because the sandbox is disposable, deleting the whole sandbox site is also an option. Fields and views are removed together with their list. Objects reported `skipped-exists` were not created by the run and must not be removed.

## Known limits

- 要確認: lists are addressed by display title after creation and existing lists are looked up by title, `Lists/<internalName>` and internalName. Re-run detection when `name` differs from `internalName` is therefore best-effort and NOT verified against a real site; confirm on the sandbox that a second run logs `skipped-exists` before relying on idempotency.
- Plan values (names, types, lookup targets, view fields) are validated against an allowed-character set in PowerShell before anything is embedded in XML or URLs; invalid UTF-8 in the plan, schema or allowlist is rejected in both Python and PowerShell.
- An existing field/list is never reconciled with the schema; drift is not reported beyond `skipped-exists`.
- Indexes are applied only to fields created in the same run.
- Connection-time redirect behavior and PnP authentication remain unverified
  against a tenant. The executor accepts only the exact approved site root at
  the pre-connect and post-connect guards; validate the tenant's normal
  sandbox endpoint in an approved dry-run before a live execution.
- PowerShell guard logic mirrors the Python guard but is only syntax-checked, not executed, in this change (要確認: run it once in dry-run mode on a developer machine).
