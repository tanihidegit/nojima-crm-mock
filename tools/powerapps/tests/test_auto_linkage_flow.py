"""Static safety checks for the sandbox-only automatic-linkage Flow exports."""
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
FLOWS = ROOT / "docs" / "notifications" / "flows"
SITE = "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox"


class AutoLinkageFlowChecks(unittest.TestCase):
    def setUp(self):
        self.binding = json.loads((FLOWS / "crm_auto_linkage_sandbox.binding.json").read_text(encoding="utf-8"))
        self.contract = json.loads((FLOWS / "flow07_contract_to_opportunity_won.json").read_text(encoding="utf-8"))
        self.handover = json.loads((FLOWS / "flow08_work_handover_to_afterservice.json").read_text(encoding="utf-8"))
        self.runbook = (ROOT / "docs" / "flows" / "crm_auto_linkage_sandbox_runbook.md").read_text(encoding="utf-8")

    def test_binding_is_sandbox_only_and_off_by_default(self):
        env = self.binding["environment"]
        self.assertEqual("sandbox-only", env["kind"])
        self.assertEqual(SITE, env["sharePointSite"])
        self.assertFalse(env["productionAllowed"])
        self.assertFalse(env["realCustomerDataAllowed"])
        self.assertEqual({"Off"}, {f["initialState"] for f in self.binding["flows"]})
        self.assertEqual(6, len(self.binding["lists"]))
        self.assertIn("[AUTO-LINK-TEST]", self.binding["preflight"]["requiredSyntheticPrefix"])

    def test_contract_flow_is_narrow_and_does_not_create_or_delete_business_records(self):
        flow = self.contract["properties"]["definition"]
        trigger = flow["triggers"]["When_contract_created_or_modified"]
        self.assertEqual(SITE, trigger["inputs"]["parameters"]["dataset"])
        self.assertEqual("a2e71d8b-d8dc-405b-ab80-763a36dc44f2", trigger["inputs"]["parameters"]["table"])
        self.assertEqual(1, trigger["runtimeConfiguration"]["concurrency"]["runs"])
        conditions = " ".join(c["expression"] for c in trigger["conditions"])
        self.assertIn("body/OData__x5951__x7d04__x72b6__x614b_/Value", conditions)
        self.assertIn("'契約済'", conditions)
        self.assertNotIn("'契約済み'", conditions)
        self.assertIn("[AUTO-LINK-TEST]", conditions)
        actions = flow["actions"]
        opp_filter = actions["Get_Opportunity"]["inputs"]["parameters"]["$filter"]
        prop_filter = actions["Get_Property"]["inputs"]["parameters"]["$filter"]
        self.assertIn("body/OData__x5546__x8ac7_ID", opp_filter)
        self.assertIn("body/OData__x7269__x4ef6_ID", prop_filter)
        gate = actions["Condition_Canonical_Links_And_Eligible_Opportunity"]
        expr = gate["expression"]
        self.assertIn("body/OData__x9867__x5ba2_ID", expr)
        self.assertIn("body/OData__x5546__x8ac7_ID", expr)
        self.assertIn("body/OData__x7269__x4ef6_ID", expr)
        self.assertIn("CustomerCode", expr)
        self.assertIn("PropertyCode", expr)
        self.assertIn("['WorkId']?['Id']", expr)
        self.assertIn("['WorkId#Id']", expr)
        self.assertIn("empty(string(coalesce(", expr)
        self.assertIn("失注", expr)
        self.assertIn("契約解除", expr)
        update = gate["actions"]["Update_Opportunity_To_Won"]["inputs"]["parameters"]
        self.assertEqual("7.契約", update["item/Phase/Value"])
        self.assertEqual("成約", update["item/Outcome/Value"])
        serialized = json.dumps(self.contract, ensure_ascii=False)
        for forbidden in (
            "body/ContractStatus", "body/CustomerId", "body/OpportunityId", "body/PropertyId",
            "_x9867__x5ba2__x53c2__x7167_", "_x5546__x8ac7__x53c2__x7167_", "_x7269__x4ef6__x53c2__x7167_",
            "Opportunities.CustomerId", '"$select"', "addMonths(",
        ):
            self.assertNotIn(forbidden, serialized, forbidden)
        self.assertNotIn("PostItem", serialized)
        self.assertNotIn("DeleteItem", serialized)
        self.assertNotIn("<placeholder>", serialized)
        self.assertNotIn("production", serialized.lower())

    def test_contract_flow_expressions_are_clean_and_balanced(self):
        flow = self.contract["properties"]["definition"]
        trigger = flow["triggers"]["When_contract_created_or_modified"]
        actions = flow["actions"]
        gate = actions["Condition_Canonical_Links_And_Eligible_Opportunity"]
        expressions = [
            *(c["expression"] for c in trigger["conditions"]),
            actions["Get_Opportunity"]["inputs"]["parameters"]["$filter"],
            actions["Get_Property"]["inputs"]["parameters"]["$filter"],
            gate["expression"],
            gate["actions"]["Update_Opportunity_To_Won"]["inputs"]["parameters"]["id"],
        ]
        for expr in expressions:
            self.assertEqual(expr.strip(), expr)
            depth = 0
            in_str = False
            i = 0
            while i < len(expr):
                ch = expr[i]
                if ch == "'":
                    if in_str and i + 1 < len(expr) and expr[i + 1] == "'":
                        i += 2
                        continue
                    in_str = not in_str
                elif not in_str:
                    if ch == "(":
                        depth += 1
                    elif ch == ")":
                        depth -= 1
                        self.assertGreaterEqual(depth, 0, expr)
                i += 1
            self.assertFalse(in_str, expr)
            self.assertEqual(0, depth, expr)

    def test_contract_binding_uses_real_internal_names_and_odata_mapping(self):
        preflight = self.binding["preflight"]
        required = set(preflight["requiredColumns"])
        expected_present = {
            "Contracts._x5951__x7d04__x72b6__x614b_",
            "Contracts._x9867__x5ba2_ID",
            "Contracts._x5546__x8ac7_ID",
            "Contracts._x7269__x4ef6_ID",
            "Contracts._x7a0e__x8fbc__x91d1__x984d_",
            "Opportunities.CustomerCode",
            "Opportunities.Property",
            "Opportunities.PropertyCode",
            "Opportunities.WorkId",
        }
        self.assertTrue(expected_present.issubset(required), expected_present - required)
        for forbidden in (
            "Contracts.ContractStatus",
            "Contracts.CustomerId",
            "Contracts.OpportunityId",
            "Contracts.PropertyId",
            "Opportunities.CustomerId",
        ):
            self.assertNotIn(forbidden, required, forbidden)
        key_map = preflight["contractsConnectorKeyMap"]
        for internal_name in (
            "_x5951__x7d04__x72b6__x614b_",
            "_x9867__x5ba2_ID",
            "_x5546__x8ac7_ID",
            "_x7269__x4ef6_ID",
            "_x7a0e__x8fbc__x91d1__x984d_",
        ):
            self.assertIn(internal_name, key_map)
            self.assertEqual(f"OData_{internal_name}", key_map[internal_name]["connectorKey"])
        status_meta = key_map["_x5951__x7d04__x72b6__x614b_"]
        self.assertEqual("Choice", status_meta["type"])
        self.assertTrue(status_meta["required"])
        self.assertEqual(["起案中", "契約済", "取消"], status_meta["choices"])

    def test_contract_runbook_documents_real_internal_names_and_code_only_matching(self):
        step_four = self.runbook.split("4. ", 1)[1].split("\n5. ", 1)[0]
        for token in (
            "_x5951__x7d04__x72b6__x614b_",
            "OData__x5951__x7d04__x72b6__x614b_/Value",
            "`契約済`",
            "OData__x9867__x5ba2_ID",
            "OData__x5546__x8ac7_ID",
            "OData__x7269__x4ef6_ID",
            "`CustomerCode`",
            "`PropertyCode`",
            "`WorkId`",
            "7.契約 / 成約",
        ):
            self.assertIn(token, step_four, token)
        self.assertIn("OData_", self.runbook)
        self.assertIn("CustomerLookup", self.runbook)
        self.assertIn("照合・受入条件に含めない", step_four)

    def test_handover_flow_creates_only_one_synthetic_linked_afterservice(self):
        flow = self.handover["properties"]["definition"]
        trigger = flow["triggers"]["When_work_created_or_modified"]
        self.assertEqual(SITE, trigger["inputs"]["parameters"]["dataset"])
        self.assertEqual(1, trigger["runtimeConfiguration"]["concurrency"]["runs"])
        conditions = " ".join(c["expression"] for c in trigger["conditions"])
        self.assertIn("引き渡し", conditions)
        self.assertIn("CompletedOn", conditions)
        self.assertIn("[AUTO-LINK-TEST]", conditions)
        actions = flow["actions"]
        gate = actions["Condition_Not_Already_Linked"]
        self.assertIn("RelatedWorkCode", actions["Get_Existing_AfterService"]["inputs"]["parameters"]["$filter"])
        self.assertIn("CustomerCode", gate["expression"])
        create = gate["actions"]["Create_Handover_AfterService"]["inputs"]["parameters"]
        self.assertEqual("定期点検", create["item/Category/Value"])
        self.assertEqual("無償", create["item/IsBillable/Value"])
        self.assertEqual("@triggerOutputs()?['body/CustomerCode']", create["item/CustomerCode"])
        self.assertEqual("@triggerOutputs()?['body/PropertyCode']", create["item/PropertyCode"])
        self.assertEqual("@triggerOutputs()?['body/WorkId']", create["item/RelatedWorkCode"])
        self.assertIn("addToTime(", create["item/ScheduledOn"])
        self.assertIn("max(union(createArray(0)", create["item/AfterServiceId"])
        filter_where = gate["actions"]["Filter_Valid_AfterServiceIds"]["inputs"]["where"]
        self.assertNotIn("substring(coalesce(item()?['AfterServiceId'],''),3)", filter_where)
        self.assertIn("greater(length(coalesce(item()?['AfterServiceId'],'')),3)", filter_where)
        self.assertIn(
            "isInt(substring(if(greater(length(coalesce(item()?['AfterServiceId'],'')),3),coalesce(item()?['AfterServiceId'],''),'AS-X'),3))",
            filter_where,
        )
        serialized = json.dumps(self.handover, ensure_ascii=False)
        self.assertNotIn("addMonths(", serialized)
        self.assertNotIn('"$select"', serialized)
        for forbidden in (
            "item/CustomerId", "item/PropertyId", "item/RelatedWorkId",
            "item/Customer/", "item/Property/", "item/RelatedWork/",
            "body/Customer/", "body/Property/", "body/RelatedWork/",
            "body/CustomerId", "body/PropertyId", "body/RelatedWorkId",
        ):
            self.assertNotIn(forbidden, serialized, forbidden)
        self.assertNotIn("DeleteItem", serialized)
        self.assertNotIn("<placeholder>", serialized)

    def test_contract_flow_condition_has_no_trailing_whitespace(self):
        gate = self.contract["properties"]["definition"]["actions"]["Condition_Canonical_Links_And_Eligible_Opportunity"]
        self.assertEqual(gate["expression"].strip(), gate["expression"])

    def test_handover_runbook_accepts_only_existing_code_columns(self):
        step_six = self.runbook.split("6. ", 1)[1].split("\n7. ", 1)[0]
        self.assertIn("`CustomerCode`・`PropertyCode`・`RelatedWorkCode`", step_six)
        self.assertIn("元の工事の `CustomerCode`・`PropertyCode`・`WorkId`", step_six)
        self.assertIn("Lookup、ID、または `RelatedWork` 列の値は受入条件に含めない", step_six)
        for forbidden in ("CustomerId", "PropertyId", "RelatedWorkId"):
            self.assertNotIn(forbidden, step_six)


if __name__ == "__main__":
    unittest.main()
