"""Unit tests for provision.py guard + planner. Run:
    python -m unittest tools/provision/test_provision.py -v
"""
import copy
import json
import locale
import os
import socket
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
# リポジトリルートはカレントディレクトリ(cwd)からではなく、常に本ファイルパス(__file__)の2階層上から算出する
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import provision as p  # noqa: E402

FIXTURE = os.path.join(HERE, "tests", "fixtures", "lists_fixture.json")
ALLOWED_FILE = os.path.join(HERE, "allowed_sites.txt")
SANDBOX = "https://contoso.sharepoint.com/sites/nojima-crm-sandbox"
ALLOW = ["https://contoso.sharepoint.com/sites/nojima-crm-sandbox"]
DEMO = "https://nojimak.sharepoint.com/sites/nojima-crm-mock"
PR30_REF = "origin/impl/seed-v2-20261117:provisioning/schema/lists.json"


class DependencyMissing(Exception):
    """PR 30 スキーマ依存関係が見つからないか無効な場合の例外"""


def load_pr30_schema(root, run_git=subprocess.check_output):
    """PR 30 の lists.json スキーマを取得するヘルパー関数。

    解決順序:
    (a) root 配下の provisioning/schema/lists.json が存在すれば読み込む
    (b) git -C root show origin/impl/seed-v2-20261117:provisioning/schema/lists.json を実行 (timeout 30, stderr キャプチャ)

    いずれからも有効な JSON オブジェクト (dict) が得られない場合は DependencyMissing を発生させる。
    エラーメッセージには PR 30, ref 名, および git fetch origin の実行指示を含める。
    """
    ref = PR30_REF
    file_path = os.path.join(root, "provisioning", "schema", "lists.json")
    raw = None

    if os.path.isfile(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                raw = f.read()
        except OSError as e:
            raise DependencyMissing(
                f"PR 30 スキーマ依存ファイル ({ref}) の読み込みに失敗しました: {e}. "
                "git fetch origin を実行してください。"
            ) from e
    else:
        try:
            out = run_git(
                ["git", "-C", root, "show", ref],
                stderr=subprocess.PIPE,
                timeout=30,
            )
            raw = out.decode("utf-8") if isinstance(out, bytes) else out
        except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired) as e:
            raise DependencyMissing(
                f"PR 30 スキーマ依存関係 ({ref}) を取得できませんでした: {e}. "
                "git fetch origin を実行してください。"
            ) from e

    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError, ValueError) as e:
        raise DependencyMissing(
            f"PR 30 スキーマ ({ref}) が有効なJSON形式ではありません: {e}. "
            "git fetch origin を実行してください。"
        ) from e

    if not isinstance(data, dict):
        raise DependencyMissing(
            f"PR 30 スキーマ ({ref}) がJSONオブジェクト(dict)ではありません。 "
            "git fetch origin を実行してください。"
        )

    return data


def schema():
    with open(FIXTURE, encoding="utf-8") as f:
        return json.load(f)


class SiteGuard(unittest.TestCase):
    def test_sandbox_allowed(self):
        self.assertEqual(p.check_site(SANDBOX, ALLOW), SANDBOX)
        self.assertEqual(p.check_site(SANDBOX + "/", ALLOW), SANDBOX)
        self.assertEqual(p.check_site(SANDBOX.upper().replace("HTTPS", "https"), ALLOW), SANDBOX)

    def test_demo_denied_variants(self):
        variants = [
            DEMO, DEMO + "/", DEMO + "//", DEMO.upper(),
            DEMO.replace("nojimak", "NOJIMAK"),
            "HTTPS://NojimaK.SharePoint.COM/Sites/Nojima-CRM-Mock/",
            DEMO + "/Lists/Customers",
            "https://nojimak.sharepoint.com/sites/%6Eojima-crm-mock",
            "https://nojimak.sharepoint.com/sites/nojima%2Dcrm%2Dmock/",
            "https://nojimak.sharepoint.com/sites/nojima%252Dcrm%252Dmock",
            "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/../nojima-crm-mock",
            "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/%2e%2e/nojima-crm-mock",
            "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/%252e%252e/nojima-crm-mock",
            "https://nojimak.sharepoint.com:443/sites/nojima-crm-mock",
            "https://other.sharepoint.com/sites/nojima-crm-mock",
        ]
        # even a hostile allowlist must not let these through
        hostile = ["https://nojimak.sharepoint.com/sites/nojima-crm-sandbox"]
        for v in variants:
            for allow in (ALLOW, hostile):
                with self.subTest(url=v, allow=allow):
                    with self.assertRaises(p.GuardError):
                        p.check_site(v, allow)

    def test_tenant_root_denied(self):
        for v in ("https://nojimak.sharepoint.com", "https://nojimak.sharepoint.com/",
                  "https://contoso.sharepoint.com", "https://contoso.sharepoint.com/sites",
                  "https://contoso.sharepoint.com/sites/"):
            with self.subTest(url=v):
                with self.assertRaises(p.GuardError):
                    p.check_site(v, ["https://contoso.sharepoint.com/sites/nojima-crm-sandbox*"])

    def test_non_allowlisted_denied(self):
        for v in ("https://contoso.sharepoint.com/sites/other",
                  "https://evil.example.com/sites/nojima-crm-sandbox",
                  "https://contoso.sharepoint.com/sites/nojima-crm-sandbox/sub",
                  "https://contoso.sharepoint.com/sites/x-nojima-crm-sandbox",
                  "https://contoso.sharepoint.com/sites/nojima-crm-sandbox-evil",
                  "https://contoso.sharepoint.com/sites/nojima-crm-sandbox2"):
            with self.subTest(url=v):
                with self.assertRaises(p.GuardError):
                    p.check_site(v, ALLOW)

    def test_non_https_and_malformed_denied(self):
        for v in ("http://contoso.sharepoint.com/sites/nojima-crm-sandbox",
                  "ftp://contoso.sharepoint.com/sites/nojima-crm-sandbox",
                  "contoso.sharepoint.com/sites/nojima-crm-sandbox",
                  "", None, "https://", "https://user@contoso.sharepoint.com/sites/nojima-crm-sandbox",
                  SANDBOX + "?x=1", SANDBOX + "#f", SANDBOX + "\\..\\x",
                  "https://contoso.sharepoint.com:8443/sites/nojima-crm-sandbox",
                  "https://contoso.sharepoint.com./sites/nojima-crm-sandbox",
                  "https://%63ontoso.sharepoint.com/sites/nojima-crm-sandbox"):
            with self.subTest(url=v):
                with self.assertRaises(p.GuardError):
                    p.check_site(v, ALLOW)

    def test_committed_allowlist_is_the_single_approved_sandbox(self):
        pats = p.load_allowlist(ALLOWED_FILE)
        self.assertEqual(pats, ["https://nojimak.sharepoint.com/sites/nojima-crm-sandbox"])
        # other tenants / misspelling are refused
        with self.assertRaises(p.GuardError):
            p.check_site(SANDBOX, pats)
        with self.assertRaises(p.GuardError):
            p.check_site("https://nojimak.sharepoint.com/sites/noijma-crm-sandbox", pats)
        with self.assertRaises(p.GuardError):
            p.check_site(DEMO, pats)

    def test_bad_allowlist_patterns_rejected(self):
        for bad in ("*", "https://*/sites/abc", "http://a.b.com/sites/abc*",
                    "https://a.b.com/", "https://a.b.com/sites/*", "https://a.b.com/sites/a/b",
                    "https://a.b.com/sites/*mock*", "https://a.b.com/sites/nojima-crm-sandbox*",
                    "https://a.b.com/sites/nojima-crm-*", "https://a.b.com/sites/nojima-crm-mock",
                    "https://a.b.com/sites/mock-sandbox", "https://a.b.com/sites/team"):
            with self.subTest(p=bad):
                with self.assertRaises(p.GuardError):
                    p.parse_allowlist(bad)


    def test_wildcards_never_match_sibling_sites(self):
        with self.assertRaises(p.GuardError):
            p.parse_allowlist("https://contoso.sharepoint.com/sites/nojima-crm-sandbox*")
        ok = p.parse_allowlist("# c\nhttps://contoso.sharepoint.com/sites/nojima-crm-sandbox\n")
        self.assertEqual(len(ok), 1)

    def test_invalid_utf8_rejected(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            fp = os.path.join(d, "a.txt")
            with open(fp, "wb") as f:
                f.write(b"https://a.b.com/sites/x-sandbox\n\xff\xfe\x80\n")
            with self.assertRaises(p.GuardError):
                p.load_allowlist(fp)
            sp = os.path.join(d, "s.json")
            with open(sp, "wb") as f:
                f.write(b'{"schemaVersion": 1, "x": "\xff"}')
            self.assertEqual(p.main(["--schema", sp]), 2)


class Approval(unittest.TestCase):
    def test_missing_or_bad_approval_rejected(self):
        for ref in (None, "", "PO-APPROVED:", "PO-APPROVED:<issue/comment ref>",
                    "po-approved:#22-1", "APPROVED:#22", "PO-APPROVED:abc", "yes"):
            with self.subTest(ref=ref):
                with self.assertRaises(p.GuardError):
                    p.authorize(SANDBOX, ALLOW, execute=True, approval_ref=ref)

    def test_valid_approval_accepted(self):
        r = p.authorize(SANDBOX, ALLOW, execute=True,
                        approval_ref="PO-APPROVED:#22-issuecomment-123")
        self.assertEqual(r, "execute:" + SANDBOX)

    def test_approval_never_overrides_site_guard(self):
        with self.assertRaises(p.GuardError):
            p.authorize(DEMO, ALLOW, execute=True, approval_ref="PO-APPROVED:#22-1")

    def test_default_is_dry_run(self):
        self.assertTrue(p.authorize(SANDBOX, ALLOW).startswith("dry-run:"))


class Planner(unittest.TestCase):
    def test_payments_schema_scope_resolves_opportunity_lookup_as_dependency_only(self):
        full = load_pr30_schema(REPO_ROOT)
        plan = p.build_plan(full, ["Payments"])
        self.assertEqual(["Payments"], plan["scope"]["lists"])
        self.assertIn("Opportunities", plan["scope"]["dependencyOnlyLists"])
        self.assertEqual({"Payments"}, {step["list"] for step in plan["steps"]})
        lookup_steps = [step for step in plan["steps"] if step["action"] == "add_field"
                        and step["field"]["internalName"] == "Opportunity"]
        self.assertEqual(1, len(lookup_steps))
        self.assertEqual(("Opportunities", "OpportunityId"),
                         (lookup_steps[0]["field"]["lookupList"], lookup_steps[0]["field"]["lookupField"]))
        self.assertFalse(plan["destructive"])

    def test_explicit_list_scope_never_emits_out_of_scope_mutations(self):
        full = load_pr30_schema(REPO_ROOT)
        selected = [x["internalName"] for x in full["lists"] if x["internalName"] != "CustomersV1"]
        plan = p.build_plan(full, selected)
        self.assertEqual(set(plan["scope"]["lists"]), set(selected))
        self.assertIn("CustomersV1", plan["scope"]["dependencyOnlyLists"])
        self.assertEqual(set(s["list"] for s in plan["steps"]), set(selected))
        for s in plan["steps"]:
            if s["action"] == "add_field" and s["field"]["type"] == "Lookup":
                target = s["field"]["lookupList"]
                self.assertTrue(target in selected or target in plan["scope"]["dependencyOnlyLists"])

    def test_selected_subset_retains_phased_lookup_order_even_for_cycles(self):
        full = load_pr30_schema(REPO_ROOT)
        selected = ["WorkHistory", "Opportunities"]
        plan = p.build_plan(full, selected)
        steps = plan["steps"]
        self.assertLess(max(s["seq"] for s in steps if s["action"] == "create_list"),
                        min(s["seq"] for s in steps if s["action"] == "add_field" and s["field"]["type"] == "Lookup"))
        self.assertEqual({"CustomersV1", "Properties"}, set(plan["scope"]["dependencyOnlyLists"]))
        self.assertEqual({"CustomersV1": "顧客V1(検証用)", "Properties": "物件"}, plan["scope"]["dependencyListTitles"])

    def test_explicit_scope_rejects_unknown_or_duplicate_names(self):
        for names in (["MissingList"], ["Customers", "customers"], []):
            with self.subTest(names=names), self.assertRaises(p.SchemaError):
                p.build_plan(schema(), names)

    def test_lookup_target_list_created_before_lookup_field(self):
        steps = p.build_plan(schema())["steps"]
        create = {s["list"]: s["seq"] for s in steps if s["action"] == "create_list"}
        self.assertLess(create["Customers"], create["Deals"])
        look = [s for s in steps if s["action"] == "add_field" and s["field"]["type"] == "Lookup"]
        self.assertTrue(look)
        for s in look:
            self.assertGreater(s["seq"], create[s["field"]["lookupList"]])
            tgt = [x["seq"] for x in steps if x["action"] == "add_field"
                   and x["list"] == s["field"]["lookupList"]]
            self.assertTrue(all(t < s["seq"] for t in tgt))
        for s in steps:  # indexes and views come after all fields
            if s["action"] in ("set_index", "create_view"):
                self.assertGreater(s["seq"], max(x["seq"] for x in steps if x["action"] == "add_field"))

    def test_phase_order_and_seq(self):
        steps = p.build_plan(schema())["steps"]
        self.assertEqual([s["seq"] for s in steps], list(range(1, len(steps) + 1)))
        order = [p.PLAN_ACTIONS.index(s["action"]) for s in steps]
        self.assertEqual(order, sorted(order))
        self.assertTrue(all(s["onExists"] == "skip" for s in steps))

    def test_calculated_fields_are_planned_after_all_ordinary_fields(self):
        s = schema()
        fields = s["lists"][1]["fields"]
        fields.insert(1, {"internalName": "CustomerYear", "displayName": "Customer year", "type": "Calculated",
                          "required": False, "indexed": False, "unique": False,
                          "formula": "=YEAR([CustomerCode])", "outputType": "Number", "fieldRef": ["CustomerCode"]})
        plan = p.build_plan(s)
        added = [step for step in plan["steps"] if step["action"] == "add_field"]
        calculated = next(step for step in added if step["field"]["type"] == "Calculated")
        self.assertGreater(calculated["seq"], max(step["seq"] for step in added if step["field"]["type"] not in ("Lookup", "Calculated")))

    def test_idempotent_plan(self):
        a = json.dumps(p.build_plan(schema()), sort_keys=True)
        b = json.dumps(p.build_plan(schema()), sort_keys=True)
        self.assertEqual(a, b)

    def test_plan_is_non_destructive(self):
        plan = p.build_plan(schema())
        self.assertFalse(plan["destructive"])
        self.assertTrue(plan["dryRun"])
        self.assertTrue({s["action"] for s in plan["steps"]} <= set(p.PLAN_ACTIONS))

    def test_unique_and_index_steps(self):
        idx = [s for s in p.build_plan(schema())["steps"] if s["action"] == "set_index"]
        self.assertEqual({(s["field"], s["unique"]) for s in idx},
                         {("Customer", False), ("CustomerCode", True)})

    def test_dry_run_makes_no_network_calls(self):
        def boom(*a, **k):
            raise AssertionError("network access attempted")
        with mock.patch.object(socket, "socket", boom), \
                mock.patch.object(socket, "create_connection", boom), \
                mock.patch.object(socket, "getaddrinfo", boom), \
                mock.patch.object(urllib.request, "urlopen", boom):
            p.build_plan(schema())
            self.assertEqual(p.main(["--schema", FIXTURE, "--check-site", SANDBOX,
                                     "--allowlist", ALLOWED_FILE]), 2)  # placeholder -> refused
            p.authorize(SANDBOX, ALLOW)

    def test_cli_refuses_demo_site(self):
        self.assertEqual(p.main(["--schema", FIXTURE, "--check-site", DEMO,
                                 "--allowlist", ALLOWED_FILE]), 2)

    def test_source_has_no_network_imports(self):
        with open(os.path.join(HERE, "provision.py"), encoding="utf-8") as f:
            src = f.read()
        for bad in ("import socket", "urllib.request", "http.client", "requests", "subprocess"):
            self.assertNotIn(bad, src)


class SchemaValidation(unittest.TestCase):
    def mutate(self, fn):
        s = schema()
        fn(s)
        with self.assertRaises(p.SchemaError):
            p.build_plan(s)

    def test_invalid_schemas_rejected(self):
        L = lambda s: s["lists"]
        cases = {
            "version": lambda s: s.update(schemaVersion=2),
            "no lists": lambda s: s.update(lists=[]),
            "dup list": lambda s: L(s).append(copy.deepcopy(L(s)[0])),
            "bad list name": lambda s: L(s)[0].update(internalName="bad name!"),
            "bad template": lambda s: L(s)[0].update(template="documentLibrary"),
            "bad type": lambda s: L(s)[0]["fields"][1].update(type="Wat"),
            "choice no choices": lambda s: L(s)[0]["fields"][1].update(choices=[]),
            "dup choice": lambda s: L(s)[0]["fields"][1].update(choices=["a", "a"]),
            "lookup missing list": lambda s: L(s)[0]["fields"][0].update(lookupList="Nope"),
            "lookup missing field": lambda s: L(s)[0]["fields"][0].update(lookupField="Nope"),
            "lookup no field": lambda s: L(s)[0]["fields"][0].pop("lookupField"),
            "unique not indexed": lambda s: L(s)[1]["fields"][0].update(indexed=False),
            "dup field": lambda s: L(s)[0]["fields"].append(copy.deepcopy(L(s)[0]["fields"][2])),
            "reserved field": lambda s: L(s)[0]["fields"][2].update(internalName="Title"),
            "view bad field": lambda s: L(s)[0]["views"][0].update(fields=["Ghost"]),
            "view rowLimit": lambda s: L(s)[0]["views"][0].update(rowLimit=0),
            "choices on text": lambda s: L(s)[1]["fields"][1].update(choices=["x"]),
            "required not bool": lambda s: L(s)[0]["fields"][0].update(required="yes"),
        }
        for name, fn in cases.items():
            with self.subTest(case=name):
                self.mutate(fn)

    def test_non_dict_schema(self):
        for bad in (None, [], "x", {}):
            with self.assertRaises(p.SchemaError):
                p.validate_schema(bad)

    def test_lookup_target_internal_name_null_and_non_string_raise_schema_error(self):
        for invalid in (None, 7, []):
            bad = schema()
            target = next(lst for lst in bad["lists"] if lst["internalName"] == "Customers")
            target["fields"][0]["internalName"] = invalid
            with self.subTest(value=invalid), self.assertRaises(p.SchemaError):
                p.validate_schema(bad)

    def test_calculated_validation_rejects_indexes_invalid_refs_and_control_input(self):
        def calculated(s):
            s["lists"][1]["fields"].append({"internalName": "CustomerYear", "displayName": "Customer year", "type": "Calculated",
                                                "required": False, "indexed": False, "unique": False,
                                                "formula": "=YEAR([CustomerCode])", "outputType": "Number", "fieldRef": ["CustomerCode"]})
            return s["lists"][1]["fields"][-1]
        cases = (
            lambda s: calculated(s).update(indexed=True),
            lambda s: calculated(s).update(formula="=1\n2"),
            lambda s: calculated(s).update(fieldRef=["CustomerCode", "customercode"]),
            lambda s: calculated(s).update(fieldRef=["CustomerYear"]),
            lambda s: calculated(s).update(fieldRef=["Owner"]),
        )
        for mutate in cases:
            with self.subTest(mutate=mutate), self.assertRaises(p.SchemaError):
                s = schema()
                mutate(s)
                p.validate_schema(s)

    def test_validation_and_plan_do_not_mutate_input_schema(self):
        original = schema()
        lookup = next(f for lst in original["lists"] for f in lst["fields"] if f["type"] == "Lookup")
        lookup["lookupList"] = lookup["lookupList"].lower()
        lookup["lookupField"] = lookup["lookupField"].lower()
        before = copy.deepcopy(original)
        p.validate_schema(original)
        self.assertEqual(original, before)
        p.build_plan(original)
        self.assertEqual(original, before)

    def test_lookup_references_are_normalized_to_canonical_schema_names(self):
        s = schema()
        lookup = next(f for lst in s["lists"] for f in lst["fields"] if f["type"] == "Lookup")
        lookup["lookupList"] = lookup["lookupList"].lower()
        lookup["lookupField"] = lookup["lookupField"].lower()
        plan = p.build_plan(s)
        normalized = next(step["field"] for step in plan["steps"]
                          if step["action"] == "add_field" and step["field"]["type"] == "Lookup")
        target = next(lst for lst in s["lists"] if lst["internalName"].lower() == normalized["lookupList"].lower())
        expected_field = next((builtin for builtin in ("Title", "ID")
                               if builtin.lower() == normalized["lookupField"].lower()), None)
        if expected_field is None:
            expected_field = next(f["internalName"] for f in target["fields"]
                                  if f["internalName"].lower() == normalized["lookupField"].lower())
        self.assertEqual(normalized["lookupList"], target["internalName"])
        self.assertEqual(normalized["lookupField"], expected_field)

    def test_cli_rejects_invalid_schema(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            fp = os.path.join(d, "bad.json")
            with open(fp, "w", encoding="utf-8") as f:
                f.write('{"schemaVersion": 9}')
            self.assertEqual(p.main(["--schema", fp]), 2)


class ExecutorStaticChecks(unittest.TestCase):
    """Cheap textual guarantees on the PowerShell executor (not executed)."""

    def setUp(self):
        with open(os.path.join(HERE, "Invoke-Provision.ps1"), encoding="utf-8") as f:
            self.src = f.read()

    def test_no_destructive_cmdlets(self):
        for bad in ("Remove-PnP", "Remove-Item", "Clear-PnP", "Set-PnPList", "Invoke-Expression",
                    "Invoke-WebRequest", "Invoke-RestMethod"):
            self.assertNotIn(bad, self.src)

    def test_guards_present(self):
        for needle in ("nojima-crm-mock", "allowed_sites.txt", "PO-APPROVED", "-Execute",
                       "Connect-PnPOnline"):
            self.assertIn(needle, self.src)

    def test_executor_validates_plan_values_and_is_exact_match(self):
        for needle in ("Assert-PlanValues", "Read-StrictUtf8", "Resolve-ListRef", "-ceq $Canonical"):
            self.assertIn(needle, self.src)
        self.assertNotIn("[regex]::Escape", self.src)  # no wildcard matching

    def test_no_embedded_secrets_or_local_paths(self):
        import re
        self.assertIsNone(re.search(r"[A-Za-z]:\\\\?Users", self.src))
        self.assertNotIn("ClientSecret", self.src)

    def test_choice_default_executor_handlers_present(self):
        for needle in ("Get-ChoiceFieldXml", "Get-DateTimeFieldXml", "<Default>[today]</Default>", "Add-PnPFieldFromXml",
                       "PLAN_DEFAULT_ONLY_VALID_FOR_CHOICE", "PLAN_DEFAULT_NOT_ALLOWED_ON_LOOKUP",
                       "PLAN_CHOICE_DEFAULT_NOT_IN_CHOICES"):
            self.assertIn(needle, self.src)
        # RelationshipDeleteBehavior stays out of this PR (preserves PR #29 Restrict design)
        self.assertNotIn("RelationshipDeleteBehavior", self.src)
        self.assertNotIn("Cascade", self.src)


class ChoiceDefaultTests(unittest.TestCase):
    def test_fixture_carries_choice_default(self):
        plan = p.build_plan(schema())
        stage_field = next(s["field"] for s in plan["steps"]
                           if s.get("action") == "add_field" and s.get("list") == "Deals"
                           and s["field"]["internalName"] == "Stage")
        self.assertEqual(stage_field["default"], "Lead")

    def test_customers_v1_dedup_state_default(self):
        # specifically CustomersV1.DedupState default 通常
        s = {
            "schemaVersion": 1,
            "lists": [
                {
                    "name": "顧客V1(検証用)",
                    "internalName": "CustomersV1",
                    "template": "genericList",
                    "fields": [
                        {
                            "internalName": "CustomerId",
                            "displayName": "顧客ID",
                            "type": "Text",
                            "required": True,
                            "indexed": True,
                            "unique": True,
                        },
                        {
                            "internalName": "DedupState",
                            "displayName": "名寄せ状態",
                            "type": "Choice",
                            "required": False,
                            "choices": ["通常", "重複候補", "統合済"],
                            "default": "通常",
                        },
                    ],
                    "views": [],
                }
            ],
        }
        plan = p.build_plan(s)
        step = next(x for x in plan["steps"]
                    if x.get("action") == "add_field"
                    and x.get("list") == "CustomersV1"
                    and x["field"]["internalName"] == "DedupState")
        self.assertEqual(step["field"]["default"], "通常")
        self.assertEqual(step["field"]["choices"], ["通常", "重複候補", "統合済"])

    def test_pr30_lists_json_dedup_state_default_required_dependency(self):
        # Real schema when the working tree has it (integrated tree); otherwise the committed
        # fixture, so a fresh clone needs neither the file from PR 25/30 nor any git ref.
        if os.path.isfile(os.path.join(REPO_ROOT, "provisioning", "schema", "lists.json")):
            try:
                s = load_pr30_schema(REPO_ROOT)
            except DependencyMissing as e:
                self.fail(str(e))
        else:
            with open(os.path.join(os.path.dirname(FIXTURE), "customers_v1_dedup_fixture.json"), encoding="utf-8") as f:
                s = json.load(f)
        plan = p.build_plan(s)
        dedup_step = next(
            (x for x in plan["steps"]
             if x.get("action") == "add_field"
             and x.get("list") == "CustomersV1"
             and x.get("field", {}).get("internalName") == "DedupState"),
            None,
        )
        self.assertIsNotNone(
            dedup_step,
            "CustomersV1 に DedupState フィールドを追加するステップが計画に含まれていません"
        )
        self.assertEqual(dedup_step["field"].get("default"), "通常")

    def test_invalid_defaults_rejected(self):
        base = schema()
        # 1. default not in choices
        bad1 = copy.deepcopy(base)
        bad1["lists"][0]["fields"][1]["default"] = "InvalidOption"
        with self.assertRaises(p.SchemaError):
            p.build_plan(bad1)

        # 2. default on Text field
        bad2 = copy.deepcopy(base)
        bad2["lists"][1]["fields"][0]["default"] = "DefaultCode"
        with self.assertRaises(p.SchemaError):
            p.build_plan(bad2)

        # 3. default on Lookup field
        bad3 = copy.deepcopy(base)
        bad3["lists"][0]["fields"][0]["default"] = "DefaultLookup"
        with self.assertRaises(p.SchemaError):
            p.build_plan(bad3)

        # 4. default on Currency/Number field
        bad4 = copy.deepcopy(base)
        bad4["lists"][0]["fields"][2]["default"] = "1000"
        with self.assertRaises(p.SchemaError):
            p.build_plan(bad4)

        # 5. non-string default on Choice
        for bad_val in (123, True, [], {}, ""):
            bad5 = copy.deepcopy(base)
            bad5["lists"][0]["fields"][1]["default"] = bad_val
            with self.subTest(bad_val=bad_val):
                with self.assertRaises(p.SchemaError):
                    p.build_plan(bad5)

    def test_default_does_not_weaken_pr29_restrict_design(self):
        # PR #29 Restrict design specifies relationship-delete behavior stays out
        # of v1 schema/provisioning and is deferred to schema v2.
        # Choice default must NOT introduce or alter lookup or relationship behavior.
        plan = p.build_plan(schema())
        lookups = [s for s in plan["steps"]
                   if s.get("action") == "add_field" and s["field"]["type"] == "Lookup"]
        self.assertTrue(lookups)
        for s in lookups:
            self.assertNotIn("default", s["field"])
            self.assertNotIn("relationshipDeleteBehavior", s["field"])
            self.assertNotIn("RelationshipDeleteBehavior", s["field"])
            self.assertNotIn("cascade", str(s).lower())


def decode_ps_output(data, fallback_encodings=None):
    """PowerShell プロセスからのバイト出力を適切にデコードする。

    厳格な UTF-8 デコードを最優先で試行し、失敗した場合は Windows ANSI コードページ
    (locale.getpreferredencoding(False)、Windows の mbcs コーデック、および CP932)
    での厳格なデコードを試みる。
    どちらでもデコードできない無効なバイト列の場合は、例外を発生させずに
    errors='replace' でデコードした文字列に未デコードのバイト列の repr を含めて返し、
    テストのアサーションで明示的に失敗するようにする。

    fallback_encodings を渡すと、ロケール/mbcs の推定を使わずその順序で試行する
    (Windows の ANSI CP が cp1252 の環境では mbcs が任意のバイト列をデコードできてしまい、
    実行環境により結果が変わるため、単体テストでは明示的に固定する)。
    """
    if data is None:
        return ""
    if isinstance(data, str):
        return data

    # 1. 厳格な UTF-8 を最優先で試行
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass

    # 2. Windows ANSI コードページ (locale.getpreferredencoding(False) および Windows の mbcs / cp932) で厳格にデコード
    if fallback_encodings is not None:
        encodings = list(fallback_encodings)
    else:
        encodings = []
        preferred = locale.getpreferredencoding(False)
        if preferred and preferred.lower() not in ("utf-8", "utf8"):
            encodings.append(preferred)
        if sys.platform == "win32":
            if "mbcs" not in encodings:
                encodings.append("mbcs")
        if "cp932" not in encodings:
            encodings.append("cp932")

    for enc in encodings:
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            pass

    # 3. フォールバック: errors='replace' でデコードし、生バイト列の repr を含める
    replaced = data.decode("utf-8", errors="replace")
    return f"{replaced} (raw bytes: {data!r})"


class DecodePsOutputTests(unittest.TestCase):
    """decode_ps_output ヘルパー関数の単体テスト"""

    def test_pure_ascii(self):
        # 純粋な ASCII 文字列が正しくデコードされることを検証
        data = b"Hello, World! 12345\nStatus: OK"
        self.assertEqual(decode_ps_output(data), "Hello, World! 12345\nStatus: OK")

    def test_utf8_japanese_text(self):
        # UTF-8 でエンコードされた日本語テキストが正しくデコードされることを検証
        text = "名寄せ状態: 統合済"
        data = text.encode("utf-8")
        self.assertEqual(decode_ps_output(data), text)

    def test_cp932_encoded_japanese_text(self):
        # CP932 でエンコードされた日本語テキストが任意の PC で正しくデコードされることを検証
        text = "名寄せ状態: 重複候補"
        data = text.encode("cp932")
        self.assertEqual(decode_ps_output(data, fallback_encodings=["cp932"]), text)

    def test_invalid_bytes_in_both_encodings_do_not_raise_and_reported_with_repr(self):
        # UTF-8 / CP932 いずれでも無効なバイト列が例外を発生させず、バイト列の repr が含まれることを検証
        invalid_bytes = b"\x81 \xf5\xff\x81"
        # cp1252 の Windows ランナーでは mbcs が全バイトをデコードできるため、cp932 に固定する
        out = decode_ps_output(invalid_bytes, fallback_encodings=["cp932"])
        self.assertIsInstance(out, str)
        self.assertIn(repr(invalid_bytes), out)


class ExecutorPowerShellExecutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import shutil
        cls.ps_cmd = shutil.which("pwsh") or shutil.which("powershell")
        if not cls.ps_cmd:
            raise unittest.SkipTest("Neither pwsh nor powershell found")

    def _run_ps(self, args):
        import subprocess
        cmd = [self.ps_cmd, "-NoProfile", "-ExecutionPolicy", "Bypass"] + args
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=res.returncode,
            stdout=decode_ps_output(res.stdout),
            stderr=decode_ps_output(res.stderr),
        )

    def test_xml_command_construction_for_choice_default(self):
        ps_script = os.path.join(HERE, "Invoke-Provision.ps1")
        code = (
            f"$f = [pscustomobject]@{{ internalName='DedupState'; displayName='名寄せ状態'; "
            f"type='Choice'; required=$false; choices=@('通常', '重複候補', '統合済'); default='通常' }}; "
            f"& '{ps_script}' -TestChoiceXml -TestField $f"
        )
        res = self._run_ps(["-Command", code])
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout.strip()
        self.assertIn('<Field Type="Choice"', out)
        self.assertIn('DisplayName="名寄せ状態"', out)
        self.assertIn('Name="DedupState"', out)
        self.assertIn('<Default>通常</Default>', out)
        self.assertIn('<CHOICE>通常</CHOICE>', out)
        self.assertIn('<CHOICE>重複候補</CHOICE>', out)
        self.assertIn('<CHOICE>統合済</CHOICE>', out)

    def test_xml_command_construction_for_multichoice(self):
        ps_script = os.path.join(HERE, "Invoke-Provision.ps1")
        code = (
            f"$f = [pscustomobject]@{{ internalName='Roles'; displayName='役割'; "
            f"type='MultiChoice'; required=$true; choices=@('物件所有者', '営業担当', 'コンシェルジュ担当') }}; "
            f"& '{ps_script}' -TestMultiChoiceXml -TestField $f"
        )
        res = self._run_ps(["-Command", code])
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout.strip()
        self.assertIn('<Field Type="MultiChoice"', out)
        self.assertIn('DisplayName="役割"', out)
        self.assertIn('Name="Roles"', out)
        self.assertIn('Required="TRUE"', out)
        self.assertIn('FillInChoice="FALSE"', out)
        self.assertIn('<CHOICE>物件所有者</CHOICE>', out)
        self.assertIn('<CHOICE>コンシェルジュ担当</CHOICE>', out)

    def test_xml_command_construction_for_datetime_today_default(self):
        ps_script = os.path.join(HERE, "Invoke-Provision.ps1")
        code = (
            f"$f = [pscustomobject]@{{ internalName='RegisteredOn'; displayName='登録日'; "
            f"type='DateTime'; required=$false; default='[today]' }}; "
            f"& '{ps_script}' -TestDateTimeXml -TestField $f"
        )
        res = self._run_ps(["-Command", code])
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout.strip()
        self.assertIn('<Field Type="DateTime"', out)
        self.assertIn('DisplayName="登録日"', out)
        self.assertIn('Name="RegisteredOn"', out)
        self.assertIn('Format="DateOnly"', out)
        self.assertIn('<Default>[today]</Default>', out)

    def test_xml_command_construction_for_calculated_field(self):
        ps_script = os.path.join(HERE, "Invoke-Provision.ps1")
        code = (
            f"$f = [pscustomobject]@{{ internalName='CompletionFiscalYear'; displayName='竣工年度'; "
            f"type='Calculated'; required=$false; formula='=IF(完成引渡日=\"\",\"\",YEAR(完成引渡日)-IF(MONTH(完成引渡日)<4,1,0))'; "
            f"outputType='Number'; fieldRef=@('CompletedOn') }}; "
            f"& '{ps_script}' -TestCalculatedXml -TestField $f"
        )
        res = self._run_ps(["-Command", code])
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout.strip()
        self.assertIn('<Field Type="Calculated"', out)
        self.assertIn('ResultType="Number"', out)
        self.assertIn('<FieldRef Name="CompletedOn" />', out)
        self.assertIn('<Formula>=IF(完成引渡日=&quot;&quot;,&quot;&quot;,YEAR(完成引渡日)-IF(MONTH(完成引渡日)&lt;4,1,0))</Formula>', out)

    def test_xml_command_construction_escapes_special_characters(self):
        ps_script = os.path.join(HERE, "Invoke-Provision.ps1")
        code = (
            f"$f = [pscustomobject]@{{ internalName='EscField'; displayName='A & B < C >'; "
            f"type='Choice'; required=$true; choices=@('A & B', 'X < Y'); default='A & B' }}; "
            f"& '{ps_script}' -TestChoiceXml -TestField $f"
        )
        res = self._run_ps(["-Command", code])
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout.strip()
        self.assertIn('DisplayName="A &amp; B &lt; C &gt;"', out)
        self.assertIn('<Default>A &amp; B</Default>', out)
        self.assertIn('<CHOICE>A &amp; B</CHOICE>', out)
        self.assertIn('<CHOICE>X &lt; Y</CHOICE>', out)

    def test_dry_run_redacts_default_and_makes_no_connection(self):
        import tempfile
        ps_script = os.path.join(HERE, "Invoke-Provision.ps1")
        with tempfile.TemporaryDirectory() as d:
            allow_fp = os.path.join(d, "allow.txt")
            with open(allow_fp, "w", encoding="utf-8") as f:
                f.write("https://contoso.sharepoint.com/sites/nojima-crm-sandbox\n")
            plan_fp = os.path.join(d, "plan.json")
            with open(plan_fp, "w", encoding="utf-8") as f:
                json.dump(p.build_plan(schema()), f, ensure_ascii=False)
            res = self._run_ps([
                "-File", ps_script,
                "-PlanPath", plan_fp,
                "-TargetSiteUrl", "https://contoso.sharepoint.com/sites/nojima-crm-sandbox",
                "-AllowlistPath", allow_fp,
            ])
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("DRY-RUN", res.stdout)
            self.assertIn("Deals.Stage (default=[REDACTED])", res.stdout)
            self.assertNotIn("default=Lead", res.stdout)

    def test_lists_json_calculated_plan_dry_run_and_calculated_index_rejection(self):
        ps_script = os.path.join(HERE, "Invoke-Provision.ps1")
        full = load_pr30_schema(REPO_ROOT)
        with tempfile.TemporaryDirectory() as d:
            allow_fp = os.path.join(d, "allow.txt")
            plan_fp = os.path.join(d, "plan.json")
            with open(allow_fp, "w", encoding="utf-8") as f:
                f.write("https://contoso.sharepoint.com/sites/nojima-crm-sandbox\n")
            with open(plan_fp, "w", encoding="utf-8") as f:
                json.dump(p.build_plan(full, ["WorkHistory"]), f, ensure_ascii=False)
            args = ["-File", ps_script, "-PlanPath", plan_fp, "-TargetSiteUrl", SANDBOX, "-AllowlistPath", allow_fp,
                    "-Lists", "WorkHistory"]
            res = self._run_ps(args)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("WorkHistory.CompletionFiscalYear", res.stdout)
            with open(plan_fp, encoding="utf-8") as f:
                plan = json.load(f)
            plan["steps"].append({"seq": len(plan["steps"]) + 1, "action": "set_index", "list": "WorkHistory",
                                  "field": "CompletionFiscalYear", "unique": False, "onExists": "skip"})
            with open(plan_fp, "w", encoding="utf-8") as f:
                json.dump(plan, f, ensure_ascii=False)
            res = self._run_ps(args)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("PLAN_CALCULATED_INDEX_FORBIDDEN", res.stderr)

    def test_redirect_guard_rejects_demo_other_tenant_and_accepts_normalized_same_url(self):
        ps_script = os.path.join(HERE, "Invoke-Provision.ps1")
        target = "https://contoso.sharepoint.com/sites/nojima-crm-sandbox"
        for final_url, status in (
            ("https://nojimak.sharepoint.com/sites/nojima-crm-mock", 302),
            ("https://other.sharepoint.com/sites/nojima-crm-sandbox", 302),
            ("https://contoso.sharepoint.com/sites/nojima-crm-sandbox", 302),
            ("https://other.sharepoint.com/sites/nojima-crm-sandbox", 200),
        ):
            with self.subTest(final_url=final_url, status=status):
                res = self._run_ps([
                    "-File", ps_script, "-TestRedirectGuard",
                    "-TestTargetUrl", target, "-TestFinalUrl", final_url,
                    "-TestStatusCode", str(status),
                ])
                self.assertNotEqual(res.returncode, 0)
                self.assertTrue(
                    "redirect response requires checked Location" in res.stderr
                    or "final site URL does not match" in res.stderr,
                    res.stderr,
                )
        ok = self._run_ps([
            "-File", ps_script, "-TestRedirectGuard",
            "-TestTargetUrl", target.upper().replace("HTTPS", "https") + "/",
            "-TestFinalUrl", target, "-TestStatusCode", "403",
        ])
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(ok.stdout.strip(), target)

    def test_redaction_helper_never_emits_approval_or_default_value(self):
        ps_script = os.path.join(HERE, "Invoke-Provision.ps1")
        approval = "PO-APPROVED:token-like-123"
        default = "secret@example.test"
        res = self._run_ps([
            "-File", ps_script, "-TestRedaction",
            "-TestApprovalRef", approval, "-TestDetail", default,
        ])
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("[REDACTED]", res.stdout)
        self.assertNotIn(approval, res.stdout)
        self.assertNotIn(default, res.stdout)

    def test_execute_path_keeps_probe_before_connect_and_verifies_connected_web(self):
        """Mutation guard: deleting the probe call or moving it after connect fails."""
        with open(os.path.join(HERE, "Invoke-Provision.ps1"), encoding="utf-8") as f:
            source = f.read()
        probe = source.index("Assert-NoRedirectBeforeConnect -CanonicalSite $canonicalSite")
        connect = source.index("Connect-PnPOnline -Url $canonicalSite")
        verify = source.index("Assert-ConnectedWebMatchesTarget -CanonicalSite $canonicalSite")
        self.assertLess(probe, connect)
        self.assertLess(connect, verify)
        self.assertIn("Get-PnPWeb -Includes Url", source)
        self.assertIn("Disconnect-PnPOnline -ErrorAction SilentlyContinue", source)

    def test_scoped_lookup_preflight_runs_before_mutation_and_fails_closed(self):
        """Dependency-only Lookup targets and fields are checked before any mutation."""
        with open(os.path.join(HERE, "Invoke-Provision.ps1"), encoding="utf-8") as f:
            source = f.read()
        connect = source.index("Connect-PnPOnline -Url $canonicalSite")
        preflight = source.index("# Resolve dependency-only Lookup targets")
        mutation_loop = source.index("foreach ($s in $steps) {\n    switch ($s.action)")
        self.assertLess(connect, preflight)
        self.assertLess(preflight, mutation_loop)
        self.assertIn("$resolvedListIds[$targetList] = [guid]$listIdText", source)
        self.assertIn("InternalName -cne [string]$lookup.lookupField", source)
        self.assertIn("$targetField.TypeAsString", source)
        self.assertIn("PREFLIGHT_LOOKUP_TARGET_FIELD_TYPE_UNSUPPORTED", source)
        self.assertIn("PREFLIGHT_LOOKUP_TARGET_LIST_MISSING", source)
        self.assertIn("PREFLIGHT_LOOKUP_TARGET_FIELD_MISSING", source)
        self.assertIn("PREFLIGHT_LOOKUP_CHECK_FAILED", source)

    def test_preflight_offline_runtime_stubs(self):
        import shutil
        shells = [shutil.which("pwsh"), shutil.which("powershell")]
        shells = [s for s in shells if s]
        if not shells:
            self.skipTest("Neither pwsh nor powershell found")
        ps_script = os.path.join(HERE, "Invoke-Provision.ps1")
        with tempfile.TemporaryDirectory() as d:
            allow_fp, plan_fp, log_fp = [os.path.join(d, n) for n in ("allow.txt", "plan.json", "log.jsonl")]
            with open(allow_fp, "w", encoding="utf-8") as f: f.write(SANDBOX + "\n")
            def make_plan(target="CustomersV1", field="Title"):
                return {"planVersion": 1, "destructive": False,
                    "scope": {"lists": ["Properties"], "dependencyOnlyLists": ["CustomersV1"], "dependencyListTitles": {"CustomersV1": "顧客V1(検証用)"}},
                    "steps": [
                        {"seq": 1, "action": "create_list", "list": "Properties", "title": "物件"},
                        {"seq": 2, "action": "add_field", "list": "Properties", "field": {"internalName": "Customer", "displayName": "顧客", "type": "Lookup", "required": False, "lookupList": target, "lookupField": field}}]}
            def run(shell, case, plan):
                with open(plan_fp, "w", encoding="utf-8") as f: json.dump(plan, f, ensure_ascii=False)
                if os.path.exists(log_fp): os.remove(log_fp)
                return subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps_script,
                    "-PlanPath", plan_fp, "-TargetSiteUrl", SANDBOX, "-AllowlistPath", allow_fp,
                    "-ChangeLogPath", log_fp, "-Lists", ",".join(plan["scope"]["lists"]), "-TestPreflight", "-TestPreflightCase", case],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            for shell in shells:
                reject_execute = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps_script,
                    "-PlanPath", plan_fp, "-TargetSiteUrl", SANDBOX, "-AllowlistPath", allow_fp,
                    "-TestPreflight", "-Execute"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.assertNotEqual(reject_execute.returncode, 0)
                reject_case_only = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps_script,
                    "-PlanPath", plan_fp, "-TargetSiteUrl", SANDBOX, "-AllowlistPath", allow_fp,
                    "-TestPreflightCase", "ok", "-Execute"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.assertNotEqual(reject_case_only.returncode, 0)
                ok = run(shell, "ok", make_plan())
                self.assertEqual(ok.returncode, 0, decode_ps_output(ok.stderr))
                self.assertIn("TEST_MUTATION", decode_ps_output(ok.stdout))
                self.assertIn("TEST_LOOKUP_GUID_RESOLVED", decode_ps_output(ok.stdout))
                title_only = run(shell, "japanese-title-only", make_plan())
                self.assertEqual(title_only.returncode, 0, decode_ps_output(title_only.stderr) + decode_ps_output(title_only.stdout))
                self.assertIn("TEST_LOOKUP_GUID_RESOLVED", decode_ps_output(title_only.stdout))
                with open(os.path.join(REPO_ROOT, "provisioning", "schema", "lists.json"), encoding="utf-8") as f:
                    provision_schema = json.load(f)
                view_plan = p.build_plan(provision_schema, selected_lists=["Properties"])
                self.assertTrue(any(step["action"] == "create_view" for step in view_plan["steps"]))
                view = run(shell, "ok", view_plan)
                self.assertEqual(view.returncode, 0, decode_ps_output(view.stderr))
                self.assertIn("TEST_MUTATION", decode_ps_output(view.stdout))
                same_plan = make_plan()
                same_plan["scope"] = {"lists": ["Properties", "CustomersV1"], "dependencyOnlyLists": []}
                same_plan["steps"].insert(1, {"seq": 2, "action": "create_list", "list": "CustomersV1", "title": "顧客V1(検証用)"})
                same_plan["steps"][2]["seq"] = 3
                same = run(shell, "same-plan", same_plan)
                self.assertEqual(same.returncode, 0, decode_ps_output(same.stdout) + decode_ps_output(same.stderr))
                safe_omission = make_plan()
                safe_omission["scope"].pop("dependencyOnlyLists")
                safe_omission["scope"].pop("dependencyListTitles")
                safe_omission["steps"] = safe_omission["steps"][:1]
                safe_omission["steps"][0]["seq"] = 1
                safe = run(shell, "ok", safe_omission)
                self.assertEqual(safe.returncode, 0, decode_ps_output(safe.stderr))
                for case, field, code in (("list-missing", "Title", "PREFLIGHT_LOOKUP_TARGET_LIST_MISSING"),
                                          ("field-missing", "Title", "PREFLIGHT_LOOKUP_TARGET_FIELD_MISSING"),
                                          ("ok", "DisplayOnly", "PREFLIGHT_LOOKUP_TARGET_FIELD_MISSING"),
                                          ("check-failed", "Title", "PREFLIGHT_LOOKUP_CHECK_FAILED"),
                                          ("field-notfound-error", "Title", "PREFLIGHT_LOOKUP_TARGET_FIELD_MISSING"),
                                          ("lookup-field-type", "Title", "PREFLIGHT_LOOKUP_TARGET_FIELD_TYPE_UNSUPPORTED"),
                                          ("unsupported-field-type", "Title", "PREFLIGHT_LOOKUP_TARGET_FIELD_TYPE_UNSUPPORTED"),
                                          ("missing-field-type", "Title", "PREFLIGHT_LOOKUP_TARGET_FIELD_TYPE_UNSUPPORTED")):
                    res = run(shell, case, make_plan(field=field))
                    self.assertNotEqual(res.returncode, 0, case)
                    self.assertIn("TEST_DISCONNECT", decode_ps_output(res.stdout))
                    self.assertNotIn("TEST_MUTATION", decode_ps_output(res.stdout))
                    with open(log_fp, encoding="utf-8-sig") as f: log = f.read()
                    self.assertIn(code, log)
                for unsupported in ("Note", "Choice", "MultiChoice", "Currency", "Boolean", "User"):
                    res = run(shell, "type-" + unsupported, make_plan())
                    self.assertNotEqual(res.returncode, 0, unsupported)
                    self.assertIn("TEST_DISCONNECT", decode_ps_output(res.stdout))
                    self.assertNotIn("TEST_MUTATION", decode_ps_output(res.stdout))
                    with open(log_fp, encoding="utf-8-sig") as f: log = f.read()
                    self.assertIn("PREFLIGHT_LOOKUP_TARGET_FIELD_TYPE_UNSUPPORTED", log)
                for bad_titles in ([], "bad", {"Unexpected": "不正"}, {"CustomersV1": None}, {"CustomersV1": ""}):
                    invalid = make_plan()
                    invalid["scope"]["dependencyListTitles"] = bad_titles
                    rejected = run(shell, "ok", invalid)
                    self.assertNotEqual(rejected.returncode, 0, repr(bad_titles))
                    self.assertNotIn("TEST_MUTATION", decode_ps_output(rejected.stdout))

    def test_write_changelog_uses_redacted_record(self):
        """Mutation guard: restoring raw detail/approval fields leaks these sentinels."""
        ps_script = os.path.join(HERE, "Invoke-Provision.ps1")
        approval = "PO-APPROVED:token-like-123"
        detail = "secret@example.test"
        res = self._run_ps([
            "-File", ps_script, "-TestRedaction",
            "-TestApprovalRef", approval, "-TestDetail", detail,
        ])
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn('"approvalRef":"[REDACTED]"', res.stdout)
        self.assertIn('"detail":"[REDACTED]"', res.stdout)
        self.assertNotIn(approval, res.stdout)
        self.assertNotIn(detail, res.stdout)

    def test_malformed_or_empty_plan_is_refused_before_dry_run(self):
        ps_script = os.path.join(HERE, "Invoke-Provision.ps1")
        with tempfile.TemporaryDirectory() as d:
            allow_fp = os.path.join(d, "allow.txt")
            with open(allow_fp, "w", encoding="utf-8") as f:
                f.write(SANDBOX + "\n")
            for name, plan in {
                "missing": {"planVersion": 1, "destructive": False},
                "null": {"planVersion": 1, "destructive": False, "steps": None},
                "empty": {"planVersion": 1, "destructive": False, "steps": []},
                "noaction": {"planVersion": 1, "destructive": False, "steps": [{"seq": 1, "list": "Deals"}]},
            }.items():
                with self.subTest(name=name):
                    plan_fp = os.path.join(d, name + ".json")
                    with open(plan_fp, "w", encoding="utf-8") as f:
                        json.dump(plan, f)
                    res = self._run_ps([
                        "-File", ps_script, "-PlanPath", plan_fp,
                        "-TargetSiteUrl", SANDBOX, "-AllowlistPath", allow_fp,
                    ])
                    self.assertNotEqual(res.returncode, 0)
                    self.assertNotIn("DRY-RUN", res.stdout)

    def test_execute_gates_enforced_before_any_connection(self):
        import tempfile
        ps_script = os.path.join(HERE, "Invoke-Provision.ps1")
        with tempfile.TemporaryDirectory() as d:
            allow_fp = os.path.join(d, "allow.txt")
            with open(allow_fp, "w", encoding="utf-8") as f:
                f.write("https://contoso.sharepoint.com/sites/nojima-crm-sandbox\n")
            plan_fp = os.path.join(d, "plan.json")
            with open(plan_fp, "w", encoding="utf-8") as f:
                json.dump(p.build_plan(schema()), f, ensure_ascii=False)

            # 1. -Execute without approval
            res1 = self._run_ps([
                "-File", ps_script,
                "-PlanPath", plan_fp,
                "-TargetSiteUrl", "https://contoso.sharepoint.com/sites/nojima-crm-sandbox",
                "-AllowlistPath", allow_fp,
                "-Execute",
            ])
            self.assertNotEqual(res1.returncode, 0)
            self.assertIn("requires -ApprovalRef", res1.stderr)

            # 2. -Execute without ClientId
            res2 = self._run_ps([
                "-File", ps_script,
                "-PlanPath", plan_fp,
                "-TargetSiteUrl", "https://contoso.sharepoint.com/sites/nojima-crm-sandbox",
                "-AllowlistPath", allow_fp,
                "-Execute",
                "-ApprovalRef", "PO-APPROVED:#22-issuecomment-123",
            ])
            self.assertNotEqual(res2.returncode, 0)
            self.assertIn("-ClientId", res2.stderr)

            # 3. Demo site hard denied
            res3 = self._run_ps([
                "-File", ps_script,
                "-PlanPath", plan_fp,
                "-TargetSiteUrl", "https://nojimak.sharepoint.com/sites/nojima-crm-mock",
                "-AllowlistPath", allow_fp,
            ])
            self.assertNotEqual(res3.returncode, 0)
            self.assertIn("demo/production site is hard-denied", res3.stderr)

            # 4. Tenant root hard denied
            res4 = self._run_ps([
                "-File", ps_script,
                "-PlanPath", plan_fp,
                "-TargetSiteUrl", "https://nojimak.sharepoint.com/",
                "-AllowlistPath", allow_fp,
            ])
            self.assertNotEqual(res4.returncode, 0)
            self.assertIn("tenant root is hard-denied", res4.stderr)

    def test_executor_rejects_invalid_default_in_plan(self):
        import tempfile
        ps_script = os.path.join(HERE, "Invoke-Provision.ps1")
        with tempfile.TemporaryDirectory() as d:
            allow_fp = os.path.join(d, "allow.txt")
            with open(allow_fp, "w", encoding="utf-8") as f:
                f.write("https://contoso.sharepoint.com/sites/nojima-crm-sandbox\n")

            bad_plan = {
                "planVersion": 1,
                "destructive": False,
                "steps": [
                    {
                        "seq": 1,
                        "action": "add_field",
                        "list": "CustomersV1",
                        "field": {
                            "internalName": "DedupState",
                            "displayName": "Dedup",
                            "type": "Choice",
                            "required": False,
                            "choices": ["通常", "重複候補"],
                            "default": "NotAnOption",
                        },
                    }
                ],
            }
            bad_plan_fp = os.path.join(d, "bad_plan.json")
            with open(bad_plan_fp, "w", encoding="utf-8") as f:
                json.dump(bad_plan, f)
            res = self._run_ps([
                "-File", ps_script,
                "-PlanPath", bad_plan_fp,
                "-TargetSiteUrl", "https://contoso.sharepoint.com/sites/nojima-crm-sandbox",
                "-AllowlistPath", allow_fp,
            ])
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("PLAN_CHOICE_DEFAULT_NOT_IN_CHOICES", res.stderr)
            self.assertNotIn("NotAnOption", res.stderr)

            # default on Lookup rejected by executor
            bad_lookup_plan = {
                "planVersion": 1,
                "destructive": False,
                "steps": [
                    {
                        "seq": 1,
                        "action": "add_field",
                        "list": "Properties",
                        "field": {
                            "internalName": "Customer",
                            "displayName": "Customer",
                            "type": "Lookup",
                            "required": True,
                            "lookupList": "CustomersV1",
                            "lookupField": "Title",
                            "default": "SomeDefault",
                        },
                    }
                ],
            }
            bad_lookup_fp = os.path.join(d, "bad_lookup.json")
            with open(bad_lookup_fp, "w", encoding="utf-8") as f:
                json.dump(bad_lookup_plan, f)
            res_lookup = self._run_ps([
                "-File", ps_script,
                "-PlanPath", bad_lookup_fp,
                "-TargetSiteUrl", "https://contoso.sharepoint.com/sites/nojima-crm-sandbox",
                "-AllowlistPath", allow_fp,
            ])
            self.assertNotEqual(res_lookup.returncode, 0)
            self.assertIn("PLAN_DEFAULT_NOT_ALLOWED_ON_LOOKUP", res_lookup.stderr)
            self.assertNotIn("SomeDefault", res_lookup.stderr)


class LoadPR30SchemaTests(unittest.TestCase):
    """load_pr30_schema ヘルパー関数の単体テスト"""

    def test_git_failure_raises_dependency_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            def fake_run_git(cmd, **kwargs):
                raise subprocess.CalledProcessError(1, cmd, output=b"", stderr=b"fatal: command failed")

            with self.assertRaises(DependencyMissing) as ctx:
                load_pr30_schema(tmpdir, run_git=fake_run_git)
            msg = str(ctx.exception)
            self.assertIn("PR 30", msg)
            self.assertIn("origin/impl/seed-v2-20261117:provisioning/schema/lists.json", msg)
            self.assertIn("git fetch origin", msg)

    def test_git_oserror_raises_dependency_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            def fake_run_git(cmd, **kwargs):
                raise OSError("git not found")

            with self.assertRaises(DependencyMissing) as ctx:
                load_pr30_schema(tmpdir, run_git=fake_run_git)
            msg = str(ctx.exception)
            self.assertIn("PR 30", msg)
            self.assertIn("origin/impl/seed-v2-20261117:provisioning/schema/lists.json", msg)
            self.assertIn("git fetch origin", msg)

    def test_git_timeout_raises_dependency_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            def fake_run_git(cmd, **kwargs):
                raise subprocess.TimeoutExpired(cmd, 30)

            with self.assertRaises(DependencyMissing) as ctx:
                load_pr30_schema(tmpdir, run_git=fake_run_git)
            msg = str(ctx.exception)
            self.assertIn("PR 30", msg)
            self.assertIn("origin/impl/seed-v2-20261117:provisioning/schema/lists.json", msg)
            self.assertIn("git fetch origin", msg)

    def test_missing_ref_raises_dependency_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            def fake_run_git(cmd, **kwargs):
                raise subprocess.CalledProcessError(
                    128, cmd, output=b"",
                    stderr=b"fatal: path 'provisioning/schema/lists.json' does not exist in 'origin/impl/seed-v2-20261117'"
                )

            with self.assertRaises(DependencyMissing) as ctx:
                load_pr30_schema(tmpdir, run_git=fake_run_git)
            msg = str(ctx.exception)
            self.assertIn("PR 30", msg)
            self.assertIn("origin/impl/seed-v2-20261117:provisioning/schema/lists.json", msg)
            self.assertIn("git fetch origin", msg)

    def test_invalid_json_raises_dependency_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            def fake_run_git(cmd, **kwargs):
                return b"{ invalid json content"

            with self.assertRaises(DependencyMissing) as ctx:
                load_pr30_schema(tmpdir, run_git=fake_run_git)
            msg = str(ctx.exception)
            self.assertIn("PR 30", msg)
            self.assertIn("origin/impl/seed-v2-20261117:provisioning/schema/lists.json", msg)
            self.assertIn("git fetch origin", msg)

    def test_non_dict_json_raises_dependency_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            for non_dict_data in (b'["not", "a", "dict"]', b'"just string"', b'12345', b'true'):
                with self.subTest(data=non_dict_data):
                    def fake_run_git(cmd, **kwargs):
                        return non_dict_data

                    with self.assertRaises(DependencyMissing) as ctx:
                        load_pr30_schema(tmpdir, run_git=fake_run_git)
                    msg = str(ctx.exception)
                    self.assertIn("PR 30", msg)
                    self.assertIn("origin/impl/seed-v2-20261117:provisioning/schema/lists.json", msg)
                    self.assertIn("git fetch origin", msg)

    def test_valid_schema_from_file_branch(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            schema_dir = os.path.join(tmpdir, "provisioning", "schema")
            os.makedirs(schema_dir)
            schema_file = os.path.join(schema_dir, "lists.json")
            expected_data = {"schemaVersion": 1, "lists": [{"name": "CustomersV1"}]}
            with open(schema_file, "w", encoding="utf-8") as f:
                json.dump(expected_data, f)

            fake_run_git = mock.Mock(side_effect=AssertionError("gitは呼び出されてはなりません"))
            result = load_pr30_schema(tmpdir, run_git=fake_run_git)
            self.assertEqual(result, expected_data)
            fake_run_git.assert_not_called()

    def test_valid_schema_from_git_branch(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            expected_data = {"schemaVersion": 1, "lists": [{"name": "CustomersV1"}]}
            recorded_calls = []

            def fake_run_git(cmd, **kwargs):
                recorded_calls.append((cmd, kwargs))
                return json.dumps(expected_data).encode("utf-8")

            result = load_pr30_schema(tmpdir, run_git=fake_run_git)
            self.assertEqual(result, expected_data)
            self.assertEqual(len(recorded_calls), 1)
            cmd, kwargs = recorded_calls[0]
            self.assertEqual(cmd, [
                "git", "-C", tmpdir, "show",
                "origin/impl/seed-v2-20261117:provisioning/schema/lists.json"
            ])
            self.assertEqual(kwargs.get("timeout"), 30)
            self.assertEqual(kwargs.get("stderr"), subprocess.PIPE)

    def test_old_test_name_does_not_exist(self):
        old_method_name = "_".join(["test", "pr30", "lists", "json", "dedup", "state", "default", "if", "available"])
        self.assertFalse(
            hasattr(ChoiceDefaultTests, old_method_name),
            f"{old_method_name} は存在してはなりません (リネームされている必要があります)"
        )

    def test_no_skiptest_call_mentioning_seed_v2_ref(self):
        with open(__file__, "r", encoding="utf-8") as f:
            src = f.read()

        skip_token = "".join(["skip", "Test"])
        ref_token = "".join(["origin/", "impl/", "seed-v2"])

        import ast
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                is_skiptest = (
                    (isinstance(func, ast.Attribute) and func.attr == skip_token) or
                    (isinstance(func, ast.Name) and func.id == skip_token)
                )
                if is_skiptest:
                    for arg in node.args:
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                            self.assertNotIn(
                                ref_token,
                                arg.value,
                                f"skipTest に {ref_token} を含む引数が渡されています"
                            )

        for idx, line in enumerate(src.splitlines(), start=1):
            if "skip_token" in line or "ref_token" in line or "test_no_skiptest" in line:
                continue
            self.assertFalse(
                skip_token in line and ref_token in line,
                f"Line {idx} に {skip_token} と {ref_token} の両方が含まれています: {line.strip()}"
            )


class PlanIntegerTypeTests(unittest.TestCase):
    """PowerShell 7 は JSON 整数を Int64 で読む(5.1 は Int32)。両方を許容し、他の検証は緩めない。"""

    SANDBOX_URL = "https://contoso.sharepoint.com/sites/nojima-crm-sandbox"

    @classmethod
    def setUpClass(cls):
        import shutil
        cls.shells = [c for c in (shutil.which("pwsh"), shutil.which("powershell")) if c]
        if not cls.shells:
            raise unittest.SkipTest("Neither pwsh nor powershell found")

    def _dry_run(self, shell, plan_text, lists=None):
        ps_script = os.path.join(HERE, "Invoke-Provision.ps1")
        with tempfile.TemporaryDirectory() as d:
            allow_fp = os.path.join(d, "allow.txt")
            with open(allow_fp, "w", encoding="utf-8") as f:
                f.write(self.SANDBOX_URL + "\n")
            plan_fp = os.path.join(d, "plan.json")
            with open(plan_fp, "w", encoding="utf-8") as f:
                f.write(plan_text)
            cmd = [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps_script,
                   "-PlanPath", plan_fp, "-TargetSiteUrl", self.SANDBOX_URL, "-AllowlistPath", allow_fp]
            if lists is not None:
                cmd += ["-Lists"] + list(lists)
            res = subprocess.run(
                cmd,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            return res.returncode, decode_ps_output(res.stdout), decode_ps_output(res.stderr)

    def _plan(self, **override):
        plan = p.build_plan(schema())
        plan.update(override)
        return plan

    def test_real_plan_dry_run_passes_on_every_available_shell(self):
        text = json.dumps(self._plan(), ensure_ascii=False)
        for shell in self.shells:
            with self.subTest(shell=os.path.basename(shell)):
                rc, out, err = self._dry_run(shell, text)
                self.assertEqual(rc, 0, err)
                self.assertIn("DRY-RUN", out)

    def test_scoped_plan_requires_exact_executor_allowlist(self):
        full = load_pr30_schema(REPO_ROOT)
        selected = ["Properties"]
        plan = p.build_plan(full, selected)
        text = json.dumps(plan, ensure_ascii=False)
        for shell in self.shells:
            rc, _, err = self._dry_run(shell, text)
            self.assertNotEqual(rc, 0)
            self.assertIn("PLAN_SCOPED_REQUIRES_LIST_ALLOWLIST", err)
            rc, out, err = self._dry_run(shell, text, selected)
            self.assertEqual(rc, 0, err)
            self.assertIn("Scoped plan", out)
            self.assertIn("Mutation allowlist: Properties", out)
            rc, _, err = self._dry_run(shell, text, ["CustomersV1"])
            self.assertNotEqual(rc, 0)
            self.assertIn("PLAN_LIST_ALLOWLIST_MISMATCH", err)

    def test_scope_shape_checks_are_case_insensitive_and_strict(self):
        full = load_pr30_schema(REPO_ROOT)
        base = p.build_plan(full, ["Properties"])
        for shell in self.shells:
            # Casing differences at the Python/PowerShell boundary remain valid.
            rc, _, err = self._dry_run(shell, json.dumps(base, ensure_ascii=False), ["properties"])
            self.assertEqual(rc, 0, err)
            altered = copy.deepcopy(base)
            altered["steps"][0]["list"] = altered["steps"][0]["list"].swapcase()
            rc, _, err = self._dry_run(shell, json.dumps(altered, ensure_ascii=False), ["Properties"])
            self.assertEqual(rc, 0, err)
            cases = []
            duplicate = copy.deepcopy(base)
            duplicate["scope"]["lists"].append("properties")
            cases.append((duplicate, ["Properties"], "PLAN_INVALID_SCOPE"))
            overlap = copy.deepcopy(base)
            overlap["scope"]["dependencyOnlyLists"].append("properties")
            cases.append((overlap, ["Properties"], "PLAN_INVALID_SCOPE"))
            missing_decl = copy.deepcopy(base)
            missing_decl["scope"].pop("dependencyOnlyLists")
            missing_decl["scope"].pop("dependencyListTitles")
            cases.append((missing_decl, ["Properties"], "PLAN_LOOKUP_DEPENDENCY_UNDECLARED"))
            mismatch = copy.deepcopy(base)
            mismatch["steps"][0]["list"] = "CustomersV1"
            cases.append((mismatch, ["Properties"], "PLAN_STEP_OUTSIDE_LIST_ALLOWLIST"))
            for plan, lists, code in cases:
                rc, _, err = self._dry_run(shell, json.dumps(plan, ensure_ascii=False), lists)
                self.assertNotEqual(rc, 0)
                self.assertIn(code, err)

    def test_pwsh_really_parses_json_integers_as_int64(self):
        # 回帰テストの前提確認: PS7 で Int64 になる環境でも、ここで型を固定して検証する
        import shutil
        pwsh = shutil.which("pwsh")
        if not pwsh:
            self.skipTest("pwsh not found")
        res = subprocess.run(
            [pwsh, "-NoProfile", "-Command", "('{\"v\":1}' | ConvertFrom-Json).v.GetType().Name"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(decode_ps_output(res.stdout).strip(), "Int64")

    def test_non_integer_or_wrong_values_stay_rejected(self):
        # fail-closed 維持: 許容するのは整数型(Int32/Int64)の 1 / 連番のみ
        base = p.build_plan(schema())
        cases = {
            "version_float": ('"planVersion": 1.0', "PLAN_UNSUPPORTED_VERSION"),
            "version_string": ('"planVersion": "1"', "PLAN_UNSUPPORTED_VERSION"),
            "version_two": ('"planVersion": 2', "PLAN_UNSUPPORTED_VERSION"),
            "version_bool": ('"planVersion": true', "PLAN_UNSUPPORTED_VERSION"),
            "version_huge": ('"planVersion": 9999999999', "PLAN_UNSUPPORTED_VERSION"),
        }
        for shell in self.shells:
            for name, (frag, code) in cases.items():
                with self.subTest(shell=os.path.basename(shell), case=name):
                    text = json.dumps(base, ensure_ascii=False).replace('"planVersion": 1', frag, 1)
                    self.assertIn(frag, text)
                    rc, out, err = self._dry_run(shell, text)
                    self.assertNotEqual(rc, 0)
                    self.assertIn(code, err)
                    self.assertNotIn("DRY-RUN", out)
            for name, seq in (("seq_float", "1.0"), ("seq_string", '"1"'), ("seq_gap", "3")):
                with self.subTest(shell=os.path.basename(shell), case=name):
                    text = json.dumps(base, ensure_ascii=False).replace('"seq": 1,', '"seq": %s,' % seq, 1)
                    self.assertIn('"seq": %s,' % seq, text)
                    rc, out, err = self._dry_run(shell, text)
                    self.assertNotEqual(rc, 0)
                    self.assertIn("contiguous sequence", err)
                    self.assertNotIn("DRY-RUN", out)


class SalesforceRetirePhase1PlanTests(unittest.TestCase):
    """Issue #95 phase 1: the 9 new optional columns only ADD steps (add_field/set_index); nothing is removed or reordered."""

    NEW = {"WorkHistory": {"OpportunityPhase", "OpportunityExpectedCloseOn", "ContractStatus", "ContractSignedOn",
                           "PlannerName", "DesignerName", "AfterServiceStatus", "AfterCompletedOn"},
           "CustomersV1": {"LastContactNote"}}
    INDEXED = {("WorkHistory", "OpportunityExpectedCloseOn"), ("WorkHistory", "ContractSignedOn"),
               ("WorkHistory", "PlannerName"), ("WorkHistory", "DesignerName")}

    @staticmethod
    def _strip(step):
        return {k: v for k, v in step.items() if k != "seq"}

    def _schemas(self):
        with open(os.path.join(REPO_ROOT, "provisioning", "schema", "lists.json"), encoding="utf-8-sig") as f:
            new = json.load(f)
        old = copy.deepcopy(new)
        for l in old["lists"]:
            l["fields"] = [f for f in l["fields"] if f["internalName"] not in self.NEW.get(l["internalName"], ())]
        return old, new

    def test_the_new_columns_are_in_the_committed_schema(self):
        _, new = self._schemas()
        have = {l["internalName"]: {f["internalName"] for f in l["fields"]} for l in new["lists"]}
        for lst, cols in self.NEW.items():
            self.assertTrue(cols <= have[lst], lst)

    def test_plan_difference_is_add_field_and_set_index_only(self):
        old, new = self._schemas()
        po, pn = p.build_plan(old), p.build_plan(new)
        self.assertFalse(pn["destructive"])
        old_steps = [self._strip(s) for s in po["steps"]]
        new_steps = [self._strip(s) for s in pn["steps"]]
        extra = [s for s in new_steps if s not in old_steps]
        self.assertEqual([s for s in new_steps if s in old_steps], old_steps)         # every old step kept, same relative order
        self.assertEqual({"add_field", "set_index"}, {s["action"] for s in extra})
        self.assertEqual(9, sum(1 for s in extra if s["action"] == "add_field"))
        self.assertEqual(self.INDEXED, {(s["list"], s["field"]) for s in extra if s["action"] == "set_index"})
        self.assertTrue(all(not s.get("unique") for s in extra if s["action"] == "set_index"))
        self.assertEqual(13, len(extra))
        self.assertEqual(0, sum(1 for s in new_steps if s["action"] not in p.PLAN_ACTIONS or "delete" in s["action"] or "remove" in s["action"]))
        for s in extra:
            if s["action"] == "add_field":
                self.assertFalse(s["field"]["required"])
                self.assertNotIn("default", s["field"])


class FieldConstraintAndLimitTests(unittest.TestCase):
    """Number min/max・Text maxLength の検証/計画への引き継ぎ、および SharePoint 上限(索引20/ビュー内Lookup12)。"""

    ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))

    @staticmethod
    def _schema():
        return {"schemaVersion": 1, "lists": [{
            "name": "T", "internalName": "T", "template": "genericList",
            "fields": [
                {"internalName": "Pct", "displayName": "率", "type": "Number", "min": 0, "max": 100},
                {"internalName": "Memo", "displayName": "メモ", "type": "Text", "maxLength": 50},
                {"internalName": "Body", "displayName": "本文", "type": "Note", "maxLength": 2000},
            ], "views": []}]}

    def test_constraints_are_carried_into_plan_fields(self):
        steps = {s["field"]["internalName"]: s["field"]
                 for s in p.build_plan(self._schema())["steps"] if s["action"] == "add_field"}
        self.assertEqual((0, 100), (steps["Pct"]["min"], steps["Pct"]["max"]))
        self.assertEqual(50, steps["Memo"]["maxLength"])
        self.assertNotIn("maxLength", steps["Body"])  # Note は SharePoint 側に長さ属性なし(クライアント契約のみ)

    def test_invalid_constraints_rejected(self):
        bad = {
            "min on text": lambda f: f[1].update(min=0),
            "min not number": lambda f: f[0].update(min="0"),
            "min bool": lambda f: f[0].update(min=True),
            "min above max": lambda f: f[0].update(min=101),
            "maxLength on number": lambda f: f[0].update(maxLength=5),
            "maxLength zero": lambda f: f[1].update(maxLength=0),
            "maxLength str": lambda f: f[2].update(maxLength="10"),
            "text maxLength > 255": lambda f: f[1].update(maxLength=256),
        }
        for name, mutate in bad.items():
            with self.subTest(case=name):
                s = self._schema()
                mutate(s["lists"][0]["fields"])
                with self.assertRaises(p.SchemaError):
                    p.validate_schema(s)

    def test_index_limit_enforced(self):
        s = self._schema()
        s["lists"][0]["fields"] = [{"internalName": "F%d" % i, "displayName": "f", "type": "Text", "indexed": True}
                                    for i in range(p.MAX_INDEXED_COLUMNS)]
        self.assertTrue(p.validate_schema(s))
        s["lists"][0]["fields"].append({"internalName": "Extra", "displayName": "e", "type": "Text", "indexed": True})
        with self.assertRaises(p.SchemaError):
            p.validate_schema(s)

    def test_view_lookup_person_limit_enforced(self):
        n = p.MAX_VIEW_LOOKUP_PERSON_COLUMNS + 1
        s = {"schemaVersion": 1, "lists": [
            {"name": "P", "internalName": "P", "template": "genericList",
             "fields": [{"internalName": "Code", "displayName": "c", "type": "Text", "indexed": True, "unique": True}], "views": []},
            {"name": "C", "internalName": "C", "template": "genericList",
             "fields": [{"internalName": "U%d" % i, "displayName": "u", "type": "User"} for i in range(n)],
             "views": [{"name": "v", "query": "", "fields": ["U%d" % i for i in range(n)]}]}]}
        with self.assertRaises(p.SchemaError):
            p.validate_schema(s)
        s["lists"][1]["views"][0]["fields"].pop()
        self.assertTrue(p.validate_schema(s))

    def test_committed_schema_passes_new_limits_and_keeps_constraints(self):
        with open(os.path.join(self.ROOT, "provisioning", "schema", "lists.json"), encoding="utf-8") as f:
            schema = json.load(f)
        plan = p.build_plan(schema)
        carried = {(s["list"], s["field"]["internalName"]) for s in plan["steps"]
                   if s["action"] == "add_field" and any(k in s["field"] for k in ("min", "max", "maxLength"))}
        self.assertIn(("Opportunities", "Probability"), carried)
        self.assertIn(("ActivityLogs", "DurationMinutes"), carried)

    def test_executor_handles_constraints(self):
        with open(os.path.join(HERE, "Invoke-Provision.ps1"), encoding="utf-8") as f:
            src = f.read()
        for needle in ("Get-ConstrainedFieldXml", "Test-FieldHasConstraint", "PLAN_INVALID_FIELD_CONSTRAINT"):
            self.assertIn(needle, src)


class ConstraintXmlPowerShellTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import shutil
        cls.ps_cmd = shutil.which("pwsh") or shutil.which("powershell")
        if not cls.ps_cmd:
            raise unittest.SkipTest("Neither pwsh nor powershell found")

    def _xml(self, fields):
        res = subprocess.run(
            [self.ps_cmd, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
             "$f = [pscustomobject]@{%s}; & '%s' -TestConstraintXml -TestField $f"
             % (fields, os.path.join(HERE, "Invoke-Provision.ps1"))],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(res.returncode, 0, decode_ps_output(res.stderr))
        return decode_ps_output(res.stdout).strip()

    def test_number_min_max_xml(self):
        out = self._xml("internalName='Pct'; displayName='率'; type='Number'; required=$false; min=0; max=100")
        self.assertIn('<Field Type="Number"', out)
        self.assertIn('Min="0"', out)
        self.assertIn('Max="100"', out)

    def test_number_fractional_min_is_culture_invariant(self):
        out = self._xml("internalName='N'; displayName='n'; type='Number'; required=$false; min=0.5")
        self.assertIn('Min="0.5"', out)
        self.assertNotIn("Max=", out)

    def test_text_maxlength_xml(self):
        out = self._xml("internalName='M'; displayName='a & b'; type='Text'; required=$true; maxLength=255")
        self.assertIn('MaxLength="255"', out)
        self.assertIn('Required="TRUE"', out)
        self.assertIn('DisplayName="a &amp; b"', out)


class DesignDocSchemaDriftTests(unittest.TestCase):
    """docs/flows/opportunity_to_work_power_automate_design.md §3.1 の列数・索引数が lists.json と一致すること。"""

    ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))

    def test_pa_design_summary_table_matches_lists_json(self):
        import re
        with open(os.path.join(self.ROOT, "provisioning", "schema", "lists.json"), encoding="utf-8") as f:
            lists = {l["internalName"]: l for l in json.load(f)["lists"]}
        with open(os.path.join(self.ROOT, "docs", "flows", "opportunity_to_work_power_automate_design.md"),
                  encoding="utf-8") as f:
            doc = f.read()
        checked = 0
        for m in re.finditer(r"^\| `(\w+)`（[^|]*）\s*\|\s*(\d+) \(\+`Title`\)\s*\|\s*\**(\d+) / 20", doc, re.M):
            name, cols, idx = m.group(1), int(m.group(2)), int(m.group(3))
            fields = lists[name]["fields"]
            with self.subTest(list=name):
                self.assertEqual(len(fields), cols, "列数が lists.json と乖離")
                self.assertEqual(sum(1 for x in fields if x.get("indexed") or x.get("unique")), idx, "索引数が lists.json と乖離")
            checked += 1
        self.assertGreaterEqual(checked, 5)


class NewListsProvisionTests(unittest.TestCase):
    """未作成だった4リスト(Payments/ActivityLogs/MonthlyPaymentsSnapshot/Line)のprovision計画とサンプルCSVの整合。"""

    LISTS = ["Payments", "ActivityLogs", "MonthlyPaymentsSnapshot", "MonthlyPaymentsSnapshotLine"]
    FIELD_COUNTS = {"Payments": 20, "ActivityLogs": 11, "MonthlyPaymentsSnapshot": 11,
                    "MonthlyPaymentsSnapshotLine": 12}
    LOOKUPS = {("Payments", "WorkId"): ("WorkHistory", "WorkId"),
               ("Payments", "CustomerId"): ("CustomersV1", "CustomerId"),
               ("Payments", "Opportunity"): ("Opportunities", "OpportunityId"),
               ("ActivityLogs", "CustomerId"): ("CustomersV1", "CustomerId"),
               ("ActivityLogs", "WorkId"): ("WorkHistory", "WorkId")}

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(REPO_ROOT, "provisioning", "schema", "lists.json"), encoding="utf-8-sig") as f:
            cls.schema = json.load(f)
        cls.plan = p.build_plan(cls.schema, cls.LISTS)

    def test_scope_lists_and_dependency_only_targets(self):
        self.assertEqual(set(self.LISTS), set(self.plan["scope"]["lists"]))
        self.assertEqual({"CustomersV1", "Opportunities", "WorkHistory"},
                         set(self.plan["scope"]["dependencyOnlyLists"]))
        self.assertEqual(set(self.LISTS), {s["list"] for s in self.plan["steps"]})
        self.assertFalse(self.plan["destructive"])

    def test_each_list_is_created_once_with_expected_field_count(self):
        creates = [s["list"] for s in self.plan["steps"] if s["action"] == "create_list"]
        self.assertEqual(sorted(self.LISTS), sorted(creates))
        for name, count in self.FIELD_COUNTS.items():
            got = [s for s in self.plan["steps"] if s["action"] == "add_field" and s["list"] == name]
            self.assertEqual(count, len(got), name)

    def test_lookup_targets(self):
        got = {(s["list"], s["field"]["internalName"]): (s["field"]["lookupList"], s["field"]["lookupField"])
               for s in self.plan["steps"] if s["action"] == "add_field" and s["field"]["type"] == "Lookup"}
        self.assertEqual(self.LOOKUPS, got)

    def test_snapshot_lists_have_no_lookups_and_unique_keys(self):
        for name, key in (("MonthlyPaymentsSnapshot", "SnapshotId"), ("MonthlyPaymentsSnapshotLine", "SnapshotLineId")):
            fields = [s["field"]["type"] for s in self.plan["steps"] if s["action"] == "add_field" and s["list"] == name]
            self.assertNotIn("Lookup", fields)
            self.assertIn((name, key, True), {(s["list"], s["field"], s["unique"]) for s in self.plan["steps"]
                                              if s["action"] == "set_index"})

    def test_lookups_come_after_plain_fields_and_all_steps_are_additive(self):
        actions = [s["action"] for s in self.plan["steps"]]
        self.assertTrue(set(actions) <= {"create_list", "add_field", "set_index", "create_view"})
        last_plain = max(i for i, s in enumerate(self.plan["steps"])
                         if s["action"] == "add_field" and s["field"]["type"] != "Lookup")
        first_lookup = min(i for i, s in enumerate(self.plan["steps"])
                           if s["action"] == "add_field" and s["field"]["type"] == "Lookup")
        self.assertLess(last_plain, first_lookup)
        self.assertTrue(all(s["onExists"] == "skip" for s in self.plan["steps"]))

    def test_plan_is_deterministic(self):
        self.assertEqual(self.plan, p.build_plan(self.schema, list(reversed(self.LISTS))))

    def test_sample_csv_headers_match_schema(self):
        import csv
        by = {l["internalName"]: l for l in self.schema["lists"]}
        for name, fn in (("Payments", "payments.csv"), ("ActivityLogs", "activity_logs.csv")):
            with open(os.path.join(REPO_ROOT, "provisioning", "sample", fn), encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertTrue(rows, fn)
            expected = {x["internalName"] for x in by[name]["fields"]} | {"Title"}
            self.assertEqual(expected, set(rows[0]), fn)
            for fld in by[name]["fields"]:
                if fld["type"] == "Choice":
                    used = {r[fld["internalName"]] for r in rows if r[fld["internalName"]]}
                    self.assertLessEqual(used, set(fld["choices"]), "%s.%s" % (name, fld["internalName"]))
                if fld.get("required") and fld["type"] != "User":
                    self.assertTrue(all(r[fld["internalName"]] for r in rows), "%s.%s" % (name, fld["internalName"]))


class InternalStaffMasterProvisionTests(unittest.TestCase):
    def test_multichoice_validation_and_plan(self):
        repo_schema = load_pr30_schema(REPO_ROOT)
        plan = p.build_plan(repo_schema, selected_lists=["InternalStaffMaster"])
        self.assertFalse(plan["destructive"])
        roles_step = next(s for s in plan["steps"] if s["action"] == "add_field" and s["field"]["internalName"] == "Roles")
        self.assertEqual("MultiChoice", roles_step["field"]["type"])
        self.assertTrue(roles_step["field"]["required"])
        self.assertEqual(
            ["物件所有者", "営業担当", "プランナー担当", "デザイナー担当", "ディレクター担当", "コンシェルジュ担当"],
            roles_step["field"]["choices"],
        )

        # Reject empty, duplicate, or default on MultiChoice
        for bad_field in (
            {"internalName": "Roles", "displayName": "役割", "type": "MultiChoice", "required": True, "choices": []},
            {"internalName": "Roles", "displayName": "役割", "type": "MultiChoice", "required": True, "choices": ["A", "A"]},
            {"internalName": "Roles", "displayName": "役割", "type": "MultiChoice", "required": True, "choices": ["A"], "default": "A"},
        ):
            bad_schema = {"schemaVersion": 1, "lists": [{"name": "担当者", "internalName": "Staff", "template": "genericList", "fields": [bad_field], "views": []}]}
            with self.assertRaises(p.SchemaError):
                p.validate_schema(bad_schema)


class SalesforceTraceabilityProvisionPlanTest(unittest.TestCase):
    """Scoped provisioning plan for CustomersV1 + CustomerImportLedger stays strictly additive and constrained."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(REPO_ROOT, "provisioning", "schema", "lists.json"), encoding="utf-8-sig") as f:
            cls.schema = json.load(f)
        cls.plan = p.build_plan(cls.schema, ["CustomersV1", "CustomerImportLedger"])

    def test_salesforce_and_ledger_fields_and_indexes_in_plan(self):
        self.assertFalse(self.plan["destructive"])
        self.assertTrue(all(s["onExists"] == "skip" for s in self.plan["steps"]))
        fields = {(s["list"], s["field"]["internalName"]): s["field"]
                  for s in self.plan["steps"] if s["action"] == "add_field"}
        indexes = {(s["list"], s["field"]): s["unique"]
                   for s in self.plan["steps"] if s["action"] == "set_index"}

        self.assertEqual(("Text", False), (fields[("CustomersV1", "SalesforceId")]["type"],
                                           fields[("CustomersV1", "SalesforceId")]["required"]))
        self.assertEqual(("Text", False), (fields[("CustomersV1", "Email")]["type"],
                                           fields[("CustomersV1", "Email")]["required"]))
        self.assertEqual(False, indexes[("CustomersV1", "SalesforceId")])
        self.assertNotIn(("CustomersV1", "Email"), indexes)
        self.assertEqual(True, indexes[("CustomersV1", "CustomerId")])

        self.assertEqual(128, fields[("CustomerImportLedger", "SourceDigest")]["maxLength"])
        self.assertEqual(255, fields[("CustomerImportLedger", "ErrorSummary")]["maxLength"])
        for count_col in ("TotalCount", "CreatedCount", "UpdatedCount", "SkippedCount", "DuplicateHeldCount", "ErrorCount"):
            self.assertEqual(0, fields[("CustomerImportLedger", count_col)]["min"], count_col)
        for idx_col in ("SourceSystem", "RunResult", "RunExecutedAt"):
            self.assertEqual(False, indexes[("CustomerImportLedger", idx_col)], idx_col)


class DogrunPetInfoProvisionPlanTest(unittest.TestCase):
    """Scoped provisioning plan for CustomersV1.BusinessDivision + PetInfo stays strictly additive."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(REPO_ROOT, "provisioning", "schema", "lists.json"), encoding="utf-8-sig") as f:
            cls.schema = json.load(f)
        cls.plan = p.build_plan(cls.schema, ["PetInfo"])

    def test_pet_info_plan_is_additive_with_expected_indexes_and_lookup(self):
        self.assertFalse(self.plan["destructive"])
        self.assertEqual({"CustomersV1"}, set(self.plan["scope"]["dependencyOnlyLists"]))
        self.assertTrue(all(s["onExists"] == "skip" for s in self.plan["steps"]))
        fields = {s["field"]["internalName"]: s["field"]
                  for s in self.plan["steps"] if s["action"] == "add_field" and s["list"] == "PetInfo"}
        indexes = {s["field"]: s["unique"]
                   for s in self.plan["steps"] if s["action"] == "set_index" and s["list"] == "PetInfo"}
        schema_fields = {f["internalName"]: f for l in self.schema["lists"] if l["internalName"] == "PetInfo" for f in l["fields"]}
        self.assertEqual(13, len(fields))
        self.assertEqual(("Text", True), (fields["PetId"]["type"], fields["PetId"]["required"]))
        self.assertEqual(("CustomersV1", "CustomerId"), (fields["Customer"]["lookupList"], fields["Customer"]["lookupField"]))
        self.assertEqual({"prefix": "PET-", "width": 4, "mode": "tenant-adapter-retry-required", "retryLimit": 3},
                         schema_fields["PetId"]["autoNumber"])
        self.assertEqual(True, indexes["PetId"])
        self.assertEqual(False, indexes["RabiesVaccinationDate"])
        self.assertEqual(False, indexes["SalesforceId"])
        self.assertNotIn("SalesforceExternalId", fields)


if __name__ == "__main__":
    unittest.main()
