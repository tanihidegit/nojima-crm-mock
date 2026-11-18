#!/usr/bin/env python3
import subprocess, tempfile, shutil, urllib.parse, re
from pathlib import Path

edge = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
here = Path(__file__).resolve().parent
html_path = here.parent.parent / "mock" / "customer_karte" / "index.html"
src = html_path.read_text(encoding="utf-8")
data_path = here / "synthetic_1000_karte.json"
data_json = data_path.read_text(encoding="utf-8")
out_dir = here / "screenshots"
out_dir.mkdir(parents=True, exist_ok=True)

prof = tempfile.mkdtemp(prefix="qa_ss_1000_")
tmp_html = Path(prof) / "index_1000.html"
custom_src = re.sub(
    r'<script id="karte-data" type="application/json">.*?</script>',
    r'<script id="karte-data" type="application/json">' + data_json.replace('\\', '\\\\') + r'</script>',
    src,
    flags=re.S
)
tmp_html.write_text(custom_src, encoding="utf-8")

shots = [
    ("C0001", "scale_1000_karte_C0001_1366x768.png", 1366, 768),
    ("search=" + urllib.parse.quote("青山 恒一"), "scale_1000_same_name_1366x768.png", 1366, 768),
    ("C0020", "scale_1000_long_text_1366x768.png", 1366, 768),
    ("search=" + urllib.parse.quote("存在しない架空キーワード9999"), "scale_1000_zero_results_1366x768.png", 1366, 768),
]

for target_hash, fname, w, h in shots:
    url = f"{tmp_html.as_uri()}#{target_hash}"
    out_path = out_dir / fname
    cmd = [
        edge, "--headless=new", "--disable-gpu", "--no-first-run",
        f"--window-size={w},{h}",
        f"--screenshot={out_path}",
        f"--user-data-dir={prof}",
        "--virtual-time-budget=2000",
        url
    ]
    subprocess.run(cmd, capture_output=True, timeout=30)
    print(f"Captured {fname}: {out_path.stat().st_size} bytes")

shutil.rmtree(prof, ignore_errors=True)
