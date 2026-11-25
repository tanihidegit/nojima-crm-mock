"""Sample CSV の「完全架空・個人情報パターン0件」を検査する(オフライン・標準ライブラリのみ)。

検査項目: 氏名 / 電話・メール・個人番号 / 地域・住所 / 日付範囲 / Lookup ID(重複・書式・参照整合)。
出力: JSON と Markdown。判定は OK / WARN / ERROR。--strict で警告もエラー扱い。
実通信なし。実在人物の完全排除は不可能(README の「限界」参照)。

Run: python -I tools/data_qa/synthetic_check.py [--strict] [--json] [--md] [CSV ...]
Exit: 0=OK(strictでない場合WARN含む) / 1=ERROR(または--strict時のWARN) / 2=使用法・入力エラー
"""
import argparse
import csv
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PATTERNS = Path(__file__).resolve().parent / "patterns"
DEFAULT_CSVS = ["customers.csv", "properties.csv", "work_history.csv"]

PERSON_COLUMNS = {"SalesRep", "AssignedTo", "PlannerName", "DesignerName"}
AREA_COLUMNS = {"Area", "City", "Address", "住所"}
ID_COLUMNS = {"CustomerId": "C", "PropertyId": "B", "WorkId": "W"}
# 参照列 -> 参照先IDカラム
REF_COLUMNS = {"Customer": "CustomerId", "CustomerCode": "CustomerId",
               "Property": "PropertyId", "PropertyCode": "PropertyId"}
DATE_MIN_YEAR, DATE_MAX_YEAR = 2000, 2030  # 2000年以降・2030年未満が許容範囲
FICTION_MARK = re.compile(r"[(（]架空[)）]\s*$")

PHONE_RE = re.compile(r"(?<![\d-])(?:0\d{1,4}-\d{1,4}-\d{3,4}|0[5789]0\d{8}|0\d{9})(?![\d-])")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,}|localhost)")
MYNUMBER_RE = re.compile(r"(?<![\d-])\d{4}[- ]?\d{4}[- ]?\d{4}(?![\d-])")
POSTAL_RE = re.compile(r"〒?\d{3}-\d{4}")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DUMMY_EMAIL_DOMAINS = ("example.com", "example.jp", "example.co.jp", "example.org", "example.net",
                       "localhost")
DUMMY_EMAIL_TLDS = (".test", ".invalid", ".example", ".localhost")
DETAIL_ADDR_RE = re.compile(r"(丁目|番地|\d+-\d+|\d+番)")


def load_list(path):
    items = set()
    if Path(path).exists():
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                items.add(re.sub(r"\s+", "", line))
    return items


def load_whitelist(path):
    """行形式: `値` または `CODE=値`。# 以降コメント。(code or None, value) の集合を返す。"""
    wl = set()
    if path:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            m = re.match(r"^([A-Z][A-Z0-9_]+)=(.*)$", line)
            wl.add((m.group(1), m.group(2).strip()) if m else (None, line))
    return wl


def is_dummy_phone(s):
    d = re.sub(r"\D", "", s)
    tail = d[-8:]
    return bool(re.fullmatch(r"0+", tail) or re.fullmatch(r"(\d)\1{7}", tail) or "5550" in d
                or tail in ("12345678", "01234567") or d.startswith("0120000"))


def mynumber_valid(d12):
    """個人番号のチェックデジット検証(総務省告示の算式)。"""
    if len(d12) != 12 or not d12.isdigit():
        return False
    n = [int(c) for c in d12[:11]][::-1]  # n[0]=P1(最下位側)
    s = sum(p * (q + 1 if q <= 6 else q - 5) for q, p in zip(range(1, 12), n))
    r = s % 11
    return int(d12[11]) == (0 if r <= 1 else 11 - r)


class Checker:
    def __init__(self, whitelist=None, check_gaps=False):
        self.findings = []
        self.whitelist = whitelist or set()
        self.check_gaps = check_gaps
        self.dummy_names = load_list(PATTERNS / "known_dummy_names.txt")
        self.real_names = load_list(PATTERNS / "known_real_names.txt")
        self.areas = load_list(PATTERNS / "known_dummy_areas.txt")
        self.towns = load_list(PATTERNS / "known_fictional_towns.txt")
        self.ids = {}
        self.stats = Counter()

    def add(self, level, code, file, row, column, message, value=""):
        if (code, value) in self.whitelist or (value and (None, value) in self.whitelist):
            self.stats["whitelisted"] += 1
            return
        self.findings.append({"level": level, "code": code, "file": file, "row": row,
                              "column": column, "message": message, "value": value})

    def check_name(self, file, row, col, raw, is_title):
        name = FICTION_MARK.sub("", raw).strip()
        key = re.sub(r"\s+", "", name)
        if not key:
            return
        if key in self.real_names:
            self.add("error", "NAME_REAL", file, row, col, "実在公人の氏名と一致", name)
        elif key in self.dummy_names:
            self.stats["dummy_name_hits"] += 1
        if is_title and not FICTION_MARK.search(raw):
            self.add("warning", "NAME_NO_MARK", file, row, col, "氏名に『(架空)』表記が無い", raw)

    def check_contact(self, file, row, col, val):
        for m in PHONE_RE.finditer(val):
            if is_dummy_phone(m.group(0)):
                self.stats["dummy_phone"] += 1
            else:
                self.add("error", "PHONE_REAL_FORMAT", file, row, col,
                         "実在し得る電話番号形式(ダミー規則に非該当)", m.group(0))
        for m in EMAIL_RE.finditer(val):
            dom = m.group(1).lower()
            if dom in DUMMY_EMAIL_DOMAINS or dom.endswith(DUMMY_EMAIL_TLDS):
                self.stats["dummy_email"] += 1
            else:
                self.add("error", "EMAIL_REAL_DOMAIN", file, row, col,
                         "ダミー予約ドメイン(example.*/.test等)以外のメールアドレス", m.group(0))
        for m in MYNUMBER_RE.finditer(val):
            d = re.sub(r"\D", "", m.group(0))
            if mynumber_valid(d):
                self.add("error", "MYNUMBER_VALID", file, row, col,
                         "チェックデジットが正しい12桁(個人番号の可能性)", m.group(0))
            else:
                self.add("warning", "MYNUMBER_SHAPE", file, row, col, "12桁数字(個人番号形状)", m.group(0))

    def check_area(self, file, row, col, val):
        compact = re.sub(r"\s+", "", val)
        if POSTAL_RE.search(compact):
            self.add("warning", "ADDR_POSTAL", file, row, col, "郵便番号形式を含む", val)
        if DETAIL_ADDR_RE.search(compact) and not any(t in compact for t in self.towns):
            self.add("warning", "ADDR_DETAIL_REAL", file, row, col,
                     "番地・丁目を含むが架空町丁名リスト非該当", val)
        elif not any(a in compact for a in self.areas | self.towns):
            self.add("warning", "ADDR_UNKNOWN_AREA", file, row, col, "既知の許容地域名リストに無い", val)

    def check_date(self, file, row, col, val):
        if not DATE_RE.match(val):
            if col.endswith(("On", "Date")):
                self.add("error", "DATE_FORMAT", file, row, col, "日付形式が YYYY-MM-DD でない", val)
            return
        try:
            y = date.fromisoformat(val).year
        except ValueError:
            self.add("error", "DATE_INVALID", file, row, col, "暦に存在しない日付", val)
            return
        if y < DATE_MIN_YEAR or y >= DATE_MAX_YEAR:
            self.add("warning", "DATE_EXTREME", file, row, col,
                     f"{DATE_MIN_YEAR}年より前または{DATE_MAX_YEAR}年以降", val)

    def check_file(self, path):
        name = Path(path).name
        with open(path, encoding="utf-8-sig", newline="") as f:
            rdr = csv.DictReader(f)
            header = rdr.fieldnames or []
            rows = list(rdr)
        self.stats["files"] += 1
        self.stats["rows"] += len(rows)
        is_customer = "CustomerId" in header
        for i, r in enumerate(rows, start=2):
            for col, val in r.items():
                val = (val or "").strip() if isinstance(val, str) or val is None else ""
                if not val:
                    continue
                if col in PERSON_COLUMNS or (col == "Title" and is_customer):
                    self.check_name(name, i, col, val, col == "Title")
                if col in AREA_COLUMNS:
                    self.check_area(name, i, col, val)
                self.check_contact(name, i, col, val)
                self.check_date(name, i, col, val)
        for col, prefix in ID_COLUMNS.items():
            if col in header:
                self.check_ids(name, col, prefix, rows)
        return header, rows

    def check_ids(self, file, col, prefix, rows):
        vals = [(i, (r.get(col) or "").strip()) for i, r in enumerate(rows, start=2)]
        cnt = Counter(v for _, v in vals)
        for i, v in vals:
            if not v:
                self.add("error", "ID_EMPTY", file, i, col, "ID が空", v)
            elif cnt[v] > 1:
                self.add("error", "ID_DUPLICATE", file, i, col, "ID が重複", v)
            elif not re.fullmatch(prefix + r"\d+", v):
                self.add("error", "ID_FORMAT", file, i, col, f"ID が {prefix}+数字 でない", v)
        widths = {len(v) for _, v in vals if v}
        if len(widths) > 1:
            self.add("warning", "ID_WIDTH", file, 0, col, f"ID の桁数が不揃い: {sorted(widths)}", "")
        self.ids[col] = {v for _, v in vals if v}
        nums = sorted(int(v[1:]) for _, v in vals if re.fullmatch(prefix + r"\d+", v))
        if nums:
            gaps = sorted(set(range(nums[0], nums[-1] + 1)) - set(nums))
            if gaps:
                self.stats[f"gaps_{col}"] = len(gaps)
                if self.check_gaps:
                    self.add("warning", "ID_GAP", file, 0, col, f"欠番 {len(gaps)} 件", str(gaps[:10]))

    def check_refs(self, tables):
        for name, (header, rows) in tables.items():
            for col, target in REF_COLUMNS.items():
                if col not in header or target not in self.ids:
                    continue
                for i, r in enumerate(rows, start=2):
                    v = (r.get(col) or "").strip()
                    if v and v not in self.ids[target]:
                        self.add("error", "ID_DANGLING", name, i, col, f"{target} に存在しない参照", v)


def run(paths, whitelist=None, check_gaps=False, strict=False):
    if isinstance(whitelist, (str, Path)):
        whitelist = load_whitelist(whitelist)
    ck = Checker(whitelist, check_gaps)
    tables = {Path(p).name: ck.check_file(p) for p in paths}
    ck.check_refs(tables)
    errs = sum(f["level"] == "error" for f in ck.findings)
    warns = sum(f["level"] == "warning" for f in ck.findings)
    status = "ERROR" if errs or (strict and warns) else ("WARN" if warns else "OK")
    return {"status": status, "strict": strict, "files": [Path(p).name for p in paths],
            "counts": {"error": errs, "warning": warns, **dict(ck.stats)},
            "findings": ck.findings}


def to_markdown(rep):
    c = rep["counts"]
    out = [f"# 架空性検証レポート: **{rep['status']}**", "",
           f"- 対象: {', '.join(rep['files'])}", f"- strict: {rep['strict']}",
           f"- エラー {c['error']} / 警告 {c['warning']} / 行数 {c.get('rows', 0)}", ""]
    if rep["findings"]:
        out += ["| レベル | コード | ファイル | 行 | 列 | 内容 | 値 |", "|---|---|---|---|---|---|---|"]
        for f in rep["findings"]:
            v = str(f["value"]).replace("|", "\\|")
            out.append(f"| {f['level']} | {f['code']} | {f['file']} | {f['row']} | {f['column']} | {f['message']} | {v} |")
    else:
        out.append("指摘なし(個人情報パターン0件)。")
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("csv", nargs="*", help="対象CSV(省略時 provisioning/sample/*.csv)")
    ap.add_argument("--strict", action="store_true", help="警告もエラー扱い")
    ap.add_argument("--json", action="store_true", help="JSON を標準出力")
    ap.add_argument("--md", action="store_true", help="Markdown を標準出力")
    ap.add_argument("--json-out", help="JSON をファイル出力")
    ap.add_argument("--md-out", help="Markdown をファイル出力")
    ap.add_argument("--whitelist", help="誤検出の許可リスト(README参照)")
    ap.add_argument("--check-gaps", action="store_true", help="ID欠番を警告にする")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    paths = a.csv or [str(ROOT / "provisioning" / "sample" / n) for n in DEFAULT_CSVS]
    missing = [p for p in paths if not Path(p).is_file()]
    if a.whitelist and not Path(a.whitelist).is_file():
        missing.append(a.whitelist)
    if missing:
        print("入力ファイルが見つかりません: " + ", ".join(missing), file=sys.stderr)
        return 2
    rep = run(paths, a.whitelist, a.check_gaps, a.strict)
    if a.json_out:
        Path(a.json_out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    if a.md_out:
        Path(a.md_out).write_text(to_markdown(rep), encoding="utf-8")
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    elif a.md:
        print(to_markdown(rep))
    else:
        c = rep["counts"]
        print(f"data_qa synthetic: {rep['status']} (error={c['error']} warning={c['warning']} rows={c.get('rows', 0)})")
        for f in rep["findings"]:
            print(f"  [{f['level']}] {f['code']} {f['file']}:{f['row']} {f['column']} {f['message']} {f['value']}")
    return 1 if rep["status"] == "ERROR" else 0


if __name__ == "__main__":
    sys.exit(main())
