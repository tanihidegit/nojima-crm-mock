"""カルテ v2 活動履歴タイムライン統合（v0.4）のテスト（標準ライブラリのみ・通信なし）。

純粋関数（HTML 内 /*PURE-BEGIN*/../*PURE-END*/）を node で評価する。node が無い環境では該当テストは skip。
実行: python -I docs/karte/prototype/tests/test_activity_timeline.py
"""
import csv
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

PROTO = Path(__file__).resolve().parents[1]
DATA = PROTO / "data"
HTML = PROTO / "karte_v2_local.html"
SAMPLE = PROTO.parents[2] / "provisioning" / "sample" / "activity_logs.csv"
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


def act(aid, when, nxt="", typ="訪問"):
    return {"ActivityId": aid, "CustomerId": "C9", "ActivityType": typ, "ActivityDateTime": when,
            "NextActionDate": nxt, "NextActionNote": "メモ"}


def work(wid, start):
    return {"WorkId": wid, "CustomerId": "C9", "StartDate": start}


class ActivityData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.acts = load("activity_logs")
        cls.cust = {c["CustomerId"] for c in load("customers")}
        cls.html = HTML.read_text(encoding="utf-8")

    def test_thirty_fictional_rows_from_ssot(self):
        self.assertEqual(len(self.acts), 30)
        with open(SAMPLE, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([a["Title"] for a in self.acts], [r["Title"] for r in rows])
        self.assertEqual([a["ActivityDateTime"] for a in self.acts], [r["ActivityDateTime"] for r in rows])
        for a in self.acts:
            self.assertIn("(架空)", a["Title"])

    def test_ids_unique_and_customers_resolve(self):
        ids = [a["ActivityId"] for a in self.acts]
        self.assertEqual(len(ids), len(set(ids)))
        for a in self.acts:
            self.assertIn(a["CustomerId"], self.cust)

    def test_embedded_matches_json_and_no_network(self):
        m = re.search(r'<script id="karte-activity" type="application/json">(.*?)</script>', self.html, re.S)
        self.assertIsNotNone(m)
        self.assertEqual(json.loads(m.group(1)), self.acts)
        self.assertNotRegex(self.html, r"https?://")

    def test_c1001_has_activities_for_screenshot(self):
        self.assertGreaterEqual(len([a for a in self.acts if a["CustomerId"] == "C1001"]), 2)


class SortAndTabs(unittest.TestCase):
    def test_sorted_descending_newest_first(self):
        items = [{"kind": "act", "id": "A1", "key": "2026-05-01T10:00:00"},
                 {"kind": "act", "id": "A2", "key": "2026-11-01T09:00:00"},
                 {"kind": "act", "id": "A3", "key": "2026-08-01T09:00:00"}]
        got = run_node("sortTimeline(D).map(function(i){return i.id})", items)
        self.assertEqual(got, ["A2", "A3", "A1"])

    def test_work_and_activity_interleaved_by_date(self):
        d = {"w": [work("W1", "2026-05-19"), work("W2", "2026-12-01")],
             "a": [act("A1", "2026-06-10T10:00:00"), act("A2", "2026-05-19T15:00:00")]}
        got = run_node("sortTimeline(D.w.map(workItem).concat(D.a.map(actItem))).map(function(i){return i.id})", d)
        self.assertEqual(got, ["W2", "A1", "A2", "W1"])

    def test_same_timestamp_is_stable_by_id_desc_and_input_unchanged(self):
        items = [{"kind": "act", "id": "A1", "key": "2026-05-01T10:00:00"},
                 {"kind": "act", "id": "A3", "key": "2026-05-01T10:00:00"}]
        got = run_node("[sortTimeline(D).map(function(i){return i.id}),D.map(function(i){return i.id})]", items)
        self.assertEqual(got, [["A3", "A1"], ["A1", "A3"]])

    def test_tab_filter(self):
        items = [{"kind": "work", "id": "W1"}, {"kind": "act", "id": "A1"}, {"kind": "act", "id": "A2"}]
        got = run_node("['all','work','act','bogus'].map(function(t){return filterTab(D,t).map(function(i){return i.id})})",
                       items)
        self.assertEqual(got, [["W1", "A1", "A2"], ["W1"], ["A1", "A2"], ["W1", "A1", "A2"]])

    def test_real_data_tab_counts_partition(self):
        acts = [a for a in load("activity_logs") if a["CustomerId"] == "C1001"]
        works = [w for w in load("work_history") if w["CustomerId"] == "C1001"]
        got = run_node("(function(){var all=D.w.map(workItem).concat(D.a.map(actItem));"
                       "return [filterTab(all,'all').length,filterTab(all,'work').length,filterTab(all,'act').length]})()",
                       {"w": works, "a": acts})
        self.assertEqual(got, [len(works) + len(acts), len(works), len(acts)])


class NextActionAndStamp(unittest.TestCase):
    def test_next_actions_future_only_ascending(self):
        acts = [act("A1", "2026-10-01T10:00:00", "2026-12-03"), act("A2", "2026-10-02T10:00:00", "2026-11-27"),
                act("A3", "2026-10-03T10:00:00", "2026-11-26"), act("A4", "2026-10-04T10:00:00", ""),
                act("A5", "2026-10-05T10:00:00", "2026-11-30")]
        got = run_node(f"nextActions(D,'{ASOF}').map(function(a){{return a.ActivityId}})", acts)
        self.assertEqual(got, ["A2", "A5", "A1"])  # 本日(=基準日)含む・過去/空は除外・近い順

    def test_next_action_label(self):
        got = run_node(f"['2026-11-27','2026-12-03','2026-11-20'].map(function(d){{return nextLabel(d,'{ASOF}')}})")
        self.assertEqual(got, ["本日", "あと6日", "期限超過"])

    def test_next_actions_on_real_c1001(self):
        acts = [a for a in load("activity_logs") if a["CustomerId"] == "C1001"]
        want = sorted(a["NextActionDate"] for a in acts if a["NextActionDate"] >= ASOF)
        got = run_node(f"nextActions(D,'{ASOF}').map(function(a){{return a.NextActionDate}})", acts)
        self.assertEqual(got, want)
        self.assertGreaterEqual(len(got), 1)

    def test_time_shown_only_within_30_days(self):
        acts = [act("A1", "2026-11-15T10:00:00"), act("A2", "2026-10-28T09:30:00"),
                act("A3", "2026-10-27T09:30:00"), act("A4", "2026-12-01T09:30:00")]
        got = run_node(f"D.map(function(a){{return [isRecent(a,'{ASOF}'),activityStamp(a,'{ASOF}')]}})", acts)
        self.assertEqual(got, [[True, "11/15 10:00"], [True, "10/28 09:30"],  # ちょうど30日前は含む
                               [False, "2026-10-27"], [False, "2026-12-01"]])  # 31日前・未来は日付のみ

    def test_activity_type_tones(self):
        got = run_node("['訪問','電話','メール','商談','契約','その他','x'].map(actTone)")
        self.assertEqual(got, ["visit", "call", "mail", "deal", "contract", "other", "other"])

    def test_days_between_handles_invalid_and_month_end(self):
        got = run_node("[daysBetween('2026-02-28','2026-03-01'),daysBetween('bad','2026-03-01'),daysBetween('2026-03-01','2026-02-28')]")
        self.assertEqual(got, [1, None, -1])


if __name__ == "__main__":
    unittest.main()
