"""Contract tests for graph_client.py against an in-memory fake Graph (no network)."""
import json
import re
import sys
import unittest
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "loader"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import graph_client as g  # noqa: E402
import loader  # noqa: E402
from client import ClientError  # noqa: E402

SITE = "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox"
SC, WEB = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
OTHER = "33333333-3333-3333-3333-333333333333"
TOKEN = "SECRET-TOKEN-VALUE"
APPROVAL = "PO-APPROVED:#22-issuecomment-1"
LID = {"CustomersV1": "aaaaaaaa-0000-0000-0000-000000000001", "Properties": "aaaaaaaa-0000-0000-0000-000000000002",
       "WorkHistory": "aaaaaaaa-0000-0000-0000-000000000003"}


class FakeGraph:
    def __init__(self, site_id=None, web_url=SITE, status_script=None):
        self.site_id = site_id or "nojimak.sharepoint.com,%s,%s" % (SC, WEB)
        self.web_url = web_url
        self.items = {}
        self.calls = []
        self.script = list(status_script or [])
        self.lists = {n: LID[n] for n in g.KEY_COLUMN}
        self.n = 0
        self.drop_post_response = 0

    def request(self, method, url, headers, body):
        self.calls.append((method, url))
        assert headers["Authorization"] == "Bearer " + TOKEN
        if self.script:
            st = self.script.pop(0)
            return st, ({"Retry-After": "1"} if st in (429, 503) else {"Location": "https://evil"}), b""
        p = urllib.parse.urlsplit(url)
        path = urllib.parse.unquote(p.path)
        q = urllib.parse.unquote(p.query)

        def ok(o):
            return 200, {}, json.dumps(o).encode()

        if re.fullmatch(r"/v1.0/sites/[^/]+:/sites/[^/]+", path):
            return ok({"id": self.site_id, "webUrl": self.web_url})
        if path == "/v1.0/sites/%s" % self.site_id:
            return ok({"id": self.site_id, "webUrl": self.web_url})
        if path == "/v1.0/sites/%s/lists" % self.site_id:
            return ok({"value": [{"id": i, "name": n, "webUrl": SITE + "/Lists/" + n}
                                 for n, i in self.lists.items()]})
        m = re.fullmatch(r"/v1.0/sites/[^/]+/lists/([0-9a-f-]{36})/items", path)
        assert m, path
        lst = {v: k for k, v in LID.items()}[m.group(1)]
        if method == "GET":
            key = re.search(r"eq '([^']+)'", q).group(1)
            col = g.KEY_COLUMN[lst]
            return ok({"value": [i for i in self.items.get(lst, []) if i["fields"].get(col) == key]})
        data = json.loads(body.decode())["fields"]
        self.n += 1
        item = {"id": str(self.n), "fields": dict(data)}
        self.items.setdefault(lst, []).append(item)
        if self.drop_post_response:
            self.drop_post_response -= 1
            raise TimeoutError("x")
        return 201, {}, json.dumps({"id": item["id"]}).encode()


def make(fake=None, sc=SC, web=WEB):
    fake = fake or FakeGraph()
    schema = loader.load_schema(loader.DEFAULT_SCHEMA)[0]
    exp = g.SiteExpectation(SITE, sc, web)
    return g.GraphClient(exp, lambda: TOKEN, schema, transport=fake, sleep=lambda s: None), fake


def total(fake):
    return sum(len(v) for v in fake.items.values())


class GraphClientTests(unittest.TestCase):
    def test_full_seed_through_loader_and_idempotent_rerun(self):
        c, fake = make()
        s = loader.execute(c, SITE, APPROVAL)
        self.assertEqual(sum(v["created"] for v in s.values()), 90)
        c2, _ = make(fake)
        s2 = loader.execute(c2, SITE, APPROVAL)
        self.assertEqual(sum(v["created"] for v in s2.values()), 0)
        self.assertEqual(sum(v["skippedIdentical"] for v in s2.values()), 90)
        self.assertTrue(all(u.startswith("https://graph.microsoft.com/") for _, u in fake.calls))

    def test_server_calculated_completion_fiscal_year_is_ignored_for_idempotency_hash(self):
        c, fake = make()
        loader.execute(c, SITE, APPROVAL)
        for item in fake.items["WorkHistory"]:
            item["fields"]["CompletionFiscalYear"] = 2025
        c2, _ = make(fake)
        summary = loader.execute(c2, SITE, APPROVAL)
        self.assertEqual(0, sum(v["created"] for v in summary.values()))
        self.assertEqual(90, sum(v["skippedIdentical"] for v in summary.values()))

    def test_guid_and_url_mismatch_refused_before_any_list_call(self):
        cases = ((FakeGraph(), OTHER, WEB), (FakeGraph(), SC, OTHER),
                 (FakeGraph(web_url="https://nojimak.sharepoint.com/sites/nojima-crm-mock"), SC, WEB),
                 (FakeGraph(site_id="evil.sharepoint.com,%s,%s" % (SC, WEB)), SC, WEB))
        for fake, sc, web in cases:
            c, f = make(fake, sc, web)
            with self.assertRaises(Exception):
                loader.execute(c, SITE, APPROVAL)
            self.assertFalse([1 for m, u in f.calls if "/lists" in u], f.calls)
            self.assertEqual(0, total(f))

    def test_hostile_list_responses_refused(self):
        for bad in ({"id": "x/../../../sites/OTHER,a,b/lists/Z"}, {"id": LID["Properties"] + "?x=1"},
                    {"webUrl": SITE + "/Lists/../../nojima-crm-mock/Lists/X"}, {"id": "not-a-guid"}):
            f = FakeGraph()
            orig = f.request

            def hostile(method, url, headers, body, _o=orig, _b=bad):
                st, h, raw = _o(method, url, headers, body)
                if url.endswith("/lists?$select=id,name,webUrl"):
                    d = json.loads(raw)
                    d["value"][0].update(_b)
                    raw = json.dumps(d).encode()
                return st, h, raw
            f.request = hostile
            c, _ = make(f)
            with self.assertRaises(ClientError):
                c.connect(SITE)
        f = FakeGraph()
        orig2 = f.request

        def dup(method, url, headers, body):
            st, h, raw = orig2(method, url, headers, body)
            if url.endswith("/lists?$select=id,name,webUrl"):
                d = json.loads(raw)
                d["value"].append(dict(d["value"][0]))
                raw = json.dumps(d).encode()
            return st, h, raw
        f.request = dup
        c, _ = make(f)
        with self.assertRaises(ClientError):
            c.connect(SITE)

    def test_redirect_refused(self):
        c, f = make(FakeGraph(status_script=[302]))
        with self.assertRaises(ClientError) as e:
            c.connect(SITE)
        self.assertEqual("REDIRECT_REFUSED", str(e.exception))

    def test_throttle_retries_then_budget(self):
        c, f = make(FakeGraph(status_script=[429, 429]))
        c.connect(SITE)
        c2, f2 = make(FakeGraph(status_script=[429] * 10))
        with self.assertRaises(ClientError) as e:
            c2.connect(SITE)
        self.assertEqual("THROTTLE_BUDGET_EXHAUSTED", str(e.exception))

    def test_timeout_on_post_reads_back_instead_of_resending(self):
        c, f = make()
        c.connect(SITE)
        f.drop_post_response = 1
        rows, _ = loader.validate()
        r = rows["CustomersV1"][0]
        c.create_item("CustomersV1", r["key"], r["fields"], r["lookups"], r["hash"])
        self.assertEqual(1, len(f.items["CustomersV1"]))
        self.assertEqual(1, sum(1 for m, _ in f.calls if m == "POST"))

    def test_http_error_text_never_leaks_token_or_host(self):
        c, f = make(FakeGraph(status_script=[500]))
        with self.assertRaises(ClientError) as e:
            c.connect(SITE)
        self.assertNotIn(TOKEN, str(e.exception))
        self.assertNotIn("sharepoint", str(e.exception))

    def test_orphan_parent_and_bad_args_refused(self):
        c, f = make()
        c.connect(SITE)
        with self.assertRaises(ClientError):
            c.create_item("Properties", "B0001", {"Title": "x"}, {"Customer": ("CustomersV1", "C9999")}, "h")
        for lst, key in (("Other", "C1001"), ("CustomersV1", "C1001' or 1 eq 1 or 'x"), ("CustomersV1", "")):
            with self.assertRaises(ClientError):
                c.get_row_hash(lst, key)
        self.assertEqual(0, total(f))

    def test_requires_connect_and_exact_url(self):
        c, f = make()
        with self.assertRaises(ClientError):
            c.get_row_hash("CustomersV1", "C1001")
        for bad in (SITE + "/", SITE.upper(), "https://nojimak.sharepoint.com/sites/nojima-crm-mock"):
            with self.assertRaises(ClientError):
                c.connect(bad)
        self.assertEqual([], f.calls)

    def test_expectation_is_immutable_and_guarded(self):
        exp = g.SiteExpectation(SITE, SC, WEB)
        with self.assertRaises(AttributeError):
            exp.url = "x"
        for bad in ("https://nojimak.sharepoint.com/sites/nojima-crm-mock", "https://nojimak.sharepoint.com"):
            with self.assertRaises(Exception):
                g.SiteExpectation(bad, SC, WEB)
        with self.assertRaises(ClientError):
            g.SiteExpectation(SITE, "not-a-guid", WEB)

    def test_transport_refuses_other_hosts(self):
        t = g.UrllibTransport()
        for u in ("https://evil.example/x", "http://graph.microsoft.com/x",
                  "https://graph.microsoft.com@evil.example/x", "https://graph.microsoft.com:8443/x"):
            with self.assertRaises(ClientError):
                t.request("GET", u, {}, None)


if __name__ == "__main__":
    unittest.main(verbosity=1)
