from datetime import datetime
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.crm_intake.intake import CrmIntake, IntakeValidationError
from tools.crm_intake.tenant_adapter import AllocationError, allocate_and_create
from tools.opp_to_work.store import JST, SandboxStore, SchemaViolationError


class OneUniqueConflictStore(SandboxStore):
    """Simulates another approved writer winning the first allocated ID."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.injected_conflict = False

    def create_item(self, list_name, fields, **kwargs):
        if list_name == "Opportunities" and not self.injected_conflict:
            self.injected_conflict = True
            super().create_item(list_name, fields, **kwargs)  # competing writer committed first
            raise SchemaViolationError("UNIQUE_VIOLATION")
        return super().create_item(list_name, fields, **kwargs)


class AlwaysUniqueConflictStore(SandboxStore):
    """Every candidate is claimed by a concurrent writer to prove retry fencing."""

    def create_item(self, list_name, fields, **kwargs):
        if list_name == "Opportunities":
            super().create_item(list_name, fields, **kwargs)
            raise SchemaViolationError("UNIQUE_VIOLATION")
        return super().create_item(list_name, fields, **kwargs)


class CrmIntakeTests(unittest.TestCase):
    def setUp(self):
        self.store = SandboxStore(clock=lambda: datetime(2026, 12, 22, 9, 0, tzinfo=JST))
        self.customer = self.store.create_item("CustomersV1", {"Title": "入力顧客(架空)", "CustomerId": "C2061"})
        self.property = self.store.create_item("Properties", {
            "Title": "入力物件(架空)", "PropertyId": "B1056", "Customer": self.customer["Id"], "CustomerCode": "C2061", "City": "架空市",
        })
        self.gate = CrmIntake(self.store)

    def test_customer_defaults_are_applied_on_new_item(self):
        self.assertEqual(self.customer["CustomerStatus"], "見込み")
        self.assertEqual(self.customer["RegisteredOn"], "2026-12-22")

    def test_customer_property_opportunity_work_after_chain_uses_managed_ids_and_mirrors(self):
        opp = self.gate.create("Opportunities", {"Title": "商談(架空)", "CustomerId": self.customer["Id"]})
        work = self.gate.create("WorkHistory", {
            "Title": "工事(架空)", "Customer": self.customer["Id"], "Property": self.property["Id"],
            "WorkClass": "通常", "WorkStatus": "図面確定", "Opportunity": opp["Id"],
        })
        after = self.gate.create("AfterService", {
            "Title": "アフター(架空)", "Customer": self.customer["Id"], "Property": self.property["Id"],
            "RelatedWork": work["Id"], "Status": "未対応", "Category": "定期点検", "ReceivedOn": "2026-12-22", "Summary": "点検受付(架空)",
        })
        self.assertRegex(opp["OpportunityId"], r"^OPP-\d{5,}$")
        self.assertRegex(work["WorkId"], r"^W\d{5,}$")
        self.assertRegex(after["AfterServiceId"], r"^AS-\d{4,}$")
        self.assertEqual((opp["CustomerCode"], work["CustomerCode"], after["CustomerCode"]), ("C2061",) * 3)
        self.assertEqual((work["PropertyCode"], after["PropertyCode"]), ("B1056",) * 2)
        self.assertEqual((work["OpportunityCode"], after["RelatedWorkCode"]), (opp["OpportunityId"], work["WorkId"]))

    def test_manual_id_and_unpaired_or_mismatched_codes_are_rejected(self):
        managed_id_attempts = (
            ("Opportunities", "OpportunityId", "OPP-9999", {"Title": "商談(架空)", "CustomerId": self.customer["Id"]}),
            ("WorkHistory", "WorkId", "W99999", {"Title": "工事(架空)", "Customer": self.customer["Id"], "Property": self.property["Id"], "WorkClass": "通常", "WorkStatus": "図面確定"}),
            ("AfterService", "AfterServiceId", "AS-9999", {"Title": "アフター(架空)", "Customer": self.customer["Id"], "Property": self.property["Id"], "Status": "未対応", "Category": "定期点検", "ReceivedOn": "2026-12-22", "Summary": "点検受付(架空)"}),
        )
        for list_name, key_name, manual_id, fields in managed_id_attempts:
            with self.subTest(list=list_name), self.assertRaisesRegex(IntakeValidationError, "ID_MANAGED"):
                self.gate.create(list_name, dict(fields, **{key_name: manual_id}))
        with self.assertRaisesRegex(IntakeValidationError, "LOOKUP_REQUIRED"):
            self.gate.create("Opportunities", {"Title": "商談(架空)", "CustomerCode": "C2061"})
        with self.assertRaisesRegex(IntakeValidationError, "LOOKUP_CODE_MISMATCH"):
            self.gate.create("Opportunities", {"Title": "商談(架空)", "CustomerId": self.customer["Id"], "CustomerCode": "C9999"})

    def test_auto_numbers_are_unique_per_managed_list(self):
        first = self.gate.create("Opportunities", {"Title": "商談1(架空)", "CustomerId": self.customer["Id"]})
        second = self.gate.create("Opportunities", {"Title": "商談2(架空)", "CustomerId": self.customer["Id"]})
        work1 = self.gate.create("WorkHistory", {"Title": "工事1(架空)", "Customer": self.customer["Id"], "Property": self.property["Id"], "WorkClass": "通常", "WorkStatus": "図面確定"})
        work2 = self.gate.create("WorkHistory", {"Title": "工事2(架空)", "Customer": self.customer["Id"], "Property": self.property["Id"], "WorkClass": "通常", "WorkStatus": "図面確定"})
        after1 = self.gate.create("AfterService", {"Title": "アフター1(架空)", "Customer": self.customer["Id"], "Property": self.property["Id"], "Status": "未対応", "Category": "定期点検", "ReceivedOn": "2026-12-22", "Summary": "点検受付1(架空)"})
        after2 = self.gate.create("AfterService", {"Title": "アフター2(架空)", "Customer": self.customer["Id"], "Property": self.property["Id"], "Status": "未対応", "Category": "定期点検", "ReceivedOn": "2026-12-22", "Summary": "点検受付2(架空)"})
        self.assertEqual(6, len({first["OpportunityId"], second["OpportunityId"], work1["WorkId"], work2["WorkId"], after1["AfterServiceId"], after2["AfterServiceId"]}))

    def test_all_sequential_business_ids_are_allocated_and_existing_rows_are_unchanged(self):
        """All user-facing sequence keys share the same blank/manual-ID gate.

        Snapshot, import-ledger, and request keys are deliberately omitted: they
        are deterministic idempotency/technical keys, not user-entered sequence
        numbers.  This checks that adding a new item never mutates the existing
        customer or property used as the Lookup source.
        """
        before_customer = dict(self.customer)
        before_property = dict(self.property)
        customer = self.gate.create("CustomersV1", {"Title": "新規顧客(架空)"})
        property_item = self.gate.create("Properties", {
            "Title": "新規物件(架空)", "Customer": customer["Id"], "City": "架空市",
        })
        vendor = self.gate.create("Vendors", {
            "Title": "新規業者(架空)", "VendorName": "新規業者(架空)",
            "VendorNameNormalized": "しんきぎょうしゃ", "VendorType": "法人", "Status": "有効",
        })
        work = self.gate.create("WorkHistory", {
            "Title": "関連工事(架空)", "Customer": customer["Id"], "Property": property_item["Id"],
            "WorkClass": "通常", "WorkStatus": "図面確定",
        })
        assignment = self.gate.create("SubcontractAssignments", {
            "Title": "業者割当(架空)", "Property": property_item["Id"], "Work": work["Id"],
            "TradeCategory": "大工", "Vendor": vendor["Id"],
        })
        payment = self.gate.create("Payments", {
            "Title": "入金(架空)", "WorkId": work["Id"], "CustomerId": customer["Id"],
            "PaymentType": "契約金", "PaymentStatus": "請求前",
        })
        equipment = self.gate.create("PropertyEquipment", {
            "Title": "設備(架空)", "Property": property_item["Id"], "Vendor": vendor["Id"],
            "EquipmentCategory": "キッチン",
        })
        inspection = self.gate.create("PropertyInspection", {
            "Title": "点検(架空)", "Property": property_item["Id"],
            "InspectionType": "12ヶ月点検", "InspectionStatus": "予定",
        })
        self.assertRegex(customer["CustomerId"], r"^C\d{4,}$")
        self.assertRegex(property_item["PropertyId"], r"^B\d{4,}$")
        self.assertEqual((vendor["VendorId"], assignment["AssignmentId"], payment["PaymentId"]),
                         ("V0001", "SA-0001", "PAY-0001"))
        self.assertEqual((equipment["EquipmentId"], inspection["InspectionId"]), ("EQ-0001", "IN-0001"))
        self.assertEqual((property_item["CustomerCode"], assignment["VendorCode"], payment["WorkCode"]),
                         (customer["CustomerId"], vendor["VendorId"], work["WorkId"]))
        self.assertEqual((equipment["PropertyCode"], inspection["PropertyCode"]),
                         (property_item["PropertyId"], property_item["PropertyId"]))
        self.assertEqual(self.customer, before_customer)
        self.assertEqual(self.property, before_property)

    def test_all_sequential_business_ids_reject_manual_input(self):
        for list_name, key_name in (
            ("CustomersV1", "CustomerId"), ("Properties", "PropertyId"),
            ("Vendors", "VendorId"), ("SubcontractAssignments", "AssignmentId"),
            ("Payments", "PaymentId"), ("PropertyEquipment", "EquipmentId"),
            ("PropertyInspection", "InspectionId"),
        ):
            with self.subTest(list=list_name), self.assertRaisesRegex(IntakeValidationError, "ID_MANAGED"):
                self.gate.create(list_name, {key_name: "MANUAL"})

    def test_unique_conflict_rereads_and_retries(self):
        store = OneUniqueConflictStore(clock=lambda: datetime(2026, 12, 22, 9, 0, tzinfo=JST))
        customer = store.create_item("CustomersV1", {"Title": "競合顧客(架空)", "CustomerId": "C2062"})
        gate = CrmIntake(store)
        created = gate.create("Opportunities", {"Title": "競合商談(架空)", "CustomerId": customer["Id"]})
        self.assertTrue(store.injected_conflict)
        self.assertEqual("OPP-00002", created["OpportunityId"])
        self.assertEqual(["OPP-00001", "OPP-00002"], [x["OpportunityId"] for x in store.list_items("Opportunities")])

    def test_unique_conflicts_stop_after_the_declared_three_retries(self):
        store = AlwaysUniqueConflictStore(clock=lambda: datetime(2026, 12, 22, 9, 0, tzinfo=JST))
        customer = store.create_item("CustomersV1", {"Title": "競合上限顧客(架空)", "CustomerId": "C2063"})
        with self.assertRaisesRegex(IntakeValidationError, "ID_ALLOCATION_RETRY_EXHAUSTED"):
            CrmIntake(store).create("Opportunities", {"Title": "競合上限商談(架空)", "CustomerId": customer["Id"]})
        self.assertEqual(4, len(store.list_items("Opportunities")))  # initial attempt + 3 retries

    def test_work_id_does_not_reuse_a_recycled_legacy_five_digit_value(self):
        first = self.gate.create("WorkHistory", {"Title": "旧工事(架空)", "Customer": self.customer["Id"], "Property": self.property["Id"], "WorkClass": "通常", "WorkStatus": "図面確定"})
        self.store.soft_delete_item("WorkHistory", first["Id"])
        second = self.gate.create("WorkHistory", {"Title": "新工事(架空)", "Customer": self.customer["Id"], "Property": self.property["Id"], "WorkClass": "通常", "WorkStatus": "図面確定"})
        self.assertEqual(("W00001", "W00002"), (first["WorkId"], second["WorkId"]))

    def test_work_id_uses_maximum_compatible_existing_width_without_renumbering(self):
        store = SandboxStore.from_sample_csvs(clock=lambda: datetime(2026, 12, 22, 9, 0, tzinfo=JST))
        existing = store.list_items("WorkHistory")
        self.assertTrue(existing)
        self.assertTrue(all(re.fullmatch(r"W\d{4,}", row["WorkId"]) for row in existing))
        source = next(row for row in existing if row.get("Customer") and row.get("Property"))
        created = CrmIntake(store).create("WorkHistory", {
            "Title": "既存規約互換工事(架空)", "Customer": source["Customer"], "Property": source["Property"],
            "WorkClass": "通常", "WorkStatus": "図面確定",
        })
        maximum = max(int(row["WorkId"][1:]) for row in existing)
        self.assertEqual(maximum + 1, int(created["WorkId"][1:]))
        self.assertNotIn(created["WorkId"], {row["WorkId"] for row in existing})

    def test_tenant_adapter_rereads_after_concurrent_conflict_and_keeps_existing_rows_unchanged(self):
        """C/B use 4 digits and OPP uses 5; all roll over numerically, not lexically."""
        for list_name, field, prefix in (("CustomersV1", "CustomerId", "C"), ("Properties", "PropertyId", "B"),
                                         ("Opportunities", "OpportunityId", "OPP-")):
            with self.subTest(list=list_name):
                suffix = "99999" if list_name == "Opportunities" else "9999"
                rows = [{field: prefix + suffix}]
                before = [dict(row) for row in rows]
                calls = []

                def list_all(_name):
                    return [dict(row) for row in rows]

                def create(_name, payload):
                    calls.append(dict(payload))
                    if len(calls) == 1:  # a concurrent approved writer wins C/B10000
                        rows.append({field: payload[field]})
                        return 409, {}
                    rows.append(dict(payload))
                    return 201, {"fields": dict(payload)}

                item = allocate_and_create(
                    list_name, field,
                    {"prefix": prefix, "width": 5 if list_name == "Opportunities" else 4, "mode": "tenant-adapter-retry-required", "retryLimit": 3},
                    {"Title": "競合テスト(架空)"}, list_all, create,
                )
                self.assertEqual(prefix + "100001" if list_name == "Opportunities" else prefix + "10001", item["fields"][field])
                expected = [prefix + "100000", prefix + "100001"] if list_name == "Opportunities" else [prefix + "10000", prefix + "10001"]
                self.assertEqual(expected, [call[field] for call in calls])
                self.assertEqual(before, rows[:1])

    def test_tenant_adapter_rejects_manual_id_and_stops_after_three_rereads(self):
        rule = {"prefix": "OPP-", "width": 5, "mode": "tenant-adapter-retry-required", "retryLimit": 3}
        with self.assertRaisesRegex(AllocationError, "ID_MANAGED"):
            allocate_and_create("Opportunities", "OpportunityId", rule, {"OpportunityId": "OPP-1"}, lambda _: [], lambda *_: (201, {}))
        reads = []
        with self.assertRaisesRegex(AllocationError, "ID_ALLOCATION_RETRY_EXHAUSTED"):
            allocate_and_create(
                "Opportunities", "OpportunityId", rule, {},
                lambda _: reads.append(1) or [], lambda *_: (409, {}),
            )
        self.assertEqual(4, len(reads))


if __name__ == "__main__":
    unittest.main()
