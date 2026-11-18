# tools/mapping — 旧CRM CSV移行・整合性検証ツール

- **課題番号**: Issue #60 (Lane C) / Master #22
- **所有パス**: `tools/mapping/`

## 概要

`tools/mapping/` は、旧CRM 5 Lists の架空CSVデータ（`data/*.csv`）を検証し、新3 Lists seed形式（`CustomersV1`, `Properties`, `WorkHistory`）への安全な変換を行うオフラインツール群です。
外部ネットワーク通信、認証情報への依存は一切ありません。
出力・診断メッセージは件数・ID・エラーコードのみとし、個人情報やセル値を一切出力しません。

## ファイル一覧

- `legacy_to_seed.py`: 整合性検証・変換ツール（CLI / ライブラリ）
- `test_legacy_to_seed.py`: 単体テストおよび変異検証テスト（Mutation Tests）
- `PRE_MIGRATION_CHECKLIST.md`: 実データ投入前チェックリスト（台帳の出所・重複・項目検証）

## 使用方法

### 1. 整合性チェック（非破壊・ドライラン）
```bash
python tools/mapping/legacy_to_seed.py --mode check
```

### 2. 新3 Lists seed形式への変換出力
```bash
python tools/mapping/legacy_to_seed.py --mode convert --out <output-dir>
```
※ 外部ディレクトリを指定する場合は安全ガードフラグ `--i-confirm-synthetic` が必要です。

### 3. テスト・変異検証の実行
```bash
python -m unittest tools/mapping/test_legacy_to_seed.py -v
```
