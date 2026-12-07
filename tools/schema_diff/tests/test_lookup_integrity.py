"""U-N1/U-N2/U-N3 offline schema and canonical-document self checks."""
import copy
from pathlib import Path
import sys
import unittest

# `python -I path/to/test.py` intentionally omits the repository root from sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lookup_integrity as checks


class LookupIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lists = checks.load_lists()
        cls.spec = checks.SPEC.read_text(encoding="utf-8")

    def test_un1_all_nonexception_lookups_have_text_code_mirror(self):
        self.assertEqual(len(checks.lookup_columns(self.lists)), 19)
        self.assertEqual(len(checks.CODE_EXCEPTIONS), 4)
        self.assertEqual(checks.code_column_errors(self.lists), [])

    def test_un1_rejects_missing_code_outside_allowlist(self):
        altered = copy.deepcopy(self.lists)
        lst = next(x for x in altered if x["internalName"] == "Properties")
        lst["fields"] = [f for f in lst["fields"] if f["internalName"] != "CustomerCode"]
        self.assertTrue(any("Properties.Customer" in e for e in checks.code_column_errors(altered)))

    def test_un2_all_lookup_business_keys_are_unique_and_indexed(self):
        self.assertEqual(checks.business_key_errors(self.lists), [])

    def test_un2_rejects_key_missing_unique_or_indexed(self):
        for property_name in ("unique", "indexed"):
            with self.subTest(property=property_name):
                altered = copy.deepcopy(self.lists)
                key = next(f for l in altered if l["internalName"] == "CustomersV1"
                           for f in l["fields"] if f["internalName"] == "CustomerId")
                key[property_name] = False
                self.assertTrue(any("CustomersV1.CustomerId" in e
                                    for e in checks.business_key_errors(altered)))

    def test_un3_matrix_matches_all_schema_lookup_properties(self):
        self.assertEqual(checks.matrix_errors(self.lists, self.spec), [])
        self.assertEqual(len(checks.parse_matrix(self.spec)), 19)

    def test_un3_rejects_matrix_row_drift(self):
        altered = self.spec.replace("| Properties | `Customer` | CustomersV1（`CustomerId`）",
                                    "| Properties | `Customer` | Vendors（`VendorId`）", 1)
        self.assertTrue(checks.matrix_errors(self.lists, altered))


if __name__ == "__main__":
    unittest.main()
