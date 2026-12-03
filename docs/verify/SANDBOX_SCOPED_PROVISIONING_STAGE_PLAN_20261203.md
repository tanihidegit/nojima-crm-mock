# SharePoint sandbox 実機スキーマ差分・段階プロビジョニング適用計画書（2026-12-03）

- **区分**: **docs-only・LOW**（実機差分整理および段階適用計画書のみ）
- **作成日**: 2026-12-03
- **対象環境**: SharePoint sandbox サイト `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` のみ（旧デモ `/sites/nojima-crm-mock` およびテナントルートは対象外・絶対禁止）
- **対象データ**: 合成データのみ（実顧客データ・個人情報の記載・取得・投入・外部送信は厳禁）
- **関連 Issue / PR**: Master Issue #22、Lane C Issue #60、PR #207（`tanihidegit/scoped-provisioning`、未マージ前提）、PR #206（2026-12-02 `AfterService` 部分監査）

> [!IMPORTANT]
> ### 本書のステータスと前提条件（非承認の明記）
> 1. **本書は計画書（docs-only・LOW）であり、実サイトへのプロビジョニング適用、スキーマ変更、サイト権限変更、バックアップ持ち出しの承認を与えるものではない。**
> 2. 本書に記載する段階適用コマンドおよび手順は、**PR #207（`--lists` / `-Lists` による明示的リストスコープおよび `dependencyOnlyLists` プレフライト）の `main` マージ後が前提**である。
> 3. 各ステージの実適用（`-Execute`）には、ステージごとの **PO 個別承認（`PO-APPROVED:<issue/comment ref>`）**、承認後のレビュー済みコミットによる `tools/provision/allowed_sites.txt` の設定、および事前バックアップが必須である。
> 4. 本書作成にあたって実 SharePoint サイトへの接続・変更は一切行っていない。

---

## 1. 一次情報・参照正本

本書は以下の一次情報および正本のみを突き合わせて作成しており、確認できていない項目は「未確認」と明記している。

| 種別 | 参照元 | 基準時点 / 範囲 |
|---|---|---|
| 正本スキーマ | [`provisioning/schema/lists.json`](../../provisioning/schema/lists.json) | `origin/main`（`71c60fd`）全 8 リスト定義 |
| 2026-12-03 実機棚卸し証跡 | 2026-12-03 10:30–10:33 JST SharePoint sandbox REST API メタデータ READ-ONLY 棚卸し（Item #75、`powerapps_crm_inventory_20261203.md`） | `nojima-crm-sandbox` 全 5 リストの `/_api/web/lists`, `/fields`, `/views` 要約（アイテム本文・実顧客データ未取得） |
| 2026-12-02 部分監査（参考） | PR #206 `evidence/sharepoint-schema-audit-20261202.md` | `AfterService` の UI 列一覧および `Status` Choice 値のみ |
| プロビジョニング手順書 | [`docs/impl/PROVISIONING_RUNBOOK.md`](../impl/PROVISIONING_RUNBOOK.md)（および PR #207 `origin/tanihidegit/scoped-provisioning` 時点の更新版） | ガード仕様・既知制約・`--lists` / `-Lists` / preflight 仕様 |
| 実機検証計画 | [`docs/verify/SANDBOX_VERIFICATION_PLAN.md`](SANDBOX_VERIFICATION_PLAN.md) | 緊急停止条件・Index-before-Unique・5,000 件閾値・V1〜V24・解体禁止ルール |
| バックアップ・ロールバック正本 | [`docs/ops/BACKUP_STRATEGY.md`](../ops/BACKUP_STRATEGY.md) / [`docs/ops/ROLLBACK_PROCEDURE_1130.md`](../ops/ROLLBACK_PROCEDURE_1130.md) | 事前保全・段階的切り戻し・PO 記録手順 |

---

## 2. 全 8 リスト実機 vs `provisioning/schema/lists.json` 厳密差分表

### 2.1 全 8 リスト総括比較表

| # | `lists.json` `internalName` | 表示名 (`name`) | 実機状態 (2026-12-03) | 実機 URL パス vs `Lists/<internalName>` | 実機 GUID | 件数 | 主キー / 補助キー制約差分 | Lookup 列差分 | ビュー数（実機 vs 正本） | 推奨ステージ |
|---|---|---|---|---|---|---:|---|---|---|---|
| 1 | `CustomersV1` | 顧客V1(検証用) | **既存** | `/Lists/V1`（**不一致**） | `8cd9e8da-66bb-4d41-b9dd-a24b3779c35a` | 30 | `CustomerId` (Req/Idx/Uniq) 一致 | なし（一致） | 実機 4（既定: すべてのアイテム） vs 正本 2 | Stage 0 確認（必要時のみ独立計画） |
| 2 | `Properties` | 物件 | **既存** | `/Lists/List`（**不一致**） | `274d16a4-25c7-426c-9df6-236f291cb48e` | 30 | `PropertyId` (Req/Idx/Uniq), `CustomerCode` (Req/Idx) 一致 | `Customer` → `CustomersV1.CustomerId` (Req/Idx) 一致 | 実機 3（既定: すべてのアイテム） vs 正本 1 | Stage 0 確認（必要時のみ独立計画） |
| 3 | `WorkHistory` | 工事履歴 | **既存** | `/Lists/List1`（**不一致**） | `37f87192-e9ee-43cc-9260-83211c84a63e` | 30 | `WorkId` (Req/Idx/Uniq), `CustomerCode` (Req/Idx), `PropertyCode` (Idx), `ContractCode` (Idx) 一致 | `Customer`・`Property` 一致 / **`Opportunity`（→ `Opportunities.OpportunityId`）未追加** | 実機 4（既定: すべてのアイテム） vs 正本 2 | **Stage 1** |
| 4 | `Opportunities` | 商談 | **既存** | `/Lists/Opportunities`（一致） | `a4717e2c-6ae4-4927-abcb-416e927bc396` | 8 | **`OpportunityId` が実機 `Req=false, Idx=false, Unique=false`**（正本はすべて `true`） | 実機 `CustomerLookup` → `Title` (Opt/非索引) vs 正本 `CustomerId` → `CustomerId` (Req/Idx) **競合**。`WorkId`, `Property` **未追加** | 実機 2（既定: 営業フェーズ別ボード） vs 正本 4 | **Stage 2（要 PO 判断後）** |
| 5 | `AfterService` | アフター管理 | **既存** | `/Lists/AfterService`（一致） | `6d279634-c169-4acd-9e54-212dd861bd5a` | 10 | `AfterServiceId` (Req/Idx/Uniq), `CustomerCode` (Req/Idx), `PropertyCode` (Req/Idx), `RelatedWorkCode` (Opt/Idx) 一致 | `Customer`・`Property` 一致 / **`RelatedWork`（→ `WorkHistory.WorkId`, Opt/Idx）未追加** | 実機 3（既定: アフター対応ボード） vs 正本 3 | **Stage 1** |
| 6 | `ActivityLogs` | 活動履歴 | **未作成** | 未作成（新設時 `/Lists/ActivityLogs`） | — | 0 | 全 11 列未作成 | `CustomerId` → `CustomersV1.CustomerId`, `WorkId` → `WorkHistory.WorkId` | 正本 0 | **Stage 3（PO 導入時期判断）** |
| 7 | `Vendors` | 業者マスタ | **未作成** | 未作成（新設時 `/Lists/Vendors`） | — | 0 | 全 5 列未作成（`VendorId` Req/Idx/Uniq） | 依存なし（0 本） | 正本 0 | **Stage 3** |
| 8 | `SubcontractAssignments` | 協力業者割当 | **未作成** | 未作成（新設時 `/Lists/SubcontractAssignments`） | — | 0 | 全 10 列未作成（`AssignmentId` Req/Idx/Uniq） | `Property` → `Properties.PropertyId`, `Work` → `WorkHistory.WorkId`, `Vendor` → `Vendors.VendorId` | 正本 0 | **Stage 3** |

---

### 2.2 既存 5 リストの詳細差分（確認済み事項と未確認事項の分離）

#### (1) `CustomersV1`（表示名: `顧客V1(検証用)`）

- **実機 URL / GUID / 件数**: `/Lists/V1` / `8cd9e8da-66bb-4d41-b9dd-a24b3779c35a` / 30 件
- **URL と `internalName` の差異**: 実機は `/Lists/V1` であり、`lists.json` の `internalName`（`CustomersV1` → `Lists/CustomersV1`）と一致しない。表示名は `顧客V1(検証用)` で一致。
- **キー・Lookup 確認済み事項**:
  - `CustomerId`: 実機 `Required=true, Indexed=true, Unique=true`（正本と一致）。
  - Lookup 列: なし（正本と一致）。
- **非キー列（正本全 12 列中の残り 11 列）の確認状況**:
  - 正本定義: `CustomerType`, `CustomerStatus`(Idx), `SalesRep`(Idx), `Area`(Idx), `RegisteredOn`, `LastContactOn`, `NameNormalized`(Idx), `DedupState`(Idx, default=`通常`), `MergedIntoId`, `RunId`(Idx), `LastContactNote`(Note)。
  - **未確認**: 2026-12-03 棚卸し要約は主キー・Lookup・ビュー数中心のため、上記 11 列（特に `RunId`, `LastContactNote`, `DedupState` の既定値・索引）の有無および属性一致は **Stage 0 の READ-ONLY `/fields` 全列取得で確認が必要**。
- **ビュー差分**:
  - 実機: 4 件（既定: `すべてのアイテム`）。
  - 正本（2 件）: `顧客検索`, `ステータス別`。
  - **未確認**: 実機 4 ビューの内訳・表示列・クエリが正本 2 ビューを含んでいるかは Stage 0 の READ-ONLY `/views` 取得で確認する。

#### (2) `Properties`（表示名: `物件`）

- **実機 URL / GUID / 件数**: `/Lists/List` / `274d16a4-25c7-426c-9df6-236f291cb48e` / 30 件
- **URL と `internalName` の差異**: 実機は `/Lists/List` であり、`Lists/Properties` と一致しない。表示名は `物件` で一致。
- **キー・Lookup 確認済み事項**:
  - `PropertyId`: `Required=true, Indexed=true, Unique=true`（一致）。
  - `CustomerCode`: `Required=true, Indexed=true`（一致）。
  - `Customer` (Lookup): → `顧客V1(検証用)`（`CustomerId`, `Required=true, Indexed=true`、正本と一致）。
- **非キー列（正本全 12 列中の残り 9 列）の確認状況**:
  - 正本定義: `City`(Req/Idx), `BuildingType`, `BuiltYear`, `RunId`(Idx), `BuiltAgeBand`(Choice/Idx), `PostalCode`, `StreetAddress`(Idx), `AddressNormalized`(Idx), `BuildingName`。
  - **未確認**: 上記 9 列（特に後発追加の `RunId`, `BuiltAgeBand`, `PostalCode`, `StreetAddress`, `AddressNormalized`, `BuildingName`）の有無・索引は Stage 0 の READ-ONLY `/fields` 全列取得で確認が必要。
- **ビュー差分**:
  - 実機: 3 件（既定: `すべてのアイテム`）。
  - 正本（1 件）: `顧客別物件`。
  - **未確認**: 実機 3 ビューの内訳は Stage 0 の READ-ONLY `/views` 取得で確認する。

#### (3) `WorkHistory`（表示名: `工事履歴`）

- **実機 URL / GUID / 件数**: `/Lists/List1` / `37f87192-e9ee-43cc-9260-83211c84a63e` / 30 件
- **URL と `internalName` の差異**: 実機は `/Lists/List1` であり、`Lists/WorkHistory` と一致しない。表示名は `工事履歴` で一致。
- **キー・Lookup 確認済み事項**:
  - `WorkId` (Req/Idx/Uniq), `CustomerCode` (Req/Idx), `PropertyCode` (Idx), `ContractCode` (Idx) — いずれも正本と一致。
  - `Customer` (Lookup → `顧客V1(検証用).CustomerId`, Req/Idx) — 正本と一致。
  - `Property` (Lookup → `物件.PropertyId`, Opt/Idx) — 正本と一致。
- **確認済みの不足列（2026-12-03 棚卸し §4）**:
  - `Opportunity`（`元商談`, Lookup → `Opportunities.OpportunityId`, Opt, Idx=true）— **実機未追加**。
  - `OpportunityCode`（`商談ID(文字列)`, Text, Opt, Idx=true）— **実機未追加**。
- **非キー列（正本全 29 列中のその他 21 列）の確認状況**:
  - 正本定義: `WorkClass`, `WorkType`, `StartDate`, `CompletedOn`, `WorkStatus`(8 フェーズ Choice), `Amount`, `AssignedTo`, `Source`(4 値 Choice), `SalesRecordedOn`, `RunId`, `OpportunityPhase`, `OpportunityExpectedCloseOn`, `ContractStatus`, `ContractSignedOn`, `PlannerName`, `DesignerName`, `AfterServiceStatus`, `AfterCompletedOn`, `AssignedToPerson`(User/Idx), `PlannerPerson`(User), `DesignerPerson`(User)。
  - **未確認**: 特に `AssignedToPerson` / `PlannerPerson` / `DesignerPerson`（Microsoft 365 User 列）、`SalesRecordedOn`, `RunId`, および `WorkStatus`（8 フェーズ）・`Source`（`Opportunity転記` 等 4 値）の選択肢一致は Stage 0 の READ-ONLY `/fields` 全列取得で確認が必要（注意: 既存 Choice 列の選択肢追加は追加専用 provisioner では自動更新されない）。
- **ビュー差分**:
  - 実機: 4 件（既定: `すべてのアイテム`）。
  - 正本（2 件）: `顧客別工事履歴`, `進行中の工事`（8 フェーズのうち「引き渡し」以外 7 値フィルタ）。
  - **未確認**: 実機 4 ビューの内訳・クエリ一致は Stage 0 の READ-ONLY `/views` 取得で確認する。

#### (4) `Opportunities`（表示名: `商談`）— **構造ギャップ最大・要 PO 判断**

- **実機 URL / GUID / 件数**: `/Lists/Opportunities` / `a4717e2c-6ae4-4927-abcb-416e927bc396` / 8 件
- **URL と `internalName` の差異**: 実機 URL は `/Lists/Opportunities` で正本 `internalName`（`Opportunities`）と一致。表示名も `商談` で一致。
- **主キー制約差分（確認済み・重要リスク 3）**:
  - `OpportunityId`: 実機は **`Required=false, Indexed=false, Unique=false`**。正本は **`Required=true, Indexed=true, Unique=true`**。
- **Lookup 列差分（確認済み・重要リスク 2）**:
  - 実機既存: `CustomerLookup`（表示名: `取引先名`）→ `顧客V1(検証用)` の **`Title`**（`Required=false`, 非索引）。
  - 正本定義（Lookup 3 本）:
    1. `CustomerId`（表示名: `取引先名`）→ `CustomersV1.CustomerId`（`Required=true, Indexed=true`）— **実機と内部名・参照列・必須/索引がすべて乖離、表示名のみ衝突**。
    2. `WorkId`（表示名: `関連工事`）→ `WorkHistory.WorkId`（Opt, Idx=true）— **実機未追加**。
    3. `Property`（表示名: `物件`）→ `Properties.PropertyId`（Opt, Idx=true）— **実機未追加**。
- **確認済みの不足列および未確認列（正本全 22 列）**:
  - 2026-12-03 棚卸し §4 で正本との乖離・不足を確認済み: `CustomerId` (Lookup), `CustomerCode` (Text, Req/Idx), `Outcome` (Choice, Req/Idx, default=`進行中`), `LostReason` (Choice, Idx), `WorkId` (Lookup), `Property` (Lookup), `PropertyCode` (Text, Idx)。
  - その他正本列（実機有無・選択肢・索引は Stage 0 の READ-ONLY `/fields` 全列取得で最終確認）: `Phase`(Req/Idx, default=`1.資料請求/問い合わせ`), `WorkCategory`, `SalesOwner`, `YomiRank`, `Probability`, `ExpectedCloseOn`, `DesiredTiming`, `DecisionMaker`, `LeadSource`, `EstimatedAmount`, `NextActionNote`, `WorkCreationLock`, `LockToken`, `SalesOwnerPerson`(User/Idx)。
- **ビュー差分**:
  - 実機: 2 件（既定: `営業フェーズ別ボード`）。
  - 正本（4 件）: `進行中の商談`, `フェーズ別商談`, `顧客別商談`, `終了商談一覧`。
  - 差分影響: 正本 4 ビューはいずれも `Outcome`, `CustomerCode`, `CustomerId`（一部 `WorkId`, `LostReason`）を参照しているため、列追加と既存 8 件のデータ補完前の作成・利用は不整合を招く。

#### (5) `AfterService`（表示名: `アフター管理`）

- **実機 URL / GUID / 件数**: `/Lists/AfterService` / `6d279634-c169-4acd-9e54-212dd861bd5a` / 10 件
- **URL と `internalName` の差異**: 実機 URL は `/Lists/AfterService` で正本 `internalName`（`AfterService`）と一致。表示名も `アフター管理` で一致。
- **キー・Lookup 確認済み事項**:
  - `AfterServiceId` (Req/Idx/Uniq), `CustomerCode` (Req/Idx), `PropertyCode` (Req/Idx), `RelatedWorkCode` (Opt/Idx) — いずれも正本と一致。
  - `Customer` (Lookup → `顧客V1(検証用).CustomerId`, Opt, 非索引) — 正本（`required: false, indexed: false`）と一致。
  - `Property` (Lookup → `物件.PropertyId`, Opt, 非索引) — 正本（`required: false, indexed: false`）と一致。
- **確認済みの不足列**:
  - `RelatedWork`（`関連工事`, Lookup → `WorkHistory.WorkId`, Opt, Idx=true）— **実機未追加**（2026-12-03 棚卸し §4 および 2026-12-02 監査の両方で確認済み）。
  - `AssignedToPerson`（`担当者(M365)`, User, Opt, Idx=true）— **実機未追加**（2026-12-02 監査の UI 列一覧で確認済み）。
- **その他正本列（全 19 列中の残り 11 列）の確認状況**:
  - 正本定義: `Status`(Req/Idx, default=`未対応`, 2026-12-02 監査で選択肢一致を確認済み), `Category`(Req/Idx), `Priority`(default=`中`), `AssignedTo`, `ReceivedOn`(Req/Idx), `ScheduledOn`(Idx), `CompletedOn`, `WarrantyType`, `IsBillable`(Req, default=`無償`), `Summary`(Req), `ResolutionNote`。
  - **未確認**: `Status` 以外の Choice 値・索引・必須フラグの一致は Stage 0 の READ-ONLY `/fields` 全列取得で確認する。
- **ビュー差分**:
  - 実機: 3 件（既定: `アフター対応ボード`）。
  - 正本（3 件）: `定期点検予定`, `未完了アフター`, `物件別アフター履歴`。
  - **未確認**: 実機の既定ビューは `アフター対応ボード` であり、標準の「すべてのアイテム」を含めると実機 3 ビューに正本 3 ビューがすべて揃っていない可能性が高い。Stage 0 の READ-ONLY `/views` 取得で確認する。

---

### 2.3 未作成 3 リストの定義と Lookup 依存関係

| リスト (`internalName` / 表示名) | 列数 / ビュー数 | 主キー（Unique） | Lookup 列と参照先（依存先リスト） | 依存先の状態 (2026-12-03) |
|---|---:|---|---|---|
| `ActivityLogs`（`活動履歴`） | 11 / 0 | なし（`ActivityDateTime` Idx） | `CustomerId` → `CustomersV1.CustomerId` (Req/Idx)<br>`WorkId` → `WorkHistory.WorkId` (Opt/Idx) | `CustomersV1`（既存 `/Lists/V1`）<br>`WorkHistory`（既存 `/Lists/List1`） |
| `Vendors`（`業者マスタ`） | 5 / 0 | `VendorId` (Req/Idx/Uniq) | **なし** | 依存先なし（単独作成可能） |
| `SubcontractAssignments`（`協力業者割当`） | 10 / 0 | `AssignmentId` (Req/Idx/Uniq) | `Property` → `Properties.PropertyId` (Req/Idx)<br>`Work` → `WorkHistory.WorkId` (Opt/Idx)<br>`Vendor` → `Vendors.VendorId` (Req/Idx) | `Properties`（既存 `/Lists/List`）<br>`WorkHistory`（既存 `/Lists/List1`）<br>`Vendors`（**未作成**：同時作成または先行作成が必要） |

```text
[既存実機リスト]
  CustomersV1 (/Lists/V1)  <-------+-------------------------+
  Properties  (/Lists/List) <------+----+                    |
  WorkHistory (/Lists/List1)<------+----+----+               |
                                   |    |    |               |
[未作成 3 リスト]                  |    |    |               |
  Vendors (独立・依存なし) <-------+----+----+----+          |
                                        |    |    |          |
  SubcontractAssignments ---------------+----+----+          |
    (Property->Properties, Work->WorkHistory, Vendor->Vendors)
  ActivityLogs ----------------------------------------------+
    (CustomerId->CustomersV1, WorkId->WorkHistory)
```

---

## 3. 重要リスクと事前確認ポイント・PO 判断事項

> [!WARNING]
> 以下の 3 点は、PR #207 マージ後にそのままプロビジョニングを実行した場合に**実サイトで停止・衝突・期待未達を起こす主要リスク**である。Stage 1〜3 の実行前に必ず確認・対処すること。

### リスク 1: 実機 URL（`/Lists/V1`, `/Lists/List`, `/Lists/List1`）と日本語表示名、`Find-ExistingList` / PR #207 preflight の解決リスク

- **事実**:
  - 実機既存 5 リストのうち初期 3 リストは URL パスが `Lists/<internalName>` ではなく、`/Lists/V1`（`CustomersV1`）、`/Lists/List`（`Properties`）、`/Lists/List1`（`WorkHistory`）となっている。
  - `tools/provision/Invoke-Provision.ps1` の `Find-ExistingList -Internal $Internal -Title $Title` は、次の 3 候補を順に `Get-PnPList -Identity` へ渡して既存リストを検出する。
    1. `$Title`（表示名）
    2. `Lists/<InternalName>`
    3. `<InternalName>`
- **2 つの実行ケースと具体的なリスク**:
  1. **対象リストが `--lists`（変更対象）に含まれる場合**:
     - `create_list` ステップから `$listTitle[$Internal] = $Title`（例: `WorkHistory` → `工事履歴`）が登録されるため、第 1 候補の日本語表示名で既存リストに一致して `skipped-exists` となる設計である。
     - ただし `PROVISIONING_RUNBOOK.md` Known limits に記載のとおり、`name` と `internalName` が異なるケースの再実行検出は実サイト未検証である。表示名に全角/半角・空白の微差が 1 文字でもあると既存検出に失敗し、`New-PnPList` で重複リストが新設されてしまう。
  2. **対象リストが `scope.dependencyOnlyLists`（変更対象外の Lookup 参照先）になる場合（PR #207 コード確認済みの重大注意点）**:
     - PR #207（`origin/tanihidegit/scoped-provisioning` 時点）の `provision.py` は `scope.dependencyOnlyLists` に `internalName` の配列のみを出力し、スキーマの日本語表示名（`name`）を含めない。
     - 同 PR の `Invoke-Provision.ps1` の preflight 検証は `Find-ExistingList -Internal $targetList -Title $targetList` を呼び出すため、`CustomersV1` / `Properties` / `WorkHistory` に対して試行される Identity は `CustomersV1`・`Lists/CustomersV1`（および `Properties`・`Lists/Properties`、`WorkHistory`・`Lists/WorkHistory`）のみとなる。
     - 実機は表示名が日本語（`顧客V1(検証用)`, `物件`, `工事履歴`）、URL が `/Lists/V1`, `/Lists/List`, `/Lists/List1` であるため、**PR #207 現行実装のまま上記 3 リストのいずれかを `dependencyOnlyLists` に含むスコープ計画を `-Execute` すると、preflight で `PREFLIGHT_LOOKUP_TARGET_LIST_MISSING` によりフェイルクローズ（安全停止）する可能性が極めて高い**。
     - （なお、`Opportunities` は `/Lists/Opportunities`、`AfterService` は `/Lists/AfterService` のため、`Lists/<InternalName>` で解決できる。）
- **事前確認ポイントと対策**:
  1. **最優先対策（要開発・PO 確認）**: PR #207 マージ前後のスコープ計画仕様として、`dependencyOnlyLists` の preflight 解決がスキーマ表示名（`name`）も参照できるよう拡張する（または追従 PR で対応する）ことを検討する。
  2. **実サイト事前 READ-ONLY 確認**: 実適用前に、`Get-PnPList -Identity` で既存 5 リスト（表示名完全一致および GUID 一致）が意図どおり 1 対 1 で解決されるかを READ-ONLY で確認する。
  3. **禁止すべき安易な回避策**: preflight を通す目的だけで `CustomersV1` や `Properties` を無検討に `--lists`（変更対象）へ追加してはならない。変更対象を広げると未確認の不足列やビューが意図せず作成されるため、変更対象に含める場合は必ず事前に全列・全ビューの READ-ONLY 差分と PO 承認を得ること。

### リスク 2: 実機 `商談`（`Opportunities`）の既存 Lookup `CustomerLookup → Title` と正本 `CustomerId → CustomerId` の競合・併存リスク

- **事実**:
  - 実機 `商談`（`/Lists/Opportunities`、8 件）には既存 Lookup 列 `CustomerLookup`（表示名: `取引先名`、参照先: `顧客V1(検証用).Title`、任意、非索引）が存在する。
  - 正本 `lists.json` には `CustomerId`（表示名: `取引先名`、参照先: `CustomersV1.CustomerId`、**必須**、**索引**）および `CustomerCode`（表示名: `顧客ID(文字列)`、**必須**、**索引**）が定義されている。
  - 追加専用 provisioner（`Invoke-Provision.ps1`）は既存列の削除・リネーム・参照先変更を一切行わない。
- **そのまま適用した場合に起きる問題**:
  1. 内部名が異なる（`CustomerLookup` ≠ `CustomerId`）ため `CustomerId` が新規追加されるが、**表示名がともに「取引先名」で衝突する**（SharePoint 側で同名表示列の作成エラー、または UI 上に「取引先名」が 2 列併存して誤入力を招く）。
  2. 新設される必須列（`CustomerId`, `CustomerCode`, `Outcome` 等）は既存 8 件に対して空値のまま残り、アイテム編集・ビューフィルタ・Power Automate（契約→工事履歴転記フロー）で不整合やエラーを起こす。
- **移行時の重複列整理・データ補完手順（推奨案）**:
  1. **適用前（PO 手動 UI）**: 既存 8 件を CSV エクスポート保全したうえで、表示名衝突を回避するため既存 `CustomerLookup` の表示名を暫定的に変更する（例: `取引先名(旧・非推奨)`、内部名 `CustomerLookup` は不変）。
  2. **適用（Stage 2）**: scoped provisioning で `Opportunities` の不足列（`CustomerId`, `CustomerCode`, `Outcome`, `LostReason`, `WorkId`, `Property`, `PropertyCode`, `WorkCreationLock`, `LockToken`, `SalesOwnerPerson` 等）と正本 4 ビューを追加。
  3. **適用後データ補完（PO 手動）**: 既存 8 件（合成データ）について、`CustomerLookup` の値を参照して新 `CustomerId`（Lookup → `CustomerId`）および `CustomerCode`（文字列）を補完し、`Outcome` 等も整合させる。
  4. **旧列の整理（要 PO 個別承認）**: 既存 `CustomerLookup` はまずビュー・入力フォームから非表示化し、Canvas アプリおよびフローの動作確認後に削除要否を別途 PO 判断する（リスト本体は削除禁止）。
- **PO 判断点（Stage 2 着手前の必須決定事項）**:
  - **判断点 2-A**: 正本準拠（新 `CustomerId` 追加＋旧 `CustomerLookup` 暫定リネーム→非表示化）を採用するか、あるいは実機 `CustomerLookup` を正本側へ逆反映するスキーマ変更を選ぶか（後者は `lists.json`・`tools/opp_to_work`・設計書全体への波及が大きいため非推奨）。
  - **判断点 2-B**: 既存 8 件の合成データを手動補完して維持するか、補完手順の担当・実施タイミングをいつにするか。
  - **判断点 2-C**: 既存既定ビュー `営業フェーズ別ボード` を既定のまま維持し、正本 4 ビューを追加のみとするか。

### リスク 3: 既存 `OpportunityId`（実機で非必須 / 非索引 / 非一意）への制約反映は追加専用 provisioner の範囲外

- **事実**:
  - 実機 `商談` の `OpportunityId` は `Required=false, Indexed=false, Unique=false` である一方、正本 `lists.json` では `Required=true, Indexed=true, Unique=true`。
  - `Invoke-Provision.ps1` の実装上、`add_field` で既存列を検出すると `skipped-exists`（`$created` 未登録）となり、後続の `set_index` は **同一実行で新規作成された列のみ** を対象とするため、既存列に対しては `skipped-preexisting-field` を出力して何もしない（`PROVISIONING_RUNBOOK.md` Known limits に明記）。
- **必要な手動フォロー手順（PO 承認後・Stage 2 内で実施）**:
  1. 既存 8 件（合成データ）の `OpportunityId` に空値・重複値がないことを確認し、欠損・重複があれば先に補完する。
  2. `SANDBOX_VERIFICATION_PLAN.md` §3.2（Index-before-Unique 順序要件および 5,000 件閾値）に従い、**8 件の段階で必ず以下の順に手動 UI 設定する**:
     - 手順 1: `OpportunityId` に **インデックス（Indexed）** を作成。
     - 手順 2: `OpportunityId` の **一意の値を適用する（`EnforceUniqueValues`）** を有効化。
     - 手順 3: `OpportunityId` の **必須列（Required）** を有効化。
  3. 同様に、Stage 0 全列棚卸しで他の既存列に必須・索引・Choice 選択肢の乖離が見つかった場合も、追加専用 provisioner の対象外として個別に PO 判断・手動フォロー計画へ分離する。

---

## 4. 推奨段階適用ステージ案（Stage 0 〜 Stage 3）

> [!NOTE]
> 以下すべてのコマンド例は **PR #207（`tanihidegit/scoped-provisioning`）の `main` マージ後が前提** である。`tools/provision/allowed_sites.txt` の編集および `-Execute` の実行は、PO 個別承認（`PO-APPROVED:<issue/comment ref>`）取得後にのみ行う。

### 全体ロードマップ

| ステージ | 対象 (`--lists`) | 目的 | `scope.dependencyOnlyLists`（preflight 確認対象） | 主なゲート条件 |
|---|---|---|---|---|
| **Stage 0** | 変更なし（READ-ONLY） | 全列・全ビュー差分確定、PR #207 マージ＋表示名解決確認、事前バックアップ | — | PR #207 マージ、全 5 リスト `/fields`・`/views` 取得、リスク 1 解消 |
| **Stage 1** | **Stage 1a**: `AfterService`<br>**Stage 1b**: `WorkHistory`<br>（または一括 `AfterService,WorkHistory`） | 既存列競合のない安全追加列・ビューの段階検証 | `AfterService` 単独: `CustomersV1, Properties, WorkHistory`<br>`WorkHistory` 単独または一括: `CustomersV1, Opportunities, Properties` | Stage 0 クリア、PO 承認、事前 CSV バックアップ |
| **Stage 2** | `Opportunities` | PO 仕様判断後の `商談` 列・ビュー追従＋手動制約・データ補完 | `CustomersV1, Properties, WorkHistory` | Stage 1 検証 OK、リスク 2・3 の PO 判断確定、`CustomerLookup` 表示名衝突回避 |
| **Stage 3** | **Stage 3a**: `Vendors`<br>**Stage 3b**: `SubcontractAssignments`<br>**Stage 3c**: `ActivityLogs`<br>（または一括 3 リスト） | 未作成 3 リストの新設 | `Vendors` 単独: **なし (`[]`)**<br>`SubcontractAssignments` 単独: `Properties, Vendors, WorkHistory`<br>`ActivityLogs` 単独: `CustomersV1, WorkHistory`<br>3 リスト一括: `CustomersV1, Properties, WorkHistory` | Stage 2 検証 OK（`Vendors` 単独検証は独立実施も可）、`ActivityLogs` 導入時期の PO 判断 |

---

### Stage 0: 事前ゲート（READ-ONLY 棚卸し補完・PR #207 マージ・事前準備）

1. **PR #207 の `main` マージ確認**および **リスク 1（`dependencyOnlyLists` での日本語表示名リスト解決）の確認・必要時のフォロー修正マージ**。
2. **既存 5 リストの完全 READ-ONLY メタデータ確認**:
   - `CustomersV1` / `Properties` / `WorkHistory` / `Opportunities` / `AfterService` の未確認非キー列・Choice 選択肢・既存ビュー名一覧を `/fields`・`/views` で取得し、不足列・属性乖離リストを確定する。
   - もし `CustomersV1` / `Properties` にも未追加列（例: `RunId`, `LastContactNote`, `BuiltAgeBand`, `StreetAddress` 等）が確認された場合は、Stage 1 に混ぜず **別サブステージ（例: Stage 1c）** として独立した `--lists` 計画・PO 承認を切る。
3. **PO 個別承認の取得と `allowed_sites.txt` 更新**:
   - Issue #22 / #60 上で対象ステージ・対象リスト・適用日時に対する PO 承認（`PO-APPROVED:<issue/comment ref>`）を取得。
   - 承認後のみ、レビュー済みコミットで `tools/provision/allowed_sites.txt` に正確な URL `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` を登録（綴り確認: `nojima` であり `noijma` ではないこと、ワイルドカード・`mock` 禁止）。
4. **適用前バックアップ実施**（§5.1 チェックリスト参照）。

---

### Stage 1: 安全追加列検証（`AfterService` / `WorkHistory`）

- **狙い**: 既存列との名称・型競合がなく、参照先リストと主キーがすでに実機に揃っている 2 リストを対象に、PR #207 scoped provisioning の実サイト初回検証を行う。
- **推奨分割**:
  - **Stage 1a（`AfterService` 単独）**: URL が `/Lists/AfterService` で `internalName` と一致しており、`RelatedWork`（Lookup → `WorkHistory.WorkId`）と `AssignedToPerson`（User）等の不足列・正本 3 ビューを追加。最小リスクで scoped provisioning の挙動と冪等性を確認できる。
  - **Stage 1b（`WorkHistory` 単独）**: URL が `/Lists/List1`（日本語表示名 `工事履歴`）のため、`Find-ExistingList` による表示名解決・`skipped-exists` を検証しつつ、`Opportunity`（Lookup → `Opportunities.OpportunityId`）・`OpportunityCode`・Microsoft 365 User 列等を追加する。
    - ※ `WorkHistory.Opportunity` が参照する `Opportunities.OpportunityId` は実機で非必須・非一意のため、「`OpportunityId` の制約整備（Stage 2）前に Stage 1b で列だけ追加する」か「Stage 2 で `Opportunities` の制約整備後に Stage 1b を実施する」かは PO が選択可能。
- **preflight 確認対象（`scope.dependencyOnlyLists`）**:
  - Stage 1a（`AfterService`）: `CustomersV1`（`CustomerId`）、`Properties`（`PropertyId`）、`WorkHistory`（`WorkId`）
  - Stage 1b（`WorkHistory`）または一括（`AfterService,WorkHistory`）: `CustomersV1`（`CustomerId`）、`Opportunities`（`OpportunityId`）、`Properties`（`PropertyId`）
- **dry-run コマンド例（PR #207 マージ後前提・ネットワーク接続なし）**:

```powershell
# Stage 1a: AfterService 単独プラン生成（ネットワーク接続なし）
python tools/provision/provision.py `
  --schema provisioning/schema/lists.json `
  --lists AfterService `
  --out tools/provision/out/stage1a-afterservice.plan.json

# Python 側サイトガード確認（任意・オフライン）
python tools/provision/provision.py `
  --schema provisioning/schema/lists.json `
  --lists AfterService `
  --check-site https://nojimak.sharepoint.com/sites/nojima-crm-sandbox `
  --allowlist tools/provision/allowed_sites.txt

# PowerShell dry-run（既定動作・接続なし・変更なし）
pwsh tools/provision/Invoke-Provision.ps1 `
  -PlanPath tools/provision/out/stage1a-afterservice.plan.json `
  -TargetSiteUrl https://nojimak.sharepoint.com/sites/nojima-crm-sandbox `
  -Lists AfterService
```

```powershell
# Stage 1b（または Stage 1 一括）: AfterService,WorkHistory のプラン生成・dry-run
python tools/provision/provision.py `
  --schema provisioning/schema/lists.json `
  --lists AfterService,WorkHistory `
  --out tools/provision/out/stage1-afterservice-workhistory.plan.json

pwsh tools/provision/Invoke-Provision.ps1 `
  -PlanPath tools/provision/out/stage1-afterservice-workhistory.plan.json `
  -TargetSiteUrl https://nojimak.sharepoint.com/sites/nojima-crm-sandbox `
  -Lists AfterService,WorkHistory
```

- **本実行コマンド形式（参考：PR #207 マージ＋PO 個別承認取得後のみ）**:

```powershell
# 1 回目（適用）および 2 回目（冪等性確認：全ステップ skipped-exists 確認）
pwsh tools/provision/Invoke-Provision.ps1 `
  -PlanPath tools/provision/out/stage1a-afterservice.plan.json `
  -TargetSiteUrl https://nojimak.sharepoint.com/sites/nojima-crm-sandbox `
  -Lists AfterService `
  -ClientId <entra-app-client-id> `
  -Execute `
  -ApprovalRef 'PO-APPROVED:#22-issuecomment-<id>'
```

---

### Stage 2: `Opportunities` 差分追従（PO 仕様判断・衝突回避後）

- **開始条件**:
  1. Stage 1 の検証および冪等性確認が PASS していること。
  2. §3 リスク 2（`CustomerLookup` vs `CustomerId`）およびリスク 3（`OpportunityId` 制約）の PO 判断が Issue #22 / #60 に記録されていること。
  3. 既存 8 件の CSV バックアップ取得および（PO 判断に基づく）`CustomerLookup` 表示名暫定変更が終わっていること。
- **preflight 確認対象（`scope.dependencyOnlyLists`）**:
  - `CustomersV1`（`CustomerId`）、`Properties`（`PropertyId`）、`WorkHistory`（`WorkId`）
- **dry-run コマンド例（PR #207 マージ後前提・ネットワーク接続なし）**:

```powershell
# Stage 2: Opportunities プラン生成（ネットワーク接続なし）
python tools/provision/provision.py `
  --schema provisioning/schema/lists.json `
  --lists Opportunities `
  --out tools/provision/out/stage2-opportunities.plan.json

# PowerShell dry-run（接続なし・変更なし）
pwsh tools/provision/Invoke-Provision.ps1 `
  -PlanPath tools/provision/out/stage2-opportunities.plan.json `
  -TargetSiteUrl https://nojimak.sharepoint.com/sites/nojima-crm-sandbox `
  -Lists Opportunities
```

- **Stage 2 適用後の必須手動フォロー（provisioner 範囲外・PO 実施）**:
  1. 既存 8 件（合成データ）の `OpportunityId` 採番・重複排除、`CustomerId`（Lookup）・`CustomerCode`（Text）・`Outcome`（Choice）等の補完。
  2. `OpportunityId` に対して SharePoint リスト設定で **Index → Unique（`EnforceUniqueValues`）→ Required** の順に制約を有効化。
  3. 旧 `CustomerLookup` 列をビュー・フォームから非表示化（削除は別途 PO 承認）。
  4. 正本 4 ビュー（`進行中の商談`, `フェーズ別商談`, `顧客別商談`, `終了商談一覧`）の表示確認および 2 回目 `-Execute` での冪等性確認（既存列 `OpportunityId` の `set_index` は `skipped-preexisting-field`、他は `skipped-exists` となることを確認）。

---

### Stage 3: 未作成 3 リスト新設（`Vendors` / `SubcontractAssignments` / `ActivityLogs`）

- **推奨サブステージ構成**:
  - **Stage 3a（`Vendors` 単独）**: `dependencyOnlyLists` が空（`[]`）で外部依存ゼロ。新設リストの作成・主キー `VendorId` の Index/Unique 付与・冪等性確認を最小単位で実施できる（なお、独立性が高いため PO 判断で先行検証に使うことも可能）。
  - **Stage 3b（`SubcontractAssignments`、または `Vendors,SubcontractAssignments` 一括）**:
    - `Vendors` 先行後の `SubcontractAssignments` 単独: `dependencyOnlyLists` = `["Properties", "Vendors", "WorkHistory"]`
    - `Vendors,SubcontractAssignments` 一括: `dependencyOnlyLists` = `["Properties", "WorkHistory"]`（`Vendors` は同一プラン内で先行作成される）
  - **Stage 3c（`ActivityLogs`）**:
    - `dependencyOnlyLists` = `["CustomersV1", "WorkHistory"]`
    - ※ `ActivityLogs` は 11/30 MVP でスコープ外とされた経緯があるため、Power Automate のエラー記録（`ErrorCode` 列）や活動ログ機能の検証開始タイミングと合わせて PO が実施可否・時期を判断する。
  - **一括案（`ActivityLogs,Vendors,SubcontractAssignments`）**: `dependencyOnlyLists` = `["CustomersV1", "Properties", "WorkHistory"]`。
- **dry-run コマンド例（PR #207 マージ後前提・ネットワーク接続なし）**:

```powershell
# Stage 3a: Vendors 単独（dependencyOnlyLists = []）
python tools/provision/provision.py `
  --schema provisioning/schema/lists.json `
  --lists Vendors `
  --out tools/provision/out/stage3a-vendors.plan.json

pwsh tools/provision/Invoke-Provision.ps1 `
  -PlanPath tools/provision/out/stage3a-vendors.plan.json `
  -TargetSiteUrl https://nojimak.sharepoint.com/sites/nojima-crm-sandbox `
  -Lists Vendors

# Stage 3 全体一括例（ActivityLogs,Vendors,SubcontractAssignments）
python tools/provision/provision.py `
  --schema provisioning/schema/lists.json `
  --lists ActivityLogs,Vendors,SubcontractAssignments `
  --out tools/provision/out/stage3-new-lists.plan.json

pwsh tools/provision/Invoke-Provision.ps1 `
  -PlanPath tools/provision/out/stage3-new-lists.plan.json `
  -TargetSiteUrl https://nojimak.sharepoint.com/sites/nojima-crm-sandbox `
  -Lists ActivityLogs,Vendors,SubcontractAssignments
```

---

## 5. 適用前バックアップ・適用後検証・ロールバック / 緊急停止基準

### 5.1 適用前バックアップおよび事前チェックリスト（各ステージ共通）

`docs/ops/BACKUP_STRATEGY.md`（§4「随時: 大きな一括変更・移行の直前にフルを実施」）および `docs/verify/SANDBOX_VERIFICATION_PLAN.md` §7.2 に準拠し、各ステージ実行直前に **PO が手動で** 以下を実施・記録する。

- [ ] **接続先 URL 確認**: 対象が `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` のみであり、`/sites/nojima-crm-mock` やテナントルートが含まれないことを確認。
- [ ] **全既存リストのフル CSV エクスポート**: 既存 5 リスト（`CustomersV1`, `Properties`, `WorkHistory`, `Opportunities`, `AfterService`）を CSV エクスポートし、PO 管理下の専用保存先（SharePoint ライブラリまたは管理者 OneDrive）へ世代別フォルダ（例: `backup/2026-12-stage<N>/`）で保全（**外部持ち出し・未承認の権限変更禁止、合成データのみであることを確認**）。
- [ ] **現状スナップショット記録（READ-ONLY）**: 既存 5 リストの件数（基準: 30 / 30 / 30 / 8 / 10）、GUID、URL パス、最終更新日時、ビュー一覧、およびサイト権限一覧を Issue #60（または #22）へ記録。
- [ ] **バージョン管理の有効化確認（V19）**: 既存 5 リストでアイテムバージョン履歴が有効であることを確認。
- [ ] **PO 承認・allowlist・dry-run 結果の確認**:
  - Issue #22 / #60 に `PO-APPROVED:<issue/comment ref>` が記録されている。
  - `tools/provision/allowed_sites.txt` が承認済み URL と完全一致している。
  - `provision.py` の生成 JSON 内の `scope.lists`・`scope.dependencyOnlyLists` および全ステップが意図どおりであり、PowerShell dry-run の出力に想定外の変更ステップが含まれない。
- [ ] **（参考）オフライン事前整形確認**: 必要に応じて `python -I tools/backup/export_lists_dryrun.py` でオフライン書式確認のみ行う（本番バックアップの代替ではない）。

### 5.2 適用後検証チェックリスト（各ステージ共通・V1〜V24 連携）

- [ ] **変更ログ確認**: `tools/provision/out/provision-changelog-*.jsonl` に `connect=ok`、`preflight_lookup=ok`、各ステップの結果（`created` / `skipped-exists` / `skipped-preexisting-field`）、`done=ok` が記録され、`approvalRef` や詳細文字列がマスキング（`[REDACTED]`）され、個人情報・トークンが一切含まれないことを確認（V21 準拠）。
- [ ] **2 回目再実行（冪等性確認）**: 同一コマンドを再度 `-Execute` し、すべての `create_list` / `add_field` / `create_view` が `skipped-exists`（`set_index` は `skipped-preexisting-field`）になることを確認。
- [ ] **解体ルール遵守・既存データ保全（V24）**: 既存 5 リストの GUID・URL パス（`/Lists/V1`, `/Lists/List`, `/Lists/List1`, `/Lists/Opportunities`, `/Lists/AfterService`）および既存件数（30 / 30 / 30 / 8 / 10）が不変であり、重複リストが作成されていないことを確認。
- [ ] **追加列・制約・Lookup 確認（V1〜V10）**:
  - 追加された列の内部名・表示名・型・必須・索引・一意制約・Choice 既定値が `lists.json` と一致すること。
  - 新設 Lookup 列（Stage 1: `AfterService.RelatedWork`, `WorkHistory.Opportunity`、Stage 2: `Opportunities.CustomerId` / `WorkId` / `Property`、Stage 3: `ActivityLogs` / `SubcontractAssignments` の各 Lookup）が正しい参照先リスト・参照列を向き、合成データ 1 件のテスト選択・保存（およびテスト後の復元/片付け）が機能すること。
  - Stage 2 の手動設定後、`Opportunities.OpportunityId` の重複登録が拒否され（Unique）、空欄保存が拒否されること（Required）。
- [ ] **ビュー表示確認（V11〜V14）**: 作成されたビューがエラーなく開き、想定の列・並び順・フィルタで表示されること。
- [ ] **権限境界・バージョン管理維持（V15〜V20）**: サイト権限・外部共有無効設定が変更されておらず、新設リスト（Stage 3）でもアイテムバージョン履歴を有効化したこと。
- [ ] **結果記録**: 秘匿情報・実データを除外した変更ログ要約および検証結果を Issue #22 / #60（および該当する V1〜V24 は `tools/e2e_record` フォーマット）へ記録。

### 5.3 緊急停止基準（STOP CONDITIONS）

以下の事象が **1 件でも発生または疑われた場合、直ちに実行・操作を中断し、接続中であれば切断（`Disconnect-PnPOnline`）のうえ PO へ報告** する。ローカル回避や再試行の強制は厳禁。

| # | 停止条件 | 根拠・挙動 |
|---|---|---|
| 1 | **禁止サイト・URL 逸脱の検出**: `/sites/nojima-crm-mock`（旧デモ）、テナントルート、または承認済み `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` 以外の URL / リダイレクト先が検出された場合 | `provision.py` / `Invoke-Provision.ps1` のハード拒否および接続前・接続後 URL ガード。画面・ログ上で疑いがあれば即停止。 |
| 2 | **実顧客データ・個人情報の検出**: 画面・CSV・ログ上に実在する顧客名や社員個人情報らしき値が 1 文字でも表示・出力された場合 | `SANDBOX_VERIFICATION_PLAN.md` 緊急停止条件 #2。これ以上開かず画面保全して PO 報告。 |
| 3 | **プレフライト / スコープガード拒否の発生**: `PREFLIGHT_LOOKUP_TARGET_LIST_MISSING`, `PREFLIGHT_LOOKUP_TARGET_FIELD_MISSING`, `PREFLIGHT_LOOKUP_CHECK_FAILED`, `PLAN_LIST_ALLOWLIST_MISMATCH`, `PLAN_STEP_OUTSIDE_LIST_ALLOWLIST` 等が発生した場合 | ガード回避や無断の `--lists` 拡大をせず即停止し、原因（リスク 1 の表示名解決等）を調査・レビューする。 |
| 4 | **意図しない重複リスト作成・既存件数変動の兆候**: 既存 5 リストのいずれかが `skipped-exists` ではなく `created` になった、あるいはリスト件数・GUID が意図せず変化した場合 | 以降のステップ・ステージを即停止し、現状保全のうえ影響評価へ移行。 |
| 5 | **リスト削除の試行・未承認の権限昇格 / 管理者同意要求**: リスト本体の削除操作、または未承認の権限拡大・テナント管理者同意（Admin Consent）画面が表示された場合 | `SANDBOX_VERIFICATION_PLAN.md` 緊急停止条件 #3・#4（絶対禁止）。 |

### 5.4 ロールバック方針

`docs/impl/PROVISIONING_RUNBOOK.md`（Rollback）、`docs/verify/SANDBOX_VERIFICATION_PLAN.md` §7.3（Teardown Rule: NEVER DELETE LISTS）、および `docs/ops/ROLLBACK_PROCEDURE_1130.md` と整合する切り戻し方針を以下に定める。

1. **絶対原則（既存 5 リストは削除禁止）**:
   - `CustomersV1`（`/Lists/V1`）、`Properties`（`/Lists/List`）、`WorkHistory`（`/Lists/List1`）、`Opportunities`（`/Lists/Opportunities`）、`AfterService`（`/Lists/AfterService`）の **リスト本体は、異常発生時であっても絶対に削除・再作成しない**（GUID・URL 変更により関連ビュー・ダッシュボード・Power Query 定義が破壊されるため）。
   - 変更ログで `skipped-exists` と記録されたオブジェクトは本実行で作成されたものではないため、いかなる場合も削除してはならない。
2. **Stage 1 / Stage 2（既存リストへの列・ビュー追加）で問題が発生した場合**:
   - `ROLLBACK_PROCEDURE_1130.md` の Phase 1〜4 に準拠し、まず **現状保全（削除・修正しない）** → 影響評価 → Issue #60 へ PO 承認記録を残す。
   - 追加された列・ビューが UI 表示や既存ビューへ支障を与えた場合は、既定ビューを元のビューへ戻す／追加列をビュー・フォームから非表示化する等、**非破壊の軽い手段から段階的に切り戻す**。
   - 追加列・追加ビュー自体の手動削除が必要な場合は、変更ログで `created` となった対象のみを特定し、PO 個別承認のうえで手動 UI により除去する（SharePoint のバージョン履歴では列定義自体は巻き戻らないため、変更ログを唯一の正とする）。
3. **Stage 3（未作成 3 リストの新設）で問題が発生した場合**:
   - 変更ログで `create_list` が `created` と記録された **新規リストのみ** が切り戻し対象候補となる。
   - まず利用停止・非公開状態で原因調査を行い、撤去が必要と判断された場合のみ PO 個別承認のうえでサイト所有者が対象の新設リストを手動削除する（`sandbox` のみ）。既存 5 リストには一切触れない。
4. **アイテム値の誤編集・破損が発生した場合**:
   - バージョン履歴からの復元またはサイトごみ箱（V22）からの復元を PO 判断で検討し、事前取得した CSV バックアップと照合して整合性を確認する。

---

## 6. 未確認事項・PO 確認待ち一覧（着手前サマリー）

| # | 項目 | 確認時期 | 状態 |
|---|---|---|---|
| 1 | PR #207（`tanihidegit/scoped-provisioning`）の `main` マージ完了 | Stage 0 | 未マージ |
| 2 | PR #207 preflight の `dependencyOnlyLists` 解決における日本語表示名リスト（`/Lists/V1`, `/Lists/List`, `/Lists/List1`）対応方針 | Stage 0 | **要 PO / 開発確認** |
| 3 | 既存 5 リストの未確認非キー列・Choice 選択肢・既存ビュー名一覧の READ-ONLY 全件照合 | Stage 0 | 未確認 |
| 4 | PnP.PowerShell 7.x・Entra アプリ登録（`-ClientId`）・実行アカウント権限・テナントごみ箱保持日数/バージョン世代数の確認 | Stage 0 | 要 PO 確認 |
| 5 | `Opportunities` の `CustomerLookup` vs `CustomerId` 移行方針・既存 8 件データ補完・`OpportunityId` 手動制約設定の承認 | Stage 2 前 | **要 PO 判断** |
| 6 | `ActivityLogs` の sandbox 新設時期（11/30 MVP スコープ外からの導入タイミング） | Stage 3 前 | 要 PO 判断 |
