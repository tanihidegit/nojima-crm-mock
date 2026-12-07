"""Offline AfterService lifecycle validation and C5 cancellation model.

This module uses only the standard library and operates on caller-owned in-memory rows.
It deliberately models atomic writes as a single dictionary update.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[2]


def _schema() -> dict[str, dict[str, dict[str, Any]]]:
    raw = json.loads((ROOT / "provisioning/schema/lists.json").read_text(encoding="utf-8"))
    return {lst["internalName"]: {f["internalName"]: f for f in lst["fields"]}
            for lst in raw["lists"]}


SCHEMA = _schema()


def choices(list_name: str, field: str) -> tuple[str, ...]:
    """Return current canonical Choice values without copying schema definitions."""
    return tuple(SCHEMA[list_name][field].get("choices", ()))


class ProtocolError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _index(rows: Iterable[dict[str, Any]], key: str) -> dict[Any, dict[str, Any]]:
    return {row.get(key): row for row in rows if row.get(key) not in (None, "")}


def validate_after_service(after: dict[str, Any], *, customers: Iterable[dict[str, Any]],
                           properties: Iterable[dict[str, Any]], works: Iterable[dict[str, Any]]) -> list[str]:
    """Return finding codes. Empty optional Lookup is valid (AfterService exception)."""
    findings: list[str] = []
    for field in ("Status", "Category", "IsBillable"):
        if after.get(field) not in choices("AfterService", field):
            findings.append("INVALID_" + field.upper())
    cust, prop, work = (_index(customers, "CustomerId"), _index(properties, "PropertyId"),
                        _index(works, "WorkId"))
    customer_id = after.get("Customer")
    property_id = after.get("Property")
    work_id = after.get("RelatedWork")
    # Lookup may be empty during migration; if supplied it must resolve and agree with Code.
    if customer_id not in (None, ""):
        row = cust.get(customer_id)
        if row is None or row.get("CustomerId") != after.get("CustomerCode"):
            findings.append("CUSTOMER_LOOKUP_INVALID")
    if property_id not in (None, ""):
        row = prop.get(property_id)
        if row is None or row.get("PropertyId") != after.get("PropertyCode"):
            findings.append("PROPERTY_LOOKUP_INVALID")
        elif row.get("CustomerCode") != after.get("CustomerCode"):
            findings.append("PARENT_CUSTOMER_MISMATCH")
    if work_id not in (None, ""):
        row = work.get(work_id)
        if row is None:
            findings.append("WORK_LOOKUP_INVALID")
        elif row.get("WorkId") != after.get("RelatedWorkCode"):
            findings.append("WORK_LOOKUP_INVALID")
        elif row.get("CustomerCode") != after.get("CustomerCode"):
            findings.append("PARENT_CUSTOMER_MISMATCH")
    if after.get("IsBillable") == "有償発展" and (work_id in (None, "") or after.get("RelatedWorkCode") in (None, "")):
        findings.append("BILLABLE_MISSING_RELATED_WORK")
    return findings


def create_billable_work(after: dict[str, Any], works: list[dict[str, Any]], *, work_id: str,
                         title: str | None = None) -> dict[str, Any]:
    """Idempotently create a small work row, then set both reverse references."""
    if after.get("IsBillable") != "有償発展":
        raise ProtocolError("NOT_BILLABLE", "有償発展のアフターではありません")
    existing = [w for w in works if w.get("AfterServiceId") == after.get("AfterServiceId")]
    if len(existing) > 1:
        raise ProtocolError("DUPLICATE_DERIVED_WORK", "同一アフター由来の工事が複数あります")
    if existing:
        row = existing[0]
        if after.get("RelatedWork") != row.get("WorkId") or after.get("RelatedWorkCode") != row.get("WorkId"):
            raise ProtocolError("LOOKUP_CODE_MISMATCH", "既存工事と逆リンクが一致しません")
        return row
    if any(w.get("WorkId") == work_id for w in works):
        raise ProtocolError("WORK_ID_CONFLICT", "工事IDが既存行と衝突しています")
    row = {"WorkId": work_id, "WorkClass": "小口", "CustomerCode": after.get("CustomerCode"),
           "PropertyCode": after.get("PropertyCode"), "AfterServiceId": after.get("AfterServiceId"),
           "Title": title or after.get("Summary", "")}
    works.append(row)
    # One in-memory update is the atomic reverse-link write.
    after.update(RelatedWork=work_id, RelatedWorkCode=work_id)
    return row


def audit_billable_links(after_rows: Iterable[dict[str, Any]], works: Iterable[dict[str, Any]]) -> list[str]:
    """Detect missing billable links and orphan small-work rows."""
    afters = list(after_rows)
    work_rows = list(works)
    findings = ["BILLABLE_MISSING_RELATED_WORK:" + str(a.get("AfterServiceId")) for a in afters
                if a.get("IsBillable") == "有償発展" and
                (a.get("RelatedWork") in (None, "") or a.get("RelatedWorkCode") in (None, ""))]
    known = {a.get("AfterServiceId") for a in afters}
    findings.extend("ORPHAN_SMALL_WORK:" + str(w.get("WorkId")) for w in work_rows
                    if w.get("WorkClass") == "小口" and w.get("AfterServiceId") not in known)
    return findings


def cancel_derived_work(after: dict[str, Any], works: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """C5 atomic unlink after strict preconditions; never physically deletes a work row."""
    work_id = after.get("RelatedWork")
    code = after.get("RelatedWorkCode")
    if work_id in (None, "") and code in (None, "") and after.get("IsBillable") != "有償発展":
        return {"writes": 0, "changed": False}
    if work_id in (None, "") or code in (None, ""):
        raise ProtocolError("LOOKUP_CODE_MISMATCH", "取消前提のLookup/Codeが欠落しています")
    matches = [w for w in works if w.get("WorkId") == work_id]
    if len(matches) != 1 or matches[0].get("WorkId") != code:
        raise ProtocolError("LOOKUP_CODE_MISMATCH", "LookupとCodeが指す工事が一致しません")
    work = matches[0]
    if after.get("CustomerCode") != work.get("CustomerCode"):
        raise ProtocolError("PARENT_CUSTOMER_MISMATCH", "親顧客が一致しません")
    # Repeated execution is a true no-op: no write and no difference.
    # Candidate payload constructed before the sole commit point.
    updates = {"RelatedWork": None, "RelatedWorkCode": None,
               "IsBillable": "無償" if after.get("IsBillable") == "有償発展" else after.get("IsBillable"),
               "Status": "調査中"}
    after.update(updates)
    return {"writes": 1, "changed": True, "work_id": work_id}
