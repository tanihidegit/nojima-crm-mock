"""役割別Excel雛形 v3（SharePoint Lists連動／Power Query）の構造確認（openpyxl・zipfile・ローカルのみ）。

v1/v2 の検証（check_role_xlsx.Ev による数式の独立再計算）を踏襲し、v3 では次を確認する。
- 4タブ構成・既存191数式が v1 と同一構造（参照範囲の終端 35→1005 のみ差）・サンプル30件が v1 と同値
- Power Query 接続定義の存在（customXml/DataMashup の MS-QDEFF 構造、Section1.m の3クエリ、xl/connections.xml）
- 接続先URLがプレースホルダーのまま（実テナントURL・実データなし）
- v1/v2 の xlsx と build/check が origin/main から無変更
終了コード 0=全PASS。実行: python docs/dashboard/excel_build/check_role_xlsx_v3.py
注意: 実機Excelでの Power Query 読み込み・SharePoint接続は検証していない（PO作業・手順書参照）。
"""
import base64
import io
import re
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

from openpyxl import load_workbook

import check_role_xlsx as c1

ROOT = c1.ROOT
XLSX = ROOT / "dist" / "dashboard" / "CRM_役割別ダッシュボードv3_連動.xlsx"
XLSX_V1 = c1.XLSX
XLSX_V2 = ROOT / "dist" / "dashboard" / "CRM_役割別ダッシュボードv2_架空.xlsx"
TABS = ["営業", "工事", "設計", "データ"]
QUERIES = ["CustomersV1", "Properties", "WorkHistory"]
ok, fails = c1.ok, c1.fails
PII = [re.compile(p) for p in (r"[\w.+-]+@[\w-]+\.[\w.-]+", r"\b0\d{1,4}-\d{1,4}-\d{3,4}\b", r"\b\d{3}-\d{4}\b",
                               r"\b\d{10,}\b")]


def formulas(ws):
    return {c.coordinate: c.value for row in ws.iter_rows() for c in row
            if isinstance(c.value, str) and c.value.startswith("=")}


def parse_mashup(raw):
    """MS-QDEFF: version(4)=0 / package / permissions / metadata / bindings の長さ前置を順に読む。"""
    pos, parts = 0, []
    ver = struct.unpack_from("<I", raw, pos)[0]
    pos += 4
    for _ in range(3):
        n = struct.unpack_from("<I", raw, pos)[0]
        pos += 4
        parts.append(raw[pos:pos + n])
        pos += n
    n = struct.unpack_from("<I", raw, pos)[0]
    bindings = raw[pos + 4:pos + 4 + n]
    return ver, parts, bindings, pos + 4 + n == len(raw)


def main():
    ok(XLSX.exists(), f"xlsx exists: {XLSX.name}")
    ok(XLSX_V1.exists() and XLSX_V2.exists(), "v1 / v2 xlsx still present")
    wb, w1 = load_workbook(XLSX), load_workbook(XLSX_V1)
    ok(wb.sheetnames == TABS, f"tabs == {TABS} (got {wb.sheetnames})")
    ev = c1.Ev(wb)
    # --- 既存集計数式: v1 と同一（終端行のみ 35→1005） ---
    n_old = 0
    for t in TABS:
        f3 = formulas(wb[t])
        f1 = {k: v.replace("$35", "$1005") for k, v in formulas(w1[t]).items()}
        n_old += len(f3)
        ok(f3 == f1, f"[{t}] formulas identical to v1 except range end $35->$1005 ({len(f3)})")
    ok(n_old == 191, f"existing formulas == 191 (got {n_old})")
    ok(all("$1005" in v for t in TABS[:3] for v in formulas(wb[t]).values() if "データ!$" in v and ":" in v),
       "all データ range refs extend to row 1005")
    ok(all(wb["データ"].cell(r, c).value == w1["データ"].cell(r, c).value for r in range(5, 36) for c in range(1, 29)),
       "データ: sample rows identical to v1 (A5:AB35)")
    # --- ヘッダ ---
    for ws in wb:
        a1 = str(ws["A1"].value)
        ok("架空" in a1 and "v2" in a1 and "別物" in a1, f"[{ws.title}] header marks fictional + 'separate from sales v2'")
        ok("v3" in a1 and "Power Query" in a1 and "プレースホルダー" in a1, f"[{ws.title}] header marks v3 / Power Query / placeholder")
    ok(all(len(wb[t]._charts) >= 2 for t in TABS[:3]), "v1 sheets keep charts (>=2 each)")
    # --- 数式評価 ---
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
    ok(ev.cell(wb["営業"], "B5") == 30 and ev.cell(wb["営業"], "B6") == 7, "営業 KPI == 30/7 on sample (ranges to 1005 count only filled rows)")
    w = wb["工事"]
    ok((ev.cell(w, "B5"), ev.cell(w, "B6"), ev.cell(w, "B7")) == (12, 7, 18), "工事 KPI == 12/7/18 on sample")
    checks = [(t, a) for t in TABS for a, v in nf[t].items() if v.startswith("=IF(") and '"OK"' in v]
    ok(len(checks) >= 4 and all(ev.cell(wb[t], a) == "OK" for t, a in checks), f"consistency checks ({len(checks)}) recompute to OK")
    # --- Power Query 接続定義 ---
    z = zipfile.ZipFile(XLSX)
    names = z.namelist()
    ok(z.testzip() is None, "xlsx zip is intact")
    for n in ("customXml/item1.xml", "customXml/itemProps1.xml", "customXml/_rels/item1.xml.rels", "xl/connections.xml"):
        ok(n in names, f"part present: {n}")
    ct, rels = z.read("[Content_Types].xml").decode(), z.read("xl/_rels/workbook.xml.rels").decode()
    ok("customXmlProperties+xml" in ct and "spreadsheetml.connections+xml" in ct, "content types registered (customXmlProps / connections)")
    ok("relationships/customXml" in rels and "relationships/connections" in rels, "workbook rels link customXml + connections")
    item = z.read("customXml/item1.xml").decode("utf-16")
    m = re.search(r"<DataMashup[^>]*>([A-Za-z0-9+/=]+)</DataMashup>", item)
    ok(bool(m), "item1.xml holds a DataMashup element (UTF-16)")
    ver, (pkg, perm, meta), bindings, exact = parse_mashup(base64.b64decode(m[1]))
    ok(ver == 0 and exact, "DataMashup binary: version 0, lengths consistent (MS-QDEFF)")
    zp = zipfile.ZipFile(io.BytesIO(pkg))
    ok({"[Content_Types].xml", "Config/Package.xml", "Formulas/Section1.m"} <= set(zp.namelist()), "DataMashup package has Section1.m + Package.xml")
    sec = zp.read("Formulas/Section1.m").decode("utf-8-sig")
    ok(sec.startswith("section Section1;"), "Section1.m starts with 'section Section1;'")
    ok(all(f"shared {q} = let" in sec for q in QUERIES), f"Section1.m defines 3 queries {QUERIES}")
    ok(sec.count("SharePoint.Tables(") == 3, "each query reads via SharePoint.Tables()")
    ok(sec.count("[Items]") == 3 and all(f'[Title = "{q}"]' in sec for q in QUERIES), "each query picks its list by Title and takes [Items]")
    ok("<FirewallEnabled>" in perm.decode() and all(f"Section1/{q}" in meta.decode() for q in QUERIES), "permissions + per-query metadata present")
    urls = set(re.findall(r"https?://[^\"\s]+", sec))
    ok(urls == {"https://<TENANT>.sharepoint.com/sites/<SANDBOX_SITE>"}, f"connection URL is placeholder only {urls}")
    cx = z.read("xl/connections.xml").decode()
    ok(cx.count("<connection ") == 3 and all(f"Query - {q}" in cx and f"Location={q};" in cx for q in QUERIES),
       "connections.xml: 3 connections (Query - <name>, Microsoft.Mashup.OleDb.1)")
    ok(cx.count('refreshOnLoad="1"') == 3, "connections refresh on file open (refreshOnLoad)")
    # M コードがデータシート AE 列にも同梱され、Section1.m と同一
    cell_m = "\n".join(str(wb["データ"].cell(r, 31).value) for r in range(5, wb["データ"].max_row + 1)
                       if wb["データ"].cell(r, 31).value is not None)
    body = [ln.rstrip(";").strip() for ln in sec.splitlines() if ln.strip() and not ln.startswith(("section", "shared"))]
    ok(body and all(ln in cell_m for ln in body), "データ!AE: M code bundled for manual paste (matches Section1.m)")
    # --- 個人情報パターン0 ---
    texts = [str(c.value) for ws in wb for row in ws.iter_rows() for c in row
             if c.value is not None and not str(c.value).startswith("=")]
    hits = [t for t in texts for p in PII if p.search(t)]
    ok(not hits, f"PII patterns (mail/phone/zip/10+digits) == 0 {hits[:3]}")
    # --- 不変（v1/v2 の xlsx・build/check） ---
    for name in ("build_role_xlsx.py", "check_role_xlsx.py", "build_role_xlsx_v2.py", "check_role_xlsx_v2.py"):
        r = subprocess.run(["git", "diff", "--quiet", "origin/main", "--", f"docs/dashboard/excel_build/{name}"], cwd=ROOT)
        ok(r.returncode == 0, f"{name} unchanged vs origin/main")
    for x in (XLSX_V1, XLSX_V2):
        r = subprocess.run(["git", "diff", "--quiet", "origin/main", "--", str(x.relative_to(ROOT))], cwd=ROOT)
        ok(r.returncode == 0, f"{x.name} unchanged vs origin/main")
    print(f"\n{'ALL PASS' if not fails else 'FAILED: ' + str(len(fails))}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
