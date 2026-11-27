"""活動分析ダッシュボード(dash_live_activity.html)の単体テスト。

標準ライブラリのみ・通信なし。実行: python -I docs/dashboard/live/tests/test_activity_dashboard.py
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
PAGE = LIVE / "dash_live_activity.html"
SAMPLE_CSV = ROOT / "provisioning" / "sample" / "activity_logs.csv"

sys.path.insert(0, str(LIVE))
import build_activity  # noqa: E402


def csv_rows():
    with SAMPLE_CSV.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def embedded():
    html = PAGE.read_text(encoding="utf-8")
    m = re.search(r'<script id="live-data" type="application/json">(.*?)</script>', html, re.S)
    return json.loads(m.group(1).replace("<\\/", "</"))


class ActivityData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads((DATA / "activity_logs.json").read_text(encoding="utf-8"))

    def test_30_rows(self):
        self.assertEqual(len(self.rows), 30)

    def test_matches_ssot_csv(self):
        src = csv_rows()
        self.assertEqual(len(src), len(self.rows))
        for s, r in zip(src, self.rows):
            for k in build_activity.COLS:
                self.assertEqual(str(r[k]), s[k], k)

    def test_json_is_up_to_date(self):
        self.assertEqual((DATA / "activity_logs.json").read_text(encoding="utf-8").replace("\r\n", "\n"),
                         build_activity.json_text(build_activity.convert()))

    def test_duration_is_int(self):
        self.assertTrue(all(isinstance(r["DurationMinutes"], int) for r in self.rows))

    def test_activity_types_and_outcomes_within_schema(self):
        schema = json.loads((ROOT / "provisioning" / "schema" / "lists.json").read_text(encoding="utf-8"))
        text = json.dumps(schema, ensure_ascii=False)
        for r in self.rows:
            self.assertIn(r["ActivityType"], text)
            self.assertIn(r["Outcome"], text)

    def test_customers_exist(self):
        ids = {c["CustomerId"] for c in json.loads((DATA / "customers.json").read_text(encoding="utf-8"))}
        self.assertTrue({r["CustomerId"] for r in self.rows} <= ids)

    def test_all_fictional(self):
        self.assertTrue(all("架空" in r["Title"] for r in self.rows))


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = PAGE.read_text(encoding="utf-8")

    def test_page_is_up_to_date(self):
        self.assertEqual(self.html.replace("\r\n", "\n"), build_activity.render())

    def test_embedded_data_matches_json(self):
        d = embedded()
        self.assertEqual(d["activities"], json.loads((DATA / "activity_logs.json").read_text(encoding="utf-8")))
        self.assertEqual(d["refDate"], build_activity.REF_DATE)

    def test_no_external_resources(self):
        self.assertNotRegex(self.html, r'(?i)(src|href)\s*=\s*["\'](https?:)?//')
        self.assertNotRegex(self.html, r'(?i)@import|fetch\(|XMLHttpRequest|<link\b')

    def test_has_required_sections(self):
        for t in ("今月の活動件数", "担当者別", "顧客別の活動頻度 Top 10", "次アクション予定", "直近30日", "Outcome別"):
            self.assertIn(t, self.html)

    def test_nav_links_resolve_and_mark_self(self):
        for href in re.findall(r'<nav>(.*?)</nav>', self.html, re.S)[0].split('href="')[1:]:
            self.assertTrue((LIVE / href.split('"')[0]).exists(), href)
        self.assertIn('<a href="dash_live_activity.html" class="on">', self.html)

    def test_existing_pages_untouched_by_nav(self):
        # 既存 dash_live_* は活動分析へのリンクを持たない(無変更方針)
        for p in ("company", "sales", "work", "opportunity", "contract", "after"):
            self.assertNotIn("dash_live_activity", (LIVE / f"dash_live_{p}.html").read_text(encoding="utf-8"))


class Aggregation(unittest.TestCase):
    """CSV から Python 側で期待値を出し、node があれば JS が描画した値と突合する。"""

    @classmethod
    def setUpClass(cls):
        cls.rows = csv_rows()

    def test_this_month_counts(self):
        month = build_activity.REF_DATE[:7]
        c = collections.Counter(r["ActivityType"] for r in self.rows if r["ActivityDateTime"][:7] == month)
        self.assertEqual(sum(c.values()), 5)
        self.assertEqual(c["電話"], 2)
        self.assertEqual(c["その他"], 1)

    def test_top_customer_order_is_deterministic(self):
        c = collections.Counter(r["CustomerId"] for r in self.rows)
        top = sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
        self.assertEqual(len(top), 10)
        self.assertEqual(top[0][1], 2)

    def test_outcome_distribution_sums_to_total(self):
        c = collections.Counter(r["Outcome"] for r in self.rows)
        self.assertEqual(sum(c.values()), 30)
        self.assertEqual(c["成果あり"], 8)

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
            "console.log(JSON.stringify({kpis:els.kpis.innerHTML,types:els.types.innerHTML,"
            "tl:els.timeline.innerHTML,out:els.outcome.innerHTML}));"
        )
        out = subprocess.run([node, "-e", harness], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        r = json.loads(out.stdout)
        self.assertIn('<div class="kpi-v">5</div>', r["kpis"])  # 今月 5 件
        self.assertIn("電話</span>", r["types"])
        self.assertRegex(r["out"], r"成果あり 8件")
        m = re.search(r"の合計 (\d+) 件", r["tl"])
        ref = build_activity.REF_DATE
        exp = sum(1 for x in self.rows if "2026-10-28" <= x["ActivityDateTime"][:10] <= ref)
        self.assertEqual(int(m.group(1)), exp)


if __name__ == "__main__":
    unittest.main()
