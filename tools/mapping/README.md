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

## 変換ルール（Issue #80 / 仕様 `docs/mapping/MIGRATION_SEED_SPEC.md`）

> 仕様ファイルは PR #81 で追加される（main 未マージの間は #81 のブランチを参照）。

- `CustomerStatus`: 完成引渡済の工事→`OB` / 未決着商談（`見積`）→`商談中` / その他→`見込み`。`deals.csv` の `フェーズ` が語彙外（受注・失注・見積以外）なら停止し手動判定へ。
- 受注済み・工事中のみの顧客（仕様§10-A、PO未決）: 既定は空欄（未決）。`--ordered-in-progress-status 商談中|見込み` で明示指定。
- `WorkType`: 推測せず空欄。`BuildingType`（§10-E、PO未決）: 既定は空欄。`--building-type infer` で暫定推定（個人→戸建/法人→事務所）をオプトイン。
- `WorkId`: `W`+5桁。旧工事IDの数字部が10000以上、または桁違いで衝突する場合は停止。`--work-id-prefix P` は非対応。
- convert 出力に旧ID↔新IDの対応表 `work_id_crosswalk.csv`（`LegacyWorkId, WorkId, ContractCode`）を追加。出力先の保管場所はPO/管理者承認後（§10-B）。
- `売上計上日`≠`完成引渡日`（決定#6は暫定、会計責任者確認待ち。空欄を含め不一致。未完成工事の空欄を除外する扱いはPO/会計責任者確認事項で、既定はfail-closed）: 既定は停止。`--sales-date-mismatch exclude` で該当行を除外、`report` は check モード専用（convert は拒否）。報告は件数・行番号（row#N）・理由コードのみ。

## 同梱データとテストfixtureの使い分け

- **同梱の合成データ `data/*.csv`**: `P004`（施工中）の売上計上日が空欄。§6 は空欄も不一致とするため、既定の `--mode check` は次のとおり **fail-closed で停止する（意図どおり。PO決定#6・会計責任者確認待ち）**。
  ```
  legacy-map: FAIL code=SALES_DATE_MISMATCH dataset=projects label=row#5
  ```
  （終了コード1）。不一致の件数・行だけ見たい場合は `--mode check --sales-date-mismatch report`（`sales-date-mismatch: count=1 rows=row#5 code=SALES_DATE_MISMATCH`）。この停止は `TestBundledSyntheticData` が `data/` に対して直接検証する。`data/` は変更しない。
- **テスト用fixture `tools/mapping/fixtures/consistent/`**: `data/` の複製で、`P004` の売上計上日のみ完成引渡日に揃えたもの。変換の正常系テストはこちらを使う（`data/` との差分が P004 の売上計上日だけであることもテストで固定）。
