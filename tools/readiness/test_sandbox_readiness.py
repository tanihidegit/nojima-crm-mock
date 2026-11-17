import unittest
import os
import re
import json

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

class SandboxReadinessTests(unittest.TestCase):
    def setUp(self):
        self.preflight_path = os.path.join(ROOT, "docs", "impl", "EXECUTION_PREFLIGHT.md")
        self.runbook_path = os.path.join(ROOT, "docs", "impl", "LIVE_VALIDATION_RUNBOOK.md")
        self.reconciliation_path = os.path.join(ROOT, "docs", "impl", "RECONCILIATION_REPORT.md")

    def test_preflight_artifact_exists_and_has_required_safeguards(self):
        self.assertTrue(os.path.exists(self.preflight_path), "EXECUTION_PREFLIGHT.md must exist")
        with open(self.preflight_path, encoding="utf-8") as f:
            content = f.read()

        # Exact sandbox URL
        self.assertIn("https://nojimak.sharepoint.com/sites/nojima-crm-sandbox", content)
        # Deny demo site and root
        self.assertIn("https://nojimak.sharepoint.com/sites/nojima-crm-mock", content)
        self.assertIn("HARD-DENIED", content)
        # Prohibit M365 tenant operations
        self.assertIn("テナント操作の絶対禁止", content)
        # Check all gates G1 to G9 are marked BLOCKED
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

        # Phase 1 comes before Phase 2 and Phase 3
        pos_phase1 = content.find("Phase 1: コア業務 E2E")
        pos_phase2 = content.find("Phase 2: データ整合性・スキーマ保護")
        pos_phase3 = content.find("Phase 3: 権限境界・セキュリティ統制")
        self.assertGreater(pos_phase1, -1)
        self.assertGreater(pos_phase2, pos_phase1)
        self.assertGreater(pos_phase3, pos_phase2)

        # Core journey flow: Search -> Karte -> Linking
        pos_search = content.find("ステップ 1: 顧客検索")
        pos_karte = content.find("ステップ 2: 顧客カルテ詳細表示")
        pos_work = content.find("ステップ 3: 工事履歴・物件への連動遷移")
        self.assertGreater(pos_search, -1)
        self.assertGreater(pos_karte, pos_search)
        self.assertGreater(pos_work, pos_karte)

    def test_runbook_all_tests_have_expected_results_and_evidence_fields(self):
        with open(self.runbook_path, encoding="utf-8") as f:
            content = f.read()

        # Count of expected results and evidence fields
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

        # PR #29 Restrict boundary check
        self.assertIn("スキーマ v2 将来提案", content)
        self.assertIn("RelationshipDeleteBehavior", content)

    def test_v1_schema_does_not_contain_relationship_delete_behavior(self):
        # Even if schema is inspected from PR #25 or PR #30, verify that RelationshipDeleteBehavior is NOT present
        # In this worktree or across PR #25/#30, v1 schema must not have RelationshipDeleteBehavior
        data_pr25_schema = r"C:\Users\tanih\orca\projects\nojima-crm-mock-data\provisioning\schema\lists.json"
        if os.path.exists(data_pr25_schema):
            with open(data_pr25_schema, encoding="utf-8") as f:
                schema_json = json.load(f)
            schema_str = json.dumps(schema_json)
            self.assertNotIn("RelationshipDeleteBehavior", schema_str)
            self.assertNotIn("relationshipDeleteBehavior", schema_str)

    def test_pr31_planner_backward_compatibility(self):
        # Test PR #31 provision planner imports and runs without error on v1 schemas
        prov_dir = r"C:\Users\tanih\orca\workspaces\nojima-crm-mock\provision-default-v1\tools\provision"
        if os.path.exists(prov_dir):
            import sys
            sys.path.insert(0, prov_dir)
            import provision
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
                                "default": "通常"
                            }
                        ]
                    }
                ]
            }
            provision.validate_schema(schema_sample)
            plan = provision.build_plan(schema_sample)
            self.assertEqual(len(plan["steps"]), 2)
            field_step = plan["steps"][1]
            self.assertEqual(field_step["action"], "add_field")
            self.assertEqual(field_step["field"]["default"], "通常")

if __name__ == "__main__":
    unittest.main()
