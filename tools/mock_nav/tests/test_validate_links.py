"""tools/mock_nav/validate_links.py の単体テスト(オフライン・標準ライブラリのみ)。

Run: python -I tools/mock_nav/tests/test_validate_links.py
"""
import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location(
    "validate_links", ROOT / "tools" / "mock_nav" / "validate_links.py")
VL = importlib.util.module_from_spec(_spec)
sys.modules["validate_links"] = VL
_spec.loader.exec_module(VL)


class FixtureCase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        (self.root / "docs").mkdir()

    def tearDown(self):
        self._td.cleanup()

    def page(self, rel, body="", ids=""):
        p = self.root / "docs" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"<html><body {ids}>{body}</body></html>", encoding="utf-8")
        return p


class ClassifyTests(unittest.TestCase):
    def test_skip_external_and_absolute(self):
        for raw in ("https://x.example/a", "http://x", "mailto:a@b", "tel:0300000000",
                    "data:image/png;base64,AAA", "javascript:void(0)", "/sites/x", "//cdn.example/x.js", "", "#"):
            self.assertEqual(VL.classify(raw), "skip", raw)

    def test_skip_dynamic(self):
        self.assertEqual(VL.classify("' + i[0] + '"), "skip")
        self.assertEqual(VL.classify("${url}"), "skip")

    def test_relative_and_fragment(self):
        self.assertEqual(VL.classify("a.html"), "relative")
        self.assertEqual(VL.classify("../x/y.md#sec"), "relative")
        self.assertEqual(VL.classify("#detail"), "fragment")


class ScanTests(FixtureCase):
    def test_valid_links_ok(self):
        self.page("a/a.html", '<a href="b.html">b</a>')
        self.page("a/b.html", '<a href="a.html">a</a>')
        rep = VL.scan(self.root)
        self.assertTrue(rep.ok)
        self.assertEqual(rep.errors, [])
        self.assertEqual(rep.warnings, [])
        self.assertEqual(rep.checked, 2)

    def test_broken_link_is_error_with_line(self):
        self.page("a/a.html", '<a href="missing.html">x</a>')
        rep = VL.scan(self.root)
        self.assertFalse(rep.ok)
        self.assertEqual(len(rep.errors), 1)
        self.assertIn("docs/a/a.html:1", rep.errors[0])
        self.assertIn("missing.html", rep.errors[0])

    def test_parent_relative_link_across_dirs(self):
        self.page("x/m/a.html", '<a href="../../y/b.html">b</a>')
        self.page("y/b.html")
        rep = VL.scan(self.root)
        self.assertTrue(rep.ok)
        self.assertEqual(rep.edges["docs/x/m/a.html"], {"docs/y/b.html"})

    def test_src_attributes_checked(self):
        self.page("a.html", '<img src="img/none.png"><script src="app.js"></script>')
        (self.root / "docs" / "app.js").write_text("//", encoding="utf-8")
        rep = VL.scan(self.root)
        self.assertEqual(len(rep.errors), 1)
        self.assertIn("img/none.png", rep.errors[0])

    def test_link_href_stylesheet_checked(self):
        self.page("a.html", '<link rel="stylesheet" href="x.css">')
        self.assertEqual(len(VL.scan(self.root).errors), 1)

    def test_non_html_target_exists_ok(self):
        self.page("a.html", '<a href="NOTE.md">n</a>')
        (self.root / "docs" / "NOTE.md").write_text("# n", encoding="utf-8")
        rep = VL.scan(self.root)
        self.assertTrue(rep.ok)
        self.assertEqual(rep.edges["docs/a.html"], set())

    def test_external_and_dynamic_skipped_not_errors(self):
        self.page("a.html", '<a href="https://example.com/x">e</a><a href="tel:03">t</a>'
                            '<a href="\' + i[0] + \'">d</a><a href="/sites/s">r</a>')
        rep = VL.scan(self.root)
        self.assertTrue(rep.ok)
        self.assertEqual(rep.checked, 0)
        self.assertEqual(rep.skipped, 4)

    def test_orphan_is_warning_not_error(self):
        self.page("a.html", '<a href="b.html">b</a>')
        self.page("b.html")
        rep = VL.scan(self.root)
        self.assertTrue(rep.ok)
        self.assertEqual(rep.warnings, ["docs/a.html: どの HTML からも参照されていない(孤立)"])

    def test_self_link_does_not_count_as_reference(self):
        self.page("a.html", '<a href="a.html">self</a>')
        rep = VL.scan(self.root)
        self.assertEqual(len(rep.warnings), 1)

    def test_same_file_fragment(self):
        self.page("a.html", '<a href="#ok">1</a><a href="#nope">2</a><div id="ok"></div>')
        rep = VL.scan(self.root)
        self.assertEqual(len(rep.errors), 1)
        self.assertIn("#nope", rep.errors[0])

    def test_cross_file_fragment(self):
        self.page("a.html", '<a href="b.html#s1">1</a><a href="b.html#zz">2</a>')
        self.page("b.html", '<h2 id="s1">x</h2>')
        rep = VL.scan(self.root)
        self.assertEqual(len(rep.errors), 1)
        self.assertIn("#zz", rep.errors[0])

    def test_query_and_fragment_stripped_for_existence(self):
        self.page("a.html", '<a href="b.html?x=1">1</a>')
        self.page("b.html")
        self.assertTrue(VL.scan(self.root).ok)

    def test_escape_outside_repo_is_error(self):
        self.page("a.html", '<a href="../../../../outside.html">o</a>')
        rep = VL.scan(self.root)
        self.assertFalse(rep.ok)


class BaselineTests(FixtureCase):
    def test_known_broken_not_failing(self):
        self.page("a.html", '<a href="gone.html">x</a>')
        rep = VL.scan(self.root, baseline={("docs/a.html", "gone.html")})
        self.assertTrue(rep.ok)
        self.assertEqual(len(rep.known), 1)

    def test_stale_baseline_entry_fails(self):
        self.page("a.html", "")
        rep = VL.scan(self.root, baseline={("docs/a.html", "gone.html")})
        self.assertFalse(rep.ok)
        self.assertIn("known_broken.txt", rep.errors[0])

    def test_load_baseline_parses_tsv_and_comments(self):
        p = self.root / "b.txt"
        p.write_text("# c\n\ndocs/a.html\tx.html\n", encoding="utf-8")
        self.assertEqual(VL.load_baseline(p), {("docs/a.html", "x.html")})
        self.assertEqual(VL.load_baseline(self.root / "none.txt"), set())


class DocsAndCliTests(FixtureCase):
    def test_render_is_deterministic_and_lists_files(self):
        self.page("home/mocks/home_v2.html", '<a href="l.html">l</a>')
        self.page("home/mocks/l.html", '<a href="../d.html">d</a>')
        self.page("home/d.html")
        rep = VL.scan(self.root)
        self.assertEqual(VL.render_inventory(rep), VL.render_inventory(VL.scan(self.root)))
        inv = VL.render_inventory(rep)
        self.assertIn("HTML ファイル数: 3", inv)
        m = VL.render_map(rep)
        self.assertIn("ホップ 2", m)
        self.assertIn("```mermaid", m)
        self.assertNotIn("http", m)        # 外部 CDN を使わない

    def test_cli_exit_codes(self):
        self.page("a.html", '<a href="b.html">b</a>')
        self.page("b.html", '<a href="a.html">a</a>')
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = VL.main(["--root", str(self.root), "--baseline", str(self.root / "none")])
        self.assertEqual(rc, 0)
        self.page("c.html", '<a href="zz.html">z</a>')
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = VL.main(["--root", str(self.root), "--baseline", str(self.root / "none")])
        self.assertEqual(rc, 1)
        self.assertIn("ERROR:", out.getvalue())

    def test_cli_strict_fails_on_warning(self):
        self.page("a.html", "")
        args = ["--root", str(self.root), "--baseline", str(self.root / "none")]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(VL.main(args), 0)
            self.assertEqual(VL.main(args + ["--strict"]), 1)

    def test_write_docs_creates_files(self):
        self.page("a.html", "")
        with contextlib.redirect_stdout(io.StringIO()):
            VL.main(["--root", str(self.root), "--baseline", str(self.root / "none"), "--write-docs"])
        self.assertTrue((self.root / "docs" / "mock_nav" / "MOCK_INVENTORY.md").exists())
        self.assertTrue((self.root / "docs" / "mock_nav" / "NAVIGATION_MAP.md").exists())


class RepoIntegrationTests(unittest.TestCase):
    """実リポジトリの docs/**/*.html に対する統合テスト(新規リンク切れ・baseline 陳腐化で失敗)。"""

    @classmethod
    def setUpClass(cls):
        cls.rep = VL.scan(ROOT, baseline=VL.load_baseline(VL.BASELINE))

    def test_no_new_broken_links(self):
        self.assertEqual(self.rep.errors, [], "\n".join(self.rep.errors))

    def test_scans_all_mock_html(self):
        self.assertGreaterEqual(len(self.rep.html_files), 30)
        for d in ("home", "dashboard", "karte", "analytics", "sales_activity"):
            self.assertTrue(any(f.startswith(f"docs/{d}/") for f in self.rep.html_files), d)

    def test_home_reaches_landings_and_dashboards(self):
        dist = VL._levels(self.rep, VL.HOME_ENTRY)
        for t in ("docs/home/mocks/landing_sales.html", "docs/dashboard/mock/dashboard_sales.html"):
            self.assertIn(t, dist)

    def test_generated_docs_are_up_to_date(self):
        for name, fn in (("MOCK_INVENTORY.md", VL.render_inventory), ("NAVIGATION_MAP.md", VL.render_map)):
            on_disk = (ROOT / "docs" / "mock_nav" / name).read_text(encoding="utf-8")
            self.assertEqual(on_disk, fn(self.rep), f"{name} が古い: --write-docs で再生成してください")


if __name__ == "__main__":
    unittest.main()
