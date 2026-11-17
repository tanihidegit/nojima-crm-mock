"""Smoke test for the local CRM home UI mock (headless Edge/Chrome --dump-dom). stdlib only.
Run: python -I mock/crm_home/test_mock.py"""
import pathlib, re, shutil, subprocess, sys

sys.stdout.reconfigure(encoding="utf-8")

HERE = pathlib.Path(__file__).resolve().parent
PAGE = HERE / "index.html"
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
browser = next((b for b in BROWSERS if pathlib.Path(b).exists()), shutil.which("chrome"))
if not browser:
    sys.exit("no headless browser found")

def dom(query=""):
    url = PAGE.as_uri() + query
    out = subprocess.run([browser, "--headless", "--disable-gpu", "--dump-dom", url],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    return out.stdout

fails = []
def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok: fails.append(name)

src = PAGE.read_text(encoding="utf-8")
d = dom()
check("customer count rendered (5)", 'id="n-c">5<' in d)
check("todo rows rendered (4, completed item excluded)", (lambda tb: tb.count("<tr>") == 4 and "北野邸" not in tb)(re.search(r'<tbody id="todo">(.*?)</tbody>', d, re.S).group(1)))
check("sales KPI not fabricated (未接続 x2)", d.count("未接続</div>") >= 2 or d.count('class="v na">未接続') == 2)
check("no real-looking sales figures (万円/円/￥)", not re.search(r"\d[\d,]*\s*(万円|円|百万)", d))
check("all data marked fictional (架空)", "(架空)" in src and "架空" in d)
check("no external URLs / network deps", not re.search(r"https?://", src))
check("status chips disabled until column exists", d.count('chip off') == 4)
check("not-implemented tiles flagged (未実装 x3 + 点検)", d.count("未実装") >= 4)
check("search '川越' -> 1 result", "検索結果 1 件" in dom("?q=%E5%B7%9D%E8%B6%8A"))
check("search miss -> 0 result", "検索結果 0 件" in dom("?q=zzzz"))
check("SharePoint overlay on only with ?sp=1", '<body class="sp-on"' in dom("?sp=1") and '<body class="sp-on"' not in dom())
print("RESULT:", "FAIL" if fails else "ALL PASS")
sys.exit(1 if fails else 0)
