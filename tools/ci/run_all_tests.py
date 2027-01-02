"""Run every offline test suite in the repo and print a counts-only summary.

Stdlib only, cross-platform. No network, no secrets, no SharePoint/M365 access.

Integrated-tree mode: exit 0 only if every suite exists, passes, and nothing was skipped
unexpectedly. A missing suite is a failure (the PR that provides it has not landed yet) unless
--allow-missing is given.

Nonzero executed tests required:
  * unittest suites must report 'Ran N tests' with N >= min_tests (> 0); zero tests or missing
    unittest output is treated as a FAIL (prevents empty/neutered test PRs).
  * script_check suites must exit 0 and produce their declared required assertion string in output.
  * a suite not marked allow_skip that skips anything FAILS.
  * an allow_skip suite (the headless-browser karte test) is reported as SKIP in the summary with
    its skipped count and a WARNING line; exit stays 0 unless --strict-skips (then exit 3).
"""
import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Suite:
    name: str
    path: str
    kind: str = "unittest"            # "unittest" or "script_check"
    min_tests: int = 1                # required minimum executed tests for unittest
    allow_skip: bool = False          # only True for karte (browser/env dependent)
    script_assertion: str = ""        # required substring for script_check suites
    xfail: str = ""                   # 既知の赤(HIGH領域の既存不具合)。理由を書く。修正されて通ったら XPASS で失敗させ除去を強制
    xfail_platform: str = ""          # 空なら全OS、"posix"|"nt" で限定で xfail を適用
    warning_only: bool = False         # 違反を表示するが統合テストの失敗にはしない


SUITES = [
    Suite(name="provision", path="tools/provision/test_provision.py"),
    Suite(name="seed", path="tools/seed/test_seed.py"),
    Suite(name="e2e_record", path="tools/e2e_record/test_record.py"),
    Suite(name="dq", path="tools/dq/test_validate_seed.py"),
    Suite(name="loader_impl", path="tools/loader/tests/test_loader.py"),
    Suite(name="views_gen", path="tools/views_gen/tests/test_views_gen.py", allow_skip=True),
    Suite(name="views_formatters", path="tools/views/tests/test_formatters.py"),
    Suite(name="views_schema_sync", path="tools/views/tests/test_formatting_and_caml_schema_sync.py"),
    Suite(name="migrate", path="tools/migrate/test_excel_v2_to_seed.py"),
    Suite(name="mapping", path="tools/mapping/test_legacy_to_seed.py"),
    Suite(name="migration_sf", path="tools/migration/tests/test_sf_to_crm.py"),
    Suite(name="migration_dogrun", path="tools/migration/tests/test_sf_dogrun_to_crm.py", min_tests=6),
    Suite(name="migration_internal_staff_sync", path="tools/migration/tests/test_sync_internal_staff_from_salesrep.py", min_tests=10),
    Suite(name="migration_builtageband", path="tools/migration/tests/test_builtageband_migration.py", min_tests=20),
    Suite(name="customer_import", path="tools/customer_import/tests/test_customer_import.py"),
    Suite(name="customer_excel_dry_run", path="tools/customer_import/tests/test_excel_dry_run.py"),
    Suite(name="customer_enriched_dry_run", path="tools/customer_import/tests/test_enriched_dry_run.py"),
    Suite(name="customer_sp_staged_apply", path="tools/customer_import/tests/test_sp_staged_apply.py", min_tests=45),
    Suite(name="customer_sp_enriched_apply", path="tools/customer_import/tests/test_sp_enriched_apply.py", min_tests=80),
    Suite(name="opportunity_import", path="tools/opportunity_import/tests/test_sf_opportunity_dry_run.py"),
    Suite(name="opportunity_lost_phase", path="tools/opportunity_import/tests/test_sf_lost_phase_update.py"),
    Suite(name="opportunity_ledger", path="tools/opportunity_import/tests/test_build_opp_ledger.py", min_tests=10),
    Suite(name="opportunity_property_ledger", path="tools/opportunity_import/tests/test_build_opp_property_ledger.py", min_tests=10),
    Suite(name="opportunity_property_audit", path="tools/opportunity_import/tests/test_audit_property_links.py", min_tests=10),
    Suite(name="legacy_link", path="tools/legacy_link/test_legacy_panel_builder.py"),
    Suite(name="verify", path="tools/verify/test_audit_verifier.py"),
    Suite(name="schema_diff", path="tools/schema_diff/tests/test_schema_diff.py"),
    Suite(name="lookup_integrity", path="tools/schema_diff/tests/test_lookup_integrity.py"),
    Suite(name="contract", path="tools/contract/tests/test_contract.py"),
    Suite(name="land_check", path="tools/integration/tests/test_land_check.py"),
    Suite(name="karte_bundle", path="tools/karte_bundle/test_bundle.py"),
    Suite(name="sandbox_client_graph", path="tools/sandbox_client/tests/test_graph_client.py"),
    Suite(name="sandbox_client_hardening", path="tools/sandbox_client/tests/test_hardening.py"),
    # One test is intentionally Windows-only; keep the platform skip visible but
    # do not fail the cross-platform aggregate runner on the other OS.
    Suite(name="sandbox_client_operator_lock", path="tools/sandbox_client/tests/test_operator_lock.py", allow_skip=True),
    Suite(name="sandbox_client_idem", path="tools/sandbox_client/tests/test_idempotency.py"),
    Suite(name="sandbox_client_r2", path="tools/sandbox_client/tests/test_round2.py"),
    Suite(name="sandbox_client_r3", path="tools/sandbox_client/tests/test_round3.py", allow_skip=True),
    Suite(name="karte",       path="mock/customer_karte/test_karte.py", allow_skip=True),
    Suite(name="karte_lifecycle_sections", path="mock/customer_karte/test_lifecycle_sections.py"),
    Suite(name="karte_sp_rest", path="mock/customer_karte/test_sp_rest.py", allow_skip=True),
    Suite(name="sanity_preflight", path="tools/sanity/tests/test_preflight.py"),
    Suite(name="e2e_integration", path="tools/e2e/tests/test_integration.py"),
    Suite(name="e2e_lifecycle", path="tools/e2e/tests/test_lifecycle_scenarios.py", min_tests=10),
    Suite(name="data_qa_synthetic", path="tools/data_qa/tests/test_synthetic_check.py"),
    Suite(name="backup_export", path="tools/backup/tests/test_export.py"),
    Suite(name="after_service", path="tools/after_service/tests/test_after_service.py", min_tests=49),
    Suite(name="crm_intake", path="tools/crm_intake/tests/test_intake.py", min_tests=3),
    Suite(name="crm_intake_work_history", path="tools/crm_intake/tests/test_work_history_from_properties.py", min_tests=5),
    Suite(name="crm_intake_work_history_bulk_loader", path="tools/crm_intake/tests/test_work_history_bulk_loader.py", min_tests=10),
    Suite(name="crm_intake_work_history_graph_import", path="tools/crm_intake/tests/test_work_history_graph_import.py", min_tests=4),
    Suite(name="crm_intake_handover_sync", path="tools/crm_intake/tests/test_work_history_handover_sync.py", min_tests=29),
    Suite(name="crm_intake_sf_stage2_sync", path="tools/crm_intake/tests/test_work_history_sf_stage2_sync.py", min_tests=52),
    Suite(name="crm_intake_inspection_import", path="tools/crm_intake/tests/test_inspection_initial_import.py", min_tests=5),
    Suite(name="mock_nav", path="tools/mock_nav/tests/test_validate_links.py"),
    Suite(name="subcontractor_ui_status", path="mock/subcontractor_input/test_status.py"),
    Suite(name="ci_self",     path="tools/ci/test_run_all_tests.py"),
    Suite(name="a11y_check", path="tools/a11y/tests/test_a11y.py"),
    Suite(name="excel_v3_contract", path="tools/kpi/tests/test_excel_v3_contract.py", min_tests=22),
    Suite(name="kpi_compute", path="tools/kpi/tests/test_compute_kpi.py", min_tests=15),
    Suite(name="monthly_closing", path="tools/monthly_closing/tests/test_monthly_closing.py", min_tests=27),
    Suite(name="opp_to_payments", path="tools/opp_to_payments/tests/test_opp_to_payments.py", min_tests=33),
    Suite(name="terminology_tests", path="tools/terminology/tests/test_check_terms.py", min_tests=13),
    Suite(name="terminology_check", path="tools/terminology/check_terms.py", kind="script_check", warning_only=True),
    Suite(name="opp_to_work", path="tools/opp_to_work/tests/test_opp_to_work.py", min_tests=25),
    Suite(name="powerapps_inspection_spec", path="tools/powerapps/tests/test_inspection_spec_check.py", min_tests=9),
    Suite(name="powerapps_equipment_spec", path="tools/powerapps/tests/test_equipment_spec_check.py", min_tests=3),
    Suite(name="powerapps_linkage_title", path="tools/powerapps/tests/test_linkage_title_check.py", min_tests=11),
    Suite(name="powerapps_id_generation", path="tools/powerapps/tests/test_id_generation_check.py", min_tests=3),
    Suite(name="powerapps_contract_registration", path="tools/powerapps/tests/test_contract_registration_check.py", min_tests=6),
    Suite(name="powerapps_customer_delegation", path="tools/powerapps/tests/test_customer_delegation_check.py", min_tests=17),
    Suite(name="powerapps_auto_linkage", path="tools/powerapps/tests/test_auto_linkage_flow.py", min_tests=3),
    Suite(name="powerapps_auto_linkage_e2e", path="tools/powerapps/tests/test_auto_linkage_e2e_cases.py", min_tests=6),
    Suite(name="powerapps_auto_linkage_review", path="tools/powerapps/tests/test_auto_linkage_review_regressions.py", min_tests=20),
    Suite(name="powerapps_built_age_band_flow", path="tools/powerapps/tests/test_built_age_band_flow.py", min_tests=28),
    Suite(name="powerapps_auto_linkage_package", path="tools/powerapps/tests/test_auto_linkage_package.py", min_tests=15),
    Suite(name="powerapps_built_age_band_package", path="tools/powerapps/tests/test_built_age_band_package.py", min_tests=20),
    Suite(name="powerapps_work_status_date_sync", path="tools/powerapps/tests/test_work_status_date_sync.py", min_tests=18),
    Suite(name="opp_lifecycle_acceptance", path="tools/opp_to_work/tests/test_opportunity_lifecycle_acceptance.py", min_tests=5),
    Suite(name="sandbox_client_watchdog", path="tools/sandbox_client/tests/test_watchdog.py", min_tests=9),
]


def parse_suite_output(out: str) -> Tuple[Optional[int], int]:
    """unittest のテスト実行数と skip 数を抽出する。"""
    m = re.search(r"^Ran (\d+) tests?", out, re.M)
    test_count = int(m.group(1)) if m else None
    sk = re.search(r"^(?:OK|FAILED) \(.*?skipped=(\d+)", out, re.M)
    skipped = int(sk.group(1)) if sk else len(re.findall(r"^SKIP\b", out, re.M))
    return test_count, skipped


def evaluate_suite(
    suite: Suite,
    exists: bool,
    rc: Optional[int],
    out: str,
    allow_missing: bool = False,
) -> Tuple[str, str, bool, bool]:
    """
    スイートの実行結果を判定する。
    戻り値: (status, detail, is_failure, is_skip)
    status: 'PASS', 'FAIL', 'SKIP'
    """
    if not exists:
        if allow_missing:
            return "SKIP", "missing", False, True
        return "FAIL", "missing (dependent PR not merged?)", True, False

    if rc is None:
        return "FAIL", "timeout", True, False

    test_count, skipped = parse_suite_output(out)

    if suite.kind == "script_check":
        detail = "script check"
        if rc != 0:
            return "FAIL", f"{detail}, exit={rc}", True, False
        if suite.script_assertion and suite.script_assertion not in out:
            return "FAIL", f"{detail}, missing assertion: {suite.script_assertion!r}", True, False
        return "PASS", detail, False, False

    # unittest スイートの判定
    if rc != 0:
        detail = f"{test_count} tests" if test_count is not None else "no test count"
        return "FAIL", f"{detail}, exit={rc}", True, False

    if test_count is None:
        return "FAIL", "no unittest count reported (empty or neutered suite?)", True, False

    if test_count < suite.min_tests:
        return "FAIL", f"{test_count} tests ran (below declared minimum {suite.min_tests})", True, False

    detail = f"{test_count} tests"
    if skipped and not suite.allow_skip:
        return "FAIL", f"{detail}, {skipped} UNEXPECTED skipped", True, False
    elif skipped:
        return "SKIP", f"{detail}, {skipped} skipped (browser/env unavailable)", False, True
    else:
        return "PASS", detail, False, False


def run_suite(path: str) -> Tuple[int, str]:
    """指定パスのテストスイートを独立プロセスで実行する。"""
    # Browser-derived mock tests are explicitly optional in this aggregate suite.
    # Hosted Windows runners may expose Edge but cannot reliably launch an
    # isolated headless profile; opt out deterministically while preserving
    # direct, explicitly configured browser-test execution.
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONPATH=str(ROOT),
               CRM_SKIP_BROWSER_TESTS="1")  # tools.* を import するスイート用
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", str(ROOT / path)],
        cwd=ROOT, env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=600,
    )
    return proc.returncode, proc.stdout + proc.stderr


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--allow-missing", action="store_true",
                    help="report suites whose file is absent as SKIP (partial checkouts)")
    ap.add_argument("--strict-skips", action="store_true",
                    help="exit 3 if any allow_skip suite skipped tests")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(errors="replace")  # 子プロセス出力にcp932で表示不能な文字があっても落とさない

    failed, skipped_suites, rows = 0, 0, []
    for suite in SUITES:
        target_path = ROOT / suite.path
        if not target_path.is_file():
            res, detail, is_fail, is_sk = evaluate_suite(suite, exists=False, rc=None, out="", allow_missing=args.allow_missing)
            if is_fail:
                failed += 1
            if is_sk:
                skipped_suites += 1
            rows.append((suite.name, res, detail))
            continue

        try:
            rc, out = run_suite(suite.path)
        except subprocess.TimeoutExpired:
            res, detail, is_fail, is_sk = evaluate_suite(suite, exists=True, rc=None, out="", allow_missing=args.allow_missing)
            failed += 1
            rows.append((suite.name, res, detail))
            continue

        res, detail, is_fail, is_sk = evaluate_suite(suite, exists=True, rc=rc, out=out, allow_missing=args.allow_missing)
        if suite.warning_only and is_fail:
            res, detail, is_fail = "WARN", f"warning-only: {detail}", False
        elif suite.warning_only and res == "PASS":
            res, detail = "WARN", "scan completed (violations are advisory)"
        if suite.warning_only:
            count_match = re.search(r"違反件数:\s*\*\*(\d+)\*\*", out)
            if count_match:
                print(f"WARNING: terminology_check found {count_match.group(1)} candidate occurrences; see docs/glossary/TERM_AUDIT_1127.md")
        if suite.xfail and suite.xfail_platform in ("", os.name):
            if is_fail:
                res, detail, is_fail = "XFAIL", f"{detail}; {suite.xfail}", False
                print(f"WARNING: {suite.name} is a KNOWN failure (not hidden): {suite.xfail}")
            else:
                res, detail, is_fail = "FAIL", f"XPASS: now passes, remove xfail ({suite.name})", True
        if is_fail:
            failed += 1
            rows.append((suite.name, res, detail))
            print(f"--- {suite.name}: last output lines ---")
            print("\n".join(out.strip().splitlines()[-15:]))
        elif is_sk:
            skipped_suites += 1
            rows.append((suite.name, res, detail))
        else:
            rows.append((suite.name, res, detail))

    print("suite        result  detail")
    for name, res, detail in rows:
        print(f"{name:<12} {res:<7} {detail}")
    passed = sum(r[1] == "PASS" for r in rows)
    xfailed = sum(r[1] == "XFAIL" for r in rows)
    print(f"summary: {passed}/{len(rows)} suites passed, {skipped_suites} with skips, {xfailed} known-fail (xfail), {failed} failed")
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
