"""Synthetic offline coverage for A/E/F/S-CR and S-FC1--S-FC4."""
import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.opp_to_payments.transition import (  # noqa: E402
    PAYMENT_TYPES, acquire_payments_lock, is_abandoned, is_filled,
    mark_abandoned, release_payments_lock, rollback_generation, run_generation,
)


def fixture():
    opportunity = {"Id": "opp-sp-1", "OpportunityId": "OPP-0001", "Phase": "7.契約",
                   "Outcome": "成約", "WorkId": "work-sp-1", "CustomerId": "customer-sp-1",
                   "CustomerCode": "C1001", "EstimatedAmount": 30_000_000,
                   "PaymentsCreationLock": None, "PaymentsLockToken": 0,
                   "WorkCreationLock": None, "LockToken": 0}
    work = {"Id": "work-sp-1", "WorkId": "W00001", "Customer": "customer-sp-1",
            "CustomerCode": "C1001", "OpportunityCode": "OPP-0001", "_committed": True}
    return opportunity, work, []


def prior_rows(token=1, kinds=PAYMENT_TYPES, **patch):
    return [{"PaymentId": f"PAY-{index + 1:04d}", "Opportunity": "opp-sp-1",
             "WorkCode": "W00001", "PaymentType": kind, "GenerationId": str(token),
             "RunId": f"OPP2PAY-SYNTHETIC-T{token}", "PaymentStatus": "請求前",
             "Source": "Opportunity自動", "Editor": "svc-opp2pay", "_version": 1,
             **patch} for index, kind in enumerate(kinds)]


class OPP2PaymentsTests(unittest.TestCase):
    def test_a1_a2_a3_a5_a6_normal_three_empty_planned_rows(self):
        opp, work, rows = fixture()
        result = run_generation(opp, work, rows, lock_token=1, current_token=1)
        self.assertEqual(result.status, "CREATED")
        self.assertEqual([r["PaymentType"] for r in rows], list(PAYMENT_TYPES))
        self.assertEqual(len({r["PaymentId"] for r in rows}), 3)
        self.assertEqual([r["PaymentId"] for r in rows], ["PAY-0001", "PAY-0002", "PAY-0003"])
        for row in rows:
            self.assertIsNone(row["Amount"])
            self.assertEqual(row["Memo"], "EstimatedAmount from Opportunity: ¥30,000,000")
            self.assertEqual(row["PaymentStatus"], "請求前")
            self.assertEqual(row["Source"], "Opportunity自動")
            self.assertEqual(row["OpportunityCode"], "OPP-0001")
            self.assertEqual(row["WorkCode"], "W00001")
            self.assertEqual(row["CustomerId"], "customer-sp-1")
            for field in ("DueDate", "InvoiceDate", "ReceivedDate", "ReceivedAmount", "PaymentMethod", "BankAccount"):
                self.assertIsNone(row[field])

    def test_c1_c2_c3_nonpositive_and_fractional_estimates_are_memo_only(self):
        for amount in (0, None, 1000.5, -10):
            with self.subTest(amount=amount):
                opp, work, rows = fixture()
                opp["EstimatedAmount"] = amount
                run_generation(opp, work, rows, lock_token=1)
                self.assertEqual({r["Memo"] for r in rows}, {"原金額未確定"})
                self.assertTrue(all(r["Amount"] is None for r in rows))

    def test_e1_missing_workid_silently_skips_without_writes(self):
        opp, work, rows = fixture()
        opp["WorkId"] = None
        result = run_generation(opp, work, rows, lock_token=1)
        self.assertEqual((result.status, result.reason), ("SKIPPED", "WORK_NOT_COMMITTED"))
        self.assertEqual(rows, [])

    def test_e2_workid_without_workhistory_stops_as_link_mismatch(self):
        opp, _, rows = fixture()
        result = run_generation(opp, None, rows, lock_token=1)
        self.assertEqual((result.status, result.reason, result.error_code),
                         ("STOPPED", "WORK_LINK_MISMATCH", "PAYMENT_WORK_LINK_MISMATCH"))
        self.assertEqual(rows, [])

    def test_e2_discarded_workhistory_with_none_runid_stops_safely(self):
        opp, work, rows = fixture()
        work.update({"RunId": None, "Source": "Opportunity転記(廃棄)"})
        self.assertEqual(run_generation(opp, work, rows, lock_token=1).reason, "WORK_LINK_MISMATCH")

    def test_customer_missing_fails_closed(self):
        for key in ("CustomerId", "CustomerCode"):
            with self.subTest(key=key):
                opp, work, rows = fixture()
                opp[key] = None
                result = run_generation(opp, work, rows, lock_token=1)
                self.assertEqual(result.reason, "CUSTOMER_MISSING")
                self.assertEqual(rows, [])

    def test_e3_e4_lookup_code_mismatch_fails_closed_without_writes(self):
        for key, value in (("Customer", "other-customer"), ("CustomerCode", "C9999")):
            with self.subTest(key=key):
                opp, work, rows = fixture()
                work[key] = value
                before = copy.deepcopy((opp, work, rows))
                result = run_generation(opp, work, rows, lock_token=1)
                self.assertEqual(result.error_code, "LOOKUP_CODE_MISMATCH")
                self.assertEqual((opp, work, rows), before)
        opp, work, rows = fixture()
        work["OpportunityCode"] = "OPP-OTHER"
        result = run_generation(opp, work, rows, lock_token=1)
        self.assertEqual(result.error_code, "PAYMENT_WORK_LINK_MISMATCH")
        self.assertEqual(rows, [])

    def test_f3_lock_contention_and_stale_token_reject_old_owner(self):
        opp, work, rows = fixture()
        self.assertEqual(run_generation(opp, work, rows, lock_token=1, lock_held=True).reason, "LOCK_HELD")
        stale = run_generation(opp, work, rows, lock_token=1, current_token=2)
        self.assertEqual((stale.status, stale.error_code), ("STOPPED", "LOCK_FENCED"))
        self.assertEqual(run_generation(opp, work, rows, lock_token=2, current_token=2).status, "CREATED")

    def test_sfc1_expired_holder_partial_generation_is_abandoned_before_replacement(self):
        opp, work, rows = fixture()
        old = prior_rows(1, PAYMENT_TYPES[:2])
        rows.extend(old)
        result = run_generation(opp, work, rows, lock_token=2, predecessor_token=1)
        self.assertEqual(result.reason, "REPLACED_PRIOR_GENERATION")
        self.assertEqual(len(result.created), 3)
        self.assertTrue(all(is_abandoned(row) for row in old))
        self.assertTrue(all(row["Source"] == "Opportunity自動" for row in old))
        self.assertEqual({r["GenerationId"] for r in result.created}, {"2"})

    def test_sfc2_sequential_generations_converge_to_latest_complete_set(self):
        opp, work, rows = fixture()
        rows.extend(prior_rows(1, PAYMENT_TYPES[:1]))
        first = run_generation(opp, work, rows, lock_token=2, predecessor_token=1)
        self.assertEqual(len(first.created), 3)
        later = run_generation(opp, work, rows, lock_token=3, predecessor_token=2)
        self.assertEqual(len(later.created), 3)
        active = [r for r in rows if r["PaymentStatus"] != "取消"]
        self.assertEqual([r["GenerationId"] for r in active], ["3"] * 3)

    def test_sfc2f_newer_generation_fences_old_token(self):
        opp, work, rows = fixture()
        rows.extend(prior_rows(3, PAYMENT_TYPES[:1]))
        result = run_generation(opp, work, rows, lock_token=2, predecessor_token=1)
        self.assertEqual((result.reason, result.error_code), ("LOCK_FENCED", "LOCK_FENCED"))
        self.assertEqual(len(rows), 1)

    def test_newer_generation_fences_before_workcode_only_idempotency(self):
        opp, work, rows = fixture()
        rows.append({"Opportunity": None, "WorkCode": work["WorkId"], "GenerationId": "3",
                     "PaymentStatus": "請求前", "PaymentType": "契約金", "RunId": None})
        result = run_generation(opp, work, rows, lock_token=2)
        self.assertEqual(result.error_code, "LOCK_FENCED")

    def test_sfc1_old_owner_cleans_only_its_rows_after_new_owner_commits(self):
        opp, work, rows = fixture()
        old = prior_rows(1, PAYMENT_TYPES[:2])
        rows.extend(old)
        run_generation(opp, work, rows, lock_token=2, predecessor_token=1)
        newer = [row for row in rows if row.get("GenerationId") == "2"]
        newer_before = copy.deepcopy(newer)
        delayed = prior_rows(1, PAYMENT_TYPES[:1])[0]
        delayed["RunId"] = "OPP2PAY-LATE-CREATE"
        rows.append(delayed)
        stale = run_generation(opp, work, rows, lock_token=1, current_token=2)
        self.assertEqual(stale.error_code, "LOCK_FENCED")
        self.assertTrue(all(is_abandoned(row) for row in old))
        self.assertTrue(is_abandoned(delayed))
        self.assertEqual(newer, newer_before)

    def test_sfc3_preserves_filled_prior_row_and_creates_only_missing_types(self):
        opp, work, rows = fixture()
        old = prior_rows(1)
        old[0].update({"Amount": 1_000_000, "DueDate": "2026-12-31"})
        rows.extend(old)
        result = run_generation(opp, work, rows, lock_token=2, predecessor_token=1)
        self.assertEqual(result.error_code, "PAYMENTS_PROTECT_FILLED_ROW")
        self.assertEqual([r["PaymentType"] for r in result.created], ["中間金", "最終金"])
        self.assertEqual(old[0]["PaymentStatus"], "請求前")
        self.assertNotIn("-ABANDONED", old[0]["RunId"])
        self.assertTrue(is_abandoned(old[1]) and is_abandoned(old[2]))

    def test_sfc4_all_prior_rows_filled_are_retained_without_creation(self):
        opp, work, rows = fixture()
        rows.extend(prior_rows(1, Amount=100))
        result = run_generation(opp, work, rows, lock_token=2, predecessor_token=1)
        self.assertEqual((result.reason, result.error_code), ("ALL_FILLED", "PAYMENTS_FENCED_ALL_FILLED"))
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(row["PaymentStatus"] == "請求前" for row in rows))

    def test_sfc4_duplicate_retained_paymenttype_is_inconsistent(self):
        opp, work, rows = fixture()
        old = prior_rows(1, ("契約金", "契約金"))
        old[0]["Amount"] = 100
        old[1]["DueDate"] = "2026-12-01"
        rows.extend(old)
        result = run_generation(opp, work, rows, lock_token=2, predecessor_token=1)
        self.assertEqual((result.reason, result.error_code), ("INCONSISTENT", "PAYMENTS_PROTECT_FILLED_ROW"))
        self.assertEqual(len(rows), 2)

    def test_sfc4_retained_amount_over_estimate_is_inconsistent(self):
        opp, work, rows = fixture()
        opp["EstimatedAmount"] = 100
        old = prior_rows(1, ("契約金",))
        old[0]["Amount"] = 101
        rows.extend(old)
        result = run_generation(opp, work, rows, lock_token=2)
        self.assertEqual(result.reason, "INCONSISTENT")
        self.assertEqual(len(rows), 1)

    def test_sfc2e_same_generation_retry_creates_only_uncovered_types(self):
        opp, work, rows = fixture()
        rows.extend(prior_rows(5, PAYMENT_TYPES[:2]))
        result = run_generation(opp, work, rows, lock_token=5)
        self.assertEqual([r["PaymentType"] for r in result.created], ["最終金"])

    def test_sfc2e_same_generation_complete_retry_is_idempotent(self):
        opp, work, rows = fixture()
        rows.extend(prior_rows(5))
        snapshot = copy.deepcopy(rows)
        result = run_generation(opp, work, rows, lock_token=5)
        self.assertEqual((result.status, result.reason), ("SKIPPED", "EXISTS"))
        self.assertEqual(rows, snapshot)

    def test_f1_f2_f3_f4_f5_each_protects_rows_from_mark_and_rollback(self):
        cases = (
            {"Amount": 10},
            {"DueDate": "2026-12-01"},
            {"InvoiceDate": "2026-12-01"},
            {"PaymentStatus": "請求中"},
            {"Editor": "person@example.invalid"},
        )
        for case in cases:
            with self.subTest(case=case):
                row = {"GenerationId": "7", "RunId": "OPP2PAY-T7", "PaymentStatus": "請求前",
                       "_version": 1, **case}
                before = copy.deepcopy(row)
                self.assertTrue(is_filled(row))
                self.assertFalse(mark_abandoned(row, "FENCED", row["_version"]))
                self.assertEqual(rollback_generation([row], 7), (0, 1))
                self.assertEqual(row, before)

    def test_f3_received_amount_date_and_f5_audit_protect_in_rollback(self):
        for patch in ({"ReceivedAmount": 1}, {"ReceivedDate": "2026-12-01"}, {"HumanEditAudit": True}):
            with self.subTest(patch=patch):
                row = {"GenerationId": 7, "RunId": "OPP2PAY-T7", "PaymentStatus": "請求前",
                       "_version": 1, **patch}
                before = copy.deepcopy(row)
                self.assertEqual(rollback_generation([row], "7"), (0, 1))
                self.assertEqual(row, before)

    def test_filled_compound_conditions_and_malformed_numbers_are_conservative(self):
        for patch in ({"Amount": 1, "DueDate": "d", "InvoiceDate": "i"},
                      {"Amount": "bad"}, {"Amount": True}, {"ReceivedAmount": float("nan")}):
            with self.subTest(patch=patch):
                row = {"PaymentStatus": "請求前", **patch}
                before = copy.deepcopy(row)
                self.assertTrue(is_filled(row))
                self.assertFalse(mark_abandoned(row, "FAILED"))
                self.assertEqual(row, before)
        self.assertFalse(is_filled({"PaymentStatus": "取消"}))

    def test_unfilled_rollback_never_deletes_or_changes_source_choice(self):
        row = {"GenerationId": 7, "Source": "Opportunity自動", "RunId": None,
               "PaymentStatus": "請求前", "_version": 1}
        rows = [row]
        self.assertEqual(rollback_generation(rows, "7"), (1, 0))
        self.assertEqual(len(rows), 1)
        self.assertEqual(row["Source"], "Opportunity自動")
        self.assertEqual(row["PaymentStatus"], "取消")
        self.assertIn("-ABANDONED-FENCED", row["RunId"])
        self.assertTrue(is_abandoned(row))

    def test_sfc3b_etag_conflict_rereads_protects_and_keeps_latest_row_unchanged(self):
        row = {"GenerationId": "1", "RunId": "OPP2PAY-T1", "PaymentStatus": "請求前",
               "Amount": None, "_version": 2}
        snapshot = copy.deepcopy(row)
        call_count = [0]

        def concurrent_human_edit(current):
            if call_count[0] == 0:
                current["Amount"] = 99
                current["_version"] = 3
            call_count[0] += 1

        self.assertEqual(rollback_generation([row], 1, before_update=concurrent_human_edit), (0, 1))
        self.assertEqual(row["_version"], 3)
        expected = copy.deepcopy(snapshot)
        expected.update({"Amount": 99, "_version": 3})
        self.assertEqual(row, expected)

    def test_sfc6_owner_cancel_is_guarded_only_without_active_recreation(self):
        opp, work, rows = fixture()
        rows.append({"Opportunity": opp["Id"], "WorkCode": work["WorkId"], "PaymentStatus": "取消",
                     "RunId": None})
        blocked = run_generation(opp, work, rows, lock_token=1)
        self.assertEqual(blocked.reason, "CANCELLED_BY_OWNER")
        rows.append({"Opportunity": opp["Id"], "PaymentType": "契約金", "PaymentStatus": "請求前",
                     "GenerationId": None, "RunId": None})
        manual = run_generation(opp, work, rows, lock_token=1)
        self.assertEqual(manual.reason, "PARTIAL")
        self.assertNotEqual(manual.reason, "CANCELLED_BY_OWNER")

    def test_s_cr1_manual_recreation_partial_is_active_and_not_auto_completed(self):
        opp, work, rows = fixture()
        rows.append({"Opportunity": opp["Id"], "PaymentType": "契約金", "PaymentStatus": "請求前",
                     "GenerationId": None, "RunId": None})
        result = run_generation(opp, work, rows, lock_token=2)
        self.assertEqual((result.reason, result.error_code), ("PARTIAL", "PAYMENTS_GENERATION_SKIP"))
        self.assertEqual(len(rows), 1)

    def test_s_cr3_workcode_only_row_is_detected_before_creation(self):
        opp, work, rows = fixture()
        rows.append({"Opportunity": None, "WorkCode": work["WorkId"], "PaymentStatus": "請求前",
                     "GenerationId": None, "RunId": None})
        result = run_generation(opp, work, rows, lock_token=1)
        self.assertEqual((result.reason, result.error_code), ("EXISTS_BY_WORKCODE", "PAYMENTS_GENERATION_SKIP"))
        self.assertEqual(len(rows), 1)

    def test_s_cr2_owner_cancel_without_manual_or_generated_active_rows_blocks(self):
        opp, work, rows = fixture()
        rows.append({"Opportunity": opp["Id"], "WorkCode": work["WorkId"], "PaymentStatus": "取消",
                     "RunId": "MANUAL-CANCEL"})
        result = run_generation(opp, work, rows, lock_token=1)
        self.assertEqual(result.reason, "CANCELLED_BY_OWNER")

    def test_s_fc1c_filled_prior_plus_new_generation_mixed_set_is_idempotent(self):
        opp, work, rows = fixture()
        old = prior_rows(1)
        old[0]["DueDate"] = "2026-12-31"
        rows.extend(old)
        run_generation(opp, work, rows, lock_token=2, predecessor_token=1)
        snapshot = copy.deepcopy(rows)
        result = run_generation(opp, work, rows, lock_token=3)
        self.assertEqual(result.reason, "EXISTS")
        self.assertEqual(rows, snapshot)

    def test_d1_d5_repeat_is_idempotent_and_deepcopy_preserves_rows(self):
        opp, work, rows = fixture()
        self.assertEqual(run_generation(opp, work, rows, lock_token=1).status, "CREATED")
        snapshot = copy.deepcopy(rows)
        again = run_generation(opp, work, rows, lock_token=2)
        self.assertEqual((again.status, again.reason), ("SKIPPED", "EXISTS"))
        self.assertEqual(rows, snapshot)

    def test_lookup_guard_deepcopy_proves_all_inputs_unchanged(self):
        opp, work, rows = fixture()
        work["CustomerCode"] = "C9999"
        before = copy.deepcopy((opp, work, rows))
        self.assertEqual(run_generation(opp, work, rows, lock_token=1).error_code, "LOOKUP_CODE_MISMATCH")
        self.assertEqual((opp, work, rows), before)

    def test_lock_acquire_increment_release_preserves_token_and_work_fields(self):
        opp, _, _ = fixture()
        token = acquire_payments_lock(opp, "run-a")
        self.assertEqual(token, 1)
        self.assertEqual(acquire_payments_lock(opp, "run-b"), None)
        self.assertFalse(release_payments_lock(opp, "run-b", token))
        self.assertTrue(release_payments_lock(opp, "run-a", token))
        self.assertEqual(opp["PaymentsLockToken"], 1)
        self.assertIsNone(opp["PaymentsCreationLock"])
        self.assertIsNone(opp["WorkCreationLock"])
        self.assertEqual(opp["LockToken"], 0)
        self.assertEqual(opp["WorkId"], "work-sp-1")

    def test_current_token_omission_uses_lock_tokens_safely_and_paymentid_is_ascii(self):
        opp, work, rows = fixture()
        rows.append({"PaymentId": "PAY-１２３４"})
        self.assertEqual(run_generation(opp, work, rows, lock_token=1).status, "CREATED")
        self.assertEqual(rows[1]["PaymentId"], "PAY-0001")


if __name__ == "__main__":
    unittest.main()
