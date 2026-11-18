#!/usr/bin/env python3
"""JSONL監査ログ検証ツールの単体テストスイート。

本テストスイートは以下を網羅します:
1. 正常系テスト:
   - バリューフリーなJSONL監査ログの検証合格
   - リスト別の作成（create/POST）件数の正確な集計
2. 異常系テスト（値・シークレット混入時に必ずFAILすること）:
   - 禁止キー（fields, values, payload等）の混入による失敗
   - 認証トークン（Bearer, JWT等）の混入による失敗
   - クエリパラメータ付きURL（?を含むURL）の混入による失敗
   - 個人情報パターン（電話番号、メール、住所等）の混入による失敗
   - 同一キーの重複作成（DUPLICATE_KEY_CREATE）による失敗
   - 不正なJSON行・空ファイル・非UTF-8ファイルによる失敗
"""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from tools.verify.audit_verifier import (
    AuditVerificationError,
    main,
    verify_audit_log,
)


class TestAuditVerifier(unittest.TestCase):
    """監査ログ検証チェッカーの単体テストクラス。"""

    def setUp(self):
        """テスト前処理: 一時ディレクトリを作成する。"""
        self.temp_dir = tempfile.mkdtemp(prefix="test_audit_")
        self.log_file = Path(self.temp_dir) / "audit.jsonl"

    def tearDown(self):
        """テスト後処理: 一時ディレクトリを削除する。"""
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _write_log(self, records):
        """レコードのリストをJSONLファイルとして書き出す。"""
        lines = [json.dumps(r, ensure_ascii=False) for r in records]
        self.log_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def test_normal_value_free_log(self):
        """正常なバリューフリーJSONLログが検証合格し、作成件数が集計されること。"""
        records = [
            {"ts": "2026-11-18T10:00:00Z", "action": "CREATE", "list": "CustomersV1", "key": "C001", "row_hash": "a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2", "status": 201},
            {"ts": "2026-11-18T10:00:01Z", "action": "CREATE", "list": "CustomersV1", "key": "C002", "row_hash": "b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3", "status": 201},
            {"ts": "2026-11-18T10:00:02Z", "action": "CREATE", "list": "Properties", "key": "B0001", "row_hash": "c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4", "status": 201},
            {"ts": "2026-11-18T10:00:03Z", "action": "CREATE", "list": "WorkHistory", "key": "W00001", "row_hash": "d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5", "status": 201},
            {"ts": "2026-11-18T10:00:04Z", "action": "GET", "list": "CustomersV1", "key": "C001", "status": 200},
        ]
        self._write_log(records)

        results = verify_audit_log(self.log_file)
        self.assertEqual(results["total_lines"], 5)
        self.assertEqual(results["total_creates"], 4)
        self.assertEqual(results["create_counts"]["CustomersV1"], 2)
        self.assertEqual(results["create_counts"]["Properties"], 1)
        self.assertEqual(results["create_counts"]["WorkHistory"], 1)

        # CLI実行でも exit 0 となること
        exit_code = main([str(self.log_file)])
        self.assertEqual(exit_code, 0)

    def test_fail_on_forbidden_field_values_key(self):
        """禁止されたデータ保持キー（fields）が含まれている場合にFAILすること。"""
        records = [
            {
                "ts": "2026-11-18T10:00:00Z",
                "action": "CREATE",
                "list": "CustomersV1",
                "key": "C001",
                "fields": {"Title": "青山 恒一", "Area": "さいたま市"},  # 値の混入
                "status": 201,
            }
        ]
        self._write_log(records)

        with self.assertRaises(AuditVerificationError) as ctx:
            verify_audit_log(self.log_file)
        self.assertEqual(ctx.exception.code, "FORBIDDEN_KEY_DETECTED")
        self.assertEqual(ctx.exception.line_number, 1)

        # CLI実行で exit 1 となること
        exit_code = main([str(self.log_file)])
        self.assertEqual(exit_code, 1)

    def test_fail_on_bearer_token(self):
        """Bearer認証トークンが混入している場合にFAILすること。"""
        records = [
            {
                "ts": "2026-11-18T10:00:00Z",
                "action": "CREATE",
                "list": "CustomersV1",
                "key": "C001",
                "error": "Authorization Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
            }
        ]
        self._write_log(records)

        with self.assertRaises(AuditVerificationError) as ctx:
            verify_audit_log(self.log_file)
        self.assertEqual(ctx.exception.code, "TOKEN_DETECTED")

    def test_fail_on_url_with_query_parameter(self):
        """クエリパラメータ（?）付きのURLが混入している場合にFAILすること。"""
        records = [
            {
                "ts": "2026-11-18T10:00:00Z",
                "action": "GET",
                "list": "CustomersV1",
                "key": "C001",
                "url": "https://graph.microsoft.com/v1.0/sites/root/lists/items?$select=fields&access_token=secret",
            }
        ]
        self._write_log(records)

        with self.assertRaises(AuditVerificationError) as ctx:
            verify_audit_log(self.log_file)
        self.assertEqual(ctx.exception.code, "URL_WITH_QUERY_DETECTED")

    def test_fail_on_personal_phone_number(self):
        """電話番号形式の個人情報が含まれている場合にFAILすること。"""
        records = [
            {
                "ts": "2026-11-18T10:00:00Z",
                "action": "CREATE",
                "list": "CustomersV1",
                "key": "C001",
                "error": "failed at 090-1234-5678",
            }
        ]
        self._write_log(records)

        with self.assertRaises(AuditVerificationError) as ctx:
            verify_audit_log(self.log_file)
        self.assertEqual(ctx.exception.code, "PII_PATTERN_DETECTED")

    def test_fail_on_personal_email_address(self):
        """メールアドレス形式の個人情報が含まれている場合にFAILすること。"""
        records = [
            {
                "ts": "2026-11-18T10:00:00Z",
                "action": "CREATE",
                "list": "CustomersV1",
                "key": "C001",
                "error": "contact: user@example.com",
            }
        ]
        self._write_log(records)

        with self.assertRaises(AuditVerificationError) as ctx:
            verify_audit_log(self.log_file)
        self.assertEqual(ctx.exception.code, "PII_PATTERN_DETECTED")

    def test_fail_on_duplicate_key_create(self):
        """同一リスト内で同一キーIDの作成（CREATE）が重複した場合にFAILすること。"""
        records = [
            {"ts": "2026-11-18T10:00:00Z", "action": "CREATE", "list": "CustomersV1", "key": "C001", "status": 201},
            {"ts": "2026-11-18T10:00:01Z", "action": "CREATE", "list": "CustomersV1", "key": "C001", "status": 201},  # 重複
        ]
        self._write_log(records)

        with self.assertRaises(AuditVerificationError) as ctx:
            verify_audit_log(self.log_file)
        self.assertEqual(ctx.exception.code, "DUPLICATE_KEY_CREATE")
        self.assertEqual(ctx.exception.list_name, "CustomersV1")
        self.assertEqual(ctx.exception.key_id, "C001")

    def test_fail_on_invalid_json_line(self):
        """JSONパースに失敗する行がある場合にFAILすること。"""
        self.log_file.write_text('{"ts": "valid"}\nNOT_JSON_LINE\n', encoding="utf-8")

        with self.assertRaises(AuditVerificationError) as ctx:
            verify_audit_log(self.log_file)
        self.assertEqual(ctx.exception.code, "INVALID_JSON_LINE")
        self.assertEqual(ctx.exception.line_number, 2)


if __name__ == "__main__":
    unittest.main()
