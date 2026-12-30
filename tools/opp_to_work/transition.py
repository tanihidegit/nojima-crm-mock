"""Opportunity -> WorkHistory transition, idempotency, fencing, sweep, and rollback engine.

Implements docs/flows/opportunity_to_work_transition.md and
docs/flows/opportunity_to_work_rollback.md strictly against the local in-memory
SandboxStore (synthetic data only; zero network, zero SharePoint, zero credentials).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

from .store import (
    JST,
    LOCK_PREVIEW_ERROR_CODES,
    SERVICE_ACTOR_NAME,
    PreconditionFailedError,
    SandboxStore,
    StoreOperationError,
)

WORK_CATEGORY_TO_TYPE: Dict[str, str] = {
    "新築工事": "新築",
    "リフォーム工事(100万円以上)": "内装リフォーム",
    "増改築工事": "増改築",
    "大規模リノベーション": "増改築",
}
EXCLUDED_WORK_CATEGORIES = frozenset({"小口工事(100万円未満)"})

ABANDONED_SUFFIXES = ("-ABANDONED", "-ABANDONED-SWEEP", "-ABANDONED-WONRACE")
ABANDONED_SOURCE = "Opportunity転記(廃棄)"
DEFAULT_LOCK_TTL_SECONDS = 600  # 10 minutes (§7.1)
DEFAULT_BACKOFF_SECONDS = (1, 2, 3)  # N=3 (§7.1.1)
SWEEP_MIN_AGE = timedelta(hours=24)  # §7.1.3


@dataclass
class TransitionResult:
    status: str  # CREATED | RECOVERED_WRITEBACK | COMMITTED | SKIPPED_* | LOCK_HELD | LOCK_FENCED | WRITE_OBSOLETE | DUPLICATE_DETECTED | FAILED
    opportunity_id: str
    work_sp_id: Optional[int] = None
    work_id: Optional[str] = None
    run_id: Optional[str] = None
    lock_token: Optional[int] = None
    error_code: Optional[str] = None
    warning_code: Optional[str] = None
    activity_log_ids: List[int] = field(default_factory=list)
    backoff_seconds: List[int] = field(default_factory=list)
    duplicate_work_ids: List[str] = field(default_factory=list)
    abandoned_work_id: Optional[str] = None


@dataclass
class SweepReport:
    stage: int
    marked_work_ids: List[str] = field(default_factory=list)
    skipped_adopted_work_ids: List[str] = field(default_factory=list)
    deleted_work_ids: List[str] = field(default_factory=list)
    blocked_referenced_work_ids: List[str] = field(default_factory=list)
    stage1_awaiting_stage2: List[str] = field(default_factory=list)
    stage2_delete_candidates: List[str] = field(default_factory=list)


@dataclass
class RollbackCandidate:
    work_sp_id: int
    work_id: str
    opportunity_code: str
    run_id: str
    classification: str  # SAFE_TO_DELETE | KEEP_AND_RECONCILE
    reasons: List[str] = field(default_factory=list)


@dataclass
class RollbackResult:
    status: str  # ROLLED_BACK | REFUSED_PROGRESSED | NOT_FOUND
    work_id: Optional[str] = None
    opportunity_id: Optional[str] = None
    recycle_bin_id: Optional[int] = None
    activity_log_id: Optional[int] = None
    reasons: List[str] = field(default_factory=list)


# --------------------------------------------------------- helpers
def is_abandoned_work(work_item: Dict[str, Any]) -> bool:
    if work_item.get("Source") == ABANDONED_SOURCE:
        return True
    run_id = work_item.get("RunId") or ""
    return any(run_id.endswith(suffix) for suffix in ABANDONED_SUFFIXES)


def is_adopted_work(work_item: Dict[str, Any]) -> bool:
    run_id = work_item.get("RunId") or ""
    return "-ADOPTED-T" in run_id


def parse_lock(lock_value: Optional[str]) -> Optional[Tuple[str, datetime]]:
    if not lock_value or "|" not in lock_value:
        return None
    holder, expires_raw = lock_value.rsplit("|", 1)
    try:
        expires_dt = datetime.fromisoformat(expires_raw)
    except ValueError:
        return None
    if expires_dt.tzinfo is None:
        expires_dt = expires_dt.replace(tzinfo=JST)
    return holder, expires_dt


def _format_run_id(now: datetime, run_suffix: Optional[str] = None) -> str:
    jst_now = now.astimezone(JST)
    base = f"OPP2WORK-{jst_now.strftime('%Y%m%d%H%M%S')}"
    return f"{base}-{run_suffix}" if run_suffix else base


def _log_activity(
    store: SandboxStore,
    *,
    opp: Dict[str, Any],
    error_code: str,
    run_id: Optional[str],
    work_sp_id: Optional[int] = None,
    title_override: Optional[str] = None,
    summary_override: Optional[str] = None,
) -> Optional[int]:
    """Write a PII-free ActivityLogs entry (§8, §8.1, §9) and structured audit event."""
    opp_id = opp.get("OpportunityId") or f"ITEM-{opp.get('Id')}"
    work_key: Optional[str] = None
    valid_work_sp_id: Optional[int] = None
    if work_sp_id is not None:
        w = store.get_item("WorkHistory", work_sp_id)
        if w is not None:
            valid_work_sp_id = work_sp_id
            work_key = w.get("WorkId")

    store.record_audit_event(
        event="ACTIVITY_LOG",
        opportunity_id=opp_id,
        error_code=error_code,
        work_id=work_key,
        run_id=run_id,
    )

    cust_sp_id = opp.get("CustomerId")
    if cust_sp_id is None or store.get_item("CustomersV1", cust_sp_id) is None:
        return None

    act_type = (
        "PropertyIssue"
        if store.has_property_issue_activity_type
        and error_code in ("PROPERTY_REQUIRED", "PROPERTY_EMPTY", "PROPERTY_NOT_FOUND")
        else "その他"
    )
    summary = summary_override or f"[OPP2WORK] {opp_id} ErrorCode={error_code} RunId={run_id or '-'}"
    if work_key and work_key not in summary:
        summary = f"{summary} WorkId={work_key}"

    payload: Dict[str, Any] = {
        "Title": title_override or f"商談→工事 遷移失敗 {opp_id}",
        "ActivityType": act_type,
        "ActivityDateTime": store.now().astimezone(JST).strftime("%Y-%m-%dT%H:%M:%S"),
        "AssignedTo": store.ensure_user(SERVICE_ACTOR_NAME),
        "CustomerId": cust_sp_id,
        "WorkId": valid_work_sp_id,
        "Summary": summary,
        "Outcome": "その他",
    }
    if error_code in store.error_code_choices:
        payload["ErrorCode"] = error_code

    created = store.create_item("ActivityLogs", payload)
    return created["Id"]


def _validate_customer_and_property(
    store: SandboxStore, opp: Dict[str, Any]
) -> Tuple[Optional[Dict[str, Any]], Optional[int], Optional[str], Optional[str], Optional[str]]:
    """Validate §6 key invariants.

    Returns (customer_item, prop_sp_id, prop_code, warning_code, error_code).
    The schema keeps Property optional for legacy rows; this gate rejects unresolved
    or inconsistent property references before any new WorkHistory item is created.
    """
    cust_sp_id = opp.get("CustomerId")
    cust_code = (opp.get("CustomerCode") or "").strip()
    if cust_sp_id is None or not cust_code:
        return None, None, None, None, "CUSTOMER_MISSING"
    customer = store.get_item("CustomersV1", cust_sp_id)
    if customer is None or customer.get("CustomerId") != cust_code:
        return None, None, None, None, "CUSTOMER_MISSING"

    prop_sp_id = opp.get("Property")
    prop_code = (opp.get("PropertyCode") or "").strip()

    if prop_sp_id is None and not prop_code:
        return customer, None, None, None, "PROPERTY_REQUIRED"

    if prop_sp_id is None and prop_code:
        by_code = store.get_by_key("Properties", prop_code)
        if by_code is None:
            return customer, None, None, None, "PROPERTY_NOT_FOUND"
        if by_code.get("Customer") != customer["Id"] or by_code.get("CustomerCode") != cust_code:
            return customer, None, None, None, "PROPERTY_CUSTOMER_MISMATCH"
        # Lookup and Code must both be set to the same target before creating the Work.
        return customer, None, None, None, "PROPERTY_REQUIRED"

    # prop_sp_id is set
    prop = store.get_item("Properties", prop_sp_id)
    if prop is None:
        return customer, None, None, None, "PROPERTY_NOT_FOUND"

    if prop.get("Customer") != customer["Id"] or prop.get("CustomerCode") != cust_code:
        return customer, None, None, None, "PROPERTY_CUSTOMER_MISMATCH"

    if prop_code and prop.get("PropertyId") != prop_code:
        # Stale/mismatched PropertyCode vs Lookup target -> stop before create (§6).
        return customer, None, None, None, "PROPERTY_NOT_FOUND"

    if not prop_code:
        return customer, None, None, None, "PROPERTY_REQUIRED"

    return customer, prop["Id"], prop["PropertyId"], None, None


def _build_work_payload(
    store: SandboxStore,
    opp: Dict[str, Any],
    customer: Dict[str, Any],
    prop_sp_id: Optional[int],
    prop_code: Optional[str],
    run_id: str,
) -> Dict[str, Any]:
    work_category = opp["WorkCategory"]
    work_type = WORK_CATEGORY_TO_TYPE[work_category]
    contract_signed_on = store.now().astimezone(JST).strftime("%Y-%m-%d")
    return {
        "Title": f"【{work_category}】{customer['Title']} / {opp['OpportunityId']}",
        "WorkId": store.next_work_id(),
        "Customer": customer["Id"],
        "CustomerCode": customer["CustomerId"],
        "Property": prop_sp_id,
        "PropertyCode": prop_code,
        "WorkClass": "通常",
        "WorkType": work_type,
        "WorkStatus": "デザイナー打合せ開始",
        "Amount": opp.get("EstimatedAmount"),
        "AssignedTo": opp.get("SalesOwner"),
        "Source": "Opportunity転記",
        "RunId": run_id,
        "OpportunityPhase": opp["Phase"],
        "OpportunityExpectedCloseOn": opp.get("ExpectedCloseOn"),
        "ContractStatus": "本契約",
        "ContractSignedOn": contract_signed_on,
        "Opportunity": opp["Id"],
        "OpportunityCode": opp["OpportunityId"],
    }


def _find_work_by_opportunity(store: SandboxStore, opp_id: str) -> List[Dict[str, Any]]:
    return store.list_items("WorkHistory", lambda w: w.get("OpportunityCode") == opp_id)


def _mark_work_abandoned(
    store: SandboxStore,
    work_sp_id: int,
    expected_etag: str,
    suffix: str,
) -> Tuple[bool, Optional[Dict[str, Any]]]:
    """Mark a WorkHistory row abandoned via row-ETag If-Match (§7.1.2).

    Returns (abandoned_ok, latest_work_item). Never deletes. Never overwrites an -ADOPTED- row.
    """
    current = store.get_item("WorkHistory", work_sp_id)
    if current is None:
        return False, None
    if is_adopted_work(current):
        return False, current
    if is_abandoned_work(current):
        return True, current

    new_run_id = f"{current.get('RunId') or 'OPP2WORK'}{suffix}"
    patch: Dict[str, Any] = {"RunId": new_run_id}
    if store.has_abandoned_source:
        patch["Source"] = ABANDONED_SOURCE

    try:
        updated = store.update_item("WorkHistory", work_sp_id, patch, if_match=expected_etag)
        return True, updated
    except PreconditionFailedError:
        refreshed = store.get_item("WorkHistory", work_sp_id)
        if refreshed is None or is_adopted_work(refreshed):
            return False, refreshed
        if is_abandoned_work(refreshed):
            return True, refreshed
        # Row changed for a non-adopt reason; retry once with refreshed ETag.
        retry_run_id = f"{refreshed.get('RunId') or 'OPP2WORK'}{suffix}"
        retry_patch: Dict[str, Any] = {"RunId": retry_run_id}
        if store.has_abandoned_source:
            retry_patch["Source"] = ABANDONED_SOURCE
        try:
            updated = store.update_item(
                "WorkHistory", work_sp_id, retry_patch, if_match=refreshed["_etag"]
            )
            return True, updated
        except PreconditionFailedError:
            final_row = store.get_item("WorkHistory", work_sp_id)
            return False, final_row


def _release_own_lock_if_held(
    store: SandboxStore, opp_sp_id: int, my_token: int, holder_id: str
) -> None:
    """Release our own WorkCreationLock via conditional If-Match, never touching another holder's lock."""
    cur = store.get_item("Opportunities", opp_sp_id)
    if cur is None:
        return
    parsed = parse_lock(cur.get("WorkCreationLock"))
    if parsed is None or parsed[0] != holder_id or cur.get("LockToken") != my_token:
        return
    try:
        store.update_item(
            "Opportunities",
            opp_sp_id,
            {"WorkCreationLock": ""},
            if_match=cur["_etag"],
            allow_dangling_lookup=True,
        )
    except (PreconditionFailedError, StoreOperationError):
        pass


# --------------------------------------------------------- main transition entry
def run_opportunity_to_work(
    store: SandboxStore,
    opp_sp_id: int,
    *,
    system: str = "F1",
    phase_or_outcome_changed: bool = True,
    run_suffix: Optional[str] = None,
    lock_ttl_seconds: int = DEFAULT_LOCK_TTL_SECONDS,
    backoff_schedule: Tuple[int, ...] = DEFAULT_BACKOFF_SECONDS,
    use_lock: Optional[bool] = None,
    on_after_lock: Optional[Callable[[Dict[str, Any], int], None]] = None,
    on_after_create_before_l4: Optional[Callable[[Dict[str, Any]], None]] = None,
    on_before_writeback: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> TransitionResult:
    """Execute Opportunity -> WorkHistory transition for one Opportunity item."""
    opp = store.get_item("Opportunities", opp_sp_id)
    if opp is None:
        return TransitionResult(
            status="FAILED",
            opportunity_id=f"ITEM-{opp_sp_id}",
            error_code="OPPORTUNITY_NOT_FOUND",
        )
    opp_id = opp["OpportunityId"]

    # §3 Trigger conditions
    if opp.get("Phase") != "7.契約" or opp.get("Outcome") != "成約":
        return TransitionResult(status="SKIPPED_CONDITION", opportunity_id=opp_id)

    # §3-2 & §3-4 Idempotency guard (already linked -> skip without log)
    if opp.get("WorkId") is not None:
        return TransitionResult(
            status="SKIPPED_ALREADY_LINKED",
            opportunity_id=opp_id,
            work_sp_id=opp["WorkId"],
        )
    if not phase_or_outcome_changed and opp.get("WorkId") is not None:
        return TransitionResult(
            status="SKIPPED_ALREADY_LINKED",
            opportunity_id=opp_id,
            work_sp_id=opp["WorkId"],
        )

    work_category = opp.get("WorkCategory") or ""
    if work_category in EXCLUDED_WORK_CATEGORIES:
        return TransitionResult(status="SKIPPED_OUT_OF_SCOPE", opportunity_id=opp_id)
    if work_category not in WORK_CATEGORY_TO_TYPE:
        return TransitionResult(status="SKIPPED_UNKNOWN_CATEGORY", opportunity_id=opp_id)

    base_run_id = _format_run_id(store.now(), run_suffix)

    should_use_lock = store.has_lock_columns if use_lock is None else use_lock
    if should_use_lock:
        if not store.has_lock_columns:
            raise ValueError("use_lock=True requires Opportunities.WorkCreationLock and LockToken in schema")
        return _run_with_atomic_lock(
            store,
            opp_sp_id,
            opp_id=opp_id,
            system=system,
            base_run_id=base_run_id,
            lock_ttl_seconds=lock_ttl_seconds,
            backoff_schedule=backoff_schedule,
            on_after_lock=on_after_lock,
            on_after_create_before_l4=on_after_create_before_l4,
            on_before_writeback=on_before_writeback,
        )
    return _run_fallback_g1_g5(
        store,
        opp_sp_id,
        opp_id=opp_id,
        base_run_id=base_run_id,
        on_after_create_before_l4=on_after_create_before_l4,
        on_before_writeback=on_before_writeback,
    )


def _run_fallback_g1_g5(
    store: SandboxStore,
    opp_sp_id: int,
    *,
    opp_id: str,
    base_run_id: str,
    on_after_create_before_l4: Optional[Callable[[Dict[str, Any]], None]] = None,
    on_before_writeback: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> TransitionResult:
    """Fallback G1-G5 flow for current committed lists.json (without lock columns)."""
    logs: List[int] = []

    # G1: Re-fetch Opportunity and re-check Phase/Outcome
    opp = store.get_item("Opportunities", opp_sp_id)
    if opp is None or opp.get("Phase") != "7.契約" or opp.get("Outcome") != "成約":
        return TransitionResult(status="SKIPPED_CONDITION", opportunity_id=opp_id)

    # G2: Re-check WorkId
    if opp.get("WorkId") is not None:
        return TransitionResult(
            status="SKIPPED_ALREADY_LINKED",
            opportunity_id=opp_id,
            work_sp_id=opp["WorkId"],
        )

    # G3: Pre-create search by OpportunityCode (§5 / C4 write-back recovery)
    existing_active = [w for w in _find_work_by_opportunity(store, opp_id) if not is_abandoned_work(w)]
    if len(existing_active) > 1:
        lid = _log_activity(
            store,
            opp=opp,
            error_code="DUPLICATE_WORKID",
            run_id=base_run_id,
            summary_override=(
                f"[OPP2WORK] {opp_id} ErrorCode=DUPLICATE_WORKID "
                f"ActiveMatches={len(existing_active)} ManualReconciliationRequired RunId={base_run_id}"
            ),
        )
        if lid is not None:
            logs.append(lid)
        return TransitionResult(
            status="DUPLICATE_DETECTED",
            opportunity_id=opp_id,
            run_id=base_run_id,
            error_code="DUPLICATE_WORKID",
            activity_log_ids=logs,
            duplicate_work_ids=sorted(w["WorkId"] for w in existing_active),
        )
    if existing_active:
        canonical = existing_active[0]
        if on_before_writeback:
            on_before_writeback(canonical)
        try:
            store.update_item(
                "Opportunities",
                opp_sp_id,
                {"WorkId": canonical["Id"]},
                allow_dangling_lookup=True,
            )
        except StoreOperationError:
            lid = _log_activity(
                store, opp=opp, error_code="WRITEBACK_FAILED", run_id=base_run_id, work_sp_id=canonical["Id"]
            )
            if lid is not None:
                logs.append(lid)
            return TransitionResult(
                status="FAILED",
                opportunity_id=opp_id,
                work_sp_id=canonical["Id"],
                work_id=canonical["WorkId"],
                run_id=base_run_id,
                error_code="WRITEBACK_FAILED",
                activity_log_ids=logs,
            )
        return TransitionResult(
            status="RECOVERED_WRITEBACK",
            opportunity_id=opp_id,
            work_sp_id=canonical["Id"],
            work_id=canonical["WorkId"],
            run_id=base_run_id,
            activity_log_ids=logs,
        )

    # §6 Validation
    customer, prop_sp_id, prop_code, warning_code, error_code = _validate_customer_and_property(store, opp)
    if error_code is not None:
        lid = _log_activity(store, opp=opp, error_code=error_code, run_id=base_run_id)
        if lid is not None:
            logs.append(lid)
        return TransitionResult(
            status="FAILED",
            opportunity_id=opp_id,
            run_id=base_run_id,
            error_code=error_code,
            activity_log_ids=logs,
        )

    # G4: Create WorkHistory -> Write-back Opportunities.WorkId
    work_payload = _build_work_payload(store, opp, customer, prop_sp_id, prop_code, base_run_id)
    try:
        created_work = store.create_item("WorkHistory", work_payload)
    except StoreOperationError:
        lid = _log_activity(store, opp=opp, error_code="CREATE_FAILED", run_id=base_run_id)
        if lid is not None:
            logs.append(lid)
        return TransitionResult(
            status="FAILED",
            opportunity_id=opp_id,
            run_id=base_run_id,
            error_code="CREATE_FAILED",
            activity_log_ids=logs,
        )

    if warning_code is not None:
        lid = _log_activity(
            store,
            opp=opp,
            error_code=warning_code,
            run_id=base_run_id,
            work_sp_id=created_work["Id"],
            title_override=f"商談→工事 物件確認 {opp_id}",
        )
        if lid is not None:
            logs.append(lid)

    if on_after_create_before_l4:
        on_after_create_before_l4(created_work)

    if on_before_writeback:
        on_before_writeback(created_work)

    try:
        store.update_item(
            "Opportunities",
            opp_sp_id,
            {"WorkId": created_work["Id"]},
            allow_dangling_lookup=True,
        )
    except StoreOperationError:
        lid = _log_activity(
            store,
            opp=opp,
            error_code="WRITEBACK_FAILED",
            run_id=base_run_id,
            work_sp_id=created_work["Id"],
        )
        if lid is not None:
            logs.append(lid)
        return TransitionResult(
            status="FAILED",
            opportunity_id=opp_id,
            work_sp_id=created_work["Id"],
            work_id=created_work["WorkId"],
            run_id=base_run_id,
            error_code="WRITEBACK_FAILED",
            warning_code=warning_code,
            activity_log_ids=logs,
        )

    # G5: Post-create duplicate detection fails closed; an operator must reconcile all active rows.
    post_active = [w for w in _find_work_by_opportunity(store, opp_id) if not is_abandoned_work(w)]
    if len(post_active) >= 2:
        current_opp = store.get_item("Opportunities", opp_sp_id)
        if current_opp is not None and current_opp.get("WorkId") in {w["Id"] for w in post_active}:
            try:
                store.update_item(
                    "Opportunities",
                    opp_sp_id,
                    {"WorkId": None},
                    if_match=current_opp["_etag"],
                    allow_dangling_lookup=True,
                )
            except StoreOperationError:
                # The row changed after the read; preserve the concurrent WorkId and leave reconciliation to an operator.
                pass
        lid = _log_activity(
            store,
            opp=opp,
            error_code="DUPLICATE_WORKID",
            run_id=base_run_id,
            summary_override=(
                f"[OPP2WORK] {opp_id} ErrorCode=DUPLICATE_WORKID "
                f"ActiveMatches={len(post_active)} ManualReconciliationRequired RunId={base_run_id}"
            ),
        )
        if lid is not None:
            logs.append(lid)
        return TransitionResult(
            status="DUPLICATE_DETECTED",
            opportunity_id=opp_id,
            work_sp_id=None,
            work_id=None,
            run_id=base_run_id,
            error_code="DUPLICATE_WORKID",
            warning_code=warning_code,
            activity_log_ids=logs,
            duplicate_work_ids=sorted(w["WorkId"] for w in post_active),
        )

    return TransitionResult(
        status="CREATED",
        opportunity_id=opp_id,
        work_sp_id=created_work["Id"],
        work_id=created_work["WorkId"],
        run_id=base_run_id,
        warning_code=warning_code,
        activity_log_ids=logs,
    )


def _run_with_atomic_lock(
    store: SandboxStore,
    opp_sp_id: int,
    *,
    opp_id: str,
    system: str,
    base_run_id: str,
    lock_ttl_seconds: int,
    backoff_schedule: Tuple[int, ...],
    on_after_lock: Optional[Callable[[Dict[str, Any], int], None]],
    on_after_create_before_l4: Optional[Callable[[Dict[str, Any]], None]],
    on_before_writeback: Optional[Callable[[Dict[str, Any]], None]],
) -> TransitionResult:
    """Standard §7.1 L1-L5 atomic lock + LockToken fencing + §7.1.1 412 branching."""
    holder_id = f"{system}:{base_run_id}"
    logs: List[int] = []
    backoffs: List[int] = []
    max_retries = len(backoff_schedule)

    # ---------------- L1 / L2: Read & Atomic Lock Acquire / Expired Takeover
    my_token: Optional[int] = None
    opp: Optional[Dict[str, Any]] = None
    l2_retries = 0
    while True:
        opp = store.get_item("Opportunities", opp_sp_id)
        if opp is None or opp.get("Phase") != "7.契約" or opp.get("Outcome") != "成約":
            return TransitionResult(status="SKIPPED_CONDITION", opportunity_id=opp_id)
        if opp.get("WorkId") is not None:
            return TransitionResult(
                status="SKIPPED_ALREADY_LINKED",
                opportunity_id=opp_id,
                work_sp_id=opp["WorkId"],
            )

        now = store.now()
        parsed_lock = parse_lock(opp.get("WorkCreationLock"))
        if parsed_lock is not None and now < parsed_lock[1]:
            return TransitionResult(
                status="LOCK_HELD",
                opportunity_id=opp_id,
                run_id=base_run_id,
                error_code="LOCK_HELD",
                backoff_seconds=backoffs,
            )

        current_token = int(opp.get("LockToken") or 0)
        next_token = current_token + 1  # Mandatory +1 even on expired lock takeover (C3f)
        expires_at = now + timedelta(seconds=lock_ttl_seconds)
        lock_value = f"{holder_id}|{expires_at.isoformat()}"

        try:
            opp = store.update_item(
                "Opportunities",
                opp_sp_id,
                {"WorkCreationLock": lock_value, "LockToken": next_token},
                if_match=opp["_etag"],
                allow_dangling_lookup=True,
            )
            my_token = next_token
            break
        except PreconditionFailedError:
            refreshed = store.get_item("Opportunities", opp_sp_id)
            if refreshed is None:
                return TransitionResult(status="FAILED", opportunity_id=opp_id, error_code="OPPORTUNITY_NOT_FOUND")
            if refreshed.get("WorkId") is not None:
                return TransitionResult(
                    status="SKIPPED_ALREADY_LINKED",
                    opportunity_id=opp_id,
                    work_sp_id=refreshed["WorkId"],
                    backoff_seconds=backoffs,
                )
            refreshed_lock = parse_lock(refreshed.get("WorkCreationLock"))
            if refreshed_lock is not None and store.now() < refreshed_lock[1]:
                return TransitionResult(
                    status="LOCK_HELD",
                    opportunity_id=opp_id,
                    run_id=base_run_id,
                    error_code="LOCK_HELD",
                    backoff_seconds=backoffs,
                )
            if l2_retries < max_retries:
                backoffs.append(backoff_schedule[l2_retries])
                l2_retries += 1
                continue
            lid = _log_activity(store, opp=refreshed, error_code="WRITEBACK_FAILED", run_id=base_run_id)
            if lid is not None:
                logs.append(lid)
            return TransitionResult(
                status="FAILED",
                opportunity_id=opp_id,
                run_id=base_run_id,
                error_code="WRITEBACK_FAILED",
                activity_log_ids=logs,
                backoff_seconds=backoffs,
            )

    assert my_token is not None and opp is not None
    run_id_with_token = f"{base_run_id}-T{my_token}"
    if on_after_lock:
        on_after_lock(opp, my_token)

    # ---------------- L3: Re-read fresh Opportunity, revalidate §3/§6, & Search/Adopt or Create
    opp = store.get_item("Opportunities", opp_sp_id)
    if opp is None:
        return TransitionResult(
            status="FAILED",
            opportunity_id=opp_id,
            run_id=run_id_with_token,
            lock_token=my_token,
            error_code="OPPORTUNITY_NOT_FOUND",
            activity_log_ids=logs,
            backoff_seconds=backoffs,
        )
    if opp.get("Phase") != "7.契約" or opp.get("Outcome") != "成約":
        _release_own_lock_if_held(store, opp_sp_id, my_token, holder_id)
        return TransitionResult(
            status="SKIPPED_CONDITION",
            opportunity_id=opp_id,
            run_id=run_id_with_token,
            lock_token=my_token,
            activity_log_ids=logs,
            backoff_seconds=backoffs,
        )
    fresh_cat = opp.get("WorkCategory") or ""
    if fresh_cat in EXCLUDED_WORK_CATEGORIES:
        _release_own_lock_if_held(store, opp_sp_id, my_token, holder_id)
        return TransitionResult(
            status="SKIPPED_OUT_OF_SCOPE",
            opportunity_id=opp_id,
            run_id=run_id_with_token,
            lock_token=my_token,
            activity_log_ids=logs,
            backoff_seconds=backoffs,
        )
    if fresh_cat not in WORK_CATEGORY_TO_TYPE:
        _release_own_lock_if_held(store, opp_sp_id, my_token, holder_id)
        return TransitionResult(
            status="SKIPPED_UNKNOWN_CATEGORY",
            opportunity_id=opp_id,
            run_id=run_id_with_token,
            lock_token=my_token,
            activity_log_ids=logs,
            backoff_seconds=backoffs,
        )

    customer, prop_sp_id, prop_code, warning_code, error_code = _validate_customer_and_property(store, opp)
    if error_code is not None:
        lid = _log_activity(store, opp=opp, error_code=error_code, run_id=run_id_with_token)
        if lid is not None:
            logs.append(lid)
        _release_own_lock_if_held(store, opp_sp_id, my_token, holder_id)
        return TransitionResult(
            status="FAILED",
            opportunity_id=opp_id,
            run_id=run_id_with_token,
            lock_token=my_token,
            error_code=error_code,
            activity_log_ids=logs,
            backoff_seconds=backoffs,
        )

    work_item: Optional[Dict[str, Any]] = None
    created_by_us = False
    existing_rows = _find_work_by_opportunity(store, opp_id)

    active_candidates = [w for w in existing_rows if not is_abandoned_work(w)]
    abandoned_candidates = [w for w in existing_rows if is_abandoned_work(w)]

    if len(active_candidates) > 1:
        lid = _log_activity(
            store,
            opp=opp,
            error_code="DUPLICATE_WORKID",
            run_id=run_id_with_token,
            summary_override=(
                f"[OPP2WORK] {opp_id} ErrorCode=DUPLICATE_WORKID "
                f"ActiveMatches={len(active_candidates)} ManualReconciliationRequired RunId={run_id_with_token}"
            ),
        )
        if lid is not None:
            logs.append(lid)
        _release_own_lock_if_held(store, opp_sp_id, my_token, holder_id)
        return TransitionResult(
            status="DUPLICATE_DETECTED",
            opportunity_id=opp_id,
            run_id=run_id_with_token,
            lock_token=my_token,
            error_code="DUPLICATE_WORKID",
            activity_log_ids=logs,
            duplicate_work_ids=sorted(w["WorkId"] for w in active_candidates),
            backoff_seconds=backoffs,
        )

    # §7.1.1 Adoption rejection rule: log LOCK_FENCED for abandoned rows when no active adoptable row exists.
    if abandoned_candidates and not active_candidates:
        for ab in abandoned_candidates:
            lid = _log_activity(
                store,
                opp=opp,
                error_code="LOCK_FENCED",
                run_id=run_id_with_token,
                work_sp_id=ab["Id"],
            )
            if lid is not None:
                logs.append(lid)

    # Try row-ETag adoption on active candidate (§7.1.2)
    for cand in sorted(active_candidates, key=lambda w: w["Id"]):
        adopt_run_id = f"{cand.get('RunId') or 'OPP2WORK'}-ADOPTED-T{my_token}"
        try:
            work_item = store.update_item(
                "WorkHistory",
                cand["Id"],
                {"RunId": adopt_run_id},
                if_match=cand["_etag"],
            )
            created_by_us = False
            break
        except PreconditionFailedError:
            refreshed = store.get_item("WorkHistory", cand["Id"])
            if refreshed is None or is_abandoned_work(refreshed):
                lid = _log_activity(
                    store,
                    opp=opp,
                    error_code="LOCK_FENCED",
                    run_id=run_id_with_token,
                    work_sp_id=cand["Id"] if refreshed is not None else None,
                )
                if lid is not None:
                    logs.append(lid)
                continue
            # Non-abandon concurrent edit on row; retry adopt once if still not abandoned.
            try:
                retry_run_id = f"{refreshed.get('RunId') or 'OPP2WORK'}-ADOPTED-T{my_token}"
                work_item = store.update_item(
                    "WorkHistory",
                    refreshed["Id"],
                    {"RunId": retry_run_id},
                    if_match=refreshed["_etag"],
                )
                created_by_us = False
                break
            except PreconditionFailedError:
                after_retry = store.get_item("WorkHistory", cand["Id"])
                if after_retry is not None and is_abandoned_work(after_retry):
                    lid = _log_activity(
                        store,
                        opp=opp,
                        error_code="LOCK_FENCED",
                        run_id=run_id_with_token,
                        work_sp_id=after_retry["Id"],
                    )
                    if lid is not None:
                        logs.append(lid)
                continue

    if work_item is None:
        # L3a: Verify lock token and holder immediately before Create
        pre_create = store.get_item("Opportunities", opp_sp_id)
        if pre_create is None:
            return TransitionResult(
                status="FAILED",
                opportunity_id=opp_id,
                run_id=run_id_with_token,
                lock_token=my_token,
                error_code="OPPORTUNITY_NOT_FOUND",
                activity_log_ids=logs,
                backoff_seconds=backoffs,
            )
        if pre_create.get("WorkId") is not None:
            return TransitionResult(
                status="SKIPPED_ALREADY_LINKED",
                opportunity_id=opp_id,
                work_sp_id=pre_create["WorkId"],
                run_id=run_id_with_token,
                lock_token=my_token,
                activity_log_ids=logs,
                backoff_seconds=backoffs,
            )
        pre_lock = parse_lock(pre_create.get("WorkCreationLock"))
        if pre_create.get("LockToken") != my_token or pre_lock is None or pre_lock[0] != holder_id:
            lid = _log_activity(store, opp=pre_create, error_code="LOCK_FENCED", run_id=run_id_with_token)
            if lid is not None:
                logs.append(lid)
            return TransitionResult(
                status="LOCK_FENCED",
                opportunity_id=opp_id,
                run_id=run_id_with_token,
                lock_token=my_token,
                error_code="LOCK_FENCED",
                activity_log_ids=logs,
                backoff_seconds=backoffs,
            )

        # Revalidate §3 trigger lifecycle state on the fresh pre_create snapshot (custom lock does not block edits)
        if pre_create.get("Phase") != "7.契約" or pre_create.get("Outcome") != "成約":
            _release_own_lock_if_held(store, opp_sp_id, my_token, holder_id)
            return TransitionResult(
                status="SKIPPED_CONDITION",
                opportunity_id=opp_id,
                run_id=run_id_with_token,
                lock_token=my_token,
                activity_log_ids=logs,
                backoff_seconds=backoffs,
            )
        pre_cat = pre_create.get("WorkCategory") or ""
        if pre_cat in EXCLUDED_WORK_CATEGORIES:
            _release_own_lock_if_held(store, opp_sp_id, my_token, holder_id)
            return TransitionResult(
                status="SKIPPED_OUT_OF_SCOPE",
                opportunity_id=opp_id,
                run_id=run_id_with_token,
                lock_token=my_token,
                activity_log_ids=logs,
                backoff_seconds=backoffs,
            )
        if pre_cat not in WORK_CATEGORY_TO_TYPE:
            _release_own_lock_if_held(store, opp_sp_id, my_token, holder_id)
            return TransitionResult(
                status="SKIPPED_UNKNOWN_CATEGORY",
                opportunity_id=opp_id,
                run_id=run_id_with_token,
                lock_token=my_token,
                activity_log_ids=logs,
                backoff_seconds=backoffs,
            )

        # Revalidate customer/property keys on fresh pre_create before creating WorkHistory
        customer, prop_sp_id, prop_code, warning_code, error_code = _validate_customer_and_property(
            store, pre_create
        )
        if error_code is not None:
            lid = _log_activity(store, opp=pre_create, error_code=error_code, run_id=run_id_with_token)
            if lid is not None:
                logs.append(lid)
            _release_own_lock_if_held(store, opp_sp_id, my_token, holder_id)
            return TransitionResult(
                status="FAILED",
                opportunity_id=opp_id,
                run_id=run_id_with_token,
                lock_token=my_token,
                error_code=error_code,
                activity_log_ids=logs,
                backoff_seconds=backoffs,
            )

        work_payload = _build_work_payload(
            store, pre_create, customer, prop_sp_id, prop_code, run_id_with_token
        )
        try:
            work_item = store.create_item("WorkHistory", work_payload)
            created_by_us = True
        except StoreOperationError:
            lid = _log_activity(store, opp=pre_create, error_code="CREATE_FAILED", run_id=run_id_with_token)
            if lid is not None:
                logs.append(lid)
            _release_own_lock_if_held(store, opp_sp_id, my_token, holder_id)
            return TransitionResult(
                status="FAILED",
                opportunity_id=opp_id,
                run_id=run_id_with_token,
                lock_token=my_token,
                error_code="CREATE_FAILED",
                activity_log_ids=logs,
                backoff_seconds=backoffs,
            )

        if warning_code is not None:
            lid = _log_activity(
                store,
                opp=pre_create,
                error_code=warning_code,
                run_id=run_id_with_token,
                work_sp_id=work_item["Id"],
                title_override=f"商談→工事 物件確認 {opp_id}",
            )
            if lid is not None:
                logs.append(lid)

    if on_after_create_before_l4:
        on_after_create_before_l4(work_item)

    # ---------------- L4 & L5: Pre-commit verification + Fencing Commit + §7.1.1 412 branching
    l5_retries = 0
    while True:
        cur = store.get_item("Opportunities", opp_sp_id)
        if cur is None:
            return TransitionResult(
                status="FAILED",
                opportunity_id=opp_id,
                work_sp_id=work_item["Id"],
                work_id=work_item["WorkId"],
                run_id=run_id_with_token,
                lock_token=my_token,
                error_code="OPPORTUNITY_NOT_FOUND",
                activity_log_ids=logs,
                backoff_seconds=backoffs,
            )

        cur_lock = parse_lock(cur.get("WorkCreationLock"))
        owns_lock = (
            cur.get("LockToken") == my_token
            and cur_lock is not None
            and cur_lock[0] == holder_id
        )

        # §7.1.1 Step 1-2: Check latest WorkId first
        if cur.get("WorkId") is not None:
            if cur["WorkId"] == work_item["Id"]:
                if owns_lock:
                    # Previous commit succeeded (lost response): clear our lock and finish cleanly.
                    _release_own_lock_if_held(store, opp_sp_id, my_token, holder_id)
                    return TransitionResult(
                        status="COMMITTED",
                        opportunity_id=opp_id,
                        work_sp_id=work_item["Id"],
                        work_id=work_item["WorkId"],
                        run_id=run_id_with_token,
                        lock_token=my_token,
                        warning_code=warning_code,
                        activity_log_ids=logs,
                        backoff_seconds=backoffs,
                    )
                if cur.get("LockToken") == my_token:
                    return TransitionResult(
                        status="COMMITTED",
                        opportunity_id=opp_id,
                        work_sp_id=work_item["Id"],
                        work_id=work_item["WorkId"],
                        run_id=run_id_with_token,
                        lock_token=my_token,
                        warning_code=warning_code,
                        activity_log_ids=logs,
                        backoff_seconds=backoffs,
                    )
                # Another holder adopted our row and committed it (C3e): never abandon, log LOCK_FENCED only.
                lid = _log_activity(
                    store,
                    opp=cur,
                    error_code="LOCK_FENCED",
                    run_id=run_id_with_token,
                    work_sp_id=work_item["Id"],
                )
                if lid is not None:
                    logs.append(lid)
                return TransitionResult(
                    status="LOCK_FENCED",
                    opportunity_id=opp_id,
                    work_sp_id=cur["WorkId"],
                    work_id=work_item["WorkId"],
                    run_id=run_id_with_token,
                    lock_token=my_token,
                    error_code="LOCK_FENCED",
                    warning_code=warning_code,
                    activity_log_ids=logs,
                    backoff_seconds=backoffs,
                )

            # WorkId points to ANOTHER row Y -> WRITE_OBSOLETE (§7.1.1 Step 2)
            abandoned_id: Optional[str] = None
            if created_by_us:
                ab_ok, _ = _mark_work_abandoned(
                    store, work_item["Id"], work_item["_etag"], "-ABANDONED-WONRACE"
                )
                if ab_ok:
                    abandoned_id = work_item["WorkId"]
            lid = _log_activity(
                store,
                opp=cur,
                error_code="WRITE_OBSOLETE",
                run_id=run_id_with_token,
                work_sp_id=work_item["Id"],
            )
            if lid is not None:
                logs.append(lid)
            return TransitionResult(
                status="WRITE_OBSOLETE",
                opportunity_id=opp_id,
                work_sp_id=cur["WorkId"],
                work_id=work_item["WorkId"],
                run_id=run_id_with_token,
                lock_token=my_token,
                error_code="WRITE_OBSOLETE",
                warning_code=warning_code,
                activity_log_ids=logs,
                backoff_seconds=backoffs,
                abandoned_work_id=abandoned_id,
            )

        # §7.1.1 Step 4: WorkId is None, check LockToken & holder
        if not owns_lock:
            abandoned_id = None
            if created_by_us:
                ab_ok, _ = _mark_work_abandoned(
                    store, work_item["Id"], work_item["_etag"], "-ABANDONED"
                )
                if ab_ok:
                    abandoned_id = work_item["WorkId"]
            lid = _log_activity(
                store,
                opp=cur,
                error_code="LOCK_FENCED",
                run_id=run_id_with_token,
                work_sp_id=work_item["Id"],
            )
            if lid is not None:
                logs.append(lid)
            return TransitionResult(
                status="LOCK_FENCED",
                opportunity_id=opp_id,
                work_sp_id=work_item["Id"],
                work_id=work_item["WorkId"],
                run_id=run_id_with_token,
                lock_token=my_token,
                error_code="LOCK_FENCED",
                warning_code=warning_code,
                activity_log_ids=logs,
                backoff_seconds=backoffs,
                abandoned_work_id=abandoned_id,
            )

        # L4 lifecycle revalidation: if Phase/Outcome/WorkCategory no longer qualifies, do not link WorkId
        cur_cat = cur.get("WorkCategory") or ""
        if (
            cur.get("Phase") != "7.契約"
            or cur.get("Outcome") != "成約"
            or cur_cat not in WORK_CATEGORY_TO_TYPE
        ):
            abandoned_id = None
            if created_by_us:
                ab_ok, _ = _mark_work_abandoned(
                    store, work_item["Id"], work_item["_etag"], "-ABANDONED"
                )
                if ab_ok:
                    abandoned_id = work_item["WorkId"]
            _release_own_lock_if_held(store, opp_sp_id, my_token, holder_id)
            return TransitionResult(
                status="SKIPPED_CONDITION"
                if (cur.get("Phase") != "7.契約" or cur.get("Outcome") != "成約")
                else ("SKIPPED_OUT_OF_SCOPE" if cur_cat in EXCLUDED_WORK_CATEGORIES else "SKIPPED_UNKNOWN_CATEGORY"),
                opportunity_id=opp_id,
                run_id=run_id_with_token,
                lock_token=my_token,
                warning_code=warning_code,
                activity_log_ids=logs,
                backoff_seconds=backoffs,
                abandoned_work_id=abandoned_id,
            )

        # L4 common adoption-rejection check: never commit an abandoned row
        latest_work = store.get_item("WorkHistory", work_item["Id"])
        if latest_work is None or is_abandoned_work(latest_work):
            lid = _log_activity(
                store,
                opp=cur,
                error_code="LOCK_FENCED",
                run_id=run_id_with_token,
                work_sp_id=work_item["Id"] if latest_work is not None else None,
            )
            if lid is not None:
                logs.append(lid)
            _release_own_lock_if_held(store, opp_sp_id, my_token, holder_id)
            return TransitionResult(
                status="LOCK_FENCED",
                opportunity_id=opp_id,
                work_sp_id=work_item["Id"],
                work_id=work_item["WorkId"],
                run_id=run_id_with_token,
                lock_token=my_token,
                error_code="LOCK_FENCED",
                warning_code=warning_code,
                activity_log_ids=logs,
                backoff_seconds=backoffs,
            )

        if on_before_writeback:
            on_before_writeback(work_item)

        # L5: Single conditional update setting WorkId + clearing WorkCreationLock (LockToken kept)
        try:
            store.update_item(
                "Opportunities",
                opp_sp_id,
                {"WorkId": work_item["Id"], "WorkCreationLock": ""},
                if_match=cur["_etag"],
                allow_dangling_lookup=True,
            )
            return TransitionResult(
                status="CREATED" if created_by_us else "RECOVERED_WRITEBACK",
                opportunity_id=opp_id,
                work_sp_id=work_item["Id"],
                work_id=work_item["WorkId"],
                run_id=run_id_with_token,
                lock_token=my_token,
                warning_code=warning_code,
                activity_log_ids=logs,
                backoff_seconds=backoffs,
            )
        except PreconditionFailedError:
            # Re-read immediately to distinguish normal 412 vs LOCK_FENCED / WRITE_OBSOLETE
            after_412 = store.get_item("Opportunities", opp_sp_id)
            if after_412 is None:
                return TransitionResult(
                    status="FAILED",
                    opportunity_id=opp_id,
                    work_sp_id=work_item["Id"],
                    work_id=work_item["WorkId"],
                    run_id=run_id_with_token,
                    lock_token=my_token,
                    error_code="OPPORTUNITY_NOT_FOUND",
                    activity_log_ids=logs,
                    backoff_seconds=backoffs,
                )
            after_lock = parse_lock(after_412.get("WorkCreationLock"))
            still_mine = (
                after_412.get("WorkId") is None
                and after_412.get("LockToken") == my_token
                and after_lock is not None
                and after_lock[0] == holder_id
            )
            if not still_mine:
                # Next iteration evaluates Step 1-2 (WorkId) or Step 4 (LOCK_FENCED) immediately.
                continue

            # §7.1.1 Step 3: Normal concurrency conflict (e.g. another user edited NextActionNote)
            if l5_retries < max_retries:
                backoffs.append(backoff_schedule[l5_retries])
                l5_retries += 1
                continue

            # §7.1.1 Step 5: Exhausted N retries while still holding lock -> WRITEBACK_FAILED, do NOT abandon/delete
            lid = _log_activity(
                store,
                opp=after_412,
                error_code="WRITEBACK_FAILED",
                run_id=run_id_with_token,
                work_sp_id=work_item["Id"],
            )
            if lid is not None:
                logs.append(lid)
            return TransitionResult(
                status="FAILED",
                opportunity_id=opp_id,
                work_sp_id=work_item["Id"],
                work_id=work_item["WorkId"],
                run_id=run_id_with_token,
                lock_token=my_token,
                error_code="WRITEBACK_FAILED",
                warning_code=warning_code,
                activity_log_ids=logs,
                backoff_seconds=backoffs,
            )
        except StoreOperationError:
            lid = _log_activity(
                store,
                opp=cur,
                error_code="WRITEBACK_FAILED",
                run_id=run_id_with_token,
                work_sp_id=work_item["Id"],
            )
            if lid is not None:
                logs.append(lid)
            return TransitionResult(
                status="FAILED",
                opportunity_id=opp_id,
                work_sp_id=work_item["Id"],
                work_id=work_item["WorkId"],
                run_id=run_id_with_token,
                lock_token=my_token,
                error_code="WRITEBACK_FAILED",
                warning_code=warning_code,
                activity_log_ids=logs,
                backoff_seconds=backoffs,
            )


# --------------------------------------------------------- §7.1.3 Two-Stage Sweep
def _referenced_work_sp_ids(store: SandboxStore) -> Dict[int, List[str]]:
    refs: Dict[int, List[str]] = {}
    for opp in store.list_items("Opportunities"):
        wid = opp.get("WorkId")
        if wid is not None:
            refs.setdefault(wid, []).append(opp["OpportunityId"])
    return refs


def sweep_stage1_mark(
    store: SandboxStore,
    *,
    min_age: timedelta = SWEEP_MIN_AGE,
    on_before_mark: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> SweepReport:
    """§7.1.3 Stage 1: Mark unreferenced >24h orphan WorkHistory rows with -ABANDONED-SWEEP via row ETag."""
    report = SweepReport(stage=1)
    now = store.now()
    refs = _referenced_work_sp_ids(store)

    for work in store.list_items("WorkHistory"):
        if is_abandoned_work(work):
            report.stage1_awaiting_stage2.append(work["WorkId"])
            continue
        if work.get("Source") != "Opportunity転記":
            continue
        if work["Id"] in refs:
            continue
        created_dt = datetime.fromisoformat(work["_created"])
        if created_dt.tzinfo is None:
            created_dt = created_dt.replace(tzinfo=JST)
        if now - created_dt < min_age:
            continue

        if on_before_mark:
            on_before_mark(work)

        patch: Dict[str, Any] = {"RunId": f"{work.get('RunId') or 'OPP2WORK'}-ABANDONED-SWEEP"}
        if store.has_abandoned_source:
            patch["Source"] = ABANDONED_SOURCE

        try:
            store.update_item("WorkHistory", work["Id"], patch, if_match=work["_etag"])
            report.marked_work_ids.append(work["WorkId"])
            report.stage1_awaiting_stage2.append(work["WorkId"])
        except PreconditionFailedError:
            refreshed = store.get_item("WorkHistory", work["Id"])
            latest_refs = _referenced_work_sp_ids(store)
            if refreshed is None or work["Id"] in latest_refs or is_adopted_work(refreshed):
                report.skipped_adopted_work_ids.append(work["WorkId"])
            elif is_abandoned_work(refreshed):
                report.stage1_awaiting_stage2.append(work["WorkId"])
            else:
                report.skipped_adopted_work_ids.append(work["WorkId"])

    return report


def sweep_stage2_delete(
    store: SandboxStore,
    *,
    min_mark_age: timedelta = SWEEP_MIN_AGE,
    execute_delete: bool = True,
) -> SweepReport:
    """§7.1.3 Stage 2: Re-verify ref count == 0 after >=24h from Stage 1 mark, then soft-delete to recycle bin."""
    report = SweepReport(stage=2)
    now = store.now()
    refs = _referenced_work_sp_ids(store)

    for work in store.list_items("WorkHistory"):
        if not is_abandoned_work(work):
            continue
        modified_dt = datetime.fromisoformat(work["_modified"])
        if modified_dt.tzinfo is None:
            modified_dt = modified_dt.replace(tzinfo=JST)
        if now - modified_dt < min_mark_age:
            report.stage1_awaiting_stage2.append(work["WorkId"])
            continue

        # Re-verify Opportunities.WorkId reference count == 0 immediately before deletion
        referencing_opps = refs.get(work["Id"], [])
        if referencing_opps:
            report.blocked_referenced_work_ids.append(work["WorkId"])
            opp_item = store.get_by_key("Opportunities", referencing_opps[0])
            if opp_item is not None:
                _log_activity(
                    store,
                    opp=opp_item,
                    error_code="SWEEP_REF_NONZERO",
                    run_id=work.get("RunId"),
                    work_sp_id=work["Id"],
                    title_override=f"廃棄行参照異常 {work['WorkId']}",
                    summary_override=(
                        f"[OPP2WORK] SWEEP_REF_NONZERO WorkId={work['WorkId']} "
                        f"OpportunityId={referencing_opps[0]}"
                    ),
                )
            continue

        report.stage2_delete_candidates.append(work["WorkId"])
        if execute_delete:
            # Follow Rollback §1 Step 4: detach ActivityLogs.WorkId before moving to recycle bin
            # (Summary retains WorkId=Wxxxxx text for audit traceability without orphan lookups).
            for act in store.list_items("ActivityLogs", lambda a, wid=work["Id"]: a.get("WorkId") == wid):
                store.update_item("ActivityLogs", act["Id"], {"WorkId": None})
            store.soft_delete_item("WorkHistory", work["Id"])
            report.deleted_work_ids.append(work["WorkId"])

    return report


# --------------------------------------------------------- Rollback & Restore (opportunity_to_work_rollback.md)
def identify_rollback_candidates(
    store: SandboxStore,
    *,
    run_id: Optional[str] = None,
    opportunity_code: Optional[str] = None,
) -> List[RollbackCandidate]:
    """Classify WorkHistory rows matching RunId / OpportunityCode per Rollback §0."""
    candidates: List[RollbackCandidate] = []
    activities = store.list_items("ActivityLogs")

    for work in store.list_items("WorkHistory"):
        if work.get("Source") not in ("Opportunity転記", ABANDONED_SOURCE):
            continue
        if run_id is not None and (work.get("RunId") or "") != run_id:
            continue
        if opportunity_code is not None and (work.get("OpportunityCode") or "") != opportunity_code:
            continue

        reasons: List[str] = []
        if work.get("WorkStatus") != "デザイナー打合せ開始":
            reasons.append(f"WorkStatus progressed ({work.get('WorkStatus')})")
        if work.get("StartDate") or work.get("CompletedOn") or work.get("SalesRecordedOn") or work.get("AfterCompletedOn"):
            reasons.append("Work dates already populated")
        initial = work.get("_initial_values") or {}
        if "Amount" in initial and work.get("Amount") != initial["Amount"]:
            reasons.append("Amount edited after creation")
        for fname, fdef in store.fields_by_list["WorkHistory"].items():
            if fdef.get("type") == "DateTime" and fname in initial and work.get(fname) != initial[fname]:
                reasons.append(f"{fname} edited after creation")

        # Downstream ActivityLogs (non-[OPP2WORK] human activity logs attached to this WorkHistory)
        downstream_acts = [
            a
            for a in activities
            if a.get("WorkId") == work["Id"] and not (a.get("Summary") or "").startswith("[OPP2WORK]")
        ]
        if downstream_acts:
            reasons.append(f"Downstream ActivityLogs linked ({len(downstream_acts)})")

        classification = "KEEP_AND_RECONCILE" if reasons else "SAFE_TO_DELETE"
        candidates.append(
            RollbackCandidate(
                work_sp_id=work["Id"],
                work_id=work["WorkId"],
                opportunity_code=work.get("OpportunityCode") or "",
                run_id=work.get("RunId") or "",
                classification=classification,
                reasons=reasons,
            )
        )
    return candidates


def rollback_work_history(
    store: SandboxStore,
    work_sp_id: int,
    *,
    new_outcome: Optional[str] = None,
    new_phase: Optional[str] = None,
    new_lost_reason: Optional[str] = None,
    detach_activity_logs: bool = True,
) -> RollbackResult:
    """Safely roll back a freshly created WorkHistory row per docs/flows/opportunity_to_work_rollback.md.

    Order enforced:
      0. Refuse if row has progressed (WorkStatus != 'デザイナー打合せ開始', dates set, or downstream ActivityLogs).
      1. Update Opportunity FIRST (revert Outcome/Phase if mis-entered win, AND clear WorkId BEFORE delete).
      2. Soft-delete WorkHistory to recycle bin (never hard-delete).
      3. Optionally detach WorkId from linked ActivityLogs.
      4. Record [OPP2WORK] ROLLBACK {OPP-xxxx} in ActivityLogs (IDs only, no PII).
    """
    work = store.get_item("WorkHistory", work_sp_id)
    if work is None:
        return RollbackResult(status="NOT_FOUND")

    if work.get("Source") not in ("Opportunity転記", ABANDONED_SOURCE):
        return RollbackResult(
            status="REFUSED_NOT_TRANSCRIBED",
            work_id=work.get("WorkId"),
            opportunity_id=(work.get("OpportunityCode") or None),
            reasons=[f"Source is {work.get('Source')!r}, not Opportunity転記"],
        )

    opp_code = work.get("OpportunityCode") or ""
    cands = identify_rollback_candidates(store, opportunity_code=opp_code or None)
    matched = next((c for c in cands if c.work_sp_id == work_sp_id), None)
    if matched is not None and matched.classification == "KEEP_AND_RECONCILE":
        return RollbackResult(
            status="REFUSED_PROGRESSED",
            work_id=work["WorkId"],
            opportunity_id=opp_code or None,
            reasons=matched.reasons,
        )

    opp: Optional[Dict[str, Any]] = None
    if work.get("Opportunity") is not None:
        opp = store.get_item("Opportunities", work["Opportunity"])
    elif opp_code:
        opp = store.get_by_key("Opportunities", opp_code)

    # Step 1: Clear Opportunity.WorkId (and revert Outcome/Phase if requested) BEFORE deleting WorkHistory
    if opp is not None:
        opp_patch: Dict[str, Any] = {}
        if new_phase is not None:
            opp_patch["Phase"] = new_phase
        if new_outcome is not None:
            opp_patch["Outcome"] = new_outcome
            if new_outcome == "失注" and new_lost_reason:
                opp_patch["LostReason"] = new_lost_reason
            elif new_outcome != "失注":
                opp_patch["LostReason"] = None
        if opp.get("WorkId") == work_sp_id:
            opp_patch["WorkId"] = None
        if opp_patch:
            opp = store.update_item("Opportunities", opp["Id"], opp_patch, allow_dangling_lookup=True)

    # Step 2: Detach ActivityLogs pointing to this WorkHistory before moving it to recycle bin
    if detach_activity_logs:
        for act in store.list_items("ActivityLogs", lambda a: a.get("WorkId") == work_sp_id):
            store.update_item("ActivityLogs", act["Id"], {"WorkId": None})

    # Step 3: Soft-delete WorkHistory into recycle bin (never hard-delete)
    store.soft_delete_item("WorkHistory", work_sp_id)

    # Step 4: Log rollback in ActivityLogs (IDs only, no PII; Rollback §5)
    log_id: Optional[int] = None
    if opp is not None:
        log_id = _log_activity(
            store,
            opp=opp,
            error_code="ROLLBACK",
            run_id=work.get("RunId"),
            work_sp_id=None,
            title_override=f"商談→工事 ロールバック {opp['OpportunityId']}",
            summary_override=f"[OPP2WORK] ROLLBACK {opp['OpportunityId']} WorkId={work['WorkId']}",
        )

    return RollbackResult(
        status="ROLLED_BACK",
        work_id=work["WorkId"],
        opportunity_id=opp["OpportunityId"] if opp is not None else (opp_code or None),
        recycle_bin_id=work_sp_id,
        activity_log_id=log_id,
    )


def restore_from_recycle_bin(
    store: SandboxStore,
    recycle_bin_id: int,
    *,
    assign_new_id: bool = True,
    relink_via_system2: bool = True,
) -> Tuple[Dict[str, Any], Optional[TransitionResult]]:
    """Restore soft-deleted WorkHistory and optionally re-link via System 2 idempotent run (Rollback §3)."""
    restored = store.restore_item("WorkHistory", recycle_bin_id, assign_new_id=assign_new_id)
    tr: Optional[TransitionResult] = None
    if relink_via_system2:
        opp_sp_id = restored.get("Opportunity")
        if opp_sp_id is None and restored.get("OpportunityCode"):
            opp = store.get_by_key("Opportunities", restored["OpportunityCode"])
            opp_sp_id = opp["Id"] if opp is not None else None
        if opp_sp_id is not None:
            tr = run_opportunity_to_work(
                store,
                opp_sp_id,
                system="F2",
                phase_or_outcome_changed=False,
            )
    return restored, tr
