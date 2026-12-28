#!/usr/bin/env python3
"""tools/migration/sf_to_crm.py の単体テスト（オフライン・架空データのみ）。"""

import contextlib
import copy
import csv
import io
import json
import socket
import tempfile
import unittest
from collections import OrderedDict
from decimal import Decimal
from pathlib import Path

import tools.migration.sf_to_crm as m

HERE = Path(__file__).resolve().parents[1]
SAMPLE = HERE / "samples" / "dummy_sf_export.csv"
VALUE_MAP = HERE / "samples" / "sample_value_map.json"
EXPECTED = HERE / "samples" / "expected_outputs"
SCHEMA = m.load_schema()


def row(**kw):
    base = {"Account.Id": "A1", "Account.Name": "テスト 一(架空)", "Account.BillingCity": "川越市",
            "Account.Type": "Individual", "Account.Owner": "担当A"}
    base.update(kw)
    return base


def run(rows, value_map=None):
    return m.convert(rows, SCHEMA, value_map)


def codes(report):
    return [i["code"] for i in report["issues"]]


def read_rows(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def cli(*args):
    err = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
        rc = m.main(list(args))
    return rc, err.getvalue()


class TestDefaults(unittest.TestCase):
    def test_work_defaults(self):
        out, _ = run([row(**{"Opportunity.Id": "O1", "Opportunity.Name": "工事(架空)"})])
        w = out["WorkHistory"][0]
        self.assertEqual((w["WorkClass"], w["WorkStatus"], w["Source"]), ("通常", "図面確定", "過去取込"))
        self.assertEqual(w["Amount"], "")
        self.assertEqual(w["CompletionFiscalYear"], "")
        self.assertEqual(w["RunId"], "SF-DRYRUN-001")

    def test_customer_status_never_auto_set(self):
        out, _ = run([row()])
        self.assertEqual(out["CustomersV1"][0]["CustomerStatus"], "")
        self.assertEqual(out["CustomersV1"][0]["DedupState"], "通常")
        self.assertEqual(out["CustomersV1"][0]["ImportVersion"], "")

    def test_ids_sequential_and_lookup_codes(self):
        out, rep = run([row(**{"Opportunity.Id": "O1"}), row(**{"Account.Id": "A2", "Account.Name": "別 人(架空)"})])
        self.assertEqual([c["CustomerId"] for c in out["CustomersV1"]], ["C001", "C002"])
        w = out["WorkHistory"][0]
        self.assertEqual((w["Customer"], w["CustomerCode"], w["Property"], w["PropertyCode"]),
                         ("C001", "C001", "B0001", "B0001"))
        self.assertEqual(rep["id_crosswalk"]["customers"], {"A1": "C001", "A2": "C002"})

    def test_run_id_applied_to_all_lists(self):
        out, _ = m.convert([row(**{"Opportunity.Id": "O1"})], SCHEMA, None, "RUN-7")
        for name in ("CustomersV1", "Properties", "WorkHistory"):
            self.assertEqual(out[name][0]["RunId"], "RUN-7")

    def test_invalid_run_id_rejected(self):
        with self.assertRaises(m.MigrationError):
            m.convert([row()], SCHEMA, None, "bad id;")

    def test_properties_representative_generated(self):
        out, _ = run([row()])
        p = out["Properties"][0]
        self.assertEqual((p["City"], p["Customer"], p["BuildingType"]), ("川越市", "C001", ""))

    def test_type_mapping(self):
        out, rep = run([row(**{"Account.Type": "Corporate"}),
                        row(**{"Account.Id": "A2", "Account.Name": "b", "Account.Type": ""}),
                        row(**{"Account.Id": "A3", "Account.Name": "c", "Account.Type": "Other"})])
        self.assertEqual([c["CustomerType"] for c in out["CustomersV1"]], ["法人", "", ""])
        self.assertEqual(codes(rep).count("CUSTOMER_TYPE_UNRESOLVED"), 2)


class TestEmptyValues(unittest.TestCase):
    def test_blank_optional_columns_ok(self):
        out, _ = run([row(**{"Opportunity.Id": "O1"})])
        w = out["WorkHistory"][0]
        for col in ("OpportunityPhase", "ContractStatus", "ContractSignedOn", "PlannerName", "AfterCompletedOn"):
            self.assertEqual(w[col], "")

    def test_missing_city_skips_property(self):
        out, rep = run([row(**{"Account.BillingCity": "", "Opportunity.Id": "O1"})])
        self.assertEqual(out["Properties"], [])
        self.assertEqual(out["WorkHistory"][0]["Property"], "")
        self.assertIn("PROPERTY_CITY_MISSING", codes(rep))
        self.assertIn("WORK_WITHOUT_PROPERTY", codes(rep))

    def test_account_without_work_creates_customer_only(self):
        out, _ = run([row()])
        self.assertEqual((len(out["CustomersV1"]), len(out["WorkHistory"])), (1, 0))

    def test_missing_owner_flagged(self):
        _, rep = run([row(**{"Account.Owner": ""})])
        self.assertIn("SALES_REP_MISSING", codes(rep))

    def test_missing_account_id_rejected(self):
        out, rep = run([row(**{"Account.Id": ""})])
        self.assertEqual(out["CustomersV1"], [])
        self.assertEqual(rep["counts"]["rejected_rows"], 1)
        self.assertIn("ROW_MISSING_ACCOUNT_ID", codes(rep))

    def test_missing_account_name_rejected(self):
        _, rep = run([row(**{"Account.Name": ""})])
        self.assertIn("ROW_MISSING_ACCOUNT_NAME", codes(rep))

    def test_empty_input(self):
        out, rep = run([])
        self.assertEqual(out["CustomersV1"], [])
        self.assertTrue(rep["manual_reconcile_required"])


class TestDuplicates(unittest.TestCase):
    def test_exact_duplicate_row_skipped(self):
        r = row(**{"Opportunity.Id": "O1"})
        out, rep = run([r, copy.deepcopy(r)])
        self.assertEqual((len(out["CustomersV1"]), len(out["WorkHistory"])), (1, 1))
        self.assertEqual(rep["counts"]["skipped_duplicate_rows"], 1)

    def test_duplicate_opportunity_id_skipped(self):
        out, rep = run([row(**{"Opportunity.Id": "O1", "Opportunity.Name": "a"}),
                        row(**{"Opportunity.Id": "O1", "Opportunity.Name": "b"})])
        self.assertEqual(len(out["WorkHistory"]), 1)
        self.assertIn("DUPLICATE_OPPORTUNITY_ID", codes(rep))

    def test_same_normalized_name_marked_candidate(self):
        out, rep = run([row(**{"Account.Name": "株式会社みどり(架空)"}),
                        row(**{"Account.Id": "A2", "Account.Name": "株式会社 みどり(架空)"})])
        self.assertEqual([c["DedupState"] for c in out["CustomersV1"]], ["重複候補", "重複候補"])
        self.assertEqual(codes(rep).count("DUPLICATE_NAME_CANDIDATE"), 2)

    def test_same_id_different_name_conflict(self):
        out, rep = run([row(), row(**{"Account.Name": "別名(架空)"})])
        self.assertEqual(len(out["CustomersV1"]), 1)
        self.assertEqual(out["CustomersV1"][0]["Title"], "テスト 一(架空)")
        self.assertIn("ACCOUNT_ID_NAME_CONFLICT", codes(rep))

    def test_latest_activity_chosen_across_rows(self):
        out, _ = run([row(LastActivityDate="2025-01-01", LastActivitySubject="古い"),
                      row(LastActivityDate="2025-06-01", LastActivitySubject="新しい", **{"Opportunity.Id": "O1"})])
        c = out["CustomersV1"][0]
        self.assertEqual((c["LastContactOn"], c["LastContactNote"]), ("2025-06-01", "新しい"))


class TestInconsistencies(unittest.TestCase):
    def test_no_value_map_blanks_and_flags(self):
        out, rep = run([row(**{"Opportunity.Id": "O1", "Opportunity.StageName": "Closed Won",
                               "Contract.Status": "Activated"})])
        w = out["WorkHistory"][0]
        self.assertEqual((w["OpportunityPhase"], w["ContractStatus"]), ("", ""))
        self.assertEqual(codes(rep).count("VALUE_MAP_NOT_APPROVED"), 2)
        self.assertGreaterEqual(rep["manual_reconcile_issue_count"], 2)

    def test_value_map_applied(self):
        vm = json.loads(VALUE_MAP.read_text(encoding="utf-8"))
        out, rep = run([row(**{"Opportunity.Id": "O1", "Opportunity.StageName": "Closed Won"})], vm)
        self.assertEqual(out["WorkHistory"][0]["OpportunityPhase"], "7.契約")
        self.assertNotIn("VALUE_MAP_NOT_APPROVED", codes(rep))

    def test_unmapped_value_flagged(self):
        vm = {"Opportunity.StageName": {"X": "1.資料請求/問い合わせ"}}
        out, rep = run([row(**{"Opportunity.Id": "O1", "Opportunity.StageName": "Y"})], vm)
        self.assertEqual(out["WorkHistory"][0]["OpportunityPhase"], "")
        self.assertIn("VALUE_UNMAPPED", codes(rep))

    def test_value_map_target_outside_choices_rejected(self):
        with self.assertRaises(m.MigrationError):
            run([row()], {"Contract.Status": {"A": "存在しない値"}})

    def test_value_map_unknown_field_rejected(self):
        with self.assertRaises(m.MigrationError):
            run([row()], {"Account.Name": {"A": "B"}})

    def test_end_date_not_used_as_signed_on(self):
        out, rep = run([row(**{"Opportunity.Id": "O1", "Contract.ContractEndDate": "2026-01-01"})])
        self.assertEqual(out["WorkHistory"][0]["ContractSignedOn"], "")
        self.assertIn("SIGNED_ON_MEANING_MISMATCH", codes(rep))

    def test_signed_date_used_when_present(self):
        out, rep = run([row(**{"Opportunity.Id": "O1", "Contract.CustomerSignedDate": "2025/4/1",
                               "Contract.ContractEndDate": "2026-01-01"})])
        self.assertEqual(out["WorkHistory"][0]["ContractSignedOn"], "2025-04-01")
        self.assertNotIn("SIGNED_ON_MEANING_MISMATCH", codes(rep))

    def test_invalid_date_blank_and_warned(self):
        out, rep = run([row(**{"Account.CreatedDate": "2024-13-45"})])
        self.assertEqual(out["CustomersV1"][0]["RegisteredOn"], "")
        self.assertIn("INVALID_DATE", codes(rep))

    def test_iso_datetime_truncated_to_date(self):
        self.assertEqual(m.parse_date("2024-04-01T09:00:00.000+0000"), ("2024-04-01", None))

    def test_mixed_address_flagged(self):
        _, rep = run([row(**{"Account.BillingCity": "東京都新宿区1-2"})])
        self.assertIn("AREA_MIXED_ADDRESS", codes(rep))

    def test_amount_never_copied(self):
        out, _ = run([row(**{"Opportunity.Id": "O1", "Opportunity.Amount": "1000000"})])
        self.assertEqual(out["WorkHistory"][0]["Amount"], "")

    def test_completed_contract_sets_work_status(self):
        vm = {"Contract.Status": {"Expired": "完了"}}
        out, _ = run([row(**{"Opportunity.Id": "O1", "Contract.Status": "Expired"})], vm)
        self.assertEqual(out["WorkHistory"][0]["WorkStatus"], "引き渡し")

    def test_closed_phase_flags_close_date_meaning(self):
        vm = {"Opportunity.StageName": {"W": "7.契約"}}
        _, rep = run([row(**{"Opportunity.Id": "O1", "Opportunity.StageName": "W",
                             "Opportunity.CloseDate": "2025-01-01"})], vm)
        self.assertIn("CLOSE_DATE_MAY_BE_ACTUAL", codes(rep))

    def test_custom_fields_flagged_unverified(self):
        _, rep = run([row(**{"Opportunity.Id": "O1", "Planner__c": "計画 花子"})])
        self.assertIn("UNVERIFIED_CUSTOM_FIELD", codes(rep))

    def test_report_has_no_names(self):
        _, rep = run([row(**{"Opportunity.Id": "O1", "Opportunity.Name": "秘密工事(架空)"})])
        text = json.dumps(rep, ensure_ascii=False)
        self.assertNotIn("テスト 一", text)
        self.assertNotIn("秘密工事", text)
        self.assertNotIn("川越市", text)


class TestSchemaAndSafety(unittest.TestCase):
    def test_output_columns_match_lists_json(self):
        out, _ = run([row(**{"Opportunity.Id": "O1"})])
        for name in ("CustomersV1", "Properties", "WorkHistory"):
            self.assertEqual(list(out[name][0].keys()), SCHEMA[name]["columns"])

    def test_pr101_columns_present(self):
        cols = SCHEMA["WorkHistory"]["columns"]
        for c in ("OpportunityPhase", "OpportunityExpectedCloseOn", "ContractStatus", "ContractSignedOn",
                  "PlannerName", "DesignerName", "AfterServiceStatus", "AfterCompletedOn", "SalesRecordedOn", "RunId"):
            self.assertIn(c, cols)
        self.assertIn("LastContactNote", SCHEMA["CustomersV1"]["columns"])
        self.assertIn("ImportVersion", SCHEMA["CustomersV1"]["columns"])

    def test_sensitive_values_detected(self):
        rows = [row(), row(**{"Account.Name": "a@example.com"}), row(**{"Account.BillingCity": "049-1234"}),
                row(**{"Account.Owner": "090-1234-5678"})]
        self.assertEqual(m.scan_sensitive(rows), [3, 4, 5])

    def test_missing_required_column(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.csv"
            p.write_text("Account.Id\nA1\n", encoding="utf-8")
            with self.assertRaises(m.MigrationError):
                m.read_input(p)

    def test_cp932_input_readable(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.csv"
            p.write_bytes("Account.Id,Account.Name\nA1,日本(架空)\n".encode("cp932"))
            _, rows = m.read_input(p)
            self.assertEqual(rows[0]["Account.Name"], "日本(架空)")

    def test_no_network_calls(self):
        def boom(*a, **k):
            raise AssertionError("network access attempted")
        orig_c, orig_s = socket.create_connection, socket.socket.connect
        socket.create_connection = boom
        socket.socket.connect = boom
        try:
            with tempfile.TemporaryDirectory() as d:
                self.assertEqual(cli("--input", str(SAMPLE), "--out-dir", d)[0], 0)
        finally:
            socket.create_connection, socket.socket.connect = orig_c, orig_s


class TestCli(unittest.TestCase):
    def test_sample_matches_expected_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            rc, _ = cli("--input", str(SAMPLE), "--out-dir", d, "--value-map", str(VALUE_MAP))
            self.assertEqual(rc, 0)
            for name in (m.OUT_CUSTOMERS, m.OUT_PROPERTIES, m.OUT_WORK, m.OUT_REPORT):
                self.assertEqual((Path(d) / name).read_bytes().replace(b"\r\n", b"\n"),
                                 (EXPECTED / name).read_bytes().replace(b"\r\n", b"\n"), name)

    def test_sample_counts(self):
        rep = json.loads((EXPECTED / m.OUT_REPORT).read_text(encoding="utf-8"))
        self.assertEqual((rep["counts"]["customers"], rep["counts"]["work_history"]), (8, 7))
        self.assertEqual(len(read_rows(EXPECTED / m.OUT_CUSTOMERS)), 8)
        self.assertTrue(rep["manual_reconcile_required"])
        self.assertFalse(rep["network_access"])

    def test_output_is_deterministic(self):
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            cli("--input", str(SAMPLE), "--out-dir", d1)
            cli("--input", str(SAMPLE), "--out-dir", d2)
            self.assertEqual((Path(d1) / m.OUT_REPORT).read_bytes(), (Path(d2) / m.OUT_REPORT).read_bytes())

    def test_refuses_overwrite_without_flag(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(cli("--input", str(SAMPLE), "--out-dir", d)[0], 0)
            self.assertEqual(cli("--input", str(SAMPLE), "--out-dir", d)[0], 2)
            self.assertEqual(cli("--input", str(SAMPLE), "--out-dir", d, "--overwrite")[0], 0)

    def test_external_input_requires_confirmation(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "ext.csv"
            p.write_text("Account.Id,Account.Name\nA1,架空(架空)\n", encoding="utf-8")
            out = str(Path(d) / "o")
            self.assertEqual(cli("--input", str(p), "--out-dir", out)[0], 2)
            self.assertEqual(cli("--input", str(p), "--out-dir", out, "--i-confirm-synthetic")[0], 0)

    def test_personal_data_aborts_without_output(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "ext.csv"
            p.write_text("Account.Id,Account.Name\nA1,x@example.com\n", encoding="utf-8")
            out = Path(d) / "o"
            rc, err = cli("--input", str(p), "--out-dir", str(out), "--i-confirm-synthetic")
            self.assertEqual(rc, 3)
            self.assertFalse(out.exists())
            self.assertNotIn("example.com", err)


PAY_MAP = json.loads((HERE / "samples" / "sample_payments_map.json").read_text(encoding="utf-8"))


def pay_row(opp="OPP-1", **kw):
    base = row(**{"Opportunity.Id": opp, "Opportunity.StageName": "Negotiation", "Opportunity.Amount": "1,500,000",
                  "Opportunity.CloseDate": "2026-01-31"})
    base.update(kw)
    return base


def pay(rows, pmap=PAY_MAP):
    _, rep = run(rows)
    return m.convert_payments(rows, SCHEMA, rep["id_crosswalk"], pmap)


def ucodes(unresolved):
    return [u["code"] for u in unresolved]


class TestPayments(unittest.TestCase):
    def test_column_mapping(self):
        out, un = pay([pay_row(**{"Payment_Method__c": "Bank Transfer", "Opportunity.Type": "New Business"})])
        p = out[0]
        self.assertEqual(list(p.keys()), SCHEMA["Payments"]["columns"])
        self.assertEqual((p["PaymentId"], p["WorkId"], p["CustomerId"]), ("PAY-0001", "W00001", "C001"))
        self.assertEqual((p["Amount"], p["DueDate"], p["PaymentStatus"]), (Decimal("1500000"), "2026-01-31", "請求中"))
        self.assertEqual((p["PaymentType"], p["PaymentMethod"], p["Memo"]), ("契約金", "銀行振込", "SF:OPP-1"))
        self.assertEqual("", p["GenerationId"])
        self.assertEqual(un, [])

    def test_unknown_type_falls_back_and_queues(self):
        out, un = pay([pay_row()])
        self.assertEqual(out[0]["PaymentType"], "その他")
        self.assertEqual(ucodes(un), ["PAYMENT_TYPE_UNRESOLVED"])

    def test_status_unmapped_excluded(self):
        out, un = pay([pay_row()], pmap=None)
        self.assertEqual(out, [])
        self.assertIn("STATUS_UNMAPPED", ucodes(un))

    def test_amount_invalid_excluded(self):
        for bad in ("", "abc", "0", "-5"):
            out, un = pay([pay_row(**{"Opportunity.Amount": bad})])
            self.assertEqual(out, [])
            self.assertEqual(ucodes(un), ["AMOUNT_INVALID"])

    def test_lookup_unresolved(self):
        rows = [pay_row()]
        _, rep = run(rows)
        out, un = m.convert_payments([pay_row("OPP-X")], SCHEMA, rep["id_crosswalk"], PAY_MAP)
        self.assertEqual(out, [])
        self.assertEqual(ucodes(un), ["LOOKUP_UNRESOLVED"])

    def test_received_consistency(self):
        out, un = pay([pay_row(**{"Payment_Received_Date__c": "2026-02-01"})])  # 請求中なのに入金日
        self.assertEqual(out[0]["ReceivedDate"], "")
        self.assertIn("RECEIVED_DATE_STATUS_MISMATCH", ucodes(un))

    def test_closed_won_never_creates_received_amount(self):
        # 読替え表が Closed Won→入金済 でも、入金項目が無ければ ReceivedAmount は空・状態は請求中に留める
        pm = {"status": {"Closed Won": "入金済"}}
        out, un = pay([pay_row(**{"Opportunity.StageName": "Closed Won"})], pmap=pm)
        self.assertEqual((out[0]["PaymentStatus"], out[0]["ReceivedAmount"], out[0]["ReceivedDate"]), ("請求中", "", ""))
        self.assertIn("RECEIVED_EVIDENCE_MISSING", ucodes(un))
        # 同梱の読替え表例は Closed Won→請求前（入金済へは自動昇格しない）
        out, _ = pay([pay_row(**{"Opportunity.StageName": "Closed Won"})])
        self.assertEqual((out[0]["PaymentStatus"], out[0]["ReceivedAmount"]), ("請求前", ""))
        # 入金日だけ（金額なし）でも入金事実とは認めない
        out, _ = pay([pay_row(**{"Opportunity.StageName": "Closed Won", "Payment_Received_Date__c": "2026-02-01"})], pmap=pm)
        self.assertEqual((out[0]["PaymentStatus"], out[0]["ReceivedAmount"]), ("請求中", ""))

    def test_explicit_received_fields_are_used(self):
        pm = {"status": {"Closed Won": "入金済"}}
        full = {"Opportunity.StageName": "Closed Won", "Payment_Received_Date__c": "2026-02-01",
                "Amount_Received__c": "1,500,000"}
        out, un = pay([pay_row(**full)], pmap=pm)
        self.assertEqual((out[0]["PaymentStatus"], out[0]["ReceivedAmount"], out[0]["ReceivedDate"]),
                         ("入金済", Decimal("1500000"), "2026-02-01"))
        self.assertNotIn("RECEIVED_EVIDENCE_MISSING", ucodes(un))
        part = dict(full, **{"Amount_Received__c": "500000"})  # 額が請求額未満なら一部入金へ補正
        out, un = pay([pay_row(**part)], pmap=pm)
        self.assertEqual((out[0]["PaymentStatus"], out[0]["ReceivedAmount"]), ("一部入金", Decimal("500000")))
        self.assertIn("RECEIVED_STATUS_AMOUNT_MISMATCH", ucodes(un))
        over = dict(full, **{"Amount_Received__c": "1500001"})  # 請求額超過は事実不明として請求中へ
        out, un = pay([pay_row(**over)], pmap=pm)
        self.assertEqual((out[0]["PaymentStatus"], out[0]["ReceivedAmount"]), ("請求中", ""))
        self.assertIn("RECEIVED_AMOUNT_EXCEEDS_AMOUNT", ucodes(un))

    def test_amount_is_decimal_without_float_loss(self):
        for raw, exp in (("1234567.89", "1234567.89"), ("1,234,567.89円", "1234567.89"),
                         ("９９９９９９９９９９９９９.０１", "9999999999999.01"), ("0.1", "0.1")):
            out, _ = pay([pay_row(**{"Opportunity.Amount": raw})])
            self.assertIsInstance(out[0]["Amount"], Decimal)
            self.assertEqual(format(out[0]["Amount"], "f"), exp)
        with tempfile.TemporaryDirectory() as d:  # CSV へも文字列のまま（指数表記・丸めなし）
            rows_out = pay([pay_row(**{"Opportunity.Amount": "1234567.89"})])[0]
            m.write_csv(Path(d) / "x.csv", SCHEMA["Payments"]["columns"], rows_out)
            self.assertEqual(read_rows(Path(d) / "x.csv")[0]["Amount"], "1234567.89")

    def test_calendar_invalid_dates_detected(self):
        for bad in ("2026-02-30", "2026-04-31", "2026-13-01", "2026-00-10", "2025-02-29", "2026/2/30"):
            self.assertEqual(m.parse_date(bad), ("", "INVALID_DATE"), bad)
            out, un = pay([pay_row(**{"Opportunity.CloseDate": bad})])
            self.assertEqual(out[0]["DueDate"], "")
            self.assertIn("INVALID_DATE", ucodes(un))
        self.assertEqual(m.parse_date("2024-02-29"), ("2024-02-29", None))  # 閏日は有効
        self.assertEqual(m.parse_date("2026-1-5"), ("2026-01-05", None))
        self.assertEqual(m.parse_date("2024-04-01T09:00:00.000+0000"), ("2024-04-01", None))  # TZ換算しない

    def test_invalid_date_queued(self):
        out, un = pay([pay_row(**{"Opportunity.CloseDate": "2026-13-40"})])
        self.assertEqual(out[0]["DueDate"], "")
        self.assertIn("INVALID_DATE", ucodes(un))

    def test_payment_map_target_must_be_in_choices(self):
        with self.assertRaises(m.MigrationError):
            pay([pay_row()], pmap={"status": {"Negotiation": "延滞"}})

    def test_idempotent_and_order_independent(self):
        rows = [pay_row("OPP-2", **{"Account.Id": "A2"}), pay_row("OPP-1")]
        a, _ = pay(rows)
        b, _ = pay(rows)
        self.assertEqual(a, b)
        self.assertEqual([x["Memo"] for x in a], ["SF:OPP-1", "SF:OPP-2"])
        self.assertEqual([x["PaymentId"] for x in a], ["PAY-0001", "PAY-0002"])

    def test_duplicate_opportunity_warned(self):
        out, un = pay([pay_row(), pay_row(**{"Opportunity.Amount": "9"})])
        self.assertEqual(len(out), 1)
        self.assertIn("DUPLICATE_OPPORTUNITY_ID", ucodes(un))

    @staticmethod
    def _semantic(out):
        return {p["Memo"]: (p["Amount"], p["PaymentStatus"], p["DueDate"], p["ReceivedAmount"], p["PaymentType"])
                for p in out}

    def test_reversed_input_order_is_semantically_identical(self):
        rows = [pay_row("OPP-1", **{"Account.Id": "A1"}),
                pay_row("OPP-2", **{"Account.Id": "A2", "Opportunity.Amount": "2000000.50"}),
                pay_row("OPP-3", **{"Account.Id": "A3", "Opportunity.StageName": "Collection"})]
        fwd, _ = pay(rows)
        rev, _ = pay(list(reversed(rows)))
        self.assertEqual(self._semantic(fwd), self._semantic(rev))
        self.assertEqual([p["PaymentId"] for p in fwd], [p["PaymentId"] for p in rev])
        self.assertEqual([p["Memo"] for p in rev], ["SF:OPP-1", "SF:OPP-2", "SF:OPP-3"])

    def test_blank_and_duplicate_rows_do_not_change_result(self):
        base = [pay_row("OPP-1"), pay_row("OPP-2", **{"Account.Id": "A2"})]
        noisy = [base[0], {}, base[1], dict(base[0]), {"Account.Id": "", "Account.Name": ""}, base[1]]
        a, _ = pay(base)
        b, un = pay(noisy)
        self.assertEqual(self._semantic(a), self._semantic(b))
        self.assertEqual(len(b), 2)
        self.assertNotIn("DUPLICATE_OPPORTUNITY_ID", ucodes(un))  # 完全同一行の重複は警告対象外

    def test_account_row_after_opportunity_row_resolves(self):
        # 顧客だけの行（商談なし）が商談行より後に現れても、順序を逆にしても Lookup は解決する
        opp_row = pay_row("OPP-1", **{"Account.Id": "A9"})
        acct_row = row(**{"Account.Id": "A9"})
        for rows in ([opp_row, acct_row], [acct_row, opp_row]):
            out, un = pay(rows)
            self.assertEqual([p["Memo"] for p in out], ["SF:OPP-1"])
            self.assertNotIn("LOOKUP_UNRESOLVED", ucodes(un))

    def test_cli_validation_fail_writes_nothing(self):
        pm = str(HERE / "samples" / "sample_payments_map.json")
        orig = m.validate_payments

        def fail(payments, schema):
            raise m.MigrationError("PAYMENTS_VALIDATION_FAILED", "forced")
        m.validate_payments = fail
        try:
            with tempfile.TemporaryDirectory() as d:
                rc, err = cli("--input", str(SAMPLE), "--out-dir", d, "--payments", "--payments-map", pm)
                self.assertEqual(rc, 2)
                self.assertIn("PAYMENTS_VALIDATION_FAILED", err)
                self.assertEqual(list(Path(d).iterdir()), [])  # 既存3テーブル・レポートも含め何も作られない
        finally:
            m.validate_payments = orig

    def test_cli_payments_error_before_any_write(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as d2:
            bad = Path(d2) / "bad_map.json"
            bad.write_text(json.dumps({"status": {"Closed Won": "延滞"}}), encoding="utf-8")
            rc, _ = cli("--input", str(SAMPLE), "--out-dir", d, "--payments", "--payments-map", str(bad))
            self.assertEqual(rc, 2)
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_validate_payments_catches_inconsistent_rows(self):
        out, _ = pay([pay_row()])
        m.validate_payments(out, SCHEMA)
        for col, val in (("ReceivedAmount", Decimal("1")), ("Amount", Decimal("0")), ("PaymentId", "PAY-1")):
            broken = [OrderedDict(out[0], **{col: val})]
            with self.assertRaises(m.MigrationError):
                m.validate_payments(broken, SCHEMA)

    def test_cli_check_only_writes_nothing(self):
        pm = str(HERE / "samples" / "sample_payments_map.json")
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(cli("--input", str(SAMPLE), "--out-dir", d, "--payments", "--payments-map", pm,
                                 "--check-only")[0], 0)
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_cli_existing_output_blocks_all_without_overwrite(self):
        pm = str(HERE / "samples" / "sample_payments_map.json")
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / m.OUT_PAYMENTS).write_text("keep", encoding="utf-8")
            rc, err = cli("--input", str(SAMPLE), "--out-dir", d, "--payments", "--payments-map", pm)
            self.assertEqual(rc, 2)
            self.assertIn("OUTPUT_EXISTS", err)
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), [m.OUT_PAYMENTS])

    def test_cli_off_by_default_and_opt_in(self):
        pm = str(HERE / "samples" / "sample_payments_map.json")
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(cli("--input", str(SAMPLE), "--out-dir", d)[0], 0)
            self.assertFalse((Path(d) / m.OUT_PAYMENTS).exists())
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(cli("--input", str(SAMPLE), "--out-dir", d, "--payments", "--payments-map", pm)[0], 0)
            self.assertTrue((Path(d) / m.OUT_PAYMENTS_UNRESOLVED).exists())
            # ダミー CSV には Opportunity.Amount が無いため、全件 AMOUNT_INVALID で手動確認へ回る（推測で補わない）
            with open(Path(d) / m.OUT_PAYMENTS, encoding="utf-8", newline="") as fh:
                self.assertEqual(next(csv.reader(fh)), SCHEMA["Payments"]["columns"])
            self.assertEqual(read_rows(Path(d) / m.OUT_PAYMENTS), [])
            self.assertTrue(all(u["code"] == "AMOUNT_INVALID" for u in read_rows(Path(d) / m.OUT_PAYMENTS_UNRESOLVED)))
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            for d in (d1, d2):
                cli("--input", str(SAMPLE), "--out-dir", d, "--payments", "--payments-map", pm)
            for n in (m.OUT_PAYMENTS, m.OUT_PAYMENTS_UNRESOLVED):
                self.assertEqual((Path(d1) / n).read_bytes(), (Path(d2) / n).read_bytes())


if __name__ == "__main__":
    unittest.main()
