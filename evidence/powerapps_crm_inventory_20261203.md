# Power Apps / Power Automate / SharePoint sandbox READ-ONLY 棚卸し要約（Item #75・サニタイズ済み）

- **出典（原本）**: Orca Item #75 報告（`powerapps_crm_inventory_20261203.md`、2026-12-03 10:30–10:33 JST 実施）のサニタイズ済み要約（リポジトリ内参照用コピー）
- **実施方法**: 完全 READ-ONLY 確認（作成・編集・保存・公開なし、リスト項目本文・顧客実データ取得なし）
- **対象環境**:
  - Power Platform 既定環境（ID: `Default-6688ec74-1f29-4f33-b0d1-95b704a57218`、種類: `Default`、データプラットフォーム: `Dataverse`）
  - SharePoint sandbox: `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`
- **サニタイズ注記**: 原本に含まれる既存無関係テストアプリの個人所有者名は本書では省略した。原本自体にも顧客レコード・個人業務データは含まれていない。

---

## 1. Power Platform / Power Automate 棚卸し要約（2026-12-03 10:30–10:33 JST）

- **Power Platform 利用可能環境**: 1 件のみ（上記 Default 環境。確認アカウントのロール: `データへのアクセスが完全には許可されていない作成者`）
- **Power Apps アプリ一覧**:
  - マイ アプリ: 0 件
  - すべて タブ: 計 7 件（既存テスト用カスタムキャンバスアプリ 1 件［所有者名非記載］＋ Microsoft 標準モデル駆動型アプリ 6 件: `Planner`, `Power Platform Environment Settings`, `Solution Health Hub`, `Resource Scheduling`, `Power Pages Management`, `Dataverse Accelerator App`）
  - **結論**: 野島建設CRM用の Power Apps アプリは未存在（0 件）。
- **ソリューション（アンマネージド）**: `97f9fcf1-3fd4-4e53-8ab7-f5dcff6e6d18 - Content scheduler`、`Common Data Services Default Solution`、`Default Solution` のみ。CRM 専用ソリューションは未作成。
- **Power Automate クラウドフロー**: マイ フロー 0 件、自分と共有 0 件。CRM 連携フロー（成約→工事履歴自動作成等）は未作成。

---

## 2. SharePoint sandbox（`nojima-crm-sandbox`）5 リスト メタデータ棚卸し

REST API メタデータ GET（`/_api/web/lists`, `/fields`, `/views`）により既存 5 個の CRM 汎用 SharePointリストの定義を取得（リスト項目本文・実顧客データは未取得）。
`ActivityLogs`, `Vendors`, `SubcontractAssignments` の 3 リストは実サイト未作成。

| 表示名 | URLパス | GUID | 件数 | 主キー / 補助キー（制約） | 参照列（内部名 → 参照先リスト / LookupField） | ビュー数（既定） |
|---|---|---|---:|---|---|---|
| **顧客V1(検証用)** | `/Lists/V1` | `8cd9e8da-66bb-4d41-b9dd-a24b3779c35a` | 30 | `CustomerId` (Required, Indexed, **Unique**) | なし | 4（既定: すべてのアイテム） |
| **物件** | `/Lists/List` | `274d16a4-25c7-426c-9df6-236f291cb48e` | 30 | `PropertyId` (Required, Indexed, **Unique**)<br>`CustomerCode` (Required, Indexed) | `Customer` → 顧客V1 (`CustomerId`, Required, Indexed) | 3（既定: すべてのアイテム） |
| **工事履歴** | `/Lists/List1` | `37f87192-e9ee-43cc-9260-83211c84a63e` | 30 | `WorkId` (Required, Indexed, **Unique**)<br>`CustomerCode` (Required, Indexed)<br>`PropertyCode` (Indexed)<br>`ContractCode` (Indexed) | `Customer` → 顧客V1 (`CustomerId`, Required, Indexed)<br>`Property` → 物件 (`PropertyId`, Optional, Indexed) | 4（既定: すべてのアイテム） |
| **商談** | `/Lists/Opportunities` | `a4717e2c-6ae4-4927-abcb-416e927bc396` | 8 | `OpportunityId` (**Required=false, Indexed=false, Unique=false**) | `CustomerLookup`（表示名: 取引先名）→ 顧客V1 (**`Title`**, Optional, 非索引) | 2（既定: 営業フェーズ別ボード） |
| **アフター管理** | `/Lists/AfterService` | `6d279634-c169-4acd-9e54-212dd861bd5a` | 10 | `AfterServiceId` (Required, Indexed, **Unique**)<br>`CustomerCode` (Required, Indexed)<br>`PropertyCode` (Required, Indexed)<br>`RelatedWorkCode` (Optional, Indexed) | `Customer` → 顧客V1 (`CustomerId`, Optional, 非索引)<br>`Property` → 物件 (`PropertyId`, Optional, 非索引) | 3（既定: アフター対応ボード） |

---

## 3. 原本で記録された主要ギャップ（観測済み）

1. **`顧客V1(検証用)` → `物件` → `工事履歴` の主要キー・基本参照列**:
   - 3 リストとも主キー（`CustomerId`, `PropertyId`, `WorkId`）が Required / Indexed / Unique、補助キー（`CustomerCode`, `PropertyCode`）が Indexed、`Customer` / `Property` 参照列もそれぞれ `CustomerId` / `PropertyId` を参照している。
2. **`商談`（`Opportunities`）の乖離**:
   - 顧客参照列の内部名が `CustomerLookup`（参照先 `Title`、Optional・非索引）であり、設計正本（`CustomerId` 参照列＋`CustomerCode` Text＋`Outcome` / `LostReason` / `WorkId` / `Property` / `PropertyCode`）と乖離している。
   - `OpportunityId` に Required / Indexed / Unique 制約が未付与。
3. **`工事履歴`（`WorkHistory`）・`アフター管理`（`AfterService`）の連携列未追加**:
   - `工事履歴` の `Opportunity` 参照列および `OpportunityCode` が未追加。
   - `アフター管理` の `RelatedWork` 参照列が未追加。
4. **未作成 3 リスト**:
   - `ActivityLogs`, `Vendors`, `SubcontractAssignments` は実サイト未作成。

---

## 4. 本要約に記録されていない事項（未確認境界）

- 上記 5 リストの**全列フルダンプ**（上記表に明示されていない列の有無、型、必須、Choice 候補値、既定値、User 列の有無、各リストの現在の総索引数、および各ビューの CAML クエリ・表示列定義）は Item #75 要約表には列挙されていない。
- それらの未記載列・属性については、本要約から推測・断定せず、`docs/contract/SCHEMA_DIFF_RUNBOOK.md` に基づく読取専用フルスナップショット（`tools/schema_diff/schema_diff.py` 入力形式）で別途確認する。
