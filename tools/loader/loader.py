#!/usr/bin/env python3
"""Guarded synthetic seed loader (design: docs/impl/SEED_LOADER_DESIGN.md, PR #28).

DEFAULT = dry-run: validates local inputs and prints a plan (counts and business IDs only, never
field values). There is NO network/SharePoint code in this package; `execute()` takes an abstract
Client and is exercised only with the in-memory FakeClient. The CLI refuses --execute.
Stdlib only. Synthetic data only.
"""
import argparse
import csv
import hashlib
import importlib.util
import json
import re
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import site_guard  # noqa: E402
from client import Client, ClientError  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMA = ROOT / "provisioning" / "schema" / "lists.json"
DEFAULT_SAMPLE = ROOT / "provisioning" / "sample"
# Fixed load order = referential dependency order.
DATASETS = (
    ("CustomersV1", "customers.csv", "CustomerId"),
    ("Properties", "properties.csv", "PropertyId"),
    ("WorkHistory", "work_history.csv", "WorkId"),
)
FICTION_MARKER = "架空"
ID_RE = re.compile(r"[CBW][0-9]{4,}")
PII_RE = re.compile(r"@|(?<![0-9])0[0-9]{1,4}-[0-9]{1,4}-[0-9]{3,4}(?![0-9])|〒|[0-9]{3}-[0-9]{4}")


class LoaderError(Exception):
    """Validation/guard/execution failure. `findings` hold (code, list, id) only, never values."""

    def __init__(self, message, findings=None):
        super().__init__(message)
        self.findings = findings or []


def _sha(data):
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------------ inputs
def load_schema(schema_path):
    try:
        raw = Path(schema_path).read_bytes()
        schema = json.loads(raw.decode("utf-8"))
        lists = {item["internalName"]: item for item in schema["lists"]}
    except (OSError, ValueError, KeyError, TypeError):
        raise LoaderError("schema is not readable/parseable", [("SCHEMA_INVALID", "-", "-")])
    for name, _, key in DATASETS:
        if name not in lists or key not in {f["internalName"] for f in lists[name]["fields"]}:
            raise LoaderError("schema lacks a required list/key", [("SCHEMA_LIST_MISSING", name, "-")])
    return lists, _sha(raw)


def read_csv(path):
    raw = Path(path).read_bytes()
    text = raw.decode("utf-8-sig")
    reader = csv.DictReader(text.splitlines(), strict=True)
    return reader.fieldnames or [], list(reader), _sha(raw)


def _convert(field, value):
    """Return the payload value for a non-empty CSV string; raise ValueError if invalid."""
    t = field["type"]
    if t == "Choice":
        if value not in field["choices"]:
            raise ValueError("choice")
        return value
    if t == "DateTime":
        return date.fromisoformat(value).isoformat()
    if t in ("Number", "Currency"):
        d = Decimal(value)
        if not d.is_finite():
            raise ValueError("number")
        return int(d) if d == d.to_integral_value() else str(d)
    return value


# -------------------------------------------------------------- validation
def validate(schema_path=DEFAULT_SCHEMA, sample_dir=DEFAULT_SAMPLE, use_dq=None):
    """Return (rows_by_list, manifest). Raise LoaderError (fail closed) on ANY problem.

    rows_by_list[list] = [{"key", "fields", "lookups", "hash"}]; manifest holds SHAs/counts.
    """
    lists, schema_sha = load_schema(schema_path)
    findings, parsed, csv_shas = [], {}, {}
    for name, filename, _ in DATASETS:
        path = Path(sample_dir) / filename
        if not path.is_file():
            findings.append(("CSV_MISSING", name, "-"))
            continue
        try:
            header, rows, csv_shas[name] = read_csv(path)
        except (UnicodeDecodeError, csv.Error):
            findings.append(("CSV_UNREADABLE", name, "-"))
            continue
        expected = ["Title"] + [f["internalName"] for f in lists[name]["fields"]]
        if header != expected:
            findings.append(("HEADER_MISMATCH", name, "-"))
            continue
        if not rows:
            findings.append(("EMPTY_INPUT", name, "-"))
        parsed[name] = rows
    if findings:
        raise LoaderError("input files invalid", findings)

    keys, out = {}, {}
    for name, _, key_col in DATASETS:
        keys[name], out[name] = set(), []
        for i, row in enumerate(parsed[name]):
            key = row.get(key_col) or ""
            label = key if ID_RE.fullmatch(key) else "<row#%d>" % (i + 2)
            if not ID_RE.fullmatch(key):
                findings.append(("ID_INVALID", name, label))
                continue
            if key in keys[name]:
                findings.append(("DUPLICATE_ID", name, label))
                continue
            keys[name].add(key)
            if FICTION_MARKER not in (row.get("Title") or ""):
                findings.append(("NOT_MARKED_SYNTHETIC", name, label))
            if any(PII_RE.search(v or "") for v in row.values()):
                findings.append(("PII_PATTERN", name, label))
            fields, lookups = {"Title": row.get("Title") or ""}, {}
            for f in lists[name]["fields"]:
                n = f["internalName"]
                v = (row.get(n) or "").strip()
                if f["type"] == "Lookup":
                    if v:
                        lookups[n] = (f["lookupList"], v)
                    elif f["required"]:
                        findings.append(("REQUIRED_MISSING", name, label))
                    continue
                if not v:
                    if f["required"]:
                        findings.append(("REQUIRED_MISSING", name, label))
                    continue
                try:
                    fields[n] = _convert(f, v)
                except (ValueError, InvalidOperation):
                    findings.append(("VALUE_INVALID", name, label))
            out[name].append({"key": key, "fields": fields, "lookups": lookups, "_row": row})

    # referential integrity (parents first, in load order)
    prop_customer = {r["key"]: r["lookups"].get("Customer", (None, None))[1] for r in out["Properties"]}
    for name in ("Properties", "WorkHistory"):
        for r in out[name]:
            row = r["_row"]
            for fname, (plist, pkey) in r["lookups"].items():
                if pkey not in keys.get(plist, ()):
                    findings.append(("ORPHAN_REFERENCE", name, r["key"]))
            for fname, code in (("Customer", "CustomerCode"), ("Property", "PropertyCode")):
                if fname in r["lookups"] and (row.get(code) or "") != r["lookups"][fname][1]:
                    findings.append(("CODE_MIRROR_MISMATCH", name, r["key"]))
            if name == "WorkHistory" and "Property" in r["lookups"]:
                pk = r["lookups"]["Property"][1]
                if pk in prop_customer and prop_customer[pk] != r["lookups"].get("Customer", (None, None))[1]:
                    findings.append(("PROPERTY_CUSTOMER_MISMATCH", name, r["key"]))

    # reuse the data-quality gate from PR #36 when present and checking the repo's own inputs
    dq_path = ROOT / "tools" / "dq" / "validate_seed.py"
    if use_dq is None:
        use_dq = (Path(schema_path).resolve() == DEFAULT_SCHEMA.resolve()
                  and Path(sample_dir).resolve() == DEFAULT_SAMPLE.resolve())
    if use_dq and dq_path.is_file():
        spec = importlib.util.spec_from_file_location("_loader_dq", dq_path)
        dq = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dq)
        for f in dq.validate(schema_path, sample_dir)[0]:
            findings.append(("DQ_" + f.code, f.list_name, f.record_id))

    if findings:
        raise LoaderError("validation failed", sorted(set(findings)))

    for name, _, _ in DATASETS:
        order = ["Title"] + [f["internalName"] for f in lists[name]["fields"]]
        for r in out[name]:
            canon = json.dumps([[n, r["fields"].get(n), r["lookups"].get(n)] for n in order],
                               ensure_ascii=False, separators=(",", ":"))
            r["hash"] = _sha(canon.encode("utf-8"))
            del r["_row"]
    manifest = {
        "schemaSha256": schema_sha,
        "csvSha256": csv_shas,
        "rowCounts": {n: len(out[n]) for n, _, _ in DATASETS},
    }
    return out, manifest


# -------------------------------------------------------------------- plan
def build_plan(rows, manifest, canonical_site):
    """Plan with counts and business IDs only (no field values)."""
    run_id = _sha(json.dumps([manifest["schemaSha256"], manifest["csvSha256"], canonical_site],
                             sort_keys=True).encode("utf-8"))[:16]
    return {
        "mode": "dry-run",
        "runId": run_id,
        "targetUrlFingerprint": _sha(canonical_site.encode("utf-8"))[:12],
        "schemaSha256": manifest["schemaSha256"][:12],
        "lists": [
            {"list": n, "order": i + 1, "rows": len(rows[n]), "wouldCreate": len(rows[n]),
             "ids": [r["key"] for r in rows[n]]}
            for i, (n, _, _) in enumerate(DATASETS)
        ],
    }


def authorize_site(site, allowlist_path):
    try:
        return site_guard.check_site(site, site_guard.load_allowlist(allowlist_path))
    except site_guard.GuardError as e:
        raise LoaderError("site refused: %s" % e, [("SITE_REFUSED", "-", "-")])


# ----------------------------------------------------------------- execute
def execute(rows, client, canonical_site, approval_ref):
    """Idempotent create-only load through an abstract Client (tests use FakeClient only).

    Preflight reads every item first: any CONFLICT (same key, different row hash) aborts before the
    first write. Identical rows are skipped, so a re-run creates nothing. Lists load in dependency
    order and stop at the first failure. Returns per-list counts (no values).
    """
    if not isinstance(client, Client):
        raise LoaderError("client must implement Client")
    try:
        site_guard.check_approval(approval_ref)
    except site_guard.GuardError as e:
        raise LoaderError("approval refused: %s" % e, [("APPROVAL_REFUSED", "-", "-")])
    if not canonical_site or not isinstance(rows, dict) or not any(rows.get(n) for n, _, _ in DATASETS):
        raise LoaderError("nothing to load", [("EMPTY_INPUT", "-", "-")])

    todo, summary, conflicts = [], {}, []
    for name, _, _ in DATASETS:
        s = summary[name] = {"attempted": 0, "created": 0, "skippedIdentical": 0, "conflicts": 0, "failed": 0}
        for r in rows.get(name, []):
            try:
                existing = client.get_row_hash(name, r["key"])
            except ClientError:
                raise LoaderError("preflight read failed", [("PREFLIGHT_FAILED", name, r["key"])]) from None
            if existing is None:
                todo.append((name, r))
            elif existing == r["hash"]:
                s["skippedIdentical"] += 1
            else:
                s["conflicts"] += 1
                conflicts.append(("CONFLICT", name, r["key"]))
    if conflicts:
        raise LoaderError("conflicting existing items; nothing was written", conflicts)

    for name, r in todo:  # already in dependency order
        s = summary[name]
        s["attempted"] += 1
        try:
            client.create_item(name, r["key"], r["fields"], r["lookups"], r["hash"])
        except ClientError:
            s["failed"] += 1
            raise LoaderError("write failed; later items were not attempted",
                              [("WRITE_FAILED", name, r["key"])]) from None
        s["created"] += 1
    return summary


# --------------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description="Guarded synthetic seed loader (dry-run only)")
    ap.add_argument("--site", required=True, help="target site URL (checked against the allowlist)")
    ap.add_argument("--allowlist", required=True, type=Path)
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--sample-dir", type=Path, default=DEFAULT_SAMPLE)
    ap.add_argument("--out", type=Path, help="write the plan JSON here instead of stdout")
    ap.add_argument("--execute", action="store_true",
                    help="NOT AVAILABLE: no real client exists in this package")
    args = ap.parse_args(argv)
    try:
        if args.execute:
            raise LoaderError("--execute is not available: no real client is implemented "
                              "(requires PO approval gates and a separate reviewed PR)",
                              [("EXECUTE_NOT_AVAILABLE", "-", "-")])
        site = authorize_site(args.site, args.allowlist)
        rows, manifest = validate(args.schema, args.sample_dir)
        text = json.dumps(build_plan(rows, manifest, site), ensure_ascii=False, indent=2) + "\n"
    except LoaderError as e:
        print("FAIL: %s" % e)
        for code, lst, rid in e.findings[:50]:
            print("  %s %s %s" % (code, lst, rid))
        return 1
    if args.out:
        args.out.write_text(text, encoding="utf-8", newline="\n")
        print("plan written (dry-run): %d lists" % len(json.loads(text)["lists"]))
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
