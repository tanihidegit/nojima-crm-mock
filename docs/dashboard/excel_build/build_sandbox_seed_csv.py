"""sandbox貼付用の架空CSV3本（C1003-C1030 / B0003-B0030 / W00003-W00030 各28件）を生成する。

出力: dist/seed/sandbox/{customers_v1,properties,workhistory}.csv（UTF-8 BOM・CRLF）
入力: docs/dashboard/mock/index.html の DEMO（完全架空30件）。実データ・外部通信なし。
列名は provisioning/schema/lists.json の Internal Name（先頭の Title はSharePoint標準列）。
実機の既存2件（C1001/C1002 等）は重複させないため C1003 / B0003 / W00003 から。
"""
import csv
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
MOCK = ROOT / "docs" / "dashboard" / "mock" / "index.html"
SCHEMA = ROOT / "provisioning" / "schema" / "lists.json"
OUT = ROOT / "dist" / "seed" / "sandbox"

# モックの工種（新築系など）は lists.json の WorkType 選択肢に無いため、貼付が拒否されない値へ写像する。
WORKTYPE_MAP = {
    "新築": "増改築", "平屋新築": "増改築", "店舗新築": "増改築", "建替え": "増改築", "改修": "増改築",
    "外壁・屋根": "外壁・屋根", "設備": "設備",
}
FIRST = {"c": "C1003", "p": "B0003", "w": "W00003"}


def load_demo():
    m = re.search(r"var DEMO=(\{.*?\});\s*\n", MOCK.read_text(encoding="utf-8"), re.S)
    return json.loads(m.group(1))


def schema_cols():
    d = json.loads(SCHEMA.read_text(encoding="utf-8"))
    return {l["internalName"]: [f["internalName"] for f in l["fields"]] for l in d["lists"]}


def norm_name(title):
    s = unicodedata.normalize("NFKC", title).lower()
    s = s.replace("(架空)", "").replace("様", "").replace("株式会社", "")
    return re.sub(r"\s+", "", s)


def build():
    demo = load_demo()
    cs = [r for r in demo["c"] if r["CustomerId"] >= FIRST["c"]]
    ps = [r for r in demo["p"] if r["PropertyId"] >= FIRST["p"]]
    ws = [r for r in demo["w"] if r["WorkId"] >= FIRST["w"]]
    assert len(cs) == len(ps) == len(ws) == 28
    cmap = {r["CustomerId"]: r for r in cs}
    pmap = {r["CustomerCode"]: r for r in ps}
    idx = {r["PropertyId"]: i for i, r in enumerate(demo["p"])}  # build_role_xlsx.py と同じ築年

    cust = [{
        "Title": r["Title"], "CustomerId": r["CustomerId"], "CustomerType": r["CustomerType"],
        "CustomerStatus": r["CustomerStatus"], "SalesRep": r["SalesRep"], "Area": r["Area"],
        "RegisteredOn": "", "LastContactOn": r["LastContactOn"], "NameNormalized": norm_name(r["Title"]),
        "DedupState": "通常", "MergedIntoId": "", "RunId": "",
    } for r in cs]
    prop = []
    for r in ps:
        i = idx[r["PropertyId"]]
        prop.append({
            "Title": r["PropertyName"], "PropertyId": r["PropertyId"], "Customer": r["CustomerCode"],
            "CustomerCode": r["CustomerCode"], "City": r["City"], "BuildingType": r["BuildingType"],
            "BuiltYear": "" if i in (7, 21) else 1975 + (i * 17 + 5) % 46, "RunId": "",
        })
    work = []
    for r in ws:
        done = r["WorkStatus"] == "完成引渡済"
        small = cmap[r["CustomerCode"]]["CustomerStatus"] == "小口のみ"
        work.append({
            "Title": r["Title"], "WorkId": r["WorkId"], "Customer": r["CustomerCode"],
            "CustomerCode": r["CustomerCode"], "Property": pmap[r["CustomerCode"]]["PropertyId"],
            "PropertyCode": pmap[r["CustomerCode"]]["PropertyId"], "ContractCode": "",
            "WorkClass": "小口" if small else "通常", "WorkType": WORKTYPE_MAP[r["WorkType"]],
            "StartDate": r["StartDate"], "CompletedOn": r["CompletedOn"], "WorkStatus": r["WorkStatus"],
            "Amount": r["SalesAmountMillionYen"] * 1000000 if r["SalesAmountMillionYen"] is not None else "",
            "AssignedTo": r["AssignedTo"], "Source": "システム入力",
            "SalesRecordedOn": r["CompletedOn"] if done else "", "RunId": "",
        })
    return {"customers_v1.csv": ("CustomersV1", cust), "properties.csv": ("Properties", prop),
            "workhistory.csv": ("WorkHistory", work)}


def main():
    cols = schema_cols()
    OUT.mkdir(parents=True, exist_ok=True)
    for fn, (lst, rows) in build().items():
        header = ["Title"] + cols[lst]
        for r in rows:
            assert list(r) == header, (fn, list(r), header)
        with open(OUT / fn, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=header, lineterminator="\r\n")
            w.writeheader()
            w.writerows(rows)
        h = hashlib.sha256((OUT / fn).read_bytes()).hexdigest()
        print(f"{fn}\trows={len(rows)}\tsha256={h}")


if __name__ == "__main__":
    sys.exit(main())
