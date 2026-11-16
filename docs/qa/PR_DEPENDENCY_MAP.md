# Open PR dependency map (#5 to #11)

Snapshot taken 2026-11-16 using read-only `gh pr view`, `git merge-base`, `git diff` and `git merge-tree` against `origin/*`. No PR was merged, rebased, retargeted or modified. All seven are DRAFT and report MERGEABLE/CLEAN against their own base. Re-run before merging; branches move.

## Branches, bases, commits

| PR | Head branch | Base | Commits ahead of main | Notes |
|---|---|---|---|---|
| #5 | `issue-4-demo-package` | main | 1 | Independent |
| #6 | `feat/dashboard-mvp` | main | 3 | Root of the stack |
| #8 | `home/v3-refresh-guard-20261113` | `feat/dashboard-mvp` | 4 | Stacked on #6 |
| #7 | `home/dashboard-demo-20261117` | `feat/dashboard-mvp` | 4 | Stacked on #6 |
| #9 | `lane-c-20261115` | main | 5 | Base says main, but branch contains the tips of #6 and #7 |
| #10 | `lane-a-20261115` | `home/dashboard-demo-20261117` | 6 | Stacked on #7 (and thus #6) |
| #11 | `lane-b-20261115` | `home/dashboard-demo-20261117` | 5 | Stacked on #7 (and thus #6) |

All branches fork from main at `b249d03`. Ancestry checks: #7, #8 contain #6; #9, #10, #11 contain #7; #9 does not contain #8, #10 or #11.

## Files changed per PR (versus its own base)

| PR | Files |
|---|---|
| #5 | `docs/DEMO_2026-11-13.md` |
| #6 | `data/customers.csv`, `docs/DATA_DIFF_TOYAMA.md`, `docs/MVP_PLAN_2026-11-17.md`, `docs/V3_TEST_2026-11-13.txt`, `tools/build_v3.ps1`, v3 xlsx (binary) |
| #7 | `docs/DEMO_SCRIPT_UPDATE_DRAFT_2026-11-17.md`, `docs/V3_DEPLOY_RUNBOOK.md` |
| #8 | `tools/build_v3.ps1`, `tools/refresh_guard.ps1`, `tools/test_refresh_guard.ps1` |
| #9 (vs main) | all of #6 and #7, plus `docs/home_integration/{FILE_VIEWER_EMBED,HOME_EDIT_PLAN,HOME_QA_STATUS}.md`. Unique work: the 3 `home_integration` docs |
| #10 | `docs/V3_DEPLOY_RUNBOOK.md` (modified), `docs/deploy/{PO_UPLOAD_STEPS,V3_DEPLOY_MANIFEST,V3_VERIFIED_TEST_2026-11-15}`, `deploy/v3_candidate/*.xlsx`, `deploy/v3_verified/*.xlsx` (binary) |
| #11 | `docs/demo/DEMO_SCRIPT_2026-11-17_INTEGRATED.md`, `docs/e2e/E2E_CHECKLIST_6LINKS.md`, `docs/e2e/HOME_RESTORE_POINTS.md` |

## File overlaps

| File | PRs | Assessment |
|---|---|---|
| `tools/build_v3.ps1` | #6 (adds), #8 (edits +9 lines), #9 (carries #6 version) | Overlap, but #8 builds on #6; #9 carries the unchanged #6 content. Merge-tree clean |
| `docs/V3_DEPLOY_RUNBOOK.md` | #7 (adds), #9 (carries #7 copy), #10 (edits) | #10 edits the #7 version; #9 holds the identical #7 version. Clean if #7 is merged before #10, and #9 does not alter it |
| `data/customers.csv`, `docs/DATA_DIFF_TOYAMA.md`, `docs/MVP_PLAN_*`, `docs/V3_TEST_*`, v3 xlsx | #6, #9 | #9 duplicates #6 via shared commits (not copies); no content divergence |
| `docs/DEMO_SCRIPT_UPDATE_DRAFT_2026-11-17.md` | #7, #9 | Same commit in both |
| `docs/DEMO_2026-11-13.md` | #5 only | No overlap |
| `docs/home_integration/*`, `docs/e2e/*`, `docs/demo/*`, `docs/deploy/*`, `deploy/*` | single PR each | No overlap |

## Conflict checks

- Each PR versus current main: `git merge-tree --write-tree` reports no conflicts for #5, #6, #7, #8, #9, #10, #11.
- Pairwise tips tested clean: #9+#8, #9+#10, #9+#11, #8+#7, #10+#8, #10+#11, #9+#5, #8+#5.
- Binary files: the v3 xlsx exists in #6/#9 (root), and as copies under `deploy/` in #10 (about the same file, 3 copies in the repo). Binary files cannot be merged; avoid parallel edits to them.

## Risks

1. Stacked bases: #7 and #8 target `feat/dashboard-mvp`, #10 and #11 target `home/dashboard-demo-20261117`. Merging a base PR with "squash" or "rebase" rewrites commits and makes the stacked PRs show duplicated commits and possible conflicts. Prefer merge commits, or retarget each dependent PR to main after its base lands.
2. #9 is based on main but duplicates #6 and #7 history. If #6 or #7 gets new commits, #9 goes stale; if #9 merges first it effectively lands #6 and #7 content without their review.
3. Deleting a base branch on merge auto-closes (or retargets) stacked PRs; check GitHub's retarget before deleting `feat/dashboard-mvp` and `home/dashboard-demo-20261117`.
4. `docs/V3_DEPLOY_RUNBOOK.md` can drift between #7 and #10 if either is updated later.
5. #10 adds large binary xlsx copies into `deploy/`; review size and whether three copies are wanted.

## Proposed merge order

1. #5 (independent, docs only).
2. #6 (root of the stack: data, plan, build_v3, v3 xlsx). Use a merge commit.
3. #8 (refresh guard, builds on #6; retarget to main after #6 if needed).
4. #7 (runbook and demo draft; builds on #6).
5. #9 (after #6 and #7 land, only the 3 `home_integration` docs remain; consider retargeting/rebasing it so its diff shows only those).
6. #11 (docs, depends only on #7).
7. #10 (touches the runbook and binary deploy files; last so its runbook edit applies on top of #7 and #11 context is settled).

Between steps run: `gh pr view <n> --json mergeable,mergeStateStatus` and re-check `git merge-tree`. #11 and #10 are interchangeable; #10 goes last because of binary files and the Excel deploy being a manual PO step.

All PRs are DRAFT, so each must be marked ready for review by the owner first. This document does not change that.
