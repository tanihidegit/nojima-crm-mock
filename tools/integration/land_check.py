#!/usr/bin/env python3
"""Read-only PR landing check (Issue #60 / #22). For every open PR it reports, against the CURRENT origin/main:

  * does it merge cleanly (git merge-tree, no working tree, no refs, no commits written)
  * the result of ALL python tests run on the merged tree (only failures NEW compared with origin/main count)
  * PR head vs reviewed head (latest review commit)
  * touched-path classes (docs / tests / tools / ui / HIGH areas) and whether it touches the old demo site
and derives the LOW/MEDIUM merge-ready list with an order. It never merges, pushes, checks out, fetches PR refs
into branches, deletes anything or contacts any SharePoint tenant. External commands are limited to an allowlist
(read-only git subcommands, `git fetch origin`, `gh pr list/view`).

  python tools/integration/land_check.py [--repo DIR] [--base origin/main] [--no-tests] [--only 45,46] [--json out.json]

Exit codes: 0 report produced, 2 environment/usage error.
"""
import argparse
import concurrent.futures
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

HIGH_PREFIXES = ("tools/provision/", "tools/loader/", "tools/sandbox_client/")
HIGH_FILES = ("allowed_sites.txt",)
DEMO_SITE_RE = re.compile(r"sharepoint\.com/sites/nojima-crm-mock(?![A-Za-z0-9_-])", re.I)
DEMO_PATH_RE = re.compile(r"(^|/)(dashboard|demo)[^/]*|\.(xlsx|xlsm|pbix)$|(^|/)v3[^/]*", re.I)
TEST_RE = re.compile(r"(^|/)(test_[^/]*\.py|tests/test_[^/]*\.py)$")
GIT_ALLOWED = {"fetch", "merge-tree", "archive", "diff", "ls-tree", "rev-parse", "cat-file", "merge-base", "log", "show", "rev-list"}
GH_ALLOWED = {("pr", "list"), ("pr", "view")}
TEST_TIMEOUT = 120
MAX_DIFF_BYTES = 8 * 1024 * 1024
SAFE_ENV_KEYS = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "COMSPEC", "PATHEXT", "WINDIR", "HOME", "USERPROFILE", "LANG", "LC_ALL")


class EnvError(Exception):
    pass


# ------------------------------------------------------------------ guarded command runner
def check_command(argv):
    """Refuse everything that is not a read-only git/gh call. Raises EnvError."""
    if not argv or argv[0] not in ("git", "gh") or not all(type(a) is str for a in argv):
        raise EnvError("COMMAND_NOT_ALLOWED")
    if argv[0] == "git":
        args = list(argv[1:])
        sub = next((a for a in args if not a.startswith("-")), None)
        if sub not in GIT_ALLOWED:
            raise EnvError("COMMAND_NOT_ALLOWED")
        if sub == "fetch" and (len(args) != 2 or args[1] != "origin"):
            raise EnvError("COMMAND_NOT_ALLOWED")           # only a plain `git fetch origin`
        if any(a in ("--delete", "-d", "--force", "-f", "--prune", "--output") or a.startswith("--output=") for a in args):
            raise EnvError("COMMAND_NOT_ALLOWED")
    else:
        if tuple(argv[1:3]) not in GH_ALLOWED:
            raise EnvError("COMMAND_NOT_ALLOWED")


def real_runner(argv, cwd, timeout=120, text=True):
    check_command(argv)
    try:
        p = subprocess.run(argv, cwd=cwd, capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        raise EnvError("COMMAND_FAILED") from None
    return p.returncode, p.stdout, p.stderr


class Git:
    def __init__(self, repo, runner=real_runner):
        self.repo, self.runner = str(repo), runner

    def run(self, *args, ok=(0,), text=True, gh=False):
        rc, out, err = self.runner((["gh"] if gh else ["git"]) + list(args), self.repo)
        if rc not in ok:
            raise EnvError("COMMAND_FAILED")
        return out.decode("utf-8", "replace") if text else out

    def rc(self, *args):
        rc, _, _ = self.runner(["git"] + list(args), self.repo)
        return rc


# ------------------------------------------------------------------ classification
def classify_paths(paths):
    classes, high = set(), []
    for p in paths:
        low = p.lower()
        if any(p.startswith(x) for x in HIGH_PREFIXES) or os.path.basename(p) in HIGH_FILES:
            high.append(p)
        if TEST_RE.search(p) or "/tests/" in low:
            classes.add("tests")
        elif low.startswith("docs/") or low.endswith(".md"):
            classes.add("docs")
        elif low.startswith("tools/"):
            classes.add("tools")
        elif low.endswith((".html", ".css", ".js")) or low.startswith(("ui/", "home/", "web/")):
            classes.add("ui")
        else:
            classes.add("other")
    return sorted(classes), sorted(high)


def demo_reasons(paths, added_text):
    reasons = []
    hits = [l for l in (added_text or "").splitlines() if DEMO_SITE_RE.search(l)]
    if hits:
        reasons.append("%d added line(s) mention the old demo site URL (a mention is not a connection: read the sample)" % len(hits))
        reasons.append("sample: " + hits[0].strip()[:120])
    hit = [p for p in paths if DEMO_PATH_RE.search(p)]
    if hit:
        reasons.append("touches demo-looking paths: " + ", ".join(sorted(hit)[:5]))
    return reasons


# ------------------------------------------------------------------ per-PR analysis
def merge_status(git, base, oid):
    if git.rc("merge-base", "--is-ancestor", oid, base) == 0:
        return "already_in_base", None, []
    rc, out, _ = git.runner(["git", "merge-tree", "--write-tree", "--name-only", "--no-messages", base, oid], git.repo)
    lines = out.decode("utf-8", "replace").splitlines()
    tree = lines[0].strip() if lines else None
    if rc == 0 and tree and re.fullmatch(r"[0-9a-f]{40,64}", tree):
        return "clean", tree, []
    if rc == 1:
        return "conflict", None, sorted({l for l in lines[1:] if l.strip()})[:20]
    raise EnvError("MERGE_TREE_FAILED")


def run_python_tests(git, tree, timeout=TEST_TIMEOUT, workers=4):
    """Extract `tree` (git archive, no worktree) into a temp dir and run every python test file, in a minimal
    environment (no tokens). Returns {relative_test_path: 'pass'|'fail'|'timeout'}."""
    data = git.run("archive", "--format=tar", tree, text=False)
    results = {}
    with tempfile.TemporaryDirectory(prefix="land_check_") as tmp:
        with tarfile.open(fileobj=io.BytesIO(data)) as tf:
            try:
                tf.extractall(tmp, filter="data")
            except TypeError:
                raise EnvError("TAR_FILTER_UNSUPPORTED") from None
        tests = sorted(str(p.relative_to(tmp)).replace("\\", "/") for p in Path(tmp).rglob("test_*.py") if TEST_RE.search(p.relative_to(tmp).as_posix()))
        env = {k: os.environ[k] for k in SAFE_ENV_KEYS if k in os.environ}
        env.update({"PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"})

        def one(rel):
            try:
                r = subprocess.run([sys.executable, "-I", rel], cwd=tmp, env=env, capture_output=True, timeout=timeout)
            except subprocess.TimeoutExpired:
                return rel, "timeout"
            return rel, "pass" if r.returncode == 0 else "fail"

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            for rel, res in ex.map(one, tests):
                results[rel] = res
    return results


def reviewed_head(meta):
    revs = [r for r in (meta.get("reviews") or []) if (r.get("commit") or {}).get("oid")]
    if not revs:
        return None, "none"
    last = sorted(revs, key=lambda r: r.get("submittedAt") or "")[-1]
    state = last.get("state", "")
    return last["commit"]["oid"], state


def analyze(git, base, meta, baseline_fail, run_tests):
    oid, num = meta["headRefOid"], meta["number"]
    r = {"number": num, "title": meta["title"], "branch": meta["headRefName"], "base": meta["baseRefName"], "draft": bool(meta.get("isDraft")),
         "head": oid}
    if git.rc("cat-file", "-e", oid + "^{commit}") != 0:
        r.update(merge="unknown_head_not_fetched", paths=[], classes=[], high_paths=[], demo=[], tests={}, new_test_failures=[],
                 review_head=None, review_state="none", head_matches_review=False)
        return r
    paths = [p for p in git.run("diff", "--name-only", "-z", base + "..." + oid).split("\0") if p]
    diff_text = git.run("diff", "-U0", "--no-color", base + "..." + oid)[:MAX_DIFF_BYTES]
    added = "\n".join(l[1:] for l in diff_text.splitlines() if l.startswith("+") and not l.startswith("+++"))
    classes, high = classify_paths(paths)
    st, tree, conflicts = merge_status(git, base, oid)
    rh, rstate = reviewed_head(meta)
    r.update(merge=st, conflicts=conflicts, paths=paths, classes=classes, high_paths=high, demo=demo_reasons(paths, added),
             self_declared_high=bool(re.search(r"\bHIGH\b", meta["title"])), review_head=rh, review_state=rstate,
             head_matches_review=(rh == oid), tests={}, new_test_failures=[])
    if run_tests and st == "clean":
        res = run_python_tests(git, tree)
        r["tests"] = res
        r["new_test_failures"] = sorted(t for t, v in res.items() if v != "pass" and t not in baseline_fail)
    return r


def blockers(r):
    b = []
    if r["base"] != "main":
        b.append("stacked on %s (land the base first)" % r["base"])
    if r["merge"] == "already_in_base":
        b.append("already in main")
    elif r["merge"] != "clean":
        b.append("merge: " + r["merge"])
    if r["high_paths"] or r.get("self_declared_high"):
        b.append("HIGH area (independent review required)")
    if r["demo"]:
        b.append("old demo site related")
    if r["new_test_failures"]:
        b.append("new test failures: " + ", ".join(r["new_test_failures"]))
    if r["merge"] == "clean" and not r["tests"]:
        b.append("tests not run")
    return b


def plan(records):
    """LOW/MEDIUM merge-ready PRs in landing order: docs-only first, then tests/tools, then ui; smaller PR number first.
    Overlapping touched paths between two ready PRs are flagged: the later one must be re-checked after the earlier lands."""
    ready = [r for r in records if not blockers(r)]
    rank = {"docs": 0, "tests": 1, "tools": 1, "other": 2, "ui": 3}
    ready.sort(key=lambda r: (max(rank.get(c, 2) for c in r["classes"]) if r["classes"] else 0, r["number"]))
    out, seen = [], {}
    for r in ready:
        over = sorted({n for p in r["paths"] for n in seen.get(p, [])})
        out.append({"number": r["number"], "recheck_after": over})
        for p in r["paths"]:
            seen.setdefault(p, []).append(r["number"])
    return out


def render(records, order, base, baseline):
    bad = sorted(t for t, v in baseline.items() if v != "pass")
    L = ["# PR landing check", "", "base: `%s`; python test files run on base: %d, failing on base: %s" % (base, len(baseline), ", ".join(bad) or "none"), ""]
    L.append("| PR | draft | merge | classes | HIGH | demo | new test failures | review==head | verdict |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for r in records:
        b = blockers(r)
        L.append("| #%d %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["number"], r["title"][:48].replace("|", "/"), "y" if r["draft"] else "n", r["merge"], ",".join(r["classes"]),
            "yes" if r["high_paths"] or r.get("self_declared_high") else "no", "yes" if r["demo"] else "no",
            len(r["new_test_failures"]) if r["tests"] else "n/a", "yes" if r["head_matches_review"] else ("no" if r["review_head"] else "none"),
            "READY (LOW/MEDIUM)" if not b else "; ".join(b)))
    L += ["", "## Merge-ready LOW/MEDIUM, in order", ""]
    L += ["%d. #%d%s" % (i + 1, o["number"], (" (re-check after #%s)" % ", #".join(map(str, o["recheck_after"]))) if o["recheck_after"] else "")
          for i, o in enumerate(order)] or ["(none)"]
    return "\n".join(L) + "\n"


def collect(repo, base="origin/main", run_tests=True, only=None, runner=real_runner, do_fetch=True):
    git = Git(repo, runner)
    if do_fetch:
        git.run("fetch", "origin")
    base_sha = git.run("rev-parse", base).strip()
    fields = "number,title,headRefName,headRefOid,baseRefName,isDraft,reviews"
    metas = json.loads(git.run("pr", "list", "--state", "open", "--limit", "200", "--json", fields, gh=True))
    if only:
        metas = [m for m in metas if m["number"] in only]
    metas.sort(key=lambda m: m["number"])
    baseline = {}
    if run_tests:
        baseline = run_python_tests(git, base_sha)
    bfail = {t for t, v in baseline.items() if v != "pass"}
    records = [analyze(git, base_sha, m, bfail, run_tests) for m in metas]
    return {"base": base, "baseSha": base_sha, "baseline": baseline, "prs": records, "order": plan(records)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read-only PR landing check")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--no-tests", action="store_true")
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--json", dest="json_out")
    try:
        a = ap.parse_args(sys.argv[1:] if argv is None else argv)
        only = {int(x) for x in a.only.split(",") if x} or None
        res = collect(a.repo, a.base, not a.no_tests, only, do_fetch=not a.no_fetch)
    except (EnvError, ValueError, SystemExit, json.JSONDecodeError, KeyError) as e:
        print("ERROR %s" % (e if isinstance(e, EnvError) else "BAD_INPUT_OR_ENV"))
        return 2
    if a.json_out:
        Path(a.json_out).write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    sys.stdout.reconfigure(encoding="utf-8")
    print(render(res["prs"], res["order"], res["base"], res["baseline"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
