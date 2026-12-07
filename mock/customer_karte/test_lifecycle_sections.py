"""Browser-free regression checks for the lifecycle sections in the local mock."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
HTML = (HERE / "index.html").read_text(encoding="utf-8")
DATA = json.loads(re.search(
    r'<script id="karte-data" type="application/json">(.*?)</script>', HTML, re.S
).group(1))


class LifecycleSections(unittest.TestCase):
    def test_mock_data_and_safe_empty_fallbacks(self):
        self.assertTrue(DATA["opportunities"])
        self.assertTrue(DATA["payments"])
        self.assertEqual({x["outcome"] for x in DATA["opportunities"]}, {"進行中", "成約"})
        self.assertIn('Array.isArray(D.opportunities)?D.opportunities:[]', HTML)
        self.assertIn('Array.isArray(D.payments)?D.payments:[]', HTML)
        self.assertIn("この顧客に紐づく商談はありません（0件）", HTML)
        self.assertIn("入金データはありません（0件）", HTML)
        self.assertIn("アフター・点検データはありません（0件）", HTML)

    def test_required_labels_and_section_order(self):
        for label in ("1.資料請求/問い合わせ", "2.初回接客", "3.資金計画",
                      "4.土地提案/決定", "5.プラン申込/概算見積り",
                      "6.プラン修正/本見積り", "7.契約", "進行中", "成約",
                      "失注", "契約解除", "見込値・参考表示", "売上正本ではありません"):
            self.assertIn(label, HTML)
        order = [HTML.index('section("' + key + '"') for key in
                 ("properties", "deals", "projects", "payments", "afters")]
        self.assertEqual(order, sorted(order))

    def test_javascript_syntax(self):
        node = shutil.which("node")
        self.assertIsNotNone(node, "node is required for offline JavaScript syntax validation")
        inline = re.search(r'<script>(.*?)</script>', HTML, re.S).group(1)
        for label, source in (("index inline script", inline),
                              ("SharePoint REST client", (HERE / "sp_rest_client.js").read_text(encoding="utf-8"))):
            result = subprocess.run([node, "--check", "-"], input=source, text=True,
                                    capture_output=True, cwd=HERE, encoding="utf-8")
            self.assertEqual(result.returncode, 0, label + ": " + result.stderr)


if __name__ == "__main__":
    unittest.main()
