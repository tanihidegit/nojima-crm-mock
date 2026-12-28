"""Tests for tools/schema_diff (offline; sockets blocked). Fixtures are generated from the committed schema, so a
'clean' snapshot is exactly what the real lists should look like, and every discrepancy class is a mutation of it.

Run: python -I tools/schema_diff/tests/test_schema_diff.py
"""
import ast
import contextlib
import copy
import importlib.util
import io
import json
import shutil
import socket
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(PKG))
import schema_diff as sd  # noqa: E402

SCHEMA = sd.DEFAULT_SCHEMA
SENTINEL = "RAW-SENTINEL-5e1c"
SITE = "https://example.sharepoint.com/sites/test"
_real_socket = socket.socket


def setUpModule():
    def blocked(*a, **k):
        raise AssertionError("network access attempted in an offline test")
    socket.socket = blocked


def tearDownModule():
    socket.socket = _real_socket


# ---------------------------------------------------------------- model of the ACTUAL lists + renderers
def model():
    """The actual lists as they should be (taken from the committed schema)."""
    data = json.loads(SCHEMA.read_text(encoding="utf-8"))
    out = []
    for i, l in enumerate(data["lists"]):
        cols = []
        for f in l["fields"]:
            cols.append({"internal": f["internalName"], "display": f["displayName"], "type": f["type"], "required": f["required"],
                         "indexed": f["indexed"], "unique": f["unique"], "choices": list(f["choices"]) if f["type"] in ("Choice", "MultiChoice") else None,
                         "default": f.get("default"), "lookup_list": f.get("lookupList"), "lookup_field": f.get("lookupField"),
                         "formula": f.get("formula"), "output_type": f.get("outputType"), "field_ref": f.get("fieldRef"), "hidden": False})
        out.append({"name": l["internalName"], "id": "0000000%d-aaaa-4aaa-8aaa-aaaaaaaaaaaa" % (i + 1), "columns": cols})
    return out


def find(m, lst, col):
    return next(c for l in m if l["name"] == lst for c in l["columns"] if c["internal"] == col)


def listof(m, lst):
    return next(l for l in m if l["name"] == lst)


def render_simple(m, drop_keys=()):
    lists = []
    for l in m:
        cols = []
        for c in l["columns"]:
            d = {"internalName": c["internal"], "displayName": c["display"], "type": c["type"], "required": c["required"],
                 "indexed": c["indexed"], "unique": c["unique"], "choices": c["choices"], "default": c["default"],
                 "lookupList": c["lookup_list"], "lookupField": c["lookup_field"], "formula": c.get("formula"),
                 "outputType": c.get("output_type"), "fieldRef": c.get("field_ref"), "hidden": c["hidden"]}
            for k in drop_keys:
                d.pop(k, None)
            cols.append(d)
        lists.append({"internalName": l["name"], "columns": cols})
    return {"format": "simple", "lists": lists}


def render_graph(m, drop_keys=()):
    ids = {l["name"]: l["id"] for l in m}
    value = [{"id": "ffffffff-0000-0000-0000-00000000000%d" % 1, "name": "Title", "columns": []}][:0]
    for l in m:
        cols = [{"name": "Title", "displayName": "Title", "required": True, "hidden": False, "readOnly": False, "text": {}},
                {"name": "ID", "displayName": "ID", "readOnly": True, "number": {}},
                {"name": "ContentType", "displayName": "Content Type", "readOnly": True, "text": {}},
                {"name": "_UIVersionString", "displayName": "Version", "hidden": True, "text": {}}]
        for c in l["columns"]:
            d = {"name": c["internal"], "displayName": c["display"], "required": c["required"], "indexed": c["indexed"],
                 "enforceUniqueValues": c["unique"], "hidden": c["hidden"], "readOnly": False}
            t = c["type"]
            if t == "Choice":
                d["choice"] = {"choices": list(c["choices"] or []), "allowTextEntry": False}
            elif t == "MultiChoice":
                d["choice"] = {"choices": list(c["choices"] or []), "allowTextEntry": False, "displayAs": "checkBoxes"}
            elif t == "Lookup":
                d["lookup"] = {"columnName": c["lookup_field"], "listId": ids.get(c["lookup_list"], "99999999-0000-0000-0000-000000000000")}
            elif t == "Note":
                d["text"] = {"allowMultipleLines": True}
            elif t == "Text":
                d["text"] = {"maxLength": 255}
            elif t == "DateTime":
                d["dateTime"] = {"format": "dateOnly"}
            elif t == "Number":
                d["number"] = {}
            elif t == "Currency":
                d["currency"] = {"locale": "ja-JP"}
            elif t == "Boolean":
                d["boolean"] = {}
            elif t == "Calculated":
                d["calculated"] = {"formula": c.get("formula"), "outputType": c.get("output_type"), "fieldRef": c.get("field_ref")}
            elif t == "User":
                d["personOrGroup"] = {}
            elif t.startswith("Other:"):
                d[t[6:]] = {}
            if c["default"] is not None:
                d["defaultValue"] = {"value": c["default"]}
            for k in drop_keys:
                d.pop(k, None)
            cols.append(d)
        value.append({"id": l["id"], "name": l["name"], "displayName": "表示名", "webUrl": SITE + "/Lists/" + l["name"], "columns": cols,
                      "list": {"template": "genericList"}})
    return {"@odata.context": "x", "value": value}


def render_rest(m, drop_keys=()):
    ids = {l["name"]: l["id"] for l in m}
    lists = []
    for l in m:
        fields = [{"InternalName": "Title", "Title": "Title", "TypeAsString": "Text", "Required": True, "Hidden": False},
                  {"InternalName": "ID", "Title": "ID", "TypeAsString": "Counter", "ReadOnlyField": True},
                  {"InternalName": "Edit", "Title": "Edit", "TypeAsString": "Computed", "Hidden": False}]
        for c in l["columns"]:
            d = {"InternalName": c["internal"], "Title": c["display"], "TypeAsString": c["type"], "Required": c["required"],
                 "Indexed": c["indexed"], "EnforceUniqueValues": c["unique"], "Hidden": c["hidden"],
                 "DefaultValue": c["default"] or "", "Choices": c["choices"], "LookupField": c["lookup_field"] or "",
                 "LookupList": ("{%s}" % ids.get(c["lookup_list"], "99999999-0000-0000-0000-000000000000")) if c["lookup_list"] else "",
                 "Formula": c.get("formula"), "OutputType": c.get("output_type"), "FieldRefs": c.get("field_ref")}
            for k in drop_keys:
                d.pop(k, None)
            fields.append(d)
        lists.append({"internalName": l["name"], "id": "{%s}" % l["id"], "fields": {"value": fields}})
    return {"format": "sharepoint-rest", "lists": lists}


RENDERERS = {"simple": render_simple, "graph": render_graph, "sharepoint-rest": render_rest}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def write(self, obj, name="snap.json"):
        p = self.tmp / name
        p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        return p

    def run_tool(self, snap_path, *extra, module=sd):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = module.main(["--snapshot", str(snap_path), *extra])
        return code, out.getvalue()

    def codes(self, m, fmt="simple", allow_unknown=False, **render_kw):
        snap = self.write(RENDERERS[fmt](m, **render_kw))
        report = self.tmp / "rep.json"
        extra = ["--json-report", str(report)] + (["--allow-unknown"] if allow_unknown else [])
        code, out = self.run_tool(snap, *extra)
        diffs = json.loads(report.read_text(encoding="utf-8"))["differences"] if report.exists() else []
        return code, {(d["code"], d["list"], d["column"]) for d in diffs}, out

    def has(self, found, code, lst=None, col=None):
        return any(c == code and (lst is None or l == lst) and (col is None or cc == col) for c, l, cc in found)


# ====================================================================== clean match, all formats
class CleanMatchTests(Base):
    def test_a_clean_snapshot_matches_in_every_format(self):
        for fmt in RENDERERS:
            with self.subTest(fmt=fmt):
                code, found, out = self.codes(model(), fmt)
                self.assertEqual(0, code, (found, out))
                self.assertEqual(set(), {f for f in found if f[0] not in ("COLUMN_EXTRA",)}, "no differences")
                self.assertIn("RESULT: MATCH", out)

    def test_system_and_hidden_columns_are_not_reported_as_extra(self):
        for fmt in ("graph", "sharepoint-rest"):
            code, found, _ = self.codes(model(), fmt)
            self.assertFalse([f for f in found if f[0] == "COLUMN_EXTRA"], fmt)

    def test_the_committed_schema_has_the_expected_shape(self):
        m = model()
        self.assertEqual(["CustomersV1", "Properties", "WorkHistory", "ActivityLogs", "Opportunities", "AfterService", "Vendors", "SubcontractAssignments", "Payments", "MonthlyPaymentsSnapshot", "MonthlyPaymentsSnapshotLine", "CustomerImportLedger", "PropertyEquipment", "PropertyInspection", "Contracts", "OpportunityCategoryMaster", "InternalStaffMaster", "PetInfo"], [l["name"] for l in m])
        self.assertEqual(329, sum(len(l["columns"]) for l in m))  # latest main plus additive high schema extensions
        self.assertEqual(("Calculated", False, False), (find(m, "WorkHistory", "CompletionFiscalYear")["type"],
                                                    find(m, "WorkHistory", "CompletionFiscalYear")["required"],
                                                    find(m, "WorkHistory", "CompletionFiscalYear")["indexed"]))
        completion = find(m, "WorkHistory", "CompletionFiscalYear")
        self.assertEqual(('=IF(完成引渡日="","",YEAR(完成引渡日)-IF(MONTH(完成引渡日)<4,1,0))', "Number", ["CompletedOn"]),
                         (completion["formula"], completion["output_type"], completion["field_ref"]))
        payments = listof(m, "Payments")
        self.assertEqual(("Lookup", False, True, "Opportunities", "OpportunityId"),
                         (find(m, "Payments", "Opportunity")["type"], find(m, "Payments", "Opportunity")["required"],
                          find(m, "Payments", "Opportunity")["indexed"], find(m, "Payments", "Opportunity")["lookup_list"],
                          find(m, "Payments", "Opportunity")["lookup_field"]))
        self.assertEqual(("Text", False, True), (find(m, "Payments", "OpportunityCode")["type"],
                                                   find(m, "Payments", "OpportunityCode")["required"],
                                                   find(m, "Payments", "OpportunityCode")["indexed"]))
        self.assertFalse(find(m, "Payments", "Amount")["required"])
        self.assertEqual(["Opportunity自動", "手動", "過去取込"], find(m, "Payments", "Source")["choices"])

    def test_completion_fiscal_year_missing_is_detected(self):
        m = model()
        listof(m, "WorkHistory")["columns"].remove(find(m, "WorkHistory", "CompletionFiscalYear"))
        code, found, _ = self.codes(m)
        self.assertEqual(1, code)
        self.assertTrue(self.has(found, "COLUMN_MISSING"))

    def test_calculated_definition_drift_is_detected_and_add_plan_preserves_it(self):
        m = model()
        completion = find(m, "WorkHistory", "CompletionFiscalYear")
        completion["formula"] = "=1"
        completion["output_type"] = "Text"
        completion["field_ref"] = ["WorkId"]
        code, found, _ = self.codes(m)
        self.assertEqual(1, code)
        self.assertTrue(self.has(found, "CALCULATED_FORMULA_MISMATCH", "WorkHistory", "CompletionFiscalYear"))
        self.assertTrue(self.has(found, "CALCULATED_OUTPUT_TYPE_MISMATCH", "WorkHistory", "CompletionFiscalYear"))
        self.assertTrue(self.has(found, "CALCULATED_FIELD_REF_MISMATCH", "WorkHistory", "CompletionFiscalYear"))
        m = model()
        listof(m, "WorkHistory")["columns"].remove(find(m, "WorkHistory", "CompletionFiscalYear"))
        plan_path = self.tmp / "fix_calculated.json"
        code, _ = self.run_tool(self.write(render_simple(m)), "--fix-plan", str(plan_path))
        self.assertEqual(1, code)
        spec = json.loads(plan_path.read_text(encoding="utf-8"))["actions"][0]["detail"]["spec"]
        self.assertEqual(('=IF(完成引渡日="","",YEAR(完成引渡日)-IF(MONTH(完成引渡日)<4,1,0))', "Number", ["CompletedOn"]),
                         (spec["formula"], spec["outputType"], spec["fieldRef"]))

    def test_pre_concierge_role_snapshot_gets_additive_add_choices_fix_plan(self):
        for fmt in RENDERERS:
            with self.subTest(fmt=fmt):
                m = model()
                roles = find(m, "InternalStaffMaster", "Roles")
                self.assertEqual("MultiChoice", roles["type"])
                self.assertIn("コンシェルジュ担当", roles["choices"])
                roles["choices"].remove("コンシェルジュ担当")
                plan_path = self.tmp / f"fix_roles_{fmt}.json"
                code, _ = self.run_tool(self.write(RENDERERS[fmt](m), f"snap_{fmt}.json"), "--fix-plan", str(plan_path))
                self.assertEqual(1, code)
                plan = json.loads(plan_path.read_text(encoding="utf-8"))
                self.assertEqual([("add_choices", "InternalStaffMaster", "Roles")],
                                 [(a["action"], a["list"], a["column"]) for a in plan["actions"]])
                self.assertEqual(["コンシェルジュ担当"], plan["actions"][0]["detail"]["values"])
                self.assertFalse(plan["destructive"] or any(a["destructive"] for a in plan["actions"]))
                self.assertEqual([], plan["manual"])

    def test_pre_built_age_band_snapshot_gets_additive_only_fix_plan(self):
        m = model()
        listof(m, "Properties")["columns"].remove(find(m, "Properties", "BuiltAgeBand"))
        plan_path = self.tmp / "fix_age_band.json"
        code, _ = self.run_tool(self.write(render_simple(m)), "--fix-plan", str(plan_path))
        self.assertEqual(1, code)
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        self.assertEqual([("add_column", "Properties", "BuiltAgeBand")],
                         [(a["action"], a["list"], a["column"]) for a in plan["actions"]])
        spec = plan["actions"][0]["detail"]["spec"]
        self.assertEqual(("Choice", False, True, False, ["1ヶ月点検", "1年点検", "2年点検", "10年点検", "20年点検", "20年以上", "未実施", "要望なし"]),
                         (spec["type"], spec["required"], spec["indexed"], spec["unique"], spec["choices"]))
        self.assertFalse(plan["destructive"] or any(a["destructive"] for a in plan["actions"]))
        self.assertEqual([], plan["manual"])

    def test_pre_salesforce_traceability_snapshot_gets_additive_only_fix_plan(self):
        added = {
            ("CustomersV1", "SalesforceId"), ("CustomersV1", "Email"),
            ("CustomerImportLedger", "SourceSystem"), ("CustomerImportLedger", "SourceDigest"),
            ("CustomerImportLedger", "TotalCount"), ("CustomerImportLedger", "CreatedCount"),
            ("CustomerImportLedger", "UpdatedCount"), ("CustomerImportLedger", "SkippedCount"),
            ("CustomerImportLedger", "DuplicateHeldCount"), ("CustomerImportLedger", "ErrorCount"),
            ("CustomerImportLedger", "RunResult"), ("CustomerImportLedger", "RunExecutedAt"),
            ("CustomerImportLedger", "ErrorSummary"),
        }
        m = model()
        for l in m:
            l["columns"] = [c for c in l["columns"] if (l["name"], c["internal"]) not in added]
        plan_path = self.tmp / "fix_sf_traceability.json"
        code, _ = self.run_tool(self.write(render_simple(m)), "--fix-plan", str(plan_path))
        self.assertEqual(1, code)
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        self.assertEqual(added, {(a["list"], a["column"]) for a in plan["actions"]})
        self.assertEqual({"add_column"}, {a["action"] for a in plan["actions"]})
        self.assertFalse(plan["destructive"] or any(a["destructive"] for a in plan["actions"]))
        self.assertEqual([], plan["manual"])
        sf_spec = next(a["detail"]["spec"] for a in plan["actions"] if a["list"] == "CustomersV1" and a["column"] == "SalesforceId")
        self.assertEqual(("Text", False, True, False), (sf_spec["type"], sf_spec["required"], sf_spec["indexed"], sf_spec["unique"]))

    def test_pre_dogrun_pet_snapshot_gets_additive_only_fix_plan(self):
        m = model()
        listof(m, "CustomersV1")["columns"].remove(find(m, "CustomersV1", "BusinessDivision"))
        pet_cols = {c["internal"] for c in listof(m, "PetInfo")["columns"]}
        self.assertEqual(13, len(pet_cols))
        m.remove(listof(m, "PetInfo"))
        plan_path = self.tmp / "fix_dogrun_pet.json"
        code, _ = self.run_tool(self.write(render_simple(m)), "--fix-plan", str(plan_path))
        self.assertEqual(1, code)
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        self.assertEqual({"create_list", "add_column"}, {a["action"] for a in plan["actions"]})
        self.assertEqual(1, sum(a["action"] == "create_list" and a["list"] == "PetInfo" for a in plan["actions"]))
        self.assertIn(("CustomersV1", "BusinessDivision"), {(a["list"], a["column"]) for a in plan["actions"] if a["action"] == "add_column"})
        self.assertEqual(pet_cols, {a["column"] for a in plan["actions"] if a["action"] == "add_column" and a["list"] == "PetInfo"})
        self.assertFalse(plan["destructive"] or any(a["destructive"] for a in plan["actions"]))
        self.assertEqual([], plan["manual"])

    def test_pre_run_id_snapshot_gets_an_additive_only_fix_plan(self):
        # live Lists made before the RunId / SalesRecordedOn columns (PO decisions 2026-11-22): add only, never delete/recreate
        added = {("CustomersV1", "RunId"), ("Properties", "RunId"), ("WorkHistory", "RunId"), ("WorkHistory", "SalesRecordedOn")}
        m = model()
        for l in m:
            l["columns"] = [c for c in l["columns"] if (l["name"], c["internal"]) not in added]
        plan_path = self.tmp / "fix.json"
        code, _ = self.run_tool(self.write(render_simple(m)), "--fix-plan", str(plan_path))
        self.assertEqual(1, code)
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        self.assertEqual(added, {(a["list"], a["column"]) for a in plan["actions"]})
        self.assertEqual({"add_column"}, {a["action"] for a in plan["actions"]})
        self.assertFalse(plan["destructive"] or any(a["destructive"] for a in plan["actions"]))
        self.assertEqual([], plan["manual"])

    def test_pre_salesforce_retire_snapshot_gets_an_add_column_only_fix_plan(self):
        # Issue #95 phase 1: live Lists made before the 9 optional columns (OpportunityPhase ... LastContactNote)
        added = {("WorkHistory", c) for c in ("OpportunityPhase", "OpportunityExpectedCloseOn", "ContractStatus", "ContractSignedOn",
                                              "PlannerName", "DesignerName", "AfterServiceStatus", "AfterCompletedOn")}
        added.add(("CustomersV1", "LastContactNote"))
        m = model()
        for l in m:
            l["columns"] = [c for c in l["columns"] if (l["name"], c["internal"]) not in added]
        plan_path = self.tmp / "fix.json"
        code, _ = self.run_tool(self.write(render_simple(m)), "--fix-plan", str(plan_path))
        self.assertEqual(1, code)
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        self.assertEqual(added, {(a["list"], a["column"]) for a in plan["actions"]})
        self.assertEqual({"add_column"}, {a["action"] for a in plan["actions"]})
        self.assertFalse(plan["destructive"] or any(a["destructive"] for a in plan["actions"]))
        self.assertEqual([], plan["manual"])

    def test_pre_activity_logs_snapshot_gets_an_add_list_and_add_column_only_fix_plan(self):
        # Issue #95 Sprint 1 + Power Automate Flow sync: create ActivityLogs with its 11 columns (+ErrorCode), touch nothing else
        cols = {c["internal"] for c in listof(model(), "ActivityLogs")["columns"]}
        self.assertEqual(11, len(cols))
        for fmt in RENDERERS:
            with self.subTest(fmt=fmt):
                m = model()
                m.remove(listof(m, "ActivityLogs"))
                plan_path = self.tmp / ("fix_%s.json" % fmt)
                code, out = self.run_tool(self.write(RENDERERS[fmt](m)), "--fix-plan", str(plan_path))
                self.assertEqual(1, code, out)
                self.assertIn("LIST_MISSING", out)
                plan = json.loads(plan_path.read_text(encoding="utf-8"))
                self.assertEqual({"create_list", "add_column"}, {a["action"] for a in plan["actions"]})
                self.assertEqual(1, sum(a["action"] == "create_list" for a in plan["actions"]))
                self.assertEqual({"ActivityLogs"}, {a["list"] for a in plan["actions"]})
                self.assertEqual(cols, {a["column"] for a in plan["actions"] if a["action"] == "add_column"})
                self.assertFalse(plan["destructive"] or any(a["destructive"] for a in plan["actions"]))
                self.assertEqual([], plan["manual"])
                self.assertFalse([a for a in plan["actions"] if any(w in a["action"] for w in sd.FORBIDDEN_ACTION_WORDS)])

    def test_pre_opportunities_snapshot_gets_create_list_plus_23_add_column_fix_plan(self):
        # same two-step contract as ActivityLogs: a LIST_MISSING list is create_list (x1) followed by one add_column per column
        cols = {c["internal"] for c in listof(model(), "Opportunities")["columns"]}
        self.assertEqual(70, len(cols))
        m = model()
        m.remove(listof(m, "Opportunities"))
        plan_path = self.tmp / "fix_opp.json"
        code, out = self.run_tool(self.write(render_simple(m)), "--fix-plan", str(plan_path))
        self.assertEqual(1, code, out)
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        self.assertEqual(1, sum(a["action"] == "create_list" for a in plan["actions"]))
        self.assertEqual(cols, {a["column"] for a in plan["actions"] if a["action"] == "add_column"})
        self.assertEqual({"Opportunities"}, {a["list"] for a in plan["actions"]})
        self.assertEqual(71, len(plan["actions"]))
        self.assertFalse(plan["destructive"] or any(a["destructive"] for a in plan["actions"]))
        spec = {a["column"]: a["detail"]["spec"] for a in plan["actions"] if a["action"] == "add_column"}
        self.assertEqual("1.資料請求/問い合わせ", spec["Phase"]["default"])
        self.assertEqual("7.契約", spec["Phase"]["choices"][-1])
        self.assertEqual(["進行中", "成約", "失注", "契約解除"], spec["Outcome"]["choices"])
        self.assertEqual("進行中", spec["Outcome"]["default"])
        self.assertEqual(["融資不可", "競合", "家族の反対", "計画中止", "連絡不通", "その他"], spec["LostReason"]["choices"])
        self.assertEqual(["Close", "A", "B", "C"], spec["YomiRank"]["choices"])
        self.assertEqual(["すぐにでも", "半年以内", "1年以内", "2,3年以内", "未定"], spec["DesiredTiming"]["choices"])
        self.assertEqual(["新築工事", "リフォーム工事(100万円以上)", "小口工事(100万円未満)", "増改築工事", "大規模リノベーション"], spec["WorkCategory"]["choices"])
        self.assertEqual("Choice", spec["DecisionMaker"]["type"])
        self.assertEqual(("Text", True, True), (spec["CustomerCode"]["type"], spec["CustomerCode"]["required"], spec["CustomerCode"]["indexed"]))
        self.assertEqual(("CustomersV1", "CustomerId"), (spec["CustomerId"]["lookupList"], spec["CustomerId"]["lookupField"]))
        self.assertIn("イエタッグ", spec["LeadSource"]["choices"])
        self.assertEqual(("Text", False, False, False),
                         (spec["WorkCreationLock"]["type"], spec["WorkCreationLock"]["required"],
                          spec["WorkCreationLock"]["indexed"], spec["WorkCreationLock"]["unique"]))
        self.assertEqual(("Number", False, False, False),
                         (spec["LockToken"]["type"], spec["LockToken"]["required"],
                          spec["LockToken"]["indexed"], spec["LockToken"]["unique"]))

    def test_pre_opp_to_work_flow_sync_snapshot_gets_additive_only_fix_plan(self):
        # Pre-PR snapshot (missing WorkCreationLock/LockToken, ErrorCode, Source abandoned choice, ActivityType PropertyIssue)
        m = model()
        listof(m, "Opportunities")["columns"] = [
            c for c in listof(m, "Opportunities")["columns"] if c["internal"] not in ("WorkCreationLock", "LockToken")
        ]
        listof(m, "ActivityLogs")["columns"] = [
            c for c in listof(m, "ActivityLogs")["columns"] if c["internal"] != "ErrorCode"
        ]
        find(m, "WorkHistory", "Source")["choices"].remove("Opportunity転記(廃棄)")
        find(m, "ActivityLogs", "ActivityType")["choices"].remove("PropertyIssue")
        plan_path = self.tmp / "fix_opp2work.json"
        code, out = self.run_tool(self.write(render_simple(m)), "--fix-plan", str(plan_path))
        self.assertEqual(1, code, out)
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        self.assertEqual(
            {
                ("add_column", "Opportunities", "WorkCreationLock"),
                ("add_column", "Opportunities", "LockToken"),
                ("add_column", "ActivityLogs", "ErrorCode"),
                ("add_choices", "WorkHistory", "Source"),
                ("add_choices", "ActivityLogs", "ActivityType"),
            },
            {(a["action"], a["list"], a["column"]) for a in plan["actions"]},
        )
        self.assertFalse(plan["destructive"] or any(a["destructive"] for a in plan["actions"]))
        self.assertEqual([], plan["manual"])
        self.assertFalse([a for a in plan["actions"] if any(w in a["action"] for w in sd.FORBIDDEN_ACTION_WORDS)])

    def test_pre_payments_snapshot_differs_only_by_the_missing_payments_list(self):
        cols = {c["internal"] for c in listof(model(), "Payments")["columns"]}
        self.assertEqual(20, len(cols))
        for fmt in RENDERERS:
            with self.subTest(fmt=fmt):
                m = model()
                m.remove(listof(m, "Payments"))
                code, found, out = self.codes(m, fmt)
                self.assertEqual(1, code, out)
                self.assertEqual({("LIST_MISSING", "Payments", None)}, found)   # Payments addition only; nothing else drifts
                plan_path = self.tmp / ("fix_pay_%s.json" % fmt)
                self.run_tool(self.write(RENDERERS[fmt](m)), "--fix-plan", str(plan_path))
                plan = json.loads(plan_path.read_text(encoding="utf-8"))
                self.assertEqual(1, sum(a["action"] == "create_list" for a in plan["actions"]))
                self.assertEqual(cols, {a["column"] for a in plan["actions"] if a["action"] == "add_column"})
                self.assertEqual({"Payments"}, {a["list"] for a in plan["actions"]})
                self.assertEqual(21, len(plan["actions"]))
                self.assertFalse(plan["destructive"] or any(a["destructive"] for a in plan["actions"]))
                self.assertEqual([], plan["manual"])
                spec = {a["column"]: a["detail"]["spec"] for a in plan["actions"] if a["action"] == "add_column"}
                self.assertEqual(("WorkHistory", "WorkId", True), (spec["WorkId"]["lookupList"], spec["WorkId"]["lookupField"], spec["WorkId"]["required"]))
                self.assertEqual(("CustomersV1", "CustomerId", True), (spec["CustomerId"]["lookupList"], spec["CustomerId"]["lookupField"], spec["CustomerId"]["required"]))
                self.assertEqual(["請求前", "請求中", "入金済", "一部入金", "未入金", "取消"], spec["PaymentStatus"]["choices"])
                self.assertEqual("請求前", spec["PaymentStatus"]["default"])
                self.assertEqual("Currency", spec["Amount"]["type"])
                self.assertFalse(spec["Amount"]["required"])
                self.assertIn("Opportunity", spec)
                self.assertIn("OpportunityCode", spec)
                self.assertIn("Source", spec)
                self.assertIn("GenerationId", spec)

    def test_pre_after_service_snapshot_gets_create_list_plus_21_add_column_fix_plan(self):
        cols = {c["internal"] for c in listof(model(), "AfterService")["columns"]}
        self.assertEqual(21, len(cols))
        for fmt in RENDERERS:
            with self.subTest(fmt=fmt):
                m = model()
                m.remove(listof(m, "AfterService"))
                plan_path = self.tmp / ("fix_as_%s.json" % fmt)
                code, out = self.run_tool(self.write(RENDERERS[fmt](m)), "--fix-plan", str(plan_path))
                self.assertEqual(1, code, out)
                self.assertIn("LIST_MISSING", out)
                plan = json.loads(plan_path.read_text(encoding="utf-8"))
                self.assertEqual(1, sum(a["action"] == "create_list" for a in plan["actions"]))
                self.assertEqual(cols, {a["column"] for a in plan["actions"] if a["action"] == "add_column"})
                self.assertEqual({"AfterService"}, {a["list"] for a in plan["actions"]})
                self.assertEqual(22, len(plan["actions"]))
                self.assertFalse(plan["destructive"] or any(a["destructive"] for a in plan["actions"]))
                self.assertEqual([], plan["manual"])
                spec = {a["column"]: a["detail"]["spec"] for a in plan["actions"] if a["action"] == "add_column"}
                self.assertEqual(("Text", True, True, True),
                                 (spec["AfterServiceId"]["type"], spec["AfterServiceId"]["required"],
                                  spec["AfterServiceId"]["indexed"], spec["AfterServiceId"]["unique"]))
                self.assertEqual(("CustomersV1", "CustomerId", False, False),
                                 (spec["Customer"]["lookupList"], spec["Customer"]["lookupField"],
                                  spec["Customer"]["required"], spec["Customer"]["indexed"]))
                self.assertEqual(("Properties", "PropertyId", False, False),
                                 (spec["Property"]["lookupList"], spec["Property"]["lookupField"],
                                  spec["Property"]["required"], spec["Property"]["indexed"]))
                self.assertEqual(["未対応", "調査中", "手配中", "対応中", "完了", "クローズ"], spec["Status"]["choices"])
                self.assertEqual("未対応", spec["Status"]["default"])
                self.assertEqual(["定期点検", "不具合・修繕", "クレーム", "保証請求", "設備トラブル", "その他"], spec["Category"]["choices"])
                self.assertEqual(["高", "中", "低"], spec["Priority"]["choices"])
                self.assertEqual("中", spec["Priority"]["default"])
                self.assertEqual(["火災", "10年設備", "20年長期", "シロアリ", "対象外"], spec["WarrantyType"]["choices"])
                self.assertEqual(["無償", "有償発展"], spec["IsBillable"]["choices"])
                self.assertEqual("無償", spec["IsBillable"]["default"])

    def test_activity_logs_column_specs_in_the_fix_plan(self):
        m = model()
        m.remove(listof(m, "ActivityLogs"))
        plan_path = self.tmp / "fix_spec.json"
        self.run_tool(self.write(render_simple(m)), "--fix-plan", str(plan_path))
        spec = {a["column"]: a["detail"]["spec"] for a in json.loads(plan_path.read_text(encoding="utf-8"))["actions"]
                if a["action"] == "add_column"}
        self.assertEqual("User", spec["AssignedTo"]["type"])
        self.assertTrue(spec["AssignedTo"]["required"])
        self.assertEqual(["訪問", "電話", "メール", "商談", "契約", "その他", "PropertyIssue"], spec["ActivityType"]["choices"])
        self.assertEqual(["成果あり", "情報収集", "不在", "継続", "その他"], spec["Outcome"]["choices"])
        self.assertEqual(("Choice", False, True, False),
                         (spec["ErrorCode"]["type"], spec["ErrorCode"]["required"],
                          spec["ErrorCode"]["indexed"], spec["ErrorCode"]["unique"]))
        self.assertIn("SWEEP_REF_NONZERO", spec["ErrorCode"]["choices"])
        self.assertNotIn("LOCK_HELD", spec["ErrorCode"]["choices"])
        self.assertEqual(("CustomersV1", "CustomerId"), (spec["CustomerId"]["lookupList"], spec["CustomerId"]["lookupField"]))
        self.assertEqual(("WorkHistory", "WorkId", False), (spec["WorkId"]["lookupList"], spec["WorkId"]["lookupField"], spec["WorkId"]["required"]))
        self.assertTrue(spec["ActivityDateTime"]["indexed"] and spec["CustomerId"]["indexed"])

    def test_a_utf8_bom_is_accepted(self):
        p = self.tmp / "bom.json"
        p.write_bytes(b"\xef\xbb\xbf" + json.dumps(render_simple(model()), ensure_ascii=False).encode("utf-8"))
        self.assertEqual(0, self.run_tool(p)[0])


# ====================================================================== every discrepancy class x every format
class DiscrepancyTests(Base):
    def assert_detected(self, mutate, code, lst, col, exit_code=1, formats=None):
        for fmt in (formats or RENDERERS):
            with self.subTest(code=code, fmt=fmt):
                m = model()
                mutate(m)
                got, found, out = self.codes(m, fmt)
                self.assertEqual(exit_code, got, out)
                self.assertTrue(self.has(found, code, lst, col), (code, sorted(found)))

    def test_missing_list(self):
        self.assert_detected(lambda m: m.remove(listof(m, "Properties")), "LIST_MISSING", "Properties", None)

    def test_missing_activity_logs_list(self):
        self.assert_detected(lambda m: m.remove(listof(m, "ActivityLogs")), "LIST_MISSING", "ActivityLogs", None)

    def test_missing_after_service_list(self):
        self.assert_detected(lambda m: m.remove(listof(m, "AfterService")), "LIST_MISSING", "AfterService", None)

    def test_after_service_column_drift(self):
        self.assert_detected(lambda m: find(m, "AfterService", "AfterServiceId").update(unique=False), "UNIQUE_DIFF", "AfterService", "AfterServiceId")
        self.assert_detected(lambda m: find(m, "AfterService", "Status")["choices"].remove("クローズ"), "CHOICE_MISSING", "AfterService", "Status")
        self.assert_detected(lambda m: find(m, "AfterService", "Status").update(default=None), "DEFAULT_DIFF", "AfterService", "Status")
        self.assert_detected(lambda m: find(m, "AfterService", "Category")["choices"].remove("保証請求"), "CHOICE_MISSING", "AfterService", "Category")
        self.assert_detected(lambda m: find(m, "AfterService", "Priority").update(default="高"), "DEFAULT_DIFF", "AfterService", "Priority")
        self.assert_detected(lambda m: find(m, "AfterService", "IsBillable").update(default=None), "DEFAULT_DIFF", "AfterService", "IsBillable")
        self.assert_detected(lambda m: find(m, "AfterService", "ScheduledOn").update(indexed=False), "INDEXED_DIFF", "AfterService", "ScheduledOn")
        self.assert_detected(lambda m: find(m, "AfterService", "RelatedWorkCode").update(indexed=False), "INDEXED_DIFF", "AfterService", "RelatedWorkCode")
        self.assert_detected(lambda m: find(m, "AfterService", "Customer").update(lookup_field="Title"), "LOOKUP_TARGET_MISMATCH", "AfterService", "Customer")
        self.assert_detected(lambda m: find(m, "AfterService", "Property").update(lookup_list="CustomersV1"), "LOOKUP_TARGET_MISMATCH", "AfterService", "Property")

    def test_activity_logs_column_drift(self):
        def person_as_text(m):
            find(m, "ActivityLogs", "AssignedTo")["type"] = "Text"
        self.assert_detected(person_as_text, "TYPE_MISMATCH", "ActivityLogs", "AssignedTo")
        self.assert_detected(lambda m: find(m, "ActivityLogs", "ActivityType")["choices"].remove("商談"), "CHOICE_MISSING", "ActivityLogs", "ActivityType")
        self.assert_detected(lambda m: find(m, "ActivityLogs", "Outcome")["choices"].remove("不在"), "CHOICE_MISSING", "ActivityLogs", "Outcome")
        self.assert_detected(lambda m: find(m, "ActivityLogs", "ActivityDateTime").update(indexed=False), "INDEXED_DIFF", "ActivityLogs", "ActivityDateTime")
        self.assert_detected(lambda m: find(m, "ActivityLogs", "CustomerId").update(indexed=False), "INDEXED_DIFF", "ActivityLogs", "CustomerId")
        self.assert_detected(lambda m: find(m, "ActivityLogs", "WorkId").update(lookup_list="Properties", lookup_field="PropertyId"),
                             "LOOKUP_TARGET_MISMATCH", "ActivityLogs", "WorkId")

    def test_extra_list_is_informational(self):
        self.assert_detected(lambda m: m.append({"name": "Other", "id": "0000000f-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "columns": []}),
                             "LIST_EXTRA", "Other", None, exit_code=0)

    def test_missing_column(self):
        self.assert_detected(lambda m: listof(m, "CustomersV1")["columns"].remove(find(m, "CustomersV1", "Area")), "COLUMN_MISSING", "CustomersV1", "Area")

    def test_extra_column_is_a_drift(self):
        self.assert_detected(lambda m: listof(m, "CustomersV1")["columns"].append(
            {"internal": "Memo", "display": "メモ", "type": "Text", "required": False, "indexed": False, "unique": False, "choices": None,
             "default": None, "lookup_list": None, "lookup_field": None, "hidden": False}), "COLUMN_EXTRA", "CustomersV1", "Memo")

    def test_opportunities_sandbox_drift_fixture_covers_columns_and_contract_properties(self):
        # Synthetic metadata only: mirrors the reported sandbox schema drift; contains no list items or customer data.
        m = model()
        opp = listof(m, "Opportunities")
        # Fields introduced by the latest contract remain represented; emulate only their metadata drift.
        opp["columns"] = [c for c in opp["columns"] if c["internal"] != "LeadSource"]
        find(m, "Opportunities", "OpportunityId").update(required=False, indexed=False, unique=False)
        find(m, "Opportunities", "CustomerCode").update(required=False, indexed=False)
        decision_maker = find(m, "Opportunities", "DecisionMaker")
        decision_maker.update(type="Text", choices=[])
        find(m, "Opportunities", "Phase")["choices"].pop()
        find(m, "Opportunities", "Outcome")["choices"].remove("失注")
        find(m, "Opportunities", "LostReason")["choices"].append("その他（未設定）")
        find(m, "Opportunities", "YomiRank")["choices"].remove("Close")
        find(m, "Opportunities", "DesiredTiming")["choices"].remove("半年以内")
        find(m, "Opportunities", "WorkCategory")["choices"].append("その他（旧値）")
        find(m, "Opportunities", "WorkId")["lookup_field"] = "Title"
        code, found, out = self.codes(m, "simple")
        self.assertEqual(1, code, out)
        for expected in (("COLUMN_MISSING", "Opportunities", "LeadSource"),
                         ("REQUIRED_DIFF", "Opportunities", "OpportunityId"),
                         ("INDEXED_DIFF", "Opportunities", "OpportunityId"),
                         ("UNIQUE_DIFF", "Opportunities", "OpportunityId"),
                         ("TYPE_MISMATCH", "Opportunities", "DecisionMaker"),
                         ("CHOICE_MISSING", "Opportunities", "Phase"),
                         ("CHOICE_MISSING", "Opportunities", "Outcome"),
                         ("CHOICE_EXTRA", "Opportunities", "LostReason"),
                         ("CHOICE_MISSING", "Opportunities", "YomiRank"),
                         ("CHOICE_MISSING", "Opportunities", "DesiredTiming"),
                         ("CHOICE_EXTRA", "Opportunities", "WorkCategory"),
                         ("REQUIRED_DIFF", "Opportunities", "CustomerCode"),
                         ("INDEXED_DIFF", "Opportunities", "CustomerCode"),
                         ("LOOKUP_TARGET_MISMATCH", "Opportunities", "WorkId")):
            self.assertIn(expected, found, expected)

    def test_schema_view_query_and_sharepoint_limits_are_checked(self):
        expected = sd.load_expected(SCHEMA)
        actual = sd.parse_snapshot(render_simple(model()))[1]
        opp = next(x for x in expected if x["internal"] == "Opportunities")
        opp["views"] = [{"name": "BadQuery", "query": "<Where><Neq><FieldRef Name=\"Phase\"/></Neq></Where>",
                         "fields": ["CustomerId"] * 13}]
        # A synthetic oversized contract is also caught before provisioning.
        opp["columns"] += [copy.deepcopy(opp["columns"][0]) for _ in range(15)]
        found = sd.compare(expected, actual)
        codes = {d["code"] for d in found}
        self.assertTrue({"VIEW_NEQ_FORBIDDEN", "VIEW_LOOKUP_PERSON_LIMIT_EXCEEDED", "INDEX_LIMIT_EXCEEDED"} <= codes, codes)

        snapshot = render_simple(model())
        customers = next(x for x in snapshot["lists"] if x["internalName"] == "CustomersV1")
        customers["views"] = [{"name": expected[0]["views"][0]["name"], "query": "<Where><Neq/></Where>"}]
        view_codes = {d["code"] for d in sd.compare(sd.load_expected(SCHEMA), sd.parse_snapshot(snapshot)[1])}
        self.assertTrue({"VIEW_QUERY_MISMATCH", "VIEW_NEQ_FORBIDDEN"} <= view_codes, view_codes)

    def test_internal_name_mismatch_japanese_encoded(self):
        def mutate(m):
            c = find(m, "CustomersV1", "CustomerId")
            c["internal"] = "_x9867__x5ba2_ID"                      # what SharePoint makes of 顧客ID
        self.assert_detected(mutate, "INTERNAL_NAME_MISMATCH", "CustomersV1", "CustomerId")

    def test_internal_name_mismatch_is_found_by_the_encoded_name_alone(self):
        m = model()
        col = find(m, "CustomersV1", "CustomerId")
        col["internal"], col["display"] = "_x9867__x5ba2_ID", None   # no display name in the snapshot: decode only
        for fmt in ("simple", "graph"):
            code, found, _ = self.codes(m, fmt)
            self.assertTrue(self.has(found, "INTERNAL_NAME_MISMATCH", "CustomersV1", "CustomerId"), fmt)

    def test_internal_name_mismatch_by_display_name_with_an_ascii_but_different_name(self):
        def mutate(m):
            find(m, "WorkHistory", "WorkId")["internal"] = "WorkID0"
        self.assert_detected(mutate, "INTERNAL_NAME_MISMATCH", "WorkHistory", "WorkId")

    def test_an_unrelated_extra_column_is_not_taken_for_a_renamed_one(self):
        def mutate(m):
            c = find(m, "CustomersV1", "Area")
            c["internal"], c["display"] = "Unrelated", "全く別の列"
        self.assert_detected(mutate, "COLUMN_MISSING", "CustomersV1", "Area")

    def test_type_mismatch(self):
        def mutate(m):
            find(m, "CustomersV1", "Area")["type"] = "Note"
        self.assert_detected(mutate, "TYPE_MISMATCH", "CustomersV1", "Area")

    def test_type_mismatch_currency_vs_number(self):
        def mutate(m):
            find(m, "WorkHistory", "Amount")["type"] = "Number"
        self.assert_detected(mutate, "TYPE_MISMATCH", "WorkHistory", "Amount")

    def test_choice_value_missing_and_extra(self):
        def missing(m):
            find(m, "CustomersV1", "CustomerStatus")["choices"].pop()
        self.assert_detected(missing, "CHOICE_MISSING", "CustomersV1", "CustomerStatus")

        def extra(m):
            find(m, "CustomersV1", "CustomerStatus")["choices"].append("その他")
        self.assert_detected(extra, "CHOICE_EXTRA", "CustomersV1", "CustomerStatus")

    def test_lookup_target_list_and_field_mismatch(self):
        def wrong_field(m):
            find(m, "Properties", "Customer")["lookup_field"] = "Title"
        self.assert_detected(wrong_field, "LOOKUP_TARGET_MISMATCH", "Properties", "Customer")

        def wrong_list(m):
            find(m, "WorkHistory", "Property")["lookup_list"] = "CustomersV1"
        self.assert_detected(wrong_list, "LOOKUP_TARGET_MISMATCH", "WorkHistory", "Property")

    def test_lookup_target_unresolved(self):
        def mutate(m):
            find(m, "Properties", "Customer")["lookup_list"] = "NoSuchList"
        self.assert_detected(mutate, "LOOKUP_TARGET_UNRESOLVED", "Properties", "Customer", formats=("graph", "sharepoint-rest"))

    def test_required_differences(self):
        def not_required(m):
            find(m, "Properties", "City")["required"] = False
        self.assert_detected(not_required, "REQUIRED_DIFF", "Properties", "City")

        def stricter(m):
            find(m, "CustomersV1", "Area")["required"] = True
        self.assert_detected(stricter, "REQUIRED_UNEXPECTED", "CustomersV1", "Area")

    def test_unique_differences_matter_for_idempotency(self):
        def not_unique(m):
            find(m, "CustomersV1", "CustomerId")["unique"] = False
        self.assert_detected(not_unique, "UNIQUE_DIFF", "CustomersV1", "CustomerId")

        def too_unique(m):
            find(m, "WorkHistory", "CustomerCode")["unique"] = True
        self.assert_detected(too_unique, "UNIQUE_UNEXPECTED", "WorkHistory", "CustomerCode")

    def test_indexed_differences_matter_for_the_5000_threshold(self):
        def not_indexed(m):
            find(m, "WorkHistory", "WorkStatus")["indexed"] = False
        self.assert_detected(not_indexed, "INDEXED_DIFF", "WorkHistory", "WorkStatus")

        def more_indexed(m):
            find(m, "CustomersV1", "CustomerType")["indexed"] = True
        self.assert_detected(more_indexed, "INDEXED_EXTRA", "CustomersV1", "CustomerType")

    def test_default_values(self):
        def missing(m):
            find(m, "CustomersV1", "DedupState")["default"] = None
        self.assert_detected(missing, "DEFAULT_DIFF", "CustomersV1", "DedupState")

        def different(m):
            find(m, "CustomersV1", "DedupState")["default"] = "重複候補"
        self.assert_detected(different, "DEFAULT_DIFF", "CustomersV1", "DedupState")

        def extra(m):
            find(m, "CustomersV1", "CustomerType")["default"] = "OB"
        self.assert_detected(extra, "DEFAULT_EXTRA", "CustomersV1", "CustomerType", exit_code=0)

    def test_properties_not_reported_by_the_snapshot_are_unverifiable_not_silently_ok(self):
        for fmt, drop in (("simple", ("indexed", "unique")), ("graph", ("indexed", "enforceUniqueValues")), ("sharepoint-rest", ("Indexed", "EnforceUniqueValues"))):
            with self.subTest(fmt=fmt):
                code, found, out = self.codes(model(), fmt, drop_keys=drop)
                self.assertEqual(1, code, out)
                self.assertTrue(self.has(found, "INDEXED_UNVERIFIABLE") and self.has(found, "UNIQUE_UNVERIFIABLE"))
                code2, found2, _ = self.codes(model(), fmt, allow_unknown=True, drop_keys=drop)
                self.assertEqual(0, code2, "--allow-unknown downgrades them to informational")

    def test_combined_wrong_snapshot_reports_everything_at_once(self):
        m = model()
        find(m, "CustomersV1", "CustomerId")["unique"] = False
        find(m, "CustomersV1", "CustomerId")["indexed"] = False
        find(m, "Properties", "Customer")["lookup_field"] = "X"
        listof(m, "WorkHistory")["columns"].remove(find(m, "WorkHistory", "Amount"))
        code, found, out = self.codes(m)
        self.assertEqual(1, code)
        for c in ("UNIQUE_DIFF", "INDEXED_DIFF", "LOOKUP_TARGET_MISMATCH", "COLUMN_MISSING"):
            self.assertTrue(self.has(found, c), c)


# ====================================================================== fix plan
class FixPlanTests(Base):
    def plan_for(self, mutate, fmt="simple"):
        m = model()
        mutate(m)
        snap = self.write(RENDERERS[fmt](m))
        plan_path = self.tmp / "plan.json"
        self.run_tool(snap, "--fix-plan", str(plan_path))
        return json.loads(plan_path.read_text(encoding="utf-8"))

    def actions(self, plan, name):
        return [a for a in plan["actions"] if a["action"] == name]

    def test_a_clean_snapshot_gives_an_empty_plan(self):
        plan = self.plan_for(lambda m: None)
        self.assertEqual(([], [], False, True), (plan["actions"], plan["manual"], plan["destructive"], plan["neverDelete"]))

    def test_each_class_maps_to_an_additive_or_settings_action(self):
        def mutate(m):
            listof(m, "WorkHistory")["columns"].remove(find(m, "WorkHistory", "Amount"))
            find(m, "CustomersV1", "CustomerId")["unique"] = False
            find(m, "CustomersV1", "CustomerId")["indexed"] = False
            find(m, "CustomersV1", "CustomerStatus")["choices"].pop()
            find(m, "Properties", "City")["required"] = False
            find(m, "CustomersV1", "DedupState")["default"] = None
            find(m, "WorkHistory", "WorkId")["internal"] = "_x5de5__x4e8b_ID"
            find(m, "CustomersV1", "Area")["type"] = "Note"
            find(m, "Properties", "Customer")["lookup_field"] = "Title"
        plan = self.plan_for(mutate)
        names = {a["action"] for a in plan["actions"]}
        self.assertEqual({"add_column", "set_unique", "set_indexed", "add_choices", "set_required", "set_default",
                          "add_column_with_ascii_internal_name"}, names)
        issues = {x["issue"] for x in plan["manual"]}
        self.assertEqual({"TYPE_MISMATCH", "LOOKUP_TARGET_MISMATCH"}, issues)
        add = self.actions(plan, "add_column")[0]
        self.assertEqual(("WorkHistory", "Amount", "Currency"), (add["list"], add["column"], add["detail"]["spec"]["type"]))
        ascii_new = self.actions(plan, "add_column_with_ascii_internal_name")[0]
        self.assertEqual("_x5de5__x4e8b_ID", ascii_new["detail"]["existing_internal_name"])
        self.assertIn("NOT deleted", ascii_new["detail"]["note"])
        uniq = self.actions(plan, "set_unique")[0]
        self.assertIn("duplicate", uniq["detail"]["precondition"])

    def test_the_plan_never_deletes_anything(self):
        def worst(m):
            m[:] = m[:1]
            listof(m, "CustomersV1")["columns"][:] = []                       # everything missing
        plan = self.plan_for(worst)
        for a in plan["actions"]:
            self.assertFalse(a["destructive"])
            self.assertFalse(any(w in a["action"].lower() for w in sd.FORBIDDEN_ACTION_WORDS), a["action"])
        self.assertTrue(plan["neverDelete"])
        text = json.dumps(plan).lower()
        self.assertNotIn('"delete', text)
        self.assertNotIn("remove_column", text)
        # extra lists/columns in the actual snapshot never produce an action
        m = model()
        m.append({"name": "Other", "id": "0000000f-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "columns": []})
        listof(m, "CustomersV1")["columns"].append({"internal": "Memo", "display": "メモ", "type": "Text", "required": False,
                                                      "indexed": False, "unique": False, "choices": None, "default": None,
                                                      "lookup_list": None, "lookup_field": None, "hidden": False})
        snap = self.write(render_simple(m))
        plan_path = self.tmp / "p2.json"
        self.run_tool(snap, "--fix-plan", str(plan_path))
        self.assertEqual([], json.loads(plan_path.read_text(encoding="utf-8"))["actions"])

    def test_the_guard_rejects_a_destructive_action(self):
        bad = {"actions": [{"action": "delete_column", "destructive": False}]}
        with self.assertRaises(AssertionError):
            sd.assert_non_destructive(bad)
        with self.assertRaises(AssertionError):
            sd.assert_non_destructive({"actions": [{"action": "set_unique", "destructive": True}]})
        sd.assert_non_destructive({"actions": [{"action": "set_unique", "destructive": False}]})

    def test_ordering_lists_then_columns_then_lookups_then_settings(self):
        def mutate(m):
            listof(m, "Properties")["columns"].remove(find(m, "Properties", "Customer"))
            listof(m, "Properties")["columns"].remove(find(m, "Properties", "City"))
            find(m, "CustomersV1", "CustomerId")["indexed"] = False
            find(m, "CustomersV1", "CustomerId")["unique"] = False
        plan = self.plan_for(mutate)
        seq = [(a["action"], a["column"]) for a in plan["actions"]]
        self.assertEqual([("add_column", "City"), ("add_column", "Customer"), ("set_indexed", "CustomerId"), ("set_unique", "CustomerId")], seq)

    def test_plan_and_report_are_value_free(self):
        m = model()
        snap_obj = render_graph(m)
        snap_obj["value"][0]["description"] = SENTINEL
        snap_obj["value"][0]["columns"][5]["description"] = SENTINEL
        snap_obj["value"][0]["columns"][5]["defaultValue"] = {"formula": SENTINEL}
        snap_obj["value"][0]["webUrl"] = SITE + "/Lists/CustomersV1?x=" + SENTINEL
        find(m, "CustomersV1", "Area")["type"] = "Note"
        snap_obj2 = render_graph(m)
        snap_obj2["value"][0]["columns"][5]["description"] = SENTINEL
        snap_obj2["value"][0]["description"] = SENTINEL
        snap = self.write(snap_obj2)
        plan_path, rep = self.tmp / "p.json", self.tmp / "r.json"
        code, out = self.run_tool(snap, "--fix-plan", str(plan_path), "--json-report", str(rep))
        for text in (out, plan_path.read_text(encoding="utf-8"), rep.read_text(encoding="utf-8")):
            self.assertNotIn(SENTINEL, text)


# ====================================================================== hostile / malformed input
class HostileInputTests(Base):
    def invalid(self, path_or_bytes, code, *extra):
        p = path_or_bytes
        if isinstance(p, (bytes, str)):
            q = self.tmp / "in.bin"
            q.write_bytes(p if isinstance(p, bytes) else p.encode("utf-8"))
            p = q
        rc, out = self.run_tool(p, *extra)
        self.assertEqual(2, rc, out)
        self.assertEqual("INVALID %s\n" % code, out)
        return out

    def test_unreadable_empty_and_unrecognized(self):
        self.invalid(self.tmp / "missing.json", "INPUT_UNREADABLE")
        self.invalid(b"", "INPUT_NOT_JSON")
        self.invalid(b"[]", "INPUT_UNRECOGNIZED_FORMAT")
        self.invalid(b"{}", "INPUT_UNRECOGNIZED_FORMAT")
        self.invalid(b'{"format": "xml", "lists": []}', "INPUT_UNRECOGNIZED_FORMAT")
        self.invalid(b'"just a string"', "INPUT_UNRECOGNIZED_FORMAT")
        self.invalid(b"not json at all", "INPUT_NOT_JSON")

    def test_non_utf8_and_utf16(self):
        self.invalid(b"\xff\xfe{\x00}\x00", "INPUT_NOT_UTF8")                      # UTF-16 LE with BOM
        self.invalid('{"value": []}'.encode("utf-16"), "INPUT_NOT_UTF8")
        self.invalid(b'{"value": [], "x": "\xff\xfe"}', "INPUT_NOT_UTF8")
        self.invalid('{"value": [], "x": "日本"}'.encode("cp932"), "INPUT_NOT_UTF8")

    def test_huge_input_is_refused_before_parsing(self):
        big = self.tmp / "big.json"
        with open(big, "wb") as f:
            f.write(b'{"value": [], "pad": "' + b"a" * (sd.MAX_BYTES + 10) + b'"}')
        self.invalid(big, "INPUT_TOO_LARGE")

    def test_deeply_nested_input_is_refused(self):
        self.invalid(b"[" * 100000 + b"]" * 100000, "INPUT_TOO_DEEP")
        deep = b'{"value": [' + b"[" * (sd.MAX_DEPTH + 2) + b"]" * (sd.MAX_DEPTH + 2) + b"]}"
        self.invalid(deep, "INPUT_TOO_DEEP")

    def test_duplicate_keys_and_non_finite_numbers(self):
        self.invalid(b'{"value": [], "value": []}', "INPUT_NOT_JSON")
        self.invalid(b'{"value": [], "x": NaN}', "INPUT_NOT_JSON")
        self.invalid(b'{"value": [], "x": Infinity}', "INPUT_NOT_JSON")
        self.invalid(b'{"value": [], "x": ' + b"9" * 6000 + b"}", "INPUT_NOT_JSON")

    def test_wrong_types_and_limits(self):
        s = render_simple(model())
        for mut in (lambda d: d["lists"][0]["columns"][0].__setitem__("required", "yes"),
                    lambda d: d["lists"][0]["columns"][0].__setitem__("internalName", 5),
                    lambda d: d["lists"][0]["columns"][0].__setitem__("choices", "x"),
                    lambda d: d["lists"][0].__setitem__("columns", {"a": 1}),
                    lambda d: d.__setitem__("lists", "x"),
                    lambda d: d["lists"][0]["columns"][0].__setitem__("displayName", "a" * (sd.MAX_STR + 1)),
                    lambda d: d["lists"][0]["columns"].extend([dict(d["lists"][0]["columns"][0])] * (sd.MAX_COLUMNS + 1)),
                    lambda d: d.__setitem__("lists", [dict(d["lists"][0])] * (sd.MAX_LISTS + 1)),
                    lambda d: d["lists"].__setitem__(0, 5)):
            d = copy.deepcopy(s)
            mut(d)
            self.invalid(json.dumps(d).encode("utf-8"), "INPUT_INVALID_FIELD")
        g = render_graph(model())
        g["value"][0]["columns"][5]["required"] = "yes"
        self.invalid(json.dumps(g).encode("utf-8"), "INPUT_INVALID_FIELD")
        g2 = render_graph(model())
        g2["value"][0]["columns"].append(7)
        self.invalid(json.dumps(g2).encode("utf-8"), "INPUT_INVALID_FIELD")

    def test_error_text_never_echoes_input_values(self):
        out = self.invalid(('{"value": [{"name": 5, "x": "%s"}]}' % SENTINEL).encode("utf-8"), "INPUT_INVALID_FIELD")
        self.assertNotIn(SENTINEL, out)
        out = self.invalid(('{"value": [], "value": "%s"}' % SENTINEL).encode("utf-8"), "INPUT_NOT_JSON")
        self.assertNotIn(SENTINEL, out)

    def test_bad_schema_file_is_invalid_input_too(self):
        snap = self.write(render_simple(model()))
        bad = self.tmp / "schema.json"
        bad.write_text('{"lists": [{"fields": 5}]}', encoding="utf-8")
        rc, out = self.run_tool(snap, "--schema", str(bad))
        self.assertEqual((2, "INVALID INPUT_INVALID_FIELD\n"), (rc, out))

    def test_outputs_never_overwrite_the_inputs(self):
        snap = self.write(render_simple(model()))
        for flag in ("--fix-plan", "--json-report"):
            rc, out = self.run_tool(snap, flag, str(snap))
            self.assertEqual((2, "INVALID OUTPUT_WOULD_OVERWRITE_INPUT\n"), (rc, out))
        rc, out = self.run_tool(snap, "--fix-plan", str(SCHEMA))
        self.assertEqual(2, rc)
        self.assertEqual(json.loads(snap.read_text(encoding="utf-8"))["format"], "simple", "input untouched")

    def test_an_unwritable_output_is_invalid_not_a_traceback(self):
        snap = self.write(render_simple(model()))
        rc, out = self.run_tool(snap, "--fix-plan", str(self.tmp / "no" / "dir" / "p.json"))
        self.assertEqual((2, "INVALID OUTPUT_NOT_WRITABLE\n"), (rc, out))

    def test_bad_arguments_exit_2_without_echo(self):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(err):
            rc = sd.main(["--bogus-" + SENTINEL])
        self.assertEqual(2, rc)
        self.assertNotIn(SENTINEL, out.getvalue())


# ====================================================================== static policy
class PolicyTests(unittest.TestCase):
    def test_no_network_process_or_dynamic_code(self):
        tree = ast.parse((PKG / "schema_diff.py").read_text(encoding="utf-8"))
        banned = {"socket", "ssl", "http", "urllib", "requests", "subprocess", "ftplib", "smtplib", "asyncio", "os"}
        for node in ast.walk(tree):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [(node.module or "")] if isinstance(node, ast.ImportFrom) else []
            for n in names:
                self.assertNotIn(n.split(".")[0], banned, n)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotIn(node.func.id, {"eval", "exec", "__import__", "compile"})

    def test_the_tool_only_reads_the_named_inputs_and_writes_the_named_outputs(self):
        src = (PKG / "schema_diff.py").read_text(encoding="utf-8")
        self.assertEqual(2, src.count(".write_text("), "only the two optional output files are ever written")
        self.assertNotIn("unlink", src)
        self.assertNotIn("rmtree", src)


# ====================================================================== mutants (each removal must be noticed)
class MutantTests(Base):
    def mutant(self, *pairs):
        text = (PKG / "schema_diff.py").read_text(encoding="utf-8")
        for old, new in pairs:
            self.assertIn(old, text, "mutation target moved; update this test: %r" % old[:60])
            text = text.replace(old, new, 1)
        path = self.tmp / ("mut_%d.py" % abs(hash(pairs)))
        path.write_text(text, encoding="utf-8")
        spec = importlib.util.spec_from_file_location("mut_sd_%d" % abs(hash(pairs)), path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.DEFAULT_SCHEMA = SCHEMA              # the copy lives in a temp dir: point it at the real schema
        return mod

    def found(self, module, m, fmt="simple"):
        snap = self.write(RENDERERS[fmt](m))
        rep = self.tmp / ("rep_%d.json" % abs(hash(module.__name__)))
        code, out = self.run_tool(snap, "--json-report", str(rep), module=module)
        return code, {(d["code"]) for d in json.loads(rep.read_text(encoding="utf-8"))["differences"]}

    def killed(self, pairs, mutate, code, fmt="simple"):
        """The real tool reports `code`; the mutant (with `pairs` applied) does not."""
        m = model()
        mutate(m)
        real_exit, real = self.found(sd, copy.deepcopy(m), fmt)
        self.assertIn(code, real)
        mut_exit, mut = self.found(self.mutant(*pairs), copy.deepcopy(m), fmt)
        self.assertNotIn(code, mut, "the mutant still reports %s: the test would not notice this removal" % code)

    def test_mutant_unique_check(self):
        self.killed((('if ec["unique"] is True and ac["unique"] is False:', "if False:"),),
                    lambda m: find(m, "CustomersV1", "CustomerId").__setitem__("unique", False), "UNIQUE_DIFF")

    def test_mutant_unexpected_unique_check(self):
        self.killed((('elif ec["unique"] is False and ac["unique"] is True:', "elif False:"),),
                    lambda m: find(m, "WorkHistory", "CustomerCode").__setitem__("unique", True), "UNIQUE_UNEXPECTED")

    def test_mutant_indexed_check(self):
        self.killed((('if ec[prop] is True and ac[prop] is False:', "if False:"),),
                    lambda m: find(m, "WorkHistory", "WorkStatus").__setitem__("indexed", False), "INDEXED_DIFF")

    def test_mutant_type_check(self):
        self.killed((('if ec["type"] != ac["type"]:', "if False:"),),
                    lambda m: find(m, "CustomersV1", "Area").__setitem__("type", "Note"), "TYPE_MISMATCH")

    def test_mutant_choice_check(self):
        self.killed((("            if missing:\n", "            if False:\n"),),
                    lambda m: find(m, "CustomersV1", "CustomerStatus")["choices"].pop(), "CHOICE_MISSING")

    def test_mutant_lookup_check(self):
        self.killed((('elif (ec["lookup_list"] not in (ac["lookup_names"] or [ac["lookup_list"]])) or ac["lookup_field"] != ec["lookup_field"]:', "elif False:"),),
                    lambda m: find(m, "Properties", "Customer").__setitem__("lookup_field", "Title"), "LOOKUP_TARGET_MISMATCH")

    def test_mutant_lookup_unresolved_check(self):
        self.killed((('if ac["lookup_list"] == "unresolved" or ac["lookup_list"] is None:', "if False:"),),
                    lambda m: find(m, "Properties", "Customer").__setitem__("lookup_list", "NoSuchList"), "LOOKUP_TARGET_UNRESOLVED", "graph")

    def test_mutant_required_check(self):
        self.killed((('if ec["required"] is True and ac["required"] is False:', "if False:"),),
                    lambda m: find(m, "Properties", "City").__setitem__("required", False), "REQUIRED_DIFF")

    def test_mutant_default_check(self):
        self.killed((('if ec["default"] is not None and ac["default"] != ec["default"]:', "if False:"),),
                    lambda m: find(m, "CustomersV1", "DedupState").__setitem__("default", None), "DEFAULT_DIFF")

    def test_mutant_internal_name_detection(self):
        self.killed((("                if len(cands) == 1:\n", "                if False:\n"),),
                    lambda m: find(m, "CustomersV1", "CustomerId").__setitem__("internal", "_x9867__x5ba2_ID"), "INTERNAL_NAME_MISMATCH")

    def test_mutant_decoding_of_encoded_names(self):
        def mutate(m):
            c = find(m, "CustomersV1", "CustomerId")
            c["internal"], c["display"] = "_x9867__x5ba2_ID", None
        self.killed(((" return ENCODED.sub(lambda m: chr(int(m.group(1), 16)), name)", ' return ENCODED.sub(lambda m: "?", name)'),),
                    mutate, "INTERNAL_NAME_MISMATCH")

    def test_mutant_unverifiable_indexed(self):
        m = model()
        snap = self.write(render_simple(m, drop_keys=("indexed",)))
        real = self.run_tool(snap)[0]
        self.assertEqual(1, real)
        mod = self.mutant(("elif ec[prop] is True and ac[prop] is None:", "elif False:"))
        self.assertEqual(0, self.run_tool(snap, module=mod)[0], "the mutant treats a missing property as fine")

    def test_mutant_exit_code(self):
        snap = self.write(render_simple(self._broken()))
        self.assertEqual(1, self.run_tool(snap)[0])
        mod = self.mutant(("    return (EXIT_DIFF if n_diff else EXIT_OK), lines", "    return EXIT_OK, lines"))
        self.assertEqual(0, self.run_tool(snap, module=mod)[0])

    def _broken(self):
        m = model()
        find(m, "CustomersV1", "CustomerId")["unique"] = False
        return m

    def test_mutant_builtin_and_hidden_filter(self):
        mod = self.mutant(('c["internal"] not in known and c["internal"] not in claimed and not c["hidden"] and c["internal"] not in BUILTIN',
                           'c["internal"] not in known and c["internal"] not in claimed'))
        code, found = self.found(mod, model(), "graph")
        self.assertIn("COLUMN_EXTRA", found, "the mutant floods the report with system columns")
        self.assertNotIn("COLUMN_EXTRA", self.found(sd, model(), "graph")[1])

    def test_mutant_non_destructive_guard(self):
        mod = self.mutant(("            raise AssertionError(\"destructive action in fix plan\")", "            pass"))
        bad = {"actions": [{"action": "delete_column", "destructive": False}]}
        mod.assert_non_destructive(bad)                       # the mutant lets it through
        with self.assertRaises(AssertionError):
            sd.assert_non_destructive(bad)

    def test_mutant_overwrite_guard(self):
        snap = self.write(render_simple(model()))
        mod = self.mutant(("        if out and Path(out).resolve() in (Path(a.snapshot).resolve(), Path(a.schema).resolve()):", "        if False:"))
        copy_of = self.tmp / "victim.json"
        copy_of.write_text(snap.read_text(encoding="utf-8"), encoding="utf-8")
        rc, _ = self.run_tool(copy_of, "--fix-plan", str(copy_of), module=mod)
        self.assertNotEqual("simple", json.loads(copy_of.read_text(encoding="utf-8")).get("format"), "the mutant overwrote its own input")
        rc2, out2 = self.run_tool(snap, "--fix-plan", str(snap))
        self.assertEqual(2, rc2)

    # ---- format-reading mutants
    def test_mutant_graph_multiline_text_is_note(self):
        # the schema now has a real Note column (CustomersV1.LastContactNote): a mutant that reads every Note as Text
        # reports TYPE_MISMATCH for it even on a clean snapshot, so a clean graph snapshot is what kills the mutant
        mut = self.mutant(('return "Note" if t.get("allowMultipleLines") is True else "Text"', 'return "Text"'))
        self.assertNotIn("TYPE_MISMATCH", self.found(sd, model(), "graph")[1])
        self.assertIn("TYPE_MISMATCH", self.found(mut, model(), "graph")[1])
        m = model()
        find(m, "CustomersV1", "Area").__setitem__("type", "Note")
        self.assertIn("TYPE_MISMATCH", self.found(sd, m, "graph")[1])

    def test_mutant_graph_default_value_is_read(self):
        mod = self.mutant(('            if type(dv) is dict and dv.get("value") not in (None, ""):\n                default = _s(dv["value"])\n', ""))
        self.assertNotIn("DEFAULT_DIFF", self.found(sd, model(), "graph")[1])
        self.assertIn("DEFAULT_DIFF", self.found(mod, model(), "graph")[1], "the mutant ignores the default value")

    def test_mutant_graph_lookup_target_is_resolved_by_list_id(self):
        mod = self.mutant(('lk_names = ids.get(gid.strip("{}").lower()) if gid else None', 'lk_names = None'))
        self.assertNotIn("LOOKUP_TARGET_UNRESOLVED", self.found(sd, model(), "graph")[1])
        self.assertIn("LOOKUP_TARGET_UNRESOLVED", self.found(mod, model(), "graph")[1])

    def test_mutant_rest_lookup_and_choices(self):
        mod = self.mutant(('target = ids.get(lookup.strip("{}").lower(), "unresolved") if lookup else None', 'target = None'))
        self.assertNotIn("LOOKUP_TARGET_UNRESOLVED", self.found(sd, model(), "sharepoint-rest")[1])
        self.assertIn("LOOKUP_TARGET_UNRESOLVED", self.found(mod, model(), "sharepoint-rest")[1])

    def test_mutant_list_matching_by_url_name(self):
        m = model()
        snap_obj = render_graph(m)
        for item in snap_obj["value"]:
            item["name"] = "表示名-" + item["name"]            # the Graph `name` is not the URL name: match on the webUrl tail
        snap = self.write(snap_obj)
        self.assertEqual(0, self.run_tool(snap)[0])
        mod = self.mutant(('    if m:\n        names.append(m.group(1))\n', "    pass\n"))
        code, out = self.run_tool(snap, module=mod)
        self.assertEqual(1, code)
        self.assertIn("LIST_MISSING", out)

    # ---- loader mutants
    def test_mutant_bom_handling(self):
        p = self.tmp / "bom.json"
        p.write_bytes(b"\xef\xbb\xbf" + json.dumps(render_simple(model())).encode("utf-8"))
        self.assertEqual(0, self.run_tool(p)[0])
        mod = self.mutant(('raw.decode("utf-8-sig")', 'raw.decode("utf-8")'))
        self.assertEqual(2, self.run_tool(p, module=mod)[0], "the mutant rejects a BOM file")

    def test_mutant_size_cap(self):
        big = self.tmp / "big.json"
        big.write_bytes(b'{"value": [], "pad": "' + b"a" * (sd.MAX_BYTES + 10) + b'"}')
        self.assertEqual("INVALID INPUT_TOO_LARGE\n", self.run_tool(big)[1])
        mod = self.mutant(("    if len(raw) > MAX_BYTES:\n        raise InputError(\"INPUT_TOO_LARGE\")\n", ""))
        self.assertNotEqual("INVALID INPUT_TOO_LARGE\n", self.run_tool(big, module=mod)[1])

    def test_mutant_depth_cap(self):
        deep = self.tmp / "deep.json"
        deep.write_bytes(b'{"value": [' + b"[" * (sd.MAX_DEPTH + 2) + b"]" * (sd.MAX_DEPTH + 2) + b"]}")
        self.assertEqual("INVALID INPUT_TOO_DEEP\n", self.run_tool(deep)[1])
        mod = self.mutant(("    if not _depth_ok(data):\n        raise InputError(\"INPUT_TOO_DEEP\")\n", ""))
        self.assertNotEqual("INVALID INPUT_TOO_DEEP\n", self.run_tool(deep, module=mod)[1])

    def test_mutant_duplicate_key_rejection(self):
        dup = self.tmp / "dup.json"
        dup.write_bytes(b'{"value": [], "value": [{"name": "x"}]}')
        self.assertEqual("INVALID INPUT_NOT_JSON\n", self.run_tool(dup)[1])
        mod = self.mutant(("json.loads(text, object_pairs_hook=_no_dupes,", "json.loads(text,"))
        self.assertNotEqual("INVALID INPUT_NOT_JSON\n", self.run_tool(dup, module=mod)[1])

    def test_mutant_type_validation(self):
        d = render_simple(model())
        d["lists"][0]["columns"][0]["required"] = "yes"
        p = self.write(d)
        self.assertEqual(2, self.run_tool(p)[0])
        mod = self.mutant(("    if v is None or type(v) is bool:\n        return v\n    raise InputError(\"INPUT_INVALID_FIELD\")", "    return v"))
        self.assertNotEqual(2, self.run_tool(p, module=mod)[0])


if __name__ == "__main__":
    unittest.main(verbosity=1)
