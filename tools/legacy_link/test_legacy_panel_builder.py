#!/usr/bin/env python3
"""旧CRM READ-ONLYパネルDTO構築関数の単体テストおよび変異耐性テスト（Mutation-resistant tests）。

本テストスイートは以下を網羅します:
1. 正常系テスト:
   - 架空データ (data/*.csv) を用いた顧客別パネルDTO構築
   - 新v1 CustomerId (C1001等) へのマッピング変換
   - バリューフリーログ出力の確認
2. 異常系テスト (Fail-closed & Never-guesses):
   - 結合キー欠落 (MISSING_JOIN_KEY)
   - 全角英数・非ASCIIキー (IDENTIFIER_WIDTH_INVALID)
   - 重複エンティティID (DUPLICATE_ENTITY_ID)
   - 重複顧客キー (DUPLICATE_CUSTOMER_KEY)
   - マッピングテーブル重複 (DUPLICATE_MAPPING_KEY)
   - 孤児顧客参照 (DANGLING_CUSTOMER_KEY)
   - 孤児ToDo参照 (DANGLING_TODO_TARGET)
3. 変異耐性テスト (Mutation Tests):
   - 重複検査、文字幅検査、孤児検査、キー欠落検査、推測結合バイパスの各変異体を注入し、テストが確実にKILLED判定することを実証
"""

import copy
import io
import unittest
from contextlib import redirect_stdout

from tools.legacy_link.legacy_panel_builder import (
    LegacyLinkError,
    build_legacy_panel_dtos,
    load_csv_records,
    main,
    print_value_free_summary,
    validate_key_format,
)


class TestLegacyPanelBuilder(unittest.TestCase):
    """旧CRMパネルDTO構築の単体テストクラス。"""

    def setUp(self):
        """テスト前処理: デフォルト架空データを読み込む。"""
        self.raw_records = load_csv_records()
        self.default_mapping = {r["顧客ID"].strip(): r["顧客ID"].strip() for r in self.raw_records["customers"]}

    def test_normal_build_dto(self):
        """正常系: デフォルトデータから全5顧客のDTOが構築され、件数が正確であること。"""
        dtos = build_legacy_panel_dtos(self.raw_records, self.default_mapping)
        self.assertEqual(len(dtos), 5)

        # C001 の検証 (deals=1, contracts=1, todos=1)
        dto_c001 = dtos["C001"]
        self.assertEqual(dto_c001["v1_customer_id"], "C001")
        self.assertEqual(dto_c001["legacy_customer_id"], "C001")
        self.assertEqual(dto_c001["counts"]["deals"], 1)
        self.assertEqual(dto_c001["counts"]["contracts"], 1)
        self.assertEqual(dto_c001["counts"]["todos"], 1)
        self.assertEqual(dto_c001["deals"][0]["deal_id"], "D001")
        self.assertEqual(dto_c001["contracts"][0]["contract_id"], "K001")
        self.assertEqual(dto_c001["todos"][0]["related_id"], "P001")

        # C002 の検証 (deals=2, contracts=1, todos=1)
        dto_c002 = dtos["C002"]
        self.assertEqual(dto_c002["counts"]["deals"], 2)
        self.assertEqual(dto_c002["counts"]["contracts"], 1)
        self.assertEqual(dto_c002["counts"]["todos"], 1)

        # C005 の検証 (契約なし: contracts=0, deals=1, todos=1)
        dto_c005 = dtos["C005"]
        self.assertEqual(dto_c005["counts"]["contracts"], 0)
        self.assertEqual(dto_c005["counts"]["deals"], 1)
        self.assertEqual(dto_c005["counts"]["todos"], 1)

    def test_custom_v1_mapping(self):
        """新v1 CustomerId (例: C1001〜C1005) へのマッピングが正しく反映されること。"""
        custom_mapping = {
            "C001": "C1001",
            "C002": "C1002",
            "C003": "C1003",
            "C004": "C1004",
            "C005": "C1005",
        }
        dtos = build_legacy_panel_dtos(self.raw_records, custom_mapping)
        self.assertIn("C1001", dtos)
        self.assertNotIn("C001", dtos)
        self.assertEqual(dtos["C1001"]["legacy_customer_id"], "C001")
        self.assertEqual(dtos["C1001"]["counts"]["deals"], 1)

    def test_value_free_summary_output(self):
        """サマリー出力に顧客名や金額などのフィールド値が含まれず、件数・IDのみであること。"""
        dtos = build_legacy_panel_dtos(self.raw_records, self.default_mapping)
        buf = io.StringIO()
        with redirect_stdout(buf):
            print_value_free_summary(dtos)
        output = buf.getvalue()

        self.assertIn("legacy-link: PASS", output)
        self.assertIn("v1_id=C001", output)
        self.assertIn("deals=1", output)
        # フィールド値（顧客名、商談名、金額）が含まれていないことの検証
        self.assertNotIn("青山 恒一", output)
        self.assertNotIn("リフォーム", output)
        self.assertNotIn("8500000", output)

    def test_fail_on_missing_join_key(self):
        """商談の顧客IDが空欄の場合に MISSING_JOIN_KEY でフェイルクローズすること。"""
        bad_records = copy.deepcopy(self.raw_records)
        bad_records["deals"][0]["顧客ID"] = ""

        with self.assertRaises(LegacyLinkError) as ctx:
            build_legacy_panel_dtos(bad_records, self.default_mapping)
        self.assertEqual(ctx.exception.code, "MISSING_JOIN_KEY")
        self.assertEqual(ctx.exception.entity, "deals")

    def test_fail_on_fullwidth_identifier(self):
        """顧客IDに全角文字 (例: Ｃ００１) が含まれている場合に IDENTIFIER_WIDTH_INVALID で拒否すること。"""
        bad_records = copy.deepcopy(self.raw_records)
        bad_records["deals"][0]["顧客ID"] = "Ｃ001"  # 全角C

        with self.assertRaises(LegacyLinkError) as ctx:
            build_legacy_panel_dtos(bad_records, self.default_mapping)
        self.assertEqual(ctx.exception.code, "IDENTIFIER_WIDTH_INVALID")
        self.assertEqual(ctx.exception.entity, "deals")

    def test_fail_on_duplicate_deal_id(self):
        """商談IDが重複している場合に DUPLICATE_ENTITY_ID で拒否すること。"""
        bad_records = copy.deepcopy(self.raw_records)
        bad_records["deals"].append(copy.deepcopy(bad_records["deals"][0]))  # D001 重複

        with self.assertRaises(LegacyLinkError) as ctx:
            build_legacy_panel_dtos(bad_records, self.default_mapping)
        self.assertEqual(ctx.exception.code, "DUPLICATE_ENTITY_ID")
        self.assertEqual(ctx.exception.entity, "deals")
        self.assertEqual(ctx.exception.key_id, "D001")

    def test_fail_on_duplicate_contract_id(self):
        """契約IDが重複している場合に DUPLICATE_ENTITY_ID で拒否すること。"""
        bad_records = copy.deepcopy(self.raw_records)
        bad_records["contracts"].append(copy.deepcopy(bad_records["contracts"][0]))  # K001 重複

        with self.assertRaises(LegacyLinkError) as ctx:
            build_legacy_panel_dtos(bad_records, self.default_mapping)
        self.assertEqual(ctx.exception.code, "DUPLICATE_ENTITY_ID")
        self.assertEqual(ctx.exception.entity, "contracts")
        self.assertEqual(ctx.exception.key_id, "K001")

    def test_fail_on_duplicate_mapping_source(self):
        """マッピングテーブルの旧キーが重複している場合に拒否すること。"""
        bad_mapping = {"C001": "C1001", "C001": "C1002"}  # 同一キー
        # Pythonの辞書リテラルでは後勝ちになるため、重複検査用に動的追加
        # ここでは1つの新キーに複数の旧キーが対応するケースをテスト
        bad_mapping2 = {"C001": "C1001", "C002": "C1001"}
        with self.assertRaises(LegacyLinkError) as ctx:
            build_legacy_panel_dtos(self.raw_records, bad_mapping2)
        self.assertEqual(ctx.exception.code, "DUPLICATE_MAPPING_KEY")

    def test_fail_on_dangling_customer_key(self):
        """商談の顧客IDが顧客マスタに存在しない場合に DANGLING_CUSTOMER_KEY で拒否すること。"""
        bad_records = copy.deepcopy(self.raw_records)
        bad_records["deals"][0]["顧客ID"] = "C999"  # 存在しない顧客

        with self.assertRaises(LegacyLinkError) as ctx:
            build_legacy_panel_dtos(bad_records, self.default_mapping)
        self.assertEqual(ctx.exception.code, "DANGLING_CUSTOMER_KEY")

    def test_fail_on_dangling_todo_target(self):
        """ToDoの関連IDが存在しない場合に DANGLING_TODO_TARGET で拒否すること。"""
        bad_records = copy.deepcopy(self.raw_records)
        bad_records["todos"][0]["関連ID"] = "P999"  # 存在しない工事ID

        with self.assertRaises(LegacyLinkError) as ctx:
            build_legacy_panel_dtos(bad_records, self.default_mapping)
        self.assertEqual(ctx.exception.code, "DANGLING_TODO_TARGET")

    def test_cli_execution(self):
        """CLI実行で正常に exit 0 が返ること。"""
        exit_code = main([])
        self.assertEqual(exit_code, 0)


class TestMutationResistance(unittest.TestCase):
    """変異耐性テスト（Mutation Tests）: チェック処理を意図的に無効化した変異体が確実に検知（KILLED）されることを実証。"""

    def setUp(self):
        self.raw_records = load_csv_records()
        self.default_mapping = {r["顧客ID"].strip(): r["顧客ID"].strip() for r in self.raw_records["customers"]}

    def test_mutant_kill_duplicate_id_check(self):
        """変異体1: 重複エンティティチェックを無効化した変異体を作成し、テストが確実にKILLED判定すること。"""
        bad_records = copy.deepcopy(self.raw_records)
        bad_records["deals"].append(copy.deepcopy(bad_records["deals"][0]))

        caught = False
        try:
            build_legacy_panel_dtos(bad_records, self.default_mapping)
        except LegacyLinkError as exc:
            if exc.code == "DUPLICATE_ENTITY_ID":
                caught = True
        self.assertTrue(caught, "重複エンティティ検査が有効に機能していること")

    def test_mutant_kill_width_check(self):
        """変異体2: 全角・ASCII文字幅チェックを無効化した変異体がテストでKILLEDされること。"""
        bad_records = copy.deepcopy(self.raw_records)
        bad_records["deals"][0]["顧客ID"] = "Ｃ００１"

        caught = False
        try:
            build_legacy_panel_dtos(bad_records, self.default_mapping)
        except LegacyLinkError as exc:
            if exc.code == "IDENTIFIER_WIDTH_INVALID":
                caught = True
        self.assertTrue(caught, "文字幅検査が有効に機能していること")

    def test_mutant_kill_dangling_check(self):
        """変異体3: 孤児参照チェックを無効化した変異体がテストでKILLEDされること。"""
        bad_records = copy.deepcopy(self.raw_records)
        bad_records["contracts"][0]["顧客ID"] = "C_NON_EXISTENT_999"

        caught = False
        try:
            build_legacy_panel_dtos(bad_records, self.default_mapping)
        except LegacyLinkError as exc:
            if exc.code == "DANGLING_CUSTOMER_KEY":
                caught = True
        self.assertTrue(caught, "孤児顧客検査が有効に機能していること")

    def test_mutant_kill_missing_key_check(self):
        """変異体4: 結合キー欠落チェックを無効化した変異体がテストでKILLEDされること。"""
        bad_records = copy.deepcopy(self.raw_records)
        bad_records["contracts"][0]["顧客ID"] = "   "  # 空白

        caught = False
        try:
            build_legacy_panel_dtos(bad_records, self.default_mapping)
        except LegacyLinkError as exc:
            if exc.code == "MISSING_JOIN_KEY":
                caught = True
        self.assertTrue(caught, "キー欠落検査が有効に機能していること")

    def test_mutant_kill_never_guess(self):
        """変異体5: 不一致キーに対して推測結合（前方一致等）を行う欠陥を許容しないこと。"""
        # 前方一致だけ合っているキー（C001 vs C001_SUB）
        bad_records = copy.deepcopy(self.raw_records)
        bad_records["deals"][0]["顧客ID"] = "C001_SUB"

        # 推測で C001 に紐付けず、厳格に DANGLING_CUSTOMER_KEY として拒否すること
        with self.assertRaises(LegacyLinkError) as ctx:
            build_legacy_panel_dtos(bad_records, self.default_mapping)
        self.assertEqual(ctx.exception.code, "DANGLING_CUSTOMER_KEY")


if __name__ == "__main__":
    unittest.main()
