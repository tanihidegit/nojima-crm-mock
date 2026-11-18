"""Unit tests for provision.py guard + planner. Run:
    python -m unittest tools/provision/test_provision.py -v
"""
import copy
import json
import os
import socket
import sys
import unittest
import urllib.request
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import provision as p  # noqa: E402

FIXTURE = os.path.join(HERE, "tests", "fixtures", "lists_fixture.json")
ALLOWED_FILE = os.path.join(HERE, "allowed_sites.txt")
SANDBOX = "https://contoso.sharepoint.com/sites/nojima-crm-sandbox"
ALLOW = ["https://contoso.sharepoint.com/sites/nojima-crm-sandbox"]
DEMO = "https://nojimak.sharepoint.com/sites/nojima-crm-mock"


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

    def test_committed_allowlist_is_placeholder_only(self):
        pats = p.load_allowlist(ALLOWED_FILE)
        self.assertEqual(len(pats), 1)
        self.assertIn("<tenant>", pats[0])
        # placeholder matches no real URL
        with self.assertRaises(p.GuardError):
            p.check_site(SANDBOX, pats)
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


if __name__ == "__main__":
    unittest.main()
