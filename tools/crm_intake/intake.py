"""Local acceptance model for managed IDs and Lookup/Code mirror validation.

This module does not implement tenant allocation.  A Power Apps or Power
Automate adapter must enforce the schema's ``tenant-adapter-retry-required``
contract: read the current maximum, POST under the unique constraint, re-read
and retry an HTTP 409/unique-conflict at most three times.  The local store is
used only to verify that contract and never writes to a tenant.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, Tuple

from tools.opp_to_work.store import SandboxStore, SchemaViolationError


# (Lookup internal name, text mirror, required for a new record through this gate)
MIRRORS = {
    "Properties": (("Customer", "CustomerCode", True),),
    "Opportunities": (("CustomerId", "CustomerCode", True),),
    "WorkHistory": (("Customer", "CustomerCode", True), ("Property", "PropertyCode", True),
                    ("Opportunity", "OpportunityCode", False)),
    "AfterService": (("Customer", "CustomerCode", True), ("Property", "PropertyCode", True),
                     ("RelatedWork", "RelatedWorkCode", False)),
    "SubcontractAssignments": (("Property", "PropertyCode", True), ("Work", "WorkCode", False),
                                ("Vendor", "VendorCode", True)),
    "Payments": (("WorkId", "WorkCode", True), ("CustomerId", "CustomerCode", True),
                 ("Opportunity", "OpportunityCode", False)),
    "PropertyEquipment": (("Property", "PropertyCode", True), ("Vendor", "VendorCode", False)),
    "PropertyInspection": (("Property", "PropertyCode", True),),
}


class IntakeValidationError(ValueError):
    """A stable, value-free code for an input rejected before it is persisted."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _nonblank(value: Any) -> bool:
    return value is not None and value != ""


class CrmIntake:
    """One creation boundary for every sequential business-ID list.

    Lists without Lookup/Code mirrors (for example CustomersV1 and Vendors)
    are still supported.  Technical/idempotency keys deliberately have no
    ``autoNumber`` rule and remain outside this boundary.
    """

    def __init__(self, store: SandboxStore):
        self.store = store

    def _key_field(self, list_name: str) -> Tuple[str, Dict[str, Any]]:
        for name, field in self.store.fields_by_list[list_name].items():
            if "autoNumber" in field:
                return name, field
        raise IntakeValidationError("AUTO_NUMBER_NOT_CONFIGURED")

    def _next_id(self, list_name: str, field_name: str, rule: Dict[str, Any]) -> str:
        if rule.get("mode") != "tenant-adapter-retry-required" or rule.get("retryLimit") != 3:
            raise IntakeValidationError("AUTO_NUMBER_RETRY_CONTRACT_REQUIRED")
        # Work IDs have a longer production history.  The sandbox implementation
        # deliberately includes its recycle bin so a deleted W-number is not
        # reissued during a rollback/retry scenario.
        if list_name == "WorkHistory":
            return self.store.next_work_id()
        prefix, width = rule["prefix"], rule["width"]
        matcher = re.compile(re.escape(prefix) + r"(\d+)$")
        maximum = 0
        for row in self.store.list_items(list_name):
            match = matcher.fullmatch(row.get(field_name) or "")
            if match:
                maximum = max(maximum, int(match.group(1)))
        return f"{prefix}{maximum + 1:0{width}d}"

    def _mirror_lookups(self, list_name: str, values: Dict[str, Any]) -> None:
        for lookup_name, code_name, required in MIRRORS.get(list_name, ()):
            lookup_present = _nonblank(values.get(lookup_name))
            code_present = _nonblank(values.get(code_name))
            if required and not lookup_present:
                raise IntakeValidationError("LOOKUP_REQUIRED")
            if code_present and not lookup_present:
                raise IntakeValidationError("LOOKUP_REQUIRED")
            if not lookup_present:
                continue
            field = self.store.fields_by_list[list_name][lookup_name]
            target = self.store.get_item(field["lookupList"], values[lookup_name])
            if target is None:
                raise IntakeValidationError("LOOKUP_TARGET_MISSING")
            expected = target[field["lookupField"]]
            if code_present and values[code_name] != expected:
                raise IntakeValidationError("LOOKUP_CODE_MISMATCH")
            values[code_name] = expected

    def create(self, list_name: str, fields: Dict[str, Any]) -> Dict[str, Any]:
        """Exercise the tenant-adapter retry contract against the local store.

        A unique violation is the only retryable failure.  The next candidate is
        re-read on every retry; all other validation failures are fail-closed.
        """
        key_name, key_field = self._key_field(list_name)
        if _nonblank(fields.get(key_name)):
            raise IntakeValidationError("ID_MANAGED")
        rule = key_field["autoNumber"]
        retries = rule.get("retryLimit")
        if rule.get("mode") != "tenant-adapter-retry-required" or retries != 3:
            raise IntakeValidationError("AUTO_NUMBER_RETRY_CONTRACT_REQUIRED")
        for attempt in range(retries + 1):
            payload = dict(fields)
            payload[key_name] = self._next_id(list_name, key_name, rule)
            self._mirror_lookups(list_name, payload)
            try:
                return self.store.create_item(list_name, payload)
            except SchemaViolationError as exc:
                if exc.code == "UNIQUE_VIOLATION" and attempt < retries:
                    continue
                if exc.code == "UNIQUE_VIOLATION":
                    raise IntakeValidationError("ID_ALLOCATION_RETRY_EXHAUSTED") from None
                raise IntakeValidationError(exc.code) from None
        raise AssertionError("retry loop must return or raise")
