from datetime import datetime
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.crm_intake.intake import CrmIntake, IntakeValidationError
from tools.opp_to_work.store import JST, SandboxStore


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
        self.assertRegex(opp["OpportunityId"], r"^OPP-\d{4,}$")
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


if __name__ == "__main__":
    unittest.main()
