"""Microsoft Graph write client for the synthetic seed loader (sandbox site ONLY). Stdlib only.

Design: docs/realclient/REAL_CLIENT_DESIGN.md (PR #47). Safety properties:
  * target pinned at construction (`SiteExpectation`: canonical URL + site-collection GUID + web GUID);
    `connect()` resolves the site from the service and refuses any URL/GUID mismatch BEFORE a read/write;
  * the HTTP transport never follows redirects and only talks to https://graph.microsoft.com;
  * every failure is a fixed code in `ClientError` (no URL, header, token, or row value in messages);
  * bounded retries (429/503 honour Retry-After, finite budget); a timed-out POST is never blindly re-sent,
    the item is read back first (idempotency);
  * create-only; the access token is held in memory only and dropped at disconnect();
  * error hygiene: every failure is raised OUTSIDE any `except` block, so `__cause__` and `__context__` are both
    None (the text of an underlying exception - URL, host, token - can never be reached from the error);
  * environment proxies are ignored; a request has a total deadline (read1 + per-iteration check) and a size cap; the real transport cannot send unless it was built with the arming token from `arm()` (explicit env gate,
    refused in CI); response bodies are size-capped; non-object JSON is refused as RESPONSE_INVALID.
Unverified against a real tenant (see design section 'unverified'): Graph response shapes, lookup write
form, filter on indexed text column, date format. Contract tests use a recorded-shape fake transport.
"""
import json
import re
import http.client
import socket
import sys
import threading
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
MAX_BODY = 5 * 1024 * 1024
BODY_CHUNK = 4096
LIVE_ENV_NAME = "CRM_SANDBOX_LIVE"
LIVE_ENV_VALUE = "I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX"
CI_ENV_NAMES = ("CI", "GITHUB_ACTIONS", "TF_BUILD", "JENKINS_URL", "BUILDKITE")


class _Armed:
    __slots__ = ()


_ARMED = _Armed()


def arm(environ):
    """Return the arming token only when the explicit live env gate is set and this is not a CI environment."""
    if not hasattr(environ, "get") or environ.get(LIVE_ENV_NAME) != LIVE_ENV_VALUE:
        raise ClientError("NOT_ARMED")
    if any(environ.get(n) for n in CI_ENV_NAMES):
        raise ClientError("NOT_ARMED")
    return _ARMED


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


class _Watchdog:
    """Shuts every tracked socket when the total deadline elapses (aborts a blocked header/body read).
    A socket is tracked only once connected, so a connect still in progress is bounded by the socket timeout."""

    def __init__(self, deadline):
        self.fired = False
        self._socks, self._lock = [], threading.Lock()
        self._timer = threading.Timer(deadline, self._fire)
        self._timer.daemon = True
        self._timer.start()

    def track(self, sock):
        with self._lock:
            self._socks.append(sock)
            if self.fired:
                self._shut(sock)

    def stop(self):
        self._timer.cancel()

    def _fire(self):
        with self._lock:
            self.fired = True
            for sock in self._socks:
                self._shut(sock)

    @staticmethod
    def _shut(sock):
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


class _WatchedHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, get_watchdog):
        super().__init__()
        self._get_watchdog = get_watchdog

    def https_open(self, req):
        get_watchdog = self._get_watchdog

        class Conn(http.client.HTTPSConnection):
            def connect(self):
                super().connect()
                dog = get_watchdog()
                if dog is not None:
                    dog.track(self.sock)

        return self.do_open(Conn, req)


class UrllibTransport:
    """request(method, url, headers, body) -> (status, headers, body). No redirects, Graph host only.

    It sends nothing unless built with the arming token from `arm()`. `opener` is for offline tests."""

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    def __init__(self, timeout=30, armed=None, opener=None, deadline=120, clock=time.monotonic):
        self._clock, self._deadline = clock, deadline
        self._local = threading.local()          # the watchdog is per request thread: concurrent requests never mix
        self._opener = opener if opener is not None else \
            urllib.request.build_opener(urllib.request.ProxyHandler({}), self._NoRedirect,   # no env proxies
                                        _WatchedHTTPSHandler(lambda: self._watchdog))
        self._timeout = timeout
        self._armed = armed

    @property
    def _watchdog(self):
        return getattr(self._local, "dog", None)

    def _send(self, req):
        """Total time is bounded by `deadline` + at most ONE socket operation (`timeout`, capped by the deadline):
        the body is read with read1() (one recv per call) and the deadline is checked before and after every read.
        The connect/header phase is bounded by the same per-operation socket timeout and is checked right after
        it returns; a watchdog timer additionally shuts the socket at the deadline, so a header trickle
        (many reads, each under the socket timeout) is cut at the deadline too. DNS resolution is not covered."""
        start = self._clock()
        self._local.dog = dog = _Watchdog(self._deadline)
        try:
            with self._opener.open(req, timeout=min(self._timeout, self._deadline)) as r:
                read = getattr(r, "read1", None) or r.read        # read1: returns after a single recv
                chunks, size = [], 0
                while True:
                    if self._clock() - start > self._deadline:
                        raise TimeoutError("deadline")
                    chunk = read(BODY_CHUNK)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > MAX_BODY:
                        raise ValueError("too large")
                    chunks.append(chunk)
                if self._clock() - start > self._deadline:      # the last read may have been the slow one
                    raise TimeoutError("deadline")
                return r.status, dict(r.headers), b"".join(chunks)
        except urllib.error.HTTPError as e:     # 3xx/4xx/5xx: returned, never followed
            return e.code, dict(e.headers or {}), b""
        finally:
            dog.stop()
            self._local.dog = None

    def request(self, method, url, headers, body):
        p = urllib.parse.urlsplit(url)
        if (type(url) is not str or p.scheme != "https" or p.hostname != GRAPH_HOST or p.username or p.password
                or p.port not in (None, 443) or p.fragment or "\\" in url):
            raise ClientError("TRANSPORT_HOST_REFUSED")
        if self._armed is not _ARMED:
            raise ClientError("NOT_ARMED")
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        out = None
        try:
            out = self._send(req)
        except Exception:  # noqa: BLE001 - never surface URL/host text; raise below, outside this block
            out = None
        if out is None or len(out[2]) > MAX_BODY:
            raise TimeoutError("transport")
        return out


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
    def _call(self, method, path, body=None):
        if not self._token:
            raise ClientError("NOT_CONNECTED")
        url = GRAPH_BASE + path
        headers = {"Authorization": "Bearer " + self._token, "Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        attempt = 0
        while True:
            err, status, hdrs, raw = None, 0, {}, b""
            try:
                status, hdrs, raw = self._transport.request(method, url, headers, data)
            except ClientError as e:
                err = str(e)
            except Exception:  # noqa: BLE001
                err = "TRANSPORT_ERROR"
            if err is not None:                       # raised here, outside the except block: no __context__
                raise ClientError(err)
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
                if method == "POST":                  # the request may have been applied: caller must read back
                    raise ClientError("POST_THROTTLED")
                continue
            if status in (401, 403):
                raise ClientError("AUTH_FAILED")
            if not 200 <= status < 300:
                raise ClientError("HTTP_%dXX" % (status // 100))
            parsed, bad = {}, False
            if raw:
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                except Exception:  # noqa: BLE001
                    bad = True
            if bad or not isinstance(parsed, dict):   # only JSON objects are acceptable service answers
                raise ClientError("RESPONSE_INVALID")
            return status, parsed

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
        token, bad = None, False
        try:
            token = self._token_provider()
        except Exception:  # noqa: BLE001
            bad = True
        if bad or type(token) is not str or not token:
            raise ClientError("AUTH_FAILED")
        self._token = token
        code = None
        try:
            self._resolve()
        except ClientError as e:
            code = str(e)
        except Exception:  # noqa: BLE001 - odd service answers must not leave a token behind or leak text
            code = "RESPONSE_INVALID"
        if code is not None:
            self.disconnect()
            raise ClientError(code)

    def _resolve(self):
        path = "/sites/%s:%s?$select=id,webUrl" % (self._exp.host, urllib.parse.quote(self._exp.path))
        _, site = self._call("GET", path)
        self._verify_site(site)
        self._site_id = urllib.parse.quote(site["id"], safe=",")  # pinned parts only; quote defensively
        self._web_url = site["webUrl"]
        _, lists = self._call("GET", "/sites/%s/lists?$select=id,name,webUrl" % self._site_id)
        values = lists.get("value", [])
        if not isinstance(values, list):
            raise ClientError("RESPONSE_INVALID")
        base = self._exp.url.lower() + "/lists/"
        for item in values:
            if not isinstance(item, dict):
                raise ClientError("RESPONSE_INVALID")
            web = item.get("webUrl")
            tail = web.lower().rsplit("/lists/", 1)[1].split("/")[0] if type(web) is str and "/lists/" in web.lower() else None
            internal = next((k for k in KEY_COLUMN if k.lower() == tail), None)   # title-independent (URL name)
            if internal is None and item.get("name") in KEY_COLUMN:
                internal = item["name"]
            if internal is None:
                continue
            if type(web) is not str or not web.lower().startswith(base) \
                    or ".." in web or "?" in web or "%" in web:
                raise ClientError("LIST_OUTSIDE_SITE")
            if type(item.get("id")) is not str or not GUID_RE.fullmatch(item["id"]) or internal in self._lists:
                raise ClientError("RESPONSE_INVALID")
            self._lists[internal] = item["id"]
        if set(self._lists) != set(KEY_COLUMN):
            raise ClientError("LIST_MISSING")

    def _verify_site(self, site):
        if not isinstance(site, dict) or type(site.get("webUrl")) is not str or type(site.get("id")) is not str:
            raise ClientError("RESPONSE_INVALID")
        got = None
        try:
            got = site_guard.check_site(site["webUrl"], [self._exp.url])
        except Exception:  # noqa: BLE001
            got = None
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
        self._check_create_args(list_name, key, fields, lookups, row_hash)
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
        tries = throttled = 0
        while True:
            code, made = None, None
            try:
                _, made = self._call("POST", "/sites/%s/lists/%s/items" % (self._site_id, lid), {"fields": payload})
            except ClientError as e:
                code = str(e)
            if code is None:
                break
            if code not in ("TRANSPORT_ERROR", "POST_THROTTLED"):
                raise ClientError(code)
            # never blind-resend (a timed-out or throttled POST may have been applied): did the item land?
            item = self._find(list_name, key)
            if item is not None:
                if self._hash_of(list_name, item) == row_hash:
                    return
                raise ClientError("CONFLICT_AFTER_TIMEOUT")
            if code == "POST_THROTTLED":
                throttled += 1
                if throttled > MAX_THROTTLE_RETRIES:
                    raise ClientError("THROTTLE_BUDGET_EXHAUSTED")
            else:
                tries += 1
                if tries > MAX_TIMEOUT_RETRIES:
                    raise ClientError("TRANSPORT_ERROR")
        if type(made.get("id")) is not str:
            raise ClientError("RESPONSE_INVALID")
        self._remember(list_name, made["id"], key)

    def _check_create_args(self, list_name, key, fields, lookups, row_hash):
        """The payload must be exactly what the loader would send for THIS key (internal API, still checked)."""
        import loader  # lazy: loader imports client, not this module
        spec = {f["internalName"]: f for f in self._schema[list_name]["fields"]}
        ok = (type(fields) is dict and type(lookups) is dict and type(row_hash) is str
              and type(fields.get("Title")) is str and fields.get(KEY_COLUMN[list_name]) == key
              and all(type(k) is str and (k == "Title" or (k in spec and spec[k]["type"] not in ("Lookup", "Calculated"))) for k in fields)
              and all(type(v) in (str, int) for v in fields.values()))
        for name, ref in (lookups.items() if type(lookups) is dict else ()):
            ok = ok and name in spec and spec[name]["type"] == "Lookup" and type(ref) is tuple and len(ref) == 2 \
                and ref[0] == spec[name].get("lookupList") and type(ref[1]) is str and bool(KEY_RE.fullmatch(ref[1]))
        if not ok or loader.row_hash(fields, lookups) != row_hash:
            raise ClientError("ARGUMENT_REFUSED")

    # -- helpers -----------------------------------------------------------------------------
    def _list_id(self, list_name, key):
        if list_name not in KEY_COLUMN or not KEY_RE.fullmatch(key or "") or not self._site_id:
            raise ClientError("ARGUMENT_REFUSED")
        return self._lists[list_name]

    def _find(self, list_name, key):
        lid = self._list_id(list_name, key)
        q = "?$expand=fields&$top=2&$filter=" + urllib.parse.quote("fields/%s eq '%s'" % (KEY_COLUMN[list_name], key))
        # No "Prefer: HonorNonIndexedQueriesWarningMayFailRandomly": a filter on a column without an index must
        # fail loudly (HTTP_4XX) instead of silently returning a partial answer (which could cause a duplicate).
        _, res = self._call("GET", "/sites/%s/lists/%s/items%s" % (self._site_id, lid, q))
        vals = res.get("value")
        if not isinstance(vals, list) or len(vals) > 1:
            raise ClientError("RESPONSE_INVALID" if not isinstance(vals, list) else "DUPLICATE_KEY")
        if not vals:
            return None
        if not isinstance(vals[0], dict) or type(vals[0].get("id")) is not str \
                or not isinstance(vals[0].get("fields"), dict):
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
            if f["type"] == "Calculated":
                continue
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
