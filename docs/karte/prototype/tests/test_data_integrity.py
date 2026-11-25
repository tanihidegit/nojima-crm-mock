"""カルテ v2 ローカルプロトタイプのデータ整合性テスト（標準ライブラリのみ・通信なし）。

実行: python -I docs/karte/prototype/tests/test_data_integrity.py
"""
import json
from pathlib import Path
import re
import unittest

PROTO = Path(__file__).resolve().parents[1]
DATA = PROTO / "data"
HTML = PROTO / "karte_v2_local.html"
V2_MOCK = PROTO.parent / "mocks" / "karte_v2_proposal.html"

CUSTOMER_STATUS = {"見込み", "商談中", "OB", "小口のみ"}
WORK_STATUS = {"計画", "施工中", "完成引渡済"}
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

    def test_every_customer_has_property(self):
        owners = {p["CustomerId"] for p in self.properties}
        self.assertEqual(owners, self.cust_ids)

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
            if w["WorkStatus"] == "完成引渡済":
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

    def test_matches_v2_proposal_mock(self):
        """PR #102 の v2 モック(karte_v2_proposal.html)と同一の顧客・物件・工事であること。"""
        if not V2_MOCK.exists():
            self.skipTest("v2 モックが無い")
        m = re.search(r"const D=(\{.*?\});\n", V2_MOCK.read_text(encoding="utf-8"), re.S)
        self.assertIsNotNone(m)
        d = json.loads(m.group(1))
        self.assertEqual([c["id"] for c in d["customers"]], [c["CustomerId"] for c in self.customers])
        self.assertEqual([c["name"] for c in d["customers"]], [c["Title"] for c in self.customers])
        self.assertEqual([p["id"] for p in d["properties"]], [p["PropertyId"] for p in self.properties])
        self.assertEqual([(w["id"], w["cid"], w["pid"], w["status"]) for w in d["works"]],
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


if __name__ == "__main__":
    unittest.main()
