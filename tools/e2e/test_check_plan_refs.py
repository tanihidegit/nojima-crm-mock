"""Tests for check_plan_refs.py (stdlib unittest).

Unit tests always run. Integration tests need origin/* branches of the
referenced PRs and are skipped (with a reason) when they are unavailable.

Run: python -I -m unittest discover -s tools/e2e -p "test_*.py" -v   (from repo root)
"""
import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("check_plan_refs", HERE / "check_plan_refs.py")
cpr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cpr)

AVAILABLE, MISSING = cpr.branches_available()
SKIP_MSG = "referenced branches not available: %s" % ", ".join(MISSING)


class UnitTests(unittest.TestCase):
    def test_extract_paths(self):
        t = "see `tools/provision/provision.py` and docs/impl/ENV_PLAN.md. Also provision/schema/lists.json"
        self.assertEqual(cpr.extract_paths(t),
                         ["tools/provision/provision.py", "docs/impl/ENV_PLAN.md"])

    def test_generated_paths_are_skipped(self):
        self.assertTrue(cpr.is_generated_or_placeholder("tools/provision/out/plan.out.json"))
        self.assertTrue(cpr.is_generated_or_placeholder("docs/<x>.md"))
        self.assertFalse(cpr.is_generated_or_placeholder("tools/seed/gen_seed.py"))

    def test_ownership_rows(self):
        t = "| #24 | `tools/provision/provision.py` | x |\n| not | a row |\n"
        self.assertEqual(cpr.extract_ownership_rows(t), [(24, "tools/provision/provision.py")])

    def test_number_rules(self):
        errs = cpr.check_numbers({"d": "PR #24 and Issue #22, PR #19, #99"})
        joined = "\n".join(errs)
        self.assertIn("#19 is an Issue", joined)
        self.assertIn("unknown number #99", joined)
        self.assertNotIn("#24", joined)

    def test_abs_path_detection(self):
        self.assertTrue(cpr.has_local_abs_path("C:\\Users\\x\\y"))
        self.assertTrue(cpr.has_local_abs_path("/Users/x/y"))
        self.assertFalse(cpr.has_local_abs_path("docs/impl/x.md"))

    def test_skip_when_branches_missing(self):
        orig = cpr.branches_available
        cpr.branches_available = lambda: (False, ["origin/nope"])
        try:
            lines = []
            self.assertEqual(cpr.run(out=lines.append), 0)
            self.assertEqual(cpr.run(strict=True, out=lines.append), 2)
            self.assertTrue(any(l.startswith("SKIP") for l in lines))
        finally:
            cpr.branches_available = orig

    def test_docs_exist_and_have_no_absolute_paths(self):
        for d in cpr.DOCS + ["docs/impl/E2E_PLAN_TEST_EVIDENCE.md"]:
            p = cpr.REPO / d
            if d.endswith("E2E_PLAN_TEST_EVIDENCE.md") and not p.exists():
                continue  # written after the first run
            self.assertTrue(p.exists(), d)
            self.assertFalse(cpr.has_local_abs_path(p.read_text(encoding="utf-8")), d)

    def test_docs_mark_unverified_behavior(self):
        import re
        text = cpr.read_doc("docs/impl/E2E_SANDBOX_TEST_PLAN.md")
        self.assertGreaterEqual(text.count("要検証"), 40)
        # e2e gates are defined as table rows "| EGn |" (n = 1..12), exactly once each
        for i in range(1, 13):
            rows = re.findall(r"^\| EG%d \|" % i, text, re.M)
            self.assertEqual(len(rows), 1, "EG%d" % i)
        # ENV_PLAN gates (G1..G9) appear only in the mapping table, as bare 'G<n>'
        mapped = set(re.findall(r"^\| G(\d+) \|", text, re.M))
        self.assertEqual(mapped, {str(i) for i in range(1, 10)})
        # no bare 'G10'/'G11'/'G12' (would be a mix-up with EG10..EG12)
        self.assertIsNone(re.search(r"(?<![A-Za-z])G1[0-9]", text))
        # every expected-result table must carry a 要検証 marker somewhere in section 5-10
        for sec in ("## 5.", "## 6.", "## 7.", "## 8.", "## 9.", "## 10."):
            i = text.index(sec)
            j = text.find("\n## ", i + 3)
            self.assertIn("要検証", text[i:j], sec)


@unittest.skipUnless(AVAILABLE, SKIP_MSG)
class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = {d: cpr.read_doc(d) for d in cpr.DOCS}
        by_pr = {pr: cpr.tree_files("origin/" + br) for pr, br in cpr.PR_BRANCH.items()}
        cls.trees = {br: by_pr[pr] for pr, br in cpr.PR_BRANCH.items()}
        cls.trees["main"] = cpr.tree_files("origin/main")

    def test_every_referenced_path_exists(self):
        self.assertEqual(cpr.check_paths(self.docs, self.trees), [])

    def test_ownership_rows_match_branches(self):
        rows = sum(len(cpr.extract_ownership_rows(t)) for t in self.docs.values())
        self.assertGreaterEqual(rows, 20)
        self.assertEqual(cpr.check_ownership(self.docs, self.trees), [])

    def test_numbers_known(self):
        self.assertEqual(cpr.check_numbers(self.docs), [])

    def test_dependency_map_mentions_all_prs(self):
        nums = set(cpr.extract_numbers(self.docs["docs/impl/DEPENDENCY_AND_CONSENT_MAP.md"]))
        self.assertTrue((cpr.REQUIRED_IN_MAP | cpr.NOTE_PRS) <= nums)

    def test_no_file_overlap_between_prs(self):
        self.assertEqual(cpr.check_overlaps(), [])

    def test_provisioning_runbook_path_discrepancy_still_true(self):
        # The plan documents D1: runbook cites a schema path that does not exist.
        rb = cpr.git("show", "origin/" + cpr.PR_BRANCH[24] + ":docs/impl/PROVISIONING_RUNBOOK.md")[1]
        self.assertIn("provision/schema/lists.json", rb)
        self.assertNotIn("provision/schema/lists.json", cpr.tree_files("origin/" + cpr.PR_BRANCH[24]))
        self.assertIn("provisioning/schema/lists.json", cpr.tree_files("origin/" + cpr.PR_BRANCH[25]))

    def test_seed_generator_has_no_loader(self):
        files = cpr.tree_files("origin/" + cpr.PR_BRANCH[25]) | cpr.tree_files("origin/" + cpr.PR_BRANCH[24])
        loaders = [f for f in files if "load" in Path(f).name.lower() or "import" in Path(f).name.lower()]
        self.assertEqual(loaders, [])
        # content check: no SharePoint item/write commands in the seed tool or in
        # the provisioning code (provisioning only adds lists/fields/indexes/views)
        banned = ["Add-PnPListItem", "New-PnPListItem", "Set-PnPListItem", "Invoke-PnPSPRestMethod",
                  "Invoke-PnPBatch", "New-PnPBatch", "Add-PnPDataRowsToSPList", "Import-PnPListItem",
                  "Invoke-MgGraphRequest", "Invoke-RestMethod", "/_api/web/lists", "/items"]
        for f in sorted(files):
            if not f.endswith((".py", ".ps1")) or Path(f).name.startswith("test_"):
                continue
            ref = "origin/" + (cpr.PR_BRANCH[25] if f in cpr.tree_files("origin/" + cpr.PR_BRANCH[25]) else cpr.PR_BRANCH[24])
            body = cpr.git("show", ref + ":" + f)[1]
            for b in banned:
                self.assertNotIn(b, body, "%s contains %s" % (f, b))

    def test_full_run_ok(self):
        lines = []
        self.assertEqual(cpr.run(out=lines.append), 0, "\n".join(lines))


if __name__ == "__main__":
    unittest.main()
