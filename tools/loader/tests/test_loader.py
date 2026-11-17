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
        self.site = loader.authorize_site(SITE, self.allow)

    def test_creates_in_dependency_order_with_resolved_parents(self):
        c = FakeClient()
        summary = loader.execute(self.rows, c, self.site, APPROVAL)
        creates = [x[1] for x in c.calls if x[0] == "create"]
        self.assertEqual(["CustomersV1"] * 2 + ["Properties"] * 2 + ["WorkHistory"] * 2, creates)
        self.assertEqual([2, 2, 2], [summary[n]["created"] for n in ("CustomersV1", "Properties", "WorkHistory")])

    def test_rerun_is_idempotent(self):
        c = FakeClient()
        loader.execute(self.rows, c, self.site, APPROVAL)
        before = c.writes()
        second = loader.execute(self.rows, c, self.site, APPROVAL)
        self.assertEqual(before, c.writes())
        self.assertEqual(6, sum(v["skippedIdentical"] for v in second.values()))
        self.assertEqual(0, sum(v["created"] for v in second.values()))
        self.assertEqual(6, len(c.items))

    def test_partial_existing_state_creates_only_missing(self):
        c = FakeClient()
        first = self.rows["CustomersV1"][0]
        c.items[("CustomersV1", first["key"])] = first["hash"]
        summary = loader.execute(self.rows, c, self.site, APPROVAL)
        self.assertEqual(1, summary["CustomersV1"]["created"])
        self.assertEqual(1, summary["CustomersV1"]["skippedIdentical"])

    def test_conflict_aborts_before_any_write(self):
        c = FakeClient()
        c.items[("Properties", "B0001")] = "different-hash"
        with self.assertRaises(loader.LoaderError) as ctx:
            loader.execute(self.rows, c, self.site, APPROVAL)
        self.assertEqual([("CONFLICT", "Properties", "B0001")], ctx.exception.findings)
        self.assertEqual(0, c.writes())

    def test_changed_seed_after_load_is_a_conflict_not_an_update(self):
        c = FakeClient()
        loader.execute(self.rows, c, self.site, APPROVAL)
        self.rewrite("customers.csv", "法人", "個人")
        rows2, _ = self.loaded()
        writes = c.writes()
        with self.assertRaises(loader.LoaderError):
            loader.execute(rows2, c, self.site, APPROVAL)
        self.assertEqual(writes, c.writes())

    def test_failure_stops_later_lists(self):
        c = FakeClient(fail_on=("Properties", "B0001"))
        with self.assertRaises(loader.LoaderError) as ctx:
            loader.execute(self.rows, c, self.site, APPROVAL)
        self.assertEqual([("WRITE_FAILED", "Properties", "B0001")], ctx.exception.findings)
        self.assertFalse(any(k[0] == "WorkHistory" for k in c.items))
        self.assertEqual(2, len([k for k in c.items if k[0] == "CustomersV1"]))

    def test_missing_or_bad_approval_refused_without_calls(self):
        for ref in (None, "", "approved", "PO-APPROVED:"):
            with self.subTest(ref=ref):
                c = FakeClient()
                with self.assertRaises(loader.LoaderError):
                    loader.execute(self.rows, c, self.site, ref)
                self.assertEqual([], c.calls)

    def test_non_client_and_empty_plan_fail_closed(self):
        with self.assertRaises(loader.LoaderError):
            loader.execute(self.rows, object(), self.site, APPROVAL)
        for empty in ({}, {"CustomersV1": [], "Properties": [], "WorkHistory": []}, None):
            c = FakeClient()
            with self.assertRaises(loader.LoaderError):
                loader.execute(empty, c, self.site, APPROVAL)
            self.assertEqual([], c.calls)

    def test_client_errors_do_not_leak_values(self):
        class Boom(FakeClient):
            def get_row_hash(self, list_name, key):
                raise ClientError("secret-value-xyz")
        with self.assertRaises(loader.LoaderError) as ctx:
            loader.execute(self.rows, Boom(), self.site, APPROVAL)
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
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            allow = Path(d) / "allow.txt"
            allow.write_text(SITE + "\n", encoding="utf-8")
            site = loader.authorize_site(SITE, allow)
            c = FakeClient()
            loader.execute(rows, c, site, APPROVAL)
            self.assertEqual(53, c.writes())
            self.assertEqual(0, sum(v["created"] for v in loader.execute(rows, c, site, APPROVAL).values()))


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


class VerifiedSiteTests(Workspace):
    """execute() accepts only a site capability minted by the guard."""

    def setUp(self):
        super().setUp()
        self.rows, _ = self.loaded()

    def test_capability_cannot_be_constructed_directly(self):
        with self.assertRaises(site_guard.GuardError):
            site_guard.VerifiedSite(SITE, [SITE])

    def test_unlisted_site_cannot_be_minted(self):
        for url in (SITE + "x", "https://nojimak.sharepoint.com/sites/nojima-crm-mock", "https://nojimak.sharepoint.com/"):
            with self.subTest(url=url), self.assertRaises(site_guard.GuardError):
                site_guard.verify_site(url, self.allow)

    def test_capability_is_immutable(self):
        site = loader.authorize_site(SITE, self.allow)
        with self.assertRaises(AttributeError):
            site.canonical = "https://evil.example/sites/x"

    def test_execute_refuses_non_capabilities_with_zero_calls(self):
        forged = object.__new__(site_guard.VerifiedSite)  # no canonical/patterns set
        for bad in (SITE, None, {"canonical": SITE}, forged):
            with self.subTest(bad=type(bad).__name__):
                c = FakeClient()
                with self.assertRaises(loader.LoaderError) as ctx:
                    loader.execute(self.rows, c, bad, APPROVAL)
                self.assertEqual([("APPROVAL_OR_SITE_REFUSED", "-", "-")], ctx.exception.findings)
                self.assertEqual([], c.calls)

    def test_capability_that_no_longer_verifies_is_refused(self):
        # token-minted capability whose canonical is not on its own allowlist (tampered/forged)
        site = site_guard.VerifiedSite("https://nojimak.sharepoint.com/sites/other-sandbox", [SITE],
                                       _token=site_guard._TOKEN)
        c = FakeClient()
        with self.assertRaises(loader.LoaderError):
            loader.execute(self.rows, c, site, APPROVAL)
        self.assertEqual([], c.calls)


class RowRevalidationTests(Workspace):
    """execute() re-validates rows itself; a tampered plan makes ZERO client calls."""

    def setUp(self):
        super().setUp()
        self.rows, _ = self.loaded()
        self.site = loader.authorize_site(SITE, self.allow)

    def tampered(self, fn):
        import copy
        rows = loader.ValidatedRows(copy.deepcopy(dict(self.rows)), _token=loader._ROWS_TOKEN)
        fn(rows)
        return rows

    def refused(self, fn, code):
        rows = self.tampered(fn)
        c = FakeClient()
        with self.assertRaises(loader.LoaderError) as ctx:
            loader.execute(rows, c, self.site, APPROVAL)
        self.assertIn(code, {f[0] for f in ctx.exception.findings}, ctx.exception.findings)
        self.assertEqual([], c.calls, "a tampered plan must not reach the client")

    def test_plain_dict_and_forged_validated_rows(self):
        c = FakeClient()
        with self.assertRaises(loader.LoaderError):
            loader.execute(dict(self.rows), c, self.site, APPROVAL)
        with self.assertRaises(loader.LoaderError):
            loader.ValidatedRows(dict(self.rows))
        self.assertEqual([], c.calls)

    def test_tampered_rows_are_refused(self):
        r = lambda rows: rows["CustomersV1"][0]
        self.refused(lambda rows: r(rows).__setitem__("hash", "0" * 64), "HASH_MISMATCH")
        self.refused(lambda rows: r(rows)["fields"].__setitem__("Area", "別の値"), "HASH_MISMATCH")
        self.refused(lambda rows: r(rows).__setitem__("key", "B0001"), "ID_INVALID")
        self.refused(lambda rows: r(rows).__setitem__("key", "forged"), "ID_INVALID")
        self.refused(lambda rows: r(rows).__setitem__("extra", 1), "ROW_SHAPE")
        self.refused(lambda rows: r(rows).pop("hash"), "ROW_SHAPE")
        self.refused(lambda rows: rows["CustomersV1"].append(dict(r(rows))), "DUPLICATE_ID")
        self.refused(lambda rows: r(rows)["fields"].__setitem__("Title", ["x"]), "FIELDS_INVALID")
        self.refused(lambda rows: r(rows)["fields"].pop("Title"), "FIELDS_INVALID")
        self.refused(lambda rows: r(rows)["fields"].__setitem__("Flag", True), "FIELDS_INVALID")
        self.refused(lambda rows: rows["CustomersV1"].__setitem__(0, "not-a-row"), "ROW_SHAPE")

    def test_tampered_lookups_are_refused(self):
        p = lambda rows: rows["Properties"][0]
        self.refused(lambda rows: p(rows)["lookups"].__setitem__("Customer", ("CustomersV1", "C9999")), "ORPHAN_REFERENCE")
        self.refused(lambda rows: p(rows)["lookups"].__setitem__("Customer", ("Properties", "B0001")), "LOOKUP_INVALID")
        self.refused(lambda rows: p(rows)["lookups"].__setitem__("Evil", ("CustomersV1", "C1001")), "LOOKUP_INVALID")
        self.refused(lambda rows: p(rows)["lookups"].__setitem__("Customer", "C1001"), "LOOKUP_INVALID")
        self.refused(lambda rows: p(rows)["fields"].__setitem__("CustomerCode", "C1002"), "CODE_MIRROR_MISMATCH")

    def test_work_property_must_belong_to_work_customer(self):
        def move(rows):
            w = rows["WorkHistory"][0]
            w["lookups"]["Customer"] = ("CustomersV1", "C1002")
            w["fields"]["CustomerCode"] = "C1002"
            w["hash"] = loader.row_hash(w["fields"], w["lookups"])
        self.refused(move, "PROPERTY_CUSTOMER_MISMATCH")

    def test_structure_limits(self):
        self.refused(lambda rows: rows.pop("Properties"), "ROWS_INVALID")
        self.refused(lambda rows: rows.__setitem__("Extra", []), "ROWS_INVALID")
        self.refused(lambda rows: rows.__setitem__("WorkHistory", "x"), "ROWS_INVALID")
        old = loader.MAX_ROWS_PER_LIST
        loader.MAX_ROWS_PER_LIST = 1
        self.addCleanup(setattr, loader, "MAX_ROWS_PER_LIST", old)
        self.refused(lambda rows: None, "ROWS_INVALID")


class PostConnectVerificationTests(Workspace):
    """Any client must be verified AFTER connecting and BEFORE its first read/write (PR #42 idea)."""

    def setUp(self):
        super().setUp()
        self.rows, _ = self.loaded()
        self.site = loader.authorize_site(SITE, self.allow)

    def test_redirected_or_wrong_site_is_refused_before_any_read_or_write(self):
        for url in ("https://nojimak.sharepoint.com/sites/nojima-crm-mock",
                    "https://other.sharepoint.com/sites/nojima-crm-sandbox",
                    SITE + "/SitePages/Home.aspx", "", "http://nojimak.sharepoint.com/sites/nojima-crm-sandbox"):
            with self.subTest(url=url):
                c = FakeClient(connected_url=url)
                with self.assertRaises(loader.LoaderError) as ctx:
                    loader.execute(self.rows, c, self.site, APPROVAL)
                self.assertEqual([("CONNECTED_SITE_MISMATCH", "-", "-")], ctx.exception.findings)
                self.assertEqual(0, c.reads_or_writes())
                self.assertEqual([], list(c.items))
                self.assertFalse(c.connected)
                self.assertIn(("disconnect", "-", "-"), c.calls)

    def test_non_string_or_failing_verification_is_refused(self):
        class NoneUrl(FakeClient):
            def connected_site_url(self):
                return None

        class Raises(FakeClient):
            def connected_site_url(self):
                raise ClientError("cannot read")
        for cls in (NoneUrl, Raises):
            with self.subTest(cls=cls.__name__):
                c = cls()
                with self.assertRaises(loader.LoaderError):
                    loader.execute(self.rows, c, self.site, APPROVAL)
                self.assertEqual(0, c.reads_or_writes())
                self.assertFalse(c.connected)

    def test_equivalent_spellings_of_the_verified_site_pass(self):
        for url in (SITE, SITE + "/", SITE.upper().replace("HTTPS", "https")):
            with self.subTest(url=url):
                c = FakeClient(connected_url=url)
                loader.execute(self.rows, c, self.site, APPROVAL)
                self.assertEqual(6, c.writes())

    def test_call_order_and_disconnect_always(self):
        c = FakeClient()
        loader.execute(self.rows, c, self.site, APPROVAL)
        verbs = [v for v, _, _ in c.calls]
        self.assertEqual(["connect", "verify"], verbs[:2])
        self.assertEqual("disconnect", verbs[-1])
        self.assertLess(verbs.index("verify"), verbs.index("get"))
        self.assertLess(max(i for i, v in enumerate(verbs) if v == "get"), verbs.index("create"))
        failing = FakeClient(fail_on=("Properties", "B0001"))
        with self.assertRaises(loader.LoaderError):
            loader.execute(self.rows, failing, self.site, APPROVAL)
        self.assertEqual("disconnect", failing.calls[-1][0])
        self.assertFalse(failing.connected)

    def test_connect_failure_fails_closed(self):
        class NoConnect(FakeClient):
            def connect(self, canonical_site):
                raise ClientError("no")
        c = NoConnect()
        with self.assertRaises(loader.LoaderError) as ctx:
            loader.execute(self.rows, c, self.site, APPROVAL)
        self.assertEqual([("CONNECT_FAILED", "-", "-")], ctx.exception.findings)
        self.assertEqual(0, c.reads_or_writes())

    def test_client_must_implement_the_verification_hooks(self):
        class Incomplete(Client):
            def get_row_hash(self, list_name, key):
                return None

            def create_item(self, list_name, key, fields, lookups, row_hash):
                pass
        with self.assertRaises(TypeError):
            Incomplete()

    def test_fake_client_refuses_io_when_not_connected(self):
        c = FakeClient()
        with self.assertRaises(ClientError):
            c.get_row_hash("CustomersV1", "C1001")
        with self.assertRaises(ClientError):
            c.create_item("CustomersV1", "C1001", {"Title": "x"}, {}, "h")


class MutationResistanceTests(Workspace):
    """Delete a guard line from a COPY of loader.py: the unmutated code must refuse where the mutant
    allows. Proves the tests above are not vacuous and that each gate is load-bearing."""

    def mutant(self, old, new=""):
        import importlib.util
        text = (LOADER_DIR / "loader.py").read_text(encoding="utf-8")
        self.assertIn(old, text, "mutation target not found; update this test with the code")
        path = self.tmp / "loader_mut.py"
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        spec = importlib.util.spec_from_file_location("loader_mut_%d" % abs(hash(old)), path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_gate_order_in_source(self):
        src = (LOADER_DIR / "loader.py").read_text(encoding="utf-8")
        body = src[src.index("def execute("):src.index("def _load(")]
        marks = ["site_guard.check_approval(approval_ref)", "site_guard.recheck(site)", "check_rows(rows)",
                 "client.connect(site.canonical)", "_verify_connected_site(client, site)", "return _load(rows, client)"]
        pos = [body.index(m) for m in marks]
        self.assertEqual(sorted(pos), pos)

    def test_removing_post_connect_verification_lets_a_redirect_write(self):
        mut = self.mutant("        _verify_connected_site(client, site)\n")
        rows, _ = mut.validate(self.schema, self.sample, use_dq=False)
        site = loader.authorize_site(SITE, self.allow)
        redirected = "https://other.sharepoint.com/sites/nojima-crm-sandbox"
        bad = FakeClient(connected_url=redirected)
        mut.execute(rows, bad, site, APPROVAL)
        self.assertEqual(6, bad.writes(), "mutant should have written (that is what the real gate prevents)")
        good = FakeClient(connected_url=redirected)
        real_rows, _ = self.loaded()
        with self.assertRaises(loader.LoaderError):
            loader.execute(real_rows, good, site, APPROVAL)
        self.assertEqual(0, good.writes())

    def test_removing_site_recheck_accepts_a_forged_capability(self):
        mut = self.mutant("        site_guard.recheck(site)\n")
        rows, _ = mut.validate(self.schema, self.sample, use_dq=False)
        forged = site_guard.VerifiedSite("https://nojimak.sharepoint.com/sites/other-sandbox", [SITE],
                                         _token=site_guard._TOKEN)
        c = FakeClient(connected_url="https://nojimak.sharepoint.com/sites/other-sandbox")
        with self.assertRaises(Exception):
            mut.execute(rows, c, forged, APPROVAL)  # post-connect check still stops it (defence in depth)...
        self.assertEqual(0, c.writes())
        # ...but without the recheck the capability reaches connect(); the real code never connects:
        real, _ = self.loaded()
        c2 = FakeClient()
        with self.assertRaises(loader.LoaderError):
            loader.execute(real, c2, forged, APPROVAL)
        self.assertEqual([], c2.calls)
        self.assertTrue(any(v == "connect" for v, _, _ in c.calls))

    def test_removing_row_revalidation_lets_tampered_rows_through(self):
        mut = self.mutant("    check_rows(rows)\n\n    try:\n        client.connect", "\n    try:\n        client.connect")
        rows, _ = mut.validate(self.schema, self.sample, use_dq=False)
        rows["Properties"][0]["lookups"]["Customer"] = ("CustomersV1", "C9999")  # orphan, stale hash
        site = loader.authorize_site(SITE, self.allow)
        c = FakeClient()
        try:
            mut.execute(rows, c, site, APPROVAL)
        except Exception:
            pass
        self.assertGreater(c.reads_or_writes(), 0, "mutant reaches the client with a tampered plan")
        real, _ = self.loaded()
        real["Properties"][0]["lookups"]["Customer"] = ("CustomersV1", "C9999")
        c2 = FakeClient()
        with self.assertRaises(loader.LoaderError):
            loader.execute(real, c2, site, APPROVAL)
        self.assertEqual([], c2.calls)

    def test_removing_the_cli_site_check_is_detected(self):
        mut = self.mutant("        site = authorize_site(args.site, args.allowlist)\n",
                          "        site = type('S', (), {'canonical': args.site})()\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = mut.main(["--site", "https://nojimak.sharepoint.com/sites/nojima-crm-mock", "--allowlist", str(self.allow),
                           "--schema", str(self.schema), "--sample-dir", str(self.sample)])
        self.assertEqual(0, rc, "mutant accepts the demo site")
        out2 = io.StringIO()
        with contextlib.redirect_stdout(out2):
            rc2 = loader.main(["--site", "https://nojimak.sharepoint.com/sites/nojima-crm-mock", "--allowlist", str(self.allow),
                               "--schema", str(self.schema), "--sample-dir", str(self.sample)])
        self.assertEqual(1, rc2)


class ImportPolicyTests(unittest.TestCase):
    """AST-based policy (not string matching): the package may only import a small allowlist."""

    ALLOWED = {"argparse", "csv", "hashlib", "importlib.util", "json", "re", "sys", "datetime", "decimal",
               "pathlib", "abc", "client", "site_guard"}
    BANNED_NAME_CALLS = {"eval", "exec", "compile", "__import__", "open_url"}
    BANNED_ATTR_CALLS = {"system", "popen", "Popen", "run", "urlopen", "check_output", "call"}

    def test_imports_and_calls(self):
        import ast
        for path in sorted(LOADER_DIR.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [(node.module or "")]
                else:
                    names = []
                for n in names:
                    with self.subTest(file=path.name, module=n):
                        self.assertTrue(n in self.ALLOWED or n.split(".")[0] in {"datetime", "decimal", "pathlib", "abc"}, n)
                if isinstance(node, ast.Call):
                    fn = node.func
                    if isinstance(fn, ast.Name):
                        with self.subTest(file=path.name, call=fn.id):
                            self.assertNotIn(fn.id, self.BANNED_NAME_CALLS)
                    elif isinstance(fn, ast.Attribute):
                        with self.subTest(file=path.name, call=fn.attr):
                            self.assertNotIn(fn.attr, self.BANNED_ATTR_CALLS)


class CliRobustnessTests(Workspace):
    def run_cli(self, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = loader.main(["--site", SITE, "--allowlist", str(self.allow),
                              "--schema", str(self.schema), "--sample-dir", str(self.sample), *extra])
        return rc, out.getvalue()

    def test_malformed_allowlist_line_is_never_echoed(self):
        self.allow.write_text("https://SECRET-HOST-XYZ.example/sites/*\n", encoding="utf-8")
        rc, out = self.run_cli()
        self.assertEqual(1, rc)
        self.assertNotIn("SECRET", out)
        self.assertIn("SITE_REFUSED", out)

    def test_invalid_utf8_allowlist_and_csv(self):
        self.allow.write_bytes(b"\xff\xfe\x00bad")
        rc, out = self.run_cli()
        self.assertEqual(1, rc)
        self.assertIn("SITE_REFUSED", out)
        self.allow.write_text(SITE + "\n", encoding="utf-8")
        (self.sample / "customers.csv").write_bytes(b"\xff\xfe\x00bad")
        rc, out = self.run_cli()
        self.assertEqual(1, rc)
        self.assertIn("CSV_UNREADABLE", out)

    def test_bom_and_crlf_csv_is_accepted(self):
        for name in ("customers.csv", "properties.csv", "work_history.csv"):
            p = self.sample / name
            text = p.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\n", "\r\n")
            p.write_bytes(("﻿" + text).encode("utf-8"))
        rc, out = self.run_cli()
        self.assertEqual(0, rc, out)

    def test_read_oserror_becomes_value_free_finding(self):
        original = loader.read_csv

        def boom(path):
            raise OSError("disk says SECRET-PATH-123")
        loader.read_csv = boom
        self.addCleanup(setattr, loader, "read_csv", original)
        rc, out = self.run_cli()
        self.assertEqual(1, rc)
        self.assertIn("CSV_UNREADABLE", out)
        self.assertNotIn("SECRET", out)

    def test_unwritable_out_path_is_controlled(self):
        rc, out = self.run_cli("--out", str(self.tmp))  # a directory
        self.assertEqual(1, rc)
        self.assertIn("could not be written", out)


if __name__ == "__main__":
    unittest.main(verbosity=1)
