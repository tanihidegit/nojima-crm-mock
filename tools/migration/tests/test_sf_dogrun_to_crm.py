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

    def test_japanese_sf_template_and_nw_fallback_matching(self):
        existing = [
            {"Id": 101, "CustomerId": "C1001", "Title": "テスト　太郎", "SalesforceId": "", "BusinessDivision": ""},
            {"Id": 102, "CustomerId": "C1002", "Title": "仮顧客（架空）", "SalesforceId": "", "BusinessDivision": ""},
        ]
        rows = [
            {
                "外部ID（取引先/個人取引先）": "NA01901",
                "個人取引先: 顧客分類": "NW",
                "取引先名": "テスト 太郎",
                "個人取引先: メール": "test@example.invalid",
                "ペット情報": (
                    "＜ペット①＞\n名前：モモちゃん\n生年月日：2023.4.5\n性別：女の子\n"
                    "犬種：トイプードル｜犬種の種別：小型犬\n"
                    "狂犬病ワクチン接種日：2026/4/1\n混合ワクチンの接種日：2026.5.2\n\n"
                    "＜ペット②＞\n名前：クロくん\n性：男\n犬種の種別ダックス：小型犬\n"
                    "狂犬病ワクチン接種日：2026年4月10日\n混合ワクチンの接種日：2026/5/12\n"
                    "※次回確認"
                ),
            },
            {
                "外部ID（取引先/個人取引先）": "NA01902",
                "個人取引先: 顧客分類": "W",
                "取引先名": "仮顧客（架空）",
                "ペット情報": "＜ペット①＞\n名前：\n生年月日：\n性別：\n犬種：｜犬種の種別：\n狂犬病ワクチン接種日：\n混合ワクチンの接種日：",
            },
        ]
        outputs, report = m.convert(rows, SCHEMA, existing)
        self.assertEqual(outputs["CustomersV1"], [])
        self.assertEqual(len(report["updates"]), 2)
        self.assertEqual(report["updates"][0]["BusinessDivision"], "建設・ドッグラン")
        self.assertEqual(report["updates"][0]["SalesforceId"], "NA01901")
        self.assertEqual(report["updates"][0]["Email"], "test@example.invalid")
        self.assertEqual(report["updates"][1]["BusinessDivision"], "ドッグラン")
        pets = outputs["PetInfo"]
        self.assertEqual(len(pets), 2)
        self.assertEqual((pets[0]["PetName"], pets[0]["Gender"], pets[0]["BreedCategory"], pets[0]["BreedName"],
                          pets[0]["BirthDate"], pets[0]["RabiesVaccinationDate"], pets[0]["MixedVaccinationDate"]),
                         ("モモちゃん", "メス", "小型犬", "トイプードル", "2023-04-05", "2026-04-01", "2026-05-02"))
        self.assertEqual((pets[1]["PetName"], pets[1]["Gender"], pets[1]["BreedCategory"], pets[1]["BreedName"],
                          pets[1]["RabiesVaccinationDate"], pets[1]["MixedVaccinationDate"], pets[1]["Notes"]),
                         ("クロくん", "オス", "小型犬", "ダックス", "2026-04-10", "2026-05-12", "※次回確認"))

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
                self.payloads = []
            def create(self, list_name, item):
                self.calls.append(("create", list_name, item["Title"]))
                self.payloads.append((list_name, item))
                return {"Id": 11} if list_name == "CustomersV1" else {}
            def update(self, list_name, item_id, item):
                self.calls.append(("update", list_name, item_id, item["BusinessDivision"]))

        existing = [{"Id": 7, "CustomerId": "C0042", "SalesforceId": "NA01575", "BusinessDivision": "建設"}]
        outputs, report = m.convert(sample_rows(), SCHEMA, existing)
        fake = FakeClient()
        m.apply(fake, outputs, report)
        self.assertIn(("update", "CustomersV1", 7, "建設・ドッグラン"), fake.calls)
        self.assertEqual(sum(1 for call in fake.calls if call[:2] == ("create", "PetInfo")), 4)
        for _, payload in fake.payloads:
            self.assertTrue(all(val not in ("", None) for val in payload.values()))

    def test_sharepoint_client_list_titles_pagination_and_patch_headers(self):
        site = "https://example.sharepoint.com/sites/sandbox"
        client = m.SharePointClient(site, "fake-token")
        self.assertEqual(client.list_titles["CustomersV1"], "顧客V1")
        self.assertEqual(client.list_titles["PetInfo"], "ペット情報")

        requests_seen = []
        pages = [
            {"value": [{"Id": 1}], "odata.nextLink": f"{site}/_api/web/lists/page2"},
            {"value": [{"Id": 2}]},
        ]

        def fake_request(method, url, data=None, extra_headers=None):
            requests_seen.append((method, url, data, extra_headers))
            if method == "GET":
                return pages.pop(0)
            return {}

        client._request = fake_request
        items = client.list_items("CustomersV1", ["Id", "CustomerId"])
        self.assertEqual(items, [{"Id": 1}, {"Id": 2}])
        self.assertIn("$top=5000", requests_seen[0][1])
        self.assertEqual(requests_seen[1][1], f"{site}/_api/web/lists/page2")

        client.create("CustomersV1", {"Title": "テスト", "Email": "", "RegisteredOn": None})
        self.assertEqual(requests_seen[-1][2], {"Title": "テスト"})

        client.update("CustomersV1", 7, {"BusinessDivision": "建設・ドッグラン", "Notes": ""})
        self.assertEqual(requests_seen[-1][0], "PATCH")
        self.assertEqual(requests_seen[-1][2], {"BusinessDivision": "建設・ドッグラン"})
        self.assertEqual(requests_seen[-1][3], {"IF-MATCH": "*"})

        with self.assertRaises(m.MigrationError):
            client._resolve_url("https://other.example.com/_api/web/lists")


if __name__ == "__main__":
    unittest.main()
