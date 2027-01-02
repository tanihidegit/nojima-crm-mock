"""Read-only, all-outcome opportunity/property reconciliation. No network or writes to CRM.

Accepts CSV or a complete SharePoint Atom feed saved through an authorized browser.
Outputs contain identifiers only and must stay outside every Git worktree.
`linked` is always zero: this auditor cannot prove who performed historical writes.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET

ATOM = "http://www.w3.org/2005/Atom"
META = "http://schemas.microsoft.com/ado/2007/08/dataservices/metadata"
DATA = "http://schemas.microsoft.com/ado/2007/08/dataservices"
FIELDS = {
    "opportunities": ("Id", "OpportunityId", "CustomerCode", "PropertyCode", "PropertyId", "Outcome", "Modified"),
    "properties": ("Id", "PropertyId", "CustomerCode", "Modified"),
    "works": ("Id", "WorkId", "CustomerCode", "PropertyCode", "OpportunityCode", "Modified"),
}


def read_snapshot(path, kind):
    path = Path(path)
    if path.suffix.lower() == ".xml":
        root = ET.fromstring(path.read_bytes())
        if root.tag != f"{{{ATOM}}}feed":
            raise ValueError("EXPECTED_ATOM_FEED")
        if any(x.get("rel") == "next" for x in root.findall(f"{{{ATOM}}}link")):
            raise ValueError("INCOMPLETE_PAGINATED_SNAPSHOT")
        rows = []
        for entry in root.findall(f"{{{ATOM}}}entry"):
            props = entry.find(f"{{{ATOM}}}content/{{{META}}}properties")
            if props is None:
                raise ValueError("MISSING_ENTRY_PROPERTIES")
            row = {x.tag.removeprefix(f"{{{DATA}}}"): x.text or "" for x in props}
            rows.append(row)
    else:
        with path.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            if not set(FIELDS[kind]).issubset(reader.fieldnames or []):
                raise ValueError("MISSING_SNAPSHOT_COLUMNS")
            rows = list(reader)
    for row in rows:
        if not set(FIELDS[kind]).issubset(row):
            raise ValueError("MISSING_SNAPSHOT_COLUMNS")
    return [{k: str(r[k] or "") for k in FIELDS[kind]} for r in rows]


def unique_index(rows, field):
    out = {}
    for row in rows:
        value = row[field]
        if not value or value != value.strip() or value in out:
            raise ValueError(f"MISSING_OR_DUPLICATE_{field.upper()}")
        out[value] = row
    return out


def audit(opps, props, works):
    """Every source row appears exactly once; do not infer missing properties."""
    for rows, key in ((opps, "OpportunityId"), (props, "PropertyId"), (works, "WorkId")):
        unique_index(rows, "Id")
        unique_index(rows, key)
    by_code = unique_index(props, "PropertyId")
    by_id = unique_index(props, "Id")
    by_customer = defaultdict(list)
    for prop in props:
        if prop["CustomerCode"]:
            by_customer[prop["CustomerCode"]].append(prop)
    direct = defaultdict(list)
    for work in works:
        if work["OpportunityCode"]:
            direct[work["OpportunityCode"]].append(work)
    results = []
    for opp in opps:
        customer, code, lookup = (opp[k] for k in ("CustomerCode", "PropertyCode", "PropertyId"))
        reason, status = "", "unmatched"
        if not customer or customer != customer.strip():
            reason = "MISSING_OR_INVALID_CUSTOMER_CODE"
        elif code or lookup:
            prop = by_code.get(code)
            work_conflict = any((w["CustomerCode"] and w["CustomerCode"] != customer)
                                or (w["PropertyCode"] and w["PropertyCode"] != code)
                                for w in direct[opp["OpportunityId"]])
            if not prop or prop["CustomerCode"] != customer or by_id.get(lookup) != prop:
                reason = "EXISTING_LINK_CONFLICT_OR_PARTIAL"
            elif work_conflict:
                reason = "DIRECT_WORK_CANONICAL_CONFLICT"
            else:
                status, reason = "already-linked", "CODE_LOOKUP_CUSTOMER_EXACT"
        elif not by_customer[customer]:
            reason = "NO_PROPERTY_FOR_CUSTOMER"
        else:
            # Candidate evidence is a queue for human review, never a completed link.
            candidates = {w["PropertyCode"] for w in direct[opp["OpportunityId"]]
                          if w["CustomerCode"] == customer and w["PropertyCode"] in by_code
                          and by_code[w["PropertyCode"]]["CustomerCode"] == customer}
            conflicts = any((w["CustomerCode"] and w["CustomerCode"] != customer) or
                            (w["PropertyCode"] and (w["PropertyCode"] not in by_code or by_code[w["PropertyCode"]]["CustomerCode"] != customer))
                            for w in direct[opp["OpportunityId"]])
            reason = ("CONFLICTING_DIRECT_WORK_EVIDENCE" if candidates and conflicts else
                      "UNAPPROVED_DIRECT_CANDIDATE" if len(candidates) == 1 else "NO_UNIQUE_DIRECT_EVIDENCE")
        results.append({"item_id": opp["Id"], "opportunity_id": opp["OpportunityId"],
                        "status": status, "reason": reason, "outcome": opp["Outcome"]})
    counts = Counter(r["status"] for r in results)
    summary = {"source_opportunities": len(opps), "source_properties": len(props), "source_works": len(works),
               "linked": 0, "already-linked": counts["already-linked"], "unmatched": counts["unmatched"],
               "unmatched_reasons": dict(Counter(r["reason"] for r in results if r["status"] == "unmatched")),
               "unmatched_outcomes": dict(Counter(r["outcome"] for r in results if r["status"] == "unmatched"))}
    already = {r["opportunity_id"] for r in results if r["status"] == "already-linked"}
    summary["already_linked_direct_works_missing_property_code"] = sum(
        not w["PropertyCode"] for oid in already for w in direct[oid])
    assert sum(summary[k] for k in ("linked", "already-linked", "unmatched")) == len(opps)
    return results, summary


def external_output(path):
    resolved = Path(path).resolve()
    if any((p / ".git").exists() for p in (resolved, *resolved.parents)):
        raise ValueError("OUTPUT_MUST_BE_OUTSIDE_GIT_WORKTREES")
    return resolved


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for kind in FIELDS:
        parser.add_argument("--" + kind, type=Path, required=True)
    for kind in FIELDS:
        parser.add_argument("--expected-" + kind, type=int, required=True,
                            help="Count from the independently established source manifest")
    parser.add_argument("--out-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        out = external_output(args.out_dir)
        if out.exists():
            raise ValueError("OUTPUT_ALREADY_EXISTS_USE_A_NEW_RUN_DIRECTORY")
        paths = {kind: getattr(args, kind) for kind in FIELDS}
        rows, summary = audit(*(read_snapshot(paths[k], k) for k in FIELDS))
        expected = {kind: getattr(args, "expected_" + kind) for kind in FIELDS}
        actual = {"opportunities": summary["source_opportunities"], "properties": summary["source_properties"], "works": summary["source_works"]}
        if expected["opportunities"] <= 0 or any(expected[k] < 0 or expected[k] != actual[k] for k in FIELDS):
            raise ValueError("SOURCE_MANIFEST_COUNT_MISMATCH")
        summary["source_manifest_counts"] = expected
        summary["source_sha256"] = {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in paths.items()}
        out.mkdir(parents=True)
        with (out / "classification.csv").open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=("item_id", "opportunity_id", "status", "reason", "outcome"))
            writer.writeheader()
            writer.writerows(rows)
        (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(summary, ensure_ascii=False))
        return 0
    except (ValueError, OSError, ET.ParseError) as exc:
        # Do not echo input rows, XML, file names, or personal data on failures.
        print(f"AUDIT_REFUSED: {type(exc).__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
