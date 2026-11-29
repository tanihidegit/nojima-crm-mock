"""ダッシュボード v2(docs/dashboard/live-v2)の統合テスト。

標準ライブラリのみ・通信なし。JS 集計/描画の検証は node があるときだけ実行(無ければ skip)。
実行: python -I docs/dashboard/live-v2/tests/test_live_v2.py
"""
import csv
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest

V2 = Path(__file__).resolve().parents[1]
ROOT = V2.parents[2]
SAMPLE = ROOT / "provisioning" / "sample"
sys.path.insert(0, str(V2))
import sync_from_sample as S  # noqa: E402

KEYS = [k for k, _, _, _ in S.PAGES]
FILES = {k: V2 / o for k, o, _, _ in S.PAGES}
NODE = shutil.which("node")


def read_csv(name):
    with (SAMPLE / f"{name}.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def html_of(key):
    return FILES[key].read_text(encoding="utf-8")


def embedded(key):
    m = re.search(r'<script id="v2-data" type="application/json">(.*?)</script>', html_of(key), re.S)
    return json.loads(m.group(1).replace("<\\/", "</"))


def load_data():
    return {k: json.loads((V2 / "data" / f"{k}.json").read_text(encoding="utf-8"))
            for k in ("customers", "properties", "work_history", "activity_logs")} | {"refDate": S.REF_DATE}


def tabs():
    return [{"href": o, "label": t, "icon": ic, "key": k} for k, o, t, ic in S.PAGES]


def node_render(data=None, f=None, search=""):
    r = subprocess.run([NODE, str(V2 / "tests" / "render_all.js")], capture_output=True, timeout=60,
                       input=json.dumps({"data": data or load_data(), "tabs": tabs(), "f": f or {}, "search": search}).encode("utf-8"))
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    return json.loads(r.stdout.decode("utf-8"))


class StaticTests(unittest.TestCase):
    def test_01_eleven_pages_exist_and_nonempty(self):
        self.assertEqual(len(KEYS), 11)
        for k, p in FILES.items():
            self.assertTrue(p.exists(), p.name)
            self.assertGreater(p.stat().st_size, 20000, p.name)

    def test_02_generated_files_match_ssot(self):
        r = subprocess.run([sys.executable, "-I", str(V2 / "sync_from_sample.py"), "--check"], capture_output=True)
        self.assertEqual(r.returncode, 0, r.stdout.decode("utf-8", "replace"))

    def test_03_data_counts_are_30(self):
        d = load_data()
        for k in ("customers", "properties", "work_history", "activity_logs"):
            self.assertEqual(len(d[k]), 30, k)

    def test_04_data_matches_sample_csv(self):
        d = load_data()
        self.assertEqual([c["CustomerId"] for c in d["customers"]], [r["CustomerId"] for r in read_csv("customers")])
        self.assertEqual([w["WorkId"] for w in d["work_history"]], [r["WorkId"] for r in read_csv("work_history")])
        self.assertEqual([w["WorkStatus"] for w in d["work_history"]], [r["WorkStatus"] for r in read_csv("work_history")])
        self.assertEqual([p["CustomerId"] for p in d["properties"]], [r["Customer"] for r in read_csv("properties")])

    def test_05_embedded_data_equals_json_files(self):
        d = load_data()
        for k in KEYS:
            e = embedded(k)
            for name in ("customers", "properties", "work_history", "activity_logs"):
                self.assertEqual(e[name], d[name], f"{k}:{name}")
            self.assertEqual(e["refDate"], S.REF_DATE)

    def test_06_no_external_requests(self):
        for k in KEYS:
            t = re.sub(r'xmlns="http://www\.w3\.org/2000/svg"', "", html_of(k))
            self.assertNotRegex(t, r"https?://", k)
            self.assertNotRegex(t, r"<script[^>]+\bsrc=|<link\b|@import|url\(|<img\b|fetch\(|XMLHttpRequest|WebSocket", k)

    def test_07_dark_mode_and_theme_toggle(self):
        for k in KEYS:
            t = html_of(k)
            self.assertIn("prefers-color-scheme:dark", t, k)
            self.assertIn(':root[data-theme="dark"]', t, k)
            self.assertIn('id="theme"', t, k)

    def test_08_palette_tokens_match_design_system(self):
        md = (ROOT / "docs" / "design-system" / "CRM_COLOR_PALETTE.md").read_text(encoding="utf-8")
        css = (V2 / "src" / "style.css").read_text(encoding="utf-8")
        dark_block = css[css.index(':root[data-theme="dark"]'):]
        light_block = css[:css.index("@media (prefers-color-scheme:dark)")]
        light_rows = re.findall(r"\| `(--crm-[\w-]+)` \| `(#[0-9a-f]{6})` \|", md)
        self.assertGreaterEqual(len(light_rows), 10)
        for name, val in light_rows:
            self.assertIn(f"{name}:{val}", light_block, name)
        dark_rows = re.findall(r"\| `(--crm-[\w/` -]+)` \| `(#[0-9a-f]{6})` \| `(#[0-9a-f]{6})` \|", md)
        for name, _, dark in dark_rows:
            if "/" in name:
                continue
            self.assertIn(f"{name}:{dark}", dark_block, name)

    def test_09_chart_code_has_no_hardcoded_colors(self):
        js = (V2 / "src" / "common.js").read_text(encoding="utf-8")
        self.assertNotRegex(js, r"#[0-9a-fA-F]{6}\b")

    def test_10_icon_sprite_matches_design_system_and_is_complete(self):
        for k in KEYS:
            t = html_of(k)
            defined = set(re.findall(r'<symbol id="i-([\w-]+)"', t))
            self.assertTrue(set(re.findall(r'<use href="#i-([\w-]+)"', t)) <= defined, k)
        t = html_of("company")
        for name in re.findall(r'<symbol id="i-([\w-]+)"', t):
            src = (ROOT / "docs" / "design-system" / "icons" / "24" / "stroke" / f"{name}.svg").read_text(encoding="utf-8")
            inner = re.sub(r"<title>.*?</title>", "", re.search(r"<svg[^>]*>(.*)</svg>", src, re.S).group(1))
            self.assertIn(inner, t, name)
        for tab in S.PAGES:
            self.assertIn(f'id="i-{tab[3]}"', t)

    def test_11_responsive_and_a11y_basics(self):
        css = (V2 / "src" / "style.css").read_text(encoding="utf-8")
        self.assertIn("@media(max-width:640px)", css)
        self.assertIn("prefers-reduced-motion", css)
        for k in KEYS:
            t = html_of(k)
            self.assertIn('<html lang="ja">', t)
            self.assertIn('name="viewport"', t)
            self.assertIn('aria-label="ダッシュボード画面"', t)

    def test_12_dummy95_matches_live_v1_rule(self):
        v1 = ROOT / "docs" / "dashboard" / "live" / "data" / "work_history_with_95.json"
        if not v1.exists():
            self.skipTest("live/data/work_history_with_95.json なし")
        v1rows = json.loads(v1.read_text(encoding="utf-8"))
        v2rows = load_data()["work_history"]
        for a, b in zip(v1rows, v2rows):
            for key in ("WorkId", "OpportunityPhase", "ContractStatus", "AfterServiceStatus", "Amount", "ContractSignedOn", "AfterCompletedOn"):
                self.assertEqual(a[key], b[key], f"{a['WorkId']}:{key}")

    def test_13_existing_live_dir_untouched(self):
        # live-v2 導入PR時の「live を触らない」スコープガード。WorkStatus 8フェーズ化PR(工事履歴の共通変更)で
        # live/ も意図して更新するため、以後は常時検証しない(live と live-v2 のデータ一致は他テストが検証)。
        self.skipTest("WorkStatus 8フェーズ化PRで docs/dashboard/live も更新したため、スコープガードは無効化")
        git = shutil.which("git")
        if not git:
            self.skipTest("git なし")
        run = lambda *a: subprocess.run([git, *a], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(run("status", "--porcelain", "--", "docs/dashboard/live").stdout.strip(), "")
        base = run("merge-base", "HEAD", "origin/main")
        if base.returncode == 0:
            self.assertEqual(run("diff", "--name-only", base.stdout.strip(), "HEAD", "--", "docs/dashboard/live").stdout.strip(), "")

    def test_14_each_page_has_distinct_title_and_page_key(self):
        titles = set()
        for k in KEYS:
            t = html_of(k)
            self.assertIn(f'<body data-page="{k}">', t)
            titles.add(re.search(r"<title>(.*?)</title>", t).group(1))
        self.assertEqual(len(titles), 11)


@unittest.skipUnless(NODE, "node が無いため JS 描画テストを skip")
class RenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = node_render()

    def test_20_every_page_renders_clean(self):
        for k in KEYS:
            r = self.out[k]
            blob = r["hero"] + r["body"]
            self.assertNotRegex(blob, r"NaN|undefined|\bnull\b|\[object", k)
            self.assertIn('<h1>', r["hero"], k)
            self.assertGreaterEqual(r["hero"].count('class="chip"'), 2, k)

    def test_21_each_page_has_kpis_and_svg_charts(self):
        for k in KEYS:
            body = self.out[k]["body"]
            self.assertGreaterEqual(body.count('class="kpi'), 3, k)
            self.assertGreaterEqual(body.count('<svg class="chart"'), 1, k)
            for m in re.finditer(r'<svg class="chart"[^>]*>', body):
                self.assertIn('role="img"', m.group(0))
                self.assertIn("aria-label=", m.group(0))

    def test_22_tabs_mark_only_current_page(self):
        for k in KEYS:
            t = self.out[k]["tabs"]
            self.assertEqual(t.count('aria-current="page"'), 1, k)
            self.assertEqual(t.count("<a "), 11, k)
            cur = re.search(r'<a href="([^"]+)" aria-current="page">', t).group(1)
            self.assertEqual(cur, FILES[k].name)

    def test_23_company_kpis_match_csv(self):
        works, cust = read_csv("work_history"), read_csv("customers")
        k = self.out["__agg"]["kpis"]
        self.assertEqual(k["customers"], len(cust))
        self.assertEqual(k["inProgress"], sum(w["WorkStatus"] in S.BUILD_PHASES for w in works))
        self.assertEqual(k["completed"], sum(w["WorkStatus"] == "引き渡し" for w in works))
        self.assertEqual(k["planned"], sum(w["WorkStatus"] in S.PRE_PHASES for w in works))
        self.assertEqual(self.out["__agg"]["month"], max(c["LastContactOn"] for c in cust)[:7])
        self.assertEqual(k["touchedThisMonth"], sum(c["LastContactOn"][:7] == k["month"] for c in cust))

    def test_24_sales_filter_matches_csv(self):
        cust = read_csv("customers")
        rep = cust[0]["SalesRep"]
        out = node_render(f={"sales": {"rep": rep}})["sales"]["body"]
        n = sum(c["SalesRep"] == rep for c in cust)
        self.assertIn(f"顧客リスト({n}件)", out)
        out2 = node_render(f={"sales": {"rep": rep, "status": "存在しない"}})["sales"]["body"]
        self.assertIn("顧客リスト(0件)", out2)
        self.assertIn('class="empty"', out2)

    def test_25_work_filter_matches_csv(self):
        works = read_csv("work_history")
        out = node_render(f={"work": {"status": "着工"}})["work"]["body"]
        self.assertIn(f"工事一覧({sum(w['WorkStatus'] == '着工' for w in works)}件)", out)

    def test_26_funnel_is_monotonic_and_win_rate(self):
        agg = self.out["__agg"]
        counts = [c for _, c in agg["funnel"]]
        self.assertEqual(counts, sorted(counts, reverse=True))
        rows = load_data()["work_history"]
        w = sum(r["OpportunityPhase"] == "7.契約" and r["ContractStatus"] != "解約" for r in rows)
        l = sum(r["ContractStatus"] == "解約" for r in rows)
        self.assertAlmostEqual(agg["winRate"], w / (w + l))

    def test_27_contract_total_equals_amounts(self):
        rows = load_data()["work_history"]
        total = sum(int(r["Amount"]) for r in rows if r["ContractStatus"] in ("本契約", "完了") and r["ContractSignedOn"] and r["Amount"] != "")
        self.assertIn(f"{total / 100000000:.2f}億円", self.out["contract"]["body"])

    def test_28_month_query_changes_base_month(self):
        out = node_render(search="?month=2026-05")
        self.assertEqual(out["__agg"]["month"], "2026-05")
        self.assertIn("2026-05", out["monthly"]["hero"])

    def test_29_html_is_escaped(self):
        d = load_data()
        d["customers"][0]["Title"] = "<script>alert(1)</script>&\"'"
        out = node_render(data=d)
        for k in ("sales", "company", "properties"):
            self.assertNotIn("<script>alert", out[k]["body"], k)
        self.assertIn("&lt;script&gt;", out["sales"]["body"])

    def test_30_empty_data_does_not_crash(self):
        d = load_data()
        d["work_history"] = []
        d["activity_logs"] = []
        out = node_render(data=d)
        for k in KEYS:
            self.assertNotRegex(out[k]["body"] + out[k]["hero"], r"NaN|undefined|\[object", k)

    def test_31_dummy_warning_only_on_95_pages(self):
        for k in ("monthly", "opportunity", "contract", "after"):
            self.assertIn("ダミー", self.out[k]["body"], k)
        for k in ("company", "sales", "work", "area", "activity", "properties"):
            self.assertNotIn("#95列", self.out[k]["body"], k)


if __name__ == "__main__":
    unittest.main(verbosity=2)
