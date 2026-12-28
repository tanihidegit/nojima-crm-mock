"""Flow 07/08 の E2E ケース表（docs/flows/crm_auto_linkage_e2e_test_plan.md）を参照モデルで検証する。

参照モデルはフロー JSON のゲート式を Python で再現したもの。式の各句が JSON に存在することも同時に確認し、
式とモデルの乖離を検知する。実環境には接続しない。
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FLOWS = ROOT / "docs" / "notifications" / "flows"
PLAN = ROOT / "docs" / "flows" / "crm_auto_linkage_e2e_test_plan.md"
PREFIX = "[AUTO-LINK-TEST]"


def flow07_updates(c, opps, props):
    """True なら商談を 7.契約/成約 に更新する。"""
    if c["status"] != "契約済" or not c["title"].startswith(PREFIX):
        return False
    if not (c["cust"] and c["opp"] and c["prop"]):
        return False
    if len(opps) != 1 or len(props) != 1:
        return False
    o, p = opps[0], props[0]
    return (o["CustomerCode"] == c["cust"] and o["PropertyCode"] == c["prop"]
            and p["CustomerCode"] == c["cust"] and not o.get("WorkId")
            and o["Outcome"] not in ("失注", "契約解除")
            and not (o["Phase"] == "7.契約" and o["Outcome"] == "成約"))


def flow08_creates(w, existing):
    """True なら AfterService を 1 件起票する。"""
    if w["status"] != "引き渡し" or not w["completed"] or not w["title"].startswith(PREFIX):
        return False
    return not existing and bool(w["cust"]) and bool(w["prop"])


def c0(**kw):
    return {**{"status": "契約済", "title": PREFIX + " c", "cust": "C-1", "opp": "OPP-00001", "prop": "P-1"}, **kw}


def o0(**kw):
    return {**{"CustomerCode": "C-1", "PropertyCode": "P-1", "WorkId": None, "Outcome": "進行中", "Phase": "6.見積/提案"}, **kw}


P0 = {"CustomerCode": "C-1"}


def w0(**kw):
    return {**{"status": "引き渡し", "completed": "2026-12-01", "title": PREFIX + " w", "cust": "C-1", "prop": "P-1"}, **kw}


F07 = {
    "F07-01": (c0(), [o0()], [P0], True),
    "F07-02": (c0(status="起案中"), [o0()], [P0], False),
    "F07-03": (c0(title="実データ"), [o0()], [P0], False),
    "F07-04": (c0(prop=""), [o0()], [P0], False),
    "F07-05": (c0(), [o0(PropertyCode="")], [P0], False),
    "F07-06": (c0(), [o0(CustomerCode="C-2")], [P0], False),
    "F07-07": (c0(), [o0()], [{"CustomerCode": "C-2"}], False),
    "F07-08": (c0(), [], [P0], False),
    "F07-09": (c0(), [o0(Outcome="失注")], [P0], False),
    "F07-10": (c0(), [o0(WorkId="W-1")], [P0], False),
    "F07-11": (c0(), [o0(Outcome="成約", Phase="7.契約")], [P0], False),
}
F08 = {
    "F08-01": (w0(), [], True),
    "F08-02": (w0(status="施工中"), [], False),
    "F08-03": (w0(completed=""), [], False),
    "F08-04": (w0(title="実データ"), [], False),
    "F08-05": (w0(), [{"RelatedWorkCode": "W-1"}], False),
    "F08-06": (w0(prop=""), [], False),
}


class E2ECases(unittest.TestCase):
    def setUp(self):
        self.f07 = json.loads((FLOWS / "flow07_contract_to_opportunity_won.json").read_text(encoding="utf-8"))["properties"]["definition"]
        self.f08 = json.loads((FLOWS / "flow08_work_handover_to_afterservice.json").read_text(encoding="utf-8"))["properties"]["definition"]
        self.plan = PLAN.read_text(encoding="utf-8")

    def test_plan_lists_exactly_the_modeled_cases(self):
        ids = set(re.findall(r"\| (F0[78]-\d\d) \|", self.plan))
        self.assertEqual(set(F07) | set(F08), ids)

    def test_flow07_cases(self):
        for cid, (c, opps, props, exp) in F07.items():
            self.assertEqual(exp, flow07_updates(c, opps, props), cid)

    def test_flow08_cases(self):
        for cid, (w, existing, exp) in F08.items():
            self.assertEqual(exp, flow08_creates(w, existing), cid)

    def test_flow07_definition_contains_every_modeled_clause(self):
        expr = self.f07["actions"]["Condition_Canonical_Links_And_Eligible_Opportunity"]["expression"]
        for clause in (
            "OData__x9867__x5ba2_ID", "OData__x5546__x8ac7_ID", "OData__x7269__x4ef6_ID",
            "equals(length(coalesce(body('Get_Opportunity')?['value'],json('[]'))),1)",
            "equals(length(coalesce(body('Get_Property')?['value'],json('[]'))),1)",
            "?['CustomerCode']", "?['PropertyCode']", "'失注'", "'契約解除'", "'7.契約'", "'成約'", "WorkId",
        ):
            self.assertIn(clause, expr, clause)
        conds = " ".join(c["expression"] for c in self.f07["triggers"]["When_contract_created_or_modified"]["conditions"])
        self.assertIn("'契約済'", conds)
        self.assertIn(PREFIX, conds)

    def test_flow08_definition_contains_every_modeled_clause(self):
        trig = " ".join(c["expression"] for c in self.f08["triggers"]["When_work_created_or_modified"]["conditions"])
        for clause in ("'引き渡し'", "CompletedOn", PREFIX):
            self.assertIn(clause, trig, clause)
        gate = self.f08["actions"]["Condition_Not_Already_Linked"]["expression"]
        for clause in ("Get_Existing_AfterService", "CustomerCode", "PropertyCode"):
            self.assertIn(clause, gate, clause)

    def test_flows_stay_off_by_default(self):
        binding = json.loads((FLOWS / "crm_auto_linkage_sandbox.binding.json").read_text(encoding="utf-8"))
        self.assertEqual({"Off"}, {f["initialState"] for f in binding["flows"]})


if __name__ == "__main__":
    unittest.main()
