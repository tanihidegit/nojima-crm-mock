"""Stdlib-only synthetic OPP2PAY transition model; no external I/O."""
from copy import deepcopy
from dataclasses import dataclass, field
import math
from typing import Any, Callable

PAYMENT_TYPES = ("契約金", "中間金", "最終金")
SERVICE_ACCOUNT = "svc-opp2pay"


@dataclass
class Result:
    status: str
    reason: str = ""
    error_code: str = ""
    created: list[dict[str, Any]] = field(default_factory=list)


def _run_id(row: dict[str, Any]) -> str:
    return row.get("RunId") or ""


def _number_is_positive(value: Any) -> bool | None:
    """Return True/False for numeric values, None for malformed unsafe values."""
    if value is None:
        return False
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value > 0


def is_abandoned(row: dict[str, Any]) -> bool:
    return "-ABANDONED" in _run_id(row) and row.get("PaymentStatus") == "取消"


def is_filled(row: dict[str, Any]) -> bool:
    amount = _number_is_positive(row.get("Amount"))
    received = _number_is_positive(row.get("ReceivedAmount"))
    return (
        amount is None or amount is True
        or row.get("DueDate") is not None
        or row.get("InvoiceDate") is not None
        or row.get("ReceivedDate") is not None
        or received is None or received is True
        or row.get("PaymentStatus", "請求前") not in ("請求前", "取消")
        or row.get("Editor", SERVICE_ACCOUNT) != SERVICE_ACCOUNT
        or row.get("HumanEditAudit", False)
    )


def mark_abandoned(row: dict[str, Any], reason: str, expected_version: int | None = None) -> bool:
    """Mark an unfilled row; version mismatch models SharePoint If-Match 412."""
    if expected_version is not None and row.get("_version", 0) != expected_version:
        return False
    if is_filled(row) or row.get("PaymentStatus") == "取消":
        return False
    row["RunId"] = (_run_id(row) or "OPP2PAY-SYNTHETIC") + "-ABANDONED-" + reason
    row["PaymentStatus"] = "取消"
    row["Memo"] = "ROLLBACK:" + reason
    row["_version"] = row.get("_version", 0) + 1
    return True


def _lookup_id(value: Any) -> Any:
    return value.get("Id") if isinstance(value, dict) else value


def acquire_payments_lock(opportunity: dict[str, Any], owner: str) -> int | None:
    """Acquire the synthetic lock and monotonically increment its fencing token."""
    if opportunity.get("PaymentsCreationLock"):
        return None
    token = opportunity.get("PaymentsLockToken", 0)
    if isinstance(token, bool) or not isinstance(token, int) or token < 0:
        raise ValueError("PaymentsLockToken must be a non-negative integer")
    token += 1
    opportunity["PaymentsLockToken"] = token
    opportunity["PaymentsCreationLock"] = owner
    return token


def release_payments_lock(opportunity: dict[str, Any], owner: str, token: int) -> bool:
    """Release only the owned lock; preserve monotonic token and OPP2WORK fields."""
    if opportunity.get("PaymentsCreationLock") != owner or opportunity.get("PaymentsLockToken") != token:
        return False
    opportunity["PaymentsCreationLock"] = None
    return True


def _positive_integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _generation(value: Any) -> int | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isascii() and value.isdigit():
        return int(value)
    return None


def _related(row: dict[str, Any], opp_id: Any, work_code: Any) -> bool:
    return ((opp_id is not None and _lookup_id(row.get("Opportunity")) == opp_id)
            or (work_code is not None and row.get("WorkCode") == work_code))


def _next_payment_number(payments: list[dict[str, Any]]) -> int:
    numbers = []
    for row in payments:
        payment_id = row.get("PaymentId")
        if (isinstance(payment_id, str) and payment_id.startswith("PAY-")
                and payment_id[4:].isascii() and payment_id[4:].isdigit()):
            numbers.append(int(payment_id[4:]))
    return max(numbers or [0]) + 1


def _create_rows(opportunity: dict[str, Any], work: dict[str, Any], lock_token: int,
                 payments: list[dict[str, Any]], kinds: list[str]) -> list[dict[str, Any]]:
    estimated = opportunity.get("EstimatedAmount")
    memo = (f"EstimatedAmount from Opportunity: ¥{estimated:,}"
            if _positive_integer(estimated) else "原金額未確定")
    generation = str(lock_token)
    run_id = f"OPP2PAY-SYNTHETIC-T{lock_token}"
    next_number = _next_payment_number(payments)
    created = []
    for offset, kind in enumerate(kinds):
        row = {"PaymentId": f"PAY-{next_number + offset:04d}", "WorkId": _lookup_id(opportunity.get("WorkId")),
               "WorkCode": work.get("WorkId"), "CustomerId": _lookup_id(opportunity.get("CustomerId")),
               "CustomerCode": opportunity.get("CustomerCode"), "Opportunity": _lookup_id(opportunity.get("Id")),
               "OpportunityCode": opportunity.get("OpportunityId"), "PaymentType": kind,
               "PaymentStatus": "請求前", "Source": "Opportunity自動", "Memo": memo,
               "GenerationId": generation, "RunId": run_id, "Amount": None,
               "DueDate": None, "InvoiceDate": None, "ReceivedDate": None,
               "ReceivedAmount": None, "PaymentMethod": None, "BankAccount": None,
               "Editor": SERVICE_ACCOUNT, "_version": 1}
        created.append(row)
    payments.extend(deepcopy(created))
    return created


def run_generation(opportunity: dict[str, Any], work: dict[str, Any] | None,
                   payments: list[dict[str, Any]], *, lock_token: int,
                   current_token: int | None = None, lock_held: bool = False,
                   predecessor_token: int | None = None) -> Result:
    """Evaluate one synthetic run and append planned rows only after all guards pass."""
    if not opportunity.get("WorkId"):
        return Result("SKIPPED", "WORK_NOT_COMMITTED")
    if work is None:
        return Result("STOPPED", "WORK_LINK_MISMATCH", "PAYMENT_WORK_LINK_MISMATCH")
    if work.get("_committed") is not True:
        return Result("SKIPPED", "WORK_NOT_COMMITTED")
    if opportunity.get("Phase") != "7.契約" or opportunity.get("Outcome") != "成約":
        return Result("SKIPPED", "CONDITION_NOT_MET")
    if (work.get("Source") == "Opportunity転記(廃棄)" or "-ABANDONED" in _run_id(work)
            or work.get("OpportunityCode") != opportunity.get("OpportunityId")):
        return Result("STOPPED", "WORK_LINK_MISMATCH", "PAYMENT_WORK_LINK_MISMATCH")

    customer_id = _lookup_id(opportunity.get("CustomerId"))
    customer_code = opportunity.get("CustomerCode")
    if customer_id is None or customer_code in (None, ""):
        return Result("STOPPED", "CUSTOMER_MISSING", "CUSTOMER_MISSING")
    work_id = _lookup_id(opportunity.get("WorkId"))
    pairs = ((work_id, _lookup_id(work.get("Id"))),
             (customer_id, _lookup_id(work.get("Customer"))),
             (customer_code, work.get("CustomerCode")))
    if any(left != right for left, right in pairs):
        return Result("STOPPED", "LOOKUP_CODE_MISMATCH", "LOOKUP_CODE_MISMATCH")
    if lock_held:
        return Result("SKIPPED", "LOCK_HELD")
    # current_token omission means the caller's token is the observed token.
    if current_token is not None and lock_token != current_token:
        opp_id = _lookup_id(opportunity.get("Id"))
        work_code = work.get("WorkId")
        for row in payments:
            if (_related(row, opp_id, work_code)
                    and _generation(row.get("GenerationId")) == lock_token
                    and row.get("PaymentStatus") != "取消" and not is_filled(row)):
                mark_abandoned(row, "FENCED", row.get("_version", 0))
        return Result("STOPPED", "LOCK_FENCED", "LOCK_FENCED")

    opp_id = _lookup_id(opportunity.get("Id"))
    work_code = work.get("WorkId")
    related = [p for p in payments if _related(p, opp_id, work_code)]
    active = [p for p in related if p.get("PaymentStatus") != "取消" and not is_abandoned(p)]
    owner_cancel = [p for p in related if p.get("PaymentStatus") == "取消" and not is_abandoned(p)]
    if active:
        # Manual rows are authoritative and never auto-completed when they are partial.
        if any(p.get("GenerationId") not in (None, "") and _generation(p.get("GenerationId")) is None
               for p in active):
            return Result("SKIPPED", "INCONSISTENT", "PAYMENTS_PROTECT_FILLED_ROW")
        manual = [p for p in active if p.get("GenerationId") in (None, "")]
        generated = [p for p in active if p.get("GenerationId") not in (None, "")]
        if any(_generation(p.get("GenerationId")) > lock_token for p in generated):
            for row in generated:
                if _generation(row.get("GenerationId")) == lock_token and not is_filled(row):
                    mark_abandoned(row, "FENCED", row.get("_version", 0))
            return Result("STOPPED", "LOCK_FENCED", "LOCK_FENCED")
        if all(_lookup_id(p.get("Opportunity")) is None for p in active):
            return Result("SKIPPED", "EXISTS_BY_WORKCODE", "PAYMENTS_GENERATION_SKIP")
        if manual and not generated:
            return Result("SKIPPED", "PARTIAL" if len(manual) < 3 else "EXISTS",
                          "PAYMENTS_GENERATION_SKIP")

        # A same-token retry keeps its own partial rows and creates only uncovered types.
        keep = list(manual)
        previous = [p for p in generated if _generation(p.get("GenerationId")) < lock_token]
        own = [p for p in generated if _generation(p.get("GenerationId")) == lock_token]
        previous_by_generation: dict[int, list[dict[str, Any]]] = {}
        for row in previous:
            previous_by_generation.setdefault(_generation(row.get("GenerationId")), []).append(row)
        expired_rows = [p for p in previous if predecessor_token is not None
                        and _generation(p.get("GenerationId")) == predecessor_token]
        nonexpired_rows = [p for p in previous if p not in expired_rows]
        nonexpired_coverage = {p.get("PaymentType") for p in nonexpired_rows if p.get("PaymentType") in PAYMENT_TYPES}
        if set(PAYMENT_TYPES).issubset(nonexpired_coverage):
            # A committed prior mixed-generation set remains authoritative.
            keep.extend(nonexpired_rows)
        else:
            for generation_id, generation_rows in previous_by_generation.items():
                if predecessor_token is not None and generation_id == predecessor_token:
                    continue
                generation_coverage = {p.get("PaymentType") for p in generation_rows
                                       if p.get("PaymentType") in PAYMENT_TYPES}
                is_complete = set(PAYMENT_TYPES).issubset(generation_coverage)
                for row in generation_rows:
                    if is_complete:
                        keep.append(row)
                    elif is_filled(row):
                        keep.append(row)
                    else:
                        mark_abandoned(row, "FENCED", row.get("_version", 0))
        # The directly expired holder is invalidated independently, even if complete.
        for row in expired_rows:
            if is_filled(row):
                keep.append(row)
            else:
                mark_abandoned(row, "FENCED", row.get("_version", 0))
        keep.extend(own)

        counts: dict[str, int] = {}
        for row in keep:
            kind = row.get("PaymentType")
            if kind in PAYMENT_TYPES:
                counts[kind] = counts.get(kind, 0) + 1
        if any(count > 1 for count in counts.values()):
            return Result("SKIPPED", "INCONSISTENT", "PAYMENTS_PROTECT_FILLED_ROW")
        estimate = opportunity.get("EstimatedAmount")
        retained_amounts = [p.get("Amount") for p in keep if is_filled(p) and _number_is_positive(p.get("Amount")) is True]
        if (_positive_integer(estimate) and retained_amounts
                and sum(retained_amounts) > estimate):
            return Result("SKIPPED", "INCONSISTENT", "PAYMENTS_PROTECT_FILLED_ROW")

        missing = [kind for kind in PAYMENT_TYPES if kind not in counts]
        if not missing:
            prior_filled = [p for p in previous if is_filled(p)]
            if len(prior_filled) == 3 and not manual and not own:
                return Result("SKIPPED", "ALL_FILLED", "PAYMENTS_FENCED_ALL_FILLED")
            return Result("SKIPPED", "EXISTS", "PAYMENTS_GENERATION_SKIP")
        if previous and any(is_filled(p) for p in previous):
            result = Result("CREATED", "PROTECTED_PRIOR_GENERATION", "PAYMENTS_PROTECT_FILLED_ROW")
        else:
            result = Result("CREATED", "RESUMED_GENERATION" if own else "REPLACED_PRIOR_GENERATION")
        result.created = _create_rows(opportunity, work, lock_token, payments, missing)
        return result

    if owner_cancel:
        return Result("SKIPPED", "CANCELLED_BY_OWNER", "PAYMENTS_GENERATION_SKIP")
    created = _create_rows(opportunity, work, lock_token, payments, list(PAYMENT_TYPES))
    return Result("CREATED", created=created)


def rollback_generation(payments: list[dict[str, Any]], generation_id: str | int,
                        reason: str = "FENCED", *,
                        before_update: Callable[[dict[str, Any]], None] | None = None) -> tuple[int, int]:
    """Mark only unfilled rows of a numeric generation; retries simulated 412s safely."""
    target_generation = _generation(generation_id)
    if target_generation is None:
        return 0, 0
    marked = protected = 0
    for row in payments:
        if _generation(row.get("GenerationId")) != target_generation or is_abandoned(row):
            continue
        for attempt in range(3):
            version = row.get("_version", 0)
            if before_update is not None:
                before_update(row)
            if mark_abandoned(row, reason, version):
                marked += 1
                break
            # On a 412, reread and re-evaluate. If the current data is protected,
            # retain the row; otherwise retry with the latest version.
            if row.get("_version", 0) == version:
                if is_filled(row):
                    protected += 1
                break
            if is_filled(row):
                protected += 1
                break
            if attempt == 2:
                protected += 1
    return marked, protected
