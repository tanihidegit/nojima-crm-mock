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

    def test_canvas_creation_routes_delegate_to_the_managed_id_adapter(self):
        for version in ("p1_export_v40", "p1_export_v41", "p1_export_v42"):
            with self.subTest(version=version):
                customer = (ROOT / "docs" / "powerapps" / version / "Screen3.fx.yaml").read_text(encoding="utf-8")
                property_screen = (ROOT / "docs" / "powerapps" / version / "Screen1.fx.yaml").read_text(encoding="utf-8")
                self.assertIn('CRM_ID_AllocateAndCreate.Run("CustomersV1"', customer)
                self.assertIn('CRM_ID_AllocateAndCreate.Run("Properties"', property_screen)
                self.assertNotIn("With({_latest: First(SortByColumns('顧客V1(検証用)'", customer)
                self.assertNotIn('First(SortByColumns(物件, "PropertyId"', property_screen)
        for version in ("p1_export_v40", "p1_export_v41"):
            with self.subTest(version=version):
                opportunity = (ROOT / "docs" / "powerapps" / version / "Screen2.fx.yaml").read_text(encoding="utf-8")
                self.assertIn('CRM_ID_AllocateAndCreate.Run("Opportunities"', opportunity)
                self.assertNotIn('Max(Filter(商談', opportunity)
                self.assertNotIn('"OP-"', opportunity)

    def test_customer_property_and_contract_routes_do_not_accept_a_typed_business_id(self):
        contract = (ROOT / "docs" / "powerapps" / "contract_v1" / "scrContractRegister.published-v76-20261226.pa.yaml").read_text(encoding="utf-8")
        self.assertIn('ContractId: "CT-" & Text(_fresh.ID)', contract)
        self.assertIn("Set(varClientRequestId, Text(GUID()))", contract)


if __name__ == "__main__":
    unittest.main()
