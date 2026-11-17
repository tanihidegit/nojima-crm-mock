"""Run every offline test suite in the repo and print a counts-only summary.

Stdlib only, cross-platform. No network, no secrets, no SharePoint/M365 access.
Exit 0 only if every suite exists and passes. A missing suite is a failure
(the PR that provides it has not landed yet) unless --allow-missing is given.
"""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SUITES = [
    ("provision", "tools/provision/test_provision.py"),
    ("seed", "tools/seed/test_seed.py"),
    ("integrity", "tools/integrity/test_referential_integrity.py"),
    ("views", "tools/specs/test_views_spec.py"),
    ("e2e", "tools/e2e/test_check_plan_refs.py"),
    ("loader", "tools/loader_spec/test_check_loader_spec.py"),
    ("readiness", "tools/readiness/test_sandbox_readiness.py"),
    ("e2e_record", "tools/e2e_record/test_record.py"),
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
    return proc.returncode, (int(m.group(1)) if m else None), out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--allow-missing", action="store_true",
                    help="skip suites whose file is absent (partial checkouts)")
    args = ap.parse_args()

    failed, rows = 0, []
    for name, path in SUITES:
        if not (ROOT / path).is_file():
            if args.allow_missing:
                rows.append((name, "SKIP", "missing"))
            else:
                failed += 1
                rows.append((name, "FAIL", "missing (dependent PR not merged?)"))
            continue
        try:
            rc, n, out = run_suite(path)
        except subprocess.TimeoutExpired:
            failed += 1
            rows.append((name, "FAIL", "timeout"))
            continue
        detail = f"{n} tests" if n is not None else "script check"
        if rc == 0:
            rows.append((name, "PASS", detail))
        else:
            failed += 1
            rows.append((name, "FAIL", f"{detail}, exit={rc}"))
            print(f"--- {name}: last output lines ---")
            print("\n".join(out.strip().splitlines()[-15:]))

    print("suite        result  detail")
    for name, res, detail in rows:
        print(f"{name:<12} {res:<7} {detail}")
    passed = sum(r[1] == "PASS" for r in rows)
    print(f"summary: {passed}/{len(rows)} suites passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
