"""Offline structural checks of the operational Flow07/08 review candidates."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools.powerapps import auto_linkage_release as m
from tools.powerapps.built_age_band_sync import check_wdl_expression
from tools.powerapps.tests.auto_linkage_harness import parse


def walk(value):
    yield value
    if isinstance(value, dict):
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


class FlowChecks(unittest.TestCase):
    def setUp(self):
        self.flows = [json.loads((m.FLOWS / name).read_text(encoding="utf-8")) for name in m.FILES]
        self.binding = json.loads((m.FLOWS / "crm_auto_linkage_sandbox.binding.json").read_text(encoding="utf-8"))

    def test_generated_artifacts_match(self):
        self.assertEqual([m.build07(), m.build08()], self.flows)
        self.assertEqual(0, m.main([]))

    def test_defaults_off_dry_run_synthetic(self):
        for flow in self.flows:
            self.assertEqual("Stopped", flow["properties"]["state"])
            params = flow["properties"]["definition"]["parameters"]
            self.assertIs(True, params["dryRun"]["defaultValue"])
            self.assertEqual("synthetic", params["dataScope"]["defaultValue"])

    def test_only_approved_site_and_lists(self):
        for flow in self.flows:
            for node in walk(flow):
                if isinstance(node, dict) and "dataset" in node:
                    self.assertEqual(m.SITE, node["dataset"])
                    if "table" in node:
                        self.assertIn(node["table"], m.LISTS.values())

    def test_wdl_is_parsed_including_safe_property_access(self):
        count = 0
        for flow in self.flows:
            for node in walk(flow):
                if isinstance(node, str) and node.startswith("@"):
                    self.assertIsNone(check_wdl_expression(node), node)
                    parse(node)
                    count += 1
        self.assertGreater(count, 40)

    def test_no_connector_retries_and_secure_history(self):
        write_ops = []
        for flow in self.flows:
            for node in walk(flow):
                if isinstance(node, dict) and node.get("type") == "OpenApiConnection":
                    self.assertEqual({"type": "none"}, node["inputs"]["retryPolicy"])
                    self.assertEqual(["inputs", "outputs"], node["runtimeConfiguration"]["secureData"]["properties"])
                    op = node["inputs"]["host"]["operationId"]
                    if op == "PostItem" or (op == "HttpRequest" and node["inputs"]["parameters"]["parameters/method"] == "POST"):
                        write_ops.append(op)
        self.assertCountEqual(["HttpRequest", "PostItem"], write_ops)

    def test_flow07_only_etag_merge_of_two_fields(self):
        writes = [n for n in walk(self.flows[0]) if isinstance(n, dict) and n.get("type") == "OpenApiConnection"
                  and n["inputs"]["host"]["operationId"] == "HttpRequest"]
        params = writes[0]["inputs"]["parameters"]
        self.assertEqual("MERGE", params["parameters/headers"]["X-HTTP-Method"])
        self.assertIn("Get_Latest_Opportunity", params["parameters/headers"]["IF-MATCH"])
        self.assertEqual({"Phase": "7.契約", "Outcome": "成約"}, json.loads(params["parameters/body"]))

    def test_flow08_unique_request_key_and_business_title(self):
        nodes = [n for n in walk(self.flows[1]) if isinstance(n, dict) and n.get("type") == "OpenApiConnection"
                 and n["inputs"]["host"]["operationId"] == "PostItem"]
        params = nodes[0]["inputs"]["parameters"]
        self.assertEqual("@concat('FLOW08-HANDOVER:',body('Get_Latest_Work')?['WorkId'])", params["item/HandoverRequestKey"])
        self.assertIn("AS-", params["item/AfterServiceId"])
        self.assertIn("parameters('dataScope')", params["item/Title"])
        self.assertIn("EnforceUniqueValues", json.dumps(self.flows[1]))

    def test_handover_request_key_schema_matches_approved_proposal(self):
        schema = json.loads((ROOT / "provisioning/schema/lists.json").read_text(encoding="utf-8"))
        fields = next(l["fields"] for l in schema["lists"] if l["internalName"] == "AfterService")
        by = {f["internalName"]: f for f in fields}
        proposal = json.loads((ROOT / "docs/flows/proposals/afterservice_handover_request_key.json").read_text(encoding="utf-8"))
        self.assertEqual(proposal["field"], by["HandoverRequestKey"])
        key = by["HandoverRequestKey"]
        self.assertEqual(("Text", False, True, True), (key["type"], key["required"], key["indexed"], key["unique"]))
        contract = json.loads((ROOT / "docs/contract/crm_contract.json").read_text(encoding="utf-8"))
        self.assertIn("HandoverRequestKey", contract["lists"]["AfterService"]["select"].split(","))
        self.assertEqual("2027-01-02", proposal["sandboxProbe"]["date"])
        self.assertIn("BEFORE", " ".join(proposal["deploymentOrder"]))
        self.assertFalse(by["RelatedWorkCode"]["unique"])

    def test_pagination_uses_formal_low_profile_policy(self):
        scans = [n for n in walk(self.flows[1]) if isinstance(n, dict) and n.get("type") == "OpenApiConnection"
                 and n["inputs"]["host"]["operationId"] == "GetItems" and "paginationPolicy" in n.get("runtimeConfiguration", {})]
        self.assertEqual(1, len(scans))
        self.assertEqual({"minimumItemCount": 5000}, scans[0]["runtimeConfiguration"]["paginationPolicy"])
        for flow in self.flows:
            for node in walk(flow):
                if isinstance(node, dict):
                    self.assertNotIn("pagination", node)

    def test_binding_does_not_claim_live_readiness(self):
        self.assertFalse(self.binding["environment"]["productionAllowed"])
        self.assertFalse(self.binding["environment"]["realCustomerDataAllowed"])
        self.assertIn("AfterService.HandoverRequestKey", self.binding["preflight"]["requiredUniqueIndexes"])
        self.assertEqual({"Off"}, {f["initialState"] for f in self.binding["flows"]})

    def test_supported_operations_and_serialized_trigger(self):
        for flow in self.flows:
            text = json.dumps(flow)
            for forbidden in ('"$select"', "addMonths(", "DeleteItem", "PatchItem", "item/CustomerId", "item/PropertyId"):
                self.assertNotIn(forbidden, text)
            trigger = next(iter(flow["properties"]["definition"]["triggers"].values()))
            self.assertEqual(1, trigger["runtimeConfiguration"]["concurrency"]["runs"])


if __name__ == "__main__":
    unittest.main()
