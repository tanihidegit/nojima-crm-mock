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

    def set_csv_encoding(self, encoding):
        for filename in ("customers_v2.csv", "properties_v2.csv", "contracts_v2.csv"):
            path = self.input_dir / filename
            with path.open(encoding="utf-8-sig", newline="") as fh:
                reader = csv.DictReader(fh)
                fields, rows = reader.fieldnames, list(reader)
            if filename == "customers_v2.csv":
                rows[0]["CustomerName"] = "合成顧客"
            with path.open("w", encoding=encoding, newline="") as fh:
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

    def test_work_status_mapping_survives_new_first_lane(self):
        for source, expected in (("PLANNED", "図面確定"), ("IN_PROGRESS", "着工"), ("COMPLETED", "引き渡し")):
            with self.subTest(source=source):
                self.rewrite("contracts_v2.csv", 1, "WorkStatus", source)
                data, _ = migrate.transform(self.input_dir, self.config, SCHEMA)
                self.assertEqual(data["WorkHistory"][1]["WorkStatus"], expected)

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

    def test_contract_customer_must_own_referenced_property(self):
        self.rewrite("contracts_v2.csv", 0, "CustomerId", "C9002")
        rc, report = self.run_main()
        self.assertEqual(1, rc)
        self.assertIn("DANGLING_CUSTOMER", report)
        self.assertFalse(self.out.exists())

    def test_excel_csv_encodings_are_strict_and_supported(self):
        for encoding in ("utf-8", "utf-8-sig", "cp932"):
            with self.subTest(encoding=encoding):
                shutil.rmtree(self.input_dir)
                shutil.copytree(FIXTURES, self.input_dir)
                self.config = self.input_dir / "migration_config.json"
                self.set_csv_encoding(encoding)
                self.out = self.root / ("out-" + encoding)
                rc, report = self.run_main("--encoding", encoding)
                self.assertEqual(0, rc, report)
                self.assertTrue((self.out / "customers.csv").is_file())
        shutil.rmtree(self.input_dir)
        shutil.copytree(FIXTURES, self.input_dir)
        self.config = self.input_dir / "migration_config.json"
        self.set_csv_encoding("cp932")
        self.out = self.root / "out-auto-cp932"
        rc, report = self.run_main("--encoding", "auto")
        self.assertEqual(0, rc, report)

    def test_undecodable_input_fails_without_echoing_bytes(self):
        self.set_csv_encoding("cp932")
        sentinel = b"\x81"
        (self.input_dir / "customers_v2.csv").write_bytes(sentinel)
        rc, report = self.run_main("--encoding", "cp932")
        self.assertEqual(1, rc)
        self.assertIn("INPUT_UNREADABLE", report)
        self.assertNotIn("81", report)
        self.assertFalse(self.out.exists())

    def test_dq_failure_never_commits_output_or_stage(self):
        self.rewrite("properties_v2.csv", 0, "BuiltYear", "not-a-year")
        rc, report = self.run_main()
        self.assertEqual(1, rc)
        self.assertIn("DQ_TYPE_INVALID", report)
        self.assertFalse(self.out.exists())
        self.assertEqual([], list(self.root.glob(".excel-v2-*")))

    def test_existing_output_is_never_overwritten(self):
        self.out.mkdir()
        marker = self.out / "preserve.txt"
        marker.write_text("synthetic", encoding="utf-8")
        rc, report = self.run_main()
        self.assertEqual(1, rc)
        self.assertIn("OUTPUT_EXISTS", report)
        self.assertEqual("synthetic", marker.read_text(encoding="utf-8"))

    def test_synthetic_guard_and_dq_gate_are_mutation_resistant(self):
        source = (HERE / "excel_v2_to_seed.py").read_text(encoding="utf-8")
        self.assertLess(source.index("if not _allowed_input"), source.index("rows, counts = transform"))
        self.assertLess(source.index("validated = validate_output"), source.index("os.replace(stage, output_dir)"))

        def load_mutant(name, text):
            path = self.root / (name + ".py")
            path.write_text(text, encoding="utf-8")
            mutant_spec = importlib.util.spec_from_file_location(name, path)
            mutant = importlib.util.module_from_spec(mutant_spec)
            mutant_spec.loader.exec_module(mutant)
            mutant.ROOT, mutant.FIXTURES = ROOT, FIXTURES
            return mutant

        external = self.root / "external"
        shutil.copytree(self.input_dir, external)
        output = io.StringIO()
        with redirect_stdout(output):
            rc = migrate.main(["--input-dir", str(external), "--config", str(external / "migration_config.json"),
                               "--schema", str(SCHEMA), "--out", str(self.root / "guarded-out")])
        self.assertEqual(1, rc)
        self.assertIn("SYNTHETIC_CONFIRMATION_REQUIRED", output.getvalue())

        guard_mutant = load_mutant("guard_mutant", source.replace(
            '        if not _allowed_input(args.input_dir, args.i_confirm_synthetic):\n'
            '            raise MigrationError("SYNTHETIC_CONFIRMATION_REQUIRED")\n', ""))
        with redirect_stdout(io.StringIO()):
            mutant_rc = guard_mutant.main(["--input-dir", str(external),
                                           "--config", str(external / "migration_config.json"),
                                           "--schema", str(SCHEMA), "--out", str(self.root / "mutant-guard-out")])
        self.assertEqual(0, mutant_rc, "deleting the synthetic guard must change the result")

        bad = self.root / "dq-bad"
        shutil.copytree(self.input_dir, bad)
        self.input_dir = bad
        self.config = bad / "migration_config.json"
        self.out = self.root / "dq-bad-out"
        self.rewrite("properties_v2.csv", 0, "BuiltYear", "not-a-year")
        rc, report = self.run_main()
        self.assertEqual(1, rc)
        self.assertIn("DQ_TYPE_INVALID", report)
        self.assertFalse(self.out.exists())

        dq_mutant = load_mutant("dq_mutant", source.replace(
            "        validated = validate_output(schema_path, stage)\n",
            "        validated = {name: len(rows[name]) for name in OUTPUTS}\n"))
        with redirect_stdout(io.StringIO()):
            mutant_rc = dq_mutant.main(["--input-dir", str(bad), "--config", str(self.config),
                                        "--schema", str(SCHEMA), "--out", str(self.root / "mutant-dq-out"),
                                        "--i-confirm-synthetic"])
        self.assertEqual(0, mutant_rc, "deleting the DQ gate must change the result")
        self.assertTrue((self.root / "mutant-dq-out" / "properties.csv").is_file())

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
