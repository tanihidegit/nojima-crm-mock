"""Microsoft Graph write client for the synthetic seed loader (sandbox site ONLY). Stdlib only.

Design: docs/realclient/REAL_CLIENT_DESIGN.md (PR #47). Safety properties:
  * target pinned at construction (`SiteExpectation`: canonical URL + site-collection GUID + web GUID);
    `connect()` resolves the site from the service and refuses any URL/GUID mismatch BEFORE a read/write;
  * the HTTP transport never follows redirects and only talks to https://graph.microsoft.com;
  * every failure is a fixed code in `ClientError` (no URL, header, token, or row value in messages);
  * bounded retries (429/503 honour Retry-After, finite budget); a timed-out POST is never blindly re-sent,
    the item is read back first (idempotency);
  * create-only; the access token is held in memory only and dropped at disconnect().
Unverified against a real tenant (see design section 'unverified'): Graph response shapes, lookup write
form, filter on indexed text column, date format. Contract tests use a recorded-shape fake transport.
"""
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "loader"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import site_guard  # noqa: E402
from client import Client, ClientError  # noqa: E402

GRAPH_HOST = "graph.microsoft.com"
GRAPH_BASE = "https://%s/v1.0" % GRAPH_HOST
KEY_RE = re.compile(r"[CBW][0-9]{4,}")
GUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
KEY_COLUMN = {"CustomersV1": "CustomerId", "Properties": "PropertyId", "WorkHistory": "WorkId"}
MAX_THROTTLE_RETRIES, MAX_THROTTLE_TOTAL, MAX_WAIT_SECONDS = 5, 20, 900
MAX_TIMEOUT_RETRIES = 1


class SiteExpectation:
    """Immutable pin of the one site this client may touch."""
    __slots__ = ("url", "host", "path", "site_guid", "web_guid")

    def __init__(self, url, site_guid, web_guid):
        canon = site_guard.check_site(url, site_guard.load_allowlist(site_guard.ALLOWLIST_PATH))
        if not (GUID_RE.fullmatch(site_guid or "") and GUID_RE.fullmatch(web_guid or "")):
            raise ClientError("CONFIG_INVALID")
        parsed = urllib.parse.urlsplit(canon)
        object.__setattr__(self, "url", canon)
        object.__setattr__(self, "host", parsed.hostname)
        object.__setattr__(self, "path", parsed.path.rstrip("/"))
        object.__setattr__(self, "site_guid", site_guid.lower())
        object.__setattr__(self, "web_guid", web_guid.lower())

    def __setattr__(self, *_):
        raise AttributeError("immutable")


class UrllibTransport:
    """request(method, url, headers, body) -> (status, headers, body). No redirects, Graph host only."""

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    def __init__(self, timeout=30):
        self._opener = urllib.request.build_opener(self._NoRedirect)
        self._timeout = timeout

    def request(self, method, url, headers, body):
        p = urllib.parse.urlsplit(url)
        if p.scheme != "https" or p.hostname != GRAPH_HOST or p.username or p.port not in (None, 443):
            raise ClientError("TRANSPORT_HOST_REFUSED")
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with self._opener.open(req, timeout=self._timeout) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers or {}), b""
        except Exception:  # noqa: BLE001 - never surface URL/host text
            raise TimeoutError("transport") from None


class GraphClient(Client):
    def __init__(self, expected, token_provider, schema_lists, transport=None,
                 sleep=time.sleep, clock=time.monotonic):
        if not isinstance(expected, SiteExpectation):
            raise ClientError("CONFIG_INVALID")
        self._exp, self._token_provider = expected, token_provider
        self._schema = schema_lists  # {internalName: {"fields": [...]}} from the committed schema
        self._transport = transport or UrllibTransport()
        self._sleep, self._clock = sleep, clock
        self._token = self._site_id = self._web_url = None
        self._lists = {}      # internalName -> list id
        self._id_to_key = {}  # (list, item id) -> business key
        self._key_to_id = {}  # (list, key) -> item id
        self._throttles, self._waited = 0, 0

    # -- low level -------------------------------------------------------------------------
    def _call(self, method, path, body=None, prefer=None):
        if not self._token:
            raise ClientError("NOT_CONNECTED")
        url = GRAPH_BASE + path
        headers = {"Authorization": "Bearer " + self._token, "Accept": "application/json"}
        if prefer:
            headers["Prefer"] = prefer
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        attempt = 0
        while True:
            try:
                status, hdrs, raw = self._transport.request(method, url, headers, data)
            except ClientError:
                raise
            except Exception:  # noqa: BLE001
                raise ClientError("TRANSPORT_ERROR") from None
            if 300 <= status < 400:
                raise ClientError("REDIRECT_REFUSED")
            if status in (429, 503):
                attempt += 1
                self._throttles += 1
                wait = self._retry_after(hdrs, attempt)
                if attempt > MAX_THROTTLE_RETRIES or self._throttles > MAX_THROTTLE_TOTAL \
                        or self._waited + wait > MAX_WAIT_SECONDS:
                    raise ClientError("THROTTLE_BUDGET_EXHAUSTED")
                self._waited += wait
                self._sleep(wait)
                continue
            if status in (401, 403):
                raise ClientError("AUTH_FAILED")
            if not 200 <= status < 300:
                raise ClientError("HTTP_%dXX" % (status // 100))
            try:
                return status, (json.loads(raw.decode("utf-8")) if raw else {})
            except ValueError:
                raise ClientError("RESPONSE_INVALID") from None

    @staticmethod
    def _retry_after(hdrs, attempt):
        for k, v in hdrs.items():
            if k.lower() == "retry-after" and re.fullmatch(r"[0-9]{1,6}", str(v).strip()):
                return min(int(v), 120)
        return min(2 ** attempt, 60)

    # -- Client contract ---------------------------------------------------------------------
    def connect(self, canonical_site):
        if type(canonical_site) is not str or canonical_site != self._exp.url:
            raise ClientError("SITE_URL_MISMATCH")
        try:
            token = self._token_provider()
        except Exception:  # noqa: BLE001
            raise ClientError("AUTH_FAILED") from None
        if type(token) is not str or not token:
            raise ClientError("AUTH_FAILED")
        self._token = token
        try:
            path = "/sites/%s:%s?$select=id,webUrl" % (self._exp.host, urllib.parse.quote(self._exp.path))
            _, site = self._call("GET", path)
            self._verify_site(site)
            self._site_id = urllib.parse.quote(site["id"], safe=",")  # pinned parts only; quote defensively
            self._web_url = site["webUrl"]
            _, lists = self._call("GET", "/sites/%s/lists?$select=id,name,webUrl" % self._site_id)
            base = self._exp.url.lower() + "/lists/"
            for item in lists.get("value", []):
                if item.get("name") in KEY_COLUMN:
                    if type(item.get("webUrl")) is not str or not item["webUrl"].lower().startswith(base)                             or ".." in item["webUrl"] or "?" in item["webUrl"] or "%" in item["webUrl"]:
                        raise ClientError("LIST_OUTSIDE_SITE")
                    if type(item.get("id")) is not str or not GUID_RE.fullmatch(item["id"])                             or item["name"] in self._lists:
                        raise ClientError("RESPONSE_INVALID")
                    self._lists[item["name"]] = item["id"]
            if set(self._lists) != set(KEY_COLUMN):
                raise ClientError("LIST_MISSING")
        except ClientError:
            self.disconnect()
            raise

    def _verify_site(self, site):
        if not isinstance(site, dict) or type(site.get("webUrl")) is not str or type(site.get("id")) is not str:
            raise ClientError("RESPONSE_INVALID")
        try:
            got = site_guard.check_site(site["webUrl"], [self._exp.url])
        except site_guard.GuardError:
            raise ClientError("SITE_URL_MISMATCH") from None
        if got != self._exp.url:
            raise ClientError("SITE_URL_MISMATCH")
        parts = site["id"].split(",")
        if len(parts) != 3 or parts[0].lower() != self._exp.host:
            raise ClientError("SITE_HOST_MISMATCH")
        if parts[1].lower() != self._exp.site_guid or parts[2].lower() != self._exp.web_guid:
            raise ClientError("SITE_GUID_MISMATCH")

    def connected_site_url(self):
        # Re-read from the service (never echo the requested value) and re-verify the pin.
        if not self._site_id:
            raise ClientError("NOT_CONNECTED")
        _, site = self._call("GET", "/sites/%s?$select=id,webUrl" % self._site_id)
        self._verify_site(site)
        return site["webUrl"]

    def disconnect(self):
        self._token = self._site_id = self._web_url = None
        self._lists.clear()
        self._id_to_key.clear()
        self._key_to_id.clear()
        self._throttles = self._waited = 0

    def get_row_hash(self, list_name, key):
        item = self._find(list_name, key)
        if item is None:
            return None
        return self._hash_of(list_name, item)

    def create_item(self, list_name, key, fields, lookups, row_hash):
        lid = self._list_id(list_name, key)
        payload = dict(fields)
        for fname, (plist, pkey) in lookups.items():
            pid = self._key_to_id.get((plist, pkey))
            if pid is None:
                pid = self._id_of(plist, pkey)
            if pid is None:
                raise ClientError("PARENT_MISSING")
            payload[fname + "LookupId"] = pid
        if self._find(list_name, key) is not None:
            raise ClientError("DUPLICATE_KEY")
        tries = 0
        while True:
            try:
                _, made = self._call("POST", "/sites/%s/lists/%s/items" % (self._site_id, lid), {"fields": payload})
                break
            except ClientError as e:
                if str(e) != "TRANSPORT_ERROR":
                    raise
                # never blind-resend: did the item land?
                item = self._find(list_name, key)
                if item is not None:
                    if self._hash_of(list_name, item) == row_hash:
                        return
                    raise ClientError("CONFLICT_AFTER_TIMEOUT") from None
                tries += 1
                if tries > MAX_TIMEOUT_RETRIES:
                    raise
        if type(made.get("id")) is not str:
            raise ClientError("RESPONSE_INVALID")
        self._remember(list_name, made["id"], key)

    # -- helpers -----------------------------------------------------------------------------
    def _list_id(self, list_name, key):
        if list_name not in KEY_COLUMN or not KEY_RE.fullmatch(key or "") or not self._site_id:
            raise ClientError("ARGUMENT_REFUSED")
        return self._lists[list_name]

    def _find(self, list_name, key):
        lid = self._list_id(list_name, key)
        q = "?$expand=fields&$top=2&$filter=" + urllib.parse.quote("fields/%s eq '%s'" % (KEY_COLUMN[list_name], key))
        _, res = self._call("GET", "/sites/%s/lists/%s/items%s" % (self._site_id, lid, q),
                            prefer="HonorNonIndexedQueriesWarningMayFailRandomly")
        vals = res.get("value")
        if not isinstance(vals, list) or len(vals) > 1:
            raise ClientError("RESPONSE_INVALID" if not isinstance(vals, list) else "DUPLICATE_KEY")
        if not vals:
            return None
        if type(vals[0].get("id")) is not str or not isinstance(vals[0].get("fields"), dict):
            raise ClientError("RESPONSE_INVALID")
        self._remember(list_name, vals[0]["id"], key)
        return vals[0]

    def _id_of(self, list_name, key):
        item = self._find(list_name, key)
        return item["id"] if item else None

    def _remember(self, list_name, item_id, key):
        self._key_to_id[(list_name, key)] = item_id
        self._id_to_key[(list_name, item_id)] = key

    def _hash_of(self, list_name, item):
        """Rebuild {fields, lookups} exactly as the loader normalises them, then hash (option C of the design)."""
        import loader  # lazy: loader imports client, not this module
        got, lookups = item["fields"], {}
        fields = {"Title": got.get("Title") or ""}
        for f in self._schema[list_name]["fields"]:
            n = f["internalName"]
            if f["type"] == "Lookup":
                rid = got.get(n + "LookupId")
                if rid not in (None, ""):
                    pkey = self._id_to_key.get((f["lookupList"], str(rid)))
                    if pkey is None:
                        pkey = "?"  # unknown parent -> hash mismatch -> CONFLICT (fail closed)
                    lookups[n] = (f["lookupList"], pkey)
                continue
            v = got.get(n)
            if v in (None, ""):
                continue
            if f["type"] == "DateTime":
                v = str(v)[:10]
            elif f["type"] in ("Number", "Currency"):
                d = Decimal(str(v))
                v = int(d) if d == d.to_integral_value() else str(d)
            fields[n] = v
        return loader.row_hash(fields, lookups)
