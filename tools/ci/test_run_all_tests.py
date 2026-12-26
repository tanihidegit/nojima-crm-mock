"""Unit tests and mutant checks for tools/ci/run_all_tests.py.

Verifies:
  1. Nonzero test requirement: zero tests or neutered empty scripts fail.
  2. Missing suite requirement: missing suites fail by default (clean run on main is honest).
  3. Skips: unexpected skips fail; allowed skips (karte) are visibly reported as SKIP.
  4. Script checks: require declared assertion string in output.
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# Add repo root to sys.path
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.ci.run_all_tests import SUITES, Suite, evaluate_suite, parse_suite_output, run_suite


class TestRunAllTests(unittest.TestCase):
    """tools/ci/run_all_tests.py の単体テストおよび変異体テスト。"""

    def setUp(self):
        self.default_suite = Suite(name="mock_test", path="mock/path.py", kind="unittest", min_tests=1)
        self.skip_allowed_suite = Suite(name="mock_karte", path="mock/karte.py", kind="unittest", min_tests=1, allow_skip=True)
        self.script_suite = Suite(name="mock_script", path="mock/script.py", kind="script_check", script_assertion="RESULT: PASS")

    def test_parse_suite_output(self):
        # 複数テスト
        n, sk = parse_suite_output("Ran 12 tests in 0.05s\n\nOK\n")
        self.assertEqual(n, 12)
        self.assertEqual(sk, 0)

        # 単一テスト
        n, sk = parse_suite_output("Ran 1 test in 0.01s\n\nOK\n")
        self.assertEqual(n, 1)
        self.assertEqual(sk, 0)

        # スキップあり
        n, sk = parse_suite_output("Ran 8 tests in 0.02s\n\nOK (skipped=3)\n")
        self.assertEqual(n, 8)
        self.assertEqual(sk, 3)

        # カウントなし
        n, sk = parse_suite_output("Hello world\n")
        self.assertIsNone(n)
        self.assertEqual(sk, 0)

    def test_evaluate_unittest_pass(self):
        out = "Ran 5 tests in 0.01s\n\nOK\n"
        res, detail, is_fail, is_sk = evaluate_suite(self.default_suite, exists=True, rc=0, out=out)
        self.assertEqual(res, "PASS")
        self.assertEqual(detail, "5 tests")
        self.assertFalse(is_fail)
        self.assertFalse(is_sk)

    def test_evaluate_unittest_zero_tests_fail(self):
        """0件テストのスクリプトは PASS ではなく必ず FAIL すること (CI bypass 防止)。"""
        out = "Ran 0 tests in 0.000s\n\nOK\n"
        res, detail, is_fail, is_sk = evaluate_suite(self.default_suite, exists=True, rc=0, out=out)
        self.assertEqual(res, "FAIL")
        self.assertIn("below declared minimum", detail)
        self.assertTrue(is_fail)
        self.assertFalse(is_sk)

    def test_evaluate_unittest_no_count_fail(self):
        """unittest カウントが出力されない空/改ざんスクリプトは FAIL すること。"""
        out = "Process finished with exit code 0\n"
        res, detail, is_fail, is_sk = evaluate_suite(self.default_suite, exists=True, rc=0, out=out)
        self.assertEqual(res, "FAIL")
        self.assertIn("no unittest count reported", detail)
        self.assertTrue(is_fail)

    def test_evaluate_unittest_below_min_tests_fail(self):
        """宣言された最小テスト数 min_tests を下回る場合は FAIL すること。"""
        suite_strict = Suite(name="strict", path="strict.py", kind="unittest", min_tests=10)
        out = "Ran 5 tests in 0.01s\n\nOK\n"
        res, detail, is_fail, is_sk = evaluate_suite(suite_strict, exists=True, rc=0, out=out)
        self.assertEqual(res, "FAIL")
        self.assertIn("below declared minimum 10", detail)
        self.assertTrue(is_fail)

    def test_evaluate_unittest_exit_nonzero_fail(self):
        out = "Ran 3 tests in 0.01s\n\nFAILED (failures=1)\n"
        res, detail, is_fail, is_sk = evaluate_suite(self.default_suite, exists=True, rc=1, out=out)
        self.assertEqual(res, "FAIL")
        self.assertIn("exit=1", detail)
        self.assertTrue(is_fail)

    def test_evaluate_unittest_unexpected_skip_fail(self):
        """allow_skip=False のスイートで skip が発生した場合は FAIL すること。"""
        out = "Ran 5 tests in 0.01s\n\nOK (skipped=1)\n"
        res, detail, is_fail, is_sk = evaluate_suite(self.default_suite, exists=True, rc=0, out=out)
        self.assertEqual(res, "FAIL")
        self.assertIn("UNEXPECTED skipped", detail)
        self.assertTrue(is_fail)

    def test_evaluate_unittest_allowed_skip_visible(self):
        """allow_skip=True のスイートで skip が発生した場合は SKIP と判定され件数が表示されること。"""
        out = "Ran 5 tests in 0.01s\n\nOK (skipped=2)\n"
        res, detail, is_fail, is_sk = evaluate_suite(self.skip_allowed_suite, exists=True, rc=0, out=out)
        self.assertEqual(res, "SKIP")
        self.assertIn("2 skipped (browser/env unavailable)", detail)
        self.assertFalse(is_fail)
        self.assertTrue(is_sk)

    def test_evaluate_missing_suite_fails_by_default(self):
        """スイートファイルが存在しない場合、デフォルトでは必ず FAIL すること (main での正直な CI)。"""
        res, detail, is_fail, is_sk = evaluate_suite(self.default_suite, exists=False, rc=None, out="", allow_missing=False)
        self.assertEqual(res, "FAIL")
        self.assertIn("missing", detail)
        self.assertTrue(is_fail)
        self.assertFalse(is_sk)

    def test_evaluate_missing_suite_skips_when_allowed(self):
        """--allow-missing が明示された場合のみ SKIP となること。"""
        res, detail, is_fail, is_sk = evaluate_suite(self.default_suite, exists=False, rc=None, out="", allow_missing=True)
        self.assertEqual(res, "SKIP")
        self.assertEqual(detail, "missing")
        self.assertFalse(is_fail)
        self.assertTrue(is_sk)

    def test_evaluate_script_check_pass(self):
        out = "Processing views...\nRESULT: PASS\n"
        res, detail, is_fail, is_sk = evaluate_suite(self.script_suite, exists=True, rc=0, out=out)
        self.assertEqual(res, "PASS")
        self.assertEqual(detail, "script check")
        self.assertFalse(is_fail)

    def test_evaluate_script_check_missing_assertion_fail(self):
        """script_check が exit 0 で終了しても、宣言されたアサーションを出力しない場合は FAIL すること。"""
        out = "Processing views...\nCompleted successfully.\n"
        res, detail, is_fail, is_sk = evaluate_suite(self.script_suite, exists=True, rc=0, out=out)
        self.assertEqual(res, "FAIL")
        self.assertIn("missing assertion: 'RESULT: PASS'", detail)
        self.assertTrue(is_fail)

    def test_evaluate_script_check_exit_nonzero_fail(self):
        out = "Processing views...\nRESULT: PASS\nError occurred!\n"
        res, detail, is_fail, is_sk = evaluate_suite(self.script_suite, exists=True, rc=1, out=out)
        self.assertEqual(res, "FAIL")
        self.assertIn("exit=1", detail)
        self.assertTrue(is_fail)

    def test_terminology_check_is_registered_as_warning_only(self):
        suite = next(s for s in SUITES if s.name == "terminology_check")
        self.assertEqual(suite.path, "tools/terminology/check_terms.py")
        self.assertTrue(suite.warning_only)

    def test_mutant_e2e_empty_script_fails(self):
        """変異体テスト: 空のスクリプト（exit 0 だがテスト出力なし）を実行して FAIL することを確認。"""
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as f:
            f.write("# empty no-op file\nimport sys\nsys.exit(0)\n")
            temp_path = f.name
        try:
            rel_path = Path(temp_path).relative_to(ROOT)
        except ValueError:
            # tempfile が別ドライブ等の場合
            rel_path = Path(temp_path)

        try:
            rc, out = run_suite(str(rel_path))
            self.assertEqual(rc, 0)
            suite = Suite(name="mutant_empty", path=str(rel_path), kind="unittest", min_tests=1)
            res, detail, is_fail, _ = evaluate_suite(suite, exists=True, rc=rc, out=out)
            self.assertEqual(res, "FAIL")
            self.assertTrue(is_fail)
        finally:
            Path(temp_path).unlink(missing_ok=True)

    def test_mutant_e2e_zero_test_unittest_fails(self):
        """変異体テスト: 0件テストを実行し exit 0 で終了する unittest を実行して FAIL することを確認。"""
        content = (
            "import unittest\n"
            "import sys\n"
            "runner = unittest.TextTestRunner(stream=sys.stderr)\n"
            "suite = unittest.TestSuite()\n"
            "runner.run(suite)\n"
            "sys.exit(0)\n"
        )
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as f:
            f.write(content)
            temp_path = f.name
        try:
            rel_path = Path(temp_path).relative_to(ROOT)
        except ValueError:
            rel_path = Path(temp_path)

        try:
            rc, out = run_suite(str(rel_path))
            self.assertEqual(rc, 0)
            suite = Suite(name="mutant_zero", path=str(rel_path), kind="unittest", min_tests=1)
            res, detail, is_fail, _ = evaluate_suite(suite, exists=True, rc=rc, out=out)
            self.assertEqual(res, "FAIL")
            self.assertTrue(is_fail)
            self.assertIn("below declared minimum", detail)
        finally:
            Path(temp_path).unlink(missing_ok=True)

    def test_aggregate_runner_disables_optional_browser_tests(self):
        """CI aggregate runs must not hang on an unusable hosted Edge profile."""
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as f:
            f.write("import os\nprint(os.environ.get('CRM_SKIP_BROWSER_TESTS'))\n")
            temp_path = f.name
        try:
            rel_path = Path(temp_path)
            rc, out = run_suite(str(rel_path))
            self.assertEqual(rc, 0)
            self.assertIn("1", out)
        finally:
            Path(temp_path).unlink(missing_ok=True)

    # tools/ 配下のテストファイルは SUITES に登録するか、理由付きで除外しなければならない。
    # 未登録だと CI で一度も実行されないまま陳腐化する（powerapps equipment / watchdog 等が実際に漏れていた）。
    UNREGISTERED_ALLOWLIST = {
        "tools/e2e/integration_test.py": "unittest ではない統合スクリプト（tools/e2e/tests 側で検証）",
    }

    def test_every_tools_test_file_is_registered(self):
        registered = {s.path for s in SUITES}
        found = set()
        for p in (ROOT / "tools").rglob("*.py"):
            rel = p.relative_to(ROOT).as_posix()
            in_tests_dir = "/tests/" in rel and p.name.startswith("test_")
            if in_tests_dir or (p.name.startswith("test_") and p.parent.name != "tests"):
                if "/fixtures/" in rel or "__pycache__" in rel:
                    continue
                found.add(rel)
        missing = sorted(f for f in found - registered if f not in self.UNREGISTERED_ALLOWLIST)
        self.assertEqual([], missing, "SUITES に未登録のテストファイル（tools/ci/run_all_tests.py に追加すること）")

    def test_registered_suites_exist_and_are_unique(self):
        names = [s.name for s in SUITES]
        paths = [s.path for s in SUITES]
        self.assertEqual(len(names), len(set(names)), "suite 名が重複")
        self.assertEqual(len(paths), len(set(paths)), "suite パスが重複")


if __name__ == "__main__":
    unittest.main()
