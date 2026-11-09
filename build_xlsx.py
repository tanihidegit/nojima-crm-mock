import csv, datetime as dt
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.chart import BarChart, Reference

def rows(p): return list(csv.reader(open(p, encoding="utf-8")))
wb = Workbook(); dash = wb.active; dash.title = "ダッシュボード"
H = PatternFill("solid", fgColor="1F4E78"); HF = Font(bold=True, color="FFFFFF")
def conv(v, hdr):
    if v == "": return None
    if hdr.endswith("日"):
        return dt.datetime.strptime(v, "%Y-%m-%d")
    if "金額" in hdr or "契約額" in hdr or "計上額" in hdr: return int(v)
    return v
def sheet(name, path):
    ws = wb.create_sheet(name); data = rows(path)
    for r, row in enumerate(data, 1):
        for c, v in enumerate(row, 1):
            cell = ws.cell(r, c, v if r == 1 else conv(v, data[0][c-1]))
            if r == 1: cell.fill, cell.font = H, HF
            elif isinstance(cell.value, dt.datetime): cell.number_format = "yyyy/mm/dd"
            elif isinstance(cell.value, int) and "ID" not in data[0][c-1]: cell.number_format = "#,##0"
    for col in ws.columns: ws.column_dimensions[col[0].column_letter].width = 18
    return ws, len(data)
sheet("顧客", "data/customers.csv"); sheet("商談", "data/deals.csv")
ws, n = sheet("契約", "data/contracts.csv")
ws["G1"], ws["G1"].fill, ws["G1"].font = "最終契約額", H, HF
for r in range(2, n+1):
    ws[f"G{r}"] = f"=E{r}+F{r}"; ws[f"G{r}"].number_format = "#,##0"
ws, n = sheet("工事", "data/projects.csv")
for col, t in (("J", "会計年度"), ("K", "最終契約額")):
    ws[f"{col}1"], ws[f"{col}1"].fill, ws[f"{col}1"].font = t, H, HF
for r in range(2, n+1):
    ws[f"J{r}"] = f'=IF(I{r}="","",YEAR(I{r})-IF(MONTH(I{r})<4,1,0))'
    ws[f"K{r}"] = f"=INDEX(契約!G:G,MATCH(C{r},契約!A:A,0))"; ws[f"K{r}"].number_format = "#,##0"
ws, n = sheet("ToDo", "data/todos.csv")

d = dash; d["A1"] = "野島建設CRM 売上ダッシュボード（架空データ／会計年度 4月〜3月）"; d["A1"].font = Font(bold=True, size=14)
d["A2"] = "売上は工事の完成引渡し時に一括計上。会計年度は売上計上日から自動判定。"
def hdr(r, vals):
    for c, v in enumerate(vals, 1):
        x = d.cell(r, c, v); x.fill, x.font = H, HF; x.alignment = Alignment(horizontal="center")
d["A4"] = "■ 年度別売上"; d["A4"].font = Font(bold=True)
hdr(5, ["会計年度", "売上計上額", "完成件数"])
for i, fy in enumerate((2025, 2026, 2027)):
    r = 6+i; d[f"A{r}"] = fy
    d[f"B{r}"] = f"=SUMIFS(工事!$H:$H,工事!$J:$J,A{r})"; d[f"C{r}"] = f"=COUNTIFS(工事!$J:$J,A{r})"
    d[f"B{r}"].number_format = "#,##0"
d["A9"] = "合計"; d["B9"] = "=SUM(B6:B8)"; d["C9"] = "=SUM(C6:C8)"; d["B9"].number_format = "#,##0"
d["A11"] = "■ 個人別実績（実績担当者・年度別）"; d["A11"].font = Font(bold=True)
hdr(12, ["実績担当者", "FY2025", "FY2026", "FY2027", "合計"])
people = ["佐藤一郎", "鈴木花子", "高橋健"]
for i, p in enumerate(people):
    r = 13+i; d[f"A{r}"] = p
    for c, fy in zip("BCD", (2025, 2026, 2027)):
        d[f"{c}{r}"] = f"=SUMIFS(工事!$H:$H,工事!$G:$G,$A{r},工事!$J:$J,{fy})"
    d[f"E{r}"] = f"=SUM(B{r}:D{r})"
    for c in "BCDE": d[f"{c}{r}"].number_format = "#,##0"
d["A16"] = "合計"
for c in "BCDE": d[f"{c}16"] = f"=SUM({c}13:{c}15)"; d[f"{c}16"].number_format = "#,##0"
d["A18"] = "■ 仕事量（施工中）"; d["A18"].font = Font(bold=True)
hdr(19, ["実績担当者", "施工中件数", "施工中契約額"])
for i, p in enumerate(people):
    r = 20+i; d[f"A{r}"] = p
    d[f"B{r}"] = f'=COUNTIFS(工事!$G:$G,A{r},工事!$F:$F,"施工中")'
    d[f"C{r}"] = f'=SUMIFS(工事!$K:$K,工事!$G:$G,A{r},工事!$F:$F,"施工中")'; d[f"C{r}"].number_format = "#,##0"
d["A24"] = "■ ToDo件数"; d["A24"].font = Font(bold=True)
hdr(25, ["状況", "件数"])
for i, s in enumerate(["未着手", "進行中", "完了"]):
    r = 26+i; d[f"A{r}"] = s; d[f"B{r}"] = f"=COUNTIF(ToDo!$F:$F,A{r})"
d["A29"] = "合計"; d["B29"] = "=SUM(B26:B28)"
d["A30"] = "ToDoシート件数との照合"; d["B30"] = '=IF(B29=COUNTA(ToDo!A:A)-1,"OK","NG")'
d["A31"] = "個人別合計と年度別合計の照合"; d["B31"] = '=IF(E16=B9,"OK","NG")'
ch = BarChart(); ch.title = "年度別売上"; ch.add_data(Reference(d, min_col=2, min_row=5, max_row=8), titles_from_data=True)
ch.set_categories(Reference(d, min_col=1, min_row=6, max_row=8)); ch.height, ch.width = 7, 12
d.add_chart(ch, "G4")
d.column_dimensions["A"].width = 30
for c in "BCDE": d.column_dimensions[c].width = 16
wb.save("野島建設CRM_売上ダッシュボード_モック.xlsx")
