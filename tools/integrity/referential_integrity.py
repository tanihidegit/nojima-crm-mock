"""Offline CRM relationship checks; this module never calls SharePoint.

Input is a JSON object with ``customers``, ``properties`` and ``work_history``
arrays.  ``after_cases`` is optional because it is a proposed v2 list rather
than part of the v1 schema.  Lookup values are represented by their business
IDs, as they are in tools/seed/gen_seed.py.

Usage:
  python -I tools/integrity/referential_integrity.py --input export.json

The process exits 0 when there are no findings, 2 when it finds integrity
problems, and 1 for an unreadable input document.  It performs no mutation.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping


@dataclass(frozen=True)
class Finding:
    """One deterministic, exportable integrity problem."""

    code: str
    record_type: str
    record_id: str
    detail: str


@dataclass(frozen=True)
class DeleteBlocker:
    """A child relation that prevents physical deletion of a parent."""

    parent_type: str
    parent_id: str
    child_type: str
    child_id: str
    matched_by: str


LIST_KEYS = ("customers", "properties", "work_history", "after_cases")
ID_FIELDS = {
    "customers": "CustomerId",
    "properties": "PropertyId",
    "work_history": "WorkId",
    "after_cases": "AfterCaseId",
}


def _rows(data: Mapping[str, Any], key: str) -> list[Mapping[str, Any]]:
    value = data.get(key, [])
    return value if isinstance(value, list) else []


def _value(row: Mapping[str, Any], key: str) -> str:
    value = row.get(key, "")
    return "" if value is None else str(value).strip()


def _index(rows: Iterable[Mapping[str, Any]], field: str, record_type: str) -> tuple[dict[str, Mapping[str, Any]], list[Finding]]:
    result: dict[str, Mapping[str, Any]] = {}
    findings: list[Finding] = []
    for row in rows:
        identifier = _value(row, field)
        if not identifier:
            findings.append(Finding("MISSING_%s_ID" % record_type.upper(), record_type, "", "%s is required" % field))
        elif identifier in result:
            findings.append(Finding("DUPLICATE_%s_ID" % record_type.upper(), record_type, identifier, "%s must be unique" % field))
        else:
            result[identifier] = row
    return result, findings


def _check_required_relation(
    findings: list[Finding], row: Mapping[str, Any], record_type: str, record_id: str,
    relation: str, lookup_field: str, code_field: str, parents: Mapping[str, Mapping[str, Any]],
) -> None:
    lookup, code = _value(row, lookup_field), _value(row, code_field)
    label = "%s_%s" % (record_type.upper(), relation.upper())
    if not lookup:
        findings.append(Finding("MISSING_%s_LOOKUP" % label, record_type, record_id, "%s is required" % lookup_field))
    elif lookup not in parents:
        findings.append(Finding("ORPHAN_%s_LOOKUP" % label, record_type, record_id, "%s=%s has no parent" % (lookup_field, lookup)))
    if not code:
        findings.append(Finding("MISSING_%s_CODE" % label, record_type, record_id, "%s is required" % code_field))
    elif code not in parents:
        findings.append(Finding("ORPHAN_%s_CODE" % label, record_type, record_id, "%s=%s has no parent" % (code_field, code)))
    if lookup and code and lookup != code:
        findings.append(Finding("MISMATCH_%s_MIRROR" % label, record_type, record_id, "%s=%s differs from %s=%s" % (lookup_field, lookup, code_field, code)))


def _check_optional_relation(
    findings: list[Finding], row: Mapping[str, Any], record_type: str, record_id: str,
    relation: str, lookup_field: str, code_field: str, parents: Mapping[str, Mapping[str, Any]],
) -> None:
    lookup, code = _value(row, lookup_field), _value(row, code_field)
    label = "%s_%s" % (record_type.upper(), relation.upper())
    if bool(lookup) != bool(code):
        findings.append(Finding("PARTIAL_%s_RELATION" % label, record_type, record_id, "%s and %s must both be set or both be empty" % (lookup_field, code_field)))
    if lookup and lookup not in parents:
        findings.append(Finding("ORPHAN_%s_LOOKUP" % label, record_type, record_id, "%s=%s has no parent" % (lookup_field, lookup)))
    if code and code not in parents:
        findings.append(Finding("ORPHAN_%s_CODE" % label, record_type, record_id, "%s=%s has no parent" % (code_field, code)))
    if lookup and code and lookup != code:
        findings.append(Finding("MISMATCH_%s_MIRROR" % label, record_type, record_id, "%s=%s differs from %s=%s" % (lookup_field, lookup, code_field, code)))


def find_integrity_issues(data: Mapping[str, Any]) -> list[Finding]:
    """Return all relationship and mirror-column violations, sorted stably."""
    findings: list[Finding] = []
    for list_key in ("customers", "properties", "work_history"):
        if not isinstance(data.get(list_key), list):
            findings.append(Finding("INVALID_%s_COLLECTION" % list_key.upper(), list_key, "", "%s must be a JSON array" % list_key))
    if "after_cases" in data and not isinstance(data["after_cases"], list):
        findings.append(Finding("INVALID_AFTER_CASES_COLLECTION", "after_cases", "", "after_cases must be a JSON array when provided"))
    customers, customer_findings = _index(_rows(data, "customers"), "CustomerId", "customer")
    properties, property_findings = _index(_rows(data, "properties"), "PropertyId", "property")
    works, work_findings = _index(_rows(data, "work_history"), "WorkId", "work")
    afters, after_findings = _index(_rows(data, "after_cases"), "AfterCaseId", "after_case")
    findings.extend(customer_findings + property_findings + work_findings + after_findings)

    for row in _rows(data, "properties"):
        record_id = _value(row, "PropertyId")
        _check_required_relation(findings, row, "property", record_id, "customer", "Customer", "CustomerCode", customers)

    for row in _rows(data, "work_history"):
        record_id = _value(row, "WorkId")
        _check_required_relation(findings, row, "work", record_id, "customer", "Customer", "CustomerCode", customers)
        _check_optional_relation(findings, row, "work", record_id, "property", "Property", "PropertyCode", properties)
        property_id = _value(row, "Property")
        customer_id = _value(row, "Customer")
        if property_id in properties and customer_id and _value(properties[property_id], "Customer") != customer_id:
            findings.append(Finding("CROSS_CUSTOMER_WORK_PROPERTY", "work", record_id, "Property=%s belongs to Customer=%s, not %s" % (property_id, _value(properties[property_id], "Customer"), customer_id)))

    # AfterCases is a v2 proposal.  Checking it now makes the future import and
    # periodic audit contract executable without altering the v1 schema.
    for row in _rows(data, "after_cases"):
        record_id = _value(row, "AfterCaseId")
        _check_required_relation(findings, row, "after_case", record_id, "customer", "Customer", "CustomerCode", customers)
        _check_optional_relation(findings, row, "after_case", record_id, "property", "Property", "PropertyCode", properties)
        _check_optional_relation(findings, row, "after_case", record_id, "work", "Work", "WorkCode", works)
        customer_id, property_id, work_id = _value(row, "Customer"), _value(row, "Property"), _value(row, "Work")
        if property_id in properties and customer_id and _value(properties[property_id], "Customer") != customer_id:
            findings.append(Finding("CROSS_CUSTOMER_AFTER_PROPERTY", "after_case", record_id, "Property=%s belongs to another customer" % property_id))
        if work_id in works:
            if customer_id and _value(works[work_id], "Customer") != customer_id:
                findings.append(Finding("CROSS_CUSTOMER_AFTER_WORK", "after_case", record_id, "Work=%s belongs to another customer" % work_id))
            if property_id and _value(works[work_id], "Property") != property_id:
                findings.append(Finding("MISMATCH_AFTER_WORK_PROPERTY", "after_case", record_id, "Work=%s is not linked to Property=%s" % (work_id, property_id)))
    return sorted(findings, key=lambda item: (item.code, item.record_type, item.record_id, item.detail))


def delete_blockers(data: Mapping[str, Any], parent_type: str, parent_id: str) -> list[DeleteBlocker]:
    """Return children that must block a physical delete.

    A mirror-column match also blocks deletion: it is safer to refuse deletion
    of an already-inconsistent record than to make its orphan harder to find.
    Supported parent types are customer, property, and work.
    """
    if parent_type not in {"customer", "property", "work"}:
        raise ValueError("parent_type must be customer, property, or work")
    relation = {
        "customer": (("properties", "property", "PropertyId", "Customer", "CustomerCode"), ("work_history", "work", "WorkId", "Customer", "CustomerCode"), ("after_cases", "after_case", "AfterCaseId", "Customer", "CustomerCode")),
        "property": (("work_history", "work", "WorkId", "Property", "PropertyCode"), ("after_cases", "after_case", "AfterCaseId", "Property", "PropertyCode")),
        "work": (("after_cases", "after_case", "AfterCaseId", "Work", "WorkCode"),),
    }[parent_type]
    blockers: list[DeleteBlocker] = []
    for list_key, child_type, id_field, lookup_field, code_field in relation:
        for row in _rows(data, list_key):
            child_id = _value(row, id_field)
            for field in (lookup_field, code_field):
                if _value(row, field) == parent_id:
                    blockers.append(DeleteBlocker(parent_type, parent_id, child_type, child_id, field))
    return sorted(blockers, key=lambda item: (item.child_type, item.child_id, item.matched_by))


def can_delete(data: Mapping[str, Any], parent_type: str, parent_id: str) -> bool:
    """Whether the offline pre-check has no child relations. Not an authorization."""
    return not delete_blockers(data, parent_type, parent_id)


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline CRM referential-integrity checker")
    parser.add_argument("--input", required=True, help="JSON export; no SharePoint connection is made")
    args = parser.parse_args()
    try:
        document = json.loads(Path(args.input).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print("cannot read --input: %s" % exc, file=sys.stderr)
        return 1
    if not isinstance(document, dict):
        print("--input must contain a JSON object", file=sys.stderr)
        return 1
    findings = find_integrity_issues(document)
    print(json.dumps([asdict(item) for item in findings], ensure_ascii=False, indent=2))
    return 2 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
