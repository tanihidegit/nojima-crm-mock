"""実データ連動ダッシュボード(docs/dashboard/live)のデータ整合性・集計妥当性テスト。

標準ライブラリのみ・通信なし。実行: python -I docs/dashboard/live/tests/test_data_consistency.py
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
KARTE_DATA = ROOT / "docs" / "karte" / "prototype" / "data"
SAMPLE = ROOT / "provisioning" / "sample"
PAGES = ["dash_live_company.html", "dash_live_sales.html", "dash_live_work.html"]
P95_WORK_FIELDS = ("OpportunityPhase", "ContractStatus", "AfterServiceStatus")

sys.path.insert(0, str(LIVE))
import build  # noqa: E402


def load(name):
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def load_csv(name):
    with (SAMPLE / f"{name}.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def embedded(page):
    html = (LIVE / page).read_text(encoding="utf-8")
    m = re.search(r'<script id="live-data" type="application/json">(.*?)</script>', html, re.S)
    return json.loads(m.group(1).replace("<\\/", "</"))


class DataConsistency(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c, cls.p, cls.w = load("customers"), load("properties"), load("work_history")

    def test_counts_are_30_each(self):
        self.assertEqual((len(self.c), len(self.p), len(self.w)), (30, 30, 30))

    def test_lookup_resolves(self):
        cids = {x["CustomerId"] for x in self.c}
        pids = {x["PropertyId"] for x in self.p}
        for p in self.p:
            self.assertIn(p["CustomerId"], cids)
        for w in self.w:
            self.assertIn(w["CustomerId"], cids)
            self.assertIn(w["PropertyId"], pids)

    def test_json_matches_provisioning_sample_csv(self):
        for name, rows, key in (("customers", self.c, "CustomerId"), ("properties", self.p, "PropertyId"),
                                ("work_history", self.w, "WorkId")):
            csv_rows = load_csv(name)
            self.assertEqual([r[key] for r in rows], [r[key] for r in csv_rows], name)
        csv_c = {r["CustomerId"]: r for r in load_csv("customers")}
        for c in self.c:
            for k in ("CustomerStatus", "SalesRep", "Area", "LastContactOn"):
                self.assertEqual(c[k], csv_c[c["CustomerId"]][k], (c["CustomerId"], k))
        csv_w = {r["WorkId"]: r for r in load_csv("work_history")}
        for w in self.w:
            r = csv_w[w["WorkId"]]
            self.assertEqual((w["WorkType"], w["WorkStatus"], w["SalesRep"]),
                             (r["WorkType"], r["WorkStatus"], r["AssignedTo"]), w["WorkId"])

    def test_status_sums_equal_30(self):
        for rows, key in ((self.c, "CustomerStatus"), (self.w, "WorkStatus"), (self.w, "WorkType"),
                          (self.c, "Area"), (self.c, "SalesRep"), (self.w, "SalesRep")):
            self.assertEqual(sum(collections.Counter(r[key] for r in rows).values()), 30, key)

    def test_expected_kpi_values(self):
        ws = collections.Counter(w["WorkStatus"] for w in self.w)
        build = sum(ws[s] for s in ("着工", "上棟", "大工完了"))
        pre = sum(ws[s] for s in ("図面確定", "建築確認申請許可済み", "デザイナー打合せ完了", "発注会完了"))
        self.assertEqual((build, ws["引き渡し"], pre), (5, 21, 4))
        self.assertEqual(sum(1 for c in self.c if c["LastContactOn"].startswith("2026-11")), 8)

    def test_allowed_enumerations(self):
        self.assertLessEqual({c["CustomerStatus"] for c in self.c}, {"見込み", "商談中", "OB", "小口のみ"})
        self.assertLessEqual({w["WorkStatus"] for w in self.w}, {"図面確定", "建築確認申請許可済み", "デザイナー打合せ完了", "発注会完了",
                                                                    "着工", "上棟", "大工完了", "引き渡し"})

    def test_all_data_is_fictional(self):
        for c in self.c:
            self.assertIn("(架空)", c["Title"])
        for w in self.w:
            self.assertIn("(架空)", w["Title"])

    def test_karte_prototype_json_drift_is_reported_not_hidden(self):
        # karte プロトタイプの JSON は #117(sample 再生成)に未追随で一部 ID が異なる。
        # live は sample CSV を源にするため影響しない。ここでは件数のみ確認し、差分IDを情報として出す。
        k = json.loads((KARTE_DATA / "customers.json").read_text(encoding="utf-8"))
        self.assertEqual(len(k), 30)
        drift = {x["CustomerId"] for x in k} ^ {x["CustomerId"] for x in self.c}
        if drift:
            print(f"[info] karte prototype JSON と sample の顧客ID差分: {sorted(drift)}", file=sys.stderr)

    def test_csv_has_no_p95_values_yet(self):
        # #95 の新列は sample CSV では未入力(0件)。ダッシュボードは空欄扱い+注記で表示する
        for r in load_csv("work_history"):
            self.assertEqual(r["OpportunityPhase"], "")


class EmbeddedPages(unittest.TestCase):
    def test_pages_exist(self):
        for p in PAGES:
            self.assertTrue((LIVE / p).is_file(), p)

    def test_embedded_data_equals_source_json(self):
        src = {k: load(k) for k in ("customers", "properties", "work_history")}
        self.assertEqual(src, build.convert())  # data/*.json は sample CSV からの生成結果と一致
        for p in PAGES:
            self.assertEqual(embedded(p), src, p)

    def test_generated_pages_are_up_to_date(self):
        for src, out in build.PAGES.items():
            # Windows の autocrlf チェックアウトでも一致するよう改行を正規化して比較
            self.assertEqual((LIVE / out).read_text(encoding="utf-8").replace("\r\n", "\n"), build.render(src, out), out)

    def test_pages_are_local_only(self):
        for p in PAGES:
            html = (LIVE / p).read_text(encoding="utf-8")
            self.assertNotRegex(html, r'(?i)(src|href)\s*=\s*["\']https?://', p)
            self.assertNotRegex(html, r"(?i)\b(fetch|XMLHttpRequest|WebSocket|import\()\b|@import", p)
            self.assertNotIn("<link", html.lower(), p)

    def test_p95_notice_present(self):
        for p in PAGES:
            self.assertIn("#95適用後に反映", (LIVE / p).read_text(encoding="utf-8"), p)

    def test_pages_have_nav_and_title(self):
        for p in PAGES:
            html = (LIVE / p).read_text(encoding="utf-8")
            self.assertEqual(len(re.findall(r'<a href="dash_live_\w+\.html" class="on">', html)), 1, p)
            self.assertRegex(html, r"<title>.+ダッシュボード.+</title>")


@unittest.skipUnless(shutil.which("node"), "node 未導入のため JS 集計の突合をスキップ")
class JsAggregation(unittest.TestCase):
    def test_js_kpis_match_python(self):
        script = (
            "const L=require(process.argv[1]);const d=L.normalize(JSON.parse(process.argv[2]));"
            "const k=L.kpis(d,L.baseMonth(d.customers,''));"
            "console.log(JSON.stringify({k,st:L.countBy(d.customers,'CustomerStatus'),"
            "ty:L.countBy(d.work_history,'WorkType')}));"
        )
        data = json.dumps({"customers": load("customers"), "properties": load("properties"),
                           "work_history": load("work_history")}, ensure_ascii=False)
        out = subprocess.run(["node", "-e", script, str(LIVE / "src" / "common.js"), data],
                             capture_output=True, text=True, encoding="utf-8", check=True, timeout=30).stdout
        r = json.loads(out)
        self.assertEqual(r["k"]["month"], "2026-11")
        self.assertEqual((r["k"]["newThisMonth"], r["k"]["inProgress"], r["k"]["completed"], r["k"]["planned"]),
                         (8, 5, 21, 4))
        self.assertEqual(r["k"]["oppPhaseFilled"], 0)  # #95 新列は空欄扱い
        self.assertEqual(sum(n for _, n in r["st"]), 30)
        self.assertEqual(sum(n for _, n in r["ty"]), 30)


if __name__ == "__main__":
    unittest.main()
