"""Smoke test for the local CRM home UI mock (headless Edge/Chrome --dump-dom). stdlib only.
Run: python -I mock/crm_home/test_mock.py
Browser: env CRM_TEST_BROWSER (path or command name), else PATH, else common install locations.
If no browser is found the test exits 0 with a SKIP message (exit code 0 but NOT a pass)."""
import csv, os, pathlib, re, shutil, subprocess, sys

sys.stdout.reconfigure(encoding="utf-8")

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
PAGE = HERE / "index.html"


def find_browser():
    env = os.environ.get("CRM_TEST_BROWSER")
    if env:
        p = shutil.which(env) or (env if pathlib.Path(env).is_file() else None)
        if p:
            return p
        print("WARN: CRM_TEST_BROWSER=%r not found; falling back to search" % env)
    for name in ("msedge", "microsoft-edge", "microsoft-edge-stable", "chrome", "google-chrome",
                 "google-chrome-stable", "chromium", "chromium-browser"):
        p = shutil.which(name)
        if p:
            return p
    cands = []
    for var in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if base:
            cands += [base + r"\Microsoft\Edge\Application\msedge.exe",
                      base + r"\Google\Chrome\Application\chrome.exe"]
    cands += ["/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
              "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Chromium.app/Contents/MacOS/Chromium",
              "/usr/bin/microsoft-edge", "/usr/bin/google-chrome", "/usr/bin/chromium",
              "/usr/bin/chromium-browser", "/snap/bin/chromium", "/opt/google/chrome/chrome"]
    return next((c for c in cands if pathlib.Path(c).is_file()), None)


browser = find_browser()
if not browser:
    print("SKIP: no headless Chromium-family browser found. Set CRM_TEST_BROWSER to the path of "
          "msedge/chrome/chromium, or put one on PATH.")
    sys.exit(0)
print("browser:", pathlib.Path(browser).name)


def dom(query=""):
    url = PAGE.as_uri() + query
    out = subprocess.run([browser, "--headless", "--disable-gpu", "--dump-dom", url],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    return out.stdout


fails = []
def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name)


def rows(name):
    with open(ROOT / "data" / (name + ".csv"), encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def text_of(d, i):
    m = re.search(r'id="%s">([^<]*)<' % i, d)
    return m.group(1) if m else None


# ---------- contrast helpers (WCAG 2.x) ----------
src = PAGE.read_text(encoding="utf-8")
css = re.search(r"<style>(.*?)</style>", src, re.S).group(1)
VARS = dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{3,6})", css))


def color(v):
    v = v.strip()
    m = re.fullmatch(r"var\(--([\w-]+)\)", v)
    if m:
        v = VARS[m.group(1)]
    if len(v) == 4:
        v = "#" + "".join(c * 2 for c in v[1:])
    return tuple(int(v[i:i + 2], 16) for i in (1, 3, 5))


def lum(rgb):
    def f(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = map(f, rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a, b):
    la, lb = sorted((lum(color(a)), lum(color(b))), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def decl(selector, prop):
    """value of `prop` in the rule whose selector list is exactly `selector`."""
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if sel.strip() == selector:
            m = re.search(r"(?:^|;)\s*%s:\s*([^;]+)" % re.escape(prop), body)
            if m:
                return m.group(1).strip()
    raise KeyError((selector, prop))


PAGE_BG = decl("body", "background")
# (label, foreground, background)
PAIRS = [
    ("body text", decl("body", "color"), PAGE_BG),
    ("muted text on page bg", "var(--muted)", PAGE_BG),
    ("muted text on card", "var(--muted)", "var(--card)"),
    ("muted text on gray-soft", "var(--muted)", "var(--gray-soft)"),
    ("disabled chip", decl(".chip.off", "color"), decl(".chip.off", "background")),
    ("disabled tile text", decl(".tile.off", "color"), decl(".tile.off", "background")),
    ("disabled tile icon", decl(".tile.off .ico", "color"), decl(".tile.off .ico", "background")),
    ("badge 既存List", decl(".b-ok", "color"), decl(".b-ok", "background")),
    ("badge 未実装", decl(".b-off", "color"), decl(".b-off", "background")),
    ("badge warn", decl(".b-warn", "color"), decl(".b-warn", "background")),
    ("banner", decl(".banner", "color"), decl(".banner", "background")),
    ("KPI 未接続", decl(".kpi .k .v.na", "color"), "var(--card)"),
    ("KPI note", decl(".kpi .k .n", "color"), "var(--card)"),
    ("priority 高", decl(".pri-高", "color"), "var(--card)"),
    ("priority 中", decl(".pri-中", "color"), "var(--card)"),
    ("priority 低", decl(".pri-低", "color"), "var(--card)"),
    ("overdue row", decl(".od td", "color"), decl(".od td", "background")),
    ("overdue tag", decl(".od-tag", "color"), decl(".od-tag", "background")),
    ("SP tag 標準", "#fff", decl(".sp.std", "background")),
    ("SP tag 要拡張", "#fff", decl(".sp.ext", "background")),
    ("SP tag カスタム", "#fff", decl(".sp.cus", "background")),
    ("SP tag 要検証", "#fff", decl(".sp.ver", "background")),
    ("header brand sub", decl("header .brand small", "color"), "var(--navy)"),
    ("header user", decl(".user", "color"), "var(--navy)"),
    ("nav link", "#cfdcea", "var(--navy-2)"),
    ("nav separator", decl("nav .sep", "color"), "var(--navy-2)"),
    ("cta chip", decl(".chip.cta", "color"), decl(".chip.cta", "background")),
]

d = dom()

# (1) derived counts vs CSV
cust, deals, contracts, projects, todos = (rows(n) for n in ("customers", "deals", "contracts", "projects", "todos"))
check("counts are derived in JS, not hard-coded in HTML",
      all(re.search(r'id="%s"></(span|div)>' % i, src) for i in ("n-c", "n-d", "n-k", "n-p", "k-c", "k-w", "n-t")))
check("tile counts match data/*.csv (customers/deals/contracts/projects)",
      [text_of(d, i) for i in ("n-c", "n-d", "n-k", "n-p")] == [str(len(x)) for x in (cust, deals, contracts, projects)])
check("KPI values match data/*.csv (customers, 施工中 projects)",
      text_of(d, "k-c") == str(len(cust)) and text_of(d, "k-w") == str(sum(p["工事状況"] == "施工中" for p in projects)))
check("open ToDo count matches data/todos.csv (完了 excluded)",
      text_of(d, "n-t") == str(sum(t["状況"] != "完了" for t in todos)))
check("embedded IDs match csv IDs",
      all(x[k] in src for r_, k in ((cust, "顧客ID"), (deals, "商談ID"), (contracts, "契約ID"), (projects, "工事ID")) for x in r_))

# previous checks
check("todo rows rendered (4, completed item excluded)",
      (lambda tb: tb.count("<tr") == 4 and "北野邸" not in tb)(re.search(r'<tbody id="todo">(.*?)</tbody>', d, re.S).group(1)))
check("customer count rendered (5)", text_of(d, "n-c") == "5")
check("sales KPI not fabricated (未接続 x2)", d.count("未接続</div>") >= 2 or d.count('class="v na">未接続') == 2)
check("no real-looking sales figures (万円/円/￥)", not re.search(r"\d[\d,]*\s*(万円|円|百万)", d))
check("all data marked fictional (架空)", "(架空)" in src and "架空" in d)
check("no external URLs / network deps", not re.search(r"https?://", src))
check("status chips disabled until column exists", d.count("chip off") == 4)
check("not-implemented tiles flagged (未実装 x3 + 点検)", d.count("未実装") >= 4)
check("search '川越' -> 1 result", "検索結果 1 件" in dom("?q=%E5%B7%9D%E8%B6%8A"))
check("search miss -> 0 result", "検索結果 0 件" in dom("?q=zzzz"))
check("SharePoint overlay on only with ?sp=1", '<body class="sp-on"' in dom("?sp=1") and '<body class="sp-on"' not in dom())


# (3) overdue ToDo
def overdue(q):
    tb = re.search(r'<tbody id="todo">(.*?)</tbody>', dom(q), re.S).group(1)
    return re.findall(r'<tr class="od"><td>([^<]*)</td>', tb)


check("overdue (default today=2026-11-17): only 西村邸 見積提出", overdue("") == ["西村邸 見積提出"])
check("overdue ?today=2026-12-15 -> 3 rows", len(overdue("?today=2026-12-15")) == 3)
check("overdue ?today=2026-11-01 -> none", overdue("?today=2026-11-01") == [])
check("due date == today is not overdue", overdue("?today=2026-11-12") == [])
check("overdue marked by text (期限超過), not colour only", "期限超過</span>" in d)
check("invalid ?today falls back to default", overdue("?today=abc") == ["西村邸 見積提出"])

# (5) SharePoint overlay tags
dsp = dom("?sp=1")
tiles = re.findall(r'<a class="tile".*?</a>', dsp, re.S)
count_tiles = [t for t in tiles if "登録" in t]
check("4 count tiles each tagged 要検証/カスタム (not 標準)",
      len(count_tiles) == 4 and all("要検証/カスタム" in t and 'class="sp std"' not in t for t in count_tiles))
todo_panel = re.search(r"自分のToDo.*?</h3>", dsp, re.S).group(0)
check("ToDo panel tagged 要検証", 'class="sp ver">要検証' in todo_panel)

# (2) contrast + min font size
bad = []
for label, fg, bg in PAIRS:
    r = ratio(fg, bg)
    print("  contrast %-26s %.2f:1" % (label, r))
    if r < 4.5:
        bad.append("%s %.2f" % (label, r))
check("WCAG AA contrast >= 4.5:1 for all text pairs" + ("" if not bad else " -> " + "; ".join(bad)), not bad)
sizes = [float(x) for x in re.findall(r"font-size:\s*([\d.]+)px", css)]
check("min font-size >= 11px in CSS (found %.1fpx)" % min(sizes), min(sizes) >= 11)
inline = [float(x) for x in re.findall(r"font-size:\s*([\d.]+)px", re.sub(r"<style>.*?</style>", "", src, flags=re.S))]
check("inline font-size >= 11px", all(x >= 11 for x in inline))

print("RESULT:", "FAIL" if fails else "ALL PASS")
sys.exit(1 if fails else 0)
