"""Static verifier: WorkHistory→Opportunity linkage and new-customer Title fallback.

1. Sample data (provisioning/sample): every WorkHistory row with an Opportunity must
   mirror it in OpportunityCode, point at an existing Opportunities row, and agree on
   customer (and WorkId when the opportunity carries one). The loader skips this
   Lookup (target list not loaded), so nobody else checks it.
2. Canvas export (docs/powerapps/p1_export_v42): the work-history card shows
   OpportunityCode, and a newly registered customer always ends up with a Title
   (Form2.OnSuccess patch + display fallbacks).
Stdlib only, offline.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "provisioning" / "sample"
EXPORT = ROOT / "docs" / "powerapps" / "p1_export_v42"


def _rows(path: Path) -> List[Dict[str, str]]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def check_data(work: List[Dict[str, str]], opps: List[Dict[str, str]]) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    by_id = {o["OpportunityId"]: o for o in opps}
    for w in work:
        lk, code, wid = (w.get("Opportunity") or "").strip(), (w.get("OpportunityCode") or "").strip(), w.get("WorkId")
        if not lk and not code:
            continue
        if lk != code:
            out.append({"code": "OPP_CODE_MISMATCH", "message": f"{wid}: Opportunity={lk!r} OpportunityCode={code!r}"})
        o = by_id.get(lk or code)
        if o is None:
            out.append({"code": "OPP_ORPHAN", "message": f"{wid}: opportunity {lk or code} not found"})
            continue
        if o.get("CustomerCode") != w.get("CustomerCode"):
            out.append({"code": "OPP_CUSTOMER_MISMATCH", "message": f"{wid}: customer differs from {o['OpportunityId']}"})
        if o.get("WorkId") and o["WorkId"] != wid:
            out.append({"code": "OPP_WORK_MISMATCH", "message": f"{wid}: {o['OpportunityId']} belongs to {o['WorkId']}"})
    return out


def check_canvas(screen1: str, screen3: str) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []

    def need(ok: bool, code: str, msg: str) -> None:
        if not ok:
            out.append({"code": code, "message": msg})

    need("ThisItem.OpportunityCode" in screen1, "WORK_CARD_NO_OPP", "galWorkHistory must show ThisItem.OpportunityCode")
    need("ThisItem.OpportunityLookup" not in screen1, "LOOKUP_IN_UI", "use the Code column, not the Lookup, in the UI")
    need("Coalesce(ThisItem.タイトル, ThisItem.'顧客名(正規化)')" in screen1, "LIST_TITLE_FALLBACK", "lblCustName needs Title fallback")
    need("galCustomers.Selected.'顧客名(正規化)'" in screen1, "HEADER_TITLE_FALLBACK", "lblDetailHeader needs Title fallback")
    need("StartsWith('顧客名(正規化)'" in screen1, "SEARCH_NAME", "customer search must include 顧客名(正規化)")
    need("Patch('顧客V1(検証用)', Form2.LastSubmit, {タイトル:" in screen3, "NO_TITLE_PATCH", "Form2.OnSuccess must fill タイトル")
    need("IsBlank(Trim(Form2.LastSubmit.タイトル))" in screen3, "TITLE_OVERWRITE_GUARD", "must only fill a blank タイトル (whitespace counts as blank)")
    return out


def main() -> int:
    v = check_data(_rows(SAMPLE / "work_history.csv"), _rows(SAMPLE / "opportunities.csv"))
    v += check_canvas((EXPORT / "Screen1.fx.yaml").read_text(encoding="utf-8"), (EXPORT / "Screen3.fx.yaml").read_text(encoding="utf-8"))
    for x in v:
        print(x["code"], x["message"])
    return 1 if v else 0


if __name__ == "__main__":
    sys.exit(main())
