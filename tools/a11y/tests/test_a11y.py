"""Unit tests for the dependency-free HTML accessibility audit."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

MODULE_PATH = Path(__file__).resolve().parents[1] / "check_a11y.py"
SPEC = importlib.util.spec_from_file_location("check_a11y", MODULE_PATH)
a11y = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(a11y)


class A11yAuditTests(unittest.TestCase):
    def audit(self, html):
        parser = a11y.AuditParser("docs/sample.html")
        parser.feed(html)
        parser.close()
        return parser.violations

    def codes(self, html):
        return {v["code"] for v in self.audit(html)}

    def test_image_without_alt_is_reported(self):
        self.assertIn("img-alt-missing", self.codes('<img src="x.png">'))

    def test_empty_alt_is_allowed_for_decorative_image(self):
        self.assertNotIn("img-alt-missing", self.codes('<img src="x.png" alt="">'))

    def test_button_without_aria_label_is_reported(self):
        self.assertIn("button-aria-label-missing", self.codes("<button>OK</button>"))

    def test_button_with_aria_label_passes_check(self):
        self.assertNotIn("button-aria-label-missing", self.codes('<button aria-label="閉じる"></button>'))

    def test_heading_skip_is_reported(self):
        self.assertIn("heading-level-skip", self.codes("<h1>One</h1><h3>Three</h3>"))

    def test_sequential_headings_pass(self):
        self.assertNotIn("heading-level-skip", self.codes("<h1>One</h1><h2>Two</h2>"))

    def test_low_inline_contrast_is_reported(self):
        self.assertIn("inline-contrast-low", self.codes('<p style="color:#777;background-color:#888">Text</p>'))

    def test_good_inline_contrast_passes(self):
        self.assertNotIn("inline-contrast-low", self.codes('<p style="color:#000;background-color:#fff">Text</p>'))

    def test_positive_tabindex_is_reported(self):
        self.assertIn("positive-tabindex", self.codes('<div tabindex="2">x</div>'))

    def test_zero_tabindex_is_not_reported(self):
        self.assertNotIn("positive-tabindex", self.codes('<div tabindex="0">x</div>'))

    def test_click_only_div_is_reported(self):
        self.assertIn("click-without-keyboard", self.codes('<div onclick="go()">Go</div>'))

    def test_click_with_keyboard_handler_passes_check(self):
        self.assertNotIn("click-without-keyboard", self.codes('<div onclick="go()" onkeydown="go()">Go</div>'))

    def test_native_button_click_is_keyboard_operable(self):
        self.assertNotIn("click-without-keyboard", self.codes('<button onclick="go()">Go</button>'))

    def test_missing_landmarks_are_listed(self):
        items = self.audit("<p>Hello</p>")
        found = {v.get("landmark") for v in items if v["code"] == "landmark-missing"}
        self.assertEqual(found, {"nav", "main", "header", "footer"})

    def test_present_landmark_is_not_reported_missing(self):
        items = self.audit("<main>Content</main>")
        found = {v.get("landmark") for v in items if v["code"] == "landmark-missing"}
        self.assertNotIn("main", found)

    def test_recursively_scans_html_and_ignores_other_extensions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "docs" / "nested").mkdir(parents=True)
            (root / "docs" / "nested" / "page.html").write_text("<img>", encoding="utf-8")
            (root / "docs" / "note.txt").write_text("<img>", encoding="utf-8")
            files, violations = a11y.scan_html(root)
            self.assertEqual(len(files), 1)
            self.assertIn("img-alt-missing", {v["code"] for v in violations})

    def test_report_includes_totals_and_limitations(self):
        files = [Path("docs/sample.html")]
        markdown = a11y.markdown_report(files, self.audit("<img>"))
        self.assertIn("対象 HTML: 1 ファイル", markdown)
        self.assertIn("外部 CSS", markdown)


if __name__ == "__main__":
    unittest.main(verbosity=2)
