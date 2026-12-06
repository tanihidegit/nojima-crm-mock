"""Offline longitudinal CRM lifecycle tests (synthetic in-memory data only).

These tests compose the customer_import, opp_to_work, monthly_closing and dq
harnesses. They never contact SharePoint, M365, Power Automate, or secrets.
UI permissions, deployed flow behavior, and Excel/Power Query remain
"実機検証対象（オフライン対象外）" and are deliberately not mocked as PASS.

Run: python -I tools/e2e/tests/test_lifecycle_scenarios.py
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.customer_import.harness import (  # noqa: E402
    ConflictError as ImportConflict, CustomerStore, ImportHarness, ValidationError,
)
from tools.monthly_closing.monthly_closing import (  # noqa: E402
    ClosingRun, JST, summarize, validate_transition,
)
from tools.opp_to_work.store import (  # noqa: E402
    DEFAULT_SAMPLE_DIR, DEFAULT_SCHEMA_PATH, SandboxStore,
)
from tools.opp_to_work.transition import run_opportunity_to_work  # noqa: E402


def sample_store():
    return SandboxStore.from_sample_csvs(
        sample_dir=DEFAULT_SAMPLE_DIR, schema_path=DEFAULT_SCHEMA_PATH,
        clock=lambda: datetime(2026, 12, 2, 9, 0, tzinfo=JST),
    )


def payment(pid, work="W00001", amount=100, status="請求前", **extra):
    return {"PaymentId": pid, "WorkCode": work, "CustomerCode": "C0001",
            "Amount": amount, "ReceivedAmount": 0, "PaymentStatus": status,
            "DueDate": "2026-12-20", **extra}


class LongitudinalLifecycleTests(unittest.TestCase):
    """S1-S8 offline-eligible slice; live SharePoint/flow/UI checks are excluded."""

    def test_s1_customer_to_work_to_payment_closing_and_kpi(self):
        imported = ImportHarness()
        row = {"CustomerId": "C9901", "Title": "合成ライフサイクル顧客", "CustomerType": "個人",
               "CustomerStatus": "見込み", "SourceRowKey": "synthetic-9901"}
        imported.apply(row, "life-run")
        self.assertEqual(imported.store.read("C9901")[0]["CustomerStatus"], "見込み")

        store = sample_store()
        opp = store.get_by_key("Opportunities", "OPP-0001")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        result = run_opportunity_to_work(store, opp["Id"])
        self.assertEqual(result.status, "CREATED")
        work = store.get_item("WorkHistory", result.work_sp_id)
        self.assertEqual(work["OpportunityCode"], "OPP-0001")
        self.assertEqual(work["CustomerCode"], opp["CustomerCode"])
        self.assertEqual(work["PropertyCode"], store.get_item("Properties", work["Property"])["PropertyId"])

        rows = [payment("PAY-9901", work["WorkId"], 30, "請求前", DueDate="2026-12-31"),
                payment("PAY-9902", work["WorkId"], 70, "請求前", DueDate="2026-12-31")]
        run = ClosingRun(rows)
        first = run.execute("2026-12", "close-life", issued_ids={"PAY-9901", "PAY-9902"},
                             invoice_date="2026-12-01")
        self.assertEqual(first["status"], "completed")
        self.assertEqual(run.execute("2026-12", "close-life", issued_ids={"PAY-9901", "PAY-9902"},
                                     invoice_date="2026-12-01")["completed_ids"], ["PAY-9901", "PAY-9902"])
        totals = summarize(list(run.payments.values()), "2026-12", as_of="2026-12-31")
        self.assertEqual(totals["kpi_r1_unpaid_balance"], Decimal(100))
        self.assertEqual(totals["kpi_r2_overdue_balance"], Decimal(100))

    def test_s2_unwon_phase_is_not_converted_and_unconfirmed_invoice_is_guarded(self):
        store = sample_store()
        opp = store.get_by_key("Opportunities", "OPP-0001")
        before = len(store.list_items("WorkHistory"))
        store.update_item("Opportunities", opp["Id"], {"Phase": "5.プラン申込/概算見積り", "Outcome": "進行中"})
        self.assertNotEqual(run_opportunity_to_work(store, opp["Id"]).status, "CREATED")
        self.assertEqual(len(store.list_items("WorkHistory")), before)
        with self.assertRaises(ValueError):
            validate_transition(payment("PAY-9903"), invoice_issued=False,
                                invoice_date="2026-12-01", due_date="2026-12-20")

    def test_s3_cancelled_rows_excluded_and_rollback_conflict_keeps_customer(self):
        rows = [payment("PAY-9904", status="取消"), payment("PAY-9905", status="請求中")]
        result = summarize(rows, "2026-12", as_of="2026-12-31")
        self.assertEqual(result["status_counts"], {"請求中": 1})
        harness = ImportHarness()
        harness.apply({"CustomerId": "C9902", "Title": "合成顧客", "SourceRowKey": "row-9902"}, "rollback")
        harness.store.external_update("C9902", {"Title": "後続更新"})
        with self.assertRaises(ImportConflict):
            harness.rollback("row-9902", "rollback")
        self.assertEqual(harness.store.read("C9902")[0]["Title"], "後続更新")

    def test_s4_small_work_payment_joins_monthly_close(self):
        store = sample_store()
        opp = store.get_by_key("Opportunities", "OPP-0001")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        transitioned = run_opportunity_to_work(store, opp["Id"])
        work = store.get_item("WorkHistory", transitioned.work_sp_id)
        work = store.update_item("WorkHistory", work["Id"], {"WorkClass": "小口"})
        # The opportunity store does not implement AfterService writes, so validate
        # the offline relationship contract with synthetic payload references only.
        after = {"AfterServiceId": "AS-9901", "CustomerCode": work["CustomerCode"],
                 "PropertyCode": work["PropertyCode"], "RelatedWork": work["Id"],
                 "RelatedWorkCode": work["WorkId"], "IsBillable": "有償発展"}
        self.assertEqual(store.get_item("WorkHistory", after["RelatedWork"])["WorkId"], after["RelatedWorkCode"])
        self.assertEqual(after["CustomerCode"], work["CustomerCode"])
        self.assertEqual(after["PropertyCode"], work["PropertyCode"])
        small = payment("PAY-9906", "W00990", 25)
        small["WorkClass"] = "小口"
        run = ClosingRun([small])
        result = run.execute("2026-12", "small-close", issued_ids={"PAY-9906"},
                             invoice_date="2026-12-01")
        self.assertEqual(result["completed_ids"], ["PAY-9906"])
        self.assertEqual(summarize(list(run.payments.values()), "2026-12")["status_counts"], {"請求中": 1})
        # RelatedWork/RelatedWorkCode deployment is not modeled: live column verification is out of scope.

    def test_s5_transition_and_closing_are_idempotent(self):
        store = sample_store()
        opp = store.get_by_key("Opportunities", "OPP-0001")
        store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        one = run_opportunity_to_work(store, opp["Id"])
        count = len(store.list_items("WorkHistory"))
        again = run_opportunity_to_work(store, opp["Id"])
        self.assertEqual(again.work_sp_id, one.work_sp_id)
        self.assertEqual(len(store.list_items("WorkHistory")), count)
        closing = ClosingRun([payment("PAY-9907")])
        kwargs = dict(issued_ids={"PAY-9907"}, invoice_date="2026-12-01")
        self.assertEqual(closing.execute("2026-12", "same-run", **kwargs)["completed_ids"], ["PAY-9907"])
        self.assertEqual(closing.execute("2026-12", "same-run", **kwargs)["completed_ids"], ["PAY-9907"])

    def test_s5_import_replay_is_idempotent(self):
        harness = ImportHarness()
        row = {"CustomerId": "C9903", "Title": "再実行顧客", "SourceRowKey": "row-9903"}
        harness.apply(row, "same-run")
        writes = harness.store.write_count
        harness.apply(row, "same-run")
        self.assertEqual(harness.store.write_count, writes)
        self.assertEqual(harness.store.read("C9903")[0]["ImportVersion"], 1)

    def test_s6_etag_conflict_is_detected(self):
        harness = ImportHarness()
        row = {"CustomerId": "C9904", "Title": "競合顧客", "SourceRowKey": "row-9904"}
        harness.store.customers["C9904"] = {"CustomerId": "C9904", "ImportVersion": 0}
        harness.store.etags["C9904"] = 1
        original_write = harness.store.write

        def concurrent_write(customer_id, values, if_match, expected_prior):
            harness.store.external_update(customer_id, {"Title": "同時更新"})
            return original_write(customer_id, values, if_match, expected_prior)

        harness.store.write = concurrent_write
        with self.assertRaises(ImportConflict):
            harness.apply(row, "conflict-run")

    def test_s6_interrupted_import_is_reconciled(self):
        harness = ImportHarness()
        row = {"CustomerId": "C9905", "Title": "再照合顧客", "SourceRowKey": "row-9905"}
        harness.apply(row, "pending-run", interrupt_after_customer_write=True)
        self.assertEqual(harness.reconcile("pending-run")["applied"], 1)
        self.assertEqual(harness.ledger[("row-9905", "pending-run")].action, "applied")

    def test_s7_utc_to_jst_month_boundary(self):
        rows = [payment("PAY-9908", status="入金済", DueDate="2026-11-30T15:30:00Z",
                        ReceivedDate="2026-11-30T15:30:00Z", ReceivedAmount=100)]
        result = summarize(rows, "2026-12", as_of="2026-12-01")
        self.assertEqual(result["received_month_counts"], {"入金済": 1})

    def test_s8_incomplete_and_invalid_data_fail_closed(self):
        result = summarize([payment("PAY-9909", work="", amount=0)], "2026-12")
        self.assertEqual(result["exceptions"][0]["PaymentId"], "PAY-9909")
        quarantined = ImportHarness().plan(
            [{"CustomerId": "C9910", "Title": "bad", "Phone": "000"}], "bad-run")
        self.assertEqual(quarantined["quarantined"][0]["error_code"], "UNAPPROVED_CONTACT_FIELD")
        with self.assertRaises(ValueError):
            summarize([payment("PAY-9911", status="未知")], "2026-12")


if __name__ == "__main__":
    unittest.main()
