import csv
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.crm_intake import work_history_from_properties as m

SAMPLE = ROOT / "provisioning" / "sample" / "properties.csv"
SCHEMA = ROOT / "provisioning" / "schema" / "lists.json"


def _props():
    return m._read(str(SAMPLE))


class WorkHistoryFromPropertiesTest(unittest.TestCase):
    def test_one_row_per_property_with_sequential_ids(self):
        props, rows = _props(), m.build_rows(_props())
        self.assertEqual(len(rows), len({p["PropertyId"] for p in props}))
        self.assertEqual(rows[0]["WorkId"], "W00001")
        self.assertEqual(rows[1]["WorkId"], "W00002")

    def test_values_match_schema_choices(self):
        lists = {l["name"]: l for l in json.loads(SCHEMA.read_text(encoding="utf-8"))["lists"]}
        choices = {f["internalName"]: set(f.get("choices", [])) for f in lists["進行中物件"]["fields"]}
        for r in m.build_rows(_props()):
            for col in ("WorkClass", "WorkType", "WorkStatus", "Source"):
                self.assertIn(r[col], choices[col], col)

    def test_dates_and_status(self):
        r = m.build_rows([{"PropertyId": "B1", "Customer": "C1", "CustomerCode": "C1",
                           "BuildingType": "戸建", "BuiltYear": "2011"}])[0]
        self.assertEqual((r["StartDate"], r["CompletedOn"], r["WorkStatus"]),
                         ("2010-07-01", "2011-01-01", "引き渡し"))
        r = m.build_rows([{"PropertyId": "B2", "Customer": "C1", "CustomerCode": "C1"}])[0]
        self.assertEqual((r["StartDate"], r["CompletedOn"], r["WorkStatus"], r["WorkType"]),
                         ("", "", "着工", "新築"))

    def test_dedupe_and_numbering_continue_from_existing(self):
        existing = [{"WorkId": "W00007", "PropertyCode": "B0001"}]
        rows = m.build_rows(_props(), existing)
        self.assertNotIn("B0001", [r["PropertyCode"] for r in rows])
        self.assertEqual(rows[0]["WorkId"], "W00008")
        self.assertEqual(m.build_rows(_props(), rows and existing + rows), [])

    def test_cli_writes_csv(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "out.csv"
            self.assertEqual(m.main(["--properties", str(SAMPLE), "--out", str(out)]), 0)
            with open(out, encoding="utf-8-sig", newline="") as fh:
                self.assertEqual(csv.DictReader(fh).fieldnames, m.COLUMNS)


if __name__ == "__main__":
    unittest.main()
