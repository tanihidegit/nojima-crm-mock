import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.opportunity_import import sf_lost_phase_update as m

A, B, C, D = "0065g00000d8J2v", "0065g00000d8J72", "0065g00000d8J73", "0065g00000d8J74"


def src(sf, phase):
    return {"商談ID": sf, "商談名": "【新築工事】PIIテスト / 失注", "取引先名": "秘密 太郎", "失注直前Phase": phase, "最終更新": "2025/07/19"}


def sp(oid, phase="1.資料請求/問い合わせ", outcome="失注", n=1):
    return {"id": str(n), "etag": '"e%d"' % n, "fields": {"OpportunityId": oid, "Phase": phase, "Outcome": outcome}}


def act(report, sf):
    return next(r for r in report if r["sf_opportunity_id"] == sf)


class FakeTransport:
    def __init__(self, items, status=200):
        self.items, self.status, self.patches = items, status, []

    def list_all(self, name):
        return self.items

    def patch(self, name, item_id, fields, etag):
        self.patches.append((name, item_id, fields, etag))
        return self.status, {}, {}


class T(unittest.TestCase):
    def test_phase_mapping(self):
        self.assertEqual(m.map_phase("03.受注"), "7.契約")
        self.assertEqual(m.map_phase("07.工事完了"), "7.契約")
        self.assertEqual(m.map_phase("3.資金計画"), "3.資金計画")
        self.assertIsNone(m.map_phase("UNKNOWN"))
        self.assertIsNone(m.map_phase("9.謎"))

    def test_plan_actions(self):
        rows = [src(A, "3.資金計画"), src(B, "UNKNOWN"), src(C, "03.受注"), src(D, "2.初回接客")]
        ledger = {A: "OPP-00001", B: "OPP-00002", C: "OPP-00003"}
        opps = [sp("OPP-00001", n=1), sp("OPP-00002", n=2), sp("OPP-00003", n=3)]
        r = m.build_plan(rows, ledger, opps)
        self.assertEqual((act(r, A)["action"], act(r, A)["target_phase"]), ("update", "3.資金計画"))
        self.assertEqual(act(r, B)["reason"], "PRIOR_PHASE_UNKNOWN")
        self.assertEqual((act(r, C)["action"], act(r, C)["target_phase"]), ("update", "7.契約"))
        self.assertEqual(act(r, D)["reason"], "NOT_IN_LEDGER")

    def test_fail_closed_cases(self):
        rows = [src(A, "3.資金計画"), src(B, "3.資金計画"), src(C, "3.資金計画"), src(D, "3.資金計画"), src(D, "2.初回接客")]
        ledger = {A: "OPP-00001", B: "OPP-00002", C: "OPP-00003"}
        opps = [sp("OPP-00001", outcome="進行中"), sp("OPP-00002", phase="5.プラン申込/概算見積り", n=2),
                sp("OPP-00003", phase="3.資金計画", n=3)]
        r = m.build_plan(rows, ledger, opps)
        self.assertEqual(act(r, A)["reason"], "OUTCOME_NOT_LOST")
        self.assertTrue(act(r, B)["reason"].startswith("PHASE_CONFLICT"))
        self.assertEqual((act(r, C)["action"], act(r, C)["reason"]), ("skip", "ALREADY_SET"))
        self.assertEqual(act(r, D)["reason"], "DUP_IN_FILE")
        r = m.build_plan([src("bad", "3.資金計画")], {}, [])
        self.assertEqual(r[0]["reason"], "BAD_SF_OPP_ID")
        r = m.build_plan([src(A, "3.資金計画")], {A: "OPP-00009"}, [])
        self.assertEqual(r[0]["reason"], "SP_NOT_FOUND")
        r = m.build_plan([src(A, "3.資金計画"), src(B, "2.初回接客")], {A: "OPP-00001", B: "OPP-00001"}, [sp("OPP-00001")])
        self.assertEqual({x["reason"] for x in r}, {"DUP_LEDGER_TARGET"})
        r = m.build_plan([src(A, "3.資金計画")], {A: "OPP-00001"}, [sp("OPP-00001"), sp("OPP-00001", n=2)])
        self.assertEqual(r[0]["reason"], "DUP_IN_SHAREPOINT")

    def test_apply_patches_phase_only(self):
        rows = [src(A, "3.資金計画"), src(B, "UNKNOWN")]
        report = m.build_plan(rows, {A: "OPP-00001", B: "OPP-00002"}, [sp("OPP-00001", n=1), sp("OPP-00002", n=2)])
        t = FakeTransport([])
        self.assertEqual(m.apply_updates(t, report), 1)
        self.assertEqual(t.patches, [("Opportunities", "1", {"Phase": "3.資金計画"}, '"e1"')])
        self.assertEqual(act(report, A)["action"], "applied")

    def test_apply_fails_closed(self):
        report = m.build_plan([src(A, "3.資金計画")], {A: "OPP-00001"}, [sp("OPP-00001")])
        with self.assertRaises(m.SafeError):
            m.apply_updates(FakeTransport([], status=412), report)
        item = sp("OPP-00001")
        del item["etag"]
        report = m.build_plan([src(A, "3.資金計画")], {A: "OPP-00001"}, [item])
        with self.assertRaises(m.SafeError):
            m.apply_updates(FakeTransport([]), report)

    def _write(self, d, name, fields, rows):
        p = Path(d, name)
        with open(p, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        return str(p)

    def test_dry_run_cli_report_has_no_pii_and_no_network(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as o:
            c = self._write(d, "c.csv", list(src(A, "x")), [src(A, "3.資金計画"), src(B, "UNKNOWN")])
            lg = self._write(d, "l.csv", ["sf_opportunity_id", "opportunity_id"],
                             [{"sf_opportunity_id": A, "opportunity_id": "OPP-00001"}])
            op = self._write(d, "o.csv", ["OpportunityId", "Phase", "Outcome"],
                             [{"OpportunityId": "OPP-00001", "Phase": "1.資料請求/問い合わせ", "Outcome": "失注"}])
            with patch("urllib.request.urlopen", side_effect=AssertionError("network")):
                rc = m.main(["--csv", c, "--opp-ledger", lg, "--opportunities", op, "--out-dir", o, "--dry-run"])
            self.assertEqual(rc, 0)
            text = Path(o, "report.csv").read_text(encoding="utf-8-sig")
            self.assertNotIn("秘密", text)
            self.assertNotIn("PIIテスト", text)
            s = json.loads(Path(o, "summary.json").read_text(encoding="utf-8"))
            self.assertEqual((s["actions"], s["outcome_changed"]), ({"update": 1, "hold": 1}, 0))

    def test_apply_requires_live_gate(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as o:
            c = self._write(d, "c.csv", list(src(A, "x")), [src(A, "3.資金計画")])
            lg = self._write(d, "l.csv", ["sf_opportunity_id", "opportunity_id"], [])
            with patch.dict("os.environ", {}, clear=False):
                rc = m.main(["--csv", c, "--opp-ledger", lg, "--out-dir", o, "--apply"],
                            transport_factory=lambda *a: self.fail("no transport"))
            self.assertEqual(rc, 2)

    def test_out_dir_inside_repo_refused(self):
        self.assertEqual(m.main(["--csv", "x", "--opp-ledger", "y", "--out-dir", str(m.repo_root() / "tmp_out")]), 2)


if __name__ == "__main__":
    unittest.main()
