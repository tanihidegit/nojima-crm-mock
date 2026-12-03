# Power Apps / Power Automate / SharePoint 検証環境 READ-ONLY 棚卸し（2026-12-03）

- **状態**: 完全 READ-ONLY。2026-12-03 10:30–10:33 JST、Antigravity（Gemini）`chrome-devtools-isolated` で実機確認。作成・編集・保存・公開なし。顧客レコード本文は取得せず、個人情報を含めない。
- **証跡**: [元の実機棚卸し記録](C:/Users/tanih/.orca/bots/tani-bots/evidence/powerapps_crm_inventory_20261203.md)（Item #75）。
- **対象**: Power Platform `Default-6688ec74-1f29-4f33-b0d1-95b704a57218`、SharePoint `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`。

## Power Platform

- 環境ピッカーで確認できた環境は1件。既定環境 `野島建設株式会社　友道事務所 (default)`、種類 Default、データプラットフォーム Dataverse。
- CRM 用 Power Apps は0件（「マイ アプリ」0件。全アプリ7件中、カスタムキャンバスはテスト掲示板のみ、残り6件は Microsoft 標準アプリ）。
- CRM 専用ソリューションなし。確認されたソリューションは Content scheduler、Common Data Services Default Solution、Default Solution。
- Power Automate の「マイ フロー」「自分と共有」は各0件。CRM 用フローなし。

## SharePoint リスト棚卸し

REST API のリスト・フィールド・ビューのメタデータのみを確認。件数はアイテム件数であり、アイテム本文・顧客データは読んでいない。URL は上記サイト URL からの相対パス。

| 表示名 / 内部名 | URL | アイテム数 | 主キー・補助キー | Lookup（内部名 → リスト / LookupField） | ビュー数 |
|---|---|---:|---|---|---:|
| 顧客V1(検証用) / `CustomersV1` | `/Lists/V1` | 30 | `CustomerId` 必須・索引・一意 | なし | 4 |
| 物件 / `Properties` | `/Lists/List` | 30 | `PropertyId` 必須・索引・一意、`CustomerCode` 必須・索引 | `Customer` → 顧客V1 (`CustomerId`)、必須・索引 | 3 |
| 工事履歴 / `WorkHistory` | `/Lists/List1` | 30 | `WorkId` 必須・索引・一意、`CustomerCode` 必須・索引、`PropertyCode` 索引、`ContractCode` 索引 | `Customer` → 顧客V1 (`CustomerId`)、必須・索引；`Property` → 物件 (`PropertyId`)、任意・索引 | 4 |
| 商談 / `Opportunities` | `/Lists/Opportunities` | 8 | `OpportunityId` は必須=false・索引=false・一意=false | `CustomerLookup`（表示名「取引先名」）→ 顧客V1 (`Title`)、任意・非索引 | 2 |
| アフター管理 / `AfterService` | `/Lists/AfterService` | 10 | `AfterServiceId` 必須・索引・一意、`CustomerCode`/`PropertyCode` 必須・索引、`RelatedWorkCode` 任意・索引 | `Customer` → 顧客V1 (`CustomerId`)、任意・非索引；`Property` → 物件 (`PropertyId`)、任意・非索引 | 3 |

`ActivityLogs`、`Vendors`、`SubcontractAssignments` は実サイトに未作成。

## GitHub SSOT との差分

照合対象: `provisioning/schema/lists.json`、`docs/karte/KARTE_V2_DESIGN.md`、`docs/customer_data/CUSTOMER_RECORD_ARCHITECTURE.md`、`docs/impl/DATA_MODEL_DECISIONS.md`、`docs/flows/opportunity_to_work_power_automate_design.md`、`docs/flows/opportunity_to_work_transition.md`。

- `CustomersV1 → Properties → WorkHistory` の実機業務キーと Lookup は設計方針に整合。最小 Canvas スコープは既存3リストで構成可能。
- SSOT の `Opportunities` は `OpportunityId` 必須・索引・一意、顧客Lookup `CustomerId` → `CustomersV1.CustomerId`、`CustomerCode`、`Outcome`、`LostReason`、`WorkId`、`Property`/`PropertyCode` 等を定義する。実機では `CustomerLookup → Title` で、`OpportunityId` 制約も未設定。複数の連携列が不足または未整合。
- SSOT の `WorkHistory` は `Opportunity` Lookup / `OpportunityCode` を商談連携に使うが、実機に `Opportunity` Lookup はない。実機 `OpportunityCode` の有無は当該 Item #75 の棚卸しで確認対象として記録されていないため、ここでは未確認とする。
- `AfterService` は実機に `RelatedWork` Lookup がなく、SSOT の `RelatedWorkCode` と合わせた連携前の追従が必要。
- よって商談・アフター・Power Automate 連携の実機接続前に、PR #207 等によるスキーマ追従と PO 承認が必要。これは棚卸し記録であり、適用許可ではない。

## 作成前に残る確認

開発・配布先環境とソリューション方針、M365 標準ライセンス内の SharePoint 標準コネクタ利用と共有権限、500/2000件の委任挙動は未検証。実装前に PO 承認のもとで確認する。
