#!/usr/bin/env python3
"""CRM data contract derived from provisioning/schema/lists.json (single source of truth).

Shared by: the UI SharePoint REST data source (same-origin, read only), the loader and schema_diff.
Pure functions, offline: no network, no file writes except `--emit`, no subprocess.

  * DTO validation:  validate_item(list, rest_item) -> typed dict, or ContractError(<fixed code>)
  * Query builders:  relative same-origin REST paths; every $filter/$orderby column is INDEXED in the schema
                     (5000-item list view threshold safety); values are validated and OData-escaped.
  * Paging:          parse_page(list, body) validates items and the next link (same origin path, same list only).
Error messages are fixed codes and never echo values from the input.
"""
import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import quote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "provisioning" / "schema" / "lists.json"
CONTRACT_JSON = ROOT / "docs" / "contract" / "crm_contract.json"

KEY_PATTERN = {"CustomersV1": r"C[0-9]{4,}", "Properties": r"B[0-9]{4,}", "WorkHistory": r"W[0-9]{4,}",
               "ActivityLogs": None,                       # ActivityLogs has no business key: the auto item Id is its key
               "Opportunities": r"OPP-[0-9]{4,}",
               "AfterService": r"AS-[0-9]{4,}",
               "Vendors": r"V[0-9]{4,}",
               "SubcontractAssignments": r"SA-[0-9]{4,}",
               "PropertyEquipment": r"EQ[0-9A-Z]*-[0-9A-Z]+",
               "PropertyInspection": r"IN-[0-9]{4,}",
               "Payments": r"PAY-[0-9]{4,}", "CustomerImportLedger": r"CIL-[0-9A-F]{32}",
               "MonthlyPaymentsSnapshot": r"[0-9]{6}-[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
               "Contracts": r"[A-Za-z0-9_-]+", "OpportunityCategoryMaster": None,   # Contracts ID format is not yet fixed; master list keyed by item Id
               "InternalStaffMaster": None,
               "PetInfo": r"PET-[0-9]{4,}",
               "MonthlyPaymentsSnapshotLine": r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"}
KEY_FIELD = {"CustomersV1": "CustomerId", "Properties": "PropertyId", "WorkHistory": "WorkId", "ActivityLogs": "Id",
             "Opportunities": "OpportunityId", "AfterService": "AfterServiceId", "Vendors": "VendorId",
             "SubcontractAssignments": "AssignmentId", "PropertyEquipment": "EquipmentId", "PropertyInspection": "InspectionId", "Payments": "PaymentId",
             "MonthlyPaymentsSnapshot": "SnapshotId", "MonthlyPaymentsSnapshotLine": "SnapshotLineId", "CustomerImportLedger": "LedgerId",
             "Contracts": "ContractId", "OpportunityCategoryMaster": "Id", "InternalStaffMaster": "Id", "PetInfo": "PetId"}
DEFAULT_TOP, MAX_TOP, MAX_PAGES, MAX_SEARCH_LEN, MAX_TEXT = 50, 100, 50, 60, 2000
MAX_NOTE = 20000                 # multi-line Note column (CustomersV1.LastContactNote); generous, still bounded
LIST_URL = "Lists/%s"            # list URL name = internalName; confirm with the first real snapshot (docs/contract)
BUILTIN = {"Id": "Integer", "Title": "Text"}
DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}(T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?(Z|[+-][0-9]{2}:[0-9]{2})?)?")
SALESFORCE_ID_RE = re.compile(r"[0-9A-Za-z]{15}")
SOURCE_DIGEST_RE = re.compile(r"(?:[a-z0-9][a-z0-9_-]{0,31}:)?sha256:[0-9a-f]{64}")
SECRET_TOKEN_RE = re.compile(r"(?:bearer|secret|token|password|apikey|client_secret)", re.I)
# Opaque, PII-free ledger identifiers. Free text (names, emails, phones, paths) can never match these shapes.
LEDGER_RUN_ID_RE = re.compile(
    r"(?:(?:SF|XW|XL|CRM)-(?:IMPORT|BACKFILL|DRYRUN|ENRICHED|STAGED|APPLY|ROLLBACK)-[0-9]{8}(?:-[0-9]{2,3})?"
    r"|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})")
LEDGER_TITLE_RE = re.compile(r"CIL-[0-9A-F]{32}")
LEDGER_ROW_KEY_RE = re.compile(r"(?:SF:[0-9A-Za-z]{15}|XW1-[0-9A-F]{20}|C[0-9]{4,8})")
ERROR_SUMMARY_RE = re.compile(r"[A-Z][A-Z0-9_]*(?:=[0-9]+)?(?:;[A-Z][A-Z0-9_]*(?:=[0-9]+)?)*")
LEDGER_COUNT_FIELDS = ("TotalCount", "CreatedCount", "UpdatedCount", "SkippedCount", "DuplicateHeldCount", "ErrorCount")
LEDGER_BREAKDOWN_COUNT_FIELDS = ("CreatedCount", "UpdatedCount", "SkippedCount", "DuplicateHeldCount", "ErrorCount")


class ContractError(Exception):
    """A fixed code (e.g. FIELD_TYPE, REQUIRED_MISSING). Never contains a value from the input."""


def load_schema(path=SCHEMA_PATH):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    lists = {}
    for l in data["lists"]:
        fields = {f["internalName"]: f for f in l["fields"]}
        lists[l["internalName"]] = {"internal": l["internalName"], "fields": fields, "views": l.get("views", [])}
    return lists


SCHEMA = load_schema()


def _list(name):
    if name not in SCHEMA:
        raise ContractError("LIST_UNKNOWN")
    return SCHEMA[name]


def key_field(name):
    _list(name)
    return KEY_FIELD[name]


def is_key(name, value):
    pat = KEY_PATTERN[_list(name)["internal"]]
    return pat is not None and type(value) is str and re.fullmatch(pat, value) is not None


def is_salesforce_id(value):
    """Exact 15-character ASCII alphanumeric Salesforce record ID (case-sensitive)."""
    return type(value) is str and SALESFORCE_ID_RE.fullmatch(value) is not None


def is_safe_source_digest(value):
    """Opaque non-PII source identifier/digest (no paths, emails, whitespace, or secret labels)."""
    if type(value) is not str or not SOURCE_DIGEST_RE.fullmatch(value):
        return False
    return ".." not in value and SECRET_TOKEN_RE.search(value) is None


def is_safe_ledger_run_id(value):
    """Fixed safe SourceRunId shape (e.g. SF-BACKFILL-20261228-01 or a UUID); never free text."""
    return (type(value) is str and LEDGER_RUN_ID_RE.fullmatch(value) is not None
            and SECRET_TOKEN_RE.search(value) is None)


def is_safe_ledger_row_key(value):
    """Opaque SourceRowKey shape: SF:<15-char SalesforceId>, XW1-<20 hex>, or a CRM customer code."""
    return type(value) is str and LEDGER_ROW_KEY_RE.fullmatch(value) is not None


def is_safe_ledger_title(value):
    """Ledger Title is SharePoint's free-text column; it may only ever carry the opaque LedgerId."""
    return type(value) is str and LEDGER_TITLE_RE.fullmatch(value) is not None


def assert_safe_ledger_write_fields(fields):
    """Fail-closed pre-write check of a ledger create/patch field map (PII channels only).

    Raises fixed, input-free codes. Keys that are absent are not checked (partial PATCH payloads)."""
    if type(fields) is not dict:
        raise ContractError("ITEM_NOT_OBJECT")
    if "Notes" in fields:
        raise ContractError("LEDGER_NOTES_FORBIDDEN")
    if "SourceRowKey" in fields and not is_safe_ledger_row_key(fields["SourceRowKey"]):
        raise ContractError("LEDGER_ROW_KEY_FORMAT")
    if "SourceRunId" in fields and not is_safe_ledger_run_id(fields["SourceRunId"]):
        raise ContractError("LEDGER_RUN_ID_FORMAT")
    if "Title" in fields and (not is_safe_ledger_title(fields["Title"])
                              or ("LedgerId" in fields and fields["Title"] != fields["LedgerId"])):
        raise ContractError("LEDGER_TITLE_FORMAT")
    if fields.get("SourceDigest") is not None and not is_safe_source_digest(fields["SourceDigest"]):
        raise ContractError("LEDGER_SOURCE_DIGEST_FORMAT")
    if fields.get("ErrorSummary") is not None and not is_safe_error_summary(fields["ErrorSummary"]):
        raise ContractError("LEDGER_ERROR_SUMMARY_FORMAT")


def is_safe_error_summary(value):
    """PII- and secret-free machine-readable error code summary (e.g. DUPLICATE_HELD=3;EMAIL_INVALID=1)."""
    if type(value) is not str or len(value) > 255 or not ERROR_SUMMARY_RE.fullmatch(value):
        return False
    return SECRET_TOKEN_RE.search(value) is None


# ------------------------------------------------------------------ select / expand
def select_expand(name):
    """($select, $expand) for a list: every contract column; a Lookup is expanded to its target id + key."""
    sel, exp = ["Id", "Title"], []
    for f in _list(name)["fields"].values():
        if f["type"] == "Lookup":
            sel += ["%s/Id" % f["internalName"], "%s/%s" % (f["internalName"], f["lookupField"])]
            exp.append(f["internalName"])
        elif f["type"] == "User":                 # Person column: expanded to the user's item id + display name
            sel += ["%s/Id" % f["internalName"], "%s/Title" % f["internalName"]]
            exp.append(f["internalName"])
        else:
            sel.append(f["internalName"])
    return ",".join(sel), ",".join(exp)


# ------------------------------------------------------------------ DTO validation
def _num(v):
    return type(v) in (int, float) and v == v and v not in (float("inf"), float("-inf"))


def _check_value(f, v, strict_choices):
    t = f["type"]
    if t == "Text":
        if type(v) is not str or len(v) > min(MAX_TEXT, f.get("maxLength", MAX_TEXT)):
            raise ContractError("FIELD_TYPE")
    elif t == "Note":
        if type(v) is not str or len(v) > min(MAX_NOTE, f.get("maxLength", MAX_NOTE)):
            raise ContractError("FIELD_TYPE")
    elif t == "Choice":
        if type(v) is not str:
            raise ContractError("FIELD_TYPE")
        if strict_choices and v not in f["choices"]:
            raise ContractError("CHOICE_UNKNOWN")
    elif t == "Boolean":
        if type(v) is not bool:
            raise ContractError("FIELD_TYPE")
    elif t == "DateTime":
        if type(v) is not str or not DATE_RE.fullmatch(v):
            raise ContractError("FIELD_TYPE")
    elif t in ("Number", "Currency") or (t == "Calculated" and f.get("outputType") in ("Number", "Currency")):
        if not _num(v):
            raise ContractError("FIELD_TYPE")
        if v < f.get("min", v) or v > f.get("max", v):
            raise ContractError("FIELD_RANGE")
    else:
        raise ContractError("FIELD_TYPE")


def validate_item(name, item, strict_choices=True):
    """Validate one REST list item (the `value[]` entry) into a DTO keyed by internal names.

    Lookup columns are read from the EXPANDED object ({"Id": n, "<targetKey>": "C1001"}); note that a flat
    `<Lookup>Id` property is the lookup ITEM id (int), not the business key. The denormalized
    `<Lookup>Code`-style text column (CustomerCode / PropertyCode) must agree with the expanded key."""
    lst = _list(name)
    if type(item) is not dict:
        raise ContractError("ITEM_NOT_OBJECT")
    dto = {}
    iid = item.get("Id", item.get("ID"))
    if type(iid) is not int or iid < 1:
        raise ContractError("ITEM_ID")
    dto["Id"] = iid
    title = item.get("Title")
    if type(title) is not str or len(title) > MAX_TEXT:
        raise ContractError("FIELD_TYPE")
    dto["Title"] = title
    for fname, f in lst["fields"].items():
        v = item.get(fname)
        if v is None or v == "":
            if f["required"]:
                raise ContractError("REQUIRED_MISSING")
            dto[fname] = None
            continue
        if f["type"] == "MultiChoice":
            if type(v) is list:
                vals = v
            elif type(v) is dict and type(v.get("results")) is list:
                vals = v["results"]
            else:
                raise ContractError("FIELD_TYPE")
            if not vals:
                if f["required"]:
                    raise ContractError("REQUIRED_MISSING")
                dto[fname] = []
                continue
            seen_vals = set()
            for x in vals:
                if type(x) is not str or x in seen_vals:
                    raise ContractError("FIELD_TYPE")
                if strict_choices and x not in f["choices"]:
                    raise ContractError("CHOICE_UNKNOWN")
                seen_vals.add(x)
            dto[fname] = list(vals)
        elif f["type"] == "User":
            if (type(v) is not dict or type(v.get("Id")) is not int or v["Id"] < 1 or type(v.get("Title")) is not str
                    or not v["Title"] or len(v["Title"]) > MAX_TEXT):
                raise ContractError("USER_SHAPE")
            dto[fname] = {"id": v["Id"], "title": v["Title"]}
        elif f["type"] == "Lookup":
            if type(v) is not dict or type(v.get("Id")) is not int or v["Id"] < 1:
                raise ContractError("LOOKUP_SHAPE")
            key = v.get(f["lookupField"])
            if not is_key(f["lookupList"], key):
                raise ContractError("LOOKUP_KEY")
            code_field = {
                "Customer": "CustomerCode", "CustomerId": "CustomerCode", "Property": "PropertyCode",
                "RelatedWork": "RelatedWorkCode", "Work": "WorkCode", "Vendor": "VendorCode",
            }.get(fname, "")
            code = item.get(code_field) if code_field in lst["fields"] else None
            if code is not None and code != key:
                raise ContractError("LOOKUP_INCONSISTENT")
            dto[fname] = {"id": v["Id"], "key": key}
        else:
            _check_value(f, v, strict_choices)
            dto[fname] = v
    if KEY_PATTERN[name] is None:
        return dto                                    # ActivityLogs: no business key (the auto item Id is the key)
    if not is_key(name, dto[key_field(name)]):
        raise ContractError("KEY_FORMAT")
    if name in ("CustomersV1", "PetInfo") and dto.get("SalesforceId") is not None:
        if not is_salesforce_id(dto["SalesforceId"]):
            raise ContractError("SALESFORCE_ID_FORMAT")
    if name == "CustomerImportLedger":
        if not is_safe_ledger_row_key(dto.get("SourceRowKey")):
            raise ContractError("LEDGER_ROW_KEY_FORMAT")
        if not is_safe_ledger_run_id(dto.get("SourceRunId")):
            raise ContractError("LEDGER_RUN_ID_FORMAT")
        if dto.get("SourceDigest") is not None and not is_safe_source_digest(dto["SourceDigest"]):
            raise ContractError("LEDGER_SOURCE_DIGEST_FORMAT")
        if dto.get("ErrorSummary") is not None and not is_safe_error_summary(dto["ErrorSummary"]):
            raise ContractError("LEDGER_ERROR_SUMMARY_FORMAT")
        for count_col in LEDGER_COUNT_FIELDS:
            val = dto.get(count_col)
            if val is not None and type(val) is not int:
                raise ContractError("FIELD_TYPE")
        total = dto.get("TotalCount")
        if total is not None:
            breakdown = sum(dto[col] for col in LEDGER_BREAKDOWN_COUNT_FIELDS if dto.get(col) is not None)
            if breakdown > total:
                raise ContractError("LEDGER_COUNT_INCONSISTENT")
    return dto


def filter_exact_salesforce_id(items, salesforce_id):
    """Case-sensitive post-filter for SharePoint OData `SalesforceId eq` (which is case-insensitive)."""
    if not is_salesforce_id(salesforce_id):
        raise ContractError("QUERY_VALUE")
    return [item for item in items if type(item) is dict and item.get("SalesforceId") == salesforce_id]


def validate_salesforce_id_uniqueness(items):
    """Reject exact (case-sensitive) duplicate 15-char SalesforceId values while preserving case variants and blanks."""
    seen = set()
    for item in items:
        if type(item) is not dict:
            raise ContractError("ITEM_NOT_OBJECT")
        sf_id = item.get("SalesforceId")
        if sf_id is None or sf_id == "":
            continue
        if not is_salesforce_id(sf_id):
            raise ContractError("SALESFORCE_ID_FORMAT")
        if sf_id in seen:
            raise ContractError("SALESFORCE_ID_DUPLICATE")
        seen.add(sf_id)
    return items


def _collect_customer_pages(fetch_page, initial_link, top):
    _clamp_top(top)
    if not callable(fetch_page):
        raise ContractError("CUSTOMER_ADAPTER")
    items, seen_links, seen_keys = [], set(), set()
    link = initial_link
    pages = 0
    while True:
        if link is not None:
            if link in seen_links:
                raise ContractError("CUSTOMER_PAGING_LOOP")
            seen_links.add(link)
        if pages >= MAX_PAGES:
            raise ContractError("CUSTOMER_PAGE_LIMIT")
        page = parse_page("CustomersV1", fetch_page(link), top=top)
        for item in page["items"]:
            key = item["CustomerId"]
            if key in seen_keys:
                raise ContractError("KEY_DUPLICATE")
            seen_keys.add(key)
            items.append(item)
        pages += 1
        link = page["next"]
        if link is None:
            break
    validate_salesforce_id_uniqueness(items)
    return items


def collect_customer_pages(fetch_page, top=DEFAULT_TOP):
    """Fetch and validate every CustomersV1 page before a SalesforceId uniqueness decision.

    `fetch_page` is an adapter accepting the validated relative next link (or None for the
    initial request) and returning the REST response body. Fails closed on paging loops,
    page-limit truncation, cross-page key duplicates, or exact SalesforceId duplicates.
    """
    return _collect_customer_pages(fetch_page, None, top)


def collect_customers_by_salesforce_id(salesforce_id, fetch_page, top=DEFAULT_TOP):
    """Walk every page of the indexed SalesforceId query, verify full-set uniqueness, and return exact matches.

    SharePoint OData `SalesforceId eq` is case-insensitive and paginated, so inspecting only the first
    page cannot guarantee uniqueness. This helper starts from `customer_by_salesforce_id`, follows every
    validated `next` link until exhaustion, rejects exact duplicates across all pages
    (`SALESFORCE_ID_DUPLICATE`) or truncation (`CUSTOMER_PAGE_LIMIT`), and applies `filter_exact_salesforce_id`.
    """
    initial_link = customer_by_salesforce_id(salesforce_id, top=top)
    items = _collect_customer_pages(fetch_page, initial_link, top)
    return filter_exact_salesforce_id(items, salesforce_id)


def has_ledger_summary_counts(item):
    """Return True if a CustomerImportLedger row populates any run-summary count column."""
    if type(item) is not dict:
        raise ContractError("ITEM_NOT_OBJECT")
    return any(item.get(col) is not None and item.get(col) != "" for col in LEDGER_COUNT_FIELDS)


def validate_ledger_run_summary_anchor(items):
    """Enforce single-anchor run summary counts per SourceRunId to prevent double counting.

    At most one row per SourceRunId may populate any column in LEDGER_COUNT_FIELDS
    (TotalCount/CreatedCount/UpdatedCount/SkippedCount/DuplicateHeldCount/ErrorCount).
    """
    anchored_runs = set()
    for item in items:
        if (type(item) is not dict or type(item.get("SourceRowKey")) is not str or not item["SourceRowKey"]
                or type(item.get("SourceRunId")) is not str or not item["SourceRunId"]):
            raise ContractError("LEDGER_PAIR_SHAPE")
        if not has_ledger_summary_counts(item):
            continue
        run_id = item["SourceRunId"]
        if run_id in anchored_runs:
            raise ContractError("LEDGER_ANCHOR_DUPLICATE")
        anchored_runs.add(run_id)
    return items


def validate_ledger_pair_uniqueness(items):
    """Reject duplicate (SourceRowKey, SourceRunId) pairs across a fully collected ledger result.

    The SharePoint schema contract models uniqueness per field only. Call this after collecting every
    page for the relevant ledger scope and before applying/updating rows.
    """
    seen = set()
    for item in items:
        if (type(item) is not dict or type(item.get("SourceRowKey")) is not str or not item["SourceRowKey"]
                or type(item.get("SourceRunId")) is not str or not item["SourceRunId"]):
            raise ContractError("LEDGER_PAIR_SHAPE")
        pair = (item["SourceRowKey"], item["SourceRunId"])
        if pair in seen:
            raise ContractError("LEDGER_PAIR_DUPLICATE")
        seen.add(pair)
    return items


def validate_ledger_destination_unchanged(existing, updated):
    """Reject an update that reroutes an existing ledger pair to another customer."""
    old = existing.get("TargetCustomerId") if type(existing) is dict else None
    new = updated.get("TargetCustomerId") if type(updated) is dict else None
    if (type(old) is not dict or type(new) is not dict or type(old.get("key")) is not str
            or type(new.get("key")) is not str):
        raise ContractError("LEDGER_DESTINATION_SHAPE")
    if old["key"] != new["key"]:
        raise ContractError("LEDGER_DESTINATION_CHANGED")
    return updated


def collect_ledger_pages(fetch_page, top=DEFAULT_TOP):
    """Fetch and validate every CustomerImportLedger page before a uniqueness or anchor decision.

    `fetch_page` is an adapter that accepts the validated relative next link (or None for
    the initial request) and returns the REST response body. This function performs no I/O.
    """
    _clamp_top(top)
    if not callable(fetch_page):
        raise ContractError("LEDGER_ADAPTER")
    items, seen_links, seen_keys = [], set(), set()
    link = None
    pages = 0
    while True:
        if link is not None:
            if link in seen_links:
                raise ContractError("LEDGER_PAGING_LOOP")
            seen_links.add(link)
        if pages >= MAX_PAGES:
            raise ContractError("LEDGER_PAGE_LIMIT")
        page = parse_page("CustomerImportLedger", fetch_page(link), top=top)
        for item in page["items"]:
            key = item["LedgerId"]
            if key in seen_keys:
                raise ContractError("KEY_DUPLICATE")
            seen_keys.add(key)
            items.append(item)
        pages += 1
        link = page["next"]
        if link is None:
            break
    validate_ledger_pair_uniqueness(items)
    validate_ledger_run_summary_anchor(items)
    return items


def write_ledger_item(candidate, fetch_page, create, update, pair_lock, top=DEFAULT_TOP, run_lock=None):
    """Guard the ledger create/update boundary with full paging, pair exclusion, and single-anchor summary checks.

    The adapter must supply an exclusive lock for the exact `(SourceRowKey, SourceRunId)`
    pair and callbacks for persistence. When `candidate` populates any run-summary count column
    (`LEDGER_COUNT_FIELDS`), the adapter must also supply a `SourceRunId`-scoped exclusive
    `run_lock(run_id)` acquired outside `pair_lock` so two concurrent writers cannot create
    duplicate summary anchors for the same run. `create` receives a validated candidate DTO;
    `update` receives `(existing DTO, candidate DTO)`.
    """
    if type(candidate) is not dict:
        raise ContractError("ITEM_NOT_OBJECT")
    assert_safe_ledger_write_fields(candidate)  # Notes retired; Title/SourceRowKey/SourceRunId must be opaque
    candidate_input = dict(candidate)
    candidate_input.setdefault("Id", 1)  # SharePoint assigns this on POST; validation still checks the row shape.
    candidate_dto = validate_item("CustomerImportLedger", candidate_input)
    candidate_dto.pop("Id", None)
    pair = (candidate_dto["SourceRowKey"], candidate_dto["SourceRunId"])
    if not callable(pair_lock) or not callable(fetch_page) or not callable(create) or not callable(update):
        raise ContractError("LEDGER_ADAPTER")
    needs_anchor_lock = has_ledger_summary_counts(candidate_dto)
    if needs_anchor_lock and not callable(run_lock):
        raise ContractError("LEDGER_RUN_LOCK_REQUIRED")

    def _execute():
        with pair_lock(*pair):
            items = collect_ledger_pages(fetch_page, top=top)
            existing_rows = [item for item in items
                             if item["SourceRowKey"] == pair[0] and item["SourceRunId"] == pair[1]]
            if not existing_rows:
                validate_ledger_run_summary_anchor(items + [candidate_dto])
                return create(candidate_dto)
            existing = existing_rows[0]
            if existing["LedgerId"] != candidate_dto["LedgerId"]:
                raise ContractError("LEDGER_ID_CHANGED")
            validate_ledger_destination_unchanged(existing, candidate_dto)
            projected = [candidate_dto if item is existing else item for item in items]
            validate_ledger_run_summary_anchor(projected)
            return update(existing, candidate_dto)

    if needs_anchor_lock:
        with run_lock(pair[1]):
            return _execute()
    return _execute()


# ------------------------------------------------------------------ query builders
def _indexed(name, col):
    if col == "Id":
        return                                    # the item id is always indexed
    f = _list(name)["fields"].get(col)
    if f is None or not f["indexed"]:
        raise ContractError("NOT_INDEXED")        # threshold safety: never filter/sort on an unindexed column


def odata_quote(value):
    """A safe OData string literal: no control chars, bounded length, quotes doubled."""
    if type(value) is not str or not value or len(value) > MAX_SEARCH_LEN:
        raise ContractError("QUERY_VALUE")
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ContractError("QUERY_VALUE")
    return "'" + value.replace("'", "''") + "'"


def _clamp_top(top):
    if type(top) is not int or isinstance(top, bool) or top < 1 or top > MAX_TOP:
        raise ContractError("QUERY_TOP")
    return top


def _build(name, flt, order, top):
    sel, exp = select_expand(name)
    parts = []
    if flt:
        parts.append("$filter=" + quote(flt, safe="(),'"))
    for col in order.split(","):
        _indexed(name, col.split(" ")[0])
    parts += ["$orderby=" + quote(order, safe=",'"), "$top=%d" % _clamp_top(top), "$select=" + quote(sel, safe=",/")]
    if exp:
        parts.append("$expand=" + quote(exp, safe=","))
    return "/_api/web/lists/getbyurl('%s')/items?%s" % (LIST_URL % name, "&".join(parts))


def customer_search_prefix(prefix, top=DEFAULT_TOP):
    """Customers whose normalized name STARTS WITH `prefix` (startswith can use the NameNormalized index;
    substring/contains cannot, so 'contains' search is a client-side filter over already-loaded pages only)."""
    _indexed("CustomersV1", "NameNormalized")
    return _build("CustomersV1", "startswith(NameNormalized,%s)" % odata_quote(prefix), "NameNormalized,Id", top)


def customer_by_id(customer_id):
    if not is_key("CustomersV1", customer_id):
        raise ContractError("QUERY_VALUE")
    _indexed("CustomersV1", "CustomerId")
    return _build("CustomersV1", "CustomerId eq %s" % odata_quote(customer_id), "Id", 2)


def customer_by_salesforce_id(salesforce_id, top=DEFAULT_TOP):
    """Indexed lookup by 15-char SalesforceId. SharePoint OData eq is case-insensitive and paginated, so
    callers MUST exhaust all pages via `collect_customers_by_salesforce_id` (which enforces cross-page
    `validate_salesforce_id_uniqueness` and `filter_exact_salesforce_id`) before making a uniqueness decision."""
    if not is_salesforce_id(salesforce_id):
        raise ContractError("QUERY_VALUE")
    _indexed("CustomersV1", "SalesforceId")
    return _build("CustomersV1", "SalesforceId eq %s" % odata_quote(salesforce_id), "Id", top)


def customers_page(top=DEFAULT_TOP):
    return _build("CustomersV1", "", "NameNormalized,Id", top)


def ledger_items_page(top=DEFAULT_TOP):
    """Initial indexed page for the complete CustomerImportLedger pair check."""
    return _build("CustomerImportLedger", "", "SourceRunId,SourceRowKey,LedgerId", top)


def ledger_items_by_run(run_id, top=DEFAULT_TOP):
    """Indexed query for CustomerImportLedger rows belonging to one SourceRunId."""
    _indexed("CustomerImportLedger", "SourceRunId")
    if not is_safe_ledger_run_id(run_id):
        raise ContractError("LEDGER_RUN_ID_FORMAT")
    return _build("CustomerImportLedger", "SourceRunId eq %s" % odata_quote(run_id), "SourceRowKey,LedgerId", top)


def ledger_items_by_source(source_system, top=DEFAULT_TOP):
    """Indexed query for CustomerImportLedger rows by SourceSystem ordered by RunExecutedAt."""
    choices = _list("CustomerImportLedger")["fields"]["SourceSystem"]["choices"]
    if type(source_system) is not str or source_system not in choices:
        raise ContractError("QUERY_VALUE")
    _indexed("CustomerImportLedger", "SourceSystem")
    _indexed("CustomerImportLedger", "RunExecutedAt")
    return _build("CustomerImportLedger", "SourceSystem eq %s" % odata_quote(source_system), "RunExecutedAt desc,Id", top)


def _by_customer(name, customer_id, order, top):
    if not is_key("CustomersV1", customer_id):
        raise ContractError("QUERY_VALUE")
    _indexed(name, "CustomerCode")                # never filter on the Lookup column itself (not index-backed by value)
    return _build(name, "CustomerCode eq %s" % odata_quote(customer_id), order, top)


def properties_by_customer(customer_id, top=DEFAULT_TOP):
    return _by_customer("Properties", customer_id, "PropertyId", top)


def work_by_customer(customer_id, top=DEFAULT_TOP):
    return _by_customer("WorkHistory", customer_id, "CompletedOn desc,Id", top)


def opportunities_by_customer(customer_id, top=DEFAULT_TOP):
    return _by_customer("Opportunities", customer_id, "ExpectedCloseOn,Id", top)


def after_service_by_customer(customer_id, top=DEFAULT_TOP):
    return _by_customer("AfterService", customer_id, "ReceivedOn desc,Id", top)


def after_service_by_property(property_id, top=DEFAULT_TOP):
    if not is_key("Properties", property_id):
        raise ContractError("QUERY_VALUE")
    _indexed("AfterService", "PropertyCode")
    return _build("AfterService", "PropertyCode eq %s" % odata_quote(property_id), "ReceivedOn desc,Id", top)


# ------------------------------------------------------------------ paging
def validate_next_link(name, link):
    """Accept only a same-origin RELATIVE link into the same list's items; anything else is refused
    (no absolute URL, no other host, no other list, no path traversal)."""
    if type(link) is not str or len(link) > 4000 or any(ord(c) < 32 for c in link):
        raise ContractError("NEXT_LINK")
    parts = urlsplit(link)
    prefix = "/_api/web/lists/getbyurl('%s')/items" % (LIST_URL % name)
    want = (prefix, prefix.replace("'", "%27"))
    if parts.scheme or parts.netloc or parts.path not in want or ".." in link or "\\" in link:
        raise ContractError("NEXT_LINK")
    return link


def parse_page(name, body, top=DEFAULT_TOP, strict_choices=True):
    """Validate a REST page. Accepts minimal/nometadata (`value`, `odata.nextLink`) and verbose (`d.results`, `d.__next`)."""
    _clamp_top(top)
    if type(body) is not dict:
        raise ContractError("PAGE_SHAPE")
    d = body.get("d")
    if type(d) is dict:
        rows, nxt = d.get("results"), d.get("__next")
    else:
        rows, nxt = body.get("value"), body.get("odata.nextLink", body.get("@odata.nextLink"))
    if type(rows) is not list or len(rows) > top:
        raise ContractError("PAGE_SHAPE")
    items, seen = [], set()
    for r in rows:
        dto = validate_item(name, r, strict_choices)
        k = dto[key_field(name)]
        if k in seen:
            raise ContractError("KEY_DUPLICATE")
        seen.add(k)
        items.append(dto)
    return {"items": items, "next": validate_next_link(name, nxt) if nxt else None}


# ------------------------------------------------------------------ machine-readable contract (for the JS UI)
def build_contract():
    lists = {}
    for name, l in SCHEMA.items():
        sel, exp = select_expand(name)
        pat = KEY_PATTERN[name]
        lists[name] = {"urlName": LIST_URL % name, "keyField": KEY_FIELD[name], "keyPattern": None if pat is None else "^%s$" % pat,
                       "select": sel, "expand": exp,
                       "fields": [dict({"name": f["internalName"], "type": f["type"], "required": f["required"], "indexed": f["indexed"],
                                        "unique": f["unique"], "choices": f["choices"], "lookupList": f["lookupList"],
                                        "lookupField": f["lookupField"]},
                                       **{k: f[k] for k in ("min", "max", "maxLength", "formula", "outputType", "fieldRef") if k in f})   # optional limits, only where declared
                                  for f in l["fields"].values()]}
    return {"contractVersion": 1, "schemaVersion": 1, "limits": {"defaultTop": DEFAULT_TOP, "maxTop": MAX_TOP, "maxPages": MAX_PAGES,
                                                                 "maxSearchLength": MAX_SEARCH_LEN},
            "queries": {"customerSearchPrefix": "startswith(NameNormalized,{v}) orderby NameNormalized,Id",
                        "customerById": "CustomerId eq {v}",
                        "propertiesByCustomer": "CustomerCode eq {v} orderby PropertyId",
                        "workByCustomer": "CustomerCode eq {v} orderby CompletedOn desc,Id"},
            "lists": lists}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Emit or check docs/contract/crm_contract.json")
    ap.add_argument("--emit", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(sys.argv[1:] if argv is None else argv)
    text = json.dumps(build_contract(), ensure_ascii=False, indent=2) + "\n"
    if a.emit:
        CONTRACT_JSON.parent.mkdir(parents=True, exist_ok=True)
        CONTRACT_JSON.write_text(text, encoding="utf-8", newline="\n")
        return 0
    if a.check:
        ok = CONTRACT_JSON.is_file() and CONTRACT_JSON.read_text(encoding="utf-8") == text
        print("CONTRACT_JSON %s" % ("OK" if ok else "STALE"))
        return 0 if ok else 1
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
