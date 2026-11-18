# tools/legacy_link — 旧CRM READ-ONLYパネルDTO構築・検証ツール

- **課題番号**: Issue #60 (Lane C - Item 3) / Master #22
- **所有パス**: `tools/legacy_link/`

## 概要

`tools/legacy_link/` は、旧CRMの架空CSVデータ（`data/*.csv`）と新v1 CustomerIdマッピングテーブルを受け取り、新カルテ画面で表示するための顧客別旧パネルDTO（商談/契約/ToDoの件数サマリーおよび読み取り専用行）をオフラインで構築・検証するツール群です。
キーの欠落・重複・曖昧文字・孤児参照をフェイルクローズ（Fail Closed）で検出し、決して推測による紐付け（Never guess）を行いません。
ログ出力は件数・IDのみのバリューフリー設計です。

## ファイル一覧

- `legacy_panel_builder.py`: DTO構築関数およびCLIツール
- `test_legacy_panel_builder.py`: 単体テストおよび変異耐性テストスイート

## 使用方法

### 1. DTO構築・整合性検証（CLI実行）
```bash
python tools/legacy_link/legacy_panel_builder.py
```

### 2. テスト・変異検証の実行
```bash
python -m unittest tools/legacy_link/test_legacy_panel_builder.py -v
```
