#!/usr/bin/env python3
"""Salesforce由来CSV → 新3 Lists(CustomersV1/Properties/WorkHistory) の dry-run 変換ツール。

完全オフライン・ファイル出力のみ。ネットワーク接続・SharePoint/M365/Salesforce への書込・認証は一切行わない。
対応表の根拠: docs/migration/LEGACY_FIELD_MAPPING_SF.md（案）。列名・選択肢は provisioning/schema/lists.json を
読み取り専用で参照する（変更しない）。レポートには件数・行番号・ID・コードのみを載せ、顧客名・住所は載せない。
"""

import argparse
import csv
import io
import json
import re
import sys
import unicodedata
from collections import Counter, OrderedDict
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SAMPLES_DIR = ROOT / "tools" / "migration" / "samples"
DEFAULT_SCHEMA = ROOT / "provisioning" / "schema" / "lists.json"

OUT_CUSTOMERS = "new_customers_v1.csv"
OUT_PROPERTIES = "new_properties.csv"
OUT_WORK = "new_work_history.csv"
OUT_REPORT = "migration_report.json"
OUT_PAYMENTS = "new_payments.csv"
OUT_PAYMENTS_UNRESOLVED = "手動確認_PAYMENTS_UNRESOLVED.csv"
UNRESOLVED_COLUMNS = ("row", "code", "field", "sf_opportunity_id", "detail")

REQUIRED_COLUMNS = ("Account.Id", "Account.Name")
# 値の読替え表（PO承認制）の対象: 入力列 → 新列
VALUE_MAP_FIELDS = {
    "Opportunity.StageName": "OpportunityPhase",
    "Contract.Status": "ContractStatus",
    "AfterService_Status__c": "AfterServiceStatus",
}
TYPE_MAP = {"individual": "個人", "personal": "個人", "個人": "個人",
            "corporate": "法人", "business": "法人", "法人": "法人"}

# 自動では確定できない項目（対応表 §6 運用ルール）。レポートに常に明記する。
ALWAYS_MANUAL = [
    "CustomerId: C###採番規則と旧ID保持先が未確定（id_crosswalk を原本として保管し名寄せと同時に確定）",
    "CustomerStatus: 読替え表をPOが承認するまで自動設定しない（空欄）",
    "Properties: 顧客ごとの代表物件を自動生成（物件単位の住所がSFにある場合は要確認）",
    "WorkHistory.WorkClass: 既定『通常』（暫定値）",
    "Opportunity.Amount: 対応列なし（WorkHistory.Amount は流用しない）",
]

PHONE_RE = re.compile(r"0\d{1,4}-\d{1,4}-\d{3,4}|\b0\d{9,10}\b")
POSTCODE_RE = re.compile(r"〒?\d{3}-\d{4}")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
AREA_MIXED_RE = re.compile(r"[都道府県]|\d|丁目|番地")
RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
DATE_RE = re.compile(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[T ].*)?$")


class MigrationError(Exception):
    def __init__(self, code, detail=""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def load_schema(schema_path=DEFAULT_SCHEMA):
    """lists.json を読み取り専用で読み、書込み可能な列だけを返す。"""
    data = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    out = {}
    for lst in data["lists"]:
        fields = {f["internalName"]: f for f in lst["fields"]}
        cols = ["Title"] + [f["internalName"] for f in lst["fields"] if f["type"] != "Calculated"]
        choices = {f["internalName"]: set(f["choices"]) for f in lst["fields"] if f["type"] == "Choice"}
        out[lst["internalName"]] = {"columns": cols, "choices": choices, "fields": fields}
    return out


def decode_bytes(raw):
    for enc in ("utf-8-sig", "cp932"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise MigrationError("INPUT_ENCODING_UNSUPPORTED")


def read_input(path):
    raw = Path(path).read_bytes()
    reader = csv.DictReader(io.StringIO(decode_bytes(raw), newline=""))
    headers = reader.fieldnames or []
    missing = [c for c in REQUIRED_COLUMNS if c not in headers]
    if missing:
        raise MigrationError("INPUT_REQUIRED_COLUMN_MISSING", ",".join(missing))
    rows = [{k: (v or "").strip() for k, v in r.items() if k is not None} for r in reader]
    return headers, rows


def normalize_name(name):
    """名寄せ用の正規化（NFKC・小文字化・法人格と空白の除去）。"""
    n = unicodedata.normalize("NFKC", name or "").lower()
    for token in ("株式会社", "合同会社", "有限会社", "(架空)", " "):
        n = n.replace(token, "")
    return n.strip()


def parse_date(value):
    """日付文字列を YYYY-MM-DD に。空は ("", None)、不正は ("", "INVALID_DATE")。

    暦日検証あり（2026-02-30・4/31・13月などは不正）。時刻・TZ 付き（SF DateTime）は書かれた日付部分を
    そのまま採り、タイムゾーン換算は行わない（UTC 日付のまま。JST 換算が要る項目は手動確認）。
    """
    if not value:
        return "", None
    m = DATE_RE.match(value)
    if m:
        y, mo, d = (int(g) for g in m.groups())
        try:
            return date(y, mo, d).isoformat(), None
        except ValueError:
            pass
    return "", "INVALID_DATE"


def scan_sensitive(rows):
    """電話・メール・郵便番号らしき値を含む行番号（ヘッダ行=1）を返す。値は返さない。"""
    hits = []
    for i, r in enumerate(rows, start=2):
        if any(PHONE_RE.search(v) or POSTCODE_RE.search(v) or EMAIL_RE.search(v) for v in r.values() if v):
            hits.append(i)
    return hits


def validate_value_map(value_map, schema):
    """読替え表の変換先が既存選択肢に含まれることを検査（新選択肢の追加は別PR）。"""
    for src_col, mapping in value_map.items():
        if src_col not in VALUE_MAP_FIELDS:
            raise MigrationError("VALUE_MAP_UNKNOWN_FIELD", src_col)
        dest = VALUE_MAP_FIELDS[src_col]
        allowed = schema["WorkHistory"]["choices"][dest]
        for tv in mapping.values():
            if tv not in allowed:
                raise MigrationError("VALUE_MAP_TARGET_NOT_IN_CHOICES", dest)


def convert(rows, schema, value_map=None, run_id="SF-DRYRUN-001"):
    """行リスト→(出力3リスト, report辞書)。副作用なし。"""
    if not RUN_ID_RE.match(run_id):
        raise MigrationError("RUN_ID_INVALID")
    value_map = value_map or {}
    validate_value_map(value_map, schema)

    issues = []

    def issue(row, code, field="", kind="manual_reconcile", ref=""):
        issues.append(OrderedDict(row=row, code=code, field=field, kind=kind, ref=ref))

    accounts = OrderedDict()   # SF Account.Id -> dict
    works = []
    seen_rows = set()
    seen_opps = {}
    counts = Counter()

    for i, r in enumerate(rows, start=2):
        counts["input_rows"] += 1
        key = tuple(sorted(r.items()))
        if key in seen_rows:
            issue(i, "DUPLICATE_ROW", kind="warning")
            counts["skipped_duplicate_rows"] += 1
            continue
        seen_rows.add(key)

        aid, name = r.get("Account.Id", ""), r.get("Account.Name", "")
        if not aid:
            issue(i, "ROW_MISSING_ACCOUNT_ID", "Account.Id", "error")
            counts["rejected_rows"] += 1
            continue
        if not name:
            issue(i, "ROW_MISSING_ACCOUNT_NAME", "Account.Name", "error", aid)
            counts["rejected_rows"] += 1
            continue

        acc = accounts.get(aid)
        if acc is None:
            acc = accounts[aid] = {"name": name, "rows": [], "first_row": i}
        elif acc["name"] != name:
            issue(i, "ACCOUNT_ID_NAME_CONFLICT", "Account.Name", ref=aid)
        acc["rows"].append((i, r))

        opp_id, cno = r.get("Opportunity.Id", ""), r.get("Contract.ContractNumber", "")
        if opp_id or cno:
            if opp_id:
                if opp_id in seen_opps:
                    issue(i, "DUPLICATE_OPPORTUNITY_ID", "Opportunity.Id", ref=opp_id)
                    counts["skipped_duplicate_opportunities"] += 1
                    continue
                seen_opps[opp_id] = i
            works.append((i, aid, r))

    # --- 顧客・物件 ---
    customers, properties, crosswalk_c = [], [], OrderedDict()
    norm_groups = {}
    for n, (aid, acc) in enumerate(accounts.items(), start=1):
        acc["cid"] = f"C{n:03d}"
        crosswalk_c[aid] = acc["cid"]
        norm_groups.setdefault(normalize_name(acc["name"]), []).append(aid)

    prop_by_acc = {}
    for aid, acc in accounts.items():
        first_i, first = acc["rows"][0]
        cid = acc["cid"]
        ctype_raw = first.get("Account.Type", "")
        ctype = TYPE_MAP.get(ctype_raw.lower(), "") if ctype_raw else ""
        if not ctype:
            issue(first_i, "CUSTOMER_TYPE_UNRESOLVED", "CustomerType", ref=aid)
        reg, err = parse_date(first.get("Account.CreatedDate", ""))
        if err:
            issue(first_i, err, "RegisteredOn", "warning", aid)
        area = first.get("Account.BillingCity", "")
        if area and AREA_MIXED_RE.search(area):
            issue(first_i, "AREA_MIXED_ADDRESS", "Area", ref=aid)
        if not first.get("Account.Owner", ""):
            issue(first_i, "SALES_REP_MISSING", "SalesRep", ref=aid)

        # 最新活動（日付が最大の行。同日は後の行）
        last_on, last_note = "", ""
        for ri, rr in acc["rows"]:
            d, e = parse_date(rr.get("LastActivityDate", ""))
            if e:
                issue(ri, e, "LastContactOn", "warning", aid)
            if d and d >= last_on:
                last_on, last_note = d, rr.get("LastActivitySubject", "")

        dedup = "通常"
        if len(norm_groups[normalize_name(acc["name"])]) > 1:
            dedup = "重複候補"
            issue(acc["first_row"], "DUPLICATE_NAME_CANDIDATE", "DedupState", ref=aid)

        customers.append(OrderedDict([
            ("Title", acc["name"]), ("CustomerId", cid), ("CustomerType", ctype),
            ("CustomerStatus", ""), ("SalesRep", first.get("Account.Owner", "")), ("Area", area),
            ("RegisteredOn", reg), ("LastContactOn", last_on), ("NameNormalized", normalize_name(acc["name"])),
            ("DedupState", dedup), ("MergedIntoId", ""), ("RunId", run_id), ("LastContactNote", last_note),
            ("ImportVersion", ""), ("PostalCode", ""), ("Address", ""), ("Phone", ""), ("MobilePhone", ""),
            ("CustomerNotes", ""), ("ContractedFlag", ""), ("ReferredByCustomerId", ""), ("CustomerAlert", ""), ("Furigana", ""),
            ("SalesforceId", ""), ("Email", ""), ("BusinessDivision", ""),
        ]))

        if area:
            pid = f"B{len(properties) + 1:04d}"
            prop_by_acc[aid] = pid
            properties.append(OrderedDict([
                ("Title", f"{acc['name']} 物件1"), ("PropertyId", pid), ("Customer", cid),
                ("CustomerCode", cid), ("City", area), ("BuildingType", ""), ("BuiltYear", ""), ("RunId", run_id),
                ("BuiltAgeBand", ""),  # BuiltYear 未設定のため空欄（推測で埋めない）
                ("PostalCode", ""), ("StreetAddress", ""), ("AddressNormalized", ""), ("BuildingName", ""),
                ("EntranceDirection", ""), ("TotalFloorAreaTsubo", ""), ("ConstructionMethod", ""),
                ("UaValue", ""), ("QValue", ""), ("AcConversionValue", ""), ("SrUnitCount", ""),
                ("InsuranceInfo", ""), ("PropertyNotes", ""), ("CompletionDate", ""),
            ]))
        else:
            issue(first_i, "PROPERTY_CITY_MISSING", "City", ref=aid)

    # --- 工事履歴 ---
    work_rows, crosswalk_w = [], OrderedDict()
    for n, (i, aid, r) in enumerate(works, start=1):
        wid = f"W{n:05d}"
        ref = r.get("Opportunity.Id") or r.get("Contract.ContractNumber")
        crosswalk_w[ref] = wid
        cid = accounts[aid]["cid"]
        pid = prop_by_acc.get(aid, "")

        mapped = {}
        for src, dest in VALUE_MAP_FIELDS.items():
            raw = r.get(src, "")
            tv = value_map.get(src, {}).get(raw) if raw else None
            if raw and tv is None:
                issue(i, "VALUE_UNMAPPED" if src in value_map else "VALUE_MAP_NOT_APPROVED", dest, ref=ref)
            mapped[dest] = tv or ""

        dates = {}
        for src, dest in (("Opportunity.CloseDate", "OpportunityExpectedCloseOn"),
                          ("Contract.CustomerSignedDate", "ContractSignedOn"),
                          ("AfterService_Completed__c", "AfterCompletedOn"),
                          ("OrderDate__c", "SalesRecordedOn")):
            d, err = parse_date(r.get(src, ""))
            if err:
                issue(i, err, dest, "warning", ref)
            dates[dest] = d
        if not dates["ContractSignedOn"] and r.get("Contract.ContractEndDate"):
            issue(i, "SIGNED_ON_MEANING_MISMATCH", "ContractSignedOn", ref=ref)
        if dates["OpportunityExpectedCloseOn"] and mapped["OpportunityPhase"] == "7.契約":
            issue(i, "CLOSE_DATE_MAY_BE_ACTUAL", "OpportunityExpectedCloseOn", ref=ref)
        if r.get("Opportunity.Name"):
            issue(i, "WORK_TITLE_FROM_OPPORTUNITY", "Title", ref=ref)
        if not pid:
            issue(i, "WORK_WITHOUT_PROPERTY", "Property", "warning", ref)
        for src, dest in (("Planner__c", "PlannerName"), ("Designer__c", "DesignerName")):
            if r.get(src):
                issue(i, "UNVERIFIED_CUSTOM_FIELD", dest, ref=ref)

        # WorkStatus は必須列: 既定『図面確定』(最初のフェーズ)。契約が『完了』に読み替えられた場合のみ『引き渡し』
        status = "引き渡し" if mapped["ContractStatus"] == "完了" else "図面確定"
        work_rows.append(OrderedDict([
            ("Title", r.get("Opportunity.Name") or r.get("Contract.ContractNumber")),
            ("WorkId", wid), ("Customer", cid), ("CustomerCode", cid),
            ("Property", pid), ("PropertyCode", pid), ("ContractCode", r.get("Contract.ContractNumber", "")),
            ("WorkClass", "通常"), ("WorkType", ""), ("StartDate", ""), ("CompletedOn", ""),
            ("WorkStatus", status), ("Amount", ""), ("AssignedTo", ""), ("Source", "過去取込"),
            ("SalesRecordedOn", dates["SalesRecordedOn"]), ("RunId", run_id),
            ("OpportunityPhase", mapped["OpportunityPhase"]),
            ("OpportunityExpectedCloseOn", dates["OpportunityExpectedCloseOn"]),
            ("ContractStatus", mapped["ContractStatus"]), ("ContractSignedOn", dates["ContractSignedOn"]),
            ("PlannerName", r.get("Planner__c", "")), ("DesignerName", r.get("Designer__c", "")),
            ("AfterServiceStatus", mapped["AfterServiceStatus"]), ("AfterCompletedOn", dates["AfterCompletedOn"]),
            ("Opportunity", ""), ("OpportunityCode", ""),  # 過去取込は元商談Lookupなし（商談→工事遷移フロー専用列）
            ("AssignedToPerson", ""), ("PlannerPerson", ""), ("DesignerPerson", ""),
        ]))

    outputs = {"CustomersV1": customers, "Properties": properties, "WorkHistory": work_rows}
    # 出力列が schema と一致することを保証（schema 側の列増減を検知）
    for lname, lrows in outputs.items():
        for row in lrows:
            writable_columns = [col for col in schema[lname]["columns"]
                                if col == "Title" or schema[lname]["fields"][col]["type"] != "Calculated"]
            if list(row.keys()) != writable_columns:
                raise MigrationError("OUTPUT_COLUMNS_MISMATCH", lname)

    counts["customers"], counts["properties"], counts["work_history"] = len(customers), len(properties), len(work_rows)
    manual = [x for x in issues if x["kind"] == "manual_reconcile"]
    report = OrderedDict([
        ("tool", "sf_to_crm"), ("mode", "dry-run"), ("network_access", False), ("run_id", run_id),
        ("value_map_provided", bool(value_map)),
        ("counts", OrderedDict(sorted(counts.items()))),
        ("manual_reconcile_required", True),  # CustomerId/CustomerStatus は常に手動突合（always_manual）
        ("always_manual", ALWAYS_MANUAL),
        ("manual_reconcile_issue_count", len(manual)),
        ("issue_counts", OrderedDict(sorted(Counter(x["code"] for x in issues).items()))),
        ("issues", issues),
        ("id_crosswalk", OrderedDict([("customers", crosswalk_c), ("works", crosswalk_w)])),
    ])
    return outputs, report


# --- Payments（入金管理）列写像の試作（設計: docs/migration/sf_payments_mapping_design.md）---
# SF 側の入金実体は未確認のため、入力列は SF 商談の仮置き（Opportunity.Amount 等）。--payments 指定時のみ動く。
# 入金事実は商談ステージ（Closed Won 等）から推定しない。明示の入金項目（Payment_Received_Date__c と
# Amount_Received__c の両方）がある場合のみ 入金済/一部入金 とし ReceivedAmount を設定する。
PAYMENT_STATUS_RECEIVED = ("入金済", "一部入金")
PAYMENT_ID_RE = re.compile(r"^PAY-[0-9]{4,}$")


def _payment_amount(value):
    """金額文字列→Decimal（float を介さない）。空・非数・0以下は None（推測で補わない）。"""
    v = unicodedata.normalize("NFKC", value or "").replace(",", "").replace("¥", "").replace("円", "").strip()
    if not re.fullmatch(r"\d+(\.\d+)?", v):
        return None
    n = Decimal(v)
    return n if n > 0 else None


def _money_str(d):
    return format(d, "f") if isinstance(d, Decimal) else d


def convert_payments(rows, schema, id_crosswalk, payment_map=None, run_id="SF-DRYRUN-001"):
    """行リスト→(Payments 行, 手動確認キュー行)。副作用なし・冪等。

    id_crosswalk は convert() の report["id_crosswalk"]。payment_map は PO 承認済みの
    {"status": {SF値: PaymentStatus}, "type": {SF値: PaymentType}, "method": {SF値: PaymentMethod}}。
    状態が読み替えられない行は出力せず手動確認へ回す。PaymentId は SF 商談ID 昇順で採番（入力順に依存しない）。
    読替え表が 入金済/一部入金 を返しても、明示の入金項目が無ければ 請求中 に留め ReceivedAmount は空にする。
    """
    if not RUN_ID_RE.match(run_id):
        raise MigrationError("RUN_ID_INVALID")
    payment_map = payment_map or {}
    for key, dest in (("status", "PaymentStatus"), ("type", "PaymentType"), ("method", "PaymentMethod")):
        for tv in (payment_map.get(key) or {}).values():
            if tv not in schema["Payments"]["choices"][dest]:
                raise MigrationError("PAYMENT_MAP_TARGET_NOT_IN_CHOICES", dest)
    works, customers = id_crosswalk["works"], id_crosswalk["customers"]

    unresolved = []

    def queue(i, code, field, opp, detail=""):
        unresolved.append(OrderedDict(row=i, code=code, field=field, sf_opportunity_id=opp, detail=detail))

    picked = {}
    for i, r in enumerate(rows, start=2):
        opp = r.get("Opportunity.Id", "")
        if not opp:
            continue  # 商談を持たない行は入金候補外
        if opp in picked:
            if picked[opp][1] != r:
                queue(i, "DUPLICATE_OPPORTUNITY_ID", "Opportunity.Id", opp)
            continue
        picked[opp] = (i, r)

    out = []
    for n, opp in enumerate(sorted(picked), start=1):
        i, r = picked[opp]
        wid, cid = works.get(opp), customers.get(r.get("Account.Id", ""))
        if not wid or not cid:
            queue(i, "LOOKUP_UNRESOLVED", "WorkId" if not wid else "CustomerId", opp)
            continue
        amount = _payment_amount(r.get("Opportunity.Amount"))
        if amount is None:
            queue(i, "AMOUNT_INVALID", "Amount", opp)
            continue
        status = (payment_map.get("status") or {}).get(r.get("Opportunity.StageName", ""))
        if not status:
            queue(i, "STATUS_UNMAPPED", "PaymentStatus", opp, "読替え表未承認または未登録")
            continue
        due, due_err = parse_date(r.get("Opportunity.CloseDate", ""))
        recv, recv_err = parse_date(r.get("Payment_Received_Date__c", ""))
        for fld, err in (("DueDate", due_err), ("ReceivedDate", recv_err)):
            if err:
                queue(i, err, fld, opp)
        recv_amount = _payment_amount(r.get("Amount_Received__c"))
        if r.get("Amount_Received__c") and recv_amount is None:
            queue(i, "AMOUNT_INVALID", "ReceivedAmount", opp)

        received_amount = ""
        if status in PAYMENT_STATUS_RECEIVED:
            if recv and recv_amount is not None and recv_amount <= amount:
                # 明示の入金事実のみ採用。入金額と請求額の大小で状態を確定する
                received_amount = recv_amount
                actual = "入金済" if recv_amount == amount else "一部入金"
                if actual != status:
                    queue(i, "RECEIVED_STATUS_AMOUNT_MISMATCH", "PaymentStatus", opp, f"{status}→{actual}")
                    status = actual
            else:
                # 商談ステージだけでは入金事実にならない（入金額が請求額超過も事実不明）。請求中へ戻し ReceivedAmount は空
                code = "RECEIVED_AMOUNT_EXCEEDS_AMOUNT" if recv_amount and recv_amount > amount \
                    else "RECEIVED_EVIDENCE_MISSING"
                queue(i, code, "PaymentStatus", opp, f"{status}→請求中")
                status = "請求中"
                recv = ""
        elif recv or recv_amount is not None:
            queue(i, "RECEIVED_DATE_STATUS_MISMATCH", "ReceivedDate", opp, status)
            recv = ""
        ptype = (payment_map.get("type") or {}).get(r.get("Opportunity.Type", ""))
        if not ptype:
            queue(i, "PAYMENT_TYPE_UNRESOLVED", "PaymentType", opp, "その他で仮置き")
            ptype = "その他"
        method = (payment_map.get("method") or {}).get(r.get("Payment_Method__c", ""), "")
        if r.get("Payment_Method__c") and not method:
            queue(i, "METHOD_UNMAPPED", "PaymentMethod", opp)
        out.append(OrderedDict([
            ("Title", f"PAY-{n:04d}"), ("PaymentId", f"PAY-{n:04d}"), ("WorkId", wid), ("CustomerId", cid),
            ("WorkCode", wid), ("CustomerCode", cid), ("Opportunity", ""), ("OpportunityCode", ""),
            ("PaymentType", ptype), ("PaymentStatus", status),
            ("InvoiceDate", ""), ("DueDate", due), ("ReceivedDate", recv), ("Amount", amount),
            ("Source", "過去取込"),
            ("ReceivedAmount", received_amount), ("PaymentMethod", method), ("BankAccount", ""),
            ("Memo", f"SF:{opp}"),  # SF 商談ID の追跡用。Description は個人情報混入の恐れがあり転記しない
            ("RunId", run_id), ("GenerationId", ""),  # Imported rows are not owned by an OPP2PAY generation
        ]))
    return out, unresolved


def validate_payments(payments, schema):
    """出力前の検証。1件でも違反があれば MigrationError（呼び出し側は何も書き出さない）。"""
    cols, choices = schema["Payments"]["columns"], schema["Payments"]["choices"]
    errors, seen = [], set()
    for k, p in enumerate(payments, start=1):
        if list(p.keys()) != cols:
            raise MigrationError("OUTPUT_COLUMNS_MISMATCH", "Payments")
        pid = p["PaymentId"]
        if not PAYMENT_ID_RE.match(pid) or pid in seen:
            errors.append(f"{k}:PaymentId")
        seen.add(pid)
        for col in ("PaymentType", "PaymentStatus", "PaymentMethod"):
            if p[col] and p[col] not in choices[col]:
                errors.append(f"{k}:{col}")
        amt, rcv = p["Amount"], p["ReceivedAmount"]
        if not isinstance(amt, Decimal) or amt <= 0:
            errors.append(f"{k}:Amount")
        if rcv != "" and (not isinstance(rcv, Decimal) or rcv <= 0 or (isinstance(amt, Decimal) and rcv > amt)):
            errors.append(f"{k}:ReceivedAmount")
        if p["PaymentStatus"] in PAYMENT_STATUS_RECEIVED and (rcv == "" or not p["ReceivedDate"]):
            errors.append(f"{k}:ReceivedEvidence")
        if p["PaymentStatus"] not in PAYMENT_STATUS_RECEIVED and (rcv != "" or p["ReceivedDate"]):
            errors.append(f"{k}:ReceivedWithoutStatus")
        for col in ("DueDate", "ReceivedDate", "InvoiceDate"):
            if p[col] and parse_date(p[col])[1]:
                errors.append(f"{k}:{col}")
    if errors:
        raise MigrationError("PAYMENTS_VALIDATION_FAILED", ",".join(errors[:20]))


def write_csv(path, columns, rows):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=columns, lineterminator="\n")
        w.writeheader()
        w.writerows({k: _money_str(v) for k, v in r.items()} for r in rows)


def write_outputs(out_dir, outputs, report, schema, overwrite=False, payments=None):
    """全出力をまとめて書く。payments=(行, 未解決) を渡すと Payments も同時に書く（先に存在確認のみ）。"""
    out_dir = Path(out_dir)
    names = [OUT_CUSTOMERS, OUT_PROPERTIES, OUT_WORK, OUT_REPORT]
    if payments is not None:
        names += [OUT_PAYMENTS, OUT_PAYMENTS_UNRESOLVED]
    exists = [n for n in names if (out_dir / n).exists()]
    if exists and not overwrite:
        raise MigrationError("OUTPUT_EXISTS", ",".join(exists))
    out_dir.mkdir(parents=True, exist_ok=True)
    write_csv(out_dir / OUT_CUSTOMERS, schema["CustomersV1"]["columns"], outputs["CustomersV1"])
    write_csv(out_dir / OUT_PROPERTIES, schema["Properties"]["columns"], outputs["Properties"])
    work_columns = [col for col in schema["WorkHistory"]["columns"]
                    if col == "Title" or schema["WorkHistory"]["fields"][col]["type"] != "Calculated"]
    write_csv(out_dir / OUT_WORK, work_columns, outputs["WorkHistory"])
    (out_dir / OUT_REPORT).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                      encoding="utf-8", newline="\n")
    if payments is not None:
        write_csv(out_dir / OUT_PAYMENTS, schema["Payments"]["columns"], payments[0])
        write_csv(out_dir / OUT_PAYMENTS_UNRESOLVED, UNRESOLVED_COLUMNS, payments[1])


def is_under(path, parent):
    try:
        Path(path).resolve().relative_to(Path(parent).resolve())
        return True
    except ValueError:
        return False


def main(argv=None):
    p = argparse.ArgumentParser(description="SF由来CSV→新3 Lists dry-run変換（ファイル出力のみ・実通信なし）")
    p.add_argument("--input", required=True, help="SF由来CSV（架空データのみ）")
    p.add_argument("--out-dir", required=True, help="出力ディレクトリ（ローカル）")
    p.add_argument("--value-map", help="PO承認済みの読替え表JSON（省略時は値を空欄にし手動突合へ）")
    p.add_argument("--payments", action="store_true", help="Payments(入金管理)の試作出力も行う（既定は無効）")
    p.add_argument("--payments-map", help="PO承認済みの入金読替え表JSON（status/type/method。省略時は状態未解決で全件手動確認）")
    p.add_argument("--run-id", default="SF-DRYRUN-001")
    p.add_argument("--schema", default=str(DEFAULT_SCHEMA))
    p.add_argument("--overwrite", action="store_true", help="既存の出力を上書き")
    p.add_argument("--check-only", action="store_true", help="変換と検証のみ行い、何も書き出さない（dry-run）")
    p.add_argument("--i-confirm-synthetic", action="store_true",
                   help="samples 配下以外の入力を使う場合に必須（架空データであることの確認）")
    args = p.parse_args(argv)

    try:
        if not is_under(args.input, SAMPLES_DIR) and not args.i_confirm_synthetic:
            raise MigrationError("SYNTHETIC_CONFIRMATION_REQUIRED", "--i-confirm-synthetic")
        schema = load_schema(args.schema)
        _, rows = read_input(args.input)
        hits = scan_sensitive(rows)
        if hits:
            raise MigrationError("POSSIBLE_PERSONAL_DATA", "rows=" + ",".join(map(str, hits[:20])))
        value_map = json.loads(Path(args.value_map).read_text(encoding="utf-8")) if args.value_map else None
        outputs, report = convert(rows, schema, value_map, args.run_id)
        pay = None
        if args.payments:
            pmap = json.loads(Path(args.payments_map).read_text(encoding="utf-8")) if args.payments_map else None
            pay = convert_payments(rows, schema, report["id_crosswalk"], pmap, args.run_id)
            validate_payments(pay[0], schema)  # 検証 FAIL なら例外。既存3テーブルも含め何も書かない
        if args.check_only:
            print("check-only: 検証OK・出力なし" + (f" payments={len(pay[0])} unresolved={len(pay[1])}" if pay else ""))
        else:
            write_outputs(args.out_dir, outputs, report, schema, args.overwrite, pay)
            if pay:
                print(f"payments dry-run: payments={len(pay[0])} unresolved={len(pay[1])}")
    except MigrationError as e:
        print(f"ERROR {e}", file=sys.stderr)
        return 3 if e.code == "POSSIBLE_PERSONAL_DATA" else 2
    except (OSError, ValueError, KeyError) as e:
        print(f"ERROR {type(e).__name__}", file=sys.stderr)
        return 2

    c = report["counts"]
    print(f"dry-run OK: customers={c['customers']} properties={c['properties']} work_history={c['work_history']} "
          f"issues={len(report['issues'])} manual_reconcile={report['manual_reconcile_issue_count']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
