import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import uuid

# リポジトリルートを __file__ から算出
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class DependencyMissing(Exception):
    """外部 PR への依存ファイルが見つからない場合の例外。"""
    pass


class FakeProcess:
    """テスト用の擬似サブプロセス実行結果。"""
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


def load_dependency_file(rel_path, ref, pr, root=ROOT, git_runner=None):
    """
    外部 PR 依存ファイルの内容を取得するヘルパー関数。
    1. root 配下のワーキングツリーにファイルが存在すればそれを読み込む。
    2. 存在しなければ、git -C root show REF:PATH を実行して取得する。
    取得できない場合は DependencyMissing を発生させる。
    """
    local_path = os.path.join(root, rel_path)
    if os.path.isfile(local_path):
        with open(local_path, "r", encoding="utf-8") as f:
            return f.read()

    # POSIX スラッシュで git show 引数を構築
    git_path = rel_path.replace("\\", "/")
    cmd = ["git", "-C", root, "show", f"{ref}:{git_path}"]

    if git_runner is None:
        def default_git_runner(c, timeout=30):
            return subprocess.run(
                c,
                capture_output=True,
                text=True,
                timeout=timeout,
                encoding="utf-8",
            )
        git_runner = default_git_runner

    try:
        proc = git_runner(cmd, timeout=30)
    except subprocess.TimeoutExpired:
        raise DependencyMissing(
            f"PR {pr} (ref '{ref}') dependency '{rel_path}' timed out after 30s while running git show '{ref}:{git_path}'. "
            "Please run 'git fetch origin'."
        )
    except OSError as e:
        raise DependencyMissing(
            f"PR {pr} (ref '{ref}') dependency '{rel_path}' could not be fetched due to OS error: {e}. "
            "Please run 'git fetch origin'."
        )

    if proc.returncode != 0:
        err = proc.stderr.strip() if proc.stderr else f"returncode {proc.returncode}"
        raise DependencyMissing(
            f"PR {pr} (ref '{ref}') dependency '{rel_path}' is missing from working tree and git show failed: {err}. "
            "Please run 'git fetch origin'."
        )

    if not proc.stdout or not proc.stdout.strip():
        raise DependencyMissing(
            f"PR {pr} (ref '{ref}') dependency '{rel_path}' retrieved from '{ref}:{git_path}' is empty. "
            "Please run 'git fetch origin'."
        )

    return proc.stdout


class SandboxReadinessTests(unittest.TestCase):
    def setUp(self):
        self.preflight_path = os.path.join(ROOT, "docs", "impl", "EXECUTION_PREFLIGHT.md")
        self.runbook_path = os.path.join(ROOT, "docs", "impl", "LIVE_VALIDATION_RUNBOOK.md")
        self.reconciliation_path = os.path.join(ROOT, "docs", "impl", "RECONCILIATION_REPORT.md")

    def test_preflight_artifact_exists_and_has_required_safeguards(self):
        self.assertTrue(os.path.exists(self.preflight_path), "EXECUTION_PREFLIGHT.md must exist")
        with open(self.preflight_path, encoding="utf-8") as f:
            content = f.read()

        # サンドボックス URL の検証
        self.assertIn("https://nojimak.sharepoint.com/sites/nojima-crm-sandbox", content)
        # デモサイトおよびルートの拒絶確認
        self.assertIn("https://nojimak.sharepoint.com/sites/nojima-crm-mock", content)
        self.assertIn("HARD-DENIED", content)
        # M365 テナント操作禁止の明記確認
        self.assertIn("テナント操作の絶対禁止", content)
        # 全ゲート G1〜G9 が BLOCKED であることの検証
        for i in range(1, 10):
            gate_id = f"G{i}"
            self.assertIn(gate_id, content)
        self.assertGreaterEqual(content.count("BLOCKED"), 9)

    def test_runbook_contains_all_v1_to_v24_tests(self):
        self.assertTrue(os.path.exists(self.runbook_path), "LIVE_VALIDATION_RUNBOOK.md must exist")
        with open(self.runbook_path, encoding="utf-8") as f:
            content = f.read()

        for v_num in range(1, 25):
            target = f"【V{v_num}】"
            self.assertIn(target, content, f"Runbook must cover {target}")

    def test_runbook_prioritizes_customer_search_karte_work_history(self):
        with open(self.runbook_path, encoding="utf-8") as f:
            content = f.read()

        # フェーズ順序の確認: Phase 1 -> Phase 2 -> Phase 3
        pos_phase1 = content.find("Phase 1: コア業務 E2E")
        pos_phase2 = content.find("Phase 2: データ整合性・スキーマ保護")
        pos_phase3 = content.find("Phase 3: 権限境界・セキュリティ統制")
        self.assertGreater(pos_phase1, -1)
        self.assertGreater(pos_phase2, pos_phase1)
        self.assertGreater(pos_phase3, pos_phase2)

        # コア業務ジャーニーの順序確認: 検索 -> カルテ -> 履歴連動
        pos_search = content.find("ステップ 1: 顧客検索")
        pos_karte = content.find("ステップ 2: 顧客カルテ詳細表示")
        pos_work = content.find("ステップ 3: 工事履歴・物件への連動遷移")
        self.assertGreater(pos_search, -1)
        self.assertGreater(pos_karte, pos_search)
        self.assertGreater(pos_work, pos_karte)

    def test_runbook_all_tests_have_expected_results_and_evidence_fields(self):
        with open(self.runbook_path, encoding="utf-8") as f:
            content = f.read()

        # 期待結果とエビデンス記録フィールドの記載件数確認（全24件）
        count_expected = content.count("**期待結果**:")
        count_evidence = content.count("**エビデンス記録フィールド**:")
        self.assertEqual(count_expected, 24, "Every V1-V24 test must define expected results")
        self.assertEqual(count_evidence, 24, "Every V1-V24 test must define evidence capture fields")

    def test_reconciliation_report_covers_prs_and_pr29_restrict_boundary(self):
        self.assertTrue(os.path.exists(self.reconciliation_path), "RECONCILIATION_REPORT.md must exist")
        with open(self.reconciliation_path, encoding="utf-8") as f:
            content = f.read()

        for pr_num in range(23, 32):
            self.assertIn(f"#{pr_num}", content)

        # PR #29 Restrict 境界の言及確認
        self.assertIn("スキーマ v2 将来提案", content)
        self.assertIn("RelationshipDeleteBehavior", content)

    def test_v1_schema_does_not_contain_relationship_delete_behavior(self):
        try:
            content = load_dependency_file(
                "provisioning/schema/lists.json",
                ref="origin/impl/seed-v2-20261117",
                pr="30",
            )
        except DependencyMissing as e:
            self.fail(f"Dependency missing for schema test: {e}")

        try:
            schema_json = json.loads(content)
        except Exception as e:
            self.fail(f"Failed to parse schema JSON: {e}")

        self.assertIsInstance(schema_json, dict, "Schema must be a JSON dictionary")
        lists = schema_json.get("lists")
        self.assertIsInstance(lists, list, "'lists' must be a list")
        self.assertTrue(len(lists) > 0, "'lists' must be non-empty")

        schema_str = json.dumps(schema_json)
        self.assertNotIn("RelationshipDeleteBehavior", schema_str)
        self.assertNotIn("relationshipDeleteBehavior", schema_str)

    def test_pr31_planner_backward_compatibility(self):
        try:
            prov_code = load_dependency_file(
                "tools/provision/provision.py",
                ref="origin/tanihidegit/provision-default-v1",
                pr="31",
            )
        except DependencyMissing as e:
            self.fail(f"Dependency missing for planner test: {e}")

        # 一意なモジュール名と一時ディレクトリを使用してロード
        unique_mod_name = f"_test_provision_{uuid.uuid4().hex}"
        with tempfile.TemporaryDirectory() as tmpdir:
            prov_path = os.path.join(tmpdir, "provision.py")
            with open(prov_path, "w", encoding="utf-8") as f:
                f.write(prov_code)

            spec = importlib.util.spec_from_file_location(unique_mod_name, prov_path)
            self.assertIsNotNone(spec, "Failed to create spec for provision.py")
            self.assertIsNotNone(spec.loader, "Spec loader is None for provision.py")
            prov_mod = importlib.util.module_from_spec(spec)
            try:
                spec.loader.exec_module(prov_mod)
                self.assertTrue(
                    hasattr(prov_mod, "validate_schema"),
                    "Module must define validate_schema",
                )
                self.assertTrue(
                    hasattr(prov_mod, "build_plan"),
                    "Module must define build_plan",
                )

                schema_sample = {
                    "schemaVersion": 1,
                    "lists": [
                        {
                            "internalName": "CustomersV1",
                            "name": "顧客管理V1",
                            "displayName": "顧客管理V1",
                            "template": "genericList",
                            "fields": [
                                {
                                    "internalName": "DedupState",
                                    "displayName": "名寄せ状態",
                                    "type": "Choice",
                                    "required": False,
                                    "choices": ["通常", "重複候補", "統合済"],
                                    "default": "通常",
                                }
                            ],
                        }
                    ],
                }
                prov_mod.validate_schema(schema_sample)
                plan = prov_mod.build_plan(schema_sample)
                self.assertEqual(len(plan["steps"]), 2)
                field_step = plan["steps"][1]
                self.assertEqual(field_step["action"], "add_field")
                self.assertIn(
                    "default",
                    field_step.get("field", {}),
                    "provision planner must support 'default' on Choice fields; older versions without default support are invalid",
                )
                self.assertEqual(field_step["field"]["default"], "通常")
            finally:
                sys.modules.pop(unique_mod_name, None)

    def test_no_pc_specific_paths_in_readiness_and_docs(self):
        # 自身のソースコードにマッチさせないため、正規表現パターンを文字列の結合で構築
        drive_letter_pattern = re.compile(r"[a-zA-Z]" + r":\\" + r"")
        users_label = "/" + "Users" + "/"
        users_slash_pattern = re.compile(users_label)

        target_files = [
            os.path.join(ROOT, "tools", "readiness", "test_sandbox_readiness.py"),
            os.path.join(ROOT, "docs", "impl", "EXECUTION_PREFLIGHT.md"),
            os.path.join(ROOT, "docs", "impl", "LIVE_VALIDATION_RUNBOOK.md"),
            os.path.join(ROOT, "docs", "impl", "RECONCILIATION_REPORT.md"),
        ]

        for file_path in target_files:
            self.assertTrue(os.path.isfile(file_path), f"Target file must exist: {file_path}")
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()

            drive_matches = drive_letter_pattern.findall(content)
            self.assertEqual(
                drive_matches,
                [],
                f"File {file_path} contains forbidden drive-letter path: {drive_matches}",
            )

            users_matches = users_slash_pattern.findall(content)
            self.assertEqual(
                users_matches,
                [],
                f"File {file_path} contains forbidden path: {users_matches}",
            )


class DependencyHelperTests(unittest.TestCase):
    def test_working_tree_file_wins(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            rel_path = os.path.join("sub", "file.txt")
            full_path = os.path.join(tmpdir, rel_path)
            os.makedirs(os.path.dirname(full_path), exist_ok=True)
            with open(full_path, "w", encoding="utf-8") as f:
                f.write("local content")

            called = []
            def fake_runner(cmd, timeout=30):
                called.append(cmd)
                return FakeProcess("git content", "", 0)

            result = load_dependency_file(
                "sub/file.txt",
                "origin/ref",
                "99",
                root=tmpdir,
                git_runner=fake_runner,
            )
            self.assertEqual(result, "local content")
            self.assertEqual(called, [], "git_runner must not be called when working tree file exists")

    def test_git_fallback_works(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            def fake_runner(cmd, timeout=30):
                return FakeProcess("fallback content\n", "", 0)

            result = load_dependency_file(
                "sub/missing.txt",
                "origin/ref",
                "99",
                root=tmpdir,
                git_runner=fake_runner,
            )
            self.assertEqual(result, "fallback content\n")

    def test_missing_file_and_git_failure_raises_dependency_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            def fake_runner(cmd, timeout=30):
                return FakeProcess("", "fatal: not found", 128)

            with self.assertRaises(DependencyMissing) as ctx:
                load_dependency_file(
                    "missing.txt",
                    "origin/ref",
                    "99",
                    root=tmpdir,
                    git_runner=fake_runner,
                )
            err = str(ctx.exception)
            self.assertIn("99", err)
            self.assertIn("origin/ref", err)
            self.assertIn("missing.txt", err)
            self.assertIn("git fetch origin", err)

    def test_git_oserror_raises_dependency_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            def fake_runner(cmd, timeout=30):
                raise OSError("Executable not found")

            with self.assertRaises(DependencyMissing) as ctx:
                load_dependency_file(
                    "missing.txt",
                    "origin/ref",
                    "99",
                    root=tmpdir,
                    git_runner=fake_runner,
                )
            err = str(ctx.exception)
            self.assertIn("99", err)
            self.assertIn("origin/ref", err)
            self.assertIn("missing.txt", err)
            self.assertIn("git fetch origin", err)

    def test_git_timeout_raises_dependency_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            def fake_runner(cmd, timeout=30):
                raise subprocess.TimeoutExpired(cmd, timeout)

            with self.assertRaises(DependencyMissing) as ctx:
                load_dependency_file(
                    "missing.txt",
                    "origin/ref",
                    "99",
                    root=tmpdir,
                    git_runner=fake_runner,
                )
            err = str(ctx.exception)
            self.assertIn("99", err)
            self.assertIn("origin/ref", err)
            self.assertIn("missing.txt", err)
            self.assertIn("git fetch origin", err)

    def test_git_empty_output_raises_dependency_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            def fake_runner(cmd, timeout=30):
                return FakeProcess("   \n", "", 0)

            with self.assertRaises(DependencyMissing) as ctx:
                load_dependency_file(
                    "missing.txt",
                    "origin/ref",
                    "99",
                    root=tmpdir,
                    git_runner=fake_runner,
                )
            err = str(ctx.exception)
            self.assertIn("99", err)
            self.assertIn("origin/ref", err)
            self.assertIn("missing.txt", err)
            self.assertIn("git fetch origin", err)


if __name__ == "__main__":
    unittest.main()
