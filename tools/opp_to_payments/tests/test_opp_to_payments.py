"""Synthetic-only S-FC1--S-FC10 OPP2PAY offline harness tests."""
import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.opp_to_payments.transition import (
    ABANDONED_SOURCE, PAYMENT_TYPES, is_filled, mark_abandoned,
    rollback_generation, run_generation,
)


def fixture():
    opportunity = {"Id": "opp-sp-1", "OpportunityId": "OPP-0001", "Phase": "7.契約",
                   "Outcome": "成約", "WorkId": "work-sp-1", "WorkCode": "W00001",
                   "CustomerId": "customer-sp-1", "CustomerCode": "C1001",
                   "EstimatedAmount": 30_000_000}
    work = {"Id": "work-sp-1", "WorkId": "W00001", "CustomerId": "customer-sp-1",
            "CustomerCode": "C1001", "OpportunityCode": "OPP-0001", "_committed": True}
    return opportunity, work, []


class OPP2PaymentsTests(unittest.TestCase):
    def test_sfc1_normal_three_planned_rows_and_memo_only_estimate(self):
        opp, work, rows = fixture()
        result = run_generation(opp, work, rows, lock_token=1, current_token=1)
        self.assertEqual(result.status, "CREATED")
        self.assertEqual([r["PaymentType"] for r in rows], list(PAYMENT_TYPES))
        self.assertEqual(len({r["PaymentId"] for r in rows}), 3)
        for row in rows:
            self.assertIsNone(row["Amount"])
            self.assertEqual(row["Memo"], "EstimatedAmount from Opportunity: ¥30,000,000")
            self.assertEqual(row["PaymentStatus"], "請求前")
            self.assertEqual(row["OpportunityCode"], "OPP-0001")
            self.assertEqual(row["WorkCode"], "W00001")
            for field in ("DueDate", "InvoiceDate", "ReceivedDate", "ReceivedAmount", "PaymentMethod", "BankAccount"):
                self.assertIsNone(row[field])

    def test_sfc2_uncommitted_work_silently_skips_without_writes(self):
        opp, work, rows = fixture()
        work["_committed"] = False
        result = run_generation(opp, work, rows, lock_token=1)
        self.assertEqual((result.status, result.reason), ("SKIPPED", "WORK_NOT_COMMITTED"))
        self.assertEqual(rows, [])

    def test_sfc3_lock_contention_and_stale_token_are_fenced(self):
        opp, work, rows = fixture()
        self.assertEqual(run_generation(opp, work, rows, lock_token=1, lock_held=True).reason, "LOCK_HELD")
        stale = run_generation(opp, work, rows, lock_token=1, current_token=2)
        self.assertEqual((stale.status, stale.error_code), ("STOPPED", "LOCK_FENCED"))
        self.assertEqual(rows, [])
        self.assertEqual(run_generation(opp, work, rows, lock_token=2, current_token=2).status, "CREATED")

    def test_sfc4_f1_filled_amount_is_protected(self):
        row = {"Amount": 100, "PaymentStatus": "請求前"}
        self.assertTrue(is_filled(row))
        self.assertFalse(mark_abandoned(row, "FENCED"))
        self.assertNotIn("-ABANDONED", row.get("RunId", ""))

    def test_sfc5_f2_filled_due_date_is_protected(self):
        self.assertTrue(is_filled({"DueDate": "2026-12-31", "PaymentStatus": "請求前"}))

    def test_sfc6_f3_invoice_or_receipt_fields_protect_row(self):
        for patch in ({"InvoiceDate": "2026-12-01"}, {"ReceivedDate": "2026-12-02"}, {"ReceivedAmount": 1}):
            with self.subTest(patch=patch):
                self.assertTrue(is_filled({**patch, "PaymentStatus": "請求前"}))

    def test_sfc7_f4_advanced_status_is_protected(self):
        self.assertTrue(is_filled({"PaymentStatus": "請求中"}))

    def test_sfc8_f5_nonservice_editor_or_audit_is_protected(self):
        self.assertTrue(is_filled({"Editor": "human@example.invalid", "PaymentStatus": "請求前"}))
        self.assertTrue(is_filled({"HumanEditAudit": True, "PaymentStatus": "請求前"}))

    def test_sfc9_rollback_marks_only_unfilled_and_never_deletes(self):
        rows = [{"GenerationId": "7", "PaymentId": "PAY-0001", "PaymentStatus": "請求前",
                 "RunId": "OPP2PAY-T7", "_version": 1},
                {"GenerationId": "7", "PaymentId": "PAY-0002", "PaymentStatus": "請求前",
                 "Amount": 55, "RunId": "OPP2PAY-T7", "_version": 1}]
        before = len(rows)
        self.assertEqual(rollback_generation(rows, "7"), (1, 1))
        self.assertEqual(len(rows), before)
        self.assertEqual(rows[0]["Source"], ABANDONED_SOURCE)
        self.assertIn("-ABANDONED-FENCED", rows[0]["RunId"])
        self.assertEqual(rows[0]["PaymentStatus"], "取消")
        self.assertNotEqual(rows[1]["PaymentStatus"], "取消")

    def test_sfc10_owner_cancel_guard_and_lookup_code_fail_closed(self):
        opp, work, rows = fixture()
        rows.append({"Opportunity": opp["Id"], "WorkCode": opp["WorkCode"], "PaymentStatus": "取消",
                     "RunId": "MANUAL-RUN"})
        result = run_generation(opp, work, rows, lock_token=1)
        self.assertEqual(result.reason, "CANCELLED_BY_OWNER")
        opp["CustomerCode"] = "WRONG"
        mismatch = run_generation(opp, work, [], lock_token=1)
        self.assertEqual(mismatch.error_code, "LOOKUP_CODE_MISMATCH")
        self.assertEqual(mismatch.status, "STOPPED")

    def test_sfc11_repeat_is_idempotent_even_if_payment_ids_would_advance(self):
        opp, work, rows = fixture()
        self.assertEqual(run_generation(opp, work, rows, lock_token=1).status, "CREATED")
        snapshot = copy.deepcopy(rows)
        again = run_generation(opp, work, rows, lock_token=2)
        self.assertEqual((again.status, again.reason), ("SKIPPED", "EXISTS"))
        self.assertEqual(rows, snapshot)

    def test_sfc12_deepcopy_proves_inputs_unchanged_on_skip(self):
        opp, work, rows = fixture()
        work["CustomerCode"] = "C9999"
        before = copy.deepcopy((opp, work, rows))
        run_generation(opp, work, rows, lock_token=1)
        self.assertEqual((opp, work, rows), before)

    def test_sfc13_etag_conflict_requires_reread_and_filled_row_survives(self):
        row = {"Amount": None, "PaymentStatus": "請求前", "_version": 2}
        self.assertFalse(mark_abandoned(row, "FENCED", expected_version=1))
        row["Amount"] = 10
        row["_version"] += 1
        self.assertFalse(mark_abandoned(row, "FENCED", expected_version=2))

    def test_partial_manual_rows_block_auto_completion(self):
        opp, work, rows = fixture()
        rows.extend({"Opportunity": opp["Id"], "PaymentType": kind, "PaymentStatus": "請求前"}
                    for kind in PAYMENT_TYPES[:2])
        result = run_generation(opp, work, rows, lock_token=1)
        self.assertEqual(result.reason, "PARTIAL")
        self.assertEqual(len(rows), 2)

    def test_estimate_zero_fraction_and_negative_are_reference_unknown_only(self):
        for amount in (0, None, 1000.5, -10):
            with self.subTest(amount=amount):
                opp, work, rows = fixture()
                opp["EstimatedAmount"] = amount
                run_generation(opp, work, rows, lock_token=1)
                self.assertEqual({r["Memo"] for r in rows}, {"原金額未確定"})
                self.assertTrue(all(r["Amount"] is None for r in rows))


if __name__ == "__main__":
    unittest.main()
