"""Offline planning primitives for guarded enriched customer imports.

Execution is deliberately unavailable unless all operator gates are satisfied;
this module never opens a network connection from its planner.
"""
import argparse
import datetime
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
    UrllibGraphTransport, execute_gate, ledger_id, check_run_id, check_ledger_fields, _exclusive_open, _schema_columns)

LISTS = ("CustomersV1", "Properties", "WorkHistory", "CustomerImportLedger", "Vendors", "SubcontractAssignments", "PropertyEquipment")
TRADE_CAT = enriched.TRADE_CAT
GUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
CORPORATE = re.compile(r"(株式会社|有限会社|合同会社|合名会社|合資会社|\(株\)|\(有\)|㈱|㈲)")


def format_residence_title(customer_name):
    s = " ".join(unicodedata.normalize("NFKC", customer_name or "").split())
    if not s:
        return ""
    if s.endswith("様邸"):
        result = s
    elif s.endswith("様"):
        result = s + "邸"
    else:
        result = s + "様邸"
    return result if len(result) <= 255 else result[:253] + "様邸"


def format_assignment_title(residence_title, trade_subcategory, vendor_name):
    return f"{residence_title} / {trade_subcategory} / {vendor_name}"[:255]


def format_equipment_title(residence_title, equipment_category):
    return f"{residence_title} / {equipment_category}"[:255]


def _next_seq(items, field, prefix, default_start):
    pattern = re.compile(rf"^{re.escape(prefix)}([0-9]+)$")
    numbers = [int(m.group(1)) for item in items
               if isinstance((v := _fields(item).get(field)), str)
               and (m := pattern.fullmatch(v))]
    return max(numbers) + 1 if numbers else default_start


def _business_id(prefix, number):
    return f"{prefix}{number:04d}"


def _vendor_type(name):
    return "法人" if CORPORATE.search(unicodedata.normalize("NFKC", name)) else None


def _valid_item_id(item):
    value = item.get("id") if isinstance(item, dict) else None
    if isinstance(value, bool) or not str(value or "").isdigit() or int(value) <= 0:
        raise SafeError("ITEM_ID_INVALID")
    return int(value)


def _require_etag(item):
    value = _etag(item)
    if not isinstance(value, str) or not value.strip(): raise SafeError("ETAG_REQUIRED")
    return value


def _validate_payload(list_name, payload, partial=False):
    if list_name == "CustomerImportLedger":
        check_ledger_fields(payload)
    schema = _schema_columns(list_name)
    for name, value in payload.items():
        is_lookup_key = name.endswith("LookupId")
        field = name[:-8] if is_lookup_key else name
        spec = schema.get(field)
        if field == "Title":
            if is_lookup_key: raise SafeError("PAYLOAD_TYPE_INVALID")
            if not isinstance(value, str) or not value or len(value) > 255: raise SafeError("PAYLOAD_TYPE_INVALID")
            continue
        if spec is None: raise SafeError("PAYLOAD_COLUMN_INVALID")
        typ = spec["type"]
        if typ == "Lookup":
            if not is_lookup_key: raise SafeError("PAYLOAD_TYPE_INVALID")
            if not isinstance(value, int) or isinstance(value, bool) or value <= 0: raise SafeError("PAYLOAD_TYPE_INVALID")
        elif is_lookup_key:
            raise SafeError("PAYLOAD_TYPE_INVALID")
        elif typ == "Choice":
            if value not in spec.get("choices", []): raise SafeError("PAYLOAD_CHOICE_INVALID")
        elif typ in ("Text", "Note"):
            if not isinstance(value, str): raise SafeError("PAYLOAD_TYPE_INVALID")
            if spec.get("maxLength") and len(value) > spec["maxLength"]: raise SafeError("PAYLOAD_TYPE_INVALID")
        elif typ == "Number":
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value): raise SafeError("PAYLOAD_TYPE_INVALID")
    canonical = {name[:-8] if name.endswith("LookupId") else name for name in payload}
    if not partial:
        if not isinstance(payload.get("Title"), str): raise SafeError("PAYLOAD_REQUIRED_MISSING")
        for name, spec in schema.items():
            if spec.get("required") and name not in canonical and name != "Title":
                raise SafeError("PAYLOAD_REQUIRED_MISSING")


def _contact(rec, raw, logical):
    result = dict(rec)
    # enriched._headers() is indexed by source column; invert it once here.
    logical_indices = {value: index for index, value in logical.items() if value}
    for source, target in (("postal", "PostalCode"), ("address", "Address"),
                           ("phone", "Phone"), ("mobile", "MobilePhone"), ("notes", "CustomerNotes")):
        idx = logical_indices.get(source)
        if idx is not None and raw.get(idx, "").strip():
            value = unicodedata.normalize("NFKC", raw[idx]).strip()
            if source == "postal":
                digits = "".join(c for c in value if c.isdigit())
                if len(digits) != 7: raise SafeError("POSTAL_CODE_REVIEW")
                value = digits[:3] + "-" + digits[3:]
            result[target] = value
    return result


def _vendor_status(name, default_vendor_type, vendor_policy=None):
    return _vendor_type(name) or ("未確認" if vendor_policy == "unconfirmed" else default_vendor_type)


def _validate_vendor_type_options(default_vendor_type=None, vendor_policy=None):
    """Reject unsupported or mutually exclusive vendor classification options."""
    if default_vendor_type not in (None, "法人", "個人事業主"):
        raise SafeError("VENDOR_TYPE_INVALID")
    if vendor_policy not in (None, "unconfirmed"):
        raise SafeError("VENDOR_POLICY_INVALID")
    if default_vendor_type is not None and vendor_policy == "unconfirmed":
        raise SafeError("VENDOR_TYPE_POLICY_CONFLICT")


def _keys_for_detail(detail, default_vendor_type=None):
    customer = detail["customer"]["CustomerId"]
    if not detail["customer"].get("Area"):
        return set(), set(), set(), set()
    pcode = detail["property"]["PropertyId"]
    eligible = {norm: info["VendorId"] for norm, info in detail["vendors"].items() if info["VendorId"]}
    return ({pcode}, set(eligible.values()),
            {next(a["AssignmentId"] for a in detail["assignment_rows"] if a["TradeSubcategory"] == trade and a["VendorCode"] == eligible[norm])
             for trade, norm in detail["assignments"] if norm in eligible},
            {detail["equipment_rows"][cat]["EquipmentId"] for cat in detail["equipment"]})


def build_plan(workbook, run_id, limit=None, default_vendor_type=None, existing_lists=None, vendor_policy=None):
    """Build an offline, aggregate-only staging plan from the 78-column workbook."""
    check_run_id(run_id)
    _validate_vendor_type_options(default_vendor_type, vendor_policy)
    rows = xw._read_rows(workbook)
    cols = xw._headers(rows)
    enriched_cols = enriched._headers(rows)
    converted = []
    quarantined = 0
    for rownum, raw in rows:
        if rownum <= 3 or not any(v.strip() for v in raw.values()):
            continue
        rec = xw._convert_row(raw, cols)
        converted.append((rec, raw))
    name_counts = {}
    for rec, _ in converted:
        name_counts[rec["NameNormalized"]] = name_counts.get(rec["NameNormalized"], 0) + 1
    existing_records = []
    for rec, raw in converted:
        name = rec.get("Title", "")
        address_idx = cols.get("住所")
        address = raw.get(address_idx, "") if address_idx is not None else ""
        if (not name or name_counts[rec["NameNormalized"]] > 1 or (address and not rec.get("Area"))
                or "法人候補" in (rec.get("CustomerType") or "")):
            quarantined += 1
            continue
        try:
            rec = _contact(rec, raw, enriched_cols)
        except SafeError:
            quarantined += 1
            continue
        rec["RunId"] = run_id
        rec["ImportVersion"] = 1
        rec["DedupState"] = "通常"
        existing_records.append((rec, raw, enriched_cols))
    # Sequence allocation is based on the backup snapshot supplied by plan/apply.
    existing_lists = existing_lists or {name: [] for name in LISTS}
    for name in LISTS:
        existing_lists.setdefault(name, [])
    customer_by_item = {str(i.get("id")): i for i in existing_lists["CustomersV1"]}
    ledger_by_source = {}
    applied_for_run = {f.get("SourceRowKey") for item in existing_lists["CustomerImportLedger"]
                       if (f := _fields(item)).get("SourceRunId") == run_id and f.get("Action") == "applied"}
    existing_records = [(rec, raw, hdr) for rec, raw, hdr in existing_records if rec["SourceRowKey"] not in applied_for_run]
    selected = existing_records[:limit] if limit is not None else existing_records
    selected_source_keys = {rec["SourceRowKey"] for rec, _, _ in selected}
    for item in existing_lists["CustomerImportLedger"]:
        fields = _fields(item)
        if fields.get("SourceRowKey") in selected_source_keys and fields.get("Action") == "failed":
            raise SafeError("LEDGER_FAILED_UNRESOLVED")
        if fields.get("SourceRowKey") in selected_source_keys and fields.get("Action") in ("pending", "conflict", "stale"):
            raise SafeError("LEDGER_PENDING_UNRESOLVED")
        if fields.get("Action") == "applied" and isinstance(fields.get("SourceRowKey"), str):
            target = customer_by_item.get(str(fields.get("TargetCustomerIdLookupId")))
            if not target:
                raise SafeError("LEDGER_TARGET_CONFLICT")
            if fields.get("SourceRowKey") in selected_source_keys and not _fields(target).get("RunId"):
                raise SafeError("PROTECTED_EXISTING_RECORD")
            target_code = _fields(target).get("CustomerId")
            previous_code = ledger_by_source.get(fields["SourceRowKey"])
            if previous_code is not None and previous_code != target_code:
                raise SafeError("LEDGER_TARGET_CONFLICT")
            ledger_by_source[fields["SourceRowKey"]] = target_code
    bseq = _next_seq(existing_lists["Properties"], "PropertyId", "B", 1)
    vseq = _next_seq(existing_lists["Vendors"], "VendorId", "V", 1)
    aseq = _next_seq(existing_lists["SubcontractAssignments"], "AssignmentId", "SA-", 1)
    eseq = _next_seq(existing_lists["PropertyEquipment"], "EquipmentId", "EQ-", 1)
    customers = []
    details = []
    existing_vendors = _unique_by(existing_lists["Vendors"], "VendorNameNormalized")
    planned_vendor_ids = {}
    next_customer_seq = _next_seq(existing_lists["CustomersV1"], "CustomerId", "C", 1001)
    for rec, raw, hdr in selected:
        source_key = rec["SourceRowKey"]
        rec["CustomerId"] = ledger_by_source.get(source_key) or _business_id("C", next_customer_seq)
        if source_key not in ledger_by_source: next_customer_seq += 1
        customers.append(rec["CustomerId"])
    target_codes = set(customers)
    existing_properties = {key[0]: item for key, item in _unique_composite(
        [item for item in existing_lists["Properties"] if _fields(item).get("CustomerCode") in target_codes], ("CustomerCode",)).items()}
    target_property_codes = {(_fields(existing_properties.get(code) or {}).get("PropertyId") or "") for code in target_codes}
    existing_assignments = _unique_composite([item for item in existing_lists["SubcontractAssignments"] if _fields(item).get("PropertyCode") in target_property_codes], ("PropertyCode", "TradeSubcategory", "VendorCode"))
    existing_equipment = _unique_composite([item for item in existing_lists["PropertyEquipment"] if _fields(item).get("PropertyCode") in target_property_codes], ("PropertyCode", "EquipmentCategory"))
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
                pair = (trade, norm)
                if pair not in assignments:
                    assignments.append(pair)
        equipment = {}
        for i, value in raw.items():
            label = hdr.get(i, "")
            if label.startswith("equipment:") and value.strip():
                _, category, kind = label.split(":")
                equipment.setdefault(category, {})[kind] = unicodedata.normalize("NFKC", value).strip()
        prior_property = existing_properties.get(rec["CustomerId"])
        if prior_property and not _fields(prior_property).get("RunId"):
            raise SafeError("PROTECTED_EXISTING_RECORD")
        if not rec.get("Area"):
            pcode = ""
        else:
            pcode = _fields(prior_property).get("PropertyId") if prior_property else _business_id("B", bseq)
            if not prior_property: bseq += 1
        prop = {"Title": format_residence_title(rec.get("Title", "")), "PropertyId": pcode, "City": rec.get("Area"),
                "CustomerCode": rec["CustomerId"], "RunId": run_id}
        raw_address = values.get("address", "")
        for key, source in (("PostalCode", "postal"),
             ("EntranceDirection", "entrance"), ("ConstructionMethod", "method"),
             ("InsuranceInfo", "insurance"), ("PropertyNotes", "property_notes")):
            if key == "PostalCode":
                if rec.get("PostalCode"): prop[key] = rec["PostalCode"]
            elif values.get(source): prop[key] = values[source]
        prop["StreetAddress"] = raw_address
        for field, key in (("TotalFloorAreaTsubo", "area"), ("UaValue", "ua"), ("QValue", "q"),
                           ("AcConversionValue", "ac"), ("SrUnitCount", "sr")):
            number = enriched._number(values.get(key, ""))
            if number is not None: prop[field] = number
        for norm, info in vendors.items():
            prior_vendor = existing_vendors.get(norm)
            if not rec.get("Area") or (not prior_vendor and not _vendor_status(info["name"], default_vendor_type, vendor_policy)):
                info["VendorId"] = ""
                continue
            if prior_vendor:
                info["VendorId"] = _fields(prior_vendor).get("VendorId")
            elif norm in planned_vendor_ids:
                info["VendorId"] = planned_vendor_ids[norm]
            else:
                info["VendorId"] = _business_id("V", vseq)
                planned_vendor_ids[norm] = info["VendorId"]
                vseq += 1
        assignment_rows = []
        for trade, norm in (assignments if rec.get("Area") else ()):
            if norm not in vendors: continue
            if not vendors[norm]["VendorId"]: continue
            vcode = vendors[norm]["VendorId"]
            prior = existing_assignments.get((pcode, trade, vcode))
            aid = _fields(prior).get("AssignmentId") if prior else _business_id("SA-", aseq)
            if not prior: aseq += 1
            assignment_rows.append({"AssignmentId": aid, "PropertyCode": pcode, "TradeSubcategory": trade,
                                    "VendorCode": vcode, "Title": format_assignment_title(prop["Title"], trade, vendors[norm]["name"])})
        equipment_rows = {}
        for category in (equipment if rec.get("Area") else ()):
            prior = existing_equipment.get((pcode, category))
            eid = _fields(prior).get("EquipmentId") if prior else _business_id("EQ-", eseq)
            if not prior: eseq += 1
            equipment_rows[category] = {"EquipmentId": eid, "Title": format_equipment_title(prop["Title"], category)}
        details.append({"customer": rec, "property": prop, "vendors": vendors,
                        "assignments": assignments, "equipment": equipment,
                        "assignment_rows": assignment_rows, "equipment_rows": equipment_rows})
    key_sets = [_keys_for_detail(d, default_vendor_type) for d in details]
    property_keys = set().union(*(k[0] for k in key_sets)) if key_sets else set()
    vendor_keys = set().union(*(k[1] for k in key_sets)) if key_sets else set()
    assignment_keys = set().union(*(k[2] for k in key_sets)) if key_sets else set()
    equipment_keys = set().union(*(k[3] for k in key_sets)) if key_sets else set()
    unresolved_vendors = {norm for d in details if d["customer"].get("Area")
                          for norm, info in d["vendors"].items() if not info["VendorId"]}
    for detail in details:
        cust = detail["customer"]
        customer_payload = {k: cust[k] for k in ("CustomerId", "Title", "NameNormalized", "SalesRep", "Area", "DedupState", "RunId", "ImportVersion", "PostalCode", "Address", "Phone", "MobilePhone", "CustomerNotes") if cust.get(k) is not None}
        _validate_payload("CustomersV1", customer_payload)
        if cust.get("Area"):
            prop = dict(detail["property"]); prop.update({"CustomerLookupId": 1, "CustomerCode": cust["CustomerId"], "City": cust["Area"]})
            _validate_payload("Properties", prop)
            pcode = detail["property"]["PropertyId"]
            for norm, info in detail["vendors"].items():
                if existing_vendors.get(norm):
                    continue
                vtype = _vendor_status(info["name"], default_vendor_type, vendor_policy)
                if not vtype: continue
                vcode = info["VendorId"]
                _validate_payload("Vendors", {"Title": info["name"], "VendorId": vcode, "VendorName": info["name"],
                    "VendorNameNormalized": norm, "VendorType": vtype, "Status": "有効", "VendorRole": "協力業者",
                    "MainTrades": "、".join(sorted(info["trades"]))})
            for trade, norm in detail["assignments"]:
                if not detail["vendors"][norm]["VendorId"]: continue
                vcode = detail["vendors"][norm]["VendorId"]
                assignment_row = next(a for a in detail["assignment_rows"] if a["TradeSubcategory"] == trade and a["VendorCode"] == vcode)
                aid = assignment_row["AssignmentId"]
                _validate_payload("SubcontractAssignments", {"Title": assignment_row["Title"], "AssignmentId": aid, "PropertyLookupId": 1,
                    "PropertyCode": pcode, "TradeCategory": TRADE_CAT[trade], "TradeSubcategory": trade,
                    "VendorLookupId": 1, "VendorCode": vcode, "CustomerCode": cust["CustomerId"], "RunId": run_id})
            for category, equipment in detail["equipment"].items():
                eid = detail["equipment_rows"][category]["EquipmentId"]
                ep = {"Title": detail["equipment_rows"][category]["Title"], "EquipmentId": eid, "PropertyLookupId": 1, "PropertyCode": pcode,
                      "CustomerCode": cust["CustomerId"], "EquipmentCategory": category, "RunId": run_id}
                if equipment.get("manufacturer"): ep["Manufacturer"] = equipment["manufacturer"]
                if equipment.get("spec"): ep["ModelSpec"] = equipment["spec"]
                _validate_payload("PropertyEquipment", ep)
    return {"status": "planned", "run_id_sha256": digest(run_id.encode()),
            "input_sha256": digest(Path(workbook).read_bytes()), "customers": len(selected),
            "quarantined": quarantined, "properties_city_missing_review": sum(not bool(d["customer"].get("Area")) for d in details),
            "customer_keys": customers, "property_keys": sorted(property_keys),
            "vendors": len(vendor_keys), "assignments": len(assignment_keys), "equipment": len(equipment_keys),
            "vendor_type_review": len(unresolved_vendors), "vendor_keys": sorted(vendor_keys),
            "assignment_keys": sorted(assignment_keys), "equipment_keys": sorted(equipment_keys), "plan_rows": details}


def _safe_public(report):
    public = {k: v for k, v in report.items() if k != "plan_rows"}
    # Public JSON includes business IDs only; all raw fields remain internal.
    public["vendor_keys"] = report.get("vendor_keys", [])
    public["assignment_keys"] = report.get("assignment_keys", [])
    public["equipment_keys"] = report.get("equipment_keys", [])
    return public


def _safe_existing(item, key_field, prefix):
    value = _fields(item).get(key_field)
    if not isinstance(value, str) or not value.startswith(prefix):
        raise SafeError("PROTECTED_RECORD")


def _upsert(transport, list_name, key_field, payload, existing):
    patterns = {"CustomerId": r"C[0-9]{4,}", "PropertyId": r"B[0-9]{4,}",
                "VendorId": r"V[0-9]{4,}", "AssignmentId": r"SA-[0-9]{4,}",
                "EquipmentId": r"EQ-[0-9]{4,}"}
    if (not isinstance(payload, dict) or not isinstance(payload.get(key_field), str)
            or key_field not in patterns or not re.fullmatch(patterns[key_field], payload[key_field])):
        raise SafeError("KEY_PREFIX_INVALID")
    _validate_payload(list_name, payload)
    match = next((i for i in existing if _fields(i).get(key_field) == payload[key_field]), None)
    if match:
        if list_name == "CustomersV1": raise SafeError("PROTECTED_EXISTING_RECORD")
        fields = _fields(match)
        identities = {
            "PropertyId": ("CustomerCode",),
            "VendorId": ("VendorNameNormalized",),
            "AssignmentId": ("PropertyCode", "TradeSubcategory", "VendorCode"),
            "EquipmentId": ("PropertyCode", "EquipmentCategory"),
        }
        if key_field in identities and any(fields.get(k) != payload.get(k) for k in identities[key_field]):
            raise SafeError("PROTECTED_EXISTING_RECORD")
        _valid_item_id(match)
        return "skipped", match
    status, _, item = transport.create(list_name, payload)
    if status == 409:
        if list_name == "CustomersV1":
            # A business ID conflict cannot prove that this row belongs to the source key.
            raise SafeError("CREATE_CONFLICT_UNRESOLVED")
        fresh = transport.list_all(list_name)
        match = next((i for i in fresh if _fields(i).get(key_field) == payload[key_field]), None)
        if not match: raise SafeError("CREATE_CONFLICT_UNRESOLVED")
        fields = _fields(match)
        identities = {"PropertyId": ("CustomerCode",), "VendorId": ("VendorNameNormalized",),
                      "AssignmentId": ("PropertyCode", "TradeSubcategory", "VendorCode"),
                      "EquipmentId": ("PropertyCode", "EquipmentCategory")}
        if key_field in identities and any(fields.get(k) != payload.get(k) for k in identities[key_field]):
            raise SafeError("PROTECTED_EXISTING_RECORD")
        _valid_item_id(match)
        existing[:] = fresh
        return "skipped", match
    if status not in (200, 201): raise SafeError("CREATE_FAILED")
    if not isinstance(item, dict) or _fields(item).get(key_field) != payload[key_field] or not item.get("id"):
        fresh = transport.list_all(list_name)
        item = next((i for i in fresh if _fields(i).get(key_field) == payload[key_field]), None)
        if item is None: raise SafeError("CREATE_UNCONFIRMED")
    _valid_item_id(item)
    if not any(_fields(i).get(key_field) == payload[key_field] for i in existing): existing.append(item)
    return "created", item


def _version(fields):
    value = fields.get("ImportVersion")
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise SafeError("CUSTOMER_VERSION_INVALID")
    if isinstance(value, float) and (not math.isfinite(value) or not value.is_integer()):
        raise SafeError("CUSTOMER_VERSION_INVALID")
    if isinstance(value, str) and not value.isdigit(): raise SafeError("CUSTOMER_VERSION_INVALID")
    version = int(value)
    if version < 1: raise SafeError("CUSTOMER_VERSION_INVALID")
    return version


def _unique_by(items, field):
    out = {}
    for item in items:
        key = _fields(item).get(field)
        if not isinstance(key, str) or not key or key in out: raise SafeError("DUPLICATE_KEY")
        out[key] = item
    return out


def _unique_composite(items, fields):
    out = {}
    for item in items:
        values = tuple(_fields(item).get(name) for name in fields)
        if any(value is None or value == "" for value in values):
            continue
        if values in out:
            raise SafeError("DUPLICATE_KEY")
        out[values] = item
    return out


def _ledger_begin(transport, ledger, lid, customer, target, action, prior, next_version, run_id):
    existing = ledger.get(lid)
    if existing:
        _safe_existing(existing, "LedgerId", "CIL-"); _valid_item_id(existing)
        f = _fields(existing)
        target_lookup = f.get("TargetCustomerIdLookupId")
        if str(target_lookup) != str(_valid_item_id(target)): raise SafeError("LEDGER_TARGET_CONFLICT")
        status = f.get("Action")
        if status == "applied": return existing, True
        if status in ("pending", "conflict", "stale"): raise SafeError("LEDGER_PENDING_UNRESOLVED")
        if status != "failed": raise SafeError("LEDGER_CONFLICT")
        etag = _require_etag(existing)
        payload = {"Action": "pending", "PlannedAction": action,
                   "ExpectedPriorImportVersion": prior, "ExpectedNextImportVersion": next_version}
        _validate_payload("CustomerImportLedger", {"Title": lid, "LedgerId": lid, "SourceRowKey": customer["SourceRowKey"],
             "SourceRunId": run_id, "TargetCustomerIdLookupId": _valid_item_id(target), **payload})
        check_ledger_fields(payload)
        code, _, _ = transport.patch("CustomerImportLedger", existing["id"], payload, etag)
        if code not in (200, 204): raise SafeError("LEDGER_PATCH_FAILED")
        return _refetch(transport, "CustomerImportLedger", "LedgerId", lid), False
    payload = {"Title": lid, "LedgerId": lid, "SourceRowKey": customer["SourceRowKey"],
               "SourceRunId": run_id, "TargetCustomerIdLookupId": _valid_item_id(target),
               "PlannedAction": action, "Action": "pending", "ExpectedPriorImportVersion": prior,
               "ExpectedNextImportVersion": next_version}
    _validate_payload("CustomerImportLedger", payload)
    check_ledger_fields(payload)
    code, _, item = transport.create("CustomerImportLedger", payload)
    if code == 409:
        item = _refetch(transport, "CustomerImportLedger", "LedgerId", lid)
        if _fields(item).get("Action") != "pending" or str(_fields(item).get("TargetCustomerIdLookupId")) != str(_valid_item_id(target)):
            raise SafeError("LEDGER_TARGET_CONFLICT")
        raise SafeError("LEDGER_PENDING_UNRESOLVED")
    if code not in (200, 201): raise SafeError("LEDGER_CREATE_FAILED")
    if not isinstance(item, dict) or not item.get("id") or _fields(item).get("LedgerId") != lid:
        item = _refetch(transport, "CustomerImportLedger", "LedgerId", lid)
    _valid_item_id(item)
    ledger[lid] = item
    return item, False


def _ledger_finish(transport, item, target, version):
    if str(_fields(item).get("TargetCustomerIdLookupId")) != str(_valid_item_id(target)):
        raise SafeError("LEDGER_TARGET_CONFLICT")
    _validate_payload("CustomerImportLedger", {"Title": _fields(item).get("Title"), "LedgerId": _fields(item).get("LedgerId"),
         "SourceRowKey": _fields(item).get("SourceRowKey"), "SourceRunId": _fields(item).get("SourceRunId"),
         "TargetCustomerIdLookupId": _valid_item_id(target), "Action": "applied", "TargetImportVersion": version})
    applied = {"Action": "applied", "TargetImportVersion": version}
    check_ledger_fields(applied)
    code, _, _ = transport.patch("CustomerImportLedger", item["id"], applied, _require_etag(item))
    if code not in (200, 204): raise SafeError("LEDGER_UPDATE_FAILED")


def _refetch(transport, list_name, key_field, key):
    fresh = transport.list_all(list_name)
    matches = [i for i in fresh if _fields(i).get(key_field) == key]
    if len(matches) != 1: raise SafeError("RECORD_RECONCILE_FAILED")
    _valid_item_id(matches[0])
    return matches[0]


def _check_plan_ledger_pairs(plan, run_id):
    seen = set()
    for detail in plan["plan_rows"]:
        key = detail["customer"].get("SourceRowKey")
        if not isinstance(key, str) or not key:
            raise SafeError("LEDGER_PAIR_INVALID")
        if (key, run_id) in seen:
            raise SafeError("LEDGER_PAIR_DUPLICATE")
        seen.add((key, run_id))


def _check_existing_ledger_pairs(ledger, plan, run_id):
    """Full-list (SourceRowKey, SourceRunId) uniqueness, and no foreign LedgerId already owning an incoming pair."""
    incoming = {}
    for detail in plan["plan_rows"]:
        key = detail["customer"]["SourceRowKey"]
        incoming[(key, run_id)] = ledger_id(key, run_id)
    seen = set()
    for entry in ledger:
        f = _fields(entry)
        pair = (f.get("SourceRowKey"), f.get("SourceRunId"))
        if not all(isinstance(x, str) and x for x in pair):
            continue  # legacy/partial rows cannot collide on a pair; other guards handle their fields
        if pair in seen:
            raise SafeError("LEDGER_PAIR_DUPLICATE")
        seen.add(pair)
        if pair in incoming and f.get("LedgerId") != incoming[pair]:
            raise SafeError("LEDGER_PAIR_DUPLICATE")


def apply_plan(transport, plan, run_id, default_vendor_type=None, limit=None, vendor_policy=None):
    check_run_id(run_id)
    _validate_vendor_type_options(default_vendor_type, vendor_policy)
    if limit is not None and (not isinstance(limit, int) or isinstance(limit, bool) or limit < 1): raise SafeError("LIMIT_INVALID")
    _check_plan_ledger_pairs(plan, run_id)  # before any transport I/O
    if vendor_policy == "unconfirmed":
        choices = getattr(transport, "vendor_type_choices", None)
        if not callable(choices) or "未確認" not in choices(): raise SafeError("VENDOR_TYPE_CHOICE_UNAVAILABLE")
    lists = {name: transport.list_all(name) for name in LISTS}
    _check_existing_ledger_pairs(lists["CustomerImportLedger"], plan, run_id)  # full-list pair check before any write
    customer_by_code = _unique_by(lists["CustomersV1"], "CustomerId")
    vendor_by_norm = _unique_by(lists["Vendors"], "VendorNameNormalized")
    ledger_by_id = _unique_by(lists["CustomerImportLedger"], "LedgerId")
    customer_by_item = {str(i.get("id")): i for i in lists["CustomersV1"]}
    source_targets = {}
    for entry in lists["CustomerImportLedger"]:
        f = _fields(entry)
        target_id = f.get("TargetCustomerIdLookupId")
        if f.get("Action") == "applied" and target_id is None:
            raise SafeError("LEDGER_TARGET_CONFLICT")
        if target_id is not None:
            if f.get("Action") == "applied" and isinstance(f.get("SourceRowKey"), str):
                target = customer_by_item.get(str(target_id))
                if not target:
                    raise SafeError("LEDGER_TARGET_CONFLICT")
                prior_target = source_targets.get(f["SourceRowKey"])
                if prior_target and str(prior_target.get("id")) != str(target.get("id")):
                    raise SafeError("LEDGER_TARGET_CONFLICT")
                source_targets[f["SourceRowKey"]] = target
    plan_source_keys = {detail["customer"]["SourceRowKey"] for detail in plan["plan_rows"]}
    if any(_fields(entry).get("SourceRowKey") in plan_source_keys and _fields(entry).get("Action") == "failed"
           for entry in lists["CustomerImportLedger"]):
        raise SafeError("LEDGER_FAILED_UNRESOLVED")
    if any(_fields(entry).get("SourceRowKey") in plan_source_keys
           and _fields(entry).get("Action") in ("pending", "conflict", "stale")
           for entry in lists["CustomerImportLedger"]):
        raise SafeError("LEDGER_PENDING_UNRESOLVED")
    baseline_protected_customer_ids = {_fields(i).get("CustomerId") for i in lists["CustomersV1"] if not _fields(i).get("RunId")}
    baseline_protected_property_ids = {
        _fields(i).get("PropertyId") for i in lists["Properties"] if not _fields(i).get("RunId")
    }
    planned_customer_codes = {detail["customer"]["CustomerId"] for detail in plan["plan_rows"]}
    scoped_properties = [item for item in lists["Properties"] if _fields(item).get("CustomerCode") in planned_customer_codes]
    _unique_composite(scoped_properties, ("CustomerCode",))
    planned_property_codes = {detail["property"]["PropertyId"] for detail in plan["plan_rows"] if detail["property"].get("PropertyId")}
    planned_property_codes.update(_fields(item).get("PropertyId") for item in scoped_properties)
    _unique_composite([item for item in lists["SubcontractAssignments"] if _fields(item).get("PropertyCode") in planned_property_codes],
                      ("PropertyCode", "TradeSubcategory", "VendorCode"))
    _unique_composite([item for item in lists["PropertyEquipment"] if _fields(item).get("PropertyCode") in planned_property_codes],
                      ("PropertyCode", "EquipmentCategory"))
    # Reject stale plans or sequence collisions before the first network write.
    cseq = _next_seq(lists["CustomersV1"], "CustomerId", "C", 1001)
    bseq = _next_seq(lists["Properties"], "PropertyId", "B", 1)
    vseq = _next_seq(lists["Vendors"], "VendorId", "V", 1)
    aseq = _next_seq(lists["SubcontractAssignments"], "AssignmentId", "SA-", 1)
    eseq = _next_seq(lists["PropertyEquipment"], "EquipmentId", "EQ-", 1)
    assigned_vendors = {}
    assigned_assignments = {}
    assigned_equipment = {}
    for detail in plan["plan_rows"]:
        cust = detail["customer"]
        current = source_targets.get(cust["SourceRowKey"])
        if current:
            if not _fields(current).get("RunId"):
                raise SafeError("PROTECTED_EXISTING_RECORD")
            if _fields(current).get("CustomerId") != cust["CustomerId"]:
                raise SafeError("PROTECTED_EXISTING_RECORD")
        else:
            if cust["CustomerId"] != _business_id("C", cseq):
                raise SafeError("PROTECTED_EXISTING_RECORD")
            cseq += 1
        collision = customer_by_code.get(_fields(current).get("CustomerId") if current else cust["CustomerId"])
        if collision and (current is None or str(collision.get("id")) != str(current.get("id"))):
            raise SafeError("PROTECTED_EXISTING_RECORD")
        if detail["customer"].get("Area"):
            pcode = detail["property"]["PropertyId"]
            property_for_customer = next((i for i in lists["Properties"] if _fields(i).get("CustomerCode") == ( _fields(current).get("CustomerId") if current else cust["CustomerId"])), None)
            if property_for_customer:
                if not _fields(property_for_customer).get("RunId"):
                    raise SafeError("PROTECTED_EXISTING_RECORD")
                if _fields(property_for_customer).get("PropertyId") != pcode:
                    raise SafeError("PROTECTED_EXISTING_RECORD")
            else:
                if pcode != _business_id("B", bseq):
                    raise SafeError("PROTECTED_EXISTING_RECORD")
                bseq += 1
            pitem = next((i for i in lists["Properties"] if _fields(i).get("PropertyId") == pcode), None)
            if pitem and _fields(pitem).get("CustomerCode") != cust["CustomerId"] and _fields(pitem).get("CustomerCode") != _fields(current or {}).get("CustomerId"):
                raise SafeError("PROTECTED_EXISTING_RECORD")
            for norm, info in detail["vendors"].items():
                prior_vendor = vendor_by_norm.get(norm)
                if not prior_vendor and not _vendor_status(info["name"], default_vendor_type, vendor_policy):
                    continue
                if prior_vendor:
                    if _fields(prior_vendor).get("VendorId") != info["VendorId"]:
                        raise SafeError("PROTECTED_EXISTING_RECORD")
                elif norm not in assigned_vendors:
                    if info["VendorId"] != _business_id("V", vseq):
                        raise SafeError("PROTECTED_EXISTING_RECORD")
                    assigned_vendors[norm] = info["VendorId"]
                    vseq += 1
                elif assigned_vendors[norm] != info["VendorId"]:
                    raise SafeError("PROTECTED_EXISTING_RECORD")
                vitem = next((i for i in lists["Vendors"] if _fields(i).get("VendorId") == info["VendorId"]), None)
                if vitem and _fields(vitem).get("VendorNameNormalized") != norm:
                    raise SafeError("PROTECTED_EXISTING_RECORD")
            for assignment in detail["assignment_rows"]:
                assignment_vendor = next(((norm, info) for norm, info in detail["vendors"].items()
                                          if info["VendorId"] == assignment["VendorCode"]), None)
                if assignment_vendor is None:
                    raise SafeError("PROTECTED_EXISTING_RECORD")
                norm, info = assignment_vendor
                if not vendor_by_norm.get(norm) and not _vendor_status(info["name"], default_vendor_type, vendor_policy):
                    continue
                natural = (assignment["PropertyCode"], assignment["TradeSubcategory"], assignment["VendorCode"])
                if natural not in assigned_assignments:
                    old_assignment = next((i for i in lists["SubcontractAssignments"] if tuple(_fields(i).get(k) for k in ("PropertyCode", "TradeSubcategory", "VendorCode")) == natural), None)
                    if old_assignment:
                        if _fields(old_assignment).get("AssignmentId") != assignment["AssignmentId"]:
                            raise SafeError("PROTECTED_EXISTING_RECORD")
                    else:
                        if assignment["AssignmentId"] != _business_id("SA-", aseq):
                            raise SafeError("PROTECTED_EXISTING_RECORD")
                        aseq += 1
                    assigned_assignments[natural] = assignment["AssignmentId"]
                elif assigned_assignments[natural] != assignment["AssignmentId"]:
                    raise SafeError("PROTECTED_EXISTING_RECORD")
                aitem = next((i for i in lists["SubcontractAssignments"] if _fields(i).get("AssignmentId") == assignment["AssignmentId"]), None)
                if aitem and any(_fields(aitem).get(k) != assignment.get(k) for k in ("PropertyCode", "TradeSubcategory", "VendorCode")):
                    raise SafeError("PROTECTED_EXISTING_RECORD")
            for category, equipment_row in detail["equipment_rows"].items():
                natural = (pcode, category)
                if natural not in assigned_equipment:
                    old_equipment = next((i for i in lists["PropertyEquipment"] if tuple(_fields(i).get(k) for k in ("PropertyCode", "EquipmentCategory")) == natural), None)
                    if old_equipment:
                        if _fields(old_equipment).get("EquipmentId") != equipment_row["EquipmentId"]:
                            raise SafeError("PROTECTED_EXISTING_RECORD")
                    else:
                        if equipment_row["EquipmentId"] != _business_id("EQ-", eseq):
                            raise SafeError("PROTECTED_EXISTING_RECORD")
                        eseq += 1
                    assigned_equipment[natural] = equipment_row["EquipmentId"]
                elif assigned_equipment[natural] != equipment_row["EquipmentId"]:
                    raise SafeError("PROTECTED_EXISTING_RECORD")
                eitem = next((i for i in lists["PropertyEquipment"] if _fields(i).get("EquipmentId") == equipment_row["EquipmentId"]), None)
                if eitem and (_fields(eitem).get("PropertyCode"), _fields(eitem).get("EquipmentCategory")) != (pcode, category):
                    raise SafeError("PROTECTED_EXISTING_RECORD")
    work = []
    for detail in plan["plan_rows"]:
        lid = ledger_id(detail["customer"]["SourceRowKey"], run_id)
        previous = ledger_by_id.get(lid)
        if previous and _fields(previous).get("Action") == "applied":
            _safe_existing(previous, "LedgerId", "CIL-")
            _valid_item_id(previous)
            target = source_targets.get(detail["customer"]["SourceRowKey"])
            if (target is None or str(_fields(previous).get("TargetCustomerIdLookupId"))
                    != str(_valid_item_id(target))):
                raise SafeError("LEDGER_TARGET_CONFLICT")
            continue
        work.append((detail, lid, previous))
    if limit is not None: work = work[:limit]
    stats = {"customers_created": 0, "customers_updated": 0, "properties_created": 0,
             "vendors_created": 0, "vendor_type_review": 0, "assignments_created": 0,
             "equipment_created": 0, "city_missing_review": 0, "skipped": len(plan["plan_rows"]) - len(work)}
    reviewed_vendors = set()
    for detail, lid, previous_ledger in work:
        cust = detail["customer"]
        old = source_targets.get(cust["SourceRowKey"])
        if old is not None:
            code = _fields(old).get("CustomerId")
            cust["CustomerId"] = code
        else:
            code = cust["CustomerId"]
            collision = customer_by_code.get(code)
            if collision:
                raise SafeError("PROTECTED_EXISTING_RECORD")
        if old:
            if code in baseline_protected_customer_ids:
                raise SafeError("PROTECTED_EXISTING_RECORD")
            _valid_item_id(old)
            old_fields = _fields(old); prior = _version(old_fields)
            action = "更新"
            contacts = {k: cust[k] for k in ("PostalCode", "Address", "Phone", "MobilePhone", "CustomerNotes") if cust.get(k)}
            changed = any(old_fields.get(k) != v for k, v in contacts.items())
            already_this_run = old_fields.get("RunId") == run_id and prior >= 2
            if already_this_run:
                action = "更新"
                next_version = prior
            elif changed:
                next_version = prior + 1
            else:
                action = "スキップ"; next_version = prior
            patch = None
            if changed and not already_this_run:
                patch = {**contacts, "ImportVersion": next_version, "RunId": run_id}
                _validate_payload("CustomersV1", patch, partial=True)
            ledger_item, applied = _ledger_begin(transport, ledger_by_id, lid, cust, old, action, prior, next_version, run_id)
            if applied:
                stats["skipped"] += 1; continue
            customer = old
            if patch is not None:
                code_status, _, _ = transport.patch("CustomersV1", old["id"], patch, _require_etag(old))
                if code_status != 204 and code_status != 200: raise SafeError("PATCH_FAILED")
                stats["customers_updated"] += 1
        else:
            action = "新規"; next_version = 1
            payload = {k: cust[k] for k in ("CustomerId", "Title", "NameNormalized", "SalesRep", "Area", "DedupState", "RunId", "ImportVersion", "PostalCode", "Address", "Phone", "MobilePhone", "CustomerNotes") if cust.get(k) is not None}
            status, customer = _upsert(transport, "CustomersV1", "CustomerId", payload, lists["CustomersV1"])
            if status == "created": stats["customers_created"] += 1
            customer_by_code[code] = customer
            ledger_item, applied = _ledger_begin(transport, ledger_by_id, lid, cust, customer, action, 0, 1, run_id)
            if applied: stats["skipped"] += 1; continue
        if not cust.get("Area"):
            stats["city_missing_review"] += 1
        else:
            prior_property = next((i for i in lists["Properties"] if _fields(i).get("CustomerCode") == code), None)
            if prior_property:
                prop_code = _fields(prior_property).get("PropertyId")
                if not _fields(prior_property).get("RunId"):
                    raise SafeError("PROTECTED_EXISTING_RECORD")
            else:
                prop_code = detail["property"]["PropertyId"]
                if prop_code in baseline_protected_property_ids:
                    raise SafeError("PROTECTED_EXISTING_RECORD")
            prop = dict(detail["property"]); prop.update({"Title": format_residence_title(cust.get("Title", "")), "PropertyId": prop_code,
                "CustomerLookupId": _valid_item_id(customer), "CustomerCode": code, "City": cust["Area"]})
            if prior_property:
                property_item = prior_property; prop_action = "skipped"
            else:
                prop_action, property_item = _upsert(transport, "Properties", "PropertyId", prop, lists["Properties"])
            if prop_action == "created": stats["properties_created"] += 1
            for norm, info in detail["vendors"].items():
                vendor = vendor_by_norm.get(norm)
                vtype = _vendor_status(info["name"], default_vendor_type, vendor_policy)
                if vendor:
                    _valid_item_id(vendor)
                elif not vtype:
                    reviewed_vendors.add(norm); continue
                else:
                    vcode = info["VendorId"]
                    vp = {"Title": info["name"], "VendorId": vcode, "VendorName": info["name"],
                          "VendorNameNormalized": norm, "VendorType": vtype, "Status": "有効",
                          "VendorRole": "協力業者", "MainTrades": "、".join(sorted(info["trades"]))}
                    vendor_action, vendor = _upsert(transport, "Vendors", "VendorId", vp, lists["Vendors"])
                    # _upsert conflict can resolve an item already indexed by the ID.
                    _valid_item_id(vendor)
                    vendor_by_norm[norm] = vendor
                    if vendor_action == "created": stats["vendors_created"] += 1
            for trade, norm in detail["assignments"]:
                vendor = vendor_by_norm.get(norm)
                if vendor is None: continue
                vcode = _fields(vendor).get("VendorId")
                prior_assignment = next((i for i in lists["SubcontractAssignments"]
                    if (_fields(i).get("PropertyCode"), _fields(i).get("TradeSubcategory"), _fields(i).get("VendorCode")) == (prop_code, trade, vcode)), None)
                assignment_row = next((a for a in detail["assignment_rows"] if a["TradeSubcategory"] == trade and a["VendorCode"] == vcode), None)
                aid = _fields(prior_assignment).get("AssignmentId") if prior_assignment else assignment_row["AssignmentId"]
                atitle = assignment_row["Title"] if assignment_row else format_assignment_title(detail["property"]["Title"], trade, detail["vendors"][norm]["name"])
                ap = {"Title": atitle, "AssignmentId": aid, "PropertyLookupId": _valid_item_id(property_item),
                      "PropertyCode": prop_code, "TradeCategory": TRADE_CAT[trade], "TradeSubcategory": trade,
                      "VendorLookupId": _valid_item_id(vendor), "VendorCode": vcode,
                      "CustomerCode": code, "RunId": run_id}
                if prior_assignment:
                    assignment_action = "skipped"
                else:
                    assignment_action = _upsert(transport, "SubcontractAssignments", "AssignmentId", ap, lists["SubcontractAssignments"])[0]
                if assignment_action == "created":
                    stats["assignments_created"] += 1
            for category, equipment in detail["equipment"].items():
                prior_equipment = next((i for i in lists["PropertyEquipment"]
                    if (_fields(i).get("PropertyCode"), _fields(i).get("EquipmentCategory")) == (prop_code, category)), None)
                eid = _fields(prior_equipment).get("EquipmentId") if prior_equipment else detail["equipment_rows"][category]["EquipmentId"]
                ep = {"Title": detail["equipment_rows"][category]["Title"], "EquipmentId": eid, "PropertyLookupId": _valid_item_id(property_item),
                      "PropertyCode": prop_code, "CustomerCode": code, "EquipmentCategory": category, "RunId": run_id}
                if equipment.get("manufacturer"): ep["Manufacturer"] = equipment["manufacturer"]
                if equipment.get("spec"): ep["ModelSpec"] = equipment["spec"]
                if prior_equipment:
                    equipment_action = "skipped"
                else:
                    equipment_action = _upsert(transport, "PropertyEquipment", "EquipmentId", ep, lists["PropertyEquipment"])[0]
                if equipment_action == "created":
                    stats["equipment_created"] += 1
        _ledger_finish(transport, ledger_item, customer, next_version)
        if action == "スキップ":
            stats["skipped"] += 1
    stats["vendor_type_review"] = len(reviewed_vendors)
    return stats


def make_snapshot(transport):
    lists = {name: transport.list_all(name) for name in LISTS}
    if any(not isinstance(lists[name], list) for name in LISTS): raise SafeError("BACKUP_INVALID")
    # Validate pre-existing virtual rows and lookup references before any apply.
    customers = lists["CustomersV1"]
    customer_item_ids = {str(i.get("id")) for i in customers}
    property_item_ids = {str(i.get("id")) for i in lists["Properties"]}
    vendor_item_ids = {str(i.get("id")) for i in lists["Vendors"]}
    work_item_ids = {str(i.get("id")) for i in lists["WorkHistory"]}
    customer_codes = {str(_fields(i).get("CustomerId")) for i in customers}
    property_codes = {str(_fields(i).get("PropertyId")) for i in lists["Properties"]}
    if not {"C%04d" % n for n in range(1001, 1031)}.issubset(customer_codes):
        raise SafeError("BASELINE_CUSTOMERS_MISSING")
    if not {"B%04d" % n for n in range(1, 31)}.issubset(property_codes):
        raise SafeError("BASELINE_PROPERTIES_MISSING")
    lookups = (("Properties", "CustomerLookupId", customer_item_ids, True),
               ("WorkHistory", "CustomerLookupId", customer_item_ids, True),
               ("WorkHistory", "PropertyLookupId", property_item_ids, False),
               ("SubcontractAssignments", "PropertyLookupId", property_item_ids, True),
               ("SubcontractAssignments", "VendorLookupId", vendor_item_ids, True),
               ("SubcontractAssignments", "WorkLookupId", work_item_ids, False),
               ("PropertyEquipment", "PropertyLookupId", property_item_ids, True),
               ("PropertyEquipment", "VendorLookupId", vendor_item_ids, False),
               ("CustomerImportLedger", "TargetCustomerIdLookupId", customer_item_ids, True))
    for name, key, valid_ids, required in lookups:
        for item in lists[name]:
            val = _fields(item).get(key)
            if val is None:
                if required: raise SafeError("LOOKUP_HEALTH_FAILED")
            elif str(val) not in valid_ids: raise SafeError("LOOKUP_HEALTH_FAILED")
    temporary = sum(str(_fields(i).get("CustomerId", "")).startswith("C") for i in customers)
    temporary += sum(str(_fields(i).get("PropertyId", "")).startswith("B") for i in lists["Properties"])
    return {"format": "enriched-backup-v1", "lists": lists, "existing_temporary_ids":
            temporary,
            "lookup_healthy": True}


def _json_unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result: raise ValueError("duplicate key")
        result[key] = value
    return result


def validate_enriched_backup(path, expected_sha256):
    try:
        raw = Path(path).read_bytes()
        snapshot = json.loads(raw, object_pairs_hook=_json_unique_pairs)
        manifest = json.loads(Path(str(path) + ".manifest.json").read_text(encoding="utf-8"), object_pairs_hook=_json_unique_pairs)
    except Exception:
        raise SafeError("BACKUP_INVALID") from None
    actual = digest(raw)
    if not isinstance(expected_sha256, str) or actual != expected_sha256.lower(): raise SafeError("BACKUP_FINGERPRINT_MISMATCH")
    if not isinstance(snapshot, dict) or snapshot.get("format") != "enriched-backup-v1" or snapshot.get("lookup_healthy") is not True:
        raise SafeError("BACKUP_INVALID")
    lists = snapshot.get("lists")
    if not isinstance(lists, dict) or set(lists) != set(LISTS) or any(not isinstance(lists[k], list) for k in LISTS):
        raise SafeError("BACKUP_LISTS_INVALID")
    expected_counts = {k: len(lists[k]) for k in LISTS}
    if (not isinstance(manifest, dict) or set(manifest) != {"format", "sha256", "list_counts", "lookup_healthy"}
            or manifest.get("format") != "enriched-backup-manifest-v1"
            or manifest.get("sha256") != actual or manifest.get("lookup_healthy") is not True
            or manifest.get("list_counts") != expected_counts):
        raise SafeError("BACKUP_MANIFEST_INVALID")
    class SnapshotSource:
        def list_all(self, name): return lists[name]
    make_snapshot(SnapshotSource())
    return snapshot


def write_enriched_backup(path, snapshot):
    if not isinstance(snapshot, dict) or snapshot.get("format") != "enriched-backup-v1" or set(snapshot.get("lists", {})) != set(LISTS):
        raise SafeError("BACKUP_INVALID")
    target = Path(path); manifest_path = Path(str(target) + ".manifest.json")
    raw = (json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    handles = []
    created_target = False
    created_manifest = False
    try:
        if os.name == "nt":
            from tools.sandbox_client import operator_lock
            _, _, handles = operator_lock._validate_parent(os.fspath(target))
            operator_lock._security(handles[-1])
        with _exclusive_open(target, True, handles) as stream:
            created_target = True
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        if os.name != "nt": target.chmod(0o600)
        sha = digest(raw)
        manifest = {"format": "enriched-backup-manifest-v1", "sha256": sha,
                    "list_counts": {k: len(snapshot["lists"][k]) for k in LISTS},
                    "lookup_healthy": snapshot.get("lookup_healthy") is True}
        with _exclusive_open(manifest_path, True, handles, text=True) as stream:
            created_manifest = True
            stream.write(json.dumps(manifest, sort_keys=True) + "\n"); stream.flush(); os.fsync(stream.fileno())
        if os.name != "nt": manifest_path.chmod(0o600)
        return sha
    except Exception:
        if created_manifest:
            try: manifest_path.unlink(missing_ok=True)
            except OSError: pass
        if created_target:
            try: target.unlink(missing_ok=True)
            except OSError: pass
        raise SafeError("BACKUP_WRITE_FAILED") from None
    finally:
        if os.name == "nt" and handles:
            from tools.sandbox_client import operator_lock
            for handle in reversed(handles): operator_lock.k32.CloseHandle(handle)


def render_backup_output(snapshot, sha256):
    output = {"status": "backup_written", "sha256": sha256,
              "list_counts": {k: len(snapshot["lists"][k]) for k in LISTS},
              "lookup_healthy": True}
    if (set(output) != {"status", "sha256", "list_counts", "lookup_healthy"}
            or not re.fullmatch(r"[0-9a-f]{64}", sha256)
            or any(not isinstance(v, int) or isinstance(v, bool) or v < 0 for v in output["list_counts"].values())):
        raise SafeError("OUTPUT_GUARD")
    return json.dumps(output, ensure_ascii=False, sort_keys=True)


def render_apply_output(stats, input_sha256, run_id):
    counts = ("customers_created", "customers_updated", "properties_created", "vendors_created",
              "vendor_type_review", "assignments_created", "equipment_created", "city_missing_review", "skipped")
    if not isinstance(stats, dict) or set(stats) != set(counts): raise SafeError("OUTPUT_GUARD")
    if any(not isinstance(stats[k], int) or isinstance(stats[k], bool) or stats[k] < 0 for k in counts):
        raise SafeError("OUTPUT_GUARD")
    if not isinstance(input_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", input_sha256): raise SafeError("OUTPUT_GUARD")
    if not isinstance(run_id, str): raise SafeError("OUTPUT_GUARD")
    return json.dumps({"status": "completed", "input_sha256": input_sha256,
                       "run_id_sha256": digest(run_id.encode()), **stats}, sort_keys=True)


class EnrichedTransport(UrllibGraphTransport):
    """Reuse the hardened transport while extending its explicit GUID allowlist."""
    def __init__(self, token, site_id, list_ids):
        if not isinstance(list_ids, dict) or set(list_ids) != set(LISTS):
            raise SafeError("LIST_PIN_INVALID")
        if any(not isinstance(v, str) or not GUID.fullmatch(v) for v in list_ids.values()):
            raise SafeError("LIST_PIN_INVALID")
        if len({v.casefold() for v in list_ids.values()}) != len(LISTS):
            raise SafeError("LIST_PIN_INVALID")
        base_names = ("CustomersV1", "Properties", "WorkHistory", "CustomerImportLedger")
        super().__init__(token, site_id, {k: list_ids[k] for k in base_names})
        self.list_ids.update(list_ids)

    def vendor_type_choices(self):
        """Read the live Vendors choice metadata before any unconfirmed-policy writes."""
        url = self._url("Vendors").rsplit("/items", 1)[0] + "/columns?$select=name,choice"
        status, _, payload = self.request("GET", url)
        if status != 200 or not isinstance(payload, dict) or not isinstance(payload.get("value"), list):
            raise SafeError("VENDOR_TYPE_CHOICE_UNAVAILABLE")
        column = next((item for item in payload["value"] if isinstance(item, dict) and item.get("name") == "VendorType"), None)
        choice = column.get("choice") if isinstance(column, dict) else None
        choices = choice.get("choices") if isinstance(choice, dict) else None
        if not isinstance(choices, list) or any(not isinstance(value, str) for value in choices):
            raise SafeError("VENDOR_TYPE_CHOICE_UNAVAILABLE")
        return choices


def render(report):
    """Validate and encode the strict PII-free public report shape."""
    if not isinstance(report, dict): raise SafeError("OUTPUT_GUARD")
    report = _safe_public(report) if "plan_rows" in report else report
    allowed_keys = {"status", "run_id_sha256", "input_sha256", "customers", "quarantined",
                    "properties_city_missing_review", "customer_keys", "property_keys",
                    "vendors", "assignments", "equipment", "vendor_type_review",
                    "vendor_keys", "assignment_keys", "equipment_keys"}
    if set(report) != allowed_keys:
        raise SafeError("OUTPUT_GUARD")
    if any(not isinstance(report[k], int) or isinstance(report[k], bool) or report[k] < 0 for k in
           ("customers", "quarantined", "properties_city_missing_review", "vendors", "assignments", "equipment", "vendor_type_review")):
        raise SafeError("OUTPUT_GUARD")
    if not all(isinstance(report.get(k), str) and re.fullmatch(r"[0-9a-f]{64}", report[k]) for k in ("run_id_sha256", "input_sha256")):
        raise SafeError("OUTPUT_GUARD")
    if report.get("status") != "planned": raise SafeError("OUTPUT_GUARD")
    patterns = {"customer_keys": r"C[0-9]{4,}", "property_keys": r"B[0-9]{4,}",
                "vendor_keys": r"V[0-9]{4,}", "assignment_keys": r"SA-[0-9]{4,}",
                "equipment_keys": r"EQ-[0-9]{4,}"}
    for group, pattern in patterns.items():
        values = report.get(group)
        if not isinstance(values, list) or any(not isinstance(v, str) or not re.fullmatch(pattern, v) for v in values):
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
            p.add_argument("--vendor-policy", choices=("unconfirmed",))
        if command == "apply": p.add_argument("--input-sha256")
    try:
        args = ap.parse_args(argv)
        if getattr(args, "run_id", None) is not None:
            check_run_id(args.run_id)
        if args.command in ("plan", "apply"):
            _validate_vendor_type_options(args.default_vendor_type, args.vendor_policy)
        if args.command == "plan":
            if not args.workbook or not args.run_id or (args.limit is not None and args.limit < 1):
                raise SafeError("LIMIT_INVALID")
            existing_lists = None
            if args.backup_file:
                backup_bytes = Path(args.backup_file).read_bytes()
                expected_sha = args.backup_sha256 or digest(backup_bytes)
                existing_lists = validate_enriched_backup(args.backup_file, expected_sha)["lists"]
            sys.stdout.write(render(build_plan(args.workbook, args.run_id, args.limit, args.default_vendor_type, existing_lists, args.vendor_policy)) + "\n")
            return 0
        if not args.execute: raise SafeError("EXECUTE_REQUIRED")
        if args.command == "apply" and (not args.workbook or not args.run_id or (args.limit is not None and args.limit < 1)):
            raise SafeError("ARGUMENT_INVALID")
        lock, pin = execute_gate(args)
        ids = {"CustomersV1": args.customers_list_id, "Properties": args.properties_list_id,
               "WorkHistory": args.history_list_id, "CustomerImportLedger": args.ledger_list_id,
               "Vendors": args.vendors_list_id, "SubcontractAssignments": args.assignments_list_id,
               "PropertyEquipment": args.equipment_list_id}
        if (any(not isinstance(v, str) or not GUID.fullmatch(v) for v in ids.values())
                or len({v.casefold() for v in ids.values()}) != len(LISTS)): raise SafeError("LIST_PIN_INVALID")
        parsed_site = __import__("urllib.parse", fromlist=["urlsplit"]).urlsplit(pin["url"])
        site_id = "%s,%s,%s" % (parsed_site.hostname, pin["site_guid"], pin["web_guid"])
        with lock:
            transport = transport_factory(os.environ["CRM_GRAPH_TOKEN"], site_id, ids)
            try:
                transport.verify_site_and_lists(pin["url"])
                if args.command == "backup":
                    if not args.backup_file: raise SafeError("BACKUP_REQUIRED")
                    snap = make_snapshot(transport)
                    sha = write_enriched_backup(args.backup_file, snap)
                    sys.stdout.write(render_backup_output(snap, sha) + "\n"); return 0
                if not args.backup_file or not args.backup_sha256: raise SafeError("BACKUP_REQUIRED")
                snap = validate_enriched_backup(args.backup_file, args.backup_sha256)
                if args.command == "apply":
                    plan = build_plan(args.workbook, args.run_id, limit=args.limit, default_vendor_type=args.default_vendor_type,
                                      existing_lists=snap["lists"], vendor_policy=args.vendor_policy)
                    if not args.input_sha256 or plan["input_sha256"] != args.input_sha256.lower(): raise SafeError("INPUT_FINGERPRINT_MISMATCH")
                    stats = apply_plan(transport, plan, args.run_id, args.default_vendor_type, args.limit, args.vendor_policy)
                    sys.stdout.write(render_apply_output(stats, plan["input_sha256"], args.run_id) + "\n"); return 0
            finally:
                if hasattr(transport, "disconnect"): transport.disconnect()
    except SafeError as exc:
        sys.stdout.write(json.dumps({"status": "failed_closed", "error_codes": [str(exc)]}) + "\n")
        return 2
    except Exception:
        code = "INPUT_INVALID"
        try:
            from tools.sandbox_client.operator_lock import LockBusyError, LockCleanupError, LockPolicyError
            import sys as _sys
            exc = _sys.exc_info()[1]
            if isinstance(exc, LockBusyError): code = "LOCK_BUSY"
            elif isinstance(exc, LockCleanupError): code = "LOCK_CLEANUP_FAILED_ACTION_MAY_HAVE_COMPLETED"
            elif isinstance(exc, LockPolicyError): code = "LOCK_POLICY_REJECTED"
        except Exception:
            pass
        sys.stdout.write(json.dumps({"status": "failed_closed", "error_codes": [code]}) + "\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
