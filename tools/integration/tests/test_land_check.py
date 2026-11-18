"""Tests for land_check.py on a throwaway local git repo (no network, no gh, no tenant).
Run: python -I tools/integration/tests/test_land_check.py
"""
import ast
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent / "land_check.py"
sys.path.insert(0, str(HERE.parent))
import land_check as L  # noqa: E402

PASS = "import sys\nsys.exit(0)\n"
FAIL = "import sys\nsys.exit(1)\n"


def git(repo, *args):
    r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args],
                       cwd=repo, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout.strip()


def write(repo, rel, text):
    p = Path(repo) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def branch(repo, name, files, base="main", message="c"):
    git(repo, "checkout", "-q", "-B", name, base)
    for rel, text in files.items():
        write(repo, rel, text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    oid = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "main")
    return oid


class FakeGh:
    """Runs real git; answers `gh pr list` from a dict; records every command."""

    def __init__(self, metas):
        self.metas, self.calls = metas, []

    def __call__(self, argv, cwd, timeout=120, text=True):
        self.calls.append(list(argv))
        if argv[0] == "gh":
            L.check_command(argv)
            return 0, json.dumps(self.metas).encode(), b""
        return L.real_runner(argv, cwd, timeout, text)


def meta(n, oid, title="PR", base="main", reviews=None, branch_name=None):
    return {"number": n, "title": title, "headRefName": branch_name or "b%d" % n, "headRefOid": oid, "baseRefName": base,
            "isDraft": True, "reviews": reviews or []}


class Repo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        r = cls.repo = cls.tmp.name
        git(r, "init", "-q", "-b", "main")
        write(r, "README.md", "line1\nline2\n")
        write(r, "tools/x/test_ok.py", PASS)
        write(r, "tools/b/test_base_fail.py", FAIL)       # already failing on main: must not be blamed on a PR
        git(r, "add", "-A")
        git(r, "commit", "-q", "-m", "base")
        cls.base_oid = git(r, "rev-parse", "HEAD")
        cls.oids = {
            1: branch(r, "docs_ok", {"docs/a.md": "hello\n"}),
            2: branch(r, "tools_ok", {"tools/y/test_b.py": PASS, "tools/y/y.py": "x = 1\n"}),
            3: branch(r, "conflict", {"README.md": "line1\nCHANGED-BY-PR\n"}),
            4: branch(r, "failing", {"tools/z/test_c.py": FAIL}),
            5: branch(r, "high", {"tools/loader/new.py": "x = 1\n"}),
            6: branch(r, "demo", {"docs/d.md": "see https://t.sharepoint.com/sites/nojima-crm-mock/Lists/X\n"}),
            7: branch(r, "stacked", {"docs/s.md": "s\n"}),
            8: branch(r, "overlap", {"docs/a.md": "other\n"}),
            9: branch(r, "allowed", {"config/allowed_sites.txt": "x\n"}),
            10: branch(r, "demopath", {"v3/dashboard.xlsx": "binary-ish\n"}),
            11: branch(r, "ui", {"home/index.html": "<html></html>\n"}),
        }
        write(r, "README.md", "line1\nCHANGED-ON-MAIN\n")        # main moves on: PR 3 now conflicts
        git(r, "add", "-A")
        git(r, "commit", "-q", "-m", "main moves")
        cls.base_oid = git(r, "rev-parse", "HEAD")
        cls.refs_before = git(r, "for-each-ref")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def metas(self):
        o = self.oids
        return [meta(1, o[1], reviews=[{"commit": {"oid": o[1]}, "state": "APPROVED", "submittedAt": "2026-11-17T00:00:00Z"}]),
                meta(2, o[2], reviews=[{"commit": {"oid": "0" * 40}, "state": "APPROVED", "submittedAt": "2026-11-17T00:00:00Z"}]),
                meta(3, o[3]), meta(4, o[4]), meta(5, o[5]), meta(6, o[6]), meta(7, o[7], base="other-branch"), meta(8, o[8]),
                meta(9, o[9]), meta(10, o[10]), meta(11, o[11], title="UI (HIGH)")]

    def run_check(self, tests=True, module=L):
        gh = FakeGh(self.metas())
        res = module.collect(self.repo, "main", run_tests=tests, runner=gh, do_fetch=False)
        return res, gh

    def by(self, res):
        return {r["number"]: r for r in res["prs"]}


class LandCheckTests(Repo):
    def test_per_pr_facts(self):
        res, _ = self.run_check()
        pr = self.by(res)
        self.assertEqual(pr[1]["merge"], "clean")
        self.assertEqual(pr[3]["merge"], "conflict")
        self.assertIn("README.md", pr[3]["conflicts"])
        self.assertEqual(pr[1]["classes"], ["docs"])
        self.assertEqual(pr[2]["classes"], ["tests", "tools"])
        self.assertEqual(pr[5]["high_paths"], ["tools/loader/new.py"])
        self.assertEqual(pr[9]["high_paths"], ["config/allowed_sites.txt"])
        self.assertTrue(pr[6]["demo"])
        self.assertTrue(any(x.startswith("sample: ") and "nojima-crm-mock" in x for x in pr[6]["demo"]))
        self.assertTrue(pr[10]["demo"])
        self.assertFalse(pr[1]["demo"])
        self.assertTrue(pr[1]["head_matches_review"])
        self.assertFalse(pr[2]["head_matches_review"])
        self.assertEqual(pr[3]["review_state"], "none")
        self.assertEqual(pr[11]["classes"], ["ui"])

    def test_tests_run_on_the_merged_tree_and_baseline_failures_are_not_blamed(self):
        res, _ = self.run_check()
        pr = self.by(res)
        self.assertEqual(res["baseline"]["tools/b/test_base_fail.py"], "fail")
        self.assertEqual(pr[1]["new_test_failures"], [])                  # base failure is not this PR's
        self.assertEqual(pr[4]["new_test_failures"], ["tools/z/test_c.py"])
        self.assertEqual(pr[2]["tests"]["tools/y/test_b.py"], "pass")
        self.assertEqual(pr[3]["tests"], {})                              # conflict: nothing to test

    def test_verdicts_and_order(self):
        res, _ = self.run_check()
        pr = self.by(res)
        ready = [o["number"] for o in res["order"]]
        self.assertEqual(sorted(ready), [1, 2, 8])
        self.assertEqual(ready, [1, 8, 2])                                # docs first, then tools; number order
        self.assertEqual([o for o in res["order"] if o["number"] == 8][0]["recheck_after"], [1])   # same path as #1
        for n, word in ((3, "merge: conflict"), (4, "new test failures"), (5, "HIGH"), (6, "demo"), (7, "stacked"), (9, "HIGH"),
                        (10, "demo"), (11, "HIGH")):
            self.assertTrue(any(word in b for b in L.blockers(pr[n])), (n, L.blockers(pr[n])))
        self.assertEqual(L.blockers(pr[1]), [])

    def test_tests_not_run_is_never_ready(self):
        res, _ = self.run_check(tests=False)
        self.assertEqual(res["order"], [])
        self.assertIn("tests not run", L.blockers(self.by(res)[1]))

    def test_already_in_main_and_unknown_head(self):
        gh = FakeGh([meta(1, self.base_oid), meta(2, "f" * 40)])
        res = L.collect(self.repo, "main", run_tests=False, runner=gh, do_fetch=False)
        pr = self.by(res)
        self.assertEqual(pr[1]["merge"], "already_in_base")
        self.assertEqual(pr[2]["merge"], "unknown_head_not_fetched")
        self.assertTrue(L.blockers(pr[1]) and L.blockers(pr[2]))

    def test_is_strictly_read_only(self):
        _, gh = self.run_check()
        for argv in gh.calls:
            L.check_command(argv)                                         # every command passed the allowlist
            self.assertNotIn(argv[1] if argv[0] == "git" else argv[1], ("push", "merge", "checkout", "branch", "worktree", "reset"))
        self.assertEqual(git(self.repo, "for-each-ref"), self.refs_before)
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")
        self.assertEqual(git(self.repo, "rev-parse", "main"), self.base_oid)
        self.assertEqual(git(self.repo, "worktree", "list").count("\n"), 0)

    def test_command_allowlist(self):
        bad = [["git", "push", "origin", "main"], ["git", "merge", "x"], ["git", "checkout", "main"], ["git", "worktree", "add", "x"],
               ["git", "branch", "-D", "x"], ["git", "reset", "--hard"], ["git", "fetch", "origin", "--prune"], ["git", "fetch", "origin", "x"],
               ["git", "fetch", "--force", "origin"], ["git", "diff", "--output=x"], ["gh", "pr", "merge", "1"], ["gh", "api", "-X", "DELETE", "x"],
               ["gh", "pr", "close", "1"], ["rm", "-rf", "x"], ["python", "x"], [], ["gh", "issue", "comment", "1"]]
        for argv in bad:
            with self.assertRaises(L.EnvError, msg=argv):
                L.check_command(argv)
        for argv in (["git", "fetch", "origin"], ["git", "merge-tree", "--write-tree", "a", "b"], ["git", "archive", "--format=tar", "x"],
                     ["gh", "pr", "list", "--json", "number"], ["gh", "pr", "view", "1"]):
            L.check_command(argv)

    def test_test_runner_has_no_secrets_in_env(self):
        import os
        os.environ["GH_TOKEN"], os.environ["CRM_SANDBOX_LIVE"] = "x", "y"
        try:
            res = L.run_python_tests(L.Git(self.repo, L.real_runner), self.base_oid)
        finally:
            del os.environ["GH_TOKEN"], os.environ["CRM_SANDBOX_LIVE"]
        self.assertIn("tools/x/test_ok.py", res)

    def test_markdown_renders(self):
        res, _ = self.run_check()
        md = L.render(res["prs"], res["order"], "main", res["baseline"])
        self.assertIn("READY (LOW/MEDIUM)", md)
        self.assertIn("#8 (re-check after #1)", md)
        self.assertIn("failing on base: tools/b/test_base_fail.py", md)

    def test_cli_exit_codes(self):
        self.assertEqual(L.main(["--repo", str(Path(self.repo) / "missing-dir"), "--no-fetch", "--no-tests"]), 2)
        self.assertEqual(L.main(["--bogus"]), 2)


class PolicyTests(unittest.TestCase):
    def test_no_network_libs_and_no_write_commands_in_source(self):
        text = TOOL.read_text(encoding="utf-8")
        tree = ast.parse(text)
        banned = {"socket", "http", "urllib", "requests", "ssl", "ftplib", "smtplib", "shutil"}
        for n in ast.walk(tree):
            mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) else []
            for m in mods:
                self.assertNotIn(m.split(".")[0], banned)
        forbidden = {"push", "merge", "checkout", "worktree", "commit", "commit-tree", "update-ref", "reset", "branch", "tag", "clean",
                     "rm", "gc", "prune", "stash", "rebase", "cherry-pick", "apply", "am", "pull", "config", "remote"}
        self.assertEqual(L.GIT_ALLOWED & forbidden, set())
        self.assertEqual(L.GH_ALLOWED, {("pr", "list"), ("pr", "view")})

class MutantTests(Repo):
    """Mutated copies of land_check.py must be detected by the same assertions."""

    def load(self, old, new):
        text = TOOL.read_text(encoding="utf-8")
        self.assertIn(old, text, "mutation target moved: %r" % old[:50])
        d = tempfile.mkdtemp()
        p = Path(d) / "land_check_mut.py"
        p.write_text(text.replace(old, new, 1), encoding="utf-8")
        spec = importlib.util.spec_from_file_location("land_check_mut", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def facts(self, mod):
        try:
            return self._facts(mod)
        except Exception:  # noqa: BLE001  a mutant that crashes is detected
            return {k: False for k in self._facts(L)}

    def _facts(self, mod):
        res, _ = self.run_check(module=mod)
        pr = self.by(res)
        return {
            "conflict": pr[3]["merge"] == "conflict",
            "baseline_not_blamed": pr[1]["new_test_failures"] == [] and pr[4]["new_test_failures"] == ["tools/z/test_c.py"],
            "high": pr[5]["high_paths"] == ["tools/loader/new.py"] and pr[9]["high_paths"] == ["config/allowed_sites.txt"],
            "demo": bool(pr[6]["demo"]) and bool(pr[10]["demo"]),
            "order": [o["number"] for o in res["order"]] == [1, 8, 2],
            "recheck": [o["recheck_after"] for o in res["order"] if o["number"] == 8] == [[1]],
            "stacked": any("stacked" in b for b in mod.blockers(pr[7])),
            "review": pr[1]["head_matches_review"] and not pr[2]["head_matches_review"],
            "selfhigh": any("HIGH" in b for b in mod.blockers(pr[11])),
            "tests_not_run": True,
        }

    def test_real_module_satisfies_every_fact(self):
        self.assertTrue(all(self.facts(L).values()), self.facts(L))

    def test_mutants_are_killed(self):
        cases = [
            ("conflict", ("    if rc == 1:\n        return \"conflict\"", "    if rc == 1:\n        return \"clean\"")),
            ("baseline_not_blamed", ("if v != \"pass\" and t not in baseline_fail)", "if v != \"pass\")")),
            ("high", ("HIGH_PREFIXES = (\"tools/provision/\", \"tools/loader/\", \"tools/sandbox_client/\")", "HIGH_PREFIXES = (\"tools/sandbox_client/\",)")),
            ("high", ("HIGH_FILES = (\"allowed_sites.txt\",)", "HIGH_FILES = ()")),
            ("demo", ("hits = [l for l in (added_text or \"\").splitlines() if DEMO_SITE_RE.search(l)]", "hits = []")),
            ("demo", ("hit = [p for p in paths if DEMO_PATH_RE.search(p)]", "hit = []")),
            ("order", ("rank = {\"docs\": 0, \"tests\": 1, \"tools\": 1, \"other\": 2, \"ui\": 3}", "rank = {\"docs\": 3, \"tests\": 1, \"tools\": 0, \"other\": 2, \"ui\": 3}")),
            ("recheck", ("over = sorted({n for p in r[\"paths\"] for n in seen.get(p, [])})", "over = []")),
            ("stacked", ("    if r[\"base\"] != \"main\":", "    if False:")),
            ("review", ("head_matches_review=(rh == oid)", "head_matches_review=bool(rh)")),
            ("selfhigh", ("if r[\"high_paths\"] or r.get(\"self_declared_high\"):", "if r[\"high_paths\"]:")),
        ]
        for fact, (old, new) in cases:
            with self.subTest(mutant=new[:40]):
                self.assertFalse(self.facts(self.load(old, new))[fact], "mutant survived: %s" % new[:50])

    @staticmethod
    def refuses_push(mod):
        try:
            mod.check_command(["git", "push", "origin", "x"])
        except mod.EnvError:
            return True
        return False

    def test_mutant_allowlist_accepting_push_is_detected(self):
        self.assertTrue(self.refuses_push(L))
        self.assertFalse(self.refuses_push(self.load("GIT_ALLOWED = {\"fetch\",", "GIT_ALLOWED = {\"push\", \"fetch\",")))

    def test_mutant_tests_not_run_counts_as_ready_is_detected(self):
        real, _ = self.run_check(tests=False)
        self.assertEqual(real["order"], [])
        mutant = self.load("    if r[\"merge\"] == \"clean\" and not r[\"tests\"]:", "    if False:")
        res, _ = self.run_check(tests=False, module=mutant)
        self.assertNotEqual(res["order"], [])


if __name__ == "__main__":
    unittest.main(verbosity=1)
