"""物件分析ダッシュボード(dash_live_properties.html)の単体テスト。

標準ライブラリのみ・通信なし。実行: python -I docs/dashboard/live/tests/test_properties_dashboard.py
"""
import collections
import csv
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest

LIVE = Path(__file__).resolve().parents[1]
ROOT = LIVE.parents[2]
DATA = LIVE / "data"
PAGE = LIVE / "dash_live_properties.html"
SAMPLE = ROOT / "provisioning" / "sample"

sys.path.insert(0, str(LIVE))
import build_properties  # noqa: E402


def csv_rows(name):
    with (SAMPLE / f"{name}.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def embedded():
    html = PAGE.read_text(encoding="utf-8")
    m = re.search(r'<script id="live-data" type="application/json">(.*?)</script>', html, re.S)
    return json.loads(m.group(1).replace("<\\/", "</"))


class PropertiesData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads((DATA / "properties.json").read_text(encoding="utf-8"))
        cls.src = csv_rows("properties")

    def test_30_rows(self):
        self.assertEqual(len(self.rows), 30)

    def test_matches_ssot_csv(self):
        for s, r in zip(self.src, self.rows):
            self.assertEqual((r["PropertyId"], r["CustomerId"], r["City"], r["BuildingType"], r["BuiltYear"]),
                             (s["PropertyId"], s["Customer"], s["City"], s["BuildingType"], s["BuiltYear"]))

    def test_json_is_up_to_date(self):
        self.assertEqual((DATA / "properties.json").read_text(encoding="utf-8").replace("\r\n", "\n"),
                         build_properties.json_text(build_properties.convert()))

    def test_json_matches_existing_build_py_output(self):
        import build  # 既存 build.py(無変更)の出力と同一
        self.assertEqual(build_properties.convert(), build.convert()["properties"])

    def test_building_types_within_schema(self):
        schema = json.dumps(json.loads((ROOT / "provisioning" / "schema" / "lists.json").read_text(encoding="utf-8")),
                            ensure_ascii=False)
        for r in self.rows:
            self.assertIn(r["BuildingType"], schema)

    def test_customers_and_fictional(self):
        ids = {c["CustomerId"] for c in json.loads((DATA / "customers.json").read_text(encoding="utf-8"))}
        self.assertTrue({r["CustomerId"] for r in self.rows} <= ids)
        self.assertTrue(all("架空" in r["Title"] for r in self.rows))


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = PAGE.read_text(encoding="utf-8")

    def test_page_is_up_to_date(self):
        self.assertEqual(self.html.replace("\r\n", "\n"), build_properties.render())

    def test_embedded_data_matches_json(self):
        d = embedded()
        self.assertEqual(d["properties"], json.loads((DATA / "properties.json").read_text(encoding="utf-8")))
        self.assertEqual(d["refYear"], build_properties.REF_YEAR)

    def test_no_external_resources(self):
        self.assertNotRegex(self.html, r'(?i)(src|href)\s*=\s*["\'](https?:)?//')
        self.assertNotRegex(self.html, r'(?i)@import|fetch\(|XMLHttpRequest|<link\b')

    def test_has_required_sections(self):
        for t in ("BuildingType 別件数", "築年数別", "地域別物件分布", "1顧客あたり物件数", "関連工事がある物件", "建築面積 × 築年数"):
            self.assertIn(t, self.html)

    def test_scatter_skipped_when_no_area_column(self):
        schema = json.loads((ROOT / "provisioning" / "schema" / "lists.json").read_text(encoding="utf-8"))
        props = next(l for l in schema["lists"] if l["internalName"] == "Properties")
        self.assertFalse([f for f in props["fields"] if "Area" in f["internalName"]])
        self.assertIn("建築面積の列が無いため表示しません", self.html)

    def test_nav_links_resolve_and_mark_self(self):
        for href in re.findall(r'<nav>(.*?)</nav>', self.html, re.S)[0].split('href="')[1:]:
            self.assertTrue((LIVE / href.split('"')[0]).exists(), href)
        self.assertIn('<a href="dash_live_properties.html" class="on">', self.html)

    def test_existing_pages_untouched_by_nav(self):
        for p in ("company", "sales", "work", "opportunity", "contract", "after", "activity"):
            self.assertNotIn("dash_live_properties", (LIVE / f"dash_live_{p}.html").read_text(encoding="utf-8"))


class Aggregation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = csv_rows("properties")

    def test_building_type_counts(self):
        c = collections.Counter(r["BuildingType"] for r in self.rows)
        self.assertEqual((sum(c.values()), c["戸建"], c["マンション"]), (30, 13, 4))

    def test_age_buckets_cover_all(self):
        ages = [build_properties.REF_YEAR - int(r["BuiltYear"]) for r in self.rows]
        b = [sum(a < 3 for a in ages), sum(3 <= a < 10 for a in ages), sum(10 <= a < 20 for a in ages),
             sum(a >= 20 for a in ages)]
        self.assertEqual((sum(b), b), (30, [0, 2, 7, 21]))

    def test_toyama_east_split(self):
        n = sum(r["City"] in build_properties.TOYAMA_EAST for r in self.rows)
        self.assertEqual(n, 10)

    def test_properties_per_customer(self):
        c = collections.Counter(r["Customer"] for r in self.rows)
        self.assertEqual(len(c), 23)
        self.assertEqual(max(c.values()), 3)

    def test_related_work_split(self):
        with_work = {r["Property"] for r in csv_rows("work_history") if r["Property"]}
        n = sum(r["PropertyId"] in with_work for r in self.rows)
        self.assertEqual((n, 30 - n), (21, 9))

    def test_js_renders_same_numbers(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node なし")
        html = PAGE.read_text(encoding="utf-8")
        script = re.findall(r"<script>(.*?)</script>", html, re.S)[-1]
        data = re.search(r'<script id="live-data" type="application/json">(.*?)</script>', html, re.S).group(1)
        harness = (
            "const els={};const doc={getElementById:id=>els[id]||(els[id]={textContent:'',innerHTML:''})};"
            "doc.getElementById('live-data').textContent=" + json.dumps(data.replace("<\\/", "</")) + ";"
            "global.document=doc;" + script + ";"
            "console.log(JSON.stringify({k:els.kpis.innerHTML,t:els.types.innerHTML,a:els.ages.innerHTML,"
            "h:els.hist.innerHTML,w:els.works.innerHTML,s:els.scatter.textContent}));"
        )
        out = subprocess.run([node, "-e", harness], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        r = json.loads(out.stdout)
        self.assertIn('<div class="kpi-v">30</div>', r["k"])
        self.assertIn("戸建</span>", r["t"])
        self.assertRegex(r["t"], r"13件")
        self.assertRegex(r["a"], r"築20年以上.*?21件")
        self.assertRegex(r["h"], r"0件.*?7顧客")
        self.assertRegex(r["w"], r"関連工事あり 21件")
        self.assertIn("建築面積の列が無い", r["s"])


if __name__ == "__main__":
    unittest.main()
