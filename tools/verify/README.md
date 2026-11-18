# tools/verify — 監査ログ検証ツール

- **課題番号**: Master #22, Lane C #60
- **所有パス**: `tools/verify/`

## 概要

`tools/verify/` は、ローダーおよびGraphクライアントが出力するJSONL監査ログをオフラインで検査するツール群です。
ログが完全にバリューフリー（フィールド値・個人情報・トークン・クエリ付きURLが含まれないこと）であることを保証し、List別の作成件数集計および重複キー作成の検出を行います。

## ファイル一覧

- `audit_verifier.py`: 監査ログ検証CLI・モジュール
- `test_audit_verifier.py`: 単体テストスイート（値混入時のFAILテスト・集計テスト）

## 使用方法

### 1. 監査ログの検証
```bash
python tools/verify/audit_verifier.py <audit_log.jsonl>
```

### 2. テストの実行
```bash
python -m unittest tools/verify/test_audit_verifier.py -v
```
