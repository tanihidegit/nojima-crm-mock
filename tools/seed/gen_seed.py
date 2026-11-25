"""Deterministic synthetic seed for the CRM v1 schema (stdlib only, all data fictional).

Usage:
  python -I tools/seed/gen_seed.py [--out tools/seed/out] [--sample provisioning/sample] [--count 1000]

Output columns use the schema internalNames (provisioning/schema/lists.json).
Lookup columns hold the target business ID (CustomerId / PropertyId).
No phone numbers and no street-level addresses are generated.
"""
import argparse
import csv
import random
import unicodedata
from datetime import date, timedelta
from pathlib import Path

SEED = 20261117
TODAY = date(2026, 11, 17)  # fixed reference date, never the wall clock
ID_START = 1001  # synthetic range C1001..; existing mock IDs C001.. never overlap

SURNAMES = "青山 石川 井上 上田 遠藤 大塚 岡田 加藤 川口 木村 久保 小林 近藤 斎藤 清水 鈴木 関口 高橋 田中 千葉 土屋 寺田 中村 西村 野口 橋本 平野 福田 藤井 堀内 松本 三浦 宮崎 村上 森田 山口 吉田 渡辺 大野 菊池 長谷川".split()
GIVEN = "一郎 恒一 花子 健太 美咲 和夫 久美子 誠 直樹 幸子 達也 恵 康夫 洋子 隆 明美 進 由美 剛 典子 修 裕子 勇 節子 浩 智子 大輔 真理 拓也 友美".split()
CORP_A = "みどり あおば さくら ひかり やまと むさし かわごえ あけぼの こうせい しんわ とうよう ほくよう まるえ たいよう ふじみ いずみ けやき つばさ なかよし ひので 大和 武蔵 秩父 荒川 入間 狭山 朝霞 新座 草加 川越".split()
CORP_B = ["不動産", "商事", "建物管理", "ハウジング", "工業", "食品", "運輸", "クリニック", "管理組合", "開発", "住宅", "商店", "サービス", "電機", "産業", "ビルド", "企画", "スクール"]
CITIES = ["さいたま市", "川越市", "所沢市", "熊谷市", "越谷市", "川口市", "春日部市", "草加市", "上尾市", "狭山市", "入間市", "朝霞市"]
REPS = ["佐藤一郎", "鈴木花子", "田村誠", "小川美咲", "谷口和夫", "森本健太"]  # fictional
BT_PERSON = ["戸建"] * 6 + ["マンション", "アパート"]
BT_CORP = ["事務所", "店舗", "工場・倉庫", "マンション", "アパート", "その他"]
STATUS_W = [("OB", 40), ("小口のみ", 25), ("見込み", 25), ("商談中", 10)]
TITLE_TYPE = {"外壁塗装": "外壁・屋根", "屋根改修": "外壁・屋根", "内装リフォーム": "内装リフォーム", "キッチン改修": "水回り", "浴室改修": "水回り", "増築": "増改築", "設備更新": "設備", "雨どい補修": "補修・点検", "クロス張替え(一部)": "内装リフォーム", "水栓交換": "水回り", "網戸張替え": "補修・点検", "ドア調整": "補修・点検", "照明器具交換": "設備"}
SMALL_TITLES = ["雨どい補修", "クロス張替え(一部)", "水栓交換", "網戸張替え", "ドア調整", "照明器具交換"]
BIG_TITLES = ["外壁塗装", "屋根改修", "内装リフォーム", "キッチン改修", "浴室改修", "増築", "設備更新"]

# Fixed, fictional search-normalization cases.  Keep these as customer titles
# rather than adding columns that the v1 Lists schema does not define.
EDGE_CASE_CORP_NAMES = [
    "株式会社ＡＢＣ住建(架空)",       # full-width Latin letters
    "株式会社ｱｵﾊﾞ住建(架空)",       # half-width katakana
    "株式会社あおば住建(架空)",      # hiragana
    "株式会社アオバ住建(架空)",      # full-width katakana
    "株式会社野島建設リフォームアフターサービス統括管理部埼玉北支店(架空)",  # long name
]

HEADERS = {
    "customers": ["Title", "CustomerId", "CustomerType", "CustomerStatus", "SalesRep", "Area",
                  "RegisteredOn", "LastContactOn", "NameNormalized", "DedupState", "MergedIntoId", "RunId", "LastContactNote"],
    "properties": ["Title", "PropertyId", "Customer", "CustomerCode", "City", "BuildingType", "BuiltYear", "RunId"],
    "work_history": ["Title", "WorkId", "Customer", "CustomerCode", "Property", "PropertyCode", "ContractCode",
                     "WorkClass", "WorkType", "StartDate", "CompletedOn", "WorkStatus", "Amount",
                     "AssignedTo", "Source", "SalesRecordedOn", "RunId",
                     "OpportunityPhase", "OpportunityExpectedCloseOn", "ContractStatus", "ContractSignedOn",
                     "PlannerName", "DesignerName", "AfterServiceStatus", "AfterCompletedOn"],
}


def normalize_name(name):
    """Dedup normalization (see docs/impl/DATA_MODEL_DECISIONS.md section 5)."""
    s = unicodedata.normalize("NFKC", name)
    for tok in ("(架空)", "株式会社", "有限会社", "(株)", "(有)"):
        s = s.replace(tok, "")
    return "".join(s.split()).lower()


def _d(r, lo, hi):
    return lo + timedelta(days=r.randint(0, (hi - lo).days))


def generate(count=1000, seed=SEED):
    r = random.Random(seed)
    n_corp = count * 3 // 10
    corp_names = [a + b for a in CORP_A for b in CORP_B]
    r.shuffle(corp_names)
    person_names = [s + " " + g for s in SURNAMES for g in GIVEN]
    r.shuffle(person_names)
    names = []
    for i in range(count):
        if i < n_corp:
            names.append(("法人", "株式会社" + corp_names[i] + "(架空)"))
        else:
            names.append(("個人", person_names[i - n_corp] + "(架空)"))
    r.shuffle(names)
    # The fixed cases are deliberately not duplicate candidates: they exercise
    # UI/search behaviour and NFKC normalization without changing the v1
    # duplicate-rule fixture (eight same-normalized-name + same-city pairs).
    for i, name in enumerate(EDGE_CASE_CORP_NAMES):
        if i >= count:
            break
        names[i] = ("法人", name)
    statuses = [s for s, w in STATUS_W for _ in range(w)]

    customers, properties, works = [], [], []
    pid = wid = 0
    for i, (ctype, cname) in enumerate(names):
        cid = "C%04d" % (ID_START + i)
        status = r.choice(statuses)
        reg = _d(r, date(2018, 4, 1), date(2026, 9, 30))
        city = r.choice(CITIES)
        cust = {"Title": cname, "CustomerId": cid, "CustomerType": ctype, "CustomerStatus": status,
                "SalesRep": r.choice(REPS), "Area": city, "RegisteredOn": reg.isoformat(),
                "LastContactOn": "", "NameNormalized": normalize_name(cname),
                "DedupState": "通常", "MergedIntoId": ""}
        my_props = []
        for k in range(r.choice([1, 1, 1, 2, 2, 3])):
            pid += 1
            bt = r.choice(BT_CORP if ctype == "法人" else BT_PERSON)
            pcity = city if k == 0 else r.choice(CITIES)
            prop = {"Title": "%s 物件%d(架空)" % (cid, k + 1), "PropertyId": "B%04d" % pid,
                    "Customer": cid, "CustomerCode": cid, "City": pcity, "BuildingType": bt,
                    "BuiltYear": r.randint(1965, 2022)}
            properties.append(prop)
            my_props.append(prop)
        # works consistent with status (rules in DATA_MODEL_DECISIONS.md section 3)
        plan = []
        if status == "OB":
            plan = ["通常"] * r.choice([1, 1, 2, 3]) + ["小口"] * r.choice([0, 0, 1])
        elif status == "小口のみ":
            plan = ["小口"] * r.choice([1, 1, 2, 3])
        last = reg
        for cls in plan:
            wid += 1
            prop = r.choice(my_props)
            start = _d(r, reg, TODAY - timedelta(days=45))
            if cls == "通常":
                dur, amt, title = r.randint(20, 120), r.randint(50, 3000) * 10000, r.choice(BIG_TITLES)
            else:
                dur, amt, title = r.randint(1, 10), r.randint(20, 300) * 1000, r.choice(SMALL_TITLES)
            done = min(start + timedelta(days=dur), TODAY)
            works.append({
                "Title": "%s(架空)" % title, "WorkId": "W%05d" % wid, "Customer": cid, "CustomerCode": cid,
                "Property": prop["PropertyId"], "PropertyCode": prop["PropertyId"], "ContractCode": "",
                "WorkClass": cls, "WorkType": TITLE_TYPE[title], "StartDate": start.isoformat(),
                "CompletedOn": done.isoformat(), "WorkStatus": "完成引渡済", "Amount": amt,
                "AssignedTo": cust["SalesRep"], "Source": r.choice(["システム入力", "過去取込"])})
            last = max(last, done)
        # WorkHistory already has explicit statuses for planned and in-progress
        # work.  Add a small deterministic set for OB customers, who also have
        # completed normal work, so the active-work view is testable.  An
        # incomplete item has no completion date or booked sales amount.
        if status == "OB" and i % 29 == 0:
            wid += 1
            prop = r.choice(my_props)
            work_status = "計画" if (i // 29) % 2 == 0 else "施工中"
            start = (TODAY + timedelta(days=14 + i % 31) if work_status == "計画"
                     else TODAY - timedelta(days=1 + i % 30))
            title = "設備更新"
            works.append({
                "Title": "%s(架空)" % title, "WorkId": "W%05d" % wid,
                "Customer": cid, "CustomerCode": cid,
                "Property": prop["PropertyId"], "PropertyCode": prop["PropertyId"],
                "ContractCode": "", "WorkClass": "通常", "WorkType": TITLE_TYPE[title],
                "StartDate": start.isoformat(), "CompletedOn": "", "WorkStatus": work_status,
                "Amount": "", "AssignedTo": cust["SalesRep"],
                "Source": r.choice(["システム入力", "過去取込"])})
        if status == "商談中" or (status == "見込み" and r.random() < 0.5):
            last = max(last, _d(r, reg, TODAY))
        cust["LastContactOn"] = last.isoformat()
        customers.append(cust)

    # deliberate duplicate candidates (same normalized name + same city) to exercise the dedup rule
    for k in range(8):
        src = customers[k * 37 + 5]
        dup = dict(src)
        dup.update({"CustomerId": "C%04d" % (ID_START + len(customers)), "CustomerStatus": "見込み",
                    "RegisteredOn": TODAY.isoformat(), "LastContactOn": TODAY.isoformat(),
                    "DedupState": "重複候補"})
        src["DedupState"] = "重複候補"
        customers.append(dup)
        pid += 1
        properties.append({"Title": "%s 物件1(架空)" % dup["CustomerId"], "PropertyId": "B%04d" % pid,
                           "Customer": dup["CustomerId"], "CustomerCode": dup["CustomerId"],
                           "City": dup["Area"], "BuildingType": "戸建", "BuiltYear": r.randint(1965, 2022)})
    return {"customers": customers, "properties": properties, "work_history": works}


def write_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=header, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def pick_sample(data, limit=20):
    """Whole customers (with their properties and works) while every file stays <= limit rows.

    Prefer the fixed search cases and one active-work customer so the committed
    sample is useful for manual smoke tests as well as the full 1,000-scale CSV.
    """
    ids, np_, nw = [], 0, 0
    active_ids = {w["CustomerCode"] for w in data["work_history"]
                  if w["WorkStatus"] != "完成引渡済"}
    edge_titles = set(EDGE_CASE_CORP_NAMES)
    ordered = ([c for c in data["customers"] if c["Title"] in edge_titles]
               + [c for c in data["customers"] if c["CustomerId"] in active_ids]
               + list(data["customers"]))
    seen = set()
    for c in ordered:
        if c["CustomerId"] in seen:
            continue
        seen.add(c["CustomerId"])
        if c["DedupState"] != "通常" or len(ids) >= limit:
            continue
        cp = sum(1 for p in data["properties"] if p["CustomerCode"] == c["CustomerId"])
        cw = sum(1 for w in data["work_history"] if w["CustomerCode"] == c["CustomerId"])
        if np_ + cp > limit or nw + cw > limit:
            continue
        ids.append(c["CustomerId"])
        np_ += cp
        nw += cw
    keep = set(ids)
    return {"customers": [c for c in data["customers"] if c["CustomerId"] in keep],
            "properties": [p for p in data["properties"] if p["CustomerCode"] in keep],
            "work_history": [w for w in data["work_history"] if w["CustomerCode"] in keep]}


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(here / "out"))
    ap.add_argument("--sample", default=str(here.parent.parent / "provisioning" / "sample"))
    ap.add_argument("--count", type=int, default=1000)
    a = ap.parse_args()
    data = generate(a.count)
    for k, rows in data.items():
        write_csv(Path(a.out) / (k + ".csv"), HEADERS[k], rows)
    s = pick_sample(data)
    for k, rows in s.items():
        write_csv(Path(a.sample) / (k + ".csv"), HEADERS[k], rows)
    print({k: len(v) for k, v in data.items()}, "sample:", {k: len(v) for k, v in s.items()})


if __name__ == "__main__":
    main()
