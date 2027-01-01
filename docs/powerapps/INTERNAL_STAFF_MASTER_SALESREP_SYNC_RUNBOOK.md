# 社内担当者マスタ（InternalStaffMaster）未登録者補完ランブック（P1-2）

> **目的**: Power Apps 顧客カルテ `Screen1` の担当営業フィルタ（`ddFilterSalesRep`）が `社内担当者マスタ` を候補ソースとする一方、`顧客V1.SalesRep` に含まれる未登録担当者（`坂下` 131件、`村井` 70件、`板澤` 53件、`村椿` 33件、`水上` 33件 等）が選択できない問題を安全に解消する。  
> **対象リスト**: SharePoint リスト `社内担当者マスタ`（内部名 `InternalStaffMaster`）  
> **スキーマ変更の有無**: **不要**（`provisioning/schema/lists.json` の `InternalStaffMaster` 定義は現行のまま利用可能。HIGH 領域であるスキーマ変更を伴わないデータ補完作業）  
> **本 PR の範囲**: ツール・ランブック・オフライン検証の追加のみ。**SharePoint 実環境への直接変更は実施しない。**

---

## 1. 背景と前提

1. **表記不一致（Power Apps 側で解消済み）**:
   - `社内担当者マスタ.担当者名`（`Title`）はフルネーム（例: `若宮 兼太郎`、`友井 裕介`）、`顧客V1.SalesRep`（`担当営業`）は姓のみ（例: `若宮`、`友井`、`部長`、`柏原`、`坂下` 等）が大半を占める。
   - `Screen1.delegation-proposal.fx.yaml`（P1-2 修正後）では、`Screen1.OnVisible` で `colFilterSalesReps` 構築時に全角スペース正規化＋空白分割の先頭トークンを `MatchPrefix` として事前計算し、`StartsWith(担当営業, ddFilterSalesRep.Selected.MatchPrefix)` でサーバー側委任フィルタを実行する。
   - これにより、マスタにフルネーム（例: `坂下 〇〇`）を登録しても姓のみ（例: `坂下`）を登録しても、`顧客V1.SalesRep = "坂下"` の顧客を正しく抽出できる。
2. **未登録担当者の補完（本ランブックの対象）**:
   - マスタ自体に未登録の担当者は `ddFilterSalesRep` のドロップダウン候補に表示されない。
   - 既知の主な未登録候補（再点検時点）: `坂下`（131件）、`村井`（70件）、`板澤`（53件）、`村椿`（33件）、`水上`（33件）ほか。
   - 既存 `InternalStaffMaster` のスキーマ（`Title`, `Roles`［`営業担当` を含む 6 選択肢］, `IsActive`, `SortOrder`, `Notes`）でそのまま収容できるため、**`lists.json` の変更は不要**。

---

## 2. 事前確認（ドライラン監査・書込なし）

専用スクリプト [`tools/migration/sync_internal_staff_from_salesrep.py`](../../tools/migration/sync_internal_staff_from_salesrep.py) は既定で **dry-run（書込なし）** で動作する。

### 2.1 ローカル CSV エクスポートからの監査（オフライン）

SharePoint から `顧客V1`（`CustomerId`, `SalesRep` 列）および `社内担当者マスタ`（`Title`, `Roles`, `IsActive`, `SortOrder`, `Notes` 列）をローカルの `.gitignore` 領域（例: `data/real/staff_sync/`）へエクスポートし、以下を実行する。

```powershell
python -I tools/migration/sync_internal_staff_from_salesrep.py `
  --customers-csv data/real/staff_sync/customers_v1.csv `
  --staff-csv data/real/staff_sync/internal_staff_master.csv `
  --out-dir data/real/staff_sync/out_dryrun `
  --run-id STAFF-SYNC-202701 `
  --json
```

### 2.2 ライブ読み取りでの監査（書込なし・要一時トークン）

```powershell
$env:SHAREPOINT_ACCESS_TOKEN = "<Microsoft Entra Bearer Token>"
python -I tools/migration/sync_internal_staff_from_salesrep.py `
  --from-sharepoint `
  --site-url https://nojimak.sharepoint.com/sites/nojima-crm-sandbox `
  --out-dir data/real/staff_sync/out_dryrun `
  --run-id STAFF-SYNC-202701 `
  --json
```

出力される `internal_staff_sync_report.json` と `internal_staff_additions_plan.csv` で以下を確認する：
- `unregistered`: 現在の有効な `社内担当者マスタ` の `MatchPrefix` で 1 件もカバーされない `SalesRep` 値と顧客件数（件数降順）。
- `inactive_only`: 無効化済み（`IsActive = false`）の担当者のみに一致する `SalesRep` 値（退職者等）。重複登録を防ぐため自動追加はせず警告表示される。
- `prefix_collisions`: 同姓担当者（`SAME_PREFIX`）または姓の接頭辞重複（`PREFIX_SHADOW`、例: `林` vs `林田`）の検知結果。

---

## 3. オペレーター確認・マッピング CSV 作成（推奨）

実運用でフルネーム表記へ揃えたい場合、または役職名・退職者・不要値を仕分けしたい場合は、`--mapping-csv` を用意する（`.gitignore` 対象のローカル領域のみに保存し、**実名を含む CSV は絶対にリポジトリへコミットしない**）。

| 列名 | 必須 | 説明 | 例 |
|---|---|---|---|
| `SalesRep` | 必須 | `顧客V1.SalesRep` の元値 | `坂下` / `部長` |
| `Title` | 任意 | `社内担当者マスタ.担当者名` に登録する正式名（未指定時は `SalesRep` を使用）。先頭トークンが `SalesRep` に前方一致しない場合は fail-closed でエラー停止する | `坂下 〇〇` / `部長` |
| `Roles` | 任意 | セミコロン区切り役割（既定: `営業担当`）。`lists.json` 定義外の値はエラー停止 | `営業担当` / `物件所有者;営業担当` |
| `IsActive` | 任意 | `true` / `false`（既定: `true`）。過去担当でドロップダウンに出したくない場合は `false` または `Action=skip` | `true` |
| `SortOrder` | 任意 | 表示順（整数）。未指定時は既存最大値から 10 刻みで自動採番 | `110` |
| `Notes` | 任意 | 備考（未指定時は元値・件数・`RunId` を自動記録） | `顧客V1 既存担当補完` |
| `Action` | 任意 | `skip` を指定すると追加対象から除外 | `skip` |

マッピング適用後の dry-run を再実行し、`internal_staff_additions_plan.csv` をレビュー・承認する。

```powershell
python -I tools/migration/sync_internal_staff_from_salesrep.py `
  --customers-csv data/real/staff_sync/customers_v1.csv `
  --staff-csv data/real/staff_sync/internal_staff_master.csv `
  --mapping-csv data/real/staff_sync/staff_mapping.csv `
  --out-dir data/real/staff_sync/out_reviewed `
  --overwrite `
  --run-id STAFF-SYNC-202701 `
  --json
```

---

## 4. バックアップおよび実環境適用（オーナー承認後に実施）

1. **事前バックアップ**:
   - SharePoint `社内担当者マスタ`（`/Lists/InternalStaffMaster/AllItems.aspx`）の全アイテムを CSV エクスポートまたは `tools/backup/export_lists_dryrun.py` 相当の手順で保全する。
2. **適用実行（create-only・冪等）**:
   - スクリプトは既存アイテムの削除・上書きを一切行わず、直前にライブの `Title` 一覧を再取得して重複をスキップする。
   - 既定では sandbox サイト（`https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`）以外への `--apply` を fail-closed で拒否する。

```powershell
$env:SHAREPOINT_ACCESS_TOKEN = "<Microsoft Entra Bearer Token>"
python -I tools/migration/sync_internal_staff_from_salesrep.py `
  --from-sharepoint `
  --mapping-csv data/real/staff_sync/staff_mapping.csv `
  --out-dir data/real/staff_sync/out_apply `
  --run-id STAFF-SYNC-202701 `
  --apply `
  --json
```

> 少数件（5〜10 名程度）のみの場合は、承認済みの `internal_staff_additions_plan.csv` を参照しつつ SharePoint UI（`/Lists/InternalStaffMaster/NewForm.aspx`）から手動登録しても同一結果となる。

---

## 5. 適用後検証

1. **再監査（dry-run）**:
   - 同一コマンドを `--apply` なしで再実行し、`unregistered_distinct_salesrep`（スキップ指定分を除く）が `0` 件になったことを確認する。
2. **Power Apps 動作確認**:
   - `Screen1` を再表示（`OnVisible` 再実行）し、`ddFilterSalesRep` に追加した担当者および既存フルネーム担当者が表示されること、選択時に `顧客V1` の該当件数（例: `若宮 兼太郎` → `若宮` の顧客、`坂下` → 131 件等）がヒットすることを Power Apps Monitor（`$filter=startswith(SalesRep,'...')`）で確認する。

---

## 6. ロールバック手順

本作業は **新規アイテム追加のみ（非破壊）** であり、既存担当者・`顧客V1`・スキーマへの変更はない。
- **論理ロールバック（推奨）**: `Notes` に `RunId=STAFF-SYNC-202701` を含む追加アイテムの `IsActive`（有効）を `いいえ`（`false`）へ変更する。Power Apps `ddFilterSalesRep` の候補から即時除外され、参照整合性（商談の Lookup 等）も壊さない。
- **物理ロールバック（参照未使用時のみ）**: 追加直後で `商談.SalesOwnerLookup` 等から参照されていないことを確認のうえ、`apply_result.created` に記録された `Id` のみ削除する。
