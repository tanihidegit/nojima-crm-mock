"""Hardening tests for tools/sandbox_client (offline: sockets are blocked for the whole run).

Covers: error hygiene (__cause__/__context__ None, no raw text), arming/live gating, pin-file SHA-256
approval, body cap, non-object JSON, title-independent list resolution, and mutant copies proving the
tests are not vacuous.   Run: python -I tools/sandbox_client/tests/test_hardening.py
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import socket
import sys
import tempfile
import traceback
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PKG))
sys.path.insert(0, str(PKG.parent / "loader"))
import graph_client as g  # noqa: E402
import run_sandbox as rs  # noqa: E402
import loader  # noqa: E402
import site_guard  # noqa: E402
from client import ClientError  # noqa: E402
from test_graph_client import (APPROVAL, LID, OTHER, SC, SITE, TOKEN, WEB, FakeGraph, make, total)  # noqa: E402

SENTINEL = "RAW-SECRET-SENTINEL-77aa"
GATE = {g.LIVE_ENV_NAME: g.LIVE_ENV_VALUE}
_real_socket = socket.socket


def setUpModule():
    def blocked(*a, **k):
        raise AssertionError("network access attempted in an offline test")
    socket.socket = blocked


def tearDownModule():
    socket.socket = _real_socket


def hygiene(tc, fn, *a, code=None, **k):
    """fn must raise a ClientError with a fixed code, no __cause__/__context__, and no sentinel anywhere."""
    with tc.assertRaises(ClientError) as ctx:
        fn(*a, **k)
    e = ctx.exception
    text = "".join(traceback.format_exception(type(e), e, e.__traceback__)) + repr(e) + str(e)
    tc.assertIsNone(e.__cause__)
    tc.assertIsNone(e.__context__, "a chained exception would keep the raw text reachable")
    tc.assertNotIn(SENTINEL, text)
    if code:
        tc.assertEqual(code, str(e))
    return str(e)


class Hostile:
    """A transport that fails with raw text in the exception."""

    def __init__(self, exc):
        self.exc = exc

    def request(self, method, url, headers, body):
        raise self.exc


class FakeResp:
    def __init__(self, status=200, body=b"{}", headers=None):
        self.status, self._b, self.headers, self._pos = status, body, headers or {}, 0

    def read(self, n=-1):
        end = len(self._b) if n < 0 else self._pos + n
        out, self._pos = self._b[self._pos:end], min(end, len(self._b))
        return out

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeOpener:
    def __init__(self, result):
        self.result, self.calls = result, 0

    def open(self, req, timeout=None):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


# ================================================================ hygiene
class HygieneTests(unittest.TestCase):
    def test_transport_failures_have_no_context(self):
        for exc in (RuntimeError("https://%s.example/?t=%s" % (SENTINEL, SENTINEL)), TimeoutError(SENTINEL), OSError(SENTINEL)):
            with self.subTest(exc=type(exc).__name__):
                c, _ = make(FakeGraph())
                c._transport = Hostile(exc)
                hygiene(self, c.connect, SITE, code="TRANSPORT_ERROR")
                self.assertIsNone(c._token, "token dropped after a failed connect")

    def test_token_provider_failures_have_no_context(self):
        def bad():
            raise ValueError(SENTINEL)
        c, f = make()
        c._token_provider = bad
        hygiene(self, c.connect, SITE, code="AUTH_FAILED")
        for tok in (None, "", 5):
            c._token_provider = lambda t=tok: t
            hygiene(self, c.connect, SITE, code="AUTH_FAILED")
        self.assertEqual([], f.calls)

    def test_service_answers_fail_with_fixed_codes(self):
        for script, code in (([401], "AUTH_FAILED"), ([403], "AUTH_FAILED"), ([500], "HTTP_5XX"), ([404], "HTTP_4XX"),
                             ([302], "REDIRECT_REFUSED"), ([301], "REDIRECT_REFUSED")):
            with self.subTest(script=script):
                c, _ = make(FakeGraph(status_script=list(script)))
                hygiene(self, c.connect, SITE, code=code)

    def test_site_mismatches_have_no_context(self):
        for fake, sc, web, code in ((FakeGraph(), OTHER, WEB, "SITE_GUID_MISMATCH"), (FakeGraph(), SC, OTHER, "SITE_GUID_MISMATCH"),
                                    (FakeGraph(web_url="https://nojimak.sharepoint.com/sites/nojima-crm-mock"), SC, WEB, "SITE_URL_MISMATCH"),
                                    (FakeGraph(site_id="evil.sharepoint.com,%s,%s" % (SC, WEB)), SC, WEB, "SITE_HOST_MISMATCH"),
                                    (FakeGraph(web_url="not a url at all"), SC, WEB, "SITE_URL_MISMATCH")):
            with self.subTest(code=code):
                c, f = make(fake, sc, web)
                hygiene(self, c.connect, SITE, code=code)
                self.assertFalse([1 for m, u in f.calls if "/lists" in u])

    def _first_row(self):
        rows, _ = loader.validate()
        return rows["CustomersV1"][0]

    def test_post_timeout_then_equal_read_back_succeeds_without_a_second_post(self):
        c, f = make()
        c.connect(SITE)
        r = self._first_row()
        f.drop_post_response = 1                      # the item lands, the answer is lost
        c.create_item("CustomersV1", r["key"], r["fields"], r["lookups"], r["hash"])
        self.assertEqual(1, len(f.items["CustomersV1"]))
        self.assertEqual(1, sum(1 for m, _ in f.calls if m == "POST"))

    def test_post_timeout_then_different_read_back_is_a_conflict_without_chaining(self):
        f = FakeGraph()
        c, _ = make(f)
        c.connect(SITE)
        r = self._first_row()
        real = f.request

        def lose_and_alter(method, url, headers, body):
            try:
                return real(method, url, headers, body)
            except TimeoutError:
                f.items["CustomersV1"][0]["fields"]["Title"] = "changed"
                raise
        f.request = lose_and_alter
        f.drop_post_response = 1
        hygiene(self, c.create_item, "CustomersV1", r["key"], r["fields"], r["lookups"], r["hash"], code="CONFLICT_AFTER_TIMEOUT")

    def test_post_that_never_arrives_gives_a_fixed_code_after_the_bounded_retry(self):
        f = FakeGraph()
        c, _ = make(f)
        c.connect(SITE)
        r = self._first_row()
        real = f.request
        f.request = lambda m, u, h, b: (_ for _ in ()).throw(TimeoutError(SENTINEL)) if m == "POST" else real(m, u, h, b)
        hygiene(self, c.create_item, "CustomersV1", r["key"], r["fields"], r["lookups"], r["hash"], code="TRANSPORT_ERROR")
        self.assertEqual(0, total(f))

    def test_real_transport_failures_never_surface_text(self):
        for exc in (OSError("https://%s.example/%s" % (SENTINEL, SENTINEL)), ValueError(SENTINEL)):
            t = g.UrllibTransport(armed=g.arm(dict(GATE)), opener=FakeOpener(exc))
            with self.assertRaises(TimeoutError) as ctx:
                t.request("GET", g.GRAPH_BASE + "/x", {}, None)
            self.assertIsNone(ctx.exception.__context__)
            self.assertIsNone(ctx.exception.__cause__)
            self.assertNotIn(SENTINEL, str(ctx.exception) + repr(ctx.exception))

    def test_non_object_and_invalid_json_are_refused_and_drop_the_token(self):
        for raw in (b"[1,2]", b'"x"', b"123", b"null", b"{not json", b"\xff\xfe"):
            with self.subTest(raw=raw):
                f = FakeGraph()
                f.request = lambda m, u, h, b, _r=raw: (200, {}, _r)
                c, _ = make(f)
                hygiene(self, c.connect, SITE, code="RESPONSE_INVALID")
                self.assertIsNone(c._token)
        for mangled in ({"value": "not-a-list"}, {"value": [5]}, {"value": [{"name": "CustomersV1", "webUrl": 5}]}):
            with self.subTest(lists=str(mangled)):
                f = FakeGraph()
                orig = f.request

                def lists_hook(m, u, h, b, _o=orig, _m=mangled):
                    if u.split("?")[0].endswith("/lists"):
                        return 200, {}, json.dumps(_m).encode()
                    return _o(m, u, h, b)
                f.request = lists_hook
                c, _ = make(f)
                hygiene(self, c.connect, SITE)
                self.assertIsNone(c._token)


# ================================================================ transport arming / body cap
class TransportTests(unittest.TestCase):
    URL = g.GRAPH_BASE + "/sites/x"

    def test_arm_needs_the_exact_gate_and_refuses_ci(self):
        for env in ({}, {g.LIVE_ENV_NAME: "1"}, {g.LIVE_ENV_NAME: g.LIVE_ENV_VALUE.lower()}, None, "x"):
            with self.subTest(env=env), self.assertRaises(ClientError) as ctx:
                g.arm(env)
            self.assertEqual("NOT_ARMED", str(ctx.exception))
        for ci in g.CI_ENV_NAMES:
            with self.subTest(ci=ci), self.assertRaises(ClientError):
                g.arm(dict(GATE, **{ci: "true"}))
        self.assertIsNotNone(g.arm(dict(GATE)))

    def test_an_unarmed_transport_never_reaches_the_opener(self):
        for armed in (None, object(), True, "armed", g._Armed()):
            op = FakeOpener(FakeResp())
            with self.subTest(armed=type(armed).__name__), self.assertRaises(ClientError) as ctx:
                g.UrllibTransport(armed=armed, opener=op).request("GET", self.URL, {}, None)
            self.assertEqual("NOT_ARMED", str(ctx.exception))
            self.assertEqual(0, op.calls)

    def test_host_scheme_userinfo_port_fragment_are_refused_before_arming_and_io(self):
        op = FakeOpener(FakeResp())
        t = g.UrllibTransport(armed=g.arm(dict(GATE)), opener=op)
        for url in ("http://graph.microsoft.com/x", "https://evil.example/x", "https://graph.microsoft.com.evil.example/x",
                    "https://user@graph.microsoft.com/x", "https://user:pw@graph.microsoft.com/x",
                    "https://graph.microsoft.com:8443/x", "https://graph.microsoft.com/x#f", "https://graph.microsoft.com\\@evil/x"):
            with self.subTest(url=url), self.assertRaises(ClientError):
                t.request("GET", url, {}, None)
        self.assertEqual(0, op.calls)

    def test_armed_transport_returns_a_redirect_instead_of_following_it(self):
        err = urllib.error.HTTPError(self.URL, 302, "Found", {"Location": "https://evil.example/"}, io.BytesIO(b""))
        t = g.UrllibTransport(armed=g.arm(dict(GATE)), opener=FakeOpener(err))
        status, hdrs, body = t.request("GET", self.URL, {}, None)
        self.assertEqual(302, status)
        self.assertEqual(b"", body)
        self.assertIsNone(g.UrllibTransport._NoRedirect().redirect_request(None, None, 302, "m", {}, "https://evil.example/"))

    def test_oversized_bodies_are_refused(self):
        big = FakeResp(200, b"x" * (g.MAX_BODY + 10))
        t = g.UrllibTransport(armed=g.arm(dict(GATE)), opener=FakeOpener(big))
        with self.assertRaises(TimeoutError):
            t.request("GET", self.URL, {}, None)
        ok = g.UrllibTransport(armed=g.arm(dict(GATE)), opener=FakeOpener(FakeResp(200, b'{"a": 1}')))
        self.assertEqual(200, ok.request("GET", self.URL, {}, None)[0])

    def test_default_client_transport_cannot_send(self):
        # a GraphClient built without an explicit transport gets an UNARMED real transport: no network path
        schema = loader.load_schema(loader.DEFAULT_SCHEMA)[0]
        c = g.GraphClient(g.SiteExpectation(SITE, SC, WEB), lambda: TOKEN, schema)
        hygiene(self, c.connect, SITE, code="NOT_ARMED")


# ================================================================ list resolution
class ListTests(unittest.TestCase):
    def listed(self, mutate):
        f = FakeGraph()
        orig = f.request

        def hook(m, u, h, b):
            st, hd, raw = orig(m, u, h, b)
            if u.split("?")[0].endswith("/lists"):
                d = json.loads(raw)
                mutate(d["value"])
                raw = json.dumps(d).encode()
            return st, hd, raw
        f.request = hook
        return make(f)[0]

    def test_title_independent_resolution_by_url_name(self):
        def retitle(v):
            for item in v:
                item["name"] = "表示名(%s)" % item["name"]
        self.listed(retitle).connect(SITE)

    def test_a_list_outside_the_site_is_refused_even_when_only_the_url_name_matches(self):
        def outside(v):
            v[0]["name"] = "表示名"
            v[0]["webUrl"] = "https://nojimak.sharepoint.com/sites/nojima-crm-mock/Lists/CustomersV1"
        hygiene(self, self.listed(outside).connect, SITE, code="LIST_OUTSIDE_SITE")

    def test_duplicates_and_missing_lists_are_refused(self):
        hygiene(self, self.listed(lambda v: v.append(dict(v[0]))).connect, SITE, code="RESPONSE_INVALID")
        hygiene(self, self.listed(lambda v: v.pop()).connect, SITE, code="LIST_MISSING")

    def test_hygiene_helper_is_in_scope(self):
        self.assertTrue(callable(hygiene))


# ================================================================ entry point: pin SHA + gates
class EntryPointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.pin = self.tmp / "pin.json"
        self.pin.write_text(json.dumps({"url": SITE, "site_guid": SC, "web_guid": WEB}), encoding="utf-8")
        self.sha = hashlib.sha256(self.pin.read_bytes()).hexdigest()
        self.graph = FakeGraph()
        self.built = []

        def factory(*a, **k):
            self.built.append((a, k))
            return self.graph
        p = mock.patch.object(g, "UrllibTransport", factory)
        p.start()
        self.addCleanup(p.stop)
        e = mock.patch.dict(os.environ, {"CRM_GRAPH_TOKEN": TOKEN})
        e.start()
        self.addCleanup(e.stop)
        class StubLock:
            def __init__(self, path):
                self.path = path
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False
        self.lock_patch = mock.patch.object(rs, "RunLock", StubLock)
        self.lock_patch.start()
        self.addCleanup(self.lock_patch.stop)

    def run_main(self, argv, env):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = rs.main(argv, dict(env), lock_path=self.tmp / "operator.lock")
        return rc, out.getvalue()

    def live(self, **over):
        argv = ["load", "--pin", str(self.pin), "--approval", APPROVAL, "--execute", "--pin-sha256", self.sha]
        return argv

    def test_dry_run_is_the_default_and_builds_no_transport(self):
        rc, out = self.run_main(["load", "--pin", str(self.pin), "--approval", APPROVAL], {})
        self.assertEqual(0, rc)
        self.assertIn("DRY-RUN OK", out)
        self.assertEqual([], self.built)
        self.assertEqual([], self.graph.calls)

    def test_a_wrong_sha_is_not_needed_for_the_dry_run(self):
        rc, _ = self.run_main(["load", "--pin", str(self.pin), "--approval", APPROVAL, "--pin-sha256", "0" * 64], {})
        self.assertEqual(0, rc)
        self.assertEqual([], self.built)

    def test_execute_is_refused_without_each_requirement(self):
        base = self.live()
        wrong_sha = base[:-1] + ["0" * 64]
        no_sha = base[:-2]
        missing_pin = base[:2] + [str(self.tmp / "nope.json")] + base[3:]
        cases = {
            "no env gate": (base, {}),
            "wrong env gate": (base, {g.LIVE_ENV_NAME: "yes"}),
            "CI": (base, dict(GATE, GITHUB_ACTIONS="true")),
            "no pin sha": (no_sha, GATE),
            "wrong pin sha": (wrong_sha, GATE),
            "missing pin": (missing_pin, GATE),
            "bad approval": (base[:4] + ["nonsense"] + base[5:], GATE),
        }
        for name, (argv, env) in cases.items():
            with self.subTest(case=name):
                rc, out = self.run_main(argv, env)
                self.assertEqual(1, rc, out)
                self.assertRegex(out.splitlines()[0], r"^FAIL: [A-Za-z_0-9 ]+$")
                self.assertEqual([], self.graph.calls, name)
        self.assertEqual(0, total(self.graph))

    def test_pin_file_shape_is_strict(self):
        for body in ({"url": SITE, "site_guid": SC}, {"url": SITE, "site_guid": SC, "web_guid": WEB, "extra": 1},
                     {"url": SITE, "site_guid": 5, "web_guid": WEB}, [1], "x"):
            with self.subTest(body=str(body)[:30]):
                self.pin.write_text(json.dumps(body), encoding="utf-8")
                sha = hashlib.sha256(self.pin.read_bytes()).hexdigest()
                rc, out = self.run_main(["load", "--pin", str(self.pin), "--approval", APPROVAL, "--execute", "--pin-sha256", sha], GATE)
                self.assertEqual(1, rc)
                self.assertIn("CONFIG_INVALID", out)
                self.assertEqual([], self.graph.calls)
        self.pin.write_bytes(b"\xff\xfe not json")
        rc, out = self.run_main(["load", "--pin", str(self.pin), "--approval", APPROVAL], {})
        self.assertEqual(1, rc)

    def test_execute_with_every_requirement_seeds_through_the_self_check(self):
        rc, out = self.run_main(self.live(), GATE)
        self.assertEqual(0, rc, out)
        self.assertEqual(90, total(self.graph))
        self.assertEqual(1, len(self.built))
        self.assertIsNotNone(self.built[0][1].get("armed"))
        self.assertNotIn(TOKEN, out)

    def test_execute_against_the_wrong_site_behind_all_gates_writes_nothing(self):
        self.graph.site_id = "nojimak.sharepoint.com,%s,%s" % (SC, OTHER)
        rc, out = self.run_main(self.live(), GATE)
        self.assertEqual(1, rc)
        self.assertEqual(0, total(self.graph))
        self.assertNotIn("Traceback", out)

    def test_discover_needs_the_gate_and_prints_only_identifiers(self):
        rc, out = self.run_main(["discover"], {})
        self.assertEqual(1, rc)
        self.assertEqual([], self.built)
        rc, out = self.run_main(["discover"], GATE)
        self.assertEqual(0, rc, out)
        self.assertEqual({"url": SITE, "site_guid": SC, "web_guid": WEB}, json.loads(out))
        self.assertNotIn(TOKEN, out)

    def test_discover_with_odd_answers_prints_a_code_not_a_traceback(self):
        for raw in (b"[1]", b"{}", b"nope", json.dumps({"id": "a,b", "webUrl": SITE}).encode()):
            self.graph.request = lambda m, u, h, b, _r=raw: (200, {}, _r)
            rc, out = self.run_main(["discover"], GATE)
            self.assertEqual(1, rc)
            self.assertRegex(out.splitlines()[0], r"^FAIL: [A-Z_]+$")
            self.assertNotIn("Traceback", out)

    def test_bad_arguments_never_echo_their_text(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            rs.main(["load", "--pin", "x", "--approval", SENTINEL, "--bogus-" + SENTINEL], {})
        self.assertNotIn(SENTINEL, err.getvalue())


# ================================================================ mutants
class MutantTests(unittest.TestCase):
    """Remove one safety line from a COPY: the real code must refuse where the mutant allows."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def mutant(self, filename, old, new=""):
        text = (PKG / filename).read_text(encoding="utf-8")
        self.assertIn(old, text, "mutation target moved; update this test")
        path = self.tmp / ("mut_" + filename)
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        spec = importlib.util.spec_from_file_location("mut_%d_%s" % (abs(hash(old)), filename[:-3]), path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_context_chaining_would_expose_the_raw_text(self):
        mod = self.mutant("graph_client.py", "            except Exception:  # noqa: BLE001\n                err = \"TRANSPORT_ERROR\"\n",
                          "            except Exception:  # noqa: BLE001\n                raise ClientError(\"TRANSPORT_ERROR\") from None\n")
        schema = loader.load_schema(loader.DEFAULT_SCHEMA)[0]
        mc = mod.GraphClient(mod.SiteExpectation(SITE, SC, WEB), lambda: TOKEN, schema, transport=Hostile(RuntimeError(SENTINEL)))
        mc._token = TOKEN
        with self.assertRaises(ClientError) as ctx:
            mc._call("GET", "/sites/x")
        self.assertIsNotNone(ctx.exception.__context__, "mutant keeps the original exception reachable")
        self.assertIn(SENTINEL, repr(ctx.exception.__context__))
        rc, _ = make()
        rc._transport, rc._token = Hostile(RuntimeError(SENTINEL)), TOKEN
        hygiene(self, rc._call, "GET", "/sites/x", code="TRANSPORT_ERROR")

    def test_without_arming_the_transport_sends(self):
        mod = self.mutant("graph_client.py", "        if self._armed is not _ARMED:\n            raise ClientError(\"NOT_ARMED\")\n")
        op = FakeOpener(FakeResp())
        mod.UrllibTransport(opener=op).request("GET", g.GRAPH_BASE + "/x", {}, None)
        self.assertEqual(1, op.calls, "the mutant reached the opener without being armed")
        op2 = FakeOpener(FakeResp())
        with self.assertRaises(ClientError):
            g.UrllibTransport(opener=op2).request("GET", g.GRAPH_BASE + "/x", {}, None)
        self.assertEqual(0, op2.calls)

    def test_without_the_body_cap_a_huge_answer_is_accepted(self):
        # the cap exists twice (while reading, and on the result): remove both in the mutant
        text = (PKG / "graph_client.py").read_text(encoding="utf-8")
        loop_cap = "                    if size > MAX_BODY:\n                        raise ValueError(\"too large\")\n"
        tail_cap = "        if out is None or len(out[2]) > MAX_BODY:"
        self.assertIn(loop_cap, text, "mutation target moved; update this test")
        self.assertIn(tail_cap, text, "mutation target moved; update this test")
        text = text.replace(loop_cap, "", 1).replace(tail_cap, "        if out is None:", 1)
        path = self.tmp / "mut_body.py"
        path.write_text(text, encoding="utf-8")
        spec = importlib.util.spec_from_file_location("mut_body_cap", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        big = FakeResp(200, b"x" * (g.MAX_BODY + 10))
        mod.UrllibTransport(armed=mod._ARMED, opener=FakeOpener(big)).request("GET", g.GRAPH_BASE + "/x", {}, None)
        with self.assertRaises(TimeoutError):
            g.UrllibTransport(armed=g._ARMED, opener=FakeOpener(FakeResp(200, b"x" * (g.MAX_BODY + 10)))).request("GET", g.GRAPH_BASE + "/x", {}, None)

    def test_without_the_object_check_a_json_list_is_returned(self):
        mod = self.mutant("graph_client.py", "            if bad or not isinstance(parsed, dict):", "            if bad:")
        f = FakeGraph()
        f.request = lambda m, u, h, b: (200, {}, b"[1, 2]")
        schema = loader.load_schema(loader.DEFAULT_SCHEMA)[0]
        mc = mod.GraphClient(mod.SiteExpectation(SITE, SC, WEB), lambda: TOKEN, schema, transport=f)
        mc._token = TOKEN
        self.assertEqual([1, 2], mc._call("GET", "/sites/x")[1])
        rc, _ = make(f)
        rc._token = TOKEN
        hygiene(self, rc._call, "GET", "/sites/x", code="RESPONSE_INVALID")

    def test_without_the_cleanup_a_failed_connect_keeps_the_token(self):
        mod = self.mutant("graph_client.py", "        if code is not None:\n            self.disconnect()\n            raise ClientError(code)",
                          "        if code is not None:\n            raise ClientError(code)")
        schema = loader.load_schema(loader.DEFAULT_SCHEMA)[0]
        mc = mod.GraphClient(mod.SiteExpectation(SITE, SC, OTHER), lambda: TOKEN, schema, transport=FakeGraph(), sleep=lambda s: None)
        with self.assertRaises(ClientError):
            mc.connect(SITE)
        self.assertEqual(TOKEN, mc._token, "the mutant leaves the bearer token in memory after a refused site")
        rc, _ = make(FakeGraph(), SC, OTHER)
        hygiene(self, rc.connect, SITE, code="SITE_GUID_MISMATCH")
        self.assertIsNone(rc._token)

    def test_without_the_pin_sha_check_a_tampered_pin_is_accepted(self):
        mod = self.mutant("run_sandbox.py", "    if expected_sha256 is not None and (type(expected_sha256) is not str",
                          "    if False and (type(expected_sha256) is not str")
        pin = self.tmp / "pin.json"
        pin.write_text(json.dumps({"url": SITE, "site_guid": SC, "web_guid": WEB}), encoding="utf-8")
        self.assertEqual(SITE, mod.read_pin(str(pin), "0" * 64)["url"])
        with self.assertRaises(ClientError):
            rs.read_pin(str(pin), "0" * 64)

    def test_without_the_env_gate_discover_contacts_the_service(self):
        mod = self.mutant("run_sandbox.py",
                          "            discover(g.arm(environ), lock_path or environ.get(LOCK_ENV))",
                          "            discover(g._ARMED, lock_path or environ.get(LOCK_ENV))")
        graph = FakeGraph()
        lock_path = str(self.tmp / "operator.lock")
        environ = {rs.LOCK_ENV: lock_path}  # satisfy the independent new lock prerequisite
        with mock.patch.object(g, "UrllibTransport", lambda *a, **k: graph), mock.patch.dict(os.environ, {"CRM_GRAPH_TOKEN": TOKEN}):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                class StubLock:
                    def __init__(self, path): self.path = path
                    def __enter__(self): return self
                    def __exit__(self, *exc): return False
                with mock.patch.object(mod, "RunLock", StubLock), \
                     mock.patch.object(mod, "_external_lock_path", lambda value: value):
                    rc_mut = mod.main(["discover"], environ)
                with mock.patch.object(rs, "RunLock", StubLock):
                    rc_real = rs.main(["discover"], environ)
        self.assertEqual(0, rc_mut, "the mutant skipped the gate: " + out.getvalue())
        self.assertEqual(1, rc_real)


# ================================================================ static policy
class PolicyTests(unittest.TestCase):
    def test_network_imports_stay_in_graph_client_and_no_dynamic_code(self):
        import ast
        for path in sorted(PKG.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                    [(node.module or "")] if isinstance(node, ast.ImportFrom) else []
                for n in names:
                    if n.split(".")[0] in {"socket", "ssl", "http", "requests", "subprocess", "ftplib", "smtplib"} \
                            or n in ("urllib.request",):
                        self.assertEqual("graph_client.py", path.name, "%s imports %s" % (path.name, n))
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, {"eval", "exec", "__import__"}, path.name)

    def test_no_credential_shaped_strings(self):
        for path in list(PKG.rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("-----" + "BEGIN", text, path.name)
            self.assertNotRegex(text, r"eyJ[A-Za-z0-9_-]{20,}\.", path.name)


if __name__ == "__main__":
    unittest.main(verbosity=1)
