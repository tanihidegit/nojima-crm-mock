"""Validation of provisioning/schema/lists.json and the synthetic seed (stdlib only).

Run: python -I tools/seed/test_seed.py
(-I does not put the script dir on sys.path, so gen_seed is loaded by path.)
"""
import csv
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

spec = importlib.util.spec_from_file_location("gen_seed", Path(__file__).resolve().parent / "gen_seed.py")
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)

TYPES = {"Text", "Note", "Choice", "DateTime", "Number", "Currency", "Lookup", "Boolean", "User"}
FIELD_KEYS = {"internalName", "displayName", "type", "required", "indexed", "unique", "choices", "lookupList", "lookupField"}
VIEW_KEYS = {"name", "query", "fields", "rowLimit"}
LIST_KEYS = {"name", "internalName", "template", "fields", "views"}
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,31}$")
SCHEMA_DOC = json.loads(SCHEMA.read_text(encoding="utf-8"))
LISTS = {l["internalName"]: l for l in SCHEMA_DOC["lists"]}


class SchemaTests(unittest.TestCase):
    def test_top_level(self):
        self.assertEqual(set(SCHEMA_DOC), {"schemaVersion", "lists"})
        self.assertEqual(SCHEMA_DOC["schemaVersion"], 1)
        self.assertEqual({l["name"] for l in SCHEMA_DOC["lists"]}, {"顧客V1(検証用)", "物件", "工事履歴"})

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
                self.assertEqual(set(f), FIELD_KEYS, f["internalName"])
                self.assertRegex(f["internalName"], NAME_RE)
                self.assertTrue(f["internalName"].isascii() and len(f["internalName"]) <= 32)
                self.assertIn(f["type"], TYPES)
                for k in ("required", "indexed", "unique"):
                    self.assertIsInstance(f[k], bool)
                if f["unique"]:
                    self.assertTrue(f["indexed"], "unique requires index")
                if f["type"] == "Choice":
                    self.assertTrue(f["choices"] and len(set(f["choices"])) == len(f["choices"]))
                else:
                    self.assertEqual(f["choices"], [])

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

    def test_lookups_resolve(self):
        for l in SCHEMA_DOC["lists"]:
            for f in l["fields"]:
                if f["type"] == "Lookup":
                    self.assertIn(f["lookupList"], LISTS, f["internalName"])
                    tgt = {x["internalName"] for x in LISTS[f["lookupList"]]["fields"]}
                    self.assertIn(f["lookupField"], tgt)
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
                self.assertEqual(set(v), VIEW_KEYS)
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


def by(rows, key):
    return {r[key]: r for r in rows}


class SeedTests(unittest.TestCase):
    def test_determinism(self):
        self.assertEqual(DATA, gen.generate())
        self.assertNotEqual(DATA, gen.generate(seed=1))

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
            self.assertIn(p["City"], gen.CITIES)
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
            s, e = date.fromisoformat(w["StartDate"]), date.fromisoformat(w["CompletedOn"])
            self.assertLessEqual(s, e)
            self.assertLessEqual(e, gen.TODAY)
            self.assertGreater(int(w["Amount"]), 0)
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
            self.assertLessEqual(len(d[k]), 20, k + " sample rows")
            self.assertGreater(len(d[k]), 0)
        self._check_integrity(d, False)
        self._check_status_rules(d["customers"], d["work_history"])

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
