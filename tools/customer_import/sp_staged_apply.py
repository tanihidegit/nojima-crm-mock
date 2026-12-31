"""Fail-closed, staged CustomersV1 migration. Dry-run is offline and PII-free."""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from tools.contract import contract as _contract
from tools.customer_import import excel_dry_run as xw

LIVE = "I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX"
FIELDS = ("CustomerId", "Title", "NameNormalized", "CustomerType", "CustomerStatus", "SalesRep", "Area",
          "RegisteredOn", "LastContactOn", "DedupState", "MergedIntoId", "RunId", "LastContactNote", "ImportVersion")
LISTS = ("CustomersV1", "Properties", "WorkHistory", "CustomerImportLedger")
MAX_PAGES = 50
MAX_BODY = 5 * 1024 * 1024
MAX_URL = 4000
GUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
CI_ENV_NAMES = ("CI", "GITHUB_ACTIONS", "TF_BUILD", "JENKINS_URL", "BUILDKITE")


class SafeError(Exception):
    """Fixed, non-data-bearing error code."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check_run_id(run_id):
    """CLI/entry guard: only the fixed safe Run ID shape is accepted; the rejected value is never echoed."""
    if not _contract.is_safe_ledger_run_id(run_id):
        raise SafeError("RUN_ID_FORMAT")
    return run_id


def check_ledger_fields(fields):
    """Pre-write guard for every CustomerImportLedger create/patch payload (maps contract codes to fixed SafeError codes)."""
    try:
        _contract.assert_safe_ledger_write_fields(fields)
    except _contract.ContractError as exc:
        raise SafeError(str(exc)) from None


def ledger_id(row_key, run_id):
    if not _contract.is_safe_ledger_row_key(row_key):
        raise SafeError("LEDGER_ROW_KEY_FORMAT")
    check_run_id(run_id)
    return "CIL-" + hashlib.sha256((row_key + "\0" + run_id).encode("utf-8")).hexdigest()[:32].upper()


class GraphTransport:
    """Graph transport protocol: list_all, create, patch, delete. Tests inject an in-memory peer."""


class _NoProxyHandler(urllib.request.ProxyHandler):
    handler_order = 100

    def __init__(self):
        self.proxies = {}


class UrllibGraphTransport(GraphTransport):
    def __init__(self, token, site_id, list_ids):
        if os.environ.get("CRM_SANDBOX_LIVE") != LIVE or any(os.environ.get(n) for n in CI_ENV_NAMES):
            raise SafeError("LIVE_GATE_REJECTED")
        if not token:
            raise SafeError("TOKEN_REQUIRED")
        site_parts = site_id.split(",") if isinstance(site_id, str) else []
        if (len(site_parts) != 3 or not re.fullmatch(r"[A-Za-z0-9.-]+", site_parts[0])
                or not GUID.fullmatch(site_parts[1]) or not GUID.fullmatch(site_parts[2])):
            raise SafeError("SITE_PIN_INVALID")
        if set(list_ids) != set(LISTS) or any(not isinstance(v, str) or not GUID.fullmatch(v) for v in list_ids.values()):
            raise SafeError("LIST_PIN_INVALID")
        self._token, self.site_id, self.list_ids = token, site_id, list_ids
        from tools.sandbox_client import graph_client
        self._transport = graph_client.UrllibTransport(timeout=30, armed=graph_client._ARMED)
        self._transport._opener = urllib.request.build_opener(
            _NoProxyHandler(), self._transport._NoRedirect,
            graph_client._WatchedHTTPSHandler(lambda: self._transport._watchdog))

    def _url(self, list_name):
        return "https://graph.microsoft.com/v1.0/sites/%s/lists/%s/items" % (
            urllib.parse.quote(self.site_id, safe=","), urllib.parse.quote(self.list_ids[list_name], safe=""))

    def request(self, method, url, payload=None, etag=None):
        if method not in ("GET", "POST", "PATCH", "DELETE") or not isinstance(url, str) or len(url) > MAX_URL:
            raise SafeError("TRANSPORT_URL_INVALID")
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        headers = {"Authorization": "Bearer " + self._token, "Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if etag:
            headers["If-Match"] = etag
        try:
            parsed = urllib.parse.urlsplit(url)
            if (parsed.scheme != "https" or parsed.hostname != "graph.microsoft.com" or parsed.port not in (None, 443)
                    or parsed.username or parsed.password or parsed.fragment or "\\" in url
                    or any(ord(c) < 32 for c in url)):
                raise SafeError("TRANSPORT_URL_INVALID")
            base = "/v1.0/sites/" + urllib.parse.quote(self.site_id, safe=",")
            decoded_path = urllib.parse.unquote(parsed.path)
            allowed = decoded_path == base
            for list_id in self.list_ids.values():
                prefix = base + "/lists/" + list_id
                allowed = allowed or decoded_path == prefix or decoded_path.startswith(prefix + "/")
            if not allowed:
                raise SafeError("TRANSPORT_URL_INVALID")
        except SafeError:
            raise
        except Exception:
            raise SafeError("TRANSPORT_URL_INVALID") from None
        try:
            status, response_headers, raw = self._transport.request(method, url, headers, body)
            if len(raw) > MAX_BODY:
                raise SafeError("RESPONSE_TOO_LARGE")
            payload = json.loads(raw) if raw else {}
            if not isinstance(payload, dict):
                raise SafeError("RESPONSE_INVALID")
            return status, response_headers, payload
        except SafeError:
            raise
        except Exception:
            failed = True
        if failed:
            raise SafeError("TRANSPORT_FAILED") from None

    def verify_site_and_lists(self, expected_url=None):
        status, _, site = self.request("GET", "https://graph.microsoft.com/v1.0/sites/%s?$select=id,webUrl" % urllib.parse.quote(self.site_id, safe=","))
        if status != 200 or site.get("id", "").casefold() != self.site_id.casefold():
            raise SafeError("SITE_PIN_MISMATCH")
        if expected_url:
            from tools.loader import site_guard
            try:
                actual = site_guard.check_site(site.get("webUrl"), [expected_url])
            except Exception:
                actual = None
            if actual != expected_url:
                raise SafeError("SITE_PIN_MISMATCH")
        schema = json.loads((Path(__file__).resolve().parents[2] / "provisioning/schema/lists.json").read_text(encoding="utf-8-sig"))
        expected_names = {item["internalName"]: item["name"] for item in schema["lists"]}
        expected_names["CustomerImportLedger"] = "顧客インポート照合台帳"
        for name, list_id in self.list_ids.items():
            status, _, obj = self.request("GET", self._url(name).rsplit("/items", 1)[0] + "?$select=id,name,displayName,webUrl")
            if (status != 200 or obj.get("id", "").casefold() != list_id.casefold()
                    or obj.get("name") not in (name, expected_names.get(name))
                    or not isinstance(obj.get("webUrl"), str)
                    or not obj["webUrl"].startswith(site.get("webUrl", "").rstrip("/") + "/")):
                raise SafeError("LIST_PIN_MISMATCH")

    def disconnect(self):
        self._token = None

    def list_all(self, list_name):
        return self._list_pages(self._url(list_name) + "?$expand=fields")

    def list_columns(self, list_name):
        return self._list_pages(self._url(list_name).rsplit("/items", 1)[0] + "/columns?$select=name")

    def _list_pages(self, url):
        # Pin every nextLink to the original collection (same site, list and resource).
        expected_path = urllib.parse.urlsplit(url).path
        out, seen = [], set()
        pages = 0
        while url:
            pages += 1
            if pages > MAX_PAGES:
                raise SafeError("PAGINATION_LIMIT")
            if url in seen:
                raise SafeError("PAGINATION_LOOP")
            seen.add(url)
            status, _, payload = self.request("GET", url)
            if status != 200 or not isinstance(payload.get("value"), list):
                raise SafeError("READ_FAILED")
            out.extend(payload["value"])
            url = payload.get("@odata.nextLink")
            if url:
                p = urllib.parse.urlsplit(url)
                if (len(url) > MAX_URL or p.scheme != "https" or p.hostname != "graph.microsoft.com" or p.port not in (None, 443)
                        or p.username or p.password or p.fragment or "\\" in url
                        or any(ord(c) < 32 for c in url)
                        or urllib.parse.unquote(p.path) != urllib.parse.unquote(expected_path)):
                    raise SafeError("PAGINATION_URL_INVALID")
        return out

    def create(self, list_name, fields):
        return self.request("POST", self._url(list_name), {"fields": fields})

    def patch(self, list_name, item_id, fields, etag):
        if not isinstance(etag, str) or not etag.strip():
            raise SafeError("TRANSPORT_ETAG_REQUIRED")
        return self.request("PATCH", self._url(list_name) + "/%s/fields" % urllib.parse.quote(str(item_id), safe=""), fields, etag)

    def delete(self, list_name, item_id, etag):
        if not isinstance(etag, str) or not etag.strip():
            raise SafeError("TRANSPORT_ETAG_REQUIRED")
        return self.request("DELETE", self._url(list_name) + "/%s" % urllib.parse.quote(str(item_id), safe=""), etag=etag)


def _fields(item):
    return item.get("fields", item)


def _customer_maps(customers):
    item_to_key, key_to_item = {}, {}
    for item in customers:
        f = _fields(item)
        key, item_id = f.get("CustomerId"), item.get("id")
        if not isinstance(key, str) or not key or not isinstance(item_id, (str, int)):
            raise SafeError("CUSTOMER_REFERENCE_INVALID")
        if key in key_to_item or str(item_id) in item_to_key:
            raise SafeError("CUSTOMER_KEY_DUPLICATE")
        item_to_key[str(item_id)], key_to_item[key] = key, str(item_id)
    return item_to_key, key_to_item


def _ref_ids(items, item_to_key=None):
    refs = set()
    for item in items:
        f = _fields(item)
        # Lookup IDs are SharePoint item IDs. CustomerCode and expanded Customer
        # projections are business keys; validate both representations when present.
        lookup = f.get("CustomerLookupId")
        code = f.get("CustomerCode") or f.get("CustomerId")
        expanded = f.get("Customer")
        if lookup is not None:
            if item_to_key is None or str(lookup) not in item_to_key:
                refs.add("!UNRESOLVED-LOOKUP:" + str(lookup))
            else:
                refs.add(item_to_key[str(lookup)])
        if code is not None:
            refs.add(str(code))
        if expanded is not None:
            if isinstance(expanded, dict):
                expanded = expanded.get("CustomerId") or expanded.get("CustomerCode") or expanded.get("value")
            if expanded is not None:
                refs.update(str(v) for v in expanded) if isinstance(expanded, list) else refs.add(str(expanded))
    return sorted(refs)


def make_snapshot(transport):
    customers = transport.list_all("CustomersV1")
    properties = transport.list_all("Properties")
    history = transport.list_all("WorkHistory")
    item_to_key, cust_ids = _customer_maps(customers)
    p_refs, h_refs = _ref_ids(properties, item_to_key), _ref_ids(history, item_to_key)
    all_refs = set(p_refs) | set(h_refs)
    return {"format": "customersv1-backup-v1", "lists": {"CustomersV1": customers,
            "Properties": properties, "WorkHistory": history}, "lookup_refs": {
            "Properties": p_refs, "WorkHistory": h_refs}, "lookup_healthy": all(x in cust_ids for x in all_refs)}


def write_snapshot(path, snapshot, require_private=False):
    target = Path(path)
    handles = []
    if require_private and os.name == "nt":
        # Reuse the existing NTFS validator: require an external, owner-only directory so
        # inherited permissions on the PII-bearing snapshot are restricted as well.
        from tools.sandbox_client import operator_lock
        try:
            _, _, handles = operator_lock._validate_parent(os.fspath(target))
            operator_lock._security(handles[-1])
        except Exception:
            raise SafeError("BACKUP_LOCATION_NOT_PRIVATE") from None
    raw = (json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    created_target = created_manifest = False
    try:
        with _exclusive_open(target, require_private, handles) as f:
            created_target = True
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        if os.name != "nt":
            target.chmod(0o600)
        sha = digest(raw)
        manifest = {"format": "customersv1-backup-manifest-v1", "sha256": sha,
                    "customers": len(snapshot["lists"]["CustomersV1"]),
                    "properties": len(snapshot["lists"]["Properties"]),
                    "work_history": len(snapshot["lists"]["WorkHistory"]),
                    "lookup_healthy": bool(snapshot["lookup_healthy"])}
        sidecar = Path(str(target) + ".manifest.json")
        with _exclusive_open(sidecar, require_private, handles, text=True) as f:
            created_manifest = True
            f.write(json.dumps(manifest, sort_keys=True) + "\n")
            f.flush()
            os.fsync(f.fileno())
        if os.name != "nt":
            sidecar.chmod(0o600)
    except Exception:
        for made, file in ((created_manifest, Path(str(target) + ".manifest.json")), (created_target, target)):
            if made:
                try:
                    file.unlink(missing_ok=True)
                except OSError:
                    pass
        failed = True
    finally:
        if os.name == "nt":
            from tools.sandbox_client import operator_lock
            for handle in reversed(handles):
                operator_lock.k32.CloseHandle(handle)
    if locals().get("failed"):
        raise SafeError("BACKUP_WRITE_FAILED") from None
    return digest(raw)


def _exclusive_open(path, require_private, handles, text=False):
    """Create without overwriting; Windows uses CREATE_NEW while retaining validated parents."""
    if os.name == "nt" and require_private:
        import ctypes
        import msvcrt
        from tools.sandbox_client import operator_lock
        create_file = operator_lock.k32.CreateFileW
        create_file.restype = ctypes.c_void_p
        handle = create_file(os.fspath(path), 0x40000000 | 0x00080000 | 0x00020000, 1, None, 1, 0x80, None)
        if handle == operator_lock.INVALID_HANDLE_VALUE:
            error = ctypes.get_last_error()
            if error in (80, 183):
                raise FileExistsError(error, "file exists", os.fspath(path))
            raise OSError(error, "secure create failed")
        try:
            user_buf, owner = operator_lock._current_user_sid()
            status = operator_lock.adv.SetSecurityInfo(handle, 1, operator_lock.OWNER_SECURITY_INFORMATION, owner,
                                                        None, None, None)
            if status != 0:
                raise ctypes.WinError(status)
            operator_lock._security(handle)
            fd = msvcrt.open_osfhandle(handle, os.O_WRONLY | os.O_BINARY)
            handle = None
            return os.fdopen(fd, "w" if text else "wb", encoding="utf-8" if text else None, newline="\n" if text else None)
        except BaseException:
            if handle:
                try:
                    class Disposition(ctypes.Structure):
                        _fields_ = [("delete", ctypes.c_ubyte)]
                    disposition = Disposition(True)
                    operator_lock.k32.SetFileInformationByHandle(handle, operator_lock.FILE_DISPOSITION_INFO_CLASS,
                                                                  ctypes.byref(disposition), ctypes.sizeof(disposition))
                finally:
                    operator_lock.k32.CloseHandle(handle)
                    handle = None
            raise
        finally:
            if handle:
                operator_lock.k32.CloseHandle(handle)
    if require_private and os.name != "nt":
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        return os.fdopen(fd, "w" if text else "wb", encoding="utf-8" if text else None, newline="\n" if text else None)
    return Path(path).open("x" if text else "xb", encoding="utf-8" if text else None, newline="\n" if text else None)


def safe_snapshot(path):
    try:
        raw = Path(path).read_bytes()
        obj = json.loads(raw)
    except Exception:
        raise SafeError("BACKUP_INVALID") from None
    if (not isinstance(obj, dict) or obj.get("format") != "customersv1-backup-v1"
            or not isinstance(obj.get("lists"), dict)
            or not all(isinstance(obj["lists"].get(k), list) for k in ("CustomersV1", "Properties", "WorkHistory"))
            or obj.get("lookup_healthy") is not True):
        raise SafeError("BACKUP_INVALID")
    return obj, digest(raw)


def validate_backup(path, expected):
    obj, actual = safe_snapshot(path)
    if not expected or actual != expected.lower():
        raise SafeError("BACKUP_FINGERPRINT_MISMATCH")
    try:
        manifest = json.loads(Path(str(path) + ".manifest.json").read_text(encoding="utf-8"))
    except Exception:
        raise SafeError("BACKUP_MANIFEST_MISSING") from None
    if (not isinstance(manifest, dict) or manifest.get("format") != "customersv1-backup-manifest-v1"
            or manifest.get("sha256") != actual or manifest.get("lookup_healthy") is not True
            or manifest.get("customers") != len(obj["lists"]["CustomersV1"])
            or manifest.get("properties") != len(obj["lists"]["Properties"])
            or manifest.get("work_history") != len(obj["lists"]["WorkHistory"])):
        raise SafeError("BACKUP_MANIFEST_MISMATCH")
    return obj


def backup_summary(snapshot, sha):
    customers = snapshot["lists"]["CustomersV1"]
    return {"status": "backup_written", "customers": len(customers),
            "properties": len(snapshot["lists"]["Properties"]),
            "work_history": len(snapshot["lists"]["WorkHistory"]), "sha256": sha,
            "existing_temporary_ids": sum(str(_fields(c).get("CustomerId", "")).startswith("TMP-") for c in customers),
            "lookup_healthy": snapshot["lookup_healthy"]}


def _schema_columns(list_name):
    try:
        schema = json.loads((Path(__file__).resolve().parents[2] / "provisioning/schema/lists.json").read_text(encoding="utf-8-sig"))
        listing = next(x for x in schema["lists"] if x["internalName"] == list_name)
        return {f["internalName"]: f for f in listing["fields"]}
    except Exception:
        raise SafeError("SCHEMA_INVALID") from None


def _validate_payload(list_name, payload):
    columns = _schema_columns(list_name)
    if list_name == "CustomerImportLedger":
        check_ledger_fields(payload)
    for name, value in payload.items():
        spec = columns.get(name)
        if value is None:
            raise SafeError("PAYLOAD_NULL")
        if spec is None and name == "Title":
            if not isinstance(value, str):
                raise SafeError("PAYLOAD_TYPE_INVALID")
            continue
        if spec is None:
            raise SafeError("PAYLOAD_COLUMN_INVALID")
        if spec["type"] == "Choice" and value not in spec.get("choices", []):
            raise SafeError("PAYLOAD_CHOICE_INVALID")
        if spec["type"] == "Text" and not isinstance(value, str):
            raise SafeError("PAYLOAD_TYPE_INVALID")
        if spec["type"] == "Text" and spec.get("maxLength") and len(value) > spec["maxLength"]:
            raise SafeError("PAYLOAD_TYPE_INVALID")
        if spec["type"] == "Note" and not isinstance(value, str):
            raise SafeError("PAYLOAD_TYPE_INVALID")
        if spec["type"] == "Number" and (not isinstance(value, (int, float)) or isinstance(value, bool)):
            raise SafeError("PAYLOAD_TYPE_INVALID")
        if spec["type"] == "DateTime":
            if not isinstance(value, str):
                raise SafeError("PAYLOAD_TYPE_INVALID")
            try:
                datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                raise SafeError("PAYLOAD_TYPE_INVALID") from None
    for name, spec in columns.items():
        if spec.get("required") and name not in payload:
            raise SafeError("PAYLOAD_REQUIRED_MISSING")
    if list_name == "CustomersV1" and ("Title" not in payload or "CustomerId" not in payload):
        raise SafeError("PAYLOAD_REQUIRED_MISSING")


def _customer_payload(row, version, run_id):
    payload = {k: row.get(k) for k in FIELDS if row.get(k) is not None}
    if payload.get("CustomerType") not in ("個人", "法人"):
        payload.pop("CustomerType", None)
    payload["ImportVersion"], payload["RunId"] = version, run_id
    _validate_payload("CustomersV1", payload)
    return payload


def build_plan(workbook, backup, run_id):
    check_run_id(run_id)
    rows, columns = xw._read_rows(workbook), None
    columns = xw._headers(rows)
    existing = backup.get("lists", {}).get("CustomersV1", [])
    ids = {str(_fields(r).get("CustomerId")) for r in existing}
    candidates, quarantined, converted = [], 0, []
    for rownum, vals in rows:
        if rownum <= 3 or not any(v.strip() for v in vals.values()):
            continue
        rec = xw._convert_row(vals, columns)
        converted.append((rec, vals))
    counts = {}
    for rec, _ in converted:
        if rec["NameNormalized"]:
            counts[rec["NameNormalized"]] = counts.get(rec["NameNormalized"], 0) + 1
    for rec, vals in converted:
        name, address = rec["Title"], vals.get(columns["住所"], "").strip()
        duplicate = bool(rec["NameNormalized"] and counts.get(rec["NameNormalized"], 0) > 1)
        if not name or duplicate or "法人候補" in (rec["CustomerType"] or "") or (address and not rec["Area"]):
            quarantined += 1
            continue
        rec["DedupState"], rec["RunId"] = "通常", run_id
        if rec["CustomerId"] in ids:
            raise SafeError("CUSTOMER_ID_COLLISION")
        candidates.append({k: rec[k] for k in FIELDS} | {"SourceRowKey": rec["SourceRowKey"]})
    return {"run_id": run_id, "input_sha256": digest(Path(workbook).read_bytes()), "new": len(candidates),
            "quarantined": quarantined, "existing_customers": len(existing), "candidates": candidates}


def _item_by(fields, key, value):
    return next((item for item in fields if _fields(item).get(key) == value), None)


def _etag(item):
    return item.get("etag") or item.get("eTag") or item.get("@odata.etag")


def _update(transport, list_name, item, fields):
    if list_name == "CustomerImportLedger":
        check_ledger_fields(fields)
    etag = _etag(item)
    if not isinstance(etag, str) or not etag.strip():
        raise SafeError("LEDGER_ETAG_REQUIRED" if list_name == "CustomerImportLedger" else "CUSTOMER_ETAG_REQUIRED")
    status, headers, _ = transport.patch(list_name, item.get("id"), fields, etag)
    if status in (200, 204):
        latest = headers.get("ETag") or headers.get("etag") or headers.get("eTag")
        if latest:
            item["etag"] = latest
        else:
            item["_needs_etag_refresh"] = True
    return status


def _unique_customer_index(rows):
    by_key = {}
    for row in rows:
        key = _fields(row).get("CustomerId")
        if not isinstance(key, str) or key in by_key:
            raise SafeError("CUSTOMER_KEY_DUPLICATE")
        by_key[key] = row
    return by_key


def _customer_version(customer):
    value = _fields(customer).get("ImportVersion")
    if value is None:
        raise SafeError("CUSTOMER_VERSION_INVALID")
    try:
        version = int(value)
    except (TypeError, ValueError):
        raise SafeError("CUSTOMER_VERSION_INVALID") from None
    if version < 0:
        raise SafeError("CUSTOMER_VERSION_INVALID")
    return version


def _ledger_target(entry, customers):
    fields = _fields(entry)
    lookup_id = fields.get("TargetCustomerIdLookupId")
    if lookup_id is None:
        projected = fields.get("TargetCustomerId")
        if isinstance(projected, dict):
            lookup_id = projected.get("LookupId") or projected.get("Id")
        elif isinstance(projected, (str, int)):
            if str(projected) in {str(c.get("id")) for c in customers}:
                lookup_id = projected
            else:
                return None
    item_to_key, _ = _customer_maps(customers)
    return item_to_key.get(str(lookup_id)) if lookup_id is not None else None


def _validate_ledger_pairs(ledger, customers):
    seen = {}
    ledger_ids = set()
    for entry in ledger:
        f = _fields(entry)
        pair = (f.get("SourceRowKey"), f.get("SourceRunId"))
        lid = f.get("LedgerId")
        if not all(isinstance(x, str) and x for x in pair):
            raise SafeError("LEDGER_PAIR_INVALID")
        if pair in seen:
            raise SafeError("LEDGER_PAIR_DUPLICATE")
        if not isinstance(lid, str) or not lid or lid in ledger_ids:
            raise SafeError("LEDGER_ID_DUPLICATE")
        ledger_ids.add(lid)
        target = _ledger_target(entry, customers)
        if not target:
            raise SafeError("LEDGER_TARGET_INVALID")
        seen[pair] = target
    return seen


def _refresh_entry(transport, item):
    fresh = _item_by(transport.list_all("CustomerImportLedger"), "LedgerId", _fields(item).get("LedgerId"))
    if not fresh or not _etag(fresh):
        raise SafeError("LEDGER_ETAG_MISSING")
    item.update(dict(fresh))
    return item


def reconcile(transport, run_id, ledger_rows=None, customer_rows=None):
    check_run_id(run_id)  # before any list_all/I/O
    ledger_rows = transport.list_all("CustomerImportLedger") if ledger_rows is None else ledger_rows
    customer_rows = transport.list_all("CustomersV1") if customer_rows is None else customer_rows
    by_customer = _unique_customer_index(customer_rows)
    _validate_ledger_pairs(ledger_rows, customer_rows)
    for item in ledger_rows:
        f = _fields(item)
        if f.get("SourceRunId") != run_id or f.get("Action") != "pending":
            continue
        customer = by_customer.get(_ledger_target(item, customer_rows))
        cf = _fields(customer) if customer else {}
        try:
            if not customer or cf.get("ImportVersion") is None:
                raise SafeError("CUSTOMER_VERSION_INVALID")
            current = int(cf.get("ImportVersion"))
            prior, nxt = int(f.get("ExpectedPriorImportVersion")), int(f.get("ExpectedNextImportVersion"))
        except (TypeError, ValueError):
            raise SafeError("LEDGER_VERSION_INVALID") from None
        if prior < 0 or nxt != prior + 1 or nxt < 1:
            raise SafeError("LEDGER_VERSION_INVALID")
        if current == nxt and cf.get("RunId") == run_id:
            status = _update(transport, "CustomerImportLedger", item, {"Action": "applied", "TargetImportVersion": nxt})
        elif current == prior:
            # No distributed lease proves that another writer is not between this
            # read and its customer PATCH. A pending entry is never reclaimed here.
            raise SafeError("LEDGER_PENDING_UNRESOLVED")
        elif current > nxt:
            status = _update(transport, "CustomerImportLedger", item, {"Action": "stale"})
        else:
            status = _update(transport, "CustomerImportLedger", item, {"Action": "conflict"})
            if status == 412:
                raise SafeError("LEDGER_ETAG_CONFLICT")
            if status not in (200, 204):
                raise SafeError("LEDGER_UPDATE_FAILED")
            raise SafeError("RECONCILIATION_CONFLICT")
        if status == 412:
            raise SafeError("LEDGER_ETAG_CONFLICT")
        if status not in (200, 204):
            raise SafeError("LEDGER_UPDATE_FAILED")
        if status == 204:
            _refresh_entry(transport, item)
    return ledger_rows


def apply_rows(transport, candidates, run_id, limit=None):
    check_run_id(run_id)
    if limit is not None and limit < 1:
        raise SafeError("ARGUMENT_INVALID")
    ledger = transport.list_all("CustomerImportLedger")
    customers = transport.list_all("CustomersV1")
    ledger = reconcile(transport, run_id, ledger, customers)
    ledger = transport.list_all("CustomerImportLedger")
    customers = transport.list_all("CustomersV1")
    by_id = _unique_customer_index(customers)
    _validate_ledger_pairs(ledger, customers)
    remaining, updates, applied, skipped = [], [], 0, 0
    for row in candidates:
        target = row["CustomerId"]
        if target in by_id:
            if row.get("ApprovedUpdate") is True and row.get("TargetItemId") == by_id[target].get("id"):
                updates.append((row, by_id[target]))
                continue
            # Existing IDs are only safe to skip when this exact run is already recorded.
            entry = _item_by(ledger, "LedgerId", ledger_id(row["SourceRowKey"], run_id))
            if entry and _ledger_target(entry, customers) == target and _fields(entry).get("Action") == "applied":
                skipped += 1
                continue
            if _fields(by_id[target]).get("RunId") == run_id:
                remaining.append(row)
                continue
            raise SafeError("CUSTOMER_ID_COLLISION")
        remaining.append(row)
    work = [(row, None) for row in remaining] + updates
    count = len(work) if limit is None else min(int(limit), len(work))
    for row, update_item in work[:count]:
        lid = ledger_id(row["SourceRowKey"], run_id)
        entry = _item_by(ledger, "LedgerId", lid)
        pair_entry = next((x for x in ledger if (_fields(x).get("SourceRowKey"), _fields(x).get("SourceRunId"))
                           == (row["SourceRowKey"], run_id)), None)
        if pair_entry and _fields(pair_entry).get("LedgerId") != lid:
            raise SafeError("LEDGER_PAIR_ID_CONFLICT")
        if pair_entry and _ledger_target(pair_entry, customers) != row["CustomerId"]:
            raise SafeError("LEDGER_TARGET_CONFLICT")
        prior = int(_fields(update_item).get("ImportVersion") or 0) if update_item else 0
        customer = update_item or by_id.get(row["CustomerId"])
        created_new = False
        if customer and not update_item and _fields(customer).get("RunId") == run_id and not entry:
            created_new = True
            if _customer_version(customer) != 1:
                raise SafeError("CUSTOMER_RECOVERY_AMBIGUOUS")
        if entry:
            ef = _fields(entry)
            if _ledger_target(entry, customers) != row["CustomerId"]:
                raise SafeError("LEDGER_TARGET_CONFLICT")
            if ef.get("Action") == "applied":
                skipped += 1
                continue
            if ef.get("Action") not in ("failed", "stale", "pending"):
                raise SafeError("LEDGER_CONFLICT")
            if ef.get("Action") == "pending":
                raise SafeError("LEDGER_PENDING_UNRESOLVED")
            if ef.get("Action") == "stale":
                if not customer:
                    raise SafeError("LEDGER_TARGET_MISSING")
                prior = int(_fields(customer).get("ImportVersion") or 0)
        if update_item:
            try:
                prior = int(_fields(update_item).get("ImportVersion"))
            except (TypeError, ValueError):
                raise SafeError("CUSTOMER_VERSION_INVALID") from None
        # TargetCustomerId is required by PR #260 and cannot be set before its item exists.
        if not customer:
            status, _, created = transport.create("CustomersV1", _customer_payload(row, 1, run_id))
            if status == 409:
                fresh = _unique_customer_index(transport.list_all("CustomersV1"))
                customer = fresh.get(row["CustomerId"])
                if not customer or _fields(customer).get("RunId") != run_id:
                    raise SafeError("CUSTOMER_ID_COLLISION")
                if _customer_version(customer) != 1:
                    raise SafeError("CUSTOMER_RECOVERY_AMBIGUOUS")
                created_new = True
            elif status not in (200, 201):
                raise SafeError("CUSTOMER_CREATE_FAILED")
            else:
                customer = created
                created_new = True
            if not customer:
                customer = _unique_customer_index(transport.list_all("CustomersV1")).get(row["CustomerId"])
            customers = transport.list_all("CustomersV1")
            by_id = _unique_customer_index(customers)
        prior = 0 if created_new else (int(_fields(customer).get("ImportVersion") or 0) if not update_item else prior)
        next_version = prior + 1
        if entry:
            ledger_fields = {"Title": lid, "Action": "pending", "ExpectedPriorImportVersion": prior,
                             "ExpectedNextImportVersion": next_version}
            status = _update(transport, "CustomerImportLedger", entry, ledger_fields)
            if status == 412:
                raise SafeError("LEDGER_ETAG_CONFLICT")
            if status not in (200, 204):
                raise SafeError("LEDGER_UPDATE_FAILED")
            entry = _refresh_entry(transport, entry)
        else:
            raw_item_id = customer.get("id")
            if not isinstance(raw_item_id, (str, int)) or not str(raw_item_id).isdigit():
                raise SafeError("LEDGER_TARGET_INVALID")
            ledger_fields = {"Title": lid, "LedgerId": lid, "SourceRowKey": row["SourceRowKey"], "SourceRunId": run_id,
                             "TargetCustomerIdLookupId": int(raw_item_id),
                             "Action": "pending", "ExpectedPriorImportVersion": prior, "ExpectedNextImportVersion": next_version}
            check_ledger_fields(ledger_fields)
            status, _, _ = transport.create("CustomerImportLedger", ledger_fields)
            if status == 409:
                ledger = transport.list_all("CustomerImportLedger")
                matches = [x for x in ledger if (_fields(x).get("SourceRowKey"), _fields(x).get("SourceRunId")) == (row["SourceRowKey"], run_id)]
                if len(matches) != 1 or _ledger_target(matches[0], customers) != row["CustomerId"]:
                    raise SafeError("LEDGER_TARGET_CONFLICT")
                entry = matches[0]
                if _fields(entry).get("Action") == "applied":
                    skipped += 1
                    continue
                if _fields(entry).get("Action") == "pending":
                    raise SafeError("LEDGER_PENDING_CONFLICT")
                if _fields(entry).get("Action") != "failed":
                    raise SafeError("LEDGER_CONFLICT")
                latest = by_id.get(row["CustomerId"])
                prior = (0 if created_new else _customer_version(latest)) if latest else 0
                ledger_fields.update({"Action": "pending", "ExpectedPriorImportVersion": prior,
                                      "ExpectedNextImportVersion": prior + 1})
                status = _update(transport, "CustomerImportLedger", entry, ledger_fields)
                if status not in (200, 204):
                    raise SafeError("LEDGER_UPDATE_FAILED")
                entry = _refresh_entry(transport, entry)
            elif status not in (200, 201):
                raise SafeError("LEDGER_CREATE_FAILED")
            if entry is None:
                ledger = transport.list_all("CustomerImportLedger")
                entry = next((x for x in ledger if _fields(x).get("LedgerId") == lid), None)
                if not entry:
                    raise SafeError("LEDGER_CREATE_UNCONFIRMED")
        if update_item:
            payload = _customer_payload(row, next_version, run_id)
            etag = _etag(customer)
            if not isinstance(etag, str) or not etag.strip():
                raise SafeError("CUSTOMER_ETAG_REQUIRED")
            status, _, _ = transport.patch("CustomersV1", customer.get("id"), payload, etag)
        else:
            status = 201
        if status == 412:
            conflict_status = _update(transport, "CustomerImportLedger", entry, {"Action": "conflict"})
            if conflict_status not in (200, 204):
                raise SafeError("LEDGER_UPDATE_FAILED")
            raise SafeError("CUSTOMER_ETAG_CONFLICT")
        if status == 409:
            conflict_status = _update(transport, "CustomerImportLedger", entry, {"Action": "conflict"})
            if conflict_status not in (200, 204):
                raise SafeError("LEDGER_UPDATE_FAILED")
            raise SafeError("CUSTOMER_ID_COLLISION")
        if status not in (200, 201, 204):
            raise SafeError("CUSTOMER_CREATE_FAILED")
        # Crash here is recoverable: the pending ledger row is reconciled on restart.
        status = _update(transport, "CustomerImportLedger", entry,
                         {"Action": "applied", "TargetImportVersion": next_version})
        if status == 412:
            raise SafeError("LEDGER_ETAG_CONFLICT")
        if status not in (200, 204):
            raise SafeError("LEDGER_UPDATE_FAILED")
        applied += 1
    return {"applied": applied, "skipped": skipped, "considered": count}


def rollback_run(transport, snapshot, run_id):
    check_run_id(run_id)
    if not isinstance(run_id, str) or not run_id:
        raise SafeError("ARGUMENT_INVALID")
    ledger = transport.list_all("CustomerImportLedger")
    customers = transport.list_all("CustomersV1")
    props, history = transport.list_all("Properties"), transport.list_all("WorkHistory")
    item_to_key, _ = _customer_maps(customers)
    refs = set(_ref_ids(props, item_to_key)) | set(_ref_ids(history, item_to_key))
    if not refs.issubset(set(_unique_customer_index(customers))):
        raise SafeError("ROLLBACK_LOOKUP_UNHEALTHY")
    before = {str(_fields(c).get("CustomerId")): c for c in snapshot["lists"].get("CustomersV1", [])}
    current = _unique_customer_index(customers)
    _validate_ledger_pairs(ledger, customers)
    if any(_fields(e).get("SourceRunId") == run_id and _fields(e).get("Action") in ("pending", "conflict")
           for e in ledger):
        raise SafeError("ROLLBACK_UNRESOLVED_LEDGER")
    run_entries = [e for e in ledger if _fields(e).get("SourceRunId") == run_id
                   and _fields(e).get("Action") == "applied"]
    if not run_entries:
        raise SafeError("ROLLBACK_RUN_NOT_FOUND")
    # Preflight the entire run before the first mutation; a new row requires manual
    # per-row recovery, so it must not leave earlier update rows half rolled back.
    restore = []
    for entry in run_entries:
        ef = _fields(entry)
        target = _ledger_target(entry, customers)
        if not target:
            raise SafeError("ROLLBACK_TARGET_INVALID")
        live = current.get(target)
        if not live:
            raise SafeError("ROLLBACK_TARGET_MISSING")
        current_fields = _fields(live)
        try:
            expected_version = int(ef.get("TargetImportVersion") or ef.get("ExpectedNextImportVersion"))
            current_version = int(current_fields.get("ImportVersion"))
        except (TypeError, ValueError):
            raise SafeError("ROLLBACK_VERSION_INVALID") from None
        if current_fields.get("RunId") != run_id or current_version != expected_version:
            raise SafeError("ROLLBACK_TARGET_CHANGED")
        old = before.get(target)
        if old is None:
            if target in refs:
                raise SafeError("ROLLBACK_LOOKUP_REFERENCED")
            raise SafeError("ROLLBACK_NEW_CUSTOMER_REQUIRES_MANUAL")
        restore.append((entry, target, live, old))
    rolled = 0
    for entry, target, live, old in restore:
        ef = _fields(entry)
        current_fields = _fields(live)
        prior_fields = {k: _fields(old).get(k) for k in FIELDS if k in _fields(old)}
        for key in FIELDS:
            if key not in _fields(old) and key in current_fields:
                prior_fields[key] = None
        status = _update(transport, "CustomersV1", live, prior_fields)
        if status == 412:
            raise SafeError("ROLLBACK_ETAG_CONFLICT")
        if status not in (200, 204):
            raise SafeError("ROLLBACK_RESTORE_FAILED")
        status = _update(transport, "CustomerImportLedger", entry, {"Action": "rolled_back"})
        if status not in (200, 204):
            raise SafeError("LEDGER_UPDATE_FAILED")
        rolled += 1
    after = transport.list_all("CustomersV1")
    after_props = transport.list_all("Properties")
    after_history = transport.list_all("WorkHistory")
    after_ids = [str(_fields(c).get("CustomerId")) for c in after]
    after_map, _ = _customer_maps(after)
    after_refs = set(_ref_ids(after_props, after_map)) | set(_ref_ids(after_history, after_map))
    unique = len(after_ids) == len(set(after_ids))
    lookup_ok = after_refs.issubset(set(after_ids))
    if not unique or not lookup_ok:
        raise SafeError("ROLLBACK_INTEGRITY_FAILED")
    return {"rolled_back": rolled, "customers_before": len(customers), "customers_after": len(after),
            "customer_ids_unique": unique, "lookup_healthy": lookup_ok}


def execute_gate(args, *, expected_lists=None):
    if os.environ.get("CRM_SANDBOX_LIVE") != LIVE or any(os.environ.get(n) for n in CI_ENV_NAMES):
        raise SafeError("LIVE_GATE_REJECTED")
    if not args.approval or not args.approval.startswith("PO-APPROVED:"):
        raise SafeError("APPROVAL_REQUIRED")
    if not os.environ.get("CRM_GRAPH_TOKEN"):
        raise SafeError("TOKEN_REQUIRED")
    if not args.pin or not args.pin_sha256:
        raise SafeError("PIN_REQUIRED")
    try:
        raw, = (Path(args.pin).read_bytes(),)
        pin = json.loads(raw, object_pairs_hook=_unique_pairs)
    except Exception:
        raise SafeError("PIN_INVALID") from None
    if digest(raw) != args.pin_sha256.lower():
        raise SafeError("PIN_FINGERPRINT_MISMATCH")
    keys = {"url", "site_guid", "web_guid"}
    if expected_lists is not None:
        keys.add("lists")
    if not isinstance(pin, dict) or set(pin) != keys:
        raise SafeError("PIN_INVALID")
    if expected_lists is not None:
        lists = pin["lists"]
        if (not isinstance(lists, dict) or set(lists) != set(expected_lists)
                or any(not isinstance(v, str) or not GUID.fullmatch(v)
                       or v.lower() != expected_lists[k].lower() for k, v in lists.items())):
            raise SafeError("LIST_PIN_INVALID")
    if (not all(isinstance(pin[k], str) for k in ("url", "site_guid", "web_guid"))
            or not GUID.fullmatch(pin["site_guid"]) or not GUID.fullmatch(pin["web_guid"])):
        raise SafeError("PIN_INVALID")
    from tools.loader import site_guard
    try:
        patterns = site_guard.load_allowlist(site_guard.ALLOWLIST_PATH)
        if site_guard.check_site(pin["url"], patterns) != pin["url"]:
            raise SafeError("SITE_PIN_INVALID")
        site_guard.check_approval(args.approval)
    except Exception:
        raise SafeError("SITE_OR_APPROVAL_REJECTED") from None
    from tools.sandbox_client.operator_lock import RunLock
    lock_path = os.environ.get("CRM_SANDBOX_LOCK_PATH")
    if not lock_path:
        raise SafeError("LOCK_REQUIRED")
    return RunLock(lock_path), pin


def _unique_pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


def main(argv=None, transport_factory=UrllibGraphTransport):
    class QuietParser(argparse.ArgumentParser):
        def error(self, message):
            raise SafeError("ARGUMENT_INVALID")
    ap = QuietParser(description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)
    for name in ("backup", "plan", "apply", "rollback"):
        p = sub.add_parser(name)
        p.add_argument("--backup-file")
        p.add_argument("--backup-sha256")
        p.add_argument("--execute", action="store_true")
        p.add_argument("--dry-run", action="store_true")
        p.add_argument("--pin")
        p.add_argument("--pin-sha256")
        p.add_argument("--approval")
        p.add_argument("--site-id")
        p.add_argument("--customers-list-id")
        p.add_argument("--properties-list-id")
        p.add_argument("--history-list-id")
        p.add_argument("--ledger-list-id")
        if name in ("plan", "apply"):
            p.add_argument("--workbook")
            p.add_argument("--run-id")
        if name == "apply":
            p.add_argument("--input-sha256")
        if name == "backup":
            p.add_argument("--output")
        if name in ("apply", "rollback"):
            p.add_argument("--limit", type=int) if name == "apply" else p.add_argument("--run-id")
    try:
        args = ap.parse_args(argv)
        if args.execute and args.dry_run:
            raise SafeError("ARGUMENT_INVALID")
        if args.command == "rollback" and not args.run_id:
            raise SafeError("ARGUMENT_INVALID")
        if getattr(args, "run_id", None) is not None:
            check_run_id(args.run_id)
        if args.command == "apply" and args.limit is not None and args.limit < 1:
            raise SafeError("ARGUMENT_INVALID")
        if args.command == "plan":
            if not args.workbook or not args.run_id:
                raise SafeError("ARGUMENT_INVALID")
            snapshot = validate_backup(args.backup_file, args.backup_sha256)
            plan = build_plan(args.workbook, snapshot, args.run_id)
            plan["candidates"] = [{k: row[k] for k in ("CustomerId", "SourceRowKey")} for row in plan["candidates"]]
            print(json.dumps(plan, ensure_ascii=False, sort_keys=True))
            return 0
        if not args.execute:
            print(json.dumps({"status": "dry_run", "command": args.command, "network": False}))
            return 0
        lock, pin = execute_gate(args)
        with lock:
            parsed_site = urllib.parse.urlsplit(pin["url"])
            expected_site_id = "%s,%s,%s" % (parsed_site.hostname, pin["site_guid"], pin["web_guid"])
            if args.site_id and args.site_id.casefold() != expected_site_id.casefold():
                raise SafeError("SITE_PIN_MISMATCH")
            site_id = expected_site_id
            ids = {"CustomersV1": args.customers_list_id, "Properties": args.properties_list_id,
                   "WorkHistory": args.history_list_id, "CustomerImportLedger": args.ledger_list_id}
            if any(not isinstance(v, str) or not GUID.fullmatch(v) for v in ids.values()):
                raise SafeError("LIST_PIN_INVALID")
            transport = transport_factory(os.environ["CRM_GRAPH_TOKEN"], site_id, ids)
            if hasattr(transport, "verify_site_and_lists"):
                transport.verify_site_and_lists(pin["url"])
            if args.command == "backup":
                if not args.output:
                    raise SafeError("OUTPUT_REQUIRED")
                snapshot = make_snapshot(transport)
                sha = write_snapshot(args.output, snapshot, require_private=True)
                if hasattr(transport, "disconnect"):
                    transport.disconnect()
                summary = backup_summary(snapshot, sha)
                print(json.dumps(summary, sort_keys=True))
                return 0
            if not args.backup_file or not args.backup_sha256:
                raise SafeError("BACKUP_REQUIRED")
            snapshot = validate_backup(args.backup_file, args.backup_sha256)
            if args.command == "rollback":
                result = rollback_run(transport, snapshot, args.run_id)
                if hasattr(transport, "disconnect"):
                    transport.disconnect()
                print(json.dumps({"status": "rollback_complete", **result}, sort_keys=True))
                return 0
            if not args.workbook or not args.run_id:
                raise SafeError("ARGUMENT_INVALID")
            plan = build_plan(args.workbook, snapshot, args.run_id)
            if not args.input_sha256 or plan["input_sha256"] != args.input_sha256.lower():
                raise SafeError("INPUT_FINGERPRINT_MISMATCH")
            result = apply_rows(transport, plan["candidates"], args.run_id, args.limit)
            if hasattr(transport, "disconnect"):
                transport.disconnect()
            print(json.dumps({"status": "completed", **result}, sort_keys=True))
            return 0
    except SafeError as exc:
        if "transport" in locals() and hasattr(transport, "disconnect"):
            transport.disconnect()
        print(json.dumps({"status": "failed_closed", "error": str(exc)}))
        return 2
    except Exception as exc:
        if "transport" in locals() and hasattr(transport, "disconnect"):
            transport.disconnect()
        try:
            from tools.sandbox_client.operator_lock import LockBusyError, LockCleanupError, LockPolicyError
            if isinstance(exc, LockBusyError):
                code = "LOCK_BUSY"
            elif isinstance(exc, LockCleanupError):
                code = "LOCK_CLEANUP_FAILED_ACTION_MAY_HAVE_COMPLETED"
            elif isinstance(exc, LockPolicyError):
                code = "LOCK_POLICY_REJECTED"
            else:
                code = "UNEXPECTED"
        except Exception:
            code = "UNEXPECTED"
        print(json.dumps({"status": "failed_closed", "error": code}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
