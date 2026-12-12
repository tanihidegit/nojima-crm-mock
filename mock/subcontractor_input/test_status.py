"""Offline regression tests for subcontractor inventory completion labels."""
import itertools
import re
import unittest
from pathlib import Path


HTML = Path(__file__).with_name("index.html").read_text(encoding="utf-8")


class EquipmentStatusTests(unittest.TestCase):
    def test_partial_equipment_fields_are_marked_incomplete(self):
        match = re.search(
            r'const missing = row\.type === "trade" \? !row\.spec : (?P<equipment>[^;]+);',
            HTML,
        )
        self.assertIsNotNone(match, "equipment completion rule is missing")
        expression = match.group("equipment")
        missing_fields = re.findall(r"!row\.(vendor|maker|spec)", expression)
        self.assertEqual(set(missing_fields), {"vendor", "maker", "spec"})
        self.assertEqual(expression.count("||"), 2)
        self.assertNotIn("&&", expression)

        for values in itertools.product((False, True), repeat=3):
            populated = dict(zip(("vendor", "maker", "spec"), values))
            is_incomplete = any(not populated[field] for field in missing_fields)
            self.assertEqual(
                is_incomplete,
                not all(values),
                f"partial equipment input {populated} must stay incomplete",
            )


if __name__ == "__main__":
    unittest.main()
