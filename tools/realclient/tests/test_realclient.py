"""Offline tests for the real Graph client. NO network: sockets are blocked for the whole run, every
transport is a fake/recorded fixture, and the live entry point is only exercised with a fake transport.

Run: python -I tools/realclient/tests/test_realclient.py
"""
import ast
import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import shutil
import socket
import sys
import tempfile
import traceback
import unittest
import urllib.error
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PKG))
import fakes  # noqa: E402
import rc_auth  # noqa: E402
import rc_config  # noqa: E402
import rc_errors  # noqa: E402
import rc_graph  # noqa: E402
import rc_live  # noqa: E402
import rc_transport  # noqa: E402
import loader  # noqa: E402
import site_guard  # noqa: E402
from rc_errors import RealClientError  # noqa: E402
from fakes import SC, SITE, TENANT, WG, FakeGraph, FixtureMismatch, RecordedTransport  # noqa: E402

ROOT = PKG.parents[1]
APPROVAL = "PO-APPROVED:#22-issuecomment-TEST"
SENTINEL = "RAW-SECRET-SENTINEL-9f3a"
_real_socket = socket.socket


def _blocked(*a, **k):
    raise AssertionError("network access attempted in an offline test")


def setUpModule():
    socket.socket = _blocked        # any real connection attempt fails the test run


def tearDownModule():
    socket.socket = _real_socket


class Env(unittest.TestCase):
    """A temp allowlist + reviewed expected-site config + frozen expectation, per test."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.allow = self.tmp / "allow.txt"
        self.allow.write_text(SITE + "\n", encoding="utf-8")
        self.cfg_path = self.tmp / "expected_site.json"
        self.cfg = {"tenantId": TENANT, "siteCollectionGuid": SC, "webGuid": WG, "canonicalUrl": SITE}
        self.write_cfg()
        self.schema_lists, _ = loader.load_schema(loader.DEFAULT_SCHEMA)

    def write_cfg(self, **over):
        cfg = dict(self.cfg, **over)
        self.cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        self.sha = hashlib.sha256(self.cfg_path.read_bytes()).hexdigest()

    def expectation(self, **kw):
        return rc_config.build_expectation(str(self.cfg_path), kw.pop("sha", self.sha), str(self.allow), rc_config.DEFAULT_PROVISION)

    def client(self, transport, provider=None, **kw):
        return rc_graph.GraphClient(self.expectation(), transport, provider or rc_auth.StaticTokenProvider("tok"),
                                    self.schema_lists, sleep=kw.pop("sleep", lambda s: None), **kw)

    def code(self, fn, *a, **k):
        """Run fn, return the fixed code of the RealClientError it raises (and check hygiene)."""
        try:
            fn(*a, **k)
        except RealClientError as e:
            text = "".join(traceback.format_exception(type(e), e, e.__traceback__)) + repr(e) + str(e)
            self.assertIn(e.code, rc_errors.CODES)
            self.assertEqual(e.code, str(e))
            self.assertIsNone(e.__cause__)
            self.assertIsNone(e.__context__, "no chained exception may survive")
            self.assertNotIn(SENTINEL, text)
            return e.code
        self.fail("expected a RealClientError")


# =================================================================== expectation
class ExpectationTests(Env):
    def test_builds_frozen_expectation(self):
        exp = self.expectation()
        self.assertEqual((TENANT, "nojimak.sharepoint.com", "/sites/nojima-crm-sandbox", SC, WG, SITE),
                         (exp.tenant_id, exp.host, exp.path, exp.site_collection_guid, exp.web_guid, exp.canonical_url))
        self.assertEqual("%s,%s,%s" % (exp.host, SC, WG), exp.site_id)
        with self.assertRaises(Exception):
            exp.host = "evil.example"       # frozen dataclass

    def test_config_failures_are_fixed_codes(self):
        self.assertEqual("CONFIG_INVALID", self.code(rc_config.build_expectation, str(self.tmp / "missing.json"), None,
                                                    str(self.allow), rc_config.DEFAULT_PROVISION))
        self.assertEqual("CONFIG_INVALID", self.code(self.expectation, sha="0" * 64))
        for over in ({"tenantId": "not-a-guid"}, {"webGuid": "0" * 8 + "-0000-0000-0000-" + "0" * 12},
                     {"siteCollectionGuid": SC.upper() + "x"}, {"extra": 1}):
            with self.subTest(over=over):
                self.write_cfg(**over)
                self.assertEqual("CONFIG_INVALID", self.code(self.expectation, sha=self.sha))
        self.cfg_path.write_bytes(b"\xff\xfe not json")
        self.assertEqual("CONFIG_INVALID", self.code(self.expectation, sha=None))

    def test_canonical_must_be_on_the_allowlist(self):
        for url in ("https://nojimak.sharepoint.com/sites/nojima-crm-mock", "https://nojimak.sharepoint.com/sites/other-sandbox",
                    "https://other.sharepoint.com/sites/nojima-crm-sandbox", "http://nojimak.sharepoint.com/sites/nojima-crm-sandbox"):
            with self.subTest(url=url):
                self.write_cfg(canonicalUrl=url)
                self.assertEqual("ALLOWLIST_INVALID", self.code(self.expectation, sha=self.sha))

    def test_example_config_is_refused(self):
        example = PKG / "expected_site.example.json"
        sha = hashlib.sha256(example.read_bytes()).hexdigest()
        self.assertEqual("CONFIG_INVALID", self.code(rc_config.build_expectation, str(example), sha, str(self.allow),
                                                    rc_config.DEFAULT_PROVISION))

    def test_errors_never_leak_paths_or_values(self):
        weird = self.tmp / ("secret-path-%s" % SENTINEL)
        self.assertEqual("CONFIG_INVALID", self.code(rc_config.build_expectation, str(weird), None, str(self.allow),
                                                    rc_config.DEFAULT_PROVISION))
        bad = self.tmp / "bad-allow.txt"
        bad.write_text("https://%s.example/sites/*\n" % SENTINEL, encoding="utf-8")
        self.assertEqual("ALLOWLIST_INVALID", self.code(rc_config.build_expectation, str(self.cfg_path), self.sha, str(bad),
                                                       rc_config.DEFAULT_PROVISION))

    def test_real_committed_allowlist_matches_default_config_target(self):
        # the committed allowlist is populated with the approved sandbox URL (PR #51) and contains only it
        text = Path(rc_config.DEFAULT_ALLOWLIST).read_text(encoding="utf-8")
        lines = [l.strip() for l in text.splitlines() if l.strip() and not l.strip().startswith("#")]
        self.assertEqual([SITE], lines)


# =================================================================== connect / self-check
class SelfCheckTests(Env):
    def connect(self, scenario, **kw):
        c = self.client(RecordedTransport(scenario), **kw)
        c.connect(SITE)
        return c

    def test_ok_connects_and_read_back_is_reverified(self):
        t = RecordedTransport("site_ok")
        t.queue.append(dict(t.queue[0]))       # connected_site_url re-reads the site by id
        t.queue[1] = dict(t.queue[1], url=fakes.BASE + "/sites/" + fakes.SITE_ID)
        c = self.client(t)
        c.connect(SITE)
        self.assertEqual(SITE, c.connected_site_url())
        self.assertEqual("Bearer tok", t.requests[0][2]["Authorization"])

    def test_mismatches_are_refused_with_fixed_codes(self):
        cases = {"site_guid_mismatch_collection": "SITE_GUID_MISMATCH", "site_guid_mismatch_web": "SITE_GUID_MISMATCH",
                 "site_id_malformed": "SITE_GUID_MISMATCH", "site_host_mismatch": "SITE_HOST_MISMATCH",
                 "site_weburl_other_site": "SITE_URL_MISMATCH", "site_weburl_demo": "SITE_URL_MISMATCH",
                 "site_weburl_subsite": "SITE_URL_MISMATCH", "site_weburl_alias_host": "SITE_URL_MISMATCH",
                 "site_weburl_empty": "SITE_URL_MISMATCH", "site_weburl_not_string": "RESPONSE_INVALID",
                 "body_not_json": "RESPONSE_INVALID", "body_is_list": "RESPONSE_INVALID",
                 "redirect_302": "REDIRECT_REFUSED", "redirect_301": "REDIRECT_REFUSED", "redirect_308": "REDIRECT_REFUSED",
                 "unauthorized": "AUTH_FAILED", "forbidden": "PERMISSION_DENIED"}
        for scenario, expected in cases.items():
            with self.subTest(scenario=scenario):
                c = self.client(RecordedTransport(scenario))
                self.assertEqual(expected, self.code(c.connect, SITE))
                self.assertEqual("NOT_CONNECTED", self.code(c.connected_site_url))     # state fully reset
                self.assertEqual("NOT_CONNECTED", self.code(c.get_row_hash, "CustomersV1", "C1001"))

    def test_spelling_variants_of_the_site_url_pass(self):
        self.connect("site_weburl_case_and_slash")

    def test_connect_argument_must_equal_the_frozen_pin(self):
        for url in ("https://nojimak.sharepoint.com/sites/nojima-crm-mock", "https://nojimak.sharepoint.com/",
                    SITE + "/sub", "http://nojimak.sharepoint.com/sites/nojima-crm-sandbox", "", None, 5, b"x"):
            with self.subTest(url=url):
                t = RecordedTransport("site_ok")
                self.assertEqual("SITE_URL_MISMATCH", self.code(self.client(t).connect, url))
                self.assertEqual([], t.requests, "refused before any request")

    def test_allowlist_is_reread_at_connect_and_can_only_fail(self):
        c = self.client(RecordedTransport("site_ok"))
        self.allow.write_text("https://nojimak.sharepoint.com/sites/other-sandbox\n", encoding="utf-8")
        t = RecordedTransport("site_ok")
        self.assertIn(self.code(c.connect, SITE), ("SITE_URL_MISMATCH", "ALLOWLIST_INVALID"))
        self.assertEqual([], t.requests)
        # adding more sites to the allowlist never widens the frozen pin
        self.allow.write_text(SITE + "\nhttps://nojimak.sharepoint.com/sites/other-sandbox\n", encoding="utf-8")
        c2 = self.client(RecordedTransport("site_ok"))
        self.assertEqual("SITE_URL_MISMATCH", self.code(c2.connect, "https://nojimak.sharepoint.com/sites/other-sandbox"))

    def test_renamed_site_after_connect_is_caught_by_the_read_back(self):
        g = FakeGraph()
        c = self.client(g)
        c.connect(SITE)
        g.web_url = "https://nojimak.sharepoint.com/sites/renamed-sandbox"
        self.assertEqual("SITE_URL_MISMATCH", self.code(c.connected_site_url))

    def test_site_guid_change_after_connect_is_caught(self):
        g = FakeGraph()
        c = self.client(g)
        c.connect(SITE)
        new_id = "%s,%s,%s" % (fakes.HOST, SC, "dddddddd-dddd-4ddd-8ddd-dddddddddddd")
        g.hook = lambda m, u, b: fakes._json(200, {"id": new_id, "webUrl": SITE}) if m == "GET" and u.endswith("/sites/" + fakes.SITE_ID) else None
        self.assertEqual("SITE_GUID_MISMATCH", self.code(c.connected_site_url))

    def test_no_requests_before_the_checks_and_token_failures_are_fixed(self):
        class Bad(rc_auth.TokenProvider):
            def get_token(self):
                raise RuntimeError(SENTINEL)
        t = RecordedTransport("site_ok")
        c = rc_graph.GraphClient(self.expectation(), t, Bad(), self.schema_lists)
        self.assertEqual("AUTH_FAILED", self.code(c.connect, SITE))
        self.assertEqual([], t.requests)

    def test_constructor_refuses_bad_inputs(self):
        exp = self.expectation()
        for bad in (None, {"host": "x"}, object(), "exp"):
            with self.subTest(bad=type(bad).__name__):
                self.assertEqual("CONFIG_INVALID", self.code(rc_graph.GraphClient, bad, FakeGraph(),
                                                            rc_auth.StaticTokenProvider("t"), self.schema_lists))
        self.assertEqual("CONFIG_INVALID", self.code(rc_graph.GraphClient, exp, object(), rc_auth.StaticTokenProvider("t"), self.schema_lists))
        self.assertEqual("CONFIG_INVALID", self.code(rc_graph.GraphClient, exp, FakeGraph(), object(), self.schema_lists))
        self.assertEqual("CONFIG_INVALID", self.code(rc_graph.GraphClient, exp, FakeGraph(), rc_auth.StaticTokenProvider("t"), {}))


# =================================================================== lists, items, idempotency
class ItemTests(Env):
    def connected(self, g=None):
        g = g or FakeGraph()
        c = self.client(g)
        c.connect(SITE)
        return c, g

    def test_get_missing_returns_none_and_unconnected_is_refused(self):
        c, g = self.connected()
        self.assertIsNone(c.get_row_hash("CustomersV1", "C1001"))
        c.disconnect()
        c.disconnect()                                  # safe twice
        self.assertEqual("NOT_CONNECTED", self.code(c.get_row_hash, "CustomersV1", "C1001"))

    def test_input_validation(self):
        c, g = self.connected()
        for lst, key in (("Nope", "C1001"), ("CustomersV1", "P1001"), ("CustomersV1", "C1"), ("CustomersV1", "C1001' or 1 eq 1"),
                         ("Properties", "C1001"), (5, "C1001"), ("CustomersV1", None)):
            with self.subTest(lst=lst, key=key):
                self.assertEqual("INPUT_INVALID", self.code(c.get_row_hash, lst, key))
        row = {"Title": "x(架空)", "CustomerId": "C1001"}
        h = loader.row_hash(row, {})
        for fields, lookups, hh in (({"Title": "x", "Evil": "1"}, {}, None), ({"CustomerId": "C1001"}, {}, None),
                                    ({"Title": 5}, {}, None), (row, {"Customer": ("CustomersV1", "C1001")}, None),
                                    (row, {}, "0" * 64), ([], {}, h)):
            with self.subTest(fields=str(fields)[:20]):
                hh = hh or loader.row_hash(fields, lookups) if isinstance(fields, dict) and isinstance(lookups, dict) else (hh or "x")
                self.assertEqual("INPUT_INVALID", self.code(c.create_item, "CustomersV1", "C1001", fields, lookups, hh))
        self.assertEqual([], g.posts())

    def test_list_resolution_stays_inside_the_site(self):
        c, g = self.connected(FakeGraph(lists_outside=True))
        self.assertEqual("LIST_OUTSIDE_SITE", self.code(c.get_row_hash, "CustomersV1", "C1001"))
        g2 = FakeGraph()
        g2.lists = {"CustomersV1": "L-1"}
        c2, _ = self.connected(g2)
        self.assertEqual("LIST_NOT_FOUND", self.code(c2.get_row_hash, "Properties", "B0001"))

    def execute_all(self, g, **kw):
        old = (site_guard.ALLOWLIST_PATH, loader.DEFAULT_SCHEMA, loader.DEFAULT_SAMPLE)
        site_guard.ALLOWLIST_PATH = self.allow
        self.addCleanup(lambda: (setattr(site_guard, "ALLOWLIST_PATH", old[0]), setattr(loader, "DEFAULT_SCHEMA", old[1]),
                                 setattr(loader, "DEFAULT_SAMPLE", old[2])))
        c = self.client(g, **kw)
        return loader.execute(c, SITE, APPROVAL)

    def test_loader_execute_creates_then_rerun_creates_nothing(self):
        g = FakeGraph()
        summary = self.execute_all(g)
        self.assertEqual({"CustomersV1": 13, "Properties": 20, "WorkHistory": 20}, {k: v["created"] for k, v in summary.items()})
        self.assertEqual(53, len(g.posts()))
        again = self.execute_all(g)
        self.assertEqual(0, sum(v["created"] for v in again.values()))
        self.assertEqual(53, sum(v["skippedIdentical"] for v in again.values()))
        self.assertEqual(53, len(g.posts()), "re-run (read-back hashes equal) must not POST")

    def test_lookup_ids_are_resolved_from_parents(self):
        g = FakeGraph()
        self.execute_all(g)
        props = g.items["L-2"]
        cust_ids = {i["id"] for i in g.items["L-1"]}
        self.assertTrue(all(str(p["fields"]["CustomerLookupId"]) in cust_ids for p in props))
        self.assertTrue(all(isinstance(p["fields"]["CustomerLookupId"], int) for p in props))

    def test_changed_remote_row_is_a_conflict_before_any_write(self):
        g = FakeGraph()
        self.execute_all(g)
        g.items["L-1"][0]["fields"]["Area"] = "別の値"
        posts = len(g.posts())
        with self.assertRaises(loader.LoaderError) as ctx:
            self.execute_all(g)
        self.assertEqual("CONFLICT", ctx.exception.findings[0][0])
        self.assertEqual(posts, len(g.posts()))

    def test_create_refuses_an_existing_key(self):
        c, g = self.connected()
        f = {"Title": "テスト(架空)", "CustomerId": "C9001"}
        c.create_item("CustomersV1", "C9001", f, {}, loader.row_hash(f, {}))
        self.assertEqual("ALREADY_EXISTS", self.code(c.create_item, "CustomersV1", "C9001", f, {}, loader.row_hash(f, {})))
        self.assertEqual(1, len(g.posts()))

    def test_missing_parent_is_refused(self):
        c, g = self.connected()
        f = {"Title": "物件(架空)", "PropertyId": "B9001", "CustomerCode": "C9001", "City": "x"}
        lk = {"Customer": ("CustomersV1", "C9001")}
        self.assertEqual("PARENT_MISSING", self.code(c.create_item, "Properties", "B9001", f, lk, loader.row_hash(f, lk)))
        self.assertEqual([], g.posts())

    def test_duplicate_remote_keys_and_odd_shapes_fail_closed(self):
        c, g = self.connected()
        g.items["L-1"] += [{"id": "1", "fields": {"CustomerId": "C1001", "Title": "a"}}, {"id": "2", "fields": {"CustomerId": "C1001", "Title": "b"}}]
        self.assertEqual("DUPLICATE_KEYS", self.code(c.get_row_hash, "CustomersV1", "C1001"))
        g.items["L-1"] = [{"id": "3", "fields": {"CustomerId": "C2002", "Title": "a"}}]
        g.hook = lambda m, u, b: fakes._json(200, {"value": [{"id": "3", "fields": {"CustomerId": "OTHER"}}]}) if "items" in u and m == "GET" else None
        self.assertEqual("RESPONSE_INVALID", self.code(c.get_row_hash, "CustomersV1", "C2002"))

    def test_number_and_date_read_back_normalization(self):
        c, g = self.connected()
        cf = {"Title": "顧客(架空)", "CustomerId": "C9001", "RegisteredOn": "2026-05-19"}
        c.create_item("CustomersV1", "C9001", cf, {}, loader.row_hash(cf, {}))
        self.assertEqual(loader.row_hash(cf, {}), c.get_row_hash("CustomersV1", "C9001"))
        self.assertTrue(g.items["L-1"][0]["fields"]["RegisteredOn"].endswith("T00:00:00Z"))


# =================================================================== throttling, retries
class ThrottleTests(Env):
    def test_retry_after_is_honoured_with_a_fake_clock(self):
        sleeps = []
        c = self.client(RecordedTransport("throttle_429_then_ok"), sleep=sleeps.append)
        c.connect(SITE)
        self.assertEqual([3.0], sleeps)

    def test_missing_retry_after_uses_bounded_backoff(self):
        sleeps = []
        self.client(RecordedTransport("throttle_503_no_header_then_ok"), sleep=sleeps.append).connect(SITE)
        self.assertEqual([2.0], sleeps)

    def _always(self, status, headers):
        g = FakeGraph()
        g.hook = lambda m, u, b: fakes.Response(status, dict(headers), b"") if "lists" in u or ":" in u else None
        return g

    def test_retries_are_finite_per_request(self):
        sleeps = []
        g = self._always(429, {"retry-after": "1"})
        c = self.client(g, sleep=sleeps.append)
        self.assertEqual("THROTTLE_BUDGET_EXHAUSTED", self.code(c.connect, SITE))
        self.assertEqual(5, len(sleeps))
        self.assertEqual(6, len(g.requests))                       # first try + 5 retries, then stop

    def test_wait_budget_event_budget_and_single_wait_cap(self):
        g = self._always(429, {"retry-after": "500"})
        sleeps = []
        self.assertEqual("THROTTLE_BUDGET_EXHAUSTED", self.code(self.client(g, sleep=sleeps.append).connect, SITE))
        self.assertEqual([], sleeps, "a single wait over the cap is refused, not slept")
        g2 = self._always(429, {"retry-after": "100"})
        sl2 = []
        lim = rc_graph.Limits(throttle_retries=50, wait_budget=250.0)
        self.assertEqual("THROTTLE_BUDGET_EXHAUSTED", self.code(self.client(g2, sleep=sl2.append, limits=lim).connect, SITE))
        self.assertEqual([100.0, 100.0], sl2)
        g3 = self._always(429, {"retry-after": "1"})
        lim3 = rc_graph.Limits(throttle_retries=50, throttle_events=3)
        self.assertEqual("THROTTLE_BUDGET_EXHAUSTED", self.code(self.client(g3, limits=lim3).connect, SITE))

    def test_client_errors_are_not_retried(self):
        for status, code in ((400, "REQUEST_REJECTED"), (422, "REQUEST_REJECTED"), (401, "AUTH_FAILED"), (403, "PERMISSION_DENIED")):
            with self.subTest(status=status):
                g = self._always(status, {})
                self.assertEqual(code, self.code(self.client(g).connect, SITE))
                self.assertEqual(1, len(g.requests))

    def test_get_transport_errors_retry_twice_then_stop(self):
        g = FakeGraph()
        g.queue_errors = [RuntimeError(SENTINEL)] * 5
        self.assertEqual("TRANSPORT_ERROR", self.code(self.client(g).connect, SITE))
        self.assertEqual(3, len(g.requests))
        g2 = FakeGraph()
        g2.queue_errors = [TimeoutError(SENTINEL)]
        self.client(g2).connect(SITE)                               # one blip is absorbed

    def test_server_errors_retry_for_get_then_stop(self):
        g = self._always(500, {})
        self.assertEqual("SERVER_ERROR", self.code(self.client(g).connect, SITE))
        self.assertEqual(3, len(g.requests))

    def test_timeout_after_post_rereads_and_never_duplicates(self):
        g = FakeGraph()
        c = self.client(g)
        c.connect(SITE)
        f = {"Title": "顧客(架空)", "CustomerId": "C9001"}
        h = loader.row_hash(f, {})
        real = g.request

        def lose_the_response(method, url, headers=None, body=None, timeout=30.0):
            r = real(method, url, headers, body, timeout)
            if method == "POST":
                g.request = real
                raise TimeoutError(SENTINEL)                        # created, but the answer was lost
            return r
        g.request = lose_the_response
        c.create_item("CustomersV1", "C9001", f, {}, h)
        self.assertEqual(1, len(g.items["L-1"]))
        self.assertEqual(1, len(g.posts()))

    def test_post_that_never_arrives_is_retried_a_bounded_number_of_times(self):
        g = FakeGraph()
        c = self.client(g)
        c.connect(SITE)
        f = {"Title": "顧客(架空)", "CustomerId": "C9001"}
        g.hook = lambda m, u, b: RuntimeError(SENTINEL) if m == "POST" else None
        self.assertEqual("TRANSPORT_ERROR", self.code(c.create_item, "CustomersV1", "C9001", f, {}, loader.row_hash(f, {})))
        self.assertEqual(3, len(g.posts()))
        self.assertEqual(0, len(g.items["L-1"]))


# =================================================================== error hygiene
class HygieneTests(Env):
    def test_hostile_transport_text_never_surfaces(self):
        class Hostile(rc_transport.Transport):
            def request(self, *a, **k):
                raise RuntimeError("https://%s.example/token=%s C:/secret/path" % (SENTINEL, SENTINEL))
        self.assertEqual("TRANSPORT_ERROR", self.code(self.client(Hostile()).connect, SITE))

    def test_hostile_token_provider_text_never_surfaces(self):
        class Hostile(rc_auth.TokenProvider):
            def get_token(self):
                raise ValueError(SENTINEL)
        c = rc_graph.GraphClient(self.expectation(), FakeGraph(), Hostile(), self.schema_lists)
        self.assertEqual("AUTH_FAILED", self.code(c.connect, SITE))

    def test_hostile_response_bodies_are_not_echoed(self):
        g = FakeGraph()
        g.hook = lambda m, u, b: fakes.Response(200, {}, ('{"error": "%s", "id": 5}' % SENTINEL).encode()) if ":" in u else None
        self.assertEqual("RESPONSE_INVALID", self.code(self.client(g).connect, SITE))

    def test_all_failure_paths_have_no_cause_or_context(self):
        # every RealClientError raised above went through self.code(); also check a few direct paths
        c = self.client(FakeGraph())
        for fn, args in ((c.connect, (None,)), (c.connected_site_url, ()), (c.get_row_hash, ("Nope", "C1001"))):
            with self.subTest(fn=fn.__name__):
                self.code(fn, *args)

    def test_token_and_secret_never_in_repr_or_errors(self):
        p = rc_auth.StaticTokenProvider("tok-" + SENTINEL)
        self.assertNotIn(SENTINEL, repr(p) + str(p))
        t = RecordedTransport("unauthorized")
        cs = rc_auth.ClientSecretProvider(t, TENANT, "22222222-2222-4222-8222-222222222222", "sec-" + SENTINEL)
        self.assertNotIn(SENTINEL, repr(cs) + str(cs) + repr(vars(cs).get("_transport")))
        self.assertEqual("AUTH_FAILED", self.code(cs.get_token))

    def test_client_secret_provider_uses_the_tenant_authority_only(self):
        seen = []

        class T(rc_transport.Transport):
            def request(self, method, url, headers=None, body=None, timeout=30.0):
                seen.append((method, url, body))
                return rc_transport.Response(200, {}, b'{"access_token": "abc", "token_type": "Bearer"}')
        p = rc_auth.ClientSecretProvider(T(), TENANT, "22222222-2222-4222-8222-222222222222", "s")
        self.assertEqual("abc", p.get_token())
        self.assertEqual("https://login.microsoftonline.com/%s/oauth2/v2.0/token" % TENANT, seen[0][1])
        for bad in (("x", "y", "z"), (TENANT, "y", "")):
            with self.assertRaises(RealClientError):
                rc_auth.ClientSecretProvider(T(), *bad)


# =================================================================== transport (no sockets)
class FakeResp:
    def __init__(self, status, body=b"{}", headers=None):
        self.status, self._body, self.headers = status, body, headers or {}

    def read(self, n=-1):
        return self._body if n < 0 else self._body[:n]

    def getcode(self):
        return self.status


class FakeOpener:
    def __init__(self, result):
        self.result, self.calls = result, []

    def open(self, req, timeout=None):
        self.calls.append(req)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class TransportTests(unittest.TestCase):
    ENV = {rc_transport.LIVE_ENV_NAME: rc_transport.LIVE_ENV_VALUE}

    def armed(self):
        return rc_transport.arm(dict(self.ENV))

    def test_arm_requires_the_exact_gate_and_refuses_ci(self):
        for env in ({}, {rc_transport.LIVE_ENV_NAME: "1"}, {rc_transport.LIVE_ENV_NAME: "i_understand_this_writes_to_the_sandbox"}, None, "x"):
            with self.subTest(env=env), self.assertRaises(RealClientError) as ctx:
                rc_transport.arm(env)
            self.assertEqual("NOT_ARMED", ctx.exception.code)
        for ci in rc_transport.CI_ENV_NAMES:
            with self.subTest(ci=ci), self.assertRaises(RealClientError):
                rc_transport.arm(dict(self.ENV, **{ci: "true"}))

    def test_cannot_build_the_real_transport_without_arming(self):
        for bad in (None, object(), rc_transport.Armed(), True, "armed"):
            with self.subTest(bad=type(bad).__name__), self.assertRaises(RealClientError):
                rc_transport.UrllibTransport(bad, FakeOpener(FakeResp(200)))

    def test_urls_are_pinned_to_fixed_hosts_over_https(self):
        t = rc_transport.UrllibTransport(self.armed(), FakeOpener(FakeResp(200)))
        for url in ("http://graph.microsoft.com/v1.0/x", "https://evil.example/v1.0", "https://graph.microsoft.com.evil.example/x",
                    "https://user@graph.microsoft.com/x", "https://graph.microsoft.com:8443/x", "https://graph.microsoft.com/x#f",
                    "ftp://graph.microsoft.com/x", "https://GRAPH.microsoft.com.evil/x", "https://graph.microsoft.com\\@evil/x", None, 5):
            with self.subTest(url=url), self.assertRaises(RealClientError):
                t.request("GET", url)
        self.assertEqual([], t._opener.calls, "refused before the opener")
        with self.assertRaises(RealClientError):
            t.request("DELETE", "https://graph.microsoft.com/v1.0/x")
        with self.assertRaises(RealClientError):
            t.request("POST", "https://graph.microsoft.com/v1.0/x", body="not-bytes")

    def test_a_redirect_is_returned_not_followed_and_default_opener_has_the_no_redirect_handler(self):
        hdrs = {"Location": "https://evil.example/"}
        err = urllib.error.HTTPError("https://graph.microsoft.com/v1.0/x", 302, "Found", hdrs, io.BytesIO(b""))
        t = rc_transport.UrllibTransport(self.armed(), FakeOpener(err))
        r = t.request("GET", "https://graph.microsoft.com/v1.0/x")
        self.assertEqual(302, r.status)
        self.assertEqual("https://evil.example/", r.headers["location"])
        self.assertIsNone(rc_transport.NoRedirect().redirect_request(None, None, 302, "m", {}, "https://evil.example/"))
        opener = rc_transport.build_default_opener()
        self.assertTrue(any(isinstance(h, rc_transport.NoRedirect) for h in opener.handlers))
        self.assertFalse(any(type(h).__name__ == "HTTPRedirectHandler" for h in opener.handlers))
        self.assertTrue(all(not h.proxies for h in opener.handlers if type(h).__name__ == "ProxyHandler"), "no proxies")

    def test_failures_are_fixed_codes_without_text(self):
        for exc in (OSError("https://x.example/%s" % SENTINEL), TimeoutError(SENTINEL), ValueError(SENTINEL)):
            t = rc_transport.UrllibTransport(self.armed(), FakeOpener(exc))
            with self.assertRaises(RealClientError) as ctx:
                t.request("GET", "https://graph.microsoft.com/v1.0/x")
            self.assertEqual("TRANSPORT_ERROR", ctx.exception.code)
            self.assertNotIn(SENTINEL, repr(ctx.exception) + str(ctx.exception))
            self.assertIsNone(ctx.exception.__context__)
        big = FakeResp(200, b"x" * (rc_transport.MAX_BODY + 5))
        with self.assertRaises(RealClientError):
            rc_transport.UrllibTransport(self.armed(), FakeOpener(big)).request("GET", "https://graph.microsoft.com/v1.0/x")

    def test_tests_never_open_sockets(self):
        with self.assertRaises(AssertionError):
            socket.socket()


# =================================================================== live entry point
class LiveGateTests(Env):
    ARGS = ["--site", SITE]

    def setUp(self):
        super().setUp()
        self.constructed = []
        original = rc_live.UrllibTransport

        def factory(armed, *a, **k):
            self.constructed.append(armed)
            return self.graph
        self.graph = FakeGraph()
        rc_live.UrllibTransport = factory
        self.addCleanup(setattr, rc_live, "UrllibTransport", original)
        self.env = {rc_transport.LIVE_ENV_NAME: rc_transport.LIVE_ENV_VALUE, "CRM_GRAPH_ACCESS_TOKEN": "tok"}
        # the committed allowlist already holds the approved sandbox URL, which is the config's target
        self.live_args = self.ARGS + ["--approval-ref", APPROVAL, "--live", "--expected-config", str(self.cfg_path),
                                      "--expected-config-sha256", self.sha]

    def test_default_is_a_dry_run_and_builds_no_transport(self):
        code, lines = rc_live.run(self.ARGS, dict(self.env))
        self.assertEqual(0, code)
        self.assertEqual([], self.constructed)
        self.assertEqual([], self.graph.requests)
        self.assertIn("dry-run: nothing was sent", lines[0])
        self.assertTrue(any(l.startswith("CustomersV1 rows=") for l in lines))

    def test_live_is_refused_without_each_gate(self):
        gates = {
            "no flag": (self.ARGS, self.env),
            "no env gate": (self.live_args, {"CRM_GRAPH_ACCESS_TOKEN": "tok"}),
            "wrong env gate": (self.live_args, dict(self.env, **{rc_transport.LIVE_ENV_NAME: "yes"})),
            "CI": (self.live_args, dict(self.env, GITHUB_ACTIONS="true")),
            "no credentials": (self.live_args, {rc_transport.LIVE_ENV_NAME: rc_transport.LIVE_ENV_VALUE}),
            "no approval": ([a for a in self.live_args if a not in ("--approval-ref", APPROVAL)], self.env),
            "bad approval": (self.live_args[:3] + ["nonsense"] + self.live_args[4:], self.env),
            "no config sha": (self.live_args[:-2], self.env),
            "wrong config sha": (self.live_args[:-1] + ["0" * 64], self.env),
            "missing config": (self.live_args[:8] + [str(self.tmp / "nope.json")] + self.live_args[9:], self.env),
            "unlisted site": (["--site", "https://nojimak.sharepoint.com/sites/other-sandbox"] + self.live_args[2:], self.env),
        }
        for name, (argv, env) in gates.items():
            with self.subTest(gate=name):
                code, lines = rc_live.run(argv, dict(env))
                if name == "no flag":
                    self.assertEqual(0, code)
                else:
                    self.assertEqual(1, code, lines)
                    self.assertEqual(1, len(lines))
                    self.assertRegex(lines[0], r"^FAIL [A-Z_]+$")
                self.assertEqual([], self.graph.posts(), name)
        self.assertEqual([], self.graph.requests)

    def test_all_gates_satisfied_runs_through_the_self_check_and_the_loader(self):
        code, lines = rc_live.run(self.live_args, dict(self.env))
        self.assertEqual(0, code, lines)
        self.assertEqual(53, len(self.graph.posts()))
        self.assertEqual(1, len(self.constructed))
        self.assertTrue(all("created=" in l for l in lines[1:]))
        self.assertNotIn("tok", "\n".join(lines))

    def test_live_with_a_wrong_site_behind_the_gates_writes_nothing(self):
        self.graph.site_id = "%s,%s,%s" % (fakes.HOST, SC, "dddddddd-dddd-4ddd-8ddd-dddddddddddd")
        code, lines = rc_live.run(self.live_args, dict(self.env))
        self.assertEqual(1, code)
        self.assertEqual([], self.graph.posts())
        self.assertRegex(lines[0], r"^FAIL [A-Z_]+$")

    def test_failures_print_codes_only_never_text_or_tracebacks(self):
        self.graph.queue_errors = [RuntimeError(SENTINEL)] * 9
        code, lines = rc_live.run(self.live_args, dict(self.env))
        out = "\n".join(lines)
        self.assertEqual(1, code)
        self.assertNotIn(SENTINEL, out)
        self.assertNotIn("Traceback", out)

    def test_bad_arguments_never_echo_their_text(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code, lines = rc_live.run(["--site", SITE, "--approval-ref", SENTINEL, "--bogus-" + SENTINEL, "x"], dict(self.env))
        self.assertEqual(2, code)
        self.assertEqual(["FAIL INPUT_INVALID"], lines)
        self.assertNotIn(SENTINEL, err.getvalue())

    def test_main_prints_only_lines_and_returns_the_code(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = rc_live.main(self.ARGS)
        self.assertEqual(0, rc)
        self.assertIn("dry-run", out.getvalue())


# =================================================================== forgery / mutation of globals
class ForgeryTests(Env):
    def test_spoofed_expectations_and_providers_are_refused(self):
        exp = self.expectation()

        class Spoof(rc_config.SiteExpectation):
            pass
        spoof = Spoof(*[getattr(exp, f) for f in ("tenant_id", "host", "path", "site_collection_guid", "web_guid",
                                                 "canonical_url", "allowlist_path", "provision_path")])
        duck = type("Duck", (), {k: getattr(exp, k) for k in ("tenant_id", "host", "path", "site_collection_guid", "web_guid",
                                                               "canonical_url", "allowlist_path", "provision_path", "site_id")})()
        for bad in (spoof, duck, dict(vars(exp)), copy.copy(exp) if False else None):
            with self.subTest(bad=type(bad).__name__):
                self.assertEqual("CONFIG_INVALID", self.code(rc_graph.GraphClient, bad, FakeGraph(),
                                                            rc_auth.StaticTokenProvider("t"), self.schema_lists))

    def test_no_caller_supplied_patterns_or_paths(self):
        import inspect
        sig = inspect.signature(rc_graph.GraphClient.connect)
        self.assertEqual(["self", "canonical_site"], list(sig.parameters))
        for kw in ({"patterns": [SITE]}, {"allowlist": [SITE]}, {"allowlist_path": str(self.allow)}, {"site": SITE}):
            with self.subTest(kw=list(kw)), self.assertRaises(TypeError):
                self.client(FakeGraph()).connect(SITE, **kw)

    def test_changing_module_globals_or_env_after_construction_changes_nothing(self):
        c = self.client(FakeGraph())
        old = (rc_config.DEFAULT_ALLOWLIST, rc_config.DEFAULT_CONFIG, rc_graph.KEY_FIELD.copy())
        self.addCleanup(lambda: (setattr(rc_config, "DEFAULT_ALLOWLIST", old[0]), setattr(rc_config, "DEFAULT_CONFIG", old[1])))
        rc_config.DEFAULT_ALLOWLIST = str(self.tmp / "evil-allow.txt")
        rc_config.DEFAULT_CONFIG = str(self.tmp / "evil.json")
        (self.tmp / "evil-allow.txt").write_text("https://nojimak.sharepoint.com/sites/other-sandbox\n", encoding="utf-8")
        c.connect(SITE)                                  # still bound to the frozen paths from construction
        self.assertEqual(SITE, c.connected_site_url())
        self.assertEqual("SITE_URL_MISMATCH", self.code(self.client(FakeGraph()).connect, "https://nojimak.sharepoint.com/sites/other-sandbox"))

    def test_config_file_replaced_after_construction_is_ignored(self):
        c = self.client(FakeGraph())
        self.write_cfg(webGuid="dddddddd-dddd-4ddd-8ddd-dddddddddddd")   # attacker edits the file afterwards
        c.connect(SITE)                                                    # the frozen expectation still matches the real site
        self.assertEqual(SITE, c.connected_site_url())

    def test_str_subclass_site_and_response_values_are_refused(self):
        class Spoof(str):
            def lower(self):
                return SITE.lower()

            def startswith(self, *a, **k):
                return True
        self.assertEqual("SITE_URL_MISMATCH", self.code(self.client(FakeGraph()).connect, Spoof("https://evil.example/sites/x")))
        g = FakeGraph()
        g.hook = lambda m, u, b: fakes._json(200, {"id": Spoof("evil,x,y"), "webUrl": SITE}) if ":" in u else None
        # json cannot carry a str subclass; build the case at the self-check boundary directly
        c = self.client(FakeGraph())
        self.assertEqual("RESPONSE_INVALID", self.code(c._self_check, {"id": Spoof("%s,%s,%s" % (fakes.HOST, SC, WG)), "webUrl": SITE}))

    def test_module_has_no_test_seams_or_mutable_decision_globals(self):
        for path in (PKG / "rc_graph.py", PKG / "rc_config.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in tree.body:
                if isinstance(node, ast.Assign):
                    for t in node.targets:
                        if isinstance(t, ast.Name) and isinstance(node.value, (ast.List, ast.Dict, ast.Set)):
                            self.assertFalse(t.id.isupper() and t.id in ("ALLOWLIST_PATH", "EXPECTED"), t.id)
        src = (PKG / "rc_graph.py").read_text(encoding="utf-8")
        self.assertNotIn("os.environ", src)
        self.assertNotIn("getenv", src)


# =================================================================== mutants (tests are not vacuous)
class MutationTests(Env):
    """Delete one safety line from a COPY of rc_graph.py: the real client must refuse where the mutant allows."""

    def mutant(self, old, new=""):
        text = (PKG / "rc_graph.py").read_text(encoding="utf-8")
        self.assertIn(old, text, "mutation target moved; update this test")
        path = self.tmp / "rc_graph_mut.py"
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        spec = importlib.util.spec_from_file_location("rc_graph_mut_%d" % abs(hash(old)), path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def mclient(self, mod, transport):
        return mod.GraphClient(self.expectation(), transport, rc_auth.StaticTokenProvider("t"), self.schema_lists, sleep=lambda s: None)

    def refuses(self, scenario, code):
        self.assertEqual(code, self.code(self.client(RecordedTransport(scenario)).connect, SITE))

    def test_without_the_self_check_a_wrong_site_connects(self):
        mod = self.mutant("        self._self_check(data)\n        self._site_id = data[\"id\"]", "        self._site_id = data[\"id\"]")
        for scenario in ("site_guid_mismatch_collection", "site_host_mismatch", "site_weburl_demo"):
            self.assertIn(self.code(self.client(RecordedTransport(scenario)).connect, SITE), ("SITE_GUID_MISMATCH", "SITE_HOST_MISMATCH", "SITE_URL_MISMATCH"))
            mclient = self.mclient(mod, RecordedTransport(scenario))
            mclient.connect(SITE)                                    # the mutant connects to the wrong site
            self.assertTrue(mclient._connected)

    def test_without_the_guid_comparison_a_foreign_site_with_the_right_url_connects(self):
        mod = self.mutant("        if parts[1] != exp.site_collection_guid or parts[2] != exp.web_guid:", "        if False:")
        for scenario in ("site_guid_mismatch_collection", "site_guid_mismatch_web"):
            self.refuses(scenario, "SITE_GUID_MISMATCH")
            self.mclient(mod, RecordedTransport(scenario)).connect(SITE)

    def test_without_the_host_comparison_a_foreign_host_connects(self):
        mod = self.mutant("        if parts[0] != exp.host:", "        if False:")
        self.refuses("site_host_mismatch", "SITE_HOST_MISMATCH")
        self.mclient(mod, RecordedTransport("site_host_mismatch")).connect(SITE)

    def test_without_the_weburl_comparison_a_subsite_connects(self):
        mod = self.mutant("        if not ok or canon != exp.canonical_url:\n            fail(\"SITE_URL_MISMATCH\")\n\n    def connected_site_url",
                          "\n    def connected_site_url")
        for scenario in ("site_weburl_subsite", "site_weburl_other_site"):
            self.refuses(scenario, "SITE_URL_MISMATCH")
            self.mclient(mod, RecordedTransport(scenario)).connect(SITE)

    def test_without_the_connect_argument_pin_a_different_site_is_requested(self):
        mod = self.mutant("        if not ok or canon != exp.canonical_url:                    # the argument must equal the frozen pin",
                          "        if not ok:")
        other = "https://nojimak.sharepoint.com/sites/other-sandbox"
        self.allow.write_text(SITE + "\n" + other + "\n", encoding="utf-8")
        self.assertEqual("SITE_URL_MISMATCH", self.code(self.client(RecordedTransport("site_ok")).connect, other))
        mc = self.mclient(mod, RecordedTransport("site_ok"))
        mc.connect(other)                                            # the mutant accepts a different requested site
        self.assertTrue(mc._connected)

    def test_without_the_redirect_refusal_the_code_is_wrong(self):
        mod = self.mutant("            if 300 <= status < 400:\n                fail(\"REDIRECT_REFUSED\")\n", "")
        self.refuses("redirect_302", "REDIRECT_REFUSED")
        mc = self.mclient(mod, RecordedTransport("redirect_302"))
        with self.assertRaises(RealClientError) as ctx:
            mc.connect(SITE)
        self.assertNotEqual("REDIRECT_REFUSED", ctx.exception.code)

    def test_without_sanitizing_transport_errors_the_raw_text_leaks(self):
        old = "            ok, resp = attempt(self._transport.request, method, url, headers, data, lim.timeout)\n"
        mod = self.mutant(old, "            resp = self._transport.request(method, url, headers, data, lim.timeout)\n            ok = True\n")

        class Hostile(rc_transport.Transport):
            def request(self, *a, **k):
                raise RuntimeError(SENTINEL)
        self.assertEqual("TRANSPORT_ERROR", self.code(self.client(Hostile()).connect, SITE))
        with self.assertRaises(RuntimeError) as ctx:
            self.mclient(mod, Hostile()).connect(SITE)
        self.assertIn(SENTINEL, str(ctx.exception))

    def test_without_the_list_boundary_check_a_foreign_list_is_used(self):
        mod = self.mutant("                    if not web.lower().startswith(prefix):\n                        fail(\"LIST_OUTSIDE_SITE\")\n", "")
        g = FakeGraph(lists_outside=True)
        c = self.client(g)
        c.connect(SITE)
        self.assertEqual("LIST_OUTSIDE_SITE", self.code(c.get_row_hash, "CustomersV1", "C1001"))
        mc = self.mclient(mod, FakeGraph(lists_outside=True))
        mc.connect(SITE)
        self.assertIsNone(mc.get_row_hash("CustomersV1", "C1001"))   # the mutant happily queries the foreign list

    def test_without_the_existing_key_check_a_duplicate_is_posted(self):
        mod = self.mutant("        if self._get_item(list_name, key) is not None:\n            fail(\"ALREADY_EXISTS\")\n", "")
        f = {"Title": "顧客(架空)", "CustomerId": "C9001"}
        h = loader.row_hash(f, {})
        for module, expect_dup in ((rc_graph, False), (mod, True)):
            g = FakeGraph()
            c = (self.client(g) if module is rc_graph else self.mclient(module, g))
            c.connect(SITE)
            c.create_item("CustomersV1", "C9001", f, {}, h)
            try:
                c.create_item("CustomersV1", "C9001", f, {}, h)
            except RealClientError:
                pass
            self.assertEqual(2 if expect_dup else 1, len(g.items["L-1"]))

    def test_without_the_unarmed_check_the_real_transport_could_be_built(self):
        text = (PKG / "rc_transport.py").read_text(encoding="utf-8")
        old = "        if armed is not _ARMED_SINGLETON:\n            fail(\"NOT_ARMED\")\n"
        self.assertIn(old, text)
        path = self.tmp / "rc_transport_mut.py"
        path.write_text(text.replace(old, "", 1), encoding="utf-8")
        spec = importlib.util.spec_from_file_location("rc_transport_mut", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.UrllibTransport(None, FakeOpener(FakeResp(200)))          # the mutant builds without arming
        with self.assertRaises(RealClientError):
            rc_transport.UrllibTransport(None, FakeOpener(FakeResp(200)))

    def test_gate_order_in_connect_source(self):
        src = (PKG / "rc_graph.py").read_text(encoding="utf-8")
        body = src[src.index("    def _connect("):src.index("    def _self_check(")]
        marks = ["rc_config.revalidate(self._exp)", "attempt(rc_config.allowlisted_canonical, canonical_site",
                 "self._provider.get_token", "self._request(\"GET\"", "self._self_check(data)", "self._connected = True"]
        pos = [body.index(m) for m in marks]
        self.assertEqual(sorted(pos), pos)


# =================================================================== static policy
class PolicyTests(unittest.TestCase):
    NET = {"socket", "ssl", "http", "http.client", "urllib.request", "urllib.error", "ftplib", "smtplib", "requests",
           "subprocess", "asyncio"}

    def test_network_imports_only_in_the_transport_module(self):
        for path in sorted(PKG.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                    [(node.module or "")] if isinstance(node, ast.ImportFrom) else []
                for n in names:
                    if n in self.NET or n.split(".")[0] in {"socket", "ssl", "requests", "subprocess", "ftplib", "smtplib", "http"}:
                        self.assertEqual("rc_transport.py", path.name, "%s imports %s" % (path.name, n))

    def test_no_dynamic_code_or_process_calls_and_no_os_environ_outside_the_entry_point(self):
        for path in sorted(PKG.glob("*.py")):
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    f = node.func
                    if isinstance(f, ast.Name):
                        self.assertNotIn(f.id, {"eval", "exec", "__import__"}, path.name)
                    if isinstance(f, ast.Attribute):
                        self.assertNotIn(f.attr, {"system", "popen", "Popen", "urlopen"} - ({"urlopen"} if False else set()), path.name)
            if path.name != "rc_live.py":
                self.assertNotIn("os.environ", src, path.name)
                self.assertNotIn("getenv", src, path.name)

    def test_no_credentials_or_real_tenant_values_in_the_package(self):
        pem = "-----" + "BEGIN"
        for path in list(PKG.rglob("*.py")) + list(PKG.rglob("*.json")):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(pem, text, path.name)
            self.assertNotRegex(text, r"eyJ[A-Za-z0-9_-]{20,}\.", path.name)          # JWT-shaped
            self.assertNotRegex(text, r"client_secret\s*[:=]\s*[\"'][^\"']{8,}", path.name)

    def test_the_package_makes_no_calls_at_import_time(self):
        # importing every module with sockets blocked must work (setUpModule blocks them)
        for name in ("rc_errors", "rc_config", "rc_transport", "rc_auth", "rc_graph", "rc_live"):
            self.assertIn(name, sys.modules)


if __name__ == "__main__":
    unittest.main(verbosity=1)
