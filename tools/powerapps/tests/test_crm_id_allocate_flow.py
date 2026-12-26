"""Static checks: flow10 (CRM_ID_AllocateAndCreate) matches lists.json autoNumber and the binding contract."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FLOWS = ROOT / "docs" / "notifications" / "flows"
FLOW = json.loads((FLOWS / "flow10_crm_id_allocate_and_create.json").read_text(encoding="utf-8"))
BINDING = json.loads((FLOWS / "crm_id_allocate_and_create_validation.binding.json").read_text(encoding="utf-8"))
SCHEMA = json.loads((ROOT / "provisioning" / "schema" / "lists.json").read_text(encoding="utf-8"))
ACTIONS = FLOW["properties"]["definition"]["actions"]


class CrmIdAllocateFlow(unittest.TestCase):
    def test_connection_matches_binding(self):
        refs = FLOW["properties"]["connectionReferences"]["shared_sharepointonline"]
        self.assertEqual(BINDING["connectionReferences"]["shared_sharepointonline"]["connectionName"], refs["connectionName"])
        text = json.dumps(FLOW, ensure_ascii=False)
        self.assertIn(BINDING["environment"]["sharePointSite"], text)
        self.assertNotIn("<placeholder>", text)
        self.assertNotIn("<tenant>", text)
        self.assertEqual("PowerApp", FLOW["properties"]["definition"]["triggers"]["manual"]["kind"])

    def test_config_matches_schema_autonumber(self):
        cfg = ACTIONS["Compose_Config"]["inputs"]
        lists = {l["internalName"]: l for l in SCHEMA["lists"]}
        self.assertEqual({"CustomersV1", "Properties", "Opportunities"}, set(cfg))
        for name, c in cfg.items():
            field = next(f for f in lists[name]["fields"] if f["internalName"] == c["idField"])
            auto = field["autoNumber"]
            self.assertEqual((auto["prefix"], "0" * auto["width"]), (c["prefix"], c["pad"]), name)
            self.assertEqual("tenant-adapter-retry-required", auto["mode"])
            self.assertEqual(lists[name]["name"], c["listTitle"], name)
        for name, mapping in BINDING["canvasContract"]["payloadMappings"].items():
            self.assertTrue(cfg[name]["lookup"], name)
        self.assertFalse(cfg["CustomersV1"]["lookup"])

    def test_retry_contract(self):
        contract = BINDING["allocationContract"]
        until = ACTIONS["Until_Create"]
        self.assertEqual(contract["maxAttempts"], until["limit"]["count"])
        self.assertIn("greaterOrEquals(variables('varAttempt'),4)", until["expression"])
        inner = until["actions"]
        self.assertEqual(100000, inner["Get_AllIds"]["runtimeConfiguration"]["pagination"]["minimumItemCount"])
        self.assertIn("isInt", inner["Filter_ValidIds"]["inputs"]["where"])
        self.assertIn("max(union(createArray(0),body('Select_NumericSuffix')))", inner["Compose_NextId"]["inputs"])
        self.assertIn("statusCode']),'409'", inner["Retry_only_http_409"]["expression"])
        self.assertEqual("POST", inner["Create_Item"]["inputs"]["parameters"]["parameters/method"])
        self.assertNotIn("Patch", json.dumps(ACTIONS))  # never updates an existing row

    def test_fail_closed_guards(self):
        self.assertIn("Terminate_IdManaged", ACTIONS["Validate_NoClientBusinessId"]["actions"])
        self.assertIn("Terminate_ListNotSupported", ACTIONS["Validate_ListName"]["actions"])
        self.assertIn("Terminate_LookupRequired", ACTIONS["Validate_LookupInputs"]["actions"])
        inner = ACTIONS["Get_CustomerByLookupAndCode"]["actions"]
        self.assertIn("CustomerId eq", inner["Get_CustomerItem"]["inputs"]["parameters"]["$filter"])
        self.assertIn("Terminate_LookupCodeMismatch", inner["Validate_CustomerLookupCode"]["else"]["actions"])
        self.assertIn("Respond_businessId", ACTIONS["Finish"]["actions"])
        self.assertIn("Terminate_Failed", ACTIONS["Finish"]["else"]["actions"])


if __name__ == "__main__":
    unittest.main()
