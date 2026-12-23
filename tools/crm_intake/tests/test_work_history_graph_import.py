import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "loader"))

import loader  # noqa: E402
from tools.crm_intake import work_history_from_properties as gen  # noqa: E402
from tools.crm_intake import work_history_graph_import as imp  # noqa: E402

SAMPLE = str(ROOT / "provisioning" / "sample" / "properties.csv")


class Fake:
    def __init__(self):
        self.items, self.created = {}, []

    def get_row_hash(self, lst, key):
        return self.items.get(key)

    def create_item(self, lst, key, fields, lookups, h):
        self.items[key] = h
        self.created.append(key)


def _items():
    return imp.build_items(gen.build_rows(gen._read(SAMPLE)), loader.row_hash)


class GraphImportTest(unittest.TestCase):
    def test_items_shape(self):
        it = _items()[0]
        self.assertEqual(it["lookups"], {"Customer": ("CustomersV1", "C1001"), "Property": ("Properties", "B0001")})
        self.assertNotIn("Customer", it["fields"])
        self.assertEqual(it["fields"]["WorkId"], "W00001")
        self.assertNotIn("AssignedTo", it["fields"])  # blank values are not written

    def test_create_then_rerun_is_idempotent(self):
        c, items = Fake(), _items()
        self.assertEqual(imp.run_load(c, items)["created"], 30)
        s = imp.run_load(c, items)
        self.assertEqual((s["created"], s["skippedIdentical"]), (0, 30))

    def test_conflict_aborts_before_any_write(self):
        c, items = Fake(), _items()
        c.items["W00005"] = "different"
        with self.assertRaises(RuntimeError):
            imp.run_load(c, items)
        self.assertEqual(c.created, [])

    def test_cli_dry_run_needs_no_token_and_execute_refused_without_gate(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "i.csv"
            gen.main(["--properties", SAMPLE, "--out", str(out)])
            base = ["--csv", str(out), "--properties", SAMPLE, "--pin", "x", "--approval", "x"]
            self.assertEqual(imp.main(base, environ={}), 0)
            self.assertEqual(imp.main(base + ["--execute", "--pin-sha256", "0" * 64], environ={}), 1)


if __name__ == "__main__":
    unittest.main()
