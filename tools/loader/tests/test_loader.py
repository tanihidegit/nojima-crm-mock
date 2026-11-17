"""Offline tests for the guarded synthetic seed loader. No network, no tenant, no git refs.

Site-guard tests need tools/provision/provision.py (PR #24): without it they FAIL (fail closed)
rather than skip, because the loader refuses every site when the guard is missing.
Run: python -I tools/loader/tests/test_loader.py
"""
import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOADER_DIR = HERE.parent
sys.path.insert(0, str(LOADER_DIR))
import loader  # noqa: E402
import site_guard  # noqa: E402
from client import Client, ClientError, FakeClient  # noqa: E402

FIX = HERE / "fixtures"
SITE = "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox"
APPROVAL = "PO-APPROVED:#22-issuecomment-TEST"
ROOT = loader.ROOT


class Workspace(unittest.TestCase):
    """Copy fixtures to a temp dir so each test can mutate its own CSVs."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.sample = self.tmp / "sample"
        shutil.copytree(FIX, self.sample)
        self.schema = self.sample / "lists.json"
        self.allow = self.tmp / "allow.txt"
        self.allow.write_text(SITE + "\n", encoding="utf-8")

    def rewrite(self, name, old, new, count=1):
        p = self.sample / name
        text = p.read_text(encoding="utf-8")
        self.assertIn(old, text)
        p.write_text(text.replace(old, new, count), encoding="utf-8", newline="\n")

    def validate(self):
        return loader.validate(self.schema, self.sample, use_dq=False)

    def codes(self):
        with self.assertRaises(loader.LoaderError) as ctx:
            self.validate()
        return {c for c, _, _ in ctx.exception.findings}, ctx.exception

    def loaded(self):
        rows, manifest = self.validate()
        return rows, manifest


class DryRunTests(Workspace):
    def test_plan_has_counts_ids_and_order(self):
        rows, manifest = self.loaded()
        plan = loader.build_plan(rows, manifest, SITE)
        self.assertEqual("dry-run", plan["mode"])
        self.assertEqual(["CustomersV1", "Properties", "WorkHistory"], [l["list"] for l in plan["lists"]])
        self.assertEqual([1, 2, 3], [l["order"] for l in plan["lists"]])
        self.assertEqual([2, 2, 2], [l["rows"] for l in plan["lists"]])
        self.assertEqual(["C1001", "C1002"], plan["lists"][0]["ids"])

    def test_plan_is_deterministic_and_value_free(self):
        rows, manifest = self.loaded()
        a = json.dumps(loader.build_plan(rows, manifest, SITE), ensure_ascii=False)
        b = json.dumps(loader.build_plan(*self.loaded(), SITE), ensure_ascii=False)
        self.assertEqual(a, b)
        for secret in ("架空", "水回り", "小川", "2026-05-19", "28060000"):
            self.assertNotIn(secret, a)

    def test_payload_mapping(self):
        rows, _ = self.loaded()
        work = rows["WorkHistory"][0]
        self.assertEqual({"Customer": ("CustomersV1", "C1001"), "Property": ("Properties", "B0001")}, work["lookups"])
        self.assertNotIn("Customer", work["fields"])          # lookups are resolved by the client
        self.assertEqual("通常", work["fields"]["WorkClass"])  # Choice passes through validated
        self.assertEqual(28060000, work["fields"]["Amount"])   # Currency becomes a number
        self.assertEqual("2026-05-19", work["fields"]["StartDate"])
        self.assertNotIn("ContractCode", work["fields"])       # empty values are omitted

    def test_cli_dry_run_default_touches_no_client_and_prints_no_values(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = loader.main(["--site", SITE, "--allowlist", str(self.allow),
                              "--schema", str(self.schema), "--sample-dir", str(self.sample)])
        self.assertEqual(0, rc)
        self.assertIn('"mode": "dry-run"', out.getvalue())
        self.assertNotIn("架空", out.getvalue())

    def test_cli_execute_is_refused(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = loader.main(["--site", SITE, "--allowlist", str(self.allow), "--execute",
                              "--schema", str(self.schema), "--sample-dir", str(self.sample)])
        self.assertEqual(1, rc)
        self.assertIn("EXECUTE_NOT_AVAILABLE", out.getvalue())


class ValidationNegativeTests(Workspace):
    def test_duplicate_id(self):
        self.rewrite("customers.csv", "C1002,", "C1001,")
        codes, _ = self.codes()
        self.assertIn("DUPLICATE_ID", codes)

    def test_orphan_reference(self):
        self.rewrite("properties.csv", ",C1001,C1001,", ",C9999,C9999,")
        codes, _ = self.codes()
        self.assertIn("ORPHAN_REFERENCE", codes)

    def test_code_mirror_mismatch(self):
        self.rewrite("properties.csv", ",C1001,C1001,", ",C1001,C1002,")
        codes, _ = self.codes()
        self.assertIn("CODE_MIRROR_MISMATCH", codes)

    def test_work_property_must_belong_to_work_customer(self):
        self.rewrite("work_history.csv", "W00001,C1001,C1001,", "W00001,C1002,C1002,")
        codes, _ = self.codes()
        self.assertIn("PROPERTY_CUSTOMER_MISMATCH", codes)

    def test_unknown_choice_value(self):
        self.rewrite("work_history.csv", "完成引渡済", "不明な状態")
        codes, _ = self.codes()
        self.assertIn("VALUE_INVALID", codes)

    def test_bad_date_and_number(self):
        self.rewrite("work_history.csv", "2026-05-19", "2026-13-40")
        self.rewrite("work_history.csv", "28060000", "12abc")
        codes, _ = self.codes()
        self.assertIn("VALUE_INVALID", codes)

    def test_header_mismatch(self):
        self.rewrite("customers.csv", "CustomerType", "CustomerKind")
        codes, _ = self.codes()
        self.assertIn("HEADER_MISMATCH", codes)

    def test_missing_csv(self):
        (self.sample / "properties.csv").unlink()
        codes, _ = self.codes()
        self.assertIn("CSV_MISSING", codes)

    def test_empty_csv_fails_closed(self):
        p = self.sample / "customers.csv"
        p.write_text(p.read_text(encoding="utf-8").splitlines()[0] + "\n", encoding="utf-8")
        codes, _ = self.codes()
        self.assertIn("EMPTY_INPUT", codes)

    def test_unmarked_synthetic_and_pii_pattern(self):
        self.rewrite("customers.csv", "(架空)", "", 1)
        self.rewrite("customers.csv", "C1002,", "C1002,", 1)
        self.rewrite("customers.csv", "草加市", "03-1234-5678", 1)
        codes, _ = self.codes()
        self.assertIn("NOT_MARKED_SYNTHETIC", codes)
        self.assertIn("PII_PATTERN", codes)

    def test_invalid_id_format(self):
        self.rewrite("customers.csv", "C1002,", "X1002,")
        codes, _ = self.codes()
        self.assertIn("ID_INVALID", codes)

    def test_missing_schema_fails_closed(self):
        self.schema.unlink()
        codes, _ = self.codes()
        self.assertIn("SCHEMA_INVALID", codes)

    def test_diagnostics_never_contain_row_values(self):
        self.rewrite("properties.csv", ",C1001,C1001,", ",C9999,C9999,")
        self.rewrite("customers.csv", "株式会社", "株式", 1)
        _, err = self.codes()
        text = str(err) + repr(err.findings)
        for secret in ("架空", "草加", "C9999,", "住建"):
            self.assertNotIn(secret, text)

    def test_cli_validation_failure_writes_no_plan(self):
        self.rewrite("customers.csv", "C1002,", "C1001,")
        out_file = self.tmp / "plan.json"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = loader.main(["--site", SITE, "--allowlist", str(self.allow), "--out", str(out_file),
                              "--schema", str(self.schema), "--sample-dir", str(self.sample)])
        self.assertEqual(1, rc)
        self.assertFalse(out_file.exists())
        self.assertIn("DUPLICATE_ID", out.getvalue())


class SiteGuardTests(Workspace):
    def run_cli(self, site, allow_text=None):
        if allow_text is not None:
            self.allow.write_text(allow_text, encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = loader.main(["--site", site, "--allowlist", str(self.allow),
                              "--schema", str(self.schema), "--sample-dir", str(self.sample)])
        return rc, out.getvalue()

    def test_allowlisted_site_passes(self):
        rc, _ = self.run_cli(SITE)
        self.assertEqual(0, rc)

    def test_unknown_site_refused(self):
        rc, out = self.run_cli("https://nojimak.sharepoint.com/sites/some-other-sandbox")
        self.assertEqual(1, rc)
        self.assertIn("SITE_REFUSED", out)

    def test_demo_misspelt_root_subsite_wildcard_encoding_port_refused(self):
        bad = [
            "https://nojimak.sharepoint.com/sites/nojima-crm-mock",
            "https://nojimak.sharepoint.com/sites/NOJIMA-CRM-MOCK/",
            "https://nojimak.sharepoint.com/sites/nojima%2Dcrm%2Dmock",
            "https://nojimak.sharepoint.com/sites/noijma-crm-sandbox",
            "https://nojimak.sharepoint.com/",
            SITE + "/sub",
            "https://nojimak.sharepoint.com/sites/*",
            "http://nojimak.sharepoint.com/sites/nojima-crm-sandbox",
            "https://nojimak.sharepoint.com:8443/sites/nojima-crm-sandbox",
            SITE + "?x=1",
            "",
        ]
        for url in bad:
            with self.subTest(url=url):
                rc, out = self.run_cli(url)
                self.assertEqual(1, rc)
                self.assertIn("SITE_REFUSED", out)

    def test_placeholder_allowlist_matches_nothing(self):
        rc, _ = self.run_cli(SITE, "https://<tenant>.sharepoint.com/sites/nojima-crm-sandbox\n")
        self.assertEqual(1, rc)

    def test_wildcard_or_demo_in_allowlist_rejected(self):
        for text in ("https://nojimak.sharepoint.com/sites/*\n",
                     "https://nojimak.sharepoint.com/sites/nojima-crm-mock\n"):
            with self.subTest(text=text):
                rc, _ = self.run_cli(SITE, text)
                self.assertEqual(1, rc)

    def test_missing_guard_fails_closed(self):
        original = site_guard.PROVISION
        site_guard.PROVISION = self.tmp / "absent.py"
        self.addCleanup(setattr, site_guard, "PROVISION", original)
        rc, out = self.run_cli(SITE)
        self.assertEqual(1, rc)
        self.assertIn("SITE_REFUSED", out)


class ExecuteTests(Workspace):
    def setUp(self):
        super().setUp()
        self.rows, _ = self.loaded()

    def test_creates_in_dependency_order_with_resolved_parents(self):
        c = FakeClient()
        summary = loader.execute(self.rows, c, SITE, APPROVAL)
        creates = [x[1] for x in c.calls if x[0] == "create"]
        self.assertEqual(["CustomersV1"] * 2 + ["Properties"] * 2 + ["WorkHistory"] * 2, creates)
        self.assertEqual([2, 2, 2], [summary[n]["created"] for n in ("CustomersV1", "Properties", "WorkHistory")])

    def test_rerun_is_idempotent(self):
        c = FakeClient()
        loader.execute(self.rows, c, SITE, APPROVAL)
        before = c.writes()
        second = loader.execute(self.rows, c, SITE, APPROVAL)
        self.assertEqual(before, c.writes())
        self.assertEqual(6, sum(v["skippedIdentical"] for v in second.values()))
        self.assertEqual(0, sum(v["created"] for v in second.values()))
        self.assertEqual(6, len(c.items))

    def test_partial_existing_state_creates_only_missing(self):
        c = FakeClient()
        first = self.rows["CustomersV1"][0]
        c.items[("CustomersV1", first["key"])] = first["hash"]
        summary = loader.execute(self.rows, c, SITE, APPROVAL)
        self.assertEqual(1, summary["CustomersV1"]["created"])
        self.assertEqual(1, summary["CustomersV1"]["skippedIdentical"])

    def test_conflict_aborts_before_any_write(self):
        c = FakeClient()
        c.items[("Properties", "B0001")] = "different-hash"
        with self.assertRaises(loader.LoaderError) as ctx:
            loader.execute(self.rows, c, SITE, APPROVAL)
        self.assertEqual([("CONFLICT", "Properties", "B0001")], ctx.exception.findings)
        self.assertEqual(0, c.writes())

    def test_changed_seed_after_load_is_a_conflict_not_an_update(self):
        c = FakeClient()
        loader.execute(self.rows, c, SITE, APPROVAL)
        self.rewrite("customers.csv", "法人", "個人")
        rows2, _ = self.loaded()
        writes = c.writes()
        with self.assertRaises(loader.LoaderError):
            loader.execute(rows2, c, SITE, APPROVAL)
        self.assertEqual(writes, c.writes())

    def test_failure_stops_later_lists(self):
        c = FakeClient(fail_on=("Properties", "B0001"))
        with self.assertRaises(loader.LoaderError) as ctx:
            loader.execute(self.rows, c, SITE, APPROVAL)
        self.assertEqual([("WRITE_FAILED", "Properties", "B0001")], ctx.exception.findings)
        self.assertFalse(any(k[0] == "WorkHistory" for k in c.items))
        self.assertEqual(2, len([k for k in c.items if k[0] == "CustomersV1"]))

    def test_missing_or_bad_approval_refused_without_calls(self):
        for ref in (None, "", "approved", "PO-APPROVED:"):
            with self.subTest(ref=ref):
                c = FakeClient()
                with self.assertRaises(loader.LoaderError):
                    loader.execute(self.rows, c, SITE, ref)
                self.assertEqual([], c.calls)

    def test_non_client_and_empty_plan_fail_closed(self):
        with self.assertRaises(loader.LoaderError):
            loader.execute(self.rows, object(), SITE, APPROVAL)
        for empty in ({}, {"CustomersV1": [], "Properties": [], "WorkHistory": []}, None):
            c = FakeClient()
            with self.assertRaises(loader.LoaderError):
                loader.execute(empty, c, SITE, APPROVAL)
            self.assertEqual([], c.calls)

    def test_client_errors_do_not_leak_values(self):
        class Boom(FakeClient):
            def get_row_hash(self, list_name, key):
                raise ClientError("secret-value-xyz")
        with self.assertRaises(loader.LoaderError) as ctx:
            loader.execute(self.rows, Boom(), SITE, APPROVAL)
        self.assertNotIn("secret-value-xyz", str(ctx.exception) + repr(ctx.exception.findings))


class StaticSafetyTests(unittest.TestCase):
    def test_no_network_or_process_code_in_loader_package(self):
        banned = ("import socket", "urllib.request", "http.client", "requests", "Connect-PnP",
                  "subprocess", "import ssl", "smtplib", "ftplib", "os.system", "Invoke-")
        for path in LOADER_DIR.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            for word in banned:
                with self.subTest(file=path.name, word=word):
                    self.assertNotIn(word, text)

    def test_client_interface_is_abstract(self):
        with self.assertRaises(TypeError):
            Client()


@unittest.skipUnless((ROOT / "provisioning" / "sample" / "customers.csv").is_file()
                     and (ROOT / "provisioning" / "schema" / "lists.json").is_file(),
                     "repo sample/schema not present (PR #25 not merged in this tree)")
class RepoSampleTests(unittest.TestCase):
    def test_real_sample_validates_and_loads_into_fake(self):
        rows, manifest = loader.validate()  # also runs tools/dq/validate_seed.py when present
        self.assertEqual({"CustomersV1": 13, "Properties": 20, "WorkHistory": 20}, manifest["rowCounts"])
        c = FakeClient()
        loader.execute(rows, c, SITE, APPROVAL)
        self.assertEqual(53, c.writes())
        self.assertEqual(0, sum(v["created"] for v in loader.execute(rows, c, SITE, APPROVAL).values()))


@unittest.skipUnless((ROOT / "tools" / "provision" / "provision.py").is_file(), "provision.py absent")
class GuardParityTests(unittest.TestCase):
    def test_wrapper_matches_provisioning_guard(self):
        allow = site_guard.parse_allowlist(SITE + "\n")
        for url in (SITE, SITE + "/", SITE.upper().replace("HTTPS", "https"),
                    "https://nojimak.sharepoint.com/sites/nojima-crm-mock",
                    "https://nojimak.sharepoint.com/", "http://x/sites/y"):
            with self.subTest(url=url):
                try:
                    got = site_guard.check_site(url, allow)
                except site_guard.GuardError:
                    got = None
                self.assertEqual(got is not None, url.lower().rstrip("/") == SITE)


if __name__ == "__main__":
    unittest.main(verbosity=1)
