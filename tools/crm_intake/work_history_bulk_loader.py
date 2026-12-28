"""Validate and batch a WorkHistory import CSV for bulk loading (offline only).

Usage:
    python -m tools.crm_intake.work_history_bulk_loader \
        --csv work_history_import.csv --properties properties.csv \
        [--existing work_history.csv] [--batch-size 200] [--out-dir batches/] [--report r.json]

Validates against provisioning/schema/lists.json (list internalName WorkHistory):
header columns, required fields, Choice values, ISO dates, WorkId format/uniqueness,
Customer==CustomerCode / Property==PropertyCode, PropertyId existence in properties.csv,
and duplicates against ``--existing``.  On success it splits the rows into batch CSVs
(UTF-8 BOM, SharePoint / Power Automate import friendly).  Nothing is sent to
SharePoint; exit code 1 if any error is found (no batches are written then).
Diagnostics contain row numbers, column and business IDs only, never free-text values.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "provisioning" / "schema" / "lists.json"
LIST_NAME = "WorkHistory"
DEFAULT_BATCH = 200
MAX_BATCH = 1000


def load_fields(schema_path: Path = SCHEMA) -> Dict[str, dict]:
    data = json.loads(Path(schema_path).read_text(encoding="utf-8-sig"))
    for lst in data["lists"]:
        if lst["internalName"] == LIST_NAME:
            return {f["internalName"]: f for f in lst["fields"] if f["type"] != "Calculated"}
    raise KeyError(LIST_NAME)


def read_csv(path: str) -> List[Dict[str, str]]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _header(path: str) -> List[str]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return next(csv.reader(fh), [])


def _is_date(v: str) -> bool:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        return False
    try:
        date.fromisoformat(v)
        return True
    except ValueError:
        return False


def validate(rows: List[Dict[str, str]], header: List[str], fields: Dict[str, dict],
             property_ids: Optional[set] = None,
             existing: Optional[List[Dict[str, str]]] = None) -> List[str]:
    errs: List[str] = []
    if not rows:
        return ["EMPTY: no data rows"]
    unknown = [c for c in header if c not in fields and c != "Title"]
    if unknown:
        errs.append(f"HEADER: unknown columns {unknown}")
    missing_cols = [n for n, f in fields.items() if f.get("required") and n not in header]
    if "Title" not in header:
        missing_cols.append("Title")
    if missing_cols:
        errs.append(f"HEADER: missing required columns {missing_cols}")
    ex_ids = {(r.get("WorkId") or "").strip() for r in existing or []}
    ex_props = {(r.get("PropertyCode") or "").strip() for r in existing or []} - {""}
    seen_ids, seen_props = set(), set()
    for i, r in enumerate(rows, start=2):  # line 1 = header
        wid = (r.get("WorkId") or "").strip()
        tag = f"line {i} ({wid or '-'})"
        if not (r.get("Title") or "").strip():
            errs.append(f"{tag}: Title empty")
        for n, f in fields.items():
            v = (r.get(n) or "").strip()
            if f.get("required") and not v:
                errs.append(f"{tag}: {n} required")
            if not v:
                continue
            if f["type"] == "Choice" and v not in f.get("choices", []):
                errs.append(f"{tag}: {n} not in schema choices")
            if f["type"] == "DateTime" and not _is_date(v):
                errs.append(f"{tag}: {n} not YYYY-MM-DD")
        if wid and not re.fullmatch(r"W\d{5}", wid):
            errs.append(f"{tag}: WorkId format must be W+5 digits")
        if wid in seen_ids:
            errs.append(f"{tag}: duplicate WorkId in CSV")
        if wid in ex_ids:
            errs.append(f"{tag}: WorkId already exists")
        seen_ids.add(wid)
        for lk, code in (("Customer", "CustomerCode"), ("Property", "PropertyCode")):
            a, b = (r.get(lk) or "").strip(), (r.get(code) or "").strip()
            if a != b:
                errs.append(f"{tag}: {lk} != {code}")
        pc = (r.get("PropertyCode") or "").strip()
        if pc:
            if property_ids is not None and pc not in property_ids:
                errs.append(f"{tag}: PropertyCode {pc} not in properties")
            if pc in seen_props:
                errs.append(f"{tag}: duplicate PropertyCode {pc} in CSV")
            if pc in ex_props:
                errs.append(f"{tag}: PropertyCode {pc} already has work history")
            seen_props.add(pc)
        s, c = (r.get("StartDate") or "").strip(), (r.get("CompletedOn") or "").strip()
        if _is_date(s) and _is_date(c) and s > c:
            errs.append(f"{tag}: StartDate after CompletedOn")
        if (r.get("WorkStatus") or "").strip() == "引き渡し" and not c:
            errs.append(f"{tag}: 引き渡し requires CompletedOn")
    return errs


def split_batches(rows: List[Dict[str, str]], size: int) -> List[List[Dict[str, str]]]:
    if not 1 <= size <= MAX_BATCH:
        raise ValueError(f"batch size must be 1..{MAX_BATCH}")
    return [rows[i:i + size] for i in range(0, len(rows), size)]


def write_batches(batches: List[List[Dict[str, str]]], header: List[str], out_dir: str) -> List[str]:
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for n, b in enumerate(batches, start=1):
        p = os.path.join(out_dir, f"work_history_batch_{n:03d}.csv")
        with open(p, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=header)
            w.writeheader()
            w.writerows(b)
        paths.append(p)
    return paths


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--csv", required=True)
    ap.add_argument("--properties", required=True)
    ap.add_argument("--existing")
    ap.add_argument("--batch-size", type=int, default=DEFAULT_BATCH)
    ap.add_argument("--out-dir")
    ap.add_argument("--report")
    a = ap.parse_args(argv)
    try:
        fields = load_fields()
        header, rows = _header(a.csv), read_csv(a.csv)
        props = {(p.get("PropertyId") or "").strip() for p in read_csv(a.properties)} - {""}
        existing = read_csv(a.existing) if a.existing else None
        errs = validate(rows, header, fields, props, existing)
        batches = split_batches(rows, a.batch_size)
    except (OSError, ValueError, KeyError, csv.Error, UnicodeDecodeError, json.JSONDecodeError) as e:
        print(f"ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    report = {"rows": len(rows), "errors": len(errs), "batches": len(batches),
              "batchSize": a.batch_size, "errorList": errs[:200]}
    if a.report:
        Path(a.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if errs:
        for e in errs[:50]:
            print(e, file=sys.stderr)
        print(f"FAILED: {len(errs)} error(s); no batches written", file=sys.stderr)
        return 1
    if a.out_dir:
        write_batches(batches, header, a.out_dir)
    print(f"OK rows={len(rows)} batches={len(batches)}" + (f" out={a.out_dir}" if a.out_dir else " (dry-run)"),
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
