"""役割別ダッシュボードExcel雛形（架空30件）を生成する。

出力: dist/dashboard/CRM_役割別ダッシュボードv1_架空.xlsx
入力: docs/dashboard/mock/index.html の DEMO（#93の完全架空30件）。実データ・外部通信なし。
既存の『野島建設CRM_売上ダッシュボード_v2.xlsx』は読まない・変更しない（別ブック）。
築年(BuiltYear)はモックに無いため、決定的な擬似値を付与した架空値（2件は欠損=築年不明）。
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as L

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "dist" / "dashboard" / "CRM_役割別ダッシュボードv1_架空.xlsx"
BASE_YEAR = 2026
BANDS = ["〜9年", "10〜19年", "20〜29年", "30〜39年", "40年〜", "築年不明"]
STATUSES = ["見込み", "商談中", "OB", "小口のみ"]
WSTAT = ["図面確定", "建築確認申請許可済み", "デザイナー打合せ完了", "発注会完了", "着工", "上棟", "大工完了", "引き渡し"]  # WorkStatus 8フェーズ
BUILD_STAT = WSTAT[4:7]  # 施工中(着工〜大工完了)
R1, RN = 6, 35  # データ行範囲
BANNER = ("【検証用・架空データ30件】CRM役割別ダッシュボード v1 ／ "
          "既存『野島建設CRM_売上ダッシュボード_v2.xlsx』とは別物（v2は無変更・参照もしない）／ "
          "時点: 2026-11-24 ／ 実データ・実顧客を含まない")
FUTURE = "11/30後に実装予定（新Listsに列が無いため載せない）: 商談フェーズ・粗利率・アフター・プランナー別・デザイナー別（Issue #95）"

HDR = PatternFill("solid", fgColor="1F4E79")
WARN = PatternFill("solid", fgColor="FFF2CC")
BOLD = Font(bold=True)
WHITE = Font(bold=True, color="FFFFFF")
ITAL = Font(italic=True)


def load_demo():
    s = (ROOT / "docs/dashboard/mock/index.html").read_text(encoding="utf-8")
    return json.loads(re.search(r"var DEMO=(\{.*?\});\n", s, re.S).group(1))


def d(s):
    return date.fromisoformat(s) if s else None


def band(age):
    if age is None:
        return "築年不明"
    return BANDS[min(age // 10, 4)]


def fy(dt):
    return dt.year - (1 if dt.month < 4 else 0) if dt else None


def banner(ws, extra):
    ws["A1"] = BANNER
    ws["A1"].font = Font(bold=True, color="9C0006")
    ws["A1"].fill = WARN
    ws["A2"] = extra
    ws["A2"].font = Font(italic=True, color="595959")


def head(ws, row, col, labels):
    for i, t in enumerate(labels):
        c = ws.cell(row, col + i, t)
        c.fill, c.font = HDR, WHITE
        c.alignment = Alignment(horizontal="center")


def rng(col):
    return f"データ!${col}${R1}:${col}${RN}"


def order_by_count(labels, values):
    return sorted(labels, key=lambda x: (-sum(1 for t in values if t == x), x))


def chart(ws, kind, title, data_ref, cats_ref, anchor, stacked=False):
    c = BarChart()
    c.type = kind
    c.title = title
    c.add_data(data_ref, titles_from_data=True)
    c.set_categories(cats_ref)
    if stacked:
        c.grouping, c.overlap = "stacked", 100
    c.width, c.height = 16, 7.5
    ws.add_chart(c, anchor)


def table(ws, r0, rows_hdr, cols_hdr, row_labels, formula):
    """小ピボット（COUNTIFS）。合計行・列付き。戻り値=(先頭データ行, 末尾データ行, 合計行)。"""
    head(ws, r0, 1, [rows_hdr] + cols_hdr + ["合計"])
    n, m = len(row_labels), len(cols_hdr)
    for i, lab in enumerate(row_labels):
        r = r0 + 1 + i
        ws.cell(r, 1, lab)
        for j in range(m):
            ws.cell(r, 2 + j, formula(f"$A{r}", f"{L(2 + j)}${r0}"))
        ws.cell(r, 2 + m, f"=SUM(B{r}:{L(1 + m)}{r})")
    rt = r0 + 1 + n
    ws.cell(rt, 1, "合計").font = BOLD
    for j in range(m + 1):
        ws.cell(rt, 2 + j, f"=SUM({L(2 + j)}{r0 + 1}:{L(2 + j)}{rt - 1})").font = BOLD
    return r0 + 1, rt - 1, rt


def check(ws, row, label, a, b):
    ws.cell(row, 1, label)
    ws.cell(row, 2, f'=IF({a}={b},"OK","NG")')


def fy_table(ws, r0, fys, W_AMT, W_FY, W_STAT):
    head(ws, r0, 1, ["会計年度", "売上(百万円)"])
    for i, y in enumerate(fys):
        ws.cell(r0 + 1 + i, 1, y).number_format = '"FY"0'
        ws.cell(r0 + 1 + i, 2, f'=SUMIFS({W_AMT},{W_FY},$A{r0 + 1 + i},{W_STAT},"引き渡し")')
    return r0 + len(fys)


def main():
    demo = load_demo()
    cust, prop, work = demo["c"], demo["p"], demo["w"]
    assert len(cust) == len(prop) == len(work) == 30
    for i, p in enumerate(prop):  # 架空の築年（決定的）。2件は欠損
        p["BuiltYear"] = None if i in (7, 21) else 1975 + (i * 17 + 5) % 46
    pmap = {p["CustomerCode"]: p for p in prop}

    wb = Workbook()
    ws_s = wb.active
    ws_s.title = "営業"
    ws_w = wb.create_sheet("工事")
    ws_g = wb.create_sheet("設計")
    ws_d = wb.create_sheet("データ")

    # ---------- データ ----------
    banner(ws_d, "出どころ=モックの架空30件（顧客V1/物件/工事履歴の3表）。算出列は生成時に固定（実運用ではPower Queryの列）。")
    ws_d["A4"], ws_d["I4"], ws_d["P4"] = "顧客V1(架空)", "物件(架空)", "工事履歴(架空)"
    for c in ("A4", "I4", "P4"):
        ws_d[c].font = BOLD
    ch = ["CustomerId", "Title", "CustomerStatus", "SalesRep", "Area", "LastContactOn", "DedupState"]
    ph = ["PropertyId", "PropertyName", "CustomerCode", "City", "BuildingType", "BuiltYear"]
    wh = ["WorkId", "Title", "CustomerCode", "WorkType", "WorkStatus", "AssignedTo", "StartDate", "CompletedOn",
          "SalesAmountMillionYen", "会計年度(算出)", "BuildingType(算出)", "築年数(算出)", "築年数区分(算出)"]
    head(ws_d, 5, 1, ch)
    head(ws_d, 5, 9, ph)
    head(ws_d, 5, 16, wh)
    for i, c in enumerate(cust):
        r = R1 + i
        vals = [c["CustomerId"], c["Title"], c["CustomerStatus"], c["SalesRep"], c["Area"],
                d(c["LastContactOn"]), "通常"]
        for j, v in enumerate(vals):
            ws_d.cell(r, 1 + j, v)
        ws_d.cell(r, 6).number_format = "yyyy-mm-dd"
    for i, p in enumerate(prop):
        vals = [p["PropertyId"], p["PropertyName"], p["CustomerCode"], p["City"], p["BuildingType"], p["BuiltYear"]]
        for j, v in enumerate(vals):
            ws_d.cell(R1 + i, 9 + j, v)
    for i, w in enumerate(work):
        r = R1 + i
        p = pmap[w["CustomerCode"]]
        age = None if p["BuiltYear"] is None else BASE_YEAR - p["BuiltYear"]
        done = d(w["CompletedOn"])
        vals = [w["WorkId"], w["Title"], w["CustomerCode"], w["WorkType"], w["WorkStatus"], w["AssignedTo"],
                d(w["StartDate"]), done, w["SalesAmountMillionYen"], fy(done), p["BuildingType"], age, band(age)]
        for j, v in enumerate(vals):
            ws_d.cell(r, 16 + j, v)
        for k in (22, 23):
            ws_d.cell(r, k).number_format = "yyyy-mm-dd"
    for col, wd in {"B": 22, "E": 16, "J": 16, "Q": 18, "U": 14, "V": 14}.items():
        ws_d.column_dimensions[col].width = wd
    ws_d.freeze_panes = "A6"
    C_ST, C_REP, C_DUP = rng("C"), rng("D"), rng("G")
    W_TYPE, W_STAT, W_ASG, W_AMT, W_FY = rng("S"), rng("T"), rng("U"), rng("X"), rng("Y")
    W_BT, W_AGE, W_BAND = rng("Z"), rng("AA"), rng("AB")
    fys = sorted({fy(d(w["CompletedOn"])) for w in work if w["CompletedOn"]})

    # ---------- 営業 ----------
    banner(ws_s, FUTURE)
    ws_s["A4"] = "営業KPI"
    ws_s["A4"].font = BOLD
    ws_s["A5"], ws_s["B5"] = "顧客数（通常）", f'=COUNTIFS({C_DUP},"通常")'
    ws_s["A6"], ws_s["B6"] = "商談中", f'=COUNTIFS({C_ST},"商談中",{C_DUP},"通常")'
    reps = order_by_count(sorted({c["SalesRep"] for c in cust}), [c["SalesRep"] for c in cust])
    ws_s["A8"] = "担当営業別×顧客ステータス（件数）"
    ws_s["A8"].font = BOLD
    a, b, t = table(ws_s, 9, "担当営業＼ステータス", STATUSES, reps,
                    lambda rc, cc: f'=COUNTIFS({C_REP},{rc},{C_ST},{cc},{C_DUP},"通常")')
    chart(ws_s, "bar", "担当営業別×顧客ステータス", Reference(ws_s, min_col=2, max_col=5, min_row=9, max_row=b),
          Reference(ws_s, min_col=1, min_row=a, max_row=b), "I4", stacked=True)
    ws_s.cell(t + 2, 1, "年度別売上（引き渡し・百万円）※この雛形では架空データから計算。実運用の正本はv2").font = BOLD
    fe = fy_table(ws_s, t + 3, fys, W_AMT, W_FY, W_STAT)
    chart(ws_s, "col", "年度別売上（百万円・架空）", Reference(ws_s, min_col=2, min_row=t + 3, max_row=fe),
          Reference(ws_s, min_col=1, min_row=t + 4, max_row=fe), "I20")
    r = fe + 2
    ws_s.cell(r, 1, "最終接点が古い顧客（上位5件・生成時点の並び）").font = BOLD
    head(ws_s, r + 1, 1, ["顧客名", "担当営業", "最終接点"])
    old = sorted(range(30), key=lambda i: (cust[i]["LastContactOn"], i))[:5]
    for k, i in enumerate(old):
        rr = r + 2 + k
        ws_s.cell(rr, 1, f"=データ!B{R1 + i}")
        ws_s.cell(rr, 2, f"=データ!D{R1 + i}")
        ws_s.cell(rr, 3, f"=データ!F{R1 + i}").number_format = "yyyy-mm-dd"
    ws_s.cell(r + 8, 1, "営業ボード: Excelには置かない。SharePoint『顧客ステータス別ボード』ビューへ（要PO承認・未作成）").font = ITAL
    check(ws_s, r + 10, "整合チェック（ピボット合計＝顧客行数）", f"F{t}", f"COUNTA({C_ST})")
    ws_s.column_dimensions["A"].width = 30
    for c in "BCDEF":
        ws_s.column_dimensions[c].width = 12

    # ---------- 工事 ----------
    banner(ws_w, FUTURE)
    ws_w["A4"] = "工事KPI"
    ws_w["A4"].font = BOLD
    ws_w["A5"], ws_w["B5"] = "進行中（引き渡し以外の7フェーズ）", f'=COUNTA({W_STAT})-COUNTIFS({W_STAT},"引き渡し")'
    ws_w["A6"], ws_w["B6"] = "施工中（着工〜大工完了）", "=" + "+".join(f'COUNTIFS({W_STAT},"{s}")' for s in BUILD_STAT)
    ws_w["A7"], ws_w["B7"] = "引き渡し（全期間・件）", f'=COUNTIFS({W_STAT},"引き渡し")'
    asg = order_by_count(sorted({w["AssignedTo"] for w in work}), [w["AssignedTo"] for w in work])
    ws_w["A9"] = "実績担当者別×工事状況（件数）"
    ws_w["A9"].font = BOLD
    a, b, t = table(ws_w, 10, "実績担当者＼状況", WSTAT, asg, lambda rc, cc: f"=COUNTIFS({W_ASG},{rc},{W_STAT},{cc})")
    chart(ws_w, "bar", "実績担当者別×工事状況", Reference(ws_w, min_col=2, max_col=1 + len(WSTAT), min_row=10, max_row=b),
          Reference(ws_w, min_col=1, min_row=a, max_row=b), "L4", stacked=True)
    types = order_by_count(sorted({w["WorkType"] for w in work}), [w["WorkType"] for w in work])
    r0 = t + 2
    ws_w.cell(r0, 1, "工種別件数").font = BOLD
    head(ws_w, r0 + 1, 1, ["工種", "件数"])
    for i, ty in enumerate(types):
        ws_w.cell(r0 + 2 + i, 1, ty)
        ws_w.cell(r0 + 2 + i, 2, f"=COUNTIFS({W_TYPE},$A{r0 + 2 + i})")
    te = r0 + 1 + len(types)
    chart(ws_w, "bar", "工種別件数", Reference(ws_w, min_col=2, min_row=r0 + 1, max_row=te),
          Reference(ws_w, min_col=1, min_row=r0 + 2, max_row=te), "L20")
    r0 = te + 2
    ws_w.cell(r0, 1, "年度別売上（引き渡し・百万円）※架空データから計算。実運用の正本はv2").font = BOLD
    fe = fy_table(ws_w, r0 + 1, fys, W_AMT, W_FY, W_STAT)
    chart(ws_w, "col", "年度別売上（百万円・架空）", Reference(ws_w, min_col=2, min_row=r0 + 1, max_row=fe),
          Reference(ws_w, min_col=1, min_row=r0 + 2, max_row=fe), "L36")
    r = fe + 2
    ws_w.cell(r, 1, "進行中の工事（引き渡し以外／生成時点のスナップショット）").font = BOLD
    head(ws_w, r + 1, 1, ["工事名", "状況", "担当", "着工"])
    live = sorted([i for i in range(30) if work[i]["WorkStatus"] != "引き渡し"],
                  key=lambda i: (work[i]["StartDate"], i))
    for k, i in enumerate(live):
        rr = r + 2 + k
        for j, col in enumerate(("Q", "T", "U", "V")):
            ws_w.cell(rr, 1 + j, f"=データ!{col}{R1 + i}")
        ws_w.cell(rr, 4).number_format = "yyyy-mm-dd"
    rr = r + 3 + len(live)
    ws_w.cell(rr, 1, "工事ボード: SharePoint『工事状況別ボード』ビューへ（要PO承認・未作成）").font = ITAL
    check(ws_w, rr + 2, "整合チェック（ピボット合計＝工事行数）", f"{L(2 + len(WSTAT))}{t}", f"COUNTA({W_STAT})")
    ws_w.column_dimensions["A"].width = 30
    for c in "BCDEFGHIJ":
        ws_w.column_dimensions[c].width = 12

    # ---------- 設計 ----------
    banner(ws_g, FUTURE)
    ws_g["A4"] = "設計KPI（工事の対象物件ベース）"
    ws_g["A4"].font = BOLD
    ws_g["A5"], ws_g["B5"] = "築30年以上の工事件数", f'=COUNTIFS({W_AGE},">=30")'
    ws_g["A6"], ws_g["B6"] = "平均築年数（築年不明を除く）", f"=AVERAGE({W_AGE})"
    ws_g["B6"].number_format = "0.0"
    ws_g["A8"] = "築年数区分別（件数／引き渡し売上・百万円）"
    ws_g["A8"].font = BOLD
    head(ws_g, 9, 1, ["築年数区分", "件数", "売上(百万円)"])
    for i, bnd in enumerate(BANDS):
        r = 10 + i
        ws_g.cell(r, 1, bnd)
        ws_g.cell(r, 2, f"=COUNTIFS({W_BAND},$A{r})")
        ws_g.cell(r, 3, f'=SUMIFS({W_AMT},{W_BAND},$A{r},{W_STAT},"引き渡し")')
    be = 9 + len(BANDS)
    chart(ws_g, "bar", "築年数区分別 件数", Reference(ws_g, min_col=2, min_row=9, max_row=be),
          Reference(ws_g, min_col=1, min_row=10, max_row=be), "I4")
    bts = order_by_count(sorted({p["BuildingType"] for p in prop}),
                         [pmap[w["CustomerCode"]]["BuildingType"] for w in work])
    r0 = be + 2
    ws_g.cell(r0, 1, "建物種別別（件数／引き渡し売上・百万円）").font = BOLD
    head(ws_g, r0 + 1, 1, ["建物種別", "件数", "売上(百万円)"])
    for i, bt in enumerate(bts):
        r = r0 + 2 + i
        ws_g.cell(r, 1, bt)
        ws_g.cell(r, 2, f"=COUNTIFS({W_BT},$A{r})")
        ws_g.cell(r, 3, f'=SUMIFS({W_AMT},{W_BT},$A{r},{W_STAT},"引き渡し")')
    bte = r0 + 1 + len(bts)
    chart(ws_g, "bar", "建物種別別 件数", Reference(ws_g, min_col=2, min_row=r0 + 1, max_row=bte),
          Reference(ws_g, min_col=1, min_row=r0 + 2, max_row=bte), "I20")
    r1 = bte + 2
    ws_g.cell(r1, 1, "建物種別×工種（件数）").font = BOLD
    types2 = order_by_count(sorted({w["WorkType"] for w in work}), [w["WorkType"] for w in work])[:4]
    a, b, t = table(ws_g, r1 + 1, "建物種別＼工種", types2, bts,
                    lambda rc, cc: f"=COUNTIFS({W_BT},{rc},{W_TYPE},{cc})")
    ws_g.cell(t + 1, 1, "※工種は件数上位4種のみ表示（残りは合計との差）").font = ITAL
    check(ws_g, t + 3, "整合チェック（築年数区分の件数合計＝工事行数）", f"SUM(B10:B{be})", f"COUNTA({W_STAT})")
    check(ws_g, t + 4, "整合チェック（建物種別の件数合計＝工事行数）", f"SUM(B{r0 + 2}:B{bte})", f"COUNTA({W_STAT})")
    ws_g.column_dimensions["A"].width = 34
    for c in "BCDEFG":
        ws_g.column_dimensions[c].width = 12

    wb.calculation.fullCalcOnLoad = True
    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)
    print("saved", OUT)


if __name__ == "__main__":
    sys.exit(main())
