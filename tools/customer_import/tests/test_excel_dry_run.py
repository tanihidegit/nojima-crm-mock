import tempfile
import unittest
import zipfile
from pathlib import Path

from tools.customer_import import excel_dry_run as dry


def make_xlsx(path, rows=None, sheet=True):
    rows = rows if rows is not None else [
        ["氏名", "住所", "営業", "完成年月日"],
        ["架空  太郎", "富山市架空町1-2", "営業架空", "2024-01"],
        ["架空 太郎", "魚津市架空町3-4", "", ""],
        ["", "未知県未知町9-9", "担当架空", ""],
        ["架空株式会社", "滑川市仮想町5", "営業架空", ""],
        ["別架空花子", "", "営業架空", "2025-03"],
    ]
    def row_xml(number, values):
        cells = []
        for col, value in enumerate(values, 1):
            name = ""
            n = col
            while n:
                n, rem = divmod(n - 1, 26)
                name = chr(65 + rem) + name
            if value:
                safe = (value.replace("&", "&amp;").replace("<", "&lt;").replace(
                    ">", "&gt;").replace('"', "&quot;"))
                cells.append(f'<c r="{name}{number}" t="inlineStr"><is><t>{safe}</t></is></c>')
        return f'<row r="{number}">{"".join(cells)}</row>'
    sheet_xml = '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
    sheet_xml += row_xml(2, ["営業", "営業"])
    for n, vals in enumerate(rows, 3):
        sheet_xml += row_xml(n, vals)
    sheet_xml += "</sheetData></worksheet>"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>' +
                   (f'<sheet name="{dry.SHEET}" sheetId="1" r:id="rId1"/>' if sheet else '<sheet name="Other" sheetId="1" r:id="rId1"/>') + '</sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="worksheet"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", sheet_xml)


class ExcelDryRunTests(unittest.TestCase):
    def workbook(self, **kwargs):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "synthetic.xlsx"
        make_xlsx(path, **kwargs)
        return path

    def test_valid_workbook_aggregates_expected_mapping(self):
        path = self.workbook()
        report = dry.transform(path)
        self.assertEqual(report["rows"], 5)
        self.assertEqual(report["convertible"], 2)
        self.assertEqual(report["needs_review"], 2)
        self.assertEqual(report["quarantined"], 1)
        self.assertEqual(report["duplicate_candidates"], 1)
        self.assertEqual(report["municipality_counts"], {"富山市": 1, "滑川市": 1, "魚津市": 1})
        self.assertEqual(report["area_blank"], 1)
        self.assertEqual(report["area_unextractable"], 1)
        self.assertEqual(report["corporate_candidates"], 1)
        self.assertEqual(report["salesrep_filled"], 4)
        self.assertEqual(report["completion_filled"], 2)
        self.assertEqual(dry.IMPORT_VERSION, 1)
        self.assertIn("CustomerId", report["fields_checked"])
        rows = dry._read_rows(path)
        columns = dry._headers(rows)
        candidate = dry._convert_row(dict(rows)[4], columns)
        self.assertEqual(candidate["Title"], "架空  太郎")
        self.assertEqual(candidate["NameNormalized"], "架空 太郎")
        self.assertEqual(candidate["Area"], "富山市")
        self.assertEqual(candidate["SalesRep"], "営業架空")
        self.assertTrue(candidate["CustomerId"].startswith("XW1-"))
        self.assertEqual(candidate["ImportVersion"], 1)

    def test_missing_header_fails_closed(self):
        with self.assertRaises(dry.WorkbookError):
            dry.transform(self.workbook(rows=[["名前", "住所", "営業"]]))

    def test_missing_sheet_fails_closed(self):
        with self.assertRaisesRegex(dry.WorkbookError, "SHEET_MISSING"):
            dry.transform(self.workbook(sheet=False))

    def test_blank_name_and_unknown_area_are_classified(self):
        report = dry.transform(self.workbook())
        self.assertEqual(report["quarantined"], 1)
        self.assertEqual(report["area_unextractable"], 1)
        self.assertEqual(report["area_blank"], 1)
        self.assertIn("NAME_EMPTY", report["error_codes"])
        self.assertIn("AREA_EMPTY", report["error_codes"])

    def test_county_name_omission_aliases_normalize_to_canonical_names(self):
        cases = {
            "上市町": "中新川郡上市町", "立山町": "中新川郡立山町",
            "舟橋村": "中新川郡舟橋村", "入善町": "下新川郡入善町",
            "朝日町": "下新川郡朝日町",
        }
        for alias, canonical in cases.items():
            with self.subTest(alias=alias):
                self.assertEqual(dry._area("富山県" + alias + "架空番地"), canonical)
        self.assertEqual(dry._area("上市町から中新川郡立山町"), "中新川郡立山町")

    def test_summary_has_no_synthetic_pii_or_full_address(self):
        report = dry.transform(self.workbook())
        output = dry.render(report, "json")
        for secret in ("架空  太郎", "架空 太郎", "架空町1-2", "営業架空", "担当架空", "2024-01", "2025-03", "5-9"):
            self.assertNotIn(secret, output)


if __name__ == "__main__":
    unittest.main()
