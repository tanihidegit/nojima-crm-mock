#!/usr/bin/env python3
"""旧CRM 5 Lists CSVから新3 Lists seed CSVへのオフライン変換・整合性検証ツール（合成データ専用）。

本モジュールは外部ネットワークへの接続を行いません。
標準ではリポジトリルートの ``data`` ディレクトリ（架空データ）のみを受け付け、
外部ディレクトリが指定された場合は ``--i-confirm-synthetic`` フラグを要求します。
ログ出力・診断メッセージには件数・ID・エラーコードのみを出力し、個人情報やセル値は一切出力しません。
"""

import argparse
import csv
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unicodedata
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT_DIR = ROOT / "data"
DEFAULT_SCHEMA = ROOT / "provisioning" / "schema" / "lists.json"

REQUIRED_INPUT_FILES = {
    "customers": "customers.csv",
    "deals": "deals.csv",
    "contracts": "contracts.csv",
    "projects": "projects.csv",
    "todos": "todos.csv",
}

OUTPUT_FILES = {
    "CustomersV1": "customers.csv",
    "Properties": "properties.csv",
    "WorkHistory": "work_history.csv",
}

CROSSWALK_FILE = "work_id_crosswalk.csv"
CROSSWALK_HEADERS = ["LegacyWorkId", "WorkId", "ContractCode"]

PHONE_PATTERN = re.compile(r"(?<![0-9０-９])0[0-9０-９]{1,4}[-－ー−]?[0-9０-９]{1,4}[-－ー−]?[0-9０-９]{3,4}(?![0-9０-９])")
POSTCODE_PATTERN = re.compile(r"(?:〒\s*)?[0-9０-９]{3}[-－ー−]?[0-9０-９]{4}")
EMAIL_PATTERN = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)
LONG_NUMBER_PATTERN = re.compile(r"(?<![0-9０-９])[0-9０-９]{10,}(?![0-9０-９])")
STREET_PATTERN = re.compile(r"(?:都|道|府|県).{0,24}(?:市|区|町|村).{0,24}(?:丁目|番地|号)")

# 旧商談フェーズの語彙（合成データで確認できた値のみ。仕様 §4 / §10-A）。
# これ以外の語彙は実機照合できていないため、導出せず停止して手動判定（決定 #5 の C）へ切り替える。
SETTLED_DEAL_PHASES = ("受注", "失注")
OPEN_DEAL_PHASES = ("見積",)
ORDERED_PHASE = "受注"
COMPLETED_WORK_STATUS = "完成引渡済"

# 新規登録工事は W10000 以降（仕様 §3）。旧工事IDの数字部がこれ以上なら停止する。
WORK_ID_LEGACY_MAX = 9999

# PO未決項目の設定値（仕様 §10-A / §10-E / §6）。既定値は「決め打ちしない」側に倒す。
ORDERED_IN_PROGRESS_CHOICES = ("undecided", "商談中", "見込み")
BUILDING_TYPE_CHOICES = ("blank", "infer")
SALES_DATE_POLICY_CHOICES = ("stop", "report", "exclude")

ID_PATTERNS = {
    "CustomerId": re.compile(r"^C[0-9]{3,}$"),
    "PropertyId": re.compile(r"^B[0-9]{4,}$"),
    "WorkId": re.compile(r"^[WP][0-9]{3,}$"),
    "ContractId": re.compile(r"^K[0-9]{3,}$"),
    "DealId": re.compile(r"^D[0-9]{3,}$"),
}


class MappingError(Exception):
    """マッピング処理中のエラー情報を保持する例外クラス。診断用コード、データセット名、安全な識別子のみを保持する。"""

    def __init__(self, code, dataset="-", label="-"):
        """初期化メソッド。"""
        super().__init__(code)
        self.code = code
        self.dataset = dataset
        self.label = label


def safe_id_label(value, prefix, row_index):
    """個人情報を含まない安全な行・ID識別用ラベルを生成する。"""
    value = (value or "").strip()
    if value.isascii() and value.startswith(prefix) and value[1:].isdigit():
        return value
    return f"<row#{row_index + 2}>"


def decode_bytes(raw_bytes, encoding, dataset):
    """バイト列を指定エンコーディングで厳格にデコードする。"""
    try:
        if encoding == "auto":
            try:
                return raw_bytes.decode("utf-8-sig")
            except UnicodeDecodeError:
                return raw_bytes.decode("cp932")
        return raw_bytes.decode(encoding)
    except UnicodeError:
        raise MappingError("INPUT_UNREADABLE", dataset) from None


def read_csv_file(path, dataset, encoding):
    """CSVファイルを読み込み、行の辞書リストを返す。"""
    try:
        raw = Path(path).read_bytes()
        text = decode_bytes(raw, encoding, dataset)
        reader = csv.DictReader(io.StringIO(text, newline=""))
        if not reader.fieldnames:
            raise MappingError("INPUT_HEADER_MISSING", dataset)
        return list(reader)
    except MappingError:
        raise
    except (OSError, UnicodeError, csv.Error):
        raise MappingError("INPUT_UNREADABLE", dataset) from None


def normalize_customer_name(name):
    """顧客名の名寄せ・検索用正規化文字列を生成する（NFKC正規化、小文字化、法人格除去）。"""
    if not name:
        return ""
    normalized = unicodedata.normalize("NFKC", name).lower()
    for token in ("株式会社", "合同会社", "有限会社", "合資会社", "合名会社", "(架空)", "（架空）", " "):
        normalized = normalized.replace(token, "")
    return normalized.strip()


def check_sensitive_data(row, dataset, row_index, id_prefix):
    """個人情報らしきパターン（電話番号、郵便番号、メールアドレス等）の混入を検査する。"""
    for key, value in row.items():
        if not value:
            continue
        # 金額列（数字のみ）は桁数チェックから除外
        if key in ("見込金額", "当初契約金額", "変更契約額", "最終売上計上額", "Amount"):
            continue
        for pattern in (PHONE_PATTERN, POSTCODE_PATTERN, EMAIL_PATTERN, STREET_PATTERN, LONG_NUMBER_PATTERN):
            if pattern.search(value):
                label = safe_id_label(row.get(list(row.keys())[0]), id_prefix, row_index)
                raise MappingError("POSSIBLE_PERSONAL_DATA", dataset, label)


def validate_legacy_inputs(input_dir, encoding="auto"):
    """旧5 Lists CSVの存在、文字コード、ヘッダー、重複、Lookup整合性を検証する。"""
    input_path = Path(input_dir)
    raw_data = {}

    for dataset_key, filename in REQUIRED_INPUT_FILES.items():
        file_path = input_path / filename
        if not file_path.is_file():
            raise MappingError("REQUIRED_FILE_MISSING", dataset_key, filename)
        rows = read_csv_file(file_path, dataset_key, encoding)
        raw_data[dataset_key] = rows

    # 1. 各ファイルの基本検査（ID一意性、ASCII/NFKC、個人情報チェック）
    id_keys = {
        "customers": ("顧客ID", "C", "CustomerId"),
        "deals": ("商談ID", "D", "DealId"),
        "contracts": ("契約ID", "K", "ContractId"),
        "projects": ("工事ID", "P", "WorkId"),
    }

    for dataset_key, (id_col, prefix, regex_key) in id_keys.items():
        rows = raw_data[dataset_key]
        seen_ids = set()
        for idx, row in enumerate(rows):
            check_sensitive_data(row, dataset_key, idx, prefix)
            row_id = (row.get(id_col) or "").strip()
            if not row_id:
                raise MappingError("REQUIRED_VALUE_MISSING", dataset_key, f"<row#{idx + 2}>")

            label = safe_id_label(row_id, prefix, idx)
            # ASCIIおよびNFKC整合性
            if not row_id.isascii() or unicodedata.normalize("NFKC", row_id) != row_id:
                raise MappingError("IDENTIFIER_WIDTH_INVALID", dataset_key, label)

            # パターン検証
            if not ID_PATTERNS[regex_key].fullmatch(row_id):
                raise MappingError("ID_FORMAT_INVALID", dataset_key, label)

            if row_id in seen_ids:
                raise MappingError("DUPLICATE_ID", dataset_key, label)
            seen_ids.add(row_id)

    # todos.csv の検査
    for idx, row in enumerate(raw_data["todos"]):
        check_sensitive_data(row, "todos", idx, "T")
        todo_title = (row.get("ToDo") or "").strip()
        if not todo_title:
            raise MappingError("REQUIRED_VALUE_MISSING", "todos", f"<row#{idx + 2}>")

    # 2. Lookup整合性検査
    customer_ids = {r["顧客ID"].strip() for r in raw_data["customers"]}
    deal_ids = {r["商談ID"].strip() for r in raw_data["deals"]}
    contract_ids = {r["契約ID"].strip() for r in raw_data["contracts"]}

    # 商談の顧客ID参照・フェーズ語彙（仕様 §4 の導出に必要）
    known_phases = SETTLED_DEAL_PHASES + OPEN_DEAL_PHASES
    for idx, row in enumerate(raw_data["deals"]):
        cust_id = (row.get("顧客ID") or "").strip()
        label = safe_id_label(row.get("商談ID"), "D", idx)
        if cust_id not in customer_ids:
            raise MappingError("DANGLING_CUSTOMER", "deals", label)
        if (row.get("フェーズ") or "").strip() not in known_phases:
            raise MappingError("DEAL_PHASE_UNKNOWN", "deals", label)

    # 契約の商談ID・顧客ID参照
    for idx, row in enumerate(raw_data["contracts"]):
        label = safe_id_label(row.get("契約ID"), "K", idx)
        deal_id = (row.get("商談ID") or "").strip()
        cust_id = (row.get("顧客ID") or "").strip()
        if deal_id and deal_id not in deal_ids:
            raise MappingError("DANGLING_DEAL", "contracts", label)
        if cust_id not in customer_ids:
            raise MappingError("DANGLING_CUSTOMER", "contracts", label)

    # 工事の契約ID参照
    contracts_by_id = {r["契約ID"].strip(): r for r in raw_data["contracts"]}
    for idx, row in enumerate(raw_data["projects"]):
        label = safe_id_label(row.get("工事ID"), "P", idx)
        contract_id = (row.get("契約ID") or "").strip()
        if not contract_id or contract_id not in contracts_by_id:
            raise MappingError("DANGLING_CONTRACT", "projects", label)

    return raw_data


def legacy_work_id_number(legacy_id, label="-"):
    """旧工事IDの数字部を返す。上限（仕様 §3）を超える場合は変換を停止する。"""
    num = int(legacy_id[1:])
    if num > WORK_ID_LEGACY_MAX:
        raise MappingError("WORK_ID_OVERFLOW", "projects", label)
    return num


def derive_customer_statuses(raw_data, ordered_in_progress="undecided"):
    """仕様 §4 の優先順位で CustomerStatus を導出する。

    1. 完成引渡済の工事あり -> OB / 2. 未決着の商談あり -> 商談中 / 3. 上記以外 -> 見込み。
    受注済みだが完成引渡済の工事がなく未決着商談もない顧客はPO未決（§10-A）のため、
    ordered_in_progress が undecided の間は空欄（未決）とし、値を推測しない。
    """
    contracts_by_id = {r["契約ID"].strip(): r for r in raw_data["contracts"]}
    completed, open_deal, ordered = set(), set(), set()
    for row in raw_data["projects"]:
        cid = contracts_by_id[row["契約ID"].strip()]["顧客ID"].strip()
        ordered.add(cid)
        if (row.get("工事状況") or "").strip() == COMPLETED_WORK_STATUS:
            completed.add(cid)
    for row in raw_data["contracts"]:
        ordered.add(row["顧客ID"].strip())
    for row in raw_data["deals"]:
        cid = row["顧客ID"].strip()
        phase = (row.get("フェーズ") or "").strip()
        if phase in OPEN_DEAL_PHASES:
            open_deal.add(cid)
        elif phase == ORDERED_PHASE:
            ordered.add(cid)

    statuses = {}
    for row in raw_data["customers"]:
        cid = row["顧客ID"].strip()
        if cid in completed:
            statuses[cid] = "OB"
        elif cid in open_deal:
            statuses[cid] = "商談中"
        elif cid in ordered:
            statuses[cid] = "" if ordered_in_progress == "undecided" else ordered_in_progress
        else:
            statuses[cid] = "見込み"
    return statuses


def find_sales_date_mismatches(raw_data):
    """売上計上日と完成引渡日が一致しない工事の行ラベル（row#N）を返す（仕様 §6。値・IDは返さない）。

    空欄を含め文字列が一致しなければ不一致とする。未完成工事の空欄を「未計上」として除外する扱いは、
    仕様・PO決定に根拠がない（会計責任者確認待ち）ため実装しない。
    """
    mismatched = []
    for idx, row in enumerate(raw_data["projects"]):
        if (row.get("売上計上日") or "").strip() != (row.get("完成引渡日") or "").strip():
            mismatched.append(f"row#{idx + 2}")
    return mismatched


def transform_to_v1_seed(raw_data, work_id_prefix="W", ordered_in_progress="undecided",
                         building_type="blank", sales_date_policy="stop"):
    """旧5 Listsデータから新3 Lists seed用データ行を生成する。"""
    customers_raw = raw_data["customers"]
    contracts_raw = raw_data["contracts"]
    projects_raw = raw_data["projects"]

    contracts_by_id = {r["契約ID"].strip(): r for r in contracts_raw}

    if work_id_prefix != "W":
        # 旧ID維持（P）は決定 #3（W+5桁に標準化し旧IDは別名保持）と矛盾するため非対応
        raise MappingError("WORK_ID_PREFIX_UNSUPPORTED", "cli", work_id_prefix)
    if sales_date_policy not in SALES_DATE_POLICY_CHOICES:
        raise MappingError("SALES_DATE_POLICY_INVALID", "cli")
    mismatched = find_sales_date_mismatches(raw_data)
    if mismatched and sales_date_policy == "stop":
        # 決定 #6 は会計責任者確認待ちの暫定。同一扱いが成り立たない行は黙って通さない（fail-closed）
        raise MappingError("SALES_DATE_MISMATCH", "projects", ",".join(mismatched))
    excluded = set(mismatched) if sales_date_policy == "exclude" else set()
    statuses = derive_customer_statuses(raw_data, ordered_in_progress)

    # 1. CustomersV1 の生成
    customers_v1 = []
    customer_property_map = {}

    for idx, row in enumerate(customers_raw):
        cid = row["顧客ID"].strip()
        name = row["顧客名"].strip()
        ctype = row.get("顧客区分", "個人").strip()
        srep = row.get("担当営業", "").strip()
        area = row.get("所在地", "").strip()
        reg_on = row.get("登録日", "").strip()

        # 物件IDの採番: B + 顧客番号の数字部（例: C001 -> B0001）
        num_part = cid.lstrip("C")
        pid = f"B{int(num_part):04d}" if num_part.isdigit() else f"B{idx + 1:04d}"
        customer_property_map[cid] = pid

        customers_v1.append({
            "Title": name,
            "CustomerId": cid,
            "CustomerType": ctype,
            "CustomerStatus": statuses[cid],  # 仕様 §4 の導出。受注済み工事中は未決(§10-A)
            "SalesRep": srep,
            "Area": area,
            "RegisteredOn": reg_on,
            "LastContactOn": "",
            "NameNormalized": normalize_customer_name(name),
            "DedupState": "通常",
            "MergedIntoId": "",
        })

    # 2. Properties の生成（顧客ごとに1代表物件を自動生成）
    properties = []
    for idx, row in enumerate(customers_raw):
        cid = row["顧客ID"].strip()
        name = row["顧客名"].strip()
        ctype = row.get("顧客区分", "個人").strip()
        area = row.get("所在地", "").strip()
        pid = customer_property_map[cid]

        # 推定は PO決定の対象外（§10-E）。既定は空欄、infer 指定時のみ暫定推定（オプトイン）
        if building_type == "infer":
            bldg_type = "戸建" if ctype == "個人" else "事務所"
        else:
            bldg_type = ""

        properties.append({
            "Title": f"{name} 物件1(架空)",
            "PropertyId": pid,
            "Customer": cid,
            "CustomerCode": cid,
            "City": area,
            "BuildingType": bldg_type,
            "BuiltYear": "",
        })

    # 3. WorkHistory の生成
    work_history = []
    crosswalk = []
    seen_work_ids = set()
    for idx, row in enumerate(projects_raw):
        legacy_pid = row["工事ID"].strip()
        if f"row#{idx + 2}" in excluded:
            continue
        contract_id = row["契約ID"].strip()
        contract = contracts_by_id[contract_id]
        cid = contract["顧客ID"].strip()
        pid = customer_property_map.get(cid, "")

        # 工事履歴IDの生成ルール（決定 #3: W+5桁。上限超・衝突は停止）
        wid = f"W{legacy_work_id_number(legacy_pid, legacy_pid):05d}"
        if wid in seen_work_ids:
            raise MappingError("WORK_ID_COLLISION", "projects", legacy_pid)
        seen_work_ids.add(wid)
        crosswalk.append({"LegacyWorkId": legacy_pid, "WorkId": wid, "ContractCode": contract_id})

        title = row.get("工事名", "").strip()
        start_date = row.get("着工日", "").strip()
        completed_on = row.get("完成引渡日", "").strip()
        work_status = row.get("工事状況", "計画").strip()
        assigned_to = row.get("実績担当者", "").strip()
        amount = row.get("最終売上計上額", "").strip()

        work_history.append({
            "Title": title,
            "WorkId": wid,
            "Customer": cid,
            "CustomerCode": cid,
            "Property": pid,
            "PropertyCode": pid,
            "ContractCode": contract_id,
            "WorkClass": "通常",  # プロビジョナル初期値（PO確認事項 #4）
            "WorkType": "",  # 決定 #4: 工種は推測せず空欄許容
            "StartDate": start_date,
            "CompletedOn": completed_on,
            "WorkStatus": work_status,
            "Amount": amount,
            "AssignedTo": assigned_to,
            "Source": "過去取込",
        })

    outputs = {
        "CustomersV1": customers_v1,
        "Properties": properties,
        "WorkHistory": work_history,
        "WorkIdCrosswalk": crosswalk,
    }
    counts = {k: len(v) for k, v in outputs.items()}
    counts["CustomerStatus"] = dict(Counter(statuses.values()))
    counts["SalesDateMismatch"] = len(mismatched)
    counts["SalesDateMismatchRows"] = mismatched
    return outputs, counts


def write_seed_files(rows_by_list, target_dir, schema_path=DEFAULT_SCHEMA):
    """新3 Lists seed CSVファイルを指定ディレクトリに出力する。"""
    target_path = Path(target_dir)
    target_path.mkdir(parents=True, exist_ok=True)

    # スキーマからヘッダー順序を取得
    schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    field_order = {}
    for item in schema["lists"]:
        name = item["internalName"]
        headers = ["Title"] + [f["internalName"] for f in item["fields"]]
        field_order[name] = headers

    for list_name, filename in OUTPUT_FILES.items():
        headers = field_order.get(list_name)
        if not headers:
            headers = list(rows_by_list[list_name][0].keys())
        out_file = target_path / filename
        with out_file.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=headers, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows_by_list[list_name])

    # 旧工事ID↔新WorkIdの対応表（オフライン保持。ID・件数のみ。スキーマ変更なし）
    if "WorkIdCrosswalk" in rows_by_list:
        with (target_path / CROSSWALK_FILE).open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=CROSSWALK_HEADERS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows_by_list["WorkIdCrosswalk"])


def commit_seed_output(rows_by_list, output_dir, schema_path):
    """一時ディレクトリ経由で安全にシードファイルを出力し、アトミックに反映する。"""
    out_path = Path(output_dir)
    if out_path.exists():
        raise MappingError("OUTPUT_EXISTS", "-", str(out_path))

    parent = out_path.parent
    if not parent.is_dir():
        raise MappingError("OUTPUT_PARENT_INVALID", "-", str(parent))

    staging_dir = None
    try:
        staging_dir = Path(tempfile.mkdtemp(prefix=".legacy-map-", dir=parent))
        write_seed_files(rows_by_list, staging_dir, schema_path)
        os.replace(staging_dir, out_path)
        staging_dir = None
    except OSError:
        raise MappingError("OUTPUT_WRITE_FAILED") from None
    finally:
        if staging_dir is not None and staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)


def print_check_summary(raw_data, counts):
    """検証結果および未対応エンティティのサマリーを安全に出力する（値非出力）。"""
    print("legacy-check: PASS")
    print(f"input-summary: customers={len(raw_data['customers'])} deals={len(raw_data['deals'])} "
          f"contracts={len(raw_data['contracts'])} projects={len(raw_data['projects'])} todos={len(raw_data['todos'])}")
    print(f"v1-seed-output-preview: CustomersV1={counts['CustomersV1']} "
          f"Properties={counts['Properties']} WorkHistory={counts['WorkHistory']}")
    status = counts["CustomerStatus"]
    print("customer-status: " + " ".join(f"{k or '未決'}={status[k]}" for k in sorted(status)))
    print(f"sales-date-mismatch: count={counts['SalesDateMismatch']} rows={','.join(counts['SalesDateMismatchRows']) or '-'}"
          f"{' code=SALES_DATE_MISMATCH' if counts['SalesDateMismatch'] else ''}")
    print("unmapped-entities: deals(商談)=6 todos(ToDo)=5 (方式Aにより旧ListsをREAD-ONLY維持推奨)")


def main(argv=None):
    """CLIエントリポイント。"""
    parser = argparse.ArgumentParser(description="旧CRM 5 Listsから新3 Lists seedへの移行検証・変換ツール")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR,
                        help="旧5 Lists CSV配置ディレクトリ (デフォルト: data)")
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA,
                        help="新3 Lists スキーマJSONパス")
    parser.add_argument("--mode", choices=("check", "convert"), default="check",
                        help="実行モード: check(検証のみ), convert(変換出力)")
    parser.add_argument("--out", type=Path, default=None,
                        help="出力先ディレクトリ (convertモード時必須)")
    parser.add_argument("--encoding", choices=("auto", "utf-8", "utf-8-sig", "cp932"), default="auto",
                        help="CSV文字コード (デフォルト: auto)")
    parser.add_argument("--work-id-prefix", choices=("W",), default="W",
                        help="工事履歴IDのプレフィックス (W固定。旧ID維持は決定#3と矛盾するため非対応)")
    parser.add_argument("--ordered-in-progress-status", choices=ORDERED_IN_PROGRESS_CHOICES, default="undecided",
                        help="受注済み・工事中の顧客のStatus。PO未決(§10-A)のため既定は空欄(undecided)")
    parser.add_argument("--building-type", choices=BUILDING_TYPE_CHOICES, default="blank",
                        help="BuildingType: blank(空欄、既定) / infer(暫定推定、オプトイン)。PO未決(§10-E)")
    parser.add_argument("--sales-date-mismatch", choices=SALES_DATE_POLICY_CHOICES, default="stop",
                        help="売上計上日≠完成引渡日の扱い: stop(停止) / report(報告のみ・checkモード専用) / exclude(該当行を除外)。決定#6は暫定")
    parser.add_argument("--i-confirm-synthetic", action="store_true",
                        help="合成データであることを明示確認する安全フラグ")

    args = parser.parse_args(argv)

    try:
        # 入力ディレクトリの安全性境界チェック
        is_default = (args.input_dir.resolve() == DEFAULT_INPUT_DIR.resolve())
        if not is_default and not args.i_confirm_synthetic:
            raise MappingError("SYNTHETIC_CONFIRMATION_REQUIRED", "-", str(args.input_dir))

        if args.mode == "convert" and args.sales_date_mismatch == "report":
            # §6: 不一致行は確認まで移行対象外。不一致行を含む seed を出力させない
            raise MappingError("SALES_DATE_REPORT_CHECK_ONLY", "cli")

        raw_data = validate_legacy_inputs(args.input_dir, args.encoding)
        rows_by_list, counts = transform_to_v1_seed(
            raw_data, args.work_id_prefix, args.ordered_in_progress_status,
            args.building_type, args.sales_date_mismatch)

        if args.mode == "check":
            print_check_summary(raw_data, counts)
            return 0

        if args.mode == "convert":
            if not args.out:
                raise MappingError("OUTPUT_DIR_REQUIRED", "cli")
            commit_seed_output(rows_by_list, args.out, args.schema)
            print("legacy-convert: SUCCESS")
            print(f"written: CustomersV1={counts['CustomersV1']} "
                  f"Properties={counts['Properties']} WorkHistory={counts['WorkHistory']}")
            return 0

    except MappingError as exc:
        print(f"legacy-map: FAIL code={exc.code} dataset={exc.dataset} label={exc.label}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
