"""Offline tests using synthetic rows only; no service access or customer fixtures."""
from datetime import date
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools.migration import builtageband_audit as audit
from tools.powerapps.built_age_band_sync import calc_target_built_age_band


def row(item_id=1, completion="2020-01-01", band="10年点検"):
    return {"Id": item_id, "CompletionDate": completion, "BuiltAgeBand": band, "Modified": "2027-01-02T00:00:00Z"}


class AuditTests(unittest.TestCase):
    def test_independent_rule_agrees_at_all_year_boundaries(self):
        for years in range(100):
            completion = date(2027 - years, 1, 1)
            expected = calc_target_built_age_band(completion, date(2027, 1, 2))
            result = audit.audit([row(completion=completion.isoformat(), band=expected)], date(2027, 1, 2), 1)
            self.assertEqual(result["classifications"], {"MATCH": 1})

    def test_zero_legacy_does_not_imply_correct_classification(self):
        result = audit.audit([row(band="20年以上")], date(2027, 1, 2), 1)
        self.assertEqual(result["legacy_total"], 0)
        self.assertEqual(result["mismatch_total"], 1)
        self.assertFalse(result["classification_pass"])
        self.assertFalse(result["restart_authorized"])

    def test_protected_missing_future_invalid_unknown_and_blanks_partition(self):
        rows = [row(1, None, "未実施"), row(2, None, ""), row(3, "2028-01-01", ""),
                row(4, "bad", ""), row(5, "2020-01-01", "private-sentinel"), row(6, "2020-01-01", "")]
        result = audit.audit(rows, date(2027, 1, 2), len(rows))
        self.assertEqual(sum(result["classifications"].values()), len(rows))
        self.assertEqual(result["classifications"]["PROTECTED_VALUE"], 1)
        self.assertEqual(result["mismatch_total"], 1)
        self.assertNotIn("private-sentinel", json.dumps(result))

    def test_count_and_duplicate_ids_fail_closed(self):
        for rows, expected in (([row()], 2), ([row(), row()], 2), ([row(True)], 1), ([row(0)], 1)):
            with self.assertRaises(audit.AuditError):
                audit.audit(rows, date(2027, 1, 2), expected)

    def test_required_columns_are_not_silently_assumed_blank(self):
        for key in ("CompletionDate", "BuiltAgeBand", "Modified"):
            item = row()
            item.pop(key)
            with self.assertRaises(audit.AuditError):
                audit.audit([item], date(2027, 1, 2), 1)

    def test_jst_date_boundary_and_future_exclusion(self):
        for raw, reason in (("2026-12-31T15:00:00Z", "MATCH"), ("2027-01-01T15:00:00Z", "FUTURE_COMPLETION_DATE")):
            result = audit.audit([row(completion=raw, band="1ヶ月点検")], date(2027, 1, 1), 1)
            self.assertEqual(result["classifications"], {reason: 1})

    def test_odata_export_shapes_and_paging_refusal(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.json"
            for data in ([row()], {"value": [row()]}, {"d": {"results": [row()]}}):
                path.write_text(json.dumps(data), encoding="utf-8")
                self.assertEqual(audit.read_export(path), [row()])
            for data in ({"value": [row()], "@odata.nextLink": "next"}, {"d": {"results": [row()], "__next": "next"}}):
                path.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaises(audit.AuditError):
                    audit.read_export(path)

    def test_native_browser_atom_export_nulls_and_paging_refusal(self):
        prefix = ('<feed xmlns="http://www.w3.org/2005/Atom" '
                  'xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata" '
                  'xmlns:d="http://schemas.microsoft.com/ado/2007/08/dataservices">')
        entry = ('<entry><content><m:properties><d:Id>1</d:Id>'
                 '<d:BuiltAgeBand m:null="true"/><d:CompletionDate m:null="true"/>'
                 '<d:Modified>2027-01-02T00:00:00Z</d:Modified></m:properties></content></entry>')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "native.xml"
            path.write_text(prefix + entry + '</feed>', encoding="utf-8")
            rows = audit.read_export(path)
            self.assertEqual(audit.audit(rows, date(2027, 1, 2), 1)["classifications"], {"MISSING_COMPLETION_DATE": 1})
            path.write_text(prefix + entry + '<link rel="next" href="next"/></feed>', encoding="utf-8")
            with self.assertRaises(audit.AuditError):
                audit.read_export(path)

    def test_cli_aggregate_only_no_overwrite_and_mismatch_exit(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.json"
            output = Path(directory) / "report.json"
            source.write_text(json.dumps([dict(row(band="20年以上"), Title="secret-person")]), encoding="utf-8")
            command = [sys.executable, "-X", "utf8", str(Path(audit.__file__)), "--input", str(source),
                       "--as-of", "2027-01-02", "--expected-count", "1", "--out", str(output)]
            result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertNotIn("secret-person", result.stdout + result.stderr + output.read_text(encoding="utf-8"))
            self.assertEqual(subprocess.run(command, capture_output=True).returncode, 1)


if __name__ == "__main__":
    unittest.main()
