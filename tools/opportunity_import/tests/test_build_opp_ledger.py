import csv
import json
import tempfile
import unittest
from pathlib import Path

from tools.opportunity_import import build_opp_ledger as m

A, B, C, D = "0065g00000d8J2v", "0065g00000d8J72", "0065g00000d8J73", "0065g00000d8J74"


def h(sf, name, acct="秘密 太郎"):
    return {"商談名": name, "商談 ID": sf, "取引先名": acct}


def o(oid, title, cc="C-1"):
    return {"OpportunityId": oid, "Title": title, "CustomerCode": cc}


def run(hist, opps, cust=None, only=None):
    return m.build_ledger(m.collect_sf(hist, only), opps, cust)


class T(unittest.TestCase):
    def test_title_key_ignores_phase_suffix_and_width(self):
        self.assertEqual(m.title_key("【新築工事】浅尾 昌彦 / 失注"), m.title_key("【新築工事】浅尾昌彦 / 7.契約"))
        self.assertEqual(m.title_key("【新築工事】ＡＢ・太郎"), m.title_key("【新築工事】ab太郎 / 失注"))

    def test_unique_match(self):
        led, un, _ = run([h(A, "【新築工事】浅尾昌彦 / 失注"), h(A, "【新築工事】浅尾昌彦 / 失注")],
                         [o("OPP-00001", "【新築工事】浅尾昌彦 / 失注")])
        self.assertEqual(led, {A: "OPP-00001"})
        self.assertEqual(un, [])

    def test_no_match_and_bad_ids(self):
        led, un, bad = run([h(A, "【新築工事】X"), h("bad", "【新築工事】Y")],
                           [o("OPP-00001", "【新築工事】Z"), o("XX", "【新築工事】X")])
        self.assertEqual(led, {})
        self.assertEqual({u["reason"] for u in un}, {"NO_MATCH", "BAD_SF_OPP_ID"})
        self.assertEqual(bad, 1)

    def test_ambiguous_without_customers_is_held(self):
        led, un, _ = run([h(A, "【新築工事】同名 / 失注")],
                         [o("OPP-00001", "【新築工事】同名 / 失注", "C-1"), o("OPP-00002", "【新築工事】同名 / 失注", "C-2")])
        self.assertEqual(led, {})
        self.assertEqual(un[0]["reason"], "AMBIGUOUS_NAME")
        self.assertEqual(un[0]["candidates"], "OPP-00001;OPP-00002")

    def test_ambiguous_resolved_by_account(self):
        cust = {"C-1": m.norm("山田 太郎"), "C-2": m.norm("山田 花子")}
        led, un, _ = run([h(A, "【新築工事】山田 / 失注", "山田 花子")],
                         [o("OPP-00001", "【新築工事】山田 / 失注", "C-1"), o("OPP-00002", "【新築工事】山田 / 失注", "C-2")], cust)
        self.assertEqual(led, {A: "OPP-00002"})

    def test_two_sf_same_name_same_account_held(self):
        cust = {"C-1": m.norm("山田 太郎")}
        led, un, _ = run([h(A, "【新築工事】山田 / 失注", "山田 太郎"), h(B, "【新築工事】山田 / 7.契約", "山田 太郎")],
                         [o("OPP-00001", "【新築工事】山田 / 失注", "C-1")], cust)
        self.assertEqual(led, {})
        self.assertEqual({u["reason"] for u in un}, {"AMBIGUOUS_NAME"})

    def test_two_sf_same_name_split_by_account(self):
        cust = {"C-1": m.norm("山田 太郎"), "C-2": m.norm("山田 花子")}
        led, _, _ = run([h(A, "【新築工事】山田 / 失注", "山田 太郎"), h(B, "【新築工事】山田 / 失注", "山田 花子")],
                        [o("OPP-00001", "【新築工事】山田", "C-1"), o("OPP-00002", "【新築工事】山田", "C-2")], cust)
        self.assertEqual(led, {A: "OPP-00001", B: "OPP-00002"})

    def test_sf_name_conflict_held(self):
        led, un, _ = run([h(A, "【新築工事】旧名 / 失注"), h(A, "【新築工事】新名 / 失注")], [o("OPP-00001", "【新築工事】新名")])
        self.assertEqual(led, {})
        self.assertEqual(un[0]["reason"], "SF_NAME_CONFLICT_OR_EMPTY")

    def test_only_ids_filter(self):
        sf = m.collect_sf([h(A, "【新築工事】a"), h(B, "【新築工事】b")], {B})
        self.assertEqual(list(sf), [B])


class Cli(unittest.TestCase):
    def w(self, p, rows):
        with open(p, "w", encoding="utf-8-sig", newline="") as f:
            wr = csv.DictWriter(f, fieldnames=list(rows[0]))
            wr.writeheader()
            wr.writerows(rows)

    def test_cli_end_to_end_and_no_pii(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self.w(d / "h.csv", [h(A, "【新築工事】秘密太郎 / 失注"), h(B, "【新築工事】未登録 / 失注")])
            self.w(d / "o.csv", [o("OPP-00001", "【新築工事】秘密太郎 / 失注")])
            self.w(d / "p.csv", [{"商談ID": A}, {"商談ID": B}, {"商談ID": C}])
            self.assertEqual(m.main(["--history", str(d / "h.csv"), "--opportunities", str(d / "o.csv"),
                                     "--prior-phase", str(d / "p.csv"), "--out-dir", str(d / "out")]), 0)
            led = list(csv.DictReader(open(d / "out/opp_ledger.csv", encoding="utf-8-sig")))
            self.assertEqual(led, [{"sf_opportunity_id": A, "opportunity_id": "OPP-00001"}])
            s = json.loads((d / "out/summary.json").read_text(encoding="utf-8"))
            self.assertEqual((s["ledger_rows"], s["unmatched"], s["prior_phase_ids_not_in_history"]), (1, 1, 1))
            for f in ("unmatched.csv", "summary.json"):
                self.assertNotIn("秘密", (d / "out" / f).read_text(encoding="utf-8-sig"))

    def test_refuses_out_dir_inside_repo(self):
        root = m.repo_root()
        self.assertEqual(m.main(["--history", "x", "--opportunities", "y", "--out-dir", str(root / "tmp_ledger_out")]), 2)
        self.assertFalse((root / "tmp_ledger_out").exists())

    def test_ledger_feeds_lost_phase_tool_format(self):
        from tools.opportunity_import import sf_lost_phase_update as lp
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self.w(d / "h.csv", [h(A, "【新築工事】a / 失注")])
            self.w(d / "o.csv", [o("OPP-00001", "【新築工事】a")])
            m.main(["--history", str(d / "h.csv"), "--opportunities", str(d / "o.csv"), "--out-dir", str(d / "out")])
            rows = lp.read_csv(d / "out/opp_ledger.csv")
            self.assertEqual({r["sf_opportunity_id"]: r["opportunity_id"] for r in rows}, {A: "OPP-00001"})


if __name__ == "__main__":
    unittest.main()
