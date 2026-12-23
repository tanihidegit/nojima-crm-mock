import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import linkage_title_check as c  # noqa: E402

W = c._rows(c.SAMPLE / "work_history.csv")
O = c._rows(c.SAMPLE / "opportunities.csv")
S1 = (c.EXPORT / "Screen1.fx.yaml").read_text(encoding="utf-8")
S3 = (c.EXPORT / "Screen3.fx.yaml").read_text(encoding="utf-8")


def codes(v):
    return {x["code"] for x in v}


def linked():
    return [dict(w) for w in W if w["Opportunity"]]


class LinkageTitleTests(unittest.TestCase):
    def test_sample_data_passes(self):
        self.assertEqual([], c.check_data(W, O))

    def test_sample_has_linked_rows(self):
        self.assertGreaterEqual(len(linked()), 1)

    def test_code_mismatch_detected(self):
        w = linked(); w[0]["OpportunityCode"] = ""
        self.assertIn("OPP_CODE_MISMATCH", codes(c.check_data(w, O)))

    def test_orphan_detected(self):
        w = linked(); w[0]["Opportunity"] = w[0]["OpportunityCode"] = "OPP-9999"
        self.assertIn("OPP_ORPHAN", codes(c.check_data(w, O)))

    def test_customer_mismatch_detected(self):
        w = linked(); w[0]["CustomerCode"] = "C9999"
        self.assertIn("OPP_CUSTOMER_MISMATCH", codes(c.check_data(w, O)))

    def test_work_mismatch_detected(self):
        w = linked(); w[0]["WorkId"] = "W99999"
        o = [dict(x) for x in O]
        for x in o:
            if x["OpportunityId"] == w[0]["Opportunity"]:
                x["WorkId"] = "W00001" if w[0]["WorkId"] != "W00001" else "W00002"
        self.assertIn("OPP_WORK_MISMATCH", codes(c.check_data(w, o)))

    def test_canvas_passes(self):
        self.assertEqual([], c.check_canvas(S1, S3))

    def test_work_card_without_opp_detected(self):
        self.assertIn("WORK_CARD_NO_OPP", codes(c.check_canvas(S1.replace("ThisItem.OpportunityCode", "x"), S3)))

    def test_title_patch_removed_detected(self):
        self.assertIn("NO_TITLE_PATCH", codes(c.check_canvas(S1, S3.replace("Patch(", "Xatch("))))

    def test_title_fallback_removed_detected(self):
        self.assertIn("LIST_TITLE_FALLBACK", codes(c.check_canvas(S1.replace("Coalesce(ThisItem.タイトル, ", "Coalesce("), S3)))

    def test_whitespace_title_guard(self):
        self.assertIn("TITLE_OVERWRITE_GUARD", codes(c.check_canvas(S1, S3.replace("IsBlank(Trim(Form2.LastSubmit.タイトル))", "IsBlank(Form2.LastSubmit.タイトル)"))))


if __name__ == "__main__":
    unittest.main()
