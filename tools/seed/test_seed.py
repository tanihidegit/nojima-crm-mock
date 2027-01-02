"""Validation of provisioning/schema/lists.json and the synthetic seed (stdlib only).

Run: python -I tools/seed/test_seed.py
(-I does not put the script dir on sys.path, so gen_seed is loaded by path.)
"""
import csv
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "provisioning" / "schema" / "lists.json"
SAMPLE = ROOT / "provisioning" / "sample"
# Eastern Toyama cities used by the hand-extended committed sample (30 rows, 2026-11-25).
SAMPLE_EXTRA_CITIES = ["魚津市", "黒部市", "滑川市", "入善町", "朝日町", "上市町", "立山町", "富山市"]

spec = importlib.util.spec_from_file_location("gen_seed", Path(__file__).resolve().parent / "gen_seed.py")
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)

TYPES = {"Text", "Note", "Choice", "MultiChoice", "DateTime", "Number", "Currency", "Lookup", "Boolean", "User", "Calculated"}
FIELD_KEYS = {"internalName", "displayName", "type", "required", "indexed", "unique", "choices", "lookupList", "lookupField"}
LIMIT_KEYS = {"min", "max", "maxLength"}  # optional value limits (ActivityLogs only)
AUTO_NUMBER_KEYS = {"prefix", "width", "mode", "retryLimit"}
VIEW_KEYS = {"name", "query", "fields", "rowLimit", "viewType"}
LIST_KEYS = {"name", "internalName", "template", "fields", "views"}
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,31}$")
SCHEMA_DOC = json.loads(SCHEMA.read_text(encoding="utf-8"))
LISTS = {l["internalName"]: l for l in SCHEMA_DOC["lists"]}


class SchemaTests(unittest.TestCase):
    def test_top_level(self):
        self.assertEqual(set(SCHEMA_DOC), {"schemaVersion", "lists"})
        self.assertEqual(SCHEMA_DOC["schemaVersion"], 1)
        self.assertEqual({l["name"] for l in SCHEMA_DOC["lists"]}, {"顧客V1(検証用)", "物件", "進行中物件", "活動履歴", "商談", "アフター管理", "業者マスタ", "協力業者割当", "入金管理", "月次入金スナップショット", "月次入金スナップショット明細", "顧客インポート照合台帳", "設備メーカー仕様", "点検記録", "契約", "商談区分マスタ", "社内担当者マスタ", "ペット情報"})

    def test_lists_and_fields(self):
        self.assertEqual(len(LISTS), len(SCHEMA_DOC["lists"]), "list internalNames unique")
        for l in SCHEMA_DOC["lists"]:
            self.assertEqual(set(l), LIST_KEYS)
            self.assertEqual(l["template"], "genericList")
            self.assertRegex(l["internalName"], NAME_RE)
            names = [f["internalName"] for f in l["fields"]]
            self.assertEqual(len(names), len(set(names)), l["name"] + ": internalNames unique")
            self.assertLessEqual(sum(1 for f in l["fields"] if f["indexed"]), 20, "index limit 20")
            for f in l["fields"]:
                field_keys = set(f) - LIMIT_KEYS
                expected_keys = (FIELD_KEYS | {"formula", "outputType", "fieldRef"}
                                 if f["type"] == "Calculated" else FIELD_KEYS)
                self.assertIn(field_keys - {"autoNumber"}, (expected_keys, expected_keys | {"default"}), f["internalName"])
                if set(f) & LIMIT_KEYS and (l["internalName"], f["internalName"]) != ("AfterService", "HandoverRequestKey"):
                    self.assertIn(l["internalName"], ("ActivityLogs", "Opportunities", "CustomerImportLedger"), "limits are new-list only (existing columns are untouched)")
                self.assertRegex(f["internalName"], NAME_RE)
                self.assertTrue(f["internalName"].isascii() and len(f["internalName"]) <= 32)
                self.assertIn(f["type"], TYPES)
                for k in ("required", "indexed", "unique"):
                    self.assertIsInstance(f[k], bool)
                if f["unique"]:
                    self.assertTrue(f["indexed"], "unique requires index")
                if f["type"] in ("Choice", "MultiChoice"):
                    self.assertTrue(f["choices"] and len(set(f["choices"])) == len(f["choices"]))
                else:
                    self.assertEqual(f["choices"], [])
                if "default" in f:
                    if f["type"] == "Choice":
                        self.assertIn(f["default"], f["choices"], f["internalName"])
                    else:
                        self.assertEqual("DateTime", f["type"], f["internalName"])
                        self.assertEqual("[today]", f["default"], f["internalName"])
                if "autoNumber" in f:
                    self.assertEqual(("Text", True, True), (f["type"], f["required"], f["unique"]), f["internalName"])
                    self.assertEqual(AUTO_NUMBER_KEYS, set(f["autoNumber"]), f["internalName"])
                    self.assertRegex(f["autoNumber"]["prefix"], r"^[A-Z]+-?$")
                    self.assertIn(f["autoNumber"]["width"], range(4, 13))
                    self.assertEqual("tenant-adapter-retry-required", f["autoNumber"]["mode"])
                    self.assertEqual(3, f["autoNumber"]["retryLimit"])

    def test_dedup_state_has_explicit_default(self):
        field = next(f for f in LISTS["CustomersV1"]["fields"]
                     if f["internalName"] == "DedupState")
        self.assertEqual(field["default"], "通常")

    def test_no_builtin_or_existing_columns_declared(self):
        # planner (PR #24) refuses Title/ID/... ; existing production columns must not be created
        reserved = {"Title", "ID", "Created", "Modified", "Author", "Editor", "LinkTitle"}
        for l in SCHEMA_DOC["lists"]:
            for f in l["fields"]:
                self.assertNotIn(f["internalName"], reserved, l["internalName"])
                self.assertFalse(f["internalName"].lower().startswith("odata"), f["internalName"])
        # the new Customers list must not be able to collide with the existing production list
        self.assertNotIn("顧客", {l["name"] for l in SCHEMA_DOC["lists"]})
        self.assertNotIn("Customers", LISTS)

    def test_no_neq_in_views(self):
        for l in SCHEMA_DOC["lists"]:
            for v in l["views"]:
                self.assertNotIn("<Neq", v["query"], v["name"])
        views = json.loads((ROOT / "provisioning" / "views" / "views.json").read_text(encoding="utf-8-sig"))
        for l in views["lists"]:
            for v in l["views"]:
                self.assertNotIn("<Neq", v.get("caml", ""), v["name"])

    def test_lookups_resolve(self):
        for l in SCHEMA_DOC["lists"]:
            by_name = {x["internalName"]: x for x in l["fields"]}
            for f in l["fields"]:
                if f["type"] == "Lookup":
                    self.assertIn(f["lookupList"], LISTS, f["internalName"])
                    tgt = {x["internalName"] for x in LISTS[f["lookupList"]]["fields"]}
                    self.assertIn(f["lookupField"], tgt)
                    if l["internalName"] == "AfterService":
                        code_col = {"Customer": "CustomerCode", "Property": "PropertyCode", "RelatedWork": "RelatedWorkCode"}[f["internalName"]]
                        self.assertEqual(f["internalName"] == "RelatedWork", f["indexed"], "AfterService lookup indexing is explicit")
                        self.assertTrue(by_name[code_col]["indexed"], code_col + " must be indexed")
                    elif l["internalName"] == "PropertyEquipment" and f["internalName"] == "Vendor":
                        self.assertFalse(f["indexed"], "optional equipment vendor lookup is intentionally unindexed")
                    else:
                        self.assertTrue(f["indexed"], "lookup columns are indexed")
                else:
                    self.assertIsNone(f["lookupList"])
                    self.assertIsNone(f["lookupField"])

    def test_views(self):
        need = {"顧客検索", "顧客別工事履歴"}
        have = set()
        for l in SCHEMA_DOC["lists"]:
            fnames = {f["internalName"] for f in l["fields"]} | {"Title"}
            for v in l["views"]:
                have.add(v["name"])
                self.assertTrue(set(v) in (VIEW_KEYS, VIEW_KEYS - {"viewType"}))
                self.assertIsInstance(v["rowLimit"], int)
                self.assertTrue(0 < v["rowLimit"] <= 5000)
                self.assertTrue(v["fields"] and set(v["fields"]) <= fnames, v["name"])
                root = ET.fromstring("<Query>" + v["query"] + "</Query>")  # well-formed CAML
                for ref in root.iter("FieldRef"):
                    self.assertIn(ref.get("Name"), fnames, v["name"])
                    # filtering/sorting columns must be indexed (list view threshold) unless it is Title
        self.assertTrue(need <= have)

    def test_view_sort_filter_columns_indexed(self):
        for l in SCHEMA_DOC["lists"]:
            idx = {f["internalName"] for f in l["fields"] if f["indexed"]}
            for v in l["views"]:
                first = ET.fromstring("<Query>" + v["query"] + "</Query>").find(".//FieldRef")
                if first is not None:
                    self.assertIn(first.get("Name"), idx, v["name"] + ": first filter/sort column")


DATA = gen.generate()
# 1000-scale ActivityLogs digest (updated after adding optional ErrorCode="" column for Power Automate Flow sync; existing 11 columns unchanged).
ACTIVITY_DIGEST = "55c23b8492457b74bcbefe4dd8f9951f23792868308c92b290358ae99cb284ea"


def by(rows, key):
    return {r[key]: r for r in rows}


class SeedTests(unittest.TestCase):
    def test_determinism(self):
        self.assertEqual(DATA, gen.generate())
        self.assertNotEqual(DATA, gen.generate(seed=1))

    def test_1000_scale_fixture_is_deterministic(self):
        """The 1,000-customer workload is deterministic, not wall-clock based."""
        first = gen.generate(count=1000, seed=gen.SEED)
        second = gen.generate(count=1000, seed=gen.SEED)
        self.assertEqual(first, second)
        self.assertEqual(len(first["customers"]), 1008)
        self.assertGreaterEqual(len(first["work_history"]), 500)
        digest = hashlib.sha256(
            repr(first).encode("utf-8")).hexdigest()
        self.assertEqual(digest, "3ea7a3df2e5d150343cb6c3aadac137b94f01b298793fff2472faaf70db9bd12")

    def test_counts(self):
        self.assertGreaterEqual(len(DATA["customers"]), 1000)
        self.assertGreater(len(DATA["properties"]), len(DATA["customers"]) * 0.9)
        self.assertGreater(len(DATA["work_history"]), 500)

    def _check_integrity(self, d, full):
        cs, ps, ws = d["customers"], d["properties"], d["work_history"]
        cust, prop = by(cs, "CustomerId"), by(ps, "PropertyId")
        self.assertEqual(len(cust), len(cs), "CustomerId unique")
        self.assertEqual(len(prop), len(ps), "PropertyId unique")
        self.assertEqual(len(by(ws, "WorkId")), len(ws), "WorkId unique")
        ch = {f["internalName"]: f for f in LISTS["CustomersV1"]["fields"]}
        for c in cs:
            self.assertRegex(c["CustomerId"], r"^C\d{4}$")
            self.assertTrue(c["Title"].endswith("(架空)"))
            self.assertIn(c["CustomerType"], ch["CustomerType"]["choices"])
            self.assertIn(c["CustomerStatus"], ch["CustomerStatus"]["choices"])
            self.assertIn(c["DedupState"], ch["DedupState"]["choices"])
            self.assertLessEqual(date.fromisoformat(c["RegisteredOn"]), gen.TODAY)
        for p in ps:
            self.assertRegex(p["PropertyId"], r"^B\d{4}$")
            self.assertIn(p["Customer"], cust)
            self.assertEqual(p["Customer"], p["CustomerCode"])
            self.assertIn(p["City"], gen.CITIES + ([] if full else SAMPLE_EXTRA_CITIES))
            self.assertIn(p["BuildingType"], {x for f in LISTS["Properties"]["fields"] if f["internalName"] == "BuildingType" for x in f["choices"]})
        wf = {f["internalName"]: f for f in LISTS["WorkHistory"]["fields"]}
        for w in ws:
            self.assertRegex(w["WorkId"], r"^W\d{5}$")
            self.assertIn(w["Customer"], cust)
            self.assertEqual(w["Customer"], w["CustomerCode"])
            self.assertIn(w["Property"], prop)
            self.assertEqual(w["Property"], w["PropertyCode"])
            self.assertEqual(prop[w["Property"]]["Customer"], w["Customer"], "property belongs to same customer")
            for k in ("WorkClass", "WorkType", "WorkStatus", "Source"):
                self.assertIn(w[k], wf[k]["choices"])
            self.assertEqual(gen.TITLE_TYPE[w["Title"][:-4]], w["WorkType"], "title/type consistent")
            s = date.fromisoformat(w["StartDate"])
            if w["WorkStatus"] == gen.DELIVERED:
                e = date.fromisoformat(w["CompletedOn"])
                self.assertLessEqual(s, e)
                self.assertLessEqual(e, gen.TODAY)
                self.assertGreater(int(w["Amount"]), 0)
            else:
                self.assertIn(w["WorkStatus"], set(gen.PRE_CONSTRUCTION) | set(gen.IN_CONSTRUCTION))
                self.assertEqual(w["CompletedOn"], "")
                self.assertEqual(w["Amount"], "")
                if w["WorkStatus"] in gen.PRE_CONSTRUCTION:
                    self.assertGreaterEqual(s, gen.TODAY)
                else:
                    self.assertLessEqual(s, gen.TODAY)
        if full:
            self._check_status_rules(cs, ws)

    def _check_status_rules(self, cs, ws):
        cls = {}
        for w in ws:
            cls.setdefault(w["CustomerCode"], set()).add(w["WorkClass"])
        for c in cs:
            kinds = cls.get(c["CustomerId"], set())
            if c["DedupState"] == "重複候補" and c["RegisteredOn"] == gen.TODAY.isoformat():
                continue  # newly registered duplicate candidates have no history
            if c["CustomerStatus"] == "OB":
                self.assertIn("通常", kinds)
            elif c["CustomerStatus"] == "小口のみ":
                self.assertEqual(kinds, {"小口"})
            else:
                self.assertEqual(kinds, set())

    def test_integrity_full(self):
        self._check_integrity(DATA, True)

    def test_dedup_rule(self):
        seen = {}
        for c in DATA["customers"]:
            seen.setdefault((c["NameNormalized"], c["Area"]), []).append(c)
        groups = [g for g in seen.values() if len(g) > 1]
        self.assertEqual(len(groups), 8)
        for g in groups:
            self.assertTrue(all(c["DedupState"] == "重複候補" for c in g))
        flagged = [c for c in DATA["customers"] if c["DedupState"] == "重複候補"]
        self.assertEqual(len(flagged), 16, "no unexplained candidates")

    def test_search_variant_and_active_work_coverage(self):
        titles = {c["Title"] for c in DATA["customers"]}
        self.assertTrue(set(gen.EDGE_CASE_CORP_NAMES) <= titles)
        long_name = max(gen.EDGE_CASE_CORP_NAMES, key=len)
        self.assertGreaterEqual(len(long_name), 30)
        self.assertEqual(gen.normalize_name("株式会社ＡＢＣ住建(架空)"), "abc住建")
        self.assertEqual(gen.normalize_name("株式会社ｱｵﾊﾞ住建(架空)"), "アオバ住建")
        active = [w for w in DATA["work_history"] if w["WorkStatus"] != gen.DELIVERED]
        self.assertTrue(active)
        active_status = {w["WorkStatus"] for w in active}
        self.assertTrue(active_status <= set(gen.PRE_CONSTRUCTION) | set(gen.IN_CONSTRUCTION))
        self.assertTrue(active_status & set(gen.PRE_CONSTRUCTION))
        self.assertTrue(active_status & set(gen.IN_CONSTRUCTION))

    def test_no_phone_like_or_street_data(self):
        pat = re.compile(r"\d{2,4}-\d{2,4}-\d{3,4}|\d{10,}|@|丁目|番地")
        for rows in DATA.values():
            for r in rows:
                for k, v in r.items():
                    if k == "Amount":
                        continue
                    self.assertIsNone(pat.search(str(v)), (k, v))

    def test_csv_headers_match_schema(self):
        for key, lst in (("customers", "CustomersV1"), ("properties", "Properties"), ("work_history", "WorkHistory")):
            names = {f["internalName"] for f in LISTS[lst]["fields"]} | {"Title"}
            self.assertTrue(set(gen.HEADERS[key]) <= names, key)
            for f in LISTS[lst]["fields"]:
                if f["required"]:
                    self.assertIn(f["internalName"], gen.HEADERS[key])

    def test_committed_sample(self):
        d = {}
        for k in ("customers", "properties", "work_history"):
            with open(SAMPLE / (k + ".csv"), encoding="utf-8-sig", newline="") as fh:
                d[k] = list(csv.DictReader(fh))
            self.assertLessEqual(len(d[k]), 30, k + " sample rows")
            self.assertGreater(len(d[k]), 0)
        self._check_integrity(d, False)
        self._check_status_rules(d["customers"], d["work_history"])
        self.assertTrue(set(gen.EDGE_CASE_CORP_NAMES) <= {c["Title"] for c in d["customers"]})
        sample_status = {w["WorkStatus"] for w in d["work_history"]}
        self.assertIn("デザイナー打合せ開始", sample_status)
        self.assertTrue(sample_status & set(gen.IN_CONSTRUCTION))

    def test_completion_fiscal_year_is_a_calculated_column_not_seeded(self):
        field = {f["internalName"]: f for f in LISTS["WorkHistory"]["fields"]}["CompletionFiscalYear"]
        self.assertEqual("Calculated", field["type"])
        self.assertEqual('=IF(完成引渡日="","",YEAR(完成引渡日)-IF(MONTH(完成引渡日)<4,1,0))', field["formula"])
        self.assertEqual("Number", field["outputType"])
        self.assertEqual(["CompletedOn"], field["fieldRef"])
        self.assertNotIn("CompletionFiscalYear", gen.HEADERS["work_history"])
        with open(SAMPLE / "work_history.csv", encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
        self.assertTrue(rows)
        self.assertNotIn("CompletionFiscalYear", rows[0])

    def test_properties_built_age_band_schema_calculation_and_sample(self):
        pf = {f["internalName"]: f for f in LISTS["Properties"]["fields"]}
        band = pf["BuiltAgeBand"]
        self.assertEqual("築年帯", band["displayName"])
        self.assertEqual("Choice", band["type"])
        self.assertFalse(band["required"])
        self.assertTrue(band["indexed"])
        self.assertFalse(band["unique"])
        self.assertEqual(["1ヶ月点検", "1年点検", "2年点検", "10年点検", "20年点検", "20年以上", "未実施", "要望なし"], band["choices"])
        self.assertIsNone(band["lookupList"])
        self.assertIsNone(band["lookupField"])
        self.assertNotIn("default", band)
        for v in LISTS["Properties"]["views"]:
            self.assertNotIn("築年帯別ボード", v["name"], "Kanban board view is configured in SharePoint UI / views.json, not CAML")

        # 2026年基準・境界値テスト
        cases = [
            (2026, "1ヶ月点検"), (2025, "1年点検"),
            (2024, "2年点検"), (2023, "10年点検"), (2016, "10年点検"),
            (2015, "20年点検"), (2006, "20年点検"),
            (2005, "20年以上"), (1965, "20年以上"),
            ("", ""), (None, ""),
        ]
        for year, expected in cases:
            with self.subTest(year=year):
                self.assertEqual(expected, gen.calc_built_age_band(year))

        with open(SAMPLE / "properties.csv", encoding="utf-8-sig", newline="") as fh:
            props = list(csv.DictReader(fh))
        for p in props:
            # Sample CSV keeps its existing 6-band values (not regenerated).
            if p["BuiltAgeBand"]:
                self.assertIn(p["BuiltAgeBand"], band["choices"])
        with open(ROOT / "tools" / "loader" / "tests" / "fixtures" / "properties.csv", encoding="utf-8-sig", newline="") as fh:
            self.assertEqual(props, list(csv.DictReader(fh)))

    def test_no_local_absolute_paths_in_deliverables(self):
        bad = re.compile(r"[A-Za-z]:[\\/](Users|orca)|/Users/|/home/")
        files = [SCHEMA, Path(gen.__file__), Path(__file__)]
        files += list((ROOT / "docs" / "impl").glob("*.md")) + list(SAMPLE.glob("*.csv"))
        for f in files:
            txt = f.read_text(encoding="utf-8-sig")
            if f.name == Path(__file__).name:  # skip this file's own regex literal
                txt = txt.replace(bad.pattern, "")
                txt = "\n".join(l for l in txt.splitlines() if "bad = re.compile" not in l)
            self.assertIsNone(bad.search(txt), str(f.relative_to(ROOT)))


class ActivityLogsSeedTests(unittest.TestCase):
    """Issue #95 Sprint 1: ActivityLogs sample/seed (fictional rows that reference the existing sample customers/works)."""

    COLS = ["Title", "ActivityType", "ActivityDateTime", "AssignedTo", "CustomerId", "WorkId", "DurationMinutes",
            "Summary", "NextActionDate", "NextActionNote", "Outcome", "ErrorCode"]

    @staticmethod
    def read(path):
        with open(path, encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh))

    def test_headers_are_title_plus_schema_order(self):
        self.assertEqual(self.COLS, gen.HEADERS["activity_logs"])
        self.assertEqual(["Title"] + [f["internalName"] for f in LISTS["ActivityLogs"]["fields"]], gen.HEADERS["activity_logs"])

    def check_rows(self, rows, customers, works):
        types = set(LISTS["ActivityLogs"]["fields"][0]["choices"])
        outcomes = set(next(f for f in LISTS["ActivityLogs"]["fields"] if f["internalName"] == "Outcome")["choices"])
        for r in rows:
            self.assertTrue(r["Title"].endswith("(架空)"), r["Title"])
            self.assertIn(r["ActivityType"], types)
            self.assertRegex(r["ActivityDateTime"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00$")
            self.assertLessEqual(date.fromisoformat(r["ActivityDateTime"][:10]), gen.TODAY)
            self.assertTrue(r["AssignedTo"])
            self.assertIn(r["CustomerId"], customers)
            self.assertTrue(0 <= int(r["DurationMinutes"]) <= 720)
            self.assertLessEqual(len(r["Summary"]), 10000)
            self.assertLessEqual(len(r["NextActionNote"]), 2000)
            if r["WorkId"]:
                self.assertEqual(r["CustomerId"], works[r["WorkId"]], "a linked work belongs to the same customer")
            if r["NextActionDate"]:
                self.assertGreater(date.fromisoformat(r["NextActionDate"]), date.fromisoformat(r["ActivityDateTime"][:10]))
            if r["Outcome"]:
                self.assertIn(r["Outcome"], outcomes)
        self.assertIsNone(re.compile(r"@|0[0-9]{1,4}-[0-9]{1,4}-[0-9]{3,4}|〒").search(" ".join(" ".join(str(v) for v in r.values()) for r in rows)))

    def test_full_seed_is_deterministic_and_consistent(self):
        data = gen.generate()
        rows = gen.generate_activity_logs(data)
        self.assertEqual(rows, gen.generate_activity_logs(gen.generate()))
        self.assertGreater(len(rows), 0)
        self.check_rows(rows, {c["CustomerId"] for c in data["customers"]}, {w["WorkId"]: w["CustomerCode"] for w in data["work_history"]})

    def test_1000_scale_activity_logs_are_pinned(self):
        data = gen.generate(count=1000, seed=gen.SEED)
        rows = gen.generate_activity_logs(data)
        self.assertEqual(1406, len(rows))
        self.assertEqual(rows, gen.generate_activity_logs(gen.generate(count=1000, seed=gen.SEED)))
        self.assertEqual(ACTIVITY_DIGEST, hashlib.sha256(repr(rows).encode("utf-8")).hexdigest())

    def test_generate_keeps_the_existing_three_lists_only(self):
        self.assertEqual({"customers", "properties", "work_history"}, set(gen.generate()))   # existing digest stays valid

    def test_committed_sample(self):
        rows = self.read(SAMPLE / "activity_logs.csv")
        self.assertEqual(30, len(rows))
        customers = {c["CustomerId"] for c in self.read(SAMPLE / "customers.csv")}
        works = {w["WorkId"]: w["CustomerCode"] for w in self.read(SAMPLE / "work_history.csv")}
        self.check_rows(rows, customers, works)
        self.assertTrue(all("C1001" <= r["CustomerId"] <= "C1030" for r in rows))
        self.assertEqual({"訪問", "電話", "メール", "商談", "契約", "その他"}, {r["ActivityType"] for r in rows})
        self.assertEqual({"成果あり", "情報収集", "不在", "継続", "その他"}, {r["Outcome"] for r in rows})
        self.assertTrue(any(r["WorkId"] for r in rows) and any(not r["WorkId"] for r in rows))

    def test_sample_is_reproducible_from_the_generator(self):
        cust = sorted((c for c in self.read(SAMPLE / "customers.csv") if c["CustomerId"] <= "C1030"), key=lambda c: c["CustomerId"])
        rows = gen.make_activities(cust, self.read(SAMPLE / "work_history.csv"), count=30)
        self.assertEqual(rows, [{k: r[k] for k in gen.HEADERS["activity_logs"]} for r in rows])
        got = self.read(SAMPLE / "activity_logs.csv")
        self.assertEqual([{k: str(v) for k, v in r.items()} for r in rows], got)

    def test_loader_fixture_matches_the_sample(self):
        self.assertEqual((SAMPLE / "activity_logs.csv").read_bytes(), (ROOT / "tools" / "loader" / "tests" / "fixtures" / "activity_logs.csv").read_bytes())


class OpportunitiesSampleTests(unittest.TestCase):
    """Opportunities (商談): SF-aligned 7 phases + Outcome/LostReason separation + indexed keys & views; fictional sample."""

    PHASES = ["1.資料請求/問い合わせ", "2.初回接客", "3.資金計画", "4.土地提案/決定",
              "5.プラン申込/概算見積り", "6.プラン修正/本見積り", "7.契約"]
    OUTCOMES = ["進行中", "成約", "失注", "契約解除"]
    LOST_REASONS = ["融資不可", "競合", "家族の反対", "計画中止", "連絡不通", "その他"]
    YOMI_RANKS = ["Close", "A", "B", "C"]
    DESIRED_TIMINGS = ["すぐにでも", "半年以内", "1年以内", "2,3年以内", "未定"]
    WORK_CATEGORIES = ["新築工事", "リフォーム工事(100万円以上)", "小口工事(100万円未満)", "増改築工事", "大規模リノベーション"]
    LEAD_SOURCES = ["WEB検索", "LINE", "Instagram", "YouTube", "知人の紹介", "業者からの紹介",
                    "イエタッグ", "折込チラシ", "建築現場を見て", "その他"]

    @staticmethod
    def read(name):
        with open(SAMPLE / name, encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh))

    def test_opportunity_work_property_links_are_bidirectional_and_consistent(self):
        f = {x["internalName"]: x for x in LISTS["Opportunities"]["fields"]}
        self.assertEqual(("Properties", "PropertyId"), (f["Property"]["lookupList"], f["Property"]["lookupField"]))
        self.assertFalse(f["Property"]["required"] or f["PropertyCode"]["required"])
        w = {x["internalName"]: x for x in LISTS["WorkHistory"]["fields"]}
        self.assertEqual(("Opportunities", "OpportunityId"), (w["Opportunity"]["lookupList"], w["Opportunity"]["lookupField"]))
        self.assertIn("Opportunity転記", w["Source"]["choices"])
        self.assertIn("Opportunity転記(廃棄)", w["Source"]["choices"])
        opps = {r["OpportunityId"]: r for r in self.read("opportunities.csv")}
        works = {r["WorkId"]: r for r in self.read("work_history.csv")}
        props = {r["PropertyId"]: r for r in self.read("properties.csv")}
        linked = 0
        for o in opps.values():
            self.assertEqual(o["Property"], o["PropertyCode"], o["OpportunityId"])
            if o["Property"]:
                self.assertEqual(o["CustomerCode"], props[o["Property"]]["CustomerCode"], o["OpportunityId"])
        for wk in works.values():
            self.assertEqual(wk["Opportunity"], wk["OpportunityCode"], wk["WorkId"])
            if wk["Opportunity"]:
                linked += 1
                o = opps[wk["Opportunity"]]
                self.assertEqual(wk["WorkId"], o["WorkId"], "WorkHistory.Opportunity <-> Opportunities.WorkId")
                self.assertEqual((o["Phase"], o["Outcome"]), ("7.契約", "成約"))
                self.assertEqual(wk["CustomerCode"], o["CustomerCode"])
                self.assertEqual(wk["PropertyCode"], o["PropertyCode"])
        self.assertGreaterEqual(linked, 3)

    def test_opportunity_work_links_have_no_orphans_in_either_direction(self):
        opps = {r["OpportunityId"]: r for r in self.read("opportunities.csv")}
        works = {r["WorkId"]: r for r in self.read("work_history.csv")}
        for oid, o in opps.items():
            if o["WorkId"]:
                self.assertIn(o["WorkId"], works, "%s.WorkId orphan" % oid)
                self.assertEqual(oid, works[o["WorkId"]]["Opportunity"], "%s -> %s reverse link" % (oid, o["WorkId"]))
        for wid, w in works.items():
            if w["Opportunity"]:
                self.assertIn(w["Opportunity"], opps, "%s.Opportunity orphan" % wid)
                self.assertEqual(wid, opps[w["Opportunity"]]["WorkId"], "%s -> %s reverse link" % (wid, w["Opportunity"]))

    def test_phase_outcome_and_sf_choices_match_spec(self):
        f = {x["internalName"]: x for x in LISTS["Opportunities"]["fields"]}
        self.assertEqual(self.PHASES, f["Phase"]["choices"])
        self.assertEqual("1.資料請求/問い合わせ", f["Phase"]["default"])
        self.assertTrue(f["Phase"]["required"] and f["Phase"]["indexed"])
        self.assertEqual(self.OUTCOMES, f["Outcome"]["choices"])
        self.assertEqual("進行中", f["Outcome"]["default"])
        self.assertTrue(f["Outcome"]["required"] and f["Outcome"]["indexed"])
        self.assertEqual(self.LOST_REASONS, f["LostReason"]["choices"])
        self.assertTrue(not f["LostReason"]["required"] and f["LostReason"]["indexed"])
        self.assertEqual(self.YOMI_RANKS, f["YomiRank"]["choices"])
        self.assertTrue(not f["YomiRank"]["required"] and f["YomiRank"]["indexed"])
        self.assertEqual(self.DESIRED_TIMINGS, f["DesiredTiming"]["choices"])
        self.assertTrue(not f["DesiredTiming"]["required"] and f["DesiredTiming"]["indexed"])
        self.assertEqual(self.WORK_CATEGORIES, f["WorkCategory"]["choices"])
        self.assertTrue(not f["WorkCategory"]["required"] and f["WorkCategory"]["indexed"])
        self.assertEqual(self.LEAD_SOURCES, f["LeadSource"]["choices"])
        self.assertTrue(not f["LeadSource"]["required"] and f["LeadSource"]["indexed"])
        self.assertEqual("Choice", f["DecisionMaker"]["type"])
        self.assertEqual(["本人", "妻", "夫", "夫婦", "親族", "法人代表", "その他"], f["DecisionMaker"]["choices"])
        self.assertFalse(f["DecisionMaker"]["required"])

    def test_lookups_key_and_index_budget(self):
        fields = LISTS["Opportunities"]["fields"]
        f = {x["internalName"]: x for x in fields}
        self.assertEqual(("CustomersV1", "CustomerId"), (f["CustomerId"]["lookupList"], f["CustomerId"]["lookupField"]))
        self.assertNotEqual("Title", f["CustomerId"]["lookupField"])
        self.assertEqual(("WorkHistory", "WorkId"), (f["WorkId"]["lookupList"], f["WorkId"]["lookupField"]))
        self.assertTrue(f["CustomerId"]["required"] and f["CustomerId"]["indexed"] and not f["WorkId"]["required"] and f["WorkId"]["indexed"])
        self.assertEqual("Text", f["CustomerCode"]["type"])
        self.assertTrue(f["CustomerCode"]["required"] and f["CustomerCode"]["indexed"] and not f["CustomerCode"]["unique"])
        self.assertTrue(f["OpportunityId"]["unique"] and f["OpportunityId"]["indexed"] and f["OpportunityId"]["required"])
        self.assertEqual((0, 100), (f["Probability"]["min"], f["Probability"]["max"]))
        self.assertEqual(("Text", False, False, False),
                         (f["WorkCreationLock"]["type"], f["WorkCreationLock"]["required"],
                          f["WorkCreationLock"]["indexed"], f["WorkCreationLock"]["unique"]))
        self.assertEqual(("Number", False, False, False, 0),
                         (f["LockToken"]["type"], f["LockToken"]["required"],
                          f["LockToken"]["indexed"], f["LockToken"]["unique"], f["LockToken"]["min"]))
        indexed_count = sum(1 for x in fields if x["indexed"])
        self.assertLessEqual(indexed_count, 20, "SharePoint index limit (20) exceeded")
        self.assertEqual(16, indexed_count)

    def test_views_are_threshold_safe_no_neq_and_within_lookup_limit(self):
        views = LISTS["Opportunities"]["views"]
        fields = {x["internalName"]: x for x in LISTS["Opportunities"]["fields"]}
        self.assertEqual(["進行中の商談", "フェーズ別商談", "顧客別商談", "終了商談一覧"], [v["name"] for v in views])
        for v in views:
            self.assertNotIn("<Neq", v["query"], v["name"])
            self.assertNotIn("営業フェーズ別ボード", v["name"], "Kanban board view is configured in SharePoint UI, not CAML")
            lookup_person = [c for c in v["fields"] if fields.get(c, {}).get("type") in ("Lookup", "User")]
            self.assertLessEqual(len(lookup_person), 12, v["name"])
            first = ET.fromstring("<Query>" + v["query"] + "</Query>").find(".//FieldRef")
            self.assertIsNotNone(first, v["name"])
            self.assertTrue(fields[first.get("Name")]["indexed"], v["name"])

    def test_sample_rows_follow_the_schema(self):
        rows = self.read("opportunities.csv")
        fields = {x["internalName"]: x for x in LISTS["Opportunities"]["fields"]}
        self.assertEqual(["Title"] + list(fields), list(rows[0]))
        customers = {r["CustomerId"] for r in self.read("customers.csv")}
        works = {r["WorkId"]: r["CustomerCode"] for r in self.read("work_history.csv")}
        self.assertEqual(len(rows), len({r["OpportunityId"] for r in rows}))
        self.assertTrue(50 <= len(rows) <= 100, "manual verification sample is sized for list-view testing")
        self.assertTrue(all(sum(1 for r in rows if r["Phase"] == phase) >= 7 for phase in self.PHASES))
        self.assertEqual(set(self.PHASES), {r["Phase"] for r in rows}, "every phase is represented")
        self.assertEqual(set(self.OUTCOMES), {r["Outcome"] for r in rows}, "every outcome is represented")
        self.assertEqual(set(self.LOST_REASONS), {r["LostReason"] for r in rows if r["LostReason"]}, "every lost reason is represented")
        self.assertEqual(set(self.YOMI_RANKS), {r["YomiRank"] for r in rows if r["YomiRank"]}, "every yomi rank is represented")
        self.assertEqual(set(self.DESIRED_TIMINGS), {r["DesiredTiming"] for r in rows if r["DesiredTiming"]}, "every desired timing is represented")
        self.assertEqual(set(self.WORK_CATEGORIES), {r["WorkCategory"] for r in rows if r["WorkCategory"]}, "every work category is represented")
        self.assertEqual(set(self.LEAD_SOURCES), {r["LeadSource"] for r in rows if r["LeadSource"]}, "every lead source is represented")
        for r in rows:
            self.assertIn("(架空)", r["Title"])
            self.assertRegex(r["OpportunityId"], r"^OPP-[0-9]{4,}$")
            self.assertIn(r["CustomerId"], customers)
            self.assertEqual(r["CustomerId"], r["CustomerCode"], "CustomerCode must match CustomerId")
            if r["WorkId"]:
                self.assertEqual(r["CustomerId"], works[r["WorkId"]])
            if r["Outcome"] == "失注":
                self.assertIn(r["LostReason"], self.LOST_REASONS)
            else:
                self.assertEqual("", r["LostReason"])
            self.assertLessEqual(len(r["DecisionMaker"]), 255)
            for k, f in fields.items():
                if f["required"]:
                    self.assertTrue(r[k], k)
                if f["type"] == "Choice" and r[k]:
                    self.assertIn(r[k], f["choices"], k)
            if r["Probability"]:
                self.assertTrue(0 <= int(r["Probability"]) <= 100)


class ContractsSampleTests(unittest.TestCase):
    """Contracts: generated fictional records mirror Customer/Opportunity/Property business keys."""

    STATUSES = ["起案中", "契約済", "取消"]
    RECOVERY = ["Pending", "Completed", "RecoveryRequired"]

    @staticmethod
    def read(name):
        with open(SAMPLE / name, encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh))

    def test_schema_and_views(self):
        contract = LISTS["Contracts"]
        fields = {f["internalName"]: f for f in contract["fields"]}
        self.assertEqual(self.STATUSES, fields["ContractStatus"]["choices"])
        self.assertEqual("起案中", fields["ContractStatus"]["default"])
        self.assertEqual(("CustomersV1", "CustomerId"), (fields["CustomerLookup"]["lookupList"], fields["CustomerLookup"]["lookupField"]))
        self.assertEqual(("Opportunities", "OpportunityId"), (fields["OpportunityLookup"]["lookupList"], fields["OpportunityLookup"]["lookupField"]))
        self.assertEqual(("Properties", "PropertyId"), (fields["PropertyLookup"]["lookupList"], fields["PropertyLookup"]["lookupField"]))
        views = {v["name"]: v for v in contract["views"]}
        self.assertEqual({"すべての契約", "契約状態別ボード", "顧客別契約一覧", "月別契約一覧"}, set(views))
        self.assertEqual("board", views["契約状態別ボード"]["viewType"])
        self.assertIn('<GroupBy Collapse="TRUE"><FieldRef Name="ContractStatus"/></GroupBy>', views["契約状態別ボード"]["query"])

    def test_sample_rows_are_referentially_consistent(self):
        rows = self.read("contracts.csv")
        customers = {r["CustomerId"] for r in self.read("customers.csv")}
        properties = {r["PropertyId"]: r for r in self.read("properties.csv")}
        opportunities = {r["OpportunityId"]: r for r in self.read("opportunities.csv")}
        self.assertGreaterEqual(len(rows), 8)
        self.assertEqual(set(self.STATUSES), {r["ContractStatus"] for r in rows})
        self.assertEqual(set(self.RECOVERY), {r["NumberingRecoveryStatus"] for r in rows})
        self.assertEqual(len(rows), len({r["ContractId"] for r in rows}))
        self.assertEqual(len(rows), len({r["ClientRequestId"] for r in rows}))
        for row in rows:
            self.assertIn("(架空)", row["Title"])
            self.assertRegex(row["ContractId"], r"^CON-[0-9]{5,}$")
            self.assertIn(row["CustomerId"], customers)
            self.assertIn(row["OpportunityId"], opportunities)
            self.assertIn(row["PropertyId"], properties)
            self.assertEqual(row["CustomerId"], row["CustomerLookup"])
            self.assertEqual(row["OpportunityId"], row["OpportunityLookup"])
            self.assertEqual(row["PropertyId"], row["PropertyLookup"])
            opportunity = opportunities[row["OpportunityId"]]
            self.assertEqual((row["CustomerId"], row["PropertyId"]), (opportunity["CustomerId"], opportunity["Property"]))
            self.assertEqual(row["CustomerId"], properties[row["PropertyId"]]["CustomerCode"])
            self.assertGreater(int(row["TotalAmountIncTax"]), 0)
            date.fromisoformat(row["ContractDate"])


class AfterServiceSampleTests(unittest.TestCase):
    """Item #63: AfterService (アフター管理) schema, views, and fictional 10-row sample integrity."""

    STATUSES = ["未対応", "調査中", "手配中", "対応中", "完了", "クローズ"]
    INCOMPLETE = {"未対応", "調査中", "手配中", "対応中"}
    CATEGORIES = ["定期点検", "不具合・修繕", "クレーム", "保証請求", "設備トラブル", "その他"]
    PRIORITIES = ["高", "中", "低"]
    WARRANTY_TYPES = ["火災", "10年設備", "20年長期", "シロアリ", "対象外"]
    BILLABLE = ["無償", "有償発展"]
    EXPECTED_FIELDS = [
        ("AfterServiceId", "アフターID", "Text", True, True, True),
        ("CustomerCode", "顧客ID(文字列)", "Text", True, True, False),
        ("PropertyCode", "物件ID(文字列)", "Text", True, True, False),
        ("RelatedWorkCode", "関連工事ID", "Text", False, True, False),
        ("HandoverRequestKey", "初回アフター起票キー", "Text", False, True, True),
        ("Customer", "顧客", "Lookup", False, False, False),
        ("Property", "物件", "Lookup", False, False, False),
        ("Status", "対応状況", "Choice", True, True, False),
        ("Category", "種別", "Choice", True, True, False),
        ("InspectionClass", "点検区分", "Choice", False, True, False),
        ("InspectionCompleted", "点検完了", "Boolean", False, True, False),
        ("Priority", "優先度", "Choice", False, False, False),
        ("AssignedTo", "担当者", "Text", False, False, False),
        ("ReceivedOn", "受付日", "DateTime", True, True, False),
        ("ScheduledOn", "対応予定日", "DateTime", False, True, False),
        ("CompletedOn", "完了日", "DateTime", False, False, False),
        ("WarrantyType", "保証種別", "Choice", False, False, False),
        ("IsBillable", "有償区分", "Choice", True, False, False),
        ("Summary", "対応要約", "Text", True, False, False),
        ("ResolutionNote", "対応結果メモ", "Note", False, False, False),
        ("RelatedWork", "関連工事", "Lookup", False, True, False),
        ("AssignedToPerson", "担当者(M365)", "User", False, True, False),
    ]

    @staticmethod
    def read(name):
        with open(SAMPLE / name, encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh))

    def test_schema_fields_choices_defaults_and_index_budget(self):
        lst = LISTS["AfterService"]
        self.assertEqual("アフター管理", lst["name"])
        self.assertEqual("genericList", lst["template"])
        fields = lst["fields"]
        self.assertEqual(22, len(fields))
        self.assertEqual(
            self.EXPECTED_FIELDS,
            [(f["internalName"], f["displayName"], f["type"], f["required"], f["indexed"], f["unique"]) for f in fields],
        )
        by = {f["internalName"]: f for f in fields}
        self.assertEqual(("CustomersV1", "CustomerId"), (by["Customer"]["lookupList"], by["Customer"]["lookupField"]))
        self.assertEqual(("Properties", "PropertyId"), (by["Property"]["lookupList"], by["Property"]["lookupField"]))
        self.assertEqual(self.STATUSES, by["Status"]["choices"])
        self.assertEqual("未対応", by["Status"]["default"])
        self.assertEqual(self.CATEGORIES, by["Category"]["choices"])
        self.assertNotIn("default", by["Category"])
        self.assertEqual(self.PRIORITIES, by["Priority"]["choices"])
        self.assertEqual("中", by["Priority"]["default"])
        self.assertEqual(self.WARRANTY_TYPES, by["WarrantyType"]["choices"])
        self.assertNotIn("default", by["WarrantyType"])
        self.assertEqual(self.BILLABLE, by["IsBillable"]["choices"])
        self.assertEqual("無償", by["IsBillable"]["default"])
        indexed_count = sum(1 for f in fields if f["indexed"])
        self.assertEqual(13, indexed_count)
        self.assertLessEqual(indexed_count, 20)
        lookup_count = sum(1 for f in fields if f["type"] == "Lookup")
        self.assertEqual(3, lookup_count)
        self.assertLessEqual(lookup_count, 12)

    def test_views_are_threshold_safe_no_neq_binary_caml_and_within_lookup_limit(self):
        views = LISTS["AfterService"]["views"]
        fields = {f["internalName"]: f for f in LISTS["AfterService"]["fields"]}
        self.assertEqual(["定期点検予定", "未完了アフター", "物件別アフター履歴"], [v["name"] for v in views])
        for v in views:
            self.assertNotIn("<Neq", v["query"], v["name"])
            root = ET.fromstring("<Query>" + v["query"] + "</Query>")
            for op in ("And", "Or"):
                for node in root.iter(op):
                    self.assertEqual(2, len(list(node)), f"{v['name']}: <{op}> must be binary")
            lookup_person = [c for c in v["fields"] if fields.get(c, {}).get("type") in ("Lookup", "User")]
            self.assertLessEqual(len(lookup_person), 12, v["name"])
            first = root.find(".//FieldRef")
            self.assertIsNotNone(first, v["name"])
            self.assertTrue(fields[first.get("Name")]["indexed"], v["name"])
        by_name = {v["name"]: v for v in views}
        self.assertIn('<FieldRef Name="Category"/><Value Type="Choice">定期点検</Value>', by_name["定期点検予定"]["query"])
        self.assertIn('<OrderBy><FieldRef Name="ScheduledOn"/></OrderBy>', by_name["定期点検予定"]["query"])
        self.assertIn('<OrderBy><FieldRef Name="ReceivedOn" Ascending="FALSE"/></OrderBy>', by_name["未完了アフター"]["query"])
        self.assertEqual(
            '<GroupBy Collapse="TRUE"><FieldRef Name="PropertyCode"/></GroupBy><OrderBy><FieldRef Name="ReceivedOn" Ascending="FALSE"/></OrderBy>',
            by_name["物件別アフター履歴"]["query"],
        )

    def test_sample_rows_follow_the_schema_and_have_no_orphans(self):
        rows = self.read("after_service.csv")
        fields = {f["internalName"]: f for f in LISTS["AfterService"]["fields"]}
        self.assertEqual(["Title"] + list(fields), list(rows[0]))
        self.assertEqual(gen.HEADERS["after_service"], list(rows[0]))
        self.assertEqual(10, len(rows))
        self.assertEqual([f"AS-{i:04d}" for i in range(1, 11)], [r["AfterServiceId"] for r in rows])
        customers = {r["CustomerId"] for r in self.read("customers.csv")}
        properties = {r["PropertyId"]: r for r in self.read("properties.csv")}
        works = {r["WorkId"]: r for r in self.read("work_history.csv")}
        self.assertEqual(set(self.STATUSES), {r["Status"] for r in rows})
        self.assertEqual(set(self.CATEGORIES), {r["Category"] for r in rows})
        self.assertEqual(set(self.PRIORITIES), {r["Priority"] for r in rows if r["Priority"]})
        self.assertEqual(set(self.WARRANTY_TYPES), {r["WarrantyType"] for r in rows if r["WarrantyType"]})
        self.assertEqual(set(self.BILLABLE), {r["IsBillable"] for r in rows})
        linked_works = set()
        for r in rows:
            self.assertIn("(架空)", r["Title"])
            self.assertRegex(r["AfterServiceId"], r"^AS-[0-9]{4,}$")
            self.assertIn(r["CustomerCode"], customers)
            self.assertTrue("C1001" <= r["CustomerCode"] <= "C1011", r["CustomerCode"])
            if r["Customer"]:
                self.assertEqual(r["CustomerCode"], r["Customer"])
            self.assertIn(r["PropertyCode"], properties)
            self.assertTrue("B0001" <= r["PropertyCode"] <= "B0011", r["PropertyCode"])
            if r["Property"]:
                self.assertEqual(r["PropertyCode"], r["Property"])
            self.assertEqual(r["CustomerCode"], properties[r["PropertyCode"]]["CustomerCode"], r["AfterServiceId"])
            if r["RelatedWorkCode"]:
                self.assertIn(r["RelatedWorkCode"], works, r["AfterServiceId"])
                w = works[r["RelatedWorkCode"]]
                self.assertEqual(r["CustomerCode"], w["CustomerCode"], r["AfterServiceId"])
                self.assertEqual(r["PropertyCode"], w["PropertyCode"], r["AfterServiceId"])
                linked_works.add(r["RelatedWorkCode"])
            if r["IsBillable"] == "有償発展":
                self.assertTrue(r["RelatedWorkCode"], r["AfterServiceId"])
            else:
                self.assertEqual("", r["RelatedWorkCode"], r["AfterServiceId"])
            rec = date.fromisoformat(r["ReceivedOn"])
            if r["ScheduledOn"]:
                date.fromisoformat(r["ScheduledOn"])
            if r["Status"] in self.INCOMPLETE:
                self.assertEqual("", r["CompletedOn"], r["AfterServiceId"])
            else:
                comp = date.fromisoformat(r["CompletedOn"])
                self.assertLessEqual(rec, comp, r["AfterServiceId"])
            for k, f in fields.items():
                if f["required"]:
                    self.assertTrue(r[k], (r["AfterServiceId"], k))
                if f["type"] == "Choice" and r[k]:
                    self.assertIn(r[k], f["choices"], (r["AfterServiceId"], k))
        self.assertIn("W00007", linked_works)
        pii = re.compile(r"\d{2,4}-\d{2,4}-\d{3,4}|\d{10,}|@|丁目|番地|〒")
        self.assertIsNone(pii.search(" ".join(" ".join(r.values()) for r in rows)))


class PaymentsSampleTests(unittest.TestCase):
    """Payments (入金管理): schema, views and the fictional sample's integrity with work_history.csv."""

    TYPES = ["契約金", "中間金", "最終金", "追加工事費", "小口", "その他"]
    STATUSES = ["請求前", "請求中", "入金済", "一部入金", "未入金", "取消"]
    METHODS = ["銀行振込", "現金", "手形", "その他"]

    @staticmethod
    def read(name):
        with open(SAMPLE / name, encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh))

    def test_schema(self):
        lst = LISTS["Payments"]
        self.assertEqual(("入金管理", "genericList"), (lst["name"], lst["template"]))
        by = {f["internalName"]: f for f in lst["fields"]}
        self.assertEqual(["PaymentId", "WorkId", "CustomerId", "WorkCode", "CustomerCode", "Opportunity", "OpportunityCode",
                          "PaymentType", "PaymentStatus", "InvoiceDate", "DueDate", "ReceivedDate", "Amount", "Source",
                          "ReceivedAmount", "PaymentMethod", "BankAccount", "Memo", "RunId", "GenerationId"], list(by))
        self.assertTrue(by["PaymentId"]["required"] and by["PaymentId"]["indexed"] and by["PaymentId"]["unique"])
        self.assertEqual(("WorkHistory", "WorkId", True), (by["WorkId"]["lookupList"], by["WorkId"]["lookupField"], by["WorkId"]["required"]))
        self.assertEqual(("CustomersV1", "CustomerId", True), (by["CustomerId"]["lookupList"], by["CustomerId"]["lookupField"], by["CustomerId"]["required"]))
        self.assertEqual(self.TYPES, by["PaymentType"]["choices"])
        self.assertEqual(self.STATUSES, by["PaymentStatus"]["choices"])
        self.assertEqual("請求前", by["PaymentStatus"]["default"])
        self.assertEqual(self.METHODS, by["PaymentMethod"]["choices"])
        self.assertEqual({"Amount": "Currency", "ReceivedAmount": "Currency", "Memo": "Note", "InvoiceDate": "DateTime",
                          "DueDate": "DateTime", "ReceivedDate": "DateTime"},
                         {k: by[k]["type"] for k in ("Amount", "ReceivedAmount", "Memo", "InvoiceDate", "DueDate", "ReceivedDate")})
        self.assertEqual({"PaymentId", "WorkId", "CustomerId", "PaymentType", "PaymentStatus"}, {k for k, f in by.items() if f["required"]})
        self.assertEqual(("Opportunities", "OpportunityId", False),
                         (by["Opportunity"]["lookupList"], by["Opportunity"]["lookupField"], by["Opportunity"]["required"]))
        self.assertFalse(by["Amount"]["required"])
        self.assertEqual(["Opportunity自動", "手動", "過去取込"], by["Source"]["choices"])
        self.assertLessEqual(sum(1 for f in by.values() if f["indexed"]), 20)
        self.assertLessEqual(sum(1 for f in by.values() if f["type"] in ("Lookup", "User")), 12)

    def test_views_are_threshold_safe(self):
        views = LISTS["Payments"]["views"]
        fields = {f["internalName"]: f for f in LISTS["Payments"]["fields"]}
        self.assertEqual(["入金一覧", "入金状態別ボード", "期日順", "要補完Payments"], [v["name"] for v in views])
        self.assertEqual(["PaymentId", "Title", "WorkCode", "CustomerCode", "PaymentType", "PaymentStatus", "Amount", "DueDate"], views[0]["fields"])
        for v in views:
            self.assertNotIn("<Neq", v["query"], v["name"])
            root = ET.fromstring("<Query>" + v["query"] + "</Query>")
            for op in ("And", "Or"):
                for node in root.iter(op):
                    self.assertEqual(2, len(list(node)), f"{v['name']}: <{op}> must be binary")
            first = root.find(".//FieldRef")
            self.assertTrue(fields[first.get("Name")]["indexed"], v["name"])
            self.assertLessEqual(sum(1 for c in v["fields"] if fields.get(c, {}).get("type") in ("Lookup", "User")), 12)
        self.assertIn('<GroupBy Collapse="TRUE"><FieldRef Name="PaymentStatus"/></GroupBy>', views[1]["query"])
        due = views[2]["query"]
        for s in ("請求中", "未入金", "一部入金"):
            self.assertIn(">%s<" % s, due)
        self.assertNotIn(">入金済<", due)
        incomplete = views[3]["query"]
        self.assertIn("Amount", incomplete)
        self.assertIn("DueDate", incomplete)
        self.assertIn("GenerationId", fields)
        self.assertIn('<OrderBy><FieldRef Name="DueDate" Ascending="TRUE"/></OrderBy>', due)

    def test_sample_follows_schema_and_work_history(self):
        rows = self.read("payments.csv")
        fields = {f["internalName"]: f for f in LISTS["Payments"]["fields"]}
        self.assertEqual(["Title"] + list(fields), list(rows[0]))
        self.assertEqual(gen.HEADERS["payments"], list(rows[0]))
        self.assertTrue(30 <= len(rows) <= 40)
        self.assertEqual([f"PAY-{i:04d}" for i in range(1, len(rows) + 1)], [r["PaymentId"] for r in rows])
        works = {r["WorkId"]: r for r in self.read("work_history.csv")}
        customers = {r["CustomerId"] for r in self.read("customers.csv")}
        self.assertEqual(set(self.STATUSES), {r["PaymentStatus"] for r in rows})
        self.assertTrue({"契約金", "中間金", "最終金", "小口"} <= {r["PaymentType"] for r in rows})
        for r in rows:
            pid = r["PaymentId"]
            self.assertIn("(架空)", r["Title"], pid)
            self.assertIn(r["WorkId"], works, pid)
            self.assertEqual(r["WorkId"], r["WorkCode"], pid)                            # Lookup <-> redundant text
            self.assertEqual(r["CustomerId"], r["CustomerCode"], pid)
            self.assertEqual(works[r["WorkId"]]["CustomerCode"], r["CustomerId"], pid)   # same customer as the work
            self.assertIn(r["CustomerId"], customers, pid)
            self.assertIn(r["PaymentType"], self.TYPES, pid)
            self.assertIn(r["PaymentMethod"], self.METHODS + [""], pid)
            if works[r["WorkId"]]["WorkClass"] == "小口":
                self.assertEqual("小口", r["PaymentType"], pid)
            amount = int(r["Amount"])
            self.assertGreater(amount, 0, pid)
            received = int(r["ReceivedAmount"]) if r["ReceivedAmount"] else 0
            for col in ("InvoiceDate", "DueDate", "ReceivedDate"):
                if r[col]:
                    date.fromisoformat(r[col])
            st = r["PaymentStatus"]
            if st == "入金済":
                self.assertEqual((amount, True), (received, bool(r["ReceivedDate"])), pid)
            elif st == "一部入金":
                self.assertTrue(0 < received < amount and r["ReceivedDate"], pid)
            elif st in ("請求中", "未入金"):
                self.assertTrue(received == 0 and r["InvoiceDate"] and not r["ReceivedDate"], pid)
            elif st == "請求前":
                self.assertTrue(received == 0 and not r["InvoiceDate"] and not r["ReceivedDate"], pid)
            else:  # 取消
                self.assertTrue(received == 0 and not r["ReceivedDate"], pid)
            if r["InvoiceDate"] and r["DueDate"]:
                self.assertLessEqual(r["InvoiceDate"], r["DueDate"], pid)
            if r["ReceivedDate"]:
                self.assertGreaterEqual(r["ReceivedDate"], r["InvoiceDate"], pid)

    def test_one_active_contract_final_or_petty_payment_per_work(self):
        """Duplicate-entry guard (design 3.3-1): non-cancelled 契約金/最終金/小口 appear at most once per work."""
        seen = set()
        for r in self.read("payments.csv"):
            if r["PaymentStatus"] != "取消" and r["PaymentType"] in ("契約金", "最終金", "小口"):
                key = (r["WorkId"], r["PaymentType"])
                self.assertNotIn(key, seen, r["PaymentId"])
                seen.add(key)

    def test_fixed_amount_works_are_fully_covered_by_their_instalments(self):
        """Duplicate-entry guard: where WorkHistory.Amount is fixed, the non-cancelled Payments.Amount adds up to it."""
        works = {r["WorkId"]: r for r in self.read("work_history.csv")}
        rows = self.read("payments.csv")
        total, count = {}, {}
        for r in rows:
            count[r["WorkId"]] = count.get(r["WorkId"], 0) + 1
            if r["PaymentStatus"] != "取消":
                total[r["WorkId"]] = total.get(r["WorkId"], 0) + int(r["Amount"])
        self.assertTrue([w for w, n in count.items() if n >= 3], "sample includes a work with 契約金/中間金/最終金")
        checked = 0
        for wid, w in works.items():
            if w["Amount"] and wid in total:
                self.assertEqual(int(w["Amount"]), total[wid], wid)
                checked += 1
        self.assertGreaterEqual(checked, 15)


class InternalStaffMasterSchemaTests(unittest.TestCase):
    """InternalStaffMaster (社内担当者マスタ): MultiChoice Roles including コンシェルジュ担当."""

    EXPECTED_ROLES = [
        "物件所有者",
        "営業担当",
        "プランナー担当",
        "デザイナー担当",
        "ディレクター担当",
        "コンシェルジュ担当",
    ]

    def test_schema_and_roles_choices(self):
        lst = LISTS["InternalStaffMaster"]
        self.assertEqual("社内担当者マスタ", lst["name"])
        self.assertEqual("genericList", lst["template"])
        fields = {f["internalName"]: f for f in lst["fields"]}
        self.assertEqual(["Roles", "IsActive", "SortOrder", "Notes"], list(fields))
        roles = fields["Roles"]
        self.assertEqual("役割", roles["displayName"])
        self.assertEqual("MultiChoice", roles["type"])
        self.assertTrue(roles["required"])
        self.assertFalse(roles["indexed"])
        self.assertFalse(roles["unique"])
        self.assertEqual(self.EXPECTED_ROLES, roles["choices"])
        self.assertNotIn("default", roles)
        self.assertEqual(("Boolean", False), (fields["IsActive"]["type"], fields["IsActive"]["required"]))
        self.assertEqual(("Number", False), (fields["SortOrder"]["type"], fields["SortOrder"]["required"]))
        self.assertEqual(("Note", False), (fields["Notes"]["type"], fields["Notes"]["required"]))
        self.assertEqual(1, len(lst["views"]))
        self.assertEqual(["Title", "Roles", "IsActive", "SortOrder", "Notes"], lst["views"][0]["fields"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
