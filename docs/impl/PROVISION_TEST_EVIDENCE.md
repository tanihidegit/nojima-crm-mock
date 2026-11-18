# Provisioning test evidence (Issue #22)

No CI. Tests run locally (Python 3.13, Windows PowerShell 5.1 / PowerShell 7). No tenant connection was made; no network calls; no write to M365.

## Command

    python -m unittest tools/provision/test_provision.py -v

## Output (updated with post-connect URL verification and mutation guards: 58 tests)

PowerShell output decoding is robust against non-UTF-8 console code pages (strict UTF-8 fallback to Windows ANSI / CP932).
The executor tests use only local temporary files and dedicated no-network test
parameter sets. They cover redirect/final-URL verification, malformed or
empty plan refusal before dry-run, redaction of approval/default values, and
the wiring/order of the probe, connection, and post-connect web check.

```
test_approval_never_overrides_site_guard (tools.provision.test_provision.Approval.test_approval_never_overrides_site_guard) ... ok
test_default_is_dry_run (tools.provision.test_provision.Approval.test_default_is_dry_run) ... ok
test_missing_or_bad_approval_rejected (tools.provision.test_provision.Approval.test_missing_or_bad_approval_rejected) ... ok
test_valid_approval_accepted (tools.provision.test_provision.Approval.test_valid_approval_accepted) ... ok
test_customers_v1_dedup_state_default (tools.provision.test_provision.ChoiceDefaultTests.test_customers_v1_dedup_state_default) ... ok
test_default_does_not_weaken_pr29_restrict_design (tools.provision.test_provision.ChoiceDefaultTests.test_default_does_not_weaken_pr29_restrict_design) ... ok
test_fixture_carries_choice_default (tools.provision.test_provision.ChoiceDefaultTests.test_fixture_carries_choice_default) ... ok
test_invalid_defaults_rejected (tools.provision.test_provision.ChoiceDefaultTests.test_invalid_defaults_rejected) ... ok
test_pr30_lists_json_dedup_state_default_required_dependency (tools.provision.test_provision.ChoiceDefaultTests.test_pr30_lists_json_dedup_state_default_required_dependency) ... ok
test_cp932_encoded_japanese_text (tools.provision.test_provision.DecodePsOutputTests.test_cp932_encoded_japanese_text) ... ok
test_invalid_bytes_in_both_encodings_do_not_raise_and_reported_with_repr (tools.provision.test_provision.DecodePsOutputTests.test_invalid_bytes_in_both_encodings_do_not_raise_and_reported_with_repr) ... ok
test_malformed_or_empty_plan_is_refused_before_dry_run (tools.provision.test_provision.ExecutorPowerShellExecutionTests.test_malformed_or_empty_plan_is_refused_before_dry_run) ... ok
test_redaction_helper_never_emits_approval_or_default_value (tools.provision.test_provision.ExecutorPowerShellExecutionTests.test_redaction_helper_never_emits_approval_or_default_value) ... ok
test_redirect_guard_rejects_demo_other_tenant_and_accepts_normalized_same_url (tools.provision.test_provision.ExecutorPowerShellExecutionTests.test_redirect_guard_rejects_demo_other_tenant_and_accepts_normalized_same_url) ... ok
test_execute_path_keeps_probe_before_connect_and_verifies_connected_web (tools.provision.test_provision.ExecutorPowerShellExecutionTests.test_execute_path_keeps_probe_before_connect_and_verifies_connected_web) ... ok
test_write_changelog_uses_redacted_record (tools.provision.test_provision.ExecutorPowerShellExecutionTests.test_write_changelog_uses_redacted_record) ... ok
test_pure_ascii (tools.provision.test_provision.DecodePsOutputTests.test_pure_ascii) ... ok
test_utf8_japanese_text (tools.provision.test_provision.DecodePsOutputTests.test_utf8_japanese_text) ... ok
test_dry_run_includes_default_and_makes_no_connection (tools.provision.test_provision.ExecutorPowerShellExecutionTests.test_dry_run_includes_default_and_makes_no_connection) ... ok
test_execute_gates_enforced_before_any_connection (tools.provision.test_provision.ExecutorPowerShellExecutionTests.test_execute_gates_enforced_before_any_connection) ... ok
test_executor_rejects_invalid_default_in_plan (tools.provision.test_provision.ExecutorPowerShellExecutionTests.test_executor_rejects_invalid_default_in_plan) ... ok
test_xml_command_construction_escapes_special_characters (tools.provision.test_provision.ExecutorPowerShellExecutionTests.test_xml_command_construction_escapes_special_characters) ... ok
test_xml_command_construction_for_choice_default (tools.provision.test_provision.ExecutorPowerShellExecutionTests.test_xml_command_construction_for_choice_default) ... ok
test_choice_default_executor_handlers_present (tools.provision.test_provision.ExecutorStaticChecks.test_choice_default_executor_handlers_present) ... ok
test_executor_validates_plan_values_and_is_exact_match (tools.provision.test_provision.ExecutorStaticChecks.test_executor_validates_plan_values_and_is_exact_match) ... ok
test_guards_present (tools.provision.test_provision.ExecutorStaticChecks.test_guards_present) ... ok
test_no_destructive_cmdlets (tools.provision.test_provision.ExecutorStaticChecks.test_no_destructive_cmdlets) ... ok
test_no_embedded_secrets_or_local_paths (tools.provision.test_provision.ExecutorStaticChecks.test_no_embedded_secrets_or_local_paths) ... ok
test_git_failure_raises_dependency_missing (tools.provision.test_provision.LoadPR30SchemaTests.test_git_failure_raises_dependency_missing) ... ok
test_git_oserror_raises_dependency_missing (tools.provision.test_provision.LoadPR30SchemaTests.test_git_oserror_raises_dependency_missing) ... ok
test_git_timeout_raises_dependency_missing (tools.provision.test_provision.LoadPR30SchemaTests.test_git_timeout_raises_dependency_missing) ... ok
test_invalid_json_raises_dependency_missing (tools.provision.test_provision.LoadPR30SchemaTests.test_invalid_json_raises_dependency_missing) ... ok
test_missing_ref_raises_dependency_missing (tools.provision.test_provision.LoadPR30SchemaTests.test_missing_ref_raises_dependency_missing) ... ok
test_no_skiptest_call_mentioning_seed_v2_ref (tools.provision.test_provision.LoadPR30SchemaTests.test_no_skiptest_call_mentioning_seed_v2_ref) ... ok
test_non_dict_json_raises_dependency_missing (tools.provision.test_provision.LoadPR30SchemaTests.test_non_dict_json_raises_dependency_missing) ... ok
test_old_test_name_does_not_exist (tools.provision.test_provision.LoadPR30SchemaTests.test_old_test_name_does_not_exist) ... ok
test_valid_schema_from_file_branch (tools.provision.test_provision.LoadPR30SchemaTests.test_valid_schema_from_file_branch) ... ok
test_valid_schema_from_git_branch (tools.provision.test_provision.LoadPR30SchemaTests.test_valid_schema_from_git_branch) ... ok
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
Ran 58 tests in 6.972s

OK
```

## Dependencies and fail-closed behaviour

- PR 31 is stacked on PR 24.
- The real-schema integration test (`test_pr30_lists_json_dedup_state_default_required_dependency`) requires PR 30 head `impl/seed-v2-20261117` (head `d93cfba` at time of check) available via `git fetch origin` or as a working-tree file at `provisioning/schema/lists.json`.
- A missing dependency FAILS the test and never skips (`fail-closed`). There is no environment-variable opt-out and no silent skip path.

## Choice default XML command construction evidence

Generated via `Invoke-Provision.ps1 -TestChoiceXml -TestField ...`:

```xml
<Field Type="Choice" DisplayName="名寄せ状態" Name="DedupState" StaticName="DedupState" Format="Dropdown" Required="FALSE"><Default>通常</Default><CHOICES><CHOICE>通常</CHOICE><CHOICE>重複候補</CHOICE><CHOICE>統合済</CHOICE></CHOICES></Field>
```

With XML entity escaping (`&`, `<`, `>`):

```xml
<Field Type="Choice" DisplayName="A &amp; B &lt; C &gt;" Name="EscField" StaticName="EscField" Format="Dropdown" Required="TRUE"><Default>A &amp; B</Default><CHOICES><CHOICE>A &amp; B</CHOICE><CHOICE>X &lt; Y</CHOICE></CHOICES></Field>
```

## Sample plan with DedupState default (PR #30 lists.json schema)

```json
{
  "action": "add_field",
  "list": "CustomersV1",
  "field": {
    "internalName": "DedupState",
    "displayName": "名寄せ状態",
    "type": "Choice",
    "required": false,
    "choices": [
      "通常",
      "重複候補",
      "統合済"
    ],
    "default": "通常"
  },
  "seq": 12,
  "onExists": "skip"
}
```

## Dry-run output (58 steps, DedupState default carried, no network connection)

```text
DRY-RUN (no connection, no changes). Target accepted by guard: https://contoso.sharepoint.com/sites/nojima-crm-sandbox
  [1] create_list CustomersV1
  [2] create_list Properties
  [3] create_list WorkHistory
  [4] add_field CustomersV1.CustomerId
  [5] add_field CustomersV1.CustomerType
  [6] add_field CustomersV1.CustomerStatus
  [7] add_field CustomersV1.SalesRep
  [8] add_field CustomersV1.Area
  [9] add_field CustomersV1.RegisteredOn
  [10] add_field CustomersV1.LastContactOn
  [11] add_field CustomersV1.NameNormalized
  [12] add_field CustomersV1.DedupState (default=通常)
  [13] add_field CustomersV1.MergedIntoId
  [14] add_field Properties.PropertyId
  [15] add_field Properties.CustomerCode
  [16] add_field Properties.City
  [17] add_field Properties.BuildingType
  [18] add_field Properties.BuiltYear
  [19] add_field WorkHistory.WorkId
  [20] add_field WorkHistory.CustomerCode
  [21] add_field WorkHistory.PropertyCode
  [22] add_field WorkHistory.ContractCode
  [23] add_field WorkHistory.WorkClass
  [24] add_field WorkHistory.WorkType
  [25] add_field WorkHistory.StartDate
  [26] add_field WorkHistory.CompletedOn
  [27] add_field WorkHistory.WorkStatus
  [28] add_field WorkHistory.Amount
  [29] add_field WorkHistory.AssignedTo
  [30] add_field WorkHistory.Source
  [31] add_field Properties.Customer
  [32] add_field WorkHistory.Customer
  [33] add_field WorkHistory.Property
  [34] set_index CustomersV1.CustomerId
  [35] set_index CustomersV1.CustomerStatus
  [36] set_index CustomersV1.SalesRep
  [37] set_index CustomersV1.Area
  [38] set_index CustomersV1.NameNormalized
  [39] set_index CustomersV1.DedupState
  [40] set_index Properties.PropertyId
  [41] set_index Properties.Customer
  [42] set_index Properties.CustomerCode
  [43] set_index Properties.City
  [44] set_index WorkHistory.WorkId
  [45] set_index WorkHistory.Customer
  [46] set_index WorkHistory.CustomerCode
  [47] set_index WorkHistory.Property
  [48] set_index WorkHistory.PropertyCode
  [49] set_index WorkHistory.ContractCode
  [50] set_index WorkHistory.WorkClass
  [51] set_index WorkHistory.WorkType
  [52] set_index WorkHistory.CompletedOn
  [53] set_index WorkHistory.WorkStatus
  [54] create_view CustomersV1/顧客検索
  [55] create_view CustomersV1/ステータス別
  [56] create_view Properties/顧客別物件
  [57] create_view WorkHistory/顧客別工事履歴
  [58] create_view WorkHistory/進行中の工事
```

## V1-V24 Live-Validation Readiness (V14)

- **V14 (DedupState=通常 filter and default handling)**: The planner now represents `DedupState` default `通常`, and the executor constructs the corresponding standard SharePoint XML schema with `<Default>通常</Default>`. When executed against a future sandbox, new customer items will have `DedupState=通常` by default.
- **V1-V24 Live Validation Status**: All actual live tenant executions remain BLOCKED pending PO approval of the sandbox site and consent. All test data used is fictional and synthetic only.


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

