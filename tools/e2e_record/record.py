"""E2E結果記録およびバリデーションヘルパー (Issue #22, オフライン専用).

サンドボックス実機検証項目 V1-V24 の結果記録、整合性検証、および要約出力を提供します。
Python標準ライブラリのみを使用し、外部ネットワークへのアクセスは行いません。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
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
# 許可されるキー定義 (E011)
ALLOWED_TOP_LEVEL_KEYS = {
    "schema_version",
    "issue",
    "site_url",
    "data_origin",
    "execution",
    "po_approval_ref",
    "items",
}
ALLOWED_ITEM_KEYS = {
    "id",
    "status",
    "observed_at",
    "executor_label",
    "evidence_ref",
    "note",
}
# ASCII数字のみで構成されたPO承認リファレンスパターン (末尾改行や他文字を許容しない)
PO_APPROVAL_REGEX = re.compile(r"^PO-APPROVED:#22-issuecomment-[0-9]+$", re.ASCII)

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


def _collect_all_strings(obj: Any) -> List[Tuple[str, str, bool]]:
    """データ構造内のすべての文字列（キーおよび値）とそのパスを再帰的に抽出する.

    戻り値: (path, text, is_key) のタプルのリスト
    """
    results: List[Tuple[str, str, bool]] = []

    def _walk(val: Any, path: str) -> None:
        if isinstance(val, str):
            results.append((path, val, False))
        elif isinstance(val, dict):
            for k, v in val.items():
                k_str = str(k)
                key_path = f"{path}.key[<redacted>]" if path else "key[<redacted>]"
                results.append((key_path, k_str, True))
                # 子要素トラバース時の安全なパス構築
                safe_k = (
                    k_str
                    if (k_str in ALLOWED_TOP_LEVEL_KEYS or k_str in ALLOWED_ITEM_KEYS)
                    else "key[<redacted>]"
                )
                child_path = f"{path}.{safe_k}" if path else safe_k
                _walk(v, child_path)
        elif isinstance(val, list):
            for i, v in enumerate(val):
                _walk(v, f"{path}[{i}]")

    _walk(obj, "")
    return results


def _normalize_for_scan(text: str) -> str:
    """スキャン用に文字列をNFKC正規化し、Cfカテゴリ(ゼロ幅文字・フォーマット文字)を除去する."""
    normalized = unicodedata.normalize("NFKC", text)
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Cf")


def _validate_site_url(site_url: Any, execution: str) -> List[ValidationIssue]:
    """site_urlの厳格な検証を行う (完全一致、正規化・トリム禁止)."""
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

    # 特定のハード拒絶キーワードおよびパターンのチェック
    url_lower = site_url.lower()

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

    # テナントルートURL判定 (末尾スラッシュ有無にかかわらずテナントルートのみの場合)
    stripped_for_root = site_url.rstrip("/")
    if stripped_for_root in (
        "https://nojimak.sharepoint.com",
        "http://nojimak.sharepoint.com",
    ):
        issues.append(
            ValidationIssue(
                code="E007",
                message="テナントルートURLは拒絶されます。",
                field="site_url",
            )
        )
        return issues

    try:
        parsed = urllib.parse.urlsplit(site_url)
        if parsed.username or parsed.password:
            issues.append(
                ValidationIssue(
                    code="E007",
                    message="site_urlにユーザー情報を含めることは禁止されています。",
                    field="site_url",
                )
            )
            return issues
    except Exception:
        pass

    # 完全一致検証: トリム、正規化、末尾スラッシュ、大文字ホスト・スキーム、改行等を一切許容しない
    if site_url != SANDBOX_SITE_URL:
        issues.append(
            ValidationIssue(
                code="E007",
                message=(
                    f"site_urlは'{SANDBOX_SITE_URL}'と完全一致しなければなりません "
                    f"(空白・改行・末尾スラッシュ・大文字等は拒絶されます, 実際: {repr(site_url)})。"
                ),
                field="site_url",
            )
        )
        return issues

    return issues


def _validate_evidence_ref(ref: Any, field_path: str) -> List[ValidationIssue]:
    """evidence_refの検証を行う.

    相対ラベル・相対ファイル名 (スキームなし、先頭スラッシュ・バックスラッシュなし、
    ドライブレターなし、'..' パスセグメントなし、制御文字なし)、
    または https://github.com/tanihidegit/nojima-crm-mock/ 配下のURLのみ許容します。
    """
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

    # 制御文字 (ASCII 0x00-0x1F, 0x7F) の拒絶
    if any(ord(c) < 32 or ord(c) == 127 for c in ref):
        issues.append(
            ValidationIssue(
                code="E010",
                message=f"evidence_refに制御文字を含めることは禁止されています: {repr(ref)}",
                field=field_path,
            )
        )
        return issues

    # ドライブレターの拒絶 (例: C:, D:)
    if re.match(r"^[a-zA-Z]:", ref):
        issues.append(
            ValidationIssue(
                code="E010",
                message=f"evidence_refにローカル絶対パス(ドライブレター)は使用できません: '{ref}'",
                field=field_path,
            )
        )
        return issues

    # 先頭スラッシュまたはバックスラッシュの拒絶
    if ref.startswith(("/", "\\")):
        issues.append(
            ValidationIssue(
                code="E010",
                message=f"evidence_refに先頭スラッシュまたはバックスラッシュは使用できません: '{ref}'",
                field=field_path,
            )
        )
        return issues

    # 親ディレクトリ '..' パスセグメントの拒絶
    path_segments = re.split(r"[\\/]", ref)
    if ".." in path_segments:
        issues.append(
            ValidationIssue(
                code="E010",
                message=f"evidence_refに親ディレクトリ参照('..')は使用できません: '{ref}'",
                field=field_path,
            )
        )
        return issues

    # URL構文解析による検証
    try:
        parsed = urllib.parse.urlsplit(ref)
    except Exception as exc:
        issues.append(
            ValidationIssue(
                code="E010",
                message=f"evidence_refの構文解析に失敗しました: {exc}",
                field=field_path,
            )
        )
        return issues

    if parsed.scheme:
        # スキームがある場合は https のみ許可 (file:, javascript:, data:, http: 等はすべて拒絶)
        if parsed.scheme.lower() != "https":
            issues.append(
                ValidationIssue(
                    code="E010",
                    message=(
                        f"evidence_refのURLスキームは'https'のみ許可されます (実際: '{parsed.scheme}'): '{ref}'"
                    ),
                    field=field_path,
                )
            )
            return issues

        # ユーザー情報の禁止
        if parsed.username or parsed.password:
            issues.append(
                ValidationIssue(
                    code="E010",
                    message=f"evidence_refのURLにユーザー情報を含めることは禁止されています: '{ref}'",
                    field=field_path,
                )
            )
            return issues

        # ポート指定の禁止
        if parsed.port is not None:
            issues.append(
                ValidationIssue(
                    code="E010",
                    message=f"evidence_refのURLにポート番号を指定することは禁止されています: '{ref}'",
                    field=field_path,
                )
            )
            return issues

        # ホスト名とパスの検証
        host = (parsed.hostname or "").lower()
        path = parsed.path
        if host != "github.com":
            issues.append(
                ValidationIssue(
                    code="E010",
                    message=(
                        "evidence_refのURLホストは'github.com'でなければなりません: "
                        f"'{ref}'"
                    ),
                    field=field_path,
                )
            )
            return issues

        if path != "/tanihidegit/nojima-crm-mock" and not path.startswith(
            "/tanihidegit/nojima-crm-mock/"
        ):
            issues.append(
                ValidationIssue(
                    code="E010",
                    message=(
                        "evidence_refのURLは'https://github.com/tanihidegit/nojima-crm-mock/'配下でなければなりません: "
                        f"'{ref}'"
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

    # 0. 未許可キーの検証 (E011) - トップレベル
    unknown_top_keys = [k for k in data.keys() if k not in ALLOWED_TOP_LEVEL_KEYS]
    if unknown_top_keys:
        errors.append(
            ValidationIssue(
                code="E011",
                message=f"未許可のトップレベルキーが検出されました (件数: {len(unknown_top_keys)})。",
                field="key[<redacted>]",
            )
        )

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
    if not isinstance(execution, str) or execution not in VALID_EXECUTIONS:
        errors.append(
            ValidationIssue(
                code="E001",
                message=f"executionは{sorted(VALID_EXECUTIONS)}のいずれかでなければなりません (実際: {execution})。",
                field="execution",
            )
        )

    # 2. site_url の検証 (E007)
    site_url_issues = _validate_site_url(
        data.get("site_url"), str(execution) if isinstance(execution, str) else ""
    )
    errors.extend(site_url_issues)

    # 3. executed モード時の po_approval_ref 検証 (E005)
    po_approval_ref = data.get("po_approval_ref")
    if execution == "executed":
        if not po_approval_ref or not isinstance(po_approval_ref, str):
            errors.append(
                ValidationIssue(
                    code="E005",
                    message="executionが'executed'の場合、po_approval_refは必須の文字列型です。",
                    field="po_approval_ref",
                )
            )
        elif not PO_APPROVAL_REGEX.fullmatch(po_approval_ref):
            errors.append(
                ValidationIssue(
                    code="E005",
                    message=(
                        "po_approval_refが正規表現 '^PO-APPROVED:#22-issuecomment-[0-9]+$' (ASCII数字) に完全一致しません "
                        f"(実際: '{po_approval_ref}')。"
                    ),
                    field="po_approval_ref",
                )
            )
    elif po_approval_ref is not None and not isinstance(po_approval_ref, str):
        errors.append(
            ValidationIssue(
                code="E005",
                message="po_approval_refは文字列型でなければなりません。",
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

            # 未許可キーの検証 (E011) - アイテムレベル
            unknown_item_keys = [k for k in item.keys() if k not in ALLOWED_ITEM_KEYS]
            if unknown_item_keys:
                errors.append(
                    ValidationIssue(
                        code="E011",
                        message=f"アイテムに未許可のキーが検出されました (件数: {len(unknown_item_keys)})。",
                        field=f"items[{idx}].key[<redacted>]",
                    )
                )

            item_id = item.get("id")
            if not isinstance(item_id, str):
                errors.append(
                    ValidationIssue(
                        code="E002",
                        message=f"items[{idx}]のidは文字列でなければなりません (実際: {type(item_id).__name__})。",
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
        raw_id = item.get("id")
        item_id_label = raw_id if isinstance(raw_id, str) else f"items[{idx}]"
        status = item.get("status")

        # status 型チェック (E003)
        if not isinstance(status, str):
            errors.append(
                ValidationIssue(
                    code="E003",
                    message=(
                        f"アイテム {item_id_label} のstatusは文字列でなければなりません "
                        f"(実際: {type(status).__name__})。"
                    ),
                    field=f"{field_prefix}.status",
                )
            )
            continue

        # ステータス許容値 (E003)
        if status not in VALID_STATUSES:
            errors.append(
                ValidationIssue(
                    code="E003",
                    message=(
                        f"アイテム {item_id_label} のstatusは{sorted(VALID_STATUSES)}のいずれかでなければなりません "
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
                        f"改ざん防止違反: executionが'not_executed'の時、アイテム {item_id_label} に "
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
            if observed_at is None or observed_at == "":
                missing_fields.append("observed_at")
            elif not isinstance(observed_at, str):
                errors.append(
                    ValidationIssue(
                        code="E006",
                        message=(
                            f"アイテム {item_id_label} のobserved_atは文字列型(ISO 8601形式)でなければなりません "
                            f"(実際: {type(observed_at).__name__})。"
                        ),
                        field=f"{field_prefix}.observed_at",
                    )
                )
            else:
                # ISO日付フォーマットの確認
                try:
                    datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
                except (ValueError, TypeError):
                    errors.append(
                        ValidationIssue(
                            code="E006",
                            message=(
                                f"アイテム {item_id_label} のobserved_atはISO 8601形式でなければなりません "
                                f"(実際: '{observed_at}')。"
                            ),
                            field=f"{field_prefix}.observed_at",
                        )
                    )

            if executor_label is None or executor_label == "":
                missing_fields.append("executor_label")
            elif not isinstance(executor_label, str):
                errors.append(
                    ValidationIssue(
                        code="E006",
                        message=(
                            f"アイテム {item_id_label} のexecutor_labelは文字列型でなければなりません "
                            f"(実際: {type(executor_label).__name__})。"
                        ),
                        field=f"{field_prefix}.executor_label",
                    )
                )

            if evidence_ref is None or evidence_ref == "":
                missing_fields.append("evidence_ref")

            if missing_fields:
                errors.append(
                    ValidationIssue(
                        code="E006",
                        message=(
                            f"executedモードでstatusが'{status}'のアイテム {item_id_label} には "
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
    for path, val, is_key in all_strings:
        scan_val = _normalize_for_scan(val)
        scan_val_lower = scan_val.lower()

        # シークレットスキャン (E008)
        secret_matched = False
        secret_reason = ""

        if RE_BEARER.search(scan_val):
            secret_matched = True
            secret_reason = "Bearerトークン"
        elif RE_JWT.search(scan_val):
            secret_matched = True
            secret_reason = "JWT形式(eyJ)トークン"
        elif "client_secret" in scan_val_lower:
            secret_matched = True
            secret_reason = "client_secretキーワード"
        elif "password=" in scan_val_lower:
            secret_matched = True
            secret_reason = "password=パターン"
        elif "sig=" in scan_val_lower:
            secret_matched = True
            secret_reason = "SASトークン(sig=)パラメータ"
        elif "cookie:" in scan_val_lower:
            secret_matched = True
            secret_reason = "Cookieヘッダー形式"
        elif RE_HEX_40.search(scan_val):
            secret_matched = True
            secret_reason = "40文字以上のHEXバイナリ文字列"
        elif RE_BASE64_40.search(scan_val):
            secret_matched = True
            secret_reason = "40文字以上のBase64文字列"

        if secret_matched:
            if is_key:
                errors.append(
                    ValidationIssue(
                        code="E008",
                        message="秘密情報パターンが検出されました (キー名)。",
                        field=path,
                    )
                )
            else:
                errors.append(
                    ValidationIssue(
                        code="E008",
                        message=f"秘密情報パターンが検出されました ({secret_reason})。",
                        field=path,
                    )
                )

        # PIIスキャン: メールアドレス (E009)
        for email_match in RE_EMAIL.finditer(scan_val):
            domain = email_match.group(1).lower()
            # 許可ドメインまたはそのサブドメインかチェック
            domain_allowed = any(
                domain == allowed or domain.endswith(f".{allowed}")
                for allowed in ALLOWED_EMAIL_DOMAINS
            )
            if not domain_allowed:
                if is_key:
                    errors.append(
                        ValidationIssue(
                            code="E009",
                            message=(
                                "許可ドメイン外のメールアドレスが検出されました (<redacted>) "
                                f"(許可: {sorted(ALLOWED_EMAIL_DOMAINS)})。"
                            ),
                            field=path,
                        )
                    )
                else:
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
        phone_match = RE_JA_PHONE.search(scan_val)
        if phone_match:
            if is_key:
                warnings.append(
                    ValidationIssue(
                        code="W001",
                        message="日本の電話番号類似パターンが検出されました (<redacted>)。",
                        field=path,
                    )
                )
            else:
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


def build_summary(
    data: Dict[str, Any], report: Optional[ValidationReport] = None
) -> Tuple[str, bool]:
    """結果データのMarkdown要約と判定(COMPLETE/INCOMPLETE/INVALID)を生成する."""
    if report is None:
        report = validate_results_data(data)

    if not isinstance(data, dict):
        return "# E2E Real-Machine Verification Summary (V1-V24)\n\n## Result\n\nINVALID", False

    execution = data.get("execution", "not_executed")
    items = data.get("items", [])

    counts = {"PASS": 0, "FAIL": 0, "BLOCKED": 0, "NOT_RUN": 0}
    other_count = 0

    seen_ids: List[str] = []
    duplicate_ids: List[str] = []

    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict):
                v_id = item.get("id")
                if isinstance(v_id, str):
                    if v_id in seen_ids:
                        duplicate_ids.append(v_id)
                    seen_ids.append(v_id)
                st = item.get("status")
                if execution == "not_executed" and st in ("PASS", "FAIL"):
                    # not_executed時のPASS/FAILは改ざんとみなしカウントしない
                    other_count += 1
                elif isinstance(st, str) and st in counts:
                    counts[st] += 1
                else:
                    other_count += 1

    total_pass = counts["PASS"]
    # COMPLETE 条件:
    # 1. report.is_valid (バリデーションエラーが0件)
    # 2. execution == "executed"
    # 3. V1..V24 それぞれ正確に1回ずつ存在し、すべてPASS
    is_complete = (
        report.is_valid
        and (execution == "executed")
        and (total_pass == 24)
        and (len(duplicate_ids) == 0)
        and (sorted(seen_ids) == sorted(EXPECTED_ITEM_IDS))
    )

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
    if not report.is_valid:
        lines.append("INVALID")
    elif is_complete:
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
            print("INVALID")
            return 1

        try:
            with open(target_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as exc:
            print(f"Error: JSON読み込み失敗: {exc}", file=sys.stderr)
            print("INVALID")
            return 1

        report = validate_results_data(data)
        if not report.is_valid:
            for err in report.errors:
                print(f"ERROR: {err}", file=sys.stderr)
            print("INVALID")
            return 1

        md_output, is_complete = build_summary(data, report=report)
        print(md_output)
        return 0 if is_complete else 2


if __name__ == "__main__":
    sys.exit(main())
