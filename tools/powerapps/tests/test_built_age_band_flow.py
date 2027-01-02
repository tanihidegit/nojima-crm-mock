"""Offline safety, logic, mutation, and simulation tests for BuiltAgeBand flows.

Covers:
  - Static verification of flow09, flow10, binding ledger, runbook, and lists.json SSOT
  - Off/Stopped import state gate on both flow09 and flow10 JSON files
  - Mutation tests ensuring broken throttle/loop/protection/dryRun/ID/allowlist/summary guards are caught
  - Parity with tools/seed/gen_seed.py::calc_built_age_band across all year boundaries
  - Missing/invalid/future CompletionDate handling (no BuiltYear guess fallback)
  - Invalid/missing/mismatched SharePoint item ID gate (fail-closed)
  - Protected choices ('未実施' / '要望なし') never overwritten under any flag
  - Legacy 689-row values locked by default (opt-in only) and unknown strings fail-closed
  - Concurrent modification detection (Modified mismatch skips stale writes & counts skips)
  - Idempotency / zero self-retrigger after update
  - Annual sweep circuit breaker (maxUpdatesPerRun), summary/rerun flag, and 2026-12-29 1,027-row simulation
    including age-20 boundary items currently stored as '20年以上'
"""
from __future__ import annotations

import copy
from datetime import date
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.powerapps import built_age_band_sync as mod
from tools.seed import gen_seed


TODAY = date(2026, 12, 29)


def _prop(
    item_id: object = 1,
    completion_date: object = "2020-06-15",
    band: object = "",
    modified: str = "2026-12-29T01:00:00Z",
    built_year: object = None,
) -> dict:
    row = {
        "ID": item_id,
        "PropertyId": f"B{item_id:04d}" if isinstance(item_id, int) else "B0000",
        "Title": f"テスト様邸 {item_id}",
        "CompletionDate": completion_date,
        "BuiltAgeBand": {"Value": band} if band is not None else None,
        "Modified": modified,
        "@odata.etag": '"1"',
    }
    if built_year is not None:
        row["BuiltYear"] = built_year
    return row


class BuiltAgeBandStaticVerificationTests(unittest.TestCase):
    def setUp(self):
        self.ssot = mod.load_ssot_built_age_band_choices()
        self.flow09 = json.loads(mod.FLOW09_PATH.read_text(encoding="utf-8"))
        self.flow10 = json.loads(mod.FLOW10_PATH.read_text(encoding="utf-8"))
        self.binding = json.loads(mod.BINDING_PATH.read_text(encoding="utf-8"))

    def test_all_artifacts_pass_static_verifier(self):
        violations = mod.verify_artifacts(ROOT)
        self.assertEqual([], violations, violations)

    def test_ssot_choices_remain_eight_inspection_bands(self):
        self.assertEqual(
            ("1ヶ月点検", "1年点検", "2年点検", "10年点検", "20年点検", "20年以上", "未実施", "要望なし"),
            self.ssot,
        )

    def test_cli_entrypoint_returns_zero(self):
        rc = mod.main(["--root", str(ROOT)])
        self.assertEqual(0, rc)

    def test_wdl_syntax_checker_rejects_malformed_expressions(self):
        self.assertIsNone(mod.check_wdl_expression("@equals('a''b','a''b')"))
        self.assertIsNotNone(mod.check_wdl_expression(" @equals(1,1)"))
        self.assertIsNotNone(mod.check_wdl_expression("@equals(1,1"))
        self.assertIsNotNone(mod.check_wdl_expression("@equals('unterminated)"))
        self.assertIsNotNone(mod.check_wdl_expression("equals(1,1)"))

    def test_mutation_flow09_state_started_fails_off_import_gate(self):
        bad = copy.deepcopy(self.flow09)
        bad["properties"]["state"] = "Started"
        codes = {v["code"] for v in mod.verify_flow09(bad, self.ssot)}
        self.assertIn("FLOW09_STATE_NOT_STOPPED", codes)

    def test_mutation_flow10_state_started_fails_off_import_gate(self):
        bad = copy.deepcopy(self.flow10)
        bad["properties"]["state"] = "Started"
        codes = {v["code"] for v in mod.verify_flow10(bad, self.ssot)}
        self.assertIn("FLOW10_STATE_NOT_STOPPED", codes)

    def test_mutation_flow09_missing_diff_trigger_condition_fails(self):
        bad = copy.deepcopy(self.flow09)
        bad["properties"]["definition"]["triggers"]["When_property_created_or_modified"]["conditions"].pop()
        codes = {v["code"] for v in mod.verify_flow09(bad, self.ssot)}
        self.assertIn("FLOW09_TRIGGER_CONDITIONS_COUNT", codes)
        self.assertIn("FLOW09_TRIGGER_CONDITION_MISSING", codes)

    def test_mutation_flow09_missing_id_gate_fails(self):
        bad = copy.deepcopy(self.flow09)
        bad["properties"]["definition"]["triggers"]["When_property_created_or_modified"]["conditions"].pop(0)
        scope = bad["properties"]["definition"]["actions"]["Scope_Main"]["actions"]
        scope["Condition_Valid_Trigger_Id"]["expression"] = "@equals(1,1)"
        codes = {v["code"] for v in mod.verify_flow09(bad, self.ssot)}
        self.assertIn("FLOW09_TRIGGER_CONDITION_MISSING", codes)
        self.assertIn("FLOW09_ID_GATE_EXPR", codes)

    def test_mutation_flow09_missing_concurrent_modified_guard_fails(self):
        bad = copy.deepcopy(self.flow09)
        cond = (
            bad["properties"]["definition"]["actions"]["Scope_Main"]["actions"]
            ["Condition_Valid_Trigger_Id"]["actions"]["Condition_Safe_To_Patch"]
        )
        cond["expression"] = "@equals(parameters('dryRun'),false)"
        codes = {v["code"] for v in mod.verify_flow09(bad, self.ssot)}
        self.assertIn("FLOW09_SCOPE_GUARD_MISSING", codes)

    def test_mutation_flow09_concurrency_gt_one_or_fast_poll_fails(self):
        bad = copy.deepcopy(self.flow09)
        trig = bad["properties"]["definition"]["triggers"]["When_property_created_or_modified"]
        trig["runtimeConfiguration"]["concurrency"]["runs"] = 5
        trig["recurrence"]["interval"] = 1
        codes = {v["code"] for v in mod.verify_flow09(bad, self.ssot)}
        self.assertIn("FLOW09_CONCURRENCY", codes)
        self.assertIn("FLOW09_POLL_INTERVAL", codes)

    def test_mutation_flow09_dryrun_false_or_extra_patch_column_fails(self):
        bad = copy.deepcopy(self.flow09)
        bad["properties"]["definition"]["parameters"]["dryRun"]["defaultValue"] = False
        patch = (
            bad["properties"]["definition"]["actions"]["Scope_Main"]["actions"]
            ["Condition_Valid_Trigger_Id"]["actions"]
            ["Condition_Safe_To_Patch"]["actions"]["Patch_Property_BuiltAgeBand"]
        )
        patch["inputs"]["parameters"]["item/Title"] = "clobber"
        codes = {v["code"] for v in mod.verify_flow09(bad, self.ssot)}
        self.assertIn("FLOW09_DRYRUN_DEFAULT", codes)
        self.assertIn("FLOW09_PARTIAL_PATCH_ONLY", codes)

    def test_mutation_flow09_retired_four_band_label_rejected(self):
        bad = copy.deepcopy(self.flow09)
        bad["_note"] = "築5年未満"
        codes = {v["code"] for v in mod.verify_flow09(bad, self.ssot)}
        self.assertIn("FLOW09_FORBIDDEN_TOKEN", codes)

    def test_mutation_flow10_parallel_loop_or_huge_cap_fails(self):
        bad = copy.deepcopy(self.flow10)
        bad["properties"]["definition"]["parameters"]["maxUpdatesPerRun"]["defaultValue"] = 5000
        loop = bad["properties"]["definition"]["actions"]["Scope_Main"]["actions"]["Apply_to_each_Property"]
        loop["runtimeConfiguration"]["concurrency"]["repetitions"] = 20
        codes = {v["code"] for v in mod.verify_flow10(bad, self.ssot)}
        self.assertIn("FLOW10_CIRCUIT_BREAKER_CAP", codes)
        self.assertIn("FLOW10_LOOP_CONCURRENCY", codes)

    def test_conditional_merge_mutations_are_refused_for_both_flows(self):
        for number, source, get_name, check in (
            (9, self.flow09, "Get_Property_Latest", mod.verify_flow09),
            (10, self.flow10, "Get_Property_Latest_In_Sweep", mod.verify_flow10),
        ):
            cases = (
                ("MERGE_ETAG", lambda p: p["parameters/headers"].update({"IF-MATCH": "*"})),
                ("MERGE_ETAG", lambda p: p["parameters/headers"].pop("IF-MATCH")),
                ("PARTIAL_PATCH_ONLY", lambda p: p.update({"parameters/body": '{"BuiltAgeBand":"10年点検","Title":"stale"}'})),
                ("PARTIAL_PATCH_ONLY", lambda p: p.update({"parameters/body": {"BuiltAgeBand": "@outputs('Compose_TargetBand')"}})),
                ("MERGE_TARGET", lambda p: p.update({"parameters/method": "PUT"})),
                ("MERGE_TARGET", lambda p: p.update({"parameters/uri": "_api/web/lists/other/items(1)"})),
            )
            for code, mutate in cases:
                with self.subTest(flow=number, code=code):
                    bad = copy.deepcopy(source)
                    request = mod._find_actions_by_operation(bad["properties"]["definition"]["actions"], "HttpRequest")[0][1]
                    mutate(request["inputs"]["parameters"])
                    self.assertIn(f"FLOW{number:02d}_{code}", {v["code"] for v in check(bad, self.ssot)})

    def test_mutation_etag_gate_and_mutation_retry_are_required(self):
        for number, source, condition, check in (
            (9, self.flow09, "Condition_Safe_To_Patch", mod.verify_flow09),
            (10, self.flow10, "Condition_Latest_Safe_To_Patch", mod.verify_flow10),
        ):
            bad = copy.deepcopy(source)
            actions = bad["properties"]["definition"]["actions"]
            request = mod._find_actions_by_operation(actions, "HttpRequest")[0][1]
            request["inputs"]["retryPolicy"] = {"type": "exponential", "count": 2}
            # The helper returns a shallow dict; replace the original gate via traversal.
            def remove_gate(obj):
                if isinstance(obj, dict):
                    if condition in obj:
                        obj[condition]["expression"] = "@equals(1,1)"
                    for value in obj.values():
                        remove_gate(value)
            remove_gate(actions)
            codes = {v["code"] for v in check(bad, self.ssot)}
            self.assertIn(f"FLOW{number:02d}_PATCH_RETRY_POLICY", codes)
            self.assertIn("FLOW09_SCOPE_GUARD_MISSING" if number == 9 else "FLOW10_LATEST_GUARD_MISSING", codes)

    def test_mutation_flow10_overlapping_runs_rejected(self):
        bad = copy.deepcopy(self.flow10)
        trigger = bad["properties"]["definition"]["triggers"]["Recurrence_Annual_BuiltAgeBand_Sweep"]
        trigger.pop("runtimeConfiguration")
        self.assertIn("FLOW10_RUN_CONCURRENCY", {v["code"] for v in mod.verify_flow10(bad, self.ssot)})

    def test_flow09_missing_or_leaking_skip_summary_is_rejected(self):
        for mutation in ("missing", "raw_item", "raw_etag"):
            bad = copy.deepcopy(self.flow09)
            actions = bad["properties"]["definition"]["actions"]["Scope_Main"]["actions"]["Condition_Valid_Trigger_Id"]["actions"]
            skipped = actions["Condition_Safe_To_Patch"]["else"]["actions"]
            if mutation == "missing":
                skipped.clear()
            else:
                skipped["Compose_Sync_Skip_Summary"]["inputs"] = "@body('Get_Property_Latest')" if mutation == "raw_item" else "@body('Get_Property_Latest')?['@odata.etag']"
            self.assertIn("FLOW09_SKIP_SUMMARY", {v["code"] for v in mod.verify_flow09(bad, self.ssot)})

    def test_flow09_status_must_be_computed_and_gate_the_write(self):
        bad = copy.deepcopy(self.flow09)
        actions = bad["properties"]["definition"]["actions"]["Scope_Main"]["actions"]["Condition_Valid_Trigger_Id"]["actions"]
        actions["Compose_Latest_ETagStatus"]["inputs"] = "AVAILABLE"
        actions["Condition_Safe_To_Patch"]["expression"] = actions["Condition_Safe_To_Patch"]["expression"].replace("equals(outputs('Compose_Latest_ETagStatus'),'AVAILABLE'),", "")
        codes = {v["code"] for v in mod.verify_flow09(bad, self.ssot)}
        self.assertIn("FLOW09_ETAG_DIAGNOSTIC", codes)
        self.assertIn("FLOW09_SCOPE_GUARD_MISSING", codes)

    def test_mutation_flow10_missing_latest_allowlist_or_modified_guard_fails(self):
        bad = copy.deepcopy(self.flow10)
        latest_cond = (
            bad["properties"]["definition"]["actions"]["Scope_Main"]["actions"]
            ["Apply_to_each_Property"]["actions"]["Condition_Needs_Diff_Update"]["actions"]
            ["Condition_Apply_And_Under_CircuitBreaker"]["actions"]["Condition_Latest_Safe_To_Patch"]
        )
        latest_cond["expression"] = "@not(equals(coalesce(body('Get_Property_Latest_In_Sweep')?['BuiltAgeBand/Value'],''),outputs('Compose_TargetBand')))"
        codes = {v["code"] for v in mod.verify_flow10(bad, self.ssot)}
        self.assertIn("FLOW10_LATEST_GUARD_MISSING", codes)

    def test_mutation_flow10_missing_dryrun_cap_guard_or_summary_notification_fails(self):
        bad = copy.deepcopy(self.flow10)
        scope = bad["properties"]["definition"]["actions"]["Scope_Main"]["actions"]
        cap_cond = (
            scope["Apply_to_each_Property"]["actions"]["Condition_Needs_Diff_Update"]["actions"]
            ["Condition_Apply_And_Under_CircuitBreaker"]
        )
        cap_cond["expression"] = "@equals(1,1)"
        del scope["Compose_Sweep_Summary"]
        del scope["Condition_Notify_Sweep_Summary"]
        codes = {v["code"] for v in mod.verify_flow10(bad, self.ssot)}
        self.assertIn("FLOW10_CAP_GUARD_MISSING", codes)
        self.assertIn("FLOW10_SUMMARY_MISSING", codes)
        self.assertIn("FLOW10_NOTIFY_COND_MISSING", codes)
        self.assertIn("FLOW10_SUMMARY_EMAIL_MISSING", codes)

    def test_mutation_binding_initial_state_on_or_false_env_var_claim_fails(self):
        bad = copy.deepcopy(self.binding)
        bad["flows"][0]["initialState"] = "On"
        bad["flows"][0]["jsonState"] = "Started"
        bad["parameterDeploymentMode"]["environmentVariableBindingStatus"] = "bound"
        bad["parameterDeploymentMode"]["plannedEnvironmentVariables"]["dryRun"]["boundInCurrentJson"] = True
        del bad["parameterDeploymentMode"]["plannedEnvironmentVariables"]["maxUpdatesPerRun"]
        codes = {v["code"] for v in mod.verify_binding(bad, self.ssot)}
        self.assertIn("BINDING_INITIAL_STATE", codes)
        self.assertIn("BINDING_JSON_STATE", codes)
        self.assertIn("BINDING_ENV_VAR_STATUS", codes)
        self.assertIn("BINDING_ENV_VAR_FALSE_CLAIM", codes)
        self.assertIn("BINDING_ENV_VARS", codes)


class BuiltAgeBandMappingAndGuardTests(unittest.TestCase):
    def test_missing_or_wildcard_etag_refuses_update(self):
        for etag, expected in ((None, "MISSING_ETAG"), ("", "MISSING_ETAG"),
                               ("*", "INVALID_ETAG"), (" * ", "INVALID_ETAG"),
                               ("   ", "INVALID_ETAG"), (1, "INVALID_ETAG"), (False, "INVALID_ETAG")):
            item = _prop(band="1年点検")
            item["@odata.etag"] = etag
            decision = mod.evaluate_property_update(item, item, TODAY, dry_run=False)
            self.assertEqual(decision.action, "SKIP")
            self.assertIsNone(decision.patch_payload)
            self.assertEqual(decision.reason, expected)
            self.assertEqual(mod.summarize_sync_skip(item, dry_run=False),
                             {"action": "SKIP", "reason": expected, "dryRun": False})

    def test_skip_summary_distinguishes_dry_run_and_other_gate_without_item_data(self):
        item = dict(_prop(), Title="private-sentinel", PropertyNotes="private-notes")
        for dry_run, expected in ((True, "DRY_RUN"), (False, "OTHER_SAFETY_GATE")):
            summary = mod.summarize_sync_skip(item, dry_run=dry_run)
            self.assertEqual(summary, {"action": "SKIP", "reason": expected, "dryRun": dry_run})
            self.assertNotIn("private", json.dumps(summary))
            self.assertNotIn("@odata.etag", json.dumps(summary))

    def test_target_band_matches_gen_seed_ssot_across_all_ages(self):
        for age in range(0, 81):
            year = TODAY.year - age
            comp = date(year, 6, 15)
            expected = gen_seed.calc_built_age_band(year, base_year=TODAY.year)
            actual = mod.calc_target_built_age_band(comp, TODAY)
            self.assertEqual(expected, actual, f"age={age}, year={year}")
            self.assertIn(actual, mod.AUTO_DERIVED_BANDS)
            self.assertNotIn(actual, mod.PROTECTED_BANDS)

    def test_jst_timezone_conversion_handles_utc_boundary(self):
        parsed = mod.parse_completion_date_jst("2025-12-31T15:00:00Z")
        self.assertEqual(date(2026, 1, 1), parsed)
        self.assertEqual("1ヶ月点検", mod.calc_target_built_age_band(parsed, TODAY))

    def test_invalid_missing_or_mismatched_item_id_skips_safely(self):
        for bad_id in (None, "", "   ", 0, -5, "abc", True):
            item = _prop(item_id=bad_id, completion_date="2020-05-01", band="")
            fired, trig_reason = mod.should_trigger_sync(item, TODAY)
            self.assertFalse(fired, f"bad_id={bad_id!r}")
            self.assertEqual("TRIGGER_SKIP_INVALID_ITEM_ID", trig_reason)
            dec = mod.evaluate_property_update(item, item, TODAY, dry_run=False)
            self.assertEqual("SKIP", dec.action)
            self.assertEqual("INVALID_ITEM_ID", dec.reason)

        trig = _prop(item_id=10, completion_date="2020-05-01", band="")
        other = _prop(item_id=11, completion_date="2020-05-01", band="")
        dec_mismatch = mod.evaluate_property_update(trig, other, TODAY, dry_run=False)
        self.assertEqual("SKIP", dec_mismatch.action)
        self.assertEqual("ID_MISMATCH", dec_mismatch.reason)

    def test_missing_completion_date_skips_and_never_falls_back_to_built_year(self):
        for raw in (None, "", "   "):
            item = _prop(completion_date=raw, band="", built_year=2020)
            fired, trig_reason = mod.should_trigger_sync(item, TODAY)
            self.assertFalse(fired)
            self.assertEqual("TRIGGER_SKIP_MISSING_COMPLETION_DATE", trig_reason)
            dec = mod.evaluate_property_update(item, item, TODAY, dry_run=False)
            self.assertEqual("SKIP", dec.action)
            self.assertEqual("MISSING_COMPLETION_DATE", dec.reason)
            self.assertIsNone(dec.patch_payload)

    def test_invalid_or_future_completion_date_skips_safely(self):
        for raw, expected_reason in (
            ("not-a-date", "INVALID_COMPLETION_DATE"),
            ("1899-12-31", "INVALID_COMPLETION_DATE"),
            ("2026-12-30", "FUTURE_COMPLETION_DATE"),
            ("2027-01-01", "FUTURE_COMPLETION_DATE"),
            (True, "INVALID_COMPLETION_DATE"),
        ):
            item = _prop(completion_date=raw, band="10年点検")
            fired, _ = mod.should_trigger_sync(item, TODAY)
            self.assertFalse(fired, f"raw={raw}")
            dec = mod.evaluate_property_update(item, item, TODAY, dry_run=False)
            self.assertEqual("SKIP", dec.action)
            self.assertEqual(expected_reason, dec.reason)

    def test_protected_choices_never_overwritten_even_with_legacy_migration(self):
        for protected in ("未実施", "要望なし"):
            item = _prop(completion_date="2020-05-01", band=protected)
            for allow_legacy in (False, True):
                fired, trig_reason = mod.should_trigger_sync(item, TODAY, allow_legacy_migration=allow_legacy)
                self.assertFalse(fired)
                self.assertEqual("TRIGGER_SKIP_PROTECTED_VALUE", trig_reason)
                dec = mod.evaluate_property_update(
                    item, item, TODAY, dry_run=False, allow_legacy_migration=allow_legacy
                )
                self.assertEqual("SKIP", dec.action)
                self.assertEqual("PROTECTED_VALUE", dec.reason)

    def test_unknown_and_retired_four_band_strings_fail_closed(self):
        for unknown in ("築5年未満", "5〜10年", "手入力の謎値", "99年点検"):
            item = _prop(completion_date="2024-04-01", band=unknown)
            for allow_legacy in (False, True):
                fired, trig_reason = mod.should_trigger_sync(item, TODAY, allow_legacy_migration=allow_legacy)
                self.assertFalse(fired, unknown)
                self.assertEqual("TRIGGER_SKIP_UNKNOWN_CURRENT_VALUE", trig_reason)
                dec = mod.evaluate_property_update(
                    item, item, TODAY, dry_run=False, allow_legacy_migration=allow_legacy
                )
                self.assertEqual("SKIP", dec.action)
                self.assertEqual("UNKNOWN_CURRENT_VALUE", dec.reason)

    def test_observed_legacy_values_locked_by_default_and_opt_in_migratable(self):
        for legacy in mod.OBSERVED_LEGACY_BANDS:
            item = _prop(completion_date="2010-05-01", band=legacy)  # 16y -> 20年点検
            fired_default, reason_default = mod.should_trigger_sync(item, TODAY, allow_legacy_migration=False)
            self.assertFalse(fired_default)
            self.assertEqual("TRIGGER_SKIP_LEGACY_VALUE_LOCKED", reason_default)

            dec_default = mod.evaluate_property_update(item, item, TODAY, dry_run=False, allow_legacy_migration=False)
            self.assertEqual("SKIP", dec_default.action)
            self.assertEqual("LEGACY_VALUE_LOCKED", dec_default.reason)

            fired_optin, reason_optin = mod.should_trigger_sync(item, TODAY, allow_legacy_migration=True)
            self.assertTrue(fired_optin)
            self.assertEqual("TRIGGER_FIRE", reason_optin)

            dec_optin = mod.evaluate_property_update(item, item, TODAY, dry_run=False, allow_legacy_migration=True)
            self.assertEqual("PATCH", dec_optin.action)
            self.assertEqual({"item/BuiltAgeBand/Value": "20年点検"}, dec_optin.patch_payload)

    def test_concurrent_modification_skips_stale_event(self):
        trigger_item = _prop(completion_date="2020-05-01", band="", modified="2026-12-29T01:00:00Z")
        latest_item = _prop(completion_date="2020-05-01", band="要望なし", modified="2026-12-29T01:00:05Z")
        dec = mod.evaluate_property_update(trigger_item, latest_item, TODAY, dry_run=False)
        self.assertEqual("SKIP", dec.action)
        self.assertEqual("CONCURRENT_MODIFICATION", dec.reason)
        self.assertIsNone(dec.patch_payload)

    def test_dry_run_default_never_patches(self):
        item = _prop(completion_date="2025-04-01", band="")
        dec = mod.evaluate_property_update(item, item, TODAY)  # default dry_run=True
        self.assertEqual("DRY_RUN_WOULD_PATCH", dec.action)
        self.assertEqual("1年点検", dec.target_band)

    def test_idempotency_and_zero_self_retrigger_after_patch(self):
        item = _prop(completion_date="2024-04-01", band="")  # 2y -> 2年点検
        fired1, _ = mod.should_trigger_sync(item, TODAY)
        self.assertTrue(fired1)
        dec1 = mod.evaluate_property_update(item, item, TODAY, dry_run=False)
        self.assertEqual("PATCH", dec1.action)
        self.assertEqual({"item/BuiltAgeBand/Value": "2年点検"}, dec1.patch_payload)

        after_patch = _prop(
            completion_date="2024-04-01",
            band=dec1.patch_payload["item/BuiltAgeBand/Value"],
            modified="2026-12-29T01:15:00Z",
        )
        fired2, reason2 = mod.should_trigger_sync(after_patch, TODAY)
        self.assertFalse(fired2)
        self.assertEqual("TRIGGER_SKIP_ALREADY_MATCHES", reason2)
        dec2 = mod.evaluate_property_update(after_patch, after_patch, TODAY, dry_run=False)
        self.assertEqual("SKIP", dec2.action)
        self.assertEqual("ALREADY_MATCHES", dec2.reason)


class BuiltAgeBandAnnualSweepSimulationTests(unittest.TestCase):
    def test_circuit_breaker_and_concurrent_skip_counts_require_rerun_until_converged(self):
        items = [_prop(item_id=i, completion_date="2015-05-01", band="") for i in range(1, 121)]
        dry = mod.simulate_annual_sweep(items, TODAY, dry_run=True, max_updates_per_run=50)
        self.assertEqual(120, dry.planned_updates)
        self.assertEqual(0, dry.applied_updates)
        self.assertEqual(0, dry.cap_reached_count)
        self.assertFalse(dry.circuit_breaker_tripped)
        self.assertFalse(dry.remaining_needs_rerun)

        # Simulate 1 concurrent modification on item #1 during pass 1
        latest_map = {r["ID"]: dict(r) for r in items}
        latest_map[1]["Modified"] = "2026-12-29T02:00:00Z"

        pass1 = mod.simulate_annual_sweep(items, TODAY, dry_run=False, max_updates_per_run=50, latest_by_id=latest_map)
        self.assertEqual(50, pass1.applied_updates)
        self.assertEqual(1, pass1.concurrent_skip_count)
        self.assertEqual(69, pass1.cap_reached_count)
        self.assertTrue(pass1.circuit_breaker_tripped)
        self.assertTrue(pass1.remaining_needs_rerun)

        pass2 = mod.simulate_annual_sweep(pass1.items, TODAY, dry_run=False, max_updates_per_run=50)
        self.assertEqual(50, pass2.applied_updates)
        self.assertEqual(20, pass2.cap_reached_count)
        self.assertTrue(pass2.remaining_needs_rerun)

        pass3 = mod.simulate_annual_sweep(pass2.items, TODAY, dry_run=False, max_updates_per_run=50)
        self.assertEqual(20, pass3.applied_updates)
        self.assertEqual(0, pass3.cap_reached_count)
        self.assertEqual(0, pass3.concurrent_skip_count)
        self.assertFalse(pass3.remaining_needs_rerun)

        pass4 = mod.simulate_annual_sweep(pass3.items, TODAY, dry_run=False, max_updates_per_run=50)
        self.assertEqual(0, pass4.planned_updates)
        self.assertEqual(0, pass4.applied_updates)
        self.assertFalse(pass4.remaining_needs_rerun)

    def test_sweep_skips_invalid_ids_and_protects_latest_unknown_value_on_reread(self):
        items = [
            _prop(item_id=None, completion_date="2020-05-01", band=""),
            _prop(item_id=2, completion_date="2020-05-01", band=""),
        ]
        # Item 2 is concurrently changed on server to an unknown string with same Modified edge case
        latest_map = {2: _prop(item_id=2, completion_date="2020-05-01", band="築5年未満")}
        res = mod.simulate_annual_sweep(items, TODAY, dry_run=False, allow_legacy_migration=True, latest_by_id=latest_map)
        self.assertEqual(0, res.applied_updates)
        self.assertEqual(1, res.reasons["INVALID_ITEM_ID"])
        self.assertEqual(1, res.concurrent_skip_count)
        self.assertEqual(1, res.reasons["UNKNOWN_CURRENT_VALUE"])

    def test_20261229_live_distribution_simulation_1027_items_with_age20_reclassification(self):
        """Reproduce 2026-12-29 audit distribution (1,027 items), including age=20 rows in '20年以上'."""
        items = []
        idx = 1
        # 272 items currently '20年以上': 252 truly >=21y (2000) + 20 at age=20 (2006 -> '20年点検')
        for _ in range(252):
            items.append(_prop(idx, "2000-05-01", "20年以上"))
            idx += 1
        for _ in range(20):
            items.append(_prop(idx, "2006-05-01", "20年以上"))
            idx += 1
        # 689 legacy items: 322 '10〜20年', 295 '2〜10年', 70 '平成6年以前', 2 '築2年未満'
        for _ in range(322):
            items.append(_prop(idx, "2012-05-01", "10〜20年"))
            idx += 1
        for _ in range(295):
            items.append(_prop(idx, "2020-05-01", "2〜10年"))
            idx += 1
        for _ in range(70):
            items.append(_prop(idx, "1990-05-01", "平成6年以前"))
            idx += 1
        for _ in range(2):
            items.append(_prop(idx, "2025-05-01", "築2年未満"))
            idx += 1
        # 2 blank with CompletionDate
        for _ in range(2):
            items.append(_prop(idx, "2024-05-01", ""))
            idx += 1
        # 64 blank without CompletionDate
        for _ in range(64):
            items.append(_prop(idx, "", ""))
            idx += 1
        self.assertEqual(1027, len(items))

        # Default (allow_legacy_migration=False): 2 blank + 20 age-20 '20年以上' rows = 22 planned (within 2..274)
        res_locked = mod.simulate_annual_sweep(items, TODAY, dry_run=True, allow_legacy_migration=False)
        self.assertEqual(22, res_locked.planned_updates)
        self.assertEqual(689, res_locked.reasons["LEGACY_VALUE_LOCKED"])
        self.assertEqual(64, res_locked.reasons["MISSING_COMPLETION_DATE"])
        self.assertEqual(252, res_locked.reasons["ALREADY_MATCHES"])

        # Approved migration (allow_legacy_migration=True): 689 legacy + 2 blank + 20 age-20 = 711 (within 691..963)
        res_migr = mod.simulate_annual_sweep(
            items, TODAY, dry_run=False, allow_legacy_migration=True, max_updates_per_run=1000
        )
        self.assertEqual(711, res_migr.applied_updates)
        self.assertEqual(64, res_migr.reasons["MISSING_COMPLETION_DATE"])
        self.assertEqual(252, res_migr.reasons["ALREADY_MATCHES"])
        self.assertFalse(res_migr.remaining_needs_rerun)

        # Re-run after migration -> 0 updates!
        res_rerun = mod.simulate_annual_sweep(
            res_migr.items, TODAY, dry_run=False, allow_legacy_migration=False, max_updates_per_run=1000
        )
        self.assertEqual(0, res_rerun.planned_updates)
        self.assertEqual(0, res_rerun.applied_updates)


if __name__ == "__main__":
    unittest.main()
