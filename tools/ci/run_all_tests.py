"""Run every offline test suite in the repo and print a counts-only summary.

Stdlib only, cross-platform. No network, no secrets, no SharePoint/M365 access.

Integrated-tree mode: exit 0 only if every suite exists, passes, and nothing was skipped
unexpectedly. A missing suite is a failure (the PR that provides it has not landed yet) unless
--allow-missing is given. A skipped test is never a silent pass:
  * a suite not marked allow_skip that skips anything FAILS;
  * an allow_skip suite (the headless-browser karte test) is reported as SKIP in the summary with
    its skipped count and a WARNING line; exit stays 0 unless --strict-skips (then exit 3).
"""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SUITES = [  # (name, path[, allow_skip])
    ("provision", "tools/provision/test_provision.py"),
    ("seed", "tools/seed/test_seed.py"),
    ("integrity", "tools/integrity/test_referential_integrity.py"),
    ("views", "tools/specs/test_views_spec.py"),
    ("e2e", "tools/e2e/test_check_plan_refs.py"),
    ("loader", "tools/loader_spec/test_check_loader_spec.py"),
    ("readiness", "tools/readiness/test_sandbox_readiness.py"),
    ("e2e_record", "tools/e2e_record/test_record.py"),
    ("dq", "tools/dq/test_validate_seed.py"),
    ("loader_impl", "tools/loader/tests/test_loader.py"),
    ("views_gen", "tools/views_gen/tests/test_views_gen.py"),
    ("migrate", "tools/migrate/test_excel_v2_to_seed.py"),
    # needs a headless Edge/Chrome for part of its tests; may skip those (reported, never silent)
    ("karte", "mock/customer_karte/test_karte.py", True),
]


def run_suite(path):
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.run(
        [sys.executable, "-I", str(ROOT / path)],
        cwd=ROOT, env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=600,
    )
    out = proc.stdout + proc.stderr
    m = re.search(r"^Ran (\d+) tests?", out, re.M)
    sk = re.search(r"^(?:OK|FAILED) \(.*?skipped=(\d+)", out, re.M)
    skipped = int(sk.group(1)) if sk else len(re.findall(r"^SKIP\b", out, re.M))
    return proc.returncode, (int(m.group(1)) if m else None), skipped, out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--allow-missing", action="store_true",
                    help="report suites whose file is absent as SKIP (partial checkouts)")
    ap.add_argument("--strict-skips", action="store_true",
                    help="exit 3 if any allow_skip suite skipped tests")
    args = ap.parse_args()

    failed, skipped_suites, rows = 0, 0, []
    for entry in SUITES:
        name, path = entry[0], entry[1]
        allow_skip = len(entry) > 2 and entry[2]
        if not (ROOT / path).is_file():
            if args.allow_missing:
                skipped_suites += 1
                rows.append((name, "SKIP", "missing"))
            else:
                failed += 1
                rows.append((name, "FAIL", "missing (dependent PR not merged?)"))
            continue
        try:
            rc, n, skipped, out = run_suite(path)
        except subprocess.TimeoutExpired:
            failed += 1
            rows.append((name, "FAIL", "timeout"))
            continue
        detail = f"{n} tests" if n is not None else "script check"
        if rc != 0:
            failed += 1
            rows.append((name, "FAIL", f"{detail}, exit={rc}"))
            print(f"--- {name}: last output lines ---")
            print("\n".join(out.strip().splitlines()[-15:]))
        elif skipped and not allow_skip:
            failed += 1
            rows.append((name, "FAIL", f"{detail}, {skipped} UNEXPECTED skipped"))
        elif skipped:
            skipped_suites += 1
            rows.append((name, "SKIP", f"{detail}, {skipped} skipped (browser/env unavailable)"))
        else:
            rows.append((name, "PASS", detail))

    print("suite        result  detail")
    for name, res, detail in rows:
        print(f"{name:<12} {res:<7} {detail}")
    passed = sum(r[1] == "PASS" for r in rows)
    print(f"summary: {passed}/{len(rows)} suites passed, {skipped_suites} with skips, {failed} failed")
    if skipped_suites:
        print("WARNING: skipped tests are NOT verified; run where Edge/Chrome is available "
              "(or set CRM_TEST_BROWSER). Use --strict-skips to fail on this.")
    if failed:
        return 1
    if skipped_suites and args.strict_skips:
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
