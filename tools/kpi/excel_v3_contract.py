"""Offline Excel v3 schema and Payments contract checks (stdlib only)."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Iterable, Mapping

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "provisioning/schema/lists.json"

# The subset selected by the Excel v3 Power Query/dashboard design. Types are
# SharePoint schema types; optional columns remain contractually required here.
EXCEL_COLUMNS = {
    "CustomersV1": {"CustomerId": "Text", "CustomerStatus": "Choice", "DedupState": "Choice"},
    "Properties": {"PropertyId": "Text", "CustomerCode": "Text", "City": "Text", "BuildingType": "Choice", "BuiltYear": "Number"},
    "WorkHistory": {"WorkId": "Text", "CustomerCode": "Text", "PropertyCode": "Text", "WorkType": "Choice", "WorkStatus": "Choice", "StartDate": "DateTime", "CompletedOn": "DateTime", "Amount": "Currency", "SalesRecordedOn": "DateTime", "OpportunityCode": "Text"},
    "Opportunities": {"OpportunityId": "Text", "CustomerCode": "Text", "PropertyCode": "Text", "EstimatedAmount": "Number"},
    "AfterService": {"AfterServiceId": "Text", "CustomerCode": "Text", "PropertyCode": "Text", "RelatedWorkCode": "Text", "Status": "Choice", "ReceivedOn": "DateTime"},
    "Payments": {"PaymentId": "Text", "WorkCode": "Text", "CustomerCode": "Text", "OpportunityCode": "Text", "PaymentType": "Choice", "PaymentStatus": "Choice", "InvoiceDate": "DateTime", "DueDate": "DateTime", "ReceivedDate": "DateTime", "Amount": "Currency", "ReceivedAmount": "Currency", "PaymentMethod": "Choice"},
}
BUSINESS_KEYS = {
    "CustomersV1": ("CustomerId",), "Properties": ("PropertyId",),
    "WorkHistory": ("WorkId",), "Opportunities": ("OpportunityId",),
    "AfterService": ("AfterServiceId",), "Payments": ("PaymentId",),
}
CODE_FIELDS = {
    "Properties": ("CustomerCode",),
    "WorkHistory": ("CustomerCode", "PropertyCode", "OpportunityCode"),
    "Opportunities": ("CustomerCode", "PropertyCode"),
    "AfterService": ("CustomerCode", "PropertyCode", "RelatedWorkCode"),
    "Payments": ("WorkCode", "CustomerCode", "OpportunityCode"),
}
OPEN_RECEIVABLE = {"請求中", "未入金", "一部入金"}
EXCLUDED_STATUSES = {"取消", "請求前"}


class ContractError(ValueError):
    """Raised when input violates an Excel v3 data contract."""


def load_schema(path: Path = SCHEMA_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_schema(schema: Mapping | None = None) -> list[str]:
    schema = schema or load_schema()
    lists = {item["internalName"]: item for item in schema.get("lists", [])}
    errors = []
    for list_name, fields in EXCEL_COLUMNS.items():
        if list_name not in lists:
            errors.append(f"missing list: {list_name}")
            continue
        declared = {f["internalName"]: f["type"] for f in lists[list_name].get("fields", [])}
        for name, expected_type in fields.items():
            actual = declared.get(name)
            if actual is None:
                errors.append(f"{list_name}.{name}: missing column")
            elif actual != expected_type:
                errors.append(f"{list_name}.{name}: expected {expected_type}, got {actual}")
        for key in BUSINESS_KEYS[list_name]:
            if declared.get(key) != "Text":
                errors.append(f"{list_name}.{key}: business key must be Text")
        for code in CODE_FIELDS.get(list_name, ()):
            if declared.get(code) != "Text":
                errors.append(f"{list_name}.{code}: join code must be Text")
    return errors


def _ensure_columns(rows: list[Mapping], columns: Iterable[str], label: str) -> None:
    missing = [c for c in columns if any(c not in row for row in rows)]
    if missing:
        raise ContractError(f"{label} missing columns: {', '.join(missing)}")


def _unique_index(rows: list[Mapping], key: str, label: str) -> dict[str, Mapping]:
    result = {}
    for row in rows:
        value = row.get(key)
        if not isinstance(value, str) or not value:
            raise ContractError(f"{label}.{key} must be non-empty Text")
        if value in result:
            raise ContractError(f"duplicate business key {label}.{key}={value}")
        result[value] = row
    return result


def validate_joins(*, customers: list[Mapping], properties: list[Mapping], work: list[Mapping], opportunities: list[Mapping], payments: list[Mapping]) -> dict:
    """Validate Text-code joins and lookup mirrors; never expands 1:N joins."""
    _ensure_columns(customers, ("CustomerId",), "CustomersV1")
    _ensure_columns(properties, ("PropertyId", "CustomerCode"), "Properties")
    _ensure_columns(work, ("WorkId", "CustomerCode", "PropertyCode", "OpportunityCode"), "WorkHistory")
    _ensure_columns(opportunities, ("OpportunityId", "CustomerCode", "PropertyCode"), "Opportunities")
    _ensure_columns(payments, ("PaymentId", "WorkCode", "CustomerCode", "OpportunityCode", "WorkId", "CustomerId", "Opportunity"), "Payments")
    c = _unique_index(customers, "CustomerId", "CustomersV1")
    p = _unique_index(properties, "PropertyId", "Properties")
    w = _unique_index(work, "WorkId", "WorkHistory")
    o = _unique_index(opportunities, "OpportunityId", "Opportunities")
    _unique_index(payments, "PaymentId", "Payments")
    for row in properties:
        if row["CustomerCode"] not in c: raise ContractError(f"orphan Properties.CustomerCode={row['CustomerCode']}")
    for row in work:
        if row["CustomerCode"] not in c: raise ContractError(f"orphan WorkHistory.CustomerCode={row['CustomerCode']}")
        if row.get("PropertyCode") and row["PropertyCode"] not in p: raise ContractError(f"orphan WorkHistory.PropertyCode={row['PropertyCode']}")
        if row.get("OpportunityCode") and row["OpportunityCode"] not in o: raise ContractError(f"orphan WorkHistory.OpportunityCode={row['OpportunityCode']}")
    for row in opportunities:
        if row["CustomerCode"] not in c: raise ContractError(f"orphan Opportunities.CustomerCode={row['CustomerCode']}")
        if row.get("PropertyCode") and row["PropertyCode"] not in p: raise ContractError(f"orphan Opportunities.PropertyCode={row['PropertyCode']}")
    for row in payments:
        wc = row.get("WorkCode")
        if not wc or wc not in w: raise ContractError(f"orphan Payments.WorkCode={wc}")
        parent = w[wc]
        if row.get("WorkId") != wc: raise ContractError(f"Payments.WorkId/WorkCode mismatch: {row['PaymentId']}")
        if row.get("CustomerCode") != row.get("CustomerId") or row["CustomerCode"] != parent["CustomerCode"]:
            raise ContractError(f"Payments CustomerCode/CustomerId/WorkHistory mismatch: {row['PaymentId']}")
        opp = row.get("OpportunityCode")
        if opp and opp not in o: raise ContractError(f"orphan Payments.OpportunityCode={opp}")
        lookup_opp = row.get("Opportunity")
        if lookup_opp and lookup_opp != opp: raise ContractError(f"Payments Opportunity/OpportunityCode mismatch: {row['PaymentId']}")
    return {"customer_count": len(c), "property_count": len(p), "work_count": len(w), "opportunity_count": len(o), "payment_count": len(payments), "join_key_type": "Text", "join_expansion": False}


def _money(value, field: str, row_id: str, *, nullable: bool = True) -> int | float | None:
    if value is None and nullable: return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractError(f"{row_id}.{field} must be numeric" if value is not None else f"{row_id}.{field} is required")
    if value < 0: raise ContractError(f"{row_id}.{field} must be non-negative")
    return value


def _period(date_value, start: date | None, end: date | None) -> str | None:
    if not date_value: return None
    try: dt = date.fromisoformat(str(date_value)[:10])
    except ValueError as exc: raise ContractError(f"invalid date: {date_value}") from exc
    if start and dt < start or end and dt > end: return None
    return dt.strftime("%Y-%m")


def compute_payments_kpis(payments: list[Mapping], *, today: date, start: date | None = None, end: date | None = None) -> dict:
    """Aggregate synthetic payment rows; Amount=None is an uncompleted plan row."""
    _ensure_columns(payments, ("PaymentId", "PaymentStatus", "Amount", "ReceivedAmount", "DueDate", "ReceivedDate"), "Payments")
    seen = set()
    planned, received, outstanding = defaultdict(float), defaultdict(float), defaultdict(float)
    by_work = defaultdict(lambda: {"invoice_amount": 0.0, "received_amount": 0.0, "outstanding": 0.0})
    overdue_rows, cancelled_count, uncompleted_count = [], 0, 0
    for row in payments:
        pid = row["PaymentId"]
        if not pid or pid in seen: raise ContractError(f"duplicate or empty Payments.PaymentId={pid}")
        seen.add(pid)
        status = row["PaymentStatus"]
        if status not in OPEN_RECEIVABLE | EXCLUDED_STATUSES | {"入金済"}: raise ContractError(f"unknown PaymentStatus: {status}")
        amount = _money(row["Amount"], "Amount", pid)
        received_amount = _money(row["ReceivedAmount"], "ReceivedAmount", pid) or 0
        if status == "取消":
            cancelled_count += 1
            continue
        if status == "請求前":
            if row["Amount"] is None: uncompleted_count += 1
            continue
        if amount is None:
            uncompleted_count += 1
            raise ContractError(f"{pid}.Amount=None allowed only for 請求前")
        due_month = _period(row["DueDate"], start, end)
        received_month = _period(row["ReceivedDate"], start, end)
        if due_month: planned[due_month] += amount
        if received_month: received[received_month] += received_amount
        due = date.fromisoformat(str(row["DueDate"])[:10]) if row["DueDate"] else None
        is_open = status in OPEN_RECEIVABLE
        balance = max(amount - received_amount, 0) if is_open else 0
        if due and due < today and is_open:
            overdue_rows.append(pid)
        wc = row.get("WorkCode") or ""
        by_work[wc]["invoice_amount"] += amount
        by_work[wc]["received_amount"] += received_amount
        by_work[wc]["outstanding"] += balance
        if is_open:
            month = _period(row["DueDate"], start, end)
            if month: outstanding[month] += balance
    return {"meta": {"source": "Payments", "is_sales_source_of_truth": False, "sales_source": "WorkHistory.Amount/SalesRecordedOn; legacy Lists + Excel v2 authoritative", "opportunity_amount_is_forecast": True, "estimated_amount_is_sales": False, "tax_conversion": False},
            "planned_by_due_month": dict(sorted(planned.items())), "received_by_received_month": dict(sorted(received.items())),
            "outstanding_by_due_month": dict(sorted(outstanding.items())), "overdue_payment_ids": sorted(overdue_rows),
            "cancelled_count": cancelled_count, "uncompleted_amount_count": uncompleted_count,
            "by_work": dict(sorted(by_work.items()))}
