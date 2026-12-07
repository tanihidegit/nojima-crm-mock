import copy
import sys
import unittest
from pathlib import Path

# ``python -I`` omits the repository from sys.path; add this test's repository root.
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from tools.after_service.harness import (
    ProtocolError, audit_billable_links, cancel_derived_work, choices,
    create_billable_work, validate_after_service,
)


class AfterServiceHarnessTests(unittest.TestCase):
    def setUp(self):
        self.customer = {"CustomerId": "C1001"}
        self.property = {"PropertyId": "P1001", "CustomerCode": "C1001"}
        self.work = {"WorkId": "W1001", "WorkClass": "小口", "CustomerCode": "C1001",
                     "AfterServiceId": "AS-0001"}
        self.after = {"AfterServiceId": "AS-0001", "CustomerCode": "C1001",
                      "PropertyCode": "P1001", "Customer": "C1001", "Property": "P1001",
                      "Status": choices("AfterService", "Status")[0],
                      "Category": choices("AfterService", "Category")[0],
                      "IsBillable": "無償", "Summary": "点検"}

    def test_schema_choices_are_canonical(self):
        for field in ("Status", "Category", "IsBillable"):
            self.assertTrue(choices("AfterService", field))

    def test_valid_after_service(self):
        self.assertEqual([], validate_after_service(self.after, customers=[self.customer],
                                                     properties=[self.property], works=[]))

    def test_customer_lookup_can_be_uncompleted(self):
        self.after["Customer"] = None
        self.assertEqual([], validate_after_service(self.after, customers=[], properties=[self.property], works=[]))

    def test_property_lookup_can_be_uncompleted(self):
        self.after["Property"] = ""
        self.assertEqual([], validate_after_service(self.after, customers=[self.customer], properties=[], works=[]))

    def test_choice_values_rejected_when_unknown(self):
        self.after["Status"] = "未定義"
        self.assertIn("INVALID_STATUS", validate_after_service(self.after, customers=[], properties=[], works=[]))

    def test_customer_lookup_code_mismatch(self):
        self.after["CustomerCode"] = "C9999"
        self.assertIn("CUSTOMER_LOOKUP_INVALID", validate_after_service(self.after, customers=[self.customer], properties=[], works=[]))

    def test_property_customer_mismatch(self):
        self.assertIn("PARENT_CUSTOMER_MISMATCH", validate_after_service(self.after, customers=[self.customer], properties=[{"PropertyId": "P1001", "CustomerCode": "C9999"}], works=[]))

    def test_billable_without_related_work(self):
        self.after["IsBillable"] = "有償発展"
        self.assertIn("BILLABLE_MISSING_RELATED_WORK", validate_after_service(self.after, customers=[], properties=[], works=[]))

    def test_create_small_work_and_set_both_links(self):
        self.after["IsBillable"] = "有償発展"
        works = []
        row = create_billable_work(self.after, works, work_id="W2001")
        self.assertEqual("小口", row["WorkClass"])
        self.assertEqual(("W2001", "W2001"), (self.after["RelatedWork"], self.after["RelatedWorkCode"]))

    def test_duplicate_creation_is_idempotent(self):
        self.after["IsBillable"] = "有償発展"
        works = []
        created = create_billable_work(self.after, works, work_id="W2001")
        again = create_billable_work(self.after, works, work_id="W9999")
        self.assertIs(created, again)
        self.assertEqual(1, len(works))

    def test_misaligned_existing_reverse_link_stops_duplicate(self):
        self.after["IsBillable"] = "有償発展"
        works = [self.work]
        with self.assertRaises(ProtocolError) as ctx:
            create_billable_work(self.after, works, work_id="W2002")
        self.assertEqual("LOOKUP_CODE_MISMATCH", ctx.exception.code)
        self.assertEqual(1, len(works))

    def test_audit_detects_missing_link_and_orphan_work(self):
        self.after["IsBillable"] = "有償発展"
        findings = audit_billable_links([self.after], [dict(self.work, AfterServiceId="AS-ORPHAN")])
        self.assertIn("BILLABLE_MISSING_RELATED_WORK:AS-0001", findings)
        self.assertIn("ORPHAN_SMALL_WORK:W1001", findings)

    def test_cancel_c5_unlinks_atomically_without_deleting_work(self):
        self.after.update(IsBillable="有償発展", RelatedWork="W1001", RelatedWorkCode="W1001")
        before_work = copy.deepcopy(self.work)
        result = cancel_derived_work(self.after, [self.work])
        self.assertEqual(1, result["writes"])
        self.assertIsNone(self.after["RelatedWork"])
        self.assertIsNone(self.after["RelatedWorkCode"])
        self.assertEqual("無償", self.after["IsBillable"])
        self.assertEqual("調査中", self.after["Status"])
        self.assertEqual(before_work, self.work)

    def test_cancel_lookup_code_mismatch_has_zero_writes_and_no_mutation(self):
        self.after.update(IsBillable="有償発展", RelatedWork="W1001", RelatedWorkCode="W9999")
        before = copy.deepcopy(self.after)
        with self.assertRaises(ProtocolError) as ctx:
            cancel_derived_work(self.after, [self.work])
        self.assertEqual("LOOKUP_CODE_MISMATCH", ctx.exception.code)
        self.assertEqual(before, self.after)

    def test_cancel_parent_customer_mismatch_has_zero_writes(self):
        self.after.update(IsBillable="有償発展", RelatedWork="W1001", RelatedWorkCode="W1001", CustomerCode="C9999")
        before = copy.deepcopy(self.after)
        with self.assertRaises(ProtocolError) as ctx:
            cancel_derived_work(self.after, [self.work])
        self.assertEqual("PARENT_CUSTOMER_MISMATCH", ctx.exception.code)
        self.assertEqual(before, self.after)

    def test_cancel_refuses_missing_half_and_preserves_x9_state(self):
        self.after.update(IsBillable="無償", RelatedWork=None, RelatedWorkCode="W1001")
        before = copy.deepcopy(self.after)
        with self.assertRaises(ProtocolError) as ctx:
            cancel_derived_work(self.after, [self.work])
        self.assertEqual("LOOKUP_CODE_MISMATCH", ctx.exception.code)
        self.assertEqual(before, self.after)

    def test_cancel_second_execution_has_zero_writes_and_no_difference(self):
        self.after.update(IsBillable="有償発展", RelatedWork="W1001", RelatedWorkCode="W1001")
        cancel_derived_work(self.after, [self.work])
        before = copy.deepcopy(self.after)
        result = cancel_derived_work(self.after, [self.work])
        self.assertEqual(0, result["writes"])
        self.assertFalse(result["changed"])
        self.assertEqual(before, self.after)


if __name__ == "__main__":
    unittest.main()
