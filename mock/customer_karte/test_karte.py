#!/usr/bin/env python3
"""Headless test for mock/customer_karte/index.html (stdlib only).

Browser: env CRM_TEST_BROWSER, else common Edge/Chrome paths. Skips (exit 0, clearly
marked SKIP) if no browser is found; data/static checks still run.
Run: python mock/customer_karte/test_karte.py
"""
import json, os, re, shutil, subprocess, sys, tempfile, unittest, urllib.parse
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
HTML = Path(os.environ.get("CRM_KARTE_HTML", HERE / "index.html")).resolve()
SRC = HTML.read_text(encoding="utf-8")


def load_data():
    m = re.search(r'<script id="karte-data" type="application/json">(.*?)</script>', SRC, re.S)
    return json.loads(m.group(1))


def find_browser():
    if os.environ.get("CRM_SKIP_BROWSER_TESTS") == "1":
        return None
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
    deals = [x for x in D.get("opportunities", D.get("deals", [])) if x.get("cid", x.get("CustomerCode")) == cid]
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


def render(browser, cid_or_hash, query=""):
    prof = tempfile.mkdtemp(prefix="karte_prof_")
    try:
        url = HTML.as_uri() + query + "#" + cid_or_hash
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


def render_with_data(browser, data_dict, cid_or_hash):
    prof = tempfile.mkdtemp(prefix="karte_prof_")
    tmp_html = Path(prof) / "index_1000.html"
    try:
        data_json = json.dumps(data_dict, ensure_ascii=False)
        # 差し替え用：<script id="karte-data">の中身を置換
        custom_src = re.sub(
            r'<script id="karte-data" type="application/json">.*?</script>',
            r'<script id="karte-data" type="application/json">' + data_json.replace('\\', '\\\\') + r'</script>',
            SRC,
            flags=re.S
        )
        tmp_html.write_text(custom_src, encoding="utf-8")
        url = tmp_html.as_uri() + "#" + cid_or_hash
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


EXPECTED_LABELS = {"header": "impl", "properties": "none", "deals": "mock", "contracts": "impl", "payments": "mock",
                   "projects": "impl", "smallworks": "none", "afters": "mock", "inspections": "none",
                   "todos": "impl", "timeline": "mock"}


class DataIntegrity(unittest.TestCase):
    D = load_data()

    def ids(self, key):
        return [x["id"] for x in self.D[key]]

    def test_unique_ids(self):
        for k in ("customers", "properties", "opportunities", "payments", "contracts", "projects", "smallworks", "subs", "assigns", "afters", "inspections", "todos"):
            ids = self.ids(k)
            self.assertEqual(len(ids), len(set(ids)), k)

    def test_payment_ids_and_opportunity_work_schema(self):
        self.assertTrue(all(re.fullmatch(r"OPP-\d{4}", x["id"]) for x in self.D["opportunities"]))
        self.assertTrue(all(re.fullmatch(r"PAY-\d{4}", x["id"]) for x in self.D["payments"]))
        for opportunity in self.D["opportunities"]:
            if opportunity["WorkId"]:
                self.assertEqual(opportunity["WorkId"], opportunity["WorkCode"])

    def test_relations(self):
        D = self.D
        cust = set(self.ids("customers")); prop = {b["id"]: b for b in D["properties"]}
        deal = {x["id"]: x for x in D["opportunities"]}; con = {k["id"]: k for k in D["contracts"]}
        proj = {p["id"]: p for p in D["projects"]}; small = {s["id"]: s for s in D["smallworks"]}
        sub = set(self.ids("subs")); aft = {a["id"]: a for a in D["afters"]}
        for b in D["properties"]: self.assertIn(b["cid"], cust, b["id"])
        for x in D["opportunities"]: self.assertIn(x["cid"], cust, x["id"])
        for k in D["contracts"]:
            self.assertIn(k["did"], deal, k["id"])
            self.assertEqual(deal[k["did"]]["cid"], k["cid"], k["id"] + " customer matches deal")
            self.assertEqual(deal[k["did"]]["outcome"], "成約", k["id"] + " only won opportunities have contracts")
        work = {p["id"]: p for p in D["projects"]}
        for payment in D["payments"]:
            self.assertIn(payment["WorkId"], work, payment["id"] + " requires an existing work")
            self.assertEqual(payment["WorkId"], payment["WorkCode"], payment["id"])
            self.assertEqual(payment["cid"], con[work[payment["WorkId"]]["kid"]]["cid"], payment["id"])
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

    def test_design_role_omits_entire_payments_section(self):
        dom = render(self.browser, "C001", "?role=design")
        visible_dom = re.sub(r'<script id="karte-data" type="application/json">.*?</script>', "", dom, flags=re.S)
        self.assertNotIn('data-section="payments"', visible_dom)
        self.assertNotIn("PAY-0001", visible_dom)
        self.assertNotIn("4,400,000", visible_dom)

    def test_role_selector_and_empty_lifecycle_safe_fallbacks(self):
        dom = render(self.browser, "C006")
        self.assertIn('id="karte-role"', dom)
        self.assertIn("この顧客に紐づく商談はありません（0件）", dom)
        self.assertIn("入金データはありません（0件）", dom)

    def test_opportunity_sort_progress_then_close_date_descending(self):
        dom = render(self.browser, "C002")
        visible_dom = re.sub(r'<script id="karte-data" type="application/json">.*?</script>', "", dom, flags=re.S)
        later_close = visible_dom.index("OPP-0007")
        earlier_close = visible_dom.index("OPP-0002")
        self.assertLess(later_close, earlier_close)

    def test_progress_opportunity_precedes_newer_won_opportunity(self):
        import copy
        data = copy.deepcopy(self.D)
        data["opportunities"] = [
            {"id": "OPP-9001", "name": "進行中の商談", "cid": "C004", "phase": "5.プラン提示", "outcome": "進行中", "ExpectedCloseOn": "2026-01-01", "WorkCategory": "リフォーム工事(100万円以上)"},
            {"id": "OPP-9002", "name": "成約済み商談", "cid": "C004", "phase": "7.契約", "outcome": "成約", "ExpectedCloseOn": "2027-01-01", "WorkCategory": "リフォーム工事(100万円以上)"},
        ]
        dom = render_with_data(self.browser, data, "C004")
        visible_dom = re.sub(r'<script id="karte-data" type="application/json">.*?</script>', "", dom, flags=re.S)
        self.assertLess(visible_dom.index("OPP-9001"), visible_dom.index("OPP-9002"))

    def test_timeline_uses_normalized_opportunity_close_date(self):
        dom = render(self.browser, "C004")
        visible_dom = re.sub(r'<script id="karte-data" type="application/json">.*?</script>', "", dom, flags=re.S)
        timeline = re.search(r'<section[^>]*id="sec-timeline"[^>]*>(.*?)</section>', visible_dom, re.S)
        self.assertTrue(timeline, "timeline section found")
        self.assertRegex(timeline.group(1), r'data-future="1"><span class="d">2026-12-20</span><span class="k">商談</span>[^<]*受注予定日: 西村邸 リフォーム')

    def test_afters_are_sorted_by_received_date_descending(self):
        import copy
        data = copy.deepcopy(self.D)
        data["afters"] = [
            {"id": "AF901", "cid": "C001", "pid": "P001", "sid": "", "recv": "2026-12-01", "what": "新しい受付", "state": "受付", "cost": "要判定", "propertyCode": "B001"},
            {"id": "AF902", "cid": "C001", "pid": "P001", "sid": "", "recv": "2026-10-01", "what": "古い受付", "state": "完了", "cost": "保証内", "propertyCode": "B001"},
            next(a for a in data["afters"] if a["id"] == "AF001"),
        ]
        dom = render_with_data(self.browser, data, "C001")
        visible_dom = re.sub(r'<script id="karte-data" type="application/json">.*?</script>', "", dom, flags=re.S)
        section = re.search(r'<section[^>]*id="sec-afters"[^>]*>(.*?)</section>', visible_dom, re.S)
        self.assertTrue(section, "afters section found")
        rows = section.group(1)
        self.assertLess(rows.index("AF901"), rows.index("AF001"))
        self.assertLess(rows.index("AF001"), rows.index("AF902"))

    def test_lifecycle_values_are_not_promoted_to_dom_elements(self):
        import copy
        data = copy.deepcopy(self.D)
        hostile = "<img src=x onerror=alert(1)>"
        data["opportunities"] = [{"id": "OPP-9901", "name": hostile, "cid": "C001", "phase": "5.プラン提示", "outcome": "進行中", "ExpectedCloseOn": "2026-12-01", "WorkCategory": "リフォーム工事(100万円以上)"}]
        payment = next(p for p in data["payments"] if p["cid"] == "C001")
        payment["title"] = hostile
        after = next(a for a in data["afters"] if a["cid"] == "C001")
        after["what"] = hostile
        dom = render_with_data(self.browser, data, "C001")
        visible_dom = re.sub(r'<script id="karte-data" type="application/json">.*?</script>', "", dom, flags=re.S)
        self.assertNotRegex(visible_dom, r"<img(?:\s|>)")
        self.assertGreaterEqual(visible_dom.count("&lt;img"), 3)

    def test_search_partial_match(self):
        # 顧客名での部分一致
        dom = render(self.browser, "search=" + urllib.parse.quote("みどり"))
        m = re.search(r'<div id="custlist"[^>]*>(.*?)</div>\s*<hr>', dom, re.S)
        self.assertTrue(m, "custlist div found")
        cl = m.group(1)
        self.assertIn("みどり不動産", cl)
        self.assertNotIn("青山 恒一", cl)
        self.assertIn("1件 / 全7件", dom)

        # 所在地での部分一致
        dom_kawagoe = render(self.browser, "search=" + urllib.parse.quote("川越"))
        cl_kawagoe = re.search(r'<div id="custlist"[^>]*>(.*?)</div>\s*<hr>', dom_kawagoe, re.S).group(1)
        self.assertIn("みどり不動産", cl_kawagoe)
        self.assertIn("田村 絵里", cl_kawagoe)
        self.assertNotIn("青山 恒一", cl_kawagoe)
        self.assertIn("2件 / 全7件", dom_kawagoe)

    def test_search_zenkaku_hankaku_and_case(self):
        # 全角英数（Ｃ００１）
        dom1 = render(self.browser, "search=" + urllib.parse.quote("Ｃ００１"))
        cl1 = re.search(r'<div id="custlist"[^>]*>(.*?)</div>\s*<hr>', dom1, re.S).group(1)
        self.assertIn("青山 恒一", cl1)
        self.assertNotIn("みどり不動産", cl1)

        # 小文字（c001）
        dom2 = render(self.browser, "search=" + urllib.parse.quote("c001"))
        cl2 = re.search(r'<div id="custlist"[^>]*>(.*?)</div>\s*<hr>', dom2, re.S).group(1)
        self.assertIn("青山 恒一", cl2)

        # 全角スペース混在（"青山　恒一"）
        dom3 = render(self.browser, "search=" + urllib.parse.quote("青山　恒一"))
        cl3 = re.search(r'<div id="custlist"[^>]*>(.*?)</div>\s*<hr>', dom3, re.S).group(1)
        self.assertIn("青山 恒一", cl3)

    def test_search_zero_results(self):
        # 存在しないキーワードでの検索
        dom = render(self.browser, "search=" + urllib.parse.quote("存在しない架空テスト顧客999"))
        self.assertIn("search-empty", dom)
        self.assertIn("一致する顧客はいません（0件）", dom)
        self.assertIn("0件 / 全7件", dom)

    def test_project_history_sort_order(self):
        # C002は複数工事（P002: 2026-03-20, P005: 2026-10-01）
        # 着工日の降順（新しい工事が先頭）になっているか検証
        dom = render(self.browser, "C002")
        m_sec = re.search(r'<section[^>]*id="sec-projects"[^>]*>(.*?)</section>', dom, re.S)
        self.assertTrue(m_sec, "projects section found")
        sec_html = m_sec.group(1)
        idx_p005 = sec_html.find("みどりビルB棟 屋上防水")
        idx_p002 = sec_html.find("みどりビル 外壁改修")
        self.assertNotEqual(idx_p005, -1, "P005 found")
        self.assertNotEqual(idx_p002, -1, "P002 found")
        self.assertLess(idx_p005, idx_p002, "Newer project (P005, 2026-10) should precede older project (P002, 2026-03)")

    def test_project_history_empty_state(self):
        # C006: 工事0件だが小口工事の業者履歴あり
        dom_c006 = render(self.browser, "C006")
        sec_c006 = re.search(r'<section[^>]*id="sec-projects"[^>]*>(.*?)</section>', dom_c006, re.S).group(1)
        self.assertIn("該当なし（0件）", sec_c006)
        self.assertIn("小口 S002", sec_c006)

        # C007: 工事0件かつ業者履歴0件
        dom_c007 = render(self.browser, "C007")
        sec_c007 = re.search(r'<section[^>]*id="sec-projects"[^>]*>(.*?)</section>', dom_c007, re.S).group(1)
        self.assertEqual(sec_c007.count("該当なし（0件）"), 2)

    def test_zero_amount_kpi_display(self):
        # 売上計上0円の場合に「—」ではなく「¥0」と表示されているか
        dom = render(self.browser, "C007")
        self.assertIn("data-count=\"revenue_total\" data-value=\"0\">¥0</b>", dom)
        self.assertIn("data-count=\"contract_total\" data-value=\"0\">¥0</b>", dom)


class AccessibilityAndStaticChecks(unittest.TestCase):
    def test_accessibility_attributes(self):
        # 検索入力のラベルとaria属性
        self.assertRegex(SRC, r'<label\s+for="cust-search"[^>]*>', "label for cust-search exists")
        self.assertIn('aria-label="顧客検索', SRC)
        self.assertIn('aria-live="polite"', SRC)
        self.assertIn(':focus-visible', SRC)
        self.assertIn('class="skip"', SRC)

    def test_color_contrast_variables(self):
        # WCAG 2.x のコントラスト比を CSS の実際の色から計算し、AA(4.5:1)以上を要求する
        def lum(h):
            h = h.lstrip("#")
            if len(h) == 3:
                h = "".join(c * 2 for c in h)
            ch = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
            ch = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in ch]
            return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]

        def ratio(a, b):
            la, lb = sorted((lum(a), lum(b)), reverse=True)
            return (la + 0.05) / (lb + 0.05)
        root = re.search(r":root\{([^}]*)\}", SRC).group(1)
        v = dict(re.findall(r"--([a-z-]+):(#[0-9a-fA-F]{3,6})", root))
        for name in ("bg", "card", "ink", "sub", "accent", "ok-bg", "ok-ink", "mock-bg", "mock-ink", "ng-bg", "ng-ink", "focus"):
            self.assertIn(name, v, "CSS variable --%s is defined" % name)
        over = re.search(r"\.over\{color:(#[0-9a-fA-F]{6})", SRC).group(1)
        placeholder = re.search(r"::placeholder\{color:(#[0-9a-fA-F]{6})", SRC).group(1)
        sel_sub = re.search(r'button\[aria-current="true"\] \.st\{color:(#[0-9a-fA-F]{6})', SRC).group(1)
        pairs = {"ink/bg": (v["ink"], v["bg"]), "sub/card": (v["sub"], v["card"]),
                 "ok": (v["ok-ink"], v["ok-bg"]), "mock": (v["mock-ink"], v["mock-bg"]), "ng": (v["ng-ink"], v["ng-bg"]),
                 "over/card": (over, v["card"]), "selected-sub/accent": (sel_sub, v["accent"]),
                 "placeholder/card": (placeholder, v["card"]), "white/accent": ("#fff", v["accent"])}
        for name, (fg, bg) in pairs.items():
            self.assertGreaterEqual(ratio(fg, bg), 4.5, "%s %s on %s = %.2f" % (name, fg, bg, ratio(fg, bg)))

    def test_custlist_does_not_override_button_semantics(self):
        # ボタンに role=listitem を付けない（ボタンの役割が失われる）。コンテナは group + ラベル
        self.assertNotIn('role:"listitem"', SRC)
        self.assertNotIn('role="list"', SRC)
        self.assertRegex(SRC, r'<div id="custlist" role="group" aria-label="顧客一覧">')


@unittest.skipUnless(find_browser(), "SKIP: no Edge/Chrome found (set CRM_TEST_BROWSER)")
class Scale1000CustomerQA(unittest.TestCase):
    browser = find_browser()
    dataset = None

    @classmethod
    def setUpClass(cls):
        json_path = HERE.parent.parent / "docs" / "qa" / "synthetic_1000_karte.json"
        if not json_path.exists():
            gen_script = HERE.parent.parent / "docs" / "qa" / "generate_1000_karte.py"
            subprocess.run([sys.executable, str(gen_script)], check=True)
        with open(json_path, "r", encoding="utf-8") as f:
            cls.dataset = json.load(f)

    @staticmethod
    def custlist(dom):
        m = re.search(r'<div id="custlist"[^>]*>(.*?)</div>\s*<hr>', dom, re.S)
        assert m, "custlist div found"
        return m.group(1)

    @staticmethod
    def without_scripts(dom):
        return re.sub(r"<script.*?</script>", "", dom, flags=re.S)

    def test_1000_render_has_total_and_more_control(self):
        # 初期DOMは軽量に100件だが、全1,000件を取得済みとして件数と継続表示を示す。
        dom = render_with_data(self.browser, self.dataset, "C0001")
        self.assertIn("青山 恒一(架空)", dom)
        self.assertIn("1000件", dom)
        cl = self.custlist(dom)
        self.assertEqual(101, cl.count("<button"))  # 100行 + 「さらに表示」
        self.assertIn("残り 900件", cl)
        self.assertEqual(1, len(re.findall(r'aria-current="true"', cl)))

    def test_1000_selected_customer_beyond_cap_stays_visible_and_marked(self):
        # 先頭100件の外の顧客(C0500)を直接開いても、一覧に残り aria-current が付く
        dom = render_with_data(self.browser, self.dataset, "C0500")
        cl = self.custlist(dom)
        self.assertEqual(102, cl.count("<button"))  # 100行 + 選択行 + 「さらに表示」
        self.assertRegex(cl, r'data-cid="C0500"[^>]*aria-current="true"')
        self.assertEqual(1, len(re.findall(r'aria-current="true"', cl)))
        self.assertIn("C0500", re.search(r'id="karte"[^>]*', dom).group(0))

    def test_1000_selected_customer_marked_when_search_matches_it(self):
        dom = render_with_data(self.browser, self.dataset, "C0500&search=" + urllib.parse.quote("草加"))
        cl = self.custlist(dom)
        self.assertRegex(cl, r'data-cid="C0500"[^>]*aria-current="true"')
        self.assertEqual(1, len(re.findall(r'aria-current="true"', cl)))

    def test_list_buttons_keep_native_button_role(self):
        dom = render_with_data(self.browser, self.dataset, "C0001")
        self.assertNotRegex(self.custlist(dom), r"<button[^>]*role=")

    def test_1000_data_values_are_escaped_not_injected(self):
        # 顧客名・住所・物件名・工事名・ToDoにHTMLを入れても要素にならずテキストで表示される
        # （textContent を innerHTML に変えると <img> 要素が現れて失敗する）
        import copy
        evil = '<img src=x onerror="document.title=1"><b>bold</b>'
        d = copy.deepcopy(self.dataset)
        cid = "C0001"
        d["customers"][0]["name"] = "XSS" + evil
        d["customers"][0]["addr"] = evil
        pr = [x for x in d["properties"] if x["cid"] == cid]
        self.assertTrue(pr, "C0001 has a property")
        pr[0]["name"] = evil
        for dom_hash in (cid, "search=XSS"):
            dom = render_with_data(self.browser, d, dom_hash)
            body = self.without_scripts(dom)
            self.assertEqual(0, len(re.findall(r"<img[ >]", body)), dom_hash)
            self.assertNotIn("<b>bold</b>", body)
            self.assertIn("&lt;img", body)
            self.assertNotIn("<title>1</title>", dom)
        # 検索語の反射でも要素が作られない
        dom = render_with_data(self.browser, d, "search=" + urllib.parse.quote(evil))
        self.assertEqual(0, len(re.findall(r"<img[ >]", self.without_scripts(dom))))

    def test_missing_due_date_is_not_overdue(self):
        # 期限が空のToDoは「期限超過」にしない（"" < 基準日 は真になるため要ガード）
        import copy
        d = copy.deepcopy(self.dataset)
        mine = [t for t in d["todos"] if t["rid"] == "C0002"]
        self.assertTrue(mine, "C0002 has todos")
        for t in mine:
            t["due"] = ""
        dom = render_with_data(self.browser, d, "C0002")
        self.assertRegex(dom, r'data-count="todos_overdue" data-value="0"')
        self.assertRegex(dom, r'data-count="todos_open" data-value="[1-9]')

    def test_1000_same_name_customers_disambiguation(self):
        # 同姓同名（青山 恒一）で検索時、複数人がリストに表示され、所在地で区別できること
        dom = render_with_data(self.browser, self.dataset, "search=" + urllib.parse.quote("青山 恒一"))
        m = re.search(r'<div id="custlist"[^>]*>(.*?)</div>\s*<hr>', dom, re.S)
        self.assertTrue(m, "custlist div found")
        cl = m.group(1)
        # 複数の青山恒一が表示される
        self.assertIn("C0001", cl)
        self.assertIn("C0010", cl)
        self.assertIn("C0011", cl)
        # サブテキストに所在地（熊谷市、所沢市、上尾市など）が含まれ同姓同名でも区別できること
        self.assertIn("熊谷市", cl)
        self.assertIn("所沢市", cl)
        self.assertIn("上尾市", cl)

    def test_1000_ordering_projects_desc(self):
        # 1,000件データは顧客あたり工事1件のため、同じ顧客に開始日が異なる/同日/欠損の工事を足して並びを検証する。
        # 期待: 着工日降順、同日はID降順、着工日なしは最後。(並び替えを外すと失敗する)
        import copy
        d = copy.deepcopy(self.dataset)
        cid = "C0001"
        ct, pj = d["contracts"][0], d["projects"][0]
        starts = {"9001": "2026-03-01", "9002": "2026-09-15", "9003": "2026-09-15", "9004": "", "9005": "2025-12-31"}
        for n, start in starts.items():
            k = dict(ct, id="K" + n, cid=cid)
            d["contracts"].append(k)
            d["projects"].append(dict(pj, id="P" + n, kid=k["id"], start=start, end="", name="並び検証工事" + n))
        own = [x for x in d["projects"] if x["kid"] in {k["id"] for k in d["contracts"] if k["cid"] == cid}]
        self.assertGreaterEqual(len(own), 5)
        expected = [x["id"] for x in sorted(own, key=lambda x: (x.get("start") or "", x["id"]), reverse=True)]
        self.assertNotEqual(expected, sorted(x["id"] for x in own), "data must not already be in the expected order")
        dom = render_with_data(self.browser, d, cid)
        sec = re.search(r'<section[^>]*id="sec-projects"[^>]*>(.*?)</section>', dom, re.S).group(1)
        first_table = sec[:sec.index("</table>")]
        got = re.findall(r"<td>(P\d+)</td>", first_table)
        self.assertEqual(expected, got)

    def test_1000_zero_search_results(self):
        # 1,000件の中から存在しないキーワードで検索
        dom = render_with_data(self.browser, self.dataset, "search=" + urllib.parse.quote("存在しない架空キーワード9999"))
        self.assertIn("search-empty", dom)
        self.assertIn("一致する顧客はいません（0件）", dom)
        self.assertIn("0件 / 全1000件", dom)

    def test_1000_long_text_and_missing_values(self):
        # C0020: 長文法人名・長文住所
        dom_long = render_with_data(self.browser, self.dataset, "C0020")
        self.assertIn("特定非営利活動法人", dom_long)
        self.assertIn("架空木造ハイツ", dom_long)

        # C0025: 住所欠損
        dom_missing = render_with_data(self.browser, self.dataset, "C0025")
        self.assertIn("所在地：</dt><dd>—</dd>", dom_missing)


if __name__ == "__main__":
    b = find_browser()
    print("browser:", b or "NONE (browser tests will SKIP)")
    unittest.main(verbosity=2)
