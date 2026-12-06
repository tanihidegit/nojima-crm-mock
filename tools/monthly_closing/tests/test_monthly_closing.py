"""Synthetic, in-memory tests for the offline monthly-closing harness."""
from copy import deepcopy
from datetime import datetime, timezone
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
        self.assertEqual([row["PaymentId"] for row in result["snapshots"]],
                         ["missing", "zero", "cancel"])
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
        rows = [payment("last", due="2026-07-31T14:59:59Z"),
                payment("next", due="2026-07-31T15:00:00Z"),
                payment("first", due="2026-06-30T15:00:00Z")]
        result = M.summarize(rows, "2026-07")
        self.assertEqual(result["due_month_counts"]["請求中"], 2)
        included = {row["PaymentId"] for row in result["snapshots"]
                    if row["DueDate"] and M._date(row["DueDate"]).strftime("%Y-%m") == "2026-07"}
        self.assertEqual(included, {"last", "first"})

    def test_as_of_empty_rejected_and_negative_amount_rejected(self):
        with self.assertRaises(ValueError):
            M.summarize([], "2026-07", as_of="")
        with self.assertRaises(ValueError):
            M.summarize([payment("negative", amount=-1)], "2026-07")

    def test_status_totals_cover_all_months_and_include_unpaid(self):
        rows = [payment("this", status="未入金", amount=100),
                payment("next", status="未入金", amount=200, due="2026-08-01"),
                payment("paid", status="入金済", amount=50),
                payment("void", status="取消", amount=500)]
        result = M.summarize(rows, "2026-07")
        self.assertEqual(result["status_counts"], {"未入金": 2, "入金済": 1})
        self.assertEqual(result["status_amounts"], {"未入金": Decimal(300), "入金済": Decimal(50)})
        self.assertEqual(result["due_month_counts"], {"未入金": 1, "入金済": 1})

    def test_snapshot_has_all_ten_fields_is_immutable_and_recomputes_kpis(self):
        rows = [payment("a", status="請求中", amount=100, received=40),
                payment("b", due="2026-08-01", status="一部入金", amount=100,
                        received=0, received_date="2026-07-15"),
                payment("c", status="未入金", amount=70, received=None),
                payment("d", status="請求前", amount=300),
                payment("e", status="取消", amount=80)]
        result = M.summarize(rows, "2026-07")
        snapshots = deepcopy(result["snapshots"])
        expected_fields = set(M.SNAPSHOT_FIELDS) | {"MonthEndSnapshotDate"}
        self.assertEqual(set(snapshots[0]), expected_fields)
        self.assertEqual(snapshots[0], {
            "PaymentId": "a", "WorkCode": "W-1", "CustomerCode": "C-1",
            "Amount": 100, "ReceivedAmount": 40, "PaymentStatus": "請求中",
            "DueDate": "2026-07-31", "InvoiceDate": None, "ReceivedDate": None,
            "MonthEndSnapshotDate": "2026-07-31",
        })
        # Mutating source rows after capture must not alter the snapshot copies.
        rows[0]["Amount"] = 999
        self.assertEqual(result["snapshots"], snapshots)
        r1 = sum((max(row["Amount"] - (row["ReceivedAmount"] or 0), 0)
                  for row in snapshots
                  if row["PaymentStatus"] in M.UNPAID
                  and row["PaymentStatus"] != "取消"
                  and (row["ReceivedAmount"] is None or row["ReceivedAmount"] < row["Amount"])), 0)
        r2 = sum((max(row["Amount"] - (row["ReceivedAmount"] or 0), 0)
                  for row in snapshots
                  if row["PaymentStatus"] in M.UNPAID
                  and M._date(row["DueDate"]) <= M._date(result["month_end"])), 0)
        self.assertEqual(Decimal(r1), result["kpi_r1_unpaid_balance"])
        self.assertEqual(Decimal(r2), result["kpi_r2_overdue_balance"])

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

    def test_timezone_aware_month_argument_uses_jst(self):
        utc = timezone.utc
        month_input = datetime(2026, 7, 31, 15, 0, tzinfo=utc)
        self.assertEqual(M.summarize([], month_input)["closing_month"], "2026-08")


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

    def test_invoice_confirmation_must_be_boolean_true_and_receipt_invariant(self):
        p = payment("x", status="請求前")
        for value in ("false", 1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                M.validate_transition(p, invoice_issued=value, invoice_date="2026-07-31",
                                      due_date="2026-07-31")
        for changes in ({"ReceivedDate": "2026-07-01"}, {"ReceivedAmount": 1}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                M.validate_transition({**p, **changes}, invoice_issued=True,
                    invoice_date="2026-07-31", due_date="2026-07-31")
        with self.assertRaises(ValueError):
            M.validate_transition({**p, "WorkCode": "   "}, invoice_issued=True,
                invoice_date="2026-07-31", due_date="2026-07-31")


class RunTests(unittest.TestCase):
    def setUp(self):
        self.rows = [payment("a", status="請求前"), payment("b", status="請求前"),
                     payment("c", status="請求前", due="2026-08-01")]
        self.run = M.ClosingRun(self.rows)

    def test_run_requires_issue_confirmation_and_is_idempotent(self):
        first = self.run.execute("2026-07", "run-1", issued_ids={"a", "b"},
                                 invoice_date="2026-07-31")
        self.assertEqual(first["completed_ids"], ["a", "b"])
        before = deepcopy(self.run.payments)
        second = self.run.execute("2026-07", "run-1", issued_ids={"a", "b"},
                                  invoice_date="2026-08-15")
        self.assertEqual(second["completed_ids"], ["a", "b"])
        self.assertEqual(self.run.payments, before)
        self.assertEqual(self.run.payments["c"]["PaymentStatus"], "請求前")

    def test_current_due_without_issue_confirmation_never_transitions(self):
        result = self.run.execute("2026-07", "run-current-unissued", issued_ids=(),
                                  invoice_date="2026-07-31")
        self.assertEqual(result["completed_ids"], [])
        self.assertEqual(self.run.payments["a"]["PaymentStatus"], "請求前")

    def test_confirmed_next_month_due_never_transitions(self):
        result = self.run.execute("2026-07", "run-next-month", issued_ids={"c"},
                                  invoice_date="2026-07-31")
        self.assertEqual(result["completed_ids"], [])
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

    def test_missing_due_date_requires_approved_due_date(self):
        run = M.ClosingRun([payment("blank", status="請求前", due=None)])
        first = run.execute("2026-07", "run-due", issued_ids={"blank"},
                            invoice_date="2026-07-20")
        self.assertEqual(first["status"], "partial_failure")
        self.assertIn("DueDate", first["errors"]["blank"])
        second = run.execute("2026-07", "run-due", issued_ids={"blank"},
            invoice_date="2026-07-20", due_dates={"blank": "2026-07-31"})
        self.assertEqual(second["status"], "completed")
        self.assertEqual(run.payments["blank"]["DueDate"], "2026-07-31")

    def test_target_bad_due_records_failure_and_conflicting_approved_due_is_rejected(self):
        broken = M.ClosingRun([payment("bad", status="請求前", due="malformed")])
        result = broken.execute("2026-07", "run-malformed", issued_ids={"bad"},
                                invoice_date="2026-07-20")
        self.assertEqual(result["status"], "partial_failure")
        self.assertIn("DueDate parse error", result["errors"]["bad"])

        conflict = M.ClosingRun([payment("conflict", status="請求前", due="2026-07-30")])
        result = conflict.execute("2026-07", "run-conflict", issued_ids={"conflict"},
            invoice_date="2026-07-20", due_dates={"conflict": "2026-07-31"})
        self.assertEqual(result["status"], "partial_failure")
        self.assertIn("DueDate", result["errors"]["conflict"])
        self.assertEqual(conflict.payments["conflict"]["PaymentStatus"], "請求前")

    def test_batch_guards_etag_duplicate_and_workcode(self):
        rows = [dict(payment("etag", status="請求前"), ETag="v1"),
                payment("dup", status="請求前"), payment("badwork", status="請求前")]
        run = M.ClosingRun(rows)
        result = run.execute("2026-07", "run-check", issued_ids={"etag", "dup", "badwork"},
            invoice_date="2026-07-20", expected_etags={"etag": "old"},
            duplicate_ids={"dup"}, workcode_validator=lambda code: code != "W-1")
        self.assertEqual(result["status"], "partial_failure")
        self.assertEqual(result["completed_ids"], [])
        self.assertTrue(all(pid in result["errors"] for pid in ("etag", "dup", "badwork")))

    def test_retry_clears_error_when_cancelled_or_withdrawn(self):
        run = M.ClosingRun([payment("a", status="請求前")])
        first = run.execute("2026-07", "run-clear", issued_ids={"a"}, fail_at=0)
        self.assertEqual(first["status"], "partial_failure")
        run.payments["a"]["PaymentStatus"] = "取消"
        second = run.execute("2026-07", "run-clear", issued_ids={"a"}, invoice_date="2026-07-20")
        self.assertEqual(second["status"], "completed")
        self.assertEqual(second["errors"], {})

        withdrawn = M.ClosingRun([payment("b", status="請求前")])
        withdrawn.execute("2026-07", "run-withdraw", issued_ids={"b"}, fail_at=0)
        resolved = withdrawn.execute("2026-07", "run-withdraw", issued_ids=(), invoice_date="2026-07-20")
        self.assertEqual(resolved["status"], "completed")
        self.assertEqual(resolved["errors"], {})

    def test_unissued_bad_due_does_not_abort_run_or_leave_running(self):
        run = M.ClosingRun([payment("bad", status="請求前", due="broken"),
                            payment("ok", status="請求前")])
        result = run.execute("2026-07", "run-bad-date", issued_ids={"ok"},
                             invoice_date="2026-07-20")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["completed_ids"], ["ok"])
        self.assertEqual(result["errors"], {})

    def test_constructor_requires_nonblank_payment_ids(self):
        for row in ({"PaymentId": ""}, {"PaymentId": "  "}, {"PaymentId": 3}):
            with self.subTest(row=row), self.assertRaises(ValueError):
                M.ClosingRun([row])

    def test_invalid_run_id_rejected(self):
        with self.assertRaises(ValueError):
            self.run.execute("2026-07", "", issued_ids={"a"}, invoice_date="2026-07-31")


if __name__ == "__main__":
    unittest.main()
