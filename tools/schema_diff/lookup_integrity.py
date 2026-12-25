"""Offline self checks for the canonical lookup integrity specification."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "provisioning/schema/lists.json"
SPEC = ROOT / "docs/architecture/lookup_integrity_canonical_spec.md"

# These three omissions are explicit in the canonical specification §0 G1 / §2.
CODE_EXCEPTIONS = {
    ("ActivityLogs", "CustomerId"),
    ("ActivityLogs", "WorkId"),
    ("Opportunities", "WorkId"),
    ("CustomerImportLedger", "TargetCustomerId"),  # destination is carried by the required Lookup itself
    ("Contracts", "CustomerLookup"),     # text business-ID columns (CustomerId/OpportunityId/PropertyId) sit beside the Lookups
    ("Contracts", "OpportunityLookup"),
    ("Contracts", "PropertyLookup"),
}


def load_lists(path=None):
    return json.loads(Path(path or SCHEMA).read_text(encoding="utf-8"))["lists"]


def lookup_columns(lists):
    return [(lst["internalName"], field) for lst in lists for field in lst["fields"]
            if field.get("type") == "Lookup"]


def code_field_name(field):
    """Derive the mirror name from the referenced business key (including RelatedWork)."""
    if field["internalName"] == "RelatedWork":
        return "RelatedWorkCode"
    return {"CustomerId": "CustomerCode", "PropertyId": "PropertyCode",
            "WorkId": "WorkCode", "OpportunityId": "OpportunityCode",
            "VendorId": "VendorCode"}[field["lookupField"]]


def code_column_errors(lists):
    errors = []
    for list_name, lookup in lookup_columns(lists):
        if (list_name, lookup["internalName"]) in CODE_EXCEPTIONS:
            continue
        name = code_field_name(lookup)
        fields = next(lst["fields"] for lst in lists if lst["internalName"] == list_name)
        col = next((f for f in fields if f["internalName"] == name), None)
        if col is None or col.get("type") != "Text":
            errors.append(f"{list_name}.{lookup['internalName']}: missing Text {name}")
    return errors


def business_key_errors(lists):
    by_name = {lst["internalName"]: lst for lst in lists}
    errors = []
    for source, lookup in lookup_columns(lists):
        target = by_name.get(lookup.get("lookupList"))
        key = next((f for f in target["fields"] if f["internalName"] == lookup.get("lookupField")), None) if target else None
        if key is None:
            errors.append(f"{source}.{lookup['internalName']}: target key missing")
        elif key.get("unique") is not True or key.get("indexed") is not True:
            errors.append(f"{source}.{lookup['internalName']}: {lookup['lookupList']}.{lookup['lookupField']} must be unique and indexed")
    return errors


def parse_matrix(markdown):
    match = re.search(r"^## 2\. A-2\..*?^## 3\.", markdown, re.M | re.S)
    if not match:
        raise ValueError("canonical §2 lookup matrix not found")
    result = []
    for line in match.group().splitlines():
        if not line.lstrip().startswith("|") or "---" in line:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 6 or cells[0] == "リスト":
            continue
        # ContractCode is explicitly a non-Lookup explanatory row, not part of the matrix.
        lookup_name = cells[1].strip("`")
        if lookup_name == "（なし）":
            continue
        ref = re.search(r"([^（]+)（`([^`]+)`）", cells[2])
        if not ref:
            raise ValueError(f"invalid lookup target cell: {cells[2]}")
        result.append((cells[0], lookup_name, ref.group(1), ref.group(2), cells[4], cells[5]))
    return result


def required_label(value):
    return "○" if value is True else "任意"


def matrix_errors(lists, markdown):
    actual = [(list_name, field["internalName"], field["lookupList"], field["lookupField"],
               required_label(field["required"])) for list_name, field in lookup_columns(lists)]
    document = [(r[0], r[1], r[2], r[3], r[4]) for r in parse_matrix(markdown)]
    errors = []
    if len(document) != len(actual):
        errors.append(f"matrix row count {len(document)} != schema lookup count {len(actual)}")
    if document != actual:
        for i in range(max(len(document), len(actual))):
            doc_row = document[i] if i < len(document) else None
            schema_row = actual[i] if i < len(actual) else None
            if doc_row != schema_row:
                errors.append(f"matrix row {i + 1}: document={doc_row!r}, schema={schema_row!r}")
    return errors
