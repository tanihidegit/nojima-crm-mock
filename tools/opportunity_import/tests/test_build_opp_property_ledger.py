import csv
import json
import tempfile
import unittest
from pathlib import Path

from tools.opportunity_import import build_opp_property_ledger as m


def o(oid, cc="C-1", outcome="成約", pc=""):
    return {"OpportunityId": oid, "CustomerCode": cc, "Outcome": outcome, "PropertyCode": pc}


def p(pid, cc="C-1"):
    return {"PropertyId": pid, "CustomerCode": cc}


def w(wid, cc="C-1", pc="", oc=""):
    return {"WorkId": wid, "CustomerCode": cc, "PropertyCode": pc, "OpportunityCode": oc}


def run(opps, props, works):
    led, un, st = m.build_property_ledger(opps, props, works)
    return {r["opportunity_id"]: (r["property_code"], r["basis"]) for r in led}, {u["opportunity_id"]: u["reason"] for u in un}, st


class T(unittest.TestCase):
    def test_direct_work_link(self):
        led, un, _ = run([o("OPP-00001")], [p("P-1"), p("P-2")], [w("W-1", pc="P-2", oc="OPP-00001")])
        self.assertEqual({"OPP-00001": ("P-2", "WORK_OPPORTUNITY_CODE")}, led)
        self.assertEqual({}, un)

    def test_customer_work_single_property(self):
        led, _, _ = run([o("OPP-00001")], [p("P-1"), p("P-2")], [w("W-1", pc="P-1")])
        self.assertEqual(("P-1", "WORK_CUSTOMER"), led["OPP-00001"])

    def test_work_of_other_opportunity_is_excluded(self):
        led, un, _ = run([o("OPP-00001")], [p("P-1"), p("P-2")], [w("W-1", pc="P-1", oc="OPP-00009")])
        self.assertEqual({}, led)
        self.assertEqual("AMBIGUOUS_PROPERTY", un["OPP-00001"])

    def test_customer_single_property_fallback(self):
        led, _, _ = run([o("OPP-00001")], [p("P-1"), p("P-9", "C-2")], [])
        self.assertEqual(("P-1", "CUSTOMER_SINGLE_PROPERTY"), led["OPP-00001"])

    def test_no_property_and_ambiguous_are_held(self):
        _, un, _ = run([o("OPP-00001"), o("OPP-00002", "C-2")], [p("P-1", "C-2"), p("P-2", "C-2")], [])
        self.assertEqual("NO_PROPERTY", un["OPP-00001"])
        self.assertEqual("AMBIGUOUS_PROPERTY", un["OPP-00002"])

    def test_multiple_won_opps_need_direct_link(self):
        led, un, _ = run([o("OPP-00001"), o("OPP-00002")], [p("P-1")], [w("W-1", pc="P-1", oc="OPP-00002")])
        self.assertEqual("MULTIPLE_WON_OPPS_NO_DIRECT_LINK", un["OPP-00001"])
        self.assertEqual(("P-1", "WORK_OPPORTUNITY_CODE"), led["OPP-00002"])

    def test_property_of_other_customer_is_mismatch(self):
        _, un, _ = run([o("OPP-00001")], [p("P-1", "C-2")], [w("W-1", pc="P-1", oc="OPP-00001")])
        self.assertEqual("PROPERTY_CUSTOMER_MISMATCH", un["OPP-00001"])

    def test_existing_property_code(self):
        led, un, st = run([o("OPP-00001", pc="P-1"), o("OPP-00002", "C-2", pc="P-1")], [p("P-1")], [])
        self.assertEqual({}, led)
        self.assertEqual(1, st["already_linked"])
        self.assertEqual("EXISTING_PROPERTY_CONFLICT", un["OPP-00002"])

    def test_non_won_and_bad_ids_handled(self):
        led, un, st = run([o("OPP-00001", outcome="失注"), o("BAD", cc="C-1"), o("OPP-00003", cc="")], [p("P-1")], [])
        self.assertEqual({}, led)
        self.assertEqual(2, st["won_opportunities"])
        self.assertEqual("NO_CUSTOMER_CODE", un["OPP-00003"])
        self.assertEqual("BAD_OPPORTUNITY_ID", un["BAD"])

    def test_cli_writes_outputs_and_refuses_repo_dir(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for name, rows in (("o.csv", [o("OPP-00001")]), ("p.csv", [p("P-1")]), ("w.csv", [w("W-1")])):
                with open(d / name, "w", encoding="utf-8-sig", newline="") as f:
                    wr = csv.DictWriter(f, fieldnames=list(rows[0]))
                    wr.writeheader()
                    wr.writerows(rows)
            args = ["--opportunities", str(d / "o.csv"), "--properties", str(d / "p.csv"), "--works", str(d / "w.csv")]
            self.assertEqual(0, m.main(args + ["--out-dir", str(d / "out")]))
            summary = json.loads((d / "out" / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(1, summary["ledger_rows"])
            self.assertEqual(2, m.main(args + ["--out-dir", str(m.repo_root() / "tmp_should_refuse")]))


if __name__ == "__main__":
    unittest.main()
