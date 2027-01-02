"""Execute the actual Flow07/08 WDL/action graph against an offline synthetic server."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools.powerapps import auto_linkage_release as m
from tools.powerapps.tests.auto_linkage_harness import Conflict, ServiceError, Workflow, evaluate

PHASES = next(f["choices"] for l in json.loads((ROOT / "provisioning/schema/lists.json").read_text(encoding="utf-8"))["lists"]
              if l["internalName"] == "Opportunities" for f in l["fields"] if f["internalName"] == "Phase")


def fixture(scope="synthetic"):
    def row(item_id, **fields):
        return {"ID": item_id, "Modified": "2027-01-01T00:00:00Z", "@odata.etag": '"1"',
                "Title": (m.PREFIX + " " if scope == "synthetic" else "") + "fixture", **fields}
    return {
        "Contracts": [row(1, **{m.CONTRACT_STATUS: {"Value": "契約済"}, m.CONTRACT_CUSTOMER: "C-1", m.CONTRACT_OPP: "OPP-00001", m.CONTRACT_PROPERTY: "P-1"})],
        "Opportunities": [row(2, OpportunityId="OPP-00001", CustomerCode="C-1", PropertyCode="P-1", Property={"Id": 3}, WorkId=None,
                              Phase={"Value": PHASES[-2]}, Outcome={"Value": "進行中"})],
        "Properties": [row(3, PropertyId="P-1", CustomerCode="C-1")],
        "WorkHistory": [row(4, WorkId="W00001", CustomerCode="C-1", PropertyCode="P-1", WorkStatus={"Value": "引き渡し"}, CompletedOn="2026-12-01T00:00:00Z")],
        "AfterService": [],
        "__schema": {key: {"InternalName": key, "EnforceUniqueValues": True, "Indexed": True, "TypeAsString": "Text"}
                     for key in ("HandoverRequestKey", "AfterServiceId")},
    }


class RuntimeCases(unittest.TestCase):
    def setUp(self):
        self.flows = [json.loads((m.FLOWS / name).read_text(encoding="utf-8")) for name in m.FILES]

    def run_flow(self, number, db=None, **kwargs):
        db = fixture() if db is None else db
        table = "Contracts" if number == 7 else "WorkHistory"
        return Workflow(self.flows[number - 7], db, db[table][0], **kwargs).run()

    def test_defaults_never_write(self):
        for number in (7, 8):
            run = self.run_flow(number)
            self.assertEqual([], run.writes)
            self.assertIn("Summary_DRY_RUN_" + str(number).zfill(2), run.visited)
            summary = run.ctx["bodies"]["Summary_DRY_RUN_" + str(number).zfill(2)]
            self.assertEqual((1, 0), (summary["eligibleCount"], summary["writeCount"]))

    def test_synthetic_and_business_success(self):
        for scope in ("synthetic", "business"):
            for number in (7, 8):
                with self.subTest(scope=scope, flow=number):
                    run = self.run_flow(number, fixture(scope), parameters={"dataScope": scope, "dryRun": False})
                    self.assertEqual(1, len(run.writes))
                    if number == 8:
                        created = run.db["AfterService"][0]
                        self.assertEqual("AS-0001", created["AfterServiceId"])
                        self.assertEqual("FLOW08-HANDOVER:W00001", created["HandoverRequestKey"])
                        self.assertEqual("2027-01-01", created["ScheduledOn"])
                        self.assertEqual(scope == "synthetic", created["Title"].startswith(m.PREFIX))

    def test_scope_is_fail_closed_for_unknown_mode_and_mixed_parent_titles(self):
        for number in (7, 8):
            for mode in ("", "unknown", "BUSINESS", None):
                self.assertEqual([], self.run_flow(number, parameters={"dataScope": mode, "dryRun": False}).writes)
            for source, mode in (("business", "synthetic"), ("synthetic", "business")):
                self.assertEqual([], self.run_flow(number, fixture(source), parameters={"dataScope": mode, "dryRun": False}).writes)
            db = fixture()
            db["Properties"][0]["Title"] = "ordinary business property"
            self.assertEqual([], self.run_flow(number, db, parameters={"dryRun": False}).writes)

    def test07_zero_and_duplicate_parents_skip_without_first_error(self):
        for table in ("Opportunities", "Properties"):
            for count in (0, 2):
                db = fixture()
                db[table] = db[table] * count
                self.assertEqual([], self.run_flow(7, db, parameters={"dryRun": False}).writes)

    def test07_missing_contract_codes_and_wrong_status(self):
        for field in (m.CONTRACT_CUSTOMER, m.CONTRACT_OPP, m.CONTRACT_PROPERTY):
            for value in ("", "   ", None):
                db = fixture()
                db["Contracts"][0][field] = value
                self.assertEqual([], self.run_flow(7, db, parameters={"dryRun": False}).writes)
        for status in ("起案中", "取消", "契約済み"):
            db = fixture()
            db["Contracts"][0][m.CONTRACT_STATUS] = {"Value": status}
            self.assertEqual([], self.run_flow(7, db, parameters={"dryRun": False}).writes)

    def test07_canonical_codes_and_lookup_conflicts(self):
        for table, field, value in (("Opportunities", "CustomerCode", "C-2"), ("Opportunities", "PropertyCode", ""),
                                    ("Properties", "CustomerCode", "C-2"), ("Opportunities", "Property", {"Id": 99}),
                                    ("Opportunities", "Property", None)):
            db = fixture()
            db[table][0][field] = value
            self.assertEqual([], self.run_flow(7, db, parameters={"dryRun": False}).writes)

    def test07_protected_outcomes_unknown_phase_and_work_lookups(self):
        for outcome in ("失注", "契約解除", "UNKNOWN", None):
            db = fixture()
            db["Opportunities"][0]["Outcome"] = {"Value": outcome}
            self.assertEqual([], self.run_flow(7, db, parameters={"dryRun": False}).writes)
        for field, value in (("WorkId", {"Id": 4}), ("WorkId#Id", 4), ("WorkIdId", 4), ("WorkId", {"Value": "W00001"})):
            db = fixture()
            db["Opportunities"][0][field] = value
            self.assertEqual([], self.run_flow(7, db, parameters={"dryRun": False}).writes)
        db = fixture()
        db["Opportunities"][0]["Phase"] = {"Value": "UNKNOWN"}
        self.assertEqual([], self.run_flow(7, db, parameters={"dryRun": False}).writes)

    def test07_repeat_is_noop_and_preserves_other_fields(self):
        db = fixture()
        before = copy.deepcopy(db["Opportunities"][0])
        first = self.run_flow(7, db, parameters={"dryRun": False})
        second = self.run_flow(7, db, parameters={"dryRun": False})
        self.assertEqual(1, len(first.writes))
        self.assertEqual([], second.writes)
        for key in before.keys() - {"Phase", "Outcome", "@odata.etag"}:
            self.assertEqual(before[key], db["Opportunities"][0][key])

    def test07_missing_or_wildcard_etag_never_writes(self):
        for value in (None, "", "*"):
            db = fixture()
            db["Opportunities"][0]["@odata.etag"] = value
            self.assertEqual([], self.run_flow(7, db, parameters={"dryRun": False}).writes)

    def test07_race_raises412_without_overwriting_a_cancellation(self):
        db = fixture()
        def race(name, run):
            if name == "Update_Opportunity_To_Won":
                db["Opportunities"][0].update({"@odata.etag": '"2"', "Outcome": {"Value": "契約解除"}})
        run = Workflow(self.flows[0], db, db["Contracts"][0], {"dryRun": False}, race)
        with self.assertRaisesRegex(Conflict, "412"):
            run.run()
        self.assertEqual([], run.writes)
        self.assertEqual("契約解除", db["Opportunities"][0]["Outcome"]["Value"])

    def test07_stale_contract_is_rechecked(self):
        db = fixture()
        def cancel(name, run):
            if name == "Get_Latest_Contract":
                db["Contracts"][0][m.CONTRACT_STATUS] = {"Value": "取消"}
        self.assertEqual([], self.run_flow(7, db, parameters={"dryRun": False}, hook=cancel).writes)

    def test08_repeat_and_legacy_receipt_are_noops(self):
        db = fixture()
        self.assertEqual(1, len(self.run_flow(8, db, parameters={"dryRun": False}).writes))
        self.assertEqual([], self.run_flow(8, db, parameters={"dryRun": False}).writes)
        db = fixture()
        db["AfterService"] = [{"AfterServiceId": "AS-0009", "RelatedWorkCode": "W00001"}]
        self.assertEqual([], self.run_flow(8, db, parameters={"dryRun": False}).writes)

    def test08_schema_uniqueness_is_a_runtime_gate(self):
        for field in ("HandoverRequestKey", "AfterServiceId"):
            for broken in ({"EnforceUniqueValues": False}, {"Indexed": False}, {"TypeAsString": "Note"}):
                db = fixture()
                db["__schema"][field].update(broken)
                self.assertEqual([], self.run_flow(8, db, parameters={"dryRun": False}).writes)

    def test08_blank_work_codes_status_dates_and_future_handover(self):
        for field in ("WorkId", "CustomerCode", "PropertyCode", "CompletedOn"):
            for value in (None, "", " "):
                db = fixture()
                db["WorkHistory"][0][field] = value
                self.assertEqual([], self.run_flow(8, db, parameters={"dryRun": False}).writes)
        for change in ({"WorkStatus": {"Value": "着工"}}, {"CompletedOn": "2027-01-03T00:00:00Z"}):
            db = fixture()
            db["WorkHistory"][0].update(change)
            self.assertEqual([], self.run_flow(8, db, parameters={"dryRun": False}).writes)

    def test08_missing_duplicate_and_wrong_customer_property(self):
        for count in (0, 2):
            db = fixture()
            db["Properties"] *= count
            self.assertEqual([], self.run_flow(8, db, parameters={"dryRun": False}).writes)
        db = fixture()
        db["Properties"][0]["CustomerCode"] = "C-OTHER"
        self.assertEqual([], self.run_flow(8, db, parameters={"dryRun": False}).writes)

    def test08_key_closes_read_create_race_even_with_different_as_ids(self):
        db = fixture()
        def race(name, run):
            if name == "Create_Handover_AfterService":
                db["AfterService"].append({"AfterServiceId": "AS-9000", "HandoverRequestKey": "FLOW08-HANDOVER:W00001", "RelatedWorkCode": "W00001"})
        run = Workflow(self.flows[1], db, db["WorkHistory"][0], {"dryRun": False}, race)
        with self.assertRaisesRegex(Conflict, "UNIQUE"):
            run.run()
        self.assertEqual(1, len(db["AfterService"]))
        self.assertEqual([], run.writes)

    def test08_as_id_collision_halts_without_retry(self):
        db = fixture()
        def race(name, run):
            if name == "Create_Handover_AfterService":
                db["AfterService"].append({"AfterServiceId": "AS-0001", "RelatedWorkCode": "W-OTHER"})
        with self.assertRaisesRegex(Conflict, "UNIQUE"):
            self.run_flow(8, db, parameters={"dryRun": False}, hook=race)
        self.assertEqual(1, len(db["AfterService"]))

    def test08_stale_work_before_create_skips(self):
        db = fixture()
        def race(name, run):
            if name == "Get_Work_Before_Create":
                db["WorkHistory"][0]["@odata.etag"] = '"2"'
                db["WorkHistory"][0]["WorkStatus"] = {"Value": "着工"}
        self.assertEqual([], self.run_flow(8, db, parameters={"dryRun": False}, hook=race).writes)

    def test08_short_malformed_numeric_ids_and_month_end(self):
        db = fixture()
        db["AfterService"] = [{"AfterServiceId": x} for x in (None, "", "A", "AS-", "AS-X", "AS-999999999999999999999999", "AS-0012")]
        db["WorkHistory"][0]["CompletedOn"] = "2026-01-31T00:00:00Z"
        run = self.run_flow(8, db, parameters={"dryRun": False})
        self.assertEqual("AS-0013", run.db["AfterService"][-1]["AfterServiceId"])
        self.assertEqual("2026-02-28", run.db["AfterService"][-1]["ScheduledOn"])

    def test08_apostrophes_are_escaped_in_actual_query_filters(self):
        db = fixture()
        db["WorkHistory"][0]["WorkId"] = "W'01"
        db["AfterService"] = [{"AfterServiceId": "AS-0001", "RelatedWorkCode": "W'01"}]
        self.assertEqual([], self.run_flow(8, db, parameters={"dryRun": False}).writes)

    def test08_cap_and_int_overflow_refuse_create(self):
        db = fixture()
        db["AfterService"] = [{"AfterServiceId": "AS-9223372036854775807"}]
        self.assertEqual([], self.run_flow(8, db, parameters={"dryRun": False}).writes)
        db = fixture()
        db["AfterService"] = [{"AfterServiceId": f"AS-{i:04d}"} for i in range(5001)]
        self.assertEqual([], self.run_flow(8, db, parameters={"dryRun": False}).writes)

    def test08_lost_create_response_does_not_create_twice_on_replay(self):
        class LostResponse(Workflow):
            def api(self, action):
                result = super().api(action)
                if action["inputs"]["host"]["operationId"] == "PostItem":
                    raise TimeoutError("RESPONSE_LOST_AFTER_SERVER_COMMIT")
                return result
        db = fixture()
        run = LostResponse(self.flows[1], db, db["WorkHistory"][0], {"dryRun": False})
        with self.assertRaises(TimeoutError):
            run.run()
        self.assertEqual(1, len(db["AfterService"]))
        self.assertEqual([], self.run_flow(8, db, parameters={"dryRun": False}).writes)

    def test08_jst_date_boundary_and_leap_month_end(self):
        for completion, expected in (("2024-01-31T00:00:00Z", "2024-02-29"),
                                      ("2026-01-30T15:00:00Z", "2026-02-28")):
            db = fixture()
            db["WorkHistory"][0]["CompletedOn"] = completion
            self.run_flow(8, db, parameters={"dryRun": False})
            self.assertEqual(expected, db["AfterService"][-1]["ScheduledOn"])

    def test08_request_key_length_fails_closed(self):
        db = fixture()
        db["WorkHistory"][0]["WorkId"] = "W" * 231
        self.assertEqual([], self.run_flow(8, db, parameters={"dryRun": False}).writes)


if __name__ == "__main__":
    unittest.main()
