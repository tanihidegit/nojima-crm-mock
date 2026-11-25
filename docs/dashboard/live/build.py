"""src/*.html テンプレートに共通JS/CSS/データJSONを埋め込み、単体で開ける dash_live_*.html を生成する。

データ源は provisioning/sample/*.csv(30件×3・SSOT)。data/*.json に変換し、各HTMLへ埋め込む。ローカルのみ・通信なし。
(docs/karte/prototype/data/*.json は #117 でサンプルが再生成された後に追随しておらず ID が一部ずれているため、源にしない。)
実行: python -I docs/dashboard/live/build.py [--check]
"""
import csv
import json
from pathlib import Path
import sys

LIVE = Path(__file__).resolve().parent
SAMPLE = LIVE.parents[2] / "provisioning" / "sample"
DATA = LIVE / "data"
PAGES = {
    "company.html": "dash_live_company.html",
    "sales.html": "dash_live_sales.html",
    "work.html": "dash_live_work.html",
}
NAV = [("dash_live_company.html", "会社全体"), ("dash_live_sales.html", "営業"), ("dash_live_work.html", "工事")]


def read_csv(name: str):
    with (SAMPLE / f"{name}.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def convert() -> dict:
    """sample CSV → karte プロトタイプと同じ形の JSON(Lookup は ID 文字列、#95 新列はそのまま=空欄)。"""
    customers = [{k: r[k] for k in ("CustomerId", "Title", "CustomerType", "CustomerStatus", "SalesRep", "Area",
                                    "LastContactOn", "LastContactNote")} for r in read_csv("customers")]
    properties = [{"PropertyId": r["PropertyId"], "CustomerId": r["Customer"], "Title": r["Title"], "City": r["City"],
                   "BuildingType": r["BuildingType"], "BuiltYear": r["BuiltYear"]} for r in read_csv("properties")]
    work = [{"WorkId": r["WorkId"], "CustomerId": r["Customer"], "PropertyId": r["Property"], "Title": r["Title"],
             "WorkType": r["WorkType"], "StartDate": r["StartDate"], "CompletedOn": r["CompletedOn"],
             "WorkStatus": r["WorkStatus"], "SalesRep": r["AssignedTo"], "OpportunityPhase": r["OpportunityPhase"],
             "ContractStatus": r["ContractStatus"], "AfterServiceStatus": r["AfterServiceStatus"]}
            for r in read_csv("work_history")]
    return {"customers": customers, "properties": properties, "work_history": work}


def json_text(rows) -> str:
    return json.dumps(rows, ensure_ascii=False, indent=1) + "\n"


def embedded_data() -> str:
    # </script> 断ち切り防止
    return json.dumps(convert(), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def render(src_name: str, out_name: str) -> str:
    html = (LIVE / "src" / src_name).read_text(encoding="utf-8")
    links = []
    for href, text in NAV:
        cls = ' class="on"' if href == out_name else ""
        links.append(f'<a href="{href}"{cls}>{text}</a>')
    nav = "<nav>" + "".join(links) + "</nav>"
    html = html.replace(f"<!--@NAV:{out_name}@-->", nav)
    # data は最後に置換(データ中に他プレースホルダ文字列が混ざっても影響させない)
    html = html.replace("/*@STYLE@*/", (LIVE / "src" / "style.css").read_text(encoding="utf-8"))
    html = html.replace("/*@COMMON@*/", (LIVE / "src" / "common.js").read_text(encoding="utf-8"))
    return html.replace("/*@DATA@*/", embedded_data())


def main() -> int:
    check = "--check" in sys.argv
    bad = 0
    for name, rows in convert().items():
        path = DATA / f"{name}.json"
        text = json_text(rows)
        if check:
            if not path.exists() or path.read_text(encoding="utf-8").replace("\r\n", "\n") != text:
                print(f"STALE data/{name}.json")
                bad = 1
        else:
            DATA.mkdir(exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote data/{name}.json")
    for src, out in PAGES.items():
        text = render(src, out)
        path = LIVE / out
        if check:
            if not path.exists() or path.read_text(encoding="utf-8").replace("\r\n", "\n") != text:
                print(f"STALE {out}")
                bad = 1
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {out}")
    return bad


if __name__ == "__main__":
    sys.exit(main())
