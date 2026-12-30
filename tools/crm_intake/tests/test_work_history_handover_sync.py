"""Offline tests with synthetic exports and an in-memory Graph peer."""
import csv
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from datetime import date
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools.crm_intake import work_history_handover_sync as sync  # noqa: E402


TODAY = date(2026, 12, 30)
TARGET = "2022-12-27T00:00:00Z"
GUID = "11111111-2222-3333-4444-555555555555"


def prop(n=1, **changes):
    return dict({"PropertyId": f"B{n:04}", "CompletionDate": "2022-12-27"}, **changes)


def work(n=1, **changes):
    return dict({"WorkId": f"W{n:05}", "PropertyCode": f"B{n:04}", "WorkStatus": "着工",
                 "Source": "過去取込", "CompletedOn": "", "StartDate": "", "OpportunityCode": ""}, **changes)


class PlanTest(unittest.TestCase):
    def test_one_to_one(self):
        updates, skipped = sync.build_plan([prop()], [work()], TODAY)
        self.assertEqual(skipped, [])
        self.assertEqual(updates, [{"action": "UPDATE", "WorkId": "W00001", "PropertyCode": "B0001",
                                    "WorkStatus": "引き渡し", "CompletedOn": TARGET}])

    def test_date_bounds_and_jst_rollover(self):
        for raw, day in [("1900-01-01", "1900-01-01"), ("2026-12-30", "2026-12-30"),
                         ("2022-12-26T15:00:00Z", "2022-12-27"), ("2022-12-27T00:00:00+09:00", "2022-12-27")]:
            self.assertEqual(sync.handover_time(raw, TODAY), day + "T00:00:00Z")

    def test_invalid_future_and_missing_dates(self):
        for raw in ("1899-12-31", "2026-12-31", "2026-12-30T15:00:00Z", "2022-02-29", "20201227",
                    "2022-12-27?", "2022-12-27T25:00:00Z", "9999-12-31T23:59:59Z", "bad", "", None):
            with self.subTest(raw=raw):
                updates, skipped = sync.build_plan([prop(CompletionDate=raw)], [work()], TODAY)
                self.assertEqual(updates, [])
                self.assertEqual(len(skipped), 1)

    def test_protected_rows(self):
        for row in (work(Source="Opportunity転記"), work(Source="システム入力"), work(Source="過去取込 "),
                    work(WorkStatus="デザイナー打合せ開始"), work(WorkStatus="上棟"), work(WorkStatus="引き渡し"),
                    work(CompletedOn="2020-01-01"), work(StartDate="2020-01-01"), work(OpportunityCode="OPP-1"),
                    work(StartDate=" "), work(PropertyCode=""), work(WorkId=""), work(PropertyCode="B9999")):
            with self.subTest(row=row):
                self.assertFalse(sync.build_plan([prop()], [row], TODAY)[0])

    def test_ambiguous_keys_include_other_sources(self):
        for properties, works in (([prop(), prop()], [work()]), ([prop(), prop(PropertyId=" b0001")], [work()]),
                                  ([prop()], [work(), work(2, PropertyCode="B0001")]),
                                  ([prop()], [work(), work(2, Source="Opportunity転記", PropertyCode="B0001")]),
                                  ([prop(), prop(2)], [work(), work(2, WorkId="W00001")])):
            updates, skipped = sync.build_plan(properties, works, TODAY)
            self.assertEqual(updates, [])
            self.assertEqual(len(skipped), len(works))

    def test_160_of_223_plus_opportunities(self):
        props = [prop(i, CompletionDate="2022-12-27" if i <= 160 else "") for i in range(1, 224)]
        works = [work(i) for i in range(1, 224)] + [work(i, Source="Opportunity転記") for i in range(224, 307)]
        updates, skipped = sync.build_plan(props, works, TODAY)
        self.assertEqual((len(updates), len(skipped)), (160, 146))
        self.assertEqual(sum(row["reason"] == "NO_COMPLETION_DATE" for row in skipped), 63)


class ExportFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.out = self.base / "apply"
        self.props, self.works = [prop()], [work()]
        self.export()
        self.inputs = ["--properties", str(self.base / "Properties.csv"),
                       "--work-history", str(self.base / "WorkHistory.csv")]
        self.factory = Mock()
        self.stderr = io.StringIO()
        self.stdout = io.StringIO()

    def export(self):
        for name, rows in [("Properties", self.props), ("WorkHistory", self.works)]:
            (self.base / (name + ".csv")).write_bytes(sync.csv_bytes(sync.COLUMNS[name], rows))

    def invoke(self, *args, out=None):
        with redirect_stdout(self.stdout), redirect_stderr(self.stderr):
            return sync.main(self.inputs + ["--out-dir", str(out or self.out), *args], self.factory)


class CliTest(ExportFixture):
    def test_relative_and_case_varied_repository_paths(self):
        paths = [os.path.relpath(ROOT / "tools" / "forbidden")]
        if os.name == "nt":
            paths.append(str(ROOT / "tools" / "forbidden").swapcase())
        for path in paths:
            with self.subTest(path=path), self.assertRaisesRegex(sync.SafeError, "OUTPUT_IN_REPOSITORY"):
                sync.output_directory(path)

    def test_repository_link_when_supported(self):
        link = self.base / "checkout"
        try:
            link.symlink_to(ROOT, target_is_directory=True)
        except OSError as exc:
            if getattr(exc, "winerror", None) != 1314:  # Windows lacks symlink privilege.
                raise
            # On Windows, directory junctions are available without symlink privileges.
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(ROOT)], check=True, capture_output=True)
            self.addCleanup(link.rmdir)
        with self.assertRaisesRegex(sync.SafeError, "OUTPUT_IN_REPOSITORY"):
            sync.output_directory(link / "tools" / "forbidden")

    def test_private_directory_validates_raw_route_and_releases_handles_on_error(self):
        route = os.path.join(str(self.base), "nested", "..", "out")
        for fail_security in (False, True):
            nt = Mock()
            nt._validate_parent.return_value = ("", "", [1, 2, 3])
            if fail_security:
                nt._security.side_effect = OSError("access denied")
            with patch.object(sync, "operator_lock", nt), patch.object(sync, "os", SimpleNamespace(name="nt", path=os.path)):
                with self.assertRaises(OSError):
                    with sync.private_directory(route):
                        raise OSError("backup failed")
            nt._validate_parent.assert_called_once_with(os.path.join(route, "backup.json"))
            self.assertEqual(nt.k32.CloseHandle.call_args_list, [call(3), call(2), call(1)])

    def test_default_offline_and_reports(self):
        self.works.append(work(2, Source="Opportunity転記"))
        self.export()
        with patch.object(sync.sp, "execute_gate") as gate, patch("socket.socket") as sock:
            self.assertEqual(self.invoke(), 0)
            gate.assert_not_called()
            sock.assert_not_called()
            self.factory.assert_not_called()
        summary = json.loads((self.out / "summary.json").read_bytes())
        self.assertEqual(summary["mode"], "dry-run")
        self.assertEqual(summary["plan_sha256"], sync.sp.digest((self.out / "plan.csv").read_bytes()))
        for filename, field, expected in (("plan.csv", "CompletedOn", TARGET), ("skipped.csv", "reason", "SOURCE")):
            with (self.out / filename).open(encoding="utf-8-sig", newline="") as stream:
                self.assertEqual(list(csv.DictReader(stream))[0][field], expected)

    def test_refuse_repository_and_overwrite(self):
        self.assertEqual(self.invoke("--dry-run", out=ROOT / "tools" / "forbidden"), 2)
        self.assertIn("OUTPUT_IN_REPOSITORY", self.stderr.getvalue())
        self.out.mkdir()
        (self.out / "backup.json").write_bytes(b"keep")
        self.assertEqual(self.invoke(), 2)
        self.assertEqual((self.out / "backup.json").read_bytes(), b"keep")

    def test_missing_duplicate_or_truncated_columns(self):
        header = ",".join(sync.COLUMNS["WorkHistory"])
        for body in (header.rsplit(",", 1)[0], header + ",Source", header + "\nW1,B1,着工,過去取込"):
            (self.base / "WorkHistory.csv").write_text(body, encoding="utf-8")
            self.assertEqual(self.invoke(), 2)
        self.factory.assert_not_called()


class GraphTest(ExportFixture):
    def setUp(self):
        super().setUp()
        self.lock = self.enter_patch(patch.object(sync.operator_lock, "RunLock")).return_value
        self.enter_patch(patch.dict(os.environ, {**dict.fromkeys(sync.sp.CI_ENV_NAMES, ""),
                                               "CRM_SANDBOX_LIVE": sync.sp.LIVE, "CRM_GRAPH_TOKEN": "fake-token",
                                               "CRM_SANDBOX_LOCK_PATH": str(self.base / "run.lock")}))
        # Keep NTFS ACL policy tests in sandbox_client. Here we use disposable cross-platform temp files.
        self.enter_patch(patch.object(sync, "private_directory", side_effect=lambda _: nullcontext([])))
        self.enter_patch(patch.object(sync.sp, "_exclusive_open", side_effect=lambda p, *_: p.open("xb")))
        self.pin = self.base / "pin.json"
        self.pin.write_bytes(sync.json_bytes({"url": sync.SANDBOX_SITE, "site_guid": GUID, "web_guid": GUID}))
        self.factory.side_effect = self.connect
        self.calls, self.writes = [], []
        self.status, self.tag = 204, '"v1"'
        self.change = {}
        self.paged = False
        self.annotations = {}
        self.renamed, self.wrong_site, self.missing_column = False, False, False

    def enter_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def connect(self, token, site_id):
        self.lock.__enter__.assert_called()
        self.client = sync.HandoverTransport(token, site_id)
        self.client._transport.request = self.request
        return self.client

    def request(self, method, url, headers, body):
        self.calls.append((method, url))
        name = next((n for n, guid in sync.LIST_IDS.items() if guid in url), None)
        path = url.split("?")[0]
        if method == "PATCH":
            self.writes.append((url, json.loads(body), headers["If-Match"],
                                json.loads((self.out / "backup.json").read_bytes())))
            return self.status, {}, b""
        if name is None:
            data = {"id": self.client.site_id, "webUrl": "other" if self.wrong_site else sync.SANDBOX_SITE}
        elif path.endswith("/columns"):
            data = {"value": [{"name": col} for col in sync.COLUMNS[name]
                              if not (self.missing_column and col == "OpportunityCode")]}
        elif "/items" not in path:
            data = {"id": sync.LIST_IDS[name], "webUrl": sync.SANDBOX_SITE + "/Lists/" +
                    ("other" if self.renamed else sync.PATHS[name])}
        else:
            rows = self.props if name == "Properties" else self.works
            items = [{"id": str(i), "eTag": self.tag, "fields": row.copy(), **self.annotations}
                     for i, row in enumerate(rows, 1)]
            if path.endswith("/items"):
                data = {"value": items}
            else:
                data = items[int(path.split("/")[-1]) - 1]
                data["fields"].update(self.change.get(name, {}))
                data["eTag"] = self.change.get("etag", self.tag)
        if self.paged and "value" in data and "page=2" not in url:
            data = {"value": [], "@odata.nextLink": path.lower() + "?page=2"}
        return 200, {}, sync.json_bytes(data)

    def approval(self):
        dry = self.base / "dry"
        self.assertEqual(self.invoke("--dry-run", out=dry), 0)
        summary = json.loads((dry / "summary.json").read_bytes())
        return ["--apply", "--flows-off", "--expected-count", str(summary["updates"]),
                "--plan-sha256", summary["plan_sha256"], "--pin", str(self.pin),
                "--pin-sha256", sync.sp.digest(self.pin.read_bytes()), "--approval", "PO-APPROVED:#294"]

    def test_backup_before_two_field_patch_and_lock(self):
        args = self.approval()
        del self.works[0]["CompletedOn"]  # Graph omits null values
        self.props[0]["CompletionDate"] = "2022-12-26T15:00:00Z"
        self.assertEqual(self.invoke(*args), 0, self.stderr.getvalue())
        self.assertEqual(len(self.writes), 1)
        url, body, etag, backup = self.writes[0]
        self.assertTrue(url.endswith("/lists/" + sync.LIST_IDS["WorkHistory"] + "/items/1/fields"))
        self.assertEqual(body, {"CompletedOn": TARGET, "WorkStatus": "引き渡し"})
        self.assertEqual(etag, '"v1"')
        self.assertEqual(backup["items"], [{"ID": "1", "WorkId": "W00001", "PropertyCode": "B0001",
                                            "WorkStatus": "着工", "CompletedOn": None, "ETag": '"v1"',
                                            "PropertyItemId": "1", "target": TARGET}])
        self.assertEqual(json.loads((self.out / "summary.json").read_bytes())["applied"], 1)
        self.assertIsNone(self.client._token)
        self.lock.__exit__.assert_called_once()

    def test_gates_reject_before_connect(self):
        args = self.approval()
        for flag, value in (("--approval", "unapproved"), ("--expected-count", "2"),
                            ("--plan-sha256", "0" * 64), ("--pin-sha256", "1" * 64)):
            bad = args.copy()
            bad[bad.index(flag) + 1] = value
            self.assertEqual(self.invoke(*bad), 2)
        self.assertEqual(self.invoke(*(v for v in args if v != "--flows-off")), 2)
        for name, value in (("CRM_GRAPH_TOKEN", ""), ("CRM_SANDBOX_LIVE", ""), ("CI", "true"),
                            ("CRM_SANDBOX_LOCK_PATH", "")):
            with patch.dict(os.environ, {name: value}):
                self.assertEqual(self.invoke(*args), 2)
        with patch("tools.loader.site_guard.load_allowlist", return_value=[]):
            self.assertEqual(self.invoke(*args), 2)
        self.lock.__enter__.side_effect = sync.operator_lock.LockBusyError()
        self.assertEqual(self.invoke(*args), 2)
        self.factory.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_zero_updates_does_not_create_output(self):
        self.props[0]["CompletionDate"] = ""
        self.export()
        self.assertEqual(self.invoke(*self.approval()), 2)
        self.assertIn("COUNT_MISMATCH_OR_LIMIT", self.stderr.getvalue())
        self.factory.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_dot_component_rejected_before_mkdir(self):
        path = self.base / "missing" / ".." / "out"
        self.assertEqual(self.invoke(*self.approval(), out=path), 2)
        self.assertIn("OUTPUT_PATH_INVALID", self.stderr.getvalue())
        self.assertFalse((self.base / "missing").exists())
        self.assertFalse((self.base / "out").exists())

    def test_lock_cleanup_error_after_patch_is_not_a_retry(self):
        self.lock.__exit__.side_effect = sync.operator_lock.LockCleanupError()
        self.assertEqual(self.invoke(*self.approval()), 2)
        self.assertIn("LOCK_CLEANUP_FAILED_ACTION_MAY_HAVE_COMPLETED", self.stderr.getvalue())
        self.assertEqual(len(self.writes), 1)
        self.assertIsNone(self.client._token)

    def test_above_hard_cap(self):
        self.props, self.works = [prop(i) for i in range(161)], [work(i) for i in range(161)]
        self.export()
        self.assertEqual(self.invoke(*self.approval()), 2)
        self.assertIn("COUNT_MISMATCH_OR_LIMIT", self.stderr.getvalue())
        self.factory.assert_not_called()

    def test_file_change_with_same_count(self):
        args = self.approval()
        self.props[0]["CompletionDate"] = "2020-01-01"
        self.export()
        self.assertEqual(self.invoke(*args), 2)
        self.factory.assert_not_called()

    def test_metadata_pin_or_column_missing(self):
        args = self.approval()
        for attr in ("wrong_site", "renamed", "missing_column"):
            with patch.object(self, attr, True):
                self.assertEqual(self.invoke(*args), 2)
                self.assertIsNone(self.client._token)
                self.assertFalse(self.out.exists())
        self.assertFalse(self.writes)

    def test_uppercase_pin_paged_items_and_columns(self):
        self.pin.write_bytes(sync.json_bytes({"url": sync.SANDBOX_SITE, "site_guid": "A" + GUID[1:],
                                             "web_guid": "B" + GUID[1:]}))
        self.paged = True
        self.assertEqual(self.invoke(*self.approval()), 0, self.stderr.getvalue())
        self.assertEqual(self.client.site_id, self.client.site_id.lower())
        for collection in ("columns", "items"):
            self.assertEqual(sum(url.endswith("/" + collection + "?page=2") for _, url in self.calls), 2)
        self.assertEqual(len(self.writes), 1)

    def test_columns_reject_cross_resource_host_and_loop(self):
        client = sync.HandoverTransport("mock", f"nojimak.sharepoint.com,{GUID},{GUID}")
        url = client._url("WorkHistory").rsplit("/", 1)[0] + "/columns?$select=name"
        for link in (url.replace("columns", "items"), url.replace("graph.microsoft.com", "other.invalid"),
                     url.replace(sync.LIST_IDS["WorkHistory"], sync.LIST_IDS["Properties"]), url):
            client.request = Mock(return_value=(200, {}, {"value": [], "@odata.nextLink": link}))
            with self.assertRaisesRegex(sync.SafeError, "PAGINATION_(URL_INVALID|LOOP)"):
                client.list_columns("WorkHistory")
            client.request.assert_called_once_with("GET", url)

    def test_preflight_reject_duplicate_and_unapproved_new_candidate(self):
        args = self.approval()
        self.props.append(prop(2))
        self.works.extend([work(2), work(3, PropertyCode="B0001", Source="Opportunity転記")])
        self.assertEqual(self.invoke(*args), 0)
        self.assertFalse(self.writes)
        self.assertEqual(json.loads((self.out / "backup.json").read_bytes())["items"], [])
        self.assertIn("SKIP_LIVE", (self.out / "results.jsonl").read_text())

    def test_reread_and_skip_drift(self):
        args = self.approval()
        for idx, changes in enumerate(({"WorkStatus": "引き渡し"}, {"WorkStatus": "デザイナー打合せ開始"},
                                       {"Source": "Opportunity転記"}, {"CompletedOn": "2020-12-01"},
                                       {"StartDate": "2020-11-01"}, {"OpportunityCode": "OPP-1"},
                                       {"WorkId": "W00002"}, {"PropertyCode": "B0002"})):
            self.change = {"WorkHistory": changes}
            self.assertEqual(self.invoke(*args, out=self.base / str(idx)), 0)
        for idx, changes in enumerate(({"etag": '"v2"'}, {"Properties": {"CompletionDate": "2021-01-01"}},
                                       {"Properties": {"PropertyId": "B0002"}})):
            self.change = changes
            out = self.base / f"drift{idx}"
            self.assertEqual(self.invoke(*args, out=out), 0)
            self.assertIn("SKIP_CHANGED", (out / "results.jsonl").read_text())
        self.assertFalse(self.writes)

    def test_odata_weak_etag_preferred_in_backup_and_if_match(self):
        self.tag = "unquoted"
        self.annotations = {"etag": '"stale"', "@odata.etag": 'W/"current,2"'}
        self.assertEqual(self.invoke(*self.approval()), 0, self.stderr.getvalue())
        _, _, sent, backup = self.writes[0]
        self.assertEqual(sent, 'W/"current,2"')
        self.assertEqual(backup["items"][0]["ETag"], sent)
        self.assertEqual(sync.etag({"etag": '"x"'}), '"x"')
        self.assertEqual(sync.etag({"eTag": 'W/"x"'}), 'W/"x"')

    def test_invalid_annotation_never_falls_back(self):
        for tag in (None, "", "*", '"*"', '""', 'W/""', "v1", "W/v1", 'w/"v1"', ' "x"', '"v 1"',
                    '"x"\r\n', '"a\tb"', '"a\x7fb"', '"a"b"', '"a","b"'):
            with self.subTest(tag=tag), self.assertRaisesRegex(sync.SafeError, "ETAG_INVALID"):
                sync.etag({"@odata.etag": tag, "eTag": '"valid"'})

    def test_missing_and_wildcard_etag(self):
        args = self.approval()
        for tag in (None, "", "*", ' "x"\r\n'):
            self.tag = tag
            self.assertEqual(self.invoke(*args), 2)
            self.assertIn("ETAG_INVALID", self.stderr.getvalue())
        self.assertFalse(self.writes)

    def test_backup_failure_prevents_all_writes(self):
        args = self.approval()
        with patch.object(sync.os, "fsync", side_effect=OSError("private")):
            self.assertEqual(self.invoke(*args), 2)
        self.assertNotIn("private", self.stderr.getvalue())
        self.assertFalse(self.writes)

    def test_conflict_stops_batch_without_retry(self):
        self.props.append(prop(2))
        self.works.append(work(2))
        self.export()
        self.status = 412
        self.assertEqual(self.invoke(*self.approval()), 2)
        self.assertIn("ETAG_CONFLICT", self.stderr.getvalue())
        self.assertEqual(len(self.writes), 1)
        self.assertEqual(len(self.writes[0][-1]["items"]), 2)
        self.assertEqual(json.loads((self.out / "results.jsonl").read_bytes())["action"], "PENDING")
        self.assertIsNone(self.client._token)


if __name__ == "__main__":
    unittest.main()
