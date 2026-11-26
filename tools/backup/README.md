# tools/backup

バックアップ運用([docs/ops/BACKUP_STRATEGY.md](../../docs/ops/BACKUP_STRATEGY.md))の**オフライン確認用ツール**。

- 標準ライブラリのみ・**ネットワーク通信なし**・SharePoint/M365 に接続しない。
- 実際のバックアップ(エクスポート)は代替しない。モック CSV から「JSON ダンプの形(件数・列)」を確認するドライラン。

## export_lists_dryrun.py

```
python -I tools/backup/export_lists_dryrun.py [--sites A,B] [--lists customers,properties] [--source-dir DIR] [--out-dir DIR]
```

| 引数 | 内容 |
|---|---|
| `--sites` | 対象サイト(カンマ区切り)。指定時は `<source-dir>/<site>/<list>.csv` を読む。省略時は `<source-dir>/<list>.csv`(サイト名 `mock`)。 |
| `--lists` | 対象リスト(カンマ区切り)。省略時はディレクトリ内の全 CSV。 |
| `--source-dir` | モック CSV のルート。既定 `provisioning/sample`。 |
| `--out-dir` | 指定時のみ `<out-dir>/<site>/<list>.json` を書く。**省略時は何も書かない(dry-run)**。 |

JSON ダンプ形式: `{"site", "list", "source": "mock-csv", "count", "columns", "items": [...]}`(BOM 除去・UTF-8)。

終了コード: 0 = 成功 / 2 = 入力エラー(ソース無し・不正な名前)。サイト名・リスト名は英数字と `_ . -` のみ許可(パストラバーサル防止)。

## テスト

```
python -I tools/backup/tests/test_export.py
python tools/ci/run_all_tests.py      # suite: backup_export
```
