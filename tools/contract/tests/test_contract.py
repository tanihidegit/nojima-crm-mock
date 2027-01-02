"""Offline contract tests: synthetic REST fixtures -> DTO validation, lying fixtures must fail, query rules, mutants.
Run: python -I tools/contract/tests/test_contract.py
"""
import ast
from contextlib import nullcontext
import copy
import hashlib
import importlib.util
import json
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent / "contract.py"
sys.path.insert(0, str(HERE.parent))
import contract as C  # noqa: E402

CE = C.ContractError


def _blocked(*a, **k):
    raise AssertionError("network attempted")


socket.socket.connect = _blocked  # type: ignore


def customer(i=1, **over):
    d = {"Id": i, "Title": "株式会社テスト(架空)", "CustomerId": "C%04d" % (1000 + i), "CustomerType": "法人",
         "CustomerStatus": "OB", "SalesRep": "担当A", "Area": "草加市", "RegisteredOn": "2020-01-21T00:00:00Z",
         "LastContactOn": "2026-07-19T00:00:00Z", "NameNormalized": "てすと", "DedupState": "通常", "MergedIntoId": None}
    d.update(over)
    return d


def prop(i=1, cust=1001, **over):
    d = {"Id": i, "Title": "物件(架空)", "PropertyId": "B%04d" % i, "Customer": {"Id": 7, "CustomerId": "C%04d" % cust},
         "CustomerCode": "C%04d" % cust, "City": "草加市", "BuildingType": "戸建", "BuiltYear": 2011}
    d.update(over)
    return d


def work(i=1, **over):
    d = {"Id": i, "Title": "改修(架空)", "WorkId": "W%05d" % i, "Customer": {"Id": 7, "CustomerId": "C1001"}, "CustomerCode": "C1001",
         "Property": {"Id": 3, "PropertyId": "B0001"}, "PropertyCode": "B0001", "ContractCode": None, "WorkClass": "通常",
         "WorkType": "設備", "StartDate": "2026-05-19T00:00:00Z", "CompletedOn": None, "WorkStatus": "図面確定", "Amount": 28060000,
         "AssignedTo": "担当A", "Source": "システム入力"}
    d.update(over)
    return d


def activity(i=1, **over):
    d = {"Id": i, "Title": "定期訪問(架空)", "ActivityType": "訪問", "ActivityDateTime": "2026-10-05T10:30:00Z",
         "AssignedTo": {"Id": 12, "Title": "佐藤一郎"}, "CustomerId": {"Id": 7, "CustomerId": "C1001"},
         "WorkId": None, "DurationMinutes": 45, "Summary": "近況確認(架空)", "NextActionDate": None, "NextActionNote": None, "Outcome": None}
    d.update(over)
    return d


def payment(i=1, **over):
    d = {"Id": i, "Title": "分割入金(架空)", "PaymentId": "PAY-%04d" % i,
         "WorkId": {"Id": 11, "WorkId": "W00001"},
         "CustomerId": {"Id": 7, "CustomerId": "C1001"},
         "WorkCode": "W00001", "CustomerCode": "C1001",
         "PaymentType": valid_choice("Payments", "PaymentType"),
         "PaymentStatus": valid_choice("Payments", "PaymentStatus")}
    d.update(over)
    return d


def ledger(i=1, row_key="C0001", run_id="CRM-IMPORT-20261207-01", target="C1001", **over):
    d = {"Id": i, "Title": "CIL-%032X" % i, "LedgerId": "CIL-%032X" % i,
         "SourceRowKey": row_key, "SourceRunId": run_id,
         "TargetCustomerId": {"Id": 7, "CustomerId": target}, "PlannedAction": "更新", "Action": "dry-run",
         "ExpectedPriorImportVersion": 0, "ExpectedNextImportVersion": 1, "TargetImportVersion": None,
         "ImportedAt": "2026-12-07T00:00:00Z"}
    d.update(over)
    return d


def assert_payment_references(payment_item, works, customers):
    """Check the current cross-list contract using synthetic REST rows only."""
    dto = C.validate_item("Payments", payment_item)
    def index_unique(rows, list_name, key_field):
        by_key = {}
        for row in rows:
            item = C.validate_item(list_name, row)
            key = item[key_field]
            if key in by_key:
                raise CE("KEY_DUPLICATE")
            by_key[key] = row
        return by_key

    work_by_key = index_unique(works, "WorkHistory", "WorkId")
    customer_by_key = index_unique(customers, "CustomersV1", "CustomerId")
    work_key = dto["WorkId"]["key"]
    customer_key = dto["CustomerId"]["key"]
    if work_key not in work_by_key:
        raise CE("ORPHAN_REFERENCE")
    if customer_key not in customer_by_key:
        raise CE("ORPHAN_REFERENCE")
    work_dto = C.validate_item("WorkHistory", work_by_key[work_key])
    if work_dto["Customer"]["key"] != customer_key:
        raise CE("WORK_CUSTOMER_MISMATCH")
    for code_field, key in (("WorkCode", work_key), ("CustomerCode", customer_key)):
        if payment_item.get(code_field) not in (None, "", key):
            raise CE("CODE_MIRROR_MISMATCH")
    return dto


def valid_choice(name, field):
    return C.SCHEMA[name]["fields"][field]["choices"][0]


class DtoTests(unittest.TestCase):
    def test_valid_items_become_dtos(self):
        c = C.validate_item("CustomersV1", customer())
        self.assertEqual(c["CustomerId"], "C1001")
        self.assertEqual(c["Id"], 1)
        p = C.validate_item("Properties", prop())
        self.assertEqual(p["Customer"], {"id": 7, "key": "C1001"})
        w = C.validate_item("WorkHistory", work())
        self.assertEqual(w["Property"], {"id": 3, "key": "B0001"})
        self.assertIsNone(w["CompletedOn"])
        l = C.validate_item("CustomerImportLedger", ledger())
        self.assertEqual(l["TargetCustomerId"], {"id": 7, "key": "C1001"})
        self.assertEqual(l["LedgerId"], "CIL-%032X" % 1)

    def test_ledger_pair_uniqueness_is_application_enforced(self):
        first = C.validate_item("CustomerImportLedger", ledger(i=1))
        distinct_run = C.validate_item("CustomerImportLedger", ledger(i=2, run_id="CRM-IMPORT-20261207-02"))
        distinct_row = C.validate_item("CustomerImportLedger", ledger(i=3, row_key="C0002"))
        C.validate_ledger_pair_uniqueness([first, distinct_run, distinct_row])
        duplicate_pair = C.validate_item("CustomerImportLedger", ledger(i=4))
        with self.assertRaises(CE) as cm:
            C.validate_ledger_pair_uniqueness([first, duplicate_pair])
        self.assertEqual(str(cm.exception), "LEDGER_PAIR_DUPLICATE")

    def test_ledger_destination_is_a_required_customer_lookup(self):
        with self.assertRaises(CE) as cm:
            C.validate_item("CustomerImportLedger", ledger(TargetCustomerId=None))
        self.assertEqual(str(cm.exception), "REQUIRED_MISSING")
        with self.assertRaises(CE) as cm:
            C.validate_item("CustomerImportLedger", ledger(TargetCustomerId={"Id": 7, "CustomerId": "X1001"}))
        self.assertEqual(str(cm.exception), "LOOKUP_KEY")

    def test_ledger_retry_cannot_change_approved_destination(self):
        existing = C.validate_item("CustomerImportLedger", ledger())
        same_destination = C.validate_item("CustomerImportLedger", ledger(Action="pending"))
        C.validate_ledger_destination_unchanged(existing, same_destination)
        changed_destination = C.validate_item("CustomerImportLedger", ledger(target="C1002", Action="pending"))
        with self.assertRaises(CE) as cm:
            C.validate_ledger_destination_unchanged(existing, changed_destination)
        self.assertEqual(str(cm.exception), "LEDGER_DESTINATION_CHANGED")


class LedgerWriteBoundaryTests(unittest.TestCase):
    next_link = "/_api/web/lists/getbyurl('Lists/CustomerImportLedger')/items?$skiptoken=Paged%3dTRUE"

    def run_write(self, pages, candidate):
        requested, locked, writes = [], [], []
        def fetch(link):
            requested.append(link)
            return pages[link]
        class PairLock:
            def __enter__(self):
                locked.append("entered")
            def __exit__(self, *_):
                locked.append("exited")
        def pair_lock(row_key, run_id):
            locked.append((row_key, run_id))
            return PairLock()
        result = C.write_ledger_item(
            candidate, fetch,
            lambda item: writes.append(("create", item)) or "created",
            lambda old, new: writes.append(("update", old, new)) or "updated",
            pair_lock,
            top=2,
        )
        return result, requested, locked, writes

    def test_create_reads_all_pages_under_pair_lock(self):
        pages = {
            None: {"value": [ledger(i=9, row_key="C0009", run_id="CRM-IMPORT-20261207-09")], "odata.nextLink": self.next_link},
            self.next_link: {"value": []},
        }
        result, requested, locked, writes = self.run_write(pages, ledger(i=1))
        self.assertEqual(result, "created")
        self.assertEqual(requested, [None, self.next_link])
        self.assertEqual(locked, [("C0001", "CRM-IMPORT-20261207-01"), "entered", "exited"])
        self.assertEqual([x[0] for x in writes], ["create"])

    def test_create_does_not_require_sharepoint_assigned_item_id(self):
        candidate = ledger(i=1)
        candidate.pop("Id")
        pages = {None: {"value": []}}
        result, _, _, writes = self.run_write(pages, candidate)
        self.assertEqual(result, "created")
        self.assertNotIn("Id", writes[0][1])

    def test_existing_pair_updates_only_after_destination_check(self):
        pages = {
            None: {"value": [], "odata.nextLink": self.next_link},
            self.next_link: {"value": [ledger(i=1)]},
        }
        result, requested, _, writes = self.run_write(pages, ledger(i=1, Action="pending"))
        self.assertEqual(result, "updated")
        self.assertEqual(requested, [None, self.next_link])
        self.assertEqual([x[0] for x in writes], ["update"])

    def test_second_page_duplicate_blocks_create_or_update(self):
        pages = {
            None: {"value": [ledger(i=1)], "odata.nextLink": self.next_link},
            self.next_link: {"value": [ledger(i=2)]},
        }
        with self.assertRaises(CE) as cm:
            self.run_write(pages, ledger(i=1))
        self.assertEqual(str(cm.exception), "LEDGER_PAIR_DUPLICATE")
        writes = []
        with self.assertRaises(CE):
            C.write_ledger_item(
                ledger(i=1), lambda link: pages[link],
                lambda item: writes.append("create"), lambda old, new: writes.append("update"),
                lambda *_: nullcontext(), top=2,
            )
        self.assertEqual(writes, [])

    def test_retry_cannot_reroute_existing_pair(self):
        pages = {None: {"value": [ledger(i=1)]}}
        with self.assertRaises(CE) as cm:
            self.run_write(pages, ledger(i=1, target="C1002", Action="pending"))
        self.assertEqual(str(cm.exception), "LEDGER_DESTINATION_CHANGED")
        writes = []
        with self.assertRaises(CE):
            C.write_ledger_item(
                ledger(i=1, target="C1002", Action="pending"), lambda link: pages[link],
                lambda item: writes.append("create"), lambda old, new: writes.append("update"),
                lambda *_: nullcontext(),
            )
        self.assertEqual(writes, [])

    def test_payments_references_and_code_mirrors_across_current_lists(self):
        synthetic_work = work()
        synthetic_customer = customer()
        dto = assert_payment_references(payment(), [synthetic_work], [synthetic_customer])
        self.assertEqual(dto["WorkId"], {"id": 11, "key": "W00001"})
        self.assertEqual(dto["CustomerId"], {"id": 7, "key": "C1001"})

        for mutant, code in (
            (payment(WorkId={"Id": 11, "WorkId": "W9999"}, WorkCode="W9999"), "ORPHAN_REFERENCE"),
            (payment(CustomerId={"Id": 7, "CustomerId": "C9999"}, CustomerCode="C9999"), "ORPHAN_REFERENCE"),
            (payment(CustomerCode="C9999"), "LOOKUP_INCONSISTENT"),
            (payment(WorkCode="W9999"), "CODE_MIRROR_MISMATCH"),
        ):
            with self.assertRaises(CE) as cm:
                assert_payment_references(mutant, [synthetic_work], [synthetic_customer])
            self.assertEqual(str(cm.exception), code)

        other_customer_work = work(Customer={"Id": 8, "CustomerId": "C1002"}, CustomerCode="C1002")
        with self.assertRaises(CE) as cm:
            assert_payment_references(payment(), [other_customer_work], [synthetic_customer])
        self.assertEqual(str(cm.exception), "WORK_CUSTOMER_MISMATCH")

        # The current schema makes code mirrors optional, so legacy/manual rows may omit them.
        legacy = payment(WorkCode=None, CustomerCode=None)
        assert_payment_references(legacy, [synthetic_work], [synthetic_customer])

        duplicate_work = work(Id=2)
        with self.assertRaises(CE) as cm:
            assert_payment_references(payment(), [synthetic_work, duplicate_work], [synthetic_customer])
        self.assertEqual(str(cm.exception), "KEY_DUPLICATE")

        duplicate_customer = customer(Id=2, CustomerId="C1001")
        with self.assertRaises(CE) as cm:
            assert_payment_references(payment(), [synthetic_work], [synthetic_customer, duplicate_customer])
        self.assertEqual(str(cm.exception), "KEY_DUPLICATE")

    def test_page_minimal_and_verbose(self):
        nxt = "/_api/web/lists/getbyurl('Lists/CustomersV1')/items?$skiptoken=Paged%3dTRUE"
        a = C.parse_page("CustomersV1", {"value": [customer(1), customer(2)], "odata.nextLink": nxt}, top=2)
        b = C.parse_page("CustomersV1", {"d": {"results": [customer(1), customer(2)], "__next": nxt}}, top=2)
        self.assertEqual(a, b)
        self.assertEqual(len(a["items"]), 2)
        self.assertEqual(a["next"], nxt)
        self.assertIsNone(C.parse_page("CustomersV1", {"value": []})["next"])

    def test_extra_unknown_fields_are_tolerated(self):
        C.validate_item("CustomersV1", customer(**{"odata.etag": "x", "Whatever": 1}))

    def assertFails(self, name, item, code, **kw):
        with self.assertRaises(CE) as cm:
            C.validate_item(name, item, **kw)
        self.assertEqual(str(cm.exception), code)

    def test_lying_fixtures_fail_with_fixed_codes(self):
        self.assertFails("CustomersV1", "x", "ITEM_NOT_OBJECT")
        self.assertFails("CustomersV1", customer(Id="1"), "ITEM_ID")
        self.assertFails("CustomersV1", customer(Id=True), "ITEM_ID")
        self.assertFails("CustomersV1", customer(Title=5), "FIELD_TYPE")
        self.assertFails("CustomersV1", customer(CustomerId=None), "REQUIRED_MISSING")
        self.assertFails("CustomersV1", customer(CustomerId="X1001"), "KEY_FORMAT")
        self.assertFails("CustomersV1", customer(CustomerType="不明"), "CHOICE_UNKNOWN")
        self.assertFails("CustomersV1", customer(RegisteredOn="yesterday"), "FIELD_TYPE")
        self.assertFails("CustomersV1", customer(DedupState=3), "FIELD_TYPE")
        self.assertFails("Properties", prop(BuiltYear="2011"), "FIELD_TYPE")
        self.assertFails("Properties", prop(BuiltYear=True), "FIELD_TYPE")
        self.assertFails("Properties", prop(BuiltYear=float("nan")), "FIELD_TYPE")
        self.assertFails("Properties", prop(Customer=None), "REQUIRED_MISSING")
        self.assertFails("Properties", prop(Customer=5), "LOOKUP_SHAPE")
        self.assertFails("Properties", prop(Customer={"CustomerId": "C1001"}), "LOOKUP_SHAPE")
        self.assertFails("Properties", prop(Customer={"Id": 7, "CustomerId": "bad"}), "LOOKUP_KEY")
        self.assertFails("Properties", prop(CustomerCode="C9999"), "LOOKUP_INCONSISTENT")
        self.assertFails("Properties", prop(City=""), "REQUIRED_MISSING")
        self.assertFails("WorkHistory", work(Property={"Id": 3, "PropertyId": "C0001"}), "LOOKUP_KEY")
        self.assertFails("WorkHistory", work(PropertyCode="B0099"), "LOOKUP_INCONSISTENT")
        self.assertFails("WorkHistory", work(Amount="1"), "FIELD_TYPE")
        self.assertFails("WorkHistory", work(WorkId="B00001"), "KEY_FORMAT")

    def test_flat_lookup_id_is_not_accepted_as_the_business_key(self):
        # REST also exposes a flat integer `CustomerId`/`PropertyId`-style property for lookups: not a key
        bad = prop(Customer=7)
        self.assertFails("Properties", bad, "LOOKUP_SHAPE")

    def test_choice_strictness_is_switchable(self):
        C.validate_item("CustomersV1", customer(CustomerType="新区分"), strict_choices=False)

    def test_unknown_list(self):
        with self.assertRaises(CE):
            C.validate_item("Nope", {})

    def test_page_rules(self):
        def fails(body, code, top=50, name="CustomersV1"):
            with self.assertRaises(CE) as cm:
                C.parse_page(name, body, top=top)
            self.assertEqual(str(cm.exception), code)
        fails([], "PAGE_SHAPE")
        fails({"value": "x"}, "PAGE_SHAPE")
        fails({"value": [customer(1), customer(2)]}, "PAGE_SHAPE", top=1)
        fails({"value": [customer(1), customer(1)]}, "KEY_DUPLICATE")
        fails({"value": [], "odata.nextLink": "https://evil.example/_api/web/lists/getbyurl('Lists/CustomersV1')/items"}, "NEXT_LINK")
        fails({"value": [], "odata.nextLink": "//evil.example/x"}, "NEXT_LINK")
        fails({"value": [], "odata.nextLink": "/_api/web/lists/getbyurl('Lists/Properties')/items?$skiptoken=1"}, "NEXT_LINK")
        fails({"value": [], "odata.nextLink": "/_api/web/lists/getbyurl('Lists/CustomersV1')/items/../../x"}, "NEXT_LINK")
        fails({"value": [], "odata.nextLink": 5}, "NEXT_LINK")
        fails({"value": []}, "QUERY_TOP", top=0)
        fails({"value": []}, "QUERY_TOP", top=101)

    def test_errors_never_echo_values(self):
        secret = "SECRET-VALUE-XYZ"
        for item in (customer(CustomerType=secret), customer(RegisteredOn=secret), customer(CustomerId=secret)):
            with self.assertRaises(CE) as cm:
                C.validate_item("CustomersV1", item)
            self.assertNotIn(secret, str(cm.exception))


class QueryTests(unittest.TestCase):
    def test_every_query_filters_and_sorts_on_indexed_columns_only(self):
        qs = [C.customer_search_prefix("abc"), C.customer_by_id("C1001"), C.customers_page(), C.ledger_items_page(), C.properties_by_customer("C1001"),
              C.work_by_customer("C1001")]
        names = ["CustomersV1", "CustomersV1", "CustomersV1", "CustomerImportLedger", "Properties", "WorkHistory"]
        for q, name in zip(qs, names):
            dec = unquote(q)
            self.assertTrue(q.startswith("/_api/web/lists/getbyurl('Lists/%s')/items?" % name))
            order = dec.split("$orderby=")[1].split("&")[0]
            for col in order.split(","):
                col = col.split(" ")[0]
                self.assertTrue(col == "Id" or C.SCHEMA[name]["fields"][col]["indexed"], (name, col))
            if "$filter=" in dec:
                flt = dec.split("$filter=")[1].split("&")[0]
                col = flt.replace("startswith(", "").split(",")[0].split(" ")[0]
                self.assertTrue(C.SCHEMA[name]["fields"][col]["indexed"], (name, col))
        self.assertNotIn("$filter", C.customers_page())
        ledger_query = C.ledger_items_page()
        self.assertIn("$orderby=SourceRunId,SourceRowKey,LedgerId", ledger_query)
        self.assertNotIn("$filter", ledger_query)

    def test_exact_shapes(self):
        q = unquote(C.properties_by_customer("C1001", top=10))
        self.assertIn("$filter=CustomerCode eq 'C1001'", q)
        self.assertIn("$orderby=PropertyId", q)
        self.assertIn("$top=10", q)
        self.assertIn("$expand=Customer", q)
        self.assertIn("Customer/Id,Customer/CustomerId", q)
        w = unquote(C.work_by_customer("C1001"))
        self.assertIn("$orderby=CompletedOn desc,Id", w)
        self.assertIn("$expand=Customer,Property", w)

    def test_never_filters_on_the_lookup_column(self):
        for q in (C.properties_by_customer("C1001"), C.work_by_customer("C1001")):
            self.assertNotIn("$filter=Customer ", unquote(q))
            self.assertNotIn("Customer/", unquote(q).split("$select")[0])

    def test_odata_escape(self):
        self.assertEqual(C.odata_quote("o'brien"), "'o''brien'")
        self.assertEqual(C.odata_quote("a''b"), "'a''''b'")
        q = C.customer_search_prefix("x' or 1 eq 1 or 'y")
        self.assertIn("x''%20or%201%20eq%201%20or%20''y", q)
        self.assertNotIn(" ", q)
        self.assertNotIn("&", q.split("?")[1].split("$filter=")[1].split("&$orderby")[0])
        amp = C.customer_search_prefix("a&b#c+d%e")
        self.assertEqual(amp.count("$filter="), 1)
        self.assertIn("a%26b%23c%2Bd%25e", amp)

    def test_hostile_values_refused(self):
        for v in ("", "x" * 61, "a\nb", "a\x00b", "a\x7fb", None, 5, b"x"):
            with self.assertRaises(CE):
                C.customer_search_prefix(v)
        for v in ("c1001", "C1001'", "C10", "B0001", "", None, "C1001 or 1 eq 1"):
            for fn in (C.customer_by_id, C.properties_by_customer, C.work_by_customer):
                with self.assertRaises(CE):
                    fn(v)
        for top in (0, -1, 101, "5", None, True, 2.5):
            with self.assertRaises(CE):
                C.customers_page(top)

    def test_unindexed_column_is_refused(self):
        saved = C.SCHEMA["Properties"]["fields"]["CustomerCode"]["indexed"]
        C.SCHEMA["Properties"]["fields"]["CustomerCode"]["indexed"] = False
        try:
            with self.assertRaises(CE) as cm:
                C.properties_by_customer("C1001")
            self.assertEqual(str(cm.exception), "NOT_INDEXED")
        finally:
            C.SCHEMA["Properties"]["fields"]["CustomerCode"]["indexed"] = saved

    def test_schema_invariants_the_contract_relies_on(self):
        for name, key in C.KEY_FIELD.items():
            if C.KEY_PATTERN[name] is None:
                continue                                             # ActivityLogs: auto item Id, no business key
            f = C.SCHEMA[name]["fields"][key]
            self.assertTrue(f["unique"] and f["indexed"] and f["required"] and f["type"] == "Text", name)
        for name in ("Properties", "WorkHistory"):
            self.assertTrue(C.SCHEMA[name]["fields"]["CustomerCode"]["indexed"])
            self.assertEqual(C.SCHEMA[name]["fields"]["Customer"]["lookupList"], "CustomersV1")
        self.assertTrue(C.SCHEMA["CustomersV1"]["fields"]["NameNormalized"]["indexed"])
        self.assertTrue(C.SCHEMA["WorkHistory"]["fields"]["CompletedOn"]["indexed"])

    def test_high_schema_extensions_and_limits(self):
        schema = json.loads(C.SCHEMA_PATH.read_text(encoding="utf-8-sig"))
        by_name = {item["internalName"]: item for item in schema["lists"]}
        self.assertEqual(len(by_name["CustomersV1"]["fields"]), 25)
        self.assertEqual(len(by_name["Properties"]["fields"]), 22)  # 10 additive fields; index limit applies to indexed columns
        expected_trades = ["解体", "地質調査", "仮設", "基礎", "電気", "配管", "大工", "屋根", "サッシ", "住設", "外壁", "塗装", "内装", "外構", "造園", "太陽光", "その他"]
        assignments = {field["internalName"]: field for field in by_name["SubcontractAssignments"]["fields"]}
        self.assertEqual(assignments["TradeCategory"]["choices"], expected_trades + ["FRP", "断熱", "換気", "建材"])
        self.assertEqual(len(assignments["TradeSubcategory"]["choices"]), 39)
        expected_extensions = {
            "CustomersV1": {"PostalCode": ("Text", False), "Address": ("Text", False), "Phone": ("Text", False),
                             "MobilePhone": ("Text", False), "CustomerNotes": ("Note", False),
                             "ContractedFlag": ("Choice", True), "ReferredByCustomerId": ("Text", False),
                             "CustomerAlert": ("Choice", False), "Furigana": ("Text", False),
                             "SalesforceId": ("Text", True), "Email": ("Text", False),
                             "BusinessDivision": ("Choice", True)},
            "Properties": {"EntranceDirection": ("Text", False), "TotalFloorAreaTsubo": ("Number", False),
                           "ConstructionMethod": ("Text", False), "UaValue": ("Number", False), "QValue": ("Number", False),
                           "AcConversionValue": ("Number", False), "SrUnitCount": ("Number", False),
                           "InsuranceInfo": ("Text", False), "PropertyNotes": ("Note", False)},
            "Vendors": {"VendorRole": ("Choice", True), "MainTrades": ("Note", True), "ContactPerson": ("Text", False),
                        "Phone": ("Text", False), "Email": ("Text", False), "Notes": ("Note", False)},
            "SubcontractAssignments": {"TradeSubcategory": ("Choice", True), "CustomerCode": ("Text", True),
                                       "WarrantyNote": ("Note", False), "RunId": ("Text", True)},
        }
        for list_name, fields in expected_extensions.items():
            actual = {field["internalName"]: field for field in by_name[list_name]["fields"]}
            for field_name, (field_type, indexed) in fields.items():
                field = actual[field_name]
                self.assertEqual((field_type, False, indexed, False),
                                 (field["type"], field["required"], field["indexed"], field["unique"]),
                                 f"{list_name}.{field_name}")
        self.assertEqual(["契約済", "未契約"], {field["internalName"]: field for field in by_name["CustomersV1"]["fields"]}["ContractedFlag"]["choices"])
        self.assertEqual(["協力業者", "設備メーカー", "建材・商社", "その他"],
                         {field["internalName"]: field for field in by_name["Vendors"]["fields"]}["VendorRole"]["choices"])
        self.assertTrue({field["internalName"]: field for field in by_name["Vendors"]["fields"]}["VendorType"]["required"])
        equipment = by_name["PropertyEquipment"]
        self.assertEqual(len(equipment["fields"]), 12)
        eq_fields = {field["internalName"]: field for field in equipment["fields"]}
        self.assertEqual(eq_fields["Property"]["lookupList"], "Properties")
        self.assertEqual(eq_fields["Vendor"]["lookupList"], "Vendors")
        self.assertTrue(eq_fields["EquipmentId"]["required"] and eq_fields["EquipmentId"]["unique"])
        for item in schema["lists"]:
            self.assertLessEqual(sum(field["indexed"] for field in item["fields"]), 20, item["internalName"])
            lookup_names = {field["internalName"] for field in item["fields"] if field["type"] in ("Lookup", "User")}
            self.assertTrue(all(sum(name in lookup_names for name in view.get("fields", [])) <= 12 for view in item.get("views", [])), item["internalName"])
        self.assertEqual(by_name["CustomersV1"]["fields"][4]["internalName"], "Area")
        self.assertEqual(C.KEY_FIELD["PropertyEquipment"], "EquipmentId")
        self.assertTrue(C.is_key("PropertyEquipment", "EQ1-A"))
        self.assertFalse(C.is_key("PropertyEquipment", "EQ_bad"))
        pet = by_name["PetInfo"]
        self.assertEqual(len(pet["fields"]), 13)
        pet_fields = {field["internalName"]: field for field in pet["fields"]}
        self.assertEqual(pet_fields["Customer"]["lookupList"], "CustomersV1")
        self.assertEqual(pet_fields["Customer"]["lookupField"], "CustomerId")
        self.assertTrue(pet_fields["PetId"]["required"] and pet_fields["PetId"]["unique"] and pet_fields["PetId"]["indexed"])
        self.assertEqual({"prefix": "PET-", "width": 4, "mode": "tenant-adapter-retry-required", "retryLimit": 3},
                         pet_fields["PetId"]["autoNumber"])
        self.assertTrue(pet_fields["RabiesVaccinationDate"]["indexed"])
        self.assertTrue(pet_fields["SalesforceId"]["indexed"] and not pet_fields["SalesforceId"]["unique"])
        self.assertEqual(C.KEY_FIELD["PetInfo"], "PetId")
        self.assertTrue(C.is_key("PetInfo", "PET-0001"))
        self.assertFalse(C.is_key("PetInfo", "P0001"))

    def test_next_link_accepts_the_encoded_quote_form(self):
        C.validate_next_link("Properties", "/_api/web/lists/getbyurl(%27Lists/Properties%27)/items?$skiptoken=Paged%3dTRUE")


class HighSchemaRuntimeContractTests(unittest.TestCase):
    def equipment(self, **over):
        row = {
            "Id": 1, "Title": "設備仕様(合成)", "EquipmentId": "EQ-0001",
            "Property": {"Id": 3, "PropertyId": "B0001"}, "PropertyCode": "B0001",
            "CustomerCode": None, "WorkCode": None, "EquipmentCategory": "キッチン",
            "Manufacturer": "合成メーカー", "Vendor": None, "VendorCode": None,
            "ModelSpec": None, "WarrantyNote": None, "RunId": None,
        }
        row.update(over)
        return row

    def test_property_equipment_validate_item_success_and_optional_omission(self):
        self.assertEqual("EQ-0001", C.validate_item("PropertyEquipment", self.equipment())["EquipmentId"])
        optional_omitted = self.equipment()
        for name in ("CustomerCode", "WorkCode", "Manufacturer", "Vendor", "VendorCode", "ModelSpec", "WarrantyNote", "RunId"):
            optional_omitted.pop(name)
        self.assertEqual("EQ-0001", C.validate_item("PropertyEquipment", optional_omitted)["EquipmentId"])
        with self.assertRaises(CE) as cm:
            C.validate_item("PropertyEquipment", self.equipment(PropertyCode="B0002"))
        self.assertEqual("LOOKUP_INCONSISTENT", str(cm.exception))
        with self.assertRaises(CE) as cm:
            C.validate_item("PropertyEquipment", self.equipment(Vendor={"Id": 4, "VendorId": "V0001"}, VendorCode="V0002"))
        self.assertEqual("LOOKUP_INCONSISTENT", str(cm.exception))
        with self.assertRaises(CE) as cm:
            C.validate_item("PropertyEquipment", self.equipment(EquipmentId=None))
        self.assertEqual("REQUIRED_MISSING", str(cm.exception))
        with self.assertRaises(CE) as cm:
            C.validate_item("PropertyEquipment", self.equipment(EquipmentCategory="架空区分"))
        self.assertEqual("CHOICE_UNKNOWN", str(cm.exception))

    def test_property_equipment_key_pattern_accepts_standard_and_migration_keys(self):
        for key in ("EQ-0001", "EQW1-DE8396A6B1447122C44F"):
            self.assertTrue(C.is_key("PropertyEquipment", key), key)
        for key in ("EQ-", "EQ---"):
            self.assertFalse(C.is_key("PropertyEquipment", key), key)

    def test_pet_info_and_business_division_runtime_contract(self):
        pet_row = {
            "Id": 1, "Title": "ポチ(合成)", "PetId": "PET-0001",
            "Customer": {"Id": 2, "CustomerId": "C1001"}, "CustomerCode": "C1001",
            "PetName": "ポチ", "BirthDate": "2023-05-01T00:00:00Z", "Gender": "オス",
            "BreedCategory": "小型犬", "BreedName": "トイプードル",
            "RabiesVaccinationDate": "2026-04-01T00:00:00Z", "MixedVaccinationDate": None,
            "Notes": None, "SalesforceId": "a015F00000AbCdE", "RunId": None,
        }
        self.assertEqual("PET-0001", C.validate_item("PetInfo", pet_row)["PetId"])
        with self.assertRaises(CE) as cm:
            C.validate_item("PetInfo", dict(pet_row, CustomerCode="C1002"))
        self.assertEqual("LOOKUP_INCONSISTENT", str(cm.exception))
        with self.assertRaises(CE) as cm:
            C.validate_item("PetInfo", dict(pet_row, PetId="P0001"))
        self.assertEqual("KEY_FORMAT", str(cm.exception))
        with self.assertRaises(CE) as cm:
            C.validate_item("PetInfo", dict(pet_row, SalesforceId="bad-sf-id"))
        self.assertEqual("SALESFORCE_ID_FORMAT", str(cm.exception))
        for div in ("野島建設", "ドッグラン", "Nw"):
            self.assertEqual(div, C.validate_item("CustomersV1", customer(BusinessDivision=div))["BusinessDivision"])
        with self.assertRaises(CE) as cm:
            C.validate_item("CustomersV1", customer(BusinessDivision="架空区分"))
        self.assertEqual("CHOICE_UNKNOWN", str(cm.exception))

    def test_added_column_types_are_validated_at_runtime(self):
        rows = {
            "CustomersV1": (customer(), {"PostalCode": "340-0011", "Address": "埼玉県草加市(合成)", "Phone": "03-0000-0000", "MobilePhone": "090-0000-0000", "CustomerNotes": "合成メモ", "ContractedFlag": "契約済", "ReferredByCustomerId": "C1002"}),
            "Properties": (prop(), {"EntranceDirection": "南", "TotalFloorAreaTsubo": 32.5, "ConstructionMethod": "木造", "UaValue": 0.46, "QValue": 1.2, "AcConversionValue": 6, "SrUnitCount": 2, "InsuranceInfo": "合成保険", "PropertyNotes": "合成メモ"}),
            "Vendors": ({"Id": 1, "Title": "業者(合成)", "VendorId": "V0001", "VendorName": "業者", "VendorNameNormalized": "ぎょうしゃ", "VendorType": valid_choice("Vendors", "VendorType"), "Status": valid_choice("Vendors", "Status")}, {"VendorRole": "設備メーカー", "MainTrades": "合成工種", "ContactPerson": "担当A", "Phone": "03-0000-0000", "MobilePhone": "090-0000-0000", "Email": "vendor@example.test", "Notes": "合成メモ"}),
            "SubcontractAssignments": ({"Id": 1, "Title": "割当(合成)", "AssignmentId": "SA-0001", "Property": {"Id": 3, "PropertyId": "B0001"}, "PropertyCode": "B0001", "Work": {"Id": 5, "WorkId": "W0001"}, "WorkCode": "W0001", "TradeCategory": "大工", "Vendor": {"Id": 8, "VendorId": "V0001"}, "VendorCode": "V0001"}, {"TradeSubcategory": "プレカット", "CustomerCode": "C1001", "WarrantyNote": "合成保証", "RunId": "CRM-IMPORT-20261207-01"}),
        }
        for name, (row, added) in rows.items():
            with self.subTest(list=name):
                C.validate_item(name, dict(row, **added))
        bad_values = (
            ("CustomersV1", customer(), {"CustomerNotes": 5}, "FIELD_TYPE"),
            ("CustomersV1", customer(), {"ContractedFlag": "仮契約"}, "CHOICE_UNKNOWN"),
            ("Properties", prop(), {"TotalFloorAreaTsubo": "32.5"}, "FIELD_TYPE"),
            ("Vendors", rows["Vendors"][0], {"VendorRole": "架空区分", "VendorType": valid_choice("Vendors", "VendorType"), "Status": valid_choice("Vendors", "Status")}, "CHOICE_UNKNOWN"),
            ("SubcontractAssignments", rows["SubcontractAssignments"][0], {"TradeSubcategory": "架空工種"}, "CHOICE_UNKNOWN"),
            ("SubcontractAssignments", rows["SubcontractAssignments"][0], {"WarrantyNote": 5}, "FIELD_TYPE"),
        )
        for name, row, change, code in bad_values:
            with self.subTest(list=name, change=change), self.assertRaises(CE) as cm:
                C.validate_item(name, dict(row, **change))
            self.assertEqual(code, str(cm.exception))


class ContractFileTests(unittest.TestCase):
    def test_committed_contract_json_is_current(self):
        self.assertEqual(C.CONTRACT_JSON.read_text(encoding="utf-8"), json.dumps(C.build_contract(), ensure_ascii=False, indent=2) + "\n")
        self.assertEqual(C.main(["--check"]), 0)

    def test_contract_covers_every_schema_column(self):
        c = C.build_contract()
        for name, l in C.SCHEMA.items():
            self.assertEqual({f["name"] for f in c["lists"][name]["fields"]}, set(l["fields"]))

    def test_contract_agrees_with_the_loader_fixture_schema_names(self):
        loader = json.loads((C.ROOT / "tools" / "loader" / "tests" / "fixtures" / "lists.json").read_text(encoding="utf-8"))
        for l in loader["lists"]:
            fixture_fields = {f["internalName"]: f for f in l["fields"]}
            schema_fields = C.SCHEMA[l["internalName"]]["fields"]
            self.assertEqual(set(fixture_fields), set(schema_fields), l["internalName"])
            for name, field in fixture_fields.items():
                self.assertEqual(field, schema_fields[name], (l["internalName"], name))


# Issue #95 phase 1 (Salesforce retirement): add-only schema extension. Existing columns are pinned by fingerprint.
EXISTING_COLUMNS = {   # sha256 of the canonical JSON of the fields as of main e8e0642 (before this change)
    # P1: CustomerStatus default=見込み and RegisteredOn default=[today] are an
    # explicitly reviewed HIGH schema change.  CustomerId / PropertyId gained
    # the reviewed autoNumber contract; no columns were added or reordered.
    "CustomersV1": ("c7ddcad301d7b69241c854231cf1bc21e76397c1db461c168876ebd391b00d89", 11),
    "Properties": ("f1986fafb94be0b6081957a07bdef7116beb1121b1d3712214bc2669b40c4332", 7),
    # WorkHistory: Item #294 の9フェーズ化（WorkStatus.choices の先頭にデザイナー打合せ開始を追加）に伴い再計測。変更はこの1列の choices のみ。
    # 商談↔工事紐づき: Source に『Opportunity転記』、WorkType に『新築』を追加（choices のみ）。Q1/Q2 PO承認(HIGH, Refs #60 #45)。
    # Power Automate 連携同期: Source に『Opportunity転記(廃棄)』を追加（choices のみ、非破壊）。
    # P1: WorkId autoNumber={prefix: W, width: 5} is an explicitly reviewed
    # HIGH schema change that removes manual identifier entry.
    # 統一性修正(HIGH): WorkClass の displayName を「工事区分」→「工事規模」へ改名（商談 WorkCategory「工事区分」との同名別体系解消。internalName/型/choices は不変）。
    "WorkHistory": ("26e37c757af333827201912d72bad01ce4de984fb17ee188ddea844a98bd8598", 16),
}
# (list, internalName, type, indexed, choices)
ADDED_COLUMNS = [
    ("Properties", "CompletionDate", "DateTime", False, []),
    ("CustomersV1", "ImportVersion", "Number", False, []),
    ("WorkHistory", "OpportunityPhase", "Choice", False, ["1.資料請求/問い合わせ", "2.初回接客", "3.資金計画", "4.土地提案/決定", "5.プラン申込/概算見積り", "6.プラン修正/本見積り", "7.契約"]),
    ("WorkHistory", "OpportunityExpectedCloseOn", "DateTime", True, []),
    ("WorkHistory", "ContractStatus", "Choice", False, ["未契約", "仮契約", "本契約", "完了", "解約"]),
    ("WorkHistory", "ContractSignedOn", "DateTime", True, []),
    ("WorkHistory", "PlannerName", "Text", True, []),
    ("WorkHistory", "DesignerName", "Text", True, []),
    ("WorkHistory", "AfterServiceStatus", "Choice", False, ["対応不要", "対応中", "完了", "再訪予定"]),
    ("WorkHistory", "AfterCompletedOn", "DateTime", False, []),
    ("WorkHistory", "CompletionFiscalYear", "Calculated", False, []),
    ("CustomersV1", "LastContactNote", "Note", False, []),
    ("Properties", "BuiltAgeBand", "Choice", True, ["1ヶ月点検", "1年点検", "2年点検", "10年点検", "20年点検", "20年以上", "未実施", "要望なし"]),
]
# 商談↔工事紐づき（Opportunities.Property/PropertyCode, WorkHistory.Opportunity/OpportunityCode）。追加のみ・任意・索引あり。
LINKAGE_COLUMNS = [
    ("WorkHistory", "Opportunity", "Lookup", "Opportunities", "OpportunityId"),
    ("WorkHistory", "OpportunityCode", "Text", None, None),
]


class SalesforceRetirePhase1SchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads(C.SCHEMA_PATH.read_text(encoding="utf-8-sig"))
        cls.lists = {l["internalName"]: l for l in cls.doc["lists"]}

    def test_existing_columns_are_unchanged_and_keep_their_order(self):
        for name, (digest, n) in EXISTING_COLUMNS.items():
            head = self.lists[name]["fields"][:n]
            got = hashlib.sha256(json.dumps(head, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
            self.assertEqual(digest, got, "%s: an existing column was changed (add-only rule)" % name)

    def test_linkage_columns_are_appended_optional_indexed_lookups(self):
        for lst, col, typ, target, key in LINKAGE_COLUMNS:
            x = next(f for f in self.lists[lst]["fields"][EXISTING_COLUMNS[lst][1]:] if f["internalName"] == col)
            self.assertEqual((typ, True, False, False, target, key),
                             (x["type"], x["indexed"], x["required"], x["unique"], x["lookupList"], x["lookupField"]), col)
        src = next(f for f in self.lists["WorkHistory"]["fields"] if f["internalName"] == "Source")
        self.assertEqual(["システム入力", "過去取込", "Opportunity転記", "Opportunity転記(廃棄)"], src["choices"])

    def test_new_columns_are_appended_optional_and_exactly_as_specified(self):
        for lst, col, typ, indexed, choices in ADDED_COLUMNS:
            f = self.lists[lst]["fields"][EXISTING_COLUMNS[lst][1]:]
            f = {x["internalName"]: x for x in f}
            self.assertIn(col, f, (lst, col))
            x = f[col]
            self.assertEqual((typ, indexed, choices), (x["type"], x["indexed"], x["choices"]), col)
            self.assertFalse(x["required"] or x["unique"], col)          # optional: blank is allowed
            self.assertNotIn("default", x, col)                          # blank by default (no implicit default)
            self.assertIsNone(x["lookupList"])
        self.assertEqual(len(ADDED_COLUMNS) + len(LINKAGE_COLUMNS) + 7 + 7 + 9 + 1 + 1 + 2 + 1, sum(len(l["fields"]) - EXISTING_COLUMNS[l["internalName"]][1] for l in self.doc["lists"]
                                                  if l["internalName"] in EXISTING_COLUMNS))

    def test_work_status_order_and_active_query(self):
        wh = self.lists["WorkHistory"]
        field = next(f for f in wh["fields"] if f["internalName"] == "WorkStatus")
        lanes = ["デザイナー打合せ開始", "図面確定", "建築確認申請許可済み", "デザイナー打合せ完了",
                 "発注会完了", "着工", "上棟", "大工完了", "引き渡し"]
        self.assertEqual(lanes, field["choices"])
        self.assertNotIn("default", field)
        query = next(v["query"] for v in wh["views"] if v["name"] == "進行中の工事")
        for lane in lanes[:-1]:
            self.assertIn(f'<Value Type="Choice">{lane}</Value>', query)
        self.assertNotIn(lanes[-1], query)

    def test_views_are_unchanged(self):
        self.assertEqual(["顧客検索", "ステータス別", "事業区分別"], [v["name"] for v in self.lists["CustomersV1"]["views"]])
        self.assertEqual(["顧客別物件"], [v["name"] for v in self.lists["Properties"]["views"]])
        self.assertEqual(["顧客別工事履歴", "進行中の工事", "引渡し年度別"], [v["name"] for v in self.lists["WorkHistory"]["views"]])

    def test_pr89_columns_are_still_defined(self):
        w = {f["internalName"]: f for f in self.lists["WorkHistory"]["fields"]}
        self.assertEqual(("DateTime", True), (w["SalesRecordedOn"]["type"], w["SalesRecordedOn"]["indexed"]))
        for n in ("CustomersV1", "Properties", "WorkHistory"):
            self.assertIn("RunId", [f["internalName"] for f in self.lists[n]["fields"]])

    def test_contract_exposes_the_new_columns_and_select(self):
        c = C.build_contract()["lists"]
        for lst, col, typ, indexed, choices in ADDED_COLUMNS:
            self.assertIn(col, c[lst]["select"].split(","), col)
            f = next(x for x in c[lst]["fields"] if x["name"] == col)
            self.assertEqual((typ, indexed, choices), (f["type"], f["indexed"], f["choices"]))

    def test_blank_new_columns_validate_for_legacy_rows(self):
        w = C.validate_item("WorkHistory", work())
        c = C.validate_item("CustomersV1", customer())
        p = C.validate_item("Properties", prop())
        by_list = {"WorkHistory": w, "CustomersV1": c, "Properties": p}
        for lst, col, *_ in ADDED_COLUMNS:
            self.assertIsNone(by_list[lst][col], col)

    def test_filled_new_columns_validate_and_lying_values_fail(self):
        w = C.validate_item("WorkHistory", work(OpportunityPhase="6.プラン修正/本見積り", ContractStatus="仮契約", AfterServiceStatus="再訪予定",
                                                ContractSignedOn="2026-12-01T00:00:00Z", PlannerName="企画A", DesignerName="設計B"))
        self.assertEqual(("6.プラン修正/本見積り", "仮契約", "再訪予定", "企画A"), (w["OpportunityPhase"], w["ContractStatus"], w["AfterServiceStatus"], w["PlannerName"]))
        c = C.validate_item("CustomersV1", customer(LastContactNote="1行目\n2行目(架空)"))
        self.assertEqual("1行目\n2行目(架空)", c["LastContactNote"])
        for band in ("1ヶ月点検", "1年点検", "2年点検", "10年点検", "20年点検", "20年以上", "未実施", "要望なし"):
            p = C.validate_item("Properties", prop(BuiltAgeBand=band))
            self.assertEqual(band, p["BuiltAgeBand"])
        self.assertIsNone(C.validate_item("Properties", prop(BuiltAgeBand=""))["BuiltAgeBand"])
        self.assertFails("Properties", prop(BuiltAgeBand="築10年"), "CHOICE_UNKNOWN")
        self.assertFails("Properties", prop(BuiltAgeBand=10), "FIELD_TYPE")
        self.assertFails("WorkHistory", work(OpportunityPhase="不明"), "CHOICE_UNKNOWN")
        self.assertFails("WorkHistory", work(ContractStatus="契約済"), "CHOICE_UNKNOWN")
        self.assertFails("WorkHistory", work(AfterServiceStatus="済"), "CHOICE_UNKNOWN")
        self.assertFails("WorkHistory", work(ContractSignedOn="yesterday"), "FIELD_TYPE")
        self.assertFails("WorkHistory", work(PlannerName=5), "FIELD_TYPE")
        self.assertFails("CustomersV1", customer(LastContactNote=5), "FIELD_TYPE")
        self.assertFails("CustomersV1", customer(LastContactNote="x" * (C.MAX_NOTE + 1)), "FIELD_TYPE")

    def assertFails(self, name, item, code):
        with self.assertRaises(CE) as cm:
            C.validate_item(name, item)
        self.assertEqual(str(cm.exception), code)


# Issue #95 Sprint 1: the new ActivityLogs list (add-only: the 3 existing lists keep their columns, order and views).
# Power Automate Flow sync: ActivityType += PropertyIssue, ErrorCode (Choice, indexed, optional) appended.
ACTIVITY_COLUMNS = [   # (internalName, type, required, indexed)
    ("ActivityType", "Choice", True, False), ("ActivityDateTime", "DateTime", True, True), ("AssignedTo", "User", True, False),
    ("CustomerId", "Lookup", True, True), ("WorkId", "Lookup", False, True), ("DurationMinutes", "Number", False, False),
    ("Summary", "Note", False, False), ("NextActionDate", "DateTime", False, False), ("NextActionNote", "Note", False, False),
    ("Outcome", "Choice", False, False), ("ErrorCode", "Choice", False, True),
]
ACTIVITY_ERROR_CODES = [
    "CUSTOMER_MISSING", "PROPERTY_CUSTOMER_MISMATCH", "CREATE_FAILED", "WRITEBACK_FAILED", "DUPLICATE_WORKID",
    "PROPERTY_REQUIRED", "PROPERTY_EMPTY", "PROPERTY_NOT_FOUND", "LOCK_FENCED", "WRITE_OBSOLETE", "SWEEP_REF_NONZERO",
    "PAYMENTS_GENERATION_SKIP", "PAYMENT_WORK_LINK_MISMATCH", "PAYMENTS_CREATE_FAILED", "PAYMENTS_MANUAL_RECREATE_AFTER_CANCEL",
    "PAYMENTS_PROTECT_FILLED_ROW", "PAYMENTS_FENCED_ALL_FILLED", "LOOKUP_CODE_MISMATCH",
]


class ActivityLogsTests(unittest.TestCase):
    def assertFails(self, item, code):
        with self.assertRaises(CE) as cm:
            C.validate_item("ActivityLogs", item)
        self.assertEqual(str(cm.exception), code)

    def test_schema_is_exactly_as_specified(self):
        f = C.SCHEMA["ActivityLogs"]["fields"]
        self.assertEqual([c[0] for c in ACTIVITY_COLUMNS], list(f))
        for name, typ, required, indexed in ACTIVITY_COLUMNS:
            self.assertEqual((typ, required, indexed, False), (f[name]["type"], f[name]["required"], f[name]["indexed"], f[name]["unique"]), name)
        self.assertEqual(["訪問", "電話", "メール", "商談", "契約", "その他", "PropertyIssue"], f["ActivityType"]["choices"])
        self.assertEqual(["成果あり", "情報収集", "不在", "継続", "その他"], f["Outcome"]["choices"])
        self.assertEqual(ACTIVITY_ERROR_CODES, f["ErrorCode"]["choices"])
        self.assertNotIn("LOCK_HELD", f["ErrorCode"]["choices"])
        self.assertEqual(("CustomersV1", "CustomerId"), (f["CustomerId"]["lookupList"], f["CustomerId"]["lookupField"]))
        self.assertEqual(("WorkHistory", "WorkId"), (f["WorkId"]["lookupList"], f["WorkId"]["lookupField"]))
        self.assertEqual((0, 720), (f["DurationMinutes"]["min"], f["DurationMinutes"]["max"]))
        self.assertEqual((10000, 2000), (f["Summary"]["maxLength"], f["NextActionNote"]["maxLength"]))
        self.assertEqual([], C.SCHEMA["ActivityLogs"]["views"])

    def test_existing_lists_are_untouched(self):
        doc = json.loads(C.SCHEMA_PATH.read_text(encoding="utf-8-sig"))
        self.assertEqual(["CustomersV1", "Properties", "WorkHistory", "ActivityLogs", "Opportunities", "AfterService", "Vendors", "SubcontractAssignments", "Payments", "MonthlyPaymentsSnapshot", "MonthlyPaymentsSnapshotLine", "CustomerImportLedger", "PropertyEquipment", "PropertyInspection", "Contracts", "OpportunityCategoryMaster", "InternalStaffMaster", "PetInfo"], [l["internalName"] for l in doc["lists"]])
        by = {l["internalName"]: l for l in doc["lists"]}
        self.assertEqual({"CustomersV1": 25, "Properties": 22, "WorkHistory": 30, "ActivityLogs": 11,
                          "Opportunities": 70, "AfterService": 22, "Vendors": 16, "SubcontractAssignments": 14, "Payments": 20,
                          "MonthlyPaymentsSnapshot": 11, "MonthlyPaymentsSnapshotLine": 12, "CustomerImportLedger": 21, "PropertyEquipment": 12, "PropertyInspection": 12, "Contracts": 12, "OpportunityCategoryMaster": 3, "InternalStaffMaster": 4, "PetInfo": 13},
                         {name: len(lst["fields"]) for name, lst in by.items()})
        for name, (_digest, n) in EXISTING_COLUMNS.items():
            self.assertEqual(n + sum(1 for c in ADDED_COLUMNS + LINKAGE_COLUMNS if c[0] == name) +
                             {"CustomersV1": 12, "Properties": 13, "WorkHistory": 3, "Opportunities": 1, "AfterService": 2}.get(name, 0),
                             len(by[name]["fields"]), name)
            for fld in by[name]["fields"]:
                for k in ("min", "max", "maxLength"):
                    self.assertNotIn(k, fld)                         # the new optional limits exist only on ActivityLogs

    def test_contract_exposes_activity_logs(self):
        c = C.build_contract()
        a = c["lists"]["ActivityLogs"]
        self.assertEqual(("Lists/ActivityLogs", "Id", None), (a["urlName"], a["keyField"], a["keyPattern"]))
        self.assertEqual("Id,Title,ActivityType,ActivityDateTime,AssignedTo/Id,AssignedTo/Title,CustomerId/Id,CustomerId/CustomerId,"
                         "WorkId/Id,WorkId/WorkId,DurationMinutes,Summary,NextActionDate,NextActionNote,Outcome,ErrorCode", a["select"])
        self.assertEqual("AssignedTo,CustomerId,WorkId", a["expand"])
        dur = next(x for x in a["fields"] if x["name"] == "DurationMinutes")
        self.assertEqual((0, 720), (dur["min"], dur["max"]))
        self.assertNotIn("min", next(x for x in a["fields"] if x["name"] == "ActivityDateTime"))
        self.assertEqual("^C[0-9]{4,}$", c["lists"]["CustomersV1"]["keyPattern"])    # existing lists are unchanged
        self.assertEqual({"customerSearchPrefix", "customerById", "propertiesByCustomer", "workByCustomer"}, set(c["queries"]))

    def test_valid_item_becomes_a_dto(self):
        d = C.validate_item("ActivityLogs", activity(WorkId={"Id": 3, "WorkId": "W00001"}, NextActionDate="2026-11-01T00:00:00Z",
                                                     NextActionNote="見積提出(架空)", Outcome="継続"))
        self.assertEqual(({"id": 12, "title": "佐藤一郎"}, {"id": 7, "key": "C1001"}, {"id": 3, "key": "W00001"}),
                         (d["AssignedTo"], d["CustomerId"], d["WorkId"]))
        self.assertEqual((45, "継続", "訪問"), (d["DurationMinutes"], d["Outcome"], d["ActivityType"]))
        self.assertIsNone(C.validate_item("ActivityLogs", activity())["WorkId"])     # optional columns may be blank

    def test_every_activity_type_and_outcome_is_accepted(self):
        for t in ("訪問", "電話", "メール", "商談", "契約", "その他", "PropertyIssue"):
            C.validate_item("ActivityLogs", activity(ActivityType=t))
        for o in ("成果あり", "情報収集", "不在", "継続", "その他"):
            C.validate_item("ActivityLogs", activity(Outcome=o))
        for ec in ACTIVITY_ERROR_CODES:
            self.assertEqual(ec, C.validate_item("ActivityLogs", activity(ErrorCode=ec))["ErrorCode"])
        self.assertIsNone(C.validate_item("ActivityLogs", activity(ErrorCode=None))["ErrorCode"])
        self.assertFails(activity(ActivityType="来訪"), "CHOICE_UNKNOWN")
        self.assertFails(activity(Outcome="成功"), "CHOICE_UNKNOWN")
        self.assertFails(activity(ErrorCode="LOCK_HELD"), "CHOICE_UNKNOWN")
        self.assertFails(activity(ErrorCode=123), "FIELD_TYPE")

    def test_required_columns(self):
        for col in ("ActivityType", "ActivityDateTime", "AssignedTo", "CustomerId"):
            self.assertFails(activity(**{col: None}), "REQUIRED_MISSING")
        self.assertFails(activity(Title=None), "FIELD_TYPE")                 # Title is the built-in, always required

    def test_duration_range_is_0_to_720(self):
        for ok in (0, 1, 720, 45.5):
            C.validate_item("ActivityLogs", activity(DurationMinutes=ok))
        for bad in (-1, 721, 1e9):
            self.assertFails(activity(DurationMinutes=bad), "FIELD_RANGE")
        for bad in ("45", True, float("nan")):
            self.assertFails(activity(DurationMinutes=bad), "FIELD_TYPE")

    def test_note_limits(self):
        C.validate_item("ActivityLogs", activity(Summary="あ" * 10000, NextActionNote="い" * 2000))
        self.assertFails(activity(Summary="あ" * 10001), "FIELD_TYPE")
        self.assertFails(activity(NextActionNote="い" * 2001), "FIELD_TYPE")
        self.assertFails(activity(Summary=5), "FIELD_TYPE")

    def test_lookup_and_person_shapes(self):
        self.assertFails(activity(CustomerId={"Id": 7, "CustomerId": "bad"}), "LOOKUP_KEY")
        self.assertFails(activity(CustomerId=7), "LOOKUP_SHAPE")                      # a flat lookup id is not accepted
        self.assertFails(activity(WorkId={"Id": 3, "WorkId": "C1001"}), "LOOKUP_KEY")  # wrong target list key
        self.assertFails(activity(AssignedTo="佐藤一郎"), "USER_SHAPE")
        self.assertFails(activity(AssignedTo={"Id": 0, "Title": "x"}), "USER_SHAPE")
        self.assertFails(activity(AssignedTo={"Id": 5}), "USER_SHAPE")
        self.assertFails(activity(ActivityDateTime="yesterday"), "FIELD_TYPE")

    def test_page_uses_the_item_id_as_the_key(self):
        p = C.parse_page("ActivityLogs", {"value": [activity(1), activity(2)]})
        self.assertEqual([1, 2], [i["Id"] for i in p["items"]])
        with self.assertRaises(CE) as cm:
            C.parse_page("ActivityLogs", {"value": [activity(1), activity(1)]})
        self.assertEqual("KEY_DUPLICATE", str(cm.exception))
        nxt = "/_api/web/lists/getbyurl('Lists/ActivityLogs')/items?$skiptoken=Paged%3dTRUE"
        self.assertEqual(nxt, C.parse_page("ActivityLogs", {"value": [], "odata.nextLink": nxt})["next"])
        with self.assertRaises(CE):
            C.parse_page("ActivityLogs", {"value": [], "odata.nextLink": nxt.replace("ActivityLogs", "Properties")})

    def test_threshold_safety_holds_for_the_new_list(self):
        # ActivityLogs has no query builder yet; anything built over it may sort/filter on indexed columns only
        with self.assertRaises(CE) as cm:
            C._build("ActivityLogs", "", "Outcome,Id", 10)
        self.assertEqual("NOT_INDEXED", str(cm.exception))
        self.assertIn("ActivityDateTime%20desc", C._build("ActivityLogs", "", "ActivityDateTime desc,Id", 10))
        C._indexed("ActivityLogs", "ErrorCode")
        self.assertIn("ErrorCode%20eq%20'PROPERTY_NOT_FOUND'",
                      C._build("ActivityLogs", "ErrorCode eq 'PROPERTY_NOT_FOUND'", "ActivityDateTime desc,Id", 10))


class PolicyTests(unittest.TestCase):
    def test_no_network_or_process_imports(self):
        tree = ast.parse(TOOL.read_text(encoding="utf-8"))
        banned = {"socket", "http", "urllib3", "requests", "subprocess", "ssl", "ftplib", "smtplib", "os", "shutil", "ctypes", "asyncio"}
        for n in ast.walk(tree):
            mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) else []
            for m in mods:
                self.assertNotIn(m.split(".")[0], banned)
                if m.split(".")[0] == "urllib":
                    self.assertEqual(m, "urllib.parse")
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("eval", "exec", "compile", "open", "__import__"):
                self.fail("dynamic call")


class MutantTests(unittest.TestCase):
    """Each mutant is a modified copy of contract.py; the suite's assertions must catch it."""

    def mutant(self, pair):
        text = TOOL.read_text(encoding="utf-8")
        old, new = pair
        self.assertIn(old, text, "mutation target moved: %r" % old[:50])
        d = tempfile.mkdtemp()
        p = Path(d) / "contract_mut.py"
        p.write_text(text.replace(old, new, 1).replace("Path(__file__).resolve().parents[2]", "Path(%r)" % str(C.ROOT)), encoding="utf-8")
        spec = importlib.util.spec_from_file_location("contract_mut", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def killed(self, pair, probe):
        mod = self.mutant(pair)
        self.assertFalse(probe(mod), "mutant survived (correct behaviour still holds): %r" % pair[1][:50])

    @staticmethod
    def raises(fn, code=None):
        try:
            fn()
        except CE as e:
            return code is None or str(e) == code
        except Exception:  # noqa: BLE001
            return False
        return False

    def test_mutants(self):
        cases = [
            (("if type(iid) is not int or iid < 1:", "if False:"), lambda m: self.raises(lambda: m.validate_item("CustomersV1", customer(Id="1")), "ITEM_ID")),
            (("if f[\"required\"]:\n                raise ContractError(\"REQUIRED_MISSING\")", "if False:\n                raise ContractError(\"REQUIRED_MISSING\")"),
             lambda m: self.raises(lambda: m.validate_item("CustomersV1", customer(CustomerId=None)), "REQUIRED_MISSING")),
            (("if code is not None and code != key:", "if False:"),
             lambda m: self.raises(lambda: m.validate_item("Properties", prop(CustomerCode="C9999")), "LOOKUP_INCONSISTENT")),
            (("if not is_key(f[\"lookupList\"], key):", "if False:"),
             lambda m: self.raises(lambda: m.validate_item("Properties", prop(Customer={"Id": 7, "CustomerId": "bad"})), "LOOKUP_KEY")),
            (("if strict_choices and v not in f[\"choices\"]:", "if False:"),
             lambda m: self.raises(lambda: m.validate_item("CustomersV1", customer(CustomerType="不明")), "CHOICE_UNKNOWN")),
            (("return type(v) in (int, float) and v == v and v not in (float(\"inf\"), float(\"-inf\"))", "return type(v) in (int, float, bool, str)"),
             lambda m: self.raises(lambda: m.validate_item("Properties", prop(BuiltYear="2011")), "FIELD_TYPE")),
            (("if not is_key(name, dto[key_field(name)]):", "if False:"),
             lambda m: self.raises(lambda: m.validate_item("WorkHistory", work(WorkId="B00001")), "KEY_FORMAT")),
            (("value.replace(\"'\", \"''\")", "value"),
             lambda m: m.odata_quote("a'b") != "'a'b'"),
            (("if any(ord(c) < 32 or ord(c) == 127 for c in value):", "if False:"),
             lambda m: self.raises(lambda: m.odata_quote("a\nb"), "QUERY_VALUE")),
            (("    if f is None or not f[\"indexed\"]:", "    if False:"),
             lambda m: self.raises(lambda: m._indexed("CustomersV1", "Nope"), "NOT_INDEXED")),
            (("_indexed(name, \"CustomerCode\")", "pass"),
             lambda m: self._unindexed_survives(m)),
            (("parts.scheme or parts.netloc or parts.path not in want", "False"),
             lambda m: self.raises(lambda: m.validate_next_link("CustomersV1", "https://evil.example/x"), "NEXT_LINK")),
            (("or \"..\" in link", "or False"),
             lambda m: self.raises(lambda: m.validate_next_link("CustomersV1", "/_api/web/lists/getbyurl('Lists/CustomersV1')/items/../../x"), "NEXT_LINK")),
        ]
        for pair, probe in cases:
            with self.subTest(mutant=pair[1][:40]):
                self.assertTrue(probe(C), "probe must hold on the real module")
                self.killed(pair, probe)

    def _unindexed_survives(self, m):
        saved = m.SCHEMA["Properties"]["fields"]["CustomerCode"]["indexed"]
        m.SCHEMA["Properties"]["fields"]["CustomerCode"]["indexed"] = False
        try:
            return self.raises(lambda: m.properties_by_customer("C1001"), "NOT_INDEXED")
        finally:
            m.SCHEMA["Properties"]["fields"]["CustomerCode"]["indexed"] = saved

    def test_mutant_duplicate_keys_and_top(self):
        self.killed(("        if k in seen:\n            raise ContractError(\"KEY_DUPLICATE\")\n", "        pass\n"),
                    lambda m: self.raises(lambda: m.parse_page("CustomersV1", {"value": [customer(1), customer(1)]}), "KEY_DUPLICATE"))
        self.killed(("or len(rows) > top:", "or False:"),
                    lambda m: self.raises(lambda: m.parse_page("CustomersV1", {"value": [customer(1), customer(2)]}, top=1), "PAGE_SHAPE"))
        self.killed(("top < 1 or top > MAX_TOP", "top < 1"), lambda m: self.raises(lambda: m.customers_page(101), "QUERY_TOP"))

    def test_mutant_filter_encoding_and_lookup_expand(self):
        self.killed(("quote(flt, safe=\"(),'\")", "flt"),
                    lambda m: "&" not in m.customer_search_prefix("a&b").split("$filter=")[1].split("&$orderby")[0])
        self.killed(("sel += [\"%s/Id\" % f[\"internalName\"], \"%s/%s\" % (f[\"internalName\"], f[\"lookupField\"])]", "sel += [f[\"internalName\"]]"),
                    lambda m: "Customer/Id" in unquote(m.properties_by_customer("C1001")))
        self.killed(("\"CustomerCode eq %s\" % odata_quote(customer_id)", "\"Customer eq %s\" % odata_quote(customer_id)"),
                    lambda m: "CustomerCode eq" in unquote(m.properties_by_customer("C1001")))


class OpportunitiesContractTests(unittest.TestCase):
    """Opportunities (商談): independent list keyed by OpportunityId; CustomerCode + Lookups; SF-aligned choices & Outcome/LostReason."""

    PHASES = ["1.資料請求/問い合わせ", "2.初回接客", "3.資金計画", "4.土地提案/決定",
              "5.プラン申込/概算見積り", "6.プラン修正/本見積り", "7.契約"]
    OUTCOMES = ["進行中", "成約", "失注", "契約解除"]
    LOST_REASONS = ["融資不可", "競合", "家族の反対", "計画中止", "連絡不通", "その他"]
    YOMI_RANKS = ["Close", "A", "B", "C"]
    DESIRED_TIMINGS = ["すぐにでも", "半年以内", "1年以内", "2,3年以内", "未定"]
    WORK_CATEGORIES = ["新築工事", "リフォーム工事(100万円以上)", "小口工事(100万円未満)", "増改築工事", "大規模リノベーション"]
    LEAD_SOURCES = ["WEB検索", "LINE", "Instagram", "YouTube", "知人の紹介", "業者からの紹介",
                    "イエタッグ", "折込チラシ", "建築現場を見て", "その他"]

    def _opp(self, **over):
        d = {
            "Id": 1,
            "Title": "【新築工事】株式会社テスト(架空) / 2.初回接客",
            "OpportunityId": "OPP-0001",
            "CustomerId": {"Id": 1, "CustomerId": "C1001"},
            "CustomerCode": "C1001",
            "Phase": "2.初回接客",
            "Outcome": "進行中",
            "LostReason": None,
            "WorkCategory": "新築工事",
            "SalesOwner": "小川美咲",
            "YomiRank": "B",
            "Probability": 20,
            "ExpectedCloseOn": "2027-03-31T00:00:00Z",
            "DesiredTiming": "1年以内",
            "DecisionMaker": "夫婦",
            "LeadSource": "WEB検索",
            "EstimatedAmount": 30000000,
            "NextActionNote": "次回打合せ日程調整(架空)",
            "WorkId": None,
        }
        d.update(over)
        return d

    def test_contract_exposes_opportunities(self):
        o = C.build_contract()["lists"]["Opportunities"]
        self.assertEqual(("Lists/Opportunities", "OpportunityId", "^OPP-[0-9]{4,}$"), (o["urlName"], o["keyField"], o["keyPattern"]))
        self.assertIn("CustomerId/Id,CustomerId/CustomerId", o["select"])
        self.assertIn("CustomerCode", o["select"].split(","))
        self.assertIn("Outcome", o["select"].split(","))
        self.assertIn("LostReason", o["select"].split(","))
        self.assertIn("LeadSource", o["select"].split(","))
        self.assertIn("WorkId/Id,WorkId/WorkId", o["select"])
        self.assertIn("WorkCreationLock", o["select"].split(","))
        self.assertIn("LockToken", o["select"].split(","))
        self.assertIn("PaymentsCreationLock", o["select"].split(","))
        self.assertIn("PaymentsLockToken", o["select"].split(","))
        self.assertEqual("CustomerId,WorkId,Property,SalesOwnerPerson", o["expand"])
        self.assertTrue(C.is_key("Opportunities", "OPP-0001"))
        self.assertFalse(C.is_key("Opportunities", "C1001"))
        by_name = {f["name"]: f for f in o["fields"]}
        self.assertEqual(("Text", False, False, False),
                         (by_name["WorkCreationLock"]["type"], by_name["WorkCreationLock"]["required"],
                          by_name["WorkCreationLock"]["indexed"], by_name["WorkCreationLock"]["unique"]))
        self.assertEqual(("Number", False, False, False, 0),
                         (by_name["LockToken"]["type"], by_name["LockToken"]["required"],
                          by_name["LockToken"]["indexed"], by_name["LockToken"]["unique"], by_name["LockToken"]["min"]))
        self.assertEqual(("Text", False, False, False),
                         (by_name["PaymentsCreationLock"]["type"], by_name["PaymentsCreationLock"]["required"],
                          by_name["PaymentsCreationLock"]["indexed"], by_name["PaymentsCreationLock"]["unique"]))
        self.assertEqual(("Number", False, False, False, 0),
                         (by_name["PaymentsLockToken"]["type"], by_name["PaymentsLockToken"]["required"],
                          by_name["PaymentsLockToken"]["indexed"], by_name["PaymentsLockToken"]["unique"],
                          by_name["PaymentsLockToken"]["min"]))
        self.assertEqual("Choice", by_name["DecisionMaker"]["type"])
        self.assertEqual(["本人", "妻", "夫", "夫婦", "親族", "法人代表", "その他"], by_name["DecisionMaker"]["choices"])
        self.assertEqual(self.PHASES, by_name["Phase"]["choices"])
        self.assertEqual(self.OUTCOMES, by_name["Outcome"]["choices"])
        self.assertEqual(self.LOST_REASONS, by_name["LostReason"]["choices"])
        self.assertEqual(self.YOMI_RANKS, by_name["YomiRank"]["choices"])
        self.assertEqual(self.DESIRED_TIMINGS, by_name["DesiredTiming"]["choices"])
        self.assertEqual(self.WORK_CATEGORIES, by_name["WorkCategory"]["choices"])
        self.assertEqual(self.LEAD_SOURCES, by_name["LeadSource"]["choices"])
        self.assertTrue(by_name["CustomerCode"]["required"] and by_name["CustomerCode"]["indexed"])
        self.assertLessEqual(sum(1 for f in o["fields"] if f["indexed"]), 20)

    def test_phase_outcome_sf_choices_and_validation_are_enforced(self):
        dto = C.validate_item("Opportunities", self._opp())
        self.assertEqual(("2.初回接客", "進行中", "C1001", "夫婦"),
                         (dto["Phase"], dto["Outcome"], dto["CustomerCode"], dto["DecisionMaker"]))
        for p in self.PHASES:
            C.validate_item("Opportunities", self._opp(Phase=p))
        for o in self.OUTCOMES:
            C.validate_item("Opportunities", self._opp(Outcome=o))
        for lr in self.LOST_REASONS:
            C.validate_item("Opportunities", self._opp(Outcome="失注", LostReason=lr))
        for yr in self.YOMI_RANKS:
            C.validate_item("Opportunities", self._opp(YomiRank=yr))
        for dt in self.DESIRED_TIMINGS:
            C.validate_item("Opportunities", self._opp(DesiredTiming=dt))
        for wc in self.WORK_CATEGORIES:
            C.validate_item("Opportunities", self._opp(WorkCategory=wc))
        for ls in self.LEAD_SOURCES:
            C.validate_item("Opportunities", self._opp(LeadSource=ls))
        C.validate_item("Opportunities", self._opp(DecisionMaker="その他"))
        C.validate_item("Opportunities", self._opp(WorkCreationLock="F1:OPP2WORK-20261202090000|2026-12-02T09:10:00+09:00", LockToken=1))
        C.validate_item("Opportunities", self._opp(WorkCreationLock="", LockToken=0))
        for bad, code in (
            ({"Phase": "クローズ済み"}, "CHOICE_UNKNOWN"),
            ({"Phase": "契約"}, "CHOICE_UNKNOWN"),
            ({"Outcome": None}, "REQUIRED_MISSING"),
            ({"Outcome": "保留"}, "CHOICE_UNKNOWN"),
            ({"LostReason": "価格"}, "CHOICE_UNKNOWN"),
            ({"YomiRank": "D"}, "CHOICE_UNKNOWN"),
            ({"YomiRank": "未設定"}, "CHOICE_UNKNOWN"),
            ({"DesiredTiming": "2年以内"}, "CHOICE_UNKNOWN"),
            ({"WorkCategory": "その他"}, "CHOICE_UNKNOWN"),
            ({"LeadSource": "不明媒体"}, "CHOICE_UNKNOWN"),
            ({"DecisionMaker": "夫婦共同決定"}, "CHOICE_UNKNOWN"),
            ({"DecisionMaker": 123}, "FIELD_TYPE"),
            ({"CustomerCode": None}, "REQUIRED_MISSING"),
            ({"CustomerCode": "C9999"}, "LOOKUP_INCONSISTENT"),
            ({"Probability": 101}, "FIELD_RANGE"),
            ({"Probability": -1}, "FIELD_RANGE"),
            ({"WorkCreationLock": 123}, "FIELD_TYPE"),
            ({"LockToken": -1}, "FIELD_RANGE"),
            ({"LockToken": "1"}, "FIELD_TYPE"),
            ({"LockToken": True}, "FIELD_TYPE"),
        ):
            with self.subTest(bad=bad), self.assertRaises(CE) as cm:
                C.validate_item("Opportunities", self._opp(**bad))
            self.assertEqual(code, str(cm.exception))

    def test_opportunities_by_customer_query_uses_indexed_customer_code(self):
        q = unquote(C.opportunities_by_customer("C1001", top=10))
        self.assertIn("$filter=CustomerCode eq 'C1001'", q)
        self.assertIn("$orderby=ExpectedCloseOn,Id", q)
        self.assertIn("$expand=CustomerId,WorkId,Property", q)
        self.assertNotIn("$filter=CustomerId ", q)


class WorkHistoryViewUnificationTests(unittest.TestCase):
    """Item #50/#53: WorkId はシステムキーとして非破壊維持し、ビュー表示IDを PropertyCode へ1本化。"""

    def setUp(self):
        self.doc = json.loads(C.SCHEMA_PATH.read_text(encoding="utf-8-sig"))
        self.wh = next(l for l in self.doc["lists"] if l["internalName"] == "WorkHistory")

    def test_workid_field_kept_required_indexed_unique(self):
        wid = next(f for f in self.wh["fields"] if f["internalName"] == "WorkId")
        self.assertTrue(wid["required"])
        self.assertTrue(wid["indexed"])
        self.assertTrue(wid["unique"])

    def test_property_columns_remain_optional_for_legacy_rows(self):
        fields = {f["internalName"]: f for f in self.wh["fields"]}
        self.assertFalse(fields["Property"]["required"])
        self.assertFalse(fields["PropertyCode"]["required"])
        self.assertEqual(("Properties", "PropertyId"),
                         (fields["Property"]["lookupList"], fields["Property"]["lookupField"]))

    def test_workhistory_views_hide_workid_and_lead_with_property_code(self):
        by_name = {v["name"]: v for v in self.wh["views"]}
        self.assertEqual({"顧客別工事履歴", "進行中の工事", "引渡し年度別"}, set(by_name))
        for name, view in by_name.items():
            fields = view["fields"]
            self.assertNotIn("WorkId", fields, name)
            self.assertIn("Property", fields, name)
        for name in ("顧客別工事履歴", "進行中の工事"):
            self.assertEqual("PropertyCode", by_name[name]["fields"][0], name)
        self.assertEqual(
            ["Title", "CustomerCode", "Customer", "Property", "PropertyCode", "WorkType", "Amount", "CompletedOn", "CompletionFiscalYear", "WorkStatus"],
            by_name["引渡し年度別"]["fields"],
        )


class AfterServiceContractTests(unittest.TestCase):
    """Item #63: AfterService (アフター管理) — 17 fields, 8 indexed (<=20), 2 nav Lookups (<=12), AS-NNNN key."""

    STATUSES = ["未対応", "調査中", "手配中", "対応中", "完了", "クローズ"]
    CATEGORIES = ["定期点検", "不具合・修繕", "クレーム", "保証請求", "設備トラブル", "その他"]
    PRIORITIES = ["高", "中", "低"]
    WARRANTY_TYPES = ["火災", "10年設備", "20年長期", "シロアリ", "対象外"]
    BILLABLE = ["無償", "有償発展"]

    def _item(self, **over):
        d = {
            "Id": 1,
            "Title": "【定期点検】B0001 引渡後定期点検(架空)",
            "AfterServiceId": "AS-0001",
            "CustomerCode": "C1001",
            "PropertyCode": "B0001",
            "RelatedWorkCode": None,
            "Customer": {"Id": 7, "CustomerId": "C1001"},
            "Property": {"Id": 3, "PropertyId": "B0001"},
            "Status": "未対応",
            "Category": "定期点検",
            "Priority": "中",
            "AssignedTo": "小川美咲",
            "ReceivedOn": "2026-11-20T00:00:00Z",
            "ScheduledOn": "2026-12-10T00:00:00Z",
            "CompletedOn": None,
            "WarrantyType": "20年長期",
            "IsBillable": "無償",
            "Summary": "引渡後定期点検の日程調整(架空)",
            "ResolutionNote": None,
        }
        d.update(over)
        return d

    def test_contract_exposes_after_service(self):
        a = C.build_contract()["lists"]["AfterService"]
        self.assertEqual(("Lists/AfterService", "AfterServiceId", "^AS-[0-9]{4,}$"),
                         (a["urlName"], a["keyField"], a["keyPattern"]))
        self.assertIn("Customer/Id,Customer/CustomerId", a["select"])
        self.assertIn("Property/Id,Property/PropertyId", a["select"])
        self.assertEqual("Customer,Property,RelatedWork,AssignedToPerson", a["expand"])
        self.assertTrue(C.is_key("AfterService", "AS-0001"))
        self.assertFalse(C.is_key("AfterService", "C1001"))
        self.assertFalse(C.is_key("AfterService", "AS-123"))
        self.assertEqual(22, len(a["fields"]))
        self.assertEqual(13, sum(1 for f in a["fields"] if f["indexed"]))
        self.assertEqual(3, sum(1 for f in a["fields"] if f["type"] == "Lookup"))
        by = {f["name"]: f for f in a["fields"]}
        self.assertEqual(self.STATUSES, by["Status"]["choices"])
        self.assertEqual(self.CATEGORIES, by["Category"]["choices"])
        self.assertEqual(self.PRIORITIES, by["Priority"]["choices"])
        self.assertEqual(self.WARRANTY_TYPES, by["WarrantyType"]["choices"])
        self.assertEqual(self.BILLABLE, by["IsBillable"]["choices"])
        self.assertTrue(by["AfterServiceId"]["required"] and by["AfterServiceId"]["indexed"] and by["AfterServiceId"]["unique"])
        self.assertTrue(by["CustomerCode"]["required"] and by["CustomerCode"]["indexed"])
        self.assertTrue(by["PropertyCode"]["required"] and by["PropertyCode"]["indexed"])
        self.assertTrue(not by["RelatedWorkCode"]["required"] and by["RelatedWorkCode"]["indexed"])
        self.assertFalse(by["Customer"]["required"] or by["Customer"]["indexed"])
        self.assertFalse(by["Property"]["required"] or by["Property"]["indexed"])
        # HandoverRequestKey: optional unique key (blank/omitted/null/"" must stay writable; SPO verified 2027-01-02)
        hk = by["HandoverRequestKey"]
        self.assertEqual(("Text", False, True, True, 255), (hk["type"], hk["required"], hk["indexed"], hk["unique"], hk["maxLength"]))
        self.assertEqual(([], None, None), (hk["choices"], hk["lookupList"], hk["lookupField"]))
        self.assertIn("HandoverRequestKey", C.select_expand("AfterService")[0].split(","))

    def test_handover_request_key_blank_compatible_and_bounded(self):
        for v in (None, ""):
            C.validate_item("AfterService", self._item(HandoverRequestKey=v))   # null / empty string stay valid
        legacy = self._item(); legacy.pop("HandoverRequestKey", None)
        C.validate_item("AfterService", legacy)                                  # omitted (legacy rows / existing writers)
        self.assertEqual("HRK-1", C.validate_item("AfterService", self._item(HandoverRequestKey="HRK-1"))["HandoverRequestKey"])
        with self.assertRaises(C.ContractError):
            C.validate_item("AfterService", self._item(HandoverRequestKey="x" * 256))

    def test_validation_and_lying_fixtures(self):
        dto = C.validate_item("AfterService", self._item())
        self.assertEqual(("AS-0001", "C1001", "B0001", {"id": 7, "key": "C1001"}, {"id": 3, "key": "B0001"}),
                         (dto["AfterServiceId"], dto["CustomerCode"], dto["PropertyCode"], dto["Customer"], dto["Property"]))
        # Optional nav Lookups may be omitted/None when text code keys are present
        no_lookup = C.validate_item("AfterService", self._item(Customer=None, Property=None))
        self.assertIsNone(no_lookup["Customer"])
        self.assertIsNone(no_lookup["Property"])
        for v in self.STATUSES:
            C.validate_item("AfterService", self._item(Status=v))
        for v in self.CATEGORIES:
            C.validate_item("AfterService", self._item(Category=v))
        for v in self.PRIORITIES:
            C.validate_item("AfterService", self._item(Priority=v))
        for v in self.WARRANTY_TYPES:
            C.validate_item("AfterService", self._item(WarrantyType=v))
        for v in self.BILLABLE:
            C.validate_item("AfterService", self._item(IsBillable=v))
        for bad, code in (
            ({"AfterServiceId": None}, "REQUIRED_MISSING"),
            ({"AfterServiceId": "W00001"}, "KEY_FORMAT"),
            ({"CustomerCode": None}, "REQUIRED_MISSING"),
            ({"CustomerCode": "C9999"}, "LOOKUP_INCONSISTENT"),
            ({"PropertyCode": None}, "REQUIRED_MISSING"),
            ({"PropertyCode": "B9999"}, "LOOKUP_INCONSISTENT"),
            ({"Customer": 7}, "LOOKUP_SHAPE"),
            ({"Customer": {"Id": 7, "CustomerId": "bad"}}, "LOOKUP_KEY"),
            ({"Property": 3}, "LOOKUP_SHAPE"),
            ({"Property": {"Id": 3, "PropertyId": "C1001"}}, "LOOKUP_KEY"),
            ({"RelatedWork": {"Id": 5, "WorkId": "W0001"}, "RelatedWorkCode": "W0002"}, "LOOKUP_INCONSISTENT"),
            ({"Status": None}, "REQUIRED_MISSING"),
            ({"Status": "保留"}, "CHOICE_UNKNOWN"),
            ({"Category": None}, "REQUIRED_MISSING"),
            ({"Category": "新築"}, "CHOICE_UNKNOWN"),
            ({"Priority": "緊急"}, "CHOICE_UNKNOWN"),
            ({"ReceivedOn": None}, "REQUIRED_MISSING"),
            ({"ReceivedOn": "yesterday"}, "FIELD_TYPE"),
            ({"WarrantyType": "30年"}, "CHOICE_UNKNOWN"),
            ({"IsBillable": None}, "REQUIRED_MISSING"),
            ({"IsBillable": "有償"}, "CHOICE_UNKNOWN"),
            ({"Summary": None}, "REQUIRED_MISSING"),
            ({"Summary": 123}, "FIELD_TYPE"),
            ({"ResolutionNote": "x" * (C.MAX_NOTE + 1)}, "FIELD_TYPE"),
        ):
            with self.subTest(bad=bad), self.assertRaises(CE) as cm:
                C.validate_item("AfterService", self._item(**bad))
            self.assertEqual(code, str(cm.exception))

    def test_queries_use_indexed_code_columns_only(self):
        qc = unquote(C.after_service_by_customer("C1001", top=10))
        self.assertIn("$filter=CustomerCode eq 'C1001'", qc)
        self.assertIn("$orderby=ReceivedOn desc,Id", qc)
        self.assertIn("$expand=Customer,Property", qc)
        self.assertNotIn("$filter=Customer ", qc)
        qp = unquote(C.after_service_by_property("B0001", top=10))
        self.assertIn("$filter=PropertyCode eq 'B0001'", qp)
        self.assertIn("$orderby=ReceivedOn desc,Id", qp)
        self.assertIn("$expand=Customer,Property", qp)
        self.assertNotIn("$filter=Property ", qp)


class VendorAssignmentContractTests(unittest.TestCase):
    def test_assignment_lookup_and_code_pairs_must_match(self):
        item = {
            "Id": 1, "Title": "架空の協力会社割当", "AssignmentId": "SA-0001",
            "Property": {"Id": 3, "PropertyId": "B0001"}, "PropertyCode": "B0001",
            "Work": {"Id": 5, "WorkId": "W0001"}, "WorkCode": "W0001",
            "TradeCategory": "大工", "Vendor": {"Id": 8, "VendorId": "V0001"}, "VendorCode": "V0001",
            "AssignedToPerson": None, "AssignedOn": None, "ReleasedOn": None, "Notes": None,
        }
        C.validate_item("SubcontractAssignments", item)
        for changes in (
            {"WorkCode": "W0002"},
            {"VendorCode": "V0002"},
        ):
            bad = dict(item, **changes)
            with self.subTest(changes=changes), self.assertRaises(CE) as cm:
                C.validate_item("SubcontractAssignments", bad)
            self.assertEqual("LOOKUP_INCONSISTENT", str(cm.exception))

    def test_vendor_master_and_assignment_keys_and_parent_lookups(self):
        contract = C.build_contract()["lists"]
        vendor = contract["Vendors"]
        assignment = contract["SubcontractAssignments"]
        self.assertEqual(("VendorId", "^V[0-9]{4,}$"), (vendor["keyField"], vendor["keyPattern"]))
        self.assertEqual(("AssignmentId", "^SA-[0-9]{4,}$"), (assignment["keyField"], assignment["keyPattern"]))
        fields = {f["name"]: f for f in assignment["fields"]}
        self.assertEqual(("Properties", "PropertyId", True), (fields["Property"]["lookupList"], fields["Property"]["lookupField"], fields["Property"]["required"]))
        self.assertEqual(("WorkHistory", "WorkId"), (fields["Work"]["lookupList"], fields["Work"]["lookupField"]))
        self.assertEqual(("Vendors", "VendorId", True), (fields["Vendor"]["lookupList"], fields["Vendor"]["lookupField"], fields["Vendor"]["required"]))
        self.assertTrue(fields["PropertyCode"]["required"] and fields["VendorCode"]["required"])
        self.assertTrue(C.is_key("Vendors", "V0001"))
        self.assertTrue(C.is_key("SubcontractAssignments", "SA-0001"))

    def test_master_name_and_person_columns_are_in_contract(self):
        lists = C.build_contract()["lists"]
        vendors = {f["name"]: f for f in lists["Vendors"]["fields"]}
        self.assertTrue(vendors["VendorNameNormalized"]["required"] and vendors["VendorNameNormalized"]["indexed"])
        self.assertEqual(("Text", False, False),
                         (vendors["MobilePhone"]["type"], vendors["MobilePhone"]["required"], vendors["MobilePhone"]["indexed"]))
        self.assertEqual(["法人", "個人事業主", "未確認"], vendors["VendorType"]["choices"])
        expected_trade_categories = [
            "解体", "地質調査", "仮設トイレ", "ゴミ", "基礎", "電気", "プレカット", "配管", "浄化槽", "大工",
            "仮設足場", "レッカー", "屋根", "板金", "サッシ", "トップライト", "シャッター", "窓枠", "住設機器", "FRP",
            "断熱", "換気", "建材", "既製品建具", "外壁", "コーキング", "塗装", "クロス", "左官・タイル", "造付建具",
            "照明器具", "畳", "クリーニング", "外構", "造園", "カーポート", "太陽光", "造成", "その他",
        ]
        self.assertEqual(expected_trade_categories, vendors["VendorTradeCategory"]["choices"])
        assignments = {f["name"]: f for f in lists["SubcontractAssignments"]["fields"]}
        self.assertEqual(assignments["TradeSubcategory"]["choices"], vendors["VendorTradeCategory"]["choices"])
        self.assertEqual(39, len(vendors["VendorTradeCategory"]["choices"]))
        self.assertEqual(("Choice", False, True),
                         (vendors["VendorTradeCategory"]["type"], vendors["VendorTradeCategory"]["required"], vendors["VendorTradeCategory"]["indexed"]))
        for list_name, field in (("WorkHistory", "AssignedToPerson"), ("Opportunities", "SalesOwnerPerson"), ("AfterService", "AssignedToPerson")):
            self.assertEqual("User", next(f["type"] for f in lists[list_name]["fields"] if f["name"] == field))
        with self.assertRaises(CE) as cm:
            C.after_service_by_property("C1001")
        self.assertEqual("QUERY_VALUE", str(cm.exception))
        with self.assertRaises(CE) as cm:
            C._build("AfterService", "", "Priority,Id", 10)
        self.assertEqual("NOT_INDEXED", str(cm.exception))

    def test_views_caml_groupby_orderby_and_no_neq(self):
        views = {v["name"]: v for v in C.SCHEMA["AfterService"]["views"]}
        self.assertEqual(["定期点検予定", "未完了アフター", "物件別アフター履歴"], list(views))
        for name, view in views.items():
            self.assertNotIn("<Neq", view["query"], name)
        self.assertEqual(
            '<GroupBy Collapse="TRUE"><FieldRef Name="PropertyCode"/></GroupBy>'
            '<OrderBy><FieldRef Name="ReceivedOn" Ascending="FALSE"/></OrderBy>',
            views["物件別アフター履歴"]["query"],
        )

    def test_afterservice_views_and_id_detail_links(self):
        root = C.ROOT / "provisioning" / "views"
        generated = json.loads((root / "views.json").read_text(encoding="utf-8"))
        after = next(entry for entry in generated["lists"] if entry["list"] == "AfterService")
        by_name = {view["name"]: view for view in after["views"]}
        self.assertEqual(
            ["定期点検予定", "未完了アフター", "物件別アフター履歴", "対応状況別ボード", "点検予定ボード", "未実施点検"],
            list(by_name),
        )
        for name in ("定期点検予定", "未完了アフター", "物件別アフター履歴"):
            self.assertIn("AfterServiceId", by_name[name]["fields"])
            self.assertEqual(C.SCHEMA["AfterService"]["views"][
                [v["name"] for v in C.SCHEMA["AfterService"]["views"]].index(name)
            ]["query"], by_name[name]["caml"])
        board = by_name["対応状況別ボード"]
        self.assertEqual("board", board["viewType"])
        self.assertEqual("Status", board["groupBy"])
        self.assertIn("AfterServiceId", board["fields"])
        self.assertEqual(
            {"未対応", "調査中", "手配中", "対応中", "完了", "クローズ"},
            set(C.SCHEMA["AfterService"]["fields"]["Status"]["choices"]),
        )
        column = json.loads((root / "column_formatting" / "AfterService.AfterServiceId.column.json").read_text(encoding="utf-8"))
        href = column["attributes"]["href"]
        self.assertEqual("@currentField", column["txtContent"])
        self.assertIn("/Lists/AfterService/DispForm.aspx?ID=", href)
        self.assertIn("[$ID]", href)
        board_doc = json.loads((root / "view_formatting" / "AfterService.StatusBoard.board.json").read_text(encoding="utf-8"))
        nodes = [board_doc["formatter"]]
        found_nodes = []
        while nodes:
            node = nodes.pop()
            found_nodes.append(node)
            nodes.extend(node.get("children", []))
        id_link = next(node for node in found_nodes if node.get("txtContent") == "[$AfterServiceId]")
        self.assertIn("/Lists/AfterService/DispForm.aspx?ID=", id_link["attributes"]["href"])
        self.assertIn("[$ID]", id_link["attributes"]["href"])


class PaymentsContractTests(unittest.TestCase):
    """Payments (入金管理): 20 fields, 12 indexed (<=20), 3 nav Lookups (<=12), PAY-NNNN key."""

    def _item(self, **over):
        d = {"Id": 1, "Title": "契約金 W00001 新築工事(架空)", "PaymentId": "PAY-0001",
             "WorkId": {"Id": 3, "WorkId": "W00001"}, "CustomerId": {"Id": 7, "CustomerId": "C1001"},
             "WorkCode": "W00001", "CustomerCode": "C1001", "PaymentType": "契約金", "PaymentStatus": "入金済",
             "InvoiceDate": "2026-05-15T00:00:00Z", "DueDate": "2026-05-31T00:00:00Z", "ReceivedDate": "2026-05-29T00:00:00Z",
             "Amount": 8418000, "ReceivedAmount": 8418000, "PaymentMethod": "銀行振込", "BankAccount": None, "Memo": None, "RunId": None,
             "Opportunity": {"Id": 9, "OpportunityId": "OPP-0001"}, "OpportunityCode": "OPP-0001", "Source": "Opportunity自動", "GenerationId": None}
        d.update(over)
        return d

    def test_contract_exposes_payments(self):
        a = C.build_contract()["lists"]["Payments"]
        self.assertEqual(("Lists/Payments", "PaymentId", "^PAY-[0-9]{4,}$"), (a["urlName"], a["keyField"], a["keyPattern"]))
        self.assertIn("WorkId/Id,WorkId/WorkId", a["select"])
        self.assertIn("CustomerId/Id,CustomerId/CustomerId", a["select"])
        self.assertIn("Opportunity/Id,Opportunity/OpportunityId", a["select"])
        self.assertEqual("WorkId,CustomerId,Opportunity", a["expand"])
        by = {f["name"]: f for f in a["fields"]}
        self.assertEqual(20, len(by))
        self.assertEqual(12, sum(1 for f in by.values() if f["indexed"]))
        self.assertEqual(("Text", False, True), (by["GenerationId"]["type"], by["GenerationId"]["required"], by["GenerationId"]["indexed"]))
        self.assertTrue(by["PaymentId"]["required"] and by["PaymentId"]["indexed"] and by["PaymentId"]["unique"])
        self.assertEqual(("WorkHistory", "WorkId"), (by["WorkId"]["lookupList"], by["WorkId"]["lookupField"]))
        self.assertEqual(("CustomersV1", "CustomerId"), (by["CustomerId"]["lookupList"], by["CustomerId"]["lookupField"]))
        self.assertEqual(("Opportunities", "OpportunityId"), (by["Opportunity"]["lookupList"], by["Opportunity"]["lookupField"]))
        self.assertFalse(by["Amount"]["required"])
        self.assertEqual(["Opportunity自動", "手動", "過去取込"], by["Source"]["choices"])
        self.assertEqual(["契約金", "中間金", "最終金", "追加工事費", "小口", "その他"], by["PaymentType"]["choices"])
        self.assertEqual(["請求前", "請求中", "入金済", "一部入金", "未入金", "取消"], by["PaymentStatus"]["choices"])
        self.assertEqual(["銀行振込", "現金", "手形", "その他"], by["PaymentMethod"]["choices"])

    def test_key_and_validate_item(self):
        self.assertTrue(C.is_key("Payments", "PAY-0001"))
        self.assertFalse(C.is_key("Payments", "W00001"))
        self.assertFalse(C.is_key("Payments", "PAY-1"))
        dto = C.validate_item("Payments", self._item())
        self.assertEqual(("PAY-0001", {"id": 3, "key": "W00001"}, {"id": 7, "key": "C1001"}),
                         (dto["PaymentId"], dto["WorkId"], dto["CustomerId"]))
        for bad, code in (({"PaymentId": None}, "REQUIRED_MISSING"), ({"PaymentId": "W00001"}, "KEY_FORMAT"),
                          ({"PaymentStatus": "支払済"}, "CHOICE_UNKNOWN"),
                          ({"PaymentType": "頭金"}, "CHOICE_UNKNOWN"), ({"PaymentMethod": "小切手"}, "CHOICE_UNKNOWN")):
            with self.assertRaises(C.ContractError) as ctx:
                C.validate_item("Payments", self._item(**bad))
            self.assertEqual(code, str(ctx.exception), bad)

    def test_empty_amount_is_valid_for_a_scheduled_row(self):
        dto = C.validate_item("Payments", self._item(Amount=None, ReceivedAmount=None, PaymentStatus="請求前"))
        self.assertIsNone(dto["Amount"])


class MonthlyPaymentsSnapshotContractTests(unittest.TestCase):
    def test_period_guid_key(self):
        self.assertTrue(C.is_key("MonthlyPaymentsSnapshot", "202612-123e4567-e89b-12d3-a456-426614174000"))
        self.assertFalse(C.is_key("MonthlyPaymentsSnapshot", "2026-12-123e4567-e89b-12d3-a456-426614174000"))
        self.assertFalse(C.is_key("MonthlyPaymentsSnapshot", "202612-not-a-guid"))

    def test_detail_guid_key(self):
        self.assertTrue(C.is_key("MonthlyPaymentsSnapshotLine", "123e4567-e89b-12d3-a456-426614174000"))
        self.assertFalse(C.is_key("MonthlyPaymentsSnapshotLine", "not-a-guid"))


class SalesforceTraceabilityContractTests(unittest.TestCase):
    """HIGH schema tests: CustomersV1.SalesforceId/Email, CustomerImportLedger extension, PII/secret safety, dedup safety."""

    def test_customers_v1_salesforce_and_email_schema_preserves_customer_id(self):
        doc = json.loads(C.SCHEMA_PATH.read_text(encoding="utf-8-sig"))
        cust = next(l for l in doc["lists"] if l["internalName"] == "CustomersV1")
        by = {f["internalName"]: f for f in cust["fields"]}
        cid = by["CustomerId"]
        self.assertEqual(("Text", True, True, True), (cid["type"], cid["required"], cid["indexed"], cid["unique"]))
        self.assertEqual({"prefix": "C", "width": 4, "mode": "tenant-adapter-retry-required", "retryLimit": 3},
                         cid["autoNumber"])
        sf = by["SalesforceId"]
        self.assertEqual(("Text", False, True, False), (sf["type"], sf["required"], sf["indexed"], sf["unique"]))
        email = by["Email"]
        self.assertEqual(("Text", False, False, False), (email["type"], email["required"], email["indexed"], email["unique"]))
        self.assertLessEqual(sum(1 for f in cust["fields"] if f["indexed"]), 20)
        c = C.build_contract()["lists"]["CustomersV1"]
        self.assertIn("SalesforceId", c["select"].split(","))
        self.assertIn("Email", c["select"].split(","))

    def test_customer_import_ledger_extension_is_additive_and_backward_compatible(self):
        doc = json.loads(C.SCHEMA_PATH.read_text(encoding="utf-8-sig"))
        led = next(l for l in doc["lists"] if l["internalName"] == "CustomerImportLedger")
        names = [f["internalName"] for f in led["fields"]]
        self.assertEqual([
            "LedgerId", "SourceRowKey", "SourceRunId", "TargetCustomerId",
            "PlannedAction", "Action", "ExpectedPriorImportVersion",
            "ExpectedNextImportVersion", "TargetImportVersion", "ImportedAt",
        ], names[:10])
        by = {f["internalName"]: f for f in led["fields"]}
        self.assertTrue(by["TargetCustomerId"]["required"] and by["TargetCustomerId"]["indexed"])
        self.assertEqual(("Choice", False, True, ["Excel", "Salesforce", "Other"]),
                         (by["SourceSystem"]["type"], by["SourceSystem"]["required"],
                          by["SourceSystem"]["indexed"], by["SourceSystem"]["choices"]))
        self.assertEqual(("Text", False, False, 128),
                         (by["SourceDigest"]["type"], by["SourceDigest"]["required"],
                          by["SourceDigest"]["indexed"], by["SourceDigest"]["maxLength"]))
        for col in C.LEDGER_COUNT_FIELDS:
            self.assertEqual(("Number", False, False, 0),
                             (by[col]["type"], by[col]["required"], by[col]["indexed"], by[col]["min"]), col)
        self.assertEqual(("Choice", False, True, ["dry-run", "succeeded", "partial", "held", "failed"]),
                         (by["RunResult"]["type"], by["RunResult"]["required"],
                          by["RunResult"]["indexed"], by["RunResult"]["choices"]))
        self.assertEqual(("DateTime", False, True),
                         (by["RunExecutedAt"]["type"], by["RunExecutedAt"]["required"], by["RunExecutedAt"]["indexed"]))
        self.assertEqual(("Text", False, False, 255),
                         (by["ErrorSummary"]["type"], by["ErrorSummary"]["required"],
                          by["ErrorSummary"]["indexed"], by["ErrorSummary"]["maxLength"]))
        self.assertLessEqual(sum(1 for f in led["fields"] if f["indexed"]), 20)

        # Existing 44-row shape (no new columns populated) remains 100% valid.
        legacy_dto = C.validate_item("CustomerImportLedger", ledger())
        for col in ("SourceSystem", "SourceDigest", "RunResult", "RunExecutedAt", "ErrorSummary") + C.LEDGER_COUNT_FIELDS:
            self.assertIsNone(legacy_dto[col], col)

        # Extended Salesforce run-tracking row validates cleanly.
        sf_row = C.validate_item("CustomerImportLedger", ledger(
            row_key="SF:0015F00000AbCdE",
            run_id="SF-BACKFILL-20261228-01",
            SourceSystem="Salesforce",
            SourceDigest="sf-accounts:sha256:" + "a" * 64,
            TotalCount=10,
            CreatedCount=0,
            UpdatedCount=6,
            SkippedCount=2,
            DuplicateHeldCount=2,
            ErrorCount=0,
            RunResult="held",
            RunExecutedAt="2026-12-28T05:00:00Z",
            ErrorSummary="DUPLICATE_CANDIDATE_HELD=2",
        ))
        self.assertEqual(("Salesforce", "held", 10, 2, "DUPLICATE_CANDIDATE_HELD=2"),
                         (sf_row["SourceSystem"], sf_row["RunResult"], sf_row["TotalCount"],
                          sf_row["DuplicateHeldCount"], sf_row["ErrorSummary"]))

    def test_salesforce_id_format_case_sensitivity_and_duplicate_safety(self):
        upper = customer(1, SalesforceId="0015F00000AbCdE", Email="synthetic.a@example.test")
        lower = customer(2, SalesforceId="0015F00000abcde", Email="synthetic.b@example.test")
        blank = customer(3, SalesforceId=None, Email=None)
        dtos = [C.validate_item("CustomersV1", r) for r in (upper, lower, blank)]
        self.assertEqual("0015F00000AbCdE", dtos[0]["SalesforceId"])
        self.assertEqual("synthetic.a@example.test", dtos[0]["Email"])
        self.assertIsNone(dtos[2]["SalesforceId"])

        # SharePoint OData eq is case-insensitive; exact post-filter separates case variants.
        q = unquote(C.customer_by_salesforce_id("0015F00000AbCdE"))
        self.assertIn("$filter=SalesforceId eq '0015F00000AbCdE'", q)
        self.assertIn("$orderby=Id", q)
        self.assertEqual(["C1001"], [x["CustomerId"] for x in C.filter_exact_salesforce_id(dtos, "0015F00000AbCdE")])
        self.assertEqual(["C1002"], [x["CustomerId"] for x in C.filter_exact_salesforce_id(dtos, "0015F00000abcde")])

        # Uniqueness check distinguishes case variants, allows blanks, and blocks exact duplicates.
        C.validate_salesforce_id_uniqueness([dtos[0], dtos[1], dtos[2], customer(4, SalesforceId="")])
        dup = C.validate_item("CustomersV1", customer(5, SalesforceId="0015F00000AbCdE"))
        with self.assertRaises(CE) as cm:
            C.validate_salesforce_id_uniqueness([dtos[0], dup])
        self.assertEqual("SALESFORCE_ID_DUPLICATE", str(cm.exception))

        # Duplicate candidate held without changing CustomerId or auto-merging.
        held = C.validate_item("CustomersV1", customer(6, CustomerId="C1075", DedupState="重複候補",
                                                       MergedIntoId=None, SalesforceId=None))
        self.assertEqual(("C1075", "重複候補", None, None),
                         (held["CustomerId"], held["DedupState"], held["MergedIntoId"], held["SalesforceId"]))

        # Invalid Salesforce IDs (18-char, 14-char, symbols, non-ASCII) fail with fixed code.
        for bad in ("0015F00000AbCdE123", "0015F00000AbCd", "0015F00000AbC-E", "0015F00000AbC E", "００１５Ｆ０００００ＡｂＣｄＥ"):
            with self.subTest(bad=bad), self.assertRaises(CE) as cm:
                C.validate_item("CustomersV1", customer(1, SalesforceId=bad))
            self.assertEqual("SALESFORCE_ID_FORMAT", str(cm.exception))
            self.assertNotIn(bad, str(cm.exception))
            with self.assertRaises(CE) as qcm:
                C.customer_by_salesforce_id(bad)
            self.assertEqual("QUERY_VALUE", str(qcm.exception))
            self.assertNotIn(bad, str(qcm.exception))

    def test_pii_and_secrets_never_enter_ledger_or_leak_in_errors(self):
        pii_and_secrets = (
            "yamada.taro@example.test",
            "090-1234-5678",
            "930-0001",
            "山田太郎(架空)",
            "Bearer eyJhbGciOiJSUzI1NiJ9.synthetic",
            "client_secret=TOPSECRET12345",
            "C:\\Users\\admin\\customers.csv",
            "/tmp/sf_export_20261228.csv",
        )
        for bad in pii_and_secrets:
            with self.subTest(field="ErrorSummary", bad=bad):
                with self.assertRaises(CE) as cm:
                    C.validate_item("CustomerImportLedger", ledger(ErrorSummary=bad))
                self.assertEqual("LEDGER_ERROR_SUMMARY_FORMAT", str(cm.exception))
                self.assertNotIn(bad, str(cm.exception))
            with self.subTest(field="SourceDigest", bad=bad):
                with self.assertRaises(CE) as cm:
                    C.validate_item("CustomerImportLedger", ledger(SourceDigest=bad))
                self.assertEqual("LEDGER_SOURCE_DIGEST_FORMAT", str(cm.exception))
                self.assertNotIn(bad, str(cm.exception))
            with self.subTest(field="SalesforceId", bad=bad):
                with self.assertRaises(CE) as cm:
                    C.validate_item("CustomersV1", customer(1, SalesforceId=bad))
                self.assertEqual("SALESFORCE_ID_FORMAT", str(cm.exception))
                self.assertNotIn(bad, str(cm.exception))

        # Secret keyword inside uppercase code-like ErrorSummary or SourceDigest is also blocked.
        for sneaky in ("TOKEN_LEAK=1", "BEARER_ERR=2", "CLIENT_SECRET=1", "PASSWORD_BAD"):
            with self.assertRaises(CE) as cm:
                C.validate_item("CustomerImportLedger", ledger(ErrorSummary=sneaky))
            self.assertEqual("LEDGER_ERROR_SUMMARY_FORMAT", str(cm.exception))
            self.assertNotIn(sneaky, str(cm.exception))
        for sneaky_digest in ("token:12345", "sf:secret_key", "../escape"):
            with self.assertRaises(CE) as cm:
                C.validate_item("CustomerImportLedger", ledger(SourceDigest=sneaky_digest))
            self.assertEqual("LEDGER_SOURCE_DIGEST_FORMAT", str(cm.exception))
            self.assertNotIn(sneaky_digest, str(cm.exception))

    def test_ledger_source_ids_reject_pii_and_secrets_with_fixed_codes(self):
        bad_values = (
            "yamada.taro@example.test", "090-1234-5678", "09012345678", "930-0001", "山田太郎(架空)",
            "Yamada Taro", "YAMADA-TARO-20261228", "SF-TARO-20261228", "Bearer eyJhbGciOiJSUzI1NiJ9.synthetic",
            "client_secret=TOPSECRET12345", "C:\\Users\\admin\\customers.csv", "/tmp/sf_export_20261228.csv",
            "SF-IMPORT-20261228\n", "SF-IMPORT-20261228 ", "sf-import-20261228", "",
        )
        for bad in bad_values:
            for field, code in (("row_key", "LEDGER_ROW_KEY_FORMAT"), ("run_id", "LEDGER_RUN_ID_FORMAT")):
                with self.subTest(field=field, bad=bad):
                    with self.assertRaises(CE) as cm:
                        C.validate_item("CustomerImportLedger", ledger(**{field: bad}))
                    msg = str(cm.exception)
                    self.assertTrue(msg == code or msg == "REQUIRED_MISSING", msg)
                    self.assertNotIn(bad.strip() or "\0", msg)
        for bad in ("SF:yamada@example.t", "SF:0015F00000AbCd", "SF:0015F00000AbCdEF", "XW1-abc", "C1", "SF:山田太郎山田太郎山田太郎山田太郎"):
            with self.assertRaises(CE) as cm:
                C.validate_item("CustomerImportLedger", ledger(row_key=bad))
            self.assertEqual("LEDGER_ROW_KEY_FORMAT", str(cm.exception))
        for good_row in ("SF:0015F00000AbCdE", "XW1-0123456789ABCDEF0123", "C1001"):
            C.validate_item("CustomerImportLedger", ledger(row_key=good_row))
        for good_run in ("SF-IMPORT-20261228", "SF-BACKFILL-20261228-01", "123e4567-e89b-12d3-a456-426614174000"):
            C.validate_item("CustomerImportLedger", ledger(run_id=good_run))
        with self.assertRaises(CE) as cm:
            C.ledger_items_by_run("yamada.taro@example.test")
        self.assertEqual("LEDGER_RUN_ID_FORMAT", str(cm.exception))

    def test_ledger_notes_retired_and_write_rejects_it(self):
        doc = json.loads(C.SCHEMA_PATH.read_text(encoding="utf-8-sig"))
        led = next(l for l in doc["lists"] if l["internalName"] == "CustomerImportLedger")
        self.assertNotIn("Notes", [f["internalName"] for f in led["fields"]])
        self.assertNotIn("Notes", C.select_expand("CustomerImportLedger")[0])
        calls = []
        kwargs = dict(fetch_page=lambda link: {"value": []}, create=lambda c: calls.append(c),
                      update=lambda e, c: calls.append(c), pair_lock=lambda r, run: nullcontext())
        cand = ledger(i=1)
        cand["LedgerId"] = "CIL-%032X" % 1
        for extra, code in (({"Notes": "yamada.taro@example.test"}, "LEDGER_NOTES_FORBIDDEN"),
                            ({"Notes": ""}, "LEDGER_NOTES_FORBIDDEN")):
            with self.assertRaises(CE) as cm:
                C.write_ledger_item({**cand, **extra}, **kwargs)
            self.assertEqual(code, str(cm.exception))
            self.assertNotIn("yamada", str(cm.exception))
            self.assertNotIn("山田", str(cm.exception))
        self.assertEqual([], calls)
        C.write_ledger_item(cand, **kwargs)
        self.assertEqual(1, len(calls))

    def test_ledger_title_is_opaque_on_write_and_all_pii_rejected_by_write_guard(self):
        calls = []
        kwargs = dict(fetch_page=lambda link: {"value": []}, create=lambda c: calls.append(c),
                      update=lambda e, c: calls.append(c), pair_lock=lambda r, run: nullcontext())
        cand = ledger(i=1)
        for bad in ("山田太郎(架空)", "yamada.taro@example.test", "090-1234-5678", "Bearer abc.def", "C:\\x\\y.csv", "取込行(合成)", "",
                    "CIL-" + "a" * 32, "CIL-%032X" % 2):
            with self.assertRaises(CE) as cm:
                C.write_ledger_item({**cand, "Title": bad}, **kwargs)
            self.assertEqual("LEDGER_TITLE_FORMAT", str(cm.exception))
            self.assertNotIn(bad or "\0", str(cm.exception))
        self.assertEqual([], calls)
        for fields, code in (({"SourceRunId": "yamada.taro@example.test"}, "LEDGER_RUN_ID_FORMAT"),
                             ({"SourceRowKey": "090-1234-5678"}, "LEDGER_ROW_KEY_FORMAT"),
                             ({"Notes": "x"}, "LEDGER_NOTES_FORBIDDEN"),
                             ({"ErrorSummary": "client_secret=TOP"}, "LEDGER_ERROR_SUMMARY_FORMAT"),
                             ({"SourceDigest": "/tmp/a.csv"}, "LEDGER_SOURCE_DIGEST_FORMAT")):
            with self.assertRaises(CE) as cm:
                C.assert_safe_ledger_write_fields(fields)
            self.assertEqual(code, str(cm.exception))
        C.assert_safe_ledger_write_fields({"Action": "applied"})  # partial PATCH payloads stay allowed
        C.write_ledger_item(cand, **kwargs)
        self.assertEqual(1, len(calls))

    def test_mutants_kill_ledger_pii_guard_regressions(self):
        mt = MutantTests()
        mt.killed(
            ('if not is_safe_ledger_run_id(dto.get("SourceRunId")):\n            raise ContractError("LEDGER_RUN_ID_FORMAT")',
             'if False:\n            raise ContractError("LEDGER_RUN_ID_FORMAT")'),
            lambda m: mt.raises(lambda: m.validate_item("CustomerImportLedger", ledger(run_id="yamada.taro@example.test")), "LEDGER_RUN_ID_FORMAT"),
        )
        mt.killed(
            ('if not is_safe_ledger_row_key(dto.get("SourceRowKey")):\n            raise ContractError("LEDGER_ROW_KEY_FORMAT")',
             'if False:\n            raise ContractError("LEDGER_ROW_KEY_FORMAT")'),
            lambda m: mt.raises(lambda: m.validate_item("CustomerImportLedger", ledger(row_key="090-1234-5678")), "LEDGER_ROW_KEY_FORMAT"),
        )
        mt.killed(
            ('    if "Notes" in fields:\n        raise ContractError("LEDGER_NOTES_FORBIDDEN")',
             '    if False:\n        raise ContractError("LEDGER_NOTES_FORBIDDEN")'),
            lambda m: mt.raises(lambda: m.assert_safe_ledger_write_fields({"Notes": "x"}), "LEDGER_NOTES_FORBIDDEN"),
        )
        mt.killed(
            ('    assert_safe_ledger_write_fields(candidate)', '    pass'),
            lambda m: mt.raises(lambda: m.write_ledger_item(
                {**ledger(i=1), "Title": "山田太郎"}, lambda link: {"value": []}, lambda c: None, lambda e, c: None,
                lambda *_: nullcontext()), "LEDGER_TITLE_FORMAT"),
        )

    def test_ledger_counts_and_indexed_queries(self):
        # Negative, fractional, boolean, and over-total count combinations must fail closed.
        for bad, code in (
            ({"TotalCount": -1}, "FIELD_RANGE"),
            ({"DuplicateHeldCount": -1}, "FIELD_RANGE"),
            ({"TotalCount": 1.5}, "FIELD_TYPE"),
            ({"CreatedCount": True}, "FIELD_TYPE"),
            ({"ErrorCount": "2"}, "FIELD_TYPE"),
            ({"TotalCount": 3, "UpdatedCount": 2, "DuplicateHeldCount": 2}, "LEDGER_COUNT_INCONSISTENT"),
            ({"SourceSystem": "Unknown"}, "CHOICE_UNKNOWN"),
            ({"RunResult": "completed"}, "CHOICE_UNKNOWN"),
            ({"RunExecutedAt": "not-a-date"}, "FIELD_TYPE"),
        ):
            with self.subTest(bad=bad), self.assertRaises(CE) as cm:
                C.validate_item("CustomerImportLedger", ledger(**bad))
            self.assertEqual(code, str(cm.exception))

        q_run = unquote(C.ledger_items_by_run("SF-IMPORT-20261228"))
        self.assertIn("$filter=SourceRunId eq 'SF-IMPORT-20261228'", q_run)
        self.assertIn("$orderby=SourceRowKey,LedgerId", q_run)
        q_src = unquote(C.ledger_items_by_source("Salesforce"))
        self.assertIn("$filter=SourceSystem eq 'Salesforce'", q_src)
        self.assertIn("$orderby=RunExecutedAt desc,Id", q_src)
        with self.assertRaises(CE) as cm:
            C.ledger_items_by_source("Unknown")
        self.assertEqual("QUERY_VALUE", str(cm.exception))

    def test_salesforce_id_full_page_pagination_and_cross_page_duplicate_safety(self):
        # Default query page size follows DEFAULT_TOP (50), not 10, and callers must walk all pages.
        q_default = unquote(C.customer_by_salesforce_id("0015F00000AbCdE"))
        self.assertIn("$top=%d" % C.DEFAULT_TOP, q_default)

        sf_target = "0015F00000AbCdE"
        init_link = C.customer_by_salesforce_id(sf_target, top=10)
        p2 = "/_api/web/lists/getbyurl('Lists/CustomersV1')/items?$skiptoken=Paged%3dTRUE%26p_ID%3d10"
        p3 = "/_api/web/lists/getbyurl('Lists/CustomersV1')/items?$skiptoken=Paged%3dTRUE%26p_ID%3d20"

        # 12 case-variant rows across 2+ pages (beyond 10 items): exact match on page 2 is found.
        case_variants = [
            "0015F00000abcde", "0015F00000Abcde", "0015F00000aBcde", "0015F00000abCde",
            "0015F00000abcDe", "0015F00000abcdE", "0015F00000ABcde", "0015F00000AbCde",
            "0015F00000AbcDe", "0015F00000AbcdE",
        ]
        page1_rows = [customer(i + 1, SalesforceId=sf) for i, sf in enumerate(case_variants)]
        page2_rows = [customer(11, SalesforceId="0015F00000aBCde"), customer(12, SalesforceId=sf_target)]
        pages = {
            init_link: {"value": page1_rows, "odata.nextLink": p2},
            p2: {"value": page2_rows},
        }
        requested = []
        def fetch(link):
            requested.append(link)
            return pages[link]
        matches = C.collect_customers_by_salesforce_id(sf_target, fetch, top=10)
        self.assertEqual([init_link, p2], requested)
        self.assertEqual(["C1012"], [m["CustomerId"] for m in matches])

        # Exact duplicate split across page 2 and page 3 (>10 items) must fail closed.
        dup_pages = {
            init_link: {"value": page1_rows, "odata.nextLink": p2},
            p2: {"value": [customer(11, SalesforceId=sf_target)], "odata.nextLink": p3},
            p3: {"value": [customer(12, SalesforceId=sf_target)]},
        }
        with self.assertRaises(CE) as cm:
            C.collect_customers_by_salesforce_id(sf_target, lambda link: dup_pages[link], top=10)
        self.assertEqual("SALESFORCE_ID_DUPLICATE", str(cm.exception))

        # Paging loop (repeating initial link or prior page) fails closed.
        loop_pages = {init_link: {"value": [customer(1, SalesforceId=sf_target)], "odata.nextLink": init_link}}
        with self.assertRaises(CE) as cm:
            C.collect_customers_by_salesforce_id(sf_target, lambda link: loop_pages[link], top=10)
        self.assertEqual("CUSTOMER_PAGING_LOOP", str(cm.exception))

        # Exceeding MAX_PAGES fails closed instead of silently truncating uniqueness checks.
        def endless(link):
            idx = 0 if link == init_link else int(link.split("p_ID%3d")[1])
            nxt = "/_api/web/lists/getbyurl('Lists/CustomersV1')/items?$skiptoken=p_ID%%3d%d" % (idx + 1)
            return {"value": [customer(idx + 1, SalesforceId=None)], "odata.nextLink": nxt}
        with self.assertRaises(CE) as cm:
            C.collect_customers_by_salesforce_id(sf_target, endless, top=10)
        self.assertEqual("CUSTOMER_PAGE_LIMIT", str(cm.exception))

        # Cross-page CustomerId duplicate fails closed.
        dup_key_pages = {
            init_link: {"value": [customer(1, SalesforceId="0015F00000abcde")], "odata.nextLink": p2},
            p2: {"value": [customer(1, SalesforceId=sf_target)]},
        }
        with self.assertRaises(CE) as cm:
            C.collect_customers_by_salesforce_id(sf_target, lambda link: dup_key_pages[link], top=10)
        self.assertEqual("KEY_DUPLICATE", str(cm.exception))

        # Full-table scan collect_customer_pages walks all pages and rejects cross-page duplicates.
        all_pages = {
            None: {"value": [customer(1, SalesforceId=sf_target), customer(2, SalesforceId=None)], "odata.nextLink": p2},
            p2: {"value": [customer(3, SalesforceId="0015F00000abcde")]},
        }
        all_rows = C.collect_customer_pages(lambda link: all_pages[link], top=2)
        self.assertEqual(["C1001", "C1002", "C1003"], [r["CustomerId"] for r in all_rows])
        all_dup = {
            None: {"value": [customer(1, SalesforceId=sf_target)], "odata.nextLink": p2},
            p2: {"value": [customer(2, SalesforceId=sf_target)]},
        }
        with self.assertRaises(CE) as cm:
            C.collect_customer_pages(lambda link: all_dup[link], top=2)
        self.assertEqual("SALESFORCE_ID_DUPLICATE", str(cm.exception))
        with self.assertRaises(CE) as cm:
            C.collect_customer_pages("not-callable")
        self.assertEqual("CUSTOMER_ADAPTER", str(cm.exception))

    def test_ledger_single_anchor_summary_enforced_across_pages_and_writes(self):
        next_link = "/_api/web/lists/getbyurl('Lists/CustomerImportLedger')/items?$skiptoken=Paged%3dTRUE"
        anchor_row = ledger(i=1, row_key="SF:0015F00000AbCdE", run_id="SF-BACKFILL-20261228-01",
                            TotalCount=10, CreatedCount=0, UpdatedCount=6, SkippedCount=2,
                            DuplicateHeldCount=2, ErrorCount=0)
        detail_row = ledger(i=2, row_key="SF:0015F00000abcde", run_id="SF-BACKFILL-20261228-01")
        other_run_anchor = ledger(i=3, row_key="SF:0015F00000AbCdE", run_id="SF-BACKFILL-20261228-02",
                                  TotalCount=5, UpdatedCount=5)

        # Single anchor + non-anchor details in one run, plus another run's anchor, validates cleanly.
        C.validate_ledger_run_summary_anchor([anchor_row, detail_row, other_run_anchor])

        # Second row in the same SourceRunId with ANY count field (even 0) is rejected.
        for second_counts in (
            {"TotalCount": 10},
            {"UpdatedCount": 1},
            {"ErrorCount": 0},
        ):
            second_anchor = ledger(i=4, row_key="SF:0015F00000XyZ12", run_id="SF-BACKFILL-20261228-01", **second_counts)
            with self.subTest(second_counts=second_counts), self.assertRaises(CE) as cm:
                C.validate_ledger_run_summary_anchor([anchor_row, second_anchor])
            self.assertEqual("LEDGER_ANCHOR_DUPLICATE", str(cm.exception))

        # collect_ledger_pages catches duplicate anchors split across pages.
        dup_anchor_pages = {
            None: {"value": [anchor_row], "odata.nextLink": next_link},
            next_link: {"value": [ledger(i=4, row_key="SF:0015F00000XyZ12", run_id="SF-BACKFILL-20261228-01", TotalCount=10)]},
        }
        with self.assertRaises(CE) as cm:
            C.collect_ledger_pages(lambda link: dup_anchor_pages[link], top=2)
        self.assertEqual("LEDGER_ANCHOR_DUPLICATE", str(cm.exception))

        # Writing a summary-bearing anchor row requires run_lock.
        writes = []
        with self.assertRaises(CE) as cm:
            C.write_ledger_item(
                anchor_row, lambda link: {None: {"value": []}}[link],
                lambda item: writes.append(("create", item)),
                lambda old, new: writes.append(("update", old, new)),
                lambda *_: nullcontext(), top=2,
            )
        self.assertEqual("LEDGER_RUN_LOCK_REQUIRED", str(cm.exception))
        self.assertEqual([], writes)

        # Writing the first anchor row acquires run_lock outside pair_lock and succeeds.
        lock_order = []
        class TraceLock:
            def __init__(self, tag):
                self.tag = tag
            def __enter__(self):
                lock_order.append(("enter", self.tag))
            def __exit__(self, *_):
                lock_order.append(("exit", self.tag))
        res = C.write_ledger_item(
            anchor_row, lambda link: {None: {"value": []}}[link],
            lambda item: writes.append(("create", item)) or "created",
            lambda old, new: writes.append(("update", old, new)) or "updated",
            lambda rk, rid: TraceLock(("pair", rk, rid)), top=2,
            run_lock=lambda rid: TraceLock(("run", rid)),
        )
        self.assertEqual("created", res)
        self.assertEqual([
            ("enter", ("run", "SF-BACKFILL-20261228-01")),
            ("enter", ("pair", "SF:0015F00000AbCdE", "SF-BACKFILL-20261228-01")),
            ("exit", ("pair", "SF:0015F00000AbCdE", "SF-BACKFILL-20261228-01")),
            ("exit", ("run", "SF-BACKFILL-20261228-01")),
        ], lock_order)

        # Creating a second summary-bearing row in the same run (existing anchor on page 2) is blocked.
        anchored_pages = {
            None: {"value": [detail_row], "odata.nextLink": next_link},
            next_link: {"value": [anchor_row]},
        }
        blocked_writes = []
        second_candidate = ledger(i=5, row_key="SF:0015F00000ZZZZZ", run_id="SF-BACKFILL-20261228-01", ErrorCount=0)
        with self.assertRaises(CE) as cm:
            C.write_ledger_item(
                second_candidate, lambda link: anchored_pages[link],
                lambda item: blocked_writes.append("create"),
                lambda old, new: blocked_writes.append("update"),
                lambda *_: nullcontext(), top=2, run_lock=lambda *_: nullcontext(),
            )
        self.assertEqual("LEDGER_ANCHOR_DUPLICATE", str(cm.exception))
        self.assertEqual([], blocked_writes)

        # Updating a non-anchor row in the same run to add summary counts is also blocked.
        promoted_detail = ledger(i=2, row_key="SF:0015F00000abcde", run_id="SF-BACKFILL-20261228-01", TotalCount=10)
        with self.assertRaises(CE) as cm:
            C.write_ledger_item(
                promoted_detail, lambda link: anchored_pages[link],
                lambda item: blocked_writes.append("create"),
                lambda old, new: blocked_writes.append("update"),
                lambda *_: nullcontext(), top=2, run_lock=lambda *_: nullcontext(),
            )
        self.assertEqual("LEDGER_ANCHOR_DUPLICATE", str(cm.exception))
        self.assertEqual([], blocked_writes)

        # Updating the EXISTING anchor row (same pair & LedgerId) is permitted.
        updated_anchor = ledger(i=1, row_key="SF:0015F00000AbCdE", run_id="SF-BACKFILL-20261228-01",
                                Action="applied", TotalCount=10, UpdatedCount=8, SkippedCount=2,
                                DuplicateHeldCount=0, ErrorCount=0)
        ok_writes = []
        res_upd = C.write_ledger_item(
            updated_anchor, lambda link: anchored_pages[link],
            lambda item: ok_writes.append("create") or "created",
            lambda old, new: ok_writes.append("update") or "updated",
            lambda *_: nullcontext(), top=2, run_lock=lambda *_: nullcontext(),
        )
        self.assertEqual("updated", res_upd)
        self.assertEqual(["update"], ok_writes)

        # Adding a non-anchor row (no counts) to an already-anchored run succeeds without run_lock.
        non_anchor_new = ledger(i=6, row_key="SF:0015F00000YYYYY", run_id="SF-BACKFILL-20261228-01")
        res_detail = C.write_ledger_item(
            non_anchor_new, lambda link: anchored_pages[link],
            lambda item: "created", lambda old, new: "updated",
            lambda *_: nullcontext(), top=2,
        )
        self.assertEqual("created", res_detail)

    def test_mutants_kill_salesforce_traceability_regressions(self):
        mt = MutantTests()
        mt.killed(
            ('if not is_salesforce_id(dto["SalesforceId"]):\n            raise ContractError("SALESFORCE_ID_FORMAT")',
             'if False:\n            raise ContractError("SALESFORCE_ID_FORMAT")'),
            lambda m: mt.raises(lambda: m.validate_item("CustomersV1", customer(1, SalesforceId="bad")), "SALESFORCE_ID_FORMAT"),
        )
        mt.killed(
            ('if sf_id in seen:\n            raise ContractError("SALESFORCE_ID_DUPLICATE")',
             'if False:\n            raise ContractError("SALESFORCE_ID_DUPLICATE")'),
            lambda m: mt.raises(lambda: m.validate_salesforce_id_uniqueness([
                customer(1, SalesforceId="0015F00000AbCdE"), customer(2, SalesforceId="0015F00000AbCdE")
            ]), "SALESFORCE_ID_DUPLICATE"),
        )
        mt.killed(
            ('    validate_salesforce_id_uniqueness(items)\n    return items',
             '    return items'),
            lambda m: mt.raises(lambda: m.collect_customers_by_salesforce_id(
                "0015F00000AbCdE",
                lambda link: {
                    m.customer_by_salesforce_id("0015F00000AbCdE", top=1): {
                        "value": [customer(1, SalesforceId="0015F00000AbCdE")],
                        "odata.nextLink": "/_api/web/lists/getbyurl('Lists/CustomersV1')/items?$skiptoken=2",
                    },
                    "/_api/web/lists/getbyurl('Lists/CustomersV1')/items?$skiptoken=2": {
                        "value": [customer(2, SalesforceId="0015F00000AbCdE")],
                    },
                }[link],
                top=1,
            ), "SALESFORCE_ID_DUPLICATE"),
        )
        mt.killed(
            ('        if run_id in anchored_runs:\n            raise ContractError("LEDGER_ANCHOR_DUPLICATE")',
             '        if False:\n            raise ContractError("LEDGER_ANCHOR_DUPLICATE")'),
            lambda m: mt.raises(lambda: m.validate_ledger_run_summary_anchor([
                ledger(i=1, row_key="C0011", run_id="CRM-IMPORT-20261207-11", TotalCount=2),
                ledger(i=2, row_key="C0012", run_id="CRM-IMPORT-20261207-11", TotalCount=2),
            ]), "LEDGER_ANCHOR_DUPLICATE"),
        )
        mt.killed(
            ('    validate_ledger_pair_uniqueness(items)\n    validate_ledger_run_summary_anchor(items)',
             '    validate_ledger_pair_uniqueness(items)'),
            lambda m: mt.raises(lambda: m.collect_ledger_pages(
                lambda link: {
                    None: {
                        "value": [ledger(i=1, row_key="C0011", run_id="CRM-IMPORT-20261207-11", TotalCount=2)],
                        "odata.nextLink": "/_api/web/lists/getbyurl('Lists/CustomerImportLedger')/items?$skiptoken=2",
                    },
                    "/_api/web/lists/getbyurl('Lists/CustomerImportLedger')/items?$skiptoken=2": {
                        "value": [ledger(i=2, row_key="C0012", run_id="CRM-IMPORT-20261207-11", ErrorCount=0)],
                    },
                }[link],
                top=1,
            ), "LEDGER_ANCHOR_DUPLICATE"),
        )
        mt.killed(
            ('    if needs_anchor_lock and not callable(run_lock):\n        raise ContractError("LEDGER_RUN_LOCK_REQUIRED")',
             '    if False:\n        raise ContractError("LEDGER_RUN_LOCK_REQUIRED")'),
            lambda m: mt.raises(lambda: m.write_ledger_item(
                ledger(i=1, row_key="C0011", run_id="CRM-IMPORT-20261207-11", TotalCount=2),
                lambda link: {"value": []},
                lambda item: None, lambda old, new: None,
                lambda *_: nullcontext(),
            ), "LEDGER_RUN_LOCK_REQUIRED"),
        )
        mt.killed(
            ('if dto.get("ErrorSummary") is not None and not is_safe_error_summary(dto["ErrorSummary"]):',
             'if False:'),
            lambda m: mt.raises(lambda: m.validate_item("CustomerImportLedger", ledger(ErrorSummary="pii@example.test")), "LEDGER_ERROR_SUMMARY_FORMAT"),
        )
        mt.killed(
            ('if breakdown > total:\n                raise ContractError("LEDGER_COUNT_INCONSISTENT")',
             'if False:\n                raise ContractError("LEDGER_COUNT_INCONSISTENT")'),
            lambda m: mt.raises(lambda: m.validate_item("CustomerImportLedger", ledger(TotalCount=1, UpdatedCount=2)), "LEDGER_COUNT_INCONSISTENT"),
        )


class InternalStaffMasterContractTests(unittest.TestCase):
    EXPECTED_ROLES = [
        "物件所有者",
        "営業担当",
        "プランナー担当",
        "デザイナー担当",
        "ディレクター担当",
        "コンシェルジュ担当",
    ]

    def _staff(self, **over):
        d = {
            "Id": 1,
            "Title": "担当サンプル(架空)",
            "Roles": ["コンシェルジュ担当", "営業担当"],
            "IsActive": True,
            "SortOrder": 10,
            "Notes": "検証用サンプル",
        }
        d.update(over)
        return d

    def test_contract_exposes_internal_staff_master_and_roles(self):
        c = C.build_contract()
        m = c["lists"]["InternalStaffMaster"]
        self.assertEqual(("Lists/InternalStaffMaster", "Id", None), (m["urlName"], m["keyField"], m["keyPattern"]))
        self.assertEqual("Id,Title,Roles,IsActive,SortOrder,Notes", m["select"])
        self.assertEqual("", m["expand"])
        by = {f["name"]: f for f in m["fields"]}
        self.assertEqual(("MultiChoice", True, False), (by["Roles"]["type"], by["Roles"]["required"], by["Roles"]["indexed"]))
        self.assertEqual(self.EXPECTED_ROLES, by["Roles"]["choices"])

    def test_validate_item_multichoice_and_boolean(self):
        dto = C.validate_item("InternalStaffMaster", self._staff())
        self.assertEqual(["コンシェルジュ担当", "営業担当"], dto["Roles"])
        self.assertIs(True, dto["IsActive"])

        verbose = C.validate_item("InternalStaffMaster", self._staff(Roles={"results": ["コンシェルジュ担当"]}))
        self.assertEqual(["コンシェルジュ担当"], verbose["Roles"])

        for bad, code in (
            ({"Roles": None}, "REQUIRED_MISSING"),
            ({"Roles": []}, "REQUIRED_MISSING"),
            ({"Roles": {"results": []}}, "REQUIRED_MISSING"),
            ({"Roles": "コンシェルジュ担当"}, "FIELD_TYPE"),
            ({"Roles": [123]}, "FIELD_TYPE"),
            ({"Roles": ["営業担当", "営業担当"]}, "FIELD_TYPE"),
            ({"Roles": ["未知の役割"]}, "CHOICE_UNKNOWN"),
            ({"IsActive": "true"}, "FIELD_TYPE"),
        ):
            with self.assertRaises(C.ContractError) as ctx:
                C.validate_item("InternalStaffMaster", self._staff(**bad))
            self.assertEqual(code, str(ctx.exception), bad)


if __name__ == "__main__":
    unittest.main(verbosity=1)
