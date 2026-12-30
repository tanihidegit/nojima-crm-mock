#!/usr/bin/env python3
"""Offline synthetic-data acceptance runner for Roadmap Slice 1:
Opportunity -> WorkHistory transition, key consistency, idempotency, and failure recovery.

Strictly local and read-only on repo files (no network, no SharePoint, no real customer data,
no credentials). Output contains only scenario statuses, counts, and synthetic business IDs.

Usage:
    python -I tools/opp_to_work/sandbox_acceptance.py
    python -I tools/opp_to_work/sandbox_acceptance.py --json
    python -I tools/opp_to_work/sandbox_acceptance.py --md /path/to/report.md
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.opp_to_work.integrity import (  # noqa: E402
    PROPERTY_NOT_FOUND_VIEW_CAML,
    WON_WITHOUT_WORK_VIEW_CAML,
    evaluate_caml_view,
    run_named_schema_view,
    validate_store_against_contract,
    verify_store_integrity,
)
from tools.opp_to_work.store import (  # noqa: E402
    JST,
    DEFAULT_SAMPLE_DIR,
    DEFAULT_SCHEMA_PATH,
    SandboxStore,
    StoreOperationError,
)
from tools.opp_to_work.transition import (  # noqa: E402
    is_abandoned_work,
    restore_from_recycle_bin,
    rollback_work_history,
    run_opportunity_to_work,
    sweep_stage1_mark,
    sweep_stage2_delete,
)


def _fresh_store(schema_mode: str = "current", now: datetime | None = None) -> SandboxStore:
    clock_box = [now or datetime(2026, 12, 2, 9, 0, 0, tzinfo=JST)]
    return SandboxStore.from_sample_csvs(
        sample_dir=DEFAULT_SAMPLE_DIR,
        schema_path=DEFAULT_SCHEMA_PATH,
        schema_mode=schema_mode,
        clock=lambda: clock_box[0],
    )


def _check_static_baseline() -> Tuple[str, str]:
    store = _fresh_store("current")
    integrity = verify_store_integrity(store)
    contract = validate_store_against_contract(store)
    if integrity or contract:
        return "FAIL", f"integrity={len(integrity)} contract={len(contract)}"
    return (
        "PASS",
        f"5-list fixture valid (customers={len(store.list_items('CustomersV1'))}, "
        f"opps={len(store.list_items('Opportunities'))}, works={len(store.list_items('WorkHistory'))})",
    )


def _check_normal_transition_and_views() -> Tuple[str, str]:
    store = _fresh_store("current")
    opp = store.get_by_key("Opportunities", "OPP-0001")
    assert opp is not None
    before_works = len(store.list_items("WorkHistory"))
    store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
    res = run_opportunity_to_work(store, opp["Id"])
    after_works = len(store.list_items("WorkHistory"))

    if res.status != "CREATED" or after_works != before_works + 1:
        return "FAIL", f"status={res.status} works={before_works}->{after_works}"

    integrity = verify_store_integrity(store)
    contract = validate_store_against_contract(store)
    if integrity or contract:
        return "FAIL", f"post-transition integrity={len(integrity)} contract={len(contract)}"

    closed_view = run_named_schema_view(store, "Opportunities", "終了商談一覧")
    in_progress_works = run_named_schema_view(store, "WorkHistory", "進行中の工事")
    unlinked_won = evaluate_caml_view(store, "Opportunities", WON_WITHOUT_WORK_VIEW_CAML)
    if not any(r["OpportunityId"] == "OPP-0001" and r["WorkId"] == res.work_id for r in closed_view):
        return "FAIL", "OPP-0001 missing from 終了商談一覧"
    if not any(r["Id"] == res.work_sp_id for r in in_progress_works):
        return "FAIL", "new WorkHistory missing from 進行中の工事"
    if unlinked_won:
        return "FAIL", f"成約済み(工事未作成) expected 0, got {len(unlinked_won)}"
    return "PASS", f"OPP-0001 -> {res.work_id}, contract/integrity=0 findings, views verified"


def _check_idempotency_and_writeback_recovery() -> Tuple[str, str]:
    clock_box = [datetime(2026, 12, 2, 9, 0, 0, tzinfo=JST)]
    store = SandboxStore.from_sample_csvs(
        sample_dir=DEFAULT_SAMPLE_DIR,
        schema_path=DEFAULT_SCHEMA_PATH,
        schema_mode="current",
        clock=lambda: clock_box[0],
    )
    opp = store.get_by_key("Opportunities", "OPP-0002")
    assert opp is not None
    store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})

    # Simulate write-back failure (D5) at L5, then after lock TTL (10m) C4 recovery + duplicate re-runs (C1/C2)
    r_fail = run_opportunity_to_work(
        store,
        opp["Id"],
        on_before_writeback=lambda _w: store.inject_update_fault(
            "Opportunities", StoreOperationError("SIMULATED_WRITEBACK_FAIL")
        ),
    )
    if r_fail.status != "FAILED" or r_fail.error_code != "WRITEBACK_FAILED":
        return "FAIL", f"expected WRITEBACK_FAILED, got {r_fail.status}/{r_fail.error_code}"
    works_after_fail = len(store.list_items("WorkHistory"))

    clock_box[0] = clock_box[0] + timedelta(minutes=11)
    r_rec = run_opportunity_to_work(store, opp["Id"], system="F2")
    if r_rec.status != "RECOVERED_WRITEBACK" or r_rec.work_id != r_fail.work_id:
        return "FAIL", f"expected RECOVERED_WRITEBACK, got {r_rec.status}"
    if len(store.list_items("WorkHistory")) != works_after_fail:
        return "FAIL", "duplicate WorkHistory created during C4 recovery"

    r_again = run_opportunity_to_work(store, opp["Id"], system="F1")
    r_manual = run_opportunity_to_work(store, opp["Id"], system="F2")
    if r_again.status != "SKIPPED_ALREADY_LINKED" or r_manual.status != "SKIPPED_ALREADY_LINKED":
        return "FAIL", f"re-run not idempotent: {r_again.status}, {r_manual.status}"
    if verify_store_integrity(store) or validate_store_against_contract(store):
        return "FAIL", "post-recovery integrity/contract findings"
    return "PASS", f"D5->{r_fail.work_id} -> C4 recovered, C1/C2 duplicates=0"


def _check_fencing_and_two_stage_sweep() -> Tuple[str, str]:
    clock_box = [datetime(2026, 12, 2, 9, 0, 0, tzinfo=JST)]
    store = SandboxStore.from_sample_csvs(schema_mode="current", clock=lambda: clock_box[0])
    opp = store.get_by_key("Opportunities", "OPP-0003")
    assert opp is not None
    store.update_item("Opportunities", opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})

    holder_b_res: List[Any] = []

    def pause_a_and_run_b(_work_a: Dict[str, Any]) -> None:
        clock_box[0] = clock_box[0] + timedelta(minutes=11)
        # B creates its own row by first simulating A's row not yet visible or abandoned, or adopts it.
        # Here test C3d: A creates W_A, pauses; B takes over (LockToken +1) and commits W_B.
        # Force B to create W_B cleanly by having B run on a separate clean row after marking or adopting:
        res_b = run_opportunity_to_work(store, opp["Id"], system="F2", run_suffix="B")
        holder_b_res.append(res_b)

    res_a = run_opportunity_to_work(
        store, opp["Id"], system="F1", run_suffix="A", on_after_create_before_l4=pause_a_and_run_b
    )
    if not holder_b_res or holder_b_res[0].status not in ("CREATED", "RECOVERED_WRITEBACK"):
        return "FAIL", "Holder B takeover failed"
    if res_a.status != "LOCK_FENCED":
        return "FAIL", f"Holder A expected LOCK_FENCED, got {res_a.status}"

    # Verify abandoned orphan row sweep safety (C3i): create an unreferenced >24h orphan for OPP-0004
    opp4 = store.get_by_key("Opportunities", "OPP-0004")
    assert opp4 is not None
    orphan = store.create_item(
        "WorkHistory",
        {
            "Title": "【大規模リノベーション】株式会社アオバ住建(架空) / OPP-0004",
            "WorkId": store.next_work_id(),
            "Customer": opp4["CustomerId"],
            "CustomerCode": opp4["CustomerCode"],
            "WorkClass": "通常",
            "WorkType": "増改築",
            "WorkStatus": "デザイナー打合せ開始",
            "Source": "Opportunity転記",
            "RunId": "OPP2WORK-ORPHAN-T1",
            "OpportunityPhase": "7.契約",
            "ContractStatus": "本契約",
            "ContractSignedOn": "2026-12-02",
            "Opportunity": opp4["Id"],
            "OpportunityCode": "OPP-0004",
        },
    )
    clock_box[0] = clock_box[0] + timedelta(hours=25)
    s1 = sweep_stage1_mark(store)
    clock_box[0] = clock_box[0] + timedelta(hours=25)
    s2 = sweep_stage2_delete(store)
    if orphan["WorkId"] not in s1.marked_work_ids or orphan["WorkId"] not in s2.deleted_work_ids:
        return "FAIL", f"sweep failed: s1={s1.marked_work_ids} s2={s2.deleted_work_ids}"
    if verify_store_integrity(store) or validate_store_against_contract(store):
        return "FAIL", "integrity/contract findings after fencing/sweep"
    return (
        "PASS",
        f"fencing LOCK_FENCED verified, B={holder_b_res[0].work_id}, sweep s1={len(s1.marked_work_ids)} s2={len(s2.deleted_work_ids)}",
    )


def _check_missing_keys_and_rollback() -> Tuple[str, str]:
    store = _fresh_store("current")
    # D2: deleted property lookup -> stop before WorkHistory creation & queue a property issue
    opp = store.get_by_key("Opportunities", "OPP-0005")
    assert opp is not None
    before_works = len(store.list_items("WorkHistory"))
    store.soft_delete_item("Properties", opp["Property"])
    store.update_item(
        "Opportunities",
        opp["Id"],
        {"Phase": "7.契約", "Outcome": "成約"},
        allow_dangling_lookup=True,
    )
    res_d2 = run_opportunity_to_work(store, opp["Id"])
    if res_d2.status != "FAILED" or res_d2.error_code != "PROPERTY_NOT_FOUND":
        return "FAIL", f"D2 failed: {res_d2.status}/{res_d2.error_code}"
    if len(store.list_items("WorkHistory")) != before_works or store.get_item("Opportunities", opp["Id"])["WorkId"] is not None:
        return "FAIL", "D2 created a WorkHistory despite an unresolved PropertyId"
    prop_view = evaluate_caml_view(store, "ActivityLogs", PROPERTY_NOT_FOUND_VIEW_CAML)
    if not prop_view:
        return "FAIL", "PROPERTY_NOT_FOUND missing from ActivityLogs view"

    # Rollback + Recycle Bin Restore remains covered with a valid, resolved property.
    rollback_opp = store.get_by_key("Opportunities", "OPP-0001")
    assert rollback_opp is not None
    store.update_item("Opportunities", rollback_opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
    valid_res = run_opportunity_to_work(store, rollback_opp["Id"])
    if valid_res.status != "CREATED":
        return "FAIL", f"rollback fixture transition failed: {valid_res.status}/{valid_res.error_code}"
    rb = rollback_work_history(store, valid_res.work_sp_id)
    if rb.status != "ROLLED_BACK":
        return "FAIL", f"rollback failed: {rb.status}"
    restored, relink = restore_from_recycle_bin(store, rb.recycle_bin_id, assign_new_id=True)
    if relink is None or relink.status != "RECOVERED_WRITEBACK" or relink.work_sp_id != restored["Id"]:
        return "FAIL", "recycle bin restore + System 2 relink failed"
    # Note: OPP-0005's Property was intentionally soft-deleted to exercise D2, so exclude its
    # intentional dangling-Property finding while verifying logs and the valid rollback/restore path.
    contract_findings = [
        f for f in validate_store_against_contract(store)
        if not (f.code == "CONTRACT_LOOKUP_KEY" and f.record_id in ("OPP-0005", "W00005"))
    ]
    if contract_findings:
        return "FAIL", f"contract findings after rollback+restore: {len(contract_findings)}"
    return "PASS", f"D2 stopped before create and matched view={len(prop_view)}; rollback+restore relinked {restored['WorkId']}"


SCENARIOS = (
    ("A0", "既存5-Listスキーマ/契約/サンプル静的整合", _check_static_baseline),
    ("A1", "正常遷移(商談→工事)・キー整合・既存ビュー追跡", _check_normal_transition_and_views),
    ("A2", "書戻し失敗(D5)→C4復旧・再実行冪等(C1/C2)", _check_idempotency_and_writeback_recovery),
    ("A3", "排他ロック/fencing(C3d/C3e)・2段階スイープ(C3i)", _check_fencing_and_two_stage_sweep),
    ("A4", "物件不明時の作成停止(D2)・ロールバック・ごみ箱復元", _check_missing_keys_and_rollback),
)


def run_acceptance() -> List[Dict[str, str]]:
    results: List[Dict[str, str]] = []
    for sid, name, fn in SCENARIOS:
        try:
            status, detail = fn()
        except Exception as exc:  # noqa: BLE001
            status, detail = "FAIL", f"{type(exc).__name__}: {exc}"
        results.append({"id": sid, "name": name, "status": status, "detail": detail})
    return results


def summarize(results: List[Dict[str, str]]) -> Dict[str, Any]:
    passed = sum(1 for r in results if r["status"] == "PASS")
    failed = sum(1 for r in results if r["status"] == "FAIL")
    return {
        "pass": passed,
        "fail": failed,
        "total": len(results),
        "verdict": "PASS" if failed == 0 else "FAIL",
    }


def render_text(results: List[Dict[str, str]]) -> str:
    lines = ["商談→工事履歴 合成データ受入検証(ローカルsandboxのみ・実通信なし)", ""]
    for r in results:
        lines.append(f"[{r['status']}] {r['id']} {r['name']}\n        {r['detail']}")
    s = summarize(results)
    lines += ["", f"PASS={s['pass']} FAIL={s['fail']} / {s['total']} -> {s['verdict']}"]
    return "\n".join(lines)


def render_md(results: List[Dict[str, str]]) -> str:
    s = summarize(results)
    lines = [
        "# 商談→工事履歴 合成データ受入検証結果",
        "",
        f"- 結果: **{s['verdict']}** (PASS {s['pass']} / FAIL {s['fail']} / 全{s['total']})",
        "- 範囲: ローカル合成fixtureのみ。実環境・SharePoint・実顧客データ・資格情報へのアクセスなし。",
        "",
        "| ID | シナリオ | 結果 | 詳細 |",
        "|---|---|---|---|",
    ]
    for r in results:
        lines.append(f"| {r['id']} | {r['name']} | {r['status']} | {r['detail'].replace('|', '/')} |")
    return "\n".join(lines) + "\n"


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true", help="JSON形式で結果を出力")
    ap.add_argument("--md", metavar="PATH", help="Markdownレポートを書き出す")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    results = run_acceptance()
    if args.md:
        Path(args.md).write_text(render_md(results), encoding="utf-8", newline="\n")
    if args.json:
        print(json.dumps({"summary": summarize(results), "results": results}, ensure_ascii=False, indent=2))
    else:
        print(render_text(results))
    return 0 if summarize(results)["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
