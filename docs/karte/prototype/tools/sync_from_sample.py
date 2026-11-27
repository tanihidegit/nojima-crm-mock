"""provisioning/sample/*.csv (SSOT) から docs/karte/prototype/data/*.json と HTML 埋め込みを再生成する。

標準ライブラリのみ・通信なし。実行: python -I docs/karte/prototype/tools/sync_from_sample.py [--check]
--check は書き込まず、現在の data/*.json と埋め込みが SSOT と一致するかだけ検証する(不一致なら終了コード1)。
"""
import csv
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[4]
SAMPLE = ROOT / "provisioning" / "sample"
PROTO = ROOT / "docs" / "karte" / "prototype"
DATA = PROTO / "data"
HTML = PROTO / "karte_v2_local.html"
EMBED = re.compile(r'(<script id="karte-data" type="application/json">)(.*?)(</script>)', re.S)
EMBED_ACT = re.compile(r'(<script id="karte-activity" type="application/json">)(.*?)(</script>)', re.S)


def read(name):
    with open(SAMPLE / f"{name}.csv", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def build():
    customers = [{k: r[k] for k in ("CustomerId", "Title", "CustomerType", "CustomerStatus", "SalesRep",
                                    "Area", "LastContactOn", "LastContactNote")} for r in read("customers")]
    properties = [{"PropertyId": r["PropertyId"], "CustomerId": r["Customer"], "Title": r["Title"],
                   "City": r["City"], "BuildingType": r["BuildingType"], "BuiltYear": r["BuiltYear"]}
                  for r in read("properties")]
    works = [{"WorkId": r["WorkId"], "CustomerId": r["Customer"], "PropertyId": r["Property"],
              "Title": r["Title"], "WorkType": r["WorkType"], "StartDate": r["StartDate"],
              "CompletedOn": r["CompletedOn"], "WorkStatus": r["WorkStatus"], "SalesRep": r["AssignedTo"],
              "OpportunityPhase": r["OpportunityPhase"], "ContractStatus": r["ContractStatus"],
              "AfterServiceStatus": r["AfterServiceStatus"]} for r in read("work_history")]
    # ActivityLogs(Issue #95): CSV 行順に ACT0001.. を採番(CSV に ID 列が無いため)。AssignedTo は SalesRep と同じ呼称に揃える
    activities = [{"ActivityId": f"ACT{i:04d}", "CustomerId": r["CustomerId"], "WorkId": r["WorkId"],
                   "Title": r["Title"], "ActivityType": r["ActivityType"], "ActivityDateTime": r["ActivityDateTime"],
                   "AssignedTo": r["AssignedTo"], "DurationMinutes": r["DurationMinutes"], "Summary": r["Summary"],
                   "NextActionDate": r["NextActionDate"], "NextActionNote": r["NextActionNote"],
                   "Outcome": r["Outcome"]} for i, r in enumerate(read("activity_logs"), 1)]
    return {"customers": customers, "properties": properties, "work_history": works, "activity_logs": activities}


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1) + "\n"


def main(argv):
    data = build()
    html = HTML.read_text(encoding="utf-8")
    compact = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    base = {k: v for k, v in data.items() if k != "activity_logs"}
    new_html = EMBED.sub(lambda m: m.group(1) + compact(base) + m.group(3), html, count=1)
    new_html = EMBED_ACT.sub(lambda m: m.group(1) + compact(data["activity_logs"]) + m.group(3), new_html, count=1)
    if "--check" in argv:
        norm = lambda t: t.replace(chr(13) + chr(10), chr(10))
        ok = new_html == norm(html) and all(norm((DATA / f"{k}.json").read_text(encoding="utf-8")) == dump(v)
                                            for k, v in data.items())
        print("OK: SSOT と一致" if ok else "NG: SSOT と不一致(再生成が必要)")
        return 0 if ok else 1
    for k, v in data.items():
        (DATA / f"{k}.json").write_text(dump(v), encoding="utf-8", newline="\n")
    HTML.write_text(new_html, encoding="utf-8", newline="\n")
    print({k: len(v) for k, v in data.items()})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
