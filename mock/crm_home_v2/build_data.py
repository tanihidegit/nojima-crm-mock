"""Generate data.js from data/*.csv (fictional data) so the file:// mock needs no network/fetch.
Run: python -I mock/crm_home_v2/build_data.py   (stdlib only)"""
import json, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
NAMES = ["customers", "deals", "contracts", "projects", "todos"]

def build(csv_dir, out):
    data = {n: pathlib.Path(csv_dir, n + ".csv").read_text(encoding="utf-8-sig").replace("\r\n", "\n") for n in NAMES}
    text = ("// AUTO-GENERATED from data/*.csv by build_data.py. Fictional data only. Do not edit by hand.\n"
            "window.CRM_CSV = " + json.dumps(data, ensure_ascii=False, indent=1) + ";\n")
    pathlib.Path(out).write_text(text, encoding="utf-8", newline="\n")

if __name__ == "__main__":
    build(HERE.parent.parent / "data", HERE / "data.js")
    print("wrote", HERE / "data.js")
