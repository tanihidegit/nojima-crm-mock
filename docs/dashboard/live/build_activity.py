"""ActivityLogs(活動履歴)の sample CSV から活動分析ダッシュボードを生成する。

- 入力(SSOT): provisioning/sample/activity_logs.csv(30件・架空)、顧客名は data/customers.json
- 出力: data/activity_logs.json と dash_live_activity.html(src/activity.html に JSON を埋め込む)
- 基準日は REF_DATE 固定(決定的な表示のため)。ローカルのみ・通信なし。
実行: python -I docs/dashboard/live/build_activity.py [--check]
"""
import csv
import json
from pathlib import Path
import sys

LIVE = Path(__file__).resolve().parent
SAMPLE = LIVE.parents[2] / "provisioning" / "sample"
DATA = LIVE / "data"
OUT = "dash_live_activity.html"
REF_DATE = "2026-11-26"
COLS = ("Title", "ActivityType", "ActivityDateTime", "AssignedTo", "CustomerId", "WorkId", "DurationMinutes",
        "Summary", "NextActionDate", "NextActionNote", "Outcome")
NAV = [("dash_live_company.html", "会社全体"), ("dash_live_sales.html", "営業"), ("dash_live_work.html", "工事"),
       ("dash_live_opportunity.html", "商談(#95)"), ("dash_live_contract.html", "契約(#95)"),
       ("dash_live_after.html", "アフター(#95)"), (OUT, "活動分析")]


def convert() -> list:
    with (SAMPLE / "activity_logs.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        o = {k: r[k] for k in COLS}
        o["DurationMinutes"] = int(o["DurationMinutes"])
        out.append(o)
    return out


def json_text(rows) -> str:
    return json.dumps(rows, ensure_ascii=False, indent=1) + "\n"


def render() -> str:
    customers = json.loads((DATA / "customers.json").read_text(encoding="utf-8"))
    payload = {"refDate": REF_DATE, "activities": convert(),
               "customers": {c["CustomerId"]: c["Title"] for c in customers}}
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    links = []
    for href, text in NAV:
        cls = ' class="on"' if href == OUT else ""
        links.append(f'<a href="{href}"{cls}>{text}</a>')
    html = (LIVE / "src" / "activity.html").read_text(encoding="utf-8")
    html = html.replace("<!--@NAV@-->", "<nav>" + "".join(links) + "</nav>")
    return html.replace("/*@DATA@*/", data)  # data は最後に置換


def main() -> int:
    check = "--check" in sys.argv
    targets = {DATA / "activity_logs.json": json_text(convert()), LIVE / OUT: render()}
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
