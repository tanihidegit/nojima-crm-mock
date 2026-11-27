"""Regression tests for the terminology scanner and CLI behavior."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

MODULE = Path(__file__).resolve().parents[1] / "check_terms.py"
SPEC = importlib.util.spec_from_file_location("check_terms", MODULE)
check_terms = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = check_terms
SPEC.loader.exec_module(check_terms)


class CheckTermsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.docs = self.root / "docs"
        (self.docs / "glossary").mkdir(parents=True)
        (self.docs / "guide").mkdir()
        self.terms = self.docs / "glossary/CANONICAL_TERMS.md"
        self.terms.write_text(
            "| 公式用語 | 類義語（NG） | 定義 | 例文 | 関連リンク |\n"
            "|---|---|---|---|---|\n"
            "| 顧客 | お客様、`Client` | CRMの利用対象 | 顧客を確認する | guide.md |\n",
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp.cleanup()

    def write(self, relative, content):
        path = self.docs / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_loads_aliases_from_markdown_table(self):
        self.assertEqual(check_terms.load_terms(self.terms), [("お客様", "顧客"), ("Client", "顧客")])

    def test_detects_japanese_alias(self):
        self.write("guide/a.md", "お客様へ連絡します。")
        self.assertEqual(len(check_terms.scan(self.root, self.terms)), 1)

    def test_detects_english_alias_case_insensitively(self):
        self.write("guide/a.md", "client record")
        hits = check_terms.scan(self.root, self.terms)
        self.assertEqual([(h.term, h.canonical) for h in hits], [("Client", "顧客")])

    def test_english_alias_requires_word_boundary(self):
        self.write("guide/a.md", "Clientele experience")
        self.assertEqual(check_terms.scan(self.root, self.terms), [])

    def test_scans_html_text(self):
        self.write("guide/a.html", "<p>お客様を検索</p>")
        self.assertEqual(check_terms.scan(self.root, self.terms)[0].path, "docs/guide/a.html")

    def test_does_not_scan_other_extensions(self):
        self.write("guide/a.txt", "お客様")
        self.assertEqual(check_terms.scan(self.root, self.terms), [])

    def test_excludes_canonical_terms_file(self):
        self.assertEqual(check_terms.scan(self.root, self.terms), [])

    def test_excludes_audit_report(self):
        self.write("glossary/TERM_AUDIT_1127.md", "お客様")
        self.assertEqual(check_terms.scan(self.root, self.terms), [])

    def test_reports_line_number_and_relative_path(self):
        self.write("guide/a.md", "first\nお客様")
        hit = check_terms.scan(self.root, self.terms)[0]
        self.assertEqual((hit.path, hit.line), ("docs/guide/a.md", 2))

    def test_report_has_file_summary(self):
        self.write("guide/a.md", "お客様")
        report = check_terms.render_report(check_terms.scan(self.root, self.terms))
        self.assertIn("違反件数: **1**", report)
        self.assertIn("docs/guide/a.md", report)

    def test_report_notes_no_violations(self):
        self.write("guide/a.md", "顧客を確認します。")
        self.assertIn("違反はありません", check_terms.render_report(check_terms.scan(self.root, self.terms)))

    def test_default_cli_is_advisory(self):
        self.write("guide/a.md", "お客様")
        self.assertEqual(check_terms.main(["--root", str(self.root), "--terms", str(self.terms)]), 0)

    def test_strict_cli_fails_on_violation(self):
        self.write("guide/a.md", "お客様")
        self.assertEqual(check_terms.main(["--root", str(self.root), "--terms", str(self.terms), "--strict"]), 1)


if __name__ == "__main__":
    unittest.main()
