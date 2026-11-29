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

- `WorkStatus`: 旧Excelの工事状況（旧3値）を 新8フェーズへ変換する（旧`計画`→`図面確定` / 旧`施工中`→`着工` / 旧`完成引渡済`→`引き渡し`。`LEGACY_WORK_STATUS_MAP`）。旧値以外はそのまま通し、loader の Choice 検証で停止する。
- `CustomerStatus`: 旧`完成引渡済`の工事（旧入力値で判定）→`OB` / 未決着商談（`見積`）→`商談中` / その他→`見込み`。`deals.csv` の `フェーズ` が語彙外（受注・失注・見積以外）なら停止し手動判定へ。
- 受注済み・工事中のみの顧客（仕様§10-A、PO未決）: 既定は空欄（未決）。`--ordered-in-progress-status 商談中|見込み` で明示指定。
- `WorkType`: 推測せず空欄。`BuildingType`（§10-E、PO未決）: 既定は空欄。`--building-type infer` で暫定推定（個人→戸建/法人→事務所）をオプトイン。
- `WorkId`: `W`+5桁。旧工事IDの数字部が10000以上、または桁違いで衝突する場合は停止。`--work-id-prefix P` は非対応。
- convert 出力に旧ID↔新IDの対応表 `work_id_crosswalk.csv`（`LegacyWorkId, WorkId, ContractCode`）を追加。出力先の保管場所はPO/管理者承認後（§10-B）。
- `売上計上日`（決定#6変更確定: `完成引渡日`/`CompletedOn` とは**別項目**）: 一致検査はしない。空欄も不一致・エラー扱いにせず、行も除外しない。新スキーマに列がないため seed へは出力せず、check の報告で `sales-recorded-on: present=N blank=M`（件数のみ）を出す。独立列（`SalesRecordedOn` 相当）の追加は `lists.json`（HIGH）の別PR・提案で、独立レビューと初回live前のPO/管理者承認が必要。旧 `--sales-date-mismatch` オプションは撤去した。

## 同梱データ

- **同梱の合成データ `data/*.csv`**: `P004`（施工中）の売上計上日は空欄だが、売上計上日は別項目のため `--mode check` / `--mode convert` とも停止しない（`sales-recorded-on: present=3 blank=1`）。テストも `data/` をそのまま入力に使う（以前の `fixtures/consistent/` は不要になり撤去）。`data/` は変更しない。
