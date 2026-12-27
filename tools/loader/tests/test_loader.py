"""Offline tests for the guarded synthetic seed loader. No network, no tenant, no git refs.

Site-guard tests need tools/provision/provision.py (PR #24): without it they FAIL (fail closed)
rather than skip, because the loader refuses every site when the guard is missing.
Run: python -I tools/loader/tests/test_loader.py
"""
import contextlib
import csv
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
        # test seams: execute() reads the committed allowlist/schema/sample from these module globals
        seams = (site_guard.ALLOWLIST_PATH, loader.DEFAULT_SCHEMA, loader.DEFAULT_SAMPLE)
        site_guard.ALLOWLIST_PATH, loader.DEFAULT_SCHEMA, loader.DEFAULT_SAMPLE = self.allow, self.schema, self.sample
        self.addCleanup(lambda: (setattr(site_guard, "ALLOWLIST_PATH", seams[0]),
                                 setattr(loader, "DEFAULT_SCHEMA", seams[1]),
                                 setattr(loader, "DEFAULT_SAMPLE", seams[2])))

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
        self.assertEqual(["CustomersV1", "Properties", "WorkHistory", "ActivityLogs", "Payments", "Opportunities", "Contracts"], [l["list"] for l in plan["lists"]])
        self.assertEqual([1, 2, 3, 4, 5, 6, 7], [l["order"] for l in plan["lists"]])
        self.assertEqual([30, 30, 30, 30, 33, 70, 11], [l["rows"] for l in plan["lists"]])
        self.assertEqual([30, 30, 30, 0, 0, 0, 0], [l["wouldCreate"] for l in plan["lists"]])   # plan-only lists are never written
        self.assertEqual(30, len(plan["lists"][0]["ids"]))
        self.assertEqual(["C1001", "C1002", "C1003"], plan["lists"][0]["ids"][:3])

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
        self.rewrite("work_history.csv", "引き渡し", "不明な状態")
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
    """execute(client, site_url, approval_ref): trust is re-derived from raw inputs on every call."""

    def run_exec(self, client, site=SITE, approval=APPROVAL):
        return loader.execute(client, site, approval)

    def test_creates_in_dependency_order(self):
        c = FakeClient()
        summary = self.run_exec(c)
        creates = [x[1] for x in c.calls if x[0] == "create"]
        self.assertEqual(["CustomersV1"] * 30 + ["Properties"] * 30 + ["WorkHistory"] * 30, creates)
        self.assertEqual([30, 30, 30], [summary[n]["created"] for n in ("CustomersV1", "Properties", "WorkHistory")])
        self.assertNotIn("ActivityLogs", summary)                      # plan-only: execute() does not write the new list

    def test_rerun_is_idempotent(self):
        c = FakeClient()
        self.run_exec(c)
        before = c.writes()
        second = self.run_exec(c)
        self.assertEqual(before, c.writes())
        self.assertEqual(90, sum(v["skippedIdentical"] for v in second.values()))
        self.assertEqual(90, len(c.items))

    def test_partial_existing_state_creates_only_missing(self):
        c = FakeClient()
        rows, _ = self.loaded()
        first = rows["CustomersV1"][0]
        c.items[("CustomersV1", first["key"])] = first["hash"]
        summary = self.run_exec(c)
        self.assertEqual(29, summary["CustomersV1"]["created"])
        self.assertEqual(1, summary["CustomersV1"]["skippedIdentical"])

    def test_conflict_aborts_before_any_write(self):
        c = FakeClient()
        c.items[("Properties", "B0001")] = "different-hash"
        with self.assertRaises(loader.LoaderError) as ctx:
            self.run_exec(c)
        self.assertEqual([("CONFLICT", "Properties", "B0001")], ctx.exception.findings)
        self.assertEqual(0, c.writes())

    def test_changed_seed_after_load_is_a_conflict_not_an_update(self):
        c = FakeClient()
        self.run_exec(c)
        self.rewrite("customers.csv", "法人", "個人")
        writes = c.writes()
        with self.assertRaises(loader.LoaderError):
            self.run_exec(c)
        self.assertEqual(writes, c.writes())

    def test_failure_stops_later_lists(self):
        c = FakeClient(fail_on=("Properties", "B0001"))
        with self.assertRaises(loader.LoaderError) as ctx:
            self.run_exec(c)
        self.assertEqual([("WRITE_FAILED", "Properties", "B0001")], ctx.exception.findings)
        self.assertFalse(any(k[0] == "WorkHistory" for k in c.items))
        self.assertEqual("disconnect", c.calls[-1][0])

    def test_bad_approval_refused_without_calls(self):
        for ref in (None, "", "approved", "PO-APPROVED:", 5):
            with self.subTest(ref=ref):
                c = FakeClient()
                with self.assertRaises(loader.LoaderError):
                    self.run_exec(c, approval=ref)
                self.assertEqual([], c.calls)

    def test_non_client_refused(self):
        with self.assertRaises(loader.LoaderError):
            loader.execute(object(), SITE, APPROVAL)

    def test_invalid_input_files_fail_closed_with_zero_calls(self):
        for mutate in (lambda: self.rewrite("customers.csv", "C1002,", "C1001,"),          # duplicate ID
                       lambda: self.rewrite("properties.csv", ",C1001,C1001,", ",C9999,C9999,"),  # orphan
                       lambda: self.rewrite("work_history.csv", "引き渡し", "不明な状態"),         # bad Choice
                       lambda: (self.sample / "properties.csv").unlink(),
                       lambda: self.schema.unlink()):
            self.setUp()
            mutate()
            c = FakeClient()
            with self.subTest():
                with self.assertRaises(loader.LoaderError):
                    self.run_exec(c)
                self.assertEqual([], c.calls)

    def test_signature_has_no_caller_supplied_trust(self):
        import inspect
        self.assertEqual(["client", "site_url", "approval_ref"], list(inspect.signature(loader.execute).parameters))
        for extra in ({"patterns": [SITE]}, {"allowlist": [SITE]}, {"rows": {}}, {"site": SITE}):
            with self.subTest(extra=list(extra)), self.assertRaises(TypeError):
                loader.execute(FakeClient(), SITE, APPROVAL, **extra)

    def test_client_exception_text_never_leaks(self):
        secret = "RAW-SECRET-TEXT"

        def hostile(method):
            class Hostile(FakeClient):
                pass
            setattr(Hostile, method, lambda self, *a, **k: (_ for _ in ()).throw(ClientError(secret)))
            return Hostile()
        for method in ("connect", "connected_site_url", "disconnect", "get_row_hash", "create_item"):
            with self.subTest(method=method):
                c = hostile(method)
                try:
                    self.run_exec(c)
                    self.assertEqual("disconnect", method, "only a failing disconnect after success is swallowed")
                except loader.LoaderError as e:
                    import traceback
                    text = "".join(traceback.format_exception(type(e), e, e.__traceback__)) + repr(e.findings)
                    self.assertNotIn(secret, text)
                    self.assertNotIn(secret, str(e))
                    self.assertIsNone(e.__cause__)
                    self.assertTrue(e.__suppress_context__ or e.__context__ is None)
        # non-ClientError exceptions from a client are contained the same way
        class Weird(FakeClient):
            def disconnect(self):
                raise RuntimeError(secret)
        with self.assertRaises(loader.LoaderError) as ctx:
            self.run_exec(Weird(connected_url="https://other.sharepoint.com/sites/x"))
        self.assertNotIn(secret, str(ctx.exception) + repr(ctx.exception.findings))


class SiteForgeryTests(Workspace):
    """Lane B's forgery attempts. None of them can make execute() write: it ignores every object the
    caller built and re-checks a plain string against the committed allowlist itself."""

    UNLISTED = "https://other.sharepoint.com/sites/attacker-sandbox"

    def attempt(self, site):
        c = FakeClient()
        with self.assertRaises(loader.LoaderError) as ctx:
            loader.execute(c, site, APPROVAL)
        self.assertEqual("SITE_REFUSED", ctx.exception.findings[0][0])
        self.assertEqual([], c.calls)
        self.assertEqual(0, c.writes())

    def test_unlisted_and_demo_urls_refused(self):
        for url in (self.UNLISTED, "https://nojimak.sharepoint.com/sites/nojima-crm-mock", SITE + "x",
                    "https://nojimak.sharepoint.com/", ""):
            with self.subTest(url=url):
                self.attempt(url)

    def test_forged_capability_objects_are_refused(self):
        class Forged:
            canonical = self.UNLISTED
            patterns = (self.UNLISTED,)

            def __str__(self):
                return self.UNLISTED
        forged_new = object.__new__(Forged)
        for obj in (Forged(), forged_new, {"canonical": self.UNLISTED}, (self.UNLISTED,), None, b"x", 5):
            with self.subTest(obj=type(obj).__name__):
                self.attempt(obj)

    def test_object_setattr_and_copy_and_pickle_of_forged_objects_are_refused(self):
        import copy
        import pickle

        class Cap:
            __slots__ = ("canonical", "patterns")
        cap = object.__new__(Cap)
        object.__setattr__(cap, "canonical", self.UNLISTED)
        object.__setattr__(cap, "patterns", (self.UNLISTED,))
        for variant in (cap, copy.copy(cap), copy.deepcopy(cap)):
            self.attempt(variant)
        self.attempt(pickle.loads(pickle.dumps(self.UNLISTED)) + "")  # a real str round-trips as a str
        with self.assertRaises(Exception):
            pickle.dumps(cap)  # slots without __getstate__: not even picklable by default protocol 0/1

    def test_str_subclass_with_spoofed_behaviour_is_refused(self):
        class Spoof(str):
            def lower(self):
                return SITE

            def startswith(self, *a, **k):
                return True

            def strip(self, *a, **k):
                return SITE
        self.attempt(Spoof(self.UNLISTED))

    def test_pattern_injection_is_impossible(self):
        c = FakeClient()
        with self.assertRaises(TypeError):
            loader.execute(c, self.UNLISTED, APPROVAL, patterns=[self.UNLISTED])
        # an allowlist line smuggled through the site string cannot extend the allowlist
        self.attempt(SITE + "\n" + self.UNLISTED)
        self.attempt(self.UNLISTED + "\nhttps://nojimak.sharepoint.com/sites/nojima-crm-sandbox")

    def test_allowlist_is_read_fresh_each_call_toctou(self):
        c = FakeClient()
        loader.execute(c, SITE, APPROVAL)
        self.allow.write_text("https://nojimak.sharepoint.com/sites/other-sandbox\n", encoding="utf-8")
        c2 = FakeClient()
        with self.assertRaises(loader.LoaderError):
            loader.execute(c2, SITE, APPROVAL)
        self.assertEqual([], c2.calls)

    def test_committed_allowlist_is_the_default_and_only_approved_sandbox(self):
        committed = Path(site_guard.__file__).resolve().parents[1] / "provision" / "allowed_sites.txt"
        site_guard.ALLOWLIST_PATH = committed  # production default
        for bad in ("https://nojimak.sharepoint.com/sites/nojima-crm-mock",
                    "https://nojimak.sharepoint.com", "https://nojimak.sharepoint.com/sites/noijma-crm-sandbox"):
            c = FakeClient()
            with self.assertRaises(loader.LoaderError):
                loader.execute(c, bad, APPROVAL)
            self.assertEqual([], c.calls)


class DataForgeryTests(Workspace):
    """There is no rows parameter; data is rebuilt from the committed schema + CSVs inside execute()."""

    def test_schema_unknown_field_or_choice_cannot_reach_the_client(self):
        # a CSV column the schema does not know -> header mismatch, nothing is sent
        self.rewrite("customers.csv", "CustomerType", "CustomerType,Injected", 1)
        c = FakeClient()
        with self.assertRaises(loader.LoaderError):
            loader.execute(c, SITE, APPROVAL)
        self.assertEqual([], c.calls)

    def test_payload_contains_only_schema_fields(self):
        seen = []

        class Spy(FakeClient):
            def create_item(self, list_name, key, fields, lookups, row_hash):
                seen.append((list_name, set(fields)))
                super().create_item(list_name, key, fields, lookups, row_hash)
        loader.execute(Spy(), SITE, APPROVAL)
        schema = json.loads(self.schema.read_text(encoding="utf-8"))
        allowed = {l["internalName"]: {f["internalName"] for f in l["fields"] if f["type"] != "Lookup"} | {"Title"}
                   for l in schema["lists"]}
        for name, fields in seen:
            self.assertLessEqual(fields, allowed[name])

    def test_files_changed_during_the_run_do_not_change_what_is_written(self):
        class Mutating(FakeClient):
            def get_row_hash(self, list_name, key):
                p = Path(workspace.sample) / "customers.csv"
                p.write_text(p.read_text(encoding="utf-8").replace("法人", "個人"), encoding="utf-8")
                return super().get_row_hash(list_name, key)
        workspace = self
        c = Mutating()
        loader.execute(c, SITE, APPROVAL)
        rows, _ = loader.validate(self.schema, self.sample, use_dq=False)  # now reflects the mutated file
        self.assertNotEqual(rows["CustomersV1"][0]["hash"], c.items[("CustomersV1", "C1001")])

    def test_stale_loader_objects_have_no_authority(self):
        for name in ("VerifiedSite", "ValidatedRows", "check_rows", "recheck", "verify_site"):
            self.assertFalse(hasattr(loader, name) or hasattr(site_guard, name), name)


class PostConnectVerificationTests(Workspace):
    def test_redirected_or_wrong_site_is_refused_before_any_read_or_write(self):
        for url in ("https://nojimak.sharepoint.com/sites/nojima-crm-mock",
                    "https://other.sharepoint.com/sites/nojima-crm-sandbox",
                    SITE + "/SitePages/Home.aspx", "", "http://nojimak.sharepoint.com/sites/nojima-crm-sandbox"):
            with self.subTest(url=url):
                c = FakeClient(connected_url=url)
                with self.assertRaises(loader.LoaderError) as ctx:
                    loader.execute(c, SITE, APPROVAL)
                self.assertEqual([("CONNECTED_SITE_MISMATCH", "-", "-")], ctx.exception.findings)
                self.assertEqual(0, c.reads_or_writes())
                self.assertFalse(c.connected)
                self.assertIn(("disconnect", "-", "-"), c.calls)

    def test_non_string_or_str_subclass_or_failing_verification_is_refused(self):
        class NoneUrl(FakeClient):
            def connected_site_url(self):
                return None

        class Spoof(str):
            def lower(self):
                return SITE

        class SubclassUrl(FakeClient):
            def connected_site_url(self):
                return Spoof("https://evil.example/sites/x")

        class Raises(FakeClient):
            def connected_site_url(self):
                raise ClientError("cannot read")
        for cls in (NoneUrl, SubclassUrl, Raises):
            with self.subTest(cls=cls.__name__):
                c = cls()
                with self.assertRaises(loader.LoaderError):
                    loader.execute(c, SITE, APPROVAL)
                self.assertEqual(0, c.reads_or_writes())
                self.assertFalse(c.connected)

    def test_equivalent_spellings_of_the_site_pass(self):
        for url in (SITE, SITE + "/", SITE.upper().replace("HTTPS", "https")):
            with self.subTest(url=url):
                c = FakeClient(connected_url=url)
                loader.execute(c, SITE, APPROVAL)
                self.assertEqual(90, c.writes())

    def test_call_order_and_disconnect_always(self):
        c = FakeClient()
        loader.execute(c, SITE, APPROVAL)
        verbs = [v for v, _, _ in c.calls]
        self.assertEqual(["connect", "verify"], verbs[:2])
        self.assertEqual("disconnect", verbs[-1])
        self.assertLess(verbs.index("verify"), verbs.index("get"))
        self.assertLess(max(i for i, v in enumerate(verbs) if v == "get"), verbs.index("create"))

    def test_connect_failure_fails_closed(self):
        class NoConnect(FakeClient):
            def connect(self, canonical_site):
                raise ClientError("no")
        c = NoConnect()
        with self.assertRaises(loader.LoaderError) as ctx:
            loader.execute(c, SITE, APPROVAL)
        self.assertEqual([("CONNECT_FAILED", "-", "-")], ctx.exception.findings)
        self.assertEqual(0, c.reads_or_writes())

    def test_connect_receives_only_the_freshly_normalized_allowlisted_url(self):
        seen = []

        class Spy(FakeClient):
            def connect(self, canonical_site):
                seen.append(canonical_site)
                super().connect(canonical_site)
        loader.execute(Spy(), SITE.upper().replace("HTTPS", "https") + "/", APPROVAL)
        self.assertEqual([SITE], seen)

    def test_client_must_implement_the_hooks(self):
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
    """Delete a guard from a COPY of loader.py: the real code must refuse where the mutant allows."""

    def mutant(self, old, new=""):
        import importlib.util
        text = (LOADER_DIR / "loader.py").read_text(encoding="utf-8")
        self.assertIn(old, text, "mutation target not found; update this test with the code")
        path = self.tmp / "loader_mut.py"
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        spec = importlib.util.spec_from_file_location("loader_mut_%d" % abs(hash(old)), path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.DEFAULT_SCHEMA, mod.DEFAULT_SAMPLE = self.schema, self.sample
        return mod

    def test_gate_order_in_source(self):
        src = (LOADER_DIR / "loader.py").read_text(encoding="utf-8")
        body = src[src.index("def execute("):src.index("def _load(")]
        marks = ["site_guard.check_approval", "site_guard.check_site(site_url", "validate(DEFAULT_SCHEMA, DEFAULT_SAMPLE)",
                 "_attempt(client.connect, canonical)", "_attempt(client.connected_site_url)", "return _load(rows, client)"]
        pos = [body.index(m) for m in marks]
        self.assertEqual(sorted(pos), pos)

    def test_removing_post_connect_verification_lets_a_redirect_write(self):
        mut = self.mutant("        if not same:\n", "        if False:\n")
        bad = FakeClient(connected_url="https://other.sharepoint.com/sites/nojima-crm-sandbox")
        mut.execute(bad, SITE, APPROVAL)
        self.assertEqual(90, bad.writes(), "mutant writes after a redirect; the real code must not")
        good = FakeClient(connected_url="https://other.sharepoint.com/sites/nojima-crm-sandbox")
        with self.assertRaises(loader.LoaderError):
            loader.execute(good, SITE, APPROVAL)
        self.assertEqual(0, good.writes())

    def test_removing_the_site_guard_lets_an_unlisted_site_connect(self):
        mut = self.mutant("site_guard.check_site(site_url, site_guard.load_allowlist(site_guard.ALLOWLIST_PATH))",
                          "site_url")
        unlisted = "https://other.sharepoint.com/sites/attacker-sandbox"
        c = FakeClient(connected_url=unlisted)
        # (the post-connect check also compares against the allowlist, so the mutant is stopped there,
        # but it already CONNECTED to the unlisted site: that is what the first gate prevents)
        try:
            mut.execute(c, unlisted, APPROVAL)
        except Exception:
            pass
        self.assertIn(("connect", "-", "-"), c.calls)
        real = FakeClient(connected_url=unlisted)
        with self.assertRaises(loader.LoaderError):
            loader.execute(real, unlisted, APPROVAL)
        self.assertEqual([], real.calls)

    def test_removing_full_revalidation_lets_invalid_data_through(self):
        self.rewrite("work_history.csv", "引き渡し", "不明な状態")
        mut = self.mutant("    rows, _manifest = validate(DEFAULT_SCHEMA, DEFAULT_SAMPLE)  # full re-derivation; raises LoaderError",
                          "    rows = {n: [] for n, _, _ in DATASETS}\n    rows['CustomersV1'].append({'key': 'C1001', 'fields': {'Title': 'x'}, 'lookups': {}, 'hash': 'h'})")
        c = FakeClient()
        mut.execute(c, SITE, APPROVAL)
        self.assertGreater(c.writes(), 0, "mutant skips validation; the real code must refuse invalid data")
        real = FakeClient()
        with self.assertRaises(loader.LoaderError):
            loader.execute(real, SITE, APPROVAL)
        self.assertEqual([], real.calls)

    def test_removing_the_approval_check_lets_a_missing_ref_through(self):
        mut = self.mutant("    ok, _ = _attempt(site_guard.check_approval, approval_ref)\n    if not ok:\n        raise LoaderError(\"approval refused\", [(\"APPROVAL_REFUSED\", \"-\", \"-\")])\n")
        c = FakeClient()
        mut.execute(c, SITE, None)
        self.assertEqual(90, c.writes())
        real = FakeClient()
        with self.assertRaises(loader.LoaderError):
            loader.execute(real, SITE, None)
        self.assertEqual([], real.calls)

    def test_removing_exception_sanitizing_leaks_disconnect_text(self):
        secret = "RAW-SECRET-DISCONNECT"

        class Hostile(FakeClient):
            def disconnect(self):
                raise ClientError(secret)
        mut = self.mutant("    finally:\n        _attempt(client.disconnect)\n", "    finally:\n        client.disconnect()\n")
        with self.assertRaises(ClientError) as ctx:
            mut.execute(Hostile(connected_url="https://other.sharepoint.com/sites/x"), SITE, APPROVAL)
        self.assertIn(secret, str(ctx.exception), "mutant leaks the raw client text")
        with self.assertRaises(loader.LoaderError) as real:
            loader.execute(Hostile(connected_url="https://other.sharepoint.com/sites/x"), SITE, APPROVAL)
        self.assertNotIn(secret, str(real.exception))

    def test_removing_the_cli_site_check_is_detected(self):
        mut = self.mutant("        site = authorize_site(args.site, args.allowlist)\n", "        site = args.site\n")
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


@unittest.skipUnless((ROOT / "provisioning" / "sample" / "customers.csv").is_file()
                     and (ROOT / "provisioning" / "schema" / "lists.json").is_file(),
                     "repo sample/schema not present (PR #25 not merged in this tree)")
class ActivityLogsLoaderTests(Workspace):
    """Issue #95 Sprint 1: the new ActivityLogs list (Lookup CustomersV1, optional Lookup WorkHistory, Person, DateTime, Number, Note)."""

    def edit(self, idx=0, **cols):
        """Overwrite columns of one data row of the fixture activity_logs.csv (idx = 0-based data row)."""
        p = self.sample / "activity_logs.csv"
        with open(p, encoding="utf-8-sig", newline="") as fh:
            rd = csv.DictReader(fh)
            head, rows = rd.fieldnames, list(rd)
        rows[idx].update(cols)
        with open(p, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=head, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        return rows

    def row(self, idx=0):
        with open(self.sample / "activity_logs.csv", encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh))[idx]

    def fails_with(self, code, **cols):
        self.edit(0, **cols)
        self.assertIn(code, self.codes()[0])

    def linked_idx(self):
        return next(i for i in range(30) if self.row(i)["WorkId"])

    def test_loads_after_its_parents_and_maps_the_payload(self):
        rows, _ = self.loaded()
        self.assertEqual(30, len(rows["ActivityLogs"]))
        src = self.row(0)
        first = rows["ActivityLogs"][0]
        self.assertEqual("A0001", first["key"])
        self.assertEqual(("CustomersV1", src["CustomerId"]), first["lookups"]["CustomerId"])
        self.assertEqual(("WorkHistory", src["WorkId"]), first["lookups"]["WorkId"])
        self.assertEqual(src["ActivityType"], first["fields"]["ActivityType"])
        self.assertEqual(src["ActivityDateTime"], first["fields"]["ActivityDateTime"])   # a DateTime keeps its time
        self.assertIn("T", first["fields"]["ActivityDateTime"])
        self.assertEqual(src["AssignedTo"], first["fields"]["AssignedTo"])                # Person: resolved by the client
        self.assertEqual(int(src["DurationMinutes"]), first["fields"]["DurationMinutes"])  # Number becomes a number
        self.assertNotIn("CustomerId", first["fields"])                                   # lookups are resolved by the client
        blank = next(r for r in rows["ActivityLogs"] if "WorkId" not in r["lookups"])
        self.assertNotIn("WorkId", blank["fields"])                                       # blank optional values are omitted
        self.assertEqual(["CustomerId"], list(blank["lookups"]))

    def test_dry_run_plan_lists_activity_logs_before_payments_and_stays_value_free(self):
        rows, manifest = self.loaded()
        plan = loader.build_plan(rows, manifest, SITE)
        last = plan["lists"][3]
        self.assertEqual(("ActivityLogs", 4, 30, 0, False), (last["list"], last["order"], last["rows"], last["wouldCreate"], last["executeSupported"]))
        self.assertEqual(["A%04d" % (i + 1) for i in range(30)], last["ids"])
        text = json.dumps(plan, ensure_ascii=False)
        for secret in ("架空", self.row(0)["AssignedTo"], self.row(0)["ActivityDateTime"][:10], self.row(0)["Title"][:4]):
            self.assertNotIn(secret, text)

    def test_execute_does_not_write_activity_logs_yet(self):
        # no real-client support and no #11 approval: the new list is validated + planned only
        c = FakeClient()
        loader.execute(c, SITE, APPROVAL)
        self.assertEqual(0, [x[1] for x in c.calls].count("ActivityLogs"))
        self.assertEqual(90, c.writes())
        self.assertEqual(("ActivityLogs", False), ("ActivityLogs", "ActivityLogs" in {k[0] for k in c.items}))

    def test_invalid_activity_logs_block_execute_before_any_client_call(self):
        self.edit(0, CustomerId="C9999")
        c = FakeClient()
        with self.assertRaises(loader.LoaderError):
            loader.execute(c, SITE, APPROVAL)
        self.assertEqual([], c.calls)

    def test_missing_activity_file_or_header_fails_closed(self):
        (self.sample / "activity_logs.csv").unlink()
        self.assertIn("CSV_MISSING", self.codes()[0])
        self.setUp()
        self.rewrite("activity_logs.csv", "DurationMinutes", "Minutes")
        self.assertIn("HEADER_MISMATCH", self.codes()[0])

    def test_orphan_customer_and_work(self):
        self.fails_with("ORPHAN_REFERENCE", CustomerId="C9999")
        self.setUp()
        self.fails_with("ORPHAN_REFERENCE", WorkId="W99999")

    def test_work_must_belong_to_the_same_customer(self):
        i = self.linked_idx()
        other = next(c for c in ("C1001", "C1002", "C1003") if c != self.row(i)["CustomerId"])
        self.edit(i, CustomerId=other)
        self.assertIn("WORK_CUSTOMER_MISMATCH", self.codes()[0])

    def test_required_columns(self):
        for col in ("CustomerId", "ActivityType", "AssignedTo", "ActivityDateTime"):
            with self.subTest(col=col):
                self.setUp()
                self.fails_with("REQUIRED_MISSING", **{col: ""})

    def test_choice_values_are_enforced(self):
        self.fails_with("VALUE_INVALID", ActivityType="来訪")
        self.setUp()
        self.fails_with("VALUE_INVALID", Outcome="失敗")
        self.setUp()
        self.fails_with("VALUE_INVALID", ErrorCode="LOCK_HELD")

    def test_every_documented_choice_value_loads(self):
        for i, t in enumerate(("訪問", "電話", "メール", "商談", "契約", "その他", "PropertyIssue")):
            self.edit(i, ActivityType=t)
        for i, o in enumerate(("成果あり", "情報収集", "不在", "継続", "その他")):
            self.edit(10 + i, Outcome=o)
        for i, ec in enumerate((
            "CUSTOMER_MISSING", "PROPERTY_CUSTOMER_MISMATCH", "CREATE_FAILED", "WRITEBACK_FAILED",
            "DUPLICATE_WORKID", "PROPERTY_REQUIRED", "PROPERTY_EMPTY", "PROPERTY_NOT_FOUND", "LOCK_FENCED",
            "WRITE_OBSOLETE", "SWEEP_REF_NONZERO",
        )):
            self.edit(15 + i, ErrorCode=ec)
        self.edit(26, Outcome="", ErrorCode="")                      # Outcome & ErrorCode are optional
        self.loaded()

    def test_duration_range_0_to_720(self):
        for bad in ("721", "-1", "abc"):
            with self.subTest(v=bad):
                self.setUp()
                self.fails_with("VALUE_INVALID", DurationMinutes=bad)
        for ok in ("0", "720", ""):
            with self.subTest(v=ok):
                self.setUp()
                self.edit(0, DurationMinutes=ok)
                self.loaded()

    def test_note_length_limits(self):
        self.fails_with("VALUE_INVALID", Summary="あ" * 10001)
        self.setUp()
        self.fails_with("VALUE_INVALID", NextActionNote="い" * 2001)
        self.setUp()
        self.edit(0, Summary="あ" * 10000, NextActionNote="い" * 2000)
        self.loaded()

    def test_bad_datetime(self):
        for bad in ("2026-13-45T10:30:00", "yesterday", "2026-04-15T25:00:00"):
            with self.subTest(v=bad):
                self.setUp()
                self.fails_with("VALUE_INVALID", ActivityDateTime=bad)
        self.setUp()
        self.fails_with("VALUE_INVALID", NextActionDate="2026-02-30")

    def test_date_only_values_still_behave_for_existing_lists(self):
        rows, _ = self.loaded()
        self.assertEqual("2026-05-19", rows["WorkHistory"][0]["fields"]["StartDate"])
        self.rewrite("work_history.csv", "2026-05-19", "2026-02-30")
        self.assertIn("VALUE_INVALID", self.codes()[0])

    def test_duplicate_activity_synthetic_marker_and_pii(self):
        src = self.row(0)
        self.edit(1, **{k: src[k] for k in ("Title", "CustomerId", "ActivityDateTime")})
        self.assertIn("DUPLICATE_ID", self.codes()[0])
        self.setUp()
        self.fails_with("NOT_MARKED_SYNTHETIC", Title="定期訪問")
        self.setUp()
        self.fails_with("PII_PATTERN", AssignedTo="tamura@example.com")

    def test_findings_never_echo_values(self):
        self.edit(0, CustomerId="C9999")
        _, exc = self.codes()
        text = repr(exc.findings)
        for secret in ("C9999", self.row(0)["AssignedTo"], self.row(0)["Summary"][:6]):
            self.assertNotIn(secret, text)

    def test_schema_without_the_list_is_refused(self):
        d = json.loads(self.schema.read_text(encoding="utf-8"))
        d["lists"] = [l for l in d["lists"] if l["internalName"] != "ActivityLogs"]
        self.schema.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(loader.LoaderError) as ctx:
            self.validate()
        self.assertIn("SCHEMA_LIST_MISSING", {c for c, _, _ in ctx.exception.findings})


class RepoSampleTests(unittest.TestCase):
    def test_real_sample_validates_and_loads_into_fake(self):
        rows, manifest = loader.validate()  # also runs tools/dq/validate_seed.py when present
        self.assertEqual({"CustomersV1": 30, "Properties": 30, "WorkHistory": 30, "ActivityLogs": 30,
                          "Payments": 33, "Opportunities": 70, "Contracts": 11}, manifest["rowCounts"])
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        allow = Path(d) / "allow.txt"
        allow.write_text(SITE + "\n", encoding="utf-8")
        old = site_guard.ALLOWLIST_PATH
        site_guard.ALLOWLIST_PATH = allow
        self.addCleanup(setattr, site_guard, "ALLOWLIST_PATH", old)
        c = FakeClient()
        loader.execute(c, SITE, APPROVAL)  # committed schema + sample, DQ gate included
        self.assertEqual(90, c.writes())
        self.assertEqual(0, sum(v["created"] for v in loader.execute(c, SITE, APPROVAL).values()))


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


class PaymentsLoaderTests(Workspace):
    """Payments (入金管理): plan-only list keyed PAY-NNNN; Lookups WorkHistory/CustomersV1 mirrored by WorkCode/CustomerCode."""

    def edit(self, i, **cols):
        p = self.sample / "payments.csv"
        with p.open(encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
            header = list(rows[0])
        rows[i].update(cols)
        with p.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=header)
            w.writeheader()
            w.writerows(rows)

    def fails_with(self, code, **cols):
        self.edit(0, **cols)
        codes, _ = self.codes()
        self.assertIn(code, codes)

    def test_loads_lookups_and_is_plan_only(self):
        rows, manifest = self.loaded()
        first = rows["Payments"][0]
        self.assertEqual("PAY-0001", first["key"])
        self.assertEqual({"WorkId": ("WorkHistory", "W00001"), "CustomerId": ("CustomersV1", "C1001")}, first["lookups"])
        self.assertEqual(("Currency", True), ("Currency", isinstance(first["fields"]["Amount"], int)))
        plan = loader.build_plan(rows, manifest, SITE)
        payment = plan["lists"][4]
        self.assertEqual(("Payments", 5, 33, 0, False), (payment["list"], payment["order"], payment["rows"], payment["wouldCreate"], payment["executeSupported"]))
        c = FakeClient()
        loader.execute(c, SITE, APPROVAL)
        self.assertEqual(0, [x[1] for x in c.calls].count("Payments"))

    def test_key_format_and_duplicates(self):
        self.fails_with("ID_INVALID", PaymentId="W00001")
        self.fails_with("DUPLICATE_ID", PaymentId="PAY-0002")

    def test_orphans_and_code_mirrors(self):
        self.fails_with("ORPHAN_REFERENCE", WorkId="W99999", WorkCode="W99999")
        self.fails_with("CODE_MIRROR_MISMATCH", WorkCode="W00002")
        self.fails_with("CODE_MIRROR_MISMATCH", CustomerCode="C1002")

    def test_work_must_belong_to_the_same_customer(self):
        self.fails_with("WORK_CUSTOMER_MISMATCH", CustomerId="C1002", CustomerCode="C1002")

    def test_required_and_choices(self):
        self.edit(0, Amount="")
        rows, _ = self.loaded()
        self.assertNotIn("Amount", rows["Payments"][0]["fields"])   # Amount is optional since #231: blank is omitted
        self.fails_with("VALUE_INVALID", PaymentStatus="支払済")
        self.fails_with("VALUE_INVALID", PaymentType="頭金")


class ContractsLoaderTests(Workspace):
    """Contracts are plan-only until a separately approved production client exists."""

    def edit(self, **cols):
        p = self.sample / "contracts.csv"
        with p.open(encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
            header = list(rows[0])
        rows[0].update(cols)
        with p.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=header, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)

    def test_contract_lookups_are_loaded_into_plan_only_rows(self):
        rows, manifest = self.loaded()
        first = rows["Contracts"][0]
        self.assertEqual("CON-00001", first["key"])
        self.assertEqual({"CustomerLookup": ("CustomersV1", "C1007"),
                          "OpportunityLookup": ("Opportunities", "OPP-0007"),
                          "PropertyLookup": ("Properties", "B0012")}, first["lookups"])
        plan = loader.build_plan(rows, manifest, SITE)
        last = plan["lists"][-1]
        self.assertEqual(("Contracts", 7, 11, 0, False),
                         (last["list"], last["order"], last["rows"], last["wouldCreate"], last["executeSupported"]))

    def test_contract_lookup_mirrors_and_opportunity_relationships_fail_closed(self):
        self.edit(CustomerId="C1001")
        codes, _ = self.codes()
        self.assertIn("CODE_MIRROR_MISMATCH", codes)
        self.setUp()
        self.edit(CustomerId="C1001", CustomerLookup="C1001")
        codes, _ = self.codes()
        self.assertIn("CONTRACT_OPPORTUNITY_MISMATCH", codes)


if __name__ == "__main__":
    unittest.main(verbosity=1)
