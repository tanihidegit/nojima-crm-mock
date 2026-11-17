# オフライン E2E 結果記録・検証ツール仕様 (Issue #22)

## 概要

本ツール (`tools/e2e_record/record.py`) は、SharePoint 実機サンドボックス環境における検証項目 `V1` 〜 `V24` の結果記録、整合性バリデーション、および進捗要約レポートをオフラインで実施するためのヘルパーです。

- **Python 標準ライブラリのみ使用**: `python -I` で実行可能
- **完全オフライン動作**: 外部ネットワーク、M365、SharePoint、Git リモート等への通信は一切行いません
- **誠実性・改ざん防止**: 未実行 (`not_executed`) 状態での PASS/FAIL 記録を拒絶
- **情報漏洩防止**: シークレットスキャンおよび PII スキャンを標準搭載

---

## コマンド一覧と使い方

### 1. テンプレート生成 (`init`)
全24項目 (`V1`〜`V24`) が `NOT_RUN`、実行状態が `not_executed` のブランク JSON を生成します。

```bash
# ファイル出力
python -I tools/e2e_record/record.py init -o tools/e2e_record/examples/blank_results.json

# 標準出力
python -I tools/e2e_record/record.py init
```

### 2. 結果バリデーション (`validate`)
JSON 構造、項目の網羅性、URL 制限、機密情報混入の有無を検証します。
違反時は各エラーコードとともに対象フィールドを出力し、終了コード `1` を返します（違反なしは `0`）。

```bash
python -I tools/e2e_record/record.py validate results.json
```

### 3. 要約レポート出力 (`summary`)
ステータス別集計および各項目の検証状況を Markdown 形式の表で出力します。
全24項目が `executed` モードで PASS の場合のみ `COMPLETE`、それ以外は `INCOMPLETE (n PASS / 24)` と判定します。

```bash
python -I tools/e2e_record/record.py summary results.json
```

---

## 結果データ仕様 (JSON Schema)

```json
{
  "schema_version": 1,
  "issue": 22,
  "site_url": "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox",
  "data_origin": "synthetic",
  "execution": "executed",
  "po_approval_ref": "PO-APPROVED:#22-issuecomment-12345678",
  "items": [
    {
      "id": "V1",
      "status": "PASS",
      "observed_at": "2026-11-17T15:00:00Z",
      "executor_label": "tester-alpha",
      "evidence_ref": "evidence/v1.png",
      "note": "正常終了"
    }
  ]
}
```

### ステータス一覧
- `NOT_RUN`: 未実行（初期状態）
- `BLOCKED`: 前提条件未充足等により中断
- `PASS`: 検証合格（`executed` モードのみ記録可能）
- `FAIL`: 検証不合格（`executed` モードのみ記録可能）

---

## 検証ルールおよびエラーコード一覧

| コード | 種別 | 内容 |
|---|---|---|
| `E001` | ERROR | 基本メタデータの不正 (`schema_version != 1`, `issue != 22`, `data_origin != 'synthetic'`, 無効な `execution`) |
| `E002` | ERROR | 検証項目 ID の不整合（`V1`〜`V24` の欠落、重複、未知の ID） |
| `E003` | ERROR | 許容外のステータス値 |
| `E004` | ERROR | 誠実性ルール (HONESTY) 違反 (`not_executed` 時に `PASS` または `FAIL` を指定) |
| `E005` | ERROR | `executed` モード時の PO 承認参照欠落または正規表現不一致 (`^PO-APPROVED:#22-issuecomment-[0-9]+$`) |
| `E006` | ERROR | `executed` モード時の必須フィールド欠落 (`observed_at`, `executor_label`, `evidence_ref`) または日付書式不正 |
| `E007` | ERROR | サイト URL 違反（デモサイト、テナントルート、スペルミス `noijma`、クエリ/フラグメント/userinfo 混入、サンドボックス URL 以外） |
| `E008` | ERROR | シークレットパターンの検知 (Bearer, JWT/eyJ, client_secret, password=, sig=, Cookie:, 40文字以上Hex/Base64) |
| `E009` | ERROR | 個人情報 (PII) 違反: 許可外ドメインのメールアドレス検知（許可: `example.com`, `example.org`, `example.net`, `example.invalid`, `example.test`） |
| `E010` | ERROR | エビデンス参照不正（ローカル絶対パス `C:\`, `/Users/`、または `github.com/tanihidegit/nojima-crm-mock` 以外の外部 URL） |
| `W001` | WARN  | 個人情報 (PII) 警告: 日本の電話番号類似パターン検知（警告のみ、終了コードは 0） |
