"""Properties(物件)の sample CSV から物件分析ダッシュボードを生成する。

- 入力(SSOT): provisioning/sample/properties.csv(30件・架空)、work_history.csv(関連工事の有無)、顧客数は data/customers.json
- 出力: data/properties.json と dash_live_properties.html(src/properties.html に JSON を埋め込む)
- 基準年は REF_YEAR 固定(決定的な表示のため)。ローカルのみ・通信なし。
- 既存 build.py は無変更のまま、data/properties.json は build.py と同じ形・同じ内容を本スクリプトでも再生成する。
実行: python -I docs/dashboard/live/build_properties.py [--check]
"""
import csv
import json
from pathlib import Path
import sys

LIVE = Path(__file__).resolve().parent
SAMPLE = LIVE.parents[2] / "provisioning" / "sample"
DATA = LIVE / "data"
OUT = "dash_live_properties.html"
REF_YEAR = 2026
TOYAMA_EAST = ("富山市", "黒部市", "魚津市", "滑川市", "立山町", "上市町", "入善町", "朝日町")
NAV = [("dash_live_company.html", "会社全体"), ("dash_live_sales.html", "営業"), ("dash_live_work.html", "工事"),
       ("dash_live_opportunity.html", "商談(#95)"), ("dash_live_contract.html", "契約(#95)"),
       ("dash_live_after.html", "アフター(#95)"), ("dash_live_activity.html", "活動分析"), (OUT, "物件分析")]


def read_csv(name: str) -> list:
    with (SAMPLE / f"{name}.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def convert() -> list:
    # build.py の properties と同形(data/properties.json の内容を変えない)
    return [{"PropertyId": r["PropertyId"], "CustomerId": r["Customer"], "Title": r["Title"], "City": r["City"],
             "BuildingType": r["BuildingType"], "BuiltYear": r["BuiltYear"]} for r in read_csv("properties")]


def json_text(rows) -> str:
    return json.dumps(rows, ensure_ascii=False, indent=1) + "\n"


def render() -> str:
    customers = json.loads((DATA / "customers.json").read_text(encoding="utf-8"))
    payload = {"refYear": REF_YEAR, "toyamaEast": list(TOYAMA_EAST), "properties": convert(),
               "customerIds": [c["CustomerId"] for c in customers],
               "workPropertyIds": [r["Property"] for r in read_csv("work_history") if r["Property"]]}
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    links = []
    for href, text in NAV:
        cls = ' class="on"' if href == OUT else ""
        links.append(f'<a href="{href}"{cls}>{text}</a>')
    html = (LIVE / "src" / "properties.html").read_text(encoding="utf-8")
    html = html.replace("<!--@NAV@-->", "<nav>" + "".join(links) + "</nav>")
    return html.replace("/*@DATA@*/", data)  # data は最後に置換


def main() -> int:
    check = "--check" in sys.argv
    targets = {DATA / "properties.json": json_text(convert()), LIVE / OUT: render()}
    bad = 0
    for path, text in targets.items():
        if check:
            if not path.exists() or path.read_text(encoding="utf-8").replace("\r\n", "\n") != text:
                print(f"STALE {path.name}")
                bad = 1
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {path.name}")
    return bad


if __name__ == "__main__":
    sys.exit(main())
