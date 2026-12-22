"""Generate WorkHistory import CSV rows from a Properties list export.

Usage:
    python -m tools.crm_intake.work_history_from_properties \
        --properties properties.csv [--existing work_history.csv] --out out.csv

Schema-driven deviations from the original request (provisioning/schema/lists.json):
* WorkId is ``W`` + 5 digits (schema width=5); numbering continues after the
  max WorkId in ``--existing`` (default start W00001).
* Properties has no 竣工年月日 column, only ``BuiltYear``.  CompletedOn is
  ``BuiltYear-01-01`` (year precision only) and StartDate is 6 months earlier.
* WorkStatus has no 施工中 choice; rows without BuiltYear use 着工.
* Source has no ExcelImport choice; 過去取込 is used.
* AssignedTo is left blank (property titles carry no staff name).
Rows whose PropertyId already appears as PropertyCode in ``--existing`` are skipped.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from typing import Dict, Iterable, List, Optional, Set

COLUMNS = ["Title", "WorkId", "Customer", "CustomerCode", "Property", "PropertyCode",
           "WorkClass", "WorkType", "StartDate", "CompletedOn", "WorkStatus",
           "AssignedTo", "Source"]

WORK_TYPE_BY_BUILDING = {
    "戸建": "新築", "マンション": "新築", "アパート": "新築",
    "店舗": "新築", "事務所": "新築", "工場・倉庫": "新築", "その他": "その他",
}
SOURCE = "過去取込"


def infer_work_type(building_type: str) -> str:
    return WORK_TYPE_BY_BUILDING.get((building_type or "").strip(), "新築")


def _parse_year(value: str) -> Optional[int]:
    m = re.fullmatch(r"\s*(\d{4})(?:\.0+)?\s*", value or "")
    return int(m.group(1)) if m else None


def max_work_number(existing: Iterable[Dict[str, str]]) -> int:
    top = 0
    for row in existing:
        m = re.fullmatch(r"W(\d+)", (row.get("WorkId") or "").strip())
        if m:
            top = max(top, int(m.group(1)))
    return top


def build_rows(properties: List[Dict[str, str]],
               existing: Optional[List[Dict[str, str]]] = None) -> List[Dict[str, str]]:
    existing = existing or []
    seen: Set[str] = {(r.get("PropertyCode") or "").strip() for r in existing}
    seen.discard("")
    counter = max_work_number(existing)
    out: List[Dict[str, str]] = []
    for p in properties:
        pid = (p.get("PropertyId") or "").strip()
        if not pid or pid in seen:
            continue
        seen.add(pid)
        counter += 1
        year = _parse_year(p.get("BuiltYear", ""))
        out.append({
            "Title": f"{infer_work_type(p.get('BuildingType', ''))}工事(過去取込)",
            "WorkId": f"W{counter:05d}",
            "Customer": (p.get("Customer") or "").strip(),
            "CustomerCode": (p.get("CustomerCode") or "").strip(),
            "Property": pid,
            "PropertyCode": pid,
            "WorkClass": "通常",
            "WorkType": infer_work_type(p.get("BuildingType", "")),
            "StartDate": f"{year - 1}-07-01" if year else "",
            "CompletedOn": f"{year}-01-01" if year else "",
            "WorkStatus": "引き渡し" if year else "着工",
            "AssignedTo": "",
            "Source": SOURCE,
        })
    return out


def _read(path: str) -> List[Dict[str, str]]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--properties", required=True)
    ap.add_argument("--existing")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    props = _read(args.properties)
    existing = _read(args.existing) if args.existing else []
    rows = build_rows(props, existing)
    with open(args.out, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(f"properties={len(props)} existing={len(existing)} generated={len(rows)} "
          f"skipped={len(props) - len(rows)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
