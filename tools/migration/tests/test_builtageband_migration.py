"""Offline unit tests for tools/migration/builtageband_migration.py."""
from __future__ import annotations

import contextlib
import csv
import io
import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "migration"))
sys.path.insert(0, str(ROOT / "tools" / "powerapps"))
import builtageband_migration as mig  # noqa: E402
import built_age_band_sync as sync_ref  # noqa: E402


class FakeSharePointPropertyClient:
    """In-memory fake SharePoint Properties client for deterministic apply tests."""

    def __init__(self, items=None, fail_412_ids=None, live_overrides=None):
        self.items = {int(it["Id"]): dict(it) for it in (items or [])}
        self.fail_412_ids = set(fail_412_ids or [])
        self.live_overrides = dict(live_overrides or {})
        self.patches = []
        self.reread_ids = []

    def list_properties(self, page_size=5000):
        return [dict(v) for _, v in sorted(self.items.items())]

    def get_property(self, item_id):
        self.reread_ids.append(item_id)
        if item_id in self.live_overrides:
            return dict(self.live_overrides[item_id])
        return dict(self.items[item_id])

    def patch_built_age_band(self, item_id, target_band, etag):
        if target_band not in mig.AUTO_DERIVED_BANDS:
            raise mig.MigrationError("INVALID_TARGET_BAND", target_band)
        if not etag:
            raise mig.MigrationError("ETAG_REQUIRED", str(item_id))
        if item_id in self.fail_412_ids:
            return 412
        self.patches.append((item_id, target_band, etag))
        self.items[item_id]["BuiltAgeBand"] = target_band
        self.items[item_id]["odata.etag"] = f'"{int(item_id) + 1000}"'
        return 204


class BuiltAgeBandMigrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema_info = mig.load_properties_schema()

    def test_schema_validation_reads_lists_json_ssot(self):
        self.assertEqual("Properties", self.schema_info["list_internal_name"])
        self.assertEqual("物件", self.schema_info["list_title"])
        self.assertEqual(list(mig.SSOT_ALL_BANDS), self.schema_info["choices"])
        self.assertEqual(8, len(self.schema_info["choices"]))
        self.assertEqual(
            ["1ヶ月点検", "1年点検", "2年点検", "10年点検", "20年点検", "20年以上", "未実施", "要望なし"],
            self.schema_info["choices"],
        )

        with tempfile.TemporaryDirectory() as td:
            bad_schema = Path(td) / "lists.json"
            bad_schema.write_text(json.dumps({
                "lists": [{
                    "name": "物件",
                    "internalName": "Properties",
                    "fields": [
                        {"internalName": "BuiltAgeBand", "type": "Choice", "choices": ["築5年未満", "不明"]},
                        {"internalName": "CompletionDate", "type": "DateTime"},
                    ],
                }],
            }, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(mig.MigrationError) as ctx:
                mig.load_properties_schema(bad_schema)
            self.assertEqual("SCHEMA_CHOICES_MISMATCH", ctx.exception.code)

    def test_calc_target_built_age_band_boundaries_and_flow_parity(self):
        today = date(2026, 12, 29)
        cases = [
            (date(2026, 12, 29), "1ヶ月点検"),
            (date(2026, 1, 1), "1ヶ月点検"),
            (date(2025, 12, 31), "1年点検"),
            (date(2025, 1, 1), "1年点検"),
            (date(2024, 12, 31), "2年点検"),
            (date(2024, 1, 1), "2年点検"),
            (date(2023, 12, 31), "10年点検"),
            (date(2016, 1, 1), "10年点検"),
            (date(2015, 12, 31), "20年点検"),
            (date(2006, 1, 1), "20年点検"),
            (date(2005, 12, 31), "20年以上"),
            (date(1990, 5, 1), "20年以上"),
            (date(1900, 1, 1), "20年以上"),
            (date(1899, 12, 31), None),
            (date(2026, 12, 30), None),
        ]
        for comp_date, expected in cases:
            got = mig.calc_target_built_age_band(comp_date, today)
            ref = sync_ref.calc_target_built_age_band(comp_date, today)
            self.assertEqual(expected, got, f"mismatch for {comp_date}")
            self.assertEqual(ref, got, f"drift from built_age_band_sync for {comp_date}")

    def test_parse_completion_date_jst_timezone_and_formats(self):
        # UTC 2025-12-31T15:00:00Z is 2026-01-01 00:00:00 JST
        self.assertEqual(date(2026, 1, 1), mig.parse_completion_date_jst("2025-12-31T15:00:00Z"))
        self.assertEqual(date(2025, 12, 31), mig.parse_completion_date_jst("2025-12-31T14:59:59Z"))
        self.assertEqual(date(2020, 5, 10), mig.parse_completion_date_jst("2020-05-10"))
        self.assertEqual(date(2020, 5, 10), mig.parse_completion_date_jst("2020/5/10"))
        self.assertEqual(date(2020, 5, 10), mig.parse_completion_date_jst(date(2020, 5, 10)))
        self.assertEqual(
            date(2026, 1, 1),
            mig.parse_completion_date_jst(datetime(2025, 12, 31, 15, 0, tzinfo=timezone.utc)),
        )
        for bad in (None, "", "   ", True, "2026-02-30", "invalid-date", 12345):
            self.assertIsNone(mig.parse_completion_date_jst(bad), f"expected None for {bad!r}")

    def test_all_observed_legacy_values_and_blank_migrate_correctly(self):
        today = date(2026, 12, 29)
        rows = [
            {"Id": 1, "PropertyId": "P-001", "CompletionDate": "2026-06-01", "BuiltAgeBand": "築2年未満", "Modified": "2026-12-01T00:00:00Z"},
            {"Id": 2, "PropertyId": "P-002", "CompletionDate": "2025-06-01", "BuiltAgeBand": "築2年未満", "Modified": "2026-12-01T00:00:00Z"},
            {"Id": 3, "PropertyId": "P-003", "CompletionDate": "2024-06-01", "BuiltAgeBand": "2〜10年", "Modified": "2026-12-01T00:00:00Z"},
            {"Id": 4, "PropertyId": "P-004", "CompletionDate": "2020-06-01", "BuiltAgeBand": "2〜10年", "Modified": "2026-12-01T00:00:00Z"},
            {"Id": 5, "PropertyId": "P-005", "CompletionDate": "2010-06-01", "BuiltAgeBand": "10〜20年", "Modified": "2026-12-01T00:00:00Z"},
            {"Id": 6, "PropertyId": "P-006", "CompletionDate": "1992-06-01", "BuiltAgeBand": "平成6年以前", "Modified": "2026-12-01T00:00:00Z"},
            {"Id": 7, "PropertyId": "P-007", "CompletionDate": "2021-04-01", "BuiltAgeBand": "", "Modified": "2026-12-01T00:00:00Z"},
        ]
        plans, report = mig.plan_migration(rows, self.schema_info, today_jst=today, run_id="TEST-001")
        by_id = {p.item_id: p for p in plans}
        self.assertEqual("1ヶ月点検", by_id[1].target_band)
        self.assertEqual("1年点検", by_id[2].target_band)
        self.assertEqual("2年点検", by_id[3].target_band)
        self.assertEqual("10年点検", by_id[4].target_band)
        self.assertEqual("20年点検", by_id[5].target_band)
        self.assertEqual("20年以上", by_id[6].target_band)
        self.assertEqual("10年点検", by_id[7].target_band)

        self.assertEqual("LEGACY_VALUE_MIGRATION", by_id[1].reason)
        self.assertEqual("BLANK_BACKFILL", by_id[7].reason)
        self.assertEqual(7, report["counts"]["planned_updates"])
        self.assertEqual(6, report["counts"]["legacy_value_migrations"])
        self.assertEqual(1, report["counts"]["blank_backfills"])
        self.assertEqual(0, report["counts"]["auto_derived_reclassifications"])
        self.assertFalse(report["schema_change_required"])
        self.assertIn("平成6年以前 -> 20年以上", report["transition_matrix"])
        self.assertIn("(空欄) -> 10年点検", report["transition_matrix"])

    def test_default_scope_matches_flow10_including_reclassification(self):
        today = date(2026, 12, 29)
        rows = [
            # 2006 -> age 20 -> PR #340 rule classifies as 20年点検 (reclassify from 20年以上)
            {"ID": 10, "PropertyId": "P-010", "CompletionDate": "2006-05-01", "BuiltAgeBand": "20年以上", "Modified": "2026-12-01T00:00:00Z"},
            # 2000 -> age 26 -> already 20年以上 -> skip
            {"ID": 11, "PropertyId": "P-011", "CompletionDate": "2000-05-01", "BuiltAgeBand": "20年以上", "Modified": "2026-12-01T00:00:00Z"},
            # legacy value -> update
            {"ID": 12, "PropertyId": "P-012", "CompletionDate": "2012-05-01", "BuiltAgeBand": "10〜20年", "Modified": "2026-12-01T00:00:00Z"},
        ]
        plans, report = mig.plan_migration(rows, self.schema_info, today_jst=today, legacy_only=False)
        sweep = sync_ref.simulate_annual_sweep(rows, today, dry_run=True, allow_legacy_migration=True)

        self.assertEqual(sweep.planned_updates, report["counts"]["planned_updates"])
        self.assertEqual(2, report["counts"]["planned_updates"])
        self.assertEqual(1, report["counts"]["auto_derived_reclassifications"])
        self.assertEqual(1, report["counts"]["legacy_value_migrations"])
        self.assertEqual(1, report["counts"]["skipped_already_matches"])

        by_id = {p.item_id: p for p in plans}
        self.assertEqual(("UPDATE", "20年点検", "AUTO_DERIVED_RECLASSIFY"), (by_id[10].action, by_id[10].target_band, by_id[10].reason))
        self.assertEqual(("SKIP", "ALREADY_MATCHES"), (by_id[11].action, by_id[11].reason))

    def test_legacy_only_mode_skips_existing_ssot_bands(self):
        today = date(2026, 12, 29)
        rows = [
            {"Id": 10, "PropertyId": "P-010", "CompletionDate": "2006-05-01", "BuiltAgeBand": "20年以上"},
            {"Id": 11, "PropertyId": "P-011", "CompletionDate": "2020-05-01", "BuiltAgeBand": "1年点検"},
            {"Id": 12, "PropertyId": "P-012", "CompletionDate": "2012-05-01", "BuiltAgeBand": "10〜20年"},
            {"Id": 13, "PropertyId": "P-013", "CompletionDate": "2019-05-01", "BuiltAgeBand": ""},
        ]
        plans, report = mig.plan_migration(rows, self.schema_info, today_jst=today, legacy_only=True)
        by_id = {p.item_id: p for p in plans}
        self.assertEqual("legacy-only", report["scope"])
        self.assertEqual(2, report["counts"]["planned_updates"])
        self.assertEqual(2, report["counts"]["skipped_existing_ssot_legacy_only"])
        self.assertEqual("EXISTING_SSOT_SKIPPED_LEGACY_ONLY", by_id[10].reason)
        self.assertEqual("EXISTING_SSOT_SKIPPED_LEGACY_ONLY", by_id[11].reason)
        self.assertEqual("UPDATE", by_id[12].action)
        self.assertEqual("UPDATE", by_id[13].action)

    def test_protected_values_never_overwritten_in_any_mode(self):
        today = date(2026, 12, 29)
        rows = [
            {"Id": 20, "PropertyId": "P-020", "CompletionDate": "2020-01-01", "BuiltAgeBand": "未実施"},
            {"Id": 21, "PropertyId": "P-021", "CompletionDate": "2015-01-01", "BuiltAgeBand": "要望なし"},
        ]
        for legacy_only in (False, True):
            plans, report = mig.plan_migration(rows, self.schema_info, today_jst=today, legacy_only=legacy_only)
            self.assertEqual(0, report["counts"]["planned_updates"])
            self.assertEqual(2, report["counts"]["skipped_protected"])
            self.assertTrue(all(p.action == "SKIP" and p.reason == "PROTECTED_VALUE" for p in plans))

    def test_missing_invalid_future_completion_date_skipped_no_builtyear_fallback(self):
        today = date(2026, 12, 29)
        rows = [
            # BuiltYear is set, CompletionDate is missing -> MUST skip, never fallback to BuiltYear
            {"Id": 30, "PropertyId": "P-030", "BuiltYear": 2020, "CompletionDate": "", "BuiltAgeBand": "2〜10年"},
            {"Id": 31, "PropertyId": "P-031", "BuiltYear": 2018, "CompletionDate": None, "BuiltAgeBand": ""},
            {"Id": 32, "PropertyId": "P-032", "CompletionDate": "1899-12-31", "BuiltAgeBand": "平成6年以前"},
            {"Id": 33, "PropertyId": "P-033", "CompletionDate": "not-a-date", "BuiltAgeBand": "2〜10年"},
            {"Id": 34, "PropertyId": "P-034", "CompletionDate": "2027-01-15", "BuiltAgeBand": "築2年未満"},
        ]
        plans, report = mig.plan_migration(rows, self.schema_info, today_jst=today)
        by_id = {p.item_id: p for p in plans}
        self.assertEqual(0, report["counts"]["planned_updates"])
        self.assertEqual(2, report["counts"]["skipped_missing_completion_date"])
        self.assertEqual(2, report["counts"]["skipped_invalid_completion_date"])
        self.assertEqual(1, report["counts"]["skipped_future_completion_date"])
        self.assertEqual("MISSING_COMPLETION_DATE", by_id[30].reason)
        self.assertEqual("MISSING_COMPLETION_DATE", by_id[31].reason)
        self.assertEqual("INVALID_COMPLETION_DATE", by_id[32].reason)
        self.assertEqual("INVALID_COMPLETION_DATE", by_id[33].reason)
        self.assertEqual("FUTURE_COMPLETION_DATE", by_id[34].reason)

    def test_unknown_and_retired_labels_fail_closed(self):
        today = date(2026, 12, 29)
        rows = [
            {"Id": 40, "PropertyId": "P-040", "CompletionDate": "2024-01-01", "BuiltAgeBand": "築5年未満"},
            {"Id": 41, "PropertyId": "P-041", "CompletionDate": "2020-01-01", "BuiltAgeBand": "5〜10年"},
            {"Id": 42, "PropertyId": "P-042", "CompletionDate": "2010-01-01", "BuiltAgeBand": "不明値X"},
        ]
        plans, report = mig.plan_migration(rows, self.schema_info, today_jst=today)
        self.assertEqual(0, report["counts"]["planned_updates"])
        self.assertEqual(3, report["counts"]["skipped_unknown_current_value"])
        self.assertEqual({"5〜10年": 1, "不明値X": 1, "築5年未満": 1}, dict(report["unknown_values"]))
        self.assertEqual(3, len(report["warnings"]))
        self.assertTrue(all(p.action == "SKIP" and p.reason == "UNKNOWN_CURRENT_VALUE" for p in plans))

    def test_invalid_and_duplicate_item_ids_fail_closed(self):
        today = date(2026, 12, 29)
        rows = [
            {"Id": 0, "PropertyId": "P-050", "CompletionDate": "2020-01-01", "BuiltAgeBand": "2〜10年"},
            {"Id": -5, "PropertyId": "P-051", "CompletionDate": "2020-01-01", "BuiltAgeBand": "2〜10年"},
            {"Id": "abc", "PropertyId": "P-052", "CompletionDate": "2020-01-01", "BuiltAgeBand": "2〜10年"},
            {"Id": True, "PropertyId": "P-053", "CompletionDate": "2020-01-01", "BuiltAgeBand": "2〜10年"},
            {"PropertyId": "P-054", "CompletionDate": "2020-01-01", "BuiltAgeBand": "2〜10年"},
        ]
        _, report = mig.plan_migration(rows, self.schema_info, today_jst=today)
        self.assertEqual(0, report["counts"]["planned_updates"])
        self.assertEqual(5, report["counts"]["skipped_invalid_item_id"])

        dup_rows = [
            {"Id": 100, "PropertyId": "P-100", "CompletionDate": "2020-01-01", "BuiltAgeBand": "2〜10年"},
            {"Id": 100, "PropertyId": "P-100B", "CompletionDate": "2020-01-01", "BuiltAgeBand": "2〜10年"},
        ]
        with self.assertRaises(mig.MigrationError) as ctx:
            mig.plan_migration(dup_rows, self.schema_info, today_jst=today)
        self.assertEqual("DUPLICATE_ITEM_ID", ctx.exception.code)

    def test_japanese_csv_headers_and_nested_choice_shapes(self):
        today = date(2026, 12, 29)
        rows = [
            {"ID": "60", "物件ID": "P-060", "竣工年月日": "2020/05/01", "築年帯": "2〜10年", "更新日時": "2026-12-01T00:00:00Z"},
            {"Id": 61, "PropertyId": "P-061", "CompletionDate": "2010-05-01T00:00:00Z", "BuiltAgeBand": {"Value": "10〜20年"}},
            {"Id": 62, "PropertyId": "P-062", "CompletionDate": "1990-05-01", "BuiltAgeBand/Value": "平成6年以前"},
        ]
        plans, report = mig.plan_migration(rows, self.schema_info, today_jst=today)
        by_id = {p.item_id: p for p in plans}
        self.assertEqual(3, report["counts"]["planned_updates"])
        self.assertEqual(("P-060", "10年点検"), (by_id[60].property_id, by_id[60].target_band))
        self.assertEqual(("P-061", "20年点検"), (by_id[61].property_id, by_id[61].target_band))
        self.assertEqual(("P-062", "20年以上"), (by_id[62].property_id, by_id[62].target_band))

    def test_apply_migration_rereads_patches_and_is_idempotent(self):
        today = date(2026, 12, 29)
        items = [
            {"Id": 1, "PropertyId": "P-001", "CompletionDate": "2020-05-01", "BuiltAgeBand": "2〜10年", "Modified": "2026-12-01T00:00:00Z", "odata.etag": '"1"'},
            {"Id": 2, "PropertyId": "P-002", "CompletionDate": "1990-05-01", "BuiltAgeBand": "平成6年以前", "Modified": "2026-12-01T00:00:00Z", "odata.etag": '"2"'},
            {"Id": 3, "PropertyId": "P-003", "CompletionDate": "2020-05-01", "BuiltAgeBand": "未実施", "Modified": "2026-12-01T00:00:00Z", "odata.etag": '"3"'},
        ]
        client = FakeSharePointPropertyClient(items=items)
        plans, _ = mig.plan_migration(client.list_properties(), self.schema_info, today_jst=today)

        res1 = mig.apply_migration(client, plans, today_jst=today, max_updates=50, delay_ms=0)
        self.assertEqual(2, res1["applied_count"])
        self.assertEqual(0, res1["error_count"])
        self.assertFalse(res1["remaining_needs_rerun"])
        self.assertEqual([(1, "10年点検", '"1"'), (2, "20年以上", '"2"')], client.patches)
        self.assertEqual([1, 2], client.reread_ids)
        self.assertEqual("未実施", client.items[3]["BuiltAgeBand"])

        # Re-planning against updated client yields zero planned updates (idempotent)
        plans2, report2 = mig.plan_migration(client.list_properties(), self.schema_info, today_jst=today)
        self.assertEqual(0, report2["counts"]["planned_updates"])
        res2 = mig.apply_migration(client, plans2, today_jst=today, max_updates=50, delay_ms=0)
        self.assertEqual(0, res2["applied_count"])

        # Even re-running stale plans against updated client detects ALREADY_MATCHES and sends 0 patches
        patch_count_before = len(client.patches)
        res_stale = mig.apply_migration(
            client,
            [mig.ItemPlan(1, "P-001", "2020-05-01", "2〜10年", "10年点検", "UPDATE", "LEGACY_VALUE_MIGRATION", "")],
            today_jst=today,
            max_updates=50,
        )
        self.assertEqual(0, res_stale["applied_count"])
        self.assertEqual(1, res_stale["already_matched_count"])
        self.assertEqual(patch_count_before, len(client.patches))

    def test_apply_migration_guards_concurrent_edits_412_and_protected_race(self):
        today = date(2026, 12, 29)
        items = [
            {"Id": 10, "PropertyId": "P-010", "CompletionDate": "2020-05-01", "BuiltAgeBand": "2〜10年", "Modified": "2026-12-01T00:00:00Z", "odata.etag": '"10"'},
            {"Id": 11, "PropertyId": "P-011", "CompletionDate": "2020-05-01", "BuiltAgeBand": "2〜10年", "Modified": "2026-12-01T00:00:00Z", "odata.etag": '"11"'},
            {"Id": 12, "PropertyId": "P-012", "CompletionDate": "2020-05-01", "BuiltAgeBand": "2〜10年", "Modified": "2026-12-01T00:00:00Z", "odata.etag": '"12"'},
        ]
        # Id 10: Modified changed concurrently; Id 11: changed to protected 未実施; Id 12: 412 ETag conflict
        live_overrides = {
            10: {"Id": 10, "PropertyId": "P-010", "CompletionDate": "2020-05-01", "BuiltAgeBand": "2〜10年", "Modified": "2026-12-29T09:00:00Z", "odata.etag": '"10b"'},
            11: {"Id": 11, "PropertyId": "P-011", "CompletionDate": "2020-05-01", "BuiltAgeBand": "未実施", "Modified": "2026-12-01T00:00:00Z", "odata.etag": '"11b"'},
        }
        client = FakeSharePointPropertyClient(items=items, fail_412_ids={12}, live_overrides=live_overrides)
        plans, _ = mig.plan_migration(items, self.schema_info, today_jst=today)

        res = mig.apply_migration(client, plans, today_jst=today, max_updates=50)
        self.assertEqual(0, res["applied_count"])
        self.assertEqual(3, res["concurrent_skip_count"])
        self.assertTrue(res["remaining_needs_rerun"])
        reasons = {entry["ItemId"]: entry["reason"] for entry in res["concurrent_skips"]}
        self.assertEqual("CONCURRENT_MODIFICATION", reasons[10])
        self.assertEqual("PROTECTED_VALUE", reasons[11])
        self.assertEqual("ETAG_CONFLICT_412", reasons[12])
        self.assertEqual([], client.patches)

    def test_apply_migration_circuit_breaker_cap(self):
        today = date(2026, 12, 29)
        items = [
            {"Id": i, "PropertyId": f"P-{i:03d}", "CompletionDate": "2020-05-01", "BuiltAgeBand": "2〜10年", "Modified": "2026-12-01T00:00:00Z", "odata.etag": f'"{i}"'}
            for i in range(1, 6)
        ]
        client = FakeSharePointPropertyClient(items=items)
        plans, _ = mig.plan_migration(items, self.schema_info, today_jst=today)

        res = mig.apply_migration(client, plans, today_jst=today, max_updates=2)
        self.assertEqual(2, res["applied_count"])
        self.assertEqual(3, res["cap_reached_count"])
        self.assertTrue(res["circuit_breaker_tripped"])
        self.assertTrue(res["remaining_needs_rerun"])
        self.assertEqual([3, 4, 5], res["cap_reached_ids"])

    def test_sharepoint_client_guards_and_paths(self):
        with self.assertRaises(mig.MigrationError) as ctx:
            mig.SharePointPropertyClient("https://nojimak.sharepoint.com/sites/production", "tok")
        self.assertEqual("SITE_URL_NOT_SANDBOX", ctx.exception.code)

        with self.assertRaises(mig.MigrationError) as ctx:
            mig.SharePointPropertyClient(mig.ALLOWED_SANDBOX_URL, "   ")
        self.assertEqual("ACCESS_TOKEN_MISSING", ctx.exception.code)

        with self.assertRaises(mig.MigrationError) as ctx:
            mig.SharePointPropertyClient(mig.ALLOWED_SANDBOX_URL, "tok", list_guid="not-a-guid")
        self.assertEqual("INVALID_LIST_GUID", ctx.exception.code)

        client = mig.SharePointPropertyClient(mig.ALLOWED_SANDBOX_URL, "tok", list_title="物件")
        self.assertIn("getbytitle(", client._list_path())

        client_guid = mig.SharePointPropertyClient(
            mig.ALLOWED_SANDBOX_URL,
            "tok",
            list_guid=mig.SANDBOX_PROPERTIES_LIST_GUID,
        )
        self.assertEqual(
            f"/_api/web/lists(guid'{mig.SANDBOX_PROPERTIES_LIST_GUID}')",
            client_guid._list_path(),
        )

        for bad_url in ("https://evil.example.com/steal", "//evil.example.com/steal"):
            with self.assertRaises(mig.MigrationError) as ctx:
                client._resolve_url(bad_url)
            self.assertEqual("SHAREPOINT_NEXT_LINK_OUT_OF_SCOPE", ctx.exception.code)

        with self.assertRaises(mig.MigrationError) as ctx:
            client.patch_built_age_band(1, "未実施", '"1"')
        self.assertEqual("INVALID_TARGET_BAND", ctx.exception.code)

        with self.assertRaises(mig.MigrationError) as ctx:
            client.patch_built_age_band(1, "築5年未満", '"1"')
        self.assertEqual("INVALID_TARGET_BAND", ctx.exception.code)

        with self.assertRaises(mig.MigrationError) as ctx:
            client.patch_built_age_band(1, "10年点検", "")
        self.assertEqual("ETAG_REQUIRED", ctx.exception.code)

    def test_sharepoint_client_merge_headers_and_retry_429_and_412(self):
        slept = []
        client = mig.SharePointPropertyClient(
            mig.ALLOWED_SANDBOX_URL,
            "secret-token",
            max_retries=2,
            sleep_fn=slept.append,
        )

        captured_reqs = []

        class _FakeResp:
            def __init__(self, status=204, body="", headers=None):
                self.status = status
                self._body = body.encode("utf-8")
                self.headers = headers or {}

            def read(self):
                return self._body

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        call_num = {"n": 0}

        def fake_urlopen(req, timeout=30):
            captured_reqs.append(req)
            call_num["n"] += 1
            if call_num["n"] == 1:
                raise HTTPError(req.full_url, 429, "Too Many Requests", {"Retry-After": "3"}, io.BytesIO(b""))
            return _FakeResp(status=204)

        with mock.patch.object(mig, "urlopen", side_effect=fake_urlopen):
            status = client.patch_built_age_band(42, "10年点検", '"7"')

        self.assertEqual(204, status)
        self.assertEqual([3.0], slept)
        self.assertEqual(2, len(captured_reqs))
        req = captured_reqs[-1]
        self.assertEqual("POST", req.get_method())
        self.assertEqual("MERGE", req.get_header("X-http-method"))
        self.assertEqual('"7"', req.get_header("If-match"))
        self.assertEqual({"BuiltAgeBand": "10年点検"}, json.loads(req.data.decode("utf-8")))

        def fake_412(req, timeout=30):
            raise HTTPError(req.full_url, 412, "Precondition Failed", {}, io.BytesIO(b""))

        with mock.patch.object(mig, "urlopen", side_effect=fake_412):
            status_412 = client.patch_built_age_band(42, "10年点検", '"7"')
        self.assertEqual(412, status_412)

    def test_cli_dry_run_writes_csv_and_json_no_pii_and_overwrite_guard(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            in_csv = base / "properties.csv"
            out_dir = base / "out"
            in_csv.write_text(
                "Id,PropertyId,Title,StreetAddress,CompletionDate,BuiltAgeBand,Modified\n"
                "1,P-001,山田様邸,富山県富山市1-2-3,2020-04-01,2〜10年,2026-12-01T00:00:00Z\n"
                "2,P-002,佐藤様邸,富山県高岡市4-5-6,2020-04-01,未実施,2026-12-01T00:00:00Z\n"
                "3,P-003,鈴木様邸,富山県魚津市7-8-9,,10〜20年,2026-12-01T00:00:00Z\n",
                encoding="utf-8-sig",
            )

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mig.main([
                    "--input-csv", str(in_csv),
                    "--out-dir", str(out_dir),
                    "--as-of", "2026-12-29",
                    "--run-id", "CLI-TEST-01",
                    "--json",
                ])
            self.assertEqual(0, rc)
            rep = json.loads(buf.getvalue())
            self.assertEqual("dry-run", rep["mode"])
            self.assertEqual(1, rep["counts"]["planned_updates"])
            self.assertEqual(2, rep["counts"]["skipped_total"])

            plan_csv = out_dir / mig.OUT_PLAN_CSV
            report_json = out_dir / mig.OUT_REPORT_JSON
            self.assertTrue(plan_csv.is_file())
            self.assertTrue(report_json.is_file())

            csv_text = plan_csv.read_text(encoding="utf-8")
            json_text = report_json.read_text(encoding="utf-8")
            # Ensure zero PII leaks into CSV or JSON outputs
            for pii in ("山田様邸", "佐藤様邸", "鈴木様邸", "富山県"):
                self.assertNotIn(pii, csv_text)
                self.assertNotIn(pii, json_text)

            with plan_csv.open(encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(1, len(rows))
            self.assertEqual("1", rows[0]["ItemId"])
            self.assertEqual("2〜10年", rows[0]["CurrentBuiltAgeBand"])
            self.assertEqual("10年点検", rows[0]["TargetBuiltAgeBand"])
            self.assertEqual("UPDATE", rows[0]["Action"])

            # Overwrite protection
            with self.assertRaises(mig.MigrationError) as ctx:
                mig.write_plan_outputs(out_dir, [], rep, overwrite=False)
            self.assertEqual("OUTPUT_EXISTS", ctx.exception.code)

            # --include-skipped writes all 3 rows when --overwrite is set
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = mig.main([
                    "--input-csv", str(in_csv),
                    "--out-dir", str(out_dir),
                    "--as-of", "2026-12-29",
                    "--include-skipped",
                    "--overwrite",
                ])
            self.assertEqual(0, rc2)
            with plan_csv.open(encoding="utf-8") as handle:
                all_rows = list(csv.DictReader(handle))
            self.assertEqual(3, len(all_rows))

    def test_sandbox_audit_scale_691_legacy_only_vs_all_scope(self):
        """Reproduce the 2026-12-29 sandbox distribution (1,027 properties)."""
        today = date(2026, 12, 29)
        rows = []
        item_id = 1

        def add_batch(count, comp_date, band):
            nonlocal item_id
            for _ in range(count):
                rows.append({
                    "Id": item_id,
                    "PropertyId": f"P-{item_id:04d}",
                    "CompletionDate": comp_date,
                    "BuiltAgeBand": band,
                })
                item_id += 1

        # 689 observed legacy values
        add_batch(322, "2012-06-01", "10〜20年")
        add_batch(295, "2020-06-01", "2〜10年")
        add_batch(70, "1992-06-01", "平成6年以前")
        add_batch(2, "2025-06-01", "築2年未満")
        # 2 blank with CompletionDate -> 689 + 2 = 691
        add_batch(2, "2024-06-01", "")
        # 64 blank without CompletionDate -> always skipped
        add_batch(64, "", "")
        # 272 existing 20年以上 (e.g., 12 built in 2006 -> reclassify to 20年点検, 260 built in 2000 -> already 20年以上)
        add_batch(12, "2006-06-01", "20年以上")
        add_batch(260, "2000-06-01", "20年以上")

        self.assertEqual(1027, len(rows))

        # --legacy-only: targets exactly 689 legacy + 2 blank = 691
        _, rep_legacy = mig.plan_migration(rows, self.schema_info, today_jst=today, legacy_only=True)
        self.assertEqual(691, rep_legacy["counts"]["planned_updates"])
        self.assertEqual(689, rep_legacy["counts"]["legacy_value_migrations"])
        self.assertEqual(2, rep_legacy["counts"]["blank_backfills"])
        self.assertEqual(0, rep_legacy["counts"]["auto_derived_reclassifications"])
        self.assertEqual(64, rep_legacy["counts"]["skipped_missing_completion_date"])
        self.assertEqual(272, rep_legacy["counts"]["skipped_existing_ssot_legacy_only"])

        # default scope (Flow10 allowLegacyValueMigration=true): 691 + 12 reclassified = 703 (within 691..963)
        _, rep_all = mig.plan_migration(rows, self.schema_info, today_jst=today, legacy_only=False)
        self.assertEqual(703, rep_all["counts"]["planned_updates"])
        self.assertEqual(689, rep_all["counts"]["legacy_value_migrations"])
        self.assertEqual(2, rep_all["counts"]["blank_backfills"])
        self.assertEqual(12, rep_all["counts"]["auto_derived_reclassifications"])
        self.assertEqual(260, rep_all["counts"]["skipped_already_matches"])
        self.assertEqual(64, rep_all["counts"]["skipped_missing_completion_date"])

    def test_sharepoint_client_list_properties_follows_pagination(self):
        client = mig.SharePointPropertyClient(mig.ALLOWED_SANDBOX_URL, "secret-token")
        pages = [
            (
                200,
                {
                    "value": [{"Id": 1, "PropertyId": "P-001", "CompletionDate": "2020-01-01", "BuiltAgeBand": "2〜10年"}],
                    "odata.nextLink": f"{mig.ALLOWED_SANDBOX_URL}/_api/web/lists/getbytitle('物件')/items?$skiptoken=Paged=TRUE&p_ID=1",
                },
                {},
            ),
            (
                200,
                {
                    "value": [{"Id": 2, "PropertyId": "P-002", "CompletionDate": "2010-01-01", "BuiltAgeBand": "10〜20年"}],
                },
                {},
            ),
        ]
        with mock.patch.object(client, "_request", side_effect=pages) as req_mock:
            items = client.list_properties(page_size=1)
        self.assertEqual([1, 2], [it["Id"] for it in items])
        self.assertEqual(2, req_mock.call_count)

    def test_cli_apply_mode_uses_sharepoint_client_and_propagates_errors(self):
        items = [
            {"Id": 1, "PropertyId": "P-001", "CompletionDate": "2020-05-01", "BuiltAgeBand": "2〜10年", "Modified": "2026-12-01T00:00:00Z", "odata.etag": '"1"'},
            {"Id": 2, "PropertyId": "P-002", "CompletionDate": "2006-05-01", "BuiltAgeBand": "20年以上", "Modified": "2026-12-01T00:00:00Z", "odata.etag": '"2"'},
        ]
        fake_client = FakeSharePointPropertyClient(items=items)

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "apply_out"
            buf = io.StringIO()
            with mock.patch.dict("os.environ", {"SHAREPOINT_ACCESS_TOKEN": "dummy-tok"}), \
                 mock.patch.object(mig, "SharePointPropertyClient", return_value=fake_client), \
                 contextlib.redirect_stdout(buf):
                rc = mig.main([
                    "--from-sharepoint",
                    "--apply",
                    "--legacy-only",
                    "--as-of", "2026-12-29",
                    "--delay-ms", "0",
                    "--out-dir", str(out_dir),
                    "--json",
                ])
            self.assertEqual(0, rc)
            rep = json.loads(buf.getvalue())
            self.assertEqual("apply", rep["mode"])
            self.assertEqual("legacy-only", rep["scope"])
            self.assertEqual(1, rep["apply_result"]["applied_count"])
            self.assertEqual([(1, "10年点検", '"1"')], fake_client.patches)
            self.assertTrue((out_dir / mig.OUT_PLAN_CSV).is_file())
            self.assertTrue((out_dir / mig.OUT_REPORT_JSON).is_file())

        # Error exit code when SharePoint item lacks ETag during --apply
        no_etag_client = FakeSharePointPropertyClient(items=[
            {"Id": 9, "PropertyId": "P-009", "CompletionDate": "2020-05-01", "BuiltAgeBand": "2〜10年", "Modified": "2026-12-01T00:00:00Z"},
        ])
        buf_err = io.StringIO()
        with mock.patch.dict("os.environ", {"SHAREPOINT_ACCESS_TOKEN": "dummy-tok"}), \
             mock.patch.object(mig, "SharePointPropertyClient", return_value=no_etag_client), \
             contextlib.redirect_stdout(buf_err):
            rc_err = mig.main([
                "--from-sharepoint",
                "--apply",
                "--as-of", "2026-12-29",
                "--delay-ms", "0",
                "--json",
            ])
        self.assertEqual(1, rc_err)
        rep_err = json.loads(buf_err.getvalue())
        self.assertEqual(1, rep_err["apply_result"]["error_count"])
        self.assertEqual("ETAG_REQUIRED", rep_err["apply_result"]["errors"][0]["code"])


if __name__ == "__main__":
    unittest.main()
