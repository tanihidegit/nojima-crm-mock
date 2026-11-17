#!/usr/bin/env python3
"""Reference checker for the sandbox E2E plan documents (stdlib only, read-only).

Verifies that
  * every repo path mentioned in the plan documents exists in this checkout or
    in one of the referenced PR branches (origin/<branch>) or origin/main,
  * every `| #N | `path` |` ownership row names a path that exists in PR #N's
    branch (or in origin/main once that PR is merged),
  * every PR/Issue number mentioned is a known number, and "PR #N" only names PRs,
  * the PRs covered by the dependency map do not touch the same files,
  * the documents contain no local absolute paths.

It only runs local git commands (rev-parse, ls-tree, diff --name-only). It never
touches the network. If the referenced branches are not available locally it
prints SKIP and exits 0 (use --strict to exit 2 instead).

Usage: python -I tools/e2e/check_plan_refs.py [--strict]
"""
import itertools
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

DOCS = [
    "docs/impl/E2E_SANDBOX_TEST_PLAN.md",
    "docs/impl/SYNTHETIC_VERIFICATION_CONDITIONS.md",
    "docs/impl/DEPENDENCY_AND_CONSENT_MAP.md",
]

# PR number -> head branch (see DEPENDENCY_AND_CONSENT_MAP.md section 1).
PR_BRANCH = {
    15: "data/model-design-20261116",
    16: "ux/home-draft-20261117",
    17: "qa/synthetic-1000-20261116",
    18: "ui/home-mock-20261117",
    20: "ui/home-v2-20261117",
    21: "ui/customer-karte-20261117",
    23: "impl/feasibility-20261117",
    24: "impl/provisioning-20261117",
    25: "impl/data-decisions-20261117",
}
# Stacked PRs from Issue #4 (mentioned as a note only; not branch-checked).
NOTE_PRS = {5, 6, 7, 8, 9, 10, 11}
THIS_PR_BRANCH = "impl/e2e-plan-20261117"
ISSUES = {1, 4, 12, 13, 14, 19, 22}
STACK_BASE = {20: 18}  # PR #20 is stacked on PR #18's branch
REQUIRED_IN_MAP = {15, 16, 17, 18, 20, 21, 23, 24, 25}

PATH_RE = re.compile(
    r"(?<![\w/.\-])((?:docs|tools|provisioning|data|mock|evidence|backup)/"
    r"[\w.\-/]+\.(?:md|py|ps1|json|csv|txt|html|xlsx|jsonl))")
OWN_ROW_RE = re.compile(r"^\|\s*#(\d+)\s*\|\s*`([^`]+)`\s*\|", re.M)
PR_REF_RE = re.compile(r"\bPR\s*#(\d+)")
NUM_REF_RE = re.compile(r"(?<![\w&])#(\d+)\b")
ABS_PATH_RE = re.compile(r"[A-Za-z]:\\|/Users/|/c/Users|/home/[a-z]|\\Users\\")


def git(*args):
    r = subprocess.run(["git", "-C", str(REPO)] + list(args),
                       capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout


def ref_ok(ref):
    return git("rev-parse", "--verify", "--quiet", ref + "^{commit}")[0] == 0


def branches_available():
    """Return (ok, missing_refs)."""
    refs = ["origin/main"] + ["origin/" + b for b in PR_BRANCH.values()]
    missing = [r for r in refs if not ref_ok(r)]
    return (not missing), missing


def tree_files(ref):
    rc, out = git("ls-tree", "-r", "--name-only", ref)
    return set(out.splitlines()) if rc == 0 else set()


def extract_paths(text):
    seen = []
    for m in PATH_RE.finditer(text):
        p = m.group(1)
        if p not in seen:
            seen.append(p)
    return seen


def is_generated_or_placeholder(path):
    return "/out/" in path or "<" in path or ">" in path


def extract_ownership_rows(text):
    return [(int(n), p) for n, p in OWN_ROW_RE.findall(text) if PATH_RE.fullmatch(p)]


def extract_numbers(text):
    return sorted({int(n) for n in NUM_REF_RE.findall(text)})


def extract_pr_only_refs(text):
    return sorted({int(n) for n in PR_REF_RE.findall(text)})


def has_local_abs_path(text):
    return bool(ABS_PATH_RE.search(text))


def read_doc(rel):
    return (REPO / rel).read_text(encoding="utf-8")


def check_paths(docs_text, trees):
    """Return list of (doc, path) not found anywhere."""
    missing = []
    for doc, text in docs_text.items():
        for p in extract_paths(text):
            if is_generated_or_placeholder(p):
                continue
            if (REPO / p).exists():
                continue
            if any(p in t for t in trees.values()):
                continue
            missing.append((doc, p))
    return missing


def check_ownership(docs_text, trees):
    errors = []
    for doc, text in docs_text.items():
        for pr, path in extract_ownership_rows(text):
            br = PR_BRANCH.get(pr)
            if br is None:
                errors.append("%s: ownership row names unknown PR #%d" % (doc, pr))
                continue
            if path not in trees[br] and path not in trees["main"]:
                errors.append("%s: %s is not in PR #%d (%s) nor main" % (doc, path, pr, br))
    return errors


def check_numbers(docs_text):
    known = set(PR_BRANCH) | NOTE_PRS | ISSUES
    errors = []
    for doc, text in docs_text.items():
        for n in extract_numbers(text):
            if n not in known:
                errors.append("%s: unknown number #%d" % (doc, n))
        for n in extract_pr_only_refs(text):
            if n in ISSUES:
                errors.append("%s: 'PR #%d' but #%d is an Issue" % (doc, n, n))
            elif n not in set(PR_BRANCH) | NOTE_PRS:
                errors.append("%s: 'PR #%d' is not a known PR" % (doc, n))
    return errors


def changed_files(pr):
    base = "origin/" + PR_BRANCH[STACK_BASE[pr]] if pr in STACK_BASE else "origin/main"
    rc, out = git("diff", "--name-only", base + "..." + "origin/" + PR_BRANCH[pr])
    return set(out.splitlines()) if rc == 0 else set()


def check_overlaps():
    files = {pr: changed_files(pr) for pr in PR_BRANCH}
    # a PR stacked on another changes only its own delta, so compare deltas
    out = []
    for a, b in itertools.combinations(sorted(PR_BRANCH), 2):
        o = files[a] & files[b]
        if o:
            out.append((a, b, sorted(o)))
    return out


def run(strict=False, out=print):
    ok, missing = branches_available()
    if not ok:
        out("SKIP: referenced branches not available locally: %s" % ", ".join(missing))
        out("      run 'git fetch origin' first. Nothing was checked.")
        return 2 if strict else 0
    docs_text = {d: read_doc(d) for d in DOCS}
    trees = {pr: tree_files("origin/" + br) for pr, br in PR_BRANCH.items()}
    trees = {br: trees[pr] for pr, br in PR_BRANCH.items()}
    trees["main"] = tree_files("origin/main")
    failures = []
    paths = {d: [p for p in extract_paths(t) if not is_generated_or_placeholder(p)]
             for d, t in docs_text.items()}
    for d, ps in paths.items():
        out("%s: %d distinct repo paths referenced" % (d, len(ps)))
    for doc, p in check_paths(docs_text, trees):
        failures.append("missing path: %s (in %s)" % (p, doc))
    rows = sum(len(extract_ownership_rows(t)) for t in docs_text.values())
    out("ownership rows checked: %d" % rows)
    failures += check_ownership(docs_text, trees)
    failures += check_numbers(docs_text)
    nums = sorted({n for t in docs_text.values() for n in extract_numbers(t)})
    out("numbers referenced: %s" % ", ".join("#%d" % n for n in nums))
    mapped = {n for n in extract_numbers(docs_text["docs/impl/DEPENDENCY_AND_CONSENT_MAP.md"])}
    for n in sorted(REQUIRED_IN_MAP - mapped):
        failures.append("dependency map does not mention PR #%d" % n)
    for n in sorted(NOTE_PRS - mapped):
        failures.append("dependency map does not mention stacked PR #%d" % n)
    ov = check_overlaps()
    out("pairwise overlapping files among %d PRs: %d" % (len(PR_BRANCH), len(ov)))
    for a, b, o in ov:
        failures.append("overlap #%d/#%d: %s" % (a, b, ", ".join(o)))
    for d, t in docs_text.items():
        if has_local_abs_path(t):
            failures.append("local absolute path found in %s" % d)
    if failures:
        for f in failures:
            out("FAIL: " + f)
        return 1
    out("OK: all references resolve")
    return 0


if __name__ == "__main__":
    sys.exit(run(strict="--strict" in sys.argv[1:]))
