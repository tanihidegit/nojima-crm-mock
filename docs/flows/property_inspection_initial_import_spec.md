# 点検実績 初期データ投入スクリプト スペック（`tools/crm_intake/inspection_initial_import.py`）

> 状態: **スペックのみ（docs・LOW）**。スクリプト本体は未実装。実装は別 PR。実テナントへの書込みは行わず、出力は検証用の JSON/CSV と照合レポートに限る。
> 関連: [点検・アフター閲覧タブ仕様](../powerapps/PROPERTY_INSPECTION_VIEW_SPEC.md)（Excel 列との対応）、[リマインドフロー設計](property_inspection_reminder.md)、[テスト計画](property_inspection_reminder_test_plan.md)。

## 1. 目的

顧客名簿（Excel 原本）の点検実績列を `PropertyInspection` へ取り込む。リマインドフローの**重複チェックの前提**であるため、フロー有効化より先に実施する。

## 2. 入出力

| 項目 | 内容 |
|---|---|
| 入力 | 顧客名簿（`.xlsx`/`.csv`）、物件マスタのエクスポート（`PropertyId`, `CustomerCode`, 名簿との突合キー）、既存 `PropertyInspection` のエクスポート（再実行時の重複確認） |
| 出力 | `out/inspection_import_<RunId>.json`（投入候補行）、`out/inspection_import_<RunId>_report.md`（件数・除外理由・要確認一覧） |
| CLI | `python -I tools/crm_intake/inspection_initial_import.py --roster <path> --properties <path> [--existing <path>] --run-id <id> --out <dir> [--dry-run]` |
| 既定動作 | `--dry-run` が既定。実テナント API は呼ばない（投入は既存の loader／手動インポート手順に渡す） |
| 依存 | 標準ライブラリ＋既存の `tools/crm_intake` / `tools/opp_to_work/store.py` の流儀（`openpyxl` が必要な場合のみ追加。新規外部依存は避ける） |

## 3. 列マッピング

名簿の実列名・セル書式（日付／「済」／○×）は**リポジトリに原本が無く未確認**。原本確認後に確定する。以下は想定。

| 名簿列 | `InspectionType` | 備考 |
|---|---|---|
| 3ヶ月点検 | `3ヶ月点検` | |
| 6ヶ月点検 | `6ヶ月点検` | |
| 12ヶ月点検 | `12ヶ月点検` | 1 年点検相当 |
| 2年点検 / 3年点検 / 4年点検 | 同名 | `4年点検` は取込のみ（自動生成対象外） |
| 最終巡回 | `最終巡回` | |
| クレーム | `クレーム` | 詳細案件は `AfterService` 側。本スクリプトは 1 行のみ作る |

> 設計書 G2 の追加 Choice（`1ヶ月点検`・`5年点検`・`10年点検`）の名簿列が存在する場合は、G2 反映後に同様にマップする。

### セル値 → 列

| セル値 | `InspectionStatus` | `ScheduledOn` | `PerformedOn` |
|---|---|---|---|
| 日付（有効） | `実施済` | 空 | その日付 |
| 「済」「○」等の実施表記のみ（日付なし） | `実施済` | 空 | 空（レポートに要確認として列挙） |
| 「×」「未」等 | `未実施` | 空 | 空 |
| 「対象外」「－」 | `対象外` | 空 | 空 |
| 空欄 | **行を作らない** | | |
| 解釈不能 | 行を作らず、要確認一覧へ（値は推測しない） | | |

実施表記の語彙・「日付＋記号」混在の扱いは、原本の値分布を集計してから確定する（スクリプトの `--profile` オプションで列ごとの値分布を出す）。

## 4. 共通ルール

- **物件突合**: 名簿行 → `Properties` は `CustomerCode` ＋ 正規化住所／物件識別で照合（[物件・顧客の突合方針](../customer_data/PROPERTY_OPPORTUNITY_AFTERCARE_IMPLEMENTATION.md)）。複数候補・不一致は**自動投入せず**要確認一覧へ。住所一致のみを根拠にした自動統合はしない。
- **必須列**: `InspectionId`（`IN-` + 4 桁。既存最大の次から連番。再実行で再利用しない）、`Property`（Lookup 用 ID）、`PropertyCode`、`InspectionType`、`InspectionStatus`。`CustomerCode` は物件から転記。
- **`RunId`**: `INSPIMP-<yyyymmdd>-<n>`。ロールバックは `RunId` 一括削除。
- **冪等**: キー `PropertyCode + InspectionType`。`--existing` に同キーがあれば出力しない（件数をレポート）。同一入力内の同キー重複はエラー（先頭採用にしない）。
- **日付**: `yyyy-MM-dd`、JST 日付として扱う。範囲外（1990 年未満・今日より 1 年超先）は要確認一覧へ。
- **個人情報**: レポート・ログには業務 ID と件数のみ。氏名・住所・電話・メールは出さない。
- **`Inspector` / `ResultNote`**: 名簿に該当列があれば投入。無ければ空。

## 5. レポート

- 入力行数、物件突合成功／失敗／複数候補、種別ごとの作成件数、ステータス別件数
- スキップ内訳（既存重複・空欄・解釈不能・日付範囲外）
- 要確認一覧（行番号＋業務 ID＋理由コード。セル生値は載せない）

## 6. テスト（実装 PR で追加）

`tools/crm_intake/tests/test_inspection_initial_import.py`（合成データのみ）:

1. 8 種別の列を各ステータスパターンで取り込み、期待どおりの `InspectionStatus` / 日付になる。
2. 空欄は行を作らない／解釈不能は要確認へ。
3. 既存と同キーは出力されず、再実行で件数が増えない（冪等）。
4. 同一入力内の同キー重複はエラー。
5. 物件の複数候補・不一致は投入されない。
6. 出力・レポートに PII が含まれない。
7. `InspectionId` が既存最大の次から連番で、欠番・重複なし。
8. 取込後の出力に対し、リマインドの重複チェック（同一物件・同一種別）がスキップとなる（フロー判定ロジックの Python 参照実装と照合）。

## 7. 実施順序と未確認事項

1. 名簿原本の列名・セル書式の確認（`--profile`）→ マッピング確定。
2. `--dry-run` でレポート確認 → オーナー承認。
3. 既存ローダー／手動手順で sandbox 投入 → 件数照合。
4. その後にリマインドフローを有効化。

未確認: 名簿の実列名・書式、突合キー、`InspectionId` の採番責任（設計書 G3）、`1ヶ月点検` 等の Choice 追加（G2）。
