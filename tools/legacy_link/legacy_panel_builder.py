#!/usr/bin/env python3
"""旧CRMデータから新カルテ用READ-ONLYパネルDTOを構築するオフライン検証モジュール。

本モジュールは外部ネットワークやSharePointへのアクセスを一切行いません。
旧CRMの架空CSVレコード（deals, contracts, projects, todos, customers）と
新v1 CustomerIdのマッピングテーブルを受け取り、顧客ごとのREAD-ONLYパネルDTOを構築します。

結合キーが欠落している（missing）、曖昧・全角混入（ambiguous）、重複している（duplicated）、
または参照先が存在しない孤児（dangling）の場合は、決して推測せず（never guesses）、
即時例外を発生させてフェイルクローズ（Fail Closed）します。
ログ出力は件数・ID・エラーコードのみとし、個人情報や金額などのフィールド値は一切出力しません。
"""

import argparse
import csv
import io
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = ROOT / "data"

ID_PATTERN = re.compile(r"^[A-Za-z0-9_\-]{1,32}$")


class LegacyLinkError(Exception):
    """旧CRM連携処理中のエラーを保持する例外クラス。"""

    def __init__(self, code, entity="-", key_id="-"):
        super().__init__(code)
        self.code = code
        self.entity = entity
        self.key_id = key_id


def sanitize_label(value, row_index):
    """診断出力用の安全な識別子を生成する。"""
    val = (value or "").strip()
    if val.isascii() and ID_PATTERN.fullmatch(val):
        return val
    return f"<row#{row_index + 2}>"


def validate_key_format(key_value, entity_name, row_index):
    """キー文字列がASCIIかつNFKC整合しているかを厳格に検証する（全角英数混入を拒否）。"""
    if not key_value or not key_value.strip():
        raise LegacyLinkError("MISSING_JOIN_KEY", entity_name, f"<row#{row_index + 2}>")

    clean_key = key_value.strip()
    label = sanitize_label(clean_key, row_index)

    if not clean_key.isascii() or unicodedata.normalize("NFKC", clean_key) != clean_key:
        raise LegacyLinkError("IDENTIFIER_WIDTH_INVALID", entity_name, label)

    if not ID_PATTERN.fullmatch(clean_key):
        raise LegacyLinkError("IDENTIFIER_FORMAT_INVALID", entity_name, label)

    return clean_key


def build_legacy_panel_dtos(legacy_records, customer_mapping):
    """旧CRMレコード群と顧客マッピングテーブルから、顧客ごとのREAD-ONLYパネルDTOを構築する。

    引数:
        legacy_records (dict): customers, deals, contracts, projects, todos の各行辞書リスト
        customer_mapping (dict): 旧顧客ID -> 新v1 CustomerId の1対1対応辞書

    戻り値:
        dict: 新v1 CustomerId をキーとする DTO 辞書
    """
    if not isinstance(customer_mapping, dict) or not customer_mapping:
        raise LegacyLinkError("MISSING_CUSTOMER_MAPPING", "mapping")

    # 1. マッピングテーブルの整合性検証（重複・曖昧文字の拒否）
    legacy_to_v1 = {}
    v1_to_legacy = {}
    for idx, (old_cid, new_cid) in enumerate(customer_mapping.items()):
        clean_old = validate_key_format(old_cid, "mapping_source", idx)
        clean_new = validate_key_format(new_cid, "mapping_target", idx)

        if clean_old in legacy_to_v1:
            raise LegacyLinkError("DUPLICATE_MAPPING_KEY", "mapping_source", clean_old)
        if clean_new in v1_to_legacy:
            raise LegacyLinkError("DUPLICATE_MAPPING_KEY", "mapping_target", clean_new)

        legacy_to_v1[clean_old] = clean_new
        v1_to_legacy[clean_new] = clean_old

    # 2. 旧顧客マスタの読み込みと一意性確認
    raw_customers = legacy_records.get("customers", [])
    known_customers = set()
    for idx, row in enumerate(raw_customers):
        cid = validate_key_format(row.get("顧客ID"), "customers", idx)
        if cid in known_customers:
            raise LegacyLinkError("DUPLICATE_CUSTOMER_KEY", "customers", cid)
        known_customers.add(cid)

    # マッピング対象の旧顧客が旧顧客マスタに実在することを検証
    for old_cid in legacy_to_v1:
        if old_cid not in known_customers:
            raise LegacyLinkError("UNKNOWN_CUSTOMER_MAPPING", "customers", old_cid)

    # 3. 工事・契約・商談の索引作成（ToDoの関連先解決用）
    # 契約の検証と索引
    raw_contracts = legacy_records.get("contracts", [])
    contracts_by_id = {}
    contracts_by_customer = defaultdict(list)
    for idx, row in enumerate(raw_contracts):
        kid = validate_key_format(row.get("契約ID"), "contracts", idx)
        cid = validate_key_format(row.get("顧客ID"), "contracts", idx)
        if cid not in known_customers:
            raise LegacyLinkError("DANGLING_CUSTOMER_KEY", "contracts", kid)

        if kid in contracts_by_id:
            raise LegacyLinkError("DUPLICATE_ENTITY_ID", "contracts", kid)

        contract_dto = {
            "contract_id": kid,
            "deal_id": (row.get("商談ID") or "").strip(),
            "customer_id": cid,
            "contract_date": (row.get("契約日") or "").strip(),
            "initial_amount": int(row.get("当初契約金額", 0) or 0) if str(row.get("当初契約金額", "")).strip().lstrip("-").isdigit() else 0,
            "change_amount": int(row.get("変更契約額", 0) or 0) if str(row.get("変更契約額", "")).strip().lstrip("-").isdigit() else 0,
        }
        contracts_by_id[kid] = contract_dto
        contracts_by_customer[cid].append(contract_dto)

    # 工事の検証と索引（ToDo解決用）
    raw_projects = legacy_records.get("projects", [])
    projects_by_id = {}
    for idx, row in enumerate(raw_projects):
        pid = validate_key_format(row.get("工事ID"), "projects", idx)
        kid = validate_key_format(row.get("契約ID"), "projects", idx)
        if kid not in contracts_by_id:
            raise LegacyLinkError("DANGLING_CONTRACT_KEY", "projects", pid)

        if pid in projects_by_id:
            raise LegacyLinkError("DUPLICATE_ENTITY_ID", "projects", pid)

        # 工事から顧客IDを特定
        cid = contracts_by_id[kid]["customer_id"]
        projects_by_id[pid] = {
            "project_id": pid,
            "contract_id": kid,
            "customer_id": cid,
            "title": (row.get("工事名") or "").strip(),
        }

    # 商談の検証と索引
    raw_deals = legacy_records.get("deals", [])
    deals_by_id = {}
    deals_by_customer = defaultdict(list)
    for idx, row in enumerate(raw_deals):
        did = validate_key_format(row.get("商談ID"), "deals", idx)
        cid = validate_key_format(row.get("顧客ID"), "deals", idx)
        if cid not in known_customers:
            raise LegacyLinkError("DANGLING_CUSTOMER_KEY", "deals", did)

        if did in deals_by_id:
            raise LegacyLinkError("DUPLICATE_ENTITY_ID", "deals", did)

        deal_dto = {
            "deal_id": did,
            "deal_name": (row.get("商談名") or "").strip(),
            "customer_id": cid,
            "phase": (row.get("フェーズ") or "").strip(),
            "expected_amount": int(row.get("見込金額", 0) or 0) if str(row.get("見込金額", "")).strip().isdigit() else 0,
            "sales_rep": (row.get("担当営業") or "").strip(),
            "expected_order_date": (row.get("受注予定日") or "").strip(),
        }
        deals_by_id[did] = deal_dto
        deals_by_customer[cid].append(deal_dto)

    # 4. ToDoの解決と顧客紐付け
    raw_todos = legacy_records.get("todos", [])
    todos_by_customer = defaultdict(list)
    for idx, row in enumerate(raw_todos):
        title = (row.get("ToDo") or "").strip()
        if not title:
            raise LegacyLinkError("MISSING_TODO_TITLE", "todos", f"<row#{idx + 2}>")

        rel_type = (row.get("関連種別") or "").strip()
        rel_id = validate_key_format(row.get("関連ID"), "todos", idx)

        # 関連先から顧客IDを厳格に解決（推測は一切行わない）
        target_cid = None
        if rel_type == "顧客":
            if rel_id not in known_customers:
                raise LegacyLinkError("DANGLING_TODO_TARGET", "todos", rel_id)
            target_cid = rel_id
        elif rel_type == "商談":
            if rel_id not in deals_by_id:
                raise LegacyLinkError("DANGLING_TODO_TARGET", "todos", rel_id)
            target_cid = deals_by_id[rel_id]["customer_id"]
        elif rel_type == "工事":
            if rel_id not in projects_by_id:
                raise LegacyLinkError("DANGLING_TODO_TARGET", "todos", rel_id)
            target_cid = projects_by_id[rel_id]["customer_id"]
        else:
            raise LegacyLinkError("INVALID_RELATION_TYPE", "todos", rel_type)

        todo_dto = {
            "title": title,
            "related_type": rel_type,
            "related_id": rel_id,
            "assigned_to": (row.get("担当者") or "").strip(),
            "due_date": (row.get("期限") or "").strip(),
            "status": (row.get("状況") or "").strip(),
            "priority": (row.get("優先度") or "").strip(),
        }
        todos_by_customer[target_cid].append(todo_dto)

    # 5. 新v1 CustomerIdごとのDTO組み立て
    result_dtos = {}
    for old_cid, new_cid in legacy_to_v1.items():
        c_deals = deals_by_customer.get(old_cid, [])
        c_contracts = contracts_by_customer.get(old_cid, [])
        c_todos = todos_by_customer.get(old_cid, [])

        result_dtos[new_cid] = {
            "v1_customer_id": new_cid,
            "legacy_customer_id": old_cid,
            "counts": {
                "deals": len(c_deals),
                "contracts": len(c_contracts),
                "todos": len(c_todos),
            },
            "deals": c_deals,
            "contracts": c_contracts,
            "todos": c_todos,
        }

    return result_dtos


def load_csv_records(data_dir=DEFAULT_DATA_DIR):
    """dataディレクトリ内の全CSVを辞書リストとして読み込む。"""
    files = {
        "customers": "customers.csv",
        "deals": "deals.csv",
        "contracts": "contracts.csv",
        "projects": "projects.csv",
        "todos": "todos.csv",
    }
    records = {}
    for key, filename in files.items():
        path = Path(data_dir) / filename
        if not path.is_file():
            raise LegacyLinkError("REQUIRED_CSV_MISSING", key, filename)
        with path.open(encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            records[key] = list(reader)
    return records


def print_value_free_summary(dtos):
    """DTO辞書のサマリーをバリューフリー（件数・IDのみ）で出力する。"""
    print("legacy-link: PASS")
    print(f"summary: total_customers={len(dtos)}")
    for v1_cid in sorted(dtos.keys()):
        counts = dtos[v1_cid]["counts"]
        print(f"customer: v1_id={v1_cid} legacy_id={dtos[v1_cid]['legacy_customer_id']} "
              f"deals={counts['deals']} contracts={counts['contracts']} todos={counts['todos']}")


def main(argv=None):
    """CLIエントリポイント。"""
    parser = argparse.ArgumentParser(description="旧CRM READ-ONLYパネルDTO構築検証ツール")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR,
                        help="旧5 Lists CSV配置ディレクトリ (デフォルト: data)")
    args = parser.parse_args(argv)

    try:
        records = load_csv_records(args.data_dir)
        # デフォルト架空データ用の1対1マッピングテーブル
        default_mapping = {r["顧客ID"].strip(): r["顧客ID"].strip() for r in records["customers"]}

        dtos = build_legacy_panel_dtos(records, default_mapping)
        print_value_free_summary(dtos)
        return 0
    except LegacyLinkError as exc:
        print(f"legacy-link: FAIL code={exc.code} entity={exc.entity} key={exc.key_id}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
