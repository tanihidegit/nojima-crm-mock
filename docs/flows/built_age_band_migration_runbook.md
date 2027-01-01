# 物件リスト `BuiltAgeBand`（築年帯）旧値一括移行ランブック

> **目的**: SharePoint 物件リスト（内部名 `Properties` / 表示名 `物件`）の `BuiltAgeBand` 列に残存する旧値（689 件）＋空欄かつ `CompletionDate` あり（2 件）＝計 **691 件以上**（既存 `20年以上` の再分類を含め最大 963 件）を、リポジトリ正本（`provisioning/schema/lists.json`）の新 8 区分へ安全に一括移行する。  
> **対象ツール**: [`tools/migration/builtageband_migration.py`](../../tools/migration/builtageband_migration.py)  
> **スキーマ変更の有無**: **不要**（`provisioning/schema/lists.json` の `Properties.BuiltAgeBand` 8 区分定義をそのまま参照。HIGH 領域の変更なし）  
> **関連ランブック**: [built_age_band_flow_remediation_runbook.md](built_age_band_flow_remediation_runbook.md)（既存 3 フロー停止・`flow09`/`flow10` 導入手順）、[built_age_band_package_import_runbook.md](built_age_band_package_import_runbook.md)  
> **本 PR の範囲**: ツール・ユニットテスト・ランブックの追加のみ。**SharePoint 実環境および実データへの直接変更は実施しない。**

---

## 1. SSOT 仕様と移行ルール

### 1.1 正本 8 区分（`provisioning/schema/lists.json` — `Properties.BuiltAgeBand`）

| 種別 | 選択肢（SSOT 順） | 本ツールの扱い |
|---|---|---|
| 自動算定 6 区分 | `1ヶ月点検` / `1年点検` / `2年点検` / `10年点検` / `20年点検` / `20年以上` | `CompletionDate`（竣工年月日・JST）から PR #340 の暦年差ルールで算定 |
| 保護 2 区分 | `未実施` / `要望なし` | **自動算定禁止・上書き禁止**（常に `PROTECTED_VALUE` としてスキップ） |

### 1.2 算定ルール（`Flow09` / `Flow10` / `tools/powerapps/built_age_band_sync.py` と完全一致）

基準日 `today_jst`（既定: 実行日の JST。`--as-of YYYY-MM-DD` で固定可能）と `CompletionDate`（JST 日付）の暦年差 `age_years = today_jst.year - completion_date_jst.year` で目標区分を算出する。

| 条件（`age_years`） | 移行後の `BuiltAgeBand` |
|---|---|
| `age_years < 1`（0 年） | `1ヶ月点検` |
| `age_years < 2`（1 年） | `1年点検` |
| `age_years < 3`（2 年） | `2年点検` |
| `age_years <= 10`（3〜10 年） | `10年点検` |
| `age_years <= 20`（11〜20 年） | `20年点検` |
| `age_years > 20`（21 年以上） | `20年以上` |

**安全上の制約（fail-closed）**:
- `CompletionDate` が未設定（空欄・64 件相当）のアイテムは **常にスキップ**（`MISSING_COMPLETION_DATE`）。`BuiltYear` への推測フォールバックは行わない。
- `CompletionDate` が 1900 年未満・不正日付・未来日のアイテムは **スキップ**（`INVALID_COMPLETION_DATE` / `FUTURE_COMPLETION_DATE`）。
- 保護 2 区分（`未実施` / `要望なし`）は **モードを問わず常にスキップ**（`PROTECTED_VALUE`）。
- 未知文字列（旧 4 区分・SSOT 8 区分・空欄のいずれにも該当しない値、廃止ラベル `築5年未満` / `5〜10年` 等を含む）は **スキップ**（`UNKNOWN_CURRENT_VALUE`）し、レポートの `unknown_values` / `warnings` に記録する。

### 1.3 観察済み旧値とスコープモード

実機監査（2026-12-29 時点・全 1,027 件）で観察された旧値は次の 4 種類であり、旧レンジと新点検区分は 1 対 1 対応ではないため、`CompletionDate` を正として算定する。

| 現在の値 | 実機監査件数 | 移行先（`CompletionDate` により決定） |
|---|---:|---|
| `築2年未満` | 2 | `1ヶ月点検` / `1年点検` / `2年点検` 等 |
| `2〜10年` | 295 | `2年点検` / `10年点検` 等 |
| `10〜20年` | 322 | `10年点検` / `20年点検` 等 |
| `平成6年以前` | 70 | `20年以上` |
| （空欄・`CompletionDate` あり） | 2 | `CompletionDate` に応じた自動算定 6 区分 |
| `20年以上`（既存 SSOT 値） | 272 | 既定モードでは `age_years <= 20` 等の不一致行のみ再分類（`--legacy-only` ではスキップ） |
| （空欄・`CompletionDate` なし） | 64 | 常にスキップ（空欄維持） |

- **既定モード（`--legacy-only` なし）**: `Flow10` の `allowLegacyValueMigration=true` と同一スコープ（旧値 689 件 ＋ 空欄かつ `CompletionDate` あり 2 件 ＋ 既存自動算定値の差分再分類 ＝ **691〜963 件**）。
- **`--legacy-only` モード**: 観察済み旧値 689 件 ＋ 空欄かつ `CompletionDate` あり 2 件（＝ **691 件**）のみを対象とし、既に SSOT 自動算定値（例: `20年以上`）が入っている行はスキップ（`EXISTING_SSOT_SKIPPED_LEGACY_ONLY`）。

---

## 2. 事前前提条件（実環境実行前）

1. **既存 Power Automate 築年帯フロー 3 本の停止確認（必須）**:
   - [built_age_band_flow_remediation_runbook.md](built_age_band_flow_remediation_runbook.md) の Phase 0 に従い、`物件 築年帯自動振り分け`・`物件_築年帯自動設定`・`物件 築年帯年次更新` がすべて **OFF** であること、また新フロー `flow09` / `flow10` も **OFF** であることを確認する（移行中の競合・再トリガー防止）。
2. **PO 承認**:
   - PR #340 の暦年差ルール適用、`CompletionDate` 欠損 64 件の空欄維持、および既定モード（691〜963 件）か `--legacy-only`（691 件）かのスコープ承認を得る。
3. **事前バックアップ**:
   - SharePoint `物件` リスト（sandbox GUID `274d16a4-25c7-426c-9df6-236f291cb48e`）の現行 `ID`, `PropertyId`, `CompletionDate`, `BuiltYear`, `BuiltAgeBand`, `Modified` を `.gitignore` 対象のローカル領域（例: `data/real/builtageband/`）へエクスポートし、**絶対にリポジトリへコミットしない**。

---

## 3. 実行手順

### 3.1 Step 1: ドライラン（既定・SharePoint 書込なし）

#### A. ローカル CSV からのオフライン検証

```powershell
python -I tools/migration/builtageband_migration.py `
  --input-csv data/real/builtageband/properties_backup.csv `
  --out-dir data/real/builtageband/out_dryrun `
  --as-of 2027-01-02 `
  --run-id BUILTAGE-MIG-202701 `
  --json
```

#### B. SharePoint REST API ライブ読取でのドライラン（書込なし）

```powershell
$env:SHAREPOINT_ACCESS_TOKEN = "<Microsoft Entra Bearer Token>"
python -I tools/migration/builtageband_migration.py `
  --from-sharepoint `
  --site-url https://nojimak.sharepoint.com/sites/nojima-crm-sandbox `
  --list-guid 274d16a4-25c7-426c-9df6-236f291cb48e `
  --out-dir data/real/builtageband/out_dryrun `
  --as-of 2027-01-02 `
  --run-id BUILTAGE-MIG-202701 `
  --json
```

> 旧値 689 件＋空欄 2 件（691 件）のみに限定して確認・適用する場合は `--legacy-only` を付与する。  
> スキップ行も含めて全件 CSV 出力したい場合は `--include-skipped` を付与する。

#### ドライラン出力の確認項目

出力ディレクトリに以下 2 ファイルが生成される（顧客名・住所等の PII は一切出力しない）：
- `builtageband_migration_plan.csv`: 変更対象一覧（`ItemId, PropertyId, CompletionDate, CurrentBuiltAgeBand, TargetBuiltAgeBand, Action, Reason, Modified`）。ロールバック用の変更前後証跡も兼ねる。
- `builtageband_migration_report.json`: 件数サマリー（`counts`）、現在値分布（`current_band_distribution`）、移行先分布（`target_band_distribution`）、旧→新遷移マトリクス（`transition_matrix`）、未知値（`unknown_values`）、警告（`warnings`）。

確認ポイント：
1. `counts.planned_updates` が想定レンジ（既定モード: 691〜963 件、`--legacy-only`: 691 件）に収まっていること。
2. `counts.skipped_missing_completion_date` が欠損件数（64 件前後）と整合すること。
3. `counts.skipped_protected` に対象の `未実施` / `要望なし` が保護されていること。
4. `unknown_values` や `warnings` に想定外の値が含まれていないこと。

### 3.2 Step 2: 段階適用（`--apply`・オプトイン）

`--apply` は以下の安全機構を備えている：
- 既定でサンドボックスサイト（`https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`）以外を fail-closed で拒否（他サイトは `--allow-non-sandbox` 明示が必要）。
- 1 件ずつ `GET /items(<id>)` で最新状態を再取得し、`Id`・`Modified`・保護区分・目標区分を再検証したうえで、`X-HTTP-Method: MERGE` + `IF-MATCH: <etag>` で **`BuiltAgeBand` の 1 列のみ** を部分更新する。
- サーキットブレーカー `--max-updates`（既定 **50 件**）により段階実行が可能。HTTP 429 / 503 は有界リトライ（最大 2 回）、HTTP 412（同時更新競合）はスキップ計上し上書きしない。

#### 第 1 バッチ（最大 50 件でパイロット適用）

```powershell
$env:SHAREPOINT_ACCESS_TOKEN = "<Microsoft Entra Bearer Token>"
python -I tools/migration/builtageband_migration.py `
  --from-sharepoint `
  --apply `
  --list-guid 274d16a4-25c7-426c-9df6-236f291cb48e `
  --max-updates 50 `
  --delay-ms 100 `
  --out-dir data/real/builtageband/out_apply_batch1 `
  --run-id BUILTAGE-MIG-202701-B1 `
  --json
```

第 1 バッチ後、以下を確認する：
1. `apply_result.applied_count == 50`、`apply_result.error_count == 0`、`apply_result.concurrent_skip_count == 0`。
2. SharePoint の「築年帯別ボード」で更新済み 50 件が新レーンへ正常表示され、他列（`Title`・`CompletionDate` 等）が変化していないこと。
3. Power Automate 側で意図しないスロットリング・連鎖起動が発生していないこと。

#### 残件の段階実行

問題なければ、`--out-dir` と `--run-id` をバッチごとに分けて繰り返し実行する（または承認のもと `--max-updates` を調整）。`apply_result.remaining_needs_rerun` が `false` かつ `counts.planned_updates == 0` になるまで実施する。

---

## 4. 適用後検証

1. **再ドライラン（冪等性確認）**:
   - Step 1-B と同一コマンドを `--apply` なしで再実行し、`counts.planned_updates == 0` であることを確認する。
2. **ボードビュー確認**:
   - SharePoint `物件` リストの『築年帯別ボード』を開き、旧ゴースト 4 レーン（`築2年未満`・`2〜10年`・`10〜20年`・`平成6年以前`）が消滅し、新 8 区分（＋未割り当て 64 件）へ収束していることを確認する。
3. **Power Apps 確認**:
   - `Screen1` の物件編集モーダルで `ddPropAgeBand`（`Choices(物件.築年帯)`）が正しく表示されることを確認する。
4. **フロー再開（別工程）**:
   - 移行完了後、[built_age_band_flow_remediation_runbook.md](built_age_band_flow_remediation_runbook.md) の Phase 3 手順に従い、`flow09`（`dryRun=false`, `allowLegacyValueMigration=false`）および `flow10`（`allowLegacyValueMigration=false`）の通常運用へ移行する。

---

## 5. ロールバック手順

- 異常・想定外の分類を検知した場合、直ちにバッチ実行を停止する（既存フローは OFF のまま維持）。
- 事前バックアップ CSV および各バッチの `builtageband_migration_plan.csv`（`ItemId`・`CurrentBuiltAgeBand`・`TargetBuiltAgeBand`）と `builtageband_migration_report.json`（`apply_result.applied_items`）から変更済みアイテム ID と変更前の値（`From`）を特定し、PO 承認のうえ SharePoint REST API または管理手順で `BuiltAgeBand` のみを元の値へ復元する。
- スキーマ変更は伴わないため、リスト定義・列定義のロールバックは不要。

---

## 6. オフライン検証コマンド（CI 証跡）

```powershell
python -X utf8 tools/migration/tests/test_builtageband_migration.py -v
python -X utf8 tools/powerapps/built_age_band_sync.py
python -I tools/ci/run_all_tests.py
```
