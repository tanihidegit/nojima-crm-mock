"""Offline planning primitives for guarded enriched customer imports.

Execution is deliberately unavailable unless all operator gates are satisfied;
this module never opens a network connection from its planner.
"""
import argparse
import datetime
import hashlib
import json
import math
import os
import re
import sys
import unicodedata
from pathlib import Path

from tools.customer_import import excel_dry_run as xw
from tools.customer_import import enriched_dry_run as enriched
from tools.customer_import.sp_staged_apply import (SafeError, digest, _fields, _etag,
    UrllibGraphTransport, execute_gate, _unique_pairs, ledger_id, write_snapshot, validate_backup)

PREFIXES = ("XW1-", "PRW1-", "VN1-", "SCW1-", "EQW1-", "CIL-")
LISTS = ("CustomersV1", "Properties", "WorkHistory", "CustomerImportLedger", "Vendors", "SubcontractAssignments", "PropertyEquipment")
TRADE_CAT = enriched.TRADE_CAT
GUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def opaque(prefix, *parts):
    """Return a stable, opaque key without exposing its source components."""
    if prefix not in PREFIXES:
        raise SafeError("KEY_PREFIX_INVALID")
    raw = "\0".join(str(p) for p in parts).encode("utf-8")
    return prefix + hashlib.sha256(raw).hexdigest()[:20].upper()


def _contact(rec, raw, cols):
    result = dict(rec)
    for source, target in (("郵便番号", "PostalCode"), ("住所", "Address"),
                           ("電話", "Phone"), ("携帯", "MobilePhone"), ("備考", "CustomerNotes")):
        idx = cols.get(source)
        if idx is None and source == "電話": idx = cols.get("電話番号")
        if idx is None and source == "携帯": idx = cols.get("携帯電話", cols.get("携帯番号"))
        if idx is not None and raw.get(idx, "").strip():
            result[target] = unicodedata.normalize("NFKC", raw[idx]).strip()
    return result


def build_plan(workbook, run_id, limit=None, default_vendor_type=None):
    """Build an offline, aggregate-only staging plan from the 78-column workbook."""
    rows = xw._read_rows(workbook)
    cols = xw._headers(rows)
    enriched_cols = enriched._headers(rows)
    existing_records = []
    quarantined = 0
    for rownum, raw in rows:
        if rownum <= 3 or not any(v.strip() for v in raw.values()):
            continue
        rec = xw._convert_row(raw, cols)
        name = rec.get("Title", "")
        address_idx = cols.get("住所")
        address = raw.get(address_idx, "") if address_idx is not None else ""
        if not name or (address and not rec.get("Area")) or "法人候補" in (rec.get("CustomerType") or ""):
            quarantined += 1
            continue
        rec = _contact(rec, raw, cols)
        rec["RunId"] = run_id
        rec["ImportVersion"] = 1
        rec["DedupState"] = "通常"
        existing_records.append((rec, raw, enriched_cols))
    # Duplicate normalized names are quarantined symmetrically, as in the base importer.
    counts = {}
    for rec, _, _ in existing_records:
        counts[rec["NameNormalized"]] = counts.get(rec["NameNormalized"], 0) + 1
    unique = [(r, raw, h) for r, raw, h in existing_records if counts[r["NameNormalized"]] == 1]
    quarantined += len(existing_records) - len(unique)
    selected = unique[:limit] if limit is not None else unique
    # Never serialize the raw plan: callers receive only counts, digests and opaque keys.
    customers = [rec.get("CustomerId") for rec, _, _ in selected]
    details = []
    for rec, raw, hdr in selected:
        values = {hdr.get(i, ""): unicodedata.normalize("NFKC", v).strip() for i, v in raw.items()}
        vendors = {}
        assignments = []
        for i, cell in raw.items():
            trade = hdr.get(i, "")
            if trade not in TRADE_CAT or not cell.strip():
                continue
            for name in enriched.SPLIT.split(unicodedata.normalize("NFKC", cell)):
                name = " ".join(name.split())
                if not name: continue
                norm = name.casefold()
                vendors.setdefault(norm, {"name": name, "trades": set()})["trades"].add(trade)
                assignments.append((trade, norm))
        equipment = {}
        for i, value in raw.items():
            label = hdr.get(i, "")
            if label.startswith("equipment:") and value.strip():
                _, category, kind = label.split(":")
                equipment.setdefault(category, {})[kind] = unicodedata.normalize("NFKC", value).strip()
        prop = {"Title": opaque("PRW1-", rec["CustomerId"]), "PropertyId": opaque("PRW1-", rec["CustomerId"]), "City": rec.get("Area"),
                "CustomerCode": rec["CustomerId"], "RunId": run_id}
        raw_address = values.get("address", "") or values.get("住所", "")
        for key, source in (("PostalCode", "postal"), ("StreetAddress", "address"),
             ("EntranceDirection", "entrance"), ("ConstructionMethod", "method"),
             ("InsuranceInfo", "insurance"), ("PropertyNotes", "property_notes")):
            if values.get(source): prop[key] = values[source]
        prop["StreetAddress"] = raw_address
        for field, key in (("TotalFloorAreaTsubo", "area"), ("UaValue", "ua"), ("QValue", "q"),
                           ("AcConversionValue", "ac"), ("SrUnitCount", "sr")):
            number = enriched._number(values.get(key, ""))
            if number is not None: prop[field] = number
        details.append({"customer": rec, "property": prop, "vendors": vendors,
                        "assignments": assignments, "equipment": equipment})
    vendor_names = {n for d in details for n in d["vendors"]}
    unresolved_vendors = {n for d in details for n, v in d["vendors"].items()
                          if not re.search(r"(株式会社|有限会社|合同会社|㈱|㈲)", v["name"])}
    assignment_count = sum(len(d["assignments"]) for d in details)
    equipment_count = sum(len(d["equipment"]) for d in details)
    return {"status": "planned", "run_id_sha256": digest(run_id.encode()),
            "input_sha256": digest(Path(workbook).read_bytes()), "customers": len(selected),
            "quarantined": quarantined, "properties_city_missing_review": sum(not bool(r.get("Area")) for r, _, _ in selected),
            "customer_keys": customers, "property_keys": [opaque("PRW1-", key) for key in customers],
            "vendors": len(vendor_names), "assignments": assignment_count, "equipment": equipment_count,
            "vendor_type_review": len(unresolved_vendors) if default_vendor_type is None else 0, "plan_rows": details}


def _safe_public(report):
    public = {k: v for k, v in report.items() if k != "plan_rows"}
    details = report.get("plan_rows", [])
    # Public JSON includes opaque identifiers only; all raw fields remain internal.
    public["vendor_keys"] = sorted(opaque("VN1-", n) for d in details for n in d["vendors"])
    public["assignment_keys"] = sorted(opaque("SCW1-", d["property"]["PropertyCode"] if "PropertyCode" in d["property"] else d["customer"]["CustomerId"], t, n)
                                     for d in details for t, n in d["assignments"])
    public["equipment_keys"] = sorted(opaque("EQW1-", d["customer"]["CustomerId"], cat)
                                    for d in details for cat in d["equipment"])
    return public


def _safe_existing(item, key_field, prefix):
    value = _fields(item).get(key_field)
    if not isinstance(value, str) or not value.startswith(prefix):
        raise SafeError("PROTECTED_RECORD")


def _upsert(transport, list_name, key_field, payload, existing, prefix):
    match = next((i for i in existing if _fields(i).get(key_field) == payload[key_field]), None)
    if match:
        _safe_existing(match, key_field, prefix)
        return "skipped"
    status, _, item = transport.create(list_name, payload)
    if status == 409:
        return "skipped"
    if status not in (200, 201): raise SafeError("CREATE_FAILED")
    if not any(_fields(i).get(key_field) == payload[key_field] for i in existing):
        existing.append(item or {"fields": dict(payload), "id": str(len(existing) + 1)})
    return "created"


def apply_plan(transport, plan, run_id, default_vendor_type=None, limit=None):
    """Apply deterministic staged records through an injected Graph transport."""
    if default_vendor_type not in (None, "法人", "個人事業主"): raise SafeError("VENDOR_TYPE_INVALID")
    rows = plan["plan_rows"][:limit] if limit is not None else plan["plan_rows"]
    lists = {name: transport.list_all(name) for name in LISTS}
    stats = {"customers_created": 0, "customers_updated": 0, "properties_created": 0,
             "vendors_created": 0, "vendor_type_review": 0, "assignments_created": 0,
             "equipment_created": 0, "city_missing_review": 0, "skipped": 0}
    vendor_by_norm = {}
    for item in lists["Vendors"]:
        f = _fields(item); vendor_by_norm[f.get("VendorNameNormalized")] = item
    property_by_code = {}
    for item in lists["Properties"]:
        property_by_code[_fields(item).get("PropertyId")] = item
    customer_by_code = { _fields(i).get("CustomerId"): i for i in lists["CustomersV1"] }
    for detail in rows:
        cust = detail["customer"]; code = cust["CustomerId"]
        ledger_key = ledger_id(cust["SourceRowKey"], run_id)
        prior_ledger = next((i for i in lists["CustomerImportLedger"] if _fields(i).get("LedgerId") == ledger_key), None)
        if prior_ledger and _fields(prior_ledger).get("Action") == "applied":
            stats["skipped"] += 1
            continue
        old = customer_by_code.get(code)
        planned_action = "更新" if old else "新規"
        ledger_prior = 0
        if old:
            _safe_existing(old, "CustomerId", "XW1-")
            fields = _fields(old)
            prior = int(fields.get("ImportVersion", 1))
            ledger_prior = max(0, prior - 1) if fields.get("RunId") == run_id else prior
            if fields.get("RunId") == run_id and int(fields.get("ImportVersion", 0)) >= 2:
                stats["skipped"] += 1
            elif fields.get("RunId") != run_id:
                if not _etag(old): raise SafeError("ETAG_REQUIRED")
                payload = {k: cust[k] for k in ("PostalCode", "Address", "Phone", "MobilePhone", "CustomerNotes") if cust.get(k)}
                payload.update({"ImportVersion": prior + 1, "RunId": run_id})
                status, _, _ = transport.patch("CustomersV1", old.get("id"), payload, _etag(old))
                if status not in (200, 204): raise SafeError("PATCH_FAILED")
                stats["customers_updated"] += 1
        else:
            payload = {k: cust[k] for k in ("CustomerId", "Title", "NameNormalized", "SalesRep", "Area", "DedupState", "RunId", "ImportVersion", "PostalCode", "Address", "Phone", "MobilePhone", "CustomerNotes") if cust.get(k) is not None}
            if _upsert(transport, "CustomersV1", "CustomerId", payload, lists["CustomersV1"], "XW1-") == "created": stats["customers_created"] += 1
        # Lookup IDs are SharePoint item IDs and are discovered after customer creation.
        customer = next((i for i in lists["CustomersV1"] if _fields(i).get("CustomerId") == code), None)
        if customer is None:
            customer = next((i for i in transport.list_all("CustomersV1") if _fields(i).get("CustomerId") == code), None)
        if not cust.get("Area"):
            stats["city_missing_review"] += 1
            _record_ledger(transport, lists, prior_ledger, ledger_key, cust, run_id, planned_action, customer, ledger_prior)
            continue
        prop = dict(detail["property"]); prop["PropertyId"] = opaque("PRW1-", code)
        prop["CustomerLookupId"] = int(customer["id"]); prop["CustomerCode"] = code; prop["City"] = cust["Area"]
        if _upsert(transport, "Properties", "PropertyId", prop, lists["Properties"], "PRW1-") == "created": stats["properties_created"] += 1
        property_item = next(i for i in lists["Properties"] if _fields(i).get("PropertyId") == prop["PropertyId"])
        for norm, info in detail["vendors"].items():
            vid = opaque("VN1-", norm)
            vendor = vendor_by_norm.get(norm)
            if vendor is None:
                corp = bool(re.search(r"(株式会社|有限会社|合同会社|㈱|㈲)", info["name"]))
                vtype = "法人" if corp else default_vendor_type
                if not vtype:
                    stats["vendor_type_review"] += 1; continue
                vp = {"Title": info["name"], "VendorId": vid, "VendorName": info["name"],
                      "VendorNameNormalized": norm, "VendorType": vtype, "Status": "有効",
                      "VendorRole": "協力業者", "MainTrades": "、".join(sorted(info["trades"]))}
                _upsert(transport, "Vendors", "VendorId", vp, lists["Vendors"], "VN1-")
                vendor = next(i for i in lists["Vendors"] if _fields(i).get("VendorId") == vid)
                vendor_by_norm[norm] = vendor; stats["vendors_created"] += 1
        for trade, norm in detail["assignments"]:
            vendor = vendor_by_norm.get(norm)
            if vendor is None: continue
            aid = opaque("SCW1-", prop["PropertyId"], trade, opaque("VN1-", norm))
            ap = {"Title": aid, "AssignmentId": aid, "PropertyLookupId": int(property_item["id"]),
                  "PropertyCode": prop["PropertyId"], "TradeCategory": TRADE_CAT[trade],
                  "TradeSubcategory": trade, "VendorLookupId": int(vendor["id"]),
                  "VendorCode": opaque("VN1-", norm), "CustomerCode": code, "RunId": run_id}
            if _upsert(transport, "SubcontractAssignments", "AssignmentId", ap, lists["SubcontractAssignments"], "SCW1-") == "created":
                stats["assignments_created"] += 1
        for category, fields in detail["equipment"].items():
            eid = opaque("EQW1-", prop["PropertyId"], category)
            ep = {"Title": eid, "EquipmentId": eid, "PropertyLookupId": int(property_item["id"]),
                  "PropertyCode": prop["PropertyId"], "CustomerCode": code, "EquipmentCategory": category,
                  "RunId": run_id}
            if fields.get("manufacturer"): ep["Manufacturer"] = fields["manufacturer"]
            if fields.get("spec"): ep["ModelSpec"] = fields["spec"]
            if _upsert(transport, "PropertyEquipment", "EquipmentId", ep, lists["PropertyEquipment"], "EQW1-") == "created": stats["equipment_created"] += 1
        _record_ledger(transport, lists, prior_ledger, ledger_key, cust, run_id, planned_action, customer,
                       ledger_prior)
    return stats


def _record_ledger(transport, lists, existing, lid, customer, run_id, action, target, prior):
    fields = {"Title": lid, "LedgerId": lid, "SourceRowKey": customer["SourceRowKey"],
              "SourceRunId": run_id, "TargetCustomerIdLookupId": int(target["id"]),
              "PlannedAction": action, "Action": "applied", "ExpectedPriorImportVersion": prior,
              "ExpectedNextImportVersion": prior + 1, "TargetImportVersion": prior + 1,
              "ImportedAt": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    if existing:
        _safe_existing(existing, "LedgerId", "CIL-")
        etag = _etag(existing)
        if not etag: raise SafeError("ETAG_REQUIRED")
        status, _, _ = transport.patch("CustomerImportLedger", existing["id"], fields, etag)
        if status not in (200, 204): raise SafeError("LEDGER_PATCH_FAILED")
    else:
        status, _, created = transport.create("CustomerImportLedger", fields)
        if status not in (200, 201, 409): raise SafeError("LEDGER_CREATE_FAILED")
        if status != 409:
            if not any(_fields(i).get("LedgerId") == lid for i in lists["CustomerImportLedger"]):
                lists["CustomerImportLedger"].append(created or {"id": str(len(lists["CustomerImportLedger"])+1), "fields": fields})


def make_snapshot(transport):
    lists = {name: transport.list_all(name) for name in LISTS}
    # Validate pre-existing virtual rows and lookup references before any apply.
    customers = lists["CustomersV1"]
    customer_item_ids = {str(i.get("id")) for i in customers}
    property_item_ids = {str(i.get("id")) for i in lists["Properties"]}
    vendor_item_ids = {str(i.get("id")) for i in lists["Vendors"]}
    customer_codes = {str(_fields(i).get("CustomerId")) for i in customers}
    property_codes = {str(_fields(i).get("PropertyId")) for i in lists["Properties"]}
    if not {"C%04d" % n for n in range(1001, 1031)}.issubset(customer_codes):
        raise SafeError("BASELINE_CUSTOMERS_MISSING")
    if not {"B%04d" % n for n in range(1, 31)}.issubset(property_codes):
        raise SafeError("BASELINE_PROPERTIES_MISSING")
    lookups = (("Properties", "CustomerLookupId", customer_item_ids),
               ("WorkHistory", "CustomerLookupId", customer_item_ids),
               ("WorkHistory", "PropertyLookupId", property_item_ids),
               ("SubcontractAssignments", "PropertyLookupId", property_item_ids),
               ("SubcontractAssignments", "VendorLookupId", vendor_item_ids),
               ("PropertyEquipment", "PropertyLookupId", property_item_ids),
               ("CustomerImportLedger", "TargetCustomerIdLookupId", customer_item_ids))
    for name, key, valid_ids in lookups:
        for item in lists[name]:
            val = _fields(item).get(key)
            if val is None or str(val) not in valid_ids: raise SafeError("LOOKUP_HEALTH_FAILED")
    return {"format": "enriched-backup-v1", "lists": lists, "existing_temporary_ids":
            sum(any(str(_fields(i).get(k, "")).startswith(p) for k, p in (("CustomerId", "C"), ("PropertyId", "B"))) for i in customers),
            "lookup_healthy": True}


class EnrichedTransport(UrllibGraphTransport):
    """Reuse the hardened transport while extending its explicit GUID allowlist."""
    def __init__(self, token, site_id, list_ids):
        base_names = ("CustomersV1", "Properties", "WorkHistory", "CustomerImportLedger")
        super().__init__(token, site_id, {k: list_ids[k] for k in base_names})
        if set(list_ids) != set(LISTS) or any(not GUID.fullmatch(v) for v in list_ids.values()):
            raise SafeError("LIST_PIN_INVALID")
        self.list_ids.update(list_ids)


def render(report):
    """Validate and encode the strict PII-free public report shape."""
    report = _safe_public(report) if "plan_rows" in report else report
    allowed_keys = {"status", "run_id_sha256", "input_sha256", "customers", "quarantined",
                    "properties_city_missing_review", "customer_keys", "property_keys",
                    "vendors", "assignments", "equipment", "vendor_type_review",
                    "vendor_keys", "assignment_keys", "equipment_keys"}
    if set(report) != allowed_keys:
        raise SafeError("OUTPUT_GUARD")
    if any(not isinstance(report[k], int) or report[k] < 0 for k in
           ("customers", "quarantined", "properties_city_missing_review", "vendors", "assignments", "equipment", "vendor_type_review")):
        raise SafeError("OUTPUT_GUARD")
    if not all(isinstance(report.get(k), str) and re.fullmatch(r"[0-9a-f]{64}", report[k]) for k in ("run_id_sha256", "input_sha256")):
        raise SafeError("OUTPUT_GUARD")
    if report.get("status") != "planned": raise SafeError("OUTPUT_GUARD")
    for group in ("customer_keys", "property_keys", "vendor_keys", "assignment_keys", "equipment_keys"):
        if any(not isinstance(v, str) or not re.fullmatch(r"(?:XW1|PRW1|VN1|SCW1|EQW1|CIL)-[0-9A-F]{20,32}", v) for v in report.get(group, [])):
            raise SafeError("OUTPUT_GUARD")
    return json.dumps(report, ensure_ascii=False, sort_keys=True)


def main(argv=None, transport_factory=EnrichedTransport):
    class QuietParser(argparse.ArgumentParser):
        def error(self, message): raise SafeError("ARGUMENT_INVALID")
    ap = QuietParser(description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)
    for command in ("plan", "backup", "apply"):
        p = sub.add_parser(command)
        p.add_argument("--execute", action="store_true")
        p.add_argument("--pin"); p.add_argument("--pin-sha256"); p.add_argument("--approval")
        p.add_argument("--backup-file"); p.add_argument("--backup-sha256")
        p.add_argument("--customers-list-id"); p.add_argument("--properties-list-id")
        p.add_argument("--history-list-id"); p.add_argument("--ledger-list-id")
        p.add_argument("--vendors-list-id"); p.add_argument("--assignments-list-id"); p.add_argument("--equipment-list-id")
        if command in ("plan", "apply"):
            p.add_argument("--workbook", type=Path); p.add_argument("--run-id"); p.add_argument("--limit", type=int)
            p.add_argument("--default-vendor-type", choices=("法人", "個人事業主"))
        if command == "apply": p.add_argument("--input-sha256")
    try:
        args = ap.parse_args(argv)
        if args.command == "plan":
            if not args.workbook or not args.run_id or (args.limit is not None and args.limit < 1):
                raise SafeError("LIMIT_INVALID")
            sys.stdout.write(render(build_plan(args.workbook, args.run_id, args.limit, args.default_vendor_type)) + "\n")
            return 0
        if not args.execute: raise SafeError("EXECUTE_REQUIRED")
        if args.command == "apply" and (not args.workbook or not args.run_id or (args.limit is not None and args.limit < 1)):
            raise SafeError("ARGUMENT_INVALID")
        lock, pin = execute_gate(args)
        ids = {"CustomersV1": args.customers_list_id, "Properties": args.properties_list_id,
               "WorkHistory": args.history_list_id, "CustomerImportLedger": args.ledger_list_id,
               "Vendors": args.vendors_list_id, "SubcontractAssignments": args.assignments_list_id,
               "PropertyEquipment": args.equipment_list_id}
        if any(not isinstance(v, str) or not GUID.fullmatch(v) for v in ids.values()): raise SafeError("LIST_PIN_INVALID")
        parsed_site = __import__("urllib.parse", fromlist=["urlsplit"]).urlsplit(pin["url"])
        site_id = "%s,%s,%s" % (parsed_site.hostname, pin["site_guid"], pin["web_guid"])
        with lock:
            transport = transport_factory(os.environ["CRM_GRAPH_TOKEN"], site_id, ids)
            try:
                transport.verify_site_and_lists(pin["url"])
                if args.command == "backup":
                    if not args.backup_file: raise SafeError("BACKUP_REQUIRED")
                    snap = make_snapshot(transport)
                    snap["format"] = "customersv1-backup-v1"
                    snap["lookup_refs"] = {"Properties": [], "WorkHistory": []}
                    sha = write_snapshot(args.backup_file, snap, require_private=True)
                    output = {"status": "backup_written", "sha256": sha, "customers": len(snap["lists"]["CustomersV1"]),
                              "properties": len(snap["lists"]["Properties"]), "work_history": len(snap["lists"]["WorkHistory"]),
                              "lookup_healthy": True}
                    sys.stdout.write(json.dumps(output, sort_keys=True) + "\n"); return 0
                if not args.backup_file or not args.backup_sha256: raise SafeError("BACKUP_REQUIRED")
                snap = validate_backup(args.backup_file, args.backup_sha256)
                if args.command == "apply":
                    plan = build_plan(args.workbook, args.run_id, default_vendor_type=args.default_vendor_type)
                    if not args.input_sha256 or plan["input_sha256"] != args.input_sha256.lower(): raise SafeError("INPUT_FINGERPRINT_MISMATCH")
                    stats = apply_plan(transport, plan, args.run_id, args.default_vendor_type, args.limit)
                    public = {"status": "completed", "input_sha256": plan["input_sha256"],
                              "run_id_sha256": digest(args.run_id.encode()), **stats}
                    sys.stdout.write(json.dumps(public, sort_keys=True) + "\n"); return 0
            finally:
                if hasattr(transport, "disconnect"): transport.disconnect()
    except SafeError as exc:
        sys.stdout.write(json.dumps({"status": "failed_closed", "error_codes": [str(exc)]}) + "\n")
        return 2
    except Exception:
        sys.stdout.write('{"status":"failed_closed","error_codes":["INPUT_INVALID"]}\n')
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
