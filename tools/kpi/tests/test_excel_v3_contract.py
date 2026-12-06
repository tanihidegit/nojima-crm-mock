import copy
import unittest
from datetime import date
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import excel_v3_contract as contract  # noqa: E402


def sample_tables():
    customers = [{"CustomerId": "CUS-1"}]
    properties = [{"PropertyId": "PROP-1", "CustomerCode": "CUS-1"}]
    work = [{"WorkId": "WORK-1", "CustomerCode": "CUS-1", "PropertyCode": "PROP-1", "OpportunityCode": "OPP-1"}]
    opportunities = [{"OpportunityId": "OPP-1", "CustomerCode": "CUS-1", "PropertyCode": "PROP-1"}]
    payments = [{"PaymentId": "PAY-0001", "WorkCode": "WORK-1", "CustomerCode": "CUS-1", "OpportunityCode": "OPP-1", "WorkId": "WORK-1", "CustomerId": "CUS-1", "Opportunity": "OPP-1"}]
    return customers, properties, work, opportunities, payments


def payment(pid="PAY-0001", status="一部入金", amount=100, received=40, due="2026-12-01", received_date="2026-12-03", **extra):
    row = {"PaymentId": pid, "PaymentStatus": status, "Amount": amount, "ReceivedAmount": received,
           "DueDate": due, "ReceivedDate": received_date, "WorkCode": "WORK-1"}
    row.update(extra)
    return row


class SchemaContractTests(unittest.TestCase):
    def test_schema_matches_all_excel_selected_columns(self):
        self.assertEqual(contract.validate_schema(), [])

    def test_missing_column_is_reported(self):
        schema = contract.load_schema()
        schema["lists"] = [x for x in schema["lists"] if x["internalName"] != "Payments"]
        self.assertTrue(any("missing list: Payments" in e for e in contract.validate_schema(schema)))

    def test_wrong_column_type_is_reported(self):
        schema = contract.load_schema()
        payments = next(x for x in schema["lists"] if x["internalName"] == "Payments")
        next(x for x in payments["fields"] if x["internalName"] == "Amount")["type"] = "Text"
        self.assertTrue(any("Payments.Amount: expected Currency" in e for e in contract.validate_schema(schema)))

    def test_key_type_must_be_text(self):
        schema = contract.load_schema()
        work = next(x for x in schema["lists"] if x["internalName"] == "WorkHistory")
        next(x for x in work["fields"] if x["internalName"] == "OpportunityCode")["type"] = "Lookup"
        self.assertTrue(any("WorkHistory.OpportunityCode: expected Text" in e for e in contract.validate_schema(schema)))


class JoinContractTests(unittest.TestCase):
    def test_valid_text_code_joins_do_not_expand(self):
        args = sample_tables()
        result = contract.validate_joins(customers=args[0], properties=args[1], work=args[2], opportunities=args[3], payments=args[4])
        self.assertFalse(result["join_expansion"])
        self.assertEqual(result["join_key_type"], "Text")

    def test_duplicate_business_key_fails_closed(self):
        args = sample_tables()
        args[0].append(dict(args[0][0]))
        with self.assertRaisesRegex(contract.ContractError, "duplicate business key"):
            contract.validate_joins(customers=args[0], properties=args[1], work=args[2], opportunities=args[3], payments=args[4])

    def test_orphan_work_code_fails_closed(self):
        args = sample_tables()
        args[4][0]["WorkCode"] = "MISSING"
        with self.assertRaisesRegex(contract.ContractError, "orphan Payments.WorkCode"):
            contract.validate_joins(customers=args[0], properties=args[1], work=args[2], opportunities=args[3], payments=args[4])

    def test_lookup_code_mismatch_fails_closed(self):
        args = sample_tables()
        args[4][0]["CustomerId"] = "CUS-OTHER"
        with self.assertRaisesRegex(contract.ContractError, "CustomerCode/CustomerId"):
            contract.validate_joins(customers=args[0], properties=args[1], work=args[2], opportunities=args[3], payments=args[4])

    def test_missing_input_column_fails_closed(self):
        args = sample_tables()
        del args[4][0]["WorkCode"]
        with self.assertRaisesRegex(contract.ContractError, "missing columns"):
            contract.validate_joins(customers=args[0], properties=args[1], work=args[2], opportunities=args[3], payments=args[4])

    def test_opportunity_lookup_mismatch_fails_closed(self):
        args = sample_tables()
        args[4][0]["Opportunity"] = "OPP-OTHER"
        with self.assertRaisesRegex(contract.ContractError, "Opportunity/OpportunityCode mismatch"):
            contract.validate_joins(customers=args[0], properties=args[1], work=args[2], opportunities=args[3], payments=args[4])


class PaymentsKpiTests(unittest.TestCase):
    def test_empty_table_returns_empty_aggregates(self):
        self.assertEqual(contract.compute_payments_kpis([], today=date(2026, 12, 7))["planned_by_due_month"], {})

    def test_overpayment_balance_is_clamped_to_zero(self):
        result = contract.compute_payments_kpis([payment(received=150)], today=date(2026, 12, 7))
        self.assertEqual(result["by_work"]["WORK-1"]["outstanding"], 0)

    def test_cancelled_and_preinvoice_rows_are_excluded(self):
        rows = [payment("PAY-1", "取消", 999, 999), payment("PAY-2", "請求前", 500, 0)]
        result = contract.compute_payments_kpis(rows, today=date(2026, 12, 7))
        self.assertEqual(result["planned_by_due_month"], {})
        self.assertEqual(result["received_by_received_month"], {})
        self.assertEqual(result["cancelled_count"], 1)

    def test_due_and_received_months_are_separate(self):
        result = contract.compute_payments_kpis([payment(due="2026-11-30", received_date="2026-12-02")], today=date(2026, 12, 7))
        self.assertEqual(result["planned_by_due_month"], {"2026-11": 100.0})
        self.assertEqual(result["received_by_received_month"], {"2026-12": 40.0})

    def test_overdue_is_derived_from_due_date_and_status(self):
        rows = [payment("PAY-1", "請求中"), payment("PAY-2", "入金済"), payment("PAY-3", "未入金", due="2026-12-07")]
        result = contract.compute_payments_kpis(rows, today=date(2026, 12, 7))
        self.assertEqual(result["overdue_payment_ids"], ["PAY-1"])

    def test_negative_amount_fails(self):
        with self.assertRaisesRegex(contract.ContractError, "non-negative"):
            contract.compute_payments_kpis([payment(amount=-1)], today=date(2026, 12, 7))

    def test_negative_received_amount_fails(self):
        with self.assertRaisesRegex(contract.ContractError, "ReceivedAmount must be non-negative"):
            contract.compute_payments_kpis([payment(received=-1)], today=date(2026, 12, 7))

    def test_amount_none_is_allowed_for_uncompleted_preinvoice_row(self):
        result = contract.compute_payments_kpis([payment(status="請求前", amount=None, received=None)], today=date(2026, 12, 7))
        self.assertEqual(result["uncompleted_amount_count"], 1)

    def test_amount_none_after_invoicing_fails_closed(self):
        with self.assertRaisesRegex(contract.ContractError, "Amount=None"):
            contract.compute_payments_kpis([payment(amount=None)], today=date(2026, 12, 7))

    def test_duplicate_payment_business_key_fails(self):
        rows = [payment("PAY-1"), payment("PAY-1")]
        with self.assertRaisesRegex(contract.ContractError, "duplicate or empty"):
            contract.compute_payments_kpis(rows, today=date(2026, 12, 7))

    def test_missing_kpi_column_fails_closed(self):
        row = payment()
        del row["DueDate"]
        with self.assertRaisesRegex(contract.ContractError, "missing columns"):
            contract.compute_payments_kpis([row], today=date(2026, 12, 7))

    def test_sales_authority_and_forecast_boundaries_are_metadata(self):
        meta = contract.compute_payments_kpis([], today=date(2026, 12, 7))["meta"]
        self.assertFalse(meta["is_sales_source_of_truth"])
        self.assertTrue(meta["opportunity_amount_is_forecast"])
        self.assertFalse(meta["tax_conversion"])


if __name__ == "__main__":
    unittest.main()
