"""Build PropertyInspection initial-import candidates from a customer roster.

Usage:
    python -I tools/crm_intake/inspection_initial_import.py \
        --roster roster.csv --properties properties.csv [--existing inspections.csv] \
        --run-id INSPIMP-20260101-1 --out out_dir [--dry-run]

Spec: docs/flows/property_inspection_initial_import_spec.md
* Dry-run is the default and the only supported mode: no tenant API is ever called.
* Roster columns are the InspectionType names (3ヶ月点検 ... クレーム/最終巡回);
  the property is matched via ``PropertyId`` (preferred) or a unique ``CustomerCode``.
* Idempotency key is PropertyCode + InspectionType; duplicates inside one input are an error.
* Reports contain business IDs and counts only (no names/addresses/raw cell values).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from datetime import date, datetime
from typing import Dict, Iterable, List, Optional, Tuple

INSPECTION_TYPES = ["1ヶ月点検", "3ヶ月点検", "6ヶ月点検", "12ヶ月点検", "2年点検",
                    "3年点検", "4年点検", "5年点検", "10年点検", "最終巡回", "クレーム"]
DONE_WORDS = {"済", "済み", "○", "〇", "◯", "実施", "実施済"}
NOT_DONE_WORDS = {"×", "✕", "未", "未実施"}
NA_WORDS = {"対象外", "－", "-", "ー", "―"}
MIN_DATE = date(1990, 1, 1)


class DuplicateInputError(ValueError):
    pass


def parse_cell(value, today: date) -> Tuple[str, Optional[str], Optional[str]]:
    """Return (kind, status, performed_on). kind: row | blank | review.

    review reason codes are returned in the status slot."""
    if value is None:
        return "blank", None, None
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        d = value
    else:
        s = str(value).strip()
        if s == "":
            return "blank", None, None
        if s in DONE_WORDS:
            return "row", "実施済", None
        if s in NOT_DONE_WORDS:
            return "row", "未実施", None
        if s in NA_WORDS:
            return "row", "対象外", None
        m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[ T].*)?", s)
        if not m:
            return "review", "UNPARSEABLE", None
        try:
            d = date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return "review", "UNPARSEABLE", None
    if d < MIN_DATE or (d - today).days > 365:
        return "review", "DATE_OUT_OF_RANGE", None
    return "row", "実施済", d.isoformat()


def max_inspection_number(existing: Iterable[Dict[str, str]]) -> int:
    top = 0
    for r in existing:
        m = re.fullmatch(r"IN-(\d+)", (r.get("InspectionId") or "").strip())
        if m:
            top = max(top, int(m[1]))
    return top


def build(roster: List[Dict], properties: List[Dict[str, str]],
          existing: Optional[List[Dict[str, str]]], run_id: str,
          today: Optional[date] = None) -> Tuple[List[Dict[str, str]], Dict]:
    today = today or date.today()
    existing = existing or []
    by_pid = {(p.get("PropertyId") or "").strip(): p for p in properties if (p.get("PropertyId") or "").strip()}
    by_cust: Dict[str, List[Dict[str, str]]] = {}
    for p in by_pid.values():
        by_cust.setdefault((p.get("CustomerCode") or "").strip(), []).append(p)
    existing_keys = {((r.get("PropertyCode") or "").strip(), (r.get("InspectionType") or "").strip())
                     for r in existing}
    counter = max_inspection_number(existing)
    seen_input = set()
    out: List[Dict[str, str]] = []
    rep = {"roster_rows": len(roster), "match_ok": 0, "match_none": 0, "match_multiple": 0,
           "created_by_type": Counter(), "created_by_status": Counter(),
           "skip_existing": 0, "skip_blank": 0, "skip_unparseable": 0, "skip_date_range": 0,
           "needs_review": [], "needs_pending_date": []}
    for idx, r in enumerate(roster, start=2):  # row 1 = header
        pid = str(r.get("PropertyId") or "").strip()
        cust = str(r.get("CustomerCode") or "").strip()
        prop = None
        if pid:
            prop = by_pid.get(pid)
        elif cust:
            cands = by_cust.get(cust, [])
            if len(cands) > 1:
                rep["match_multiple"] += 1
                rep["needs_review"].append((idx, cust, "MATCH_MULTIPLE"))
                continue
            prop = cands[0] if cands else None
        if prop is None:
            rep["match_none"] += 1
            rep["needs_review"].append((idx, pid or cust, "MATCH_NONE"))
            continue
        rep["match_ok"] += 1
        code = prop["PropertyId"].strip()
        for itype in INSPECTION_TYPES:
            if itype not in r:
                continue
            kind, status, performed = parse_cell(r[itype], today)
            if kind == "blank":
                rep["skip_blank"] += 1
                continue
            if kind == "review":
                key = "skip_unparseable" if status == "UNPARSEABLE" else "skip_date_range"
                rep[key] += 1
                rep["needs_review"].append((idx, code, f"{status}:{itype}"))
                continue
            key = (code, itype)
            if key in seen_input:
                raise DuplicateInputError(f"duplicate key in input: {code} {itype} (row {idx})")
            seen_input.add(key)
            if key in existing_keys:
                rep["skip_existing"] += 1
                continue
            if status == "実施済" and performed is None:
                rep["needs_pending_date"].append((idx, code, itype))
            counter += 1
            out.append({
                "InspectionId": f"IN-{counter:04d}",
                "Property": code,
                "PropertyCode": code,
                "CustomerCode": (prop.get("CustomerCode") or "").strip(),
                "InspectionType": itype,
                "InspectionStatus": status,
                "ScheduledOn": "",
                "PerformedOn": performed or "",
                "Inspector": "",
                "ResultNote": "",
                "RunId": run_id,
            })
            rep["created_by_type"][itype] += 1
            rep["created_by_status"][status] += 1
    return out, rep


def render_report(rep: Dict, run_id: str, n_out: int) -> str:
    L = [f"# 点検実績 初期投入レポート ({run_id})", "", "モード: dry-run（テナント API 未呼出）", "",
         "## 件数", "",
         f"- 入力行数: {rep['roster_rows']}",
         f"- 物件突合: 成功 {rep['match_ok']} / 失敗 {rep['match_none']} / 複数候補 {rep['match_multiple']}",
         f"- 投入候補: {n_out}", "", "### 種別ごとの作成件数", ""]
    L += [f"- {t}: {rep['created_by_type'].get(t, 0)}" for t in INSPECTION_TYPES]
    L += ["", "### ステータス別件数", ""]
    L += [f"- {s}: {rep['created_by_status'].get(s, 0)}" for s in ["実施済", "未実施", "対象外"]]
    L += ["", "## スキップ内訳", "",
          f"- 既存重複: {rep['skip_existing']}",
          f"- 空欄: {rep['skip_blank']}",
          f"- 解釈不能: {rep['skip_unparseable']}",
          f"- 日付範囲外: {rep['skip_date_range']}", "", "## 要確認一覧（行番号・業務ID・理由コード）", ""]
    items = [f"- 行{i} {k} {c}" for i, k, c in rep["needs_review"]]
    items += [f"- 行{i} {k} {t} PERFORMED_DATE_MISSING" for i, k, t in rep["needs_pending_date"]]
    L += items or ["- なし"]
    return "\n".join(L) + "\n"


def _read_csv(path: str) -> List[Dict[str, str]]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _read_roster(path: str) -> List[Dict]:
    if path.lower().endswith((".xlsx", ".xlsm")):
        import openpyxl  # existing dependency, only needed for Excel input
        ws = openpyxl.load_workbook(path, read_only=True, data_only=True).active
        rows = list(ws.iter_rows(values_only=True))
        header = [str(h).strip() if h is not None else "" for h in rows[0]]
        return [dict(zip(header, r)) for r in rows[1:]]
    return _read_csv(path)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--roster", required=True)
    ap.add_argument("--properties", required=True)
    ap.add_argument("--existing")
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dry-run", action="store_true", default=True,
                    help="default and only mode; tenant APIs are never called")
    args = ap.parse_args(argv)
    import os
    try:
        rows, rep = build(_read_roster(args.roster), _read_csv(args.properties),
                          _read_csv(args.existing) if args.existing else [], args.run_id)
    except DuplicateInputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    os.makedirs(args.out, exist_ok=True)
    base = os.path.join(args.out, f"inspection_import_{args.run_id}")
    with open(base + ".json", "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=2)
    with open(base + "_report.md", "w", encoding="utf-8") as fh:
        fh.write(render_report(rep, args.run_id, len(rows)))
    print(f"roster={rep['roster_rows']} created={len(rows)} skipped_existing={rep['skip_existing']} "
          f"review={len(rep['needs_review'])}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
