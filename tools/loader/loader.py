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
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import site_guard  # noqa: E402
from client import Client  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMA = ROOT / "provisioning" / "schema" / "lists.json"
DEFAULT_SAMPLE = ROOT / "provisioning" / "sample"
_REPO_SCHEMA, _REPO_SAMPLE = DEFAULT_SCHEMA, DEFAULT_SAMPLE  # never patched: DQ decision only
# Fixed load order = referential dependency order.
DATASETS = (
    ("CustomersV1", "customers.csv", "CustomerId"),
    ("Properties", "properties.csv", "PropertyId"),
    ("WorkHistory", "work_history.csv", "WorkId"),
)
# Lists that are validated and shown in the dry-run plan but NOT written by execute() yet: ActivityLogs (Issue #95 Sprint 1)
# has no real-client support (graph_client / sandbox runbooks are 3-list), and applying it needs the PO approval (#11).
# It has no business key column (auto item Id), so rows are keyed by file order: A0001..
PLAN_ONLY = (
    ("ActivityLogs", "activity_logs.csv", None),
    ("Payments", "payments.csv", "PaymentId"),
    # These are validated with their lookup dependencies but remain plan-only:
    # no production client is approved for either list.
    ("Opportunities", "opportunities.csv", "OpportunityId"),
    ("Contracts", "contracts.csv", "ContractId"),
)
ALL_DATASETS = DATASETS + PLAN_ONLY
_LOADED_LISTS = {d[0] for d in ALL_DATASETS}
_WRITABLE_LISTS = {d[0] for d in DATASETS}
FICTION_MARKER = "架空"
ID_RE = re.compile(r"[CBW][0-9]{4,}")
KEY_RE = {
    "Payments": re.compile(r"PAY-[0-9]{4,}"),
    "Opportunities": re.compile(r"OPP-[0-9]{4,}"),
    "Contracts": re.compile(r"CON-[0-9]{5,}"),
}  # lists whose business key is not C/B/W + digits
PII_RE = re.compile(r"@|(?<![0-9])0[0-9]{1,4}-[0-9]{1,4}-[0-9]{3,4}(?![0-9])|〒|[0-9]{3}-[0-9]{4}")


class LoaderError(Exception):
    """Validation/guard/execution failure. `findings` hold (code, list, id) only, never values."""

    def __init__(self, message, findings=None):
        super().__init__(message)
        self.findings = findings or []


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def row_hash(fields, lookups):
    """Order-independent row hash, recomputable by execute() without the schema."""
    canon = json.dumps({"fields": fields, "lookups": {k: list(v) for k, v in lookups.items()}},
                       sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return _sha(canon.encode("utf-8"))


# ------------------------------------------------------------------ inputs
def load_schema(schema_path):
    try:
        raw = Path(schema_path).read_bytes()
        schema = json.loads(raw.decode("utf-8"))
        lists = {item["internalName"]: item for item in schema["lists"]}
    except (OSError, ValueError, KeyError, TypeError):
        raise LoaderError("schema is not readable/parseable", [("SCHEMA_INVALID", "-", "-")])
    for name, _, key in ALL_DATASETS:
        if name not in lists or (key is not None and key not in {f["internalName"] for f in lists[name]["fields"]}):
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
        if "T" in value:  # date-time (ActivityLogs.ActivityDateTime); a date-only value keeps its old handling
            return datetime.fromisoformat(value).isoformat()
        return date.fromisoformat(value).isoformat()
    if t in ("Number", "Currency"):
        d = Decimal(value)
        if not d.is_finite():
            raise ValueError("number")
        if ("min" in field and d < field["min"]) or ("max" in field and d > field["max"]):
            raise ValueError("range")
        return int(d) if d == d.to_integral_value() else str(d)
    if t == "Note" and len(value) > field.get("maxLength", len(value)):
        raise ValueError("length")
    return value


# -------------------------------------------------------------- validation
def validate(schema_path=DEFAULT_SCHEMA, sample_dir=DEFAULT_SAMPLE, use_dq=None):
    """Return (rows, manifest). Raise LoaderError (fail closed) on ANY problem.

    rows[list] = [{"key", "fields", "lookups", "hash"}]; manifest holds SHAs/counts.
    """
    lists, schema_sha = load_schema(schema_path)
    findings, parsed, csv_shas = [], {}, {}
    for name, filename, _ in ALL_DATASETS:
        path = Path(sample_dir) / filename
        if not path.is_file():
            findings.append(("CSV_MISSING", name, "-"))
            continue
        try:
            header, rows, csv_shas[name] = read_csv(path)
        except (OSError, UnicodeDecodeError, csv.Error):
            findings.append(("CSV_UNREADABLE", name, "-"))
            continue
        expected = ["Title"] + [f["internalName"] for f in lists[name]["fields"] if f["type"] != "Calculated"]
        if header != expected:
            findings.append(("HEADER_MISMATCH", name, "-"))
            continue
        if not rows:
            findings.append(("EMPTY_INPUT", name, "-"))
        parsed[name] = rows
    if findings:
        raise LoaderError("input files invalid", findings)

    keys, out, seen_idents = {}, {}, {}
    for name, _, key_col in ALL_DATASETS:
        keys[name], out[name] = set(), []
        for i, row in enumerate(parsed[name]):
            if None in row:
                findings.append(("ROW_SHAPE_INVALID", name, "<row#%d>" % (i + 2)))
                continue
            if key_col is None:
                key = "A%04d" % (i + 1)
                label = key
                # natural identity of an activity: same customer, same moment, same subject = a duplicated row
                ident = (row.get("CustomerId"), row.get("ActivityDateTime"), row.get("Title"))
                if ident in seen_idents.setdefault(name, set()):
                    findings.append(("DUPLICATE_ID", name, label))
                    continue
                seen_idents[name].add(ident)
            else:
                key = row.get(key_col) or ""
                key_re = KEY_RE.get(name, ID_RE)
                label = key if key_re.fullmatch(key) else "<row#%d>" % (i + 2)
                if not key_re.fullmatch(key):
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
                if f["type"] == "Calculated":
                    continue  # SharePoint calculates this read-only value server-side.
                n = f["internalName"]
                v = (row.get(n) or "").strip()
                if f["type"] == "Lookup":
                    if f["lookupList"] not in _LOADED_LISTS:
                        continue  # target list (Opportunities) is not loaded by this tool: column is not written, not checked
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
    work_customer = {r["key"]: r["lookups"].get("Customer", (None, None))[1] for r in out["WorkHistory"]}
    opportunity_customer = {r["key"]: r["lookups"].get("CustomerId", (None, None))[1]
                            for r in out["Opportunities"]}
    opportunity_property = {r["key"]: r["lookups"].get("Property", (None, None))[1]
                            for r in out["Opportunities"]}
    for name in ("Properties", "WorkHistory", "ActivityLogs", "Payments", "Opportunities", "Contracts"):
        for r in out[name]:
            row = r["_row"]
            for fname, (plist, pkey) in r["lookups"].items():
                if pkey not in keys.get(plist, ()):
                    findings.append(("ORPHAN_REFERENCE", name, r["key"]))
            if name == "Payments":
                mirrors = (("CustomerId", "CustomerCode"), ("WorkId", "WorkCode"))
            elif name == "Contracts":
                mirrors = (("CustomerLookup", "CustomerId"), ("OpportunityLookup", "OpportunityId"),
                           ("PropertyLookup", "PropertyId"))
            else:
                mirrors = (("Customer", "CustomerCode"), ("Property", "PropertyCode"))
            for fname, code in mirrors:
                if fname in r["lookups"] and (row.get(code) or "") != r["lookups"][fname][1]:
                    findings.append(("CODE_MIRROR_MISMATCH", name, r["key"]))
            if name in ("ActivityLogs", "Payments") and "WorkId" in r["lookups"]:
                wk = r["lookups"]["WorkId"][1]
                if wk in work_customer and work_customer[wk] != r["lookups"].get("CustomerId", (None, None))[1]:
                    findings.append(("WORK_CUSTOMER_MISMATCH", name, r["key"]))
            if name == "WorkHistory" and "Property" in r["lookups"]:
                pk = r["lookups"]["Property"][1]
                if pk in prop_customer and prop_customer[pk] != r["lookups"].get("Customer", (None, None))[1]:
                    findings.append(("PROPERTY_CUSTOMER_MISMATCH", name, r["key"]))
            if name == "Opportunities" and "Property" in r["lookups"]:
                pk = r["lookups"]["Property"][1]
                if pk in prop_customer and prop_customer[pk] != r["lookups"].get("CustomerId", (None, None))[1]:
                    findings.append(("PROPERTY_CUSTOMER_MISMATCH", name, r["key"]))
            if name == "Contracts" and "OpportunityLookup" in r["lookups"]:
                oid = r["lookups"]["OpportunityLookup"][1]
                customer = r["lookups"].get("CustomerLookup", (None, None))[1]
                prop = r["lookups"].get("PropertyLookup", (None, None))[1]
                if oid in opportunity_customer and (customer != opportunity_customer[oid] or prop != opportunity_property[oid]):
                    findings.append(("CONTRACT_OPPORTUNITY_MISMATCH", name, r["key"]))

    # reuse the data-quality gate from PR #36 when present and checking the repo's own inputs
    dq_path = ROOT / "tools" / "dq" / "validate_seed.py"
    if use_dq is None:
        use_dq = (Path(schema_path).resolve() == _REPO_SCHEMA.resolve()
                  and Path(sample_dir).resolve() == _REPO_SAMPLE.resolve())
    if use_dq and dq_path.is_file():
        spec = importlib.util.spec_from_file_location("_loader_dq", dq_path)
        dq = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dq)
        for f in dq.validate(schema_path, sample_dir)[0]:
            findings.append(("DQ_" + f.code, f.list_name, f.record_id))

    if findings:
        raise LoaderError("validation failed", sorted(set(findings)))

    for name, _, _ in ALL_DATASETS:
        for r in out[name]:
            r["hash"] = row_hash(r["fields"], r["lookups"])
            del r["_row"]
    manifest = {
        "schemaSha256": schema_sha,
        "csvSha256": csv_shas,
        "rowCounts": {n: len(out[n]) for n, _, _ in ALL_DATASETS},
    }
    return out, manifest


# -------------------------------------------------------------------- plan
def build_plan(rows, manifest, canonical_site):
    """Plan with counts and business IDs only (no field values)."""
    loadable = {n for n, _, _ in DATASETS}
    run_id = _sha(json.dumps([manifest["schemaSha256"], manifest["csvSha256"], canonical_site],
                             sort_keys=True).encode("utf-8"))[:16]
    return {
        "mode": "dry-run",
        "runId": run_id,
        "targetUrlFingerprint": _sha(canonical_site.encode("utf-8"))[:12],
        "schemaSha256": manifest["schemaSha256"][:12],
        "lists": [
            dict({"list": n, "order": i + 1, "rows": len(rows[n]), "wouldCreate": len(rows[n]) if n in loadable else 0,
                  "ids": [r["key"] for r in rows[n]]}, **({} if n in loadable else {"executeSupported": False}))
            for i, (n, _, _) in enumerate(ALL_DATASETS)
        ],
    }


def authorize_site(site, allowlist_path):
    """Return the canonical allowlisted URL (CLI dry-run) or raise a value-free LoaderError."""
    try:
        return site_guard.check_site(site, site_guard.load_allowlist(allowlist_path))
    except site_guard.GuardError:
        raise LoaderError("site refused", [("SITE_REFUSED", "-", "-")]) from None


# ----------------------------------------------------------------- execute
def _attempt(fn, *args):
    """Run a client/guard call; return (ok, value). Raw exception text is dropped on purpose
    (it may contain row values or secrets), and nothing is chained to the caller's exception."""
    try:
        return True, fn(*args)
    except Exception:  # noqa: BLE001 - every failure becomes a fixed code at the call site
        return False, None


def execute(client, site_url, approval_ref):
    """Idempotent create-only load through an abstract Client (tests use FakeClient only).

    TRUST IS RE-DERIVED ON EVERY CALL from raw inputs; nothing the caller built is an authority:
      * `site_url` must be a plain `str` (subclasses/other objects refused). It is checked here
        against the allowlist loaded here from the committed allowed_sites.txt via the #24 guard
        (`site_guard.ALLOWLIST_PATH`); there is no caller-supplied allowlist or pattern list.
      * rows are rebuilt here from the committed schema + sample CSVs with the full `validate()`
        (schema fields, Choice/type/required checks, referential integrity, synthetic/PII rules, DQ
        gate when present). There is no `rows` parameter, so a forged plan cannot be passed in.
      * after connect(), `client.connected_site_url()` is compared with the freshly normalized
        allowlisted URL; any mismatch/error disconnects and stops before the first read or write.
    Gate order (each fails closed with ZERO client calls until connect):
      client type -> approval ref -> site guard -> full validation -> connect -> post-connect
      verification -> preflight reads -> creates -> disconnect.
    A same-key row with a different hash is a CONFLICT that aborts before the first write; identical
    rows are skipped (re-run creates 0). Client exception text is never propagated. Returns per-list
    counts (no values).
    """
    if not isinstance(client, Client):
        raise LoaderError("client must implement Client")
    if type(site_url) is not str:
        raise LoaderError("site refused", [("SITE_REFUSED", "-", "-")])
    ok, _ = _attempt(site_guard.check_approval, approval_ref)
    if not ok:
        raise LoaderError("approval refused", [("APPROVAL_REFUSED", "-", "-")])
    ok, canonical = _attempt(lambda: site_guard.check_site(site_url, site_guard.load_allowlist(site_guard.ALLOWLIST_PATH)))
    if not ok or type(canonical) is not str:
        raise LoaderError("site refused", [("SITE_REFUSED", "-", "-")])
    rows, _manifest = validate(DEFAULT_SCHEMA, DEFAULT_SAMPLE)  # full re-derivation; raises LoaderError

    ok, _ = _attempt(client.connect, canonical)
    if not ok:
        _attempt(client.disconnect)
        raise LoaderError("connect failed", [("CONNECT_FAILED", "-", "-")])
    try:
        ok, url = _attempt(client.connected_site_url)
        same = False
        if ok and type(url) is str:
            ok2, again = _attempt(lambda: site_guard.check_site(url, site_guard.load_allowlist(site_guard.ALLOWLIST_PATH)))
            same = ok2 and again == canonical
        if not same:
            raise LoaderError("connected site verification failed; disconnected before any read or write",
                              [("CONNECTED_SITE_MISMATCH", "-", "-")])
        return _load(rows, client)
    finally:
        _attempt(client.disconnect)


def _load(rows, client):
    todo, summary, conflicts = [], {}, []
    for name, _, _ in DATASETS:
        s = summary[name] = {"attempted": 0, "created": 0, "skippedIdentical": 0, "conflicts": 0, "failed": 0}
        for r in rows[name]:
            # Optional links to plan-only lists are deliberately not emitted by
            # the approved writer; keep the wire hash aligned with that payload.
            writable_lookups = {field: parent for field, parent in r["lookups"].items()
                                if parent[0] in _WRITABLE_LISTS}
            writable_hash = row_hash(r["fields"], writable_lookups)
            ok, existing = _attempt(client.get_row_hash, name, r["key"])
            if not ok:
                raise LoaderError("preflight read failed", [("PREFLIGHT_FAILED", name, r["key"])])
            if existing is None:
                todo.append((name, r, writable_lookups, writable_hash))
            elif existing == writable_hash:
                s["skippedIdentical"] += 1
            else:
                s["conflicts"] += 1
                conflicts.append(("CONFLICT", name, r["key"]))
    if conflicts:
        raise LoaderError("conflicting existing items; nothing was written", conflicts)

    for name, r, writable_lookups, writable_hash in todo:  # already in dependency order
        s = summary[name]
        s["attempted"] += 1
        ok, _ = _attempt(client.create_item, name, r["key"], r["fields"], writable_lookups, writable_hash)
        if not ok:
            s["failed"] += 1
            raise LoaderError("write failed; later items were not attempted", [("WRITE_FAILED", name, r["key"])])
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
        try:
            site = authorize_site(args.site, args.allowlist)
        except OSError:
            raise LoaderError("allowlist unreadable", [("ALLOWLIST_UNREADABLE", "-", "-")])
        rows, manifest = validate(args.schema, args.sample_dir)
        text = json.dumps(build_plan(rows, manifest, site), ensure_ascii=False, indent=2) + "\n"
    except LoaderError as e:
        print("FAIL: %s" % e)
        for code, lst, rid in e.findings[:50]:
            print("  %s %s %s" % (code, lst, rid))
        return 1
    if args.out:
        try:
            args.out.write_text(text, encoding="utf-8", newline="\n")
        except OSError:
            print("FAIL: plan could not be written")
            return 1
        print("plan written (dry-run): %d lists" % len(json.loads(text)["lists"]))
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
