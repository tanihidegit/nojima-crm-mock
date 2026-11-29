"""カルテ v2 顧客履歴タイムライン（v0.3）のテスト（標準ライブラリのみ・通信なし）。

純粋関数（HTML 内 /*PURE-BEGIN*/../*PURE-END*/）を node で評価する。node が無い環境では該当テストは skip。
実行: python -I docs/karte/prototype/tests/test_timeline.py
"""
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

PROTO = Path(__file__).resolve().parents[1]
DATA = PROTO / "data"
HTML = PROTO / "karte_v2_local.html"
ASOF = "2026-11-27"


def load(name):
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def run_node(expr, data=None):
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node が無い")
    m = re.search(r"/\*PURE-BEGIN\*/(.*?)/\*PURE-END\*/", HTML.read_text(encoding="utf-8"), re.S)
    assert m, "PURE ブロックが無い"
    prog = ("var HIST_MAX=10;" + m.group(1) + "\nvar D=JSON.parse(require('fs').readFileSync(0,'utf8'));"
            "process.stdout.write(JSON.stringify(" + expr + "));")
    r = subprocess.run([node, "-e", prog], input=json.dumps(data), capture_output=True, text=True,
                       encoding="utf-8", timeout=30)
    if r.returncode != 0:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


def work(wid, start, done="", status="引き渡し"):
    return {"WorkId": wid, "CustomerId": "C9", "StartDate": start, "CompletedOn": done, "WorkStatus": status}


class ExtraData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.extra = load("timeline_extra")
        cls.base = load("work_history")
        cls.cust = {c["CustomerId"] for c in load("customers")}
        cls.props = {p["PropertyId"]: p for p in load("properties")}

    def test_extra_ids_do_not_collide_with_sample(self):
        ids = [w["WorkId"] for w in self.extra]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(ids) & {w["WorkId"] for w in self.base})

    def test_extra_references_resolve_and_fictional(self):
        for w in self.extra:
            self.assertIn(w["CustomerId"], self.cust)
            self.assertEqual(self.props[w["PropertyId"]]["CustomerId"], w["CustomerId"])
            self.assertIn("(架空)", w["Title"])

    def test_extra_dates_and_status_consistent(self):
        for w in self.extra:
            self.assertRegex(w["StartDate"], r"^\d{4}-\d{2}-\d{2}$")
            if w["CompletedOn"]:
                self.assertGreaterEqual(w["CompletedOn"], w["StartDate"])
            self.assertEqual(w["WorkStatus"] == "引き渡し", bool(w["CompletedOn"]), w["WorkId"])

    def test_c1001_has_new_build_then_reform_five_years_later(self):
        ws = [w for w in self.extra if w["CustomerId"] == "C1001"]
        self.assertEqual([w["WorkType"] for w in sorted(ws, key=lambda w: w["StartDate"])], ["新築", "増改築"])
        self.assertEqual(int(ws[1]["StartDate"][:4]) - int(ws[0]["StartDate"][:4]), 5)

    def test_embedded_extra_equals_file(self):
        m = re.search(r'<script id="karte-timeline-extra" type="application/json">(.*?)</script>',
                      HTML.read_text(encoding="utf-8"), re.S)
        self.assertIsNotNone(m)
        self.assertEqual(json.loads(m.group(1)), self.extra)

    def test_html_has_no_network_after_extension(self):
        html = HTML.read_text(encoding="utf-8")
        self.assertNotRegex(html, r"https?://")
        self.assertIn("工事・活動タイムライン", html)


class TimelineLogic(unittest.TestCase):
    def test_sort_ascending_by_start_date(self):
        ws = [work("W3", "2025-04-14"), work("W1", "2020-03-02"), work("W2", "2023-01-01")]
        got = run_node("sortWorks(D).map(function(w){return w.WorkId})", ws)
        self.assertEqual(got, ["W1", "W2", "W3"])

    def test_sort_tiebreak_by_work_id_and_input_unchanged(self):
        ws = [work("W9", "2024-01-01"), work("W2", "2024-01-01")]
        got = run_node("(function(){var o=D.map(function(w){return w.WorkId});"
                       "return [sortWorks(D).map(function(w){return w.WorkId}),o,D.map(function(w){return w.WorkId})]})()", ws)
        self.assertEqual(got[0], ["W2", "W9"])
        self.assertEqual(got[1], got[2])

    def test_sort_real_customer_c1001_merged(self):
        ws = [w for w in load("work_history") + load("timeline_extra") if w["CustomerId"] == "C1001"]
        got = run_node("sortWorks(D).map(function(w){return w.StartDate})", ws)
        self.assertEqual(got, sorted(got))
        self.assertEqual(len(got), 4)

    def test_months_between_and_day_rounding(self):
        got = run_node("[monthsBetween('2020-01-15','2020-02-14'),monthsBetween('2020-01-15','2020-02-15'),"
                       "monthsBetween('2020-09-25','2026-11-27'),monthsBetween('2026-11-27','2020-09-25')<0,"
                       "monthsBetween('bad','2026-01-01')]")
        self.assertEqual(got, [0, 1, 74, True, None])

    def test_years_since_full_years(self):
        got = run_node("[yearsSince('2021-11-28','2026-11-27'),yearsSince('2021-11-27','2026-11-27'),"
                       "yearsSince('2026-11-27','2026-11-27')]")
        self.assertEqual(got, [4, 5, 0])

    def test_elapsed_label_completed_years(self):
        got = run_node("[elapsedLabel(D[0],'%s'),elapsedLabel(D[1],'%s')]" % (ASOF, ASOF),
                       [work("A", "2020-03-02", "2020-09-25"), work("B", "2025-04-14", "2025-07-18")])
        self.assertEqual(got, ["6年前", "1年前"])

    def test_elapsed_label_under_one_year_and_this_month(self):
        got = run_node("[elapsedLabel(D[0],'%s'),elapsedLabel(D[1],'%s')]" % (ASOF, ASOF),
                       [work("A", "2026-05-19", "2026-07-19"), work("B", "2026-11-01", "2026-11-10")])
        self.assertEqual(got, ["4か月前", "今月完成"])

    def test_elapsed_label_wip_and_plan(self):
        got = run_node("[elapsedLabel(D[0],'%s'),elapsedLabel(D[1],'%s')]" % (ASOF, ASOF),
                       [work("A", "2026-10-19", "", "上棟"), work("B", "2026-12-01", "", "図面確定")])
        self.assertEqual(got, ["施工中", "着工予定"])

    def test_status_tone_colors(self):
        got = run_node("['引き渡し','着工','上棟','大工完了','図面確定','発注会完了'].map(statusTone)")
        self.assertEqual(got, ["done", "wip", "wip", "wip", "plan", "plan"])

    def test_summary_span_and_counts(self):
        ws = [work("A", "2020-03-02", "2020-09-25"), work("B", "2025-04-14", "2025-07-18"),
              work("C", "2026-12-01", "", "図面確定")]
        s = run_node("timelineSummary(D,'%s')" % ASOF, ws)
        self.assertEqual((s["count"], s["first"], s["last"]), (3, "2020-03-02", "2026-12-01"))
        self.assertEqual(s["sinceFirstYears"], 6)
        self.assertEqual(s["byStatus"], {"引き渡し": 2, "図面確定": 1})

    def test_summary_empty_is_null_and_span_label(self):
        self.assertIsNone(run_node("timelineSummary([], '%s')" % ASOF))
        got = run_node("[spanLabel({spanMonths:0,spanYears:0}),spanLabel({spanMonths:74,spanYears:6}),"
                       "spanLabel({spanMonths:24,spanYears:2})]")
        self.assertEqual(got, ["1か月未満", "6年2か月", "2年"])


if __name__ == "__main__":
    unittest.main()
