"""Only synthetic fixtures. Both Graph and SharePoint are in-memory peers."""
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import urllib.request

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools.crm_intake import work_history_sf_stage2_sync as s  # noqa: E402

GUID = "11111111-2222-3333-4444-555555555555"
TAG = 'W/"version,2"'
STAMP = "2021-02-03T00:00:00Z"


def work(n, customer, source=s.TRANSFER, **changes):
    return dict({"Id": n, "WorkId": f"W{n:05d}", "Title": "合成物件" + str(n), "CustomerCode": f"X{customer}",
                 "CustomerLookupId": customer, "Source": source, "WorkStatus": "着工" if source == s.PAST
                 else "デザイナー打合せ開始", "Amount": None, "CompletedOn": None,
                 "OpportunityCode": None, "OpportunityLookupId": None}, **changes)


def record(sid, status=s.DONE, deal="", completed="2021/02/03"):
    return {s.SF_ID: sid, s.TITLE: "架空物件" + sid, s.STATUS: status, s.DEAL: deal, s.AMOUNT: "12345",
            s.MODIFIED: "2021/02/04", "削除フラグ": "0", s.COMPLETE: completed, s.BUILT: "2020/03/04"}


class Fixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.out = self.base / "out"
        self.sf = [record("A", deal="架空案件"), record("B", "上棟", completed=""),
                   record("C", "図面確定", completed=""), record("D", completed="")]
        self.works = [work(1, 1, s.PAST), work(2, 2, OpportunityCode="P1", OpportunityLookupId=7),
                      work(3, 3), work(4, 3)]
        self.opp = [{"Id": 7, "OpportunityId": "P1", "CustomerCode": "X2", "WorkIdLookupId": 2}]
        self.customers = [{"Id": n, "CustomerId": f"X{n}"} for n in range(1, 5)]
        self.meta = {"actLogs": [{"Id": 8, "WorkIdId": None}], "subAssign": [{"Id": 9, "WorkId": None}]}
        self.rules = {
            "updates": {
                "W00001": dict(sf_id="A", customer="X1", status=s.DONE, date="completion"),
                "W00003": dict(sf_id="B", customer="X3", status="上棟", date="blank"),
                "W00004": dict(sf_id="D", customer="X3", status=s.DONE, date="blank")},
            "pairs": [dict(dup="W00002", canonical="W00001", opp="P1", dup_customer="X2",
                           canonical_customer="X1", sf_id="A")],
            "protected": ["W00004"],
            "creates": [{"sf_id": "C", "customer": "X4", "class": "通常"}]}
        self.pin = dict(url=s.SANDBOX_SITE, site_guid=GUID, web_guid=GUID, lists=s.LIST_IDS.copy())
        self.args = []
        for flag, file in (("sf-csv", "sf.csv"), ("work-history", "work.json"), ("opportunities", "opp.json"),
                           ("customers", "customer.json"), ("decisions", "rules.json"), ("lookups", "refs.json")):
            self.args.extend(["--" + flag, str(self.base / file)])
        self.export()
        self.factory = Mock()

    def export(self):
        self.meta["lookupsToList1"] = [
            dict(listId=s.LIST_IDS[n], field=next(iter(s.LOOKUPS[n])), itemCount=len(rows))
            for n, rows in ((s.OPP, self.opp), (s.ACT, self.meta["actLogs"]), (s.SUB, self.meta["subAssign"]))]
        for name, rows in (("work", self.works), ("opp", self.opp), ("customer", self.customers),
                           ("rules", self.rules), ("refs", self.meta), ("pin", self.pin)):
            (self.base / (name + ".json")).write_bytes(s.json_bytes(rows))
        (self.base / "sf.csv").write_bytes(s.csv_bytes(s.SF_COLUMNS, self.sf))

    def invoke(self, *args, out=None):
        stderr, stdout = io.StringIO(), io.StringIO()
        with redirect_stderr(stderr), redirect_stdout(stdout):
            rc = s.main(self.args + ["--out-dir", str(out or self.out), *args], self.factory)
        self.error = stderr.getvalue()
        self.output = stdout.getvalue()
        return rc

    def plan(self):
        self.export()
        self.assertEqual(self.invoke(), 0, self.error)
        return json.loads((self.out / "plan.json").read_bytes())["actions"]

    def reject(self, reason):
        self.export()
        self.assertEqual(self.invoke(), 2)
        self.assertIn(reason, self.error)
        self.assertFalse(self.out.exists())
        self.factory.assert_not_called()


class Planning(Fixture):
    def test_offline_order_hash_and_reports(self):
        with patch("socket.socket") as socket, patch.object(s.sp, "execute_gate") as gate:
            plan = self.plan()
            socket.assert_not_called()
            gate.assert_not_called()
            self.factory.assert_not_called()
        self.assertEqual([a["action"] for a in plan], [s.ACTIONS[0]] * 3 + list(s.ACTIONS[1:]))
        self.assertEqual(plan[0]["fields"], {"WorkStatus": s.DONE, "CompletedOn": STAMP})
        self.assertEqual(plan[1]["fields"], {"WorkStatus": "上棟", "Amount": 12345})
        self.assertEqual(plan[2]["fields"], {"WorkStatus": s.DONE})
        self.assertEqual(plan[3]["fields"], dict(Title="架空物件C", CustomerCode="X4", CustomerLookupId="4",
                                               WorkId="W00005", WorkClass="通常", Source="システム入力", WorkStatus="図面確定"))
        self.assertEqual(plan[4]["fields"], {"WorkIdLookupId": "1"})
        self.assertEqual(plan[5]["id"], "2")
        self.assertEqual(json.loads(self.output)["plan_sha256"], s.sp.digest((self.out / "plan.json").read_bytes()))
        self.assertEqual(len(s.read_csv(self.out / "plan.csv")), 6)
        self.assertEqual(s.read_csv(self.out / "skipped.csv"), [])
        self.assertNotIn("架空", self.output)

    def test_existing_amount_including_zero(self):
        for value in (0, 1, "13.0"):
            self.works[2]["Amount"] = value
            self.out = self.base / str(value)
            self.assertEqual(self.plan()[1]["fields"], {"WorkStatus": "上棟"})

    def test_amount_positive_only(self):
        for i, value in enumerate(("0", "", "-42")):
            self.sf[1][s.AMOUNT] = value
            self.out = self.base / str(i)
            self.assertNotIn("Amount", self.plan()[1]["fields"])

    def test_decimal_amount(self):
        self.sf[1][s.AMOUNT] = "1,234.50"
        self.assertEqual(self.plan()[1]["fields"]["Amount"], 1234.5)

    def test_malformed_amount(self):
        self.sf[1][s.AMOUNT] = "NaN"
        self.reject("SF_AMOUNT_INVALID")

    def test_explicit_built_date(self):
        self.sf[0][s.COMPLETE] = ""
        self.rules["updates"]["W00001"]["date"] = "built"
        self.assertEqual(self.plan()[0]["fields"]["CompletedOn"], "2020-03-04T00:00:00Z")

    def test_unlisted_blank(self):
        self.works.append(work(9, 1, s.PAST))
        self.rules["updates"]["W00009"] = dict(sf_id=None, customer="X1", status=s.DONE, date="unlisted")
        self.assertEqual(self.plan()[3]["fields"], {"WorkStatus": s.DONE})

    def test_dates_fail_closed(self):
        for value in ("2099/12/31", "2021/02/29", "2021-02-03", ""):
            self.sf[0][s.COMPLETE] = value
            self.reject("DATE_INVALID" if value else "DATE_POLICY")

    def test_preserve_existing_completion(self):
        self.works[3]["CompletedOn"] = STAMP
        self.reject("WORK_INELIGIBLE")

    def test_multi_hit_must_name_latest_and_competitors(self):
        self.sf[3][s.DEAL] = "合成重複"
        older = record("E", "大工完了", deal="合成 重複")
        self.sf.append(older)
        self.reject("AMBIGUOUS_SF")
        self.rules["updates"]["W00004"]["supersedes"] = ["E"]
        self.reject("SF_NOT_LATEST")
        older[s.MODIFIED] = "2021/01/01"
        self.assertEqual(self.plan()[2]["fields"], {"WorkStatus": s.DONE})

    def test_missing_decision(self):
        del self.rules["updates"]["W00003"]
        self.reject("DECISION_REQUIRED")

    def test_missing_active_create(self):
        self.rules["creates"].clear()
        self.reject("ACTIVE_SF_DECISION_REQUIRED")

    def test_deleted_or_duplicate_sf(self):
        self.sf[0]["削除フラグ"] = "1"
        self.reject("SF_UNAVAILABLE")
        self.sf.append(self.sf[1])
        self.reject("INVALID_OR_DUPLICATE_KEY")

    def test_protected_contract_never_recycled(self):
        self.rules["pairs"][0]["dup"] = "W00004"
        self.reject("PROTECTED_CONTRACT")

    def test_invalid_pair(self):
        self.rules["pairs"][0]["canonical_customer"] = "X2"
        self.reject("PAIR_MISMATCH")

    def test_require_canonical_update(self):
        del self.rules["updates"]["W00001"]
        self.reject("CANONICAL_UPDATE_REQUIRED")

    def test_already_completed_canonical(self):
        del self.rules["updates"]["W00001"]
        self.works[0].update(WorkStatus=s.DONE, CompletedOn=STAMP)
        self.assertEqual(len(self.plan()), 5)

    def test_extra_or_wrong_opp(self):
        self.opp.append(dict(self.opp[0], Id=11, OpportunityId="P2"))
        self.reject("OPPORTUNITY_REFERENCE")
        self.opp.pop()
        self.opp[0]["WorkIdLookupId"] = 1
        self.reject("OPPORTUNITY_REFERENCE")

    def test_reference_blocks_plan(self):
        for key, field in (("actLogs", "WorkIdId"), ("subAssign", "WorkId")):
            self.meta[key][0][field] = 2
            self.reject("OTHER_REFERENCE")
            self.meta[key][0][field] = None
        del self.meta["actLogs"][0]["WorkIdId"]
        self.reject("COLUMN_MISSING_OR_CONFLICT")

    def test_incomplete_lookup_snapshot(self):
        self.meta["subAssign"].clear()
        (self.base / "refs.json").write_bytes(s.json_bytes(self.meta))
        self.assertEqual(self.invoke(), 2)
        self.assertIn("LOOKUP_SCOPE", self.error)

    def test_creation_conflicts(self):
        self.works[0]["Title"] = " 架空物件Ｃ "
        self.reject("CREATE_ALREADY_EXISTS")
        self.works[0]["Title"] = "合成"
        self.rules["creates"][0]["customer"] = "X1"
        self.reject("CREATE_ALREADY_EXISTS")
        self.rules["creates"][0]["customer"] = "X9"
        self.reject("CREATE_INVALID")

    def test_multiple_creates_reserve_ids_and_check_planned_duplicates(self):
        self.customers.append({"Id": 5, "CustomerId": "X5"})
        self.sf.append(record("E", "図面確定", completed=""))
        self.rules["creates"].append({"sf_id": "E", "customer": "X5", "class": "通常"})
        self.reject("COUNT_LIMIT")
        with patch.object(s, "MAX_CREATES", 2):
            self.rules["creates"][1]["customer"] = "X4"
            self.reject("CREATE_ALREADY_EXISTS")
            self.rules["creates"][1]["customer"] = "X5"
            plan = self.plan()
        self.assertEqual([a["fields"]["WorkId"] for a in plan if a["action"] == "CREATE_WORK"],
                         ["W00005", "W00006"])
        self.assertEqual(s.read_csv(self.out / "skipped.csv"), [])

    def test_duplicate_work_id(self):
        self.works.append(work(5, 2, WorkId="W00001"))
        self.reject("INVALID_OR_DUPLICATE_KEY")

    def test_caps(self):
        for cap in ("MAX_UPDATES", "MAX_REPOINTS", "MAX_RECYCLES", "MAX_CREATES"):
            with patch.object(s, cap, 0):
                self.reject("COUNT_LIMIT")

    def test_csv_rest_aliases(self):
        path = self.base / "opp.csv"
        self.opp[0]["WorkIdId"] = self.opp[0].pop("WorkIdLookupId")
        path.write_bytes(s.csv_bytes(self.opp[0].keys(), self.opp))
        self.args[self.args.index("--opportunities") + 1] = str(path)
        self.assertEqual(self.plan()[-2]["fields"], {"WorkIdLookupId": "1"})

    def test_duplicate_json_key_and_csv_header(self):
        (self.base / "rules.json").write_text('{"x":1,"x":2}')
        self.assertEqual(self.invoke(), 2)
        self.assertIn("JSON_INVALID", self.error)
        self.export()
        (self.base / "sf.csv").write_text("a,a\nx,x")
        self.assertEqual(self.invoke(), 2)
        self.assertIn("CSV_HEADER", self.error)

    def test_paths(self):
        for path in ("relative", self.base / "x" / ".." / "out", ROOT / "test", str(ROOT / "test").swapcase(),
                     self.base):
            self.assertEqual(self.invoke(out=path), 2)
        self.assertFalse((self.base / "x").exists())
        self.args[1] = str(ROOT / "SPEC.md")
        self.assertEqual(self.invoke(), 2)
        self.assertIn("PATH_IN_REPOSITORY", self.error)

    def test_symlink_or_junction(self):
        link = self.base / "link"
        target = self.base / "actual"
        target.mkdir()
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError as exc:
            if getattr(exc, "winerror", None) != 1314:
                raise
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
            self.addCleanup(link.rmdir)
        self.assertEqual(self.invoke(out=link / "out"), 2)
        self.assertFalse((target / "out").exists())

    def test_broken_junction_rejected_before_directory_creation(self):
        link, target = self.base / "broken", self.base / "target"
        target.mkdir()
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
            self.addCleanup(link.rmdir)
        else:
            link.symlink_to(target, target_is_directory=True)
        target.rmdir()
        self.assertFalse(link.exists())
        self.assertTrue(os.path.lexists(link))
        with self.assertRaisesRegex(s.SafeError, "PATH_INVALID"):
            s.external_path(link / "out", output=True)


class Live(Fixture):
    def setUp(self):
        super().setUp()
        self.lock = self.enterContext(patch.object(s.operator_lock, "RunLock")).return_value
        self.enterContext(patch.dict(os.environ, {**dict.fromkeys(s.sp.CI_ENV_NAMES, ""),
                                                 "CRM_SANDBOX_LIVE": s.sp.LIVE, "CRM_GRAPH_TOKEN": "graph",
                                                 "CRM_SHAREPOINT_TOKEN": "sharepoint",
                                                 "CRM_SANDBOX_LOCK_PATH": str(self.base / "lock")}))
        self.enterContext(patch.object(s, "private_directory", side_effect=lambda _: nullcontext([])))
        self.enterContext(patch.object(s.sp, "_exclusive_open", side_effect=lambda p, *_: p.open("xb")))
        self.factory.side_effect = self.connect
        self.data = {s.WORK: self.works, s.OPP: self.opp, s.CUSTOMER: self.customers,
                     s.ACT: [{"Id": 8}], s.SUB: [{"Id": 9}]}
        self.writes, self.checks = [], []
        self.ignore_repoint = self.bad_site = self.wrong_path = self.bad_lookup = self.race = False
        self.ref = self.fail_at = self.modify = None
        self.tag = TAG
        self.rest_tag = '"3"'
        dry = self.base / "dry"
        self.assertEqual(self.invoke("--dry-run", out=dry), 0, self.error)
        self.summary = dry / "summary.json"
        self.approved = ["--apply", "--flows-off", "--expected-summary", str(self.summary),
                         "--plan-sha256", json.loads(self.output)["plan_sha256"], "--pin", str(self.base / "pin.json"),
                         "--pin-sha256", s.sp.digest((self.base / "pin.json").read_bytes()),
                         "--approval", "PO-APPROVED:#294"]

    def connect(self, token, site_id):
        self.lock.__enter__.assert_called()
        self.client = s.Transport(token, site_id)
        self.client.graph._transport.request = self.graph
        self.client.graph._transport._send = self.rest
        return self.client

    def journal(self):
        return [json.loads(line) for line in (self.out / "results.jsonl").read_bytes().splitlines()]

    def write(self, method, url, fields, tag):
        self.assertEqual(self.journal()[-1]["status"], "PENDING")
        self.assertTrue((self.out / "backup.json").is_file())
        self.writes.append((method, url, fields, tag))
        return len(self.writes) == self.fail_at

    @staticmethod
    def response(data, code=200):
        return code, {}, s.json_bytes(data)

    def graph(self, method, url, headers, body):
        self.assertEqual(headers["Authorization"], "Bearer graph")
        name = next((n for n, guid in s.LIST_IDS.items() if guid in url), None)
        path = url.split("?")[0]
        if name is None:
            return self.response(dict(id=self.client.graph.site_id, webUrl="other" if self.bad_site else s.SANDBOX_SITE))
        if path.endswith("/columns"):
            cols = {k.removesuffix("LookupId"): {} for k in s.COLUMNS[name]}
            if name == s.WORK:
                cols["WorkClass"] = {}
            for field, target in s.LOOKUPS.get(name, {}).items():
                cols[field]["lookup"] = dict(listId=GUID if self.bad_lookup else s.LIST_IDS[target],
                                            allowMultipleValues=False)
            return self.response(dict(value=[dict(name=k, **v) for k, v in cols.items()]))
        if "/items" not in path:
            return self.response(dict(id=s.LIST_IDS[name], webUrl=s.SANDBOX_SITE + "/Lists/" +
                                      ("other" if self.wrong_path else s.PATHS[name])))
        rows = self.data[name]
        if method == "POST":
            fields = json.loads(body)["fields"]
            if self.write(method, url, fields, None):
                return self.response({}, 500)
            return self.response({"id": "29"}, 201)
        if method == "PATCH":
            fields = json.loads(body)
            if self.write(method, url, fields, headers["If-Match"]):
                return self.response({}, 412)
            row = next(r for r in rows if str(r["Id"]) == path.split("/")[-2])
            if not (name == s.OPP and self.ignore_repoint):
                row.update(fields)
            return self.response({}, 204)
        self.assertEqual(method, "GET")
        items = [{"id": str(r["Id"]), "fields": r.copy(), "@odata.etag": self.tag, "eTag": '"fallback"'} for r in rows]
        if path.endswith("/items"):
            if self.race and name == s.WORK and self.writes:
                items.append({"id": "15", "fields": work(15, 4)})
            return self.response(dict(value=items))
        item = next(r for r in items if r["id"] == path.split("/")[-1])
        if self.modify:
            self.modify(name, item)
        return self.response(item)

    def rest(self, request):
        self.assertEqual(request.get_header("Authorization"), "Bearer sharepoint")
        url = request.full_url
        self.assertTrue(url.startswith(s.SANDBOX_SITE + "/_api/web/lists(guid'"))
        name = next(k for k, v in s.LIST_IDS.items() if v in url)
        if request.method == "POST":
            self.assertEqual(request.get_header("Content-type"), "application/json;odata=verbose")
            self.recycle_request = request
            if self.write("POST", url, {}, request.get_header("If-match")):
                return self.response({}, 412)
            return self.response({"d": {"Recycle": GUID}})
        self.assertEqual(request.method, "GET")
        if name == s.WORK:
            return self.response({"d": {"Id": 2, "WorkId": "W00002", "Source": s.TRANSFER,
                                        "__metadata": {"etag": self.rest_tag}}})
        self.checks.append((name, url))
        return self.response({"d": {"results": [{"Id": 99}] if self.ref == name and self.writes else []}})

    def test_recycle_content_type_survives_urllib_preprocessing(self):
        self.assertEqual(self.invoke(*self.approved), 0, self.error)
        handler = urllib.request.HTTPSHandler()
        urllib.request.build_opener(urllib.request.ProxyHandler({}), handler)
        prepared = handler.do_request_(self.recycle_request)
        self.assertEqual(prepared.get_header("Content-type"), "application/json;odata=verbose")
        self.assertNotIn("application/x-www-form-urlencoded", dict(prepared.header_items()).values())

    def test_full_apply_transport_and_private_journal(self):
        self.assertEqual(self.invoke(*self.approved), 0, self.error)
        self.assertEqual([w[0] for w in self.writes], ["PATCH"] * 3 + ["POST", "PATCH", "POST"])
        self.assertEqual([w[3] for w in self.writes], [TAG, TAG, TAG, None, TAG, '"3"'])
        self.assertEqual(self.writes[4][2], {"WorkIdLookupId": "1"})
        self.assertTrue(self.writes[5][1].endswith("/items(2)/recycle()"))
        self.assertEqual([n for n, _ in self.checks], [s.ACT, s.SUB, s.OPP, s.ACT, s.SUB])
        for n, url in self.checks:
            self.assertIn(("WorkId" if n == s.SUB else "WorkIdId") + "%20eq%202", url)
        self.assertFalse(hasattr(s.Transport, "delete"))
        backup = json.loads((self.out / "backup.json").read_bytes())
        self.assertEqual(len(backup["items"]), 5)
        self.assertEqual(backup["items"]["Opportunities/7"]["fields"]["WorkIdLookupId"], 2)
        self.assertEqual(backup["items"]["WorkHistory/1"]["@odata.etag"], TAG)
        log = self.journal()
        self.assertEqual([e["status"] for e in log], ["PENDING", "APPLIED"] * 6)
        self.assertEqual(log[-1]["recycle_id"], GUID)
        self.assertEqual(log[7]["created_id"], "29")
        self.assertEqual(json.loads(self.output)["applied"], 6)
        self.lock.__exit__.assert_called_once()
        self.assertIsNone(self.client.graph._token)
        self.assertIsNone(self.client._rest_token)

    def test_static_gates(self):
        for key, value in (("--approval", "PO-APPROVED:"), ("--pin-sha256", "1" * 64), ("--plan-sha256", "2" * 64)):
            args = self.approved.copy()
            args[args.index(key) + 1] = value
            self.assertEqual(self.invoke(*args), 2, key)
        for flag in ("--approval", "--flows-off", "--plan-sha256", "--pin", "--pin-sha256", "--expected-summary"):
            args = self.approved.copy()
            i = args.index(flag)
            del args[i:i + (1 if flag == "--flows-off" else 2)]
            self.assertEqual(self.invoke(*args), 2, flag)
        for env in ("CRM_SANDBOX_LIVE", "CRM_GRAPH_TOKEN", "CRM_SHAREPOINT_TOKEN", "CRM_SANDBOX_LOCK_PATH",
                    *s.sp.CI_ENV_NAMES):
            with patch.dict(os.environ, {env: "true" if env in s.sp.CI_ENV_NAMES else ""}):
                self.assertEqual(self.invoke(*self.approved), 2, env)
        with patch("tools.loader.site_guard.load_allowlist", return_value=[]):
            self.assertEqual(self.invoke(*self.approved), 2)
        self.factory.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_ntfs_lock_busy(self):
        self.lock.__enter__.side_effect = s.operator_lock.LockBusyError()
        self.assertEqual(self.invoke(*self.approved), 2)
        self.assertIn("LOCK_REJECTED", self.error)
        self.factory.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_approval_counts_and_hash_drift(self):
        raw = self.summary.read_bytes()
        summary = json.loads(raw)
        summary["counts"][s.ACTIONS[1]] = 2
        self.summary.write_bytes(s.json_bytes(summary))
        self.assertEqual(self.invoke(*self.approved), 2)
        self.summary.write_bytes(raw)
        self.sf[1][s.AMOUNT] = "12346"
        self.export()
        self.assertEqual(self.invoke(*self.approved), 2)
        self.factory.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_rehashed_wrong_pins(self):
        for name in ("site_guid", "web_guid", "url", *s.LIST_IDS):
            pin = deepcopy(self.pin)
            if name in s.LIST_IDS:
                pin["lists"][name] = GUID
            else:
                pin[name] = "invalid"
            raw = s.json_bytes(pin)
            (self.base / "pin.json").write_bytes(raw)
            self.approved[self.approved.index("--pin-sha256") + 1] = s.sp.digest(raw)
            self.assertEqual(self.invoke(*self.approved), 2, name)
        self.factory.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_expected_list_guids_case_insensitive(self):
        args = SimpleNamespace(pin=str(self.base / "pin.json"), approval="PO-APPROVED:#294",
                               pin_sha256=s.sp.digest((self.base / "pin.json").read_bytes()))
        expected = {name: guid.upper() for name, guid in s.LIST_IDS.items()}
        lock, pin = s.sp.execute_gate(args, expected_lists=expected)
        self.assertIs(lock, self.lock)
        self.assertEqual(pin, self.pin)

    def test_site_list_lookup_gates(self):
        for attr in ("bad_site", "wrong_path", "bad_lookup"):
            with patch.object(self, attr, True):
                self.assertEqual(self.invoke(*self.approved), 2)
                self.assertFalse(self.out.exists())
                self.assertIsNone(self.client.graph._token)

    def test_live_reference_preflight(self):
        self.data[s.ACT][0]["WorkIdLookupId"] = "2"
        self.assertEqual(self.invoke(*self.approved), 2)
        self.assertIn("OTHER_REFERENCE", self.error)
        self.assertFalse(self.out.exists())

    def test_etag_changed_after_backup(self):
        def drift(name, raw):
            if (self.out / "backup.json").exists():
                raw["@odata.etag"] = '"later"'
        self.modify = drift
        self.assertEqual(self.invoke(*self.approved), 2)
        self.assertIn("ETAG_CHANGED", self.error)
        self.assertFalse(self.writes)

    def test_rest_etag_changed_before_recycle(self):
        def drift(name, raw):
            if self.writes:
                self.rest_tag = '"later"'
        self.modify = drift
        self.assertEqual(self.invoke(*self.approved), 2)
        self.assertIn("ETAG_CHANGED", self.error)
        self.assertEqual(len(self.writes), 5)

    def test_unexpected_recycle_response_keeps_pending(self):
        original = self.rest

        def bad_response(request):
            response = original(request)
            return self.response({"d": {}}) if request.method == "POST" else response
        self.rest = bad_response
        self.assertEqual(self.invoke(*self.approved), 2)
        self.assertIn("RECYCLE_RESULT_INVALID", self.error)
        self.assertEqual(self.journal()[-1]["status"], "PENDING")

    def test_invalid_annotation_cannot_fallback(self):
        for tag in (None, "*", 'W/"*"', '"x"\r\n'):
            self.tag = tag
            self.assertEqual(self.invoke(*self.approved), 2)
            self.assertIn("ETAG_INVALID", self.error)
        self.assertFalse(self.out.exists())

    def test_fsync_backup_failure(self):
        with patch.object(s.os, "fsync", side_effect=OSError("sensitive")):
            self.assertEqual(self.invoke(*self.approved), 2)
        self.assertNotIn("sensitive", self.error)
        self.assertFalse(self.writes)

    def test_conflict_stops_immediately(self):
        self.fail_at = 1
        self.assertEqual(self.invoke(*self.approved), 2)
        self.assertIn("ETAG_CONFLICT", self.error)
        self.assertEqual(len(self.writes), 1)
        self.assertEqual([e["status"] for e in self.journal()], ["PENDING"])

    def test_create_race(self):
        self.race = True
        self.assertEqual(self.invoke(*self.approved), 2)
        self.assertIn("CREATE_ALREADY_EXISTS", self.error)
        self.assertEqual(len(self.writes), 3)

    def test_create_failure(self):
        self.fail_at = 4
        self.assertEqual(self.invoke(*self.approved), 2)
        self.assertIn("CREATE_FAILED", self.error)
        self.assertEqual(len(self.writes), 4)

    def test_repoint_conflict(self):
        self.fail_at = 5
        self.assertEqual(self.invoke(*self.approved), 2)
        self.assertIn("ETAG_CONFLICT", self.error)
        self.assertEqual(len(self.writes), 5)

    def test_repoint_not_observed(self):
        self.ignore_repoint = True
        self.assertEqual(self.invoke(*self.approved), 2)
        self.assertIn("ROW_CHANGED", self.error)
        self.assertEqual(len(self.writes), 5)

    def test_opp_drift_before_repoint(self):
        def drift(name, raw):
            if name == s.OPP and self.writes:
                raw["fields"]["WorkIdLookupId"] = "9"
        self.modify = drift
        self.assertEqual(self.invoke(*self.approved), 2)
        self.assertEqual(len(self.writes), 4)

    def test_recycle_reread_source(self):
        def drift(name, raw):
            if name == s.WORK and raw["id"] == "2" and len(self.writes) == 5:
                raw["fields"]["Source"] = s.PAST
        self.modify = drift
        self.assertEqual(self.invoke(*self.approved), 2)
        self.assertIn("ROW_CHANGED", self.error)
        self.assertEqual(len(self.writes), 5)

    def test_recycle_conflict(self):
        self.fail_at = 6
        self.assertEqual(self.invoke(*self.approved), 2)
        self.assertIn("ETAG_CONFLICT", self.error)
        self.assertEqual(len(self.writes), 6)
        self.assertEqual(self.journal()[-1]["status"], "PENDING")

    def test_late_reference(self):
        original = deepcopy(self.data)
        for name in (s.OPP, s.ACT, s.SUB):
            self.data = deepcopy(original)
            self.ref = name
            self.out = self.base / name
            self.writes.clear()
            self.assertEqual(self.invoke(*self.approved), 2)
            self.assertIn("REFERENCE_REMAINS", self.error)
            self.assertEqual(len(self.writes), 5)


if __name__ == "__main__":
    unittest.main()
