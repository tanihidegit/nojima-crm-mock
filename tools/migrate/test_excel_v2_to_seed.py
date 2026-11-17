"""Synthetic-only tests for the offline Excel-v2 CSV transform."""
import csv
import importlib.util
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"
SCHEMA = ROOT / "provisioning" / "schema" / "lists.json"
spec = importlib.util.spec_from_file_location("excel_v2_to_seed", HERE / "excel_v2_to_seed.py")
migrate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migrate)


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.input_dir = self.root / "synthetic-fixtures"
        shutil.copytree(FIXTURES, self.input_dir)
        self.out = self.root / "out"
        self.config = self.input_dir / "migration_config.json"

    def tearDown(self):
        self.tmp.cleanup()

    def rows(self, filename):
        path = self.input_dir / filename
        with path.open(encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh)), list(csv.DictReader(path.open(encoding="utf-8-sig", newline="")).fieldnames or [])

    def rewrite(self, filename, row_index, column, value):
        path = self.input_dir / filename
        with path.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            fields = reader.fieldnames
            rows = list(reader)
        rows[row_index][column] = value
        with path.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)

    def run_main(self, *extra):
        output = io.StringIO()
        with redirect_stdout(output):
            rc = migrate.main(["--input-dir", str(self.input_dir), "--config", str(self.config),
                               "--schema", str(SCHEMA), "--out", str(self.out),
                               "--i-confirm-synthetic", *extra])
        return rc, output.getvalue()

    def test_transform_is_deterministic_and_dq_valid(self):
        first, counts = migrate.transform(self.input_dir, self.config, SCHEMA)
        second, _ = migrate.transform(self.input_dir, self.config, SCHEMA)
        self.assertEqual(first, second)
        self.assertEqual({"CustomersV1": 2, "Properties": 2, "WorkHistory": 2}, counts)
        rc, report = self.run_main()
        self.assertEqual(0, rc)
        self.assertIn("migration: PASS lists=3 rows=6", report)
        output_counts = migrate.validate_output(SCHEMA, self.out)
        self.assertEqual({"CustomersV1": 2, "Properties": 2, "WorkHistory": 2}, output_counts)

    def test_unknown_choice_requires_po_decision_and_never_echoes_value(self):
        sentinel = "UNMAPPED-SYNTHETIC-VALUE"
        self.rewrite("contracts_v2.csv", 0, "WorkStatus", sentinel)
        rc, report = self.run_main()
        self.assertEqual(1, rc)
        self.assertIn("NEEDS_PO_DECISION", report)
        self.assertNotIn(sentinel, report)

    def test_dangling_customer_and_duplicate_ids_fail_closed(self):
        self.rewrite("properties_v2.csv", 0, "CustomerId", "C9999")
        rc, report = self.run_main()
        self.assertEqual(1, rc)
        self.assertIn("DANGLING_CUSTOMER", report)
        self.assertFalse(self.out.exists())
        self.rewrite("properties_v2.csv", 0, "CustomerId", "C9001")
        self.rewrite("customers_v2.csv", 1, "CustomerId", "C9001")
        rc, report = self.run_main()
        self.assertEqual(1, rc)
        self.assertIn("DUPLICATE_ID", report)

    def test_full_width_identifier_is_refused(self):
        self.rewrite("customers_v2.csv", 0, "CustomerId", "Ｃ9001")
        rc, report = self.run_main()
        self.assertEqual(1, rc)
        self.assertIn("IDENTIFIER_INVALID_OR_WIDTH", report)
        self.assertNotIn("Ｃ9001", report)

    def test_missing_provisional_key_path_requires_po_decision(self):
        config = json.loads(self.config.read_text(encoding="utf-8"))
        del config["contract_customer_property_key_path"]
        self.config.write_text(json.dumps(config), encoding="utf-8")
        rc, report = self.run_main()
        self.assertEqual(1, rc)
        self.assertIn("NEEDS_PO_DECISION", report)

    def test_external_input_requires_synthetic_confirmation(self):
        external = self.root / "external"
        shutil.copytree(self.input_dir, external)
        output = io.StringIO()
        with redirect_stdout(output):
            rc = migrate.main(["--input-dir", str(external), "--config", str(external / "migration_config.json"),
                               "--schema", str(SCHEMA), "--out", str(self.out)])
        self.assertEqual(1, rc)
        self.assertIn("SYNTHETIC_CONFIRMATION_REQUIRED", output.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
