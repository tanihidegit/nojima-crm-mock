"""provisioning/sample/*.csv (SSOT) から data/*.json と dash_live_v2_*.html(11画面)を再生成する。

- 各 HTML は src/style.css・src/common.js・アイコン sprite(docs/design-system/icons)・データ JSON を内包した単体ファイル。
- #95 列(商談/契約/アフター)は sample CSV が空欄のため、live/build95.py と同じ規則のダミー値で決定的に埋める(実機 schema とは無関係)。
- 標準ライブラリのみ・通信なし。実行: python -I docs/dashboard/live-v2/sync_from_sample.py [--check]
  --check は書き込まず、data/*.json と HTML が SSOT/src と一致するかだけ検証する(不一致なら終了コード1)。
"""
import csv
import datetime as dt
import json
from pathlib import Path
import re
import sys

V2 = Path(__file__).resolve().parent
ROOT = V2.parents[2]
SAMPLE = ROOT / "provisioning" / "sample"
ICONS = ROOT / "docs" / "design-system" / "icons" / "24" / "stroke"
DATA = V2 / "data"
REF_DATE = "2026-11-26"  # 経過日数・直近30日の基準日(決定的な表示のため固定)

# (page key, 出力ファイル, タブ名, アイコン)
PAGES = [
    ("company", "dash_live_v2_company.html", "会社全体", "dashboard"),
    ("sales", "dash_live_v2_sales.html", "営業", "customer"),
    ("work", "dash_live_v2_work.html", "工事", "construction"),
    ("design", "dash_live_v2_design.html", "設計", "document"),
    ("monthly", "dash_live_v2_monthly.html", "月次", "calendar"),
    ("area", "dash_live_v2_area.html", "地域", "map-pin"),
    ("opportunity", "dash_live_v2_opportunity.html", "商談", "deal"),
    ("contract", "dash_live_v2_contract.html", "契約", "contract"),
    ("after", "dash_live_v2_after.html", "アフター", "aftercare"),
    ("activity", "dash_live_v2_activity.html", "活動", "task"),
    ("properties", "dash_live_v2_properties.html", "物件", "property"),
]

CONTRACTS_AFTER = ["完了", "完了", "対応中", "再訪予定", "対応不要", "完了"]
PLAN_CYCLE = [("1.資料請求/問い合わせ", "未契約"), ("5.プラン申込/概算見積り", "未契約"), ("6.プラン修正/本見積り", "仮契約"), ("4.土地提案/決定", "解約")]
AMOUNT_BASE = {"水回り": 1_200_000, "増改築": 4_800_000, "設備": 650_000}


def read_csv(name):
    with (SAMPLE / f"{name}.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _d(s):
    return dt.date.fromisoformat(s)


def _amount(work_type, i):
    return AMOUNT_BASE.get(work_type, 900_000) + (i * 37 % 11) * 50_000


PRE_PHASES = ["図面確定", "建築確認申請許可済み", "デザイナー打合せ完了", "発注会完了"]
BUILD_PHASES = ["着工", "上棟", "大工完了"]


def dummy95(rows):
    """work_history 各行に #95 列ダミーを埋める(live/build95.py と同一規則。元の行は変更しない)。"""
    out, plan_i, done_i = [], 0, 0
    for i, w in enumerate(rows):
        r = dict(w)
        r.update({"OpportunityExpectedCloseOn": "", "ContractSignedOn": "", "Amount": "", "AfterCompletedOn": ""})
        if w["WorkStatus"] in PRE_PHASES:
            phase, contract = PLAN_CYCLE[plan_i % len(PLAN_CYCLE)]
            plan_i += 1
            r["OpportunityPhase"], r["ContractStatus"], r["AfterServiceStatus"] = phase, contract, ""
            r["OpportunityExpectedCloseOn"] = (_d(w["StartDate"]) - dt.timedelta(days=21)).isoformat()
            if contract == "仮契約":
                r["Amount"] = _amount(w["WorkType"], i)
        else:
            r["OpportunityPhase"] = "7.契約"
            r["ContractSignedOn"] = (_d(w["StartDate"]) - dt.timedelta(days=14 + i % 5)).isoformat()
            r["Amount"] = _amount(w["WorkType"], i)
            if w["WorkStatus"] in BUILD_PHASES:
                r["ContractStatus"], r["AfterServiceStatus"] = "本契約", "対応不要"
            else:
                r["ContractStatus"] = "完了"
                after = CONTRACTS_AFTER[done_i % len(CONTRACTS_AFTER)]
                done_i += 1
                r["AfterServiceStatus"] = after
                if after == "完了":
                    r["AfterCompletedOn"] = (_d(w["CompletedOn"]) + dt.timedelta(days=3 + i % 9)).isoformat()
        out.append(r)
    return out


def convert():
    customers = [{k: r[k] for k in ("CustomerId", "Title", "CustomerType", "CustomerStatus", "SalesRep", "Area",
                                    "RegisteredOn", "LastContactOn", "LastContactNote")} for r in read_csv("customers")]
    properties = [{"PropertyId": r["PropertyId"], "CustomerId": r["Customer"], "Title": r["Title"], "City": r["City"],
                   "BuildingType": r["BuildingType"], "BuiltYear": r["BuiltYear"]} for r in read_csv("properties")]
    work = [{"WorkId": r["WorkId"], "CustomerId": r["Customer"], "PropertyId": r["Property"], "Title": r["Title"],
             "WorkType": r["WorkType"], "StartDate": r["StartDate"], "CompletedOn": r["CompletedOn"],
             "WorkStatus": r["WorkStatus"], "SalesRep": r["AssignedTo"]} for r in read_csv("work_history")]
    cols = ("Title", "ActivityType", "ActivityDateTime", "AssignedTo", "CustomerId", "WorkId", "DurationMinutes",
            "Summary", "NextActionDate", "NextActionNote", "Outcome")
    logs = []
    for r in read_csv("activity_logs"):
        o = {k: r[k] for k in cols}
        o["DurationMinutes"] = int(o["DurationMinutes"])
        logs.append(o)
    return {"customers": customers, "properties": properties, "work_history": dummy95(work), "activity_logs": logs}


def json_text(rows):
    return json.dumps(rows, ensure_ascii=False, indent=1) + "\n"


def sprite():
    """使用アイコンを <symbol> にまとめる(currentColor のまま。外部参照なし)。"""
    # タブのアイコン + common.js が参照するアイコン名(icon: "x" / icon("x"))
    used = re.findall(r'icon: "([\w-]+)"|icon\("([\w-]+)"', (V2 / "src" / "common.js").read_text(encoding="utf-8"))
    names = sorted({p[3] for p in PAGES} | {a or b for a, b in used})
    syms = []
    for n in names:
        svg = (ICONS / f"{n}.svg").read_text(encoding="utf-8")
        inner = re.search(r"<svg[^>]*>(.*)</svg>", svg, re.S).group(1)
        inner = re.sub(r"<title>.*?</title>", "", inner)
        syms.append(f'<symbol id="i-{n}" viewBox="0 0 24 24">{inner}</symbol>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true" '
            'focusable="false" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" '
            'stroke-linejoin="round">' + "".join(syms) + "</svg>")


def render(key, out_name, label):
    data = convert()
    data["refDate"] = REF_DATE
    embedded = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    tabs = [{"href": o, "label": t, "icon": ic, "key": k} for k, o, t, ic in PAGES]
    html = (V2 / "src" / "shell.html").read_text(encoding="utf-8")
    # data は最後に置換(データ中に他プレースホルダ文字列が混ざっても影響させない)
    for ph, val in (("<!--@TITLE@-->", label), ("<!--@KEY@-->", key), ("/*@STYLE@*/", (V2 / "src" / "style.css").read_text(encoding="utf-8")),
                    ("<!--@SPRITE@-->", sprite()), ("/*@COMMON@*/", (V2 / "src" / "common.js").read_text(encoding="utf-8")),
                    ("/*@TABS@*/", json.dumps(tabs, ensure_ascii=False)), ("/*@DATA@*/", embedded)):
        html = html.replace(ph, val)
    return html


def main(argv):
    check, bad = "--check" in argv, 0
    targets = [(DATA / f"{k}.json", json_text(v)) for k, v in convert().items()]
    targets += [(V2 / out, render(k, out, t)) for k, out, t, _ in PAGES]
    for path, text in targets:
        if check:
            if not path.exists() or path.read_text(encoding="utf-8").replace("\r\n", "\n") != text:
                print(f"STALE {path.name}")
                bad = 1
        else:
            path.parent.mkdir(exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {path.name}")
    if check and not bad:
        print("OK: SSOT と一致")
    return bad


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
