"""Stdlib-only synthetic OPP2PAY transition model; no external I/O."""
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

PAYMENT_TYPES = ("契約金", "中間金", "最終金")
ABANDONED_SOURCE = "Opportunity転記(廃棄)"
SERVICE_ACCOUNT = "svc-opp2pay"


@dataclass
class Result:
    status: str
    reason: str = ""
    error_code: str = ""
    created: list[dict[str, Any]] = field(default_factory=list)


def is_abandoned(row: dict[str, Any]) -> bool:
    return row.get("Source") == ABANDONED_SOURCE or "-ABANDONED" in row.get("RunId", "")


def is_filled(row: dict[str, Any]) -> bool:
    return (
        (row.get("Amount") is not None and row.get("Amount", 0) > 0)
        or row.get("DueDate") is not None
        or row.get("InvoiceDate") is not None
        or row.get("ReceivedDate") is not None
        or (row.get("ReceivedAmount") is not None and row.get("ReceivedAmount", 0) > 0)
        or row.get("PaymentStatus", "請求前") != "請求前"
        or row.get("Editor", SERVICE_ACCOUNT) != SERVICE_ACCOUNT
        or row.get("HumanEditAudit", False)
    )


def mark_abandoned(row: dict[str, Any], reason: str, expected_version: int | None = None) -> bool:
    """Mark an unfilled row; version mismatch models SharePoint If-Match 412."""
    if expected_version is not None and row.get("_version", 0) != expected_version:
        return False
    if is_filled(row) or row.get("PaymentStatus") == "取消":
        return False
    row["Source"] = ABANDONED_SOURCE
    row["RunId"] = row.get("RunId", "OPP2PAY-SYNTHETIC") + "-ABANDONED-" + reason
    row["PaymentStatus"] = "取消"
    row["Memo"] = "ROLLBACK:" + reason
    row["_version"] = row.get("_version", 0) + 1
    return True


def _lookup_id(value: Any) -> Any:
    return value.get("Id") if isinstance(value, dict) else value


def run_generation(opportunity: dict[str, Any], work: dict[str, Any] | None,
                   payments: list[dict[str, Any]], *, lock_token: int,
                   current_token: int | None = None, lock_held: bool = False) -> Result:
    """Evaluate one synthetic run and append planned rows only after all guards pass."""
    # OPP2WORK is an explicit predecessor. Missing/uncommitted work is a silent skip.
    if not opportunity.get("WorkId") or not work or work.get("_committed") is not True:
        return Result("SKIPPED", "WORK_NOT_COMMITTED")
    if opportunity.get("Phase") != "7.契約" or opportunity.get("Outcome") != "成約":
        return Result("SKIPPED", "CONDITION_NOT_MET")
    if (work.get("Source") == ABANDONED_SOURCE or "-ABANDONED" in work.get("RunId", "")
            or work.get("OpportunityCode") != opportunity.get("OpportunityId")):
        return Result("STOPPED", "WORK_LINK_MISMATCH", "PAYMENT_WORK_LINK_MISMATCH")
    pairs = (("WorkId", opportunity.get("WorkId"), work.get("Id")),
             ("WorkCode", opportunity.get("WorkCode"), work.get("WorkId")),
             ("CustomerId", opportunity.get("CustomerId"), work.get("CustomerId")),
             ("CustomerCode", opportunity.get("CustomerCode"), work.get("CustomerCode")))
    for name, left, right in pairs:
        if _lookup_id(left) != _lookup_id(right):
            return Result("STOPPED", "LOOKUP_CODE_MISMATCH", "LOOKUP_CODE_MISMATCH")
    if lock_held:
        return Result("SKIPPED", "LOCK_HELD")
    if current_token is not None and lock_token != current_token:
        return Result("STOPPED", "STALE_TOKEN", "LOCK_FENCED")

    opp_id = _lookup_id(opportunity.get("Id"))
    work_code = opportunity.get("WorkCode")
    active = [p for p in payments if not is_abandoned(p) and p.get("PaymentStatus") != "取消"]
    related = [p for p in active if _lookup_id(p.get("Opportunity")) == opp_id or p.get("WorkCode") == work_code]
    if any(p.get("PaymentStatus") == "取消" and not is_abandoned(p) and
           (_lookup_id(p.get("Opportunity")) == opp_id or p.get("WorkCode") == work_code) for p in payments):
        return Result("SKIPPED", "CANCELLED_BY_OWNER", "PAYMENTS_GENERATION_SKIP")
    if related:
        manual = [p for p in related if not p.get("GenerationId")]
        if len(manual) in (1, 2) and len(manual) == len(related):
            return Result("SKIPPED", "PARTIAL", "PAYMENTS_GENERATION_SKIP")
        return Result("SKIPPED", "EXISTS_BY_WORKCODE" if all(p.get("Opportunity") is None for p in related)
                      else "EXISTS", "PAYMENTS_GENERATION_SKIP")

    estimated = opportunity.get("EstimatedAmount")
    memo = (f"EstimatedAmount from Opportunity: ¥{estimated:,}"
            if isinstance(estimated, int) and not isinstance(estimated, bool) and estimated > 0
            else "原金額未確定")
    generation = str(lock_token)
    run_id = f"OPP2PAY-SYNTHETIC-T{lock_token}"
    next_number = max([int(p["PaymentId"][4:]) for p in payments
                       if str(p.get("PaymentId", "")).startswith("PAY-") and
                       p["PaymentId"][4:].isdigit()] or [0]) + 1
    created = []
    for offset, kind in enumerate(PAYMENT_TYPES):
        row = {"PaymentId": f"PAY-{next_number + offset:04d}", "WorkId": work.get("Id"),
               "WorkCode": work.get("WorkId"), "CustomerId": opportunity.get("CustomerId"),
               "CustomerCode": opportunity.get("CustomerCode"), "Opportunity": opp_id,
               "OpportunityCode": opportunity.get("OpportunityId"), "PaymentType": kind,
               "PaymentStatus": "請求前", "Source": "Opportunity自動", "Memo": memo,
               "GenerationId": generation, "RunId": run_id, "Amount": None,
               "DueDate": None, "InvoiceDate": None, "ReceivedDate": None,
               "ReceivedAmount": None, "PaymentMethod": None, "BankAccount": None,
               "Editor": SERVICE_ACCOUNT, "_version": 1}
        created.append(row)
    payments.extend(deepcopy(created))
    return Result("CREATED", created=created)


def rollback_generation(payments: list[dict[str, Any]], generation_id: str,
                        reason: str = "FENCED") -> tuple[int, int]:
    """Mark only unfilled rows for a generation; never removes rows."""
    marked = protected = 0
    for row in payments:
        if row.get("GenerationId") != str(generation_id) or is_abandoned(row):
            continue
        if is_filled(row):
            protected += 1
        elif mark_abandoned(row, reason, row.get("_version", 0)):
            marked += 1
    return marked, protected

