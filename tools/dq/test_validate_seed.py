"""Abnormal synthetic fixtures for the read-only seed DQ gate."""
import csv
import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "provisioning" / "sample"
SCHEMA = ROOT / "provisioning" / "schema" / "lists.json"
spec = importlib.util.spec_from_file_location("validate_seed", Path(__file__).with_name("validate_seed.py"))
dq = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dq)


class SeedDqTests(unittest.TestCase):
    def fixture(self):
        tmp = tempfile.TemporaryDirectory()
        target = Path(tmp.name) / "sample"
        shutil.copytree(SAMPLE, target)
        self.addCleanup(tmp.cleanup)
        return target

    @staticmethod
    def change(path, row_number, column, value):
        with path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
            names = list(rows[0])
        rows[row_number][column] = value
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=names, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)

    def codes(self, sample):
        findings, _ = dq.validate(SCHEMA, sample)
        return {finding.code for finding in findings}

    def test_committed_synthetic_sample_passes(self):
        self.assertEqual(self.codes(SAMPLE), set())

    def test_duplicate_and_choice_fixture(self):
        sample = self.fixture()
        self.change(sample / "customers.csv", 1, "CustomerId", "C1001")
        self.change(sample / "customers.csv", 0, "CustomerStatus", "invalid-choice")
        codes = self.codes(sample)
        self.assertIn("DUPLICATE_ID", codes)
        self.assertIn("CHOICE_INVALID", codes)

    def test_type_and_customer_reference_fixture(self):
        sample = self.fixture()
        self.change(sample / "properties.csv", 0, "BuiltYear", "not-a-number")
        self.change(sample / "properties.csv", 0, "Customer", "C9999")
        codes = self.codes(sample)
        self.assertIn("TYPE_INVALID", codes)
        self.assertIn("CUSTOMER_LOOKUP_INVALID", codes)

    def test_property_reference_and_width_fixture(self):
        sample = self.fixture()
        self.change(sample / "work_history.csv", 0, "Property", "B9999")
        self.change(sample / "work_history.csv", 0, "CustomerCode", "Ｃ1001")
        codes = self.codes(sample)
        self.assertIn("PROPERTY_LOOKUP_INVALID", codes)
        self.assertIn("IDENTIFIER_WIDTH_INVALID", codes)

    def test_personal_data_pattern_fixture_never_echoes_value(self):
        sample = self.fixture()
        self.change(sample / "customers.csv", 0, "SalesRep", "090-0000-0000")
        findings, _ = dq.validate(SCHEMA, sample)
        self.assertIn("POSSIBLE_PERSONAL_DATA", {finding.code for finding in findings})
        # The report has only IDs/rule metadata, never the injected phone number.
        from io import StringIO
        from contextlib import redirect_stdout
        output = StringIO()
        with redirect_stdout(output):
            dq.print_report(findings, {"CustomersV1": 1})
        self.assertNotIn("090-0000-0000", output.getvalue())

    def test_after_service_orphan_work_and_choice_fixture(self):
        sample = self.fixture()
        self.change(sample / "after_service.csv", 0, "RelatedWorkCode", "W99999")
        self.change(sample / "after_service.csv", 1, "Status", "無効ステータス")
        codes = self.codes(sample)
        self.assertIn("WORK_LOOKUP_INVALID", codes)
        self.assertIn("CHOICE_INVALID", codes)


if __name__ == "__main__":
    unittest.main(verbosity=2)
