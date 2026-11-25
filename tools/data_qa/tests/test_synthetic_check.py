"""tools/data_qa/synthetic_check.py の単体テスト(オフライン・標準ライブラリのみ)。

Run: python -I tools/data_qa/tests/test_synthetic_check.py
"""
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("synthetic_check", ROOT / "tools" / "data_qa" / "synthetic_check.py")
SC = importlib.util.module_from_spec(_spec)
sys.modules["synthetic_check"] = SC
_spec.loader.exec_module(SC)

CUST_HEAD = "Title,CustomerId,SalesRep,Area,RegisteredOn,LastContactNote\n"


def codes(rep):
    return [f["code"] for f in rep["findings"]]


class CheckTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.dir = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def csv(self, body, head=CUST_HEAD, name="customers.csv"):
        p = self.dir / name
        p.write_text("﻿" + head + body, encoding="utf-8")
        return str(p)

    def run_rows(self, body, **kw):
        return SC.run([self.csv(body)], **kw)

    def test_clean_row_is_ok(self):
        rep = self.run_rows("山田 太郎(架空),C1001,佐藤花子,魚津市,2024-04-01,\n")
        self.assertEqual(rep["status"], "OK")
        self.assertEqual(rep["counts"]["dummy_name_hits"], 2)

    def test_real_public_figure_name_is_error(self):
        rep = self.run_rows("安倍 晋三(架空),C1001,佐藤花子,魚津市,2024-04-01,\n")
        self.assertIn("NAME_REAL", codes(rep))
        self.assertEqual(rep["status"], "ERROR")

    def test_real_name_in_staff_column_is_error(self):
        rep = self.run_rows("山田 太郎(架空),C1001,岸田文雄,魚津市,2024-04-01,\n")
        self.assertIn("NAME_REAL", codes(rep))

    def test_name_without_fiction_mark_warns(self):
        rep = self.run_rows("土屋 智子,C1001,佐藤花子,魚津市,2024-04-01,\n")
        self.assertIn("NAME_NO_MARK", codes(rep))
        self.assertEqual(rep["status"], "WARN")

    def test_real_format_phone_is_error(self):
        rep = self.run_rows("山田 太郎(架空),C1001,佐藤花子,魚津市,2024-04-01,連絡先 0765-22-1234\n")
        self.assertIn("PHONE_REAL_FORMAT", codes(rep))

    def test_dummy_phone_is_ok(self):
        rep = self.run_rows("山田 太郎(架空),C1001,佐藤花子,魚津市,2024-04-01,090-0000-0000\n")
        self.assertNotIn("PHONE_REAL_FORMAT", codes(rep))
        self.assertEqual(rep["counts"]["dummy_phone"], 1)

    def test_mobile_without_hyphen_is_error(self):
        rep = self.run_rows("山田 太郎(架空),C1001,佐藤花子,魚津市,2024-04-01,09087654321\n")
        self.assertIn("PHONE_REAL_FORMAT", codes(rep))

    def test_real_domain_email_is_error(self):
        rep = self.run_rows("山田 太郎(架空),C1001,佐藤花子,魚津市,2024-04-01,taro@gmail.com\n")
        self.assertIn("EMAIL_REAL_DOMAIN", codes(rep))

    def test_reserved_domain_email_is_ok(self):
        rep = self.run_rows("山田 太郎(架空),C1001,佐藤花子,魚津市,2024-04-01,taro@example.com\n")
        self.assertEqual(rep["status"], "OK")
        self.assertEqual(rep["counts"]["dummy_email"], 1)

    def test_mynumber_checkdigit_valid_is_error(self):
        # 先頭11桁 12345678901 のチェックデジットを算式から求める
        base = "12345678901"
        for d in "0123456789":
            if SC.mynumber_valid(base + d):
                valid = base + d
                break
        rep = self.run_rows(f"山田 太郎(架空),C1001,佐藤花子,魚津市,2024-04-01,{valid}\n")
        self.assertIn("MYNUMBER_VALID", codes(rep))

    def test_mynumber_shape_only_warns(self):
        base = "12345678901"
        invalid = next(base + d for d in "0123456789" if not SC.mynumber_valid(base + d))
        rep = self.run_rows(f"山田 太郎(架空),C1001,佐藤花子,魚津市,2024-04-01,{invalid}\n")
        self.assertIn("MYNUMBER_SHAPE", codes(rep))
        self.assertNotIn("MYNUMBER_VALID", codes(rep))

    def test_unknown_area_warns(self):
        rep = self.run_rows("山田 太郎(架空),C1001,佐藤花子,札幌市,2024-04-01,\n")
        self.assertIn("ADDR_UNKNOWN_AREA", codes(rep))

    def test_detailed_real_address_warns_but_fictional_town_ok(self):
        bad = self.run_rows("山田 太郎(架空),C1001,佐藤花子,魚津市本町1丁目2-3,2024-04-01,\n")
        self.assertIn("ADDR_DETAIL_REAL", codes(bad))
        ok = self.run_rows("山田 太郎(架空),C1001,佐藤花子,魚津市架空町1丁目,2024-04-01,\n")
        self.assertNotIn("ADDR_DETAIL_REAL", codes(ok))

    def test_extreme_dates_warn(self):
        old = self.run_rows("山田 太郎(架空),C1001,佐藤花子,魚津市,1985-01-01,\n")
        new = self.run_rows("山田 太郎(架空),C1001,佐藤花子,魚津市,2031-01-01,\n")
        self.assertIn("DATE_EXTREME", codes(old))
        self.assertIn("DATE_EXTREME", codes(new))

    def test_invalid_date_is_error(self):
        rep = self.run_rows("山田 太郎(架空),C1001,佐藤花子,魚津市,2024-02-30,\n")
        self.assertIn("DATE_INVALID", codes(rep))

    def test_bad_date_format_in_date_column_is_error(self):
        rep = self.run_rows("山田 太郎(架空),C1001,佐藤花子,魚津市,2024/04/01,\n")
        self.assertIn("DATE_FORMAT", codes(rep))

    def test_duplicate_id_is_error(self):
        rep = self.run_rows("山田 太郎(架空),C1001,佐藤花子,魚津市,2024-04-01,\n"
                            "田中 花子(架空),C1001,佐藤花子,魚津市,2024-04-01,\n")
        self.assertEqual(codes(rep).count("ID_DUPLICATE"), 2)

    def test_id_gap_is_info_by_default_and_warning_with_flag(self):
        body = ("山田 太郎(架空),C1001,佐藤花子,魚津市,2024-04-01,\n"
                "田中 花子(架空),C1003,佐藤花子,魚津市,2024-04-01,\n")
        self.assertEqual(self.run_rows(body)["status"], "OK")
        rep = self.run_rows(body, check_gaps=True)
        self.assertIn("ID_GAP", codes(rep))

    def test_dangling_reference_is_error(self):
        c = self.csv("山田 太郎(架空),C1001,佐藤花子,魚津市,2024-04-01,\n")
        p = self.csv("物件1(架空),B0001,C9999,C9999\n", "Title,PropertyId,Customer,CustomerCode\n",
                     "properties.csv")
        rep = SC.run([c, p])
        self.assertIn("ID_DANGLING", codes(rep))

    def test_strict_turns_warning_into_error(self):
        body = "土屋 智子,C1001,佐藤花子,魚津市,2024-04-01,\n"
        self.assertEqual(self.run_rows(body)["status"], "WARN")
        self.assertEqual(self.run_rows(body, strict=True)["status"], "ERROR")

    def test_whitelist_suppresses_finding(self):
        wl = self.dir / "wl.txt"
        wl.write_text("# 誤検出\nADDR_UNKNOWN_AREA=札幌市\n", encoding="utf-8")
        rep = self.run_rows("山田 太郎(架空),C1001,佐藤花子,札幌市,2024-04-01,\n", whitelist=str(wl))
        self.assertEqual(rep["status"], "OK")
        self.assertEqual(rep["counts"]["whitelisted"], 1)

    def test_mynumber_checkdigit_algorithm_known_value(self):
        # 算式の自己検証: 検証関数が受理する12桁は11桁につきちょうど1つ
        base = "98765432109"
        self.assertEqual(sum(SC.mynumber_valid(base + d) for d in "0123456789"), 1)

    def test_real_sample_is_error_free(self):
        rep = SC.run([str(ROOT / "provisioning" / "sample" / n) for n in SC.DEFAULT_CSVS], strict=True)
        self.assertEqual(rep["status"], "OK", rep["findings"])
        self.assertEqual(rep["counts"]["rows"], 90)


class CliTests(unittest.TestCase):
    def call(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = SC.main(argv)
        return rc, out.getvalue()

    def test_default_run_json(self):
        rc, out = self.call(["--json", "--strict"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["status"], "OK")

    def test_markdown_output(self):
        rc, out = self.call(["--md"])
        self.assertEqual(rc, 0)
        self.assertIn("架空性検証レポート", out)

    def test_missing_file_exit_2(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc, _ = self.call(["no_such.csv"])
        self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
