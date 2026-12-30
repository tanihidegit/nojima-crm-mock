"""Exercise Flow 11's actual WDL expressions offline, without a tenant or a clock."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[3]
FLOWS = ROOT / "docs/notifications/flows"
SITE = "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox"
GUID = "37f87192-e9ee-43cc-9260-83211c84a63e"
FILE = "flow11_work_status_date_sync.json"
BINDING = json.loads((FLOWS / "work_status_date_sync_sandbox.binding.json").read_text(encoding="utf-8"))
FLOW = json.loads((FLOWS / FILE).read_text(encoding="utf-8"))["properties"]
DEFINITION = FLOW["definition"]
TRIGGER = DEFINITION["triggers"]["When_work_changes"]
ACTIONS = DEFINITION["actions"]
CHECK = ACTIONS["Check_current_version_and_difference"]
STEPS = CHECK["actions"]
APPLY = STEPS["Apply_if_enabled"]
WRITE = APPLY["actions"]["Merge_one_field"]["inputs"]
PARAMS = {k: v["defaultValue"] for k, v in DEFINITION["parameters"].items() if k != "$authentication"}
LISTS = json.loads((ROOT / "provisioning/schema/lists.json").read_text(encoding="utf-8"))["lists"]
FIELDS = {f["internalName"]: f for l in LISTS if l["internalName"] == "WorkHistory" for f in l["fields"]}
LANES = FIELDS["WorkStatus"]["choices"]
NOW = "2026-12-31T15:01:00Z"


def row(status=LANES[0], start=None, completed=None, **extras):
    return {"ID": 12, "Title": "[WORK-SYNC-TEST] 合成", "WorkStatus": {"Value": status},
            "StartDate": start, "CompletedOn": completed, "@odata.etag": '"7"', **extras}


# Only the WDL functions used in this definition. No eval, code execution or networking.
TOKEN = re.compile(r"'(?:[^']|'')*'|[a-zA-Z]+|[0-9]+|\?\[|[(),\]]")


def evaluate(expression, event, latest, params, outputs, now):
    functions = {
        "parameters": params.__getitem__, "triggerBody": lambda: event,
        "body": {"Get_latest": latest}.__getitem__, "outputs": outputs.__getitem__,
        "if": lambda c, a, b: a if c else b, "equals": lambda x, y: x == y,
        "and": lambda *a: all(a), "or": lambda *a: any(a), "not": lambda x: not x,
        "coalesce": lambda x, y: y if x is None else x, "empty": lambda x: x in (None, ""),
        "contains": lambda a, x: x in a, "startsWith": str.startswith, "createArray": lambda *a: a,
        "greater": lambda x, y: x > y, "isInt": lambda v: bool(re.fullmatch(r"-?[0-9]+", v)),
        "int": int, "string": lambda v: json.dumps(v) if isinstance(v, dict) else str(v),
        "json": json.loads, "setProperty": lambda d, k, v: {**d, k: v},
        "concat": lambda *args: "".join(args), "utcNow": lambda: now,
        "convertTimeZone": lambda dt, src, dst: datetime.fromisoformat(dt).astimezone(
            {("UTC", "Tokyo Standard Time"): timezone(timedelta(hours=9))}[src, dst]).isoformat(),
        "formatDateTime": lambda dt, fmt: datetime.fromisoformat(dt).strftime({"yyyy-MM-dd": "%Y-%m-%d"}[fmt]),
    }
    tokens = TOKEN.findall(expression)
    if expression != "@" + "".join(tokens):
        raise ValueError(expression)
    tokens.reverse()

    def parse():
        token = tokens.pop()
        if token.startswith("'"):
            return token[1:-1].replace("''", "'")
        if token == "false":
            return False
        if token.isdigit():
            return int(token)
        if tokens.pop() != "(":
            raise ValueError(expression)
        args = []
        if tokens[-1] != ")":
            args.append(parse())
            while tokens[-1] == ",":
                tokens.pop()
                args.append(parse())
        if tokens.pop() != ")":
            raise ValueError(expression)
        result = functions[token](*args)
        while tokens and tokens[-1] == "?[":
            tokens.pop()
            key = parse()
            if tokens.pop() != "]":
                raise ValueError(expression)
            result = (result or {}).get(key)
        return result

    value = parse()
    if tokens:
        raise ValueError(expression)
    return value


def simulate(event, latest=None, now=NOW, **settings):
    outputs = {}

    def run(expr):
        return evaluate(expr, event, event if latest is None else latest, {**PARAMS, **settings}, outputs, now)

    def condition(action):
        expression, expected = action["expression"]["equals"]
        return run(expression) is expected

    if not all(run(c["expression"]) for c in TRIGGER["conditions"]):
        return "filtered", None
    if not condition(CHECK):
        return "stale", None
    for key in ("Plan", "Effective_date", "Changed_field"):
        outputs[key] = run(STEPS[key]["inputs"])
    if not condition(APPLY):
        return "dryRun", None
    return "merge", json.loads(run(WRITE["parameters"]["parameters/body"]))


class WorkStatusDateSync(unittest.TestCase):
    def test_stopped_sandbox_and_default_bindings(self):
        self.assertEqual(("Stopped", "Off", FILE), (FLOW["state"], BINDING["flow"]["initialState"], BINDING["flow"]["file"]))
        self.assertEqual({"kind": "sandbox-only", "sharePointSite": SITE, "productionAllowed": False,
                          "realCustomerDataAllowed": False}, BINDING["environment"])
        self.assertEqual({"WorkHistory": GUID}, BINDING["lists"])
        self.assertEqual(PARAMS, {v["parameter"]: v["defaultValue"] for v in BINDING["environmentVariables"].values()})
        self.assertEqual(dict(siteUrl=SITE, workListId=GUID, dryRun=True, syntheticOnly=True, suspended=False), PARAMS)

    def test_single_standard_connection_and_serialization(self):
        self.assertEqual(FLOW["connectionReferences"], BINDING["connectionReferences"])
        self.assertEqual(["shared_sharepointonline"], list(FLOW["connectionReferences"]))
        self.assertEqual(1, TRIGGER["runtimeConfiguration"]["concurrency"]["runs"])
        self.assertEqual("@triggerOutputs()?['body/value']", TRIGGER["splitOn"])
        self.assertEqual(3, json.dumps(DEFINITION).count('"operationId"'))
        for inputs, operation in [(TRIGGER["inputs"], "GetOnUpdatedItems"),
                                  (ACTIONS["Get_latest"]["inputs"], "GetItem"), (WRITE, "HttpRequest")]:
            self.assertEqual(operation, inputs["host"]["operationId"])
            self.assertEqual("/providers/Microsoft.PowerApps/apis/shared_sharepointonline", inputs["host"]["apiId"])
            self.assertEqual("@parameters('siteUrl')", inputs["parameters"]["dataset"])
            if inputs != WRITE:
                self.assertEqual("@parameters('workListId')", inputs["parameters"]["table"])

    def test_runbook_and_required_columns_match_binding(self):
        guide = (ROOT / "docs/flows/work_status_date_sync_runbook.md").read_text(encoding="utf-8")
        for token in (SITE, GUID, BINDING["flow"]["replaces"], BINDING["preflight"]["syntheticPrefix"],
                      "dryRun=true", "suspended=true", "syntheticOnly=true", "404", "412", "IF-MATCH"):
            self.assertIn(token, guide)
        self.assertEqual({"ID", "Title", "Source", "WorkStatus", "StartDate", "CompletedOn"},
                         set(BINDING["preflight"]["requiredColumns"]))
        for name in ("StartDate", "CompletedOn"):
            self.assertEqual("DateTime", FIELDS[name]["type"])
        self.assertEqual("Choice", FIELDS["WorkStatus"]["type"])

    def test_no_other_actions_or_connectors(self):
        self.assertEqual({"When_work_changes"}, set(DEFINITION["triggers"]))
        self.assertEqual({"Get_latest", "Check_current_version_and_difference"}, set(ACTIONS))
        self.assertEqual({"Plan", "Effective_date", "Changed_field", "Apply_if_enabled"}, set(STEPS))
        self.assertEqual(["Compose"] * 3, [STEPS[k]["type"] for k in ("Plan", "Effective_date", "Changed_field")])
        self.assertEqual(["If"] * 2, [CHECK["type"], APPLY["type"]])

    def test_all_if_actions_have_boolean_object_expressions(self):
        def conditions(node):
            if isinstance(node, dict):
                if node.get("type") == "If":
                    yield node["expression"]
                for value in node.values():
                    yield from conditions(value)
            elif isinstance(node, list):
                for value in node:
                    yield from conditions(value)

        expressions = list(conditions(ACTIONS))
        self.assertEqual(2, len(expressions))
        for expression in expressions:
            self.assertIsInstance(expression, dict)
            self.assertEqual({"equals"}, set(expression))
            predicate, expected = expression["equals"]
            self.assertTrue(predicate.startswith("@and("))
            self.assertIs(expected, True)

    def test_guid_and_conditional_merge(self):
        self.assertNotIn("getbytitle", json.dumps(FLOW).lower())
        p = WRITE["parameters"]
        self.assertEqual("POST", p["parameters/method"])
        self.assertEqual("MERGE", p["parameters/headers"]["X-HTTP-Method"])
        self.assertEqual({"type": "none"}, WRITE["retryPolicy"])
        latest = row(ID=43)
        self.assertEqual(f"_api/web/lists(guid'{GUID}')/items(43)",
                         evaluate(p["parameters/uri"], row(), latest, PARAMS, {}, NOW))
        self.assertEqual("@body('Get_latest')?['@odata.etag']", p["parameters/headers"]["IF-MATCH"])
        self.assertEqual("@int(string(triggerBody()?['ID']))", ACTIONS["Get_latest"]["inputs"]["parameters"]["id"])

    def test_run_after_and_no_else_writes(self):
        self.assertEqual({"Get_latest": ["Succeeded"]}, CHECK["runAfter"])
        self.assertEqual({}, STEPS["Plan"]["runAfter"])
        for step, prior in [("Effective_date", "Plan"), ("Changed_field", "Effective_date"),
                            ("Apply_if_enabled", "Changed_field")]:
            self.assertEqual({prior: ["Succeeded"]}, STEPS[step]["runAfter"])
        for gate in (CHECK, APPLY):
            self.assertEqual({}, gate["else"]["actions"])
        self.assertEqual(["Merge_one_field"], list(APPLY["actions"]))

    def test_disabled_and_out_of_scope(self):
        work = row(start="2026-04-01")
        self.assertEqual(("dryRun", None), simulate(work))
        for override in (dict(suspended=True), dict(siteUrl=SITE+"-other"), dict(workListId="List1")):
            self.assertEqual(("filtered", None), simulate(work, dryRun=False, **override))
        for extra in ({"Title": "合成"}, {"Source": {"Value": "Opportunity転記(廃棄)"}}, {"ID": -1},
                      {"ID": 0}, {"ID": None}, {"ID": "1)/items(2"}):
            self.assertEqual(("filtered", None), simulate({**work, **extra}, dryRun=False))

    def test_unknown_choices_fail_closed(self):
        for state in ("", None, "完了", "施工中"):
            self.assertEqual(("filtered", None), simulate(row(state, completed="2026-03-31"), dryRun=False))

    def test_stale_or_missing_version(self):
        work = row(start="2026-04-01")
        for extra in ({"ID": 13}, {"@odata.etag": '"8"'}, {"@odata.etag": None}, {"@odata.etag": "*"},
                      {"WorkStatus": {"Value": "大工完了"}}, {"Title": "別の行"}, {"StartDate": None}):
            self.assertEqual(("stale", None), simulate(work, {**work, **extra}, dryRun=False))
        for tag in ("*", "", None):
            self.assertEqual(("stale", None), simulate({**work, "@odata.etag": tag}, dryRun=False))

    def test_each_gate_rechecks_eligibility_independently(self):
        # Simulate a trigger-filter regression. GetItem must still reject a no-op or protected row.
        with patch.dict(TRIGGER, conditions=[]):
            for work in (row("上棟", "2026-01-10"), row("引き渡し", completed="2026-02-10"),
                         row("着工", "2026-02-10"), row(), row(start="2026-02-10", Title="対象外"),
                         row(start="2026-02-10", Source={"Value": "Opportunity転記(廃棄)"})):
                self.assertEqual(("stale", None), simulate(work, dryRun=False))

    def test_suspension_also_prevents_a_write_in_the_action_tree(self):
        with patch.dict(TRIGGER, conditions=[]):
            self.assertIsNone(simulate(row(start="2026-02-10"), suspended=True, dryRun=False)[1])

    def test_date_priority_and_no_retrigger_all_lanes(self):
        self.assertEqual(9, len(LANES))
        for state in LANES:
            for start in (None, "", "2026-02-03"):
                for completed in (None, "", "2026-03-31T15:00:00Z"):
                    with self.subTest(status=state, start=start, completed=completed):
                        work = row(state, start, completed)
                        expected = None
                        if completed and state != "引き渡し":
                            expected = {"WorkStatus": "引き渡し"}
                        elif not completed and state == "引き渡し":
                            expected = {"CompletedOn": "2027-01-01T00:00:00Z"}
                        elif start and state in LANES[:5]:
                            expected = {"WorkStatus": "着工"}
                        self.assertEqual(("merge" if expected else "filtered", expected), simulate(work, dryRun=False))
                        if expected:
                            after = row(expected.get("WorkStatus", state), start, expected.get("CompletedOn", completed))
                            self.assertEqual(("filtered", None), simulate(after, dryRun=False))

    def test_no_reverse_with_manual_drag(self):
        for status in ("着工", "上棟", "大工完了"):
            self.assertEqual(("filtered", None), simulate(row(status, "2026-01-01"), dryRun=False))
        self.assertEqual(("merge", {"CompletedOn": "2027-01-01T00:00:00Z"}),
                         simulate(row("引き渡し", "2026-01-01"), dryRun=False))

    def test_preserve_historical_completion(self):
        self.assertEqual(("filtered", None), simulate(row("引き渡し", completed="1994-05-01"), dryRun=False))

    def test_invalid_date_fails_before_merge(self):
        for work in (row(start="2026-02-29"), row(completed="malformed"), row(start="2026-01-01", completed=" ")):
            with self.assertRaises(ValueError):
                simulate(work, dryRun=False)

    def test_midnight_jst(self):
        jst = timezone(timedelta(hours=9))
        for now in ("2026-03-31T14:59:59Z", "2026-03-31T15:00:00Z", NOW):
            with self.subTest(now=now):
                result, payload = simulate(row("引き渡し"), now=now, dryRun=False)
                self.assertEqual("merge", result)
                stamp = payload["CompletedOn"]
                self.assertRegex(stamp, r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T00:00:00Z$")
                saved = datetime.fromisoformat(stamp).astimezone(jst)
                self.assertEqual(9, saved.hour)
                self.assertEqual(datetime.fromisoformat(now).astimezone(jst).date(), saved.date())

    def test_manual_stages_are_never_write_targets(self):
        self.assertEqual(LANES[1:5] + LANES[6:8], BINDING["preflight"]["manualLanes"])
        for name in BINDING["preflight"]["manualLanes"]:
            self.assertNotIn(name, STEPS["Changed_field"]["inputs"])

    def test_minimal_payload_only(self):
        self.assertEqual("@string(outputs('Changed_field'))", WRITE["parameters"]["parameters/body"])
        self.assertEqual({"WorkStatus", "CompletedOn"}, set(re.findall(
            r"setProperty\(json\('\{\}'\),'(\w+)'", STEPS["Changed_field"]["inputs"])))


if __name__ == "__main__":
    unittest.main()
