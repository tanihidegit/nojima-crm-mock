"""provisioning/sample/*.csv (SSOT) から docs/home/mocks/data/*.json と home_v2.html の埋め込みを再生成する。

標準ライブラリのみ・通信なし。実行: python -I docs/home/mocks/data/sync_from_sample.py [--check]
--check は書き込まず、現在の data/*.json と埋め込みが SSOT と一致するかだけ検証する(不一致なら終了コード1)。
docs/karte/prototype/tools/sync_from_sample.py と同じパターン(ホームは customers と activity_logs だけを HTML に埋め込む)。
"""
import csv
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[4]
SAMPLE = ROOT / "provisioning" / "sample"
DATA = Path(__file__).resolve().parent
HTML = DATA.parent / "home_v2.html"
EMBED = re.compile(r'(<script id="home-data" type="application/json">)(.*?)(</script>)', re.S)
EMBED_KEYS = ("customers", "activity_logs")


def read(name):
    with open(SAMPLE / f"{name}.csv", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def build():
    customers = [{k: r[k] for k in ("CustomerId", "Title", "CustomerType", "CustomerStatus", "SalesRep",
                                    "Area", "LastContactOn")} for r in read("customers")]
    properties = [{"PropertyId": r["PropertyId"], "CustomerId": r["Customer"], "Title": r["Title"],
                   "City": r["City"]} for r in read("properties")]
    works = [{"WorkId": r["WorkId"], "CustomerId": r["Customer"], "Title": r["Title"],
              "WorkStatus": r["WorkStatus"], "StartDate": r["StartDate"]} for r in read("work_history")]
    logs = [{"ActivityDateTime": r["ActivityDateTime"], "ActivityType": r["ActivityType"],
             "Title": r["Title"], "CustomerId": r["CustomerId"], "WorkId": r["WorkId"],
             "AssignedTo": r["AssignedTo"], "Outcome": r["Outcome"]} for r in read("activity_logs")]
    return {"customers": customers, "properties": properties, "work_history": works, "activity_logs": logs}


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1) + "\n"


def main(argv):
    data = build()
    html = HTML.read_text(encoding="utf-8")
    embed = {k: data[k] for k in EMBED_KEYS}
    new_html = EMBED.sub(lambda m: m.group(1) + json.dumps(embed, ensure_ascii=False, separators=(",", ":"))
                         + m.group(3), html, count=1)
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
