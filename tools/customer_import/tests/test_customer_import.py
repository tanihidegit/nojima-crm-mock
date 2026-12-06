"""Synthetic-only tests for the offline customer import state machine."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from tools.customer_import import ConflictError, CustomerStore, ImportHarness, ValidationError


def fake_row(key="fake-row-001", customer="FAKE-001", title="Synthetic Example"):
    return {
        "SourceRowKey": key,
        "CustomerId": customer,
        "Title": title,
        "CustomerType": "法人",
        "CustomerStatus": "商談中",
        "DedupState": "通常",
    }


class CustomerImportTests(unittest.TestCase):
    def setUp(self):
        self.store = CustomerStore()
        self.harness = ImportHarness(self.store)

    def test_new_customer_plan_is_offline_and_apply_creates_version_one(self):
        report = self.harness.plan([fake_row()], "run-a")
        self.assertEqual(report["plans"][0]["planned_action"], "新規")
        self.assertEqual(report["plans"][0]["write_columns"], [])
        self.assertEqual(self.store.write_count, 0)
        entry = self.harness.apply(fake_row(), "run-a")
        self.assertEqual((entry.action, entry.target_import_version), ("applied", 1))
        self.assertEqual(self.store.customers["FAKE-001"]["RunId"], "run-a")

    def test_source_row_key_defaults_to_stable_customer_id(self):
        row = fake_row()
        del row["SourceRowKey"]
        normalized = self.harness.normalize(row)
        self.assertEqual(normalized.source_row_key, "FAKE-001")

    def test_same_source_row_new_run_updates_and_preserves_history(self):
        self.harness.apply(fake_row(), "run-a")
        changed = fake_row(title="Synthetic Example Revised")
        entry = self.harness.apply(changed, "run-b")
        self.assertEqual(entry.action, "applied")
        self.assertEqual(entry.target_import_version, 2)
        self.assertEqual(self.store.customers["FAKE-001"]["RunId"], "run-b")
        self.assertEqual(len(self.harness.ledger), 2)

    def test_same_pair_reexecution_is_idempotent(self):
        self.harness.apply(fake_row(), "run-a")
        writes = self.store.write_count
        entry = self.harness.apply(fake_row(title="ignored retry"), "run-a")
        self.assertEqual(entry.planned_action, "スキップ")
        self.assertEqual(self.store.write_count, writes)

    def test_if_match_412_marks_conflict(self):
        self.harness.apply(fake_row(), "run-a")
        second = fake_row(title="Concurrent update")
        original_write = self.store.write

        def race(customer_id, values, if_match, expected_prior):
            self.store.external_update(customer_id, {"SalesRep": "Synthetic Concurrent Editor"})
            return original_write(customer_id, values, if_match, expected_prior)

        self.store.write = race
        with self.assertRaises(ConflictError):
            self.harness.apply(second, "run-b")
        self.assertEqual(self.harness.ledger[("fake-row-001", "run-b")].action, "conflict")

    def test_pending_crash_reconciles_customer_success_to_applied(self):
        entry = self.harness.apply(fake_row(), "run-a", interrupt_after_customer_write=True)
        self.assertEqual(entry.action, "pending")
        self.assertEqual(entry.expected_prior_import_version, 0)
        self.assertEqual(entry.expected_next_import_version, 1)
        self.assertEqual(self.harness.reconcile("run-a")["applied"], 1)
        self.assertEqual((entry.action, entry.target_import_version), ("applied", 1))

    def test_invalid_row_is_fail_closed_and_report_contains_no_input_values(self):
        invalid = fake_row()
        invalid["Phone"] = "fictional phone value"
        report = self.harness.plan([invalid], "run-a")
        self.assertEqual(report["quarantined"][0]["error_code"], "UNAPPROVED_CONTACT_FIELD")
        self.assertNotIn("fictional phone value", repr(report))
        self.assertEqual(self.store.write_count, 0)
        with self.assertRaises(ValidationError):
            self.harness.normalize(invalid)

    def test_rollback_restores_prior_values_and_version(self):
        self.harness.apply(fake_row(title="Before"), "run-a")
        self.harness.apply(fake_row(title="After"), "run-b")
        entry = self.harness.rollback("fake-row-001", "run-b")
        restored = self.store.customers["FAKE-001"]
        self.assertEqual(entry.action, "rolled_back")
        self.assertEqual((restored["Title"], restored["ImportVersion"]), ("Before", 1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
