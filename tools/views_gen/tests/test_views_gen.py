"""Offline tests for tools/views_gen (generator + validator). No network, no SharePoint.

Run: python -I tools/views_gen/tests/test_views_gen.py
"""
import copy
import xml.etree.ElementTree as ET
import json
import re
import sys
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(PKG))
import generate  # noqa: E402
import validate  # noqa: E402

FIX_SCHEMA = PKG / "fixtures" / "lists.json"
FIX_SPEC = PKG / "fixtures" / "spec"
ROOT = generate.ROOT
UNV = generate.UNVERIFIED


def inputs():
    return generate.load_inputs(FIX_SCHEMA, FIX_SPEC)


def eval_sp_expr(expr, ctx):
    """Minimal SharePoint Column Formatting v2 expression evaluator for offline testing."""
    assert expr.startswith("="), f"not an expression: {expr!r}"
    s = expr[1:]
    tokens = []
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c.isspace():
            i += 1
        elif c == "'":
            i += 1
            buf = []
            while i < n and s[i] != "'":
                if s[i] == "\\":
                    i += 1
                    assert i < n, "dangling escape"
                    buf.append(s[i])
                else:
                    buf.append(s[i])
                i += 1
            assert i < n and s[i] == "'", "unterminated string"
            i += 1
            tokens.append(("STR", "".join(buf)))
        elif s[i:i + 2] in ("&&", "||", "==", "!=", ">=", "<="):
            tokens.append(("OP", s[i:i + 2]))
            i += 2
        elif c in "+><(),":
            tokens.append(("OP", c))
            i += 1
        elif c == "-" and i + 1 < n and s[i + 1].isdigit():
            j = i + 1
            while j < n and s[j].isdigit():
                j += 1
            tokens.append(("NUM", int(s[i:j])))
            i = j
        elif c.isdigit():
            j = i
            while j < n and s[j].isdigit():
                j += 1
            tokens.append(("NUM", int(s[i:j])))
            i = j
        elif c == "@":
            m = re.match(r"@[A-Za-z][A-Za-z0-9.]*", s[i:])
            assert m, f"bad @ token at {s[i:]!r}"
            tokens.append(("REF", m.group(0)))
            i += len(m.group(0))
        elif s[i:i + 2] == "[$":
            end = s.index("]", i)
            tokens.append(("REF", s[i:end + 1]))
            i = end + 1
        elif c.isalpha() or c == "_":
            m = re.match(r"[A-Za-z_][A-Za-z0-9_]*", s[i:])
            tokens.append(("ID", m.group(0)))
            i += len(m.group(0))
        else:
            raise AssertionError(f"unexpected char {c!r} at {s[i:]!r}")

    pos = [0]

    def peek():
        return tokens[pos[0]] if pos[0] < len(tokens) else (None, None)

    def eat(kind=None, val=None):
        tok = peek()
        if kind is not None and tok[0] != kind:
            raise AssertionError(f"expected {kind}, got {tok}")
        if val is not None and tok[1] != val:
            raise AssertionError(f"expected {val}, got {tok}")
        pos[0] += 1
        return tok

    def parse_or():
        v = parse_and()
        while peek() == ("OP", "||"):
            eat("OP", "||")
            r = parse_and()
            v = bool(v) or bool(r)
        return v

    def parse_and():
        v = parse_cmp()
        while peek() == ("OP", "&&"):
            eat("OP", "&&")
            r = parse_cmp()
            v = bool(v) and bool(r)
        return v

    def parse_cmp():
        v = parse_add()
        while peek()[0] == "OP" and peek()[1] in ("==", "!=", ">", "<", ">=", "<="):
            op = eat("OP")[1]
            r = parse_add()
            if op == "==":
                v = v == r
            elif op == "!=":
                v = v != r
            elif op == ">":
                v = v > r
            elif op == "<":
                v = v < r
            elif op == ">=":
                v = v >= r
            elif op == "<=":
                v = v <= r
        return v

    def parse_add():
        v = parse_atom()
        while peek() == ("OP", "+"):
            eat("OP", "+")
            r = parse_atom()
            if isinstance(v, str) or isinstance(r, str):
                v = str(v) + str(r)
            else:
                v = v + r
        return v

    def parse_atom():
        kind, val = peek()
        if kind in ("STR", "NUM"):
            eat()
            return val
        if kind == "REF":
            eat()
            return ctx[val]
        if kind == "ID":
            eat()
            eat("OP", "(")
            args = []
            if peek() != ("OP", ")"):
                args.append(parse_or())
                while peek() == ("OP", ","):
                    eat("OP", ",")
                    args.append(parse_or())
            eat("OP", ")")
            if val == "if":
                assert len(args) == 3
                return args[1] if args[0] else args[2]
            if val == "indexOf":
                assert len(args) == 2
                return str(args[0]).find(str(args[1]))
            raise AssertionError(f"unsupported function {val}")
        if (kind, val) == ("OP", "("):
            eat("OP", "(")
            v = parse_or()
            eat("OP", ")")
            return v
        raise AssertionError(f"unexpected token {peek()}")

    res = parse_or()
    assert pos[0] == len(tokens), f"trailing tokens: {tokens[pos[0]:]}"
    return res


def _walk_nodes(node):
    yield node
    for ch in node.get("children", []):
        yield from _walk_nodes(ch)


class Base(unittest.TestCase):
    def setUp(self):
        self.inp = inputs()
        self.lists = self.inp["lists"]
        self.files = generate.generate(self.inp)
        self.views = json.loads(self.files["views.json"])

    def errs_views(self, doc):
        return validate.validate_views(doc, self.lists)

    def view(self, lname, name_part=None):
        entry = next(e for e in self.views["lists"] if e["list"] == lname)
        return entry["views"][0]

    def fmt(self, name):
        return json.loads(self.files["column_formatting/" + name])

    def vfmt(self, name):
        return json.loads(self.files["view_formatting/" + name])


class GeneratorTests(Base):
    def test_deterministic_and_valid(self):
        self.assertEqual(self.files, generate.generate(inputs()))
        self.assertEqual([], validate.validate_generated(self.files, self.lists))
        self.assertEqual(17, len(self.files))

    def test_payments_default_view_and_outstanding_filter(self):
        by = {e["list"]: e["views"] for e in self.views["lists"]}["Payments"]
        self.assertEqual(["入金一覧", "入金状態別ボード", "期日順", "要補完Payments"], [v["name"] for v in by])
        default = by[0]
        self.assertTrue(default["isDefaultCandidate"])
        self.assertEqual(["PaymentId", "WorkCode", "CustomerCode", "PaymentType", "PaymentStatus", "Amount", "DueDate"],
                         [f for f in default["fields"] if f != "Title"])
        self.assertEqual("DueDate", default["orderBy"][0]["field"])
        self.assertTrue(default["safety"]["orderByIndexed"]["DueDate"])
        self.assertEqual("PaymentStatus", by[1]["groupBy"])
        due = by[2]
        self.assertTrue(due["safety"]["firstFilterIndexed"])
        for status in ("請求中", "未入金", "一部入金"):
            self.assertIn(status, due["caml"])
        self.assertNotIn("入金済", due["caml"])
        self.assertNotIn("<Neq", due["caml"])
        incomplete = by[3]
        self.assertIn("<IsNull><FieldRef Name=\"Amount\"/></IsNull>", incomplete["caml"])
        self.assertIn("<IsNull><FieldRef Name=\"DueDate\"/></IsNull>", incomplete["caml"])
        self.assertNotIn(">取消<", incomplete["caml"])

    def test_views_cover_six_lists_with_default_sort_filter_group(self):
        by = {e["list"]: e["views"] for e in self.views["lists"]}
        self.assertEqual({"CustomersV1", "Properties", "WorkHistory", "Opportunities", "AfterService", "Payments", "Vendors", "SubcontractAssignments", "PropertyEquipment", "PropertyInspection"}, set(by))
        search = by["CustomersV1"][0]
        self.assertTrue(search["isDefaultCandidate"])
        self.assertEqual("DedupState", search["safety"]["firstFilterField"])
        self.assertTrue(search["safety"]["firstFilterIndexed"])
        self.assertEqual("NameNormalized", search["orderBy"][0]["field"])
        self.assertIn("<Where><Eq><FieldRef Name=\"DedupState\"/>", search["caml"])
        self.assertTrue(any(v["groupBy"] == "CustomerStatus" for v in by["CustomersV1"]))
        self.assertTrue(all(v["status"] == UNV for l in by.values() for v in l))

    def test_afterservice_views_id_formatter_and_status_board(self):
        views = {entry["list"]: entry["views"] for entry in self.views["lists"]}["AfterService"]
        by_name = {view["name"]: view for view in views}
        self.assertEqual(
            ["定期点検予定", "未完了アフター", "物件別アフター履歴", "対応状況別ボード", "点検予定ボード", "未実施点検"],
            list(by_name),
        )
        schema_views = {view["name"]: view for view in self.lists["AfterService"]["views"]}
        for name, source in schema_views.items():
            self.assertEqual(source["query"], by_name[name]["caml"])
            self.assertEqual(source["fields"], by_name[name]["fields"])
        board = by_name["対応状況別ボード"]
        self.assertEqual(("board", "Status"), (board["viewType"], board["groupBy"]))
        self.assertIn("AfterServiceId", board["fields"])
        status_choices = self.lists["AfterService"]["fields"]
        status_choices = next(field["choices"] for field in status_choices if field["internalName"] == "Status")
        self.assertEqual(["未対応", "調査中", "手配中", "対応中", "完了", "クローズ"], status_choices)
        column = self.fmt("AfterService.AfterServiceId.column.json")
        self.assertEqual("@currentField", column["txtContent"])
        self.assertIn("/Lists/AfterService/DispForm.aspx?ID=", column["attributes"]["href"])
        self.assertIn("[$ID]", column["attributes"]["href"])
        board_doc = self.vfmt("AfterService.StatusBoard.board.json")
        self.assertTrue(any(node.get("txtContent") == "[$AfterServiceId]" and
                            "DispForm.aspx?ID=" in node.get("attributes", {}).get("href", "") and
                            "[$ID]" in node.get("attributes", {}).get("href", "")
                            for node in _walk_nodes(board_doc["formatter"])))

    def test_afterservice_inspection_board(self):
        views = {entry["list"]: entry["views"] for entry in self.views["lists"]}["AfterService"]
        board = next(v for v in views if v["name"] == "点検予定ボード")
        self.assertEqual(("board", "InspectionClass"), (board["viewType"], board["groupBy"]))
        self.assertEqual([{"field": "Category", "op": "Eq", "value": "定期点検"},
                          {"field": "ScheduledOn", "op": "Geq", "value": {"today_offset_days": 0}},
                          {"field": "ScheduledOn", "op": "Leq", "value": {"today_offset_days": 365}}], board["filters"])
        for col in ("Title", "CustomerCode", "PropertyCode", "ScheduledOn", "Status"):
            self.assertIn(col, board["fields"])
        field = next(f for f in self.lists["AfterService"]["fields"] if f["internalName"] == "InspectionClass")
        self.assertEqual(["1ヶ月点検", "1年点検", "2年点検", "10年点検", "20年点検"], field["choices"])
        doc = self.vfmt("AfterService.InspectionBoard.board.json")
        text = json.dumps(doc, ensure_ascii=False)
        for ref in ("[$CustomerCode]", "[$PropertyCode]", "[$ScheduledOn]", "[$Status]", "[$Title]"):
            self.assertIn(ref, text)

    def test_property_inspection_board_view_and_threshold_safety(self):
        views = {entry["list"]: entry["views"] for entry in self.views["lists"]}["PropertyInspection"]
        board = next(v for v in views if v["name"] == "点検予定ボード")
        self.assertFalse(board["isDefaultCandidate"])
        self.assertEqual("board", board["viewType"])
        self.assertTrue(board["isPublic"])
        self.assertEqual("InspectionType", board["groupBy"])
        self.assertEqual(1000, board["rowLimit"])
        self.assertEqual([
            {"field": "ScheduledOn", "op": "Geq", "value": {"today_offset_days": 0}},
            {"field": "ScheduledOn", "op": "Leq", "value": {"today_offset_days": 730}},
            {"field": "InspectionStatus", "op": "Eq", "value": "予定"},
        ], board["filters"])
        self.assertEqual([{"field": "ScheduledOn", "ascending": True}], board["orderBy"])
        self.assertEqual("ScheduledOn", board["safety"]["firstFilterField"])
        self.assertTrue(board["safety"]["firstFilterIndexed"])
        self.assertTrue(board["safety"]["firstFilterOpIndexable"])
        self.assertEqual({"ScheduledOn": True}, board["safety"]["orderByIndexed"])
        self.assertTrue(board["safety"]["groupByIndexed"])
        self.assertEqual(0, board["safety"]["lookupColumnsInView"])
        self.assertEqual([], board["safety"]["notes"])
        self.assertNotIn("<Neq", board["caml"])
        self.assertNotIn("<Or>", board["caml"])
        query = ET.fromstring(f"<Query>{board['caml']}</Query>")
        self.assertEqual(["Where", "GroupBy", "OrderBy"], [node.tag for node in query])
        self.assertIn('<Today OffsetDays="0"/>', board["caml"])
        self.assertIn('<Today OffsetDays="730"/>', board["caml"])
        self.assertIn('<Eq><FieldRef Name="InspectionStatus"/><Value Type="Text">予定</Value></Eq>', board["caml"])
        self.assertIn('<GroupBy Collapse="TRUE" GroupLimit="30"><FieldRef Name="InspectionType"/></GroupBy>', board["caml"])
        self.assertIn('<OrderBy><FieldRef Name="ScheduledOn"/></OrderBy>', board["caml"])
        self.assertEqual("view_formatting/PropertyInspection.InspectionBoard.board.json", board["viewFormatting"])
        for col in ("Title", "InspectionId", "PropertyCode", "CustomerCode", "InspectionType", "InspectionStatus", "ScheduledOn", "Inspector"):
            self.assertIn(col, board["fields"])
        doc = self.vfmt("PropertyInspection.InspectionBoard.board.json")
        self.assertEqual(generate.BOARD_SCHEMA_URL, doc["$schema"])
        self.assertFalse(doc["hideSelection"])
        self.assertEqual([], validate.validate_board_format("pi.json", doc, self.lists, "PropertyInspection", board["fields"]))
        text = json.dumps(doc, ensure_ascii=False)
        for ref in ("[$Title]", "[$InspectionId]", "[$PropertyCode]", "[$CustomerCode]", "[$ScheduledOn]", "[$InspectionStatus]", "[$Inspector]"):
            self.assertIn(ref, text)
        bad_doc = copy.deepcopy(doc)
        bad_doc["formatter"]["children"][1]["children"].append({"elmType": "div", "txtContent": "[$ResultNote]"})
        self.assertTrue(any("not present in target view fields" in e
                            for e in validate.validate_board_format("pi.json", bad_doc, self.lists, "PropertyInspection", board["fields"])))

    def test_or_filter_and_relative_date_caml(self):
        wh = next(e for e in self.views["lists"] if e["list"] == "WorkHistory")["views"]
        ongoing = next(v for v in wh if v["name"] == "進行中の工事")
        self.assertEqual(len(ongoing["filters"]), 8)  # 引き渡し以外の8フェーズ(インデックスが使えるよう Neq でなく Eq の Or)
        self.assertTrue(ongoing["caml"].startswith("<Where><Or>"))
        recent = next(v for v in wh if v["name"] == "直近1年の完成")
        self.assertIn('<Today OffsetDays="-365"/>', recent["caml"])

    def test_workhistory_lane_visibility_in_generated_caml(self):
        wh = next(e for e in self.views["lists"] if e["list"] == "WorkHistory")
        lanes = next(f["choices"] for f in self.lists["WorkHistory"]["fields"] if f["internalName"] == "WorkStatus")
        self.assertEqual(("デザイナー打合せ開始", 9, "引き渡し"), (lanes[0], len(lanes), lanes[-1]))
        board = next(v for v in wh["views"] if v["name"] == "進捗管理ボード")
        self.assertIsNone(board["groupBy"])
        self.assertNotIn("<GroupBy", board["caml"])
        query_nodes = ET.fromstring(f"<Query>{board['caml']}</Query>")
        self.assertEqual(["Where", "OrderBy"], [node.tag for node in query_nodes])
        self.assertIsNone(board["safety"]["groupByIndexed"])
        self.assertIn('<OrderBy><FieldRef Name="StartDate"/></OrderBy>', board["caml"])
        self.assertEqual(8, sum(f["field"] == "WorkStatus" for f in board["filters"]))

        def matches(node, status, day):
            if node.tag == "Or":
                self.assertEqual(2, len(node))
                return any(matches(child, status, day) for child in node)
            if node.tag == "Eq":
                self.assertEqual("WorkStatus", node.find("FieldRef").get("Name"))
                return status == node.findtext("Value")
            self.assertEqual("CompletedOn", node.find("FieldRef").get("Name"))
            if node.tag == "IsNull":
                return day is None
            self.assertEqual("Geq", node.tag)
            return day is not None and day >= int(node.find("Value/Today").get("OffsetDays"))

        for name in ("顧客別工事履歴", "進捗管理ボード", "進行中の工事"):
            caml = next(v["caml"] for v in wh["views"] if v["name"] == name)
            if name != "進捗管理ボード":
                bootstrap = next(v["query"] for v in self.lists["WorkHistory"]["views"] if v["name"] == name)
                self.assertEqual(caml, bootstrap.replace('Type="Choice"', 'Type="Text"'))
            where = ET.fromstring(f"<Query>{caml}</Query>").find("Where")[0]
            for status in lanes:
                for day in (None, -731, -730, -729):
                    if name == "進捗管理ボード" and status == "引き渡し":
                        expected = day is not None and day >= -730
                    else:
                        expected = status != "引き渡し" or (name != "進行中の工事" and (day is None or day >= -730))
                    self.assertEqual(expected, matches(where, status, day), (name, status, day))

    def test_two_year_auto_hide_and_archive_views(self):
        """商談・進行中物件: 完了から2年経過(-730日)を既定ビュー/ボードで非表示、全件表示ビューは無フィルター。"""
        by = {e["list"]: {v["name"]: v for v in e["views"]} for e in self.views["lists"]}
        wh, op = by["WorkHistory"], by["Opportunities"]
        for v in (wh["顧客別工事履歴"], wh["進捗管理ボード"]):
            self.assertIn('<Geq><FieldRef Name="CompletedOn"/><Value Type="DateTime"><Today OffsetDays="-730"/>', v["caml"])
            self.assertNotIn("<Neq", v["caml"])  # Neq禁止: フェーズはEq Or結合
        board = wh["進捗管理ボード"]
        self.assertNotIn("<IsNull><FieldRef Name=\"CompletedOn\"/></IsNull>", board["caml"])
        self.assertEqual({"CompletedOn": 1, "WorkStatus": 8}, {
            field: sum(f["field"] == field for f in board["filters"])
            for field in ("CompletedOn", "WorkStatus")
        })
        # The board retains the eight active phases and only dated handovers from the last 730 days.
        for v in (op["顧客別商談"], op["終了商談一覧"]):
            self.assertIn('<Today OffsetDays="-730"/>', v["caml"])
            self.assertIn("契約解除", v["caml"])  # 成約以外(進行中/失注/契約解除)はEqのOr結合で常に表示
        for lname in ("WorkHistory", "Opportunities"):
            arch = by[lname]["全件表示(アーカイブ含む)"]
            self.assertEqual([], arch["filters"])
            self.assertNotIn("<Where>", arch["caml"])
            self.assertFalse(arch["isDefaultCandidate"])
        # 顧客名簿(CustomersV1)には2年フィルターを入れない
        for v in by["CustomersV1"].values():
            self.assertNotIn("-730", v["caml"])

    def test_new_lists_and_real_data_views(self):
        by = {e["list"]: e["views"] for e in self.views["lists"]}
        expected = {
            "Vendors": ["業者一覧", "有効業者一覧", "業者区分別", "工種区分ボード"],
            "SubcontractAssignments": ["協力業者割当一覧", "工種別割当", "物件別割当"],
            "PropertyEquipment": ["設備メーカー仕様一覧", "設備区分別"],
            "PropertyInspection": ["点検記録一覧", "点検種別別", "点検予定ボード"],
        }
        for lname, names in expected.items():
            self.assertEqual(names, [v["name"] for v in by[lname]])
            self.assertTrue(by[lname][0]["isDefaultCandidate"])
        vendor_board = by["Vendors"][-1]
        self.assertEqual(("board", "VendorTradeCategory"), (vendor_board["viewType"], vendor_board["groupBy"]))
        self.assertEqual(["VendorId", "VendorName", "VendorType", "MainTrades", "ContactPerson", "Phone"], vendor_board["fields"])
        self.assertTrue(vendor_board["safety"]["groupByIndexed"])
        customers = {v["name"]: v for v in by["CustomersV1"]}
        properties = {v["name"]: v for v in by["Properties"]}
        for v in (customers["実データ一覧"], properties["実データ物件一覧"]):
            self.assertEqual([{"field": "RunId", "op": "IsNotNull"}], v["filters"])
            self.assertIn('<IsNotNull><FieldRef Name="RunId"/></IsNotNull>', v["caml"])
            self.assertFalse(v["safety"]["firstFilterOpIndexable"])
            self.assertIn("may not use an index", " ".join(v["safety"]["notes"]))
        self.assertEqual([], self.errs_views(self.views))

    def test_is_not_null_filter_value_rules(self):
        doc = copy.deepcopy(self.views)
        view = next(v for e in doc["lists"] if e["list"] == "CustomersV1" for v in e["views"] if v["name"] == "実データ一覧")
        view["filters"][0]["value"] = "unexpected"
        self.assertTrue(any("IsNotNull must omit value" in e for e in self.errs_views(doc)))

    def test_threshold_notes_flag_non_indexed_sort(self):
        notes = " ".join(n for e in self.views["lists"] for v in e["views"] for n in v["safety"]["notes"])
        self.assertIn("LastContactOn is not indexed", notes)
        self.assertIn("unverified", notes)

    def test_formatting_links_use_site_relative_patterns(self):
        title = self.fmt("CustomersV1.Title.column.json")
        hrefs = [c["attributes"]["href"] for c in title["children"]]
        self.assertTrue(hrefs[0].startswith("=@currentWeb + '/Lists/CustomersV1/DispForm.aspx?ID=' + [$ID]"))
        self.assertIn("FilterField1=CustomerCode&FilterValue1=' + [$CustomerId]", hrefs[1])
        self.assertIn("/Lists/Properties/AllItems.aspx", hrefs[2])
        blob = "".join(self.files.values())
        for bad in (".sharepoint.com", "nojimak", "http://"):
            self.assertNotIn(bad, blob.replace(generate.SCHEMA_URL, "").replace(generate.BOARD_SCHEMA_URL, ""))

    def test_workhistory_views_unify_id_to_property_code_and_define_progress_board(self):
        wh = next(e for e in self.views["lists"] if e["list"] == "WorkHistory")["views"]
        by_name = {v["name"]: v for v in wh}
        self.assertNotIn("工事状況別ボード", by_name)
        self.assertIn("進捗管理ボード", by_name)
        self.assertIn("引渡し年度別", by_name)
        for name, view in by_name.items():
            self.assertNotIn("WorkId", view["fields"], name)
            self.assertIn("Property", view["fields"], name)
        board = by_name["進捗管理ボード"]
        self.assertEqual("board", board["viewType"])
        self.assertTrue(board["isPublic"])
        self.assertFalse(board["isDefaultCandidate"])
        self.assertIsNone(board["groupBy"])
        self.assertNotIn("<GroupBy", board["caml"])
        self.assertEqual([{"field": "StartDate", "ascending": True}], board["orderBy"])
        self.assertEqual("view_formatting/WorkHistory.ProgressBoard.board.json", board["viewFormatting"])
        self.assertIn("CustomerCode", board["fields"])
        self.assertIn("Customer", board["fields"])
        self.assertEqual(["Title", "CustomerCode", "Customer", "Property", "PropertyCode", "WorkType", "Amount", "AssignedTo", "StartDate", "CompletedOn", "WorkStatus"], board["fields"])
        fiscal = by_name["引渡し年度別"]
        self.assertEqual(("board", "CompletionFiscalYear"), (fiscal["viewType"], fiscal["groupBy"]))
        self.assertEqual([{"field": "CompletedOn", "ascending": False}], fiscal["orderBy"])
        self.assertIn('<Eq><FieldRef Name="WorkStatus"/><Value Type="Text">引き渡し</Value></Eq>', fiscal["caml"])

    def test_property_code_column_formatting_lookup_and_injection_guard(self):
        doc = self.fmt("WorkHistory.PropertyCode.column.json")
        self.assertEqual(generate.SCHEMA_URL, doc["$schema"])
        self.assertEqual("a", doc["elmType"])
        self.assertEqual("@currentField", doc["txtContent"])
        self.assertEqual("_blank", doc["attributes"]["target"])
        self.assertEqual("noopener noreferrer", doc["attributes"]["rel"])
        href = doc["attributes"]["href"]
        disp = doc["style"]["display"]
        web = "/sites/crm"
        ctx = {"@currentWeb": web, "@currentField": "B0001", "[$Property.lookupId]": 42, "[$Property.lookupValue]": "B0001"}
        self.assertEqual("/sites/crm/Lists/Properties/DispForm.aspx?ID=42", eval_sp_expr(href, ctx))
        self.assertEqual("inline", eval_sp_expr(disp, ctx))
        ctx_no_lkp = {"@currentWeb": web, "@currentField": "B0001", "[$Property.lookupId]": 0, "[$Property.lookupValue]": ""}
        url = eval_sp_expr(href, ctx_no_lkp)
        self.assertEqual("/sites/crm/Lists/Properties/AllItems.aspx?FilterField1=PropertyId&FilterValue1=B0001&FilterType1=Text", url)
        qs = parse_qs(urlsplit(url).query)
        self.assertEqual({"FilterField1": ["PropertyId"], "FilterValue1": ["B0001"], "FilterType1": ["Text"]}, qs)
        ctx_mismatch = {"@currentWeb": web, "@currentField": "B0001", "[$Property.lookupId]": 99, "[$Property.lookupValue]": "B9999"}
        self.assertEqual("/sites/crm/Lists/Properties/AllItems.aspx?FilterField1=PropertyId&FilterValue1=B0001&FilterType1=Text",
                         eval_sp_expr(href, ctx_mismatch))
        ctx_empty = {"@currentWeb": web, "@currentField": "", "[$Property.lookupId]": 0, "[$Property.lookupValue]": ""}
        self.assertEqual("none", eval_sp_expr(disp, ctx_empty))
        self.assertEqual("/sites/crm/Lists/Properties/AllItems.aspx", eval_sp_expr(href, ctx_empty))
        for ch in generate.UNSAFE_QUERY_CHARS:
            with self.subTest(ch=ch):
                bad = "B0001" + ch + "Injected=1"
                ctx_bad = {"@currentWeb": web, "@currentField": bad, "[$Property.lookupId]": 0, "[$Property.lookupValue]": ""}
                self.assertEqual("/sites/crm/Lists/Properties/AllItems.aspx", eval_sp_expr(href, ctx_bad))

    def test_progress_board_formatting_card_links_and_safety(self):
        doc = self.vfmt("WorkHistory.ProgressBoard.board.json")
        self.assertEqual(generate.BOARD_SCHEMA_URL, doc["$schema"])
        self.assertFalse(doc["hideSelection"])
        self.assertNotIn("WorkId", json.dumps(doc, ensure_ascii=False))
        links = [n for n in _walk_nodes(doc["formatter"]) if n.get("elmType") == "a"]
        self.assertEqual(2, len(links))
        by_txt = {n["txtContent"]: n for n in links}
        self.assertEqual({"[$PropertyCode]", "[$CustomerCode]"}, set(by_txt))
        for ref, node in by_txt.items():
            self.assertEqual("relative", node["style"]["position"], ref)
            self.assertEqual("2", node["style"]["z-index"], ref)
            self.assertEqual("_blank", node["attributes"]["target"], ref)
            self.assertEqual("noopener noreferrer", node["attributes"]["rel"], ref)
        web = "/sites/crm"
        base_ctx = {
            "@currentWeb": web,
            "[$Title]": "外壁塗装(架空)",
            "[$PropertyCode]": "B0001",
            "[$Property.lookupId]": 12,
            "[$Property.lookupValue]": "B0001",
            "[$CustomerCode]": "C1001",
            "[$Customer.lookupId]": 7,
            "[$Customer.lookupValue]": "C1001",
            "[$WorkType]": "外壁・屋根",
            "[$Amount]": 1000000,
            "[$AssignedTo]": "担当A",
            "[$StartDate]": "2026-10-01T00:00:00Z",
            "[$CompletedOn]": "",
        }
        self.assertEqual("/sites/crm/Lists/Properties/DispForm.aspx?ID=12",
                         eval_sp_expr(by_txt["[$PropertyCode]"]["attributes"]["href"], base_ctx))
        self.assertEqual("/sites/crm/Lists/CustomersV1/DispForm.aspx?ID=7",
                         eval_sp_expr(by_txt["[$CustomerCode]"]["attributes"]["href"], base_ctx))
        no_lkp = dict(base_ctx, **{"[$Property.lookupId]": 0, "[$Property.lookupValue]": "",
                                   "[$Customer.lookupId]": 0, "[$Customer.lookupValue]": ""})
        self.assertEqual("/sites/crm/Lists/Properties/AllItems.aspx?FilterField1=PropertyId&FilterValue1=B0001&FilterType1=Text",
                         eval_sp_expr(by_txt["[$PropertyCode]"]["attributes"]["href"], no_lkp))
        self.assertEqual("/sites/crm/Lists/CustomersV1/AllItems.aspx?FilterField1=CustomerId&FilterValue1=C1001&FilterType1=Text",
                         eval_sp_expr(by_txt["[$CustomerCode]"]["attributes"]["href"], no_lkp))
        blank = dict(no_lkp, **{"[$PropertyCode]": "", "[$CustomerCode]": ""})
        self.assertEqual("none", eval_sp_expr(by_txt["[$PropertyCode]"]["style"]["display"], blank))
        self.assertEqual("/sites/crm/Lists/Properties/AllItems.aspx",
                         eval_sp_expr(by_txt["[$PropertyCode]"]["attributes"]["href"], blank))
        self.assertEqual("/sites/crm/Lists/CustomersV1/AllItems.aspx",
                         eval_sp_expr(by_txt["[$CustomerCode]"]["attributes"]["href"], blank))
        for ch in generate.UNSAFE_QUERY_CHARS:
            with self.subTest(ch=ch):
                inj = dict(no_lkp, **{"[$PropertyCode]": "B0001" + ch + "x", "[$CustomerCode]": "C1001" + ch + "x"})
                self.assertEqual("/sites/crm/Lists/Properties/AllItems.aspx",
                                 eval_sp_expr(by_txt["[$PropertyCode]"]["attributes"]["href"], inj))
                self.assertEqual("/sites/crm/Lists/CustomersV1/AllItems.aspx",
                                 eval_sp_expr(by_txt["[$CustomerCode]"]["attributes"]["href"], inj))

    def test_code_pattern_overrides_apply_to_column_and_board(self):
        files = generate.generate(self.inp, {
            "property_lookup_detail": "{web}/Lists/PropV2/DispForm.aspx?ID={PropertyLookupId}",
            "property_code_fallback": "{web}/Lists/PropV2/AllItems.aspx?FilterField1=PropertyId&FilterValue1={CurrentField}&FilterType1=Text",
            "customer_lookup_karte": "{web}/Lists/V1/DispForm.aspx?ID={CustomerLookupId}",
            "customer_code_fallback": "{web}/Lists/V1/AllItems.aspx?FilterField1=CustomerId&FilterValue1={CurrentField}&FilterType1=Text",
        })
        self.assertEqual([], validate.validate_generated(files, self.lists))
        pcol = json.loads(files["column_formatting/WorkHistory.PropertyCode.column.json"])
        self.assertIn("'/Lists/PropV2/'", pcol["attributes"]["href"])
        board = json.loads(files["view_formatting/WorkHistory.ProgressBoard.board.json"])
        links = {n["txtContent"]: n["attributes"]["href"]
                 for n in _walk_nodes(board["formatter"]) if n.get("elmType") == "a"}
        self.assertIn("'/Lists/PropV2/'", links["[$PropertyCode]"])
        self.assertIn("'/Lists/V1/'", links["[$CustomerCode]"])

    def test_pattern_is_a_parameter(self):
        files = generate.generate(self.inp, {"customer_karte": "{web}/SitePages/Karte.aspx?cid={CustomerId}"})
        title = json.loads(files["column_formatting/CustomersV1.Title.column.json"])
        self.assertEqual("=@currentWeb + '/SitePages/Karte.aspx?cid=' + [$CustomerId]",
                         title["children"][0]["attributes"]["href"])
        self.assertEqual([], validate.validate_generated(files, self.lists))

    def test_customers_v1_customer_id_column_formatting_and_guards(self):
        doc = self.fmt("CustomersV1.CustomerId.column.json")
        self.assertEqual(generate.SCHEMA_URL, doc["$schema"])
        self.assertEqual("div", doc["elmType"])
        self.assertEqual("=if(@currentField == '', 'none', 'flex')", doc["style"]["display"])
        self.assertEqual("center", doc["style"]["align-items"])
        children = doc["children"]
        self.assertEqual(5, len(children))
        self.assertEqual(["@currentField", "物件", "工事", "商談", "ｱﾌﾀｰ"], [c["txtContent"] for c in children])
        for ch in children:
            self.assertEqual("a", ch["elmType"])
            self.assertEqual("_blank", ch["attributes"]["target"])
            self.assertEqual("noopener noreferrer", ch["attributes"]["rel"])
            self.assertEqual("ms-fontColor-themePrimary", ch["attributes"]["class"])
        self.assertEqual("underline", children[0]["style"]["text-decoration"])

        web = "/sites/crm"
        ctx = {"@currentWeb": web, "@currentField": "C1001", "[$ID]": 42, "[$Title]": "ノジマ太郎"}
        self.assertEqual("flex", eval_sp_expr(doc["style"]["display"], ctx))
        self.assertEqual("/sites/crm/Lists/CustomersV1/DispForm.aspx?ID=42",
                         eval_sp_expr(children[0]["attributes"]["href"], ctx))
        expected_lists = [
            (1, "Properties"),
            (2, "WorkHistory"),
            (3, "Opportunities"),
            (4, "AfterService"),
        ]
        for idx, list_url in expected_lists:
            href = children[idx]["attributes"]["href"]
            u = eval_sp_expr(href, ctx)
            self.assertEqual(
                f"{web}/Lists/{list_url}/AllItems.aspx?FilterField1=CustomerCode&FilterValue1=C1001&FilterType1=Text",
                u,
            )
            self.assertEqual(
                {"FilterField1": ["CustomerCode"], "FilterValue1": ["C1001"], "FilterType1": ["Text"]},
                parse_qs(urlsplit(u).query),
            )

        ctx_empty = {"@currentWeb": web, "@currentField": "", "[$ID]": 42, "[$Title]": ""}
        self.assertEqual("none", eval_sp_expr(doc["style"]["display"], ctx_empty))
        for idx, list_url in expected_lists:
            u = eval_sp_expr(children[idx]["attributes"]["href"], ctx_empty)
            self.assertEqual(f"{web}/Lists/{list_url}/AllItems.aspx", u)

        for bad_ch in generate.UNSAFE_QUERY_CHARS:
            with self.subTest(ch=bad_ch):
                ctx_bad = {"@currentWeb": web, "@currentField": "C1001" + bad_ch + "Injected=1",
                           "[$ID]": 42, "[$Title]": "ノジマ太郎"}
                for idx, list_url in expected_lists:
                    u = eval_sp_expr(children[idx]["attributes"]["href"], ctx_bad)
                    self.assertEqual(f"{web}/Lists/{list_url}/AllItems.aspx", u)
                    parsed = urlsplit(u)
                    self.assertEqual("", parsed.query)
                    self.assertEqual("", parsed.fragment)

    def test_customers_v1_customer_id_sandbox_pattern_overrides_and_title_guard(self):
        sandbox_files = generate.generate(self.inp, {
            "customer_karte": "{web}/Lists/V1/DispForm.aspx?ID={ItemId}",
            "customer_id_to_properties": "{web}/Lists/List/AllItems.aspx?FilterField1=CustomerCode&FilterValue1={CurrentField}&FilterType1=Text",
            "customer_id_to_work": "{web}/Lists/List1/AllItems.aspx?FilterField1=CustomerCode&FilterValue1={CurrentField}&FilterType1=Text",
            "customer_id_to_opportunities": "{web}/Lists/Opportunities/AllItems.aspx?FilterField1=CustomerLookup&FilterValue1={Title}&FilterType1=Lookup",
            "customer_id_to_after_service": "{web}/Lists/AfterCare/AllItems.aspx?FilterField1=CustomerCode&FilterValue1={CurrentField}&FilterType1=Text",
        })
        self.assertEqual([], validate.validate_generated(sandbox_files, self.lists))
        doc = json.loads(sandbox_files["column_formatting/CustomersV1.CustomerId.column.json"])
        ch = doc["children"]
        web = "/sites/nojima-crm-sandbox"
        ctx = {"@currentWeb": web, "@currentField": "C1001", "[$ID]": 15, "[$Title]": "株式会社ノジマ"}
        self.assertEqual(f"{web}/Lists/V1/DispForm.aspx?ID=15", eval_sp_expr(ch[0]["attributes"]["href"], ctx))
        self.assertEqual(
            f"{web}/Lists/List/AllItems.aspx?FilterField1=CustomerCode&FilterValue1=C1001&FilterType1=Text",
            eval_sp_expr(ch[1]["attributes"]["href"], ctx),
        )
        self.assertEqual(
            f"{web}/Lists/List1/AllItems.aspx?FilterField1=CustomerCode&FilterValue1=C1001&FilterType1=Text",
            eval_sp_expr(ch[2]["attributes"]["href"], ctx),
        )
        opp_u = eval_sp_expr(ch[3]["attributes"]["href"], ctx)
        self.assertEqual(
            f"{web}/Lists/Opportunities/AllItems.aspx?FilterField1=CustomerLookup&FilterValue1=株式会社ノジマ&FilterType1=Lookup",
            opp_u,
        )
        self.assertEqual(
            f"{web}/Lists/AfterCare/AllItems.aspx?FilterField1=CustomerCode&FilterValue1=C1001&FilterType1=Text",
            eval_sp_expr(ch[4]["attributes"]["href"], ctx),
        )
        self.assertEqual(
            f"{web}/Lists/AfterCare/AllItems.aspx",
            eval_sp_expr(ch[4]["attributes"]["href"], {**ctx, "@currentField": "C1001&x=1"}),
        )
        self.assertEqual(
            {"FilterField1": ["CustomerLookup"], "FilterValue1": ["株式会社ノジマ"], "FilterType1": ["Lookup"]},
            parse_qs(urlsplit(opp_u).query),
        )

        # Unsafe/empty Title falls back to unfiltered Opportunities AllItems.aspx
        self.assertEqual(
            f"{web}/Lists/Opportunities/AllItems.aspx",
            eval_sp_expr(ch[3]["attributes"]["href"], {**ctx, "[$Title]": ""}),
        )
        for bad_ch in generate.UNSAFE_QUERY_CHARS:
            with self.subTest(title_ch=bad_ch):
                u = eval_sp_expr(ch[3]["attributes"]["href"], {**ctx, "[$Title]": "顧客" + bad_ch + "Injected=1"})
                self.assertEqual(f"{web}/Lists/Opportunities/AllItems.aspx", u)
                self.assertEqual("", urlsplit(u).query)
                self.assertEqual("", urlsplit(u).fragment)

        # Static override without placeholder works and validates
        static_files = generate.generate(self.inp, {
            "customer_id_to_opportunities": "{web}/Lists/Opportunities/AllItems.aspx",
        })
        self.assertEqual([], validate.validate_generated(static_files, self.lists))
        static_doc = json.loads(static_files["column_formatting/CustomersV1.CustomerId.column.json"])
        self.assertEqual(
            f"{web}/Lists/Opportunities/AllItems.aspx",
            eval_sp_expr(static_doc["children"][3]["attributes"]["href"], ctx),
        )

        # Combined {CurrentField} + {Title} override guards both values and validates
        both_files = generate.generate(self.inp, {
            "customer_id_to_opportunities": "{web}/Lists/Opportunities/AllItems.aspx?FilterField1=CustomerCode&FilterValue1={CurrentField}&FilterField2=CustomerLookup&FilterValue2={Title}",
        })
        self.assertEqual([], validate.validate_generated(both_files, self.lists))
        both_href = json.loads(both_files["column_formatting/CustomersV1.CustomerId.column.json"])["children"][3]["attributes"]["href"]
        self.assertEqual(
            f"{web}/Lists/Opportunities/AllItems.aspx?FilterField1=CustomerCode&FilterValue1=C1001&FilterField2=CustomerLookup&FilterValue2=株式会社ノジマ",
            eval_sp_expr(both_href, ctx),
        )
        self.assertEqual(
            f"{web}/Lists/Opportunities/AllItems.aspx",
            eval_sp_expr(both_href, {**ctx, "[$Title]": "悪意&x=1"}),
        )
        self.assertEqual(
            f"{web}/Lists/Opportunities/AllItems.aspx",
            eval_sp_expr(both_href, {**ctx, "@currentField": "C1001&x=1"}),
        )

    def test_customer_code_column_formatting_unified_across_properties_and_workhistory(self):
        prop_fmt = self.fmt("Properties.CustomerCode.column.json")
        work_fmt = self.fmt("WorkHistory.CustomerCode.column.json")
        self.assertEqual(prop_fmt, work_fmt)
        self.assertEqual("a", prop_fmt["elmType"])
        self.assertEqual("@currentField", prop_fmt["txtContent"])
        self.assertEqual("_blank", prop_fmt["attributes"]["target"])
        self.assertEqual("ms-fontColor-themePrimary", prop_fmt["attributes"]["class"])
        self.assertEqual({"text-decoration": "underline"}, prop_fmt["style"])
        href = prop_fmt["attributes"]["href"]
        self.assertTrue(href.startswith("=@currentWeb + '/Lists/CustomersV1/'"))
        self.assertIn("[$Customer.lookupId]", href)
        self.assertIn("[$Customer.lookupValue] == @currentField", href)
        self.assertIn("DispForm.aspx?ID=", href)
        self.assertIn("AllItems.aspx?FilterField1=CustomerId&FilterValue1=' + @currentField + '&FilterType1=Text'", href)
        self.assertIn("indexOf(@currentField, '&') == -1", href)
        self.assertIn("'AllItems.aspx'", href)
        # Sandbox URL override (/Lists/V1/) works via --pattern and still validates
        sandbox_files = generate.generate(self.inp, {
            "customer_lookup_karte": "{web}/Lists/V1/DispForm.aspx?ID={CustomerLookupId}",
            "customer_code_fallback": "{web}/Lists/V1/AllItems.aspx?FilterField1=CustomerId&FilterValue1={CurrentField}&FilterType1=Text",
        })
        sb_href = json.loads(sandbox_files["column_formatting/Properties.CustomerCode.column.json"])["attributes"]["href"]
        self.assertTrue(sb_href.startswith("=@currentWeb + '/Lists/V1/'"))
        self.assertEqual([], validate.validate_generated(sandbox_files, self.lists))

    def test_customer_code_fallback_guards_against_query_injection(self):
        href = self.fmt("Properties.CustomerCode.column.json")["attributes"]["href"]
        web = "https://tenant.example/sites/crm"
        base_ctx = {
            "@currentWeb": web,
            "[$Customer.lookupId]": 0,
            "[$Customer.lookupValue]": "",
        }
        # 1. Lookup match -> DispForm with numeric lookupId (never interpolates @currentField)
        url = eval_sp_expr(href, {
            "@currentWeb": web,
            "@currentField": "C1001",
            "[$Customer.lookupId]": 42,
            "[$Customer.lookupValue]": "C1001",
        })
        self.assertEqual(web + "/Lists/CustomersV1/DispForm.aspx?ID=42", url)
        # Even if lookup value somehow contains special chars, DispForm uses lookupId only
        url_matched_special = eval_sp_expr(href, {
            "@currentWeb": web,
            "@currentField": "C1001&FilterField2=x",
            "[$Customer.lookupId]": 42,
            "[$Customer.lookupValue]": "C1001&FilterField2=x",
        })
        self.assertEqual(web + "/Lists/CustomersV1/DispForm.aspx?ID=42", url_matched_special)
        # 2. Safe code without Lookup match (or mismatched Lookup) -> filtered AllItems
        for ctx_over in (
            {"@currentField": "C1001"},
            {"@currentField": "C1001", "[$Customer.lookupId]": 42, "[$Customer.lookupValue]": "C9999"},
        ):
            u = eval_sp_expr(href, {**base_ctx, **ctx_over})
            self.assertEqual(
                web + "/Lists/CustomersV1/AllItems.aspx?FilterField1=CustomerId&FilterValue1=C1001&FilterType1=Text",
                u,
            )
            parsed = urlsplit(u)
            self.assertEqual(
                {"FilterField1": ["CustomerId"], "FilterValue1": ["C1001"], "FilterType1": ["Text"]},
                parse_qs(parsed.query),
            )
        # 3. Query-injection / unsafe metacharacters / empty value -> safe unfiltered AllItems.aspx
        unsafe_values = [
            "C1001&FilterField2=x",
            "C1001&FilterField2=Title&FilterValue2=evil",
            "C1001#fragment",
            "C1001?extra=1",
            "C1001%26FilterField2=x",
            "C1001=1",
            "C1001+extra",
            "C1001/../../Other",
            "C1001\\evil",
            "C1001 evil",
            "",
        ]
        safe_url = web + "/Lists/CustomersV1/AllItems.aspx"
        for bad in unsafe_values:
            with self.subTest(bad=bad):
                u = eval_sp_expr(href, {**base_ctx, "@currentField": bad})
                self.assertEqual(safe_url, u)
                parsed = urlsplit(u)
                self.assertEqual("", parsed.query)
                self.assertEqual("", parsed.fragment)
        # 4. Sandbox --pattern override (/Lists/V1/) falls back to /Lists/V1/AllItems.aspx on unsafe input
        sandbox_files = generate.generate(self.inp, {
            "customer_lookup_karte": "{web}/Lists/V1/DispForm.aspx?ID={CustomerLookupId}",
            "customer_code_fallback": "{web}/Lists/V1/AllItems.aspx?FilterField1=CustomerId&FilterValue1={CurrentField}&FilterType1=Text",
        })
        sb_href = json.loads(sandbox_files["column_formatting/Properties.CustomerCode.column.json"])["attributes"]["href"]
        self.assertEqual(
            web + "/Lists/V1/AllItems.aspx?FilterField1=CustomerId&FilterValue1=C1001&FilterType1=Text",
            eval_sp_expr(sb_href, {**base_ctx, "@currentField": "C1001"}),
        )
        self.assertEqual(
            web + "/Lists/V1/AllItems.aspx",
            eval_sp_expr(sb_href, {**base_ctx, "@currentField": "C1001&FilterField2=x"}),
        )
        # 5. Fallback pattern without {CurrentField} still works and validates
        static_files = generate.generate(self.inp, {
            "customer_code_fallback": "{web}/Lists/CustomersV1/AllItems.aspx",
        })
        static_href = json.loads(static_files["column_formatting/Properties.CustomerCode.column.json"])["attributes"]["href"]
        self.assertEqual(
            web + "/Lists/CustomersV1/AllItems.aspx",
            eval_sp_expr(static_href, {**base_ctx, "@currentField": "C1001&FilterField2=x"}),
        )
        self.assertEqual([], validate.validate_generated(static_files, self.lists))

    def test_properties_property_id_column_formatting_and_guards(self):
        doc = self.fmt("Properties.PropertyId.column.json")
        self.assertEqual(generate.SCHEMA_URL, doc["$schema"])
        self.assertEqual("div", doc["elmType"])
        self.assertEqual("=if(@currentField == '', 'none', 'flex')", doc["style"]["display"])
        children = doc["children"]
        self.assertEqual(3, len(children))
        self.assertEqual(["@currentField", "工事", "ｱﾌﾀｰ"], [c["txtContent"] for c in children])
        for ch in children:
            self.assertEqual("a", ch["elmType"])
            self.assertEqual("_blank", ch["attributes"]["target"])
            self.assertEqual("noopener noreferrer", ch["attributes"]["rel"])
            self.assertEqual("ms-fontColor-themePrimary", ch["attributes"]["class"])
        self.assertEqual("underline", children[0]["style"]["text-decoration"])
        self.assertEqual("600", children[0]["style"]["font-weight"])

        web = "/sites/crm"
        ctx = {"@currentWeb": web, "@currentField": "B0001", "[$ID]": 77, "[$PropertyId]": "B0001"}
        self.assertEqual("flex", eval_sp_expr(doc["style"]["display"], ctx))
        self.assertEqual(f"{web}/Lists/Properties/DispForm.aspx?ID=77",
                         eval_sp_expr(children[0]["attributes"]["href"], ctx))
        for idx, list_url in ((1, "WorkHistory"), (2, "AfterService")):
            u = eval_sp_expr(children[idx]["attributes"]["href"], ctx)
            self.assertEqual(
                f"{web}/Lists/{list_url}/AllItems.aspx?FilterField1=PropertyCode&FilterValue1=B0001&FilterType1=Text",
                u,
            )
            self.assertEqual(
                {"FilterField1": ["PropertyCode"], "FilterValue1": ["B0001"], "FilterType1": ["Text"]},
                parse_qs(urlsplit(u).query),
            )

        ctx_empty = {"@currentWeb": web, "@currentField": "", "[$ID]": 77, "[$PropertyId]": ""}
        self.assertEqual("none", eval_sp_expr(doc["style"]["display"], ctx_empty))
        for idx, list_url in ((1, "WorkHistory"), (2, "AfterService")):
            self.assertEqual(f"{web}/Lists/{list_url}/AllItems.aspx",
                             eval_sp_expr(children[idx]["attributes"]["href"], ctx_empty))

        for bad_ch in generate.UNSAFE_QUERY_CHARS:
            with self.subTest(ch=bad_ch):
                ctx_bad = {"@currentWeb": web, "@currentField": "B0001" + bad_ch + "Injected=1", "[$ID]": 77}
                for idx, list_url in ((1, "WorkHistory"), (2, "AfterService")):
                    u = eval_sp_expr(children[idx]["attributes"]["href"], ctx_bad)
                    self.assertEqual(f"{web}/Lists/{list_url}/AllItems.aspx", u)
                    self.assertEqual("", urlsplit(u).query)
                    self.assertEqual("", urlsplit(u).fragment)

        # Sandbox --pattern overrides work and validate cleanly
        sb_files = generate.generate(self.inp, {
            "property_detail": "{web}/Lists/List/DispForm.aspx?ID={ItemId}",
            "property_id_to_work": "{web}/Lists/List1/AllItems.aspx?FilterField1=PropertyCode&FilterValue1={CurrentField}&FilterType1=Text",
            "property_id_to_after_service": "{web}/Lists/AfterCare/AllItems.aspx?FilterField1=PropertyCode&FilterValue1={CurrentField}&FilterType1=Text",
        })
        self.assertEqual([], validate.validate_generated(sb_files, self.lists))
        sb_ch = json.loads(sb_files["column_formatting/Properties.PropertyId.column.json"])["children"]
        self.assertEqual(f"{web}/Lists/List/DispForm.aspx?ID=77", eval_sp_expr(sb_ch[0]["attributes"]["href"], ctx))
        self.assertEqual(
            f"{web}/Lists/List1/AllItems.aspx?FilterField1=PropertyCode&FilterValue1=B0001&FilterType1=Text",
            eval_sp_expr(sb_ch[1]["attributes"]["href"], ctx),
        )
        self.assertEqual(
            f"{web}/Lists/AfterCare/AllItems.aspx?FilterField1=PropertyCode&FilterValue1=B0001&FilterType1=Text",
            eval_sp_expr(sb_ch[2]["attributes"]["href"], ctx),
        )
        self.assertEqual(
            f"{web}/Lists/AfterCare/AllItems.aspx",
            eval_sp_expr(sb_ch[2]["attributes"]["href"], {**ctx, "@currentField": "B0001&x=1"}),
        )

    def test_opportunities_opportunity_id_column_formatting_and_override(self):
        doc = self.fmt("Opportunities.OpportunityId.column.json")
        self.assertEqual(generate.SCHEMA_URL, doc["$schema"])
        self.assertEqual("a", doc["elmType"])
        self.assertEqual("@currentField", doc["txtContent"])
        self.assertEqual("_blank", doc["attributes"]["target"])
        self.assertEqual("noopener noreferrer", doc["attributes"]["rel"])
        self.assertEqual("ms-fontColor-themePrimary", doc["attributes"]["class"])
        self.assertEqual("underline", doc["style"]["text-decoration"])
        self.assertEqual("600", doc["style"]["font-weight"])

        web = "/sites/crm"
        ctx = {"@currentWeb": web, "@currentField": "OPP-0001", "[$ID]": 91, "[$OpportunityId]": "OPP-0001"}
        self.assertEqual("inline", eval_sp_expr(doc["style"]["display"], ctx))
        self.assertEqual(f"{web}/Lists/Opportunities/DispForm.aspx?ID=91",
                         eval_sp_expr(doc["attributes"]["href"], ctx))
        ctx_empty = {"@currentWeb": web, "@currentField": "", "[$ID]": 91, "[$OpportunityId]": ""}
        self.assertEqual("none", eval_sp_expr(doc["style"]["display"], ctx_empty))

        # Pattern override (including guarded {OpportunityId}) works and validates
        over_files = generate.generate(self.inp, {
            "opportunity_detail": "{web}/Lists/Deals/AllItems.aspx?FilterField1=OpportunityId&FilterValue1={OpportunityId}&FilterType1=Text",
        })
        self.assertEqual([], validate.validate_generated(over_files, self.lists))
        over_href = json.loads(over_files["column_formatting/Opportunities.OpportunityId.column.json"])["attributes"]["href"]
        self.assertEqual(
            f"{web}/Lists/Deals/AllItems.aspx?FilterField1=OpportunityId&FilterValue1=OPP-0001&FilterType1=Text",
            eval_sp_expr(over_href, ctx),
        )
        self.assertEqual(
            f"{web}/Lists/Deals/AllItems.aspx",
            eval_sp_expr(over_href, {**ctx, "[$OpportunityId]": "OPP-0001&evil=1"}),
        )

    def test_customers_v1_status_board_view_and_card_formatting(self):
        cust_views = next(e for e in self.views["lists"] if e["list"] == "CustomersV1")["views"]
        board_view = next(v for v in cust_views if v["name"] == "顧客ステータス別ボード")
        self.assertEqual("board", board_view["viewType"])
        self.assertTrue(board_view["isPublic"])
        self.assertFalse(board_view["isDefaultCandidate"])
        self.assertEqual("CustomerStatus", board_view["groupBy"])
        self.assertEqual("DedupState", board_view["safety"]["firstFilterField"])
        self.assertTrue(board_view["safety"]["firstFilterIndexed"])
        self.assertEqual("view_formatting/CustomersV1.StatusBoard.board.json", board_view["viewFormatting"])

        doc = self.vfmt("CustomersV1.StatusBoard.board.json")
        self.assertEqual(generate.BOARD_SCHEMA_URL, doc["$schema"])
        self.assertFalse(doc["hideSelection"])
        top_children = doc["formatter"]["children"]
        self.assertEqual("button", top_children[0]["elmType"])
        self.assertEqual({"action": "defaultClick"}, top_children[0]["customRowAction"])
        self.assertEqual("sp-card-defaultClickButton", top_children[0]["attributes"]["class"])

        links = [n for n in _walk_nodes(doc["formatter"]) if n.get("elmType") == "a"]
        self.assertEqual(1, len(links))
        cid_link = links[0]
        self.assertEqual("[$CustomerId]", cid_link["txtContent"])
        self.assertEqual("relative", cid_link["style"]["position"])
        self.assertEqual("2", cid_link["style"]["z-index"])
        self.assertEqual("_blank", cid_link["attributes"]["target"])
        self.assertEqual("noopener noreferrer", cid_link["attributes"]["rel"])

        web = "/sites/crm"
        ctx = {"@currentWeb": web, "[$ID]": 18, "[$CustomerId]": "C1001"}
        self.assertEqual(f"{web}/Lists/CustomersV1/DispForm.aspx?ID=18",
                         eval_sp_expr(cid_link["attributes"]["href"], ctx))
        self.assertEqual("inline", eval_sp_expr(cid_link["style"]["display"], ctx))
        self.assertEqual("none", eval_sp_expr(cid_link["style"]["display"], {**ctx, "[$CustomerId]": ""}))

        # Sandbox --pattern override for customer_karte applies to status board too
        sb_files = generate.generate(self.inp, {"customer_karte": "{web}/Lists/V1/DispForm.aspx?ID={ItemId}"})
        self.assertEqual([], validate.validate_generated(sb_files, self.lists))
        sb_doc = json.loads(sb_files["view_formatting/CustomersV1.StatusBoard.board.json"])
        sb_link = next(n for n in _walk_nodes(sb_doc["formatter"]) if n.get("elmType") == "a")
        self.assertEqual(f"{web}/Lists/V1/DispForm.aspx?ID=18", eval_sp_expr(sb_link["attributes"]["href"], ctx))

    def test_opportunities_sales_phase_board_view_and_card_formatting(self):
        opp_views = next(e for e in self.views["lists"] if e["list"] == "Opportunities")["views"]
        board_view = next(v for v in opp_views if v["name"] == "営業フェーズ別ボード")
        self.assertEqual("board", board_view["viewType"])
        self.assertTrue(board_view["isPublic"])
        self.assertFalse(board_view["isDefaultCandidate"])
        self.assertEqual("Phase", board_view["groupBy"])
        self.assertEqual("Outcome", board_view["safety"]["firstFilterField"])
        self.assertTrue(board_view["safety"]["firstFilterIndexed"])
        self.assertNotIn("<Neq", board_view["caml"])
        self.assertEqual("view_formatting/Opportunities.SalesPhaseBoard.board.json", board_view["viewFormatting"])

        doc = self.vfmt("Opportunities.SalesPhaseBoard.board.json")
        self.assertEqual(generate.BOARD_SCHEMA_URL, doc["$schema"])
        self.assertFalse(doc["hideSelection"])
        top_children = doc["formatter"]["children"]
        self.assertEqual("button", top_children[0]["elmType"])
        self.assertEqual({"action": "defaultClick"}, top_children[0]["customRowAction"])
        self.assertEqual("sp-card-defaultClickButton", top_children[0]["attributes"]["class"])

        links = [n for n in _walk_nodes(doc["formatter"]) if n.get("elmType") == "a"]
        self.assertEqual(2, len(links))
        by_txt = {n["txtContent"]: n for n in links}
        self.assertEqual({"[$OpportunityId]", "[$CustomerCode]"}, set(by_txt))
        for ref, node in by_txt.items():
            self.assertEqual("relative", node["style"]["position"], ref)
            self.assertEqual("2", node["style"]["z-index"], ref)
            self.assertEqual("_blank", node["attributes"]["target"], ref)
            self.assertEqual("noopener noreferrer", node["attributes"]["rel"], ref)

        web = "/sites/crm"
        base_ctx = {
            "@currentWeb": web,
            "[$ID]": 33,
            "[$OpportunityId]": "OPP-0001",
            "[$CustomerCode]": "C1001",
            "[$CustomerId.lookupId]": 12,
            "[$CustomerId.lookupValue]": "C1001",
        }
        self.assertEqual(f"{web}/Lists/Opportunities/DispForm.aspx?ID=33",
                         eval_sp_expr(by_txt["[$OpportunityId]"]["attributes"]["href"], base_ctx))
        self.assertEqual(f"{web}/Lists/CustomersV1/DispForm.aspx?ID=12",
                         eval_sp_expr(by_txt["[$CustomerCode]"]["attributes"]["href"], base_ctx))
        no_lkp = dict(base_ctx, **{"[$CustomerId.lookupId]": 0, "[$CustomerId.lookupValue]": ""})
        self.assertEqual(
            f"{web}/Lists/CustomersV1/AllItems.aspx?FilterField1=CustomerId&FilterValue1=C1001&FilterType1=Text",
            eval_sp_expr(by_txt["[$CustomerCode]"]["attributes"]["href"], no_lkp),
        )
        mismatch = dict(base_ctx, **{"[$CustomerId.lookupId]": 99, "[$CustomerId.lookupValue]": "C9999"})
        self.assertEqual(
            f"{web}/Lists/CustomersV1/AllItems.aspx?FilterField1=CustomerId&FilterValue1=C1001&FilterType1=Text",
            eval_sp_expr(by_txt["[$CustomerCode]"]["attributes"]["href"], mismatch),
        )
        blank = dict(no_lkp, **{"[$OpportunityId]": "", "[$CustomerCode]": ""})
        self.assertEqual("none", eval_sp_expr(by_txt["[$OpportunityId]"]["style"]["display"], blank))
        self.assertEqual("none", eval_sp_expr(by_txt["[$CustomerCode]"]["style"]["display"], blank))
        self.assertEqual(f"{web}/Lists/CustomersV1/AllItems.aspx",
                         eval_sp_expr(by_txt["[$CustomerCode]"]["attributes"]["href"], blank))
        for ch in generate.UNSAFE_QUERY_CHARS:
            with self.subTest(ch=ch):
                inj = dict(no_lkp, **{"[$CustomerCode]": "C1001" + ch + "x"})
                self.assertEqual(f"{web}/Lists/CustomersV1/AllItems.aspx",
                                 eval_sp_expr(by_txt["[$CustomerCode]"]["attributes"]["href"], inj))

        # Sandbox --pattern overrides (/Lists/V1/) work and validate cleanly
        sb_files = generate.generate(self.inp, {
            "opportunity_customer_lookup": "{web}/Lists/V1/DispForm.aspx?ID={OppCustomerLookupId}",
            "customer_code_fallback": "{web}/Lists/V1/AllItems.aspx?FilterField1=CustomerId&FilterValue1={CurrentField}&FilterType1=Text",
        })
        self.assertEqual([], validate.validate_generated(sb_files, self.lists))
        sb_board = json.loads(sb_files["view_formatting/Opportunities.SalesPhaseBoard.board.json"])
        sb_links = {n["txtContent"]: n["attributes"]["href"]
                    for n in _walk_nodes(sb_board["formatter"]) if n.get("elmType") == "a"}
        self.assertEqual(f"{web}/Lists/V1/DispForm.aspx?ID=12", eval_sp_expr(sb_links["[$CustomerCode]"], base_ctx))
        self.assertEqual(
            f"{web}/Lists/V1/AllItems.aspx?FilterField1=CustomerId&FilterValue1=C1001&FilterType1=Text",
            eval_sp_expr(sb_links["[$CustomerCode]"], no_lkp),
        )
        self.assertEqual(
            f"{web}/Lists/V1/AllItems.aspx",
            eval_sp_expr(sb_links["[$CustomerCode]"], {**no_lkp, "[$CustomerCode]": "C1001&evil=1"}),
        )

    def test_properties_age_band_board_view(self):
        props = next(e for e in self.views["lists"] if e["list"] == "Properties")["views"]
        board = next(v for v in props if v["name"] == "築年帯別ボード")
        self.assertFalse(board["isDefaultCandidate"])
        self.assertEqual("board", board["viewType"])
        self.assertTrue(board["isPublic"])
        self.assertEqual("BuiltAgeBand", board["groupBy"])
        self.assertEqual([], board["filters"])
        self.assertTrue(board["safety"]["groupByIndexed"])
        self.assertNotIn("<Neq", board["caml"])
        self.assertIn("BuiltAgeBand", board["fields"])
        self.assertIn("CustomerCode", board["fields"])

    def test_generator_has_no_apply_or_network_code(self):
        banned = ("import socket", "urllib", "http.client", "requests", "subprocess", "Connect-PnP",
                  "Add-PnP", "Invoke-", "os.system", "import ssl", "smtplib")
        for path in (PKG / "generate.py", PKG / "validate.py"):
            text = path.read_text(encoding="utf-8")
            for word in banned:
                with self.subTest(file=path.name, word=word):
                    self.assertNotIn(word, text)


class PatternNegativeTests(Base):
    def test_absolute_url_rejected(self):
        for tpl in ("https://contoso.sharepoint.com/sites/x/Lists/A?ID={ItemId}",
                    "{web}/x?u=https://evil.example/", "/Lists/CustomersV1/DispForm.aspx?ID={ItemId}",
                    "{web}/x?javascript:alert(1)", "{web}/x y", "{web}/a.sharepoint.com"):
            with self.subTest(tpl=tpl), self.assertRaises(generate.GenError):
                generate.generate(self.inp, {"customer_karte": tpl})

    def test_unknown_placeholder_and_name_rejected(self):
        with self.assertRaises(generate.GenError):
            generate.generate(self.inp, {"customer_karte": "{web}/x?{Nope}"})
        with self.assertRaises(generate.GenError):
            generate.generate(self.inp, {"not_a_pattern": "{web}/x"})
        with self.assertRaises(generate.GenError):
            generate.generate(self.inp, {"customer_karte": "{web}/x?{ItemId"})

    def test_placeholder_needing_missing_column_rejected(self):
        # CustomerId placeholder used in a pattern whose context list lacks that column
        inp = copy.deepcopy(self.inp)
        inp["lists"]["CustomersV1"]["fields"] = [f for f in inp["lists"]["CustomersV1"]["fields"]
                                                 if f["internalName"] != "CustomerId"]
        with self.assertRaises(generate.GenError):
            generate.generate(inp)

    def test_quote_in_pattern_is_escaped_not_injected(self):
        files = generate.generate(self.inp, {"customer_karte": "{web}/x?a=b'c&id={ItemId}"})
        href = json.loads(files["column_formatting/CustomersV1.Title.column.json"])["children"][0]["attributes"]["href"]
        self.assertIn("b\\'c", href)
        self.assertEqual([], validate.validate_generated(files, self.lists))

    def test_missing_inputs_fail_closed(self):
        with self.assertRaises(generate.GenError):
            generate.load_inputs(HERE / "absent.json", FIX_SPEC)
        with self.assertRaises(generate.GenError):
            generate.load_inputs(FIX_SCHEMA, HERE / "absent")

    def test_spec_list_not_in_schema_rejected(self):
        inp = copy.deepcopy(self.inp)
        del inp["lists"]["Properties"]
        with self.assertRaises(generate.GenError):
            generate.generate(inp)


class ViewValidatorNegativeTests(Base):
    def mutate(self, fn):
        doc = copy.deepcopy(self.views)
        fn(doc["lists"][0]["views"][0], doc)
        return self.errs_views(doc)

    def has(self, errs, text):
        self.assertTrue(any(text in e for e in errs), errs)

    def test_unknown_column_in_fields_filter_order_group(self):
        self.has(self.mutate(lambda v, d: v["fields"].append("Nope")), "unknown column Nope")
        self.has(self.mutate(lambda v, d: v["filters"].append({"field": "Nope", "op": "Eq", "value": "x"})), "unknown column")
        self.has(self.mutate(lambda v, d: v["orderBy"].append({"field": "Nope"})), "orderBy uses an unknown column")
        self.has(self.mutate(lambda v, d: v.__setitem__("groupBy", "Nope")), "groupBy uses an unknown column")

    def test_caml_with_unknown_column_or_broken_xml(self):
        self.has(self.mutate(lambda v, d: v.__setitem__("caml", '<OrderBy><FieldRef Name="Nope"/></OrderBy>')),
                 "caml references unknown column")
        self.has(self.mutate(lambda v, d: v.__setitem__("caml", "<Where><Eq>")), "not well-formed")

    def test_first_filter_not_indexed_or_not_indexable_op(self):
        self.has(self.mutate(lambda v, d: v["filters"].__setitem__(0, {"field": "LastContactOn", "op": "Eq", "value": "x"})),
                 "not indexed")
        self.has(self.mutate(lambda v, d: v["filters"].__setitem__(0, {"field": "DedupState", "op": "Neq", "value": "通常"})),
                 "cannot use an index")

    def test_row_limit_bounds_and_type(self):
        for bad in (0, 5001, "100", True, None):
            with self.subTest(bad=bad):
                self.has(self.mutate(lambda v, d: v.__setitem__("rowLimit", bad)), "rowLimit")

    def test_bad_op_choice_value_and_missing_value(self):
        self.has(self.mutate(lambda v, d: v["filters"][0].__setitem__("op", "Like")), "unsupported op")
        self.has(self.mutate(lambda v, d: v["filters"][0].__setitem__("value", "存在しない")), "choices")
        self.has(self.mutate(lambda v, d: v["filters"][0].pop("value")), "no value")

    def test_too_many_lookup_columns(self):
        inp = copy.deepcopy(self.inp["lists"])
        inp["Properties"]["fields"] += [{"internalName": "L%d" % i, "type": "Lookup", "indexed": False} for i in range(13)]
        doc = copy.deepcopy(self.views)
        p = next(e for e in doc["lists"] if e["list"] == "Properties")["views"][0]
        p["fields"] += ["L%d" % i for i in range(13)]
        self.has(validate.validate_views(doc, inp), "lookup/person columns exceed")

    def test_structure_errors(self):
        self.assertTrue(self.errs_views({}))
        self.assertTrue(self.errs_views({"lists": []}))
        self.has(self.mutate(lambda v, d: d["lists"][0].__setitem__("list", "Nope")), "unknown list")
        self.has(self.mutate(lambda v, d: v.__setitem__("fields", [])), "non-empty array")
        self.has(self.mutate(lambda v, d: d["lists"][0]["views"].append(copy.deepcopy(v))), "duplicate name")
        self.has(self.mutate(lambda v, d: v.__setitem__("status", "verified")), "unverified")


class FormatValidatorNegativeTests(Base):
    def check(self, mutate, list_name="CustomersV1", name="CustomersV1.Title.column.json"):
        doc = copy.deepcopy(self.fmt(name))
        mutate(doc)
        return validate.validate_format(name, doc, self.lists, list_name)

    def has(self, errs, text):
        self.assertTrue(any(text in e for e in errs), errs)

    def test_valid_documents_pass(self):
        for name in [n for n in self.files if n.startswith("column_formatting/")]:
            entry = next(e for e in self.views["columnFormatting"] if e["file"] == name)
            self.assertEqual([], validate.validate_format(name, json.loads(self.files[name]), self.lists, entry["list"]))

    def test_unknown_field_reference(self):
        self.has(self.check(lambda d: d["children"][0].__setitem__("txtContent", "[$Nope]")), "unknown column Nope")
        self.has(self.check(lambda d: d["children"][1]["attributes"].__setitem__(
            "href", "=@currentWeb + '/x?c=' + [$Nope]")), "unknown column Nope")

    def test_bad_schema_url_elmtype_and_properties(self):
        self.has(self.check(lambda d: d.__setitem__("$schema", "https://example.invalid/x.json")), "$schema")
        self.has(self.check(lambda d: d["children"][0].__setitem__("elmType", "script")), "unsupported elmType")
        self.has(self.check(lambda d: d.__setitem__("bogus", 1)), "unsupported property")
        self.has(self.check(lambda d: d.__setitem__("children", "x")), "children must be")
        self.has(self.check(lambda d: d.__setitem__("children", [])), "children must be")
        self.has(self.check(lambda d: d.__setitem__("style", {"gap": 8})), "style must be")

    def test_event_handler_and_unknown_attribute(self):
        self.has(self.check(lambda d: d["children"][0]["attributes"].__setitem__("onclick", "x()")), "not allowed")
        self.has(self.check(lambda d: d["children"][0]["attributes"].__setitem__("data-x", "x")), "not allowed")

    def test_hard_coded_or_unsafe_urls(self):
        self.has(self.check(lambda d: d["children"][0]["attributes"].__setitem__(
            "href", "https://contoso.sharepoint.com/sites/x")), "href must be a site-relative")
        self.has(self.check(lambda d: d["children"][0]["attributes"].__setitem__(
            "href", "=@currentWeb + '/x' + 'https://evil.example'")), "absolute URL")
        self.has(self.check(lambda d: d["children"][0]["attributes"].__setitem__("href", "javascript:alert(1)")),
                 "href must be a site-relative")
        self.has(self.check(lambda d: d["children"][0]["attributes"].__setitem__("target", "_top")), "target")

    def test_expression_syntax(self):
        for bad in ("=@currentWeb + '/x", "=@currentWeb + ('/x'", "=@currentWeb + '/x')"):
            with self.subTest(bad=bad):
                self.has(self.check(lambda d: d["children"][0]["attributes"].__setitem__("href", bad)),
                         "unbalanced")
        self.has(self.check(lambda d: d["children"][0]["attributes"].__setitem__(
            "href", "=@evil + '/x'")), "unknown token @evil")
        self.has(self.check(lambda d: d["children"][0].__setitem__("txtContent", "[$Title.hack]")), "unsupported field property")
        self.has(self.check(lambda d: d["children"][0].__setitem__("txtContent", "[$Title")), "malformed")
        self.has(self.check(lambda d: d["children"][0]["attributes"].__setitem__(
            "href", "=@currentWeb + '/x?v=' + encodeURIComponent(@currentField)")),
            "unsupported expression function encodeURIComponent")

    def test_unguarded_current_field_in_href_rejected(self):
        full_guard = generate._current_field_safe_guard()
        err_marker = "outside a full indexOf guard then-branch"

        def check_href(expr):
            return self.check(
                lambda d: d["attributes"].__setitem__("href", expr),
                list_name="Properties",
                name="Properties.CustomerCode.column.json",
            )

        # 1. Unguarded concatenation of @currentField in query string (Round 1 finding) must fail validate.py
        unguarded = (
            "=@currentWeb + '/Lists/CustomersV1/' + if([$Customer.lookupId] > 0 && "
            "[$Customer.lookupValue] == @currentField, 'DispForm.aspx?ID=' + [$Customer.lookupId], "
            "'AllItems.aspx?FilterField1=CustomerId&FilterValue1=' + @currentField + '&FilterType1=Text')"
        )
        self.has(check_href(unguarded), err_marker)

        # 2. Bypass attempts placing @currentField unconditionally or outside the guarded branch
        #    while smuggling all indexOf checks into a trailing / unreachable branch (Round 2 finding)
        bypasses = {
            "unconditional_prefix_before_guard": (
                "=@currentWeb + '/Lists/CustomersV1/AllItems.aspx?FilterField1=CustomerId&FilterValue1=' "
                "+ @currentField + if(%s, '&FilterType1=Text', '&FilterType1=Text')" % full_guard
            ),
            "unconditional_suffix_after_guard": (
                "=@currentWeb + '/Lists/CustomersV1/' + if(%s, 'AllItems.aspx?v=', 'AllItems.aspx?v=') + @currentField"
                % full_guard
            ),
            "guard_in_unreachable_then_branch": (
                "=@currentWeb + '/Lists/CustomersV1/' + if(1 == 0, if(%s, 'AllItems.aspx', 'AllItems.aspx'), "
                "'AllItems.aspx?FilterField1=CustomerId&FilterValue1=' + @currentField)" % full_guard
            ),
            "guard_in_unreachable_else_branch": (
                "=@currentWeb + '/Lists/CustomersV1/' + if(1 == 1, "
                "'AllItems.aspx?FilterField1=CustomerId&FilterValue1=' + @currentField, "
                "if(%s, 'AllItems.aspx', 'AllItems.aspx'))" % full_guard
            ),
            "current_field_in_guard_else_branch": (
                "=@currentWeb + '/Lists/CustomersV1/' + if(%s, 'AllItems.aspx', "
                "'AllItems.aspx?FilterField1=CustomerId&FilterValue1=' + @currentField + '&FilterType1=Text')"
                % full_guard
            ),
            "ternary_else_branch": (
                "=@currentWeb + '/Lists/CustomersV1/' + (%s ? 'AllItems.aspx' : "
                "'AllItems.aspx?FilterField1=CustomerId&FilterValue1=' + @currentField)" % full_guard
            ),
            "or_weakened_guard_top_level": (
                "=@currentWeb + '/Lists/CustomersV1/' + if(1 == 1 || %s, "
                "'AllItems.aspx?FilterField1=CustomerId&FilterValue1=' + @currentField, 'AllItems.aspx')"
                % full_guard
            ),
            "or_weakened_guard_single_char": (
                "=@currentWeb + '/Lists/CustomersV1/' + if(%s, "
                "'AllItems.aspx?FilterField1=CustomerId&FilterValue1=' + @currentField, 'AllItems.aspx')"
                % full_guard.replace("indexOf(@currentField, '&') == -1", "(indexOf(@currentField, '&') == -1 || 1 == 1)")
            ),
            "negated_guard": (
                "=@currentWeb + '/Lists/CustomersV1/' + if(!(%s), "
                "'AllItems.aspx?FilterField1=CustomerId&FilterValue1=' + @currentField, 'AllItems.aspx')"
                % full_guard
            ),
            "missing_non_empty_check": (
                "=@currentWeb + '/Lists/CustomersV1/' + if(%s, "
                "'AllItems.aspx?FilterField1=CustomerId&FilterValue1=' + @currentField, 'AllItems.aspx')"
                % full_guard.replace("@currentField != '' && ", "")
            ),
            "malformed_expression_fails_closed": (
                "=@currentWeb + '/Lists/CustomersV1/' + if(%s, 'AllItems.aspx?v=' + @currentField)"
                % full_guard
            ),
        }
        for label, bad_href in bypasses.items():
            with self.subTest(case=label):
                self.has(check_href(bad_href), err_marker)

        # 3. Missing any single forbidden-character indexOf guard must fail validate.py
        valid_href = self.fmt("Properties.CustomerCode.column.json")["attributes"]["href"]
        for ch in validate.UNSAFE_QUERY_CHARS:
            lit = generate._lit(ch)
            clause = "indexOf(@currentField, %s) == -1" % lit
            self.assertIn(clause, valid_href)
            if " && " + clause in valid_href:
                incomplete = valid_href.replace(" && " + clause, "", 1)
            else:
                incomplete = valid_href.replace(clause + " && ", "", 1)
            with self.subTest(missing_char=ch):
                self.has(check_href(incomplete), err_marker)

        # 4. Positive sanity: literal '@currentField' inside a string (not a token) is allowed
        literal_only = "=@currentWeb + '/Lists/CustomersV1/AllItems.aspx?note=@currentField'"
        self.assertEqual([], check_href(literal_only))

    def test_deeply_nested_href_expression_rejected_without_recursion_error(self):
        full_guard = generate._current_field_safe_guard()
        depth = 1500

        def check_href(expr):
            return self.check(
                lambda d: d["attributes"].__setitem__("href", expr),
                list_name="Properties",
                name="Properties.CustomerCode.column.json",
            )

        # 1. 1500 nested parentheses with @currentField (Round 3 finding) -> rejected, never RecursionError
        deep_parens_cf = "=@currentWeb + '/Lists/CustomersV1/AllItems.aspx?v=' + " + "(" * depth + "@currentField" + ")" * depth
        errs = check_href(deep_parens_cf)
        self.has(errs, "exceeds max depth")
        self.has(errs, "outside a full indexOf guard then-branch")

        # 2. 1500 nested parentheses inside a guarded then-branch -> still rejected by depth limit, never RecursionError
        deep_parens_guarded = (
            "=@currentWeb + '/Lists/CustomersV1/' + if(%s, 'AllItems.aspx?v=' + %s@currentField%s, 'AllItems.aspx')"
            % (full_guard, "(" * depth, ")" * depth)
        )
        errs = check_href(deep_parens_guarded)
        self.has(errs, "exceeds max depth")
        self.has(errs, "outside a full indexOf guard then-branch")

        # 3. 1500 nested parentheses without @currentField -> rejected by expression depth check, never RecursionError
        deep_parens_plain = "=@currentWeb + '/Lists/CustomersV1/' + " + "(" * depth + "'AllItems.aspx'" + ")" * depth
        self.has(check_href(deep_parens_plain), "exceeds max depth")

        # 4. 1500 nested if(...) calls -> rejected, never RecursionError
        deep_if = "=@currentWeb + '/Lists/CustomersV1/' + " + "if(1 == 1, " * depth + "@currentField" + ", 'AllItems.aspx')" * depth
        errs = check_href(deep_if)
        self.has(errs, "exceeds max depth")
        self.has(errs, "outside a full indexOf guard then-branch")

        # 5. 1500 chained ternary operators (no parentheses) -> rejected by parser depth bound, never RecursionError
        deep_ternary = "=@currentWeb + '/Lists/CustomersV1/' + " + "1 == 0 ? 'a' : " * depth + "@currentField"
        self.has(check_href(deep_ternary), "outside a full indexOf guard then-branch")

        # 6. 1500 chained unary operators (no parentheses) -> rejected by parser depth bound, never RecursionError
        deep_unary = "=@currentWeb + '/Lists/CustomersV1/' + if(" + "!" * depth + "1 == 0, 'AllItems.aspx?v=' + @currentField, 'AllItems.aspx')"
        self.has(check_href(deep_unary), "outside a full indexOf guard then-branch")

        # 7. 1500 chained binary '+' / '&&' operators -> handled iteratively without RecursionError
        long_add_unguarded = "=@currentWeb + '/Lists/CustomersV1/AllItems.aspx?v='" + " + 'a'" * depth + " + @currentField"
        self.has(check_href(long_add_unguarded), "outside a full indexOf guard then-branch")

        long_and_guard = (
            "=@currentWeb + '/Lists/CustomersV1/' + if("
            + "1 == 1 && " * depth + full_guard
            + ", 'AllItems.aspx?v=' + @currentField, 'AllItems.aspx')"
        )
        self.assertEqual([], check_href(long_and_guard))

        # 8. Direct _parse_expr calls fail cleanly with _ExprParseError (never RecursionError)
        for bad_expr in (deep_parens_cf, deep_if, deep_ternary, deep_unary):
            with self.subTest(expr_prefix=bad_expr[:60]):
                with self.assertRaises(validate._ExprParseError):
                    validate._parse_expr(bad_expr)

        # 9. Pathologically deep element trees are rejected deterministically by explicit depth bounds
        #    (never hitting OS/Python-dependent RecursionError)
        deep_doc = {"$schema": validate.SCHEMA_URL, "elmType": "div"}
        cur = deep_doc
        for _ in range(depth):
            nxt = {"elmType": "div"}
            cur["children"] = [nxt]
            cur = nxt
        errs = validate.validate_format("deep.json", deep_doc, self.lists, "Properties")
        self.assertEqual(["deep.json: element tree too large or too deep"], errs)

        # 10. Deeply nested non-children containers (e.g. customRowAction) are also rejected deterministically
        deep_custom = {"$schema": validate.SCHEMA_URL, "elmType": "div", "customRowAction": {}}
        cur_custom = deep_custom["customRowAction"]
        for _ in range(depth):
            nxt = {}
            cur_custom["nested"] = nxt
            cur_custom = nxt
        errs_custom = validate.validate_format("deep_custom.json", deep_custom, self.lists, "Properties")
        self.assertEqual(["deep_custom.json: element tree too large or too deep"], errs_custom)

        # 11. Shallow forbidden URL in a deep tree is still detected alongside the depth-limit error
        deep_doc["txtContent"] = "https://evil.example/leak"
        errs_url = validate.validate_format("deep_url.json", deep_doc, self.lists, "Properties")
        self.has(errs_url, "too large or too deep")
        self.has(errs_url, "absolute URL")

        # 12. Defense-in-depth RecursionError boundary in validate_format still fails closed deterministically
        from unittest import mock
        with mock.patch.object(validate, "_check_node", side_effect=RecursionError("simulated")):
            errs_rec = validate.validate_format(
                "rec.json",
                {"$schema": validate.SCHEMA_URL, "elmType": "div"},
                self.lists,
                "Properties",
            )
        self.has(errs_rec, "exceeds recursion limit")

    def test_unknown_target_list_and_non_object(self):
        self.assertTrue(validate.validate_format("x", {}, self.lists, "Nope"))
        self.assertTrue(validate.validate_format("x", [], self.lists, "CustomersV1"))

    def test_size_and_depth_limits(self):
        def deep(d):
            node = d
            for _ in range(12):
                node["children"] = [{"elmType": "div"}]
                node = node["children"][0]
        self.has(self.check(deep), "too large or too deep")

    def test_generated_set_rejects_unlisted_file_and_bad_column(self):
        files = dict(self.files)
        files["column_formatting/Extra.column.json"] = files["column_formatting/CustomersV1.Title.column.json"]
        self.assertTrue(any("not listed" in e for e in validate.validate_generated(files, self.lists)))
        views = json.loads(self.files["views.json"])
        views["columnFormatting"][0]["appliesToColumn"] = "Nope"
        files2 = dict(self.files)
        files2["views.json"] = json.dumps(views, ensure_ascii=False)
        self.assertTrue(any("appliesToColumn" in e for e in validate.validate_generated(files2, self.lists)))

    def test_cross_field_guard_and_board_format_negative_validation(self):
        # Guarding [$CustomerCode] must NOT satisfy [$PropertyCode] interpolation (and vice versa)
        cust_guard = generate._value_safe_guard("[$CustomerCode]")
        bad_cross = "=@currentWeb + '/Lists/Properties/' + if(%s, 'AllItems.aspx?v=' + [$PropertyCode], 'AllItems.aspx')" % cust_guard
        errs = self.check(lambda d: d["attributes"].__setitem__("href", bad_cross),
                          list_name="WorkHistory", name="WorkHistory.PropertyCode.column.json")
        self.has(errs, "outside a full indexOf guard then-branch")

        # Unguarded [$PropertyCode] / [$CustomerCode] in href
        for field in ("[$PropertyCode]", "[$CustomerCode]"):
            with self.subTest(field=field):
                bad_raw = "=@currentWeb + '/Lists/Properties/AllItems.aspx?v=' + " + field
                e2 = self.check(lambda d: d["attributes"].__setitem__("href", bad_raw),
                                list_name="WorkHistory", name="WorkHistory.PropertyCode.column.json")
                self.has(e2, "outside a full indexOf guard then-branch")

        board = copy.deepcopy(self.vfmt("WorkHistory.ProgressBoard.board.json"))
        wh_board = next(v for e in self.views["lists"] if e["list"] == "WorkHistory"
                        for v in e["views"] if v["name"] == "進捗管理ボード")
        self.assertEqual([], validate.validate_board_format("b.json", board, self.lists, "WorkHistory", wh_board["fields"]))

        # Wrong $schema, bad hideSelection, bad debugMode, missing formatter
        bad_schema = copy.deepcopy(board)
        bad_schema["$schema"] = validate.SCHEMA_URL
        self.has(validate.validate_board_format("b.json", bad_schema, self.lists, "WorkHistory", wh_board["fields"]), "$schema")
        bad_hs = copy.deepcopy(board)
        bad_hs["hideSelection"] = "no"
        self.has(validate.validate_board_format("b.json", bad_hs, self.lists, "WorkHistory", wh_board["fields"]), "hideSelection")
        bad_dm = copy.deepcopy(board)
        bad_dm["debugMode"] = "yes"
        self.has(validate.validate_board_format("b.json", bad_dm, self.lists, "WorkHistory", wh_board["fields"]), "debugMode")
        bad_fmt = copy.deepcopy(board)
        bad_fmt.pop("formatter")
        self.has(validate.validate_board_format("b.json", bad_fmt, self.lists, "WorkHistory", wh_board["fields"]), "formatter")

        # Referencing WorkId (not in target view fields) -> rejected
        missing_col = copy.deepcopy(board)
        missing_col["formatter"]["children"][0]["children"].append({"elmType": "div", "txtContent": "[$WorkId]"})
        self.has(validate.validate_board_format("b.json", missing_col, self.lists, "WorkHistory", wh_board["fields"]),
                 "not present in target view fields")

        # Pathologically deep board tree -> deterministic depth error (never RecursionError)
        deep_board = {"$schema": validate.BOARD_SCHEMA_URL, "hideSelection": False, "formatter": {"elmType": "div"}}
        cur = deep_board["formatter"]
        for _ in range(1500):
            nxt = {"elmType": "div"}
            cur["children"] = [nxt]
            cur = nxt
        self.assertEqual(["deep_b.json: element tree too large or too deep"],
                         validate.validate_board_format("deep_b.json", deep_board, self.lists, "WorkHistory", wh_board["fields"]))

        # Unlisted view_formatting file, appliesToView mismatch, missing listed file
        files = dict(self.files)
        files["view_formatting/Extra.board.json"] = self.files["view_formatting/WorkHistory.ProgressBoard.board.json"]
        self.has(validate.validate_generated(files, self.lists), "not listed in views.json viewFormatting")

        views = json.loads(self.files["views.json"])
        wh_entry = next(e for e in views["viewFormatting"] if e["list"] == "WorkHistory")
        wh_entry["appliesToView"] = "進行中の工事"
        files2 = dict(self.files)
        files2["views.json"] = json.dumps(views, ensure_ascii=False)
        self.has(validate.validate_generated(files2, self.lists), "not a board view")

        files3 = dict(self.files)
        del files3["view_formatting/WorkHistory.ProgressBoard.board.json"]
        self.has(validate.validate_generated(files3, self.lists), "listed in views.json viewFormatting but missing")

        # CustomersV1 / Opportunities board negative checks: bad customRowAction and column not in view fields
        cust_board = copy.deepcopy(self.vfmt("CustomersV1.StatusBoard.board.json"))
        cust_view = next(v for e in self.views["lists"] if e["list"] == "CustomersV1"
                         for v in e["views"] if v["name"] == "顧客ステータス別ボード")
        self.assertEqual([], validate.validate_board_format("cb.json", cust_board, self.lists, "CustomersV1", cust_view["fields"]))
        bad_cra = copy.deepcopy(cust_board)
        bad_cra["formatter"]["children"][0]["customRowAction"] = {"action": "unknownAction"}
        self.has(validate.validate_board_format("cb.json", bad_cra, self.lists, "CustomersV1", cust_view["fields"]),
                 "unsupported customRowAction action")
        bad_cra_type = copy.deepcopy(cust_board)
        bad_cra_type["formatter"]["children"][0]["customRowAction"] = "defaultClick"
        self.has(validate.validate_board_format("cb.json", bad_cra_type, self.lists, "CustomersV1", cust_view["fields"]),
                 "customRowAction must be an object")

        opp_board = copy.deepcopy(self.vfmt("Opportunities.SalesPhaseBoard.board.json"))
        opp_view = next(v for e in self.views["lists"] if e["list"] == "Opportunities"
                        for v in e["views"] if v["name"] == "営業フェーズ別ボード")
        self.assertEqual([], validate.validate_board_format("ob.json", opp_board, self.lists, "Opportunities", opp_view["fields"]))
        opp_missing_col = copy.deepcopy(opp_board)
        opp_missing_col["formatter"]["children"][1]["children"].append({"elmType": "div", "txtContent": "[$LostReason]"})
        self.has(validate.validate_board_format("ob.json", opp_missing_col, self.lists, "Opportunities", opp_view["fields"]),
                 "not present in target view fields")

        # Unguarded [$PropertyId] and [$OpportunityId] in href are rejected
        for list_name, fmt_name, field_ref in (
            ("Properties", "Properties.PropertyId.column.json", "[$PropertyId]"),
            ("Opportunities", "Opportunities.OpportunityId.column.json", "[$OpportunityId]"),
        ):
            with self.subTest(field_ref=field_ref):
                bad_href = "=@currentWeb + '/Lists/AfterService/AllItems.aspx?v=' + " + field_ref
                doc_bad = copy.deepcopy(self.fmt(fmt_name))
                if doc_bad["elmType"] == "a":
                    doc_bad["attributes"]["href"] = bad_href
                else:
                    doc_bad["children"][1]["attributes"]["href"] = bad_href
                self.has(validate.validate_format(fmt_name, doc_bad, self.lists, list_name),
                         "outside a full indexOf guard then-branch")

    def test_unguarded_title_in_href_rejected(self):
        title_guard = generate._value_safe_guard("[$Title]")
        cf_guard = generate._current_field_safe_guard()
        err_marker = "outside a full indexOf guard then-branch"

        def check_opp_href(expr):
            return self.check(
                lambda d: d["children"][3]["attributes"].__setitem__("href", expr),
                list_name="CustomersV1",
                name="CustomersV1.CustomerId.column.json",
            )

        # 1. Valid full guard on [$Title] passes
        valid_title_href = (
            "=@currentWeb + '/Lists/Opportunities/' + if(%s, "
            "'AllItems.aspx?FilterField1=CustomerLookup&FilterValue1=' + [$Title] + '&FilterType1=Lookup', "
            "'AllItems.aspx')" % title_guard
        )
        self.assertEqual([], check_opp_href(valid_title_href))

        # 2. Unguarded, cross-field, and bypass forms for [$Title] are rejected
        bypasses = {
            "raw_title": "=@currentWeb + '/Lists/Opportunities/AllItems.aspx?FilterField1=CustomerLookup&FilterValue1=' + [$Title] + '&FilterType1=Lookup'",
            "cross_field_cf_guards_title": (
                "=@currentWeb + '/Lists/Opportunities/' + if(%s, "
                "'AllItems.aspx?FilterField1=CustomerLookup&FilterValue1=' + [$Title] + '&FilterType1=Lookup', "
                "'AllItems.aspx')" % cf_guard
            ),
            "cross_field_title_guards_cf": (
                "=@currentWeb + '/Lists/Opportunities/' + if(%s, "
                "'AllItems.aspx?FilterField1=CustomerCode&FilterValue1=' + @currentField + '&FilterType1=Text', "
                "'AllItems.aspx')" % title_guard
            ),
            "title_in_else_branch": (
                "=@currentWeb + '/Lists/Opportunities/' + if(%s, 'AllItems.aspx', "
                "'AllItems.aspx?FilterField1=CustomerLookup&FilterValue1=' + [$Title])" % title_guard
            ),
            "or_weakened_title_guard": (
                "=@currentWeb + '/Lists/Opportunities/' + if(1 == 1 || %s, "
                "'AllItems.aspx?FilterField1=CustomerLookup&FilterValue1=' + [$Title], 'AllItems.aspx')" % title_guard
            ),
            "negated_title_guard": (
                "=@currentWeb + '/Lists/Opportunities/' + if(!(%s), "
                "'AllItems.aspx?FilterField1=CustomerLookup&FilterValue1=' + [$Title], 'AllItems.aspx')" % title_guard
            ),
            "missing_title_non_empty": (
                "=@currentWeb + '/Lists/Opportunities/' + if(%s, "
                "'AllItems.aspx?FilterField1=CustomerLookup&FilterValue1=' + [$Title], 'AllItems.aspx')"
                % title_guard.replace("[$Title] != '' && ", "")
            ),
        }
        for label, bad_href in bypasses.items():
            with self.subTest(case=label):
                self.has(check_opp_href(bad_href), err_marker)

        # 3. Missing any single forbidden-character indexOf guard for [$Title] must fail
        for ch in validate.UNSAFE_QUERY_CHARS:
            lit = generate._lit(ch)
            clause = "indexOf([$Title], %s) == -1" % lit
            self.assertIn(clause, valid_title_href)
            if " && " + clause in valid_title_href:
                incomplete = valid_title_href.replace(" && " + clause, "", 1)
            else:
                incomplete = valid_title_href.replace(clause + " && ", "", 1)
            with self.subTest(missing_char=ch):
                self.has(check_opp_href(incomplete), err_marker)

        # 4. Deeply nested parentheses with [$Title] fail deterministically without RecursionError
        deep_title = "=@currentWeb + '/Lists/Opportunities/AllItems.aspx?v=' + " + "(" * 1500 + "[$Title]" + ")" * 1500
        errs = check_opp_href(deep_title)
        self.has(errs, "exceeds max depth")
        self.has(errs, err_marker)

        # 5. Literal '[$Title]' inside a string literal (not a field ref token) is allowed
        literal_only = "=@currentWeb + '/Lists/Opportunities/AllItems.aspx?note=[$Title]'"
        self.assertEqual([], check_opp_href(literal_only))


class CliTests(Base):
    def test_check_detects_drift_and_write_roundtrips(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            self.assertEqual(17, len(generate.check_outputs(self.files, out)))  # missing => differ
            generate.write_outputs(self.files, out)
            self.assertEqual([], generate.check_outputs(self.files, out))
            (out / "views.json").write_text("{}", encoding="utf-8")
            self.assertEqual(["views.json"], generate.check_outputs(self.files, out))
            self.assertEqual([], validate.validate_dir(out / "nothere", self.lists) and [])  # unreadable dir reported
            self.assertTrue(validate.validate_dir(out / "nothere", self.lists))

    def test_main_rejects_bad_pattern(self):
        rc = generate.main(["--schema", str(FIX_SCHEMA), "--spec-dir", str(FIX_SPEC), "--out", str(HERE / "unused"),
                            "--check", "--pattern", "customer_karte=https://evil.example/x"])
        self.assertEqual(1, rc)


REAL = ROOT / "provisioning" / "views" / "views.json"


class RepoOutputsTests(unittest.TestCase):
    def test_committed_outputs_validate_against_fixture_schema(self):
        lists = inputs()["lists"]
        self.assertEqual([], validate.validate_dir(ROOT / "provisioning" / "views", lists))

    def test_committed_outputs_match_regeneration_from_repo_schema_and_fixture_spec(self):
        inp = generate.load_inputs(generate.DEFAULT_SCHEMA, FIX_SPEC)
        files = generate.generate(inp)
        self.assertEqual([], generate.check_outputs(files, ROOT / "provisioning" / "views"))
        self.assertEqual([], validate.validate_dir(ROOT / "provisioning" / "views", inp["lists"]))

    def test_committed_outputs_match_regeneration_from_real_inputs(self):
        schema, spec = generate.DEFAULT_SCHEMA, generate.DEFAULT_SPEC
        if not (schema.is_file() and (spec / "link_patterns.json").is_file()):
            self.skipTest("SKIP: repo schema/spec (PR #25/#26) not present in this tree")
        files = generate.generate(generate.load_inputs(schema, spec))
        self.assertEqual([], generate.check_outputs(files, ROOT / "provisioning" / "views"))
        self.assertEqual([], validate.validate_dir(ROOT / "provisioning" / "views",
                                                   generate.load_inputs(schema, spec)["lists"]))

    def test_fixtures_match_real_inputs_when_present(self):
        schema, spec = generate.DEFAULT_SCHEMA, generate.DEFAULT_SPEC
        if not (schema.is_file() and (spec / "link_patterns.json").is_file()):
            self.skipTest("SKIP: repo schema/spec (PR #25/#26) not present in this tree")
        self.assertEqual(generate.load_inputs(schema, spec)["schemaSha"], inputs()["schemaSha"])
        self.assertEqual(generate.load_inputs(schema, spec)["specSha"], inputs()["specSha"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
