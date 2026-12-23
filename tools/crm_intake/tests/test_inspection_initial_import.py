import json
from datetime import date
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.crm_intake import inspection_initial_import as m

TODAY = date(2026, 12, 1)
PROPS = [{"PropertyId": "B0001", "CustomerCode": "C1001"},
         {"PropertyId": "B0002", "CustomerCode": "C1002"},
         {"PropertyId": "B0003", "CustomerCode": "C1002"}]


def run(roster, existing=None):
    return m.build(roster, PROPS, existing, "INSPIMP-20261201-1", TODAY)


class InspectionImportTest(unittest.TestCase):
    def test_normal_rows(self):
        rows, _ = run([{"PropertyId": "B0001", "3ヶ月点検": "2020-05-10", "6ヶ月点検": "済",
                        "12ヶ月点検": "×", "2年点検": "対象外"}])
        d = {r["InspectionType"]: r for r in rows}
        self.assertEqual(d["3ヶ月点検"]["InspectionStatus"], "実施済")
        self.assertEqual(d["3ヶ月点検"]["PerformedOn"], "2020-05-10")
        self.assertEqual(d["6ヶ月点検"]["PerformedOn"], "")
        self.assertEqual(d["12ヶ月点検"]["InspectionStatus"], "未実施")
        self.assertEqual(d["2年点検"]["InspectionStatus"], "対象外")
        self.assertEqual(d["3ヶ月点検"]["CustomerCode"], "C1001")

    def test_blank_skipped(self):
        rows, rep = run([{"PropertyId": "B0001", "3ヶ月点検": "", "6ヶ月点検": None}])
        self.assertEqual(rows, [])
        self.assertEqual(rep["skip_blank"], 2)

    def test_existing_skipped_and_numbering_continues(self):
        existing = [{"InspectionId": "IN-0007", "PropertyCode": "B0001", "InspectionType": "3ヶ月点検"}]
        rows, rep = run([{"PropertyId": "B0001", "3ヶ月点検": "2020-05-10", "6ヶ月点検": "済"}], existing)
        self.assertEqual(rep["skip_existing"], 1)
        self.assertEqual([r["InspectionId"] for r in rows], ["IN-0008"])

    def test_sequential_ids_from_one(self):
        rows, _ = run([{"PropertyId": "B0001", "3ヶ月点検": "済"}, {"PropertyId": "B0002", "3ヶ月点検": "済"}])
        self.assertEqual([r["InspectionId"] for r in rows], ["IN-0001", "IN-0002"])

    def test_duplicate_in_input_is_error(self):
        with self.assertRaises(m.DuplicateInputError):
            run([{"PropertyId": "B0001", "3ヶ月点検": "済"}, {"PropertyId": "B0001", "3ヶ月点検": "済"}])

    def test_matching_and_review(self):
        rows, rep = run([{"CustomerCode": "C1002", "3ヶ月点検": "済"},
                         {"PropertyId": "B9999", "3ヶ月点検": "済"},
                         {"CustomerCode": "C1001", "3ヶ月点検": "不明", "6ヶ月点検": "1980-01-01"}])
        self.assertEqual(len(rows), 0)
        self.assertEqual((rep["match_multiple"], rep["match_none"]), (1, 1))
        self.assertEqual((rep["skip_unparseable"], rep["skip_date_range"]), (1, 1))

    def test_report_and_cli(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "r.csv").write_text("PropertyId,3ヶ月点検,6ヶ月点検\nB0001,2020-05-10,\n", encoding="utf-8")
            (t / "p.csv").write_text("PropertyId,CustomerCode\nB0001,C1001\n", encoding="utf-8")
            rc = m.main(["--roster", str(t / "r.csv"), "--properties", str(t / "p.csv"),
                         "--run-id", "X1", "--out", str(t / "o")])
            self.assertEqual(rc, 0)
            data = json.loads((t / "o" / "inspection_import_X1.json").read_text(encoding="utf-8"))
            self.assertEqual(len(data), 1)
            rep = (t / "o" / "inspection_import_X1_report.md").read_text(encoding="utf-8")
            self.assertIn("- 3ヶ月点検: 1", rep)
            self.assertIn("空欄: 1", rep)


if __name__ == "__main__":
    unittest.main()
