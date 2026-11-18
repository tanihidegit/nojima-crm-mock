#!/usr/bin/env python3
"""Tests for Karte Bundle & Deterministic Builder (Issue #60 / #22).

検証項目:
1. 決定論的ビルド検証 (2回ビルドして同一バイト・同一SHA-256)
2. バンドルHTMLに対する既存テストの完全通過 (karte 27 tests + sp_rest 15 tests)
3. 変異テスト: 書込み動詞 (fetch POST, PUT, DELETE, PATCH, MERGE, X-HTTP-Method) 注入時のビルド拒否
4. 変異テスト: 未承認絶対URL (外部CDNや別テナント等) 注入時のビルド拒否
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
BUILD_SCRIPT = HERE / "build.py"
SRC_HTML = REPO_ROOT / "mock" / "customer_karte" / "index.html"
SRC_JS = REPO_ROOT / "mock" / "customer_karte" / "sp_rest_client.js"
TEST_KARTE_PY = REPO_ROOT / "mock" / "customer_karte" / "test_karte.py"
TEST_SP_REST_PY = REPO_ROOT / "mock" / "customer_karte" / "test_sp_rest.py"


class KarteBundleTests(unittest.TestCase):
    """バンドラーの決定論性、セキュリティガード、既存テスト互換性検証"""

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="karte_bundle_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_deterministic_build_twice(self):
        """2回ビルドを実行した際に、バイト列およびSHA-256チェックサムが完全に一致すること"""
        out1 = Path(self.tmp_dir) / "bundle1.html"
        out2 = Path(self.tmp_dir) / "bundle2.html"

        # 1回目のビルド
        r1 = subprocess.run(
            [sys.executable, str(BUILD_SCRIPT), "--out", str(out1), "--html", str(SRC_HTML), "--js", str(SRC_JS)],
            capture_output=True, encoding="utf-8", errors="replace", check=True
        )
        # 2回目のビルド
        r2 = subprocess.run(
            [sys.executable, str(BUILD_SCRIPT), "--out", str(out2), "--html", str(SRC_HTML), "--js", str(SRC_JS)],
            capture_output=True, encoding="utf-8", errors="replace", check=True
        )

        # 標準出力から SHA-256 を抽出
        sha1 = [line for line in r1.stdout.splitlines() if "SHA-256:" in line][0].split("SHA-256:")[1].strip()
        sha2 = [line for line in r2.stdout.splitlines() if "SHA-256:" in line][0].split("SHA-256:")[1].strip()

        self.assertEqual(sha1, sha2, "2回のビルドでSHA-256チェックサムが一致しません")
        self.assertEqual(out1.read_bytes(), out2.read_bytes(), "2回のビルドで出力バイト列が完全に一致しません")

    def test_all_existing_tests_pass_against_bundled_file(self):
        """バンドルされた単一HTMLファイルに対して、既存の27 karte tests + 15 sp_rest testsがすべてパスすること"""
        bundled_out = Path(self.tmp_dir) / "bundled.html"
        subprocess.run(
            [sys.executable, str(BUILD_SCRIPT), "--out", str(bundled_out)],
            capture_output=True, encoding="utf-8", errors="replace", check=True
        )
        self.assertTrue(bundled_out.exists())

        test_env = os.environ.copy()
        test_env["CRM_KARTE_HTML"] = str(bundled_out.resolve())

        # 1. sp_rest tests (15 tests)
        r_sp = subprocess.run(
            [sys.executable, "-I", str(TEST_SP_REST_PY)],
            capture_output=True, encoding="utf-8", errors="replace", env=test_env
        )
        self.assertEqual(
            r_sp.returncode, 0,
            f"test_sp_rest.py failed against bundled HTML:\nSTDOUT:\n{r_sp.stdout}\nSTDERR:\n{r_sp.stderr}"
        )
        self.assertIn("Ran 15 tests", r_sp.stderr)
        self.assertIn("OK", r_sp.stderr)

        # 2. karte tests (27 tests)
        r_karte = subprocess.run(
            [sys.executable, "-I", str(TEST_KARTE_PY)],
            capture_output=True, encoding="utf-8", errors="replace", env=test_env
        )
        self.assertEqual(
            r_karte.returncode, 0,
            f"test_karte.py failed against bundled HTML:\nSTDOUT:\n{r_karte.stdout}\nSTDERR:\n{r_karte.stderr}"
        )
        self.assertIn("Ran 27 tests", r_karte.stderr)
        self.assertIn("OK", r_karte.stderr)

    def test_mutation_inject_write_verb_refuses_build(self):
        """変異テスト: fetch POST 等の書込み動詞が注入された場合、ビルドが拒否されること"""
        mutant_js = Path(self.tmp_dir) / "mutant_client.js"
        mutant_out = Path(self.tmp_dir) / "mutant.html"

        # fetch POST の注入
        write_verbs_to_test = [
            "fetch('/api', { method: 'POST' });",
            "fetch('/api', { method: 'PUT' });",
            "fetch('/api', { method: 'PATCH' });",
            "fetch('/api', { method: 'DELETE' });",
            "fetch('/api', { method: 'MERGE' });",
            "headers['X-HTTP-Method'] = 'MERGE';",
        ]

        for payload in write_verbs_to_test:
            mutant_content = SRC_JS.read_text(encoding="utf-8") + f"\n// injected mutation\n{payload}\n"
            mutant_js.write_text(mutant_content, encoding="utf-8")

            r = subprocess.run(
                [sys.executable, str(BUILD_SCRIPT), "--out", str(mutant_out), "--html", str(SRC_HTML), "--js", str(mutant_js)],
                capture_output=True, encoding="utf-8", errors="replace"
            )
            self.assertNotEqual(
                r.returncode, 0,
                f"ビルドが書込み動詞 '{payload}' を検知して拒否すべきですが、成功してしまいました"
            )
            self.assertIn("BUILD FAILED (Security Error)", r.stderr)
            self.assertIn("禁止された書込み動詞またはヘッダーを検出しました", r.stderr)

    def test_mutation_inject_unapproved_url_refuses_build(self):
        """変異テスト: 承認されていない絶対URLが注入された場合、ビルドが拒否されること"""
        mutant_js = Path(self.tmp_dir) / "mutant_url_client.js"
        mutant_out = Path(self.tmp_dir) / "mutant_url.html"

        unapproved_urls = [
            "https://evil-tenant.sharepoint.com/sites/leak",
            "http://insecure-http.com/api",
            "https://cdn.jsdelivr.net/npm/malicious@1.0.0/dist.js",
        ]

        for url in unapproved_urls:
            mutant_content = SRC_JS.read_text(encoding="utf-8") + f"\nvar extUrl = '{url}';\n"
            mutant_js.write_text(mutant_content, encoding="utf-8")

            r = subprocess.run(
                [sys.executable, str(BUILD_SCRIPT), "--out", str(mutant_out), "--html", str(SRC_HTML), "--js", str(mutant_js)],
                capture_output=True, encoding="utf-8", errors="replace"
            )
            self.assertNotEqual(
                r.returncode, 0,
                f"ビルドが未承認URL '{url}' を検知して拒否すべきですが、成功してしまいました"
            )
            self.assertIn("BUILD FAILED (Security Error)", r.stderr)
            self.assertIn("許可されていない絶対URLを検出しました", r.stderr)


if __name__ == "__main__":
    unittest.main()
