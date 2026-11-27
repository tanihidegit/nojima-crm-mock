"""役割別ダッシュボードExcel雛形 v2（v1 + ActivityLogs / 活動サマリー）を生成する。

出力: dist/dashboard/CRM_役割別ダッシュボードv2_架空.xlsx（v1 は無変更で保持）
方針: v1 の build_role_xlsx.main() をそのまま実行して4シート(営業/工事/設計/データ)を得て、
      Workbook.save を横取りした上で ActivityLogs / 活動サマリー を追加する（v1本体は無変更・191数式も無変更）。
入力: docs/dashboard/live/data/activity_logs.json（架空30件）・customers.json。実データ・外部通信なし。
注意: openpyxl は PivotTable を新規作成できないため、ActivityType×担当者 は COUNTIFS の
      『ピボット相当』表で持つ。ActivityLogs は Excel テーブル化済みで、PivotTable は1操作で挿入できる。
"""
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.utils import get_column_letter as L
from openpyxl.worksheet.table import Table, TableStyleInfo

import build_role_xlsx as v1

ROOT = v1.ROOT
OUT = ROOT / "dist" / "dashboard" / "CRM_役割別ダッシュボードv2_架空.xlsx"
LIVE_DATA = ROOT / "docs" / "dashboard" / "live" / "data"
A1, AN = 6, 35  # ActivityLogs データ行範囲（30件）
HEADERS = ["Title", "ActivityType", "ActivityDateTime", "AssignedTo", "CustomerId", "顧客名(架空)", "WorkId",
           "DurationMinutes", "Summary", "NextActionDate", "NextActionNote", "Outcome"]
TYPES = ["訪問", "電話", "メール", "商談", "契約", "その他"]
BANNER = ("【検証用・架空データ】CRM役割別ダッシュボード v2（v1＋活動履歴） ／ "
          "既存『野島建設CRM_売上ダッシュボード_v2.xlsx』とは別物（v2は無変更・参照もしない）／ "
          "時点: 2026-11-26 ／ 実データ・実顧客を含まない")
ACT_NOTE = "出どころ=ActivityLogs 架空30件（docs/dashboard/live/data/activity_logs.json）。顧客名は生成時に固定（実運用ではLookup列）。"


def ar(col):
    return f"ActivityLogs!${col}${A1}:${col}${AN}"


def load():
    acts = json.loads((LIVE_DATA / "activity_logs.json").read_text(encoding="utf-8"))
    cust = json.loads((LIVE_DATA / "customers.json").read_text(encoding="utf-8"))
    assert len(acts) == 30
    return acts, {c["CustomerId"]: c["Title"] for c in cust}


def build_activity_sheet(wb, acts, names):
    ws = wb.create_sheet("ActivityLogs")
    v1.banner(ws, ACT_NOTE)
    ws["A4"] = "ActivityLogs（架空30件）／右: ActivityType×担当者 の集計（COUNTIFS・ピボット相当）"
    ws["A4"].font = v1.BOLD
    v1.head(ws, 5, 1, HEADERS)
    for i, a in enumerate(acts):
        r = A1 + i
        vals = [a["Title"], a["ActivityType"], datetime.fromisoformat(a["ActivityDateTime"]), a["AssignedTo"],
                a["CustomerId"], names[a["CustomerId"]], a["WorkId"] or None, a["DurationMinutes"], a["Summary"],
                v1.d(a["NextActionDate"]), a["NextActionNote"], a["Outcome"]]
        for j, v in enumerate(vals):
            ws.cell(r, 1 + j, v)
        ws.cell(r, 3).number_format = "yyyy-mm-dd hh:mm"
        ws.cell(r, 10).number_format = "yyyy-mm-dd"
    tbl = Table(displayName="tblActivityLogs", ref=f"A5:L{AN}")
    tbl.tableStyleInfo = TableStyleInfo(name=None, showRowStripes=False)
    ws.add_table(tbl)
    types = [t for t in TYPES if t in {a["ActivityType"] for a in acts}]
    reps = v1.order_by_count(sorted({a["AssignedTo"] for a in acts}), [a["AssignedTo"] for a in acts])
    ws["N4"] = "ActivityType×担当者（件数）"
    ws["N4"].font = v1.BOLD
    v1.head(ws, 5, 14, ["担当者＼種別"] + types + ["合計"])
    for i, rep in enumerate(reps):
        r = 6 + i
        ws.cell(r, 14, rep)
        for j in range(len(types)):
            ws.cell(r, 15 + j, f"=COUNTIFS({ar('D')},$N{r},{ar('B')},{L(15 + j)}$5)")
        ws.cell(r, 15 + len(types), f"=SUM(O{r}:{L(14 + len(types))}{r})")
    rt = 6 + len(reps)
    ws.cell(rt, 14, "合計").font = v1.BOLD
    for j in range(len(types) + 1):
        ws.cell(rt, 15 + j, f"=SUM({L(15 + j)}6:{L(15 + j)}{rt - 1})").font = v1.BOLD
    ws.cell(rt + 2, 14, "整合チェック（ピボット合計＝活動行数）")  # v1.check は A/B 列固定のため右側表では直書き
    ws.cell(rt + 2, 15, f'=IF({L(15 + len(types))}{rt}=COUNTA({ar("B")}),"OK","NG")')
    ws.cell(rt + 4, 14, "PivotTable: 表 tblActivityLogs を選択→挿入→ピボットテーブル（行=AssignedTo／列=ActivityType／値=件数）").font = v1.ITAL
    for col, wd in {"A": 24, "B": 12, "C": 18, "D": 12, "E": 11, "F": 26, "I": 30, "K": 28, "N": 14}.items():
        ws.column_dimensions[col].width = wd
    ws.freeze_panes = "A6"
    return reps, types


def build_summary_sheet(wb, acts, names, reps, types):
    ws = wb.create_sheet("活動サマリー")
    v1.banner(ws, ACT_NOTE.replace("出どころ=", "ActivityLogsシートの集計（COUNTIFS/SUMIFS）。出どころ="))
    ws["A4"] = "活動KPI"
    ws["A4"].font = v1.BOLD
    ws["A5"], ws["B5"] = "活動総数", f"=COUNTA({ar('B')})"
    ws["A6"], ws["B6"] = "合計所要時間（分）", f"=SUM({ar('H')})"
    ws["A7"], ws["B7"] = "商談＋契約の件数", f'=COUNTIFS({ar("B")},"商談")+COUNTIFS({ar("B")},"契約")'
    ws["A9"] = "ActivityType別 件数・所要時間(分)"
    ws["A9"].font = v1.BOLD
    v1.head(ws, 10, 1, ["ActivityType", "件数", "所要時間(分)"])
    for i, t in enumerate(types):
        r = 11 + i
        ws.cell(r, 1, t)
        ws.cell(r, 2, f"=COUNTIFS({ar('B')},$A{r})")
        ws.cell(r, 3, f"=SUMIFS({ar('H')},{ar('B')},$A{r})")
    te = 10 + len(types)
    v1.chart(ws, "col", "ActivityType別 件数", Reference(ws, min_col=2, min_row=10, max_row=te),
             Reference(ws, min_col=1, min_row=11, max_row=te), "I4")
    r0 = te + 2
    ws.cell(r0, 1, "担当者別 件数・所要時間(分)").font = v1.BOLD
    v1.head(ws, r0 + 1, 1, ["担当者", "件数", "所要時間(分)"])
    for i, rep in enumerate(reps):
        r = r0 + 2 + i
        ws.cell(r, 1, rep)
        ws.cell(r, 2, f"=COUNTIFS({ar('D')},$A{r})")
        ws.cell(r, 3, f"=SUMIFS({ar('H')},{ar('D')},$A{r})")
    re_ = r0 + 1 + len(reps)
    v1.chart(ws, "bar", "担当者別 活動件数", Reference(ws, min_col=2, min_row=r0 + 1, max_row=re_),
             Reference(ws, min_col=1, min_row=r0 + 2, max_row=re_), "I20")
    r1 = re_ + 2
    ws.cell(r1, 1, "顧客別 活動件数 Top10（生成時点の並び）").font = v1.BOLD
    v1.head(ws, r1 + 1, 1, ["顧客名(架空)", "件数", "CustomerId"])
    cnt = Counter(a["CustomerId"] for a in acts)
    top = sorted(cnt, key=lambda c: (-cnt[c], c))[:10]
    for i, cid in enumerate(top):
        r = r1 + 2 + i
        ws.cell(r, 1, names[cid])
        ws.cell(r, 2, f"=COUNTIFS({ar('E')},$C{r})")
        ws.cell(r, 3, cid)
    tp = r1 + 1 + len(top)
    v1.chart(ws, "bar", "顧客別 活動件数 Top10", Reference(ws, min_col=2, min_row=r1 + 1, max_row=tp),
             Reference(ws, min_col=1, min_row=r1 + 2, max_row=tp), "I36")
    c0 = tp + 2
    v1.check(ws, c0, "整合チェック（ActivityType別合計＝活動総数）", f"SUM(B11:B{te})", "B5")
    v1.check(ws, c0 + 1, "整合チェック（担当者別合計＝活動総数）", f"SUM(B{r0 + 2}:B{re_})", "B5")
    ws.column_dimensions["A"].width = 34
    for c in "BC":
        ws.column_dimensions[c].width = 14


def main():
    captured = []

    class Cap(Workbook):  # v1.main() の保存を横取り（グラフを保持したまま追記するため）
        def save(self, filename):
            captured.append(self)

    v1.Workbook, v1.BANNER, v1.OUT = Cap, BANNER, OUT
    v1.main()
    wb = captured[0]
    acts, names = load()
    reps, types = build_activity_sheet(wb, acts, names)
    build_summary_sheet(wb, acts, names, reps, types)
    wb.calculation.fullCalcOnLoad = True
    OUT.parent.mkdir(parents=True, exist_ok=True)
    Workbook.save(wb, OUT)
    print("saved", OUT)


if __name__ == "__main__":
    sys.exit(main())
