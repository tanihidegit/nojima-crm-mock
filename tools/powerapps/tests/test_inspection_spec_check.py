import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import inspection_spec_check as checker  # noqa: E402

SCHEMA = json.loads(checker.SCHEMA_PATH.read_text(encoding="utf-8-sig"))
YAML = checker.DEFAULT_YAML.read_text(encoding="utf-8-sig")


def codes(text, schema=SCHEMA):
    return {v["code"] for v in checker.check(text, schema)}


class InspectionSpecCheckTests(unittest.TestCase):
    def test_committed_fragment_passes(self):
        self.assertEqual([], checker.check(YAML, SCHEMA))

    def test_fragment_is_valid_yaml_when_pyyaml_available(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("pyyaml not installed")
        doc = yaml.safe_load(YAML)
        self.assertIn("scrPropertyDetail", doc["Screens"])

    def test_schema_has_inspection_list_with_property_lookup(self):
        lst = checker._list(SCHEMA, "PropertyInspection")
        by = {f["internalName"]: f for f in lst["fields"]}
        self.assertEqual(("Properties", "PropertyId"), (by["Property"]["lookupList"], by["Property"]["lookupField"]))
        self.assertTrue(by["PropertyCode"]["required"] and by["PropertyCode"]["indexed"])
        self.assertEqual(["3ヶ月点検", "6ヶ月点検", "12ヶ月点検", "2年点検", "3年点検", "4年点検", "最終巡回", "クレーム"],
                         by["InspectionType"]["choices"])

    def test_write_function_is_rejected(self):
        self.assertIn("NOT_READ_ONLY", codes(YAML + "\n  OnSelect: =Patch(点検記録, Defaults(点検記録), {})\n"))

    def test_missing_control_is_rejected(self):
        self.assertIn("MISSING_CONTROL", codes(YAML.replace("- galPropAfter:", "- galOther:")))

    def test_inspection_type_drift_is_rejected(self):
        self.assertIn("INSPECTION_TYPE_MISMATCH", codes(YAML.replace('"4年点検"', '"5年点検"')))

    def test_schema_choice_drift_is_rejected(self):
        altered = copy.deepcopy(SCHEMA)
        f = next(x for x in checker._list(altered, "PropertyInspection")["fields"] if x["internalName"] == "InspectionType")
        f["choices"] = f["choices"][:-1]
        self.assertIn("INSPECTION_TYPE_MISMATCH", codes(YAML, altered))

    def test_unknown_column_is_rejected(self):
        altered = copy.deepcopy(SCHEMA)
        lst = checker._list(altered, "PropertyInspection")
        lst["fields"] = [f for f in lst["fields"] if f["internalName"] != "Inspector"]
        self.assertIn("UNKNOWN_COLUMN", codes(YAML, altered))

    def test_unknown_status_value_is_rejected(self):
        self.assertIn("UNKNOWN_CHOICE", codes(YAML.replace('実施状況.Value = "実施済"', '実施状況.Value = "完了済"', 1)))

    def test_missing_property_filter_is_rejected(self):
        self.assertIn("MISSING_PROPERTY_FILTER", codes(YAML.replace("Filter(点検記録, '物件ID(文字列)'", "Filter(点検記録, '顧客ID(文字列)'")))


if __name__ == "__main__":
    unittest.main()
