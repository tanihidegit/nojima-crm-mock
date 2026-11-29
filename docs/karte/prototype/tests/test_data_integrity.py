"""カルテ v2 ローカルプロトタイプのデータ整合性テスト（標準ライブラリのみ・通信なし）。

実行: python -I docs/karte/prototype/tests/test_data_integrity.py
"""
import csv
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

PROTO = Path(__file__).resolve().parents[1]
DATA = PROTO / "data"
HTML = PROTO / "karte_v2_local.html"
SAMPLE = PROTO.parents[2] / "provisioning" / "sample"

CUSTOMER_STATUS = {"見込み", "商談中", "OB", "小口のみ"}
WORK_STATUS = {"図面確定", "建築確認申請許可済み", "デザイナー打合せ完了", "発注会完了", "着工", "上棟", "大工完了", "引き渡し"}
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def load(name):
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


class DataIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.customers = load("customers")
        cls.properties = load("properties")
        cls.works = load("work_history")
        cls.cust_ids = {c["CustomerId"] for c in cls.customers}
        cls.prop_by_id = {p["PropertyId"]: p for p in cls.properties}

    def test_counts_are_30(self):
        self.assertEqual(len(self.customers), 30)
        self.assertEqual(len(self.properties), 30)
        self.assertEqual(len(self.works), 30)

    def test_ids_unique_and_formatted(self):
        self.assertEqual(len(self.cust_ids), len(self.customers))
        for c in self.customers:
            self.assertRegex(c["CustomerId"], r"^C\d{4}$")
        self.assertEqual(len(self.prop_by_id), len(self.properties))
        for p in self.properties:
            self.assertRegex(p["PropertyId"], r"^B\d{4}$")
        wids = [w["WorkId"] for w in self.works]
        self.assertEqual(len(set(wids)), len(wids))
        for w in wids:
            self.assertRegex(w, r"^W\d{5}$")

    def test_property_customer_resolves(self):
        for p in self.properties:
            self.assertIn(p["CustomerId"], self.cust_ids, p["PropertyId"])

    def test_work_references_resolve(self):
        for w in self.works:
            self.assertIn(w["CustomerId"], self.cust_ids, w["WorkId"])
            self.assertIn(w["PropertyId"], self.prop_by_id, w["WorkId"])
            self.assertEqual(self.prop_by_id[w["PropertyId"]]["CustomerId"], w["CustomerId"],
                             f'{w["WorkId"]}: 物件の顧客と工事の顧客が不一致')

    def test_property_owners_are_customers(self):
        """SSOT(provisioning/sample)では物件を持たない顧客もいる。物件の持ち主は必ず顧客に存在すること。"""
        owners = {p["CustomerId"] for p in self.properties}
        self.assertTrue(owners <= self.cust_ids)
        self.assertGreater(len(owners), 0)

    def test_choice_values(self):
        for c in self.customers:
            self.assertIn(c["CustomerStatus"], CUSTOMER_STATUS)
        for w in self.works:
            self.assertIn(w["WorkStatus"], WORK_STATUS)

    def test_dates(self):
        for c in self.customers:
            self.assertRegex(c["LastContactOn"], ISO)
        for w in self.works:
            self.assertRegex(w["StartDate"], ISO)
            if w["WorkStatus"] == "引き渡し":
                self.assertRegex(w["CompletedOn"], ISO)
                self.assertGreaterEqual(w["CompletedOn"], w["StartDate"], w["WorkId"])
            else:
                self.assertEqual(w["CompletedOn"], "", w["WorkId"])

    def test_all_fictional(self):
        for c in self.customers:
            self.assertIn("(架空)", c["Title"])
        for p in self.properties:
            self.assertIn("(架空)", p["Title"])
        for w in self.works:
            self.assertIn("(架空)", w["Title"])

    def test_matches_provisioning_sample_ssot(self):
        """provisioning/sample/*.csv (SSOT) と ID・順序・名称・ステータスが一致すること(再生成: tools/sync_from_sample.py)。"""
        def rows(name):
            with open(SAMPLE / f"{name}.csv", encoding="utf-8-sig", newline="") as f:
                return list(csv.DictReader(f))
        self.assertEqual([(c["CustomerId"], c["Title"], c["CustomerStatus"]) for c in rows("customers")],
                         [(c["CustomerId"], c["Title"], c["CustomerStatus"]) for c in self.customers])
        self.assertEqual([(p["PropertyId"], p["Customer"], p["Title"]) for p in rows("properties")],
                         [(p["PropertyId"], p["CustomerId"], p["Title"]) for p in self.properties])
        self.assertEqual([(w["WorkId"], w["Customer"], w["Property"], w["WorkStatus"]) for w in rows("work_history")],
                         [(w["WorkId"], w["CustomerId"], w["PropertyId"], w["WorkStatus"]) for w in self.works])


class HtmlConsistency(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = HTML.read_text(encoding="utf-8")

    def test_inline_data_equals_json_files(self):
        m = re.search(r'<script id="karte-data" type="application/json">(.*?)</script>', self.html, re.S)
        self.assertIsNotNone(m, "埋め込みデータが無い")
        inline = json.loads(m.group(1))
        for name in ("customers", "properties", "work_history"):
            self.assertEqual(inline[name], load(name), f"{name}.json と埋め込みが不一致（build し直す）")

    def test_no_external_resources_or_network(self):
        self.assertNotRegex(self.html, r"https?://")
        self.assertNotRegex(self.html, r"//cdn|//unpkg")
        for bad in ("fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "import(", "<link", "src="):
            self.assertNotIn(bad, self.html, bad)

    def test_no_frameworks(self):
        for bad in ("React", "Vue", "jQuery", "angular"):
            self.assertNotIn(bad, self.html, bad)

    def test_pending_schema_notice_present(self):
        self.assertIn("schema適用後に反映", self.html)
        for col in ("OpportunityPhase", "ContractStatus", "AfterServiceStatus"):
            self.assertIn(col, self.html)


def _pure_js():
    """HTML 内 /*PURE-BEGIN*/../*PURE-END*/ の純粋関数（DOM 非依存）を node で評価するためのソースを返す。"""
    html = HTML.read_text(encoding="utf-8")
    m = re.search(r"/\*PURE-BEGIN\*/(.*?)/\*PURE-END\*/", html, re.S)
    assert m, "PURE ブロックが無い"
    return "var HIST_MAX=10;" + m.group(1)


def run_node(expr, data):
    """純粋関数ブロックを評価し expr(JSON入力 D) の結果を JSON で返す。node が無ければ skip。"""
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node が無い")
    prog = _pure_js() + "\nvar D=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(" + expr + "));"
    r = subprocess.run([node, "-e", prog], input=json.dumps(data), capture_output=True, text=True,
                       encoding="utf-8", timeout=30)
    if r.returncode != 0:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


class ExportAndFilter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.customers = load("customers")
        cls.works = load("work_history")

    def test_filter_status_matches_python_reference(self):
        """filter=status:OB / 複数キー(AND)・同一キー(OR)・未知キー無視が期待どおり。"""
        ob = [c["CustomerId"] for c in self.customers if c["CustomerStatus"] == "OB"]
        both = [c["CustomerId"] for c in self.customers
                if c["CustomerStatus"] in ("OB", "見込み") and c["Area"] == "魚津市"]
        got = run_node(
            "[applyFilters(D,'',parseFilter('status:OB')).map(c=>c.CustomerId),"
            "applyFilters(D,'',parseFilter('status:OB,status:見込み,area:魚津市,bogus:x,status:')).map(c=>c.CustomerId),"
            "parseFilter('nocolon').length]", self.customers)
        self.assertEqual(got[0], ob)
        self.assertEqual(got[1], both)
        self.assertEqual(got[2], 0)
        self.assertGreater(len(ob), 0)
        # 本体スクリプト全体が構文として有効（DOM 部分の壊れを検出）
        html = HTML.read_text(encoding="utf-8")
        script = re.findall(r"<script>(.*?)</script>", html, re.S)[-1]
        self.assertTrue(run_node("(function(){new Function(D);return true})()", script))

    def test_all_customers_csv(self):
        """全顧客CSV: ヘッダ+30行・列順固定・パースし直すと元データと一致。"""
        text = run_node("customersCsv(D)", self.customers)
        rows = list(csv.reader(io.StringIO(text, newline="")))
        self.assertEqual(len(rows), 31)
        self.assertEqual(rows[0], ["CustomerId", "Title", "CustomerType", "CustomerStatus",
                                   "SalesRep", "Area", "LastContactOn", "LastContactNote"])
        for row, c in zip(rows[1:], self.customers):
            self.assertEqual(row, [c[k] for k in rows[0]])

    def test_customer_detail_csv_has_works(self):
        """選択顧客CSV: 工事1件=1行（着工昇順）、工事の無い顧客は工事列が空の1行。"""
        c = next(x for x in self.customers if x["CustomerId"] == "C1001")
        ws = [w for w in self.works if w["CustomerId"] == "C1001"]
        text = run_node("detailCsv(D.c,D.ws)", {"c": c, "ws": ws})
        rows = list(csv.DictReader(io.StringIO(text, newline="")))
        self.assertEqual([r["WorkId"] for r in rows], [w["WorkId"] for w in sorted(ws, key=lambda w: w["StartDate"])])
        self.assertTrue(all(r["CustomerId"] == "C1001" for r in rows))
        self.assertEqual(rows[0]["WorkTitle"], sorted(ws, key=lambda w: w["StartDate"])[0]["Title"])  # 顧客Titleと列名が衝突しない
        self.assertIn("OpportunityPhase", rows[0])  # #95 新列は出力のみ（編集機能なし）
        empty = list(csv.DictReader(io.StringIO(run_node("detailCsv(D.c,[])", {"c": c}), newline="")))
        self.assertEqual(len(empty), 1)
        self.assertEqual(empty[0]["WorkId"], "")

    def test_csv_quoting_and_formula_guard(self):
        """カンマ/引用符/改行はクォート、=,+,-,@ 始まりは ' 前置（CSVインジェクション対策）。"""
        got = run_node("[csvCell('a,b'),csvCell('say \"hi\"'),csvCell('l1\\nl2'),csvCell('=1+1'),"
                       "csvCell('+x'),csvCell('-x'),csvCell('@x'),csvCell(null),csvCell('2026-07-19')]", {})
        self.assertEqual(got, ['"a,b"', '"say ""hi"""', '"l1\nl2"', "'=1+1", "'+x", "'-x", "'@x", "", "2026-07-19"])

    def test_history_max10_dedupe_and_summary(self):
        """検索履歴は最大10件・重複は先頭に移動・空は無視。一括選択の集計はステータス別件数と一致。"""
        got = run_node("(function(){var h=[];for(var i=0;i<15;i++)h=pushHistory(h,'q'+i);"
                       "var r=[h.length,h[0],pushHistory(h,'q10')[0],pushHistory(h,'q10').length,"
                       "pushHistory(h,'q5')[0],pushHistory(h,'  ').length];return r})()", {})
        self.assertEqual(got, [10, "q14", "q10", 10, "q5", 10])
        ids = ["C1001", "C1002", "C1003", "C1004"]
        sel = [c for c in self.customers if c["CustomerId"] in ids]
        s = run_node("summarize(D)", sel)
        self.assertEqual(s["count"], 4)
        expected = {}
        for c in sel:
            expected[c["CustomerStatus"]] = expected.get(c["CustomerStatus"], 0) + 1
        self.assertEqual(s["byStatus"], expected)


if __name__ == "__main__":
    unittest.main()
