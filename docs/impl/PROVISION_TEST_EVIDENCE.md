# Provisioning test evidence (Issue #22)

No CI. Tests run locally (Python 3.13, PowerShell 7.7.0). The executor was NOT run; only parsed.

## Command

    python -m unittest tools/provision/test_provision.py -v

## Output (updated after review fixes: 28 tests)

```
test_approval_never_overrides_site_guard (tools.provision.test_provision.Approval.test_approval_never_overrides_site_guard) ... ok
test_default_is_dry_run (tools.provision.test_provision.Approval.test_default_is_dry_run) ... ok
test_missing_or_bad_approval_rejected (tools.provision.test_provision.Approval.test_missing_or_bad_approval_rejected) ... ok
test_valid_approval_accepted (tools.provision.test_provision.Approval.test_valid_approval_accepted) ... ok
test_executor_validates_plan_values_and_is_exact_match (tools.provision.test_provision.ExecutorStaticChecks.test_executor_validates_plan_values_and_is_exact_match) ... ok
test_guards_present (tools.provision.test_provision.ExecutorStaticChecks.test_guards_present) ... ok
test_no_destructive_cmdlets (tools.provision.test_provision.ExecutorStaticChecks.test_no_destructive_cmdlets) ... ok
test_no_embedded_secrets_or_local_paths (tools.provision.test_provision.ExecutorStaticChecks.test_no_embedded_secrets_or_local_paths) ... ok
test_cli_refuses_demo_site (tools.provision.test_provision.Planner.test_cli_refuses_demo_site) ... REFUSED: demo/production site is hard-denied
ok
test_dry_run_makes_no_network_calls (tools.provision.test_provision.Planner.test_dry_run_makes_no_network_calls) ... REFUSED: site is not in the allowlist
ok
test_idempotent_plan (tools.provision.test_provision.Planner.test_idempotent_plan) ... ok
test_lookup_target_list_created_before_lookup_field (tools.provision.test_provision.Planner.test_lookup_target_list_created_before_lookup_field) ... ok
test_phase_order_and_seq (tools.provision.test_provision.Planner.test_phase_order_and_seq) ... ok
test_plan_is_non_destructive (tools.provision.test_provision.Planner.test_plan_is_non_destructive) ... ok
test_source_has_no_network_imports (tools.provision.test_provision.Planner.test_source_has_no_network_imports) ... ok
test_unique_and_index_steps (tools.provision.test_provision.Planner.test_unique_and_index_steps) ... ok
test_cli_rejects_invalid_schema (tools.provision.test_provision.SchemaValidation.test_cli_rejects_invalid_schema) ... REFUSED: schemaVersion must be 1
ok
test_invalid_schemas_rejected (tools.provision.test_provision.SchemaValidation.test_invalid_schemas_rejected) ... ok
test_non_dict_schema (tools.provision.test_provision.SchemaValidation.test_non_dict_schema) ... ok
test_bad_allowlist_patterns_rejected (tools.provision.test_provision.SiteGuard.test_bad_allowlist_patterns_rejected) ... ok
test_committed_allowlist_is_placeholder_only (tools.provision.test_provision.SiteGuard.test_committed_allowlist_is_placeholder_only) ... ok
test_demo_denied_variants (tools.provision.test_provision.SiteGuard.test_demo_denied_variants) ... ok
test_invalid_utf8_rejected (tools.provision.test_provision.SiteGuard.test_invalid_utf8_rejected) ... REFUSED: 'utf-8' codec can't decode byte 0xff in position 27: invalid start byte
ok
test_non_allowlisted_denied (tools.provision.test_provision.SiteGuard.test_non_allowlisted_denied) ... ok
test_non_https_and_malformed_denied (tools.provision.test_provision.SiteGuard.test_non_https_and_malformed_denied) ... ok
test_sandbox_allowed (tools.provision.test_provision.SiteGuard.test_sandbox_allowed) ... ok
test_tenant_root_denied (tools.provision.test_provision.SiteGuard.test_tenant_root_denied) ... ok
test_wildcards_never_match_sibling_sites (tools.provision.test_provision.SiteGuard.test_wildcards_never_match_sibling_sites) ... ok

----------------------------------------------------------------------
Ran 28 tests in 0.022s

OK
```

## PowerShell syntax check (parse only, no execution)

    pwsh -NoProfile -Command "[System.Management.Automation.Language.Parser]::ParseFile(...)"

Result: 0 parse errors for tools/provision/Invoke-Provision.ps1.

## Sample plan order (fixture, dry run)

```
1 create_list Customers
2 create_list Deals
3 add_field Customers
4 add_field Customers
5 add_field Deals
6 add_field Deals
7 add_field Deals
8 set_index Customers
9 set_index Deals
10 create_view Deals
```

## Final dry-run (2026-11-17)

Dry-run only. No tenant connection, no PowerShell execution. Schema was
`provisioning/schema/lists.json` taken with `git show` from
`origin/impl/data-decisions-20261117` into a temporary file outside the repo.
The allowlist was a temporary one-line file containing
`https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` (the committed
`allowed_sites.txt` still holds only the placeholder). Temporary paths are
shown as `<tmp>`.

Plan summary (from the generated plan JSON):

```
steps 58 {'create_list': 3, 'add_field': 30, 'set_index': 20, 'create_view': 5}
lists ['CustomersV1', 'Properties', 'WorkHistory']
add_field 30 (lookup: 3 )
destructive False dryRun True
```

Command output:

```
$ provision.py --schema <lists.json from origin/impl/data-decisions-20261117> --out plan.json
rc=0
re-plan identical (idempotent): yes

$ provision.py --schema <tmp>/lists_final.json --allowlist <tmp>/allow_tmp.txt --out <tmp>/plan_final.json.x --check-site https://nojimak.sharepoint.com/sites/nojima-crm-sandbox
GATE: dry-run:https://nojimak.sharepoint.com/sites/nojima-crm-sandbox
rc=0

$ provision.py --schema <tmp>/lists_final.json --allowlist <tmp>/allow_tmp.txt --out <tmp>/plan_final.json.x --check-site https://nojimak.sharepoint.com/sites/noijma-crm-sandbox
REFUSED: site is not in the allowlist
rc=2

$ provision.py --schema <tmp>/lists_final.json --allowlist <tmp>/allow_tmp.txt --out <tmp>/plan_final.json.x --check-site HTTPS://NOJIMAK.SHAREPOINT.COM/SITES/NOJIMA-CRM-MOCK/
REFUSED: demo/production site is hard-denied
rc=2

$ provision.py --schema <tmp>/lists_final.json --allowlist <tmp>/allow_tmp.txt --out <tmp>/plan_final.json.x --check-site https://nojimak.sharepoint.com/sites/nojima-crm-mock
REFUSED: demo/production site is hard-denied
rc=2

$ provision.py --schema <tmp>/lists_final.json --allowlist <tmp>/allow_tmp.txt --out <tmp>/plan_final.json.x --check-site https://nojimak.sharepoint.com/
REFUSED: tenant root is hard-denied
rc=2

$ provision.py --schema <tmp>/lists_final.json --allowlist <tmp>/allow_tmp.txt --out <tmp>/plan_final.json.x --check-site https://nojimak.sharepoint.com/sites/nojima-crm-sandbox --execute
REFUSED: approval ref must look like 'PO-APPROVED:<issue/comment ref>'
rc=2

$ provision.py --schema <tmp>/lists_final.json --allowlist <tmp>/allow_tmp.txt --out <tmp>/plan_final.json.x --check-site https://nojimak.sharepoint.com/sites/nojima-crm-sandbox --execute --approval-ref PO-APPROVED:
REFUSED: approval ref must look like 'PO-APPROVED:<issue/comment ref>'
rc=2
```

Unit tests after the run: `Ran 28 tests ... OK`.

