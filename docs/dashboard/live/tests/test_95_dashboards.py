"""#95 列ダミー対応ダッシュボード(opportunity / contract / after)の単体テスト。

標準ライブラリのみ・通信なし。実行: python -I docs/dashboard/live/tests/test_95_dashboards.py
"""
import collections
import datetime as dt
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
SAMPLE = ROOT / "provisioning" / "sample"
PAGES = ["dash_live_opportunity.html", "dash_live_contract.html", "dash_live_after.html"]

sys.path.insert(0, str(LIVE))
import build  # noqa: E402
import build95  # noqa: E402


def rows95():
    return json.loads((DATA / "work_history_with_95.json").read_text(encoding="utf-8"))


def embedded(page):
    html = (LIVE / page).read_text(encoding="utf-8")
    m = re.search(r'<script id="live-data" type="application/json">(.*?)</script>', html, re.S)
    return json.loads(m.group(1).replace("<\\/", "</"))


def days(a, b):
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


class DummyData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = rows95()
        cls.base = json.loads((DATA / "work_history.json").read_text(encoding="utf-8"))

    def test_30_rows_same_keys_order_as_base(self):
        self.assertEqual(len(self.w), 30)
        self.assertEqual([r["WorkId"] for r in self.w], [r["WorkId"] for r in self.base])

    def test_base_columns_unchanged(self):
        for a, b in zip(self.base, self.w):
            for k in a:
                if k not in ("OpportunityPhase", "ContractStatus", "AfterServiceStatus"):
                    self.assertEqual(a[k], b[k], (a["WorkId"], k))

    def test_json_is_reproducible_from_generator(self):
        self.assertEqual(build.json_text(build95.dummy_rows()), build95.json_text95())
        self.assertEqual(json.loads(build95.json_text95()), self.w)
        self.assertEqual(build95.dummy_rows(), build95.dummy_rows())  # 決定的

    def test_values_use_schema_choices(self):
        schema = json.loads((ROOT / "provisioning" / "schema" / "lists.json").read_text(encoding="utf-8"))
        choices = {}

        def walk(o):
            if isinstance(o, dict):
                if o.get("internalName") in ("OpportunityPhase", "ContractStatus", "AfterServiceStatus"):
                    choices[o["internalName"]] = set(o["choices"])
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(schema)
        self.assertEqual(set(choices), {"OpportunityPhase", "ContractStatus", "AfterServiceStatus"})
        for r in self.w:
            self.assertIn(r["OpportunityPhase"], choices["OpportunityPhase"])
            self.assertIn(r["ContractStatus"], choices["ContractStatus"])
            if r["AfterServiceStatus"]:
                self.assertIn(r["AfterServiceStatus"], choices["AfterServiceStatus"])
        self.assertEqual(set(build95.PHASES), choices["OpportunityPhase"])
        self.assertEqual(set(build95.CONTRACTS), choices["ContractStatus"])
        self.assertEqual(set(build95.AFTERS), choices["AfterServiceStatus"])

    def test_status_consistency_with_work_status(self):
        for r in self.w:
            if r["WorkStatus"] == "引き渡し":
                self.assertEqual((r["OpportunityPhase"], r["ContractStatus"]), ("7.契約", "完了"), r["WorkId"])
                self.assertTrue(r["AfterServiceStatus"], r["WorkId"])
            elif r["WorkStatus"] in build95.BUILD_PHASES:
                self.assertEqual((r["OpportunityPhase"], r["ContractStatus"]), ("7.契約", "本契約"), r["WorkId"])
            else:
                self.assertNotEqual(r["OpportunityPhase"], "7.契約", r["WorkId"])

    def test_date_ordering(self):
        for r in self.w:
            if r["ContractSignedOn"]:
                self.assertLess(r["ContractSignedOn"], r["StartDate"], r["WorkId"])
            if r["AfterCompletedOn"]:
                self.assertGreaterEqual(r["AfterCompletedOn"], r["CompletedOn"], r["WorkId"])
                self.assertEqual(r["AfterServiceStatus"], "完了")

    def test_amounts_are_positive_ints_where_contracted(self):
        for r in self.w:
            if r["ContractSignedOn"]:
                self.assertIsInstance(r["Amount"], int)
                self.assertGreater(r["Amount"], 0)

    def test_expected_distribution(self):
        c = collections.Counter(r["OpportunityPhase"] for r in self.w)
        self.assertEqual(c, {"7.契約": 26, "1.資料請求/問い合わせ": 1, "5.プラン申込/概算見積り": 1, "6.プラン修正/本見積り": 1, "4.土地提案/決定": 1})
        self.assertEqual(collections.Counter(r["ContractStatus"] for r in self.w),
                         {"完了": 21, "本契約": 5, "未契約": 2, "仮契約": 1, "解約": 1})
        self.assertEqual(collections.Counter(r["AfterServiceStatus"] for r in self.w),
                         {"完了": 11, "対応不要": 8, "": 4, "対応中": 4, "再訪予定": 3})

    def test_sample_csv_ssot_untouched_and_still_blank(self):
        with (SAMPLE / "work_history.csv").open(encoding="utf-8-sig", newline="") as f:
            import csv
            for r in csv.DictReader(f):
                for k in ("OpportunityPhase", "ContractStatus", "AfterServiceStatus"):
                    self.assertEqual(r[k], "", (r["WorkId"], k))


class Pages(unittest.TestCase):
    def test_pages_exist_and_up_to_date(self):
        for src, out in build95.PAGES95.items():
            self.assertTrue((LIVE / out).is_file(), out)
            self.assertEqual((LIVE / out).read_text(encoding="utf-8").replace("\r\n", "\n"), build95.render95(src, out), out)

    def test_embedded_data_matches_json(self):
        for p in PAGES:
            e = embedded(p)
            self.assertEqual(e["work_history"], rows95(), p)
            self.assertEqual(len(e["customers"]), 30)
            self.assertEqual(e["ref_date"], build95.REF_DATE)

    def test_pages_are_local_only(self):
        for p in PAGES:
            html = (LIVE / p).read_text(encoding="utf-8")
            self.assertNotRegex(html, r'(?i)(src|href)\s*=\s*["\']https?://', p)
            self.assertNotRegex(html, r"(?i)\b(fetch|XMLHttpRequest|WebSocket|import\()\b|@import", p)
            self.assertNotIn("<link", html.lower(), p)

    def test_dummy_warning_and_nav(self):
        for p in PAGES:
            html = (LIVE / p).read_text(encoding="utf-8")
            self.assertIn("ダミー", html, p)
            self.assertIn("Issue #11", html, p)
            self.assertEqual(len(re.findall(r'<a href="dash_live_\w+\.html" class="on">', html)), 1, p)
            self.assertEqual(len(re.findall(r'<a href="dash_live_\w+\.html"', html)), len(build95.NAV95), p)
            self.assertRegex(html, r"<title>.+ダッシュボード.+</title>")

    def test_existing_pages_not_changed_by_95_build(self):
        # 既存3ページは従来どおり #95 未適用扱い(注記あり)。本PRで再生成されていない
        for src, out in build.PAGES.items():
            self.assertEqual((LIVE / out).read_text(encoding="utf-8").replace("\r\n", "\n"), build.render(src, out), out)


@unittest.skipUnless(shutil.which("node"), "node 未導入のため JS 集計の突合をスキップ")
class JsAggregation(unittest.TestCase):
    def run_js(self, expr):
        script = "const L=require(process.argv[1]);const w=JSON.parse(process.argv[2]);console.log(JSON.stringify(" + expr + "))"
        out = subprocess.run(["node", "-e", script, str(LIVE / "src" / "common95.js"), json.dumps(rows95())],
                             capture_output=True, text=True, encoding="utf-8", check=True)
        return json.loads(out.stdout)

    def test_phase_funnel_winrate(self):
        w = rows95()
        got = self.run_js("{f:L.funnel(w),r:L.winRate(w),p:L.fixed(w,'OpportunityPhase',L.PHASES)}")
        self.assertEqual(got["f"], [["1.資料請求/問い合わせ", 30], ["5.プラン申込/概算見積り", 29], ["6.プラン修正/本見積り", 27], ["7.契約", 26]])
        self.assertEqual(got["p"], [["1.資料請求/問い合わせ", 1], ["2.初回接客", 0], ["3.資金計画", 0], ["4.土地提案/決定", 1], ["5.プラン申込/概算見積り", 1], ["6.プラン修正/本見積り", 1], ["7.契約", 26]])
        self.assertAlmostEqual(got["r"], 26 / 27)

    def test_contract_counts_and_monthly_amount(self):
        w = rows95()
        got = self.run_js("{c:L.fixed(w,'ContractStatus',L.CONTRACTS),m:L.monthlyAmount(w)}")
        self.assertEqual(sum(n for _, n in got["c"]), 30)
        exp = collections.defaultdict(int)
        for r in w:
            if r["ContractStatus"] in ("本契約", "完了"):
                exp[r["ContractSignedOn"][:7]] += r["Amount"]
        self.assertEqual(got["m"], sorted([k, v] for k, v in exp.items()))

    def test_after_elapsed_and_avg_response(self):
        w = rows95()
        got = self.run_js("{o:L.openElapsed(w,'%s'),a:L.avgResponse(w)}" % build95.REF_DATE)
        exp = sorted(((r["WorkId"], days(r["CompletedOn"], build95.REF_DATE)) for r in w
                      if r["AfterServiceStatus"] in ("対応中", "再訪予定")), key=lambda t: (-t[1], t[0]))
        self.assertEqual([(o["WorkId"], o["days"]) for o in got["o"]], exp)
        done = [days(r["CompletedOn"], r["AfterCompletedOn"]) for r in w if r["AfterServiceStatus"] == "完了"]
        self.assertAlmostEqual(got["a"], sum(done) / len(done))

    def test_month_window_fills_zero_and_crosses_year(self):
        got = self.run_js("L.monthWindow([['2025-12',5],['2026-02',7]],'2026-02',4)")
        self.assertEqual(got, [["2025-11", 0], ["2025-12", 5], ["2026-01", 0], ["2026-02", 7]])

    def test_empty_inputs_are_null_safe(self):
        got = self.run_js("{r:L.winRate([]),a:L.avgResponse([]),m:L.monthlyAmount([]),pct:L.pct(null)}")
        self.assertEqual((got["r"], got["a"], got["m"], got["pct"]), (None, None, [], "—"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
