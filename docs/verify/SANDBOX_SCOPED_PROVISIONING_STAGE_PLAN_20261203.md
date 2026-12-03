# Sandbox Scoped Provisioning Stage Plan & Metadata Comparison (2026-12-03)

- **分類**: Docs-only（LOW） / 読取専用比較・段階適用計画（実機未適用）
- **対象サイト（境界）**: `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` のみ（旧デモ `/sites/nojima-crm-mock`・本番・他サイトは対象外）
- **観測メタデータ出典（Observed Metadata）**:
  - 主出典: Orca Item #75 棚卸し結果（2026-12-03 10:30–10:33 JST、REST API 読取専用メタデータ取得）— リポジトリ内サニタイズ要約: [`evidence/powerapps_crm_inventory_20261203.md`](../../evidence/powerapps_crm_inventory_20261203.md)
  - 補助出典（部分確認）: PR #206（`docs/sharepoint-audit-20261202`、HEAD `0a71b614ad0abeb1f860cc2d1ac9b999b6648b7a`、**OPEN / 未マージ**）の `evidence/sharepoint-schema-audit-20261202.md`（2026-12-02 `AfterService` UI 部分確認）
- **意図スキーマ出典（Intended Schema / SSOT）**: `origin/main` コミット `71c60fd` の `provisioning/schema/lists.json`（`schemaSha256`: `5c0fc734b21930a8cf401e18d5cac6f759b0f752f9e311f749a0d230d49d711a`）
- **スコープ実行ツール参照 PR**: PR #207（`tanihidegit/scoped-provisioning`、HEAD `d3954e29fe0c7737468f7eb6eafce47160368664`、**OPEN / 未マージ**）
- **実施境界**: 本書の作成にあたり、Power Apps / SharePoint 操作、プロビジョニング実行、データ・サイト権限変更、`provisioning/schema/lists.json` 編集、公開、マージは一切行っていない。

---

## 1. 観測メタデータと意図スキーマの区分原則

本書では、以下の 3 区分を厳密に分けて記述する。

1. **観測メタデータ（Observed Metadata）**: 2026-12-03 10:30–10:33 JST の Item #75 読取専用 REST 棚卸し（[`evidence/powerapps_crm_inventory_20261203.md`](../../evidence/powerapps_crm_inventory_20261203.md)）および PR #206 部分確認（`AfterService` の `AssignedToPerson` UI 不在・`Status` 候補一致）により確認された実機事実のみ。
2. **意図スキーマ（Intended Schema / SSOT）**: `origin/main`（`71c60fd`）の `provisioning/schema/lists.json`（全 8 SharePointリスト、カスタム列 120 列）に定義された目標構成。
3. **未詳・要追加確認（Not Itemized in Summary）**: Item #75 要約表に個別列挙されていない残余列（Choice 候補、User 列、日付・メモ列、各リストの現在の総索引数、ビュー定義詳細）。これらについては推測で一致・不一致を断定せず、適用前ゲート（§5.1）で全列フルスナップショット（`tools/schema_diff/schema_diff.py`）による確認対象とする。

> **番号の区別**: 本リポジトリの GitHub Issue #75（`[HIGH・要独立レビュー] RunLock`）は `tools/sandbox_client/run_sandbox.py` の排他ロック課題であり、本書の出典である Orca Item #75 とは別件である。

---

## 2. 意図スキーマ（Intended Schema：`origin/main` `71c60fd`）基準値

以下は **設計正本（意図スキーマ）** であり、実機状態ではない。

| 内部名（意図URL名） | 表示名 | カスタム列数 | 必須列数 | 索引列数 / 20上限 | 一意キー列 | Choice列数 | User列 | 参照列（→ `List.Field`） | 定義ビュー数 |
|---|---|---:|---:|---:|---|---:|---|---|---:|
| `CustomersV1` | 顧客V1(検証用) | 12 | 1 | 7 / 20 | `CustomerId` | 3 | なし | なし | 2（`顧客検索`, `ステータス別`） |
| `Properties` | 物件 | 12 | 4 | 8 / 20 | `PropertyId` | 2 | なし | `Customer` → `CustomersV1.CustomerId`（必須・索引） | 1（`顧客別物件`） |
| `WorkHistory` | 工事履歴 | 29 | 5 | **19 / 20** | `WorkId` | 7 | `AssignedToPerson`, `PlannerPerson`, `DesignerPerson` | `Customer` → `CustomersV1.CustomerId`（必須・索引）<br>`Property` → `Properties.PropertyId`（任意・索引）<br>`Opportunity` → `Opportunities.OpportunityId`（任意・索引） | 2（`顧客別工事履歴`, `進行中の工事`） |
| `ActivityLogs` | 活動履歴 | 11 | 4 | 4 / 20 | なし | 3 | `AssignedTo` | `CustomerId` → `CustomersV1.CustomerId`（必須・索引）<br>`WorkId` → `WorkHistory.WorkId`（任意・索引） | 0 |
| `Opportunities` | 商談 | 22 | 5 | 16 / 20 | `OpportunityId` | 7 | `SalesOwnerPerson` | `CustomerId` → `CustomersV1.CustomerId`（必須・索引）<br>`WorkId` → `WorkHistory.WorkId`（任意・索引）<br>`Property` → `Properties.PropertyId`（任意・索引） | 4（`進行中の商談`, `フェーズ別商談`, `顧客別商談`, `終了商談一覧`） |
| `AfterService` | アフター管理 | 19 | 8 | 10 / 20 | `AfterServiceId` | 5 | `AssignedToPerson` | `Customer` → `CustomersV1.CustomerId`（任意・非索引）<br>`Property` → `Properties.PropertyId`（任意・非索引）<br>`RelatedWork` → `WorkHistory.WorkId`（任意・索引） | 3（`定期点検予定`, `未完了アフター`, `物件別アフター履歴`） |
| `Vendors` | 業者マスタ | 5 | 5 | 5 / 20 | `VendorId` | 2 | なし | なし | 0 |
| `SubcontractAssignments` | 協力業者割当 | 10 | 6 | 8 / 20 | `AssignmentId` | 1 | なし | `Property` → `Properties.PropertyId`（必須・索引）<br>`Work` → `WorkHistory.WorkId`（任意・索引）<br>`Vendor` → `Vendors.VendorId`（必須・索引） | 0 |

---

## 3. リスト別 比較結果（Observed Metadata vs Intended Schema）

### 3.1 既存 5 リスト + 未作成 3 リスト 比較総括表

| 意図内部名（表示名） | 観測状態（Item #75, 2026-12-03） | URLパス比較（観測 vs 意図） | 確認済みの一致点 | 確認済みの差分・ギャップ | Item #75 要約表で未詳（適用前フルダンプ確認対象） |
|---|---|---|---|---|---|
| **`CustomersV1`**<br>（顧客V1(検証用)） | 存在 / 30 件<br>GUID: `8cd9e8da-66bb-4d41-b9dd-a24b3779c35a`<br>ビュー: 4（既定: すべてのアイテム） | **乖離**<br>観測: `/Lists/V1`<br>意図: `Lists/CustomersV1` | ・`CustomerId`: Required / Indexed / Unique<br>・参照列なし | ・**URLパスが `/Lists/V1`**（PR #207 dependency-only 解決に影響。§4.2 参照） | 残り 11 列（`CustomerType`, `CustomerStatus`, `SalesRep`, `Area`, `RegisteredOn`, `LastContactOn`, `NameNormalized`, `DedupState` 既定値, `MergedIntoId`, `RunId`, `LastContactNote`）の属性・総索引数・ビュー詳細 |
| **`Properties`**<br>（物件） | 存在 / 30 件<br>GUID: `274d16a4-25c7-426c-9df6-236f291cb48e`<br>ビュー: 3（既定: すべてのアイテム） | **乖離**<br>観測: `/Lists/List`<br>意図: `Lists/Properties` | ・`PropertyId`: Required / Indexed / Unique<br>・`CustomerCode`: Required / Indexed<br>・`Customer` → 顧客V1 (`CustomerId`, Required, Indexed) | ・**URLパスが `/Lists/List`**（PR #207 dependency-only 解決に影響。§4.2 参照） | 残り 9 列（`City`, `BuildingType`, `BuiltYear`, `RunId`, `BuiltAgeBand`, `PostalCode`, `StreetAddress`, `AddressNormalized`, `BuildingName`）の有無・Choice候補・総索引数・ビュー詳細 |
| **`WorkHistory`**<br>（工事履歴） | 存在 / 30 件<br>GUID: `37f87192-e9ee-43cc-9260-83211c84a63e`<br>ビュー: 4（既定: すべてのアイテム） | **乖離**<br>観測: `/Lists/List1`<br>意図: `Lists/WorkHistory` | ・`WorkId`: Required / Indexed / Unique<br>・`CustomerCode`: Required / Indexed<br>・`PropertyCode`: Indexed<br>・`ContractCode`: Indexed<br>・`Customer` → 顧客V1 (`CustomerId`, Required, Indexed)<br>・`Property` → 物件 (`PropertyId`, Optional, Indexed) | ・**URLパスが `/Lists/List1`**（PR #207 dependency-only 解決に影響。§4.2 参照）<br>・**欠落列**: `Opportunity`（参照列 → `Opportunities.OpportunityId`, 任意・索引）、`OpportunityCode`（Text, 任意・索引） | 残り 21 列（`WorkStatus` 8フェーズ、`Source` 拡張、PR #204 の User 3列 `AssignedToPerson`/`PlannerPerson`/`DesignerPerson` 等）の有無・Choice値・**既存総索引数（意図 19/20 のため上限超過リスク確認必須）**・ビュー詳細 |
| **`Opportunities`**<br>（商談） | 存在 / 8 件<br>GUID: `a4717e2c-6ae4-4927-abcb-416e927bc396`<br>ビュー: 2（既定: 営業フェーズ別ボード） | **一致**<br>観測: `/Lists/Opportunities`<br>意図: `Lists/Opportunities` | ・リスト URL パス `/Lists/Opportunities` | ・**主キー制約欠落（非追加専用）**: `OpportunityId` が `Req=false, Idx=false, Unique=false`（意図: `Req=true, Idx=true, Unique=true`）<br>・**顧客参照列の構造乖離（非追加専用）**: 観測 `CustomerLookup`（表示名 `取引先名`）→ 顧客V1（`Title`, Optional, 非索引） vs 意図 `CustomerId`（表示名 `取引先名`）→ `CustomersV1`（`CustomerId`, Required, Indexed）<br>・**欠落列（確認済み）**: `CustomerCode`（必須・索引）, `Outcome`（必須・索引・既定 `進行中`）, `LostReason`（索引）, `WorkId`（参照列 → `WorkHistory.WorkId`・索引）, `Property`（参照列 → `Properties.PropertyId`・索引）, `PropertyCode`（索引） | その他列（`Phase`, `WorkCategory`, `SalesOwner`, `YomiRank`, `Probability`, `ExpectedCloseOn`, `DesiredTiming`, `DecisionMaker`, `LeadSource`, `EstimatedAmount`, `NextActionNote`, `WorkCreationLock`, `LockToken`, `SalesOwnerPerson`）の有無・Choice値・既存総索引数・ビュー詳細 |
| **`AfterService`**<br>（アフター管理） | 存在 / 10 件<br>GUID: `6d279634-c169-4acd-9e54-212dd861bd5a`（PR #206 と一致）<br>ビュー: 3（既定: アフター対応ボード） | **一致**<br>観測: `/Lists/AfterService`<br>意図: `Lists/AfterService` | ・`AfterServiceId`: Required / Indexed / Unique<br>・`CustomerCode`: Required / Indexed<br>・`PropertyCode`: Required / Indexed<br>・`RelatedWorkCode`: Optional / Indexed<br>・`Customer` → 顧客V1 (`CustomerId`, Optional, 非索引)<br>・`Property` → 物件 (`PropertyId`, Optional, 非索引)<br>・（PR #206 UI確認）`Status` Choice 候補一致 | ・**欠落列（確認済み）**: `RelatedWork`（参照列 → `WorkHistory.WorkId`, 任意・索引。Item #75・PR #206 双方で確認）<br>・**欠落列（PR #206 UI確認）**: `AssignedToPerson`（User, 任意・索引） | その他列（`Category`, `Priority`, `WarrantyType`, `IsBillable` Choice候補、`AssignedTo`, `ReceivedOn`, `ScheduledOn`, `CompletedOn`, `Summary`, `ResolutionNote`）の詳細属性・総索引数・ビュー詳細 |
| **`ActivityLogs`**<br>（活動履歴） | **実サイト未作成**（Item #75 確認済み） | 未作成（意図: `Lists/ActivityLogs`） | なし | リスト本体および全 11 列（うち参照列 2: `CustomersV1`, `WorkHistory`）が未作成 | なし（新規作成対象） |
| **`Vendors`**<br>（業者マスタ） | **実サイト未作成**（Item #75 確認済み） | 未作成（意図: `Lists/Vendors`） | なし | リスト本体および全 5 列（参照列 0）が未作成 | なし（新規作成対象） |
| **`SubcontractAssignments`**<br>（協力業者割当） | **実サイト未作成**（Item #75 確認済み） | 未作成（意図: `Lists/SubcontractAssignments`） | なし | リスト本体および全 10 列（うち参照列 3: `Properties`, `WorkHistory`, `Vendors`）が未作成 | なし（新規作成対象） |

### 3.2 比較から判明した 3 つの重大運用リスク

1. **実機 URL パス非標準化（`/Lists/V1`, `/Lists/List`, `/Lists/List1`）と PR #207 事前検査の衝突（§4.2 詳述）**:
   - `CustomersV1`, `Properties`, `WorkHistory` の実機 URL パスが意図 `internalName` と一致していない。既存リストの削除・再作成は厳禁であるため、プロビジョニング側・クライアント側ともこの実機 URL/表示名・GUID を前提に扱う必要がある。
2. **`Opportunities` の既存列ドリフトは追加専用プロビジョナーでは修復できない**:
   - `OpportunityId` は既に存在するため、PR #207 の `Invoke-Provision.ps1` では `add_field` が `skipped-exists`、`set_index` が `skipped-preexisting-field` となり、**`Required / Indexed / Unique` は付与されない**。
   - `CustomerLookup`（表示名 `取引先名`、参照先 `Title`）は内部名・参照先ともに意図 `CustomerId`（表示名 `取引先名`、参照先 `CustomerId`）と異なる。さらに既存 8 件が存在するため、必須列（`CustomerId`, `CustomerCode`, `Outcome`）追加時の表示名重複・既存 8 件バックフィル・旧 `CustomerLookup` 併存/廃止を PO が事前決定する必要がある。
3. **`WorkHistory` の索引上限（19 / 20）**:
   - 意図スキーマだけで 19 索引を使用している。実機側にスキーマ外の既存索引が 2 列以上あると新規索引（`Opportunity`, `OpportunityCode`, `AssignedToPerson` 等）の適用時に SharePoint 20 索引上限へ到達するため、適用前に `WorkHistory` の実機総索引数を確認する必要がある。

---

## 4. 最小スコープ `--lists` 段階適用計画（PR #207 準拠）

### 4.1 PR #207（HEAD `d3954e2`）で確認済みのスコープ仕様と追加専用制約

- `tools/provision/provision.py --lists <A,B,...>` は計画 JSON に `scope.lists`（変更許可対象）と `scope.dependencyOnlyLists`（非変更・参照先依存リスト）を出力し、`scope.lists` 以外の変更ステップは生成しない。
- `tools/provision/Invoke-Provision.ps1` はスコープ付き計画の実行時に `-Lists` を必須とし、`scope.lists` との完全一致を検証する（不一致時は `PLAN_SCOPED_REQUIRES_LIST_ALLOWLIST` / `PLAN_LIST_ALLOWLIST_MISMATCH` / `PLAN_STEP_OUTSIDE_LIST_ALLOWLIST` で停止）。
- 同一ステージ内のフェーズ順は `create_list` → 通常 `add_field` → 参照 `add_field` → `set_index` → `create_view` であり、同一ステージ内の相互参照サイクル（`WorkHistory` ↔ `Opportunities`）に対応する。
- 追加専用制約: 既存リスト・列・ビューは `skipped-exists`、既存列への `set_index` は `skipped-preexisting-field` でスキップされる（既存列の制約変更・型変更・Choice追加・ビュー書き換えは行わない）。

### 4.2 PR #207 に対する実機ブロッカー発見（`dependencyOnlyLists` 解決）

PR #207（HEAD `d3954e2`）の `tools/provision/Invoke-Provision.ps1` では、変更開始前の dependency-only 事前検査が次のコードで既存リストを検索している。

```powershell
# tools/provision/Invoke-Provision.ps1 (PR #207 HEAD d3954e2)
# Find-ExistingList は @($Title, "Lists/$Internal", $Internal) の順に Get-PnPList を試行する
$existing = Find-ExistingList -Internal $targetList -Title $targetList
```

- **影響**: `scope.lists` に含まれるリストは `create_list` ステップの `$s.title`（例: `物件`, `工事履歴`, `商談`, `アフター管理`）で解決できる一方、**`scope.dependencyOnlyLists` に入るリストは英語内部名（`CustomersV1`, `Properties`, `WorkHistory`）と `Lists/<Internal>` しか試行しない**。
- Item #75 により、sandbox の実機 URL が `/Lists/V1`（表示名 `顧客V1(検証用)`）、`/Lists/List`（表示名 `物件`）、`/Lists/List1`（表示名 `工事履歴`）であることが確認されたため、**PR #207 HEAD `d3954e2` のままでは、`CustomersV1` / `Properties` / `WorkHistory` を `dependencyOnlyLists` に含む全ステージ（Stage 1〜5）が事前検査で `PREFLIGHT_LOOKUP_TARGET_LIST_MISSING` となりフェイルクローズする**。
- **唯一の例外**: 参照依存ゼロの `Vendors`（Stage 0）のみ、`dependencyOnlyLists: []` のためこの制約を受けない。
- **必須対策（Gate 0）**: PR #207 または後続 HIGH PR（要独立レビュー）で、`dependencyOnlyLists` の解決時に `lists.json` の表示名（`name`）または承認済みリスト解決情報を使えるよう修正すること。**既存リストの URL 変更・再作成や、`CustomersV1` を安易に `--lists` へ含める回避策は禁止する。**

### 4.3 Gate 0（適用開始前の必須前提）

1. **PR #207 のマージ＋§4.2 の `dependencyOnlyLists` 解決対応**（Stage 1〜5 実行前の必須条件。Stage 0 `Vendors` のみ PR #207 マージで実行可能）。
2. **既存 5 リストの全列フルダンプと `tools/schema_diff/schema_diff.py` 照合**: Item #75 要約表で未詳の残余列および既存総索引数（特に `WorkHistory` 19/20）を確定する。
3. **`Opportunities` 非追加専用ドリフトの PO 承認済み修復手順確定**:
   - 既存 8 件の `OpportunityId` 重複・空値確認と `Indexed → EnforceUniqueValues → Required` の個別付与手順。
   - `CustomerLookup`（`Title` 参照）と新 `CustomerId`（`CustomerId` 参照）・`CustomerCode` の表示名衝突回避、既存 8 件バックフィル、旧列の扱い（保持/非表示/廃止時期）の PO 決定。
4. **サイト境界・許可リスト・バックアップ・ステージ別 PO 承認（`PO-APPROVED:<issue/comment ref>`）**の記録。

### 4.4 最小スコープ段階適用表（`CustomersV1` は非変更・dependency-only 固定）

| Stage | `--lists`（変更許可対象） | `dependencyOnlyLists`（非変更・事前検査対象） | 本ステージの主目的（Item #75 確認済み差分ベース） | 実行前提・特記事項 |
|---|---|---|---|---|
| **Stage 0** | `Vendors` | なし（`[]`） | 未作成の `Vendors`（5 列・参照列 0）を最小単位で新規作成 | PR #207 マージ＋PO 承認で先行可能（§4.2 ブロッカー非該当）。 |
| **Stage 1** | `Properties` | `CustomersV1` | `Properties`（`/Lists/List`、表示名 `物件`）のフルダンプ照合で判明した不足列のみ追加（`PropertyId`/`CustomerCode`/`Customer` は既存整合済みのためスキップ想定） | Gate 0（§4.2 `CustomersV1` 解決対応＋フル列 diff）完了後。 |
| **Stage 2** | `WorkHistory,Opportunities` | `CustomersV1`, `Properties` | 相互参照サイクルを閉じた最小ペアとして適用。<br>・`WorkHistory`（`/Lists/List1`）: 確認済み不足列 `Opportunity` / `OpportunityCode` 等を追加<br>・`Opportunities`（`/Lists/Opportunities`）: 確認済み不足列 `CustomerCode`, `Outcome`, `LostReason`, `WorkId`, `Property`, `PropertyCode` 等を追加 | **要注意**: 実行前に `WorkHistory` 既存索引数（上限 20）を確認。`Opportunities` の `OpportunityId` 制約欠落および `CustomerLookup`→`CustomerId` 移行・既存 8 件バックフィルは追加専用プロビジョナー対象外のため、Gate 0 の PO 承認済み手順と順序整合を取ること。 |
| **Stage 3** | `AfterService` | `CustomersV1`, `Properties`, `WorkHistory` | `AfterService`（`/Lists/AfterService`）へ確認済み不足列 `RelatedWork`（参照列 → `WorkHistory.WorkId`）・`AssignedToPerson`（User）およびフル列 diff 確定分を追加 | Stage 1・2 完了後。`AfterServiceId`/`CustomerCode`/`PropertyCode`/`RelatedWorkCode`/`Customer`/`Property` は既存整合済みのためスキップ想定。 |
| **Stage 4** | `ActivityLogs` | `CustomersV1`, `WorkHistory` | 未作成の `ActivityLogs`（11 列・参照列 2）を新規作成 | Stage 2 完了後。`AfterService` や業者系とは独立。 |
| **Stage 5** | `SubcontractAssignments` | `Properties`, `WorkHistory`, `Vendors` | 未作成の `SubcontractAssignments`（10 列・参照列 3）を新規作成 | Stage 0・1・2 完了後。 |

> **`CustomersV1`（`/Lists/V1`、30 件）保護方針**:
> Stage 0〜5 を通じて `CustomersV1` は `--lists` に含めず、常に `dependencyOnlyLists`（非変更）とする。フル列 diff で `CustomersV1` 側に不足列が判明した場合のみ、別途 PO 承認を取得した独立ステージとして計画する。

### 4.5 コマンド雛形（未実行・Gate 0 完了後にのみ使用）

```text
# 例: Stage 0 (Vendors のみ・依存先なし) の計画生成（完全オフライン・非破壊）
python tools/provision/provision.py \
  --schema provisioning/schema/lists.json \
  --lists Vendors \
  --out tools/provision/out/stage0-vendors-plan.json

# 例: Stage 0 の PowerShell dry-run 検証（-Execute なし・SharePoint 接続なし）
pwsh tools/provision/Invoke-Provision.ps1 \
  -PlanPath tools/provision/out/stage0-vendors-plan.json \
  -TargetSiteUrl https://nojimak.sharepoint.com/sites/nojima-crm-sandbox \
  -AllowlistPath <PO承認済みallowlistファイル> \
  -Lists Vendors

# 例: Stage 3 (AfterService のみ・Gate 0 の dependencyOnlyLists 解決対応後)
python tools/provision/provision.py \
  --schema provisioning/schema/lists.json \
  --lists AfterService \
  --out tools/provision/out/stage3-afterservice-plan.json

pwsh tools/provision/Invoke-Provision.ps1 \
  -PlanPath tools/provision/out/stage3-afterservice-plan.json \
  -TargetSiteUrl https://nojimak.sharepoint.com/sites/nojima-crm-sandbox \
  -AllowlistPath <PO承認済みallowlistファイル> \
  -Lists AfterService
```

実適用（`-Execute -ApprovalRef "PO-APPROVED:<ref>" -ClientId <approved-client-id>`）は、dry-run 結果・`steps` 全件確認・PO 承認完了後、承認済み運用者のみが実施する。

---

## 5. 適用前・適用中・適用後 検証チェックリスト

### 5.1 適用前ゲート（Pre-Stage Checklist）

- [ ] **Item #75 基準確認＋フル列 diff 完了**: [`evidence/powerapps_crm_inventory_20261203.md`](../../evidence/powerapps_crm_inventory_20261203.md) の GUID（`8cd9e8da...`, `274d16a4...`, `37f87192...`, `a4717e2c...`, `6d279634...`）および件数（30 / 30 / 30 / 8 / 10）と現況が一致し、さらに未詳の残余列を含めた読取専用フルスナップショットで `tools/schema_diff/schema_diff.py` を完了した（実データ・個人情報なし）。
- [ ] **PR #207 マージ＋§4.2 解決確認**: Stage 1〜5 の場合、`CustomersV1`（`/Lists/V1`）・`Properties`（`/Lists/List`）・`WorkHistory`（`/Lists/List1`）が `dependencyOnlyLists` として正常解決され、`PREFLIGHT_LOOKUP_TARGET_LIST_MISSING` にならないことをテストおよび承認済みドライランで確認した。
- [ ] **非追加専用ドリフト切り分け確認**: `Opportunities.OpportunityId` の制約付与（`Req/Idx/Unique`）および `CustomerLookup`→`CustomerId` 移行・既存 8 件バックフィルについて、PR #207 追加専用ステップとは別の PO 承認済み手順・実行順序が確定している。
- [ ] **索引上限確認（特に `WorkHistory`）**: 対象リストの「実機既存索引数 + 新規追加予定索引数 ≤ 20」を確認した。
- [ ] **計画 JSON 検査**: `schemaSha256` が `origin/main` の `provisioning/schema/lists.json` と一致し、`destructive: false`、`scope.lists` が当該ステージ対象のみ（`CustomersV1` 不含）、全 `steps` が `scope.lists` 内であることを確認した。
- [ ] **サイト境界・データ・バックアップ・PO 承認**: 対象 URL が `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` のみであること、合成データのみであること、事前スナップショット・件数記録・`PO-APPROVED:<ref>` を取得済みであること。

### 5.2 適用中の即時停止条件（Stop Conditions）

以下のいずれかが発生した場合は**即座に停止**し、自動リトライや再作成を行わず、ChangeLog と現況を PO・サイト所有者へ報告する。

- サイト URL 不一致、リダイレクト検知、旧デモ（`/sites/nojima-crm-mock`）または他サイトへの遷移。
- PR #207 スコープ / 事前検査エラー:
  - `PLAN_SCOPED_REQUIRES_LIST_ALLOWLIST` / `PLAN_LIST_ALLOWLIST_MISMATCH` / `PLAN_STEP_OUTSIDE_LIST_ALLOWLIST` / `PLAN_INVALID_SCOPE`
  - `PREFLIGHT_LOOKUP_TARGET_LIST_MISSING` / `PREFLIGHT_LOOKUP_TARGET_FIELD_MISSING` / `PREFLIGHT_LOOKUP_TARGET_FIELD_TYPE_UNSUPPORTED` / `PREFLIGHT_LOOKUP_CHECK_FAILED`
- `Opportunities` で `取引先名` の表示名衝突・必須列追加失敗が発生した場合、または `WorkHistory` で 20 索引上限エラーが発生した場合。
- 想定外の権限拡大要求、外部共有変更、管理者同意（Admin Consent）プロンプトの表示。
- タイムアウト・接続断による成否不明（重複適用を避け、必ず読取専用で現況確認してから判断する）。
- リスト削除・既存リスト項目改変の兆候（リスト削除・再作成は厳禁）。

### 5.3 適用後検証チェックリスト（Post-Stage Read-Only Verification）

各ステージ完了後、**次ステージへ進む前に**すべて読取専用で確認・記録する。

- [ ] **ChangeLog 全行突合**: `connect=ok`、`preflight_lookup=ok`、`done=ok` を確認し、想定どおりの `created` と `skipped-exists` / `skipped-preexisting-field` になっていることを照合した。
- [ ] **読取専用メタデータ再取得**: 対象リストの列定義（`InternalName`, `Title`, `TypeAsString`, `Required`, `Indexed`, `EnforceUniqueValues`, `Choices`, `DefaultValue`, `LookupList`, `LookupField`）およびビュー定義を再取得した（`/items` 本文は取得しない）。
- [ ] **`schema_diff` 再照合**: 再取得スナップショットへ `tools/schema_diff/schema_diff.py` を実行し、当該ステージで意図した不足列・新規リスト差分が解消されたことを確認した（残存する非追加専用差分がある場合は対応状況を記録）。
- [ ] **参照先 GUID・LookupField 検証**: 新規追加された参照列の `LookupList` GUID が実機の正しいリスト GUID（`CustomersV1`: `8cd9e8da-66bb-4d41-b9dd-a24b3779c35a`、`Properties`: `274d16a4-25c7-426c-9df6-236f291cb48e`、`WorkHistory`: `37f87192-e9ee-43cc-9260-83211c84a63e`、`Opportunities`: `a4717e2c-6ae4-4927-abcb-416e927bc396`、新規 `Vendors` GUID）と意図 `LookupField` を正確に指していることを確認した。
- [ ] **非変更領域の健全性確認**:
  - `CustomersV1`（30 件）および未着手リストの列構成・URL パス・GUID・件数（30 / 30 / 30 / 8 / 10 の既存件数維持）・最終更新日時に意図しない変化がないこと。
  - サイト権限・継承状態・外部共有禁止・Power Apps / Power Automate 環境（0 件維持）に意図しない変更がないこと。
- [ ] **ステージ完了記録**: 実行日時、ChangeLog 要約、`schema_diff` 終了コード、スナップショット SHA256 を記録し、次ステージの開始条件を満たしていることを確認した。

---

## 6. 範囲・非実施宣言

- 本書および [`evidence/powerapps_crm_inventory_20261203.md`](../../evidence/powerapps_crm_inventory_20261203.md) は **docs-only（LOW）** である。
- Power Apps / SharePoint の操作、プロビジョニング実行、データ・サイト権限の変更、`provisioning/schema/lists.json` の編集、公開、および PR マージは一切行っていない。
- 関連正本: `provisioning/schema/lists.json`、`docs/impl/PROVISIONING_RUNBOOK.md`、`docs/contract/SCHEMA_DIFF_RUNBOOK.md`、`docs/verify/SANDBOX_VERIFICATION_PLAN.md`。
