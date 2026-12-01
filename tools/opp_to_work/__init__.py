"""Offline synthetic-data sandbox for Opportunity -> WorkHistory transition verification.

Implements the first slice of docs/customer_data/CUSTOMER_IMPLEMENTATION_ROADMAP.md:
- Synthetic-only local SharePoint list store bound to provisioning/schema/lists.json
- Opportunity -> WorkHistory transition, key consistency, idempotency, locking/fencing,
  failure recovery, and rollback verification
- Zero network calls, zero SharePoint access, zero real customer data, zero credentials
"""

from .integrity import (
    IntegrityFinding,
    evaluate_caml_view,
    validate_store_against_contract,
    verify_store_integrity,
)
from .store import (
    PreconditionFailedError,
    SandboxStore,
    SchemaViolationError,
    StoreOperationError,
    SyntheticDataGuardError,
)
from .transition import (
    DEFAULT_BACKOFF_SECONDS,
    DEFAULT_LOCK_TTL_SECONDS,
    LOCK_PREVIEW_ERROR_CODES,
    WORK_CATEGORY_TO_TYPE,
    RollbackCandidate,
    RollbackResult,
    SweepReport,
    TransitionResult,
    identify_rollback_candidates,
    restore_from_recycle_bin,
    rollback_work_history,
    run_opportunity_to_work,
    sweep_stage1_mark,
    sweep_stage2_delete,
)

__all__ = [
    "DEFAULT_BACKOFF_SECONDS",
    "DEFAULT_LOCK_TTL_SECONDS",
    "IntegrityFinding",
    "LOCK_PREVIEW_ERROR_CODES",
    "PreconditionFailedError",
    "RollbackCandidate",
    "RollbackResult",
    "SandboxStore",
    "SchemaViolationError",
    "StoreOperationError",
    "SweepReport",
    "SyntheticDataGuardError",
    "TransitionResult",
    "WORK_CATEGORY_TO_TYPE",
    "evaluate_caml_view",
    "identify_rollback_candidates",
    "restore_from_recycle_bin",
    "rollback_work_history",
    "run_opportunity_to_work",
    "sweep_stage1_mark",
    "sweep_stage2_delete",
    "validate_store_against_contract",
    "verify_store_integrity",
]
