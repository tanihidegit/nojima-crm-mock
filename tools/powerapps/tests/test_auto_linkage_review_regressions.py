"""PR379 review regressions: drive the actual JSON after a valid trigger snapshot.

The fake server simulates pages, 404, exact request resources, strong ETags and
case-insensitive SharePoint equality/uniqueness. It is not a tenant E2E test.
"""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools.powerapps import auto_linkage_release as m
from tools.powerapps.tests.auto_linkage_harness import Conflict, ServiceError, Workflow, evaluate
from tools.powerapps.tests.test_auto_linkage_e2e_cases import fixture
from tools.powerapps.tests.test_auto_linkage_flow import walk


class ReviewRegressions(unittest.TestCase):
    def setUp(self):
        self.flows = [json.loads((m.FLOWS / name).read_text(encoding="utf-8")) for name in m.FILES]

    def workflow(self, number, db=None, **kwargs):
        db = fixture() if db is None else db
        table = "Contracts" if number == 7 else "WorkHistory"
        return Workflow(self.flows[number - 7], db, db[table][0], **kwargs)

    def test01_pagination_actual_pages_4999_5000_5001(self):
        for count, expected_writes in ((4999, 1), (5000, 0), (5001, 0)):
            with self.subTest(count=count):
                db = fixture()
                db["AfterService"] = [{"AfterServiceId": f"AS-{i:05d}"} for i in range(1, count + 1)]
                run = self.workflow(8, db, parameters={"dryRun": False}).run()
                self.assertEqual(expected_writes, len(run.writes))
                pages = [size for action, size in run.page_reads if action == "Get_All_AfterServiceIds"]
                self.assertEqual(50, len(pages))
                self.assertEqual(min(count, 5000), sum(pages))
                if not expected_writes:
                    self.assertIn("Summary_STALE_WORK_OR_SCAN_CAP", run.visited)

    def test02_old_pagination_key_is_rejected_by_server(self):
        flow = copy.deepcopy(self.flows[1])
        scan = next(n for n in walk(flow) if isinstance(n, dict) and "paginationPolicy" in n.get("runtimeConfiguration", {}))
        scan["runtimeConfiguration"]["pagination"] = scan["runtimeConfiguration"].pop("paginationPolicy")
        db = fixture()
        run = Workflow(flow, db, db["WorkHistory"][0], {"dryRun": False})
        with self.assertRaisesRegex(ServiceError, "UNSUPPORTED_PAGINATION"):
            run.run()
        self.assertEqual([], run.writes)

    def test03_policy_above_low_profile_limit_is_rejected(self):
        flow = copy.deepcopy(self.flows[1])
        scan = next(n for n in walk(flow) if isinstance(n, dict) and "paginationPolicy" in n.get("runtimeConfiguration", {}))
        scan["runtimeConfiguration"]["paginationPolicy"]["minimumItemCount"] = 100000
        db = fixture()
        with self.assertRaisesRegex(ServiceError, "INVALID_PAGINATION_POLICY"):
            Workflow(flow, db, db["WorkHistory"][0], {"dryRun": False}).run()

    def test04_missing_pages_even_without_next_link_are_detected_by_item_count(self):
        class MissingPages(Workflow):
            def api(self, action):
                result = super().api(action)
                if self.current_action == "Get_All_AfterServiceIds":
                    result["value"] = result["value"][:100]
                    result.pop("@odata.nextLink", None)
                return result
        db = fixture()
        db["AfterService"] = [{"AfterServiceId": f"AS-{i:04d}"} for i in range(101)]
        run = MissingPages(self.flows[1], db, db["WorkHistory"][0], {"dryRun": False}).run()
        self.assertEqual([], run.writes)
        self.assertIn("Summary_STALE_WORK_OR_SCAN_CAP", run.visited)

    def test05_list_changed_during_scan_is_not_allocated(self):
        db = fixture()
        def change(name, run):
            if name == "Get_AfterService_List_After":
                db["__list_modified"] = "2027-01-02T00:00:01Z"
        run = self.workflow(8, db, parameters={"dryRun": False}, hook=change).run()
        self.assertIn("Get_All_AfterServiceIds", run.visited)
        self.assertIn("Summary_STALE_WORK_OR_SCAN_CAP", run.visited)
        self.assertEqual([], run.writes)

    def test06_default_harness_conservatively_evaluates_if_arguments(self):
        with self.assertRaises(ValueError):
            evaluate("@if(true,'ok',int('bad'))", {})
        self.assertEqual("ok", evaluate("@if(true,'ok',int('bad'))", {"if_policy": "lazy"}))

    def test07_candidate_safety_is_independent_of_if_evaluation(self):
        for policy in ("eager", "lazy"):
            for number in (7, 8):
                run = self.workflow(number, parameters={"dryRun": False}, if_policy=policy).run()
                self.assertEqual(1, len(run.writes))

    def test08_post_trigger_contract_drifts_reach_body_skip(self):
        for change in ({"Modified": "2027-01-01T00:00:01Z"}, {"@odata.etag": '"2"'},
                       {m.CONTRACT_CUSTOMER: None}, {"Title": "business title"},
                       {m.CONTRACT_STATUS: {"Value": "取消"}}):
            db = fixture()
            def drift(name, run):
                if name == "Get_Latest_Contract":
                    db["Contracts"][0].update(change)
            run = self.workflow(7, db, parameters={"dryRun": False}, hook=drift).run()
            self.assertIn("Get_Latest_Contract", run.visited)
            self.assertIn("Summary_STALE_CONTRACT", run.visited)
            self.assertEqual([], run.writes)

    def test09_post_trigger_work_drifts_reach_body_skip(self):
        for policy in ("eager", "lazy"):
            for change in ({"Modified": "2027-01-01T00:00:01Z"}, {"@odata.etag": '"2"'},
                           {"CustomerCode": None}, {"Title": "business title"},
                           {"CompletedOn": None}, {"CompletedOn": " "}, {"WorkStatus": {"Value": "着工"}}):
                db = fixture()
                def drift(name, run):
                    if name == "Get_Latest_Work":
                        db["WorkHistory"][0].update(change)
                run = self.workflow(8, db, parameters={"dryRun": False}, hook=drift, if_policy=policy).run()
                self.assertIn("Get_Latest_Work", run.visited)
                self.assertIn("Summary_STALE_OR_INVALID_WORK", run.visited)
                self.assertNotIn("Condition_Completed_Date", run.visited)
                self.assertEqual([], run.writes)

    def test10_trigger_rejections_are_explicitly_distinct_from_body_skips(self):
        for number, table in ((7, "Contracts"), (8, "WorkHistory")):
            db = fixture()
            db[table][0]["Title"] = "ordinary title"
            run = self.workflow(number, db, parameters={"dryRun": False}).run()
            self.assertEqual([], run.visited)
            self.assertEqual([], run.writes)

    def test11_missing_schema_is_real_404_not_fabricated_metadata(self):
        db = fixture()
        del db["__schema"]["HandoverRequestKey"]
        run = self.workflow(8, db, parameters={"dryRun": False})
        with self.assertRaisesRegex(ServiceError, "404 FIELD_NOT_FOUND"):
            run.run()
        self.assertEqual(["Get_HandoverRequestKey_Schema"], run.visited)
        self.assertEqual([], run.writes)

    def test12_same_display_name_wrong_internal_name_is_rejected(self):
        for field in ("HandoverRequestKey", "AfterServiceId"):
            db = fixture()
            db["__schema"][field]["InternalName"] = "ActualDifferentName"
            run = self.workflow(8, db, parameters={"dryRun": False}).run()
            self.assertIn("Summary_UNIQUE_KEYS_NOT_READY", run.visited)
            self.assertNotIn("Get_Latest_Work", run.visited)
            self.assertEqual([], run.writes)

    def test13_item_deleted_after_query_is_404(self):
        db = fixture()
        def remove(name, run):
            if name == "Get_Latest_Opportunity":
                db["Opportunities"].clear()
        run = self.workflow(7, db, parameters={"dryRun": False}, hook=remove)
        with self.assertRaisesRegex(ServiceError, "404 ITEM_NOT_FOUND"):
            run.run()
        self.assertIn("Get_Latest_Opportunity", run.visited)
        self.assertEqual([], run.writes)

    def test14_uri_guid_is_validated_instead_of_assuming_opportunities(self):
        for wrong in (m.LISTS["Properties"], "00000000-0000-0000-0000-000000000000"):
            flow = copy.deepcopy(self.flows[0])
            write = next(n for n in walk(flow) if isinstance(n, dict) and n.get("type") == "OpenApiConnection"
                         and n["inputs"]["host"]["operationId"] == "HttpRequest")
            write["inputs"]["parameters"]["parameters/uri"] = write["inputs"]["parameters"]["parameters/uri"].replace(m.LISTS["Opportunities"], wrong)
            db = fixture()
            run = Workflow(flow, db, db["Contracts"][0], {"dryRun": False})
            with self.assertRaises(ServiceError):
                run.run()
            self.assertEqual([], run.writes)

    def test15_malformed_current_opportunity_etags_are_skipped_in_body(self):
        for value in (None, "", " ", "*", " * ", '""', "1", 'W/"1"', '"1"suffix', '"a"b"', '"a b"', '"a\tb"', '"a\nb"', '"a\x00b"'):
            db = fixture()
            db["Opportunities"][0]["@odata.etag"] = value
            run = self.workflow(7, db, parameters={"dryRun": False}).run()
            self.assertIn("Get_Latest_Opportunity", run.visited)
            self.assertIn("Summary_CANONICAL_LINKS_OR_STATE", run.visited)
            self.assertEqual([], run.writes)

    def test16_trimmed_valid_etag_uses_a_quoted_header(self):
        db = fixture()
        def pad_response(name, run):
            if name == "Condition_Canonical_Links_And_Eligible_Opportunity":
                run.ctx["bodies"]["Get_Latest_Opportunity"]["@odata.etag"] = '  "1"  '
        run = self.workflow(7, db, parameters={"dryRun": False}, hook=pad_response).run()
        self.assertEqual(1, len(run.writes))

    def test17_server_refuses_unquoted_if_match_even_if_flow_is_mutated(self):
        flow = copy.deepcopy(self.flows[0])
        write = next(n for n in walk(flow) if isinstance(n, dict) and n.get("type") == "OpenApiConnection"
                     and n["inputs"]["host"]["operationId"] == "HttpRequest")
        write["inputs"]["parameters"]["parameters/headers"]["IF-MATCH"] = "1"
        db = fixture()
        run = Workflow(flow, db, db["Contracts"][0], {"dryRun": False})
        with self.assertRaisesRegex(ServiceError, "INVALID_IF_MATCH"):
            run.run()
        self.assertEqual([], run.writes)

    def test18_odata_eq_is_case_insensitive_but_canonical_gate_stays_exact(self):
        db = fixture()
        db["Contracts"][0][m.CONTRACT_OPP] = "opp-00001"
        run = self.workflow(7, db, parameters={"dryRun": False}).run()
        self.assertIn("Get_Latest_Opportunity", run.visited)
        self.assertIn("Summary_CANONICAL_LINKS_OR_STATE", run.visited)
        self.assertEqual([], run.writes)

    def test19_unique_keys_are_case_insensitive_under_a_race(self):
        db = fixture()
        def race(name, run):
            if name == "Create_Handover_AfterService":
                db["AfterService"].append({"AfterServiceId": "AS-9000", "HandoverRequestKey": "flow08-handover:w00001"})
        run = self.workflow(8, db, parameters={"dryRun": False}, hook=race)
        with self.assertRaisesRegex(Conflict, "UNIQUE"):
            run.run()
        self.assertEqual([], run.writes)
        self.assertEqual(1, len(db["AfterService"]))

    def test20_leading_space_test_titles_never_enter_business_scope(self):
        for number, table in ((7, "Contracts"), (8, "WorkHistory")):
            db = fixture("business")
            db[table][0]["Title"] = "  [auto-link-test] fixture"
            run = self.workflow(number, db, parameters={"dryRun": False, "dataScope": "business"}).run()
            self.assertEqual([], run.visited)
            self.assertEqual([], run.writes)

    def test21_missing_trigger_etag_is_fail_closed_without_modified_fallback(self):
        for number, table in ((7, "Contracts"), (8, "WorkHistory")):
            db = fixture()
            run = self.workflow(number, db, parameters={"dryRun": False})
            del run.ctx["trigger"]["@odata.etag"]
            run.run()
            self.assertIn("Get_Latest_Contract" if number == 7 else "Get_Latest_Work", run.visited)
            self.assertEqual([], run.writes)

    def test22_synthetic_title_boundary_230_passes_231_skips(self):
        for size, expected in ((230, 1), (231, 0)):
            db = fixture()
            db["WorkHistory"][0]["WorkId"] = "W" * size
            run = self.workflow(8, db, parameters={"dryRun": False}).run()
            self.assertEqual(expected, len(run.writes))
            if expected:
                self.assertEqual(255, len(db["AfterService"][-1]["Title"]))
            else:
                self.assertIn("Summary_STALE_OR_INVALID_WORK", run.visited)

    def test23_title_limit_uses_utf16_length_for_supplementary_characters(self):
        for size, expected in ((115, 1), (116, 0)):
            db = fixture()
            db["WorkHistory"][0]["WorkId"] = "\U0001f600" * size
            run = self.workflow(8, db, parameters={"dryRun": False}).run()
            self.assertEqual(expected, len(run.writes))
            if expected:
                self.assertEqual(255, len(db["AfterService"][-1]["Title"].encode("utf-16-le")) // 2)

    def test24_page_overshoot_above_threshold_is_also_a_stop(self):
        db = fixture()
        db["AfterService"] = [{"AfterServiceId": f"AS-{i:05d}"} for i in range(5001)]
        db["__page_size"] = 2048
        run = self.workflow(8, db, parameters={"dryRun": False}).run()
        self.assertEqual(5001, len(run.ctx["bodies"]["Get_All_AfterServiceIds"]["value"]))
        self.assertEqual([], run.writes)
        self.assertIn("Summary_STALE_WORK_OR_SCAN_CAP", run.visited)

    def test25_next_link_under_threshold_is_not_complete(self):
        class UnexpectedNext(Workflow):
            def api(self, action):
                result = super().api(action)
                if self.current_action == "Get_All_AfterServiceIds":
                    result["@odata.nextLink"] = "https://example.invalid/next"
                return result
        db = fixture()
        run = UnexpectedNext(self.flows[1], db, db["WorkHistory"][0], {"dryRun": False}).run()
        self.assertEqual([], run.writes)
        self.assertIn("Summary_STALE_WORK_OR_SCAN_CAP", run.visited)


if __name__ == "__main__":
    unittest.main()
