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


class FailingUpdateDict(dict):
    def update(self, *args, **kwargs):
        raise RuntimeError("simulated update failure")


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

    def validate(self, after=None, customers=None, properties=None, works=None):
        return validate_after_service(after or self.after,
                                      customers=[self.customer] if customers is None else customers,
                                      properties=[self.property] if properties is None else properties,
                                      works=[] if works is None else works)

    def test_schema_choices_are_canonical(self):
        for field in ("Status", "Category", "IsBillable", "WorkStatus"):
            list_name = "WorkHistory" if field == "WorkStatus" else "AfterService"
            self.assertTrue(choices(list_name, field))

    def test_valid_after_service(self):
        self.assertEqual([], self.validate())

    def test_customer_lookup_can_be_uncompleted(self):
        self.after["Customer"] = None
        self.assertEqual([], self.validate())

    def test_property_lookup_can_be_uncompleted(self):
        self.after["Property"] = ""
        self.assertEqual([], self.validate())

    def test_choice_values_rejected_when_unknown(self):
        self.after["Status"] = "未定義"
        self.assertIn("INVALID_STATUS", self.validate())

    def test_invalid_billable_choice_rejected(self):
        self.after["IsBillable"] = "不明"
        self.assertIn("INVALID_ISBILLABLE", self.validate())

    def test_customer_lookup_code_mismatch(self):
        self.after["CustomerCode"] = "C9999"
        self.assertIn("CUSTOMER_LOOKUP_INVALID", self.validate())

    def test_missing_customer_code_fails_even_without_lookup(self):
        self.after.update(Customer=None, CustomerCode=" ")
        self.assertIn("CUSTOMER_CODE_INVALID", self.validate())

    def test_unknown_customer_code_fails_even_without_lookup(self):
        self.after.update(Customer=None, CustomerCode="C4040")
        self.assertIn("CUSTOMER_CODE_INVALID", self.validate())

    def test_nonstring_customer_code_is_invalid(self):
        self.after["CustomerCode"] = 123
        self.assertIn("CUSTOMER_CODE_INVALID", self.validate())

    def test_missing_property_code_fails_even_without_lookup(self):
        self.after.update(Property=None, PropertyCode="")
        self.assertIn("PROPERTY_CODE_INVALID", self.validate())

    def test_property_customer_mismatch_uses_canonical_code(self):
        props = [{"PropertyId": "P1001", "CustomerCode": "C9999"}]
        self.assertIn("PROPERTY_CUSTOMER_MISMATCH", self.validate(properties=props))

    def test_property_lookup_invalid(self):
        self.after["Property"] = "P4040"
        self.assertIn("PROPERTY_LOOKUP_INVALID", self.validate())

    def test_billable_without_related_work(self):
        self.after["IsBillable"] = "有償発展"
        self.assertIn("BILLABLE_MISSING_RELATED_WORK", self.validate())

    def test_work_lookup_invalid(self):
        self.after.update(RelatedWork="W4040", RelatedWorkCode="W4040")
        self.assertIn("WORK_LOOKUP_INVALID", self.validate())

    def test_work_customer_mismatch_uses_canonical_code(self):
        self.after.update(RelatedWork="W1001", RelatedWorkCode="W1001")
        self.assertIn("WORK_CUSTOMER_MISMATCH", self.validate(works=[dict(self.work, CustomerCode="C9999")]))

    def test_x9_code_without_lookup_is_detected_even_when_not_billable(self):
        self.after.update(IsBillable="無償", RelatedWork=None, RelatedWorkCode="W1001")
        self.assertIn("RELATED_WORK_CODE_WITHOUT_LOOKUP", self.validate(works=[self.work]))

    def test_whitespace_related_work_code_is_invalid(self):
        self.after.update(RelatedWork=None, RelatedWorkCode="   ")
        self.assertIn("WORK_LOOKUP_INVALID", self.validate())

    def test_duplicate_customer_key_is_x3_error(self):
        with self.assertRaises(ProtocolError) as ctx:
            self.validate(customers=[self.customer, dict(self.customer)])
        self.assertEqual("DUPLICATE_ID", ctx.exception.code)

    def test_duplicate_property_key_is_x3_error(self):
        with self.assertRaises(ProtocolError) as ctx:
            self.validate(properties=[self.property, dict(self.property)])
        self.assertEqual("DUPLICATE_ID", ctx.exception.code)

    def test_nonstring_index_key_is_rejected(self):
        with self.assertRaises(ProtocolError) as ctx:
            self.validate(works=[{"WorkId": []}])
        self.assertEqual("INVALID_ID", ctx.exception.code)

    def test_create_small_work_sets_required_fields_and_both_links(self):
        self.after["IsBillable"] = "有償発展"
        works = []
        row = create_billable_work(self.after, works, work_id="W2001")
        self.assertEqual("小口", row["WorkClass"])
        self.assertEqual("C1001", row["Customer"])
        self.assertEqual("C1001", row["CustomerCode"])
        self.assertIn(row["WorkStatus"], choices("WorkHistory", "WorkStatus"))
        self.assertEqual(row["WorkStatus"], "図面確定")
        self.assertEqual(("W2001", "W2001"), (self.after["RelatedWork"], self.after["RelatedWorkCode"]))

    def test_duplicate_creation_is_idempotent(self):
        self.after["IsBillable"] = "有償発展"
        works = []
        created = create_billable_work(self.after, works, work_id="W2001")
        again = create_billable_work(self.after, works, work_id="W9999")
        self.assertIs(created, again)
        self.assertEqual(1, len(works))

    def test_not_billable_rejected(self):
        with self.assertRaises(ProtocolError) as ctx:
            create_billable_work(self.after, [], work_id="W2001")
        self.assertEqual("NOT_BILLABLE", ctx.exception.code)

    def test_create_rejects_invalid_billable_value(self):
        self.after["IsBillable"] = "不明"
        with self.assertRaises(ProtocolError) as ctx:
            create_billable_work(self.after, [], work_id="W2001")
        self.assertEqual("INVALID_ISBILLABLE", ctx.exception.code)

    def test_create_validates_after_service_id_work_id_and_customer_code(self):
        self.after["IsBillable"] = "有償発展"
        for bad_asid in ("", "   ", 1):
            with self.subTest(bad_asid=bad_asid):
                self.after["AfterServiceId"] = bad_asid
                with self.assertRaises(ProtocolError):
                    create_billable_work(self.after, [], work_id="W2001")
        self.after["AfterServiceId"] = "AS-0001"
        for bad_work_id in ("", "  ", []):
            with self.subTest(bad_work_id=bad_work_id):
                with self.assertRaises(ProtocolError):
                    create_billable_work(self.after, [], work_id=bad_work_id)
        for bad_customer in ("", "   ", 7):
            with self.subTest(bad_customer=bad_customer):
                self.after["CustomerCode"] = bad_customer
                with self.assertRaises(ProtocolError):
                    create_billable_work(self.after, [], work_id="W2001")

    def test_duplicate_derived_work_rejected(self):
        self.after["IsBillable"] = "有償発展"
        rows = [self.work, dict(self.work, WorkId="W1002")]
        with self.assertRaises(ProtocolError) as ctx:
            create_billable_work(self.after, rows, work_id="W2001")
        self.assertEqual("DUPLICATE_DERIVED_WORK", ctx.exception.code)

    def test_existing_link_is_never_silently_overwritten(self):
        self.after.update(IsBillable="有償発展", RelatedWork="W9999")
        with self.assertRaises(ProtocolError) as ctx:
            create_billable_work(self.after, [], work_id="W2001")
        self.assertEqual("LOOKUP_CODE_MISMATCH", ctx.exception.code)

    def test_work_id_conflict_rejected(self):
        self.after["IsBillable"] = "有償発展"
        with self.assertRaises(ProtocolError) as ctx:
            create_billable_work(self.after, [dict(self.work, AfterServiceId="AS-OTHER")], work_id="W1001")
        self.assertEqual("WORK_ID_CONFLICT", ctx.exception.code)

    def test_misaligned_existing_reverse_link_stops_duplicate(self):
        self.after["IsBillable"] = "有償発展"
        with self.assertRaises(ProtocolError) as ctx:
            create_billable_work(self.after, [self.work], work_id="W2002")
        self.assertEqual("LOOKUP_CODE_MISMATCH", ctx.exception.code)

    def test_update_failure_rolls_back_new_work(self):
        self.after["IsBillable"] = "有償発展"
        works = []
        with self.assertRaises(RuntimeError):
            create_billable_work(FailingUpdateDict(self.after), works, work_id="W2001")
        self.assertEqual([], works)

    def test_audit_detects_missing_billable_link_and_orphan(self):
        self.after["IsBillable"] = "有償発展"
        orphan = dict(self.work, AfterServiceId="AS-ORPHAN")
        findings = audit_billable_links([self.after], [orphan])
        self.assertIn("BILLABLE_MISSING_RELATED_WORK:AS-0001", findings)
        self.assertIn("ORPHAN_SMALL_WORK:W1001", findings)

    def test_audit_detects_x9_even_when_after_is_nonbillable(self):
        self.after.update(IsBillable="無償", RelatedWork=None, RelatedWorkCode="W1001")
        findings = audit_billable_links([self.after], [self.work])
        self.assertIn("RELATED_WORK_CODE_WITHOUT_LOOKUP:AS-0001", findings)

    def test_ordinary_small_remodel_without_derived_key_is_not_orphan(self):
        ordinary = {"WorkId": "W3001", "WorkClass": "小口", "CustomerCode": "C1001"}
        self.assertEqual([], audit_billable_links([], [ordinary]))

    def test_audit_detects_existing_parent_with_wrong_reverse_link_b8(self):
        self.after.update(RelatedWork="W1002", RelatedWorkCode="W1002")
        findings = audit_billable_links([self.after], [self.work])
        self.assertIn("ORPHAN_SMALL_WORK:W1001", findings)

    def test_audit_detects_dangling_and_whitespace_links(self):
        self.after.update(RelatedWork="W4040", RelatedWorkCode="W4040")
        self.assertIn("WORK_LOOKUP_INVALID:AS-0001", audit_billable_links([self.after], []))
        self.after.update(RelatedWork="   ", RelatedWorkCode="W1001")
        self.assertIn("RELATED_WORK_CODE_WITHOUT_LOOKUP:AS-0001", audit_billable_links([self.after], [self.work]))

    def test_audit_duplicate_after_id_is_x3_error(self):
        with self.assertRaises(ProtocolError) as ctx:
            audit_billable_links([self.after, dict(self.after)], [])
        self.assertEqual("DUPLICATE_ID", ctx.exception.code)

    def test_cancel_c5_unlinks_atomically_without_deleting_work(self):
        self.after.update(IsBillable="有償発展", RelatedWork="W1001", RelatedWorkCode="W1001")
        before_work = copy.deepcopy(self.work)
        result = cancel_derived_work(self.after, [self.work])
        self.assertEqual(1, result["writes"])
        self.assertIsNone(self.after["RelatedWork"])
        self.assertIsNone(self.after["RelatedWorkCode"])
        self.assertEqual("無償", self.after["IsBillable"])
        self.assertEqual("調査中", self.after["Status"])
        self.assertEqual("C1001", self.work["CustomerCode"])
        self.assertNotEqual(before_work, self.work)  # model cancellation marker; physical row remains
        self.assertTrue(self.work["CancelledFromAfterService"])

    def test_cancel_logically_cancels_unpaid_payments(self):
        self.after.update(IsBillable="有償発展", RelatedWork="W1001", RelatedWorkCode="W1001")
        payments = [{"WorkId": "W1001", "PaymentStatus": "請求前", "ReceivedAmount": 0}]
        result = cancel_derived_work(self.after, [self.work], payments=payments)
        self.assertEqual(2, result["writes"])
        self.assertEqual("取消", payments[0]["PaymentStatus"])

    def test_cancel_rejects_received_payment_without_mutation(self):
        self.after.update(IsBillable="有償発展", RelatedWork="W1001", RelatedWorkCode="W1001")
        payments = [{"WorkId": "W1001", "PaymentStatus": "入金済", "ReceivedAmount": 1}]
        before_after, before_work, before_payment = map(copy.deepcopy, (self.after, self.work, payments))
        with self.assertRaises(ProtocolError) as ctx:
            cancel_derived_work(self.after, [self.work], payments=payments)
        self.assertEqual("AFTERSERVICE_CANCEL_BLOCKED", ctx.exception.code)
        self.assertEqual((before_after, before_work, before_payment), (self.after, self.work, payments))

    def test_cancel_rejects_partial_or_unknown_payment_status(self):
        self.after.update(IsBillable="有償発展", RelatedWork="W1001", RelatedWorkCode="W1001")
        for status in ("一部入金", "不明"):
            with self.subTest(status=status):
                with self.assertRaises(ProtocolError) as ctx:
                    cancel_derived_work(self.after, [self.work], payments=[{"PaymentStatus": status, "ReceivedAmount": 0}])
                self.assertEqual("AFTERSERVICE_CANCEL_BLOCKED", ctx.exception.code)

    def test_cancel_rejects_unexpected_incoming_reference_without_write(self):
        self.after.update(IsBillable="有償発展", RelatedWork="W1001", RelatedWorkCode="W1001")
        before = copy.deepcopy(self.after)
        with self.assertRaises(ProtocolError) as ctx:
            cancel_derived_work(self.after, [self.work], other_refs=[{"List": "Other"}])
        self.assertEqual("AFTERSERVICE_CANCEL_BLOCKED", ctx.exception.code)
        self.assertEqual(before, self.after)

    def test_cancel_rejects_missing_customer_codes(self):
        self.after.update(IsBillable="有償発展", RelatedWork="W1001", RelatedWorkCode="W1001", CustomerCode=None)
        self.work["CustomerCode"] = None
        with self.assertRaises(ProtocolError) as ctx:
            cancel_derived_work(self.after, [self.work])
        self.assertEqual("INVALID_CUSTOMERCODE", ctx.exception.code)

    def test_cancel_rejects_invalid_billable_value(self):
        self.after.update(IsBillable="不明", RelatedWork="W1001", RelatedWorkCode="W1001")
        with self.assertRaises(ProtocolError) as ctx:
            cancel_derived_work(self.after, [self.work])
        self.assertEqual("INVALID_ISBILLABLE", ctx.exception.code)

    def test_cancel_refuses_non_small_or_other_after_work(self):
        self.after.update(IsBillable="有償発展", RelatedWork="W1001", RelatedWorkCode="W1001")
        for changed in (dict(self.work, WorkClass="通常"), dict(self.work, AfterServiceId="AS-OTHER")):
            with self.subTest(changed=changed):
                with self.assertRaises(ProtocolError) as ctx:
                    cancel_derived_work(self.after, [changed])
                self.assertEqual("AFTERSERVICE_CANCEL_BLOCKED", ctx.exception.code)

    def test_cancel_zero_and_multiple_work_matches_stop(self):
        self.after.update(IsBillable="有償発展", RelatedWork="W1001", RelatedWorkCode="W1001")
        for rows in ([], [self.work, dict(self.work)]):
            with self.subTest(count=len(rows)):
                with self.assertRaises(ProtocolError) as ctx:
                    cancel_derived_work(self.after, rows)
                self.assertIn(ctx.exception.code, {"LOOKUP_CODE_MISMATCH", "DUPLICATE_ID"})

    def test_cancel_parent_customer_mismatch_has_zero_writes(self):
        self.after.update(IsBillable="有償発展", RelatedWork="W1001", RelatedWorkCode="W1001", CustomerCode="C9999")
        before = copy.deepcopy(self.after)
        with self.assertRaises(ProtocolError) as ctx:
            cancel_derived_work(self.after, [self.work])
        self.assertEqual("WORK_CUSTOMER_MISMATCH", ctx.exception.code)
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
