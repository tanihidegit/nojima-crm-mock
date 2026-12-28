"""Idempotency / input validation / proxy / Retry-After tests for tools/sandbox_client (offline, sockets blocked).

Run: python -I tools/sandbox_client/tests/test_idempotency.py
"""
import importlib.util
import os
import shutil
import socket
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PKG))
sys.path.insert(0, str(PKG.parent / "loader"))
import graph_client as g  # noqa: E402
import loader  # noqa: E402
from client import ClientError  # noqa: E402
from test_graph_client import SITE, SC, WEB, FakeGraph, make, total  # noqa: E402
from test_hardening import GATE, hygiene  # noqa: E402

_real_socket = socket.socket


def setUpModule():
    def blocked(*a, **k):
        raise AssertionError("network access attempted in an offline test")
    socket.socket = blocked


def tearDownModule():
    socket.socket = _real_socket


def first_row():
    rows, _ = loader.validate()
    return rows["CustomersV1"][0]


def posts(fake):
    return sum(1 for m, _ in fake.calls if m == "POST")


def respond_after_applying(fake, status, times):
    """The POST is APPLIED server-side but the answer is `status` (503/429): the dangerous case for a blind retry."""
    real = fake.request
    left = {"n": times}

    def hook(method, url, headers, body):
        out = real(method, url, headers, body)
        if method == "POST" and left["n"] > 0:
            left["n"] -= 1
            return status, {"Retry-After": "1"}, b""
        return out
    fake.request = hook


def respond_without_applying(fake, status, times):
    real = fake.request
    left = {"n": times}

    def hook(method, url, headers, body):
        if method == "POST" and left["n"] > 0:
            left["n"] -= 1
            fake.calls.append((method, url))
            return status, {"Retry-After": "1"}, b""
        return real(method, url, headers, body)
    fake.request = hook


class ThrottledPostTests(unittest.TestCase):
    def setUp(self):
        self.c, self.f = make()
        self.c.connect(SITE)
        self.r = first_row()

    def create(self):
        self.c.create_item("CustomersV1", self.r["key"], self.r["fields"], self.r["lookups"], self.r["hash"])

    def test_a_503_after_the_item_was_applied_is_not_re_sent(self):
        respond_after_applying(self.f, 503, 3)
        self.create()
        self.assertEqual(1, len(self.f.items["CustomersV1"]), "no duplicate item")
        self.assertEqual(1, posts(self.f), "read back instead of re-POSTing")

    def test_a_429_after_the_item_was_applied_is_not_re_sent(self):
        respond_after_applying(self.f, 429, 3)
        self.create()
        self.assertEqual(1, len(self.f.items["CustomersV1"]))
        self.assertEqual(1, posts(self.f))

    def test_a_throttled_post_that_was_not_applied_is_retried_after_the_read_back(self):
        respond_without_applying(self.f, 503, 2)
        self.create()
        self.assertEqual(1, len(self.f.items["CustomersV1"]))
        self.assertEqual(3, posts(self.f))

    def test_endless_throttling_of_a_post_is_bounded(self):
        respond_without_applying(self.f, 503, 1000)
        hygiene(self, self.create, code="THROTTLE_BUDGET_EXHAUSTED")
        self.assertLessEqual(posts(self.f), 1 + g.MAX_THROTTLE_RETRIES)
        self.assertEqual(0, total(self.f))

    def test_applied_then_changed_is_a_conflict(self):
        real = self.f.request

        def hook(method, url, headers, body):
            out = real(method, url, headers, body)
            if method == "POST":
                self.f.items["CustomersV1"][0]["fields"]["Title"] = "changed"
                return 503, {"Retry-After": "1"}, b""
            return out
        self.f.request = hook
        hygiene(self, self.create, code="CONFLICT_AFTER_TIMEOUT")

    def test_gets_are_still_retried_on_throttling(self):
        c, f = make(FakeGraph(status_script=[503, 429]))
        c.connect(SITE)


class ArgumentValidationTests(unittest.TestCase):
    def setUp(self):
        self.c, self.f = make()
        self.c.connect(SITE)
        self.r = first_row()

    def refused(self, list_name, key, fields, lookups, h=None):
        hygiene(self, self.c.create_item, list_name, key, fields, lookups,
                h if h is not None else loader.row_hash(fields, lookups) if isinstance(fields, dict) and isinstance(lookups, dict) else "x",
                code="ARGUMENT_REFUSED")
        self.assertEqual(0, posts(self.f))

    def test_good_input_is_accepted(self):
        self.c.create_item("CustomersV1", self.r["key"], self.r["fields"], self.r["lookups"], self.r["hash"])
        self.assertEqual(1, total(self.f))

    def test_bad_fields_lookups_and_hashes_are_refused_before_any_post(self):
        f, k = dict(self.r["fields"]), self.r["key"]
        self.refused("CustomersV1", k, dict(f, Evil="x"), {})
        self.refused("CustomersV1", k, {x: y for x, y in f.items() if x != "Title"}, {})
        self.refused("CustomersV1", k, dict(f, Title=5), {})
        self.refused("CustomersV1", k, dict(f, Area=True), {})
        self.refused("CustomersV1", k, dict(f, CustomerId="C9999"), {})                    # key column must equal the key
        self.refused("CustomersV1", k, f, {"Customer": ("CustomersV1", "C1001")})          # not a lookup column here
        self.refused("CustomersV1", k, f, {}, h="0" * 64)                                   # hash mismatch
        self.refused("CustomersV1", k, [], {}, h="x")
        pf = {"Title": "物件(架空)", "PropertyId": "B9001", "CustomerCode": "C1001", "City": "x"}
        self.refused("Properties", "B9001", pf, {"Customer": ("Properties", "C1001")})     # wrong parent list
        self.refused("Properties", "B9001", pf, {"Customer": ("CustomersV1", "nope")})     # bad parent key
        self.refused("Properties", "B9001", pf, {"Customer": ["CustomersV1", "C1001"]})    # not a tuple
        self.refused("Properties", "B9001", pf, {"Evil": ("CustomersV1", "C1001")})

    def test_calculated_field_direct_write_is_refused_before_any_post(self):
        rows, _ = loader.validate()
        row = rows["WorkHistory"][0]
        fields = dict(row["fields"], CompletionFiscalYear=2025)
        self.refused("WorkHistory", row["key"], fields, row["lookups"])

    def test_unknown_list_or_key_is_refused_by_the_existing_checks(self):
        with self.assertRaises(ClientError):
            self.c.create_item("Nope", "C1001", {"Title": "x"}, {}, "h")
        with self.assertRaises(ClientError):
            self.c.create_item("CustomersV1", "bad key", {"Title": "x"}, {}, "h")


class ProxyAndRetryAfterTests(unittest.TestCase):
    def test_environment_proxies_are_ignored(self):
        env = {"HTTPS_PROXY": "http://proxy.invalid:3128", "https_proxy": "http://proxy.invalid:3128", "HTTP_PROXY": "http://proxy.invalid:3128"}
        with mock.patch.dict(os.environ, env):
            self.assertTrue(urllib.request.getproxies(), "sanity: the environment does define proxies")
            t = g.UrllibTransport(armed=g.arm(dict(GATE)))
            proxies = [h for h in t._opener.handlers if isinstance(h, urllib.request.ProxyHandler)]
            self.assertTrue(all(not h.proxies for h in proxies), "no proxy may be used")

    def test_retry_after_parsing_never_raises(self):
        odd = ["²", "٣", "１２", "abc", "", " ", "-1", "1e3", "99999999999", "0x10", "1 2", "12²", None, 5, b"7", "7.5", "\n", "０"]
        for v in odd:
            with self.subTest(v=v):
                w = g.GraphClient._retry_after({"Retry-After": v}, 3)
                self.assertIsInstance(w, (int, float))
                self.assertTrue(0 <= w <= 120)
        self.assertEqual(7, g.GraphClient._retry_after({"retry-after": "7"}, 1))
        self.assertEqual(120, g.GraphClient._retry_after({"Retry-After": "99999"}, 1))
        self.assertEqual(8, g.GraphClient._retry_after({}, 3))

    def test_a_weird_retry_after_header_in_a_real_throttle_does_not_escape(self):
        f = FakeGraph()
        real = f.request
        left = {"n": 1}

        def hook(m, u, h, b):
            if left["n"]:
                left["n"] -= 1
                return 429, {"Retry-After": "²"}, b""
            return real(m, u, h, b)
        f.request = hook
        c, _ = make(f)
        c.connect(SITE)


class Mutants(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def mutant(self, old, new=""):
        text = (PKG / "graph_client.py").read_text(encoding="utf-8")
        self.assertIn(old, text, "mutation target moved; update this test")
        path = self.tmp / "mut_gc.py"
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        spec = importlib.util.spec_from_file_location("mut_gc_%d" % abs(hash(old)), path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def mclient(self, mod, fake):
        schema = loader.load_schema(loader.DEFAULT_SCHEMA)[0]
        c = mod.GraphClient(mod.SiteExpectation(SITE, SC, WEB), lambda: "SECRET-TOKEN-VALUE", schema, transport=fake, sleep=lambda s: None)
        c.connect(SITE)
        return c

    def test_without_the_post_branch_a_throttled_post_is_blindly_re_sent(self):
        mod = self.mutant('                if method == "POST":                  # the request may have been applied: caller must read back\n'
                          '                    raise ClientError("POST_THROTTLED")\n')
        f = FakeGraph()
        c = self.mclient(mod, f)
        respond_after_applying(f, 503, 1)
        r = first_row()
        c.create_item("CustomersV1", r["key"], r["fields"], r["lookups"], r["hash"])
        self.assertEqual(2, len(f.items["CustomersV1"]), "the mutant created a DUPLICATE item")
        f2 = FakeGraph()
        c2, _ = make(f2)
        c2.connect(SITE)
        respond_after_applying(f2, 503, 1)
        c2.create_item("CustomersV1", r["key"], r["fields"], r["lookups"], r["hash"])
        self.assertEqual(1, len(f2.items["CustomersV1"]))

    def test_without_the_read_back_after_a_throttled_post_a_duplicate_is_created(self):
        mod = self.mutant('            if code not in ("TRANSPORT_ERROR", "POST_THROTTLED"):', '            if code not in ("TRANSPORT_ERROR",):')
        f = FakeGraph()
        c = self.mclient(mod, f)
        respond_after_applying(f, 503, 1)
        r = first_row()
        with self.assertRaises(ClientError) as ctx:
            c.create_item("CustomersV1", r["key"], r["fields"], r["lookups"], r["hash"])
        self.assertEqual("POST_THROTTLED", str(ctx.exception), "the mutant leaks an unhandled internal code instead of reading back")

    def test_without_the_validation_a_foreign_field_is_posted(self):
        mod = self.mutant("        self._check_create_args(list_name, key, fields, lookups, row_hash)\n")
        f = FakeGraph()
        c = self.mclient(mod, f)
        r = first_row()
        bad = dict(r["fields"], Evil="x")
        c.create_item("CustomersV1", r["key"], bad, r["lookups"], loader.row_hash(bad, r["lookups"]))
        self.assertEqual(1, total(f), "the mutant posted a field the schema does not have")
        c2, f2 = make()
        c2.connect(SITE)
        with self.assertRaises(ClientError):
            c2.create_item("CustomersV1", r["key"], bad, r["lookups"], loader.row_hash(bad, r["lookups"]))
        self.assertEqual(0, total(f2))

    def test_without_the_proxy_override_environment_proxies_are_used(self):
        mod = self.mutant("urllib.request.build_opener(urllib.request.ProxyHandler({}), self._NoRedirect,", "urllib.request.build_opener(self._NoRedirect,")
        env = {"HTTPS_PROXY": "http://proxy.invalid:3128", "https_proxy": "http://proxy.invalid:3128"}
        with mock.patch.dict(os.environ, env):
            t = mod.UrllibTransport(armed=mod.arm(dict(GATE)))
            used = [h for h in t._opener.handlers if isinstance(h, urllib.request.ProxyHandler) and h.proxies]
            self.assertTrue(used, "the mutant would send the bearer token through an environment proxy")
            real = g.UrllibTransport(armed=g.arm(dict(GATE)))
            self.assertFalse([h for h in real._opener.handlers if isinstance(h, urllib.request.ProxyHandler) and h.proxies])


if __name__ == "__main__":
    unittest.main(verbosity=1)
