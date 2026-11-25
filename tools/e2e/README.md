# tools/e2e — E2E統合テスト(dry-run)

これまで個別だった tools 群(preflight / migration / loader / schema_diff / views formatters)を一本の流れで通し、
つながっていることを確認します。**全てローカル完結・dry-run**。実通信・SharePoint/M365/Salesforce への書込・認証・外部依存は一切ありません。
既存の tools / schema は読み取り専用で参照するだけで、変更しません(中間ファイルは一時ディレクトリのみ)。

## 使い方

```
python tools/e2e/integration_test.py            # テキスト
python tools/e2e/integration_test.py --json     # 機械可読
python tools/e2e/integration_test.py --md out.md  # Markdownレポート
python tools/e2e/integration_test.py --strict   # WARN も失敗(終了コード1)扱い
python tools/e2e/integration_test.py --work-dir DIR  # 中間ファイルを残す
```

終了コード: 0=FAILなし / 1=FAILあり(`--strict` では WARN も)。

## ステップ

| ID | 内容 | 使うツール |
|---|---|---|
| S1 | `provisioning/schema/lists.json` を読み contract hash を計算し基準値と一致確認(2回計算し決定性も確認) | `sanity/preflight_1130.py` |
| S2 | `migration/samples/dummy_sf_export.csv` を dry-run 変換し `new_customers_v1.csv` / `new_properties.csv` / `new_work_history.csv` を生成 | `migration/sf_to_crm.py` |
| S3 | 変換結果を loader 形式で検証(ヘッダ=Title+schema列、型・選択肢、必須、キー一意)。`CustomerStatus` は PO承認待ちで仕様上空欄のため必須でも許容 | `loader/loader.py`(`load_schema`/`read_csv`/`_convert`) |
| S4 | schema から作った「現状」スナップショットと期待 lists.json の差分が0。加えて列を1つ欠けさせた負の対照で差分が検出されること | `schema_diff/schema_diff.py` |
| S5 | `views/formatters/*.json` が列書式サブセットスキーマに適合し、対象3本が揃っている | `views/tests/test_formatters.py` |
| S6 | `preflight_1130` の全項目を内部呼び出し | `sanity/preflight_1130.py` |

## ステータス

- **PASS / FAIL**: 通常どおり。
- **WARN**: S6 のみ。preflight の失敗が「事前対応」「承認待ち」分類だけの場合(運用上の未了事項)。「即対応」分類の失敗は FAIL。
  例: `C2 provisioning/sample/*.csv が各30件` は、サンプルCSVが30件に満たない間は WARN になる(実所見であり、隠さず表示する)。

## テスト

```
python -I tools/e2e/tests/test_integration.py
```

`tools/ci/run_all_tests.py` に `e2e_integration` として登録済み。
