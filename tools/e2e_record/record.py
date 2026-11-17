"""E2E結果記録およびバリデーションヘルパー (Issue #22, オフライン専用).

サンドボックス実機検証項目 V1-V24 の結果記録、整合性検証、および要約出力を提供します。
Python標準ライブラリのみを使用し、外部ネットワークへのアクセスは行いません。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# 定数定義
EXPECTED_SCHEMA_VERSION = 1
EXPECTED_ISSUE = 22
EXPECTED_DATA_ORIGIN = "synthetic"
VALID_EXECUTIONS = {"not_executed", "executed"}
VALID_STATUSES = {"PASS", "FAIL", "BLOCKED", "NOT_RUN"}
EXPECTED_ITEM_IDS = [f"V{i}" for i in range(1, 25)]
SANDBOX_SITE_URL = "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox"
ALLOWED_EMAIL_DOMAINS = {
    "example.com",
    "example.org",
    "example.net",
    "example.invalid",
    "example.test",
}
PO_APPROVAL_REGEX = re.compile(r"^PO-APPROVED:#22-issuecomment-[0-9]+$")

# シークレットスキャン用パターン
RE_BEARER = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9_\-\.]+")
RE_JWT = re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}")
RE_HEX_40 = re.compile(r"\b[0-9a-fA-F]{40,}\b")
RE_BASE64_40 = re.compile(
    r"(?:\b|(?<=[\s\"']))[A-Za-z0-9+/]{40,}={0,2}(?:\b|(?=[\s\"']))"
)

# PIIスキャン用パターン
RE_EMAIL = re.compile(r"\b[a-zA-Z0-9_.+-]+@([a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)\b")
RE_JA_PHONE = re.compile(r"\b(?:0\d{1,4}-\d{1,4}-\d{4}|0[789]0-\d{4}-\d{4})\b")


@dataclass
class ValidationIssue:
    """検証エラーまたは警告の情報."""

    code: str
    message: str
    field: Optional[str] = None

    def __str__(self) -> str:
        loc = f" (field: {self.field})" if self.field else ""
        return f"[{self.code}]{loc} {self.message}"


@dataclass
class ValidationReport:
    """検証結果レポート."""

    errors: List[ValidationIssue]
    warnings: List[ValidationIssue]

    @property
    def is_valid(self) -> bool:
        return len(self.errors) == 0


def generate_blank_results() -> Dict[str, Any]:
    """ブランク結果テンプレートを生成する."""
    items = [
        {
            "id": item_id,
            "status": "NOT_RUN",
            "observed_at": None,
            "executor_label": None,
            "evidence_ref": None,
            "note": None,
        }
        for item_id in EXPECTED_ITEM_IDS
    ]
    return {
        "schema_version": EXPECTED_SCHEMA_VERSION,
        "issue": EXPECTED_ISSUE,
        "site_url": None,
        "data_origin": EXPECTED_DATA_ORIGIN,
        "execution": "not_executed",
        "po_approval_ref": None,
        "items": items,
    }


def _collect_all_strings(obj: Any) -> List[Tuple[str, str]]:
    """データ構造内のすべての文字列値とそのパスを抽出する."""
    results: List[Tuple[str, str]] = []

    def _walk(val: Any, path: str) -> None:
        if isinstance(val, str):
            results.append((path, val))
        elif isinstance(val, dict):
            for k, v in val.items():
                _walk(v, f"{path}.{k}" if path else k)
        elif isinstance(val, list):
            for i, v in enumerate(val):
                _walk(v, f"{path}[{i}]")

    _walk(obj, "")
    return results


def _validate_site_url(site_url: Any, execution: str) -> List[ValidationIssue]:
    """site_urlの厳格な検証を行う."""
    issues: List[ValidationIssue] = []

    if site_url is None or site_url == "":
        if execution == "executed":
            issues.append(
                ValidationIssue(
                    code="E007",
                    message=(
                        "executionが'executed'の場合、site_urlは必須であり、"
                        f"'{SANDBOX_SITE_URL}'でなければなりません。"
                    ),
                    field="site_url",
                )
            )
        return issues

    if not isinstance(site_url, str):
        issues.append(
            ValidationIssue(
                code="E007",
                message="site_urlは文字列型でなければなりません。",
                field="site_url",
            )
        )
        return issues

    url_str = site_url.strip()
    url_lower = url_str.lower()

    # 明示的な拒絶キーワードチェック
    if "noijma" in url_lower:
        issues.append(
            ValidationIssue(
                code="E007",
                message="スペルミスのあるドメイン('noijma')は拒絶されます。",
                field="site_url",
            )
        )
        return issues

    if "/sites/nojima-crm-mock" in url_lower:
        issues.append(
            ValidationIssue(
                code="E007",
                message="デモサイトURL('/sites/nojima-crm-mock')は拒絶されます。",
                field="site_url",
            )
        )
        return issues

    try:
        parsed = urllib.parse.urlsplit(url_str)
    except Exception as exc:
        issues.append(
            ValidationIssue(
                code="E007",
                message=f"site_urlのURL構文が無効です: {exc}",
                field="site_url",
            )
        )
        return issues

    if parsed.username or parsed.password:
        issues.append(
            ValidationIssue(
                code="E007",
                message="site_urlにユーザー情報を含めることは禁止されています。",
                field="site_url",
            )
        )
        return issues

    if parsed.query:
        issues.append(
            ValidationIssue(
                code="E007",
                message="site_urlにクエリパラメータを含めることは禁止されています。",
                field="site_url",
            )
        )
        return issues

    if parsed.fragment:
        issues.append(
            ValidationIssue(
                code="E007",
                message="site_urlにフラグメントを含めることは禁止されています。",
                field="site_url",
            )
        )
        return issues

    if parsed.scheme.lower() != "https":
        issues.append(
            ValidationIssue(
                code="E007",
                message="site_urlのスキームは'https'でなければなりません。",
                field="site_url",
            )
        )
        return issues

    if parsed.port is not None:
        issues.append(
            ValidationIssue(
                code="E007",
                message="site_urlにカスタムポート番号を指定することは禁止されています。",
                field="site_url",
            )
        )
        return issues

    # ホスト名検証（大文字小文字無視）
    hostname = (parsed.hostname or "").lower()
    if hostname != "nojimak.sharepoint.com":
        issues.append(
            ValidationIssue(
                code="E007",
                message=(
                    f"site_urlのホストは'nojimak.sharepoint.com'でなければなりません (実際: '{hostname}')。"
                ),
                field="site_url",
            )
        )
        return issues

    # パス検証（末尾スラッシュは許容・正規化）
    norm_path = parsed.path.rstrip("/")
    if norm_path == "" or norm_path == "/":
        issues.append(
            ValidationIssue(
                code="E007",
                message="テナントルートURLは拒絶されます。",
                field="site_url",
            )
        )
        return issues

    if norm_path != "/sites/nojima-crm-sandbox":
        issues.append(
            ValidationIssue(
                code="E007",
                message=(
                    f"site_urlのパスは'/sites/nojima-crm-sandbox'でなければなりません (実際: '{norm_path}')。"
                ),
                field="site_url",
            )
        )
        return issues

    return issues


def _validate_evidence_ref(ref: Any, field_path: str) -> List[ValidationIssue]:
    """evidence_refのローカル絶対パス禁止・許可URL制限を検証する."""
    issues: List[ValidationIssue] = []
    if ref is None or ref == "":
        return issues

    if not isinstance(ref, str):
        issues.append(
            ValidationIssue(
                code="E010",
                message="evidence_refは文字列型でなければなりません。",
                field=field_path,
            )
        )
        return issues

    val = ref.strip()

    # ローカル絶対パス（Windowsドライブレター、/Users/、/home/、UNC等）の検出
    if re.match(r"^[a-zA-Z]:[\\/]", val):
        issues.append(
            ValidationIssue(
                code="E010",
                message=f"evidence_refにローカル絶対パス(ドライブレター)は使用できません: '{val}'",
                field=field_path,
            )
        )
        return issues

    if val.startswith(("\\\\", "//")):
        issues.append(
            ValidationIssue(
                code="E010",
                message=f"evidence_refにネットワーク共有パス(UNC)は使用できません: '{val}'",
                field=field_path,
            )
        )
        return issues

    if val.startswith("/Users/") or "/Users/" in val:
        issues.append(
            ValidationIssue(
                code="E010",
                message=f"evidence_refにローカル絶対パス(/Users/)は使用できません: '{val}'",
                field=field_path,
            )
        )
        return issues

    if val.startswith(("/home/", "/root/", "/var/", "/etc/", "/tmp/")):
        issues.append(
            ValidationIssue(
                code="E010",
                message=f"evidence_refにローカル絶対パスは使用できません: '{val}'",
                field=field_path,
            )
        )
        return issues

    # URL形式の場合の検証
    if val.startswith(("http://", "https://")):
        try:
            parsed = urllib.parse.urlsplit(val)
        except Exception:
            issues.append(
                ValidationIssue(
                    code="E010",
                    message=f"evidence_refのURL形式が無効です: '{val}'",
                    field=field_path,
                )
            )
            return issues

        host = (parsed.hostname or "").lower()
        path = parsed.path
        if host != "github.com" or not path.startswith("/tanihidegit/nojima-crm-mock"):
            issues.append(
                ValidationIssue(
                    code="E010",
                    message=(
                        "evidence_refにgithub.com/tanihidegit/nojima-crm-mock以外の外部URLは使用できません: "
                        f"'{val}'"
                    ),
                    field=field_path,
                )
            )
            return issues

    return issues


def validate_results_data(data: Any) -> ValidationReport:
    """結果データの辞書オブジェクトを検証し、エラーと警告のレポートを返す."""
    errors: List[ValidationIssue] = []
    warnings: List[ValidationIssue] = []

    if not isinstance(data, dict):
        errors.append(
            ValidationIssue(
                code="E001",
                message="ルートデータはJSONオブジェクト(dict)でなければなりません。",
            )
        )
        return ValidationReport(errors=errors, warnings=warnings)

    # 1. スキーマ基本項目検証 (E001)
    schema_version = data.get("schema_version")
    if schema_version != EXPECTED_SCHEMA_VERSION:
        errors.append(
            ValidationIssue(
                code="E001",
                message=f"schema_versionは{EXPECTED_SCHEMA_VERSION}でなければなりません (実際: {schema_version})。",
                field="schema_version",
            )
        )

    issue = data.get("issue")
    if issue != EXPECTED_ISSUE:
        errors.append(
            ValidationIssue(
                code="E001",
                message=f"issueは{EXPECTED_ISSUE}でなければなりません (実際: {issue})。",
                field="issue",
            )
        )

    data_origin = data.get("data_origin")
    if data_origin != EXPECTED_DATA_ORIGIN:
        errors.append(
            ValidationIssue(
                code="E001",
                message=f"data_originは'{EXPECTED_DATA_ORIGIN}'でなければなりません (実際: {data_origin})。",
                field="data_origin",
            )
        )

    execution = data.get("execution")
    if execution not in VALID_EXECUTIONS:
        errors.append(
            ValidationIssue(
                code="E001",
                message=f"executionは{sorted(VALID_EXECUTIONS)}のいずれかでなければなりません (実際: {execution})。",
                field="execution",
            )
        )

    # 2. site_url の検証 (E007)
    site_url_issues = _validate_site_url(data.get("site_url"), str(execution))
    errors.extend(site_url_issues)

    # 3. executed モード時の po_approval_ref 検証 (E005)
    po_approval_ref = data.get("po_approval_ref")
    if execution == "executed":
        if not po_approval_ref or not isinstance(po_approval_ref, str):
            errors.append(
                ValidationIssue(
                    code="E005",
                    message="executionが'executed'の場合、po_approval_refは必須です。",
                    field="po_approval_ref",
                )
            )
        elif not PO_APPROVAL_REGEX.match(po_approval_ref):
            errors.append(
                ValidationIssue(
                    code="E005",
                    message=(
                        "po_approval_refが正規表現 '^PO-APPROVED:#22-issuecomment-[0-9]+$' に一致しません "
                        f"(実際: '{po_approval_ref}')。"
                    ),
                    field="po_approval_ref",
                )
            )

    # 4. items リスト構造および ID の網羅性検証 (E002)
    items = data.get("items")
    if not isinstance(items, list):
        errors.append(
            ValidationIssue(
                code="E002",
                message="itemsはV1からV24のリストでなければなりません。",
                field="items",
            )
        )
        items_list: List[Any] = []
    else:
        items_list = items
        seen_ids: List[str] = []
        unknown_ids: List[str] = []
        duplicate_ids: List[str] = []

        for idx, item in enumerate(items_list):
            if not isinstance(item, dict):
                errors.append(
                    ValidationIssue(
                        code="E002",
                        message=f"items[{idx}]はオブジェクトでなければなりません。",
                        field=f"items[{idx}]",
                    )
                )
                continue
            item_id = item.get("id")
            if not isinstance(item_id, str):
                errors.append(
                    ValidationIssue(
                        code="E002",
                        message=f"items[{idx}]のidは文字列でなければなりません。",
                        field=f"items[{idx}].id",
                    )
                )
                continue
            if item_id not in EXPECTED_ITEM_IDS:
                unknown_ids.append(item_id)
            if item_id in seen_ids:
                duplicate_ids.append(item_id)
            seen_ids.append(item_id)

        missing_ids = [v for v in EXPECTED_ITEM_IDS if v not in seen_ids]
        if unknown_ids or duplicate_ids or missing_ids:
            details = []
            if missing_ids:
                details.append(f"欠落: {missing_ids}")
            if duplicate_ids:
                details.append(f"重複: {duplicate_ids}")
            if unknown_ids:
                details.append(f"未知: {unknown_ids}")
            errors.append(
                ValidationIssue(
                    code="E002",
                    message=f"itemsはV1..V24が正確に1回ずつ存在する必要があります ({'; '.join(details)})。",
                    field="items",
                )
            )

    # 5. 各アイテムのステータス、誠実性、実行済み必須項目、evidence_ref の検証
    for idx, item in enumerate(items_list):
        if not isinstance(item, dict):
            continue
        field_prefix = f"items[{idx}]"
        item_id = item.get("id", f"item_{idx}")
        status = item.get("status")

        # ステータス許容値 (E003)
        if status not in VALID_STATUSES:
            errors.append(
                ValidationIssue(
                    code="E003",
                    message=(
                        f"アイテム {item_id} のstatusは{sorted(VALID_STATUSES)}のいずれかでなければなりません "
                        f"(実際: '{status}')。"
                    ),
                    field=f"{field_prefix}.status",
                )
            )
            continue

        # 誠実性ルール (HONESTY): not_executed時のPASS/FAIL禁止 (E004)
        if execution == "not_executed" and status in ("PASS", "FAIL"):
            errors.append(
                ValidationIssue(
                    code="E004",
                    message=(
                        f"改ざん防止違反: executionが'not_executed'の時、アイテム {item_id} に "
                        f"status '{status}' を設定することはできません。"
                    ),
                    field=f"{field_prefix}.status",
                )
            )

        # executed時のPASS/FAIL追加必須フィールド (E006)
        if execution == "executed" and status in ("PASS", "FAIL"):
            observed_at = item.get("observed_at")
            executor_label = item.get("executor_label")
            evidence_ref = item.get("evidence_ref")

            missing_fields: List[str] = []
            if not observed_at:
                missing_fields.append("observed_at")
            else:
                # ISO日付フォーマットの確認
                try:
                    datetime.fromisoformat(str(observed_at).replace("Z", "+00:00"))
                except ValueError:
                    errors.append(
                        ValidationIssue(
                            code="E006",
                            message=(
                                f"アイテム {item_id} のobserved_atはISO 8601形式でなければなりません "
                                f"(実際: '{observed_at}')。"
                            ),
                            field=f"{field_prefix}.observed_at",
                        )
                    )

            if not executor_label:
                missing_fields.append("executor_label")
            if not evidence_ref:
                missing_fields.append("evidence_ref")

            if missing_fields:
                errors.append(
                    ValidationIssue(
                        code="E006",
                        message=(
                            f"executedモードでstatusが'{status}'のアイテム {item_id} には "
                            f"{', '.join(missing_fields)} が必須です。"
                        ),
                        field=field_prefix,
                    )
                )

        # evidence_ref のローカル絶対パス・外部URL検証 (E010)
        evidence_ref = item.get("evidence_ref")
        evidence_issues = _validate_evidence_ref(
            evidence_ref, f"{field_prefix}.evidence_ref"
        )
        errors.extend(evidence_issues)

    # 6. 全文字列を対象としたシークレットおよびPIIスキャン (E008, E009, W001)
    all_strings = _collect_all_strings(data)
    for path, val in all_strings:
        val_lower = val.lower()

        # シークレットスキャン (E008)
        secret_matched = False
        secret_reason = ""

        if RE_BEARER.search(val):
            secret_matched = True
            secret_reason = "Bearerトークン"
        elif RE_JWT.search(val):
            secret_matched = True
            secret_reason = "JWT形式(eyJ)トークン"
        elif "client_secret" in val_lower:
            secret_matched = True
            secret_reason = "client_secretキーワード"
        elif "password=" in val_lower:
            secret_matched = True
            secret_reason = "password=パターン"
        elif "sig=" in val_lower:
            secret_matched = True
            secret_reason = "SASトークン(sig=)パラメータ"
        elif "cookie:" in val_lower:
            secret_matched = True
            secret_reason = "Cookieヘッダー形式"
        elif RE_HEX_40.search(val):
            secret_matched = True
            secret_reason = "40文字以上のHEXバイナリ文字列"
        elif RE_BASE64_40.search(val):
            secret_matched = True
            secret_reason = "40文字以上のBase64文字列"

        if secret_matched:
            errors.append(
                ValidationIssue(
                    code="E008",
                    message=f"秘密情報パターンが検出されました ({secret_reason})。",
                    field=path,
                )
            )

        # PIIスキャン: メールアドレス (E009)
        for email_match in RE_EMAIL.finditer(val):
            domain = email_match.group(1).lower()
            # 許可ドメインまたはそのサブドメインかチェック
            domain_allowed = any(
                domain == allowed or domain.endswith(f".{allowed}")
                for allowed in ALLOWED_EMAIL_DOMAINS
            )
            if not domain_allowed:
                errors.append(
                    ValidationIssue(
                        code="E009",
                        message=(
                            f"許可ドメイン外のメールアドレスが検出されました: '{email_match.group(0)}' "
                            f"(許可: {sorted(ALLOWED_EMAIL_DOMAINS)})。"
                        ),
                        field=path,
                    )
                )

        # PIIスキャン: 電話番号 (W001 - 警告のみ)
        phone_match = RE_JA_PHONE.search(val)
        if phone_match:
            warnings.append(
                ValidationIssue(
                    code="W001",
                    message=f"日本の電話番号類似パターンが検出されました: '{phone_match.group(0)}'。",
                    field=path,
                )
            )

    return ValidationReport(errors=errors, warnings=warnings)


def validate_file(file_path: Path) -> ValidationReport:
    """JSONファイルを読み込んでバリデーションを実行する."""
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:
        return ValidationReport(
            errors=[
                ValidationIssue(
                    code="E001",
                    message=f"ファイルの読み込みまたはJSONパースに失敗しました: {exc}",
                )
            ],
            warnings=[],
        )
    return validate_results_data(data)


def build_summary(data: Dict[str, Any]) -> Tuple[str, bool]:
    """結果データのMarkdown要約と判定(COMPLETE/INCOMPLETE)を生成する."""
    execution = data.get("execution", "not_executed")
    items = data.get("items", [])

    counts = {"PASS": 0, "FAIL": 0, "BLOCKED": 0, "NOT_RUN": 0}
    other_count = 0

    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict):
                st = item.get("status")
                if execution == "not_executed" and st in ("PASS", "FAIL"):
                    # not_executed時のPASS/FAILは改ざんとみなしカウントしない
                    other_count += 1
                elif st in counts:
                    counts[st] += 1
                else:
                    other_count += 1

    total_pass = counts["PASS"]
    is_complete = (execution == "executed") and (total_pass == 24)

    lines: List[str] = []
    lines.append("# E2E Real-Machine Verification Summary (V1-V24)")
    lines.append("")
    lines.append(f"- **Execution Mode**: `{execution}`")
    lines.append(f"- **Site URL**: `{data.get('site_url')}`")
    lines.append(f"- **PO Approval Ref**: `{data.get('po_approval_ref')}`")
    lines.append(f"- **Data Origin**: `{data.get('data_origin')}`")
    lines.append("")
    lines.append("## Status Counts")
    lines.append("")
    lines.append("| Status | Count |")
    lines.append("|---|---|")
    for st in ("PASS", "FAIL", "BLOCKED", "NOT_RUN"):
        lines.append(f"| {st} | {counts[st]} |")
    if other_count > 0:
        lines.append(f"| INVALID / DISALLOWED | {other_count} |")

    lines.append("")
    lines.append("## Verification Items Details")
    lines.append("")
    lines.append("| ID | Status | Observed At | Executor | Evidence Ref | Note |")
    lines.append("|---|---|---|---|---|---|")

    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict):
                v_id = item.get("id", "-")
                v_st = item.get("status", "-")
                v_obs = item.get("observed_at") or "-"
                v_exec = item.get("executor_label") or "-"
                v_evid = item.get("evidence_ref") or "-"
                v_note = item.get("note") or ""
                # 改行除去
                v_note = str(v_note).replace("\n", " ").strip()
                lines.append(
                    f"| {v_id} | {v_st} | {v_obs} | {v_exec} | {v_evid} | {v_note} |"
                )

    lines.append("")
    lines.append("## Result")
    lines.append("")
    if is_complete:
        lines.append("COMPLETE")
    else:
        lines.append(f"INCOMPLETE ({total_pass} PASS / 24)")

    return "\n".join(lines), is_complete


def main(argv: Optional[List[str]] = None) -> int:
    """CLIエントリポイント."""
    parser = argparse.ArgumentParser(
        description="Offline E2E Result Recorder & Validator (V1-V24)"
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    # init サブコマンド
    init_parser = subparsers.add_parser("init", help="ブランク結果テンプレートを生成します")
    init_parser.add_argument(
        "-o",
        "--output",
        dest="output_opt",
        help="出力ファイルパス（省略時はstdoutまたは位置引数）",
    )
    init_parser.add_argument(
        "output_pos",
        nargs="?",
        default=None,
        help="出力ファイルパス",
    )

    # validate サブコマンド
    val_parser = subparsers.add_parser("validate", help="結果JSONファイルを検証します")
    val_parser.add_argument("file", help="検証対象のJSONファイルパス")

    # summary サブコマンド
    sum_parser = subparsers.add_parser("summary", help="結果JSONファイルの要約表を出力します")
    sum_parser.add_argument("file", help="要約対象のJSONファイルパス")

    args = parser.parse_args(argv)

    if args.subcommand == "init":
        out_path_str = args.output_opt or args.output_pos
        data = generate_blank_results()
        formatted_json = json.dumps(data, indent=2, ensure_ascii=False) + "\n"

        if out_path_str:
            out_path = Path(out_path_str)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(formatted_json)
            print(f"Generated blank template at: {out_path}")
        else:
            sys.stdout.write(formatted_json)
        return 0

    elif args.subcommand == "validate":
        target_path = Path(args.file)
        if not target_path.exists():
            print(f"Error: ファイルが見つかりません: {target_path}", file=sys.stderr)
            return 1

        report = validate_file(target_path)

        for warn in report.warnings:
            print(f"WARN: {warn}")

        for err in report.errors:
            print(f"ERROR: {err}", file=sys.stderr)

        if report.is_valid:
            warn_count = len(report.warnings)
            print(f"Validation OK: 0 errors, {warn_count} warnings.")
            return 0
        else:
            print(
                f"Validation FAILED: {len(report.errors)} errors, {len(report.warnings)} warnings.",
                file=sys.stderr,
            )
            return 1

    elif args.subcommand == "summary":
        target_path = Path(args.file)
        if not target_path.exists():
            print(f"Error: ファイルが見つかりません: {target_path}", file=sys.stderr)
            return 1

        try:
            with open(target_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as exc:
            print(f"Error: JSON読み込み失敗: {exc}", file=sys.stderr)
            return 1

        md_output, is_complete = build_summary(data)
        print(md_output)
        return 0 if is_complete else 0


if __name__ == "__main__":
    sys.exit(main())
