"""役割別Excel雛形の構造確認（openpyxl・ローカルのみ。Excel/LibreOfficeは使わない）。

確認: タブ構成、ヘッダの『別物』明記、架空表記、数式の再計算（COUNTIFS/SUMIFS等の最小評価器で
データ表から独立に再計算）、整合チェックセルがOK、グラフ数、v2のgit上の不変。
終了コード 0=全PASS。
"""
import re
import subprocess
import sys
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string as CI, get_column_letter

ROOT = Path(__file__).resolve().parents[3]
XLSX = ROOT / "dist" / "dashboard" / "CRM_役割別ダッシュボードv1_架空.xlsx"
V2 = "野島建設CRM_売上ダッシュボード_v2.xlsx"
TABS = ["営業", "工事", "設計", "データ"]
fails = []


def ok(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


class Ev:
    TOK = re.compile(r'\s*(?:(?P<s>"[^"]*")|(?P<n>\d+(?:\.\d+)?)|(?P<ref>(?:[^\s,()!"=<>+\-*/]+!)?\$?[A-Z]{1,3}\$?\d+'
                     r'(?::\$?[A-Z]{1,3}\$?\d+)?)|(?P<f>[A-Z]+)\(|(?P<op>>=|<=|<>|[=<>+\-*/,()]))')

    def __init__(self, wb):
        self.wb, self.cache = wb, {}
        self.toks, self.i, self.ws = [], 0, None

    def cell(self, ws, addr):
        key = (ws.title, addr)
        if key in self.cache:
            return self.cache[key]
        v = ws[addr].value
        if isinstance(v, str) and v.startswith("="):
            v = self.run(ws, v[1:])
        self.cache[key] = v
        return v

    def rng(self, ws, ref):
        if "!" in ref:
            name, ref = ref.split("!")
            ws = self.wb[name]
        ref = ref.replace("$", "")
        a, _, b = ref.partition(":")
        if not b:
            return self.cell(ws, a)
        ma, mb = re.match(r"([A-Z]+)(\d+)", a), re.match(r"([A-Z]+)(\d+)", b)
        return [self.cell(ws, f"{get_column_letter(cc)}{r}")
                for r in range(int(ma[2]), int(mb[2]) + 1)
                for cc in range(CI(ma[1]), CI(mb[1]) + 1)]

    def run(self, ws, src):
        saved = (self.toks, self.i, self.ws)
        toks, pos = [], 0
        while pos < len(src):
            m = self.TOK.match(src, pos)
            if not m:
                raise ValueError("token error: " + src[pos:])
            pos = m.end()
            toks.append((m.lastgroup, m.group(m.lastgroup)))
        self.toks, self.i, self.ws = toks, 0, ws
        try:
            return self.expr()
        finally:
            self.toks, self.i, self.ws = saved

    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else (None, None)

    def eat(self):
        t = self.toks[self.i]
        self.i += 1
        return t

    def expr(self):
        a = self.arith()
        k, v = self.peek()
        if k == "op" and v in ("=", "<>", ">=", "<=", ">", "<"):
            self.eat()
            b = self.arith()
            return {"=": a == b, "<>": a != b, ">=": a >= b, "<=": a <= b, ">": a > b, "<": a < b}[v]
        return a

    def arith(self):
        a = self.term()
        while self.peek() in (("op", "+"), ("op", "-")):
            o = self.eat()[1]
            b = self.term()
            a = a + b if o == "+" else a - b
        return a

    def term(self):
        a = self.atom()
        while self.peek() in (("op", "*"), ("op", "/")):
            o = self.eat()[1]
            b = self.atom()
            a = a * b if o == "*" else a / b
        return a

    def atom(self):
        k, v = self.eat()
        if k == "s":
            return v[1:-1]
        if k == "n":
            return float(v) if "." in v else int(v)
        if k == "ref":
            ws, i, toks = self.ws, self.i, self.toks
            r = self.rng(ws, v)
            self.ws, self.i, self.toks = ws, i, toks
            return r
        if k == "op" and v == "(":
            r = self.expr()
            self.eat()
            return r
        if k == "f":
            args = []
            while True:
                args.append(self.expr())
                t = self.eat()
                if t == ("op", ")"):
                    break
            return self.fn(v, args)
        raise ValueError(f"unexpected {k} {v}")

    @staticmethod
    def match(x, crit):
        if isinstance(crit, str):
            m = re.match(r"(>=|<=|<>|>|<|=)(.+)$", crit)
            if m:
                op, n = m[1], float(m[2])
                if not isinstance(x, (int, float)):
                    return False
                return {">=": x >= n, "<=": x <= n, "<>": x != n, ">": x > n, "<": x < n, "=": x == n}[op]
        return x == crit

    def fn(self, name, a):
        if name == "COUNTIFS":
            sets = [i for i in range(len(a[0]))
                    if all(self.match(a[j][i], a[j + 1]) for j in range(0, len(a), 2))]
            return len(sets)
        if name == "SUMIFS":
            return sum((a[0][i] or 0) for i in range(len(a[0]))
                       if all(self.match(a[j][i], a[j + 1]) for j in range(1, len(a), 2)))
        if name == "SUM":
            return sum(x for x in (a[0] if isinstance(a[0], list) else a) if isinstance(x, (int, float)))
        if name == "COUNTA":
            return sum(1 for x in a[0] if x not in (None, ""))
        if name == "AVERAGE":
            xs = [x for x in a[0] if isinstance(x, (int, float))]
            return sum(xs) / len(xs)
        if name == "IF":
            return a[1] if a[0] else a[2]
        raise ValueError("unsupported " + name)


def main():
    ok(XLSX.exists(), f"xlsx exists: {XLSX.name}")
    wb = load_workbook(XLSX)
    ok(wb.sheetnames == TABS, f"tabs == {TABS} (got {wb.sheetnames})")
    ev = Ev(wb)
    formulas = 0
    for ws in wb:
        a1 = str(ws["A1"].value)
        ok("架空" in a1 and "v2" in a1 and "別物" in a1, f"[{ws.title}] header marks fictional + 'separate from v2'")
        if ws.title != "データ":
            ok("11/30後" in str(ws["A2"].value) and "#95" in str(ws["A2"].value),
               f"[{ws.title}] A2 notes 11/30-after items (Issue #95)")
            ok(len(ws._charts) >= 2, f"[{ws.title}] charts >= 2 (got {len(ws._charts)})")
    ds = wb["データ"]
    ok(sum(1 for r in range(6, 36) if ds.cell(r, 1).value) == 30, "データ: customers == 30 rows")
    ok(sum(1 for r in range(6, 36) if ds.cell(r, 16).value) == 30, "データ: works == 30 rows")
    bad = [str(ds.cell(r, c).value) for r in range(6, 36) for c in (2, 10, 17) if "(架空)" not in str(ds.cell(r, c).value)]
    ok(not bad, "データ: every Title/PropertyName/work title carries '(架空)' " + str(bad[:3]))
    for ws in wb:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    formulas += 1
                    try:
                        v = ev.cell(ws, c.coordinate)
                    except Exception as e:  # noqa: BLE001
                        ok(False, f"[{ws.title}!{c.coordinate}] formula evaluates: {e}")
                        continue
                    if isinstance(v, str) and v == "NG":
                        ok(False, f"[{ws.title}!{c.coordinate}] consistency check is NG")
    ok(formulas > 100, f"formulas evaluated without error: {formulas}")
    checks = [(ws.title, c.coordinate) for ws in wb for row in ws.iter_rows() for c in row
              if isinstance(c.value, str) and c.value.startswith('=IF(') and '"OK"' in c.value]
    ok(len(checks) >= 4, f"consistency-check cells: {len(checks)}")
    ok(all(ev.cell(wb[s], a) == "OK" for s, a in checks), "all consistency checks recompute to OK")
    s = wb["営業"]
    ok(ev.cell(s, "B5") == 30, "営業!B5 customers == 30")
    ok(ev.cell(s, "B6") == 7, "営業!B6 商談中 == 7 (mock distribution)")
    w = wb["工事"]
    ok((ev.cell(w, "B5"), ev.cell(w, "B6"), ev.cell(w, "B7")) == (12, 7, 18), "工事 KPI == 12/7/18 (引き渡し以外/施工中3フェーズ/引き渡し)")
    # v2 を変更していない（このブランチでtracked v2に差分が無い）
    r = subprocess.run(["git", "diff", "--quiet", "origin/main", "--", V2], cwd=ROOT)
    ok(r.returncode == 0, "v2 xlsx unchanged vs origin/main")
    print(f"\n{'ALL PASS' if not fails else 'FAILED: ' + str(len(fails))}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
