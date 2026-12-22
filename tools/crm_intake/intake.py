"""Create CRM records with managed IDs and Lookup/Code mirror validation.

This module is intentionally an offline reference implementation.  A Power Apps
or Power Automate adapter must call the same checks before it writes to a tenant;
this module itself only accepts the in-memory SandboxStore used by local tests.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, Tuple

from tools.opp_to_work.store import SandboxStore, SchemaViolationError


# (Lookup internal name, text mirror, required for a new record through this gate)
MIRRORS = {
    "Opportunities": (("CustomerId", "CustomerCode", True),),
    "WorkHistory": (("Customer", "CustomerCode", True), ("Property", "PropertyCode", True),
                    ("Opportunity", "OpportunityCode", False)),
    "AfterService": (("Customer", "CustomerCode", True), ("Property", "PropertyCode", True),
                     ("RelatedWork", "RelatedWorkCode", False)),
}


class IntakeValidationError(ValueError):
    """A stable, value-free code for an input rejected before it is persisted."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _nonblank(value: Any) -> bool:
    return value is not None and value != ""


class CrmIntake:
    """One creation boundary for new Opportunities, WorkHistory, and AfterService rows."""

    def __init__(self, store: SandboxStore):
        self.store = store

    def _key_field(self, list_name: str) -> Tuple[str, Dict[str, Any]]:
        for name, field in self.store.fields_by_list[list_name].items():
            if "autoNumber" in field:
                return name, field
        raise IntakeValidationError("AUTO_NUMBER_NOT_CONFIGURED")

    def _next_id(self, list_name: str, field_name: str, rule: Dict[str, Any]) -> str:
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
        """Allocate the only accepted business ID and atomically validate mirrors first."""
        if list_name not in MIRRORS:
            raise IntakeValidationError("LIST_NOT_SUPPORTED")
        payload = dict(fields)
        key_name, key_field = self._key_field(list_name)
        if _nonblank(payload.get(key_name)):
            raise IntakeValidationError("ID_MANAGED")
        payload[key_name] = self._next_id(list_name, key_name, key_field["autoNumber"])
        self._mirror_lookups(list_name, payload)
        try:
            return self.store.create_item(list_name, payload)
        except SchemaViolationError as exc:
            raise IntakeValidationError(exc.code) from None
