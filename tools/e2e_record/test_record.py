"""オフラインE2E結果記録およびバリデーションヘルパーの単体テスト.

- python -I -m unittest discover -s tools/e2e_record -v
- python -I tools/e2e_record/test_record.py
両方の実行方法に対応しています。
"""

from __future__ import annotations

import copy
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# カレントディレクトリまたはパッケージからのインポートフォールバック
try:
    from tools.e2e_record import record
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import record


class TestE2ERecord(unittest.TestCase):
    """E2Eレコード記録・バリデーション・サマリーのテストスイート."""

    def setUp(self) -> None:
        """テスト用のブランクおよび正常データテンプレートを準備する."""
        self.blank_data = record.generate_blank_results()
        # 完全に合格するexecuted状態のデータ
        self.valid_executed_data = {
            "schema_version": 1,
            "issue": 22,
            "site_url": "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox",
            "data_origin": "synthetic",
            "execution": "executed",
            "po_approval_ref": "PO-APPROVED:#22-issuecomment-12345678",
            "items": [
                {
                    "id": f"V{i}",
                    "status": "PASS",
                    "observed_at": "2026-11-17T15:00:00Z",
                    "executor_label": "tester-alpha",
                    "evidence_ref": f"evidence/v{i}.png",
                    "note": f"Verification item V{i} passed successfully.",
                }
                for i in range(1, 25)
            ],
        }

    # =========================================================================
    # 1. テンプレート生成 & ラウンドトリップテスト
    # =========================================================================
    def test_init_to_validate_round_trip(self) -> None:
        """initで生成されたブランクテンプレートがバリデーションを通過することを確認."""
        report = record.validate_results_data(self.blank_data)
        self.assertTrue(report.is_valid)
        self.assertEqual(len(report.errors), 0)
        self.assertEqual(len(report.warnings), 0)
        self.assertEqual(len(self.blank_data["items"]), 24)
        self.assertEqual(self.blank_data["execution"], "not_executed")
        self.assertIsNone(self.blank_data["site_url"])
        self.assertIsNone(self.blank_data["po_approval_ref"])

    # =========================================================================
    # 2. スキーマ検証 (E001)
    # =========================================================================
    def test_error_e001_invalid_schema_metadata(self) -> None:
        """schema_version, issue, data_origin, execution の不正値を検知する (E001)."""
        # schema_version != 1
        data = copy.deepcopy(self.blank_data)
        data["schema_version"] = 2
        report = record.validate_results_data(data)
        self.assertIn("E001", [e.code for e in report.errors])

        # issue != 22
        data = copy.deepcopy(self.blank_data)
        data["issue"] = 99
        report = record.validate_results_data(data)
        self.assertIn("E001", [e.code for e in report.errors])

        # data_origin != synthetic
        data = copy.deepcopy(self.blank_data)
        data["data_origin"] = "production"
        report = record.validate_results_data(data)
        self.assertIn("E001", [e.code for e in report.errors])

        # execution が許容外の値
        data = copy.deepcopy(self.blank_data)
        data["execution"] = "in_progress"
        report = record.validate_results_data(data)
        self.assertIn("E001", [e.code for e in report.errors])

        # ルートが辞書でない
        report = record.validate_results_data(["invalid_list"])
        self.assertIn("E001", [e.code for e in report.errors])

    # =========================================================================
    # 3. items リスト構成・ID網羅性 (E002)
    # =========================================================================
    def test_error_e002_items_integrity(self) -> None:
        """アイテムの欠落、重複、未知IDを検知する (E002)."""
        # 1つ欠落 (V24なし)
        data = copy.deepcopy(self.blank_data)
        data["items"] = data["items"][:-1]
        report = record.validate_results_data(data)
        self.assertIn("E002", [e.code for e in report.errors])

        # 未知のID (V25追加)
        data = copy.deepcopy(self.blank_data)
        data["items"].append(
            {
                "id": "V25",
                "status": "NOT_RUN",
                "observed_at": None,
                "executor_label": None,
                "evidence_ref": None,
                "note": None,
            }
        )
        report = record.validate_results_data(data)
        self.assertIn("E002", [e.code for e in report.errors])

        # ID重複 (V1が2つ)
        data = copy.deepcopy(self.blank_data)
        data["items"][1]["id"] = "V1"
        report = record.validate_results_data(data)
        self.assertIn("E002", [e.code for e in report.errors])

        # itemsがリストでない
        data = copy.deepcopy(self.blank_data)
        data["items"] = "not_a_list"
        report = record.validate_results_data(data)
        self.assertIn("E002", [e.code for e in report.errors])

    # =========================================================================
    # 4. ステータス許容値 (E003)
    # =========================================================================
    def test_error_e003_invalid_status(self) -> None:
        """許容外ステータス値を検知する (E003)."""
        data = copy.deepcopy(self.blank_data)
        data["items"][0]["status"] = "UNKNOWN_STATUS"
        report = record.validate_results_data(data)
        self.assertIn("E003", [e.code for e in report.errors])

    # =========================================================================
    # 5. 誠実性ルール (HONESTY) - not_executed 時の偽装防止 (E004)
    # =========================================================================
    def test_error_e004_honesty_violation_in_not_executed(self) -> None:
        """executionがnot_executedの時にPASSまたはFAILが設定されている場合は改ざんとみなす (E004)."""
        # PASSが設定されている場合
        data = copy.deepcopy(self.blank_data)
        data["items"][0]["status"] = "PASS"
        report = record.validate_results_data(data)
        self.assertIn("E004", [e.code for e in report.errors])

        # FAILが設定されている場合
        data = copy.deepcopy(self.blank_data)
        data["items"][5]["status"] = "FAIL"
        report = record.validate_results_data(data)
        self.assertIn("E004", [e.code for e in report.errors])

        # BLOCKEDおよびNOT_RUNはnot_executedでも許容される
        data = copy.deepcopy(self.blank_data)
        data["items"][0]["status"] = "BLOCKED"
        data["items"][1]["status"] = "NOT_RUN"
        report = record.validate_results_data(data)
        self.assertEqual(len(report.errors), 0)

    # =========================================================================
    # 6. PO承認リファレンス検証 (E005)
    # =========================================================================
    def test_error_e005_po_approval_ref(self) -> None:
        """executedモードにおいてpo_approval_refが欠落または無効な正規表現であることを検知する (E005)."""
        data = copy.deepcopy(self.valid_executed_data)
        # 欠落
        data["po_approval_ref"] = None
        report = record.validate_results_data(data)
        self.assertIn("E005", [e.code for e in report.errors])

        # 不正な形式
        for invalid_ref in [
            "PO-APPROVED",
            "PO-APPROVED:#22",
            "PO-APPROVED:#22-comment-1234",
            "PO-APPROVED:#21-issuecomment-1234",
            "PO-APPROVED:#22-issuecomment-abc",
            "approved by PO on slack",
        ]:
            data["po_approval_ref"] = invalid_ref
            report = record.validate_results_data(data)
            self.assertIn(
                "E005",
                [e.code for e in report.errors],
                f"Failed to reject invalid po_approval_ref: {invalid_ref}",
            )

    # =========================================================================
    # 7. executed時のアイテム必須フィールド検証 (E006)
    # =========================================================================
    def test_error_e006_executed_item_fields_incomplete(self) -> None:
        """executedモードのPASS/FAILアイテムでobserved_at, executor_label, evidence_ref欠落を検知する (E006)."""
        # observed_at 欠落
        data = copy.deepcopy(self.valid_executed_data)
        data["items"][0]["observed_at"] = None
        report = record.validate_results_data(data)
        self.assertIn("E006", [e.code for e in report.errors])

        # observed_at がISO日付でない
        data = copy.deepcopy(self.valid_executed_data)
        data["items"][0]["observed_at"] = "invalid-date-string"
        report = record.validate_results_data(data)
        self.assertIn("E006", [e.code for e in report.errors])

        # executor_label 欠落
        data = copy.deepcopy(self.valid_executed_data)
        data["items"][0]["executor_label"] = ""
        report = record.validate_results_data(data)
        self.assertIn("E006", [e.code for e in report.errors])

        # evidence_ref 欠落
        data = copy.deepcopy(self.valid_executed_data)
        data["items"][0]["evidence_ref"] = None
        report = record.validate_results_data(data)
        self.assertIn("E006", [e.code for e in report.errors])

        # FAILでも同様に3項目が必要
        data = copy.deepcopy(self.valid_executed_data)
        data["items"][0]["status"] = "FAIL"
        data["items"][0]["evidence_ref"] = ""
        report = record.validate_results_data(data)
        self.assertIn("E006", [e.code for e in report.errors])

    # =========================================================================
    # 8. site_url のハード拒絶およびバイパス試行 (E007) - 14パターン以上検証
    # =========================================================================
    def test_error_e007_site_url_hard_denials(self) -> None:
        """デモサイト、テナントルート、スペルミス、userinfo等のバイパス試行を拒絶する (E007)."""
        bypass_attempts = [
            # 1. デモサイト
            "https://nojimak.sharepoint.com/sites/nojima-crm-mock",
            # 2. デモサイト (末尾スラッシュあり)
            "https://nojimak.sharepoint.com/sites/nojima-crm-mock/",
            # 3. テナントルート (スラッシュあり)
            "https://nojimak.sharepoint.com/",
            # 4. テナントルート (スラッシュなし)
            "https://nojimak.sharepoint.com",
            # 5. スペルミス (noijma)
            "https://noijmak.sharepoint.com/sites/nojima-crm-sandbox",
            # 6. スペルミス (パスに含まれる)
            "https://nojimak.sharepoint.com/sites/noijma-crm-sandbox",
            # 7. ユーザー情報混入 (user:pass@)
            "https://admin:secret@nojimak.sharepoint.com/sites/nojima-crm-sandbox",
            # 8. クエリパラメータ混入
            "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox?bypass=true",
            # 9. フラグメント混入
            "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox#anchor",
            # 10. 平文 HTTP
            "http://nojimak.sharepoint.com/sites/nojima-crm-sandbox",
            # 11. カスタムポート番号指定
            "https://nojimak.sharepoint.com:8443/sites/nojima-crm-sandbox",
            # 12. 外部別テナント
            "https://contoso.sharepoint.com/sites/nojima-crm-sandbox",
            # 13. 不正なパス (別サイト)
            "https://nojimak.sharepoint.com/sites/other-sandbox",
            # 14. サブパス拡張
            "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/extra/path",
            # 15. 別スキーム (ftp)
            "ftp://nojimak.sharepoint.com/sites/nojima-crm-sandbox",
        ]

        for url in bypass_attempts:
            data = copy.deepcopy(self.blank_data)
            data["site_url"] = url
            report = record.validate_results_data(data)
            self.assertIn(
                "E007",
                [e.code for e in report.errors],
                f"Bypass URL should have been rejected by E007: {url}",
            )

        # executed モードで site_url が null または空文字の場合も E007
        data = copy.deepcopy(self.valid_executed_data)
        data["site_url"] = None
        report = record.validate_results_data(data)
        self.assertIn("E007", [e.code for e in report.errors])

        # ホスト名の大文字小文字や末尾スラッシュの正規化が許容されることを確認
        data = copy.deepcopy(self.valid_executed_data)
        data["site_url"] = "https://NOJIMAK.sharepoint.com/sites/nojima-crm-sandbox/"
        report = record.validate_results_data(data)
        self.assertEqual(len(report.errors), 0)

    # =========================================================================
    # 9. シークレットスキャン (E008)
    # =========================================================================
    def test_error_e008_secret_scan(self) -> None:
        """Bearer, JWT(eyJ), client_secret, password=, sig=, Cookie:, 40+文字Base64/Hexを検知する (E008)."""
        secret_cases = [
            # Bearer token
            ("note", "Header is Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"),
            ("executor_label", "Bearer secret_token_value_here"),
            # JWT-like eyJ
            ("note", "Token: eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.dummy.signature"),
            # client_secret
            ("note", "The client_secret is exposed in log"),
            ("note", "CLIENT_SECRET=mysecretkey"),
            # password=
            ("note", "login credential password=mypassword123"),
            # sig= (SAS)
            ("note", "blob url https://storage.azure.com/container/blob?sig=randomsasstring"),
            # Cookie:
            ("note", "Cookie: PHPSESSID=abcdef123456"),
            # 40+ char hex blob
            ("note", "Commit hash or hex key: 0123456789abcdef0123456789abcdef01234567"),
            # 40+ char base64 blob
            ("note", "Blob: QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVphYmNkZWZnaGlqa2xtbm9w"),
        ]

        for field, secret_val in secret_cases:
            data = copy.deepcopy(self.valid_executed_data)
            data["items"][0][field] = secret_val
            report = record.validate_results_data(data)
            self.assertIn(
                "E008",
                [e.code for e in report.errors],
                f"Secret pattern should be rejected by E008: {secret_val}",
            )

    # =========================================================================
    # 10. PIIスキャン (メール E009, 電話番号警告 W001)
    # =========================================================================
    def test_pii_email_and_phone(self) -> None:
        """許可ドメイン外のメールアドレスをE009で検知し、電話番号類似をW001(警告)とすること."""
        # 許可されるメールアドレスドメイン
        allowed_emails = [
            "test@example.com",
            "qa@example.org",
            "dev@example.net",
            "mock@example.invalid",
            "sandbox@example.test",
            "user@sub.example.com",
        ]
        for email in allowed_emails:
            data = copy.deepcopy(self.valid_executed_data)
            data["items"][0]["note"] = f"Notification sent to {email}."
            report = record.validate_results_data(data)
            self.assertNotIn("E009", [e.code for e in report.errors])

        # 許可されないメールアドレスドメイン (E009)
        disallowed_emails = [
            "tanaka@nojima.co.jp",
            "admin@gmail.com",
            "user@yahoo.co.jp",
            "tester@sharepoint.com",
        ]
        for email in disallowed_emails:
            data = copy.deepcopy(self.valid_executed_data)
            data["items"][0]["note"] = f"Notification sent to {email}."
            report = record.validate_results_data(data)
            self.assertIn(
                "E009",
                [e.code for e in report.errors],
                f"Disallowed email should trigger E009: {email}",
            )

        # 日本の電話番号類似パターン (W001 警告のみ、エラーにはならない)
        phone_cases = [
            "090-1234-5678",
            "080-9876-5432",
            "03-1234-5678",
            "045-999-8888",
        ]
        for phone in phone_cases:
            data = copy.deepcopy(self.valid_executed_data)
            data["items"][0]["note"] = f"Contact was {phone}"
            report = record.validate_results_data(data)
            self.assertTrue(report.is_valid, "Warnings should not make report invalid")
            self.assertIn(
                "W001",
                [w.code for w in report.warnings],
                f"Phone should trigger W001 warning: {phone}",
            )

    # =========================================================================
    # 11. evidence_ref の検証 (E010)
    # =========================================================================
    def test_error_e010_evidence_ref(self) -> None:
        """ローカル絶対パスや外部URLを拒絶し、リポジトリ内参照や相対パスを許可する (E010)."""
        # 拒絶されるパターン
        invalid_refs = [
            r"C:\screenshots\v1.png",
            r"D:/evidence/test.png",
            "/Users/tanih/Desktop/evidence.png",
            "/home/ubuntu/evidence.png",
            r"\\share\evidence\v1.png",
            "https://external-evidence.com/v1.png",
            "https://github.com/other-org/other-repo/issues/1",
        ]
        for bad_ref in invalid_refs:
            data = copy.deepcopy(self.valid_executed_data)
            data["items"][0]["evidence_ref"] = bad_ref
            report = record.validate_results_data(data)
            self.assertIn(
                "E010",
                [e.code for e in report.errors],
                f"Invalid evidence_ref should be rejected by E010: {bad_ref}",
            )

        # 許可されるパターン
        valid_refs = [
            "evidence/v1.png",
            "docs/evidence_v1.md",
            "#22-issuecomment-123456",
            "https://github.com/tanihidegit/nojima-crm-mock/issues/22#issuecomment-12345",
            "https://github.com/tanihidegit/nojima-crm-mock/pull/10",
        ]
        for good_ref in valid_refs:
            data = copy.deepcopy(self.valid_executed_data)
            data["items"][0]["evidence_ref"] = good_ref
            report = record.validate_results_data(data)
            self.assertNotIn("E010", [e.code for e in report.errors])

    # =========================================================================
    # 12. サマリー表示 (COMPLETE vs INCOMPLETE)
    # =========================================================================
    def test_summary_complete_and_incomplete(self) -> None:
        """executedで24項目PASS時はCOMPLETE、not_executedや未達時はINCOMPLETE."""
        # 全24項目PASS (executed) -> COMPLETE
        summary_md, is_complete = record.build_summary(self.valid_executed_data)
        self.assertTrue(is_complete)
        self.assertIn("COMPLETE", summary_md)
        self.assertIn("| PASS | 24 |", summary_md)

        # 23項目PASS, 1項目FAIL (executed) -> INCOMPLETE
        data = copy.deepcopy(self.valid_executed_data)
        data["items"][0]["status"] = "FAIL"
        summary_md, is_complete = record.build_summary(data)
        self.assertFalse(is_complete)
        self.assertIn("INCOMPLETE (23 PASS / 24)", summary_md)
        self.assertIn("| PASS | 23 |", summary_md)
        self.assertIn("| FAIL | 1 |", summary_md)

        # ブランクデータ (not_executed) -> INCOMPLETE (0 PASS / 24)
        summary_md, is_complete = record.build_summary(self.blank_data)
        self.assertFalse(is_complete)
        self.assertIn("INCOMPLETE (0 PASS / 24)", summary_md)

        # 改ざん: not_executed なのに PASS が設定されていても、PASSと主張しない
        forged_data = copy.deepcopy(self.blank_data)
        forged_data["items"][0]["status"] = "PASS"
        summary_md, is_complete = record.build_summary(forged_data)
        self.assertFalse(is_complete)
        self.assertIn("INCOMPLETE (0 PASS / 24)", summary_md)
        self.assertIn("| PASS | 0 |", summary_md)

    # =========================================================================
    # 13. CLI コマンド統合テスト
    # =========================================================================
    def test_cli_subcommands(self) -> None:
        """CLI の init, validate, summary サブコマンドが正常に動作することを確認."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir) / "test_results.json"

            # 1. init
            with patch("sys.stdout", new_callable=io.StringIO):
                exit_code = record.main(["init", "-o", str(tmp_path)])
            self.assertEqual(exit_code, 0)
            self.assertTrue(tmp_path.exists())

            # 2. validate (ブランクファイル)
            with patch("sys.stdout", new_callable=io.StringIO):
                exit_code = record.main(["validate", str(tmp_path)])
            self.assertEqual(exit_code, 0)

            # 3. summary (ブランクファイル)
            with patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
                exit_code = record.main(["summary", str(tmp_path)])
                self.assertEqual(exit_code, 0)
                output = mock_stdout.getvalue()
                self.assertIn("INCOMPLETE (0 PASS / 24)", output)

            # 4. validate (不正ファイルで exit code 1)
            bad_data = copy.deepcopy(self.blank_data)
            bad_data["execution"] = "executed"  # po_approval_ref missing -> E005, E007
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(bad_data, f)

            with patch("sys.stderr", new_callable=io.StringIO):
                exit_code = record.main(["validate", str(tmp_path)])
            self.assertEqual(exit_code, 1)


if __name__ == "__main__":
    unittest.main()
