"""ホーム v2 顧客クイック検索・最近の活動のテスト(標準ライブラリのみ・通信なし)。

純粋関数(HTML 内 /*PURE-BEGIN*/../*PURE-END*/)を node で評価する。node が無い環境では該当テストは skip。
実行: python -I docs/home/tests/test_quicksearch.py
"""
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

HOME = Path(__file__).resolve().parents[1]
DATA = HOME / "mocks" / "data"
HTML = HOME / "mocks" / "home_v2.html"


def load(name):
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def run_node(expr, data=None):
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node が無い")
    m = re.search(r"/\*PURE-BEGIN\*/(.*?)/\*PURE-END\*/", HTML.read_text(encoding="utf-8"), re.S)
    assert m, "PURE ブロックが無い"
    prog = (m.group(1) + "\nvar D=JSON.parse(process.argv[1]);"
            "process.stdout.write(JSON.stringify(" + expr + "));")
    r = subprocess.run([node, "-e", prog, json.dumps(data or {}, ensure_ascii=False)],
                       capture_output=True, timeout=30)
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    return json.loads(r.stdout.decode("utf-8"))


class QuickSearchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cust = load("customers")
        cls.logs = load("activity_logs")
        cls.d = {"c": cls.cust, "l": cls.logs}

    def ids(self, q="", st=()):
        r = run_node("searchCustomers(D.c,%s,%s).map(function(x){return x.CustomerId})"
                     % (json.dumps(q, ensure_ascii=False), json.dumps(list(st), ensure_ascii=False)), self.d)
        return r

    def test_empty_query_returns_all_30(self):
        self.assertEqual(sorted(self.ids()), sorted(c["CustomerId"] for c in self.cust))
        self.assertEqual(len(self.cust), 30)

    def test_search_by_customer_id(self):
        self.assertEqual(self.ids("C1003"), ["C1003"])

    def test_customer_id_is_case_and_width_insensitive(self):
        self.assertEqual(self.ids("c1003"), ["C1003"])
        self.assertEqual(self.ids("Ｃ１００３"), ["C1003"])

    def test_search_by_name_substring(self):
        want = sorted(c["CustomerId"] for c in self.cust if "あおば住建" in c["Title"])
        self.assertTrue(want)
        self.assertEqual(sorted(self.ids("あおば住建")), want)

    def test_halfwidth_kana_name_matches_fullwidth_query(self):
        # C1002 は「ｱｵﾊﾞ住建」(半角カナ)。NFKC 正規化でカタカナ検索にもヒットする
        self.assertIn("C1002", self.ids("アオバ住建"))

    def test_status_filter_single_and_counts(self):
        for s in ("商談中", "OB", "見込み", "小口のみ"):
            want = sorted(c["CustomerId"] for c in self.cust if c["CustomerStatus"] == s)
            self.assertTrue(want, s)
            self.assertEqual(sorted(self.ids("", [s])), want)
        counts = run_node("statusCounts(D.c)", self.d)
        self.assertEqual(sum(counts.values()), 30)
        self.assertEqual(counts["商談中"], 3)

    def test_status_filter_multi_is_or_and_combines_with_query_as_and(self):
        two = self.ids("", ["商談中", "見込み"])
        self.assertEqual(len(two), 3 + 7)
        # 名前クエリは AND: ステータス外の顧客は出ない
        r = self.ids("C10", ["商談中"])
        self.assertTrue(r and all(c["CustomerStatus"] == "商談中" for c in self.cust if c["CustomerId"] in r))

    def test_no_match_returns_empty(self):
        self.assertEqual(self.ids("zzz該当なし"), [])

    def test_results_sorted_by_last_contact_desc(self):
        r = self.ids()
        dates = [next(c["LastContactOn"] for c in self.cust if c["CustomerId"] == i) for i in r]
        self.assertEqual(dates, sorted(dates, reverse=True))

    def test_karte_url_and_recent_activities(self):
        self.assertEqual(run_node('karteUrl("C1003")'),
                         "../../karte/prototype/karte_v2_local.html?customer=C1003")
        # リンク先(karte_v2_local.html)が実在し ?customer= を読む(PR #120)
        karte = HOME.parents[1] / "docs" / "karte" / "prototype" / "karte_v2_local.html"
        self.assertIn('p.get("customer")', karte.read_text(encoding="utf-8"))
        r = run_node("recentActivities(D.l,5)", self.d)
        self.assertEqual(len(r), 5)
        self.assertEqual([x["ActivityDateTime"] for x in r],
                         sorted((x["ActivityDateTime"] for x in self.logs), reverse=True)[:5])
        ids = {c["CustomerId"] for c in self.cust}
        self.assertTrue(all(x["CustomerId"] in ids for x in r))


class DataSyncTest(unittest.TestCase):
    def test_embedded_data_matches_ssot(self):
        """HTML 埋め込みと data/*.json が provisioning/sample と一致(sync_from_sample.py --check と同じ)。"""
        r = subprocess.run(["python", "-I", str(DATA / "sync_from_sample.py"), "--check"],
                           capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
