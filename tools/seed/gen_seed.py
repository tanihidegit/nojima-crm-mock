"""Deterministic synthetic seed for the CRM v1 schema (stdlib only, all data fictional).

Usage:
  python -I tools/seed/gen_seed.py [--out tools/seed/out] [--sample provisioning/sample] [--count 1000]

  python -I tools/seed/gen_seed.py --activity-only [--sample provisioning/sample] [--count 30]
      (re)writes ONLY activity_logs.csv, referencing the customers/works already in the sample dir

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
TITLE_TYPE = {"外壁塗装": "外壁・屋根", "屋根改修": "外壁・屋根", "内装リフォーム": "内装リフォーム", "キッチン改修": "水回り", "浴室改修": "水回り", "増築": "増改築", "設備更新": "設備", "雨どい補修": "補修・点検", "クロス張替え(一部)": "内装リフォーム", "水栓交換": "水回り", "網戸張替え": "補修・点検", "ドア調整": "補修・点検", "照明器具交換": "設備", "新築工事": "新築"}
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

# WorkStatus (工事状況) 9フェーズ。着工前=PRE_CONSTRUCTION / 施工中=IN_CONSTRUCTION / 引き渡し=DELIVERED
PRE_CONSTRUCTION = ["デザイナー打合せ開始", "図面確定", "建築確認申請許可済み", "デザイナー打合せ完了", "発注会完了"]
IN_CONSTRUCTION = ["着工", "上棟", "大工完了"]
DELIVERED = "引き渡し"

# Salesforce準拠の追加列(商談)。サンプルでは空欄。
OPP_SF_COLUMNS = [
    "LoanUsage",
    "FinancialInstitution",
    "PreScreeningDate",
    "LoanApplicationDate",
    "LoanApprovalDate",
    "LoanAmount",
    "LandDesiredPrice",
    "LandDesiredArea",
    "LandDesiredLocation",
    "PreferredSchoolDistrict",
    "BuildingDesiredPrice",
    "BuildingDesiredArea",
    "DesiredFloors",
    "OtherRequirements",
    "FirstAppointmentDate",
    "Competitor",
    "Bottleneck",
    "BottleneckResolution",
    "PlanProposalDate",
    "NextMeetingDate",
    "DirectorOwner",
    "PlannerOwner",
    "DesignerOwner",
    "IntegratorOwner",
    "DesignAssistant",
    "EstimateOwner",
    "DirectorExternal",
    "DesignerExternal",
    "ContractDate",
    "ContractAmount",
    "CostAtContract",
    "GrossMarginRate",
    "ConstructionAreaSqm",
    "ConstructionAreaTsubo",
    "Structure",
    "BuildingCoverageRatio",
    "FloorAreaRatio",
    "ConstructionSiteAddress",
    "LandAreaSqm",
    "LandAreaTsubo",
    "OwnFunds",
    "PaymentMethod",
    "GroundbreakingDate",
    "RidgepoleDate",
    "CompletionDateActual",
    "HandoverDate",
]

HEADERS = {
    "customers": ["Title", "CustomerId", "CustomerType", "CustomerStatus", "SalesRep", "Area",
                  "RegisteredOn", "LastContactOn", "NameNormalized", "DedupState", "MergedIntoId", "RunId", "LastContactNote",
                  "PostalCode", "Address", "Phone", "MobilePhone", "CustomerNotes", "ContractedFlag", "ReferredByCustomerId", "CustomerAlert", "Furigana", "SalesforceId", "Email", "BusinessDivision"],
    "properties": ["Title", "PropertyId", "Customer", "CustomerCode", "City", "BuildingType", "BuiltYear", "RunId", "BuiltAgeBand",
                   "PostalCode", "StreetAddress", "AddressNormalized", "BuildingName", "EntranceDirection", "TotalFloorAreaTsubo",
                   "ConstructionMethod", "UaValue", "QValue", "AcConversionValue", "SrUnitCount", "InsuranceInfo", "PropertyNotes", "CompletionDate"],
    "work_history": ["Title", "WorkId", "Customer", "CustomerCode", "Property", "PropertyCode", "ContractCode",
                     "WorkClass", "WorkType", "StartDate", "CompletedOn", "WorkStatus", "Amount",
                     "AssignedTo", "Source", "SalesRecordedOn", "RunId",
                     "OpportunityPhase", "OpportunityExpectedCloseOn", "ContractStatus", "ContractSignedOn",
                     "PlannerName", "DesignerName", "AfterServiceStatus", "AfterCompletedOn", "AssignedToPerson", "PlannerPerson", "DesignerPerson"],
    "activity_logs": ["Title", "ActivityType", "ActivityDateTime", "AssignedTo", "CustomerId", "WorkId",
                      "DurationMinutes", "Summary", "NextActionDate", "NextActionNote", "Outcome", "ErrorCode"],
    "after_service": ["Title", "AfterServiceId", "CustomerCode", "PropertyCode", "RelatedWorkCode", "HandoverRequestKey",
                      "Customer", "Property", "Status", "Category", "InspectionClass", "InspectionCompleted", "Priority", "AssignedTo",
                      "ReceivedOn", "ScheduledOn", "CompletedOn", "WarrantyType", "IsBillable",
                      "Summary", "ResolutionNote", "RelatedWork", "AssignedToPerson"],
    "payments": ["Title", "PaymentId", "WorkId", "CustomerId", "WorkCode", "CustomerCode", "Opportunity", "OpportunityCode",
                 "PaymentType", "PaymentStatus", "InvoiceDate", "DueDate", "ReceivedDate", "Amount", "Source", "ReceivedAmount",
                 "PaymentMethod", "BankAccount", "Memo", "RunId", "GenerationId"],
    "opportunities": ["Title", "OpportunityId", "CustomerId", "CustomerCode", "Phase", "Outcome", "LostReason",
                      "WorkCategory", "SalesOwner", "YomiRank", "Probability", "ExpectedCloseOn", "DesiredTiming",
                      "DecisionMaker", "LeadSource", "EstimatedAmount", "NextActionNote", "WorkId", "Property",
                      "PropertyCode", "PaymentsCreationLock", "PaymentsLockToken", "WorkCreationLock", "LockToken",
                      "SalesOwnerPerson"] + OPP_SF_COLUMNS,
    "contracts": ["Title", "ContractId", "ClientRequestId", "CustomerId", "OpportunityId", "PropertyId",
                  "ContractDate", "ContractStatus", "TotalAmountIncTax", "CustomerLookup", "OpportunityLookup",
                  "PropertyLookup", "NumberingRecoveryStatus"],
}

# ActivityLogs (Issue #95 Sprint 1).  Fictional activities; every Title/Summary/Note carries the (架空) marker.
ACT_TYPE_W = [("訪問", 30), ("電話", 25), ("メール", 15), ("商談", 20), ("契約", 5), ("その他", 5)]
ACT_TITLES = {
    "訪問": ["定期訪問", "アフター点検訪問", "近隣挨拶訪問", "現地調査訪問"],
    "電話": ["進捗確認の電話", "日程調整の電話", "アフター確認の電話"],
    "メール": ["見積書の送付", "資料の送付", "工程表の共有"],
    "商談": ["リフォーム提案の商談", "見積内容の打合せ", "仕様確認の商談"],
    "契約": ["工事請負契約の締結"],
    "その他": ["書類整理", "現地確認の下見"],
}
ACT_MINUTES = {"訪問": (30, 180), "電話": (5, 30), "メール": (5, 20), "商談": (45, 240), "契約": (60, 180), "その他": (10, 60)}
ACT_OUTCOMES = {"訪問": ["成果あり", "情報収集", "不在", "継続"], "電話": ["成果あり", "情報収集", "不在", "継続"],
                "メール": ["情報収集", "継続", "その他"], "商談": ["成果あり", "情報収集", "継続"],
                "契約": ["成果あり"], "その他": ["情報収集", "その他"]}
ACT_NEXT = ["見積書を持参する", "資料を再送する", "日程を再調整する", "現地を再確認する", "提案内容を修正して説明する"]

OPPORTUNITY_PHASES = ["1.資料請求/問い合わせ", "2.初回接客", "3.資金計画", "4.土地提案/決定",
                      "5.プラン申込/概算見積り", "6.プラン修正/本見積り", "7.契約"]
OPPORTUNITY_CATEGORIES = ["新築工事", "リフォーム工事(100万円以上)", "小口工事(100万円未満)",
                          "増改築工事", "大規模リノベーション"]
OPPORTUNITY_TIMINGS = ["すぐにでも", "半年以内", "1年以内", "2,3年以内", "未定"]
OPPORTUNITY_SOURCES = ["WEB検索", "LINE", "Instagram", "YouTube", "知人の紹介", "業者からの紹介",
                       "イエタッグ", "折込チラシ", "建築現場を見て", "その他"]
CONTRACT_STATUSES = ["起案中", "契約済", "取消"]
LEGACY_OPPORTUNITY_MAX = 18


AGE_BAND_BASE_YEAR = 2026


def calc_built_age_band(built_year, base_year=AGE_BAND_BASE_YEAR):
    """Derive Properties.BuiltAgeBand from BuiltYear (2026 base). Blank when BuiltYear is unset."""
    if built_year is None or str(built_year).strip() == "":
        return ""
    age = base_year - int(built_year)
    # Year-granularity approximation: 0y=1ヶ月点検, 1y=1年点検, 2y=2年点検,
    # 3-10y=10年点検, 11-20y=20年点検, >20y=20年以上.
    # "未実施" / "要望なし" are never derived here (flow / manual).
    if age < 1:
        return "1ヶ月点検"
    if age < 2:
        return "1年点検"
    if age < 3:
        return "2年点検"
    if age <= 10:
        return "10年点検"
    if age <= 20:
        return "20年点検"
    return "20年以上"


def normalize_name(name):
    """Dedup normalization (see docs/impl/DATA_MODEL_DECISIONS.md section 5)."""
    s = unicodedata.normalize("NFKC", name)
    for tok in ("(架空)", "株式会社", "有限会社", "(株)", "(有)"):
        s = s.replace(tok, "")
    return "".join(s.split()).lower()


def make_activities(customers, works, count=None, seed=SEED + 1):
    """Deterministic ActivityLogs rows for `customers` (dicts with CustomerId/RegisteredOn/SalesRep) and `works`.

    count=None: 0..3 activities per customer (full seed).  count=N: exactly N rows, spread over the customers
    in round-robin order (committed sample).  A separate Random keeps the other lists' seed output unchanged."""
    r = random.Random(seed)
    by_cust = {}
    for w in works:
        by_cust.setdefault(w["CustomerCode"], []).append(w["WorkId"])
    if count is None:
        plan = [c for c in customers for _ in range(r.choice([0, 1, 1, 2, 3]))]
    else:
        plan = [customers[i % len(customers)] for i in range(count)] if customers else []
    types = [t for t, w in ACT_TYPE_W for _ in range(w)]
    rows = []
    for i, c in enumerate(plan):
        atype = r.choice(types)
        if count is not None and i < len(ACT_TYPE_W):
            atype = ACT_TYPE_W[i][0]               # a fixed-size sample shows every ActivityType at least once
        reg = date.fromisoformat(c["RegisteredOn"])
        day = _d(r, max(reg, date(2026, 4, 1)), TODAY)
        stamp = "%sT%02d:%02d:00" % (day.isoformat(), r.randint(9, 18), r.choice([0, 15, 30, 45]))
        outcome = r.choice(ACT_OUTCOMES[atype])
        title = r.choice(ACT_TITLES[atype])
        lo, hi = ACT_MINUTES[atype]
        minutes = r.randint(10, 20) if outcome == "不在" else r.randint(lo, hi)
        wid = r.choice(by_cust[c["CustomerId"]]) if by_cust.get(c["CustomerId"]) and r.random() < 0.4 else ""
        has_next = r.random() < 0.55
        nxt = (day + timedelta(days=r.randint(7, 60))).isoformat() if has_next else ""
        rows.append({"Title": "%s(架空)" % title, "ActivityType": atype, "ActivityDateTime": stamp,
                     "AssignedTo": c["SalesRep"], "CustomerId": c["CustomerId"], "WorkId": wid,
                     "DurationMinutes": minutes, "Summary": "%s。要点を記録(架空)" % title,
                     "NextActionDate": nxt, "NextActionNote": ("%s(架空)" % r.choice(ACT_NEXT)) if has_next else "",
                     "Outcome": outcome, "ErrorCode": ""})
    rows.sort(key=lambda a: (a["ActivityDateTime"], a["CustomerId"], a["Title"]))
    return rows


def make_opportunities(customers, properties, existing_rows=(), target_count=70, seed=SEED + 2):
    """Extend a sample with deterministic, fictional opportunities linked to its customers/properties.

    Existing rows are preserved so hand-maintained WorkHistory reciprocal links remain intact.
    New rows have no WorkHistory link; a contract is linked through its own Opportunity/Property lookups.
    """
    if target_count < len(existing_rows):
        raise ValueError("target_count cannot remove existing opportunities")
    r = random.Random(seed)
    by_customer = {}
    for prop in properties:
        by_customer.setdefault(prop["CustomerCode"], []).append(prop)
    eligible = [c for c in customers if by_customer.get(c["CustomerId"])]
    if not eligible:
        raise ValueError("opportunity generation needs customers with properties")
    rows = [dict(row) for row in existing_rows]
    used = {row["OpportunityId"] for row in rows}
    occupied_properties = {row.get("Property") for row in rows if row.get("Property")}
    start = max([int(row["OpportunityId"].split("-")[1]) for row in rows] or [0]) + 1
    probabilities = [10, 20, 40, 50, 70, 85, 100]
    for number in range(start, target_count + 1):
        phase_index = (number - 1) % len(OPPORTUNITY_PHASES)
        phase = OPPORTUNITY_PHASES[phase_index]
        customer = eligible[(number - 1) % len(eligible)]
        prop = by_customer[customer["CustomerId"]][(number - 1) % len(by_customer[customer["CustomerId"]])]
        # Preserve the legacy sample's property history where this customer has
        # another usable property.  This keeps generated opportunities from
        # masking an existing lifecycle row during transition verification.
        available = [p for p in by_customer[customer["CustomerId"]]
                     if p["PropertyId"] not in occupied_properties]
        if available:
            prop = available[(number - 1) % len(available)]
        outcome = "進行中"
        lost_reason = ""
        if number % 17 == 0:
            outcome, lost_reason = "失注", ["融資不可", "競合", "家族の反対", "計画中止", "連絡不通", "その他"][number % 6]
        elif number % 29 == 0:
            outcome = "契約解除"
        category = OPPORTUNITY_CATEGORIES[(number - 1) % len(OPPORTUNITY_CATEGORIES)]
        oid = "OPP-%05d" % number
        if oid in used:
            raise ValueError("duplicate opportunity id")
        rows.append({
            "Title": "【%s】%s / %s" % (category, customer["Title"], phase),
            "OpportunityId": oid, "CustomerId": customer["CustomerId"], "CustomerCode": customer["CustomerId"],
            "Phase": phase, "Outcome": outcome, "LostReason": lost_reason, "WorkCategory": category,
            "SalesOwner": customer["SalesRep"], "YomiRank": "Close" if outcome == "成約" else ["C", "C", "B", "B", "A", "A", "Close"][phase_index],
            "Probability": "0" if outcome in ("失注", "契約解除") else str(probabilities[phase_index]),
            "ExpectedCloseOn": (date(2026, 12, 1) + timedelta(days=number * 11)).isoformat(),
            "DesiredTiming": OPPORTUNITY_TIMINGS[(number - 1) % len(OPPORTUNITY_TIMINGS)],
            "DecisionMaker": ["本人", "夫婦", "法人代表", "親族"][number % 4],
            "LeadSource": OPPORTUNITY_SOURCES[(number - 1) % len(OPPORTUNITY_SOURCES)],
            "EstimatedAmount": str((80 + (number % 45) * 20) * 10000),
            "NextActionNote": "次回提案の準備を進める(架空)", "WorkId": "",
            "Property": prop["PropertyId"], "PropertyCode": prop["PropertyId"],
            "PaymentsCreationLock": "", "PaymentsLockToken": "", "WorkCreationLock": "", "LockToken": "",
            "SalesOwnerPerson": "",
            **{c: "" for c in OPP_SF_COLUMNS},
        })
        occupied_properties.add(prop["PropertyId"])
    return rows


def make_contracts(opportunities, seed=SEED + 3):
    """Create fictional contracts that mirror their opportunity's customer and property references."""
    r = random.Random(seed)
    candidates = [o for o in opportunities if o["Phase"] == "7.契約" and o["Property"]]
    if not candidates:
        raise ValueError("contract generation needs won phase-7 opportunities")
    rows = []
    for i, opp in enumerate(candidates, 1):
        status = CONTRACT_STATUSES[(i - 1) % len(CONTRACT_STATUSES)]
        rows.append({
            "Title": "契約 %s (架空)" % opp["OpportunityId"],
            "ContractId": "CON-%05d" % i,
            "ClientRequestId": "contract-seed-%05d" % i,
            "CustomerId": opp["CustomerId"], "OpportunityId": opp["OpportunityId"], "PropertyId": opp["Property"],
            "ContractDate": (date(2026, 1, 15) + timedelta(days=i * 19)).isoformat(),
            "ContractStatus": status, "TotalAmountIncTax": str((1200 + r.randint(0, 2400)) * 10000),
            "CustomerLookup": opp["CustomerId"], "OpportunityLookup": opp["OpportunityId"],
            "PropertyLookup": opp["Property"],
            "NumberingRecoveryStatus": ["Completed", "Completed", "Pending", "RecoveryRequired"][i % 4],
        })
    return rows


def read_csv_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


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
                "CompletedOn": done.isoformat(), "WorkStatus": DELIVERED, "Amount": amt,
                "AssignedTo": cust["SalesRep"], "Source": r.choice(["システム入力", "過去取込"])})
            last = max(last, done)
        # WorkHistory already has explicit statuses for planned and in-progress
        # work.  Add a small deterministic set for OB customers, who also have
        # completed normal work, so the active-work view is testable.  An
        # incomplete item has no completion date or booked sales amount.
        if status == "OB" and i % 29 == 0:
            wid += 1
            prop = r.choice(my_props)
            k = i // 29
            work_status = (PRE_CONSTRUCTION[(k // 2) % len(PRE_CONSTRUCTION)] if k % 2 == 0
                           else IN_CONSTRUCTION[(k // 2) % len(IN_CONSTRUCTION)])
            start = (TODAY + timedelta(days=14 + i % 31) if work_status in PRE_CONSTRUCTION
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
    # Additive schema columns have no synthetic source values; emit explicit blanks so every
    # generated row has the same shape as the CSV headers and optional fields remain unset.
    customer_extensions = ("PostalCode", "Address", "Phone", "MobilePhone", "CustomerNotes", "ContractedFlag", "ReferredByCustomerId", "CustomerAlert", "Furigana", "SalesforceId", "Email", "BusinessDivision")
    property_extensions = ("EntranceDirection", "TotalFloorAreaTsubo", "ConstructionMethod", "UaValue", "QValue",
                           "AcConversionValue", "SrUnitCount", "InsuranceInfo", "PropertyNotes", "CompletionDate")
    for customer in customers:
        for field in customer_extensions:
            customer.setdefault(field, "")
    for prop in properties:
        for field in property_extensions:
            prop.setdefault(field, "")
    return {"customers": customers, "properties": properties, "work_history": works}


def generate_activity_logs(data):
    """Full-scale ActivityLogs for generate()'s output (kept out of generate() so its pinned digest stays valid)."""
    return make_activities(data["customers"], data["work_history"])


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
                  if w["WorkStatus"] != DELIVERED}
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
    ap.add_argument("--count", type=int, default=None, help="customers (default 1000); with --activity-only: activity rows (default 30)")
    ap.add_argument("--activity-only", action="store_true", help="write only the ActivityLogs sample CSV")
    ap.add_argument("--deals-contracts-only", action="store_true",
                    help="extend sample opportunities and regenerate linked fictional contracts")
    a = ap.parse_args()
    sample = Path(a.sample)
    if a.activity_only:
        # ActivityLogs sample: customers C1001..C1030 that exist in the sample dir; works are linked only when they exist there too
        cust = [c for c in read_csv_rows(sample / "customers.csv") if c["CustomerId"] <= "C1030"]
        cust.sort(key=lambda c: c["CustomerId"])
        rows = make_activities(cust, read_csv_rows(sample / "work_history.csv"), count=a.count or 30)
        write_csv(sample / "activity_logs.csv", HEADERS["activity_logs"], rows)
        print("activity_logs sample:", len(rows))
        return
    if a.deals_contracts_only:
        customers = read_csv_rows(sample / "customers.csv")
        properties = read_csv_rows(sample / "properties.csv")
        # The committed first 18 rows have reciprocal WorkHistory links.  Rebuild
        # only the generated extension so this command is deterministic on rerun.
        existing = [row for row in read_csv_rows(sample / "opportunities.csv")
                    if int(row["OpportunityId"].split("-")[1]) <= LEGACY_OPPORTUNITY_MAX]
        opportunities = make_opportunities(customers, properties, existing, target_count=a.count or 70)
        contracts = make_contracts(opportunities)
        write_csv(sample / "opportunities.csv", HEADERS["opportunities"], opportunities)
        write_csv(sample / "contracts.csv", HEADERS["contracts"], contracts)
        print("opportunities:", len(opportunities), "contracts:", len(contracts))
        return
    data = generate(a.count or 1000)
    for k, rows in data.items():
        if k == "properties":
            rows = [{**r, "BuiltAgeBand": calc_built_age_band(r.get("BuiltYear"))} for r in rows]
        write_csv(Path(a.out) / (k + ".csv"), HEADERS[k], rows)
    activities = generate_activity_logs(data)
    write_csv(Path(a.out) / "activity_logs.csv", HEADERS["activity_logs"], activities)
    s = pick_sample(data)
    for k, rows in s.items():
        if k == "properties":
            rows = [{**r, "BuiltAgeBand": calc_built_age_band(r.get("BuiltYear"))} for r in rows]
        write_csv(sample / (k + ".csv"), HEADERS[k], rows)
    write_csv(sample / "activity_logs.csv", HEADERS["activity_logs"],
              make_activities(s["customers"], s["work_history"], count=min(30, 3 * len(s["customers"]))))
    print({k: len(v) for k, v in data.items()}, "activity_logs:", len(activities), "sample:", {k: len(v) for k, v in s.items()})


if __name__ == "__main__":
    main()
