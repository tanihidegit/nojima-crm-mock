"""Offline unit tests for tools/migration/sync_internal_staff_from_salesrep.py."""
from __future__ import annotations

import contextlib
import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "migration"))
import sync_internal_staff_from_salesrep as sync_mod  # noqa: E402


class FakeSharePointStaffClient:
    def __init__(self, customers=None, staff=None):
        self.customers = list(customers or [])
        self.staff = list(staff or [])
        self.created = []
        self._next_id = 100

    def list_items(self, internal_name, fields, page_size=5000):
        if internal_name == "CustomersV1":
            return list(self.customers)
        if internal_name == "InternalStaffMaster":
            return list(self.staff)
        raise AssertionError(f"unexpected list: {internal_name}")

    def create_staff(self, item):
        self._next_id += 1
        rec = dict(item, Id=self._next_id)
        self.staff.append(rec)
        self.created.append(rec)
        return {"Id": self._next_id}


class SyncInternalStaffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema_info = sync_mod.load_internal_staff_schema()

    def test_schema_validation_confirms_no_schema_change_needed(self):
        self.assertIn("営業担当", self.schema_info["role_choices"])
        self.assertEqual("社内担当者マスタ", self.schema_info["staff_list_title"])

    def test_prefix_extraction_and_matching_cover_notation_mismatches(self):
        self.assertEqual("山田", sync_mod.extract_salesrep_prefix("山田 太郎"))
        self.assertEqual("山田", sync_mod.extract_salesrep_prefix("山田　太郎"))
        self.assertEqual("山田", sync_mod.extract_salesrep_prefix("  山田　太郎 "))
        self.assertEqual("坂下", sync_mod.extract_salesrep_prefix("坂下"))
        self.assertEqual("", sync_mod.extract_salesrep_prefix("  　 "))

        self.assertTrue(sync_mod.matches_salesrep("山田", "山田 太郎"))
        self.assertTrue(sync_mod.matches_salesrep("山田 太郎", "山田 太郎"))
        self.assertTrue(sync_mod.matches_salesrep("山田", "山田　太郎"))
        self.assertFalse(sync_mod.matches_salesrep("佐藤", "山田 太郎"))
        self.assertFalse(sync_mod.matches_salesrep("", "山田 太郎"))

    def test_plan_covers_fullname_to_surname_and_flags_unregistered_sorted_by_count(self):
        customers = (
            [{"SalesRep": "山田"} for _ in range(10)]
            + [{"SalesRep": "佐藤"} for _ in range(5)]
            + [{"SalesRep": "坂下"} for _ in range(131)]
            + [{"SalesRep": "村井"} for _ in range(70)]
            + [{"SalesRep": "板澤"} for _ in range(53)]
            + [{"SalesRep": "村椿"} for _ in range(33)]
            + [{"SalesRep": "水上"} for _ in range(33)]
            + [{"SalesRep": ""}]
        )
        existing_staff = [
            {"Title": "山田 太郎（検証）", "Roles": ["営業担当"], "IsActive": True, "SortOrder": 10},
            {"Title": "佐藤　花子（検証）", "Roles": {"results": ["物件所有者", "営業担当"]}, "IsActive": True, "SortOrder": 20},
        ]

        planned, report = sync_mod.plan_staff_sync(customers, existing_staff, self.schema_info, run_id="TEST-001")
        self.assertFalse(report["schema_change_required"])
        self.assertEqual(2, report["counts"]["covered_distinct_salesrep"])
        self.assertEqual(15, report["counts"]["covered_customer_rows"])
        self.assertEqual(1, report["counts"]["blank_salesrep_rows"])
        self.assertEqual(5, report["counts"]["unregistered_distinct_salesrep"])
        self.assertEqual(320, report["counts"]["unregistered_customer_rows"])

        # Planned additions sorted by count descending, then name ascending
        self.assertEqual(
            [("坂下", 131, 30), ("村井", 70, 40), ("板澤", 53, 50), ("村椿", 33, 60), ("水上", 33, 70)],
            [(p["Title"], p["CustomerCount"], p["SortOrder"]) for p in planned],
        )
        for p in planned:
            self.assertEqual(["営業担当"], p["Roles"])
            self.assertTrue(p["IsActive"])
            self.assertIn("TEST-001", p["Notes"])

    def test_inactive_staff_is_warned_and_not_auto_duplicated(self):
        customers = [{"SalesRep": "高橋"}, {"SalesRep": "高橋"}]
        existing_staff = [
            {"Title": "高橋 一郎（検証）", "Roles": ["営業担当"], "IsActive": False, "SortOrder": 10},
        ]
        planned, report = sync_mod.plan_staff_sync(customers, existing_staff, self.schema_info)
        self.assertEqual([], planned)
        self.assertEqual(1, report["counts"]["inactive_only_distinct_salesrep"])
        self.assertEqual("MATCHED_INACTIVE_STAFF_ONLY", report["warnings"][0]["code"])

    def test_mapping_csv_supports_fullname_roles_and_skip(self):
        customers = [
            {"SalesRep": "坂下"},
            {"SalesRep": "坂下"},
            {"SalesRep": "部長"},
        ]
        mapping = [
            {
                "SalesRep": "坂下",
                "Title": "坂下 太郎（検証）",
                "Roles": "物件所有者;営業担当",
                "IsActive": "true",
                "SortOrder": "110",
                "Notes": "正式名で補完",
                "Action": "",
            },
            {
                "SalesRep": "部長",
                "Title": "",
                "Roles": "",
                "IsActive": "",
                "SortOrder": "",
                "Notes": "役職ラベルのため見送り",
                "Action": "skip",
            },
        ]
        planned, report = sync_mod.plan_staff_sync(customers, [], self.schema_info, mapping_rows=mapping)
        self.assertEqual(1, len(planned))
        self.assertEqual("坂下 太郎（検証）", planned[0]["Title"])
        self.assertEqual(["物件所有者", "営業担当"], planned[0]["Roles"])
        self.assertEqual(110, planned[0]["SortOrder"])
        self.assertEqual(1, report["counts"]["skipped_by_mapping"])

    def test_mapping_prefix_mismatch_fails_closed(self):
        customers = [{"SalesRep": "坂下"}]
        bad_mapping = [{"SalesRep": "坂下", "Title": "酒下 太郎（検証）"}]
        with self.assertRaises(sync_mod.StaffSyncError) as ctx:
            sync_mod.plan_staff_sync(customers, [], self.schema_info, mapping_rows=bad_mapping)
        self.assertEqual("MAPPING_PREFIX_MISMATCH", ctx.exception.code)

    def test_invalid_role_in_mapping_fails_closed(self):
        customers = [{"SalesRep": "坂下"}]
        bad_mapping = [{"SalesRep": "坂下", "Title": "坂下 太郎（検証）", "Roles": "存在しない役割"}]
        with self.assertRaises(sync_mod.StaffSyncError) as ctx:
            sync_mod.plan_staff_sync(customers, [], self.schema_info, mapping_rows=bad_mapping)
        self.assertEqual("INVALID_ROLE_CHOICE", ctx.exception.code)

    def test_prefix_collision_detection_reports_same_surname_and_shadow(self):
        existing_staff = [
            {"Title": "佐藤 太郎（検証）", "Roles": ["営業担当"], "IsActive": True, "SortOrder": 10},
            {"Title": "佐藤 花子（検証）", "Roles": ["営業担当"], "IsActive": True, "SortOrder": 20},
            {"Title": "林 健太（検証）", "Roles": ["営業担当"], "IsActive": True, "SortOrder": 30},
            {"Title": "林田 美咲（検証）", "Roles": ["営業担当"], "IsActive": True, "SortOrder": 40},
        ]
        _, report = sync_mod.plan_staff_sync([{"SalesRep": "佐藤"}], existing_staff, self.schema_info)
        types = {c["type"] for c in report["prefix_collisions"]}
        self.assertEqual({"SAME_PREFIX", "PREFIX_SHADOW"}, types)
        self.assertEqual("MULTIPLE_ACTIVE_STAFF_MATCH", report["warnings"][0]["code"])

    def test_apply_plan_is_create_only_and_idempotent(self):
        client = FakeSharePointStaffClient(
            staff=[{"Id": 1, "Title": "坂下"}],
        )
        planned = [
            {"Title": "坂下", "Roles": ["営業担当"], "IsActive": True, "SortOrder": 10, "Notes": "n1"},
            {"Title": "村井", "Roles": ["営業担当"], "IsActive": True, "SortOrder": 20, "Notes": "n2"},
        ]
        first = sync_mod.apply_plan(client, planned)
        self.assertEqual(1, first["created_count"])
        self.assertEqual(1, first["skipped_existing_count"])
        self.assertEqual(["坂下"], first["skipped_existing"])
        self.assertEqual(["村井"], [c["Title"] for c in first["created"]])

        # Second run is a complete no-op
        second = sync_mod.apply_plan(client, planned)
        self.assertEqual(0, second["created_count"])
        self.assertEqual(2, second["skipped_existing_count"])

    def test_sharepoint_client_sandbox_guard_and_scope_checks(self):
        with self.assertRaises(sync_mod.StaffSyncError) as ctx:
            sync_mod.SharePointStaffClient("https://nojimak.sharepoint.com/sites/production", "tok")
        self.assertEqual("SITE_URL_NOT_SANDBOX", ctx.exception.code)

        with self.assertRaises(sync_mod.StaffSyncError) as ctx:
            sync_mod.SharePointStaffClient(sync_mod.ALLOWED_SANDBOX_URL, "")
        self.assertEqual("ACCESS_TOKEN_MISSING", ctx.exception.code)

        client = sync_mod.SharePointStaffClient(sync_mod.ALLOWED_SANDBOX_URL, "dummy-token")
        with self.assertRaises(sync_mod.StaffSyncError) as ctx:
            client._resolve_url("https://evil.example.com/steal")
        self.assertEqual("SHAREPOINT_NEXT_LINK_OUT_OF_SCOPE", ctx.exception.code)

    def test_cli_dry_run_writes_csv_and_json_and_blocks_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            cust_csv = base / "customers.csv"
            staff_csv = base / "staff.csv"
            out_dir = base / "out"
            cust_csv.write_text("CustomerId,SalesRep\nC1001,山田\nC1002,坂下\nC1003,坂下\n", encoding="utf-8-sig")
            staff_csv.write_text("Title,Roles,IsActive,SortOrder\n山田 太郎（検証）,営業担当,true,10\n", encoding="utf-8-sig")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = sync_mod.main([
                    "--customers-csv", str(cust_csv),
                    "--staff-csv", str(staff_csv),
                    "--out-dir", str(out_dir),
                    "--run-id", "CLI-TEST-01",
                    "--json",
                ])
            self.assertEqual(0, rc)
            rep = json.loads(buf.getvalue())
            self.assertEqual("dry-run", rep["mode"])
            self.assertEqual(1, rep["counts"]["planned_additions"])
            self.assertEqual("坂下", rep["planned_additions"][0]["Title"])

            plan_csv = out_dir / sync_mod.OUT_PLAN_CSV
            self.assertTrue(plan_csv.is_file())
            with plan_csv.open(encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(1, len(rows))
            self.assertEqual("坂下", rows[0]["Title"])
            self.assertEqual("営業担当", rows[0]["Roles"])

            with self.assertRaises(sync_mod.StaffSyncError) as ctx:
                sync_mod.write_plan_outputs(out_dir, rep["planned_additions"], rep, overwrite=False)
            self.assertEqual("OUTPUT_EXISTS", ctx.exception.code)


if __name__ == "__main__":
    unittest.main()
