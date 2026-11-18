# land_check — read-only PR landing check (Issue #60 / #22)

```
python tools/integration/land_check.py [--base origin/main] [--only 45,46] [--no-tests] [--no-fetch] [--json out.json]
```

For every open PR, against the current `origin/main`: clean-merge (git merge-tree; no worktree, no refs, no commits), results of every
python test file run on the merged tree (extracted with `git archive` into a temp dir, token-free environment; only failures that are NEW
compared with the same tests on `origin/main` count), PR head vs latest GitHub review commit, path classes (docs/tests/tools/ui/other),
HIGH areas (`tools/provision`, `tools/loader`, `tools/sandbox_client`, any `allowed_sites.txt`, or `HIGH` in the title), and old-demo-site
signals (URL mention in added lines, or demo-looking paths). It prints a table and a LOW/MEDIUM merge-ready order (docs first, then
tests/tools, then UI; PRs that touch the same path are flagged "re-check after #N"). It never merges, pushes, checks out or deletes;
external commands are limited to an allowlist (read-only git, `git fetch origin`, `gh pr list/view`) and tested.

Limits: only python tests are run (PowerShell tests are not); `review==head` reads GitHub review objects only (comment-style reviews show
"none"); a demo-site flag can be a mere mention (the sample line is in the JSON `demo` field) and is deliberately conservative; overlap
between two ready PRs is path-based, not a simulated sequential merge. A "stacked" PR (base != main) is never listed as ready.
Tests: `python -I tools/integration/tests/test_land_check.py` (throwaway git repo + mutation checks).
