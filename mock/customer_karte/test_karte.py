#!/usr/bin/env python3
"""Headless test for mock/customer_karte/index.html (stdlib only).

Browser: env CRM_TEST_BROWSER, else common Edge/Chrome paths. Skips (exit 0, clearly
marked SKIP) if no browser is found; data/static checks still run.
Run: python mock/customer_karte/test_karte.py
"""
import json, os, re, shutil, subprocess, sys, tempfile, unittest
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
HTML = HERE / "index.html"
SRC = HTML.read_text(encoding="utf-8")


def load_data():
    m = re.search(r'<script id="karte-data" type="application/json">(.*?)</script>', SRC, re.S)
    return json.loads(m.group(1))


def find_browser():
    env = os.environ.get("CRM_TEST_BROWSER")
    if env and Path(env).exists():
        return env
    cands = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for c in cands:
        if Path(c).exists():
            return c
    for n in ("msedge", "google-chrome", "chromium", "chrome"):
        p = shutil.which(n)
        if p:
            return p
    return None


def expected(D, cid):
    """Independent re-computation of the derived counts (follows relations by id)."""
    asof = D["asof"]
    kids = {k["id"] for k in D["contracts"] if k["cid"] == cid}
    projects = [p for p in D["projects"] if p["kid"] in kids]
    pids = {p["id"] for p in projects}
    smalls = [s for s in D["smallworks"] if s["cid"] == cid]
    sids = {s["id"] for s in smalls}
    afters = [a for a in D["afters"] if a["cid"] == cid]
    afids = {a["id"] for a in afters}
    assigns = [a for a in D["assigns"] if a["pid"] in pids or a["sid"] in sids or a["afid"] in afids]
    insps = [i for i in D["inspections"] if i["pid"] in pids]
    deals = [x for x in D["deals"] if x["cid"] == cid]
    rel = {cid} | {x["id"] for x in deals} | pids | {i["id"] for i in insps} | afids | sids
    todos = [t for t in D["todos"] if t["rid"] in rel]
    pend = [i for i in insps if i["state"] != "実施済"]
    opent = [t for t in todos if t["state"] != "完了"]
    return {
        "properties": len([b for b in D["properties"] if b["cid"] == cid]),
        "projects": len(projects),
        "projects_active": len([p for p in projects if p["state"] == "施工中"]),
        "smallworks": len(smalls),
        "subs": len({a["vid"] for a in assigns}),
        "afters_open": len([a for a in afters if a["state"] != "完了"]),
        "insp_pending": len(pend),
        "insp_overdue": len([i for i in pend if i["plan"] < asof]),
        "todos_open": len(opent),
        "todos_overdue": len([t for t in opent if t["due"] < asof]),
        "contract_total": sum(k["base"] + k["chg"] for k in D["contracts"] if k["cid"] == cid),
        "revenue_total": sum(p["rev"] for p in projects if p["state"] == "完成引渡済"),
    }


class DomParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.counts, self.sections, self.errors = {}, {}, []
        self.heading = None
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "data-count" in a:
            self.counts[a["data-count"]] = int(a["data-value"])
        if tag == "section" and "data-section" in a:
            self.sections[a["data-section"]] = a.get("data-label")


def render(browser, cid):
    prof = tempfile.mkdtemp(prefix="karte_prof_")
    try:
        url = HTML.as_uri() + "#" + cid
        cmd = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
               "--user-data-dir=" + prof, "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE localhost",
               "--virtual-time-budget=4000", "--dump-dom", url]
        r = subprocess.run(cmd, capture_output=True, timeout=90)
        out = r.stdout.decode("utf-8", "replace")
        if "<html" not in out:
            raise RuntimeError("no DOM output: " + r.stderr.decode("utf-8", "replace")[:300])
        return out
    finally:
        shutil.rmtree(prof, ignore_errors=True)


EXPECTED_LABELS = {"header": "impl", "properties": "none", "deals": "impl", "contracts": "impl",
                   "projects": "impl", "smallworks": "none", "afters": "none", "inspections": "none",
                   "todos": "impl", "timeline": "mock"}


class DataIntegrity(unittest.TestCase):
    D = load_data()

    def ids(self, key):
        return [x["id"] for x in self.D[key]]

    def test_unique_ids(self):
        for k in ("customers", "properties", "deals", "contracts", "projects", "smallworks", "subs", "assigns", "afters", "inspections", "todos"):
            ids = self.ids(k)
            self.assertEqual(len(ids), len(set(ids)), k)

    def test_relations(self):
        D = self.D
        cust = set(self.ids("customers")); prop = {b["id"]: b for b in D["properties"]}
        deal = {x["id"]: x for x in D["deals"]}; con = {k["id"]: k for k in D["contracts"]}
        proj = {p["id"]: p for p in D["projects"]}; small = {s["id"]: s for s in D["smallworks"]}
        sub = set(self.ids("subs")); aft = {a["id"]: a for a in D["afters"]}
        for b in D["properties"]: self.assertIn(b["cid"], cust, b["id"])
        for x in D["deals"]: self.assertIn(x["cid"], cust, x["id"])
        for k in D["contracts"]:
            self.assertIn(k["did"], deal, k["id"])
            self.assertEqual(deal[k["did"]]["cid"], k["cid"], k["id"] + " customer matches deal")
            self.assertEqual(deal[k["did"]]["phase"], "受注", k["id"] + " only won deals have contracts")
        for p in D["projects"]:
            self.assertIn(p["kid"], con, p["id"])
            self.assertIn(p["bid"], prop, p["id"] + " belongs to a building")
            self.assertEqual(prop[p["bid"]]["cid"], con[p["kid"]]["cid"], p["id"] + " building owner == contract customer")
        for s in D["smallworks"]:
            self.assertIn(s["cid"], cust); self.assertIn(s["bid"], prop)
            self.assertEqual(prop[s["bid"]]["cid"], s["cid"], s["id"])
        for a in D["assigns"]:
            self.assertIn(a["vid"], sub)
            targets = [t for t in (a["pid"], a["sid"], a["afid"]) if t]
            self.assertEqual(len(targets), 1, a["id"] + " exactly one target (#15 exclusive rule)")
            if a["pid"]: self.assertIn(a["pid"], proj)
            if a["sid"]: self.assertIn(a["sid"], small)
            if a["afid"]: self.assertIn(a["afid"], aft)
        for a in D["afters"]:
            self.assertIn(a["cid"], cust)
            self.assertEqual(bool(a["pid"]) + bool(a["sid"]), 1, a["id"] + " project xor smallwork")
            if a["pid"]:
                self.assertIn(a["pid"], proj); self.assertEqual(con[proj[a["pid"]]["kid"]]["cid"], a["cid"])
            else:
                self.assertIn(a["sid"], small); self.assertEqual(small[a["sid"]]["cid"], a["cid"])
        for i in D["inspections"]: self.assertIn(i["pid"], proj)
        allids = set(cust) | set(deal) | set(proj) | {i["id"] for i in D["inspections"]} | set(aft) | set(small)
        for t in D["todos"]: self.assertIn(t["rid"], allids, t["id"])

    def test_status_consistency(self):
        # #15 §6 definitions: OB has a delivered project; 小口のみ has smallwork and no contract/project.
        D = self.D
        for c in D["customers"]:
            e = expected(D, c["id"]); has_c = any(k["cid"] == c["id"] for k in D["contracts"])
            delivered = any(p["state"] == "完成引渡済" for p in D["projects"]
                            if p["kid"] in {k["id"] for k in D["contracts"] if k["cid"] == c["id"]})
            if c["status"] == "OB": self.assertTrue(delivered, c["id"])
            if c["status"] == "小口のみ":
                self.assertFalse(has_c, c["id"]); self.assertGreater(e["smallworks"], 0, c["id"])
            if c["status"] == "見込み": self.assertFalse(has_c, c["id"])

    def test_revenue_matches_spec(self):
        # data/projects.csv expected totals in SPEC.md: P001 8.8M, P002 23M, P003 40M for delivered
        rev = {p["id"]: p["rev"] for p in self.D["projects"]}
        self.assertEqual((rev["P001"], rev["P002"], rev["P003"], rev["P004"]), (8800000, 23000000, 40000000, 0))


class StaticNoNetwork(unittest.TestCase):
    def test_no_external_refs(self):
        self.assertNotRegex(SRC, r"https?://|//cdn|@import|<link[^>]+href|<script[^>]+src|fetch\(|XMLHttpRequest|WebSocket|sendBeacon")

    def test_no_local_paths(self):
        self.assertNotRegex(SRC, r"[A-Za-z]:\\|/Users/|file://")


@unittest.skipUnless(find_browser(), "SKIP: no Edge/Chrome found (set CRM_TEST_BROWSER)")
class BrowserDerived(unittest.TestCase):
    D = load_data()
    browser = find_browser()

    def test_counts_and_labels_for_every_customer(self):
        for c in self.D["customers"]:
            with self.subTest(customer=c["id"]):
                dom = render(self.browser, c["id"])
                p = DomParser(); p.feed(dom)
                exp = expected(self.D, c["id"])
                for k, v in exp.items():
                    self.assertEqual(p.counts.get(k), v, f"{c['id']} {k}")
                self.assertEqual(p.sections, EXPECTED_LABELS)
                self.assertIn(c["name"], dom)
                self.assertNotIn("Uncaught", dom)
                self.assertGreater(p.counts["timeline"], 0)

    def test_network_blocked_still_renders(self):
        dom = render(self.browser, "C002")
        self.assertIn("ローカルモック", dom)


if __name__ == "__main__":
    b = find_browser()
    print("browser:", b or "NONE (browser tests will SKIP)")
    unittest.main(verbosity=2)
