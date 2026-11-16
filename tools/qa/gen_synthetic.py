#!/usr/bin/env python3
"""Deterministic synthetic CRM data generator (FICTIONAL data only, stdlib only).

Produces customers/deals/contracts/projects/todos CSVs (UTF-8 with BOM, same
column layout as data/*.csv, plus a 顧客状況 column on customers) and a
defects_manifest.json describing every injected defect.

  python -I tools/qa/gen_synthetic.py --out tools/qa/out/defect --customers 1000 --seed 14
  python -I tools/qa/gen_synthetic.py --out tools/qa/out/clean  --customers 1000 --seed 14 --clean
  python -I tools/qa/gen_synthetic.py --sample tools/qa/sample

Safety: names carry the marker (架空), addresses are city level only, no phone
numbers or emails are generated.
"""
import argparse
import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path

TODAY = date(2026, 11, 16)
STATUS_WEIGHTS = [("OB", 40), ("商談中", 15), ("見込み", 25), ("小口のみ", 20)]
CITIES = ["さいたま市", "川越市", "所沢市", "越谷市", "川口市", "熊谷市", "春日部市",
          "上尾市", "草加市", "狭山市", "富山市", "高岡市", "射水市", "魚津市"]
STAFF = ["佐藤一郎", "鈴木花子", "高橋健", "田中美咲", "伊藤誠"]
SURNAMES = ["青山", "西村", "河合", "木下", "石田", "藤井", "松岡", "三浦", "村上", "岡本",
            "坂本", "長谷川", "内田", "森田", "原田", "小野", "安藤", "大塚", "平野", "宮崎",
            "中島", "上田", "金子", "星野", "丸山", "横山", "菅原", "谷口", "武田", "今井"]
GIVEN = ["恒一", "美代子", "健太", "由美", "拓也", "久美子", "誠", "直子", "和也", "洋子",
         "大輔", "恵", "亮", "智子", "勝", "里美", "浩二", "真理", "博", "明美",
         "翔", "葵", "悟", "純子", "修", "文子", "豊", "幸子", "隆", "良子"]
CORP_A = ["みどり", "あさひ", "ひので", "かがやき", "さくら", "つばさ", "まつば", "こもれび",
          "ほくと", "あおぞら", "いずみ", "やまぶき", "ふじみ", "なぎさ", "とよの",
          "くすのき", "みなみ", "はなぞの", "かわせみ", "ひかり", "ことぶき", "あすか", "もみじ",
          "たから", "しらかば", "こがね", "わかば", "ひなた", "おおぞら", "すずらん"]
CORP_B = ["不動産", "商事", "建材", "ホーム", "管理", "食品", "運輸", "工業", "開発", "サービス"]
HEADERS = {
    "customers": ["顧客ID", "顧客名", "顧客区分", "担当営業", "所在地", "登録日", "顧客状況"],
    "deals": ["商談ID", "商談名", "顧客ID", "フェーズ", "見込金額", "担当営業", "受注予定日"],
    "contracts": ["契約ID", "商談ID", "顧客ID", "契約日", "当初契約金額", "変更契約額"],
    "projects": ["工事ID", "工事名", "契約ID", "着工日", "完成引渡日", "工事状況", "実績担当者",
                 "最終売上計上額", "売上計上日"],
    "todos": ["ToDo", "関連種別", "関連ID", "担当者", "期限", "状況", "優先度"],
}
DEFAULT_COUNTS = {"dup_customer": 15, "dup_id": 5, "missing_id": 6, "missing_name": 5,
                  "bad_date": 6, "date_order": 4, "orphan": 6}


def iso(d):
    return d.isoformat()


def pick_status(rng):
    r = rng.uniform(0, sum(w for _, w in STATUS_WEIGHTS))
    for s, w in STATUS_WEIGHTS:
        r -= w
        if r <= 0:
            return s
    return STATUS_WEIGHTS[-1][0]


def make_names(rng, n):
    """n unique fictional names; about 25% corporations."""
    seen, out = set(), []
    while len(out) < n:
        if rng.random() < 0.25:
            base = "株式会社%s%s" % (rng.choice(CORP_A), rng.choice(CORP_B))
            kind = "法人"
        else:
            base = "%s %s" % (rng.choice(SURNAMES), rng.choice(GIVEN))
            kind = "個人"
        if base in seen:
            continue
        seen.add(base)
        out.append((base + "(架空)", kind))
    return out


def build_clean(n, seed):
    rng = random.Random(seed)
    names = make_names(rng, n)
    T = {k: [] for k in HEADERS}
    d_i = k_i = p_i = 0
    for i in range(1, n + 1):
        cid = "C%04d" % i
        name, kind = names[i - 1]
        short = name.replace("(架空)", "")
        status = pick_status(rng)
        reg = date(2024, 1, 1) + timedelta(days=rng.randint(0, (TODAY - date(2024, 1, 1)).days - 400))
        staff = rng.choice(STAFF)
        city = rng.choice(CITIES)
        T["customers"].append([cid, name, kind, staff, city, iso(reg), status])
        if status == "見込み" and rng.random() < 0.5:
            continue  # prospects often have no deal yet
        d_i += 1
        did = "D%04d" % d_i
        phase = {"OB": "受注", "小口のみ": "受注", "商談中": rng.choice(["商談", "見積提示"]),
                 "見込み": "見込み"}[status]
        amt = rng.randint(30, 400) * 10000 if status == "小口のみ" else rng.randint(300, 6000) * 10000
        due = reg + timedelta(days=rng.randint(10, 120))
        T["deals"].append([did, short + " 案件", cid, phase, amt, staff, iso(due)])
        if phase != "受注":
            T["todos"].append([short + " フォロー", "商談", did, staff,
                               iso(TODAY + timedelta(days=rng.randint(-10, 30))),
                               rng.choice(["未着手", "進行中"]), rng.choice(["高", "中", "低"])])
            continue
        k_i += 1
        kid = "K%04d" % k_i
        kdate = due + timedelta(days=rng.randint(0, 20))
        T["contracts"].append([kid, did, cid, iso(kdate), amt, rng.choice([0, 0, 0, 100000, -200000])])
        p_i += 1
        pid = "P%04d" % p_i
        start = kdate + timedelta(days=rng.randint(7, 40))
        end = start + timedelta(days=rng.randint(14, 150))
        done = end <= TODAY
        T["projects"].append([pid, short + " 工事", kid, iso(start), iso(end),
                              "完成引渡済" if done else "施工中", staff,
                              amt if done else "", iso(end) if done else ""])
        T["todos"].append([short + " アフター点検", "工事", pid, staff,
                           iso(TODAY + timedelta(days=rng.randint(-5, 90))),
                           rng.choice(["未着手", "進行中", "完了"]), rng.choice(["高", "中", "低"])])
    return T


def inject_defects(T, seed, counts):
    """Mutate tables in place; return manifest {code: [identifying keys]}.

    Each defect touches a distinct row so that categories do not interfere.
    """
    rng = random.Random(seed + 1)
    M = {}
    cust, deals, cons, projs, todos = (T[k] for k in ("customers", "deals", "contracts", "projects", "todos"))
    n0 = len(cust)
    used = set()  # customer row indexes already mutated

    referenced = {r[2] for r in deals} | {r[2] for r in cons}

    def take(k, childless=False):
        # childless: customers no deal/contract points to, so changing their ID
        # creates exactly the injected defect and no collateral orphans
        pool = [i for i in range(n0) if i not in used and not (childless and cust[i][0] in referenced)]
        got = rng.sample(pool, k)
        used.update(got)
        return got

    # missing ID / missing name / bad date / duplicate ID: distinct customer rows
    M["MISSING_ID"] = []
    for i in take(counts["missing_id"], True):
        M["MISSING_ID"].append(cust[i][1])
        cust[i][0] = ""
    M["MISSING_NAME"] = []
    for i in take(counts["missing_name"]):
        M["MISSING_NAME"].append(cust[i][0])
        cust[i][1] = ""
    bad = ["2026-13-45", "2026/02/30", "not-a-date", "2031-01-01", "1999-05-05", "2026-02-30"]
    M["BAD_DATE"] = []
    for k, i in enumerate(take(counts["bad_date"])):
        M["BAD_DATE"].append(cust[i][0])
        cust[i][5] = bad[k % len(bad)]
    M["DUP_ID"] = []
    pairs = take(counts["dup_id"] * 2, True)
    for a, b in zip(pairs[0::2], pairs[1::2]):
        cust[b][0] = cust[a][0]  # second customer re-uses the first one's ID
        M["DUP_ID"].append(cust[a][0])
    # duplicate-candidate customers: same person/address, spacing or 株式会社 variant, new ID
    M["DUP_CUSTOMER"] = []
    for k, i in enumerate(take(counts["dup_customer"])):
        src = cust[i]
        new_id = "C%04d" % (9000 + k)
        name = src[1].replace(" ", "　") if " " in src[1] else src[1].replace("株式会社", "(株)")
        cust.append([new_id, name, src[2], src[3], src[4], src[5], src[6]])
        M["DUP_CUSTOMER"].append([src[0], new_id])
    # date order: completion before start
    M["DATE_ORDER"] = []
    for i in rng.sample(range(len(projs)), counts["date_order"]):
        projs[i][3], projs[i][4] = projs[i][4], projs[i][3]
        M["DATE_ORDER"].append(projs[i][0])
    # orphan references (different child tables, so one mutation per row)
    for code, table, col, key, prefix in (
            ("ORPHAN_DEAL_CUSTOMER", deals, 2, 0, "C9"),
            ("ORPHAN_CONTRACT_DEAL", cons, 1, 0, "D9"),
            ("ORPHAN_PROJECT_CONTRACT", projs, 2, 0, "K9"),
            ("ORPHAN_TODO", todos, 2, 0, "P9")):
        M[code] = []
        for k, i in enumerate(rng.sample(range(len(table)), counts["orphan"])):
            table[i][col] = "%s%03d" % (prefix, 500 + k)
            M[code].append(table[i][key])
    return M


def write(T, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for k, rows in T.items():
        with open(out / ("%s.csv" % k), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(HEADERS[k])
            w.writerows(rows)


def generate(out, n=1000, seed=14, clean=False, counts=None):
    T = build_clean(n, seed)
    manifest = {}
    if not clean:
        manifest = inject_defects(T, seed, counts or DEFAULT_COUNTS)
    write(T, out)
    summary = {"seed": seed, "customers_requested": n, "clean": clean,
               "rows": {k: len(v) for k, v in T.items()},
               "defect_counts": {k: len(v) for k, v in manifest.items()}}
    Path(out, "defects_manifest.json").write_text(
        json.dumps({"summary": summary, "defects": manifest}, ensure_ascii=False, indent=1), encoding="utf-8")
    return T, manifest, summary


def make_sample(out):
    """At most 20 data rows in total across all tables; clean and referentially
    consistent (children are kept only if their parent is kept); safe to commit."""
    T = build_clean(10, 14)
    cust = T["customers"][:6]
    cids = {r[0] for r in cust}
    deals = [r for r in T["deals"] if r[2] in cids][:4]
    dids = {r[0] for r in deals}
    cons = [r for r in T["contracts"] if r[1] in dids][:3]
    kids = {r[0] for r in cons}
    projs = [r for r in T["projects"] if r[2] in kids][:3]
    pids = {r[0] for r in projs}
    todos = [r for r in T["todos"] if r[2] in dids | pids][:4]
    S = {"customers": cust, "deals": deals, "contracts": cons, "projects": projs, "todos": todos}
    write(S, out)
    return sum(len(v) for v in S.values())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="tools/qa/out/defect")
    ap.add_argument("--customers", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=14)
    ap.add_argument("--clean", action="store_true", help="no injected defects")
    ap.add_argument("--sample", metavar="DIR", help="write the tiny committed sample (<=20 rows) and exit")
    a = ap.parse_args()
    if a.sample:
        print("sample rows:", make_sample(a.sample))
        return
    _, _, s = generate(a.out, a.customers, a.seed, a.clean)
    print(json.dumps(s, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
