"""Tenant-facing, retry-safe business-ID allocation core.

The caller supplies the SharePoint/Graph transport functions.  This keeps the
allocation rule testable offline while making the same code usable by a Flow
or service endpoint: every retry re-reads the list and only an HTTP 409 (or
the equivalent unique-constraint code) is retryable.  It never patches an
existing item.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, Iterable, Tuple


class AllocationError(ValueError):
    """Stable, value-free allocation failure code."""


def _fields(item: Dict[str, Any]) -> Dict[str, Any]:
    fields = item.get("fields") if isinstance(item, dict) else None
    return fields if isinstance(fields, dict) else item


def _next(rows: Iterable[Dict[str, Any]], field: str, rule: Dict[str, Any]) -> str:
    prefix, width = rule["prefix"], rule["width"]
    matcher, maximum = re.compile(re.escape(prefix) + r"(\d+)$"), 0
    for item in rows:
        match = matcher.fullmatch(str(_fields(item).get(field) or ""))
        if match:
            maximum = max(maximum, int(match.group(1)))
    return f"{prefix}{maximum + 1:0{width}d}"


def allocate_and_create(
    list_name: str,
    key_field: str,
    rule: Dict[str, Any],
    fields: Dict[str, Any],
    list_all: Callable[[str], Iterable[Dict[str, Any]]],
    create: Callable[[str, Dict[str, Any]], Tuple[int, Dict[str, Any]]],
) -> Dict[str, Any]:
    """Create one item with a managed ID, retrying unique conflicts at most 3 times.

    ``fields`` must not contain a nonblank business ID.  Numeric suffixes are
    parsed as integers, so C9999/B9999 are followed by C10000/B10000 rather
    than being lexically sorted or truncated.
    """
    if fields.get(key_field) not in (None, ""):
        raise AllocationError("ID_MANAGED")
    if rule.get("mode") != "tenant-adapter-retry-required" or rule.get("retryLimit") != 3:
        raise AllocationError("AUTO_NUMBER_RETRY_CONTRACT_REQUIRED")
    for attempt in range(4):  # initial creation + exactly three re-read retries
        payload = dict(fields)
        payload[key_field] = _next(list_all(list_name), key_field, rule)
        status, item = create(list_name, payload)
        if status in (200, 201):
            actual = _fields(item)
            if actual.get(key_field) != payload[key_field]:
                raise AllocationError("CREATE_UNCONFIRMED")
            return item
        if status in (409, "UNIQUE_VIOLATION") and attempt < 3:
            continue
        if status in (409, "UNIQUE_VIOLATION"):
            raise AllocationError("ID_ALLOCATION_RETRY_EXHAUSTED")
        raise AllocationError("CREATE_FAILED")
    raise AssertionError("allocation loop must return or raise")
