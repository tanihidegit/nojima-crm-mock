"""tools/backup/export_lists_dryrun.py の単体テスト(オフライン・標準ライブラリのみ)。

Run: python -I tools/backup/tests/test_export.py
"""
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location(
    "export_lists_dryrun", ROOT / "tools" / "backup" / "export_lists_dryrun.py")
EX = importlib.util.module_from_spec(_spec)
sys.modules["export_lists_dryrun"] = EX
_spec.loader.exec_module(EX)

BOM = "﻿"


class ExportTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.dir = Path(self._td.name)
        self.src = self.dir / "src"
        self.src.mkdir()

    def tearDown(self):
        self._td.cleanup()

    def csv(self, rel, body):
        p = self.src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(BOM + body, encoding="utf-8")

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = EX.main(list(args))
        return rc, out.getvalue(), err.getvalue()

    def test_flat_export_counts_and_columns(self):
        self.csv("customers.csv", "Title,CustomerId\n甲(架空),C1\n乙(架空),C2\n")
        d = EX.run(self.src, [], ["customers"])
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]["count"], 2)
        self.assertEqual(d[0]["columns"], ["Title", "CustomerId"])
        self.assertEqual(d[0]["site"], "mock")

    def test_bom_stripped_and_japanese_preserved(self):
        self.csv("customers.csv", "Title,CustomerId\n株式会社(架空),C1\n")
        d = EX.run(self.src, [], ["customers"])
        self.assertEqual(d[0]["columns"][0], "Title")
        self.assertEqual(d[0]["items"][0]["Title"], "株式会社(架空)")

    def test_sites_layout(self):
        self.csv("siteA/customers.csv", "Title\na\n")
        self.csv("siteB/customers.csv", "Title\nb\nc\n")
        d = EX.run(self.src, ["siteA", "siteB"], ["customers"])
        self.assertEqual([(x["site"], x["count"]) for x in d], [("siteA", 1), ("siteB", 2)])

    def test_discover_all_lists_when_omitted(self):
        self.csv("b.csv", "Title\nx\n")
        self.csv("a.csv", "Title\ny\n")
        d = EX.run(self.src, [], [])
        self.assertEqual([x["list"] for x in d], ["a", "b"])

    def test_dry_run_writes_nothing(self):
        self.csv("a.csv", "Title\nx\n")
        rc, stdout, _ = self.cli("--source-dir", str(self.src), "--lists", "a")
        self.assertEqual(rc, 0)
        self.assertIn("dry-run", stdout)
        self.assertEqual([p.name for p in self.dir.iterdir()], ["src"])

    def test_out_dir_writes_valid_json(self):
        self.csv("a.csv", "Title,N\nx,1\n")
        out = self.dir / "out"
        rc, _, _ = self.cli("--source-dir", str(self.src), "--lists", "a", "--out-dir", str(out))
        self.assertEqual(rc, 0)
        data = json.loads((out / "mock" / "a.json").read_text(encoding="utf-8"))
        self.assertEqual(data["items"], [{"Title": "x", "N": "1"}])
        self.assertEqual(data["count"], 1)

    def test_missing_list_is_error(self):
        self.csv("a.csv", "Title\nx\n")
        rc, _, err = self.cli("--source-dir", str(self.src), "--lists", "nope")
        self.assertEqual(rc, 2)
        self.assertIn("source not found", err)

    def test_missing_site_is_error(self):
        rc, _, err = self.cli("--source-dir", str(self.src), "--sites", "ghost", "--lists", "a")
        self.assertEqual(rc, 2)
        self.assertIn("site dir not found", err)

    def test_missing_source_dir_is_error(self):
        rc, _, err = self.cli("--source-dir", str(self.dir / "none"))
        self.assertEqual(rc, 2)
        self.assertIn("source dir not found", err)

    def test_path_traversal_rejected(self):
        for bad in ("../x", "a/b", "..", "a\\b"):
            with self.assertRaises(EX.ExportError):
                EX.run(self.src, [], [bad])
            with self.assertRaises(EX.ExportError):
                EX.run(self.src, [bad], ["a"])

    def test_split_names_dedupes_and_trims(self):
        self.assertEqual(EX.split_names(" a, b ,a,,c"), ["a", "b", "c"])
        self.assertEqual(EX.split_names(""), [])

    def test_empty_csv_has_zero_items(self):
        self.csv("a.csv", "Title,N\n")
        d = EX.run(self.src, [], ["a"])
        self.assertEqual(d[0]["count"], 0)
        self.assertEqual(d[0]["items"], [])

    def test_default_source_is_repo_sample(self):
        rc, stdout, _ = self.cli("--lists", "customers")
        self.assertEqual(rc, 0)
        self.assertIn("mock/customers:", stdout)

    def test_no_network_modules_imported(self):
        src = (ROOT / "tools" / "backup" / "export_lists_dryrun.py").read_text(encoding="utf-8")
        for mod in ("socket", "urllib", "http", "requests", "subprocess"):
            self.assertNotIn(f"import {mod}", src)


if __name__ == "__main__":
    unittest.main()
