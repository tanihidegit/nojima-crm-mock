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
        text = cpr.read_doc("docs/impl/E2E_SANDBOX_TEST_PLAN.md")
        self.assertGreaterEqual(text.count("要検証"), 40)
        for gate in ["G%d" % i for i in range(1, 11)]:
            self.assertIn(gate, text)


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

    def test_full_run_ok(self):
        lines = []
        self.assertEqual(cpr.run(out=lines.append), 0, "\n".join(lines))


if __name__ == "__main__":
    unittest.main()
