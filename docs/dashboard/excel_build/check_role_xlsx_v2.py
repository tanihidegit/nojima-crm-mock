"""役割別Excel雛形 v2 の構造確認（openpyxl・ローカルのみ。Excel/LibreOfficeは使わない）。

v1 の検証（check_role_xlsx.Ev による数式の独立再計算）を踏襲し、v2 の新シートを追加検証する。
v1 の4シートの数式191件が v1 xlsx と完全一致（無変更）であることも確認する。終了コード 0=全PASS。
実行: python docs/dashboard/excel_build/check_role_xlsx_v2.py
"""
import re
import subprocess
import sys
from pathlib import Path

from openpyxl import load_workbook

import check_role_xlsx as c1

ROOT = c1.ROOT
XLSX = ROOT / "dist" / "dashboard" / "CRM_役割別ダッシュボードv2_架空.xlsx"
XLSX_V1 = c1.XLSX
TABS = ["営業", "工事", "設計", "データ", "ActivityLogs", "活動サマリー"]
OLD_TABS = TABS[:4]
ok, fails = c1.ok, c1.fails
PII = [re.compile(p) for p in (r"[\w.+-]+@[\w-]+\.[\w.-]+", r"\b0\d{1,4}-\d{1,4}-\d{3,4}\b", r"\b\d{3}-\d{4}\b",
                               r"\b\d{10,}\b")]


def formulas(ws):
    return {c.coordinate: c.value for row in ws.iter_rows() for c in row
            if isinstance(c.value, str) and c.value.startswith("=")}


def main():
    ok(XLSX.exists(), f"xlsx exists: {XLSX.name}")
    ok(XLSX_V1.exists(), "v1 xlsx still present")
    wb, w1 = load_workbook(XLSX), load_workbook(XLSX_V1)
    ok(wb.sheetnames == TABS, f"tabs == {TABS} (got {wb.sheetnames})")
    ev = c1.Ev(wb)
    # --- 既存4シートの無変更（数式・データ） ---
    n_old = 0
    for t in OLD_TABS:
        f2, f1 = formulas(wb[t]), formulas(w1[t])
        n_old += len(f2)
        ok(f2 == f1, f"[{t}] formulas identical to v1 ({len(f1)})")
    ok(n_old == 191, f"existing formulas == 191 (got {n_old})")
    ok(all(wb["データ"].cell(r, c).value == w1["データ"].cell(r, c).value for r in range(5, 36) for c in range(1, 29)),
       "データ: cell values identical to v1")
    # --- ヘッダ・グラフ ---
    for ws in wb:
        a1 = str(ws["A1"].value)
        ok("架空" in a1 and "v2" in a1 and "別物" in a1, f"[{ws.title}] header marks fictional + 'separate from sales v2'")
        ok("v2（v1＋活動履歴）" in a1, f"[{ws.title}] header marks this workbook as v2")
    ok(all(len(wb[t]._charts) >= 2 for t in OLD_TABS[:3]), "v1 sheets keep charts (>=2 each)")
    al, sm = wb["ActivityLogs"], wb["活動サマリー"]
    ok(len(sm._charts) == 3, f"活動サマリー charts == 3 (got {len(sm._charts)})")
    ok(len(al._charts) == 0, "ActivityLogs has no charts")
    # --- ActivityLogs ---
    hdr = [al.cell(5, c).value for c in range(1, 13)]
    ok(hdr[:5] == ["Title", "ActivityType", "ActivityDateTime", "AssignedTo", "CustomerId"], f"ActivityLogs headers {hdr[:5]}")
    rows = [[al.cell(r, c).value for c in range(1, 13)] for r in range(6, 36)]
    ok(all(r[0] for r in rows) and not al.cell(36, 1).value, "ActivityLogs: exactly 30 data rows")
    ok(all("(架空)" in r[0] for r in rows), "ActivityLogs: every Title carries '(架空)'")
    types = {r[1] for r in rows}
    ok(types <= {"訪問", "電話", "メール", "商談", "契約", "その他"}, f"ActivityType values valid: {sorted(types)}")
    ok(len(types) >= 5, f"ActivityType variety >= 5 (got {len(types)})")
    ok(all(re.fullmatch(r"C\d{4}", r[4]) for r in rows), "CustomerId format C####")
    ok("tblActivityLogs" in al.tables and al.tables["tblActivityLogs"].ref == "A5:L35", "Excel table tblActivityLogs A5:L35 (PivotTable-ready)")
    ok(al["N5"].value == "担当者＼種別", "ActivityType×担当者 cross table present")
    # --- 数式の評価 ---
    nf = {ws.title: formulas(ws) for ws in wb}
    for ws in wb:
        for addr in nf[ws.title]:
            try:
                v = ev.cell(ws, addr)
            except Exception as e:  # noqa: BLE001
                ok(False, f"[{ws.title}!{addr}] formula evaluates: {e}")
                continue
            if v == "NG":
                ok(False, f"[{ws.title}!{addr}] consistency check is NG")
    new_f = nf["ActivityLogs"].keys() | nf["活動サマリー"].keys()
    n_new = len(nf["ActivityLogs"]) + len(nf["活動サマリー"])
    ok(n_new >= 40, f"new formulas evaluated without error: {n_new}")
    ok(all(re.search(r"COUNTIFS|SUMIFS|SUM\(|COUNTA|IF\(", v) for ws in ("ActivityLogs", "活動サマリー")
           for v in nf[ws].values()), "new formulas are COUNTIFS/SUMIFS/SUM/COUNTA/IF only")
    checks = [(t, a) for t in ("ActivityLogs", "活動サマリー") for a, v in nf[t].items() if v.startswith("=IF(")]
    ok(len(checks) == 3, f"new consistency-check cells == 3 (got {len(checks)})")
    ok(all(ev.cell(wb[t], a) == "OK" for t, a in checks), "new consistency checks recompute to OK")
    # --- 独立再計算（JSON原本から） ---
    import json
    acts = json.loads((ROOT / "docs/dashboard/live/data/activity_logs.json").read_text(encoding="utf-8"))
    ok(ev.cell(sm, "B5") == 30, "活動サマリー!B5 total == 30")
    ok(ev.cell(sm, "B6") == sum(a["DurationMinutes"] for a in acts), "活動サマリー!B6 minutes == JSON sum")
    ok(ev.cell(sm, "B7") == sum(a["ActivityType"] in ("商談", "契約") for a in acts), "活動サマリー!B7 商談+契約 == JSON")
    by_t = {sm.cell(r, 1).value: ev.cell(sm, f"B{r}") for r in range(11, 17) if sm.cell(r, 1).value in {a["ActivityType"] for a in acts}}
    ok(all(by_t[t] == sum(a["ActivityType"] == t for a in acts) for t in by_t), f"type counts match JSON {by_t}")
    ok(sum(by_t.values()) == 30, "type counts sum to 30")
    top = [(sm.cell(r, 3).value, ev.cell(sm, f"B{r}")) for r in range(1, sm.max_row + 1)
           if re.fullmatch(r"C\d{4}", str(sm.cell(r, 3).value))]
    ok(len(top) == 10, f"customer Top10 rows == 10 (got {len(top)})")
    ok(all(cnt == sum(a["CustomerId"] == cid for a in acts) for cid, cnt in top), "Top10 counts match JSON")
    ok([c for _, c in top] == sorted((c for _, c in top), reverse=True), "Top10 sorted descending")
    ok(sum(ev.cell(al, f"{c}{r}") or 0 for r in range(6, 12) for c in "OPQRST") == 30, "cross-table body cells sum to 30")
    # --- 個人情報パターン0 ---
    texts = [str(c.value) for ws in wb for row in ws.iter_rows() for c in row
             if c.value is not None and not str(c.value).startswith("=")]
    hits = [t for t in texts for p in PII if p.search(t)]
    ok(not hits, f"PII patterns (mail/phone/zip/10+digits) == 0 {hits[:3]}")
    # --- 不変 ---
    for name in ("build_role_xlsx.py", "check_role_xlsx.py"):
        r = subprocess.run(["git", "diff", "--quiet", "origin/main", "--", f"docs/dashboard/excel_build/{name}"], cwd=ROOT)
        ok(r.returncode == 0, f"{name} unchanged vs origin/main")
    r = subprocess.run(["git", "diff", "--quiet", "origin/main", "--", str(XLSX_V1.relative_to(ROOT))], cwd=ROOT)
    ok(r.returncode == 0, "v1 xlsx unchanged vs origin/main")
    print(f"\n{'ALL PASS' if not fails else 'FAILED: ' + str(len(fails))}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
