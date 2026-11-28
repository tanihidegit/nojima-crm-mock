"""dash_live_v2_*.html のスクリーンショット(1366px 幅)を screenshots/ に撮る。headless の Edge/Chrome をローカルで起動するだけで通信しない。

実行: python -I docs/dashboard/live-v2/take_screenshots.py [--dark]   (--dark は ?theme=dark で *_dark.png を撮る)
ブラウザは環境変数 BROWSER で指定可。未指定なら Edge → Chrome の順に探す。
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys

V2 = Path(__file__).resolve().parent
sys.path.insert(0, str(V2))
import sync_from_sample as S  # noqa: E402

CANDIDATES = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              "microsoft-edge", "google-chrome", "chromium"]


def find_browser():
    if os.environ.get("BROWSER"):
        return os.environ["BROWSER"]
    for c in CANDIDATES:
        if Path(c).exists() or shutil.which(c):
            return c
    raise SystemExit("headless 対応ブラウザが見つかりません(BROWSER で指定してください)")


def main(argv):
    dark = "--dark" in argv
    browser, out = find_browser(), V2 / "screenshots"
    out.mkdir(exist_ok=True)
    for key, name, _, _ in S.PAGES:
        url = (V2 / name).as_uri() + ("?theme=dark" if dark else "")
        png = out / f"{name[:-5]}{'_dark' if dark else ''}_1366.png"
        subprocess.run([browser, "--headless", "--disable-gpu", "--hide-scrollbars", "--window-size=1366,1500",
                        f"--screenshot={png}", url], check=True, timeout=90, capture_output=True)
        print("wrote", png.name)


if __name__ == "__main__":
    main(sys.argv[1:])
