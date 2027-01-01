"""Offline tests for tools/views/formatters (列書式JSON)。ネットワーク・SharePoint 不要、標準ライブラリのみ。

Run: python -I tools/views/tests/test_formatters.py
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FDIR = ROOT / "tools" / "views" / "formatters"
SCHEMA = json.loads((FDIR / "column-formatting.subset.schema.json").read_text(encoding="utf-8"))
LISTS = json.loads((ROOT / "provisioning" / "schema" / "lists.json").read_text(encoding="utf-8"))
VIEWS = json.loads((ROOT / "provisioning" / "views" / "views.json").read_text(encoding="utf-8"))

# ファイル -> (リスト, 列)
TARGETS = {
    "customer_status.json": ("CustomersV1", "CustomerStatus"),
    "work_status.json": ("WorkHistory", "WorkStatus"),
    "opportunity_phase.json": ("WorkHistory", "OpportunityPhase"),
}
PAIR = re.compile(r"@currentField == '([^']+)', '(#[0-9A-Fa-f]{6})'")
FALLBACK = re.compile(r"'(#[0-9A-Fa-f]{6})'\)+$")


def check(schema, v, path="$"):
    """JSON Schema の部分集合(type/const/enum/pattern/required/properties/additionalProperties)。"""
    errs = []
    if "const" in schema and v != schema["const"]:
        errs.append(f"{path}: const")
    if "enum" in schema and v not in schema["enum"]:
        errs.append(f"{path}: enum")
    t = schema.get("type")
    if t == "string" and not isinstance(v, str):
        return errs + [f"{path}: not string"]
    if t == "object" and not isinstance(v, dict):
        return errs + [f"{path}: not object"]
    if isinstance(v, str) and "pattern" in schema and not re.search(schema["pattern"], v):
        errs.append(f"{path}: pattern")
    if isinstance(v, dict):
        for k in schema.get("required", []):
            if k not in v:
                errs.append(f"{path}: missing {k}")
        props = schema.get("properties", {})
        ap = schema.get("additionalProperties", True)
        for k, val in v.items():
            if k in props:
                errs += check(props[k], val, f"{path}.{k}")
            elif ap is False:
                errs.append(f"{path}: unexpected {k}")
            elif isinstance(ap, dict):
                errs += check(ap, val, f"{path}.{k}")
    return errs


def load(name):
    return json.loads((FDIR / name).read_text(encoding="utf-8"))


def lum(hexc):
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def choices(lname, col):
    for l in LISTS["lists"]:
        if l.get("name") == lname or l.get("internalName") == lname:
            for f in l["fields"]:
                if f["internalName"] == col:
                    return f["choices"]
    raise AssertionError(f"{lname}.{col} not in schema")


def palette(doc):
    bg = doc["style"]["background-color"]
    fg = doc["style"]["color"]
    return dict(PAIR.findall(bg)), dict(PAIR.findall(fg)), FALLBACK.search(bg).group(1), FALLBACK.search(fg).group(1)


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


class FormatterTests(unittest.TestCase):
    def test_all_files_covered(self):
        found = {p.name for p in FDIR.glob("*.json") if not p.name.endswith(".schema.json")}
        self.assertEqual(found, set(TARGETS))

    def test_schema_conformance(self):
        for name in TARGETS:
            with self.subTest(name):
                self.assertEqual(check(SCHEMA, load(name)), [])

    def test_schema_rejects_bad(self):
        bad = load("work_status.json")
        bad["elmType"] = "script"
        self.assertTrue(check(SCHEMA, bad))
        bad = load("work_status.json")
        bad["extra"] = 1
        self.assertTrue(check(SCHEMA, bad))

    def test_no_icons_and_text_present(self):
        for name in TARGETS:
            with self.subTest(name):
                doc = load(name)
                self.assertNotIn("iconName", json.dumps(doc))
                self.assertNotIn("children", doc)
                self.assertEqual(doc["txtContent"], "@currentField")

    def test_covers_exactly_the_schema_choices(self):
        for name, (lname, col) in TARGETS.items():
            with self.subTest(name):
                bg, fg, _, _ = palette(load(name))
                want = choices(lname, col)
                self.assertEqual(sorted(bg), sorted(want))
                self.assertEqual(sorted(fg), sorted(want))

    def test_wcag_aa_contrast(self):
        for name in TARGETS:
            with self.subTest(name):
                bg, fg, fbg, ffg = palette(load(name))
                for k in bg:
                    self.assertGreaterEqual(contrast(bg[k], fg[k]), 4.5, f"{name}:{k}")
                self.assertGreaterEqual(contrast(fbg, ffg), 4.5, f"{name}:fallback")

    def test_contrast_helper(self):
        self.assertAlmostEqual(contrast("#000000", "#FFFFFF"), 21.0, places=1)
        self.assertLess(contrast("#FFFF00", "#FFFFFF"), 4.5)

    def test_colors_distinct_within_file(self):
        for name in ("customer_status.json", "opportunity_phase.json"):
            with self.subTest(name):
                bg = palette(load(name))[0]
                self.assertEqual(len(set(bg.values())), len(bg))

    def test_requested_hues(self):
        cs = palette(load("customer_status.json"))[0]
        self.assertGreater(rgb(cs["見込み"])[2], rgb(cs["見込み"])[0])  # 青
        self.assertGreater(rgb(cs["OB"])[1], rgb(cs["OB"])[0])  # 緑
        self.assertGreater(rgb(cs["商談中"])[0], rgb(cs["商談中"])[2])  # 橙
        self.assertLess(max(rgb(cs["小口のみ"])) - min(rgb(cs["小口のみ"])), 8)  # 灰
        ws = palette(load("work_status.json"))[0]
        for k in ("デザイナー打合せ開始", "図面確定", "建築確認申請許可済み", "デザイナー打合せ完了", "発注会完了"):
            self.assertEqual(ws[k], cs["小口のみ"])  # 灰(着工前の5フェーズ)
        for k in ("着工", "上棟", "大工完了"):
            self.assertEqual(ws[k], cs["商談中"])  # 橙(施工中の3フェーズ)
        self.assertEqual(ws["引き渡し"], cs["OB"])  # 緑

    def test_no_view_name_collision_and_views_untouched(self):
        names = {v["name"] for l in VIEWS["lists"] for v in l["views"]}
        existing_files = {Path(c["file"]).name for c in VIEWS["columnFormatting"]}
        existing_files |= {Path(c["file"]).name for c in VIEWS.get("viewFormatting", [])}
        for name in TARGETS:
            with self.subTest(name):
                doc = json.dumps(load(name), ensure_ascii=False)
                for key in ("ViewFields", "Query", "viewName", "RowLimit"):
                    self.assertNotIn(key, doc)
                self.assertNotIn(Path(name).stem, names)
                self.assertNotIn(name, existing_files)
        # views.json は既存28件に新規5リストのビュー12件、Vendors工種区分ボード、PropertyInspection点検予定ボードを追加・列書式10件・ボード書式6件
        self.assertEqual(len(VIEWS["columnFormatting"]), 10)
        after_service_formatter = next(
            item for item in VIEWS["columnFormatting"]
            if item["list"] == "AfterService" and item["appliesToColumn"] == "AfterServiceId"
        )
        self.assertEqual("column_formatting/AfterService.AfterServiceId.column.json", after_service_formatter["file"])
        self.assertEqual(len(VIEWS.get("viewFormatting", [])), 6)
        self.assertIn("要補完Payments", names)
        # 45 + 「全件表示(アーカイブ含む)」(WorkHistory/Opportunities同名のため集合では1件) + 「引渡し年度別」
        self.assertEqual(len(names), 47)


if __name__ == "__main__":
    unittest.main()
