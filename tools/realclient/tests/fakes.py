"""Offline test doubles for the real client: recorded-fixture transport and a stateful fake Graph.

Nothing here opens a socket. (test_realclient.py also blocks socket creation for the whole run.)
"""
import json
import re
import sys
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
for p in (str(PKG),):
    if p not in sys.path:
        sys.path.insert(0, p)
from rc_transport import Response, Transport  # noqa: E402

CASSETTES = json.loads((HERE / "fixtures" / "cassettes.json").read_text(encoding="utf-8"))
K = CASSETTES["constants"]
HOST, SC, WG, TENANT, SITE = K["host"], K["siteCollectionGuid"], K["webGuid"], K["tenantId"], K["siteUrl"],
BASE = "https://graph.microsoft.com/v1.0"
SITE_ID = "%s,%s,%s" % (HOST, SC, WG)


class FixtureMismatch(Exception):
    """A request that the cassette did not record (test failure, not a client error)."""


class RecordedTransport(Transport):
    """Replays a named scenario of the cassette file, strictly in order."""

    def __init__(self, scenario):
        self.queue = list(CASSETTES["scenarios"][scenario])
        self.requests = []

    def request(self, method, url, headers=None, body=None, timeout=30.0):
        self.requests.append((method, url, dict(headers or {})))
        if not self.queue:
            raise FixtureMismatch("no more recorded exchanges")
        ex = self.queue.pop(0)
        if (ex["method"], ex["url"]) != (method, url):
            raise FixtureMismatch("unexpected request %s %s" % (method, url))
        r = ex["response"]
        raw = r["body_text"].encode("utf-8") if "body_text" in r else json.dumps(r["body"]).encode("utf-8")
        return Response(r["status"], dict(r["headers"]), raw)


def _json(status, obj, headers=None):
    return Response(status, dict(headers or {}), json.dumps(obj).encode("utf-8"))


class FakeGraph(Transport):
    """A small stateful stand-in for the Graph endpoints the client uses (synthetic; UNVERIFIED shape)."""

    def __init__(self, site_id=SITE_ID, web_url=SITE, lists_outside=False):
        self.site_id, self.web_url, self.lists_outside = site_id, web_url, lists_outside
        self.lists = {"CustomersV1": "L-1", "Properties": "L-2", "WorkHistory": "L-3"}
        self.items = {lid: [] for lid in self.lists.values()}   # [{"id": "n", "fields": {...}}]
        self.next_id = 1
        self.requests = []
        self.hook = None            # callable(method, url, body) -> Response | Exception | None
        self.queue_errors = []      # exceptions raised for upcoming requests

    def posts(self):
        return [r for r in self.requests if r[0] == "POST"]

    def request(self, method, url, headers=None, body=None, timeout=30.0):
        self.requests.append((method, url))
        if self.queue_errors:
            raise self.queue_errors.pop(0)
        if self.hook is not None:
            out = self.hook(method, url, body)
            if isinstance(out, Exception):
                raise out
            if out is not None:
                return out
        assert url.startswith(BASE), url
        path, _, query = url[len(BASE):].partition("?")
        path = urllib.parse.unquote(path)
        q = urllib.parse.parse_qs(query, keep_blank_values=True)
        site = {"id": self.site_id, "webUrl": self.web_url}
        if method == "GET" and path.startswith("/sites/") and ":" in path:
            return _json(200, site)
        if method == "GET" and path == "/sites/" + self.site_id:
            return _json(200, site)
        pre = "/sites/%s/lists" % self.site_id
        if method == "GET" and path == pre:
            base = "https://other.sharepoint.com/sites/elsewhere" if self.lists_outside else self.web_url
            return _json(200, {"value": [{"id": lid, "name": n, "displayName": n, "webUrl": base + "/Lists/" + n}
                                         for n, lid in self.lists.items()]})
        m = re.match(re.escape(pre) + r"/([^/]+)/items(?:/([^/]+))?$", path)
        if m:
            lid, iid = m.group(1), m.group(2)
            items = self.items[lid]
            if method == "GET" and iid:
                it = next((i for i in items if i["id"] == iid), None)
                return _json(200, it) if it else _json(404, {})
            if method == "GET":
                flt = q.get("$filter", [""])[0]
                mm = re.match(r"fields/(\w+) eq '([^']*)'$", flt)
                hits = [i for i in items if mm and i["fields"].get(mm.group(1)) == mm.group(2)]
                return _json(200, {"value": hits[:3]})
            if method == "POST":
                fields = json.loads(body.decode("utf-8"))["fields"]
                fields = {k: (v[:10] + "T00:00:00Z" if re.match(r"^\d{4}-\d{2}-\d{2}T00:00:00Z$", str(v)) else v)
                          for k, v in fields.items()}
                it = {"id": str(self.next_id), "fields": fields}
                self.next_id += 1
                items.append(it)
                return _json(201, it)
        return _json(404, {})
