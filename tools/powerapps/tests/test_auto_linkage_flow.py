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
        self.assertEqual(1, trigger["runtimeConfiguration"]["concurrency"]["runs"])
        conditions = " ".join(c["expression"] for c in trigger["conditions"])
        self.assertIn("契約済", conditions)
        self.assertIn("[AUTO-LINK-TEST]", conditions)
        actions = flow["actions"]
        gate = actions["Condition_Canonical_Links_And_Eligible_Opportunity"]
        self.assertIn("CustomerCode", gate["expression"])
        self.assertIn("PropertyCode", gate["expression"])
        self.assertIn("失注", gate["expression"])
        self.assertIn("契約解除", gate["expression"])
        update = gate["actions"]["Update_Opportunity_To_Won"]["inputs"]["parameters"]
        self.assertEqual("7.契約", update["item/Phase/Value"])
        self.assertEqual("成約", update["item/Outcome/Value"])
        serialized = json.dumps(self.contract, ensure_ascii=False)
        self.assertNotIn("PostItem", serialized)
        self.assertNotIn("DeleteItem", serialized)
        self.assertNotIn("production", serialized.lower())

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
