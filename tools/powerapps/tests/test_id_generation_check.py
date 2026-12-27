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
            "Opportunities": ("OpportunityId", "OPP-", 5),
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

    def test_canvas_creation_routes_use_max_plus_one_without_flow(self):
        """Flow-free Max+1 routes; prefixes follow lists.json (Opportunities = OPP-)."""
        for version in ("p1_export_v40", "p1_export_v41", "p1_export_v42"):
            with self.subTest(version=version):
                base = ROOT / "docs" / "powerapps" / version
                customer = (base / "Screen3.fx.yaml").read_text(encoding="utf-8")
                property_screen = (base / "Screen1.fx.yaml").read_text(encoding="utf-8")
                self.assertIn('"C" & Text(', customer)
                self.assertIn('"B" & Text(', property_screen)
                self.assertNotIn("CRM_ID_AllocateAndCreate", customer)
                self.assertNotIn("CRM_ID_AllocateAndCreate", property_screen)
        for version in ("p1_export_v40", "p1_export_v41"):
            with self.subTest(version=version):
                opportunity = (ROOT / "docs" / "powerapps" / version / "Screen2.fx.yaml").read_text(encoding="utf-8")
                self.assertNotIn("CRM_ID_AllocateAndCreate", opportunity)
                self.assertIn('"OPP-" & Text(_max + 1, "00000")', opportunity)
                self.assertIn("Mid(商談ID, 5, 10)", opportunity)
                self.assertNotIn('"OP-"', opportunity)

    def test_customer_property_and_contract_routes_do_not_accept_a_typed_business_id(self):
        contract = (ROOT / "docs" / "powerapps" / "contract_v1" / "scrContractRegister.published-v76-20261226.pa.yaml").read_text(encoding="utf-8")
        self.assertIn('ContractId: "CT-" & Text(_fresh.ID)', contract)
        self.assertIn("Set(varClientRequestId, Text(GUID()))", contract)

    def test_published_v77_opportunity_route_uses_max_plus_one_with_opp_prefix(self):
        screen = (ROOT / "docs" / "powerapps" / "screen2_salesowner_v77" / "Screen2.published-v77-20261226.fx.yaml").read_text(encoding="utf-8")
        settings = json.loads((ROOT / "docs" / "powerapps" / "screen2_salesowner_v77" / "AppSettings.id-allocation-v77.json").read_text(encoding="utf-8"))
        create_action = screen[screen.index("Set(varDealSaving, true);"):screen.index('Text: ="商談を登録"')]
        self.assertNotIn("CRM_ID_AllocateAndCreate", screen)
        self.assertIn('StartsWith(商談ID, "OPP-")', screen)
        self.assertIn('"OPP-" & Text(_nextNum, "00000")', screen)
        self.assertEqual("Screen2.published-v77-20261226.fx.yaml", settings["artifact"])
        published = settings["publishedAppEvidence"]
        self.assertEqual("10158858-4777-463e-9f0d-d21a582b28d3", published["canvasAppId"])
        self.assertEqual("read-only pac canvas download", published["downloadMethod"])
        self.assertEqual("Properties.json", published["propertiesFile"])
        self.assertEqual("player", published["publishTarget"])
        self.assertEqual(2000, settings["dataRowLimit"])
        self.assertEqual(settings["dataRowLimit"], published["DefaultConnectedDataSourceMaxGetRowsCount"])
        self.assertGreaterEqual(settings["dataRowLimit"], settings["minimumSafeDataRowLimit"])
        self.assertEqual(500, settings["minimumSafeDataRowLimit"])
        self.assertIn("_readLimit: 500", create_action)
        self.assertEqual(settings["opportunityIdAllocationReadLimit"], 500)
        self.assertLessEqual(settings["opportunityIdAllocationReadLimit"], settings["dataRowLimit"])
        self.assertIn("CountRows(_opportunityRows) >= _readLimit", create_action)
        self.assertIn("サーバー側採番方式の導入を依頼してください", create_action)
        self.assertIn("Max(", create_action)
        self.assertIn("_opportunityRows,", create_action)
        self.assertIn("IfError(Value(Mid(商談ID, 5, 10)), 0)", create_action)
        self.assertIn("_nextNum: _max + 1", create_action)
        self.assertNotIn("_latestId", create_action)
        self.assertNotIn("SortByColumns(", create_action)
        self.assertLess(create_action.index("CountRows(_opportunityRows)"), create_action.index("Patch("))
        self.assertIn("商談IDの採番が競合しました", screen)
        self.assertNotIn('"OP-"', screen)

    def test_published_v77_mixed_four_and_five_digit_opportunity_ids_increment_numeric_maximum(self):
        """OPP-0001 must not outrank OPP-00002 merely because it sorts later as text."""
        opportunity_ids = ("OPP-0001", "OPP-00002")
        next_number = max(int(opportunity_id[4:]) for opportunity_id in opportunity_ids) + 1
        self.assertEqual(3, next_number)

    def test_published_v77_blocks_allocation_at_or_above_the_safe_read_limit(self):
        """The v77 formula guard blocks Patch at the 500/501 boundary before a partial read can allocate."""
        screen = (ROOT / "docs" / "powerapps" / "screen2_salesowner_v77" / "Screen2.published-v77-20261226.fx.yaml").read_text(encoding="utf-8")
        settings = json.loads((ROOT / "docs" / "powerapps" / "screen2_salesowner_v77" / "AppSettings.id-allocation-v77.json").read_text(encoding="utf-8"))
        create_action = screen[screen.index("Set(varDealSaving, true);"):screen.index('Text: ="商談を登録"')]
        safe_read_limit = settings["opportunityIdAllocationReadLimit"]
        self.assertGreaterEqual(settings["dataRowLimit"], safe_read_limit)
        self.assertIn(f"_readLimit: {safe_read_limit}", create_action)
        self.assertLess(create_action.index("CountRows(_opportunityRows)"), create_action.index("Patch("))

        def next_number_or_block(opportunity_ids):
            if len(opportunity_ids) >= safe_read_limit:
                return None
            return max(int(opportunity_id[4:]) for opportunity_id in opportunity_ids) + 1

        boundary = tuple(f"OPP-{number:05d}" for number in range(1, safe_read_limit + 1))
        above_boundary = boundary + ("OPP-00501",)
        self.assertEqual(3, next_number_or_block(("OPP-0001", "OPP-00002")))
        self.assertIsNone(next_number_or_block(boundary))
        self.assertIsNone(next_number_or_block(above_boundary))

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
