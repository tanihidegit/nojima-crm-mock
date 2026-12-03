# Sandbox Scoped Provisioning Stage Plan & Metadata Comparison Status (2026-12-03)

- **分類**: Docs-only（LOW） / 計画・証跡ギャップ記録（実機未適用）
- **対象サイト（計画上の境界）**: `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` のみ（旧デモ `/sites/nojima-crm-mock`・本番・他サイトは対象外）
- **基準スキーマ（Intended Schema / SSOT）**: `origin/main` コミット `71c60fd` の `provisioning/schema/lists.json`（`schemaSha256`: `5c0fc734b21930a8cf401e18d5cac6f759b0f752f9e311f749a0d230d49d711a`）
- **参照 PR**:
  - PR #207（`tanihidegit/scoped-provisioning`、HEAD `d3954e29fe0c7737468f7eb6eafce47160368664`、**OPEN / 未マージ**）— `--lists` / `-Lists` スコープ制限・dependency-only 事前検査
  - PR #206（`docs/sharepoint-audit-20261202`、HEAD `0a71b614ad0abeb1f860cc2d1ac9b999b6648b7a`、**OPEN / 未マージ**）— `evidence/sharepoint-schema-audit-20261202.md`（部分観測記録）
- **実施境界**: 本書の作成にあたり、Power Apps / SharePoint 操作、プロビジョニング実行、データ・サイト権限変更、`provisioning/schema/lists.json` 編集、公開、マージは一切行っていない。

---

## 1. 証跡ギャップ記録（Orca Item #75 / 5リスト メタデータ棚卸し）

> **重要（Evidence Gap / 適用ブロッカー）**
> Orca Item #75（エントリ `e1558`）で報告された sandbox SharePoint 5リストのメタデータ棚卸しおよび参照先 `evidence/powerapps_crm_inventory_20261203.md` は、**2026-12-03 時点で本リポジトリ（`origin/main` `71c60fd`）、全リモートブランチ、全 GitHub Issue / PR のいずれにも存在せず、GitHub 上の成果物から独立に再現・検証できない。**

- **位置付け**: 上記 5リスト棚卸しは **「Orca 上での報告のみ（GitHub 成果物として未コミット・独立再現不可）」** と記録する。
- **推測・未確認詳細の不記載方針**: 本書では、リポジトリ上で検証できない列一覧・型・必須・索引・一意・Choice 候補・参照先・ビュー定義・件数等の詳細を**一切主張せず、そこから正確なスキーマ差分を導出しない**。
- **正確なリスト別差分の確定条件**: リスト別の正確な列差分（不足列、型・必須・索引・一意・Choice・参照先・内部名ドリフト）の確定は、検証可能な読取専用メタデータ証跡（`evidence/powerapps_crm_inventory_20261203.md` または個人・業務データを含まない読取専用スナップショット）が GitHub リポジトリへコミットされ、`provisioning/schema/lists.json` と照合されるまで保留（BLOCKED）とする。
- **番号の区別**: 本リポジトリの GitHub Issue #75（`[HIGH・要独立レビュー] RunLock`）は `tools/sandbox_client/run_sandbox.py` の排他ロック課題であり、Orca Item #75 のメタデータ棚卸しとは別件である。

---

## 2. 意図されたスキーマ（Intended Schema / SSOT：`origin/main` `71c60fd`）

以下は **実サイトの観測結果ではなく**、`origin/main`（`71c60fd`）の `provisioning/schema/lists.json` から機械抽出した**設計上の意図スキーマ**である（全 8 SharePointリスト、カスタム列合計 120 列、`schemaVersion: 1`）。

### 2.1 リスト別 意図スキーマ一覧

| 内部名（URL名） | 表示名 | カスタム列数 | 必須列数 | 索引列数 / 20上限 | 一意キー列 | Choice列数 | User列 | 参照列（→ 参照先 `List.Field`） | 定義ビュー数 |
|---|---|---:|---:|---:|---|---:|---|---|---:|
| `CustomersV1` | 顧客V1(検証用) | 12 | 1 | 7 / 20 | `CustomerId` | 3 | なし | なし | 2（`顧客検索`, `ステータス別`） |
| `Properties` | 物件 | 12 | 4 | 8 / 20 | `PropertyId` | 2 | なし | `Customer` → `CustomersV1.CustomerId`（必須） | 1（`顧客別物件`） |
| `WorkHistory` | 工事履歴 | 29 | 5 | **19 / 20** | `WorkId` | 7 | `AssignedToPerson`, `PlannerPerson`, `DesignerPerson` | `Customer` → `CustomersV1.CustomerId`（必須）<br>`Property` → `Properties.PropertyId`（任意）<br>`Opportunity` → `Opportunities.OpportunityId`（任意） | 2（`顧客別工事履歴`, `進行中の工事`） |
| `ActivityLogs` | 活動履歴 | 11 | 4 | 4 / 20 | なし | 3 | `AssignedTo` | `CustomerId` → `CustomersV1.CustomerId`（必須）<br>`WorkId` → `WorkHistory.WorkId`（任意） | 0 |
| `Opportunities` | 商談 | 22 | 5 | 16 / 20 | `OpportunityId` | 7 | `SalesOwnerPerson` | `CustomerId` → `CustomersV1.CustomerId`（必須）<br>`WorkId` → `WorkHistory.WorkId`（任意）<br>`Property` → `Properties.PropertyId`（任意） | 4（`進行中の商談`, `フェーズ別商談`, `顧客別商談`, `終了商談一覧`） |
| `AfterService` | アフター管理 | 19 | 8 | 10 / 20 | `AfterServiceId` | 5 | `AssignedToPerson` | `Customer` → `CustomersV1.CustomerId`（任意）<br>`Property` → `Properties.PropertyId`（任意）<br>`RelatedWork` → `WorkHistory.WorkId`（任意） | 3（`定期点検予定`, `未完了アフター`, `物件別アフター履歴`） |
| `Vendors` | 業者マスタ | 5 | 5 | 5 / 20 | `VendorId` | 2 | なし | なし | 0 |
| `SubcontractAssignments` | 協力業者割当 | 10 | 6 | 8 / 20 | `AssignmentId` | 1 | なし | `Property` → `Properties.PropertyId`（必須）<br>`Work` → `WorkHistory.WorkId`（任意）<br>`Vendor` → `Vendors.VendorId`（必須） | 0 |

### 2.2 意図スキーマ上の構造的注意点（設計から確定できる事実）

1. **相互参照サイクル（`WorkHistory` ↔ `Opportunities`）**:
   - `WorkHistory.Opportunity` → `Opportunities.OpportunityId`
   - `Opportunities.WorkId` → `WorkHistory.WorkId`
   - この 2 リストは相互に参照列を持つため、スコープ分割時は後述（§4）の事前検査条件を満たす必要がある。
2. **`CustomersV1` は 5 リストの共通依存先**:
   - `Properties`, `WorkHistory`, `ActivityLogs`, `Opportunities`, `AfterService` のすべてが `CustomersV1.CustomerId` を参照先としている。
3. **`WorkHistory` の索引上限余裕は残り 1 列（19 / 20）**:
   - SharePointリストの索引上限は 20 列である。実機側にスキーマ外の既存索引が 2 列以上存在すると、新規索引適用が上限超過するリスクがあるため、適用前の実機索引棚卸しが必須となる。

---

## 3. リポジトリ上で検証可能な観測メタデータ vs 意図スキーマ比較状況

**観測メタデータ（Observed Metadata）** と **意図スキーマ（Intended Schema）** を厳密に分離して記録する。

### 3.1 リポジトリ上で検証可能な既存観測証跡（2026-12-03 時点）

GitHub 上で確認できる sandbox スキーマ監査証跡は、現時点で **未マージの PR #206**（`origin/docs/sharepoint-audit-20261202`、HEAD `0a71b614ad0abeb1f860cc2d1ac9b999b6648b7a`）に含まれる `evidence/sharepoint-schema-audit-20261202.md` のみである。

- **`AfterService`（2026-12-02 読取専用 UI 部分確認 / PR #206）**:
  - 観測されたリスト GUID: `6d279634-c169-4acd-9e54-212dd861bd5a`
  - 観測された差分: UI の列一覧で `RelatedWork`（参照列 → `WorkHistory.WorkId`）および `AssignedToPerson`（User）が見当たらなかった。
  - 観測された一致: `Status` の候補値は監査時点の意図スキーマと一致していた。
  - **未確認範囲**: `Category` / `Priority` / `WarrantyType` / `IsBillable` の候補値、その他参照列の参照先、その他全列の内部名・型・必須・索引・一意、ビュー定義、リスト項目件数。
- **`Properties`（2026-12-03 読取専用 REST 追跡 / PR #206）**:
  - 対象 GUID `274d16a4-25c7-426c-9df6-236f291cb48e` に対する REST GET は **HTTP 403**。列メタデータは一切取得できておらず、`lists.json` との比較は未実施。
- **`WorkHistory`（2026-12-03 読取専用 REST 追跡 / PR #206）**:
  - 対象 GUID `37f87192-e9ee-43cc-9260-83211c84a63e` は認証済み REST セッション未確立のため**未照会**。列メタデータは一切未確認。
- **その他 5 リスト（`CustomersV1`, `Opportunities`, `ActivityLogs`, `Vendors`, `SubcontractAssignments`）**:
  - PR #206 では監査対象外（未確認）。
- **参考（非現行・履歴メモ）**: GitHub Issue #95 の 2026-11-29 コメント（Item #34）には、当時の `Opportunities` 初期作成時（13列）の作業記録があるが、その後 PR #183 / #187 / #201 / #204 / #205 でスキーマが更新されており、**2026-12-03 時点の最新実機メタデータ証跡としては扱わない**。

### 3.2 リスト別 比較ステータス表（観測メタデータ vs 意図スキーマ）

| リスト内部名 | 意図スキーマ（`origin/main` `71c60fd`） | GitHub 検証可能な観測メタデータ（2026-12-03） | 正確な列別差分ステータス | 差分確定に必要な前提 |
|---|---|---|---|---|
| `CustomersV1` | 12列 / 索引7 / ビュー2 / 一意 `CustomerId` | なし（PR #206 対象外。Orca Item #75 報告は GitHub 未コミット） | **未確認（証跡ギャップ）** | `evidence/powerapps_crm_inventory_20261203.md` 等のコミットと照合 |
| `Properties` | 12列 / 索引8 / ビュー1 / 参照1 / 一意 `PropertyId` | PR #206（未マージ）: GUID `274d16a4-25c7-426c-9df6-236f291cb48e` に対し REST 403、列メタデータ未取得 | **未確認（証跡ギャップ）** | 同上（特に `PropertyId` 内部名・型、既存列ドリフト有無の確認） |
| `WorkHistory` | 29列 / 索引19 / ビュー2 / 参照3 / User3 / 一意 `WorkId` | PR #206（未マージ）: GUID `37f87192-e9ee-43cc-9260-83211c84a63e` 未照会、列メタデータ未取得 | **未確認（証跡ギャップ）** | 同上（特に既存索引数と上限20の余裕、`WorkId` 内部名・型の確認） |
| `Opportunities` | 22列 / 索引16 / ビュー4 / 参照3 / User1 / 一意 `OpportunityId` | PR #206 対象外（Issue #95 11/29 記録は履歴のみで非現行。Orca Item #75 報告は GitHub 未コミット） | **未確認（証跡ギャップ）** | 同上（特に `OpportunityId` 内部名・型、PR #183/#201/#204 追加列の確認） |
| `AfterService` | 19列 / 索引10 / ビュー3 / 参照3 / User1 / 一意 `AfterServiceId` | PR #206（未マージ、UI部分確認のみ）: GUID `6d279634-c169-4acd-9e54-212dd861bd5a`、UI列一覧に `RelatedWork`・`AssignedToPerson` 不在、`Status` 候補一致。残り列・属性・ビューは未確認 | **部分観測のみ（全列差分は未確認）** | 全 19 列・属性・ビューの検証可能メタデータ証跡と照合 |
| `ActivityLogs` | 11列 / 索引4 / ビュー0 / 参照2 / User1 | なし（存在有無を含め GitHub 証跡なし） | **未確認（証跡ギャップ）** | サイト上の存在有無・列メタデータの検証可能証跡 |
| `Vendors` | 5列 / 索引5 / ビュー0 / 一意 `VendorId` | なし（存在有無を含め GitHub 証跡なし） | **未確認（証跡ギャップ）** | サイト上の存在有無・列メタデータの検証可能証跡 |
| `SubcontractAssignments` | 10列 / 索引8 / ビュー0 / 参照3 / 一意 `AssignmentId` | なし（存在有無を含め GitHub 証跡なし） | **未確認（証跡ギャップ）** | サイト上の存在有無・列メタデータの検証可能証跡 |

---

## 4. 最小スコープ `--lists` 段階適用計画（PR #207 準拠）

本節は **意図スキーマ（`origin/main` `71c60fd`）の参照依存グラフ** と **PR #207（`tanihidegit/scoped-provisioning`、HEAD `d3954e29fe0c7737468f7eb6eafce47160368664`）の実装仕様** から機械的に定まる段階適用計画である。実機差分に依存する個別列の修正要否は、証跡コミット後に更新する。

### 4.1 PR #207 で確認済みのスコープ実行仕様と制約

PR #207（未マージ）の `tools/provision/provision.py` および `tools/provision/Invoke-Provision.ps1` の実装仕様は次のとおりである。

1. **明示的リスト許可一覧（`--lists` / `-Lists`）**:
   - `provision.py --lists <A,B,...>` は計画 JSON に `scope.lists`（変更許可対象）と `scope.dependencyOnlyLists`（計画外だが参照先として必要な既存リスト）を出力する。`scope.dependencyOnlyLists` に対する変更ステップは一切生成されない。
   - `Invoke-Provision.ps1` はスコープ付き計画の実行時に `-Lists` を必須とし、`scope.lists` と完全一致しない場合は変更前に停止する（`PLAN_SCOPED_REQUIRES_LIST_ALLOWLIST`, `PLAN_LIST_ALLOWLIST_MISMATCH`, `PLAN_STEP_OUTSIDE_LIST_ALLOWLIST`）。
2. **dependency-only 参照先の事前検査（Mutation 開始前）**:
   - 最初の変更ステップ実行前に、`scope.dependencyOnlyLists` に属する参照先リストと参照先列を全件検証する。
   - リスト解決は `Lists/<InternalName>` または `<InternalName>` で行われるため（表示名のみでは解決されない場合がある）、**dependency-only リストの URL 名（内部名）がスキーマの `internalName` と一致していること**が前提となる。
   - リスト不在（`PREFLIGHT_LOOKUP_TARGET_LIST_MISSING`）、列の `InternalName` 不一致/不在（`PREFLIGHT_LOOKUP_TARGET_FIELD_MISSING`）、参照先列の `TypeAsString` が許可プレーン型（`Text`, `Note`, `Choice`, `DateTime`, `Number`, `Currency`, `Boolean`, `User`, `Counter`）以外（`PREFLIGHT_LOOKUP_TARGET_FIELD_TYPE_UNSUPPORTED`）、または取得エラー（`PREFLIGHT_LOOKUP_CHECK_FAILED`）の場合は即座に切断・停止する。
3. **同一ステージ内のフェーズ順とサイクル対応**:
   - 計画は `create_list` → 通常 `add_field` → 参照 `add_field` → `set_index` → `create_view` の順で生成されるため、同一ステージ内に相互参照サイクル（`WorkHistory` ↔ `Opportunities`）を含めても安全に順序付けられる。
4. **追加専用（Additive-Only）の厳格な限界**:
   - `create_list` / `add_field` / `create_view` は既存オブジェクトがあると `skipped-exists` を記録して**スキップ**する（既存列の型・必須・Choice候補・既定値・参照先、既存ビューのクエリは更新しない）。
   - `set_index` は**同一実行内で新規作成された列（`$created`）のみ**に索引・一意を適用し、既存列は `skipped-preexisting-field` としてスキップする。
   - したがって、実機棚卸しで「既存列の内部名不一致・型不一致・Choice候補不足・既存列への索引/一意不足」が見つかった場合、本プロビジョナー単体では修復できず、`docs/contract/SCHEMA_DIFF_RUNBOOK.md` に従う別途の PO 承認済み手順が必要になる。

### 4.2 Gate 0（適用開始前の必須前提 — 現時点で未達成 / BLOCKED）

以下の 4 条件がすべて満たされるまで、いかなる `--lists` ステージも `-Execute` してはならない。

1. **PR #207 のマージ**: `tanihidegit/scoped-provisioning`（HEAD `d3954e2` または独立レビュー反映済み最終 HEAD）が `main` にマージされていること。
2. **検証可能な実機メタデータ証跡のコミットと差分照合**:
   - `evidence/powerapps_crm_inventory_20261203.md`（または `docs/contract/SCHEMA_DIFF_RUNBOOK.md` 準拠の列定義スナップショット）を GitHub にコミットし、`tools/schema_diff/schema_diff.py` で全対象リストの exact diff を確定すること。
   - 追加専用プロビジョナーで解消できない既存列ドリフト（`INTERNAL_NAME_MISMATCH`, `TYPE_MISMATCH`, `CHOICE_MISSING`, 既存列の `INDEXED_DIFF` / `UNIQUE_DIFF` 等）の有無を切り分け、必要なら別手順の PO 承認を得ること。
3. **サイト境界・許可リスト・バックアップ確定**:
   - 許可対象 URL が `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` のみであること、合成データのみであること、ロールバック/復元手順と責任者が確定していること（`docs/verify/SANDBOX_VERIFICATION_PLAN.md`, `docs/impl/PROVISIONING_RUNBOOK.md`）。
4. **ステージ別 PO 承認**: 各ステージの dry-run 計画 JSON（`scope.lists`, `scope.dependencyOnlyLists`, `steps` 件数・内容）を PO がレビューし、`PO-APPROVED:<issue/comment ref>` を発行していること。

### 4.3 依存関係に基づく最小スコープ段階表（`CustomersV1` は非変更・dependency-only 固定）

| Stage | `--lists`（変更許可対象） | `dependencyOnlyLists`（非変更・事前検査対象） | 事前検査で必須となる既存リスト.列 | 最小スコープとする理由・備考 |
|---|---|---|---|---|
| **Stage 1** | `Properties` | `CustomersV1` | `CustomersV1.CustomerId` | 依存先が `CustomersV1` のみで影響範囲が最小。後続 4 ステージ（`WorkHistory`, `Opportunities`, `AfterService`, `SubcontractAssignments`）の参照先基盤となる。 |
| **Stage 2** | `WorkHistory,Opportunities` | `CustomersV1`, `Properties` | `CustomersV1.CustomerId`, `Properties.PropertyId` | 意図スキーマ上で相互参照サイクル（`WorkHistory.Opportunity` ↔ `Opportunities.WorkId`）を持つ最小の閉じたペア。同一ステージにまとめることで PR #207 のフェーズ順によりサイクルを安全に処理できる。**条件付き分割注記**: 検証済みメタデータ証跡により、sandbox 上に `WorkHistory.WorkId` と `Opportunities.OpportunityId` の双方が正確な内部名・プレーン型で既存確認された場合に限り、`--lists WorkHistory` と `--lists Opportunities` への 1 リスト単位分割を検討可能（ただし現状は証跡未確認のためペアを既定とする）。 |
| **Stage 3** | `AfterService` | `CustomersV1`, `Properties`, `WorkHistory` | `CustomersV1.CustomerId`, `Properties.PropertyId`, `WorkHistory.WorkId` | Stage 1・2 完了後に単独適用可能。PR #206 部分確認では `RelatedWork`・`AssignedToPerson` の UI 不在が記録されているが、全 19 列の正確差分は証跡コミット後に確定する。 |
| **Stage 4** | `ActivityLogs` | `CustomersV1`, `WorkHistory` | `CustomersV1.CustomerId`, `WorkHistory.WorkId` | Stage 2 完了後に単独適用可能。`AfterService` や業者系リストとは独立。 |
| **Stage 5a** | `Vendors` | なし（`[]`） | なし | 参照依存ゼロ。Stage 1〜4 とも独立して適用可能だが、業者割当機能導入フェーズに合わせて最小単位で分離。 |
| **Stage 5b** | `SubcontractAssignments` | `Properties`, `WorkHistory`, `Vendors` | `Properties.PropertyId`, `WorkHistory.WorkId`, `Vendors.VendorId` | Stage 1・2・5a 完了後に単独適用可能（PO 判断で Stage 5a と一括 `--lists Vendors,SubcontractAssignments` にすることも可）。 |

> **`CustomersV1` の扱い（保護方針）**:
> Stage 1〜5 を通じて `CustomersV1` は `--lists` に含めず、常に `dependencyOnlyLists`（非変更）として維持する。検証済みメタデータ証跡により `CustomersV1` 側に不足列が判明した場合のみ、別途 PO 承認を取得した上で独立ステージとして計画する。

### 4.4 コマンド雛形（未実行・PR #207 マージおよび Gate 0 完了後にのみ使用）

以下は PR #207（HEAD `d3954e2`）のインターフェースに基づく**計画生成および dry-run 検証用の雛形**である。本書作成時点では実行していない。

```text
# 例: Stage 1 (Properties のみ) の計画生成（完全オフライン・非破壊）
python tools/provision/provision.py \
  --schema provisioning/schema/lists.json \
  --lists Properties \
  --out tools/provision/out/stage1-properties-plan.json

# 例: Stage 1 の PowerShell dry-run 検証（-Execute なし・SharePoint 接続なし）
pwsh tools/provision/Invoke-Provision.ps1 \
  -PlanPath tools/provision/out/stage1-properties-plan.json \
  -TargetSiteUrl https://nojimak.sharepoint.com/sites/nojima-crm-sandbox \
  -AllowlistPath <PO承認済みallowlistファイル> \
  -Lists Properties
```

実適用（`-Execute -ApprovalRef "PO-APPROVED:<ref>" -ClientId <approved-client-id>`）は、dry-run 結果と `steps` 全件の PO 確認完了後、承認済み運用者のみが実施する。Stage 2〜5b も同様に `--lists` と `-Lists` へ各ステージのリスト名のみを完全一致で指定する。

---

## 5. 適用前・適用中・適用後 検証チェックリスト

### 5.1 適用前ゲート（Pre-Stage Checklist）

- [ ] **証跡コミット済み**: `evidence/powerapps_crm_inventory_20261203.md`（または同等の読取専用列メタデータスナップショット）が GitHub にコミットされ、リスト項目データ・個人情報・実在顧客/業者/社員情報が含まれないことを確認した。
- [ ] **schema_diff 完了**: `python tools/schema_diff/schema_diff.py --snapshot <snapshot> --json-report <diff.json> --fix-plan <fix.json>` を実行し、追加専用プロビジョナーで解消できる不足（`LIST_MISSING`, `COLUMN_MISSING`）と、別途人手/別承認が必要な既存列ドリフト（`INTERNAL_NAME_MISMATCH`, `TYPE_MISMATCH`, `CHOICE_MISSING`, 既存列の `INDEXED_DIFF` / `UNIQUE_DIFF` 等）を切り分けた。
- [ ] **PR #207 マージ済み**: `main` 上で `tools/provision/provision.py --lists` および `tools/provision/Invoke-Provision.ps1 -Lists` が利用可能であり、`python -m unittest tools/provision/test_provision.py -v` が PASS である。
- [ ] **スキーマ一致確認**: 計画 JSON の `schemaSha256` が承認時点の `origin/main:provisioning/schema/lists.json` のハッシュと一致し、`destructive: false` であることを確認した。
- [ ] **スコープ境界確認**: 計画 JSON の `scope.lists` が対象ステージのリストのみであり、`CustomersV1` が `scope.lists` に含まれていないこと、`steps` 全件の `list` が `scope.lists` 内に収まることを確認した。
- [ ] **URL・内部名前提確認**: `scope.dependencyOnlyLists` の各既存リストが `Lists/<InternalName>`（または `<InternalName>`）で解決でき、参照先列の `InternalName` とプレーン型（`TypeAsString`）が一致することを事前確認した。
- [ ] **索引上限確認**: 対象リスト（特に意図スキーマで 19 / 20 となる `WorkHistory`）について、「実機の既存索引数 + 新規追加予定の索引数 ≤ 20」であることを確認した。
- [ ] **サイト境界・データ・バックアップ確認**: 対象サイトが `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` のみであること、合成データのみであること、事前スナップショットおよびリスト項目件数記録を取得済みであること。
- [ ] **PO 承認記録**: 当該ステージの `PO-APPROVED:<issue/comment ref>` が記録されていること。

### 5.2 適用中の即時停止条件（Stop Conditions）

以下のいずれかが発生した場合は**即座に停止**し、自動リトライや再作成を行わず、変更ログと現況を PO・サイト所有者へ報告する。

- サイト URL 不一致、リダイレクト検知、旧デモ（`/sites/nojima-crm-mock`）または他サイトへの遷移。
- PR #207 スコープ/事前検査エラーの発生:
  - `PLAN_SCOPED_REQUIRES_LIST_ALLOWLIST`
  - `PLAN_LIST_ALLOWLIST_MISMATCH`
  - `PLAN_STEP_OUTSIDE_LIST_ALLOWLIST`
  - `PLAN_INVALID_SCOPE`
  - `PREFLIGHT_LOOKUP_TARGET_LIST_MISSING`
  - `PREFLIGHT_LOOKUP_TARGET_FIELD_MISSING`
  - `PREFLIGHT_LOOKUP_TARGET_FIELD_TYPE_UNSUPPORTED`
  - `PREFLIGHT_LOOKUP_CHECK_FAILED`
- 想定外の権限拡大要求、外部共有設定変更、管理者同意（Admin Consent）プロンプトの表示。
- 実行途中のタイムアウト・接続断・成否不明（重複適用を防ぐため、必ず読取専用で現況確認してから判断する）。
- リスト削除・既存データ改変の兆候（リスト削除・再作成は厳禁）。

### 5.3 適用後検証チェックリスト（Post-Stage Read-Only Verification）

各ステージ完了後、**次のステージへ進む前に**すべて読取専用で確認し、証跡を記録する。

- [ ] **ChangeLog 突合**: `Invoke-Provision.ps1` が出力した ChangeLog を全行確認し、`connect=ok`、`preflight_lookup=ok`、`done=ok` であること、想定外の `skipped-exists` / `skipped-preexisting-field` が残っていないか確認した。
- [ ] **読取専用メタデータ再取得**: 対象リストの列定義（`InternalName`, `Title`, `TypeAsString`, `Required`, `Indexed`, `EnforceUniqueValues`, `Choices`, `DefaultValue`, `LookupList`, `LookupField`）およびビュー定義を読取専用で再取得した（`/items` の実データ取得は行わない）。
- [ ] **schema_diff 再照合**: 取得したスナップショットに対して `tools/schema_diff/schema_diff.py` を再実行し、当該ステージ対象リストについて意図した差分が解消されたことを確認した（残存差分がある場合は理由と次アクションを記録）。
- [ ] **参照列リンク疎通確認（読取専用）**: 新規追加された参照列の `LookupList` GUID と `LookupField` が意図先（`CustomersV1.CustomerId`, `Properties.PropertyId`, `WorkHistory.WorkId`, `Opportunities.OpportunityId`, `Vendors.VendorId`）を正確に指していることを確認した。
- [ ] **非変更領域の健全性確認**:
  - `CustomersV1` および未着手ステージのリストについて、列構成・リスト項目件数・最終更新日時に意図しない変更がないこと。
  - 既存合成データの件数が変化していないこと。
  - サイト権限・継承状態・外部共有禁止・サイトナビゲーションに意図しない変更がないこと。
- [ ] **次ステージ進行承認**: 当該ステージの検証結果（実行日時、ChangeLog 要約、schema_diff 終了コード、スナップショット SHA256）を記録し、次ステージの開始条件を満たしていることを確認した。

### 5.4 Item #75 証跡コミット後の再突合手順（Re-Entry）

`evidence/powerapps_crm_inventory_20261203.md`（または同等の読取専用メタデータ証跡）が GitHub にコミットされた後、別 PR にて以下を実施して本書を更新する。

1. コミットされた証跡ファイルの正確なコミット SHA・取得日時・対象 5 リストを §1 / §3 に追記し、証跡ギャップを解消する。
2. 各リストについて `origin/main:provisioning/schema/lists.json` との**正確な列別差分表**（追加対象列、既存一致列、既存ドリフト列、既存索引数、ビュー差分）を追記する。
3. `WorkHistory` / `Opportunities` の相互参照について、Stage 2 をペア維持とするか単独分割可能とするかを検証済みメタデータに基づいて確定する。
4. 既存列ドリフトが検出された場合は、PR #207 追加専用プロビジョナー対象外として別手順・PO 承認項目へ明示的に切り出す。

---

## 6. 本書の範囲と非実施事項

- 本書は **docs-only（LOW）** の計画・証跡ギャップ整理文書である。
- 本書作成時点において、Power Apps / SharePoint の操作、プロビジョニングの実行、データ・サイト権限の変更、`provisioning/schema/lists.json` の編集、公開、および PR のマージは行っていない。
- 関連正本:
  - `provisioning/schema/lists.json`（スキーマ SSOT）
  - `docs/impl/PROVISIONING_RUNBOOK.md`（プロビジョニング手順・PR #207 で `--lists` 追記予定）
  - `docs/contract/SCHEMA_DIFF_RUNBOOK.md`（読取専用スナップショット取得・`schema_diff` 照合手順）
  - `docs/verify/SANDBOX_VERIFICATION_PLAN.md`（sandbox 境界・合成データ・権限・監査・バックアップ方針）
