"""Read-only quality gate for the synthetic CRM seed CSV files.

Run from the repository root:
    python -I tools/dq/validate_seed.py

The validator never changes a CSV or contacts a remote service.  Diagnostics
contain only rule names, counts, and business IDs (never field values).
"""
import argparse
import csv
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMA = ROOT / "provisioning" / "schema" / "lists.json"
DEFAULT_SAMPLE = ROOT / "provisioning" / "sample"
DATASETS = {
    "CustomersV1": ("customers.csv", "CustomerId"),
    "Properties": ("properties.csv", "PropertyId"),
    "WorkHistory": ("work_history.csv", "WorkId"),
}
OPTIONAL_DATASETS = {
    "AfterService": ("after_service.csv", "AfterServiceId"),
}
PHONE_RE = re.compile(r"(?<![0-9０-９])0[0-9０-９]{1,4}[-－ー−]?[0-9０-９]{1,4}[-－ー−]?[0-9０-９]{3,4}(?![0-9０-９])")
POSTCODE_RE = re.compile(r"(?:〒\s*)?[0-9０-９]{3}[-－ー−]?[0-9０-９]{4}")
EMAIL_RE = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.I)
LONG_NUMBER_RE = re.compile(r"(?<![0-9０-９])[0-9０-９]{10,}(?![0-9０-９])")
STREET_RE = re.compile(r"(?:都|道|府|県).{0,24}(?:市|区|町|村).{0,24}(?:丁目|番地|号)")
ID_RE = {
    "CustomerId": re.compile(r"^C[0-9]{4,}$"),
    "PropertyId": re.compile(r"^B[0-9]{4,}$"),
    "WorkId": re.compile(r"^W[0-9]{5,}$"),
    "AfterServiceId": re.compile(r"^AS-[0-9]{4,}$"),
}


class Finding:
    def __init__(self, code, list_name, record_id):
        self.code, self.list_name, self.record_id = code, list_name, record_id


def record_id(row, id_column, index):
    """Return an ID-safe diagnostic label without exposing arbitrary cell data."""
    value = row.get(id_column, "")
    if ID_RE.get(id_column, re.compile(r"$^" )).fullmatch(value):
        return value
    return "<missing-or-invalid-id>#{0}".format(index + 2)


def add(findings, code, list_name, row, id_column, index):
    findings.append(Finding(code, list_name, record_id(row, id_column, index)))


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return reader.fieldnames or [], list(reader)


def required_columns(list_schema):
    return {"Title"} | {field["internalName"] for field in list_schema["fields"] if field["required"]}


def valid_type(value, field_type):
    if value == "":
        return True
    try:
        if field_type == "DateTime":
            date.fromisoformat(value)
        elif field_type in {"Number", "Currency"}:
            Decimal(value)
    except (ValueError, InvalidOperation):
        return False
    return True


def has_sensitive_pattern(value):
    return any(pattern.search(value) for pattern in
               (PHONE_RE, POSTCODE_RE, EMAIL_RE, LONG_NUMBER_RE, STREET_RE))


def validate(schema_path=DEFAULT_SCHEMA, sample_dir=DEFAULT_SAMPLE):
    """Validate the schema contract and return ``(findings, row_counts)``."""
    schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    lists = {item["internalName"]: item for item in schema["lists"]}
    findings, rows_by_list, counts = [], {}, {}

    active_datasets = dict(DATASETS)
    for list_name, spec in OPTIONAL_DATASETS.items():
        if (Path(sample_dir) / spec[0]).is_file():
            active_datasets[list_name] = spec

    for list_name, (filename, id_column) in active_datasets.items():
        if list_name not in lists:
            findings.append(Finding("SCHEMA_LIST_MISSING", list_name, "<schema>"))
            continue
        path = Path(sample_dir) / filename
        if not path.is_file():
            findings.append(Finding("CSV_MISSING", list_name, "<file>"))
            continue
        headers, rows = read_csv(path)
        rows_by_list[list_name], counts[list_name] = rows, len(rows)
        missing = required_columns(lists[list_name]) - set(headers)
        if missing:
            findings.append(Finding("REQUIRED_COLUMN_MISSING", list_name, "<header>"))
            continue
        fields = {field["internalName"]: field for field in lists[list_name]["fields"]}
        for index, row in enumerate(rows):
            for field_name in required_columns(lists[list_name]):
                if not row.get(field_name, ""):
                    add(findings, "REQUIRED_VALUE_MISSING", list_name, row, id_column, index)
            identifier = row.get(id_column, "")
            if not ID_RE[id_column].fullmatch(identifier):
                add(findings, "ID_FORMAT_OR_WIDTH", list_name, row, id_column, index)
            for field_name, field in fields.items():
                value = row.get(field_name, "")
                if not valid_type(value, field["type"]):
                    add(findings, "TYPE_INVALID", list_name, row, id_column, index)
                if field["type"] == "Choice" and value and value not in field["choices"]:
                    add(findings, "CHOICE_INVALID", list_name, row, id_column, index)
            for field_name, value in row.items():
                # A currency amount can legitimately have ten or more digits;
                # the pattern scan is for text/contact-like data, not amounts.
                if field_name != "Amount" and has_sensitive_pattern(value or ""):
                    add(findings, "POSSIBLE_PERSONAL_DATA", list_name, row, id_column, index)
                    break
            # IDs and lookup keys must be ASCII/NFKC-stable, while titles deliberately
            # retain full-/half-width search fixtures and are not normalized here.
            for key in (id_column, "Customer", "CustomerCode", "Property", "PropertyCode", "RelatedWorkCode"):
                value = row.get(key, "")
                if value and (not value.isascii() or unicodedata.normalize("NFKC", value) != value):
                    add(findings, "IDENTIFIER_WIDTH_INVALID", list_name, row, id_column, index)
                    break
        for field in lists[list_name]["fields"]:
            if not field["unique"]:
                continue
            seen = Counter(row.get(field["internalName"], "") for row in rows)
            for index, row in enumerate(rows):
                value = row.get(field["internalName"], "")
                if value and seen[value] > 1:
                    add(findings, "DUPLICATE_ID", list_name, row, id_column, index)

    customers = {row.get("CustomerId") for row in rows_by_list.get("CustomersV1", [])}
    properties = {row.get("PropertyId"): row for row in rows_by_list.get("Properties", [])}
    works = {row.get("WorkId"): row for row in rows_by_list.get("WorkHistory", [])}
    for index, row in enumerate(rows_by_list.get("Properties", [])):
        if row.get("Customer") not in customers or row.get("CustomerCode") != row.get("Customer"):
            add(findings, "CUSTOMER_LOOKUP_INVALID", "Properties", row, "PropertyId", index)
    for index, row in enumerate(rows_by_list.get("WorkHistory", [])):
        property_row = properties.get(row.get("Property"))
        if row.get("Customer") not in customers or row.get("CustomerCode") != row.get("Customer"):
            add(findings, "CUSTOMER_LOOKUP_INVALID", "WorkHistory", row, "WorkId", index)
        property_lookup = row.get("Property", "")
        property_code = row.get("PropertyCode", "")
        # Property is optional on WorkHistory.  Empty/empty is a valid
        # unassigned state; either one-sided value still needs validation.
        if property_lookup or property_code:
            if (property_row is None or property_code != property_lookup or
                    property_row.get("Customer") != row.get("Customer")):
                add(findings, "PROPERTY_LOOKUP_INVALID", "WorkHistory", row, "WorkId", index)
    for index, row in enumerate(rows_by_list.get("AfterService", [])):
        cc = row.get("CustomerCode", "")
        cust_lookup = row.get("Customer", "")
        if cc not in customers or (cust_lookup and cust_lookup != cc):
            add(findings, "CUSTOMER_LOOKUP_INVALID", "AfterService", row, "AfterServiceId", index)
        pc = row.get("PropertyCode", "")
        prop_lookup = row.get("Property", "")
        property_row = properties.get(pc)
        if property_row is None or (prop_lookup and prop_lookup != pc) or property_row.get("CustomerCode") != cc:
            add(findings, "PROPERTY_LOOKUP_INVALID", "AfterService", row, "AfterServiceId", index)
        rw = row.get("RelatedWorkCode", "")
        rw_lookup = row.get("RelatedWork", "")
        # AfterService is Code-first in the current seed contract; a populated
        # code with an empty optional lookup is accepted as an uncompleted link.
        # The stronger cancellation invariant needs lifecycle state not present
        # in the CSV, so only the unambiguous billable-with-no-code case is checked.
        if row.get("IsBillable") == "有償発展" and not rw:
            add(findings, "BILLABLE_MISSING_RELATED_WORK", "AfterService", row, "AfterServiceId", index)
        if rw:
            work_row = works.get(rw)
            if (work_row is None or (rw_lookup and rw_lookup != rw) or
                    work_row.get("CustomerCode") != cc or work_row.get("PropertyCode") != pc):
                add(findings, "WORK_LOOKUP_INVALID", "AfterService", row, "AfterServiceId", index)
    return findings, counts


def print_report(findings, counts):
    print("seed-dq: lists={0} rows={1}".format(len(counts), sum(counts.values())))
    if not findings:
        print("seed-dq: PASS findings=0")
        return
    grouped = defaultdict(list)
    for finding in findings:
        grouped[(finding.code, finding.list_name)].append(finding.record_id)
    print("seed-dq: FAIL findings={0}".format(len(findings)))
    for (code, list_name), ids in sorted(grouped.items()):
        print("{0} list={1} count={2} ids={3}".format(code, list_name, len(ids), ",".join(sorted(set(ids)))))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only synthetic seed quality validator")
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    parser.add_argument("--sample-dir", type=Path, default=DEFAULT_SAMPLE)
    args = parser.parse_args(argv)
    findings, counts = validate(args.schema, args.sample_dir)
    print_report(findings, counts)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
