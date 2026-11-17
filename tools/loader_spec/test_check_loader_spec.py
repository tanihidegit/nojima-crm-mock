import importlib.util
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("check_loader_spec", HERE / "check_loader_spec.py")
checker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checker)
TEXT = (HERE.parent.parent / "docs" / "impl" / "SEED_LOADER_DESIGN.md").read_text(encoding="utf-8")


class LoaderSpecTests(unittest.TestCase):
    def test_current_design_is_valid(self):
        self.assertEqual([], checker.validate_text(TEXT))

    def test_missing_v_mapping_is_rejected(self):
        broken = TEXT.replace("| V24 |", "| V25 |", 1)
        self.assertTrue(any("V mapping" in x for x in checker.validate_text(broken)))

    def test_missing_control_is_rejected(self):
        broken = TEXT.replace("IMPLEMENTATION_PROHIBITED", "IMPLEMENTATION REMOVED", 1)
        self.assertTrue(any("IMPLEMENTATION_PROHIBITED" in x for x in checker.validate_text(broken)))

    def test_missing_audit_field_is_rejected(self):
        broken = TEXT.replace("`targetUrlFingerprint`", "`target-fingerprint`", 1)
        self.assertTrue(any("targetUrlFingerprint" in x for x in checker.validate_text(broken)))

    def test_missing_redaction_rule_is_rejected(self):
        broken = TEXT.replace("access token", "session-value", 1)
        self.assertTrue(any("access token" in x for x in checker.validate_text(broken)))

    def test_current_source_contract_is_valid(self):
        sources = {(ref, path): checker.read_source(ref, path) for ref, path in checker.SOURCES}
        self.assertEqual([], checker.validate_source_contracts(sources))

    def test_stale_view_contract_is_rejected(self):
        sources = {(ref, path): checker.read_source(ref, path) for ref, path in checker.SOURCES}
        key = ("origin/impl/views-spec-20261117", "docs/impl/STANDARD_SP_SPEC.md")
        sources[key] = sources[key].replace("| V24 |", "| V25 |", 1)
        self.assertTrue(any("V1-V24" in x for x in checker.validate_source_contracts(sources)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
