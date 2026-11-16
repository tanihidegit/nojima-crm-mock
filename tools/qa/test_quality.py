#!/usr/bin/env python3
"""Proves check_quality detects injected defects and passes a clean set.

  python -I tools/qa/test_quality.py
Uses a temp directory; writes nothing into the repo.
"""
import csv
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_quality as cq  # noqa: E402
import gen_synthetic as gs  # noqa: E402

N = 1000
SEED = 14

# manifest code -> (finding code, exact count comparison?)
EXPECT = ["MISSING_ID", "MISSING_NAME", "BAD_DATE", "DUP_ID", "DUP_CUSTOMER", "DATE_ORDER",
          "ORPHAN_DEAL_CUSTOMER", "ORPHAN_CONTRACT_DEAL", "ORPHAN_PROJECT_CONTRACT", "ORPHAN_TODO"]


class QualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        _, cls.manifest, cls.summary = gs.generate(base / "defect", N, SEED, clean=False)
        gs.generate(base / "clean", N, SEED, clean=True)
        cls.defect = cq.summarize(cq.run_checks(cq.load(base / "defect")))
        cls.clean_findings = cq.run_checks(cq.load(base / "clean"))
        cls.base = base

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_deterministic(self):
        a, b = Path(self.tmp.name) / "r1", Path(self.tmp.name) / "r2"
        gs.generate(a, 200, 5)
        gs.generate(b, 200, 5)
        for f in ("customers.csv", "deals.csv", "todos.csv"):
            self.assertEqual((a / f).read_bytes(), (b / f).read_bytes())

    def test_scale_and_status_mix(self):
        with open(self.base / "clean" / "customers.csv", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), N)
        mix = {s: sum(r["顧客状況"] == s for r in rows) for s in ("OB", "商談中", "見込み", "小口のみ")}
        self.assertTrue(all(v > 50 for v in mix.values()), mix)
        self.assertTrue(all("(架空)" in r["顧客名"] for r in rows))

    def test_clean_set_passes(self):
        self.assertEqual(self.clean_findings, [])

    def test_every_injected_defect_category_detected(self):
        for code in EXPECT:
            injected = len(self.manifest[code])
            self.assertGreater(injected, 0, code)
            self.assertEqual(self.defect.get(code, 0), injected,
                             "%s injected=%d detected=%d" % (code, injected, self.defect.get(code, 0)))

    def test_no_unexpected_finding_codes(self):
        self.assertEqual(set(self.defect) - set(EXPECT), set())

    def test_exit_codes(self):
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cq.main(["x", str(self.base / "clean")]), 0)
            self.assertEqual(cq.main(["x", str(self.base / "defect")]), 1)

    def test_committed_sample_is_small_and_clean(self):
        d = HERE / "sample"
        total = 0
        for f in d.glob("*.csv"):
            with open(f, encoding="utf-8-sig") as fh:
                total += len(list(csv.reader(fh))) - 1
        self.assertLessEqual(total, 20)
        self.assertEqual(cq.run_checks(cq.load(d)), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
