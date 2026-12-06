"""Offline syntax and lists.json checks for SharePoint formatting JSON and CAML."""
from pathlib import Path
import sys
import unittest

# `python -I path/to/test.py` excludes the repository from sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import schema_sync


class FormattingAndCamlSchemaSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.columns = schema_sync.load_defined_columns()

    def test_repository_formatters_and_documented_examples_match_schema(self):
        errors, counts = schema_sync.collect_errors()
        self.assertGreater(counts["json_files_and_blocks"], 0)
        self.assertGreater(counts["caml_blocks"], 0)
        self.assertEqual(errors, [])

    def test_rejects_malformed_formatter_json(self):
        self.assertTrue(schema_sync.validate_formatter_json('{"$schema":', self.columns))

    def test_rejects_undefined_formatter_field_reference(self):
        errors = schema_sync.validate_formatter_json(
            '{"txtContent":"[$UnknownColumn.lookupValue]"}', self.columns
        )
        self.assertTrue(any("UnknownColumn" in error for error in errors))

    def test_rejects_undefined_caml_field_reference(self):
        errors = schema_sync.validate_caml('<FieldRef Name="UnknownCol"/>', self.columns)
        self.assertTrue(any("UnknownCol" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
