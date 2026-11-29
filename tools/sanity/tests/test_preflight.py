"""Offline tests for tools/sanity/preflight_1130.py。ネットワーク不要、標準ライブラリのみ。

各テストは本物のリポジトリから必要最小限を一時ディレクトリへ複製し、そこを壊して PASS/FAIL を確認する
(本物のツリーの状態=サンプル件数など には依存しない)。

Run: python -I tools/sanity/tests/test_preflight.py
"""
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("preflight_1130", ROOT / "tools" / "sanity" / "preflight_1130.py")
pf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pf)

COPY = [
    "provisioning/schema/lists.json",
    "provisioning/views/views.json",
    "docs/go-nogo/EVIDENCE_MATRIX.md",
    "docs/go-nogo/ROLLOUT_CHECKLIST_1130.md",
    "docs/ops/ROLE_USAGE_GUIDE.md",
    "docs/ops/QUICKSTART_FOR_PO.md",
    "docs/dashboard/AREA_APPLY_PROCEDURE_PO_APPROVAL.md",
    "docs/home/HOME_V2_APPLY_PROCEDURE_PO_APPROVAL.md",
    "tools/views/tests/test_formatters.py",
]
COPY_DIRS = ["tools/views/formatters"]


class Tree(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        for rel in COPY:
            self.put(rel, (ROOT / rel).read_bytes())
        for rel in COPY_DIRS:
            shutil.copytree(ROOT / rel, self.root / rel)
        for n in pf.SAMPLE_FILES:
            self.put(f"provisioning/sample/{n}", ("id,name\n" + "".join(f"{i},x\n" for i in range(30))).encode())

    def tearDown(self):
        self._td.cleanup()

    def put(self, rel, data):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))

    def text(self, rel):
        return (self.root / rel).read_text(encoding="utf-8")

    def edit_lists(self, fn):
        p = self.root / "provisioning/schema/lists.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        fn(d)
        p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")

    def field(self, d, lname, col):
        return pf._find_field(d, lname, col)


class ContractHashTests(Tree):
    def test_pass_on_real_repo(self):
        # 本物のリポジトリの lists.json が pin と一致していること(スキーマ変更時は pin 更新が必要)
        self.assertEqual(pf.check_contract_hash(ROOT)[0], "PASS")

    def test_fail_when_schema_changed(self):
        self.edit_lists(lambda d: d["lists"][0]["fields"].pop())
        st, detail, cat = pf.check_contract_hash(self.root)
        self.assertEqual((st, cat), ("FAIL", pf.IMMEDIATE))
        self.assertIn("不一致", detail)

    def test_crlf_does_not_change_hash(self):
        p = self.root / "provisioning/schema/lists.json"
        p.write_bytes(p.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(pf.check_contract_hash(self.root)[0], "PASS")


class SampleRowTests(Tree):
    def test_pass(self):
        self.assertEqual(pf.check_sample_rows(self.root)[0], "PASS")

    def test_fail_on_wrong_count(self):
        self.put("provisioning/sample/customers.csv", "id\n1\n2\n")
        st, detail, cat = pf.check_sample_rows(self.root)
        self.assertEqual((st, cat), ("FAIL", pf.PRE))
        self.assertIn("customers.csv: 2件", detail)

    def test_skip_without_dir(self):
        shutil.rmtree(self.root / "provisioning/sample")
        self.assertEqual(pf.check_sample_rows(self.root)[0], "SKIP")

    def test_expected_count_and_blank_lines(self):
        self.put("provisioning/sample/customers.csv", "id\n1\n\n2\n\n")
        for n in pf.SAMPLE_FILES[1:]:
            self.put(f"provisioning/sample/{n}", "id\n1\n2\n")
        self.assertEqual(pf.check_sample_rows(self.root, expect=2)[0], "PASS")


class EvidenceTests(Tree):
    def test_pass(self):
        self.assertEqual(pf.check_evidence_0a(self.root)[0], "PASS")

    def test_fail_when_section_missing(self):
        t = self.text("docs/go-nogo/EVIDENCE_MATRIX.md").replace("## 0-A.", "## 0-Z.")
        self.put("docs/go-nogo/EVIDENCE_MATRIX.md", t)
        st, _, cat = pf.check_evidence_0a(self.root)
        self.assertEqual((st, cat), ("FAIL", pf.PRE))

    def test_fail_when_v2_not_pass(self):
        lines = [l.replace("**PASS 4/4**", "未確認") if l.startswith("| V2 ") else l
                 for l in self.text("docs/go-nogo/EVIDENCE_MATRIX.md").splitlines()]
        self.put("docs/go-nogo/EVIDENCE_MATRIX.md", "\n".join(lines))
        st, detail, _ = pf.check_evidence_0a(self.root)
        self.assertEqual(st, "FAIL")
        self.assertIn("V2", detail)

    def test_fail_on_placeholder(self):
        t = self.text("docs/go-nogo/EVIDENCE_MATRIX.md").replace("| V6 |", "| TBD V6 |", 1)
        self.put("docs/go-nogo/EVIDENCE_MATRIX.md", t)
        self.assertEqual(pf.check_evidence_0a(self.root)[0], "FAIL")


class DocsTests(Tree):
    def test_pass(self):
        self.assertEqual(pf.check_docs_exist(self.root)[0], "PASS")

    def test_fail_when_missing(self):
        (self.root / "docs/ops/QUICKSTART_FOR_PO.md").unlink()
        st, detail, cat = pf.check_docs_exist(self.root)
        self.assertEqual((st, cat), ("FAIL", pf.IMMEDIATE))
        self.assertIn("QUICKSTART_FOR_PO.md", detail)


class ApplyProcedureTests(Tree):
    NAME = "docs/dashboard/AREA_APPLY_PROCEDURE_PO_APPROVAL.md"

    def test_pass(self):
        self.assertEqual(pf.check_apply_procedures(self.root)[0], "PASS")

    def test_fail_without_rollback(self):
        self.put(self.NAME, "# t\n## 0. 承認ゲート\nx\n")
        st, detail, cat = pf.check_apply_procedures(self.root)
        self.assertEqual((st, cat), ("FAIL", pf.PRE))
        self.assertIn("ロールバック無し", detail)

    def test_fail_without_approval_is_pending(self):
        self.put(self.NAME, "# t\n## 6. ロールバック\nx\n")
        st, _, cat = pf.check_apply_procedures(self.root)
        self.assertEqual((st, cat), ("FAIL", pf.PENDING))

    def test_skip_without_files(self):
        (self.root / self.NAME).unlink()
        (self.root / "docs/home/HOME_V2_APPLY_PROCEDURE_PO_APPROVAL.md").unlink()
        self.assertEqual(pf.check_apply_procedures(self.root)[0], "SKIP")


class FormatterTests(Tree):
    def test_pass(self):
        self.assertEqual(pf.check_formatters(self.root)[0], "PASS")

    def test_fail_on_schema_violation(self):
        p = self.root / "tools/views/formatters/work_status.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        d["elmType"] = "script"
        p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        st, detail, _ = pf.check_formatters(self.root)
        self.assertEqual(st, "FAIL")
        self.assertIn("work_status.json", detail)

    def test_fail_on_choice_mismatch(self):
        p = self.root / "tools/views/formatters/work_status.json"
        p.write_text(p.read_text(encoding="utf-8").replace("図面確定", "図面確定X"), encoding="utf-8")
        st, detail, _ = pf.check_formatters(self.root)
        self.assertEqual(st, "FAIL")
        self.assertIn("不一致", detail)

    def test_fail_when_target_missing(self):
        (self.root / "tools/views/formatters/customer_status.json").unlink()
        self.assertEqual(pf.check_formatters(self.root)[0], "FAIL")

    def test_skip_without_dir(self):
        shutil.rmtree(self.root / "tools/views/formatters")
        self.assertEqual(pf.check_formatters(self.root)[0], "SKIP")


class SecretTests(Tree):
    def test_pass(self):
        self.assertEqual(pf.check_no_secrets(self.root)[0], "PASS")

    def test_fail_on_env_and_credentials(self):
        self.put(".env", "X=1")
        self.put("tools/x/credentials.json", "{}")
        st, detail, cat = pf.check_no_secrets(self.root)
        self.assertEqual((st, cat), ("FAIL", pf.IMMEDIATE))
        self.assertIn(".env", detail)
        self.assertIn("credentials.json", detail)

    def test_example_files_allowed(self):
        self.put(".env.example", "X=")
        self.assertEqual(pf.check_no_secrets(self.root)[0], "PASS")

    def test_fail_on_key_file(self):
        self.put("certs/site.pfx", "x")
        self.assertEqual(pf.check_no_secrets(self.root)[0], "FAIL")


class ColumnTests(Tree):
    def test_pass(self):
        self.assertEqual(pf.check_pr_columns(self.root)[0], "PASS")

    def test_fail_when_column_missing(self):
        def rm(d):
            fs = [l for l in d["lists"] if l["internalName"] == "WorkHistory"][0]["fields"]
            fs[:] = [f for f in fs if f["internalName"] != "ContractStatus"]
        self.edit_lists(rm)
        st, detail, cat = pf.check_pr_columns(self.root)
        self.assertEqual((st, cat), ("FAIL", pf.IMMEDIATE))
        self.assertIn("ContractStatus: 無し", detail)

    def test_fail_on_choice_and_index_drift(self):
        def drift(d):
            self.field(d, "WorkHistory", "OpportunityPhase")["choices"].append("保留")
            self.field(d, "WorkHistory", "PlannerName")["indexed"] = False
        self.edit_lists(drift)
        detail = pf.check_pr_columns(self.root)[1]
        self.assertIn("OpportunityPhase: 選択肢不一致", detail)
        self.assertIn("PlannerName: indexed 不一致", detail)


class RunnerTests(Tree):
    def test_run_all_shape_and_summary(self):
        (self.root / "docs/ops/QUICKSTART_FOR_PO.md").unlink()
        self.put("provisioning/sample/customers.csv", "id\n1\n")
        rs = pf.run_all(self.root)
        self.assertEqual([r.id for r in rs], [f"C{i}" for i in range(1, 9)])
        self.assertTrue(all(r.status in ("PASS", "FAIL", "SKIP") for r in rs))
        s = pf.summarize(rs)
        self.assertEqual(s["fail"], 2)
        self.assertEqual(len(s["failures"][pf.IMMEDIATE]), 1)
        self.assertEqual(len(s["failures"][pf.PRE]), 1)

    def test_main_json_and_exit_code(self):
        import contextlib
        import io
        buf = io.StringIO()
        out = self.root / "report.md"
        with contextlib.redirect_stdout(buf):
            rc = pf.main(["--root", str(self.root), "--json", "--md", str(out)])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["summary"]["fail"], 0)
        self.assertEqual(len(data["results"]), 8)
        self.assertIn("| C1 |", out.read_text(encoding="utf-8"))

    def test_main_nonzero_on_fail(self):
        import contextlib
        import io
        self.put(".env", "X=1")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(pf.main(["--root", str(self.root)]), 1)


if __name__ == "__main__":
    unittest.main()
