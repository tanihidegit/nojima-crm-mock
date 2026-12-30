"""Comprehensive offline test suite for Opportunity -> WorkHistory synthetic sandbox slice.

Covers docs/customer_data/CUSTOMER_IMPLEMENTATION_ROADMAP.md (Slice 1) and
docs/flows/opportunity_to_work_test_plan.md (Cases A1-A5, B1-B3, C1-C4 incl. C3-C3j,
D1-D5 + CUSTOMER_MISSING, E1-E4), rollback/restore, CAML views, contract alignment,
and negative integrity/PII controls.

Run: python -I tools/opp_to_work/tests/test_opp_to_work.py
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.opp_to_work.integrity import (  # noqa: E402
    PROPERTY_NOT_FOUND_VIEW_CAML,
    WON_WITHOUT_WORK_VIEW_CAML,
    evaluate_caml_view,
    run_named_schema_view,
    validate_store_against_contract,
    verify_store_integrity,
)
from tools.opp_to_work.sandbox_acceptance import main as acceptance_main  # noqa: E402
from tools.opp_to_work.store import (  # noqa: E402
    JST,
    DEFAULT_SAMPLE_DIR,
    DEFAULT_SCHEMA_PATH,
    PreconditionFailedError,
    SandboxStore,
    SchemaViolationError,
    StoreOperationError,
    SyntheticDataGuardError,
)
from tools.opp_to_work.transition import (  # noqa: E402
    ABANDONED_SOURCE,
    identify_rollback_candidates,
    is_abandoned_work,
    is_adopted_work,
    restore_from_recycle_bin,
    rollback_work_history,
    run_opportunity_to_work,
    sweep_stage1_mark,
    sweep_stage2_delete,
)


def make_store(schema_mode: str = "current", start: datetime | None = None):
    clock_box = [start or datetime(2026, 12, 2, 9, 0, 0, tzinfo=JST)]
    store = SandboxStore.from_sample_csvs(
        sample_dir=DEFAULT_SAMPLE_DIR,
        schema_path=DEFAULT_SCHEMA_PATH,
        schema_mode=schema_mode,
        clock=lambda: clock_box[0],
    )
    return store, clock_box


class NormalAndWritebackTests(unittest.TestCase):
    """Test plan A1-A5 (normal & scope filtering) and B1-B3 (bidirectional write-back & mirrors)."""

    def test_a1_b1_b2_b3_new_build_transition_and_contract_validation(self):
        store, _ = make_store("current")
        opp = store.get_by_key("Opportunities", "OPP-0001")
        self.assertIsNotNone(opp)
        before_count = len(store.list_items("WorkHistory"))

        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        res = run_opportunity_to_work(store, opp["Id"])

        self.assertEqual(res.status, "CREATED")
        self.assertIsNone(res.warning_code)
        self.assertIsNone(res.error_code)
        self.assertEqual(len(store.list_items("WorkHistory")), before_count + 1)

        work = store.get_item("WorkHistory", res.work_sp_id)
        updated_opp = store.get_item("Opportunities", opp["Id"])
        customer = store.get_item("CustomersV1", opp["CustomerId"])
        prop = store.get_item("Properties", opp["Property"])

        # A1: §4 transfer fields
        self.assertEqual(work["Title"], f"【新築工事】{customer['Title']} / OPP-0001")
        self.assertRegex(work["WorkId"], r"^W\d{5}$")
        self.assertEqual(work["WorkType"], "新築")
        self.assertEqual(work["WorkClass"], "通常")
        self.assertEqual(work["WorkStatus"], "デザイナー打合せ開始")
        self.assertEqual(work["OpportunityPhase"], "7.契約")
        self.assertEqual(work["Amount"], opp["EstimatedAmount"])
        self.assertEqual(work["AssignedTo"], opp["SalesOwner"])
        self.assertEqual(work["Source"], "Opportunity転記")
        self.assertEqual(work["ContractStatus"], "本契約")
        self.assertEqual(work["ContractSignedOn"], "2026-12-02")
        self.assertEqual(work["OpportunityExpectedCloseOn"], opp["ExpectedCloseOn"])
        self.assertTrue(work["RunId"].startswith("OPP2WORK-20261202090000"))

        # B1-B3: Bidirectional Lookup & Code mirrors
        self.assertEqual(updated_opp["WorkId"], work["Id"])
        self.assertEqual(work["Opportunity"], updated_opp["Id"])
        self.assertEqual(work["OpportunityCode"], "OPP-0001")
        self.assertEqual(work["Customer"], customer["Id"])
        self.assertEqual(work["CustomerCode"], customer["CustomerId"])
        self.assertEqual(work["Property"], prop["Id"])
        self.assertEqual(work["PropertyCode"], prop["PropertyId"])

        # Full integrity & committed CRM contract validation (strict_choices=True)
        self.assertEqual(verify_store_integrity(store), [])
        self.assertEqual(validate_store_against_contract(store), [])

    def test_a2_a3_work_category_mapping(self):
        cases = (
            ("OPP-0002", "リフォーム工事(100万円以上)", "内装リフォーム"),
            ("OPP-0003", "増改築工事", "増改築"),
            ("OPP-0004", "大規模リノベーション", "増改築"),
        )
        for opp_key, expected_cat, expected_type in cases:
            with self.subTest(opp_key=opp_key):
                store, _ = make_store("current")
                opp = store.get_by_key("Opportunities", opp_key)
                self.assertEqual(opp["WorkCategory"], expected_cat)
                patch = {"Phase": "7.契約", "Outcome": "成約"}
                if opp["Property"] is None:
                    prop = next(p for p in store.list_items("Properties") if p["CustomerCode"] == opp["CustomerCode"])
                    patch.update({"Property": prop["Id"], "PropertyCode": prop["PropertyId"]})
                store.update_item("Opportunities", opp["Id"], patch)
                res = run_opportunity_to_work(store, opp["Id"])
                self.assertEqual(res.status, "CREATED")
                work = store.get_item("WorkHistory", res.work_sp_id)
                self.assertEqual(work["WorkType"], expected_type)
                self.assertEqual(validate_store_against_contract(store), [])

    def test_a4_small_work_excluded_with_no_log(self):
        store, _ = make_store("current")
        opp = store.get_by_key("Opportunities", "OPP-0006")
        self.assertEqual(opp["WorkCategory"], "小口工事(100万円未満)")
        before_works = len(store.list_items("WorkHistory"))
        before_logs = len(store.list_items("ActivityLogs"))

        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        res = run_opportunity_to_work(store, opp["Id"])

        self.assertEqual(res.status, "SKIPPED_OUT_OF_SCOPE")
        self.assertEqual(len(store.list_items("WorkHistory")), before_works)
        self.assertEqual(len(store.list_items("ActivityLogs")), before_logs)

    def test_a5_phase_7_while_in_progress_does_not_create(self):
        store, _ = make_store("current")
        opp = store.get_by_key("Opportunities", "OPP-0017")
        before_works = len(store.list_items("WorkHistory"))

        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "進行中"})
        res = run_opportunity_to_work(store, opp["Id"])

        self.assertEqual(res.status, "SKIPPED_CONDITION")
        self.assertEqual(len(store.list_items("WorkHistory")), before_works)

    def test_empty_work_category_fails_closed_without_guessing(self):
        store, _ = make_store("current")
        opp = store.get_by_key("Opportunities", "OPP-0001")
        before_works = len(store.list_items("WorkHistory"))

        store.update_item(
            "Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約", "WorkCategory": None}
        )
        res = run_opportunity_to_work(store, opp["Id"])

        self.assertEqual(res.status, "SKIPPED_UNKNOWN_CATEGORY")
        self.assertEqual(len(store.list_items("WorkHistory")), before_works)

    def test_active_opportunity_code_match_cardinality(self):
        # Zero matches creates one row; exactly one active match is recovered; two matches fail closed.
        store, _ = make_store("current")
        opp = store.get_by_key("Opportunities", "OPP-0001")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        created = run_opportunity_to_work(store, opp["Id"])
        self.assertEqual(created.status, "CREATED")
        self.assertEqual(created.error_code, None)
        self.assertEqual(created.activity_log_ids, [])

        store.update_item("Opportunities", opp["Id"], {"WorkId": None})
        recovered = run_opportunity_to_work(store, opp["Id"])
        self.assertEqual(recovered.status, "RECOVERED_WRITEBACK")
        self.assertEqual(recovered.work_sp_id, created.work_sp_id)
        self.assertEqual(recovered.activity_log_ids, [])

        original = store.get_item("WorkHistory", created.work_sp_id)
        duplicate_payload = {
            key: value
            for key, value in original.items()
            if not key.startswith("_") and key != "Id"
        }
        duplicate_payload["WorkId"] = store.next_work_id()
        duplicate_payload["RunId"] = "OPP2WORK-SYNTHETIC-DUPLICATE"
        duplicate = store.create_item("WorkHistory", duplicate_payload)
        store.update_item("Opportunities", opp["Id"], {"WorkId": None})
        before_logs = len(store.list_items("ActivityLogs"))

        rejected = run_opportunity_to_work(store, opp["Id"])
        self.assertEqual(rejected.status, "DUPLICATE_DETECTED")
        self.assertEqual(rejected.error_code, "DUPLICATE_WORKID")
        self.assertEqual(rejected.work_sp_id, None)
        self.assertEqual(rejected.duplicate_work_ids, sorted([original["WorkId"], duplicate["WorkId"]]))
        self.assertIsNone(store.get_item("Opportunities", opp["Id"])["WorkId"])
        self.assertEqual(len(store.list_items("ActivityLogs")), before_logs + 1)
        log = store.get_item("ActivityLogs", rejected.activity_log_ids[0])
        self.assertEqual(log["ErrorCode"], "DUPLICATE_WORKID")
        self.assertEqual(
            log["Summary"],
            "[OPP2WORK] OPP-0001 ErrorCode=DUPLICATE_WORKID ActiveMatches=2 "
            f"ManualReconciliationRequired RunId={rejected.run_id}",
        )

        lock_store, _ = make_store("lock_preview")
        lock_opp = lock_store.get_by_key("Opportunities", "OPP-0001")
        lock_store.update_item(
            "Opportunities", lock_opp["Id"], {"Phase": "7.契約", "Outcome": "成約"}
        )
        lock_first = run_opportunity_to_work(lock_store, lock_opp["Id"])
        lock_original = lock_store.get_item("WorkHistory", lock_first.work_sp_id)
        lock_duplicate_payload = {
            key: value
            for key, value in lock_original.items()
            if not key.startswith("_") and key != "Id"
        }
        lock_duplicate_payload["WorkId"] = lock_store.next_work_id()
        lock_duplicate = lock_store.create_item("WorkHistory", lock_duplicate_payload)
        lock_store.update_item("Opportunities", lock_opp["Id"], {"WorkId": None})

        lock_rejected = run_opportunity_to_work(lock_store, lock_opp["Id"])
        self.assertEqual(lock_rejected.error_code, "DUPLICATE_WORKID")
        self.assertEqual(
            lock_rejected.duplicate_work_ids,
            sorted([lock_original["WorkId"], lock_duplicate["WorkId"]]),
        )
        self.assertIsNone(lock_store.get_item("Opportunities", lock_opp["Id"])["WorkId"])
        self.assertIsNone(lock_store.get_item("Opportunities", lock_opp["Id"])["WorkCreationLock"])


class IdempotencyAndLockingTests(unittest.TestCase):
    """Test plan C1-C4 (idempotency, fallback G1-G5, atomic lock/fencing, 412 branching, 2-stage sweep)."""

    def test_optional_lookup_boundaries_and_bidirectional_link_mismatch(self):
        store, _ = make_store("current")
        work = store.get_by_key("WorkHistory", "W00001")

        # U-L5: optional Property and its Code are both empty without a finding.
        store.update_item("WorkHistory", work["Id"], {"Property": None, "PropertyCode": None})
        codes = {f.code for f in verify_store_integrity(store)}
        self.assertNotIn("PROPERTY_CODE_WITHOUT_LOOKUP", codes)
        self.assertNotIn("PROPERTY_CODE_MIRROR_MISMATCH", codes)

        # U-L6 / X-7: the Code-only half is explicitly rejected.
        store.update_item("WorkHistory", work["Id"], {"PropertyCode": "B0001"})
        self.assertIn("PROPERTY_CODE_WITHOUT_LOOKUP", {f.code for f in verify_store_integrity(store)})
        store.update_item(
            "WorkHistory", work["Id"],
            {"Property": store.get_by_key("Properties", "B0001")["Id"], "PropertyCode": None},
        )
        self.assertIn("PROPERTY_CODE_MIRROR_MISMATCH", {f.code for f in verify_store_integrity(store)})

        # Restore the sample and point an opportunity at a work linked elsewhere.
        store.update_item("WorkHistory", work["Id"], {"Property": store.get_by_key("Properties", "B0001")["Id"], "PropertyCode": "B0001"})
        opp = store.get_by_key("Opportunities", "OPP-0001")
        store.update_item("Opportunities", opp["Id"], {"WorkId": work["Id"]})
        self.assertIn("BIDIRECTIONAL_LINK_MISMATCH", {f.code for f in verify_store_integrity(store)})

    def test_c1_c2_resave_and_manual_button_are_idempotent(self):
        store, _ = make_store("current")
        opp = store.get_by_key("Opportunities", "OPP-0001")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        first = run_opportunity_to_work(store, opp["Id"], system="F1")
        self.assertEqual(first.status, "CREATED")
        count_after_first = len(store.list_items("WorkHistory"))
        logs_after_first = len(store.list_items("ActivityLogs"))

        # C1: Edit unrelated field & re-trigger System 1
        store.update_item("Opportunities", opp["Id"], {"NextActionNote": "契約書受領済み(架空)"})
        r_c1 = run_opportunity_to_work(store, opp["Id"], system="F1", phase_or_outcome_changed=False)
        # C2: Press System 2 manual button
        r_c2 = run_opportunity_to_work(store, opp["Id"], system="F2")

        self.assertEqual(r_c1.status, "SKIPPED_ALREADY_LINKED")
        self.assertEqual(r_c2.status, "SKIPPED_ALREADY_LINKED")
        self.assertEqual(len(store.list_items("WorkHistory")), count_after_first)
        self.assertEqual(len(store.list_items("ActivityLogs")), logs_after_first)

    def test_c4_writeback_recovery_does_not_duplicate(self):
        store, _ = make_store("current")
        opp = store.get_by_key("Opportunities", "OPP-0002")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        first = run_opportunity_to_work(store, opp["Id"])
        self.assertEqual(first.status, "CREATED")
        count_after_first = len(store.list_items("WorkHistory"))

        # Simulate lost write-back by clearing Opportunities.WorkId
        store.update_item("Opportunities", opp["Id"], {"WorkId": None})
        rec = run_opportunity_to_work(store, opp["Id"], system="F2")

        self.assertEqual(rec.status, "RECOVERED_WRITEBACK")
        self.assertEqual(rec.work_sp_id, first.work_sp_id)
        self.assertEqual(rec.work_id, first.work_id)
        self.assertEqual(len(store.list_items("WorkHistory")), count_after_first)
        self.assertEqual(store.get_item("Opportunities", opp["Id"])["WorkId"], first.work_sp_id)
        self.assertEqual(verify_store_integrity(store), [])

    def test_c3b_fallback_g5_fails_closed_on_duplicate_without_autodelete(self):
        store, _ = make_store("current")
        opp = store.get_by_key("Opportunities", "OPP-0001")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})

        # Simulate race window between G2 and G4: System 2 sneaks in after System 1 creates its row
        second_results = []

        def race_create_second(_work_1):
            # Force a concurrent WorkHistory creation for the same OpportunityCode before write-back
            second_results.append(
                store.create_item(
                    "WorkHistory",
                    {
                        "Title": "【新築工事】株式会社ＡＢＣ住建(架空) / OPP-0001",
                        "WorkId": store.next_work_id(),
                        "Customer": opp["CustomerId"],
                        "CustomerCode": opp["CustomerCode"],
                        "Property": opp["Property"],
                        "PropertyCode": opp["PropertyCode"],
                        "WorkClass": "通常",
                        "WorkType": "新築",
                        "WorkStatus": "デザイナー打合せ開始",
                        "Source": "Opportunity転記",
                        "RunId": "OPP2WORK-RACE-B",
                        "OpportunityPhase": "7.契約",
                        "ContractStatus": "本契約",
                        "ContractSignedOn": "2026-12-02",
                        "Opportunity": opp["Id"],
                        "OpportunityCode": "OPP-0001",
                    },
                )
            )

        res = run_opportunity_to_work(
            store, opp["Id"], system="F1", use_lock=False, on_after_create_before_l4=race_create_second
        )
        self.assertEqual(res.status, "DUPLICATE_DETECTED")
        self.assertEqual(res.error_code, "DUPLICATE_WORKID")
        self.assertEqual(len(res.duplicate_work_ids), 2)
        # Both rows remain for an operator; no row is selected as canonical.
        all_for_opp = store.list_items("WorkHistory", lambda w: w.get("OpportunityCode") == "OPP-0001")
        self.assertEqual(len(all_for_opp), 2)
        self.assertIsNone(store.get_item("Opportunities", opp["Id"])["WorkId"])
        log = store.get_item("ActivityLogs", res.activity_log_ids[0])
        self.assertEqual(log["ErrorCode"], "DUPLICATE_WORKID")
        self.assertIn("ActiveMatches=2 ManualReconciliationRequired", log["Summary"])

    def test_g5_conditional_workid_clear_preserves_concurrent_manual_link(self):
        store, _ = make_store("current")
        manual_opp = store.get_by_key("Opportunities", "OPP-0002")
        store.update_item(
            "Opportunities", manual_opp["Id"], {"Phase": "7.契約", "Outcome": "成約"}
        )
        manual_work = run_opportunity_to_work(store, manual_opp["Id"])
        target_opp = store.get_by_key("Opportunities", "OPP-0001")
        store.update_item(
            "Opportunities", target_opp["Id"], {"Phase": "7.契約", "Outcome": "成約"}
        )

        def create_concurrent_duplicate(created_work):
            payload = {
                key: value
                for key, value in created_work.items()
                if not key.startswith("_") and key != "Id"
            }
            payload["WorkId"] = store.next_work_id()
            payload["RunId"] = "OPP2WORK-SYNTHETIC-CONCURRENT-DUPLICATE"
            store.create_item("WorkHistory", payload)

        def set_manual_link_during_clear(item_id, patch):
            self.assertEqual(patch, {"WorkId": None})
            store.update_item(
                "Opportunities",
                item_id,
                {"WorkId": manual_work.work_sp_id},
                allow_dangling_lookup=True,
            )

        def arm_race_after_writeback(_work):
            # The first hook runs on this invocation's write-back, then arms a competing
            # human update immediately before G5's conditional clear.
            store.add_before_update_hook(
                "Opportunities",
                lambda _item_id, _patch: store.add_before_update_hook(
                    "Opportunities", set_manual_link_during_clear
                ),
            )

        result = run_opportunity_to_work(
            store,
            target_opp["Id"],
            use_lock=False,
            on_after_create_before_l4=create_concurrent_duplicate,
            on_before_writeback=arm_race_after_writeback,
        )
        self.assertEqual(result.status, "DUPLICATE_DETECTED")
        self.assertEqual(result.error_code, "DUPLICATE_WORKID")
        updated_target = store.get_item("Opportunities", target_opp["Id"])
        self.assertEqual(updated_target["WorkId"], manual_work.work_sp_id)
        log = store.get_item("ActivityLogs", result.activity_log_ids[0])
        self.assertEqual(log["ErrorCode"], "DUPLICATE_WORKID")
        self.assertEqual(
            log["Summary"],
            f"[OPP2WORK] OPP-0001 ErrorCode=DUPLICATE_WORKID ActiveMatches=2 "
            f"ManualReconciliationRequired RunId={result.run_id}",
        )
        self.assertNotIn("株式会社", log["Summary"])

    def test_c3_c3c_atomic_lock_blocks_concurrent_caller_with_lock_held_no_error_log(self):
        store, _ = make_store("lock_preview")
        opp = store.get_by_key("Opportunities", "OPP-0001")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        logs_before = len(store.list_items("ActivityLogs"))

        concurrent_results = []

        def launch_f2_while_f1_holds_lock(_opp_locked, token):
            self.assertEqual(token, 1)
            concurrent_results.append(run_opportunity_to_work(store, opp["Id"], system="F2", run_suffix="B"))

        res_f1 = run_opportunity_to_work(
            store, opp["Id"], system="F1", run_suffix="A", on_after_lock=launch_f2_while_f1_holds_lock
        )
        self.assertEqual(res_f1.status, "CREATED")
        self.assertEqual(res_f1.lock_token, 1)
        self.assertEqual(len(concurrent_results), 1)
        self.assertEqual(concurrent_results[0].status, "LOCK_HELD")
        # LOCK_HELD produces zero error ActivityLogs; LockToken persisted as 1; lock cleared
        self.assertEqual(len(store.list_items("ActivityLogs")), logs_before)
        final_opp = store.get_item("Opportunities", opp["Id"])
        self.assertEqual(final_opp["LockToken"], 1)
        self.assertIsNone(final_opp["WorkCreationLock"])
        self.assertEqual(final_opp["WorkId"], res_f1.work_sp_id)

    def test_c3d_c3f_c3g_expired_takeover_increments_token_and_fences_old_holder(self):
        store, clock_box = make_store("lock_preview")
        opp = store.get_by_key("Opportunities", "OPP-0001")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})

        res_b_holder = []

        def pause_a_after_create_then_b_takes_over(work_a):
            # Advance clock past 10-minute TTL
            clock_box[0] = clock_box[0] + timedelta(minutes=11)
            # Simulate B creating its own row (A's row marked/bypassed) by first having A's row not adopted:
            # Wait: test pure C3d where A's row is NOT adopted (e.g. A created W_A, B runs after A's row is marked,
            # OR B creates W_B while A's L4 is paused): let's verify both C3d (B commits its own W_B) and C3e (B adopts W_A).
            # For C3d, suppose A paused right before L4 while B acquired lock +1 and created its own W_B:
            cur_opp = store.get_item("Opportunities", opp["Id"])
            # B acquires expired lock with mandatory LockToken +1 (1 -> 2)
            expires = (clock_box[0] + timedelta(minutes=10)).isoformat()
            store.update_item(
                "Opportunities",
                opp["Id"],
                {"WorkCreationLock": f"F2:OPP2WORK-B|{expires}", "LockToken": cur_opp["LockToken"] + 1},
                if_match=cur_opp["_etag"],
            )
            # B creates its own WorkHistory W_B and commits WorkId=W_B
            work_b = store.create_item(
                "WorkHistory",
                {
                    "Title": work_a["Title"],
                    "WorkId": store.next_work_id(),
                    "Customer": work_a["Customer"],
                    "CustomerCode": work_a["CustomerCode"],
                    "Property": work_a["Property"],
                    "PropertyCode": work_a["PropertyCode"],
                    "WorkClass": "通常",
                    "WorkType": "新築",
                    "WorkStatus": "デザイナー打合せ開始",
                    "Source": "Opportunity転記",
                    "RunId": "OPP2WORK-B-T2",
                    "OpportunityPhase": "7.契約",
                    "ContractStatus": "本契約",
                    "ContractSignedOn": "2026-12-02",
                    "Opportunity": opp["Id"],
                    "OpportunityCode": "OPP-0001",
                },
            )
            res_b_holder.append(work_b)
            # Note: Leave WorkId=None during A's L4 check first so A hits LOCK_FENCED (not WRITE_OBSOLETE)
            # -> Wait: C3d tests LOCK_FENCED when B holds LockToken=2 before B finishes L5, OR after.
            # Here B holds LockToken=2 (WorkId still None), so A hits exact LOCK_FENCED!

        res_a = run_opportunity_to_work(
            store,
            opp["Id"],
            system="F1",
            run_suffix="A",
            on_after_create_before_l4=pause_a_after_create_then_b_takes_over,
        )
        work_b = res_b_holder[0]
        # Now B commits L5
        cur_opp = store.get_item("Opportunities", opp["Id"])
        store.update_item(
            "Opportunities",
            opp["Id"],
            {"WorkId": work_b["Id"], "WorkCreationLock": ""},
            if_match=cur_opp["_etag"],
        )

        # Verify C3d/C3f/C3g expectations:
        self.assertEqual(res_a.status, "LOCK_FENCED")
        self.assertEqual(res_a.error_code, "LOCK_FENCED")
        self.assertIsNotNone(res_a.abandoned_work_id)
        # A's row is NOT deleted; it is marked -ABANDONED + Source='Opportunity転記(廃棄)'
        work_a_final = store.get_item("WorkHistory", res_a.work_sp_id)
        self.assertIsNotNone(work_a_final)
        self.assertTrue(is_abandoned_work(work_a_final))
        self.assertEqual(work_a_final["Source"], ABANDONED_SOURCE)
        self.assertTrue(work_a_final["RunId"].endswith("-ABANDONED"))

        # B's row is the single valid WorkHistory linked by Opportunities.WorkId; LockToken incremented to 2
        final_opp = store.get_item("Opportunities", opp["Id"])
        self.assertEqual(final_opp["LockToken"], 2)
        self.assertEqual(final_opp["WorkId"], work_b["Id"])
        active_works = [
            w
            for w in store.list_items("WorkHistory", lambda w: w.get("OpportunityCode") == "OPP-0001")
            if not is_abandoned_work(w)
        ]
        self.assertEqual([w["Id"] for w in active_works], [work_b["Id"]])

        # ActivityLogs has ErrorCode=LOCK_FENCED
        fenced_logs = [
            a for a in store.list_items("ActivityLogs") if a.get("ErrorCode") == "LOCK_FENCED"
        ]
        self.assertEqual(len(fenced_logs), 1)
        self.assertEqual(fenced_logs[0]["WorkId"], res_a.work_sp_id)

        # Sweep Stage 1 lists A's abandoned row in awaiting_stage2; Stage 2 deletes only A's row after 24h
        s1 = sweep_stage1_mark(store)
        self.assertIn(work_a_final["WorkId"], s1.stage1_awaiting_stage2)
        clock_box[0] = clock_box[0] + timedelta(hours=25)
        s2 = sweep_stage2_delete(store)
        self.assertEqual(s2.deleted_work_ids, [work_a_final["WorkId"]])
        self.assertIsNotNone(store.get_item("WorkHistory", work_b["Id"]))
        self.assertEqual(verify_store_integrity(store), [])

    def test_c3e_adopt_vs_abandon_mutual_exclusion_both_directions(self):
        # Direction 1: B takes over after expiry and adopts A's row (-ADOPTED-T2) BEFORE A tries to abandon
        store1, clock1 = make_store("lock_preview")
        opp1 = store1.get_by_key("Opportunities", "OPP-0002")
        store1.update_item("Opportunities", opp1["Id"], {"Phase": "7.契約", "Outcome": "成約"})

        b_adopted_res = []

        def b_takes_over_and_adopts_before_a_resumes(_work_a):
            clock1[0] = clock1[0] + timedelta(minutes=11)
            b_adopted_res.append(run_opportunity_to_work(store1, opp1["Id"], system="F2", run_suffix="B"))

        res_a1 = run_opportunity_to_work(
            store1, opp1["Id"], system="F1", run_suffix="A", on_after_create_before_l4=b_takes_over_and_adopts_before_a_resumes
        )
        res_b1 = b_adopted_res[0]
        self.assertEqual(res_b1.status, "RECOVERED_WRITEBACK")
        self.assertEqual(res_b1.lock_token, 2)
        self.assertEqual(res_a1.status, "LOCK_FENCED")
        self.assertIsNone(res_a1.abandoned_work_id)
        # Adopted row is NOT abandoned and remains linked as valid WorkId!
        adopted_row = store1.get_item("WorkHistory", res_b1.work_sp_id)
        self.assertTrue(is_adopted_work(adopted_row))
        self.assertFalse(is_abandoned_work(adopted_row))
        self.assertEqual(store1.get_item("Opportunities", opp1["Id"])["WorkId"], adopted_row["Id"])
        self.assertEqual(verify_store_integrity(store1), [])

        # Direction 2: A abandons its row first -> B refuses to adopt -ABANDONED row and creates fresh row
        store2, clock2 = make_store("lock_preview")
        opp2 = store2.get_by_key("Opportunities", "OPP-0002")
        store2.update_item("Opportunities", opp2["Id"], {"Phase": "7.契約", "Outcome": "成約"})

        def b_acquires_lock_only(_work_a):
            clock2[0] = clock2[0] + timedelta(minutes=11)
            cur = store2.get_item("Opportunities", opp2["Id"])
            expires = (clock2[0] + timedelta(minutes=10)).isoformat()
            store2.update_item(
                "Opportunities",
                opp2["Id"],
                {"WorkCreationLock": f"F2:PRELOCK|{expires}", "LockToken": cur["LockToken"] + 1},
                if_match=cur["_etag"],
            )

        res_a2 = run_opportunity_to_work(
            store2, opp2["Id"], system="F1", run_suffix="A", on_after_create_before_l4=b_acquires_lock_only
        )
        self.assertEqual(res_a2.status, "LOCK_FENCED")
        self.assertIsNotNone(res_a2.abandoned_work_id)
        # Advance clock past B's prelock and run real B -> must NOT adopt A's -ABANDONED row, must create fresh row
        clock2[0] = clock2[0] + timedelta(minutes=11)
        res_b2 = run_opportunity_to_work(store2, opp2["Id"], system="F2", run_suffix="B")
        self.assertEqual(res_b2.status, "CREATED")
        self.assertNotEqual(res_b2.work_sp_id, res_a2.work_sp_id)
        self.assertEqual(store2.get_item("Opportunities", opp2["Id"])["WorkId"], res_b2.work_sp_id)
        self.assertEqual(verify_store_integrity(store2), [])

    def test_c3h_normal_edit_412_retries_and_succeeds_without_abandoning(self):
        store, _ = make_store("lock_preview")
        opp = store.get_by_key("Opportunities", "OPP-0003")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})

        # Another user edits NextActionNote right before the first two L5 writebacks (normal 412)
        edits_left = [2]

        def simulate_normal_edit(_work):
            if edits_left[0] > 0:
                edits_left[0] -= 1
                store.update_item(
                    "Opportunities",
                    opp["Id"],
                    {"NextActionNote": f"営業メモ追記#{edits_left[0]}(架空)"},
                )

        res = run_opportunity_to_work(
            store, opp["Id"], system="F1", on_before_writeback=simulate_normal_edit
        )
        self.assertEqual(res.status, "CREATED")
        self.assertEqual(res.backoff_seconds, [1, 2])
        self.assertIsNone(res.error_code)
        work = store.get_item("WorkHistory", res.work_sp_id)
        self.assertFalse(is_abandoned_work(work))
        self.assertEqual(store.get_item("Opportunities", opp["Id"])["WorkId"], res.work_sp_id)
        fenced_logs = [a for a in store.list_items("ActivityLogs") if a.get("ErrorCode") == "LOCK_FENCED"]
        self.assertEqual(fenced_logs, [])

    def test_c3h_exhausted_412_retries_logs_writeback_failed_without_abandoning_and_c4_recovers(self):
        store, clock_box = make_store("lock_preview")
        opp = store.get_by_key("Opportunities", "OPP-0003")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})

        # Every L5 attempt hits a normal concurrent edit (> N=3 retries)
        def always_normal_edit(_work):
            store.update_item("Opportunities", opp["Id"], {"NextActionNote": "連続編集(架空)"})

        res = run_opportunity_to_work(
            store, opp["Id"], system="F1", on_before_writeback=always_normal_edit
        )
        self.assertEqual(res.status, "FAILED")
        self.assertEqual(res.error_code, "WRITEBACK_FAILED")
        self.assertEqual(res.backoff_seconds, [1, 2, 3])
        # WorkHistory row is NOT abandoned and NOT deleted!
        work = store.get_item("WorkHistory", res.work_sp_id)
        self.assertIsNotNone(work)
        self.assertFalse(is_abandoned_work(work))
        wb_logs = [a for a in store.list_items("ActivityLogs") if a.get("ErrorCode") == "WRITEBACK_FAILED"]
        self.assertEqual(len(wb_logs), 1)

        # Lock expires naturally after 10 minutes -> C4 recovery adopts & commits with 0 duplicates
        clock_box[0] = clock_box[0] + timedelta(minutes=11)
        before_works = len(store.list_items("WorkHistory"))
        rec = run_opportunity_to_work(store, opp["Id"], system="F2")
        self.assertEqual(rec.status, "RECOVERED_WRITEBACK")
        self.assertEqual(rec.work_sp_id, res.work_sp_id)
        self.assertEqual(len(store.list_items("WorkHistory")), before_works)
        self.assertEqual(verify_store_integrity(store), [])

    def test_c3j_412_workid_revalidation_other_row_vs_own_row(self):
        # Subcase 1: Another path wrote a DIFFERENT WorkHistory Y -> WRITE_OBSOLETE + -ABANDONED-WONRACE
        store, _ = make_store("lock_preview")
        opp = store.get_by_key("Opportunities", "OPP-0001")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})

        other_work_holder = []

        def other_path_writes_work_y(work_a):
            work_y = store.create_item(
                "WorkHistory",
                {
                    "Title": work_a["Title"],
                    "WorkId": store.next_work_id(),
                    "Customer": work_a["Customer"],
                    "CustomerCode": work_a["CustomerCode"],
                    "Property": work_a["Property"],
                    "PropertyCode": work_a["PropertyCode"],
                    "WorkClass": "通常",
                    "WorkType": "新築",
                    "WorkStatus": "デザイナー打合せ開始",
                    "Source": "システム入力",
                    "Opportunity": opp["Id"],
                    "OpportunityCode": "OPP-0001",
                },
            )
            other_work_holder.append(work_y)
            store.update_item("Opportunities", opp["Id"], {"WorkId": work_y["Id"]})

        res = run_opportunity_to_work(
            store, opp["Id"], system="F1", on_before_writeback=other_path_writes_work_y
        )
        work_y = other_work_holder[0]
        self.assertEqual(res.status, "WRITE_OBSOLETE")
        self.assertEqual(res.error_code, "WRITE_OBSOLETE")
        self.assertEqual(store.get_item("Opportunities", opp["Id"])["WorkId"], work_y["Id"])
        # Own row marked -ABANDONED-WONRACE and NOT deleted
        ab_work = store.get_by_key("WorkHistory", res.abandoned_work_id)
        self.assertIsNotNone(ab_work)
        self.assertTrue(ab_work["RunId"].endswith("-ABANDONED-WONRACE"))
        self.assertEqual(ab_work["Source"], ABANDONED_SOURCE)
        obs_logs = [a for a in store.list_items("ActivityLogs") if a.get("ErrorCode") == "WRITE_OBSOLETE"]
        self.assertEqual(len(obs_logs), 1)

        # Subcase 2: Own row was ALREADY written to WorkId (lost response) -> COMMITTED, not abandoned
        store2, _ = make_store("lock_preview")
        opp2 = store2.get_by_key("Opportunities", "OPP-0002")
        store2.update_item("Opportunities", opp2["Id"], {"Phase": "7.契約", "Outcome": "成約"})

        def simulate_lost_response(work_a):
            # Simulate previous commit already saved WorkId=work_a["Id"] (leaving lock to be cleared)
            store2.update_item("Opportunities", opp2["Id"], {"WorkId": work_a["Id"]})

        res2 = run_opportunity_to_work(
            store2, opp2["Id"], system="F1", on_before_writeback=simulate_lost_response
        )
        self.assertEqual(res2.status, "COMMITTED")
        self.assertIsNone(res2.abandoned_work_id)
        self.assertFalse(is_abandoned_work(store2.get_item("WorkHistory", res2.work_sp_id)))
        self.assertIsNone(store2.get_item("Opportunities", opp2["Id"])["WorkCreationLock"])

    def test_c3i_two_stage_sweep_blocks_adoption_and_verifies_ref_zero(self):
        store, clock_box = make_store("lock_preview")
        opp = store.get_by_key("Opportunities", "OPP-0001")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})

        # Create an orphan WorkHistory row (e.g. crashed process leaving WorkId=None)
        orphan = store.create_item(
            "WorkHistory",
            {
                "Title": "【新築工事】株式会社ＡＢＣ住建(架空) / OPP-0001",
                "WorkId": store.next_work_id(),
                "Customer": opp["CustomerId"],
                "CustomerCode": opp["CustomerCode"],
                "Property": opp["Property"],
                "PropertyCode": opp["PropertyCode"],
                "WorkClass": "通常",
                "WorkType": "新築",
                "WorkStatus": "デザイナー打合せ開始",
                "Source": "Opportunity転記",
                "RunId": "OPP2WORK-ORPHAN-T1",
                "OpportunityPhase": "7.契約",
                "ContractStatus": "本契約",
                "ContractSignedOn": "2026-12-02",
                "Opportunity": opp["Id"],
                "OpportunityCode": "OPP-0001",
            },
        )
        # Advance 25h -> Stage 1 marks orphan with -ABANDONED-SWEEP
        clock_box[0] = clock_box[0] + timedelta(hours=25)
        s1 = sweep_stage1_mark(store)
        self.assertEqual(s1.marked_work_ids, [orphan["WorkId"]])
        marked = store.get_item("WorkHistory", orphan["Id"])
        self.assertTrue(marked["RunId"].endswith("-ABANDONED-SWEEP"))
        self.assertEqual(marked["Source"], ABANDONED_SOURCE)

        # Now C4 re-run attempts to transition OPP-0001 -> MUST reject adopting -ABANDONED-SWEEP,
        # log LOCK_FENCED, and create a fresh WorkHistory to continue!
        res_c4 = run_opportunity_to_work(store, opp["Id"], system="F2")
        self.assertEqual(res_c4.status, "CREATED")
        self.assertNotEqual(res_c4.work_sp_id, orphan["Id"])
        fenced_logs = [a for a in store.list_items("ActivityLogs") if a.get("ErrorCode") == "LOCK_FENCED"]
        self.assertEqual(len(fenced_logs), 1)
        self.assertEqual(fenced_logs[0]["WorkId"], orphan["Id"])

        # Before 24h after Stage 1 mark -> Stage 2 waits (does not delete yet)
        s2_early = sweep_stage2_delete(store)
        self.assertEqual(s2_early.deleted_work_ids, [])
        self.assertIn(orphan["WorkId"], s2_early.stage1_awaiting_stage2)

        # After 25h -> Stage 2 confirms ref_count == 0 and soft-deletes orphan only
        clock_box[0] = clock_box[0] + timedelta(hours=25)
        s2 = sweep_stage2_delete(store)
        self.assertEqual(s2.deleted_work_ids, [orphan["WorkId"]])
        self.assertIsNone(store.get_item("WorkHistory", orphan["Id"]))
        self.assertIsNotNone(store.get_item("WorkHistory", res_c4.work_sp_id))
        self.assertEqual(verify_store_integrity(store), [])

    def test_c3i_stage1_race_with_adoption_and_stage2_ref_nonzero_safety_net(self):
        # Subcase 1: Adoption wins row-ETag race before Stage 1 mark -> Stage 1 skips row (412)
        store, clock_box = make_store("lock_preview")
        opp = store.get_by_key("Opportunities", "OPP-0002")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        orphan = store.create_item(
            "WorkHistory",
            {
                "Title": "【リフォーム工事(100万円以上)】株式会社ｱｵﾊﾞ住建(架空) / OPP-0002",
                "WorkId": store.next_work_id(),
                "Customer": opp["CustomerId"],
                "CustomerCode": opp["CustomerCode"],
                "Property": opp["Property"],
                "PropertyCode": opp["PropertyCode"],
                "WorkClass": "通常",
                "WorkType": "内装リフォーム",
                "WorkStatus": "デザイナー打合せ開始",
                "Source": "Opportunity転記",
                "RunId": "OPP2WORK-ORPHAN-T1",
                "OpportunityPhase": "7.契約",
                "ContractStatus": "本契約",
                "ContractSignedOn": "2026-12-02",
                "Opportunity": opp["Id"],
                "OpportunityCode": "OPP-0002",
            },
        )
        clock_box[0] = clock_box[0] + timedelta(hours=25)

        def adopt_during_stage1(_w):
            run_opportunity_to_work(store, opp["Id"], system="F2")

        s1 = sweep_stage1_mark(store, on_before_mark=adopt_during_stage1)
        self.assertEqual(s1.marked_work_ids, [])
        self.assertEqual(s1.skipped_adopted_work_ids, [orphan["WorkId"]])
        self.assertFalse(is_abandoned_work(store.get_item("WorkHistory", orphan["Id"])))

        # Subcase 2: Stage 2 refuses deletion if an abandoned row is unexpectedly referenced by WorkId
        store2, clock2 = make_store("lock_preview")
        opp2 = store2.get_by_key("Opportunities", "OPP-0003")
        store2.update_item("Opportunities", opp2["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        bad_abandoned = store2.create_item(
            "WorkHistory",
            {
                "Title": "【増改築工事】株式会社あおば住建(架空) / OPP-0003",
                "WorkId": store2.next_work_id(),
                "Customer": opp2["CustomerId"],
                "CustomerCode": opp2["CustomerCode"],
                "Property": opp2["Property"],
                "PropertyCode": opp2["PropertyCode"],
                "WorkClass": "通常",
                "WorkType": "増改築",
                "WorkStatus": "デザイナー打合せ開始",
                "Source": ABANDONED_SOURCE,
                "RunId": "OPP2WORK-BAD-ABANDONED-SWEEP",
                "OpportunityPhase": "7.契約",
                "ContractStatus": "本契約",
                "ContractSignedOn": "2026-12-02",
                "Opportunity": opp2["Id"],
                "OpportunityCode": "OPP-0003",
            },
        )
        store2.update_item("Opportunities", opp2["Id"], {"WorkId": bad_abandoned["Id"]})
        clock2[0] = clock2[0] + timedelta(hours=25)
        s2 = sweep_stage2_delete(store2)
        self.assertEqual(s2.deleted_work_ids, [])
        self.assertEqual(s2.blocked_referenced_work_ids, [bad_abandoned["WorkId"]])
        self.assertIsNotNone(store2.get_item("WorkHistory", bad_abandoned["Id"]))
        ref_logs = [a for a in store2.list_items("ActivityLogs") if a.get("ErrorCode") == "SWEEP_REF_NONZERO"]
        self.assertEqual(len(ref_logs), 1)
        self.assertEqual(ref_logs[0]["WorkId"], bad_abandoned["Id"])


class MissingKeysAndFailureRecoveryTests(unittest.TestCase):
    """Test plan D1-D5 + CUSTOMER_MISSING and E1-E4 edge cases."""

    def test_d1_property_empty_stops_before_create_and_queues_manual_resolution(self):
        store, _ = make_store("current")
        opp = store.get_by_key("Opportunities", "OPP-0004")  # Property is empty in sample
        self.assertIsNone(opp["Property"])
        before_works = len(store.list_items("WorkHistory"))
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        res = run_opportunity_to_work(store, opp["Id"])

        self.assertEqual(res.status, "FAILED")
        self.assertEqual(res.error_code, "PROPERTY_REQUIRED")
        self.assertEqual(len(store.list_items("WorkHistory")), before_works)
        self.assertIsNone(store.get_item("Opportunities", opp["Id"])["WorkId"])
        self.assertEqual(len(res.activity_log_ids), 1)
        log = store.get_item("ActivityLogs", res.activity_log_ids[0])
        self.assertEqual(log["ActivityType"], "PropertyIssue")
        self.assertEqual(log["ErrorCode"], "PROPERTY_REQUIRED")
        self.assertEqual(log["Outcome"], "その他")
        self.assertEqual(verify_store_integrity(store), [])
        self.assertEqual(validate_store_against_contract(store), [])

    def test_property_lookup_and_code_must_both_resolve_to_same_existing_property(self):
        cases = (
            ("lookup_only", {"PropertyCode": ""}, "PROPERTY_REQUIRED"),
            ("code_only", {"Property": None}, "PROPERTY_REQUIRED"),
            ("mismatch", {"PropertyCode": "B0002"}, "PROPERTY_NOT_FOUND"),
        )
        for label, patch, error in cases:
            with self.subTest(case=label):
                store, _ = make_store("current")
                opp = store.get_by_key("Opportunities", "OPP-0001")
                self.assertIsNotNone(opp)
                before_works = len(store.list_items("WorkHistory"))
                store.update_item("Opportunities", opp["Id"], {
                    "Phase": "7.契約", "Outcome": "成約", **patch,
                })
                res = run_opportunity_to_work(store, opp["Id"])
                self.assertEqual((res.status, res.error_code), ("FAILED", error))
                self.assertEqual(len(store.list_items("WorkHistory")), before_works)
                self.assertIsNone(store.get_item("Opportunities", opp["Id"])["WorkId"])

    def test_existing_propertyless_work_history_is_not_automatically_corrected(self):
        store, _ = make_store("current")
        opp = store.get_by_key("Opportunities", "OPP-0004")
        self.assertIsNotNone(opp)
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        legacy = store.create_item("WorkHistory", {
            "Title": "旧形式の物件未設定工事(架空)",
            "WorkId": "W99999",
            "Customer": opp["CustomerId"],
            "CustomerCode": opp["CustomerCode"],
            "Property": None,
            "PropertyCode": None,
            "WorkClass": "通常",
            "WorkType": "新築",
            "WorkStatus": "図面確定",
            "Source": "過去取込",
            "RunId": "LEGACY-PROPERTY-EMPTY",
            "OpportunityPhase": "7.契約",
            "ContractStatus": "本契約",
            "ContractSignedOn": "2026-12-02",
            "Opportunity": opp["Id"],
            "OpportunityCode": opp["OpportunityId"],
        })

        res = run_opportunity_to_work(store, opp["Id"])

        self.assertEqual((res.status, res.error_code), ("FAILED", "PROPERTY_REQUIRED"))
        unchanged = store.get_item("WorkHistory", legacy["Id"])
        self.assertIsNone(unchanged["Property"])
        self.assertIsNone(unchanged["PropertyCode"])
        self.assertEqual(unchanged["RunId"], "LEGACY-PROPERTY-EMPTY")
        self.assertIsNone(store.get_item("Opportunities", opp["Id"])["WorkId"])

    def test_d2_property_not_found_stops_before_create_and_appears_in_errorcode_view(self):
        store, _ = make_store("lock_preview")
        opp = store.get_by_key("Opportunities", "OPP-0005")
        self.assertIsNotNone(opp["Property"])
        before_works = len(store.list_items("WorkHistory"))
        # Delete target Property so Lookup becomes dangling
        store.soft_delete_item("Properties", opp["Property"])
        store.update_item(
            "Opportunities",
            opp["Id"],
            {"Phase": "7.契約", "Outcome": "成約"},
            allow_dangling_lookup=True,
        )

        res = run_opportunity_to_work(store, opp["Id"])
        self.assertEqual(res.status, "FAILED")
        self.assertEqual(res.error_code, "PROPERTY_NOT_FOUND")
        self.assertEqual(len(store.list_items("WorkHistory")), before_works)
        self.assertIsNone(store.get_item("Opportunities", opp["Id"])["WorkId"])

        log = store.get_item("ActivityLogs", res.activity_log_ids[0])
        self.assertEqual(log["ActivityType"], "PropertyIssue")
        self.assertEqual(log["ErrorCode"], "PROPERTY_NOT_FOUND")
        self.assertEqual(log["Outcome"], "その他")

        # SharePoint view CAML filter (ErrorCode Choice equality, no Summary substring)
        view_rows = evaluate_caml_view(store, "ActivityLogs", PROPERTY_NOT_FOUND_VIEW_CAML)
        self.assertEqual([r["Id"] for r in view_rows], [log["Id"]])

    def test_d3_property_customer_mismatch_refuses_creation(self):
        store, _ = make_store("current")
        opp = store.get_by_key("Opportunities", "OPP-0001")  # Customer C1001
        other_prop = store.get_by_key("Properties", "B0002")  # Belongs to C1002
        before_works = len(store.list_items("WorkHistory"))

        store.update_item(
            "Opportunities",
            opp["Id"],
            {
                "Phase": "7.契約",
                "Outcome": "成約",
                "Property": other_prop["Id"],
                "PropertyCode": other_prop["PropertyId"],
            },
        )
        res = run_opportunity_to_work(store, opp["Id"])

        self.assertEqual(res.status, "FAILED")
        self.assertEqual(res.error_code, "PROPERTY_CUSTOMER_MISMATCH")
        self.assertEqual(len(store.list_items("WorkHistory")), before_works)
        self.assertIsNone(store.get_item("Opportunities", opp["Id"])["WorkId"])
        log = store.get_item("ActivityLogs", res.activity_log_ids[0])
        self.assertIn("PROPERTY_CUSTOMER_MISMATCH", log["Summary"])

    def test_d4_create_failed_leaves_opportunity_unchanged_and_system2_recovers(self):
        store, _ = make_store("lock_preview")
        opp = store.get_by_key("Opportunities", "OPP-0001")
        before_works = len(store.list_items("WorkHistory"))
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})

        store.inject_create_fault("WorkHistory", StoreOperationError("SIMULATED_PERMISSION_DENIED"))
        r_fail = run_opportunity_to_work(store, opp["Id"], system="F1")

        self.assertEqual(r_fail.status, "FAILED")
        self.assertEqual(r_fail.error_code, "CREATE_FAILED")
        self.assertEqual(len(store.list_items("WorkHistory")), before_works)
        opp_after_fail = store.get_item("Opportunities", opp["Id"])
        self.assertIsNone(opp_after_fail["WorkId"])
        self.assertIsNone(opp_after_fail["WorkCreationLock"])  # lock released cleanly for immediate retry

        # After recovery, System 2 creates exactly 1 WorkHistory
        r_ok = run_opportunity_to_work(store, opp["Id"], system="F2")
        self.assertEqual(r_ok.status, "CREATED")
        self.assertEqual(len(store.list_items("WorkHistory")), before_works + 1)
        self.assertEqual(verify_store_integrity(store), [])

    def test_d5_writeback_failed_keeps_work_and_c4_recovers(self):
        store, clock_box = make_store("current")
        opp = store.get_by_key("Opportunities", "OPP-0003")
        before_works = len(store.list_items("WorkHistory"))
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})

        r_fail = run_opportunity_to_work(
            store,
            opp["Id"],
            on_before_writeback=lambda _w: store.inject_update_fault(
                "Opportunities", StoreOperationError("SIMULATED_WRITEBACK_ERROR")
            ),
        )

        self.assertEqual(r_fail.status, "FAILED")
        self.assertEqual(r_fail.error_code, "WRITEBACK_FAILED")
        self.assertEqual(len(store.list_items("WorkHistory")), before_works + 1)
        self.assertIsNone(store.get_item("Opportunities", opp["Id"])["WorkId"])
        wb_logs = [a for a in store.list_items("ActivityLogs") if a.get("ErrorCode") == "WRITEBACK_FAILED"]
        self.assertEqual(len(wb_logs), 1)

        # After lock TTL expires (10 min), C4 recovery adopts the existing WorkHistory with 0 duplicates
        clock_box[0] = clock_box[0] + timedelta(minutes=11)
        r_rec = run_opportunity_to_work(store, opp["Id"], system="F2")
        self.assertEqual(r_rec.status, "RECOVERED_WRITEBACK")
        self.assertEqual(r_rec.work_sp_id, r_fail.work_sp_id)
        self.assertEqual(len(store.list_items("WorkHistory")), before_works + 1)
        self.assertEqual(verify_store_integrity(store), [])
        self.assertEqual(validate_store_against_contract(store), [])

    def test_customer_missing_refuses_creation_and_records_audit_event(self):
        store, _ = make_store("current")
        opp = store.get_by_key("Opportunities", "OPP-0001")
        before_works = len(store.list_items("WorkHistory"))
        # Simulate corrupted CustomerCode mirror mismatch against CustomerId
        store.update_item(
            "Opportunities",
            opp["Id"],
            {"Phase": "7.契約", "Outcome": "成約", "CustomerCode": "C9999"},
        )
        res = run_opportunity_to_work(store, opp["Id"])
        self.assertEqual(res.status, "FAILED")
        self.assertEqual(res.error_code, "CUSTOMER_MISSING")
        self.assertEqual(len(store.list_items("WorkHistory")), before_works)
        self.assertTrue(any(e["errorCode"] == "CUSTOMER_MISSING" for e in store.audit_events))

    def test_e1_e2_e3_e4_edge_cases_and_lost_phase_preservation(self):
        store, _ = make_store("current")
        before_works = len(store.list_items("WorkHistory"))

        # E1: Phase=7.契約, Outcome=失注 -> no create, Phase preserved
        opp1 = store.get_by_key("Opportunities", "OPP-0001")
        store.update_item(
            "Opportunities",
            opp1["Id"],
            {"Phase": "7.契約", "Outcome": "失注", "LostReason": "競合"},
        )
        self.assertEqual(run_opportunity_to_work(store, opp1["Id"]).status, "SKIPPED_CONDITION")
        self.assertEqual(store.get_item("Opportunities", opp1["Id"])["Phase"], "7.契約")
        self.assertEqual(len(store.list_items("WorkHistory")), before_works)

        # E2: Phase=7.契約, Outcome=契約解除 -> no create
        opp2 = store.get_by_key("Opportunities", "OPP-0002")
        store.update_item("Opportunities", opp2["Id"], {"Phase": "7.契約", "Outcome": "契約解除"})
        self.assertEqual(run_opportunity_to_work(store, opp2["Id"]).status, "SKIPPED_CONDITION")
        self.assertEqual(len(store.list_items("WorkHistory")), before_works)

        # E3: 成約 -> 契約解除 does NOT delete or alter existing WorkHistory
        opp3 = store.get_by_key("Opportunities", "OPP-0003")
        store.update_item("Opportunities", opp3["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        r3 = run_opportunity_to_work(store, opp3["Id"])
        self.assertEqual(r3.status, "CREATED")
        work_before_cancel = store.get_item("WorkHistory", r3.work_sp_id)

        store.update_item("Opportunities", opp3["Id"], {"Outcome": "契約解除"})
        self.assertEqual(run_opportunity_to_work(store, opp3["Id"]).status, "SKIPPED_CONDITION")
        self.assertEqual(store.get_item("WorkHistory", r3.work_sp_id), work_before_cancel)

        # E4: 成約 -> 進行中 -> 成約 with WorkId still set -> no duplicate created
        store.update_item("Opportunities", opp3["Id"], {"Outcome": "進行中"})
        store.update_item("Opportunities", opp3["Id"], {"Outcome": "成約"})
        count_before_e4 = len(store.list_items("WorkHistory"))
        r_e4 = run_opportunity_to_work(store, opp3["Id"])
        self.assertEqual(r_e4.status, "SKIPPED_ALREADY_LINKED")
        self.assertEqual(len(store.list_items("WorkHistory")), count_before_e4)


class RollbackViewsAndNegativeControlTests(unittest.TestCase):
    """Rollback/restore (opportunity_to_work_rollback.md), CAML views, PII hygiene, and negative controls."""

    def test_rollback_safe_order_prevents_retrigger_and_refuses_progressed(self):
        store, _ = make_store("current")
        opp = store.get_by_key("Opportunities", "OPP-0001")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        res = run_opportunity_to_work(store, opp["Id"])
        self.assertEqual(res.status, "CREATED")

        cands = identify_rollback_candidates(store, run_id=res.run_id)
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0].classification, "SAFE_TO_DELETE")

        # Roll back mis-entered win (revert Outcome to 進行中, Phase to 6, clear WorkId, soft-delete)
        rb = rollback_work_history(
            store, res.work_sp_id, new_outcome="進行中", new_phase="6.プラン修正/本見積り"
        )
        self.assertEqual(rb.status, "ROLLED_BACK")
        self.assertIsNone(store.get_item("WorkHistory", res.work_sp_id))
        self.assertEqual(len(store.list_recycle_bin("WorkHistory")), 1)
        opp_after = store.get_item("Opportunities", opp["Id"])
        self.assertIsNone(opp_after["WorkId"])
        self.assertEqual(opp_after["Outcome"], "進行中")
        self.assertEqual(opp_after["Phase"], "6.プラン修正/本見積り")
        # Re-running transition does NOT re-create
        self.assertEqual(run_opportunity_to_work(store, opp["Id"]).status, "SKIPPED_CONDITION")
        # Rollback ActivityLog contains ID only (no PII)
        rb_log = store.get_item("ActivityLogs", rb.activity_log_id)
        self.assertIn("[OPP2WORK] ROLLBACK OPP-0001", rb_log["Summary"])
        self.assertEqual(verify_store_integrity(store), [])
        self.assertEqual(validate_store_against_contract(store), [])

    def test_customer_history_two_year_boundary_and_initial_lane(self):
        store, _ = make_store(start=datetime(2026, 12, 2, 0, 1, tzinfo=JST))
        work = store.get_by_key("WorkHistory", "W00002")
        for status, completed, visible in [
            ("デザイナー打合せ開始", "2020-01-01", True),
            ("引き渡し", None, True),
            ("引き渡し", "2024-12-01", False),
            ("引き渡し", "2024-12-01T15:00:00Z", True),
            ("引き渡し", "2024-12-02", True),
        ]:
            with self.subTest(status=status, completed=completed):
                store.update_item("WorkHistory", work["Id"], {"WorkStatus": status, "CompletedOn": completed})
                rows = run_named_schema_view(store, "WorkHistory", "顧客別工事履歴")
                self.assertEqual(visible, any(r["Id"] == work["Id"] for r in rows))

    def test_rollback_refuses_progressed_or_manual_work_history(self):
        store, _ = make_store("current")
        opp = store.get_by_key("Opportunities", "OPP-0002")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        res = run_opportunity_to_work(store, opp["Id"])
        # Progress WorkStatus beyond デザイナー打合せ開始 -> MUST refuse rollback deletion
        store.update_item("WorkHistory", res.work_sp_id, {"WorkStatus": "図面確定"})

        rb = rollback_work_history(store, res.work_sp_id)
        self.assertEqual(rb.status, "REFUSED_PROGRESSED")
        self.assertIsNotNone(store.get_item("WorkHistory", res.work_sp_id))

        # Manual/legacy WorkHistory (Source != Opportunity転記) -> MUST refuse rollback
        legacy = store.get_by_key("WorkHistory", "W00001")
        rb_legacy = rollback_work_history(store, legacy["Id"])
        self.assertEqual(rb_legacy.status, "REFUSED_NOT_TRANSCRIBED")

    def test_rollback_refuses_human_edited_amount_or_contract_date_codex_p2(self):
        # Codex P2 regression: editing Amount or ContractSignedOn while WorkStatus stays デザイナー打合せ開始
        # must classify as KEEP_AND_RECONCILE and refuse automatic rollback deletion.
        store, _ = make_store("current")
        opp = store.get_by_key("Opportunities", "OPP-0001")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        res = run_opportunity_to_work(store, opp["Id"])
        self.assertEqual(res.status, "CREATED")

        store.update_item("WorkHistory", res.work_sp_id, {"Amount": 35000000})
        cands = identify_rollback_candidates(store, run_id=res.run_id)
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0].classification, "KEEP_AND_RECONCILE")
        self.assertTrue(any("Amount" in r for r in cands[0].reasons))

        rb = rollback_work_history(store, res.work_sp_id)
        self.assertEqual(rb.status, "REFUSED_PROGRESSED")
        self.assertIsNotNone(store.get_item("WorkHistory", res.work_sp_id))

        # Also check ContractSignedOn edited after creation
        store2, _ = make_store("current")
        opp2 = store2.get_by_key("Opportunities", "OPP-0002")
        store2.update_item("Opportunities", opp2["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        res2 = run_opportunity_to_work(store2, opp2["Id"])
        store2.update_item("WorkHistory", res2.work_sp_id, {"ContractSignedOn": "2026-12-03"})
        rb2 = rollback_work_history(store2, res2.work_sp_id)
        self.assertEqual(rb2.status, "REFUSED_PROGRESSED")
        self.assertTrue(any("ContractSignedOn" in r for r in rb2.reasons))

        # Also check AfterCompletedOn populated after creation (Codex Round 2 P2)
        store3, _ = make_store("current")
        opp3 = store3.get_by_key("Opportunities", "OPP-0003")
        store3.update_item("Opportunities", opp3["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        res3 = run_opportunity_to_work(store3, opp3["Id"])
        store3.update_item("WorkHistory", res3.work_sp_id, {"AfterCompletedOn": "2027-01-15"})
        rb3 = rollback_work_history(store3, res3.work_sp_id)
        self.assertEqual(rb3.status, "REFUSED_PROGRESSED")
        self.assertTrue(any("AfterCompletedOn" in r for r in rb3.reasons))

    def test_lock_path_revalidates_lifecycle_after_lock_and_before_commit_codex_p1(self):
        # Codex P1 regression (part 1): Outcome changed to 契約解除 after L2 lock before L3a ->
        # must NOT create WorkHistory, must release own lock cleanly.
        store, _ = make_store("lock_preview")
        opp = store.get_by_key("Opportunities", "OPP-0001")
        before_works = len(store.list_items("WorkHistory"))
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})

        def cancel_after_lock(_opp_locked, _token):
            store.update_item("Opportunities", opp["Id"], {"Outcome": "契約解除"})

        res = run_opportunity_to_work(store, opp["Id"], system="F1", on_after_lock=cancel_after_lock)
        self.assertEqual(res.status, "SKIPPED_CONDITION")
        self.assertEqual(len(store.list_items("WorkHistory")), before_works)
        opp_after = store.get_item("Opportunities", opp["Id"])
        self.assertIsNone(opp_after["WorkId"])
        self.assertIsNone(opp_after["WorkCreationLock"])

        # Codex P1 regression (part 2): Outcome changed to 失注 between L3 Create and L4 Commit ->
        # must NOT link WorkId, must mark created row -ABANDONED and release lock.
        store2, _ = make_store("lock_preview")
        opp2 = store2.get_by_key("Opportunities", "OPP-0002")
        store2.update_item("Opportunities", opp2["Id"], {"Phase": "7.契約", "Outcome": "成約"})

        def lose_before_l4(_created_work):
            store2.update_item(
                "Opportunities",
                opp2["Id"],
                {"Outcome": "失注", "LostReason": "計画中止"},
            )

        res2 = run_opportunity_to_work(
            store2, opp2["Id"], system="F1", on_after_create_before_l4=lose_before_l4
        )
        self.assertEqual(res2.status, "SKIPPED_CONDITION")
        self.assertIsNotNone(res2.abandoned_work_id)
        opp2_after = store2.get_item("Opportunities", opp2["Id"])
        self.assertIsNone(opp2_after["WorkId"])
        self.assertIsNone(opp2_after["WorkCreationLock"])
        ab_row = store2.get_by_key("WorkHistory", res2.abandoned_work_id)
        self.assertTrue(is_abandoned_work(ab_row))
        self.assertEqual(verify_store_integrity(store2), [])

    def test_recycle_bin_restore_and_system2_relink_with_changed_lookup_id(self):
        store, _ = make_store("current")
        opp = store.get_by_key("Opportunities", "OPP-0001")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        res = run_opportunity_to_work(store, opp["Id"])

        # Rollback keeping Opportunity as 成約 (accidental delete scenario per Rollback §3)
        rb = rollback_work_history(store, res.work_sp_id)
        self.assertEqual(rb.status, "ROLLED_BACK")
        works_before_restore = len(store.list_items("WorkHistory"))

        restored, relink = restore_from_recycle_bin(
            store, rb.recycle_bin_id, assign_new_id=True, relink_via_system2=True
        )
        self.assertNotEqual(restored["Id"], res.work_sp_id)  # LookupId changed on restore
        self.assertEqual(restored["WorkId"], res.work_id)
        self.assertEqual(relink.status, "RECOVERED_WRITEBACK")
        self.assertEqual(relink.work_sp_id, restored["Id"])
        self.assertEqual(len(store.list_items("WorkHistory")), works_before_restore + 1)
        self.assertEqual(store.get_item("Opportunities", opp["Id"])["WorkId"], restored["Id"])
        self.assertEqual(verify_store_integrity(store), [])

    def test_existing_committed_views_trace_customer_property_opportunity_work(self):
        store, _ = make_store("current")
        # Before win: OPP-0001 is in 進行中の商談 and NOT in 終了商談一覧
        in_prog_before = run_named_schema_view(store, "Opportunities", "進行中の商談")
        closed_before = run_named_schema_view(store, "Opportunities", "終了商談一覧")
        self.assertIn("OPP-0001", [r["OpportunityId"] for r in in_prog_before])
        self.assertNotIn("OPP-0001", [r["OpportunityId"] for r in closed_before])

        opp = store.get_by_key("Opportunities", "OPP-0001")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        res = run_opportunity_to_work(store, opp["Id"])
        self.assertEqual(res.status, "CREATED")

        # After win: OPP-0001 moves to 終了商談一覧 with WorkId linked; 顧客別商談 shows WorkId;
        # WorkHistory appears in 顧客別工事履歴 & 進行中の工事; 成約済み(工事未作成) == 0 rows
        in_prog_after = run_named_schema_view(store, "Opportunities", "進行中の商談")
        closed_after = run_named_schema_view(store, "Opportunities", "終了商談一覧")
        by_cust_opps = run_named_schema_view(store, "Opportunities", "顧客別商談")
        by_cust_works = run_named_schema_view(store, "WorkHistory", "顧客別工事履歴")
        active_works = run_named_schema_view(store, "WorkHistory", "進行中の工事")
        by_cust_props = run_named_schema_view(store, "Properties", "顧客別物件")
        unlinked_won = evaluate_caml_view(store, "Opportunities", WON_WITHOUT_WORK_VIEW_CAML)

        self.assertNotIn("OPP-0001", [r["OpportunityId"] for r in in_prog_after])
        self.assertTrue(any(r["OpportunityId"] == "OPP-0001" and r["WorkId"] == res.work_id for r in closed_after))
        self.assertTrue(any(r["OpportunityId"] == "OPP-0001" and r["WorkId"] == res.work_id for r in by_cust_opps))
        self.assertTrue(any(r["Id"] == res.work_sp_id and r["PropertyCode"] == "B0001" for r in by_cust_works))
        self.assertTrue(any(r["Id"] == res.work_sp_id and r["WorkStatus"] == "デザイナー打合せ開始" for r in active_works))
        self.assertTrue(any(r["PropertyId"] == "B0001" and r["Customer"] == "C1001" for r in by_cust_props))
        self.assertEqual(unlinked_won, [])

    def test_negative_controls_integrity_and_pii_guards(self):
        # 1. PII guard refuses phone/email in sandbox items
        store, _ = make_store("current")
        with self.assertRaises(SyntheticDataGuardError):
            store.create_item(
                "CustomersV1",
                {
                    "Title": "テスト顧客 090-1234-5678(架空)",
                    "CustomerId": "C9991",
                    "CustomerType": "個人",
                    "CustomerStatus": "見込み",
                },
            )
        with self.assertRaises(SyntheticDataGuardError):
            store.create_item(
                "CustomersV1",
                {
                    "Title": "テスト顧客 real@example.com(架空)",
                    "CustomerId": "C9992",
                    "CustomerType": "個人",
                    "CustomerStatus": "見込み",
                },
            )

        # 2. Schema guard rejects unknown columns, negative LockToken, and unlogged ErrorCode ('LOCK_HELD')
        opp = store.get_by_key("Opportunities", "OPP-0001")
        with self.assertRaises(SchemaViolationError):
            store.update_item("Opportunities", opp["Id"], {"NonExistentColumn": "x"})
        with self.assertRaises(SchemaViolationError):
            store.update_item("Opportunities", opp["Id"], {"LockToken": -1})
        cust0 = store.get_by_key("CustomersV1", "C1001")
        with self.assertRaises(SchemaViolationError):
            store.create_item(
                "ActivityLogs",
                {
                    "Title": "商談→工事 テスト OPP-0001",
                    "ActivityType": "その他",
                    "ActivityDateTime": "2026-12-02T09:00:00",
                    "AssignedTo": store.ensure_user("システム連携アカウント(架空)"),
                    "CustomerId": cust0["Id"],
                    "ErrorCode": "LOCK_HELD",
                    "Summary": "[OPP2WORK] OPP-0001 ErrorCode=LOCK_HELD",
                    "Outcome": "その他",
                },
            )

        # 3. Integrity verifier detects mirror mismatch, lost-without-reason, and customer name leak in log
        store.update_item("Opportunities", opp["Id"], {"CustomerCode": "C1002"})
        codes = {f.code for f in verify_store_integrity(store)}
        self.assertIn("CUSTOMER_CODE_MIRROR_MISMATCH", codes)

        cust1 = store.get_by_key("CustomersV1", "C1001")
        store.create_item(
            "ActivityLogs",
            {
                "Title": "商談→工事 遷移失敗 OPP-0001",
                "ActivityType": "その他",
                "ActivityDateTime": "2026-12-02T09:00:00",
                "AssignedTo": store.ensure_user("システム連携アカウント(架空)"),
                "CustomerId": cust1["Id"],
                "Summary": f"[OPP2WORK] OPP-0001 leaked={cust1['Title']}",
                "Outcome": "その他",
            },
        )
        codes2 = {f.code for f in verify_store_integrity(store)}
        self.assertIn("LOG_CUSTOMER_NAME_LEAK", codes2)

    def test_current_schema_supports_atomic_lock_error_code_and_contract_validation(self):
        store, clock_box = make_store("current")
        self.assertTrue(store.has_lock_columns)
        self.assertTrue(store.has_abandoned_source)
        self.assertTrue(store.has_property_issue_activity_type)
        self.assertIn("SWEEP_REF_NONZERO", store.error_code_choices)

        opp = store.get_by_key("Opportunities", "OPP-0005")
        store.soft_delete_item("Properties", opp["Property"])
        store.update_item(
            "Opportunities",
            opp["Id"],
            {"Phase": "7.契約", "Outcome": "成約"},
            allow_dangling_lookup=True,
        )
        res = run_opportunity_to_work(store, opp["Id"], system="F1")
        self.assertEqual(res.status, "FAILED")
        self.assertEqual(res.lock_token, 1)
        self.assertEqual(res.error_code, "PROPERTY_NOT_FOUND")
        final_opp = store.get_item("Opportunities", opp["Id"])
        self.assertEqual(final_opp["LockToken"], 1)
        self.assertIsNone(final_opp["WorkCreationLock"])
        self.assertIsNone(final_opp["WorkId"])

        log = store.get_item("ActivityLogs", res.activity_log_ids[0])
        self.assertEqual(log["ActivityType"], "PropertyIssue")
        self.assertEqual(log["ErrorCode"], "PROPERTY_NOT_FOUND")
        self.assertEqual([r["Id"] for r in evaluate_caml_view(store, "ActivityLogs", PROPERTY_NOT_FOUND_VIEW_CAML)], [log["Id"]])

        # D2 intentionally soft-deleted OPP-0005's Property; no WorkHistory is created for it.
        d2_contract_findings = [
            f for f in validate_store_against_contract(store)
            if not (f.code == "CONTRACT_LOOKUP_KEY" and f.record_id in ("OPP-0005", "W00005"))
        ]
        self.assertEqual(d2_contract_findings, [])

        # Stage 2 SWEEP_REF_NONZERO on a clean store validates 100% of all 5 lists against crm_contract.json
        store2, clock_box2 = make_store("current")
        opp2 = store2.get_by_key("Opportunities", "OPP-0003")
        store2.update_item("Opportunities", opp2["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        bad_abandoned = store2.create_item(
            "WorkHistory",
            {
                "Title": "【増改築工事】株式会社あおば住建(架空) / OPP-0003",
                "WorkId": store2.next_work_id(),
                "Customer": opp2["CustomerId"],
                "CustomerCode": opp2["CustomerCode"],
                "WorkClass": "通常",
                "WorkType": "増改築",
                "WorkStatus": "デザイナー打合せ開始",
                "Source": ABANDONED_SOURCE,
                "RunId": "OPP2WORK-CUR-ABANDONED-SWEEP",
                "OpportunityPhase": "7.契約",
                "ContractStatus": "本契約",
                "ContractSignedOn": "2026-12-02",
                "Opportunity": opp2["Id"],
                "OpportunityCode": "OPP-0003",
            },
        )
        store2.update_item("Opportunities", opp2["Id"], {"WorkId": bad_abandoned["Id"]})
        clock_box2[0] = clock_box2[0] + timedelta(hours=25)
        s2 = sweep_stage2_delete(store2)
        self.assertEqual(s2.blocked_referenced_work_ids, [bad_abandoned["WorkId"]])
        ref_logs = [a for a in store2.list_items("ActivityLogs") if a.get("ErrorCode") == "SWEEP_REF_NONZERO"]
        self.assertEqual(len(ref_logs), 1)
        self.assertEqual(validate_store_against_contract(store2), [])

    def test_acceptance_cli_runner_passes_json_and_md(self):
        buf = io.StringIO()
        with tempfile.TemporaryDirectory(prefix="opp2work_acc_") as td:
            md_path = Path(td) / "report.md"
            with contextlib.redirect_stdout(buf):
                rc = acceptance_main(["--json", "--md", str(md_path)])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["summary"]["verdict"], "PASS")
            self.assertEqual(payload["summary"]["fail"], 0)
            self.assertGreaterEqual(payload["summary"]["total"], 5)
            self.assertTrue(md_path.is_file())
            self.assertIn("**PASS**", md_path.read_text(encoding="utf-8"))


from tools.opp_to_work.tests.test_opportunity_lifecycle_acceptance import (  # noqa: E402, F401
    OpportunityLifecycleAcceptanceTests,
)


if __name__ == "__main__":
    unittest.main(verbosity=2)
