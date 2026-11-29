"""カルテ v3 統合ジャーニー（商談→契約→工事→アフター）モックのテスト（標準ライブラリのみ・通信なし）。

純粋関数（HTML 内 /*PURE-BEGIN*/../*PURE-END*/）を node で評価する。node が無い環境では該当テストは skip。
実行: python -I docs/karte/prototype/tests/test_journey.py
"""
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

PROTO = Path(__file__).resolve().parents[1]
DATA = PROTO / "data"
HTML = PROTO / "mocks" / "karte_v3_unified.html"
V2 = PROTO / "karte_v2_local.html"
JOURNEY = DATA / "customer_journey_C1001.json"

PHASES = {"資料請求", "初回提案", "見積提示", "交渉中", "成約", "失注"}  # OPPORTUNITIES_LIST_DESIGN §2
CONTRACT_STATUS = {"未契約", "仮契約", "本契約", "完了", "解約"}  # lists.json ContractStatus
CONTRACT_TYPE = {"本契約", "追加契約", "変更契約"}  # CONTRACTS_LIST_DESIGN §2
AFTER_STATUS = {"対応不要", "対応中", "完了", "再訪予定"}  # lists.json AfterServiceStatus
WORK_STATUS = {"図面確定", "建築確認申請許可済み", "デザイナー打合せ完了", "発注会完了", "着工", "上棟", "大工完了", "引き渡し"}
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def html_text():
    return HTML.read_text(encoding="utf-8")


def embedded(script_id):
    m = re.search(r'<script id="%s" type="application/json">(.*?)</script>' % script_id, html_text(), re.S)
    assert m, script_id + " が無い"
    return json.loads(m.group(1))


def run_node(expr, data):
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node が無い")
    m = re.search(r"/\*PURE-BEGIN\*/(.*?)/\*PURE-END\*/", html_text(), re.S)
    assert m, "PURE ブロックが無い"
    prog = (m.group(1) + "\nvar D=JSON.parse(require('fs').readFileSync(0,'utf8'));"
            "process.stdout.write(JSON.stringify(" + expr + "));")
    r = subprocess.run([node, "-e", prog], input=json.dumps(data), capture_output=True, text=True,
                       encoding="utf-8", timeout=30)
    if r.returncode != 0:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


class JourneyData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.j = json.loads(JOURNEY.read_text(encoding="utf-8"))

    def test_counts_match_spec(self):
        j = self.j
        self.assertEqual(
            (len(j["opportunities"]), len(j["contracts"]), len(j["works"]), len(j["afterServices"])),
            (2, 2, 3, 1))

    def test_all_rows_belong_to_c1001(self):
        for key in ("opportunities", "contracts", "works", "afterServices", "activities"):
            for row in self.j[key]:
                self.assertEqual(row["CustomerId"], "C1001", key)
        self.assertEqual(self.j["customer"]["CustomerId"], "C1001")

    def test_choice_values_follow_design(self):
        for o in self.j["opportunities"]:
            self.assertIn(o["Phase"], PHASES)
        for c in self.j["contracts"]:
            self.assertIn(c["Status"], CONTRACT_STATUS)
            self.assertIn(c["ContractType"], CONTRACT_TYPE)
        for w in self.j["works"]:
            self.assertIn(w["WorkStatus"], WORK_STATUS)
        for a in self.j["afterServices"]:
            self.assertIn(a["Status"], AFTER_STATUS)

    def test_references_resolve(self):
        j = self.j
        work_ids = {w["WorkId"] for w in j["works"]}
        opp_ids = {o["OpportunityId"] for o in j["opportunities"]}
        for c in j["contracts"]:
            self.assertIn(c["WorkId"], work_ids)
            self.assertIn(c["OpportunityId"], opp_ids)
        for a in j["afterServices"]:
            self.assertIn(a["WorkId"], work_ids)
        for o in j["opportunities"]:
            self.assertIn(o["WorkId"], work_ids)

    def test_ids_unique_and_dates_iso(self):
        j = self.j
        for key, idk in (("opportunities", "OpportunityId"), ("contracts", "ContractId"), ("works", "WorkId"),
                         ("afterServices", "AfterServiceId"), ("activities", "ActivityId")):
            ids = [r[idk] for r in j[key]]
            self.assertEqual(len(ids), len(set(ids)), key)
        for o in j["opportunities"]:
            for k in ("OpenedOn", "ExpectedCloseOn", "ClosedOn"):
                self.assertTrue(o[k] == "" or ISO.match(o[k]), k)
        for c in j["contracts"]:
            self.assertRegex(c["SignedOn"], ISO)
        self.assertRegex(j["_meta"]["asOf"], ISO)

    def test_synthetic_marker_and_names(self):
        self.assertTrue(self.j["_meta"]["synthetic"])
        self.assertIn("架空", self.j["customer"]["Title"])
        for key in ("opportunities", "contracts", "afterServices"):
            for r in self.j[key]:
                self.assertIn("(架空)", r["Title"], key)

    def test_existing_rows_match_prototype_data(self):
        """既存 JSON（work_history / timeline_extra / activity_logs）由来の行は値を変えていない。"""
        known = {w["WorkId"]: w for w in json.loads((DATA / "work_history.json").read_text(encoding="utf-8"))}
        known.update({w["WorkId"]: w for w in json.loads((DATA / "timeline_extra.json").read_text(encoding="utf-8"))})
        for w in self.j["works"]:
            src = known[w["WorkId"]]
            for k in ("Title", "WorkType", "StartDate", "CompletedOn", "WorkStatus", "PropertyId"):
                self.assertEqual(w[k], src[k], w["WorkId"] + "." + k)
        acts = {a["ActivityId"]: a for a in json.loads((DATA / "activity_logs.json").read_text(encoding="utf-8"))}
        for a in self.j["activities"]:
            if a["ActivityId"] in acts:
                for k in ("Title", "ActivityType", "ActivityDateTime", "Outcome"):
                    self.assertEqual(a[k], acts[a["ActivityId"]][k], a["ActivityId"] + "." + k)

    def test_customer_matches_customers_json(self):
        src = next(c for c in json.loads((DATA / "customers.json").read_text(encoding="utf-8"))
                   if c["CustomerId"] == "C1001")
        for k in ("Title", "CustomerStatus", "SalesRep", "Area"):
            self.assertEqual(self.j["customer"][k], src[k])


class JourneyHtml(unittest.TestCase):
    def test_embedded_json_matches_file(self):
        self.assertEqual(embedded("journey-data"), json.loads(JOURNEY.read_text(encoding="utf-8")))

    def test_embedded_customers_match_customers_json(self):
        src = json.loads((DATA / "customers.json").read_text(encoding="utf-8"))
        want = [{k: c[k] for k in ("CustomerId", "Title", "CustomerStatus", "SalesRep")} for c in src]
        self.assertEqual(embedded("journey-customers"), want)

    def test_fully_local_no_external_refs(self):
        t = html_text()
        self.assertNotRegex(t, r"(?i)(src|href)\s*=\s*[\"']?(https?:)?//")
        self.assertNotRegex(t, r"(?i)@import|url\(\s*[\"']?https?:")
        self.assertNotRegex(t, r"(?i)\b(fetch|XMLHttpRequest|WebSocket|sendBeacon)\b")
        self.assertNotRegex(t, r"https?://")

    def test_v2_is_untouched_and_not_referenced_as_data_source(self):
        self.assertTrue(V2.exists())
        self.assertIn("karte-activity", V2.read_text(encoding="utf-8"))
        self.assertNotIn("journey", V2.read_text(encoding="utf-8").lower())

    def test_layout_has_four_stage_headers_and_dummy_tags(self):
        t = html_text()
        for stage in ("商談", "契約", "工事", "アフター"):
            self.assertIn("<div>" + stage, t)
        self.assertGreaterEqual(t.count('class="dashtag">dummy'), 3)

    def test_tone_classes_defined(self):
        t = html_text()
        for c in ("t-won", "t-pros", "t-lost", "t-plan"):
            self.assertIn("." + c + "{", t)


class JourneyPure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.j = json.loads(JOURNEY.read_text(encoding="utf-8"))

    def test_phase_tones(self):
        self.assertEqual(run_node("[toneOfPhase('成約'),toneOfPhase('失注'),toneOfPhase('見積提示'),toneOfPhase('')]", None),
                         ["won", "lost", "pros", "gr"])

    def test_contract_and_after_tones(self):
        self.assertEqual(run_node("[toneOfContract('本契約'),toneOfContract('仮契約'),toneOfContract('解約'),"
                                  "toneOfAfter('対応中'),toneOfAfter('完了')]", None),
                         ["won", "pros", "lost", "pros", "won"])

    def test_elapsed_days_open_and_closed(self):
        r = run_node("[elapsedDays(D.afterServices[0],D._meta.asOf),"
                     "elapsedDays({ReceivedOn:'2026-01-01',CompletedOn:'2026-01-31'},'2026-11-27'),"
                     "elapsedDays({ReceivedOn:''},'2026-11-27')]", self.j)
        self.assertEqual(r, [114, 30, None])

    def test_chains_link_opportunity_contract_work_after(self):
        r = run_node("buildChains(D).map(function(c){return[c.work&&c.work.WorkId,c.opportunities.length,"
                     "c.contracts.length,c.afters.length]})", self.j)
        self.assertEqual(r, [["WX0002", 0, 0, 0], ["W00001", 1, 1, 1], ["W00002", 1, 1, 0]])

    def test_orphan_opportunity_becomes_standalone_chain(self):
        j = json.loads(json.dumps(self.j))
        j["opportunities"].append({"OpportunityId": "OPP-X", "Title": "失注(架空)", "CustomerId": "C1001", "WorkId": "",
                                   "Phase": "失注", "EstimatedAmount": 500000, "Probability": 0})
        r = run_node("buildChains(D).map(function(c){return[c.work&&c.work.WorkId,c.opportunities.length]})", j)
        self.assertEqual(r[-1], [None, 1])
        self.assertEqual(len(r), 4)

    def test_events_sorted_desc_and_cover_all_kinds(self):
        ev = run_node("buildEvents(D)", self.j)
        dates = [e["date"] for e in ev]
        self.assertEqual(dates, sorted(dates, reverse=True))
        self.assertEqual({e["kind"] for e in ev}, {"opp", "ctr", "wrk", "aft", "act"})

    def test_events_ignore_other_customers(self):
        j = json.loads(json.dumps(self.j))
        j["contracts"].append({"ContractId": "CT-Z", "Title": "他顧客", "CustomerId": "C1002", "WorkId": "WZ",
                               "Status": "本契約", "Amount": 1, "SignedOn": "2026-01-01"})
        ev = run_node("buildEvents(D)", j)
        self.assertFalse([e for e in ev if "他顧客" in e["title"]])

    def test_summary(self):
        s = run_node("summarize(D)", self.j)
        self.assertEqual((s["opportunities"], s["won"], s["lost"], s["contracts"], s["contractTotal"], s["works"],
                          s["openAfter"]), (2, 2, 0, 2, 4130000, 3, 1))

    def test_fmt_yen_and_escape(self):
        self.assertEqual(run_node("[fmtYen(2380000),fmtYen(''),fmtYen(null),esc('<a href=\"x\">&')]", None),
                         ["¥2,380,000", "—", "—", "&lt;a href=&quot;x&quot;&gt;&amp;"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
