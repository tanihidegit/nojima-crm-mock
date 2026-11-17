#!/usr/bin/env python3
"""Offline Excel-v2 CSV to Lists-seed transform (synthetic data only).

This module does not open a network connection.  It accepts input only from
``tools/migrate/fixtures`` unless the caller explicitly supplies
``--i-confirm-synthetic``.  That acknowledgement is deliberately not PO
approval for real data; real-data migration remains out of scope.
"""
import argparse
import csv
import importlib.util
import json
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
DEFAULT_SCHEMA = ROOT / "provisioning" / "schema" / "lists.json"
OUTPUTS = {
    "CustomersV1": "customers.csv",
    "Properties": "properties.csv",
    "WorkHistory": "work_history.csv",
}
KEYS = {"CustomersV1": "CustomerId", "Properties": "PropertyId", "WorkHistory": "WorkId"}
PREFIXES = {"CustomersV1": "C", "Properties": "B", "WorkHistory": "W"}


class MigrationError(Exception):
    """A diagnostic contains only a code, dataset and safe row/ID label."""

    def __init__(self, code, dataset="-", label="-"):
        super().__init__(code)
        self.code, self.dataset, self.label = code, dataset, label


def _safe_label(value, prefix, row_number):
    value = value or ""
    if value.isascii() and value.startswith(prefix) and value[1:].isdigit():
        return value
    return "<row#{0}>".format(row_number)


def _read_csv(path, dataset):
    try:
        with Path(path).open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            if not reader.fieldnames:
                raise MigrationError("INPUT_HEADER_MISSING", dataset)
            return list(reader)
    except MigrationError:
        raise
    except (OSError, UnicodeError, csv.Error):
        raise MigrationError("INPUT_UNREADABLE", dataset) from None


def _load_json(path, code):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        raise MigrationError(code) from None


def _schema_choice(schema, token):
    """Resolve an explicit config token without embedding localized values."""
    if not isinstance(token, str) or not token.startswith("$schema:"):
        return token
    try:
        _, list_name, field_name, index = token.split(":")
        choices = next(x for x in schema["lists"] if x["internalName"] == list_name)["fields"]
        choices = next(x for x in choices if x["internalName"] == field_name)["choices"]
        return choices[int(index)]
    except (KeyError, StopIteration, ValueError, IndexError):
        raise MigrationError("CONFIG_INVALID") from None


def _headers(schema, list_name):
    fields = next(x for x in schema["lists"] if x["internalName"] == list_name)["fields"]
    return ["Title"] + [f["internalName"] for f in fields]


def _require_config(config):
    required = {"mode", "choice_translation", "provisional_defaults"}
    if not isinstance(config, dict) or not required <= set(config):
        raise MigrationError("CONFIG_INVALID")
    if config["mode"] != "SYNTHETIC_FIXTURES_ONLY":
        raise MigrationError("CONFIG_NOT_SYNTHETIC")
    key_path = config.get("contract_customer_property_key_path")
    if not isinstance(key_path, dict) or key_path.get("status") != "PROVISIONAL":
        raise MigrationError("NEEDS_PO_DECISION", "contract-key-path")
    for key in ("customer_column", "property_column"):
        if not isinstance(key_path.get(key), str) or not key_path[key]:
            raise MigrationError("NEEDS_PO_DECISION", "contract-key-path")
    if not isinstance(config["choice_translation"], dict) or not isinstance(config["provisional_defaults"], dict):
        raise MigrationError("CONFIG_INVALID")


def _choice(config, schema, field, source, dataset, label):
    mapping = config["choice_translation"].get(field)
    if not isinstance(mapping, dict) or source not in mapping:
        raise MigrationError("NEEDS_PO_DECISION", dataset, label)
    return _schema_choice(schema, mapping[source])


def _default(config, schema, field, dataset, label):
    value = config["provisional_defaults"].get(field)
    if value is None:
        raise MigrationError("NEEDS_PO_DECISION", dataset, label)
    return _schema_choice(schema, value)


def _ascii_identifier(value, prefix, dataset, row_number):
    value = value or ""
    if (not value.isascii() or unicodedata.normalize("NFKC", value) != value or
            not value.startswith(prefix) or not value[1:].isdigit()):
        raise MigrationError("IDENTIFIER_INVALID_OR_WIDTH", dataset, _safe_label(value, prefix, row_number))
    return value


def transform(input_dir, config_path, schema_path=DEFAULT_SCHEMA):
    """Return Lists rows and a count-only report; never prints or logs values."""
    schema = _load_json(schema_path, "SCHEMA_INVALID")
    config = _load_json(config_path, "CONFIG_INVALID")
    _require_config(config)
    input_dir = Path(input_dir)
    customers = _read_csv(input_dir / "customers_v2.csv", "customers_v2")
    properties = _read_csv(input_dir / "properties_v2.csv", "properties_v2")
    contracts = _read_csv(input_dir / "contracts_v2.csv", "contracts_v2")
    key_path = config["contract_customer_property_key_path"]

    result = {name: [] for name in OUTPUTS}
    customer_ids, property_ids, work_ids = set(), set(), set()
    for number, row in enumerate(customers, 2):
        customer_id = _ascii_identifier(row.get("CustomerId"), "C", "CustomersV1", number)
        if customer_id in customer_ids:
            raise MigrationError("DUPLICATE_ID", "CustomersV1", customer_id)
        customer_ids.add(customer_id)
        result["CustomersV1"].append({
            "Title": row.get("CustomerName", ""), "CustomerId": customer_id,
            "CustomerType": _choice(config, schema, "CustomerType", row.get("CustomerType"), "CustomersV1", customer_id),
            "CustomerStatus": "", "SalesRep": row.get("SalesRep", ""), "Area": row.get("Area", ""),
            "RegisteredOn": row.get("RegisteredOn", ""), "LastContactOn": "", "NameNormalized": "",
            "DedupState": "", "MergedIntoId": "",
        })
    for number, row in enumerate(properties, 2):
        property_id = _ascii_identifier(row.get("PropertyId"), "B", "Properties", number)
        customer_id = _ascii_identifier(row.get("CustomerId"), "C", "Properties", number)
        if property_id in property_ids:
            raise MigrationError("DUPLICATE_ID", "Properties", property_id)
        if customer_id not in customer_ids:
            raise MigrationError("DANGLING_CUSTOMER", "Properties", property_id)
        property_ids.add(property_id)
        result["Properties"].append({
            "Title": row.get("PropertyName", ""), "PropertyId": property_id, "Customer": customer_id,
            "CustomerCode": customer_id, "City": row.get("City", ""),
            "BuildingType": _choice(config, schema, "BuildingType", row.get("BuildingType"), "Properties", property_id),
            "BuiltYear": row.get("BuiltYear", ""),
        })
    for number, row in enumerate(contracts, 2):
        work_id = _ascii_identifier(row.get("WorkId"), "W", "WorkHistory", number)
        label = work_id
        if work_id in work_ids:
            raise MigrationError("DUPLICATE_ID", "WorkHistory", work_id)
        work_ids.add(work_id)
        customer_id = _ascii_identifier(row.get(key_path["customer_column"]), "C", "WorkHistory", number)
        property_id = _ascii_identifier(row.get(key_path["property_column"]), "B", "WorkHistory", number)
        if customer_id not in customer_ids or property_id not in property_ids:
            raise MigrationError("NEEDS_PO_DECISION", "contract-key-path", label)
        owner = next(x["Customer"] for x in result["Properties"] if x["PropertyId"] == property_id)
        if owner != customer_id:
            raise MigrationError("DANGLING_CUSTOMER", "WorkHistory", label)
        result["WorkHistory"].append({
            "Title": row.get("WorkName", ""), "WorkId": work_id, "Customer": customer_id,
            "CustomerCode": customer_id, "Property": property_id, "PropertyCode": property_id,
            "ContractCode": row.get("ContractCode", ""),
            "WorkClass": _default(config, schema, "WorkClass", "WorkHistory", label), "WorkType": "",
            "StartDate": row.get("StartDate", ""), "CompletedOn": row.get("CompletedOn", ""),
            "WorkStatus": _choice(config, schema, "WorkStatus", row.get("WorkStatus"), "WorkHistory", label),
            "Amount": row.get("Amount", ""), "AssignedTo": row.get("AssignedTo", ""), "Source": "",
        })
    return result, {name: len(rows) for name, rows in result.items()}


def write_seed(rows, output_dir, schema):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    for list_name, filename in OUTPUTS.items():
        with (output_dir / filename).open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=_headers(schema, list_name), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows[list_name])


def validate_output(schema_path, output_dir):
    path = ROOT / "tools" / "dq" / "validate_seed.py"
    spec = importlib.util.spec_from_file_location("seed_dq", path)
    dq = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dq)
    findings, counts = dq.validate(schema_path, output_dir)
    if findings:
        first = findings[0]
        raise MigrationError("DQ_" + first.code, first.list_name, first.record_id)
    return counts


def _allowed_input(input_dir, confirmed):
    try:
        Path(input_dir).resolve().relative_to(FIXTURES.resolve())
        return True
    except ValueError:
        return confirmed


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline synthetic Excel-v2 CSV migration")
    parser.add_argument("--input-dir", type=Path, default=FIXTURES)
    parser.add_argument("--config", type=Path, default=FIXTURES / "migration_config.json")
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--i-confirm-synthetic", action="store_true")
    args = parser.parse_args(argv)
    try:
        if not _allowed_input(args.input_dir, args.i_confirm_synthetic):
            raise MigrationError("SYNTHETIC_CONFIRMATION_REQUIRED")
        rows, counts = transform(args.input_dir, args.config, args.schema)
        write_seed(rows, args.out, _load_json(args.schema, "SCHEMA_INVALID"))
        validated = validate_output(args.schema, args.out)
        print("migration: PASS lists={0} rows={1}".format(len(validated), sum(validated.values())))
        for name in OUTPUTS:
            print("migration: list={0} rows={1}".format(name, counts[name]))
        return 0
    except MigrationError as exc:
        print("migration: FAIL code={0} dataset={1} row_or_id={2}".format(exc.code, exc.dataset, exc.label))
        return 1


if __name__ == "__main__":
    sys.exit(main())
