import copy
import tempfile
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.crm_intake import work_history_from_properties as gen
from tools.crm_intake import work_history_bulk_loader as m

SAMPLE = str(ROOT / "provisioning" / "sample" / "properties.csv")
FIELDS = m.load_fields()


def _rows():
    return gen.build_rows(gen._read(SAMPLE))


def _props():
    return {p["PropertyId"] for p in gen._read(SAMPLE)}


def _errs(rows, existing=None):
    return m.validate(rows, gen.COLUMNS, FIELDS, _props(), existing)


class BulkLoaderTest(unittest.TestCase):
    def test_calculated_fields_are_not_accepted_as_csv_columns(self):
        self.assertNotIn("CompletionFiscalYear", FIELDS)
        rows = _rows()[:1]
        rows[0]["CompletionFiscalYear"] = "2025"
        self.assertIn("unknown columns ['CompletionFiscalYear']",
                      "\n".join(m.validate(rows, list(rows[0]), FIELDS, _props())))

    def test_generated_sample_is_valid(self):
        rows = _rows()
        self.assertEqual(len(rows), 30)
        self.assertEqual(_errs(rows), [])

    def test_generated_columns_all_in_schema(self):
        self.assertTrue(set(gen.COLUMNS) - {"Title"} <= set(FIELDS))

    def test_bad_choice_date_and_ids(self):
        rows = _rows()
        rows[0]["WorkType"] = "不明"
        rows[1]["CompletedOn"] = "2011/01/01"
        rows[2]["WorkId"] = "W1"
        rows[3]["WorkId"] = rows[4]["WorkId"]
        e = "\n".join(_errs(rows))
        for s in ("WorkType not in schema", "CompletedOn not YYYY", "WorkId format", "duplicate WorkId"):
            self.assertIn(s, e)

    def test_orphan_mismatch_and_required(self):
        rows = _rows()
        rows[0]["PropertyCode"] = "B9999"
        rows[1]["CustomerCode"] = ""
        e = "\n".join(_errs(rows))
        self.assertIn("not in properties", e)
        self.assertIn("Customer != CustomerCode", e)
        self.assertIn("CustomerCode required", e)

    def test_existing_conflicts(self):
        rows = _rows()
        e = "\n".join(_errs(rows, existing=[{"WorkId": "W00001", "PropertyCode": "B0002"}]))
        self.assertIn("WorkId already exists", e)
        self.assertIn("already has work history", e)

    def test_empty_and_date_order(self):
        self.assertEqual(_errs([])[0][:5], "EMPTY")
        rows = _rows()[:1]
        rows[0]["StartDate"], rows[0]["CompletedOn"] = "2020-01-01", "2019-01-01"
        self.assertIn("StartDate after", "\n".join(_errs(rows)))

    def test_diagnostics_do_not_leak_values(self):
        rows = _rows()
        rows[0]["Title"] = ""
        rows[0]["WorkType"] = "SECRET-VALUE"
        self.assertNotIn("SECRET-VALUE", "\n".join(_errs(rows)))

    def test_split_batches(self):
        b = m.split_batches(_rows(), 12)
        self.assertEqual([len(x) for x in b], [12, 12, 6])
        with self.assertRaises(ValueError):
            m.split_batches(_rows(), 0)
        with self.assertRaises(ValueError):
            m.split_batches(_rows(), m.MAX_BATCH + 1)

    def test_cli_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            src, out = str(Path(d) / "wh.csv"), str(Path(d) / "b")
            self.assertEqual(gen.main(["--properties", SAMPLE, "--out", src]), 0)
            argv = ["--csv", src, "--properties", SAMPLE, "--batch-size", "10", "--out-dir", out]
            self.assertEqual(m.main(argv), 0)
            files = sorted(Path(out).glob("*.csv"))
            self.assertEqual(len(files), 3)
            self.assertEqual(sum(len(m.read_csv(str(f))) for f in files), 30)

    def test_cli_failure_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d) / "wh.csv", Path(d) / "b"
            gen.main(["--properties", SAMPLE, "--out", str(src)])
            text = src.read_text(encoding="utf-8-sig").replace(",過去取込", ",XX", 1)
            src.write_text(text, encoding="utf-8-sig")
            rc = m.main(["--csv", str(src), "--properties", SAMPLE, "--out-dir", str(out)])
            self.assertEqual(rc, 1)
            self.assertFalse(out.exists())

    def test_cli_missing_file_and_bad_batch(self):
        self.assertEqual(m.main(["--csv", "nope.csv", "--properties", SAMPLE]), 2)
        with tempfile.TemporaryDirectory() as d:
            src = str(Path(d) / "wh.csv")
            gen.main(["--properties", SAMPLE, "--out", src])
            self.assertEqual(m.main(["--csv", src, "--properties", SAMPLE, "--batch-size", "0"]), 2)


if __name__ == "__main__":
    unittest.main()
