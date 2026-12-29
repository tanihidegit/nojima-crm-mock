"""Offline tests and mutation checks for the Screen1 customer delegation proposal (P0#3)."""
import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import customer_delegation_check as checker  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
PUBLISHED_BASELINE = ROOT / "docs" / "powerapps" / "contract_v1" / "Screen1.published-20261229.fx.yaml"
DESIGN_DOC = ROOT / "docs" / "powerapps" / "CUSTOMER_LIST_DELEGATION_2000_DESIGN.md"
SCHEMA = json.loads(checker.SCHEMA_PATH.read_text(encoding="utf-8-sig"))
PROPOSAL_YAML = checker.DEFAULT_YAML.read_text(encoding="utf-8-sig")


def _codes(yaml_text: str, schema: dict = SCHEMA):
    return {v["code"] for v in checker.check(yaml_text, schema)}


class CustomerDelegationCheckTests(unittest.TestCase):
    def test_committed_proposal_passes_with_zero_violations(self):
        self.assertEqual([], checker.check(PROPOSAL_YAML, SCHEMA))

    def test_published_baseline_is_detected_as_having_firstn_limit(self):
        baseline_yaml = PUBLISHED_BASELINE.read_text(encoding="utf-8-sig")
        found = _codes(baseline_yaml)
        self.assertIn("FIRSTN_LIMIT_REMAINS", found)
        self.assertIn("MISSING_SALESREP_FILTER", found)
        self.assertIn("MISSING_DIVISION_FILTER", found)
        self.assertIn("MISSING_STATUS_FILTER", found)

    def test_patch_and_design_doc_exist_and_reference_proposal(self):
        self.assertTrue(checker.DEFAULT_PATCH.is_file())
        self.assertTrue(DESIGN_DOC.is_file())
        patch_text = checker.DEFAULT_PATCH.read_text(encoding="utf-8")
        self.assertIn("-        Items: =FirstN(", patch_text)
        self.assertIn("+            =SortByColumns(", patch_text)
        doc_text = DESIGN_DOC.read_text(encoding="utf-8")
        self.assertIn("Screen1.delegation-proposal.fx.yaml", doc_text)
        self.assertIn("App Checker", doc_text)

    def test_reintroducing_firstn_is_rejected(self):
        mutated = PROPOSAL_YAML.replace("=SortByColumns(", "=FirstN(SortByColumns(", 1)
        self.assertIn("FIRSTN_LIMIT_REMAINS", _codes(mutated))

    def test_non_delegable_search_or_in_operator_is_rejected(self):
        mutated_search = PROPOSAL_YAML.replace(
            "StartsWith(タイトル, Trim(txtCustomerSearch.Text))",
            'Search(\'顧客V1(検証用)\', Trim(txtCustomerSearch.Text), "Title")',
            1,
        )
        self.assertIn("NON_DELEGABLE_SEARCH", _codes(mutated_search))

        mutated_in = PROPOSAL_YAML.replace(
            "StartsWith(タイトル, Trim(txtCustomerSearch.Text))",
            "Trim(txtCustomerSearch.Text) in タイトル",
            1,
        )
        self.assertIn("NON_DELEGABLE_IN_OPERATOR", _codes(mutated_in))

    def test_non_delegable_id_range_and_countrows_are_rejected(self):
        mutated_id = PROPOSAL_YAML.replace(
            '担当営業 = ddFilterSalesRep.Selected.Value',
            '担当営業 = ddFilterSalesRep.Selected.Value && ID > varCursorId',
            1,
        )
        self.assertIn("NON_DELEGABLE_ID_RANGE", _codes(mutated_id))

        mutated_count = PROPOSAL_YAML.replace(
            "galCustomers.AllItemsCount",
            "CountRows('顧客V1(検証用)')",
            1,
        )
        self.assertIn("NON_DELEGABLE_COUNTROWS", _codes(mutated_count))

    def test_direct_sharepoint_boolean_filter_on_staff_master_is_rejected(self):
        mutated = PROPOSAL_YAML.replace(
            'ClearCollect(colStaffMasterCache, SortByColumns(社内担当者マスタ, "SortOrder", SortOrder.Ascending, "ID", SortOrder.Ascending));',
            'ClearCollect(colStaffMasterCache, SortByColumns(Filter(社内担当者マスタ, 有効 = true), "SortOrder", SortOrder.Ascending, "ID", SortOrder.Ascending));',
            1,
        )
        self.assertIn("DIRECT_STAFF_BOOLEAN_FILTER", _codes(mutated))

    def test_unindexed_schema_drift_is_rejected(self):
        altered = copy.deepcopy(SCHEMA)
        cust = next(x for x in altered["lists"] if x["internalName"] == "CustomersV1")
        sales_rep = next(f for f in cust["fields"] if f["internalName"] == "SalesRep")
        sales_rep["indexed"] = False
        self.assertIn("SCHEMA_FIELD_NOT_INDEXED", _codes(PROPOSAL_YAML, altered))

    def test_overlapping_left_panel_geometry_is_rejected(self):
        mutated = PROPOSAL_YAML.replace("        Y: =282\n        ZIndex: =9", "        Y: =240\n        ZIndex: =9", 1)
        self.assertIn("LEFT_PANEL_OVERLAP", _codes(mutated))

    def test_missing_modal_visibility_guard_is_rejected(self):
        mutated = PROPOSAL_YAML.replace(
            "        Visible: =!varShowPropModal && !varShowPetModal\n        Width: =170\n        X: =32\n        Y: =188",
            "        Visible: =true\n        Width: =170\n        X: =32\n        Y: =188",
            1,
        )
        self.assertIn("MISSING_MODAL_VISIBILITY_GUARD", _codes(mutated))

    def test_missing_filter_reset_is_rejected(self):
        mutated = PROPOSAL_YAML.replace("Reset(ddFilterSalesRep); ", "", 1)
        self.assertIn("INCOMPLETE_FILTER_RESET", _codes(mutated))


if __name__ == "__main__":
    unittest.main()
