"""Headless-browser test for the local CRM home mock v2. stdlib only.
Run: python -I mock/crm_home_v2/test_mock_v2.py
Browser: env CRM_TEST_BROWSER, else common Edge/Chrome paths. Skips (exit 0, SKIP) if none."""
import csv, importlib.util, os, pathlib, re, shutil, subprocess, sys, tempfile

sys.stdout.reconfigure(encoding="utf-8")
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
PAGE = HERE / "index.html"
CANDS = [os.environ.get("CRM_TEST_BROWSER"),
         r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
         r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
         r"C:\Program Files\Google\Chrome\Application\chrome.exe",
         r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
         shutil.which("msedge"), shutil.which("chrome"), shutil.which("google-chrome"), shutil.which("chromium")]
browser = next((b for b in CANDS if b and pathlib.Path(b).exists()), None)
if not browser:
    print("SKIP: no headless Edge/Chrome found (set CRM_TEST_BROWSER)")
    sys.exit(0)


def dom(page=PAGE, query=""):
    out = subprocess.run([browser, "--headless", "--disable-gpu", "--virtual-time-budget=3000",
                          "--dump-dom", page.as_uri() + query],
                         capture_output=True, text=True, encoding="utf-8", timeout=90)
    return out.stdout


def rows(name, d=ROOT / "data"):
    with open(d / (name + ".csv"), encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


fails = []


def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name)


def text_of(d, id_):
    m = re.search(r'id="%s"[^>]*>([^<]*)<' % id_, d)
    return m.group(1) if m else None


def body_tag(d):
    return re.search(r"<body[^>]*>", d).group(0)


page_src = PAGE.read_text(encoding="utf-8")
data_js = (HERE / "data.js").read_text(encoding="utf-8")
src = page_src + data_js
d = dom()
TODAY = "2026-11-17"
open_t = [t for t in rows("todos") if t["状況"] != "完了"]
d_nojs = re.sub(r"<script.*?</script>", "", d, flags=re.S)

# --- KPI honesty
na = re.findall(r'class="v na">([^<]*)<', d)
check("KPI: 受注額/売上/粗利 are 未接続 (3 cells)", na == ["未接続"] * 3)
check("KPI: no yen figures anywhere", not re.search(r"\d[\d,]*\s*(万円|円|百万)|[¥￥]\s*\d", d_nojs))
check("KPI: counts equal CSV-derived values",
      text_of(d, "k-c") == str(len(rows("customers")))
      and text_of(d, "k-d") == str(sum(r["フェーズ"] == "見積" for r in rows("deals")))
      and text_of(d, "k-p") == str(sum(r["工事状況"] == "施工中" for r in rows("projects")))
      and text_of(d, "k-o") == str(sum(t["期限"] < TODAY for t in open_t)))

# --- data derived, not hard-coded
spec = importlib.util.spec_from_file_location("bd", HERE / "build_data.py")
bd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bd)
with tempfile.TemporaryDirectory() as tmp:
    t = pathlib.Path(tmp)
    bd.build(ROOT / "data", t / "fresh.js")
    check("data.js is in sync with data/*.csv", (t / "fresh.js").read_text(encoding="utf-8") == data_js)
    csvd = t / "csv"
    shutil.copytree(ROOT / "data", csvd)
    with open(csvd / "customers.csv", "a", encoding="utf-8", newline="") as f:
        f.write("C999,テスト用 追加顧客(架空),個人,佐藤一郎,川口市,2026-11-01\n")
    with open(csvd / "todos.csv", "a", encoding="utf-8", newline="") as f:
        f.write("追加ToDo 期限超過テスト,顧客,C999,佐藤一郎,2026-11-01,未着手,高\n")
    shutil.copy(PAGE, t / "index.html")
    bd.build(csvd, t / "data.js")
    d2 = dom(t / "index.html")
    check("derived: extra CSV rows change KPI counts (6 customers, 2 overdue)",
          text_of(d2, "k-c") == "6" and text_of(d2, "k-o") == "2")
    check("derived: new customer is searchable", "川口市" in dom(t / "index.html", "?q=C999"))
check("no hard-coded customer names in index.html", not re.search(r"青山|みどり不動産|さくら介護", page_src))

# --- today's focus
m = re.search(r'<div id="focus">(.*?)</section>', d, re.S)
fh = m.group(1) if m else ""
check("focus: 期限超過 group first, contains overdue ToDo",
      0 <= fh.find("期限超過") < fh.find("それ以降") and "西村邸 見積提出" in fh)
check("focus: completed ToDo excluded", "北野邸 引渡書類整理" not in fh)

# --- search
check("search 川越 -> 1 result", "検索結果 1 件" in dom(query="?q=%E5%B7%9D%E8%B6%8A"))
miss = dom(query="?q=zzzz")
check("search miss -> 0 result + message", "検索結果 0 件" in miss and "該当する顧客はありません" in miss)
check("chip 法人 filters (2 results)", "検索結果 2 件" in dom(query="?chip=%E6%B3%95%E4%BA%BA"))
check("recent customers: newest registration first", re.search(r'id="recent"><button[^>]*><b>西村', d) is not None)

# --- three states / placeholders
check("three states present (実装済み/モック/未実装)", all(x in d for x in ('st-impl">', 'st-mock">', 'st-todo">')))
check("placeholders labelled 未実装 (>=9 occurrences)", d.count("未実装") >= 9)
check("disabled chips use aria-disabled (OB/見込み)", d.count('aria-disabled="true"') == 2)

# --- SharePoint overlay
d_on = dom(query="?sp=1")
check("overlay off by default, on with ?sp=1",
      "sp-on" not in body_tag(d) and "sp-on" in body_tag(d_on))
labels = set(re.findall(r'class="sp sp-\w+">(標準|要拡張|カスタム|要検証)<', d_on))
check("overlay legend has 標準/要拡張/カスタム/要検証", labels == {"標準", "要拡張", "カスタム", "要検証"})
badges = re.findall(r'data-sp-badge="(\w+)"', d_on)
check("overlay badges on >=6 blocks, all four levels used", len(badges) >= 6 and set(badges) == {"std", "ext", "cust", "verify"})
check("overlay: free-text search is カスタム, KPI is 要検証 (no overclaim)",
      re.search(r'data-sp-badge="cust"[^>]*>SP: カスタム - 自由入力検索', d_on) is not None
      and re.search(r'data-sp-badge="verify"[^>]*>SP: 要検証 - 件数の動的カード', d_on) is not None)

# --- no network / no local paths
check("no external URLs / network deps in source", not re.search(r"https?://|//cdn|@import|<link[^>]+href", src))
check("no absolute local paths in source", not re.search(r"[A-Za-z]:\\|/Users/|file:///", src))
check("no external resource tags in DOM", not re.search(r'<(img|iframe|link|script)\b[^>]*(src|href)="(https?:)?//', d))

# --- accessibility basics
check("a11y: lang, skip link, search role, aria-live, focus-visible",
      all(x in src for x in ('lang="ja"', 'class="skip"', 'role="search"', "aria-live", ":focus-visible")))
check("a11y: filter chips are <button>", len(re.findall(r'<button type="button" class="chip', src)) >= 6)

# --- AA contrast
css = re.search(r":root\{(.*?)\}", page_src, re.S).group(1)
V = dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})", css))


def lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def cr(a, b):
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


PAIRS = [("ink", "card"), ("ink", "bg"), ("muted", "card"), ("muted", "bg"), ("link", "card"),
         ("accent", "card"), ("accent", "accent-soft"), ("danger", "card"), ("navy", "card"),
         ("st-impl", "st-impl-bg"), ("st-mock", "st-mock-bg"), ("st-todo", "st-todo-bg"),
         ("st-todo", "card"), ("st-todo", "bg"),
         ("sp-std", "sp-std-bg"), ("sp-ext", "sp-ext-bg"), ("sp-cust", "sp-cust-bg"), ("sp-ver", "sp-ver-bg"),
         ("warn", "warn-soft")]
bad = [(a, b, round(cr(V[a], V[b]), 2)) for a, b in PAIRS if cr(V[a], V[b]) < 4.5]
check("AA >= 4.5:1 for %d text colour pairs %s" % (len(PAIRS), bad or ""), not bad)
W = "#ffffff"
check("AA: white on navy (header/hero)", cr(W, V["navy"]) >= 4.5)
check("AA: placeholder #58646f on white", cr("#58646f", W) >= 4.5)
check("AA: hero label #d6e2f0 on navy", cr("#d6e2f0", V["navy"]) >= 4.5)
check("AA: focus outline >=3:1 (white bg; light variant on navy)",
      cr(V["focus"], W) >= 3 and cr("#ffd9a8", V["navy"]) >= 3)
print("RESULT:", "FAIL" if fails else "ALL PASS", "(browser: %s)" % pathlib.Path(browser).name)
sys.exit(1 if fails else 0)
