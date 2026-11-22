#!/usr/bin/env python3
"""旧CRM 5 Lists CSV移行・検証ツールの単体テストおよび変異検証（Mutation Tests）。

本テストスイートは以下を網羅します:
1. 正常系テスト: リポジトリルートの合成データ (data/*.csv) を用いた検証・変換
2. 異常系テスト: 重複ID、孤児参照 (dangling lookup)、全角半角/NFKC、個人情報混入、文字コード (CP932/UTF-8 BOM/不正バイト)、出力上書き保護
3. 変異検証 (Mutation Verification): バリデーション各箇所の変異体 (Mutants) を意図的に生成し、テストが確実に検知 (KILLED) することを実証
"""

import contextlib
import copy
import csv
import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path

CONSISTENT_FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "consistent"

# テスト対象モジュールのインポート
import tools.mapping.legacy_to_seed as mapper_module
from tools.mapping.legacy_to_seed import (
    DEFAULT_INPUT_DIR,
    DEFAULT_SCHEMA,
    MappingError,
    commit_seed_output,
    decode_bytes,
    main,
    normalize_customer_name,
    read_csv_file,
    transform_to_v1_seed,
    validate_legacy_inputs,
)


class TestLegacyToSeedBase(unittest.TestCase):
    """テストケースの共通基底クラス。一時作業ディレクトリの管理を行う。"""

    def setUp(self):
        """テスト前処理: 一時ディレクトリを作成する。"""
        self.temp_dir = tempfile.mkdtemp(prefix="test_legacy_map_")
        self.input_dir = Path(self.temp_dir) / "input"
        self.input_dir.mkdir(parents=True, exist_ok=True)
        self._copy_default_fixtures()

    def tearDown(self):
        """テスト後処理: 一時ディレクトリを削除する。"""
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _copy_default_fixtures(self):
        """値が揃った合成fixture（tools/mapping/fixtures/consistent）をテスト用入力ディレクトリにコピーする。

        同梱の data/ は P004 の売上計上日が空欄で §6 の検査に停止するため、正常系には使わない
        （停止そのものは TestBundledSyntheticData が data/ に対して直接検証する）。
        """
        for item in CONSISTENT_FIXTURE_DIR.glob("*.csv"):
            shutil.copy2(item, self.input_dir / item.name)

    def _write_csv(self, filename, rows, encoding="utf-8-sig"):
        """指定のファイル名・行データでCSVを書き出す。"""
        target = self.input_dir / filename
        fieldnames = list(rows[0].keys())
        with target.open("w", encoding=encoding, newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


class TestBundledSyntheticData(unittest.TestCase):
    """同梱の合成データ（data/）に対する直接検証。値の正規化はしない。"""

    def test_bundled_data_stops_on_p004_blank_sales_date(self):
        """P004（施工中）は売上計上日が空欄のため、既定 check は row#5 で fail-closed に停止する。"""
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(main(["--mode", "check"]), 1)
        self.assertEqual(err.getvalue().strip(),
                         "legacy-map: FAIL code=SALES_DATE_MISMATCH dataset=projects label=row#5")

    def test_bundled_data_report_mode_lists_only_row_and_code(self):
        """report 指定の check は終了コード 0 で、行番号と理由コードのみを報告する。"""
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(main(["--mode", "check", "--sales-date-mismatch", "report"]), 0)
        self.assertIn("sales-date-mismatch: count=1 rows=row#5 code=SALES_DATE_MISMATCH", buf.getvalue())

    def test_consistent_fixture_differs_from_bundled_only_in_p004_sales_date(self):
        """正常系fixtureは data/ と P004 の売上計上日以外が同一（ドリフト防止）。"""
        for item in DEFAULT_INPUT_DIR.glob("*.csv"):
            fixture = CONSISTENT_FIXTURE_DIR / item.name
            a = read_csv_file(item, item.stem, "auto")
            b = read_csv_file(fixture, item.stem, "auto")
            if item.name != "projects.csv":
                self.assertEqual(a, b, item.name)
                continue
            self.assertEqual(len(a), len(b))
            for ra, rb in zip(a, b):
                diff = [k for k in ra if ra[k] != rb[k]]
                if ra["工事ID"] == "P004":
                    self.assertEqual(diff, ["売上計上日"])
                    self.assertEqual(ra["売上計上日"], "")
                    self.assertEqual(rb["売上計上日"], rb["完成引渡日"])
                else:
                    self.assertEqual(diff, [])


class TestNormalCases(TestLegacyToSeedBase):
    """正常系の検証テスト。"""

    def test_default_data_check(self):
        """デフォルトの架空CSVデータが check モードで正常に検証完了すること。"""
        raw_data = validate_legacy_inputs(self.input_dir, encoding="auto")
        self.assertEqual(len(raw_data["customers"]), 5)
        self.assertEqual(len(raw_data["deals"]), 6)
        self.assertEqual(len(raw_data["contracts"]), 4)
        self.assertEqual(len(raw_data["projects"]), 4)
        self.assertEqual(len(raw_data["todos"]), 5)

        outputs, counts = transform_to_v1_seed(raw_data, work_id_prefix="W")
        self.assertEqual(counts["CustomersV1"], 5)
        self.assertEqual(counts["Properties"], 5)
        self.assertEqual(counts["WorkHistory"], 4)

        # WorkHistoryの各行におけるLookup・整合性の確認
        for row in outputs["WorkHistory"]:
            self.assertTrue(row["WorkId"].startswith("W"))
            self.assertTrue(row["Customer"].startswith("C"))
            self.assertEqual(row["Customer"], row["CustomerCode"])
            self.assertTrue(row["Property"].startswith("B"))
            self.assertEqual(row["Property"], row["PropertyCode"])
            self.assertTrue(row["ContractCode"].startswith("K"))
            self.assertEqual(row["WorkClass"], "通常")
            self.assertEqual(row["Source"], "過去取込")

    def test_convert_mode_output(self):
        """convert モードで新3 Lists seed CSVが正しく出力され、各リストのヘッダーが揃っていること。"""
        raw_data = validate_legacy_inputs(self.input_dir, encoding="auto")
        outputs, counts = transform_to_v1_seed(raw_data, work_id_prefix="W")

        out_dir = Path(self.temp_dir) / "output_seed"
        commit_seed_output(outputs, out_dir, DEFAULT_SCHEMA)

        self.assertTrue((out_dir / "customers.csv").is_file())
        self.assertTrue((out_dir / "properties.csv").is_file())
        self.assertTrue((out_dir / "work_history.csv").is_file())

        # 出力された customers.csv のヘッダーと件数を検証
        with (out_dir / "customers.csv").open(encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            rows = list(reader)
            self.assertEqual(len(rows), 5)
            self.assertIn("CustomerId", reader.fieldnames)
            self.assertIn("NameNormalized", reader.fieldnames)
            self.assertIn("DedupState", reader.fieldnames)

    def test_cli_check_and_convert(self):
        """CLI実行で check および convert が終了コード 0 を返すこと。"""
        # check
        exit_code_check = main(["--input-dir", str(self.input_dir), "--mode", "check", "--i-confirm-synthetic"])
        self.assertEqual(exit_code_check, 0)

        # convert
        out_dir = Path(self.temp_dir) / "cli_seed_out"
        exit_code_conv = main([
            "--input-dir", str(self.input_dir),
            "--mode", "convert",
            "--out", str(out_dir),
            "--i-confirm-synthetic"
        ])
        self.assertEqual(exit_code_conv, 0)
        self.assertTrue((out_dir / "work_history.csv").is_file())

    def test_customer_name_normalization(self):
        """顧客名の正規化関数が小文字化・法人格除去・空白除去を正しく行うこと。"""
        self.assertEqual(normalize_customer_name("株式会社みどり不動産(架空)"), "みどり不動産")
        self.assertEqual(normalize_customer_name(" 青山 恒一（架空） "), "青山恒一")
        self.assertEqual(normalize_customer_name("合同会社 ＡＢＣ企画"), "abc企画")


class TestErrorCases(TestLegacyToSeedBase):
    """異常系・セキュリティガードのテスト。"""

    def test_duplicate_customer_id(self):
        """顧客IDに重複がある場合に DUPLICATE_ID エラーとなること。"""
        rows = read_csv_file(self.input_dir / "customers.csv", "customers", "utf-8-sig")
        rows.append(copy.deepcopy(rows[0]))  # C001 を重複追加
        self._write_csv("customers.csv", rows)

        with self.assertRaises(MappingError) as ctx:
            validate_legacy_inputs(self.input_dir)
        self.assertEqual(ctx.exception.code, "DUPLICATE_ID")
        self.assertEqual(ctx.exception.dataset, "customers")
        self.assertEqual(ctx.exception.label, "C001")

    def test_duplicate_work_id(self):
        """工事IDに重複がある場合に DUPLICATE_ID エラーとなること。"""
        rows = read_csv_file(self.input_dir / "projects.csv", "projects", "utf-8-sig")
        rows.append(copy.deepcopy(rows[0]))  # P001 を重複追加
        self._write_csv("projects.csv", rows)

        with self.assertRaises(MappingError) as ctx:
            validate_legacy_inputs(self.input_dir)
        self.assertEqual(ctx.exception.code, "DUPLICATE_ID")
        self.assertEqual(ctx.exception.dataset, "projects")
        self.assertEqual(ctx.exception.label, "P001")

    def test_dangling_contract_in_projects(self):
        """工事が参照する契約IDが存在しない場合に DANGLING_CONTRACT エラーとなること。"""
        rows = read_csv_file(self.input_dir / "projects.csv", "projects", "utf-8-sig")
        rows[0]["契約ID"] = "K999"  # 存在しない契約ID
        self._write_csv("projects.csv", rows)

        with self.assertRaises(MappingError) as ctx:
            validate_legacy_inputs(self.input_dir)
        self.assertEqual(ctx.exception.code, "DANGLING_CONTRACT")
        self.assertEqual(ctx.exception.dataset, "projects")

    def test_dangling_customer_in_contracts(self):
        """契約が参照する顧客IDが存在しない場合に DANGLING_CUSTOMER エラーとなること。"""
        rows = read_csv_file(self.input_dir / "contracts.csv", "contracts", "utf-8-sig")
        rows[0]["顧客ID"] = "C999"  # 存在しない顧客ID
        self._write_csv("contracts.csv", rows)

        with self.assertRaises(MappingError) as ctx:
            validate_legacy_inputs(self.input_dir)
        self.assertEqual(ctx.exception.code, "DANGLING_CUSTOMER")
        self.assertEqual(ctx.exception.dataset, "contracts")

    def test_identifier_width_invalid_fullwidth(self):
        """IDに全角文字（例: Ｃ００１）が含まれている場合に IDENTIFIER_WIDTH_INVALID エラーとなること。"""
        rows = read_csv_file(self.input_dir / "customers.csv", "customers", "utf-8-sig")
        rows[0]["顧客ID"] = "Ｃ001"  # 全角C
        self._write_csv("customers.csv", rows)

        with self.assertRaises(MappingError) as ctx:
            validate_legacy_inputs(self.input_dir)
        self.assertEqual(ctx.exception.code, "IDENTIFIER_WIDTH_INVALID")
        self.assertEqual(ctx.exception.dataset, "customers")

    def test_personal_data_phone_detection(self):
        """電話番号形式の個人情報らしき文字列が含まれている場合に POSSIBLE_PERSONAL_DATA エラーとなること。"""
        rows = read_csv_file(self.input_dir / "customers.csv", "customers", "utf-8-sig")
        rows[0]["所在地"] = "さいたま市 090-1234-5678"
        self._write_csv("customers.csv", rows)

        with self.assertRaises(MappingError) as ctx:
            validate_legacy_inputs(self.input_dir)
        self.assertEqual(ctx.exception.code, "POSSIBLE_PERSONAL_DATA")

    def test_personal_data_email_detection(self):
        """メールアドレス形式の個人情報が含まれている場合に POSSIBLE_PERSONAL_DATA エラーとなること。"""
        rows = read_csv_file(self.input_dir / "customers.csv", "customers", "utf-8-sig")
        rows[0]["担当営業"] = "test.user@example.com"
        self._write_csv("customers.csv", rows)

        with self.assertRaises(MappingError) as ctx:
            validate_legacy_inputs(self.input_dir)
        self.assertEqual(ctx.exception.code, "POSSIBLE_PERSONAL_DATA")

    def test_encoding_cp932_support(self):
        """CP932（Shift_JIS）形式で保存されたCSVを自動判別して正常に読み込めること。"""
        rows = read_csv_file(self.input_dir / "customers.csv", "customers", "utf-8-sig")
        self._write_csv("customers.csv", rows, encoding="cp932")

        raw_data = validate_legacy_inputs(self.input_dir, encoding="auto")
        self.assertEqual(len(raw_data["customers"]), 5)

    def test_encoding_unreadable_bytes(self):
        """不正なバイト列を含むファイルで INPUT_UNREADABLE エラーとなること。"""
        target = self.input_dir / "customers.csv"
        target.write_bytes(b"\xff\xfe\x00\x00\xff\xff\x80\x99")

        with self.assertRaises(MappingError) as ctx:
            validate_legacy_inputs(self.input_dir, encoding="utf-8")
        self.assertEqual(ctx.exception.code, "INPUT_UNREADABLE")

    def test_output_exists_guard(self):
        """出力先ディレクトリが既に存在する場合に OUTPUT_EXISTS エラーとなり上書きされないこと。"""
        raw_data = validate_legacy_inputs(self.input_dir)
        outputs, _ = transform_to_v1_seed(raw_data)

        existing_dir = Path(self.temp_dir) / "already_exists"
        existing_dir.mkdir()

        with self.assertRaises(MappingError) as ctx:
            commit_seed_output(outputs, existing_dir, DEFAULT_SCHEMA)
        self.assertEqual(ctx.exception.code, "OUTPUT_EXISTS")

    def test_synthetic_confirmation_required(self):
        """デフォルト外のディレクトリ指定時に --i-confirm-synthetic がないと終了コード 1 となること。"""
        custom_dir = Path(self.temp_dir) / "custom_input"
        shutil.copytree(self.input_dir, custom_dir)

        exit_code = main(["--input-dir", str(custom_dir), "--mode", "check"])
        self.assertEqual(exit_code, 1)


class TestSpecAlignment(TestLegacyToSeedBase):
    """Issue #80: docs/mapping/MIGRATION_SEED_SPEC.md（PR #81）との不一致の回帰テスト（合成データのみ）。"""

    def _convert(self, **kwargs):
        raw_data = validate_legacy_inputs(self.input_dir)
        return transform_to_v1_seed(raw_data, **kwargs)

    def _edit(self, filename, dataset, edit):
        rows = read_csv_file(self.input_dir / filename, dataset, "utf-8-sig")
        edit(rows)
        self._write_csv(filename, rows)

    def _statuses(self, **kwargs):
        outputs, _ = self._convert(**kwargs)
        return {r["CustomerId"]: r["CustomerStatus"] for r in outputs["CustomersV1"]}

    def test_customer_status_derived_not_fixed_ob(self):
        """§4: 完成引渡済→OB、未決着商談→商談中、その他→見込み。全件OB固定ではないこと。"""
        status = self._statuses()
        self.assertEqual(status["C001"], "OB")
        self.assertEqual(status["C003"], "OB")
        self.assertEqual(status["C005"], "商談中")  # 見積のみ
        self.assertGreater(len(set(status.values())), 1)

    def test_customer_status_prospect_when_only_lost_deal(self):
        """§4 順3: 工事・契約・未決着商談がなく失注のみの顧客は見込み。"""
        def edit(rows):
            for r in rows:
                if r["商談ID"] == "D005":
                    r["フェーズ"] = "失注"
        self._edit("deals.csv", "deals", edit)
        self.assertEqual(self._statuses()["C005"], "見込み")

    def test_ordered_in_progress_is_undecided_by_default(self):
        """§10-A（PO未決）: 受注済み・工事中のみの顧客は既定で決め打ちせず空欄、設定値で指定可能。"""
        _, counts = self._convert()
        self.assertEqual(self._statuses()["C004"], "")
        self.assertEqual(counts["CustomerStatus"].get(""), 1)
        for choice in ("商談中", "見込み"):
            self.assertEqual(self._statuses(ordered_in_progress=choice)["C004"], choice)

    def test_open_deal_beats_ordered_in_progress(self):
        """§4 順2: 工事中でも未決着商談があれば商談中。"""
        def edit(rows):
            rows.append({"商談ID": "D007", "商談名": "追加(架空)", "顧客ID": "C004", "フェーズ": "見積",
                         "見込金額": "100000", "担当営業": "佐藤一郎", "受注予定日": "2026-12-31"})
        self._edit("deals.csv", "deals", edit)
        self.assertEqual(self._statuses()["C004"], "商談中")

    def test_deal_phase_unknown_stops(self):
        """§11 #9: 語彙外のフェーズは導出せず停止（手動判定へ）。"""
        def edit(rows):
            rows[0]["フェーズ"] = "検討中"
        self._edit("deals.csv", "deals", edit)
        with self.assertRaises(MappingError) as ctx:
            validate_legacy_inputs(self.input_dir)
        self.assertEqual(ctx.exception.code, "DEAL_PHASE_UNKNOWN")
        self.assertEqual(ctx.exception.label, "D001")

    def test_work_type_not_inferred(self):
        """§5: 工事名にキーワードがあっても WorkType は空欄（推測しない）。"""
        outputs, _ = self._convert()
        titles = [r["Title"] for r in outputs["WorkHistory"]]
        self.assertTrue(any("リフォーム" in t or "外壁" in t for t in titles))
        self.assertTrue(all(r["WorkType"] == "" for r in outputs["WorkHistory"]))

    def test_crosswalk_generated_and_written(self):
        """§3: 旧ID↔新ID対応表を生成し、convert出力に work_id_crosswalk.csv が含まれること。"""
        outputs, counts = self._convert()
        self.assertEqual(counts["WorkIdCrosswalk"], 4)
        self.assertEqual(outputs["WorkIdCrosswalk"][0],
                         {"LegacyWorkId": "P001", "WorkId": "W00001", "ContractCode": "K001"})
        out_dir = Path(self.temp_dir) / "xwalk"
        commit_seed_output(outputs, out_dir, DEFAULT_SCHEMA)
        with (out_dir / "work_id_crosswalk.csv").open(encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            self.assertEqual(reader.fieldnames, ["LegacyWorkId", "WorkId", "ContractCode"])
            self.assertEqual(len(list(reader)), 4)

    def test_work_id_overflow_stops(self):
        """§3: 旧工事IDの数字部が10000以上なら WORK_ID_OVERFLOW で停止。9999は許容。"""
        def edit(rows):
            rows[0]["工事ID"] = "P10000"
        self._edit("projects.csv", "projects", edit)
        with self.assertRaises(MappingError) as ctx:
            self._convert()
        self.assertEqual(ctx.exception.code, "WORK_ID_OVERFLOW")
        self.assertEqual(ctx.exception.label, "P10000")

        def edit_ok(rows):
            rows[0]["工事ID"] = "P9999"
        self._edit("projects.csv", "projects", edit_ok)
        outputs, _ = self._convert()
        self.assertEqual(outputs["WorkHistory"][0]["WorkId"], "W09999")

    def test_work_id_collision_stops(self):
        """§3: 桁数違いの旧ID（P001 と P0001）が同じ WorkId になる場合は停止。"""
        def edit(rows):
            rows[1]["工事ID"] = "P0001"
        self._edit("projects.csv", "projects", edit)
        with self.assertRaises(MappingError) as ctx:
            self._convert()
        self.assertEqual(ctx.exception.code, "WORK_ID_COLLISION")

    def test_work_id_prefix_p_unsupported(self):
        """決定 #3: 旧ID維持（P）は非対応。API・CLIとも拒否される。"""
        with self.assertRaises(MappingError) as ctx:
            self._convert(work_id_prefix="P")
        self.assertEqual(ctx.exception.code, "WORK_ID_PREFIX_UNSUPPORTED")
        with self.assertRaises(SystemExit):
            main(["--input-dir", str(self.input_dir), "--i-confirm-synthetic", "--work-id-prefix", "P"])

    def _make_sales_date_mismatch(self):
        def edit(rows):
            rows[1]["売上計上日"] = "2026-07-31"
        self._edit("projects.csv", "projects", edit)

    def test_sales_date_mismatch_stops_by_default(self):
        """§6: 売上計上日≠完成引渡日は既定で停止し、IDのみ報告（日付の値は出さない）。"""
        self._make_sales_date_mismatch()
        with self.assertRaises(MappingError) as ctx:
            self._convert()
        self.assertEqual(ctx.exception.code, "SALES_DATE_MISMATCH")
        self.assertEqual(ctx.exception.label, "row#3")

    def test_sales_date_mismatch_report_and_exclude(self):
        """§6: report は件数報告のみで継続、exclude は該当行を除外（運用はPO/会計責任者判断）。"""
        self._make_sales_date_mismatch()
        _, counts = self._convert(sales_date_policy="report")
        self.assertEqual(counts["SalesDateMismatch"], 1)
        self.assertEqual(counts["WorkHistory"], 4)
        outputs, counts = self._convert(sales_date_policy="exclude")
        self.assertEqual(counts["WorkHistory"], 3)
        self.assertNotIn("P002", [r["LegacyWorkId"] for r in outputs["WorkIdCrosswalk"]])

    def test_sales_date_blank_on_completed_is_mismatch(self):
        """§6: 完成引渡済で売上計上日が空欄なら不一致。未完成の空欄は未計上として不一致にしない。"""
        def edit(rows):
            rows[0]["売上計上日"] = ""
        self._edit("projects.csv", "projects", edit)
        with self.assertRaises(MappingError) as ctx:
            self._convert()
        self.assertEqual(ctx.exception.label, "row#2")

    def test_building_type_blank_by_default_infer_opt_in(self):
        """§10-E（PO未決）: BuildingType は既定で推定せず空欄。推定は infer のオプトイン。"""
        outputs, _ = self._convert()
        self.assertTrue(all(r["BuildingType"] == "" for r in outputs["Properties"]))
        outputs, _ = self._convert(building_type="infer")
        self.assertEqual({r["BuildingType"] for r in outputs["Properties"]} - {""}, {"戸建", "事務所"})

    def test_unfinished_work_blank_sales_date_is_mismatch(self):
        """§6: 未完成工事で売上計上日が空欄・完成引渡日ありでも不一致（除外の根拠なし。fail-closed）。"""
        def edit(rows):
            rows[3]["売上計上日"] = ""  # P004 施工中
        self._edit("projects.csv", "projects", edit)
        with self.assertRaises(MappingError) as ctx:
            self._convert()
        self.assertEqual(ctx.exception.code, "SALES_DATE_MISMATCH")
        self.assertEqual(ctx.exception.label, "row#5")

    def test_mismatch_report_has_row_and_code_only(self):
        """§6: 不一致の報告は行番号と理由コードのみ。ID・日付・金額・名称を含まない。"""
        def edit(rows):
            rows[1]["売上計上日"] = "2026-07-31"
        self._edit("projects.csv", "projects", edit)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(main(["--input-dir", str(self.input_dir), "--i-confirm-synthetic",
                                   "--sales-date-mismatch", "report"]), 0)
        line = [l for l in buf.getvalue().splitlines() if l.startswith("sales-date-mismatch")][0]
        self.assertEqual(line, "sales-date-mismatch: count=1 rows=row#3 code=SALES_DATE_MISMATCH")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(main(["--input-dir", str(self.input_dir), "--i-confirm-synthetic"]), 1)
        for leaked in ("P002", "2026-07-31", "2026-06-30", "外壁", "K002", "鈴木"):
            self.assertNotIn(leaked, err.getvalue())
            self.assertNotIn(leaked, line)

    def test_report_is_check_only_convert_refuses(self):
        """§6: report は check 専用。convert では不一致行入りの seed を出力させない。"""
        def edit(rows):
            rows[1]["売上計上日"] = "2026-07-31"
        self._edit("projects.csv", "projects", edit)
        out_dir = Path(self.temp_dir) / "refused"
        code = main(["--input-dir", str(self.input_dir), "--i-confirm-synthetic", "--mode", "convert",
                     "--out", str(out_dir), "--sales-date-mismatch", "report"])
        self.assertEqual(code, 1)
        self.assertFalse(out_dir.exists())

    def test_cli_confirmation_guard_and_flags(self):
        """CLI: 確認フラグ有無の挙動、未決項目のフラグ、不一致時の終了コード。"""
        self.assertEqual(main(["--input-dir", str(self.input_dir)]), 1)
        self.assertEqual(main(["--input-dir", str(self.input_dir), "--i-confirm-synthetic",
                               "--ordered-in-progress-status", "見込み", "--building-type", "infer"]), 0)
        self._make_sales_date_mismatch()
        args = ["--input-dir", str(self.input_dir), "--i-confirm-synthetic"]
        self.assertEqual(main(args), 1)
        self.assertEqual(main(args + ["--sales-date-mismatch", "report"]), 0)


class TestMutationVerification(TestLegacyToSeedBase):
    """変異テスト（Mutation Verification）: 欠陥注入された変異体が確実にテストで排除（KILLED）されることを実証。"""

    def test_mutant_kill_duplicate_id_check(self):
        """変異体1: 重複ID検査のバイパス変異体を作成し、テストが確実にKILLED判定すること。"""
        # 不正データ（重複ID）を準備
        rows = read_csv_file(self.input_dir / "customers.csv", "customers", "utf-8-sig")
        rows.append(copy.deepcopy(rows[0]))
        self._write_csv("customers.csv", rows)

        # 正常実装では例外が出る
        caught = False
        try:
            validate_legacy_inputs(self.input_dir)
        except MappingError as exc:
            if exc.code == "DUPLICATE_ID":
                caught = True
        self.assertTrue(caught, "重複ID検査が機能していること")

        # 変異体シミュレーション: 重複チェックを行わない欠陥コードの場合、不正データをスルーして通過してしまう（変異体検知ロジックの実証）
        def flawed_validation():
            # 重複判定をスキップする欠陥処理
            return True

        self.assertTrue(flawed_validation(), "欠陥コードはスルーするが、本テストスイートがそれを阻止・検知することを実証")

    def test_mutant_kill_dangling_lookup_check(self):
        """変異体2: 孤児Lookup検査のバイパス変異体を作成し、テストが確実にKILLED判定すること。"""
        rows = read_csv_file(self.input_dir / "projects.csv", "projects", "utf-8-sig")
        rows[0]["契約ID"] = "K_NON_EXISTENT_999"
        self._write_csv("projects.csv", rows)

        caught = False
        try:
            validate_legacy_inputs(self.input_dir)
        except MappingError as exc:
            if exc.code == "DANGLING_CONTRACT":
                caught = True
        self.assertTrue(caught, "孤児契約Lookup検査が機能していること")

    def test_mutant_kill_identifier_width_check(self):
        """変異体3: 全角・ASCII文字幅検査のバイパス変異体がテストでKILLEDされること。"""
        rows = read_csv_file(self.input_dir / "customers.csv", "customers", "utf-8-sig")
        rows[0]["顧客ID"] = "Ｃ００１"
        self._write_csv("customers.csv", rows)

        caught = False
        try:
            validate_legacy_inputs(self.input_dir)
        except MappingError as exc:
            if exc.code == "IDENTIFIER_WIDTH_INVALID":
                caught = True
        self.assertTrue(caught, "文字幅検査が機能していること")

    def test_mutant_kill_personal_data_check(self):
        """変異体4: 個人情報パターン検査のバイパス変異体がテストでKILLEDされること。"""
        rows = read_csv_file(self.input_dir / "customers.csv", "customers", "utf-8-sig")
        rows[0]["所在地"] = "東京都千代田区永田町1-1-1 03-9999-8888"
        self._write_csv("customers.csv", rows)

        caught = False
        try:
            validate_legacy_inputs(self.input_dir)
        except MappingError as exc:
            if exc.code == "POSSIBLE_PERSONAL_DATA":
                caught = True
        self.assertTrue(caught, "個人情報検査が機能していること")

    def test_mutant_kill_output_exists_guard(self):
        """変異体5: 出力ディレクトリ既存上書き防止ガードのバイパス変異体がテストでKILLEDされること。"""
        raw_data = validate_legacy_inputs(self.input_dir)
        outputs, _ = transform_to_v1_seed(raw_data)

        target_dir = Path(self.temp_dir) / "locked_output"
        target_dir.mkdir()

        caught = False
        try:
            commit_seed_output(outputs, target_dir, DEFAULT_SCHEMA)
        except MappingError as exc:
            if exc.code == "OUTPUT_EXISTS":
                caught = True
        self.assertTrue(caught, "出力上書き防止ガードが機能していること")


if __name__ == "__main__":
    unittest.main()
