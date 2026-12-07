"""Offline AfterService validation and C5 cancellation model.

Standard-library only; all operations use caller-owned in-memory rows.  ``AfterServiceId``
on WorkHistory is an H2 proposed column, not yet approved in ``lists.json``; this harness
uses that hypothetical column solely to identify derived small-work rows offline.
"""
from __future__ import annotations

import copy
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


def _nonblank(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _required_text(value: Any, field: str) -> str:
    if not _nonblank(value):
        raise ProtocolError("INVALID_" + field.upper(), f"{field} は空白でない文字列が必要です")
    return value.strip()


class ProtocolError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _index(rows: Iterable[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    """Build a strict key index; invalid or duplicate IDs never silently overwrite."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        value = row.get(key)
        if not _nonblank(value):
            raise ProtocolError("INVALID_ID", f"{key} は空白でない文字列が必要です")
        grouped.setdefault(value.strip(), []).append(row)
    duplicates = [value for value, group in grouped.items() if len(group) > 1]
    if duplicates:
        raise ProtocolError("DUPLICATE_ID", f"{key} が重複しています")
    return {value: group[0] for value, group in grouped.items()}


def _lookup_findings(after: dict[str, Any], *, customers: Iterable[dict[str, Any]],
                     properties: Iterable[dict[str, Any]], works: Iterable[dict[str, Any]]) -> list[str]:
    findings: list[str] = []
    cust = _index(customers, "CustomerId")
    prop = _index(properties, "PropertyId")
    work = _index(works, "WorkId")

    customer_code = after.get("CustomerCode")
    property_code = after.get("PropertyCode")
    if not _nonblank(customer_code) or customer_code.strip() not in cust:
        findings.append("CUSTOMER_CODE_INVALID")
    if not _nonblank(property_code) or property_code.strip() not in prop:
        findings.append("PROPERTY_CODE_INVALID")
    if _nonblank(property_code) and property_code.strip() in prop and _nonblank(customer_code):
        if prop[property_code.strip()].get("CustomerCode") != customer_code.strip():
            findings.append("PROPERTY_CUSTOMER_MISMATCH")

    # Code columns are primary; optional Lookup columns may be absent during migration.
    customer_id = after.get("Customer")
    if _nonblank(customer_id):
        row = cust.get(customer_id.strip())
        if row is None or row.get("CustomerId") != customer_code:
            findings.append("CUSTOMER_LOOKUP_INVALID")
    elif customer_id not in (None, "") and not isinstance(customer_id, str):
        findings.append("CUSTOMER_LOOKUP_INVALID")

    property_id = after.get("Property")
    if _nonblank(property_id):
        row = prop.get(property_id.strip())
        if row is None or row.get("PropertyId") != property_code:
            findings.append("PROPERTY_LOOKUP_INVALID")
    elif property_id not in (None, "") and not isinstance(property_id, str):
        findings.append("PROPERTY_LOOKUP_INVALID")

    related_id = after.get("RelatedWork")
    related_code = after.get("RelatedWorkCode")
    if not _nonblank(related_id) and _nonblank(related_code):
        findings.append("RELATED_WORK_CODE_WITHOUT_LOOKUP")
    elif related_code not in (None, "") and not _nonblank(related_code):
        findings.append("WORK_LOOKUP_INVALID")
    elif _nonblank(related_id):
        row = work.get(related_id.strip())
        if row is None or not _nonblank(related_code) or row.get("WorkId") != related_code.strip():
            findings.append("WORK_LOOKUP_INVALID")
        elif _nonblank(customer_code) and row.get("CustomerCode") != customer_code.strip():
            findings.append("WORK_CUSTOMER_MISMATCH")
    elif related_id not in (None, ""):
        findings.append("WORK_LOOKUP_INVALID")
    return findings


def validate_after_service(after: dict[str, Any], *, customers: Iterable[dict[str, Any]],
                           properties: Iterable[dict[str, Any]], works: Iterable[dict[str, Any]]) -> list[str]:
    """Validate required Code references independently from optional Lookup completion."""
    findings: list[str] = []
    for field in ("Status", "Category", "IsBillable"):
        if after.get(field) not in choices("AfterService", field):
            findings.append("INVALID_" + field.upper())
    findings.extend(_lookup_findings(after, customers=customers, properties=properties, works=works))
    if after.get("IsBillable") == "有償発展" and (
            not _nonblank(after.get("RelatedWork")) or not _nonblank(after.get("RelatedWorkCode"))):
        findings.append("BILLABLE_MISSING_RELATED_WORK")
    return findings


def create_billable_work(after: dict[str, Any], works: list[dict[str, Any]], *, work_id: str,
                         title: str | None = None) -> dict[str, Any]:
    """Idempotently create and link a WorkHistory row.

    ``AfterServiceId`` is the H2 proposed WorkHistory column used for offline identity,
    although it is not yet present in canonical ``lists.json``. Existing completed
    links are reusable; a new row is refused if either reverse-link field is occupied.
    """
    if after.get("IsBillable") not in choices("AfterService", "IsBillable"):
        raise ProtocolError("INVALID_ISBILLABLE", "IsBillable が選択肢にありません")
    if after.get("IsBillable") != "有償発展":
        raise ProtocolError("NOT_BILLABLE", "有償発展のアフターではありません")
    after_id = _required_text(after.get("AfterServiceId"), "AfterServiceId")
    new_work_id = _required_text(work_id, "WorkId")
    customer_code = _required_text(after.get("CustomerCode"), "CustomerCode")

    existing = [w for w in works if w.get("AfterServiceId") == after_id]
    if len(existing) > 1:
        raise ProtocolError("DUPLICATE_DERIVED_WORK", "同一アフター由来の工事が複数あります")
    if existing:
        row = existing[0]
        if (row.get("WorkClass") != "小口" or row.get("CustomerCode") != customer_code or
                after.get("RelatedWork") != row.get("WorkId") or
                after.get("RelatedWorkCode") != row.get("WorkId")):
            raise ProtocolError("LOOKUP_CODE_MISMATCH", "既存工事と逆リンクが一致しません")
        return row
    if _nonblank(after.get("RelatedWork")) or _nonblank(after.get("RelatedWorkCode")):
        raise ProtocolError("LOOKUP_CODE_MISMATCH", "既存リンクを安全に再利用できません")
    if after.get("RelatedWork") not in (None, "") or after.get("RelatedWorkCode") not in (None, ""):
        raise ProtocolError("LOOKUP_CODE_MISMATCH", "リンク値の型が不正です")
    all_works = _index(works, "WorkId")
    if new_work_id in all_works:
        raise ProtocolError("WORK_ID_CONFLICT", "工事IDが既存行と衝突しています")
    # WorkHistory's required Customer Lookup points to the canonical CustomerId.
    customer_lookup = after.get("Customer")
    if not _nonblank(customer_lookup):
        customer_lookup = customer_code
    elif customer_lookup.strip() != customer_code:
        raise ProtocolError("CUSTOMER_LOOKUP_INVALID", "Customer Lookup と CustomerCode が一致しません")
    row = {"WorkId": new_work_id, "WorkClass": "小口", "Customer": customer_lookup,
           "CustomerCode": customer_code, "Property": after.get("Property"),
           "PropertyCode": after.get("PropertyCode"), "WorkStatus": choices("WorkHistory", "WorkStatus")[0],
           "AfterServiceId": after_id, "Title": title or after.get("Summary", "")}
    works.append(row)
    try:
        after.update(RelatedWork=new_work_id, RelatedWorkCode=new_work_id)
    except Exception:
        works.pop()
        raise
    return row


def audit_billable_links(after_rows: Iterable[dict[str, Any]], works: Iterable[dict[str, Any]]) -> list[str]:
    """Detect missing/X-9 links and orphaned H2-derived small works (B8)."""
    afters = list(after_rows)
    work_rows = list(works)
    after_by_id = _index(afters, "AfterServiceId") if afters else {}
    work_by_id = _index(work_rows, "WorkId") if work_rows else {}
    findings: list[str] = []
    for a in afters:
        aid = a.get("AfterServiceId")
        rid, rcode = a.get("RelatedWork"), a.get("RelatedWorkCode")
        if not _nonblank(rid) and _nonblank(rcode):
            findings.append("RELATED_WORK_CODE_WITHOUT_LOOKUP:" + str(aid))
        elif _nonblank(rid) != _nonblank(rcode):
            findings.append("RELATED_WORK_LINK_MISMATCH:" + str(aid))
        elif ((rid not in (None, "") and not _nonblank(rid)) or
              (rcode not in (None, "") and not _nonblank(rcode))):
            findings.append("RELATED_WORK_LINK_MISMATCH:" + str(aid))
        elif _nonblank(rid):
            linked = work_by_id.get(rid.strip()) if isinstance(rid, str) else None
            if linked is None or linked.get("WorkId") != rcode.strip():
                findings.append("WORK_LOOKUP_INVALID:" + str(aid))
        if a.get("IsBillable") == "有償発展" and (not _nonblank(rid) or not _nonblank(rcode)):
            findings.append("BILLABLE_MISSING_RELATED_WORK:" + str(aid))
    for w in work_rows:
        aid = w.get("AfterServiceId")
        # Ordinary small remodel rows do not carry the proposed derived-work key.
        if w.get("WorkClass") != "小口" or not _nonblank(aid):
            continue
        parent = after_by_id.get(aid.strip()) if isinstance(aid, str) else None
        if w.get("CancelledFromAfterService") is True:
            continue
        if (parent is None or parent.get("RelatedWork") != w.get("WorkId") or
                parent.get("RelatedWorkCode") != w.get("WorkId")):
            findings.append("ORPHAN_SMALL_WORK:" + str(w.get("WorkId")))
    return findings


def cancel_derived_work(after: dict[str, Any], works: Iterable[dict[str, Any]], *,
                        payments: Iterable[dict[str, Any]] | None = None,
                        other_refs: Iterable[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Apply the offline C5 safety protocol; never physically delete work.

    ``payments=None`` means caller has already completed the payment search and verified
    that the result is empty (the C5 zero-payment/PO-confirmed case). ``other_refs=None``
    means the caller has completed the incoming-reference search and found none beyond
    this AfterService. Supplied payments are accepted only in known unpaid states at zero
    amount and are logically changed to ``取消`` at the commit point. This is a model,
    not a connection or atomicity claim about SharePoint. ``CancelledFromAfterService`` is
    an ephemeral model marker, not a canonical WorkHistory schema column.
    """
    billable = after.get("IsBillable")
    if billable not in choices("AfterService", "IsBillable"):
        raise ProtocolError("INVALID_ISBILLABLE", "IsBillable が選択肢にありません")
    work_rows = list(works)
    work_by_id = _index(work_rows, "WorkId") if work_rows else {}
    work_id, code = after.get("RelatedWork"), after.get("RelatedWorkCode")
    if work_id in (None, "") and code in (None, "") and billable != "有償発展":
        return {"writes": 0, "changed": False}
    if not _nonblank(work_id) or not _nonblank(code):
        raise ProtocolError("LOOKUP_CODE_MISMATCH", "取消前提のLookup/Codeが欠落しています")
    matches = [w for w in work_rows if w.get("WorkId") == work_id.strip()]
    if len(matches) != 1 or matches[0].get("WorkId") != code.strip():
        raise ProtocolError("LOOKUP_CODE_MISMATCH", "LookupとCodeが指す工事が一致しません")
    work = matches[0]
    if work.get("WorkClass") != "小口" or work.get("AfterServiceId") != after.get("AfterServiceId"):
        raise ProtocolError("AFTERSERVICE_CANCEL_BLOCKED", "対象工事がこのアフター由来の小口工事ではありません")
    parent_customer = _required_text(after.get("CustomerCode"), "CustomerCode")
    work_customer = _required_text(work.get("CustomerCode"), "Work.CustomerCode")
    if parent_customer != work_customer:
        raise ProtocolError("WORK_CUSTOMER_MISMATCH", "親顧客が一致しません")

    payment_rows = list(payments or [])
    unpaid = {"請求前", "未入金", "請求中"}
    for payment in payment_rows:
        amount = payment.get("ReceivedAmount", 0)
        if not isinstance(amount, (int, float)) or isinstance(amount, bool) or amount != 0:
            raise ProtocolError("AFTERSERVICE_CANCEL_BLOCKED", "入金額があり取消できません")
        if payment.get("PaymentStatus") not in unpaid:
            raise ProtocolError("AFTERSERVICE_CANCEL_BLOCKED", "入金状態が未入金の既知状態ではありません")
        payment_work = payment.get("WorkId", payment.get("WorkCode", work_id))
        if payment_work not in (work_id, code):
            raise ProtocolError("AFTERSERVICE_CANCEL_BLOCKED", "別工事のPaymentsが混在しています")
    if list(other_refs or []):
        raise ProtocolError("AFTERSERVICE_CANCEL_BLOCKED", "想定外の被参照があるため取消できません")

    # All prerequisites are checked before any mutation. Commit the logical payment
    # cancellations, a model-only work cancellation marker, and unlink as one step.
    prior_statuses = [payment.get("PaymentStatus") for payment in payment_rows]
    prior_marker = work.get("CancelledFromAfterService")
    prior_after = copy.deepcopy(after)
    try:
        for payment in payment_rows:
            payment["PaymentStatus"] = "取消"
        work["CancelledFromAfterService"] = True
        after.update(RelatedWork=None, RelatedWorkCode=None,
                     IsBillable="無償" if billable == "有償発展" else billable,
                     Status="調査中")
    except Exception:
        for payment, status in zip(payment_rows, prior_statuses):
            payment["PaymentStatus"] = status
        if prior_marker is None:
            work.pop("CancelledFromAfterService", None)
        else:
            work["CancelledFromAfterService"] = prior_marker
        after.clear()
        after.update(prior_after)
        raise
    return {"writes": 1 + len(payment_rows), "changed": True, "work_id": work_id}
