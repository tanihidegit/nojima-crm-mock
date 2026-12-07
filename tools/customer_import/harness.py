"""Offline customer import state machine using synthetic records only.

This module intentionally has no file or network input adapters. Callers pass
fictional mappings directly; reports contain identifiers and reason codes only.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime
import unicodedata
from typing import Any, Iterable, Mapping

from tools.contract import contract as contract


CHOICES = {
    "CustomerType": {"個人", "法人"},
    "CustomerStatus": {"OB", "商談中", "見込み", "小口のみ"},
    "DedupState": {"通常", "重複候補", "統合済"},
}
ALLOWED_FIELDS = {
    "CustomerId", "Title", "CustomerType", "CustomerStatus", "SalesRep",
    "Area", "RegisteredOn", "LastContactOn", "DedupState", "RunId",
    "LastContactNote",
}
FORBIDDEN_INPUT = {"Address", "Phone", "Mobile", "郵便番号", "電話", "携帯", "住所"}


class ValidationError(ValueError):
    """Fail-closed validation error containing only a safe reason code."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class ConflictError(RuntimeError):
    """Simulated SharePoint 412 Precondition Failed."""


@dataclass(frozen=True)
class ImportRow:
    source_row_key: str
    customer_id: str
    values: Mapping[str, Any]


@dataclass
class LedgerEntry:
    source_row_key: str
    source_run_id: str
    target_customer_id: str
    planned_action: str = "新規"
    action: str = "dry-run"
    expected_prior_import_version: int | None = None
    expected_next_import_version: int | None = None
    target_import_version: int | None = None
    imported_at: str = "synthetic-time"
    before_etag: int | None = None
    applied_etag: int | None = None


class CustomerStore:
    """In-memory CustomersV1 mock with ETags and If-Match semantics."""

    def __init__(self) -> None:
        self.customers: dict[str, dict[str, Any]] = {}
        self.etags: dict[str, int] = {}
        self.write_count = 0

    def read(self, customer_id: str) -> tuple[dict[str, Any] | None, int | None]:
        record = self.customers.get(customer_id)
        return (deepcopy(record), self.etags[customer_id]) if record is not None else (None, None)

    def external_update(self, customer_id: str, values: Mapping[str, Any]) -> None:
        """Simulate a concurrent editor changing a target record."""
        if customer_id not in self.customers:
            raise KeyError(customer_id)
        self.customers[customer_id].update(deepcopy(dict(values)))
        self.etags[customer_id] += 1

    def write(self, customer_id: str, values: Mapping[str, Any], if_match: int | None,
              expected_prior: int | None) -> dict[str, Any]:
        current = self.customers.get(customer_id)
        current_etag = self.etags.get(customer_id)
        current_version = current.get("ImportVersion", 0) if current else 0
        if current_etag != if_match or current_version != expected_prior:
            raise ConflictError("HTTP 412 If-Match conflict")
        updated = deepcopy(current) if current else {}
        # Empty fields do not clear values, matching the approved design rule.
        updated.update({k: deepcopy(v) for k, v in values.items() if v not in (None, "")})
        updated["ImportVersion"] = (expected_prior or 0) + 1
        self.customers[customer_id] = updated
        self.etags[customer_id] = (current_etag or 0) + 1
        self.write_count += 1
        return deepcopy(updated)


class ImportHarness:
    def __init__(self, store: CustomerStore | None = None) -> None:
        self.store = store or CustomerStore()
        self.ledger: dict[tuple[str, str], LedgerEntry] = {}
        self.backups: dict[tuple[str, str], dict[str, Any] | None] = {}

    def _validate_ledger_pairs(self) -> None:
        """Apply the same application-level pair check used at the REST write boundary."""
        contract.validate_ledger_pair_uniqueness(
            [{"SourceRowKey": entry.source_row_key, "SourceRunId": entry.source_run_id}
             for entry in self.ledger.values()]
        )

    @staticmethod
    def _validate_run_id(run_id: str) -> None:
        if not isinstance(run_id, str) or not run_id.strip():
            raise ValidationError("RUN_ID_REQUIRED")

    @staticmethod
    def normalize(raw: Mapping[str, Any]) -> ImportRow:
        if any(field in raw for field in FORBIDDEN_INPUT):
            raise ValidationError("UNAPPROVED_CONTACT_FIELD")
        if any(field not in ALLOWED_FIELDS | {"SourceRowKey"} for field in raw):
            raise ValidationError("UNAPPROVED_FIELD")
        customer_id = raw.get("CustomerId")
        if not isinstance(customer_id, str) or not customer_id.strip():
            raise ValidationError("CUSTOMER_ID_REQUIRED")
        # The approved synthetic customer identifier is the stable fallback key;
        # row position and display values are never used to construct identity.
        row_key = raw.get("SourceRowKey", customer_id)
        if not isinstance(row_key, str) or not row_key.strip():
            raise ValidationError("SOURCE_ROW_KEY_REQUIRED")
        title = raw.get("Title")
        if not isinstance(title, str) or not title.strip():
            raise ValidationError("TITLE_REQUIRED")
        values = {k: deepcopy(v) for k, v in raw.items() if k in ALLOWED_FIELDS}
        values["CustomerId"] = customer_id.strip()
        values["Title"] = title.strip()
        values["NameNormalized"] = " ".join(
            unicodedata.normalize("NFKC", values["Title"]).split()
        ).casefold()
        for field_name, choices in CHOICES.items():
            if field_name in values and values[field_name] not in (None, "") and values[field_name] not in choices:
                raise ValidationError("INVALID_CHOICE")
        for field_name in ("RegisteredOn", "LastContactOn"):
            val = values.get(field_name)
            if val not in (None, ""):
                try:
                    parsed = date.fromisoformat(val) if isinstance(val, str) else val
                    if isinstance(parsed, datetime) or not isinstance(parsed, date):
                        raise ValueError
                except (ValueError, TypeError):
                    raise ValidationError("INVALID_DATE") from None
        return ImportRow(row_key.strip(), customer_id.strip(), values)

    def plan(self, rows: Iterable[Mapping[str, Any]], run_id: str) -> dict[str, Any]:
        """Create a PII-free dry-run plan; never mutates the customer store."""
        self._validate_run_id(run_id)
        self._validate_ledger_pairs()
        plans, quarantined = [], []
        seen: set[str] = set()
        seen_customer_ids: set[str] = set()
        for index, raw in enumerate(rows, 1):
            try:
                row = self.normalize(raw)
                if row.source_row_key in seen:
                    raise ValidationError("DUPLICATE_SOURCE_ROW_KEY")
                if row.customer_id in seen_customer_ids:
                    raise ValidationError("DUPLICATE_CUSTOMER_ID")
                seen.add(row.source_row_key)
                seen_customer_ids.add(row.customer_id)
            except ValidationError as exc:
                quarantined.append({"row": index, "error_code": exc.code})
                continue
            key = (row.source_row_key, run_id)
            existing, _ = self.store.read(row.customer_id)
            pair = self.ledger.get(key)
            if pair is not None and pair.target_customer_id != row.customer_id:
                quarantined.append({"row": index, "error_code": "LEDGER_DESTINATION_CHANGED"})
                continue
            action = "skip" if pair and pair.action == "applied" else ("更新" if existing else "新規")
            if pair is None:
                pair = LedgerEntry(row.source_row_key, run_id, row.customer_id, action)
                self.ledger[key] = pair
            pair.planned_action = "スキップ" if action == "skip" else action
            plans.append({"row": index, "source_row_key": row.source_row_key,
                          "source_run_id": run_id, "customer_id": row.customer_id,
                          "planned_action": pair.planned_action,
                          "action": pair.action, "write_columns": []})
        return {"run_id": run_id, "mode": "dry-run", "write_count": 0,
                "plans": plans, "quarantined": quarantined}

    def apply(self, raw: Mapping[str, Any], run_id: str, *, interrupt_after_customer_write: bool = False) -> LedgerEntry:
        self._validate_run_id(run_id)
        self._validate_ledger_pairs()
        row = self.normalize(raw)
        key = (row.source_row_key, run_id)
        entry = self.ledger.get(key)
        if entry is not None and entry.target_customer_id != row.customer_id:
            raise ValidationError("LEDGER_DESTINATION_CHANGED")
        if entry is None:
            entry = LedgerEntry(row.source_row_key, run_id, row.customer_id)
            self.ledger[key] = entry
        if entry.action == "applied":
            entry.planned_action = "スキップ"
            return entry
        if entry.action == "pending":
            raise ValidationError("PENDING_REQUIRES_RECONCILE")
        if entry.action == "rolled_back":
            raise ValidationError("ROLLED_BACK_REQUIRES_NEW_RUN_ID")
        if entry.action not in {"dry-run", "failed", "conflict", "stale"}:
            raise ValidationError("INVALID_LEDGER_STATE")
        current, etag = self.store.read(row.customer_id)
        entry.planned_action = "更新" if current else "新規"
        prior = current.get("ImportVersion", 0) if current else 0
        values = dict(row.values)
        values["RunId"] = run_id
        entry.expected_prior_import_version = prior
        entry.expected_next_import_version = prior + 1
        entry.target_import_version = None
        entry.before_etag = etag
        entry.applied_etag = None
        self.backups[key] = deepcopy(current)
        entry.action = "pending"
        try:
            updated = self.store.write(row.customer_id, values, etag, prior)
        except ConflictError:
            entry.action = "conflict"
            raise
        if interrupt_after_customer_write:
            return entry
        entry.action = "applied"
        entry.target_import_version = updated["ImportVersion"]
        entry.applied_etag = self.store.etags[row.customer_id]
        return entry

    def reconcile(self, run_id: str) -> dict[str, int]:
        counts = {"applied": 0, "failed": 0, "stale": 0, "conflict": 0}
        for (row_key, source_run), entry in self.ledger.items():
            if source_run != run_id or entry.action != "pending":
                continue
            current, current_etag = self.store.read(entry.target_customer_id)
            version = current.get("ImportVersion", 0) if current else 0
            target_run = current.get("RunId") if current else None
            expected_next = entry.expected_next_import_version
            if version == expected_next and target_run == run_id:
                entry.action = "applied"
                entry.target_import_version = expected_next
                entry.applied_etag = current_etag
                counts["applied"] += 1
            elif version == entry.expected_prior_import_version:
                if current_etag == entry.before_etag:
                    entry.action = "failed"
                    counts["failed"] += 1
                else:
                    entry.action = "conflict"
                    counts["conflict"] += 1
            elif expected_next is not None and version > expected_next:
                entry.action = "stale"
                counts["stale"] += 1
            else:
                entry.action = "conflict"
                counts["conflict"] += 1
        return counts

    def rollback(self, row_key: str, run_id: str) -> LedgerEntry:
        entry = self.ledger[(row_key, run_id)]
        if entry.action != "applied":
            raise ValidationError("ROLLBACK_REQUIRES_APPLIED")
        current, etag = self.store.read(entry.target_customer_id)
        if (current is None
                or current.get("ImportVersion") != entry.target_import_version
                or etag != entry.applied_etag):
            raise ConflictError("rollback target changed")
        backup = self.backups[(row_key, run_id)]
        if backup is None:
            self.store.customers.pop(entry.target_customer_id, None)
            self.store.etags.pop(entry.target_customer_id, None)
        else:
            self.store.customers[entry.target_customer_id] = deepcopy(backup)
            self.store.etags[entry.target_customer_id] = (etag or 0) + 1
        entry.action = "rolled_back"
        return entry
