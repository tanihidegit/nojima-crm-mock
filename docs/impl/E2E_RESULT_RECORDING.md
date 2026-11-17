# オフライン E2E 結果記録・検証ツール仕様 (Issue #22)

## 概要

本ツール (`tools/e2e_record/record.py`) は、SharePoint 実機サンドボックス環境における検証項目 `V1` 〜 `V24` の結果記録、整合性バリデーション、および進捗要約レポートをオフラインで実施するためのヘルパーです。

- **Python 標準ライブラリのみ使用**: `python -I` で実行可能
- **完全オフライン動作**: 外部ネットワーク、M365、SharePoint、Git リモート等への通信は一切行いません
- **誠実性・改ざん防止**: 未実行 (`not_executed`) 状態での PASS/FAIL 記録を拒絶
- **情報漏洩防止**: シークレットスキャンおよび PII スキャンを標準搭載（辞書の値だけでなくキー名も再帰的に走査。なお、本スキャンはベストエフォートのヒューリスティックであり、包括的な DLP [Data Loss Prevention] を提供するものではありません）
- **厳格なスキーマ検証**: 定義外の未知キー混入を検知・拒絶（E011）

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
最初に完全なバリデーションを実行し、検証エラーが0件かつ `executed` モードで全24項目 (`V1`〜`V24`) がそれぞれ正確に1回ずつ存在してすべて `PASS` の場合のみ `COMPLETE`（終了コード `0`）と判定します。
バリデーションエラーがなく未達成の場合は `INCOMPLETE (n PASS / 24)`（終了コード `2`）を出力します。
重複 ID（例: 24個のV1）、シークレット混入、デモサイトURL、型不正など、いかなるバリデーションエラーが存在する場合も `INVALID` を出力し、終了コード `1` を返します。

- 終了コード:
  - `0`: COMPLETE (検証エラー0件、かつ全24項目が `executed` モードで PASS)
  - `2`: INCOMPLETE (検証エラー0件、未完了状態)
  - `1`: INVALID (バリデーションエラーあり、またはファイル読込失敗)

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

### 許容キー仕様 (E011 制限)
スキーマの厳格性を担保するため、以下のキーのみが許可されます。これら以外の未知キーが含まれる場合は `E011` エラーとなり、安全のためキーテキストはエコーされず `key[<redacted>]` および件数が表示されます。

- **トップレベル許容キー (7種)**: `schema_version`, `issue`, `site_url`, `data_origin`, `execution`, `po_approval_ref`, `items`
- **アイテム許容キー (6種)**: `id`, `status`, `observed_at`, `executor_label`, `evidence_ref`, `note`（未実行時のオプションキー省略は引き続き許容）

### ステータス一覧
- `NOT_RUN`: 未実行（初期状態）
- `BLOCKED`: 前提条件未充足等により中断
- `PASS`: 検証合格（`executed` モードのみ記録可能）
- `FAIL`: 検証不合格（`executed` モードのみ記録可能）

---

## 検証ルールおよびエラーコード一覧

| コード | 種別 | 内容 |
|---|---|---|
| `E001` | ERROR | 基本メタデータの不正 (`schema_version != 1`, `issue != 22`, `data_origin != 'synthetic'`, 無効または文字列型以外の `execution`) |
| `E002` | ERROR | 検証項目 ID の不整合（`V1`〜`V24` の欠落、重複、未知の ID、オブジェクト/文字列型以外の要素） |
| `E003` | ERROR | 許容外のステータス値、または文字列型以外のステータス |
| `E004` | ERROR | 誠実性ルール (HONESTY) 違反 (`not_executed` 時に `PASS` または `FAIL` を指定) |
| `E005` | ERROR | `executed` モード時の PO 承認参照欠落、型不正、または正規表現完全一致失敗 (`^PO-APPROVED:#22-issuecomment-[0-9]+$` / ASCII数字のみ / 末尾改行拒絶) |
| `E006` | ERROR | `executed` モード時の必須フィールド欠落 (`observed_at`, `executor_label`, `evidence_ref`)、型不正、または日付書式不正 |
| `E007` | ERROR | サイト URL 違反（`https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` への完全一致必須。空白・改行・末尾スラッシュ・大文字ホスト・スキーム・デモサイト・テナントルート・スペルミス `noijma`・クエリ/フラグメント/userinfo 混入をすべて拒絶） |
| `E008` | ERROR | シークレットパターンの検知 (Bearer, JWT/eyJ, client_secret, password=, sig=, Cookie:, 40文字以上Hex/Base64。辞書キー名および値を再帰走査し、NFKC正規化およびゼロ幅等のCf文字除去後に検出。キー名がフラグされた場合はキーテキストをエコーせず `key[<redacted>]` と報告) |
| `E009` | ERROR | 個人情報 (PII) 違反: 許可外ドメインのメールアドレス検知（許可: `example.com`, `example.org`, `example.net`, `example.invalid`, `example.test`。全角@等もNFKC正規化後に検出。キー名の場合はエコーせずマスク） |
| `E010` | ERROR | エビデンス参照不正（相対ラベル・相対ファイル名 [スキームなし、先頭スラッシュ・バックスラッシュなし、ドライブレターなし、`..` パスセグメントなし、制御文字なし]、または `https://github.com/tanihidegit/nojima-crm-mock/` URL のみ許可。`file:`, `javascript:`, `data:` 等のスキームや userinfo は拒絶） |
| `E011` | ERROR | 未許可キーの検知（トップレベル許容キー: `schema_version`, `issue`, `site_url`, `data_origin`, `execution`, `po_approval_ref`, `items`、アイテム許容キー: `id`, `status`, `observed_at`, `executor_label`, `evidence_ref`, `note` 以外のキーを拒絶。未知キー名はエコーせず `key[<redacted>]` および件数を報告） |
| `W001` | WARN  | 個人情報 (PII) 警告: 日本の電話番号類似パターン検知（警告のみ、終了コードは 0。キー名の場合はエコーせずマスク） |
