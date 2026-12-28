"""Offline synthetic end-to-end acceptance tests for the customer opportunity input flow.

Covers the full intended lifecycle path from creating/editing an Opportunity through
Property verification/binding, Contract/Won gate (Phase='7.契約' & Outcome='成約'),
WorkHistory creation/progression/rollback protection, and AfterService intake
(free inspection + billable escalation linked to a separate paid WorkHistory).

Strictly offline and synthetic-only:
- Reads provisioning/schema/lists.json and provisioning/sample/*.csv read-only.
- Never contacts SharePoint, Salesforce, Graph, or Power Platform.
- Never modifies schema, contract, or sample fixture files.
- Uses zero real customer data, personal information, or credentials.

Run standalone:
    python -I tools/opp_to_work/tests/test_opportunity_lifecycle_acceptance.py
"""

from __future__ import annotations

import csv
import importlib.util
import json
import re
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.opp_to_work.integrity import (  # noqa: E402
    IntegrityFinding,
    WON_WITHOUT_WORK_VIEW_CAML,
    evaluate_caml_view,
    run_named_schema_view,
    validate_store_against_contract,
    verify_store_integrity,
)
from tools.opp_to_work.store import (  # noqa: E402
    DEFAULT_SAMPLE_DIR,
    DEFAULT_SCHEMA_PATH,
    JST,
    SandboxStore,
    has_pii_like_pattern,
)
from tools.opp_to_work.transition import (  # noqa: E402
    rollback_work_history,
    run_opportunity_to_work,
)

AFTER_SERVICE_KEY_RE = re.compile(r"^AS-[0-9]{4,}$")


def _load_contract_module():
    mod_name = "_opp_lifecycle_contract"
    if mod_name in sys.modules:
        return sys.modules[mod_name]
    contract_path = ROOT / "tools" / "contract" / "contract.py"
    spec = importlib.util.spec_from_file_location(mod_name, contract_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


class SyntheticAfterServiceLedger:
    """In-memory synthetic AfterService table validated against lists.json + crm_contract.json.

    Isolated from SandboxStore (which currently models 5 lists) so end-to-end
    Opportunity -> Property -> WorkHistory -> AfterService acceptance can be verified
    offline without mutating schema or existing harness internals.
    """

    def __init__(self, store: SandboxStore):
        self.store = store
        self.items: List[Dict[str, Any]] = []
        self._next_id = 1

    def load_sample_csv(self, sample_dir: Path = DEFAULT_SAMPLE_DIR) -> None:
        csv_path = sample_dir / "after_service.csv"
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                cust_key = (row.get("Customer") or "").strip()
                prop_key = (row.get("Property") or "").strip()
                work_key = (row.get("RelatedWork") or "").strip()
                cust = self.store.get_by_key("CustomersV1", cust_key) if cust_key else None
                prop = self.store.get_by_key("Properties", prop_key) if prop_key else None
                work = self.store.get_by_key("WorkHistory", work_key) if work_key else None
                assigned_person = (row.get("AssignedToPerson") or "").strip()

                self.add_item(
                    {
                        "Title": (row.get("Title") or "").strip(),
                        "AfterServiceId": (row.get("AfterServiceId") or "").strip(),
                        "CustomerCode": (row.get("CustomerCode") or "").strip(),
                        "PropertyCode": (row.get("PropertyCode") or "").strip(),
                        "RelatedWorkCode": (row.get("RelatedWorkCode") or "").strip() or None,
                        "Customer": cust["Id"] if cust is not None else None,
                        "Property": prop["Id"] if prop is not None else None,
                        "RelatedWork": work["Id"] if work is not None else None,
                        "Status": (row.get("Status") or "").strip(),
                        "Category": (row.get("Category") or "").strip(),
                        "Priority": (row.get("Priority") or "").strip() or None,
                        "AssignedTo": (row.get("AssignedTo") or "").strip() or None,
                        "AssignedToPerson": (
                            self.store.ensure_user(assigned_person) if assigned_person else None
                        ),
                        "ReceivedOn": (row.get("ReceivedOn") or "").strip(),
                        "ScheduledOn": (row.get("ScheduledOn") or "").strip() or None,
                        "CompletedOn": (row.get("CompletedOn") or "").strip() or None,
                        "WarrantyType": (row.get("WarrantyType") or "").strip() or None,
                        "IsBillable": (row.get("IsBillable") or "").strip(),
                        "Summary": (row.get("Summary") or "").strip(),
                        "ResolutionNote": (row.get("ResolutionNote") or "").strip() or None,
                    }
                )

    def add_item(self, fields: Dict[str, Any]) -> Dict[str, Any]:
        item = dict(fields)
        item["Id"] = self._next_id
        self._next_id += 1
        self.items.append(item)
        return dict(item)

    def to_rest_item(self, item: Dict[str, Any]) -> Dict[str, Any]:
        out: Dict[str, Any] = {"Id": item["Id"], "Title": item.get("Title", "")}
        as_fields = self.store.fields_by_list["AfterService"]
        for fname, fdef in as_fields.items():
            val = item.get(fname)
            if val is None or val == "":
                out[fname] = None
                continue
            if fdef["type"] == "Lookup":
                target = self.store.get_item(fdef["lookupList"], val)
                out[fname] = {
                    "Id": val,
                    fdef["lookupField"]: target.get(fdef["lookupField"]) if target else None,
                }
            else:
                out[fname] = val
        return out

    def verify_integrity_and_contract(self) -> List[IntegrityFinding]:
        findings: List[IntegrityFinding] = []
        contract = _load_contract_module()

        customers_by_id = {c["Id"]: c for c in self.store.list_items("CustomersV1")}
        customers_by_key = {c["CustomerId"]: c for c in customers_by_id.values()}
        props_by_id = {p["Id"]: p for p in self.store.list_items("Properties")}
        props_by_key = {p["PropertyId"]: p for p in props_by_id.values()}
        works_by_id = {w["Id"]: w for w in self.store.list_items("WorkHistory")}
        works_by_key = {w["WorkId"]: w for w in works_by_id.values()}

        seen_ids: Set[str] = set()
        for row in self.items:
            as_id = row.get("AfterServiceId") or f"#{row['Id']}"
            if not AFTER_SERVICE_KEY_RE.fullmatch(as_id):
                findings.append(IntegrityFinding("KEY_FORMAT_INVALID", "AfterService", as_id))
            elif as_id in seen_ids:
                findings.append(IntegrityFinding("DUPLICATE_BUSINESS_KEY", "AfterService", as_id))
            seen_ids.add(as_id)

            # Contract validation (strict_choices=True)
            try:
                contract.validate_item("AfterService", self.to_rest_item(row), strict_choices=True)
            except contract.ContractError as exc:
                findings.append(IntegrityFinding(f"CONTRACT_{exc}", "AfterService", as_id))

            # Customer code & lookup alignment
            ccode = (row.get("CustomerCode") or "").strip()
            cust = customers_by_key.get(ccode)
            if cust is None:
                findings.append(IntegrityFinding("ORPHAN_CUSTOMER_CODE", "AfterService", as_id))
            cust_sp_id = row.get("Customer")
            if cust_sp_id is not None:
                lk_cust = customers_by_id.get(cust_sp_id)
                if lk_cust is None:
                    findings.append(IntegrityFinding("ORPHAN_CUSTOMER_LOOKUP", "AfterService", as_id))
                elif lk_cust["CustomerId"] != ccode:
                    findings.append(
                        IntegrityFinding("CUSTOMER_CODE_MIRROR_MISMATCH", "AfterService", as_id)
                    )

            # Property code & lookup alignment + same-customer invariant
            pcode = (row.get("PropertyCode") or "").strip()
            prop = props_by_key.get(pcode)
            if prop is None:
                findings.append(IntegrityFinding("ORPHAN_PROPERTY_CODE", "AfterService", as_id))
            elif cust is not None and prop.get("CustomerCode") != cust["CustomerId"]:
                findings.append(
                    IntegrityFinding("PROPERTY_CUSTOMER_MISMATCH", "AfterService", as_id)
                )
            prop_sp_id = row.get("Property")
            if prop_sp_id is not None:
                lk_prop = props_by_id.get(prop_sp_id)
                if lk_prop is None:
                    findings.append(IntegrityFinding("ORPHAN_PROPERTY_LOOKUP", "AfterService", as_id))
                elif lk_prop["PropertyId"] != pcode:
                    findings.append(
                        IntegrityFinding("PROPERTY_CODE_MIRROR_MISMATCH", "AfterService", as_id)
                    )

            # RelatedWork code & lookup alignment + billable escalation invariant
            wcode = (row.get("RelatedWorkCode") or "").strip()
            work = works_by_key.get(wcode) if wcode else None
            if wcode:
                if work is None:
                    findings.append(IntegrityFinding("ORPHAN_RELATED_WORK_CODE", "AfterService", as_id))
                elif cust is not None and work.get("CustomerCode") != cust["CustomerId"]:
                    findings.append(
                        IntegrityFinding("RELATED_WORK_CUSTOMER_MISMATCH", "AfterService", as_id)
                    )
            work_sp_id = row.get("RelatedWork")
            if work_sp_id is not None:
                lk_work = works_by_id.get(work_sp_id)
                if lk_work is None:
                    findings.append(IntegrityFinding("ORPHAN_RELATED_WORK_LOOKUP", "AfterService", as_id))
                elif lk_work["WorkId"] != wcode:
                    findings.append(
                        IntegrityFinding("RELATED_WORK_MIRROR_MISMATCH", "AfterService", as_id)
                    )

            if row.get("IsBillable") == "有償発展" and not wcode:
                findings.append(
                    IntegrityFinding("BILLABLE_MISSING_RELATED_WORK", "AfterService", as_id)
                )

            # PII guard across free-text fields
            for field_name in ("Title", "Summary", "ResolutionNote"):
                text = row.get(field_name) or ""
                if text and has_pii_like_pattern(text):
                    findings.append(
                        IntegrityFinding("AFTERSERVICE_PII_LEAK", "AfterService", as_id, field_name)
                    )

        return findings

    def filter_open_after_service(self) -> List[Dict[str, Any]]:
        """Matches committed view '未完了アフター' (Status in 未対応/調査中/手配中/対応中)."""
        open_statuses = {"未対応", "調査中", "手配中", "対応中"}
        return sorted(
            [r for r in self.items if r.get("Status") in open_statuses],
            key=lambda r: str(r.get("ReceivedOn") or ""),
            reverse=True,
        )

    def filter_scheduled_inspections(self) -> List[Dict[str, Any]]:
        """Matches committed view '定期点検予定' (Category='定期点検' and Status open)."""
        open_statuses = {"未対応", "調査中", "手配中", "対応中"}
        return sorted(
            [
                r
                for r in self.items
                if r.get("Category") == "定期点検" and r.get("Status") in open_statuses
            ],
            key=lambda r: (r.get("ScheduledOn") is None, str(r.get("ScheduledOn") or "")),
        )


def _make_store(start: Optional[datetime] = None) -> Tuple[SandboxStore, List[datetime]]:
    clock_box = [start or datetime(2026, 12, 3, 10, 0, 0, tzinfo=JST)]
    store = SandboxStore.from_sample_csvs(
        sample_dir=DEFAULT_SAMPLE_DIR,
        schema_path=DEFAULT_SCHEMA_PATH,
        schema_mode="current",
        clock=lambda: clock_box[0],
    )
    return store, clock_box


class OpportunityLifecycleAcceptanceTests(unittest.TestCase):
    """Non-live synthetic acceptance suite for Opportunity -> Property -> WorkHistory -> AfterService."""

    def test_e2e_opportunity_to_property_gate_to_work_to_afterservice_and_paid_repair(self):
        store, clock_box = _make_store()
        after_ledger = SyntheticAfterServiceLedger(store)
        after_ledger.load_sample_csv()

        customer = store.get_by_key("CustomersV1", "C1001")
        self.assertIsNotNone(customer)
        works_before = len(store.list_items("WorkHistory"))

        # Step 1: Sales creates a new Opportunity (Phase 1, Outcome=進行中, Property unbound).
        sales_user = store.ensure_user("担当営業テスト(架空)")
        opp = store.create_item(
            "Opportunities",
            {
                "Title": f"【新築工事】{customer['Title']} / OPP-0901",
                "OpportunityId": "OPP-0901",
                "CustomerId": customer["Id"],
                "CustomerCode": customer["CustomerId"],
                "Phase": "1.資料請求/問い合わせ",
                "Outcome": "進行中",
                "WorkCategory": "新築工事",
                "SalesOwner": "担当営業テスト(架空)",
                "SalesOwnerPerson": sales_user,
                "YomiRank": "C",
                "ExpectedCloseOn": "2027-03-31",
                "EstimatedAmount": 35000000,
                "NextActionNote": "初回面談日程の調整(架空)",
            },
        )

        # Progressing to Phase 7 while Outcome=進行中 must NOT trigger WorkHistory creation.
        store.update_item(
            "Opportunities",
            opp["Id"],
            {"Phase": "7.契約", "Outcome": "進行中", "YomiRank": "Close"},
        )
        res_in_progress = run_opportunity_to_work(store, opp["Id"], system="F1")
        self.assertEqual(res_in_progress.status, "SKIPPED_CONDITION")
        self.assertEqual(len(store.list_items("WorkHistory")), works_before)

        # Step 2/3 Gate: Setting Outcome=成約 BEFORE linking a verified Property must fail closed.
        store.update_item("Opportunities", opp["Id"], {"Outcome": "成約"})
        res_no_prop = run_opportunity_to_work(store, opp["Id"], system="F1")
        self.assertEqual(res_no_prop.status, "FAILED")
        self.assertEqual(res_no_prop.error_code, "PROPERTY_REQUIRED")
        self.assertEqual(len(store.list_items("WorkHistory")), works_before)
        self.assertIsNone(store.get_item("Opportunities", opp["Id"])["WorkId"])
        # Confirm ActivityLogs recorded PropertyIssue + PROPERTY_REQUIRED without PII.
        prop_issue_logs = [
            a
            for a in store.list_items("ActivityLogs")
            if a.get("ErrorCode") == "PROPERTY_REQUIRED" and "OPP-0901" in (a.get("Summary") or "")
        ]
        self.assertEqual(len(prop_issue_logs), 1)
        self.assertEqual(prop_issue_logs[0]["ActivityType"], "PropertyIssue")
        # Opportunity remains visible in the unlinked-won monitoring CAML view.
        unlinked_won = evaluate_caml_view(store, "Opportunities", WON_WITHOUT_WORK_VIEW_CAML)
        self.assertTrue(any(o["OpportunityId"] == "OPP-0901" for o in unlinked_won))

        # Step 3: Register a new Property for the same customer and bind Lookup + PropertyCode.
        new_prop = store.create_item(
            "Properties",
            {
                "Title": "C1001 新築計画物件(架空)",
                "PropertyId": "B0901",
                "Customer": customer["Id"],
                "CustomerCode": customer["CustomerId"],
                "City": "サンプル市中央",
                "BuildingType": "戸建",
                "BuiltYear": 2027,
                "BuiltAgeBand": "1ヶ月点検",
                "BuildingName": "テスト邸(架空)",
            },
        )
        store.update_item(
            "Opportunities",
            opp["Id"],
            {"Property": new_prop["Id"], "PropertyCode": new_prop["PropertyId"]},
        )

        # Step 4: Re-run transition -> creates WorkHistory (ContractStatus='本契約') & links WorkId.
        res_created = run_opportunity_to_work(store, opp["Id"], system="F1")
        self.assertEqual(res_created.status, "CREATED")
        self.assertEqual(len(store.list_items("WorkHistory")), works_before + 1)
        work = store.get_item("WorkHistory", res_created.work_sp_id)
        opp_linked = store.get_item("Opportunities", opp["Id"])
        self.assertEqual(opp_linked["WorkId"], work["Id"])
        self.assertEqual(work["Opportunity"], opp["Id"])
        self.assertEqual(work["OpportunityCode"], "OPP-0901")
        self.assertEqual(work["Property"], new_prop["Id"])
        self.assertEqual(work["PropertyCode"], "B0901")
        self.assertEqual(work["Customer"], customer["Id"])
        self.assertEqual(work["CustomerCode"], "C1001")
        self.assertEqual(work["WorkClass"], "通常")
        self.assertEqual(work["WorkType"], "新築")
        self.assertEqual(work["WorkStatus"], "図面確定")
        self.assertEqual(work["ContractStatus"], "本契約")
        self.assertEqual(work["ContractSignedOn"], "2026-12-03")
        self.assertEqual(work["Source"], "Opportunity転記")

        # Idempotent reruns via both F1 (auto) and F2 (manual button) create 0 duplicates.
        self.assertEqual(
            run_opportunity_to_work(store, opp["Id"], system="F1").status,
            "SKIPPED_ALREADY_LINKED",
        )
        self.assertEqual(
            run_opportunity_to_work(store, opp["Id"], system="F2").status,
            "SKIPPED_ALREADY_LINKED",
        )
        self.assertEqual(len(store.list_items("WorkHistory")), works_before + 1)
        self.assertEqual(evaluate_caml_view(store, "Opportunities", WON_WITHOUT_WORK_VIEW_CAML), [])

        # Progress WorkHistory through construction phases to handover (引き渡し).
        clock_box[0] = clock_box[0] + timedelta(days=30)
        store.update_item(
            "WorkHistory",
            work["Id"],
            {"WorkStatus": "着工", "StartDate": "2027-01-02"},
        )
        clock_box[0] = clock_box[0] + timedelta(days=150)
        store.update_item(
            "WorkHistory",
            work["Id"],
            {"WorkStatus": "引き渡し", "CompletedOn": "2027-06-01"},
        )
        # Progressed WorkHistory must refuse rollback.
        rb = rollback_work_history(store, work["Id"])
        self.assertEqual(rb.status, "REFUSED_PROGRESSED")

        # Step 5a: Post-handover free inspection in AfterService linked to Property & WorkHistory.
        as_free = after_ledger.add_item(
            {
                "Title": "【定期点検】B0901 1年定期点検(架空)",
                "AfterServiceId": "AS-0901",
                "CustomerCode": "C1001",
                "PropertyCode": "B0901",
                "RelatedWorkCode": work["WorkId"],
                "Customer": customer["Id"],
                "Property": new_prop["Id"],
                "RelatedWork": work["Id"],
                "Status": "未対応",
                "Category": "定期点検",
                "Priority": "中",
                "AssignedTo": "担当営業テスト(架空)",
                "AssignedToPerson": sales_user,
                "ReceivedOn": "2028-05-15",
                "ScheduledOn": "2028-06-01",
                "CompletedOn": None,
                "WarrantyType": "20年長期",
                "IsBillable": "無償",
                "Summary": "引渡後1年定期点検の日程調整(架空)",
                "ResolutionNote": None,
            }
        )
        self.assertTrue(
            any(r["AfterServiceId"] == as_free["AfterServiceId"] for r in after_ledger.filter_scheduled_inspections())
        )
        self.assertTrue(
            any(r["AfterServiceId"] == as_free["AfterServiceId"] for r in after_ledger.filter_open_after_service())
        )

        # Step 5b: Billable repair escalation -> separate paid WorkHistory + AfterService link.
        paid_followup_work = store.create_item(
            "WorkHistory",
            {
                "Title": "有償建具改修(架空)",
                "WorkId": store.next_work_id(),
                "Customer": customer["Id"],
                "CustomerCode": "C1001",
                "Property": new_prop["Id"],
                "PropertyCode": "B0901",
                "WorkClass": "小口",
                "WorkType": "内装リフォーム",
                "WorkStatus": "引き渡し",
                "StartDate": "2028-07-01",
                "CompletedOn": "2028-07-03",
                "Amount": 180000,
                "AssignedTo": "担当営業テスト(架空)",
                "Source": "システム入力",
            },
        )
        after_ledger.add_item(
            {
                "Title": "【不具合・修繕】B0901 建具追加改修(架空)",
                "AfterServiceId": "AS-0902",
                "CustomerCode": "C1001",
                "PropertyCode": "B0901",
                "RelatedWorkCode": paid_followup_work["WorkId"],
                "Customer": customer["Id"],
                "Property": new_prop["Id"],
                "RelatedWork": paid_followup_work["Id"],
                "Status": "完了",
                "Category": "不具合・修繕",
                "Priority": "中",
                "AssignedTo": "担当営業テスト(架空)",
                "AssignedToPerson": sales_user,
                "ReceivedOn": "2028-06-20",
                "ScheduledOn": "2028-06-25",
                "CompletedOn": "2028-07-03",
                "WarrantyType": "対象外",
                "IsBillable": "有償発展",
                "Summary": "有償修繕として別工事へ発展(架空)",
                "ResolutionNote": f"別工事 {paid_followup_work['WorkId']} として完了(架空)",
            }
        )
        # Completed AfterService is excluded from open-afterservice view.
        self.assertFalse(
            any(r["AfterServiceId"] == "AS-0902" for r in after_ledger.filter_open_after_service())
        )

        # Full 6-list contract & cross-list integrity validation must report 0 findings.
        self.assertEqual(verify_store_integrity(store), [])
        self.assertEqual(validate_store_against_contract(store), [])
        self.assertEqual(after_ledger.verify_integrity_and_contract(), [])
        # Committed Opportunities view traces the closed win cleanly.
        closed_opps = run_named_schema_view(store, "Opportunities", "終了商談一覧")
        self.assertTrue(
            any(r["OpportunityId"] == "OPP-0901" and r["WorkId"] == work["WorkId"] for r in closed_opps)
        )

    def test_opportunity_gates_small_work_lost_and_contract_cancellation_boundaries(self):
        store, _ = _make_store()
        customer = store.get_by_key("CustomersV1", "C1002")
        prop = store.get_by_key("Properties", "B0002")
        self.assertIsNotNone(customer)
        self.assertIsNotNone(prop)
        works_before = len(store.list_items("WorkHistory"))

        # 1. Small work (<1M JPY) at Phase=7.契約 / Outcome=成約 is excluded (no WorkHistory, no error log).
        small_opp = store.create_item(
            "Opportunities",
            {
                "Title": "【小口工事(100万円未満)】テスト(架空) / OPP-0902",
                "OpportunityId": "OPP-0902",
                "CustomerId": customer["Id"],
                "CustomerCode": customer["CustomerId"],
                "Property": prop["Id"],
                "PropertyCode": prop["PropertyId"],
                "Phase": "7.契約",
                "Outcome": "成約",
                "WorkCategory": "小口工事(100万円未満)",
                "EstimatedAmount": 400000,
            },
        )
        res_small = run_opportunity_to_work(store, small_opp["Id"], system="F1")
        self.assertEqual(res_small.status, "SKIPPED_OUT_OF_SCOPE")
        self.assertEqual(res_small.activity_log_ids, [])
        self.assertEqual(len(store.list_items("WorkHistory")), works_before)

        # 2. Lost opportunity preserves pre-loss Phase and records LostReason without creating WorkHistory.
        lost_opp = store.create_item(
            "Opportunities",
            {
                "Title": "【リフォーム工事(100万円以上)】テスト(架空) / OPP-0903",
                "OpportunityId": "OPP-0903",
                "CustomerId": customer["Id"],
                "CustomerCode": customer["CustomerId"],
                "Property": prop["Id"],
                "PropertyCode": prop["PropertyId"],
                "Phase": "5.プラン申込/概算見積り",
                "Outcome": "失注",
                "LostReason": "競合",
                "WorkCategory": "リフォーム工事(100万円以上)",
            },
        )
        res_lost = run_opportunity_to_work(store, lost_opp["Id"], system="F1")
        self.assertEqual(res_lost.status, "SKIPPED_CONDITION")
        self.assertEqual(
            store.get_item("Opportunities", lost_opp["Id"])["Phase"],
            "5.プラン申込/概算見積り",
        )
        self.assertEqual(len(store.list_items("WorkHistory")), works_before)

        # 3. Post-win cancellation (成約 -> 契約解除) never auto-deletes or mutates WorkHistory.
        won_opp = store.get_by_key("Opportunities", "OPP-0001")
        self.assertIsNotNone(won_opp)
        store.update_item("Opportunities", won_opp["Id"], {"Phase": "7.契約", "Outcome": "成約"})
        res_win = run_opportunity_to_work(store, won_opp["Id"], system="F1")
        self.assertEqual(res_win.status, "CREATED")
        store.update_item("Opportunities", won_opp["Id"], {"Outcome": "契約解除"})
        res_cancel = run_opportunity_to_work(store, won_opp["Id"], system="F1")
        self.assertEqual(res_cancel.status, "SKIPPED_CONDITION")
        still_present = store.get_item("WorkHistory", res_win.work_sp_id)
        self.assertIsNotNone(still_present)
        self.assertEqual(still_present["ContractStatus"], "本契約")

        self.assertEqual(verify_store_integrity(store), [])
        self.assertEqual(validate_store_against_contract(store), [])

    def test_afterservice_fixture_and_cross_list_referential_integrity(self):
        store, _ = _make_store()
        after_ledger = SyntheticAfterServiceLedger(store)
        after_ledger.load_sample_csv()

        self.assertGreaterEqual(len(after_ledger.items), 10)
        self.assertEqual(after_ledger.verify_integrity_and_contract(), [])
        self.assertTrue(any(r["IsBillable"] == "有償発展" and r["RelatedWorkCode"] for r in after_ledger.items))

    def test_afterservice_negative_controls_reject_orphan_mismatch_duplicate_and_pii(self):
        store, _ = _make_store()
        after_ledger = SyntheticAfterServiceLedger(store)
        after_ledger.load_sample_csv()

        cust1 = store.get_by_key("CustomersV1", "C1001")
        prop2 = store.get_by_key("Properties", "B0002")  # belongs to C1002
        self.assertIsNotNone(cust1)
        self.assertIsNotNone(prop2)

        # 1. Cross-customer property mismatch + billable without RelatedWorkCode + PII leak
        after_ledger.add_item(
            {
                "Title": "不正テスト1(架空)",
                "AfterServiceId": "AS-9901",
                "CustomerCode": "C1001",
                "PropertyCode": "B0002",
                "RelatedWorkCode": None,
                "Customer": cust1["Id"],
                "Property": prop2["Id"],
                "RelatedWork": None,
                "Status": "未対応",
                "Category": "不具合・修繕",
                "Priority": "高",
                "AssignedTo": "担当営業テスト(架空)",
                "AssignedToPerson": None,
                "ReceivedOn": "2026-12-03",
                "ScheduledOn": None,
                "CompletedOn": None,
                "WarrantyType": "対象外",
                "IsBillable": "有償発展",
                "Summary": "連絡先 090-1234-5678(架空)",
                "ResolutionNote": None,
            }
        )
        # 2. Duplicate AfterServiceId + orphan PropertyCode + orphan RelatedWorkCode
        after_ledger.add_item(
            {
                "Title": "不正テスト2(架空)",
                "AfterServiceId": "AS-0001",
                "CustomerCode": "C1001",
                "PropertyCode": "B9999",
                "RelatedWorkCode": "W99999",
                "Customer": cust1["Id"],
                "Property": None,
                "RelatedWork": None,
                "Status": "未対応",
                "Category": "定期点検",
                "Priority": "低",
                "AssignedTo": "担当営業テスト(架空)",
                "AssignedToPerson": None,
                "ReceivedOn": "2026-12-03",
                "ScheduledOn": None,
                "CompletedOn": None,
                "WarrantyType": "20年長期",
                "IsBillable": "無償",
                "Summary": "孤児物件・孤児工事の負の対照(架空)",
                "ResolutionNote": None,
            }
        )

        codes = {f.code for f in after_ledger.verify_integrity_and_contract()}
        self.assertIn("PROPERTY_CUSTOMER_MISMATCH", codes)
        self.assertIn("BILLABLE_MISSING_RELATED_WORK", codes)
        self.assertIn("AFTERSERVICE_PII_LEAK", codes)
        self.assertIn("DUPLICATE_BUSINESS_KEY", codes)
        self.assertIn("ORPHAN_PROPERTY_CODE", codes)
        self.assertIn("ORPHAN_RELATED_WORK_CODE", codes)

    def test_schema_baseline_reconciliation_assertions(self):
        """Assert the audited SSOT schema facts in docs/flows/opportunity_input_flow_audit.md."""
        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8-sig"))
        by_name = {lst["internalName"]: lst for lst in schema["lists"]}

        # Contracts list was added to provisioning/schema/lists.json by the sandbox sync (#274).
        self.assertIn("Contracts", by_name)

        # Properties has no Contract/Opportunity idempotency key column yet (PR #208 audit gap).
        prop_fields = {f["internalName"] for f in by_name["Properties"]["fields"]}
        self.assertNotIn("OpportunityId", prop_fields)
        self.assertNotIn("ContractId", prop_fields)

        # Opportunities has L1-L5 lock fields + Property/WorkId links, but lacks '成約済み(工事未作成)' view.
        opp_fields = {f["internalName"] for f in by_name["Opportunities"]["fields"]}
        self.assertTrue(
            {"OpportunityId", "CustomerId", "CustomerCode", "Phase", "Outcome", "Property", "PropertyCode", "WorkId", "WorkCreationLock", "LockToken"}.issubset(
                opp_fields
            )
        )
        opp_views = {v["name"] for v in by_name["Opportunities"].get("views", [])}
        self.assertEqual(opp_views, {"進行中の商談", "フェーズ別商談", "顧客別商談", "終了商談一覧"})

        # WorkHistory uses all 20 SharePoint index slots, including CompletionFiscalYear for the annual handover board.
        wh_indexed = sum(1 for f in by_name["WorkHistory"]["fields"] if f.get("indexed"))
        self.assertEqual(wh_indexed, 20)

        # ActivityLogs has ErrorCode + PropertyIssue, and currently defines 0 views (lacks '要物件確認').
        act_fields = {f["internalName"]: f for f in by_name["ActivityLogs"]["fields"]}
        self.assertIn("ErrorCode", act_fields)
        self.assertIn("PROPERTY_REQUIRED", act_fields["ErrorCode"]["choices"])
        self.assertIn("SWEEP_REF_NONZERO", act_fields["ErrorCode"]["choices"])
        self.assertIn("PropertyIssue", act_fields["ActivityType"]["choices"])
        self.assertEqual(by_name["ActivityLogs"].get("views", []), [])

        # AfterService defines AfterServiceId (unique), RelatedWork/RelatedWorkCode, AssignedToPerson, and 3 views.
        as_fields = {f["internalName"]: f for f in by_name["AfterService"]["fields"]}
        self.assertTrue(as_fields["AfterServiceId"]["unique"])
        self.assertIn("RelatedWork", as_fields)
        self.assertIn("RelatedWorkCode", as_fields)
        self.assertIn("AssignedToPerson", as_fields)
        as_views = {v["name"] for v in by_name["AfterService"].get("views", [])}
        self.assertEqual(as_views, {"定期点検予定", "未完了アフター", "物件別アフター履歴"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
