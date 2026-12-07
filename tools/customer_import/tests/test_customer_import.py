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

    def test_same_pair_cannot_be_rerouted_to_another_customer(self):
        self.harness.apply(fake_row(), "run-a")
        writes = self.store.write_count
        with self.assertRaisesRegex(ValidationError, "LEDGER_DESTINATION_CHANGED"):
            self.harness.apply(fake_row(customer="FAKE-002"), "run-a")
        report = self.harness.plan([fake_row(customer="FAKE-002")], "run-a")
        self.assertEqual(report["plans"], [])
        self.assertEqual(report["quarantined"][0]["error_code"], "LEDGER_DESTINATION_CHANGED")
        self.assertEqual(self.store.write_count, writes)
        self.assertNotIn("FAKE-002", self.store.customers)

    def test_unresolved_pending_requires_reconciliation_and_rollback_requires_new_run(self):
        pending = self.harness.apply(fake_row(), "run-a", interrupt_after_customer_write=True)
        with self.assertRaisesRegex(ValidationError, "PENDING_REQUIRES_RECONCILE"):
            self.harness.apply(fake_row(), "run-a")
        self.harness.reconcile("run-a")
        self.assertEqual(pending.action, "applied")
        self.harness.rollback("fake-row-001", "run-a")
        with self.assertRaisesRegex(ValidationError, "ROLLED_BACK_REQUIRES_NEW_RUN_ID"):
            self.harness.apply(fake_row(), "run-a")

    def test_only_retryable_states_return_to_pending_and_retries_keep_imported_at(self):
        self.harness.plan([fake_row()], "run-a")
        ledger = self.harness.ledger[("fake-row-001", "run-a")]
        ledger.imported_at = "original-import-time"
        self.store.write = lambda *args: (_ for _ in ()).throw(RuntimeError("offline interruption"))
        with self.assertRaises(RuntimeError):
            self.harness.apply(fake_row(), "run-a")
        self.assertEqual(ledger.action, "pending")
        with self.assertRaisesRegex(ValidationError, "PENDING_REQUIRES_RECONCILE"):
            self.harness.apply(fake_row(), "run-a")
        self.store.write = CustomerStore.write.__get__(self.store, CustomerStore)
        self.assertEqual(self.harness.reconcile("run-a")["failed"], 1)
        self.harness.apply(fake_row(), "run-a")
        self.assertEqual(ledger.imported_at, "original-import-time")
        self.assertEqual(ledger.action, "applied")

    def test_reconcile_failed_when_prior_version_and_etag_unchanged_then_retry(self):
        self.harness.plan([fake_row()], "run-a")
        self.store.write = lambda *args: (_ for _ in ()).throw(RuntimeError("before write"))
        with self.assertRaises(RuntimeError):
            self.harness.apply(fake_row(), "run-a")
        self.assertEqual(self.harness.reconcile("run-a")["failed"], 1)
        self.store.write = CustomerStore.write.__get__(self.store, CustomerStore)
        self.assertEqual(self.harness.apply(fake_row(), "run-a").action, "applied")

    def test_reconcile_prior_version_with_changed_etag_is_conflict(self):
        self.harness.apply(fake_row(), "seed")
        self.harness.plan([fake_row()], "run-a")

        def concurrent_change(customer_id, values, if_match, expected_prior):
            self.store.external_update(customer_id, {"SalesRep": "Synthetic editor"})
            raise RuntimeError("simulated crash before import write")

        self.store.write = concurrent_change
        with self.assertRaises(RuntimeError):
            self.harness.apply(fake_row(), "run-a")
        self.assertEqual(self.harness.reconcile("run-a")["conflict"], 1)

    def test_reconcile_marks_stale_and_run_id_mismatch_conflict(self):
        stale = self.harness.apply(fake_row(), "run-a", interrupt_after_customer_write=True)
        self.store.external_update("FAKE-001", {"ImportVersion": 3, "RunId": "other-run"})
        self.assertEqual(self.harness.reconcile("run-a")["stale"], 1)
        self.assertEqual(stale.action, "stale")

        other_store = CustomerStore()
        other = ImportHarness(other_store)
        mismatch = other.apply(fake_row(), "run-b", interrupt_after_customer_write=True)
        other_store.external_update("FAKE-001", {"RunId": "other-run"})
        self.assertEqual(other.reconcile("run-b")["conflict"], 1)
        self.assertEqual(mismatch.action, "conflict")

    def test_conflict_can_be_retried_after_reconciliation_and_new_snapshot(self):
        self.harness.apply(fake_row(), "seed")
        original_write = self.store.write

        def once_conflict(customer_id, values, if_match, expected_prior):
            self.store.external_update(customer_id, {"SalesRep": "Synthetic editor"})
            self.store.write = original_write
            raise ConflictError("HTTP 412 If-Match conflict")

        self.store.write = once_conflict
        with self.assertRaises(ConflictError):
            self.harness.apply(fake_row(), "run-a")
        entry = self.harness.ledger[("fake-row-001", "run-a")]
        self.assertEqual(entry.action, "conflict")
        self.assertEqual(self.harness.apply(fake_row(), "run-a").action, "applied")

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

    def test_new_customer_rollback_removes_item_and_same_run_cannot_reapply(self):
        self.harness.apply(fake_row(), "run-a")
        self.harness.rollback("fake-row-001", "run-a")
        self.assertNotIn("FAKE-001", self.store.customers)
        with self.assertRaisesRegex(ValidationError, "ROLLED_BACK_REQUIRES_NEW_RUN_ID"):
            self.harness.apply(fake_row(), "run-a")

    def test_rollback_refuses_external_update_for_create_and_update(self):
        self.harness.apply(fake_row(), "run-a")
        self.store.external_update("FAKE-001", {"SalesRep": "Synthetic editor"})
        with self.assertRaisesRegex(ConflictError, "rollback target changed"):
            self.harness.rollback("fake-row-001", "run-a")

        self.harness.apply(fake_row(), "run-b")
        self.store.external_update("FAKE-001", {"SalesRep": "Another synthetic editor"})
        with self.assertRaisesRegex(ConflictError, "rollback target changed"):
            self.harness.rollback("fake-row-001", "run-b")

    def test_optional_choices_blank_or_invalid_and_date_validation(self):
        row = fake_row()
        row.update(CustomerType="", CustomerStatus=None, DedupState="", RegisteredOn="2024-02-29")
        normalized = self.harness.normalize(row)
        self.assertEqual(normalized.values["CustomerStatus"], None)
        row["CustomerType"] = "unknown"
        with self.assertRaisesRegex(ValidationError, "INVALID_CHOICE"):
            self.harness.normalize(row)
        row = fake_row()
        row["RegisteredOn"] = "2024-02-30"
        with self.assertRaisesRegex(ValidationError, "INVALID_DATE"):
            self.harness.normalize(row)

    def test_title_original_is_preserved_and_normalized_name_is_separate(self):
        row = fake_row(title="  Ｓｙｎｔｈｅｔｉｃ   EXAMPLE  ")
        normalized = self.harness.normalize(row)
        self.assertEqual(normalized.values["Title"], "Ｓｙｎｔｈｅｔｉｃ   EXAMPLE")
        self.assertEqual(normalized.values["NameNormalized"], "synthetic example")

    def test_duplicate_customer_id_quarantines_second_row_and_run_id_is_validated(self):
        report = self.harness.plan(
            [fake_row("row-one", "FAKE-100"), fake_row("row-two", "FAKE-100")], "run-a"
        )
        self.assertEqual(report["quarantined"][0]["error_code"], "DUPLICATE_CUSTOMER_ID")
        with self.assertRaisesRegex(ValidationError, "RUN_ID_REQUIRED"):
            self.harness.plan([fake_row()], "   ")
        with self.assertRaisesRegex(ValidationError, "RUN_ID_REQUIRED"):
            self.harness.apply(fake_row(), "   ")
        self.assertEqual(self.harness.ledger[("row-one", "run-a")].planned_action, "新規")

    def test_apply_sets_planned_action_from_actual_target(self):
        self.harness.apply(fake_row(), "run-a")
        entry = self.harness.apply(fake_row(), "run-b")
        self.assertEqual(entry.planned_action, "更新")

    def test_contact_mobile_field_is_rejected(self):
        row = fake_row()
        row["携帯"] = "fictional only"
        with self.assertRaisesRegex(ValidationError, "UNAPPROVED_CONTACT_FIELD"):
            self.harness.normalize(row)


if __name__ == "__main__":
    unittest.main(verbosity=2)
