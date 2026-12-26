"""Offline guardrails for the documented Canvas ID-generation routes."""
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
SCHEMA = json.loads((ROOT / "provisioning" / "schema" / "lists.json").read_text(encoding="utf-8"))


class IdGenerationChecks(unittest.TestCase):
    def test_sequential_business_ids_have_the_tenant_retry_contract(self):
        expected = {
            "CustomersV1": ("CustomerId", "C", 4),
            "Properties": ("PropertyId", "B", 4),
            "WorkHistory": ("WorkId", "W", 5),
            "Opportunities": ("OpportunityId", "OPP-", 4),
            "AfterService": ("AfterServiceId", "AS-", 4),
            "Vendors": ("VendorId", "V", 4),
            "SubcontractAssignments": ("AssignmentId", "SA-", 4),
            "Payments": ("PaymentId", "PAY-", 4),
            "PropertyEquipment": ("EquipmentId", "EQ-", 4),
            "PropertyInspection": ("InspectionId", "IN-", 4),
        }
        lists = {item["internalName"]: item for item in SCHEMA["lists"]}
        for list_name, (field_name, prefix, width) in expected.items():
            with self.subTest(list=list_name):
                field = next(f for f in lists[list_name]["fields"] if f["internalName"] == field_name)
                self.assertEqual(
                    {"prefix": prefix, "width": width, "mode": "tenant-adapter-retry-required", "retryLimit": 3},
                    field.get("autoNumber"),
                )

    def test_opportunity_adapter_requirement_records_the_historical_canvas_mismatch(self):
        old_screen = (ROOT / "docs" / "powerapps" / "p1_export_v40" / "Screen2.fx.yaml").read_text(encoding="utf-8")
        requirement = (ROOT / "docs" / "powerapps" / "P1_OPPORTUNITY_ID_V43_ADAPTER_REQUIREMENT.md").read_text(encoding="utf-8")
        self.assertIn('StartsWith(商談ID, "OP-")', old_screen)
        self.assertIn("`OPP-NNNN`", requirement)
        self.assertIn("最大3回", requirement)

    def test_customer_property_and_contract_routes_do_not_accept_a_typed_business_id(self):
        customer = (ROOT / "docs" / "powerapps" / "p1_export_v42" / "Screen3.fx.yaml").read_text(encoding="utf-8")
        property_screen = (ROOT / "docs" / "powerapps" / "p1_export_v42" / "Screen1.fx.yaml").read_text(encoding="utf-8")
        contract = (ROOT / "docs" / "powerapps" / "contract_v1" / "scrContractRegister.published-v76-20261226.pa.yaml").read_text(encoding="utf-8")
        self.assertIn('"C" & Text(', customer)
        self.assertIn("DisplayMode: =DisplayMode.Disabled", customer)
        self.assertIn('"B" & Text(', property_screen)
        self.assertIn('ContractId: "CT-" & Text(_fresh.ID)', contract)
        self.assertIn("Set(varClientRequestId, Text(GUID()))", contract)


if __name__ == "__main__":
    unittest.main()
