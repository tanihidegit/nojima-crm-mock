#!/usr/bin/env python3
"""Data-quality checks for the CRM CSV set (stdlib only, read-only).

  python -I tools/qa/check_quality.py tools/qa/out/defect
Exit code 0 = no findings, 1 = findings, 2 = usage/IO error.

Finding codes:
  MISSING_ID / MISSING_NAME / MISSING_REQUIRED  required fields empty
  DUP_ID                  primary key used more than once
  BAD_DATE                unparsable or out-of-range date (2020-01-01 .. today+2y)
  DATE_ORDER              project completion before start
  ORPHAN_*                reference to a parent ID that does not exist
  DUP_CUSTOMER            duplicate candidate (normalised name + city equal, IDs differ)
"""
import csv
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

TODAY = date(2026, 11, 16)
MIN_DATE, MAX_DATE = date(2020, 1, 1), TODAY + timedelta(days=730)
VALID_STATUS = {"OB", "商談中", "見込み", "小口のみ"}

PK = {"customers": "顧客ID", "deals": "商談ID", "contracts": "契約ID", "projects": "工事ID"}
REQUIRED = {
    "customers": ["顧客ID", "顧客名", "顧客区分", "所在地", "登録日"],
    "deals": ["商談ID", "顧客ID", "フェーズ"],
    "contracts": ["契約ID", "商談ID", "顧客ID", "契約日"],
    "projects": ["工事ID", "契約ID", "着工日"],
    "todos": ["ToDo", "関連種別", "関連ID"],
}
DATE_COLS = {"customers": ["登録日"], "deals": ["受注予定日"], "contracts": ["契約日"],
             "projects": ["着工日", "完成引渡日", "売上計上日"], "todos": ["期限"]}


def load(d):
    out = {}
    for name in REQUIRED:
        p = Path(d) / ("%s.csv" % name)
        with open(p, newline="", encoding="utf-8-sig") as f:
            out[name] = list(csv.DictReader(f))
    return out


def parse_date(s):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s or ""):
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def norm_name(s):
    s = unicodedata.normalize("NFKC", s or "")
    s = s.replace("(架空)", "").replace("(株)", "株式会社")
    return re.sub(r"\s+", "", s)


def run_checks(T):
    F = []  # (code, table, key, detail)

    def add(code, table, key, detail=""):
        F.append((code, table, key, detail))

    for t, rows in T.items():
        for r in rows:
            key = r.get(PK.get(t, ""), "") or r.get("ToDo", "") or "(no key)"
            for c in REQUIRED[t]:
                if not (r.get(c) or "").strip():
                    if t == "customers" and c == "顧客ID":
                        add("MISSING_ID", t, r.get("顧客名", ""), c)
                    elif t == "customers" and c == "顧客名":
                        add("MISSING_NAME", t, key, c)
                    else:
                        add("MISSING_REQUIRED", t, key, c)
            for c in DATE_COLS[t]:
                v = (r.get(c) or "").strip()
                if v == "":
                    continue
                d = parse_date(v)
                if d is None or not (MIN_DATE <= d <= MAX_DATE):
                    add("BAD_DATE", t, key, "%s=%r" % (c, v))
    for t, pk in PK.items():
        seen = defaultdict(int)
        for r in T[t]:
            v = (r.get(pk) or "").strip()
            if v:
                seen[v] += 1
        for v, n in seen.items():
            if n > 1:
                add("DUP_ID", t, v, "x%d" % n)
    for r in T["customers"]:
        st = (r.get("顧客状況") or "").strip()
        if st and st not in VALID_STATUS:
            add("BAD_STATUS", "customers", r.get("顧客ID", ""), st)
    ids = {k: {(r.get(PK[k]) or "").strip() for r in T[k]} - {""} for k in PK}
    for r in T["deals"]:
        if r["顧客ID"].strip() and r["顧客ID"] not in ids["customers"]:
            add("ORPHAN_DEAL_CUSTOMER", "deals", r["商談ID"], r["顧客ID"])
    for r in T["contracts"]:
        if r["商談ID"].strip() and r["商談ID"] not in ids["deals"]:
            add("ORPHAN_CONTRACT_DEAL", "contracts", r["契約ID"], r["商談ID"])
        if r["顧客ID"].strip() and r["顧客ID"] not in ids["customers"]:
            add("ORPHAN_CONTRACT_CUSTOMER", "contracts", r["契約ID"], r["顧客ID"])
    for r in T["projects"]:
        if r["契約ID"].strip() and r["契約ID"] not in ids["contracts"]:
            add("ORPHAN_PROJECT_CONTRACT", "projects", r["工事ID"], r["契約ID"])
        s, e = parse_date(r["着工日"]), parse_date(r["完成引渡日"])
        if s and e and e < s:
            add("DATE_ORDER", "projects", r["工事ID"], "%s > %s" % (r["着工日"], r["完成引渡日"]))
    for r in T["todos"]:
        k, rid = r["関連種別"], r["関連ID"].strip()
        parent = {"商談": "deals", "工事": "projects", "契約": "contracts", "顧客": "customers"}.get(k)
        if rid and parent and rid not in ids[parent]:
            add("ORPHAN_TODO", "todos", r["ToDo"], rid)
    groups = defaultdict(list)
    for r in T["customers"]:
        nm = norm_name(r["顧客名"])
        if nm:
            groups[(nm, r["所在地"].strip())].append(r["顧客ID"])
    for (nm, city), g in groups.items():
        if len(g) > 1:
            add("DUP_CUSTOMER", "customers", "|".join(g), "%s / %s" % (nm, city))
    return F


def summarize(F):
    c = defaultdict(int)
    for f in F:
        c[f[0]] += 1
    return dict(sorted(c.items()))


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) != 2:
        print(__doc__)
        return 2
    try:
        T = load(argv[1])
    except OSError as e:
        print("ERROR: cannot read data dir: %s" % e)
        return 2
    F = run_checks(T)
    print("rows:", {k: len(v) for k, v in T.items()})
    print("findings by code:")
    for k, n in summarize(F).items():
        print("  %-26s %d" % (k, n))
    for f in F[:20]:
        print("  e.g.", f)
    print("RESULT:", "PASS (no findings)" if not F else "FAIL (%d findings)" % len(F))
    return 0 if not F else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
