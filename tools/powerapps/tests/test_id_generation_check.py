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

    def test_published_v77_opportunity_route_is_fail_closed_and_uses_the_shared_adapter(self):
        """Guard the actual published-v77 source, not only older exported screens."""
        screen = (ROOT / "docs" / "powerapps" / "screen2_salesowner_v77" / "Screen2.published-v77-20261226.fx.yaml").read_text(encoding="utf-8")
        self.assertIn('CRM_ID_AllocateAndCreate.Run(', screen)
        self.assertIn('"Opportunities"', screen)
        self.assertIn('CustomerItemId: DataCardValue2.Selected.Id', screen)
        self.assertIn('IsBlank(_result) || IsBlank(_result.businessId)', screen)
        self.assertIn('IDなしでは登録していません', screen)
        self.assertNotIn('Defaults(商談)', screen)
        self.assertNotIn('Patch(\n                                            商談,', screen)
        self.assertNotIn('StartsWith(商談ID, "OP-")', screen)
        self.assertNotIn('"OP-" & Text(', screen)

    def test_validation_adapter_binding_is_sandbox_only_and_has_lookup_mappings(self):
        binding = json.loads((ROOT / "docs" / "notifications" / "flows" / "crm_id_allocate_and_create_validation.binding.json").read_text(encoding="utf-8"))
        self.assertEqual("validation-only", binding["environment"]["kind"])
        self.assertEqual("https://nojimak.sharepoint.com/sites/nojima-crm-sandbox", binding["environment"]["sharePointSite"])
        self.assertTrue(binding["canvasContract"]["failClosed"])
        self.assertEqual("CustomerItemId", binding["canvasContract"]["payloadMappings"]["Properties"]["lookupItemId"])
        self.assertEqual("CustomerId", binding["canvasContract"]["payloadMappings"]["Opportunities"]["targetField"])
        contract = binding["allocationContract"]
        self.assertEqual((1, 3, 4, [409]), (contract["initialAttempt"], contract["max409Retries"], contract["maxAttempts"], contract["retryStatusCodes"]))
        self.assertFalse(binding["deployment"]["productionAllowed"])
        self.assertFalse(binding["deployment"]["existingCustomerDataMutation"])
        for ref in binding["connectionReferences"].values():
            self.assertEqual("Embedded", ref["source"])
            self.assertNotIn("placeholder", ref["connectionName"].lower())

    def test_afterservice_flow_reads_all_numeric_suffixes_and_retries_only_409(self):
        flow = json.loads((ROOT / "docs" / "notifications" / "flows" / "flow06_inspection_schedule_generate.json").read_text(encoding="utf-8"))
        props = flow["properties"]
        self.assertEqual("da13587112b84606911abfd361a96fe4", props["connectionReferences"]["shared_sharepointonline"]["connectionName"])
        self.assertEqual("3466eafe2a944b92a0b90ecfafacb185", props["connectionReferences"]["shared_office365"]["connectionName"])
        actions = props["definition"]["actions"]
        main = actions["Scope_Main"]["actions"]["Validate_Keys"]["else"]["actions"]
        self.assertIn("Get_CustomerByLookupAndCode", main)
        self.assertIn("Validate_CustomerLookupCode", main)
        self.assertIn("CustomerId eq", main["Get_CustomerByLookupAndCode"]["inputs"]["parameters"]["$filter"])
        milestone = main["Apply_to_each_マイルストーン"]["actions"]
        until = milestone["Condition_Eligible"]["actions"]["Condition_NotExists"]["actions"]["Until_Create"]
        self.assertEqual("@or(equals(variables('varCreated'),true),greaterOrEquals(variables('varAttempt'),4))", until["expression"])
        self.assertEqual(4, until["limit"]["count"])
        retry_actions = until["actions"]
        self.assertIn("Get_AllAfterServiceIds", retry_actions)
        self.assertIn("Filter_ValidAfterServiceIds", retry_actions)
        self.assertIn("Select_NumericSuffix", retry_actions)
        self.assertNotIn("Get_MaxAfterService", retry_actions)
        all_ids = retry_actions["Get_AllAfterServiceIds"]
        self.assertEqual("AfterServiceId", all_ids["inputs"]["parameters"]["$select"])
        self.assertEqual(100000, all_ids["runtimeConfiguration"]["pagination"]["minimumItemCount"])
        self.assertIn("isInt", retry_actions["Filter_ValidAfterServiceIds"]["inputs"]["where"])
        self.assertIn("max(union(createArray(0),body('Select_NumericSuffix')))", retry_actions["Compose_NextId"]["inputs"])
        self.assertIn("statusCode']),'409'", retry_actions["Retry_only_http_409"]["expression"])
        serialized = json.dumps(flow, ensure_ascii=False)
        self.assertNotIn("<placeholder>", serialized)
        self.assertNotIn("<tenant>", serialized)
        self.assertNotIn("<sandbox-site>", serialized)
        self.assertNotIn("$orderby\": \"ID desc", serialized)


if __name__ == "__main__":
    unittest.main()
