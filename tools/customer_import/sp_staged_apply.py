"""Fail-closed, staged CustomersV1 migration. Dry-run is offline and PII-free."""
import argparse
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from tools.customer_import import excel_dry_run as xw

LIVE = "I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX"
FIELDS = ("CustomerId", "Title", "NameNormalized", "CustomerType", "CustomerStatus", "SalesRep", "Area",
          "RegisteredOn", "LastContactOn", "DedupState", "MergedIntoId", "RunId", "LastContactNote", "ImportVersion")
LISTS = ("CustomersV1", "Properties", "WorkHistory", "CustomerImportLedger")


class SafeError(Exception):
    """Fixed, non-data-bearing error code."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def ledger_id(row_key, run_id):
    return "LGR-" + hashlib.sha256((row_key + "\0" + run_id).encode("utf-8")).hexdigest()[:20]


class GraphTransport:
    """Graph transport protocol: list_all, create, patch, delete. Tests inject an in-memory peer."""


class UrllibGraphTransport(GraphTransport):
    def __init__(self, token, site_id, list_ids):
        if not token:
            raise SafeError("TOKEN_REQUIRED")
        self._token, self.site_id, self.list_ids = token, site_id, list_ids

    def _url(self, list_name):
        return "https://graph.microsoft.com/v1.0/sites/%s/lists/%s/items" % (
            urllib.parse.quote(self.site_id, safe=","), urllib.parse.quote(self.list_ids[list_name], safe=""))

    def request(self, method, url, payload=None, etag=None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        headers = {"Authorization": "Bearer " + self._token, "Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if etag:
            headers["If-Match"] = etag
        try:
            with urllib.request.urlopen(urllib.request.Request(url, body, headers, method=method), timeout=30) as res:
                raw = res.read()
                return res.status, dict(res.headers), json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), {}
        except Exception:
            raise SafeError("TRANSPORT_FAILED") from None

    def list_all(self, list_name):
        url = self._url(list_name) + "?$expand=fields"
        out, seen = [], set()
        while url:
            if url in seen:
                raise SafeError("PAGINATION_LOOP")
            seen.add(url)
            status, _, payload = self.request("GET", url)
            if status != 200 or not isinstance(payload.get("value"), list):
                raise SafeError("READ_FAILED")
            out.extend(payload["value"])
            url = payload.get("@odata.nextLink")
            if url and not url.startswith("https://graph.microsoft.com/"):
                raise SafeError("PAGINATION_URL_INVALID")
        return out

    def create(self, list_name, fields):
        return self.request("POST", self._url(list_name), {"fields": fields})

    def patch(self, list_name, item_id, fields, etag):
        return self.request("PATCH", self._url(list_name) + "/%s/fields" % urllib.parse.quote(str(item_id), safe=""), fields, etag)

    def delete(self, list_name, item_id, etag):
        return self.request("DELETE", self._url(list_name) + "/%s" % urllib.parse.quote(str(item_id), safe=""), etag=etag)


def _fields(item):
    return item.get("fields", item)


def _ref_ids(items):
    refs = set()
    for item in items:
        f = _fields(item)
        value = f.get("CustomerId") or f.get("CustomerLookupId") or f.get("Customer")
        if isinstance(value, list):
            refs.update(str(v) for v in value if v is not None)
        elif value is not None:
            refs.add(str(value))
    return sorted(refs)


def make_snapshot(transport):
    customers = transport.list_all("CustomersV1")
    properties = transport.list_all("Properties")
    history = transport.list_all("WorkHistory")
    cust_ids = {str(_fields(x).get("CustomerId")) for x in customers}
    p_refs, h_refs = _ref_ids(properties), _ref_ids(history)
    all_refs = set(p_refs) | set(h_refs)
    return {"format": "customersv1-backup-v1", "lists": {"CustomersV1": customers,
            "Properties": properties, "WorkHistory": history}, "lookup_refs": {
            "Properties": p_refs, "WorkHistory": h_refs}, "lookup_healthy": all(x in cust_ids for x in all_refs)}


def write_snapshot(path, snapshot, require_private=False):
    target = Path(path)
    if require_private and os.name == "nt":
        # Reuse the existing NTFS validator: require an external, owner-only directory so
        # inherited permissions on the PII-bearing snapshot are restricted as well.
        from tools.sandbox_client import operator_lock
        handles = []
        try:
            _, _, handles = operator_lock._validate_parent(os.fspath(target))
            operator_lock._security(handles[-1])
        except Exception:
            raise SafeError("BACKUP_LOCATION_NOT_PRIVATE") from None
        finally:
            for handle in reversed(handles):
                operator_lock.k32.CloseHandle(handle)
    raw = (json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    try:
        with target.open("xb") as f:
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
        with sidecar.open("x", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(manifest, sort_keys=True) + "\n")
            f.flush()
            os.fsync(f.fileno())
        if os.name != "nt":
            sidecar.chmod(0o600)
    except Exception:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        raise SafeError("BACKUP_WRITE_FAILED") from None
    return digest(raw)


def safe_snapshot(path):
    try:
        raw = Path(path).read_bytes()
        obj = json.loads(raw)
    except Exception:
        raise SafeError("BACKUP_INVALID") from None
    if not isinstance(obj, dict) or not isinstance(obj.get("lists"), dict):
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
    if not isinstance(manifest, dict) or manifest.get("sha256") != actual:
        raise SafeError("BACKUP_MANIFEST_MISMATCH")
    return obj


def build_plan(workbook, backup, run_id):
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
    status, _, _ = transport.patch(list_name, item.get("id"), fields, _etag(item))
    return status


def reconcile(transport, run_id, ledger_rows=None, customer_rows=None):
    ledger_rows = transport.list_all("CustomerImportLedger") if ledger_rows is None else ledger_rows
    customer_rows = transport.list_all("CustomersV1") if customer_rows is None else customer_rows
    by_customer = {str(_fields(c).get("CustomerId")): c for c in customer_rows}
    for item in ledger_rows:
        f = _fields(item)
        if f.get("SourceRunId") != run_id or f.get("Action") != "pending":
            continue
        customer = by_customer.get(str(f.get("TargetCustomerId")))
        cf = _fields(customer) if customer else {}
        current = int(cf.get("ImportVersion") or 0)
        prior, nxt = int(f.get("ExpectedPriorImportVersion") or 0), int(f.get("ExpectedNextImportVersion") or 0)
        if current == nxt and cf.get("RunId") == run_id:
            status = _update(transport, "CustomerImportLedger", item, {"Action": "applied", "TargetImportVersion": nxt})
        elif current == prior:
            status = _update(transport, "CustomerImportLedger", item, {"Action": "failed", "TargetImportVersion": None})
        elif current > nxt:
            status = _update(transport, "CustomerImportLedger", item, {"Action": "stale"})
        else:
            _update(transport, "CustomerImportLedger", item, {"Action": "conflict"})
            raise SafeError("RECONCILIATION_CONFLICT")
        if status == 412:
            raise SafeError("LEDGER_ETAG_CONFLICT")
        if status not in (200, 204):
            raise SafeError("LEDGER_UPDATE_FAILED")
    return ledger_rows


def apply_rows(transport, candidates, run_id, limit=None):
    ledger = transport.list_all("CustomerImportLedger")
    customers = transport.list_all("CustomersV1")
    ledger = reconcile(transport, run_id, ledger, customers)
    ledger = transport.list_all("CustomerImportLedger")
    customers = transport.list_all("CustomersV1")
    by_id = {str(_fields(c).get("CustomerId")): c for c in customers}
    remaining, updates, applied, skipped = [], [], 0, 0
    for row in candidates:
        target = row["CustomerId"]
        if target in by_id:
            if row.get("ApprovedUpdate") is True and row.get("TargetItemId") == by_id[target].get("id"):
                updates.append((row, by_id[target]))
                continue
            # Existing IDs are only safe to skip when this exact run is already recorded.
            entry = _item_by(ledger, "LedgerId", ledger_id(row["SourceRowKey"], run_id))
            if entry and _fields(entry).get("TargetCustomerId") == target and _fields(entry).get("Action") == "applied":
                skipped += 1
                continue
            raise SafeError("CUSTOMER_ID_COLLISION")
        remaining.append(row)
    work = [(row, None) for row in remaining] + updates
    count = len(work) if limit is None else max(0, min(int(limit), len(work)))
    for row, update_item in work[:count]:
        lid = ledger_id(row["SourceRowKey"], run_id)
        entry = _item_by(ledger, "LedgerId", lid)
        prior = int(_fields(update_item).get("ImportVersion") or 0) if update_item else 0
        if entry:
            ef = _fields(entry)
            if ef.get("TargetCustomerId") != row["CustomerId"]:
                raise SafeError("LEDGER_TARGET_CONFLICT")
            if ef.get("Action") == "applied":
                skipped += 1
                continue
            if ef.get("Action") not in ("failed", "stale", "pending"):
                raise SafeError("LEDGER_CONFLICT")
            if ef.get("Action") == "pending":
                raise SafeError("LEDGER_PENDING_UNRESOLVED")
            prior = int(ef.get("ExpectedPriorImportVersion") or 0)
        ledger_fields = {"LedgerId": lid, "SourceRowKey": row["SourceRowKey"], "SourceRunId": run_id,
                         "TargetCustomerId": row["CustomerId"], "Action": "pending",
                         "ExpectedPriorImportVersion": prior, "ExpectedNextImportVersion": prior + 1,
                         "TargetImportVersion": None}
        if entry:
            status = _update(transport, "CustomerImportLedger", entry, ledger_fields)
            if status == 412:
                raise SafeError("LEDGER_ETAG_CONFLICT")
            if status not in (200, 204):
                raise SafeError("LEDGER_UPDATE_FAILED")
        else:
            status, _, _ = transport.create("CustomerImportLedger", ledger_fields)
            if status == 409:
                # A competing writer may have committed after our read. Re-read and never retarget.
                ledger = transport.list_all("CustomerImportLedger")
                entry = _item_by(ledger, "LedgerId", lid)
                if not entry or _fields(entry).get("TargetCustomerId") != row["CustomerId"]:
                    raise SafeError("LEDGER_TARGET_CONFLICT")
                if _fields(entry).get("Action") == "applied":
                    skipped += 1
                    continue
                reconcile(transport, run_id, ledger, transport.list_all("CustomersV1"))
                ledger = transport.list_all("CustomerImportLedger")
                entry = _item_by(ledger, "LedgerId", lid)
                if not entry or _fields(entry).get("Action") != "failed":
                    raise SafeError("LEDGER_CONFLICT")
                prior = int(_fields(entry).get("ExpectedPriorImportVersion") or 0)
                status = _update(transport, "CustomerImportLedger", entry, ledger_fields)
                if status not in (200, 204):
                    raise SafeError("LEDGER_UPDATE_FAILED")
                ledger = transport.list_all("CustomerImportLedger")
                entry = _item_by(ledger, "LedgerId", lid)
            if status not in (200, 201):
                raise SafeError("LEDGER_CREATE_FAILED")
            ledger = transport.list_all("CustomerImportLedger")
            entry = _item_by(ledger, "LedgerId", lid)
        payload = {k: row[k] for k in FIELDS}
        payload["ImportVersion"] = prior + 1
        payload["RunId"] = run_id
        if update_item:
            status, _, _ = transport.patch("CustomersV1", update_item.get("id"), payload, _etag(update_item))
        else:
            status, _, _ = transport.create("CustomersV1", payload)
        if status == 412:
            transport.list_all("CustomersV1")
            _update(transport, "CustomerImportLedger", entry, {"Action": "conflict"})
            raise SafeError("CUSTOMER_ETAG_CONFLICT")
        if status == 409:
            _update(transport, "CustomerImportLedger", entry, {"Action": "conflict"})
            raise SafeError("CUSTOMER_ID_COLLISION")
        if status not in (200, 201):
            raise SafeError("CUSTOMER_CREATE_FAILED")
        # Crash here is recoverable: the pending ledger row is reconciled on restart.
        status = _update(transport, "CustomerImportLedger", entry,
                         {"Action": "applied", "TargetImportVersion": prior + 1})
        if status == 412:
            raise SafeError("LEDGER_ETAG_CONFLICT")
        if status not in (200, 204):
            raise SafeError("LEDGER_UPDATE_FAILED")
        applied += 1
    return {"applied": applied, "skipped": skipped, "considered": count}


def rollback_run(transport, snapshot, run_id):
    ledger = transport.list_all("CustomerImportLedger")
    customers = transport.list_all("CustomersV1")
    props, history = transport.list_all("Properties"), transport.list_all("WorkHistory")
    refs = set(_ref_ids(props)) | set(_ref_ids(history))
    before = {str(_fields(c).get("CustomerId")): c for c in snapshot["lists"].get("CustomersV1", [])}
    current = {str(_fields(c).get("CustomerId")): c for c in customers}
    rolled = 0
    for entry in ledger:
        ef = _fields(entry)
        if ef.get("SourceRunId") != run_id or ef.get("Action") != "applied":
            continue
        target = str(ef.get("TargetCustomerId"))
        live = current.get(target)
        if not live:
            raise SafeError("ROLLBACK_TARGET_MISSING")
        current_fields = _fields(live)
        expected_version = int(ef.get("TargetImportVersion") or ef.get("ExpectedNextImportVersion") or 0)
        if current_fields.get("RunId") != run_id or int(current_fields.get("ImportVersion") or 0) != expected_version:
            raise SafeError("ROLLBACK_TARGET_CHANGED")
        old = before.get(target)
        if old:
            prior_fields = {k: _fields(old)[k] for k in FIELDS if k in _fields(old)}
            status = _update(transport, "CustomersV1", live, prior_fields)
            if status == 412:
                raise SafeError("ROLLBACK_ETAG_CONFLICT")
            if status not in (200, 204):
                raise SafeError("ROLLBACK_RESTORE_FAILED")
        else:
            if target in refs:
                raise SafeError("ROLLBACK_LOOKUP_REFERENCED")
            status, _, _ = transport.delete("CustomersV1", live.get("id"), _etag(live))
            if status == 412:
                raise SafeError("ROLLBACK_ETAG_CONFLICT")
            if status not in (200, 204):
                raise SafeError("ROLLBACK_DELETE_FAILED")
        status = _update(transport, "CustomerImportLedger", entry, {"Action": "rolled_back"})
        if status not in (200, 204):
            raise SafeError("LEDGER_UPDATE_FAILED")
        rolled += 1
    after = transport.list_all("CustomersV1")
    after_props = transport.list_all("Properties")
    after_history = transport.list_all("WorkHistory")
    after_ids = [str(_fields(c).get("CustomerId")) for c in after]
    after_refs = set(_ref_ids(after_props)) | set(_ref_ids(after_history))
    unique = len(after_ids) == len(set(after_ids))
    lookup_ok = after_refs.issubset(set(after_ids))
    if not unique or not lookup_ok:
        raise SafeError("ROLLBACK_INTEGRITY_FAILED")
    return {"rolled_back": rolled, "customers_before": len(customers), "customers_after": len(after),
            "customer_ids_unique": unique, "lookup_healthy": lookup_ok}


def execute_gate(args):
    if os.environ.get("CRM_SANDBOX_LIVE") != LIVE or os.environ.get("CI"):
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
    if not isinstance(pin, dict) or set(pin) != {"url", "site_guid", "web_guid"}:
        raise SafeError("PIN_INVALID")
    guid = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
    if not all(isinstance(pin.get(k), str) for k in pin) or not guid.fullmatch(pin["site_guid"]) or not guid.fullmatch(pin["web_guid"]):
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
        p.add_argument("--customers-list-id", default="CustomersV1")
        p.add_argument("--properties-list-id", default="Properties")
        p.add_argument("--history-list-id", default="WorkHistory")
        p.add_argument("--ledger-list-id", default="CustomerImportLedger")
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
            transport = transport_factory(os.environ["CRM_GRAPH_TOKEN"], site_id, ids)
            if args.command == "backup":
                if not args.output:
                    raise SafeError("OUTPUT_REQUIRED")
                snapshot = make_snapshot(transport)
                sha = write_snapshot(args.output, snapshot, require_private=True)
                cust = snapshot["lists"]["CustomersV1"]
                summary = {"status": "backup_written", "customers": len(cust),
                           "properties": len(snapshot["lists"]["Properties"]),
                           "work_history": len(snapshot["lists"]["WorkHistory"]), "sha256": sha,
                           "existing_temporary_ids": sum(str(_fields(c).get("CustomerId", "")).startswith("TMP-") for c in cust),
                           "lookup_healthy": snapshot["lookup_healthy"]}
                print(json.dumps(summary, sort_keys=True))
                return 0
            if not args.backup_file or not args.backup_sha256:
                raise SafeError("BACKUP_REQUIRED")
            snapshot = validate_backup(args.backup_file, args.backup_sha256)
            if args.command == "rollback":
                result = rollback_run(transport, snapshot, args.run_id)
                print(json.dumps({"status": "rollback_complete", **result}, sort_keys=True))
                return 0
            if not args.workbook or not args.run_id:
                raise SafeError("ARGUMENT_INVALID")
            plan = build_plan(args.workbook, snapshot, args.run_id)
            if not args.input_sha256 or plan["input_sha256"] != args.input_sha256.lower():
                raise SafeError("INPUT_FINGERPRINT_MISMATCH")
            result = apply_rows(transport, plan["candidates"], args.run_id, args.limit)
            print(json.dumps({"status": "completed", **result}, sort_keys=True))
            return 0
    except SafeError as exc:
        print(json.dumps({"status": "failed_closed", "error": str(exc)}))
        return 2
    except Exception:
        print(json.dumps({"status": "failed_closed", "error": "UNEXPECTED"}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
