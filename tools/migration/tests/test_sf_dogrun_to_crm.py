#!/usr/bin/env python3
"""Tests for the Wellness/dog-run migration tool (synthetic data only)."""

import contextlib
import csv
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("sf_dogrun_to_crm", HERE / "sf_dogrun_to_crm.py")
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)
SCHEMA = m.load_schema()
SAMPLE = HERE / "tests" / "fixtures" / "sf_dogrun_export.csv"


def sample_rows():
    return m.read_input(SAMPLE)[1]


def call_cli(*args):
    stderr = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
        code = m.main(list(args))
    return code, stderr.getvalue()


class TestDogrunConversion(unittest.TestCase):
    def test_dry_run_customer_and_pet_mapping(self):
        outputs, report = m.convert(sample_rows(), SCHEMA)
        customers, pets = outputs["CustomersV1"], outputs["PetInfo"]
        self.assertEqual([row["CustomerId"] for row in customers], ["C0001", "C0002", "C0003"])
        self.assertEqual((customers[0]["SalesforceId"], customers[0]["BusinessDivision"], customers[0]["CustomerType"]),
                         ("NA01573", "ドッグラン", "個人"))
        self.assertEqual((customers[1]["Title"], customers[1]["CustomerType"]), ("テスト商事（架空）", "法人"))
        self.assertEqual([row["PetId"] for row in pets], ["PET-0001", "PET-0002", "PET-0003", "PET-0004"])
        self.assertEqual((pets[1]["CustomerCode"], pets[1]["PetName"], pets[1]["BirthDate"], pets[1]["MixedVaccinationDate"]),
                         ("C0001", "ハナ", "2021-03-04", "2026-05-02"))
        self.assertEqual(report["counts"]["skipped_not_wellness"], 1)

    def test_already_imported_is_skipped_and_construction_is_merged(self):
        existing = [
            {"Id": 7, "CustomerId": "C0042", "SalesforceId": "NA01575", "BusinessDivision": "建設"},
            {"Id": 8, "CustomerId": "C0050", "SalesforceId": "NA01574", "BusinessDivision": "ドッグラン"},
        ]
        outputs, report = m.convert(sample_rows(), SCHEMA, existing)
        self.assertEqual([row["SalesforceId"] for row in outputs["CustomersV1"]], ["NA01573"])
        self.assertEqual((report["updates"][0]["CustomerId"], report["updates"][0]["BusinessDivision"], report["updates"][0]["Id"]),
                         ("C0042", "建設・ドッグラン", 7))
        self.assertEqual([row["CustomerCode"] for row in outputs["PetInfo"]], ["C0051", "C0051", "C0042"])
        self.assertEqual(report["counts"]["skipped_existing"], 1)

    def test_compact_pet_info_and_invalid_dates(self):
        row = {"SalesforceId": "NA01999", "CustomerType": "W", "Account.Name": "形式確認（架空）",
               "Account.IsPersonAccount": "true",
               "PetInfo": "ルナ|小型犬|トイプードル|メス|2020/2/3|bad|2026-04-04"}
        outputs, report = m.convert([row], SCHEMA)
        pet = outputs["PetInfo"][0]
        self.assertEqual((pet["PetName"], pet["BreedCategory"], pet["BirthDate"], pet["RabiesVaccinationDate"]),
                         ("ルナ", "小型犬", "2020-02-03", ""))
        self.assertIn("INVALID_DATE", [issue["code"] for issue in report["issues"]])

    def test_only_wellness_rows_are_accepted(self):
        row = {"SalesforceId": "NA01998", "Account.Name": "種別なし（架空）", "Account.Type": "Individual"}
        outputs, report = m.convert([row], SCHEMA)
        self.assertEqual((outputs["CustomersV1"], outputs["PetInfo"]), ([], []))
        self.assertEqual(report["counts"]["skipped_not_wellness"], 1)

    def test_dry_run_writes_schema_ordered_csvs(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(call_cli("--input", str(SAMPLE), "--out-dir", directory)[0], 0)
            with open(Path(directory) / m.OUT_PETS, encoding="utf-8", newline="") as handle:
                self.assertEqual(next(csv.reader(handle)), SCHEMA["PetInfo"]["columns"])
            self.assertTrue((Path(directory) / m.OUT_REPORT).exists())


class TestApply(unittest.TestCase):
    def test_apply_creates_and_updates_expected_lists(self):
        class FakeClient:
            def __init__(self):
                self.calls = []
            def create(self, list_name, item):
                self.calls.append(("create", list_name, item["Title"]))
                return {"Id": 11} if list_name == "CustomersV1" else {}
            def update(self, list_name, item_id, item):
                self.calls.append(("update", list_name, item_id, item["BusinessDivision"]))

        existing = [{"Id": 7, "CustomerId": "C0042", "SalesforceId": "NA01575", "BusinessDivision": "建設"}]
        outputs, report = m.convert(sample_rows(), SCHEMA, existing)
        fake = FakeClient()
        m.apply(fake, outputs, report)
        self.assertIn(("update", "CustomersV1", 7, "建設・ドッグラン"), fake.calls)
        self.assertEqual(sum(1 for call in fake.calls if call[:2] == ("create", "PetInfo")), 4)


if __name__ == "__main__":
    unittest.main()
