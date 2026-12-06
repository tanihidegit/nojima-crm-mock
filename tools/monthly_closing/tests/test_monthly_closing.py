"""Synthetic, in-memory tests for the offline monthly-closing harness."""
from datetime import date
from decimal import Decimal
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import monthly_closing as M  # noqa: E402


def payment(pid, *, due="2026-07-31", status="請求中", amount=100,
            received=0, received_date=None, work="W-1", invoice=None):
    return {"PaymentId": pid, "WorkCode": work, "CustomerCode": "C-1",
            "PaymentStatus": status, "DueDate": due, "InvoiceDate": invoice,
            "ReceivedDate": received_date, "Amount": amount,
            "ReceivedAmount": received}


class AggregationTests(unittest.TestCase):
    def test_due_and_received_months_are_separate_and_status_totals(self):
        rows = [payment("a", due="2026-07-31", status="請求前", amount=250),
                payment("b", due="2026-08-01", received_date="2026-07-02",
                        status="一部入金", amount=100, received=40),
                payment("c", due="2026-07-01", received_date="2026-08-01",
                        status="請求中", amount=70)]
        result = M.summarize(rows, "2026-07", as_of="2026-08-02")
        self.assertEqual(result["due_month_amounts"], {"請求前": Decimal(250), "請求中": Decimal(70)})
        self.assertEqual(result["received_month_amounts"], {"一部入金": Decimal(40)})
        self.assertEqual(result["kpi_r1_unpaid_balance"], Decimal(130))
        self.assertEqual(result["kpi_r2_overdue_balance"], Decimal(70))
        self.assertEqual(result["overdue_payment_ids"], ["b", "c"])

    def test_incomplete_and_cancelled_rows_excluded_and_reported(self):
        result = M.summarize([payment("missing", due=None), payment("zero", amount=0),
                              payment("cancel", status="取消")], "2026-07")
        self.assertEqual([item["PaymentId"] for item in result["exceptions"]], ["missing", "zero"])
        self.assertEqual(result["snapshots"], [])
        self.assertEqual(result["status_amounts"], {})

    def test_month_end_boundary_and_following_month(self):
        result = M.summarize([payment("last", due="2026-07-31"),
                              payment("next", due="2026-08-01")], "2026-07")
        self.assertEqual(result["kpi_r2_overdue_balance"], Decimal(100))
        self.assertEqual(result["month_end"], "2026-07-31")

    def test_partial_overpayment_and_null_received_amount(self):
        result = M.summarize([payment("over", received=120),
                              payment("none", received=None, due="2026-08-01")], "2026-07")
        self.assertEqual(result["kpi_r1_unpaid_balance"], Decimal(100))
        self.assertEqual(result["kpi_r2_overdue_balance"], Decimal(0))

    def test_utc_datetime_is_compared_as_jst_date(self):
        result = M.summarize([payment("edge", due="2026-07-31T14:59:59Z")], "2026-07")
        self.assertEqual(result["due_month_counts"]["請求中"], 1)

    def test_rejects_duplicate_ids_bad_status_and_bad_amount(self):
        for rows in ([payment("x"), payment("x")],
                     [payment("x", status="一括請求中")],
                     [payment("x", amount="NaN")]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                M.summarize(rows, "2026-07")

    def test_rejects_invalid_month_and_malformed_dates(self):
        with self.assertRaises(ValueError):
            M.summarize([], "2026-13")
        with self.assertRaises(ValueError):
            M.summarize([payment("x", due="not-a-date")], "2026-07")


class TransitionTests(unittest.TestCase):
    def test_invoice_confirmation_required(self):
        with self.assertRaisesRegex(ValueError, "発行確認"):
            M.validate_transition(payment("x", status="請求前"), invoice_issued=False,
                                  invoice_date="2026-07-31", due_date="2026-07-31")

    def test_valid_transition_requires_complete_fields_and_uses_schema_state(self):
        p = payment("x", status="請求前", invoice=None)
        patch = M.validate_transition(p, invoice_issued=True, invoice_date="2026-07-31",
                                      due_date="2026-07-31")
        self.assertEqual(patch, {"PaymentStatus": "請求中", "InvoiceDate": "2026-07-31",
                                 "DueDate": "2026-07-31"})
        for kwargs in ({"invoice_date": None, "due_date": "2026-07-31"},
                       {"invoice_date": "2026-07-31", "due_date": None}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                M.validate_transition(p, invoice_issued=True, **kwargs)

    def test_fail_closed_for_status_invariants_duplicates_and_etag(self):
        p = payment("x", status="請求前")
        cases = [dict(workcode_valid=False), dict(duplicate_suspected=True),
                 dict(expected_etag="new")]
        for extra in cases:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                M.validate_transition({**p, "ETag": "old"}, invoice_issued=True,
                    invoice_date="2026-07-31", due_date="2026-07-31", **extra)
        with self.assertRaises(ValueError):
            M.validate_transition(payment("x", status="入金済"), invoice_issued=True,
                                  invoice_date="2026-07-31", due_date="2026-07-31")
        with self.assertRaises(ValueError):
            M.validate_transition(payment("x", status="請求前", invoice="2026-07-30"),
                                  invoice_issued=True, invoice_date="2026-07-31",
                                  due_date="2026-07-31")

    def test_rejects_zero_amount_missing_workcode_and_due_date_change(self):
        for p, due in ((payment("zero", status="請求前", amount=0), "2026-07-31"),
                       (payment("work", status="請求前", work=""), "2026-07-31"),
                       (payment("change", status="請求前"), "2026-08-01")):
            with self.subTest(p=p), self.assertRaises(ValueError):
                M.validate_transition(p, invoice_issued=True,
                    invoice_date="2026-07-31", due_date=due)


class RunTests(unittest.TestCase):
    def setUp(self):
        self.rows = [payment("a", status="請求前"), payment("b", status="請求前"),
                     payment("c", status="請求前", due="2026-08-01")]
        self.run = M.ClosingRun(self.rows)

    def test_run_requires_issue_confirmation_and_is_idempotent(self):
        first = self.run.execute("2026-07", "run-1", issued_ids={"a", "b"},
                                 invoice_date="2026-07-31")
        self.assertEqual(first["completed_ids"], ["a", "b"])
        before = dict(self.run.payments)
        second = self.run.execute("2026-07", "run-1", issued_ids={"a", "b"},
                                  invoice_date="2026-07-31")
        self.assertEqual(second["completed_ids"], ["a", "b"])
        self.assertEqual(self.run.payments, before)
        self.assertEqual(self.run.payments["c"]["PaymentStatus"], "請求前")

    def test_partial_failure_resumes_without_reprocessing_success(self):
        first = self.run.execute("2026-07", "run-2", issued_ids={"a", "b"},
                                 invoice_date="2026-07-31", fail_at=1)
        self.assertEqual(first["status"], "partial_failure")
        self.assertEqual(first["completed_ids"], ["a"])
        self.assertEqual(self.run.payments["b"]["PaymentStatus"], "請求前")
        second = self.run.execute("2026-07", "run-2", issued_ids={"a", "b"},
                                  invoice_date="2026-07-31")
        self.assertEqual(second["status"], "completed")
        self.assertEqual(second["completed_ids"], ["a", "b"])

    def test_invalid_run_id_rejected(self):
        with self.assertRaises(ValueError):
            self.run.execute("2026-07", "", issued_ids={"a"}, invoice_date="2026-07-31")


if __name__ == "__main__":
    unittest.main()
