"""Tests for the offline referential-integrity contract (stdlib only)."""
import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = Path(__file__).with_name("referential_integrity.py")
spec = importlib.util.spec_from_file_location("referential_integrity", MODULE_PATH)
ri = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = ri
spec.loader.exec_module(ri)

seed_spec = importlib.util.spec_from_file_location("gen_seed", ROOT / "tools" / "seed" / "gen_seed.py")
seed = importlib.util.module_from_spec(seed_spec)
seed_spec.loader.exec_module(seed)


def valid_data():
    return {
        "customers": [{"CustomerId": "C1001"}, {"CustomerId": "C1002"}],
        "properties": [{"PropertyId": "B0001", "Customer": "C1001", "CustomerCode": "C1001"}],
        "work_history": [{"WorkId": "W00001", "Customer": "C1001", "CustomerCode": "C1001", "Property": "B0001", "PropertyCode": "B0001"}],
        "after_cases": [{"AfterCaseId": "A00001", "Customer": "C1001", "CustomerCode": "C1001", "Property": "B0001", "PropertyCode": "B0001", "Work": "W00001", "WorkCode": "W00001"}],
    }


def codes(data):
    return {finding.code for finding in ri.find_integrity_issues(data)}


class IntegrityTests(unittest.TestCase):
    def test_existing_deterministic_seed_is_clean(self):
        self.assertEqual(ri.find_integrity_issues(seed.generate()), [])

    def test_valid_proposed_after_case_is_clean(self):
        self.assertEqual(ri.find_integrity_issues(valid_data()), [])

    def test_property_customer_orphan_is_detected(self):
        data = valid_data()
        data["properties"][0]["Customer"] = "C9999"
        self.assertIn("ORPHAN_PROPERTY_CUSTOMER_LOOKUP", codes(data))

    def test_lookup_and_mirror_mismatch_is_detected(self):
        data = valid_data()
        data["work_history"][0]["CustomerCode"] = "C1002"
        self.assertIn("MISMATCH_WORK_CUSTOMER_MIRROR", codes(data))

    def test_optional_property_pair_must_be_complete(self):
        data = valid_data()
        data["work_history"][0]["PropertyCode"] = ""
        self.assertIn("PARTIAL_WORK_PROPERTY_RELATION", codes(data))

    def test_work_property_must_belong_to_work_customer(self):
        data = valid_data()
        data["properties"].append({"PropertyId": "B0002", "Customer": "C1002", "CustomerCode": "C1002"})
        data["work_history"][0].update({"Property": "B0002", "PropertyCode": "B0002"})
        self.assertIn("CROSS_CUSTOMER_WORK_PROPERTY", codes(data))

    def test_after_customer_orphan_is_detected(self):
        data = valid_data()
        data["after_cases"][0].update({"Customer": "C9999", "CustomerCode": "C9999"})
        self.assertIn("ORPHAN_AFTER_CASE_CUSTOMER_LOOKUP", codes(data))
        self.assertIn("ORPHAN_AFTER_CASE_CUSTOMER_CODE", codes(data))

    def test_after_work_must_match_after_property(self):
        data = valid_data()
        data["properties"].append({"PropertyId": "B0002", "Customer": "C1001", "CustomerCode": "C1001"})
        data["after_cases"][0].update({"Property": "B0002", "PropertyCode": "B0002"})
        self.assertIn("MISMATCH_AFTER_WORK_PROPERTY", codes(data))

    def test_duplicate_ids_are_detected(self):
        data = valid_data()
        data["customers"].append({"CustomerId": "C1001"})
        self.assertIn("DUPLICATE_CUSTOMER_ID", codes(data))

    def test_customer_delete_is_blocked_by_every_child_kind(self):
        blockers = ri.delete_blockers(valid_data(), "customer", "C1001")
        self.assertEqual([(b.child_type, b.matched_by) for b in blockers], [
            ("after_case", "Customer"), ("after_case", "CustomerCode"),
            ("property", "Customer"), ("property", "CustomerCode"),
            ("work", "Customer"), ("work", "CustomerCode"),
        ])
        self.assertFalse(ri.can_delete(valid_data(), "customer", "C1001"))

    def test_mismatched_mirror_still_blocks_delete(self):
        data = valid_data()
        data["properties"][0]["CustomerCode"] = "C1002"
        blockers = ri.delete_blockers(data, "customer", "C1001")
        self.assertTrue(any(b.child_type == "property" and b.matched_by == "Customer" for b in blockers))

    def test_property_and_work_delete_are_blocked(self):
        data = valid_data()
        self.assertFalse(ri.can_delete(data, "property", "B0001"))
        self.assertFalse(ri.can_delete(data, "work", "W00001"))

    def test_customer_without_children_can_be_deleted(self):
        self.assertTrue(ri.can_delete(valid_data(), "customer", "C1002"))

    def test_checker_is_non_mutating(self):
        data = valid_data()
        before = copy.deepcopy(data)
        ri.find_integrity_issues(data)
        ri.delete_blockers(data, "customer", "C1001")
        self.assertEqual(data, before)

    def test_cli_reports_json_and_failure_for_orphan(self):
        data = valid_data()
        data["work_history"][0]["Property"] = "B9999"
        with tempfile.TemporaryDirectory() as tmp:
            input_path = Path(tmp) / "export.json"
            input_path.write_text(json.dumps(data), encoding="utf-8")
            result = subprocess.run([sys.executable, "-I", str(MODULE_PATH), "--input", str(input_path)], capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("ORPHAN_WORK_PROPERTY_LOOKUP", result.stdout)

    def test_cli_returns_one_for_unreadable_input(self):
        result = subprocess.run([sys.executable, "-I", str(MODULE_PATH), "--input", "missing-integrity-export.json"], capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot read --input", result.stderr)

    def test_missing_required_collection_is_a_finding(self):
        self.assertIn("INVALID_WORK_HISTORY_COLLECTION", codes({"customers": [], "properties": []}))


if __name__ == "__main__":
    unittest.main(verbosity=2)
