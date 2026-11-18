"""Real SharePoint client for the #41/#50 loader `Client` interface, over Microsoft Graph (stdlib only).

Threat model (docs/realclient/REAL_CLIENT_DESIGN.md section 5): mistakes, wrong/renamed/aliased sites,
redirects, odd responses and value leaks are in scope; hostile code inside this Python process is NOT.

Safety properties implemented here (each has a test and a mutant test):
  * OWN post-connect self-check (`_self_check`): host + site-collection GUID + web GUID + canonical webUrl
    of the site Graph actually returned must equal the frozen SiteExpectation, and the webUrl must be on
    the FRESHLY loaded allowlist. `connect()` refuses before any read/write; `connected_site_url()` re-reads.
  * No state from module globals/env/caller patterns: everything the checks use is in the frozen
    SiteExpectation captured at construction.
  * Redirects refused (3xx -> REDIRECT_REFUSED). Lists are resolved inside the verified site only.
  * Bounded throttling (429/503, Retry-After), bounded transport retries, no blind re-POST (re-read first).
  * Idempotency by read-back (design R1): get_row_hash re-derives the loader's row hash from what the
    list holds; create_item refuses an existing key.
  * Every failure is a fixed RealClientError code; raw exception text never leaves (no __cause__/__context__).
Nothing here makes a network call by itself: it talks only through the injected Transport.
"""
import json
import re
import time
import urllib.parse
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

import rc_config
from rc_errors import Client, RealClientError, attempt, fail
from rc_transport import Transport
from rc_auth import TokenProvider
from loader import row_hash as loader_row_hash  # the loader's own canonical row hash

BASE = "https://%s/v1.0" % rc_config.GRAPH_HOST
KEY_FIELD = {"CustomersV1": "CustomerId", "Properties": "PropertyId", "WorkHistory": "WorkId"}
KEY_PREFIX = {"CustomersV1": "C", "Properties": "B", "WorkHistory": "W"}
ID_RE = re.compile(r"^[CBW][0-9]{4,}$")
GRAPH_ID_RE = re.compile(r"^[0-9A-Za-z{}-]{1,64}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")


@dataclass(frozen=True)
class Limits:
    throttle_retries: int = 5      # per request, 429/503 only
    wait_budget: float = 900.0     # total seconds slept per connection
    throttle_events: int = 20      # total 429/503 responses per connection
    max_single_wait: float = 120.0
    transport_retries: int = 2     # timeouts/connection errors (GET), and re-read cycles for POST
    timeout: float = 30.0
    max_pages: int = 10


class GraphClient(Client):
    def __init__(self, expectation, transport, token_provider, schema_lists, limits=None, sleep=time.sleep):
        self._exp = rc_config.revalidate(expectation)
        if not isinstance(transport, Transport) or not isinstance(token_provider, TokenProvider):
            fail("CONFIG_INVALID")
        ok, fields = attempt(self._schema_fields, schema_lists)
        if not ok:
            fail("CONFIG_INVALID")
        self._fields = fields
        self._limits = limits if type(limits) is Limits else Limits()
        self._transport, self._provider, self._sleep = transport, token_provider, sleep
        self._reset()

    def __repr__(self):
        return "<GraphClient>"

    @staticmethod
    def _schema_fields(schema_lists):
        out = {}
        for name in KEY_FIELD:
            out[name] = tuple((f["internalName"], f["type"], f.get("lookupList"), f.get("lookupField"))
                              for f in schema_lists[name]["fields"])
            if KEY_FIELD[name] not in {f[0] for f in out[name]}:
                raise ValueError("key")
        return out

    def _reset(self):
        self._token = None
        self._site_id = None
        self._connected = False
        self._list_ids = {}
        self._key2id = {}
        self._id2key = {}
        self._waited = 0.0
        self._throttles = 0

    # ----------------------------------------------------------------------------- connection
    def connect(self, canonical_site):
        self._reset()
        try:
            self._connect(canonical_site)
        finally:
            if not self._connected:
                self._reset()

    def _connect(self, canonical_site):
        exp = rc_config.revalidate(self._exp)                       # fresh allowlist (failure-side only)
        if type(canonical_site) is not str:
            fail("SITE_URL_MISMATCH")
        ok, canon = attempt(rc_config.allowlisted_canonical, canonical_site, exp.allowlist_path, exp.provision_path)
        if not ok or canon != exp.canonical_url:                    # the argument must equal the frozen pin
            fail("SITE_URL_MISMATCH")
        ok, token = attempt(self._provider.get_token)
        if not ok or type(token) is not str or not token:
            fail("AUTH_FAILED")
        self._token = token
        _, data = self._request("GET", "/sites/%s:%s" % (exp.host, urllib.parse.quote(exp.path, safe="/")))
        self._self_check(data)
        self._site_id = data["id"]
        self._connected = True

    def _self_check(self, data):
        """The client's OWN verification of the site Graph really returned (host + GUIDs + webUrl)."""
        exp = self._exp
        if type(data) is not dict or type(data.get("id")) is not str or type(data.get("webUrl")) is not str:
            fail("RESPONSE_INVALID")
        parts = data["id"].lower().split(",")
        if len(parts) != 3:
            fail("SITE_GUID_MISMATCH")
        if parts[0] != exp.host:
            fail("SITE_HOST_MISMATCH")
        if parts[1] != exp.site_collection_guid or parts[2] != exp.web_guid:
            fail("SITE_GUID_MISMATCH")
        ok, canon = attempt(rc_config.allowlisted_canonical, data["webUrl"], exp.allowlist_path, exp.provision_path)
        if not ok or canon != exp.canonical_url:
            fail("SITE_URL_MISMATCH")

    def connected_site_url(self):
        if not self._connected:
            fail("NOT_CONNECTED")
        _, data = self._request("GET", "/sites/%s" % urllib.parse.quote(self._site_id, safe=","))
        self._self_check(data)                                       # re-read AFTER connect, re-verified
        return data["webUrl"]

    def disconnect(self):
        self._reset()

    # ----------------------------------------------------------------------------- HTTP + throttling
    def _request(self, method, path, body=None):
        """Return (status, parsed_json_or_None) for 200/201/204/404; raise a fixed code otherwise."""
        lim, url = self._limits, BASE + path
        headers = {"Authorization": "Bearer " + (self._token or ""), "Accept": "application/json"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        throttled = transport_errors = 0
        while True:
            ok, resp = attempt(self._transport.request, method, url, headers, data, lim.timeout)
            if not ok or type(getattr(resp, "status", None)) is not int or type(getattr(resp, "headers", None)) is not dict:
                transport_errors += 1
                if method == "GET" and transport_errors <= lim.transport_retries:
                    continue
                fail("TRANSPORT_ERROR")
            status = resp.status
            if 300 <= status < 400:
                fail("REDIRECT_REFUSED")
            if status in (429, 503):
                throttled += 1
                self._throttles += 1
                wait = self._retry_after(resp.headers, throttled)
                if (throttled > lim.throttle_retries or self._throttles > lim.throttle_events
                        or wait > lim.max_single_wait or self._waited + wait > lim.wait_budget):
                    fail("THROTTLE_BUDGET_EXHAUSTED")
                self._waited += wait
                ok, _ = attempt(self._sleep, wait)
                if not ok:
                    fail("TRANSPORT_ERROR")
                continue
            if status == 401:
                fail("AUTH_FAILED")
            if status == 403:
                fail("PERMISSION_DENIED")
            if status == 404:
                return 404, None
            if status == 409:
                fail("ALREADY_EXISTS")
            if 400 <= status < 500:
                fail("REQUEST_REJECTED")
            if status >= 500:
                transport_errors += 1
                if method == "GET" and transport_errors <= lim.transport_retries:
                    continue
                fail("SERVER_ERROR")
            if status == 204:
                return 204, None
            if status not in (200, 201):
                fail("RESPONSE_INVALID")
            ok, parsed = attempt(lambda: json.loads(resp.body.decode("utf-8")))
            if not ok or type(parsed) is not dict:
                fail("RESPONSE_INVALID")
            return status, parsed

    @staticmethod
    def _retry_after(headers, n):
        raw = headers.get("retry-after")
        if type(raw) is str and raw.strip().isdigit():
            return float(int(raw.strip()))
        return float(min(2 ** n, 30))        # missing/HTTP-date Retry-After: bounded exponential backoff

    # ----------------------------------------------------------------------------- lists and items
    def _need_connected(self):
        if not self._connected or self._site_id is None:
            fail("NOT_CONNECTED")

    def _sp(self, tail):
        return "/sites/%s%s" % (urllib.parse.quote(self._site_id, safe=","), tail)

    def _list_id(self, list_name):
        if type(list_name) is not str or list_name not in KEY_FIELD:
            fail("INPUT_INVALID")
        if list_name in self._list_ids:
            return self._list_ids[list_name]
        prefix = (self._exp.canonical_url + "/Lists/").lower()
        path, found, pages = self._sp("/lists?$select=id,name,displayName,webUrl&$top=200"), [], 0
        while path is not None:
            pages += 1
            if pages > self._limits.max_pages:
                fail("RESPONSE_INVALID")
            _, data = self._request("GET", path)
            if data is None or type(data.get("value")) is not list:
                fail("RESPONSE_INVALID")
            for item in data["value"]:
                web = item.get("webUrl") if type(item) is dict else None
                if type(web) is not str or type(item.get("id")) is not str:
                    fail("RESPONSE_INVALID")
                tail = web.lower().rsplit("/lists/", 1)
                if len(tail) == 2 and tail[1].split("/")[0] == list_name.lower():
                    if not web.lower().startswith(prefix):
                        fail("LIST_OUTSIDE_SITE")
                    if not GRAPH_ID_RE.match(item["id"]):
                        fail("RESPONSE_INVALID")
                    found.append(item["id"])
            nxt = data.get("@odata.nextLink")
            if nxt is None:
                path = None
            elif type(nxt) is str and nxt.startswith(BASE + "/sites/"):
                path = nxt[len(BASE):]
            else:
                fail("RESPONSE_INVALID")
        if not found:
            fail("LIST_NOT_FOUND")
        if len(found) > 1:
            fail("DUPLICATE_KEYS")
        self._list_ids[list_name] = found[0]
        return found[0]

    def _check_key(self, list_name, key):
        if (type(list_name) is not str or list_name not in KEY_FIELD or type(key) is not str
                or not ID_RE.match(key) or key[0] != KEY_PREFIX[list_name]):
            fail("INPUT_INVALID")

    def _get_item(self, list_name, key):
        lid = self._list_id(list_name)
        flt = urllib.parse.quote("fields/%s eq '%s'" % (KEY_FIELD[list_name], key), safe="/'")
        _, data = self._request("GET", self._sp("/lists/%s/items?$expand=fields&$top=3&$filter=%s" % (lid, flt)))
        if data is None or type(data.get("value")) is not list:
            fail("RESPONSE_INVALID")
        if not data["value"]:
            return None
        if len(data["value"]) > 1:
            fail("DUPLICATE_KEYS")
        item = data["value"][0]
        if (type(item) is not dict or type(item.get("id")) is not str or type(item.get("fields")) is not dict
                or item["fields"].get(KEY_FIELD[list_name]) != key or not GRAPH_ID_RE.match(item["id"])):
            fail("RESPONSE_INVALID")
        self._key2id[(list_name, key)] = item["id"]
        self._id2key[(list_name, item["id"])] = key
        return item

    def _key_for_id(self, list_name, item_id):
        if (list_name, item_id) in self._id2key:
            return self._id2key[(list_name, item_id)]
        if not GRAPH_ID_RE.match(item_id):
            fail("RESPONSE_INVALID")
        lid = self._list_id(list_name)
        status, data = self._request("GET", self._sp("/lists/%s/items/%s?$expand=fields" % (lid, item_id)))
        key = data.get("fields", {}).get(KEY_FIELD[list_name]) if data else None
        if status != 200 or type(key) is not str or not ID_RE.match(key):
            fail("PARENT_MISSING")
        self._id2key[(list_name, item_id)] = key
        self._key2id[(list_name, key)] = item_id
        return key

    def _item_id(self, list_name, key):
        if (list_name, key) in self._key2id:
            return self._key2id[(list_name, key)]
        item = self._get_item(list_name, key)
        if item is None:
            fail("PARENT_MISSING")
        return item["id"]

    def _normalize(self, list_name, raw):
        """SharePoint item fields -> the (fields, lookups) the loader hashes. Odd shapes fail safe."""
        fields, lookups = {"Title": str(raw.get("Title") or "")}, {}
        for name, ftype, parent, _ in self._fields[list_name]:
            if ftype == "Lookup":
                lid = raw.get(name + "LookupId")
                if lid is not None and str(lid) != "":
                    lookups[name] = (parent, self._key_for_id(parent, str(lid)))
                continue
            value = raw.get(name)
            if value is None or value == "":
                continue
            if ftype == "DateTime":
                m = DATE_RE.match(str(value))
                fields[name] = m.group(0) if m else str(value)
            elif ftype in ("Number", "Currency"):
                ok, d = attempt(lambda: Decimal(str(value)))
                if not ok or not d.is_finite():
                    fail("RESPONSE_INVALID")
                fields[name] = int(d) if d == d.to_integral_value() else str(d)
            else:
                fields[name] = str(value)
        return fields, lookups

    def get_row_hash(self, list_name, key):
        self._need_connected()
        self._check_key(list_name, key)
        item = self._get_item(list_name, key)
        if item is None:
            return None
        fields, lookups = self._normalize(list_name, item["fields"])
        return loader_row_hash(fields, lookups)

    def create_item(self, list_name, key, fields, lookups, row_hash):
        self._need_connected()
        self._check_key(list_name, key)
        spec = {f[0]: f for f in self._fields[list_name]}
        ok = (type(fields) is dict and type(lookups) is dict and type(row_hash) is str
              and all(type(k) is str and (k == "Title" or (k in spec and spec[k][1] != "Lookup")) for k in fields)
              and all(type(v) in (str, int) for v in fields.values()) and type(fields.get("Title")) is str)
        for name, ref in (lookups.items() if type(lookups) is dict else ()):
            ok = ok and name in spec and spec[name][1] == "Lookup" and type(ref) is tuple and len(ref) == 2 \
                and ref[0] == spec[name][2] and type(ref[1]) is str and bool(ID_RE.match(ref[1]))
        if not ok or loader_row_hash(fields, lookups) != row_hash:
            fail("INPUT_INVALID")
        if self._get_item(list_name, key) is not None:
            fail("ALREADY_EXISTS")
        body = {k: (v + "T00:00:00Z" if k != "Title" and spec[k][1] == "DateTime" and type(v) is str and DATE_RE.match(v) else v)
                for k, v in fields.items()}
        for name, (parent, pkey) in lookups.items():
            pid = self._item_id(parent, pkey)
            if not pid.isdigit():
                fail("RESPONSE_INVALID")
            body[name + "LookupId"] = int(pid)
        lid = self._list_id(list_name)
        attempts = 0
        while True:
            code, status, data = None, None, None
            try:
                status, data = self._request("POST", self._sp("/lists/%s/items" % lid), {"fields": body})
            except RealClientError as e:
                code = e.code                                       # keep only the fixed code; raise later
            if code is None:
                if status != 201 or data is None or type(data.get("id")) is not str or not GRAPH_ID_RE.match(data["id"]):
                    fail("RESPONSE_INVALID")
                self._key2id[(list_name, key)] = data["id"]
                self._id2key[(list_name, data["id"])] = key
                return
            if code != "TRANSPORT_ERROR":
                fail(code)
            attempts += 1                                            # never re-POST blindly: re-read first
            existing = self._get_item(list_name, key)
            if existing is not None:
                fields2, lookups2 = self._normalize(list_name, existing["fields"])
                if loader_row_hash(fields2, lookups2) == row_hash:
                    return
                fail("ALREADY_EXISTS")
            if attempts > self._limits.transport_retries:
                fail("TRANSPORT_ERROR")
