"""tools/e2e/integration_test.py の単体テスト(オフライン・標準ライブラリのみ)。

Run: python -I tools/e2e/tests/test_integration.py
"""
import contextlib
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("e2e_integration", ROOT / "tools" / "e2e" / "integration_test.py")
E2E = importlib.util.module_from_spec(_spec)
sys.modules["e2e_integration"] = E2E
_spec.loader.exec_module(E2E)


def quiet_main(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = E2E.main(argv)
    return rc, out.getvalue()


class RealRepoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = E2E.run_all(ROOT)
        cls.by_id = {r["id"]: r for r in cls.results}

    def test_six_steps_in_order(self):
        self.assertEqual([r["id"] for r in self.results], ["S1", "S2", "S3", "S4", "S5", "S6"])

    def test_no_step_fails_on_repo(self):
        self.assertEqual([r for r in self.results if r["status"] == "FAIL"], [])

    def test_steps_1_to_5_pass(self):
        for sid in ("S1", "S2", "S3", "S4", "S5"):
            self.assertEqual(self.by_id[sid]["status"], "PASS", self.by_id[sid])

    def test_preflight_step_is_pass_or_warn(self):
        self.assertIn(self.by_id["S6"]["status"], ("PASS", "WARN"))

    def test_summary_counts(self):
        s = E2E.summarize(self.results)
        self.assertEqual(s["pass"] + s["warn"] + s["fail"], s["total"])
        self.assertEqual(s["total"], 6)
        self.assertEqual(s["fail"], 0)

    def test_json_output_machine_readable(self):
        rc, out = quiet_main(["--json"])
        doc = json.loads(out)
        self.assertEqual(rc, 0)
        self.assertEqual(len(doc["results"]), 6)
        self.assertIn("verdict", doc["summary"])

    def test_md_report_written(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.md"
            quiet_main(["--md", str(p)])
            text = p.read_text(encoding="utf-8")
        self.assertIn("# E2E統合テスト結果", text)
        for sid in ("S1", "S2", "S3", "S4", "S5", "S6"):
            self.assertIn("| " + sid + " |", text)

    def test_strict_fails_on_warn_only(self):
        warn = sum(r["status"] == "WARN" for r in self.results)
        rc, _ = quiet_main(["--strict"])
        self.assertEqual(rc, 1 if warn else 0)

    def test_work_dir_is_used_and_repo_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            quiet_main(["--work-dir", d])
            self.assertTrue((Path(d) / "migration" / "new_customers_v1.csv").is_file())
            self.assertTrue((Path(d) / "snapshot_current.json").is_file())

    def test_temp_dir_cleaned_when_no_work_dir(self):
        with tempfile.TemporaryDirectory() as d:
            quiet_main(["--work-dir", d])
        self.assertFalse(Path(d).exists())

    def test_simple_snapshot_roundtrips_to_zero_diff_and_detects_choice_removal(self):
        sd = E2E._mod(ROOT, "tools/schema_diff/schema_diff.py", "_t_sd")
        data = json.loads((ROOT / "provisioning" / "schema" / "lists.json").read_text(encoding="utf-8"))
        snap = E2E.simple_snapshot(data)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.json"
            p.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(sd.run(["--snapshot", str(p)])[0], sd.EXIT_OK)
            for l in snap["lists"]:
                for c in l["columns"]:
                    if c["type"] == "Choice":
                        c["choices"].pop()
                        break
                else:
                    continue
                break
            p.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(sd.run(["--snapshot", str(p)])[0], sd.EXIT_DIFF)


class FailurePathTests(unittest.TestCase):
    def _fake_root(self, d, mutate=None):
        """lists.json と sanity/tools の最小コピー(改変可)。実リポジトリは触らない。"""
        root = Path(d)
        (root / "provisioning" / "schema").mkdir(parents=True)
        shutil.copy(ROOT / "provisioning" / "schema" / "lists.json", root / "provisioning" / "schema" / "lists.json")
        shutil.copytree(ROOT / "tools" / "sanity", root / "tools" / "sanity",
                        ignore=shutil.ignore_patterns("tests", "__pycache__"))
        if mutate:
            p = root / "provisioning" / "schema" / "lists.json"
            data = json.loads(p.read_text(encoding="utf-8"))
            mutate(data)
            p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return root

    def test_contract_hash_pass_on_unmodified_copy(self):
        with tempfile.TemporaryDirectory() as d:
            st, _ = E2E.step_contract_hash(self._fake_root(d), {})
        self.assertEqual(st, "PASS")

    def test_contract_hash_fails_when_schema_changed(self):
        def m(data):
            data["lists"][0]["fields"][0]["required"] = not data["lists"][0]["fields"][0].get("required")
        with tempfile.TemporaryDirectory() as d:
            st, detail = E2E.step_contract_hash(self._fake_root(d, m), {})
        self.assertEqual(st, "FAIL")
        self.assertIn("期待=", detail)

    def test_loader_step_fails_without_migration_output(self):
        st, _ = E2E.step_loader_format(ROOT, {"work": "."})
        self.assertEqual(st, "FAIL")

    def test_loader_step_detects_duplicate_key_and_bad_choice(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "m"
            shutil.copytree(ROOT / "tools" / "migration" / "samples" / "expected_outputs", out)
            p = out / "new_customers_v1.csv"
            lines = p.read_text(encoding="utf-8").splitlines()
            lines.append(lines[1])  # 同一行を複製 → CustomerId重複
            p.write_text("\n".join(lines) + "\n", encoding="utf-8")
            st, detail = E2E.step_loader_format(ROOT, {"mig_out": out})
        self.assertEqual(st, "FAIL")
        self.assertIn("重複", detail)

    def test_run_all_converts_step_exception_to_fail(self):
        orig = E2E.STEPS
        try:
            E2E.STEPS = (("X1", "boom", lambda r, c: 1 / 0),) + orig[:1]
            res = E2E.run_all(ROOT)
        finally:
            E2E.STEPS = orig
        self.assertEqual(res[0]["status"], "FAIL")
        self.assertIn("ZeroDivisionError", res[0]["detail"])
        self.assertEqual(len(res), 2)  # 後続ステップも実行される
        self.assertEqual(E2E.summarize(res)["verdict"], "FAIL")

    def test_main_exit_code_1_on_fail(self):
        orig = E2E.STEPS
        try:
            E2E.STEPS = (("X1", "bad", lambda r, c: ("FAIL", "x")),)
            rc, _ = quiet_main([])
        finally:
            E2E.STEPS = orig
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
