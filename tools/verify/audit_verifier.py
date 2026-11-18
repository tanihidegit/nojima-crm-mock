#!/usr/bin/env python3
"""ローダー/クライアントのJSONL監査ログ検証ツール（オフライン専用）。

本ツールは、ローダーおよびGraphクライアントが出力したJSONL監査ログを読み込み、
以下を厳格に検査します：
1. バリューフリー（Value-free）検証:
   - フィールド値（顧客氏名、住所、電話番号、メールアドレス等）の非混入
   - 認証トークン・シークレット（Bearer、JWT、Hex40、Base64_40）の非混入
   - クエリパラメータ付きURL（?を含むURL）の非混入
2. 作成件数の集計（List単位のcreate/POST件数）
3. 重複キー作成の検出とフラグ付け

出力・診断メッセージはエラーコード、List名、キーID、集計件数のみを含み、
ログに含まれる任意のフィールド値やシークレットを標準出力・標準エラーにエコーバックしません。
"""

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path


# 許可されるキー一覧（ホワイトリスト方式）
ALLOWED_RECORD_KEYS = frozenset({
    "ts",
    "timestamp",
    "time",
    "action",
    "method",
    "verb",
    "list",
    "list_name",
    "key",
    "id",
    "item_id",
    "row_hash",
    "run_id",
    "status",
    "status_code",
    "code",
    "url",
    "error",
})

# シークレット・トークン検知用正規表現
RE_BEARER = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9_\-\.]+")
RE_JWT = re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}")
RE_HEX_40 = re.compile(r"\b[0-9a-fA-F]{40,}\b")
RE_BASE64_40 = re.compile(r"(?:\b|(?<=[\s\"']))[A-Za-z0-9+/]{40,}={0,2}(?:\b|(?=[\s\"']))")

# 個人情報（PII）・連絡先検知用正規表現
PHONE_PATTERN = re.compile(r"(?<![0-9０-９])0[0-9０-９]{1,4}[-－ー−]?[0-9０-９]{1,4}[-－ー−]?[0-9０-９]{3,4}(?![0-9０-９])")
POSTCODE_PATTERN = re.compile(r"(?:〒\s*)?[0-9０-９]{3}[-－ー−]?[0-9０-９]{4}")
EMAIL_PATTERN = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)
STREET_PATTERN = re.compile(r"(?:都|道|府|県).{0,24}(?:市|区|町|村).{0,24}(?:丁目|番地|号)")

# ビジネスIDとして許可される安全なパターン
SAFE_KEY_PATTERN = re.compile(r"^[A-Za-z0-9_\-\.]{1,32}$")


class AuditVerificationError(Exception):
    """監査ログ検証中のエラーを保持する例外クラス。"""

    def __init__(self, code, line_number=0, list_name="-", key_id="-"):
        super().__init__(code)
        self.code = code
        self.line_number = line_number
        self.list_name = list_name
        self.key_id = key_id


def sanitize_key_label(raw_key, line_number):
    """診断出力用の安全な識別子を生成する（値自体の露出を避ける）。"""
    if isinstance(raw_key, str) and SAFE_KEY_PATTERN.fullmatch(raw_key):
        return raw_key
    return f"<line#{line_number}>"


def check_value_free(record, line_number):
    """レコード内にフィールド値、シークレット、クエリ付きURLが含まれていないか検査する。"""
    # 1. 許可キー外のフィールドが存在しないか確認（fields, values, body 等の混入を拒否）
    forbidden_keys = set(record.keys()) - ALLOWED_RECORD_KEYS
    if forbidden_keys:
        raise AuditVerificationError("FORBIDDEN_KEY_DETECTED", line_number)

    # 2. URL検査: クエリパラメータ（?）の存在を禁止
    url_value = record.get("url")
    if isinstance(url_value, str) and "?" in url_value:
        raise AuditVerificationError("URL_WITH_QUERY_DETECTED", line_number)

    # 3. 文字列値のシークレット・PIIスキャン
    for key, value in record.items():
        if not isinstance(value, str):
            continue

        # シークレット検知
        if RE_BEARER.search(value) or RE_JWT.search(value) or RE_HEX_40.search(value) or RE_BASE64_40.search(value):
            # row_hash は hex40 であり得るため、row_hash 列のみ hex40 チェックを除外
            if key in ("row_hash", "run_id") and RE_HEX_40.fullmatch(value):
                pass
            else:
                raise AuditVerificationError("TOKEN_DETECTED", line_number)

        # 個人情報・連絡先検知
        if PHONE_PATTERN.search(value) or POSTCODE_PATTERN.search(value) or EMAIL_PATTERN.search(value) or STREET_PATTERN.search(value):
            raise AuditVerificationError("PII_PATTERN_DETECTED", line_number)

        # キーIDの妥当性検査
        if key in ("key", "id", "item_id"):
            if not SAFE_KEY_PATTERN.fullmatch(value) or not value.isascii():
                raise AuditVerificationError("SUSPICIOUS_KEY_FORMAT", line_number)


def verify_audit_log(log_path):
    """JSONL監査ログファイルを検査し、作成件数と重複の有無を集計する。"""
    path = Path(log_path)
    if not path.is_file():
        raise AuditVerificationError("FILE_NOT_FOUND")

    create_counts = Counter()
    seen_creates = set()
    duplicates = []

    try:
        raw_text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise AuditVerificationError("ENCODING_NOT_UTF8") from None
    except OSError:
        raise AuditVerificationError("FILE_UNREADABLE") from None

    lines = raw_text.splitlines()
    if not lines:
        raise AuditVerificationError("EMPTY_LOG_FILE")

    for idx, line in enumerate(lines, start=1):
        line = line.strip()
        if not line:
            continue

        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            raise AuditVerificationError("INVALID_JSON_LINE", idx) from None

        if not isinstance(record, dict):
            raise AuditVerificationError("RECORD_NOT_OBJECT", idx)

        # バリューフリー検証
        check_value_free(record, idx)

        # アクションとリストの取得
        action = (record.get("action") or record.get("method") or record.get("verb") or "").upper()
        list_name = record.get("list") or record.get("list_name") or "-"
        key_id = record.get("key") or record.get("id") or record.get("item_id") or "-"

        is_create = action in ("CREATE", "POST") or (isinstance(record.get("status"), int) and record.get("status") == 201)

        if is_create and list_name != "-":
            create_counts[list_name] += 1
            if key_id != "-":
                pair = (list_name, key_id)
                if pair in seen_creates:
                    duplicates.append((list_name, key_id, idx))
                seen_creates.add(pair)

    if duplicates:
        first_dup = duplicates[0]
        raise AuditVerificationError("DUPLICATE_KEY_CREATE", first_dup[2], first_dup[0], first_dup[1])

    return {
        "total_lines": len(lines),
        "create_counts": dict(create_counts),
        "total_creates": sum(create_counts.values()),
    }


def main(argv=None):
    """CLIエントリポイント。"""
    parser = argparse.ArgumentParser(description="バリューフリーJSONL監査ログ検証チェッカー")
    parser.add_argument("log_file", type=Path, help="検証対象のJSONL監査ログファイルパス")
    args = parser.parse_args(argv)

    try:
        results = verify_audit_log(args.log_file)
        print("audit-verify: PASS")
        print(f"summary: lines={results['total_lines']} total_creates={results['total_creates']}")
        for list_name, count in sorted(results["create_counts"].items()):
            print(f"creates: list={list_name} count={count}")
        return 0
    except AuditVerificationError as exc:
        print(f"audit-verify: FAIL code={exc.code} line={exc.line_number} list={exc.list_name} key={exc.key_id}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
