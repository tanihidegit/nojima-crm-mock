"""Browser-free lifecycle, role-boundary, and source-mode regression checks."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
HTML = (HERE / "index.html").read_text(encoding="utf-8")
DATA = json.loads(re.search(r'<script id="karte-data" type="application/json">(.*?)</script>', HTML, re.S).group(1))


class LifecycleSections(unittest.TestCase):
    def test_canonical_relations_and_schema(self):
        self.assertNotIn("deals", DATA)
        opps = {x["id"]: x for x in DATA["opportunities"]}
        self.assertEqual(len(opps), len(DATA["opportunities"]))
        works = {x["id"]: x for x in DATA["projects"]}
        contracts = {x["id"]: x for x in DATA["contracts"]}
        customers = {x["id"] for x in DATA["customers"]}
        allowed = {"新築工事", "リフォーム工事(100万円以上)", "小口工事(100万円未満)", "増改築工事", "大規模リノベーション"}
        for o in opps.values():
            self.assertIn(o["cid"], customers)
            self.assertRegex(o["id"], r"^OPP-\d{4}$")
            self.assertIn(o["WorkCategory"], allowed)
            if o["WorkId"]:
                self.assertIn(o["WorkId"], works)
                self.assertEqual(o["WorkId"], o["WorkCode"])
        for c in contracts.values():
            self.assertIn(c["did"], opps)
            self.assertEqual(opps[c["did"]]["outcome"], "成約")
        for p in DATA["payments"]:
            self.assertRegex(p["id"], r"^PAY-\d{4}$")
            self.assertIn(p["WorkId"], works)
            self.assertEqual(p["WorkId"], p["WorkCode"])
            self.assertEqual(contracts[works[p["WorkId"]]["kid"]]["cid"], p["cid"])

    def test_sort_role_and_source_mode_guards(self):
        for label in ("ExpectedCloseOn", "見込値・参考表示", "売上正本ではありません", "税区分未確定",
                      "営業・工事=Read / 設計=未付与（非表示） / 管理者=Full"):
            self.assertIn(label, HTML)
        order = [HTML.index('section("' + key + '"') for key in ("properties", "deals", "projects", "payments", "afters")]
        self.assertEqual(order, sorted(order))
        self.assertIn("Array.isArray(D.deals)?D.deals:[]", HTML)
        self.assertIn("delete D.deals", HTML)
        self.assertIn('var priority=(b.outcome==="進行中"?1:0)-(a.outcome==="進行中"?1:0)', HTML)
        self.assertIn('var ad=a.ExpectedCloseOn||"",bd=b.ExpectedCloseOn||""', HTML)
        self.assertIn('if(currentRole!=="design")', HTML)
        self.assertIn('section("payments"', HTML)
        self.assertIn("SharePoint REST 未接続（取得対象外）", HTML)
        self.assertIn('spDs?"none":"mock"', HTML)
        self.assertIn("SharePoint REST 未接続（取得対象外）: Opportunities", HTML)
        self.assertIn("SharePoint REST 未接続（取得対象外）: Payments", HTML)
        self.assertIn("SharePoint REST 未接続（取得対象外）: AfterService", HTML)
        self.assertIn('id="karte-role"', HTML)
        self.assertIn('new URLSearchParams(location.search||"").get("role")', HTML)
        self.assertIn('d.afters.slice().sort', HTML)
        self.assertIn('a.cost||"—"', HTML)
        self.assertIn('a.propertyCode||"—"', HTML)
        self.assertIn("この顧客に紐づく商談はありません（0件）", HTML)
        self.assertIn("入金データはありません（0件）", HTML)
        self.assertNotIn("アフター・点検データはありません（0件）", HTML)

    def test_xss_values_render_as_text(self):
        self.assertIn("textContent", HTML)
        self.assertNotRegex(HTML, r"innerHTML\s*=")
        self.assertIn("NextActionNote", HTML)
        hostile = {"Title": "<img src=x onerror=alert(1)>"}
        self.assertEqual(json.loads(json.dumps(hostile))["Title"], hostile["Title"])

    def test_javascript_syntax(self):
        node = shutil.which("node")
        self.assertIsNotNone(node, "node is required for offline JavaScript syntax validation")
        inline = re.search(r"<script>(.*?)</script>", HTML, re.S).group(1)
        for label, source in (("index inline script", inline), ("SharePoint REST client", (HERE / "sp_rest_client.js").read_text(encoding="utf-8"))):
            result = subprocess.run([node, "--check", "-"], input=source, text=True, capture_output=True, cwd=HERE, encoding="utf-8")
            self.assertEqual(result.returncode, 0, label + ": " + result.stderr)


if __name__ == "__main__":
    unittest.main()
