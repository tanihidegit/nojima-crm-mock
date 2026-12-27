import csv
import tempfile
import unittest
from pathlib import Path

from tools.opportunity_import import sf_opportunity_dry_run as m

H = list(m.COLS.values())


def row(**kw):
    d = {"商談 ID": "006J1000001srb1", "取引先 ID": "001J1000001QfRk", "商談名": "【新築工事】テスト / 7.契約",
         "フェーズ": "7.契約", "確度 (%)": "100", "完了予定日": "2024/04/06", "商談 所有者": "担当A"}
    d.update(kw)
    return d


class T(unittest.TestCase):
    def test_contract(self):
        r, why = m.convert(row())
        self.assertEqual((r["Phase"], r["Outcome"], r["WorkCategory"], r["ExpectedCloseOn"]),
                         ("7.契約", "成約", "新築工事", "2024-04-06"))
        self.assertEqual(why, [])

    def test_terminal_states_use_outcome_not_phase(self):
        r, why = m.convert(row(フェーズ="失注", **{"確度 (%)": "30"}))
        self.assertEqual((r["Phase"], r["Outcome"], why), ("1.資料請求/問い合わせ", "失注", []))
        self.assertIn("LOST_PRIOR_PHASE_UNKNOWN", r["warn"])
        r, why = m.convert(row(フェーズ="08.清算完了", 商談名="【リフォーム工事】x"))
        self.assertEqual((r["Phase"], r["Outcome"], r["WorkCategory"], why),
                         ("7.契約", "成約", "リフォーム工事(100万円以上)", []))
        self.assertIn("REFORM_NORMALIZED", r["warn"])
        for r in (m.convert(row(フェーズ=x))[0] for x in ("失注", "08.清算完了")):
            self.assertIn(r["Phase"], m.PHASES)

    def test_amount_validation(self):
        self.assertEqual(m.convert(row(金額="1,500,000"))[0]["EstimatedAmount"], "1500000")
        self.assertEqual(m.convert(row(金額=""))[0]["EstimatedAmount"], "")
        for bad in ("abc", "12万", "1,2,x", "--5"):
            self.assertIn("AMOUNT_INVALID", m.convert(row(金額=bad))[1])

    def test_unmapped_phase_held(self):
        self.assertTrue(any("PHASE_UNMAPPED" in w for w in m.convert(row(フェーズ="9.謎"))[1]))

    def test_run_customer_dedup(self):
        rows = [row(), row(**{"商談 ID": "006J1000001srdB", "取引先 ID": "001UNKNOWN0000"}),
                row(**{"商談 ID": "006J1000001srf2"})]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "a.csv")
            with open(p, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=H)
                w.writeheader()
                w.writerows([{k: r.get(k, "") for k in H} for r in rows])
            _, plan, review = m.run(p, {"001J1000001QfRk": "C1"}, {"006J1000001srf2": "OPP-00001"})
        self.assertEqual([x["sf_opportunity_id"] for x in plan], ["006J1000001srb1"])
        self.assertEqual(plan[0]["CustomerCode"], "C1")
        self.assertEqual(len(review), 2)
        self.assertTrue(any("ALREADY_IMPORTED" in x["reason"] for x in review))
        self.assertTrue(any("CUSTOMER_UNRESOLVED" in x["reason"] for x in review))

    def test_out_dir_inside_repo_refused(self):
        self.assertEqual(m.main(["--csv", "x", "--out-dir", str(m.repo_root() / "tmp_out")]), 2)


if __name__ == "__main__":
    unittest.main()
