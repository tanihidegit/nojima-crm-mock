# provisioning

- `schema/lists.json` は新規環境向けのプロビジョニング正本。内部名は ASCII 英語名で定義する。
  トップレベルキーはテストで固定されているため、JSON 内コメントは置かず本書に注記する。
- **内部名の乖離(契約リスト)**: 検証環境(nojima-crm-sandbox)の `契約` (Lists/List4) は手動作成で、日本語の列名から
  SharePoint が生成したエンコード内部名を持つ(例: 顧客ID=`_x9867__x5ba2_ID`、契約状態=`_x5951__x7d04__x72b6__x614b_`、
  税込金額=`_x7a0e__x8fbc__x91d1__x984d_`、顧客参照=`_x9867__x5ba2__x53c2__x7167_`)。
  `lists.json` の英語名(`CustomerId`, `ContractStatus`, `TotalAmountIncTax`, `CustomerLookup` 等)とは一致しない。
- 既存環境は手動作成済みのため **再プロビジョニング不要**。`lists.json` は新規環境にのみ適用する。
  既存環境に対し lists.json をそのまま適用・突合すると契約リストは別列として扱われるので注意。
- 商談の `CustomerLookup`/`ContractDate` など、実環境にあって lists.json 未反映の列は別PRで扱う。
- **Lookup 先の相違**: 実環境の契約リストの Lookup 列は参照先 `Title` だが、lists.json は lookup integrity の規約
  (参照先は unique な業務キー)に合わせ `CustomerId` / `OpportunityId` / `PropertyId` を参照する。
- **顧客V1/業者マスタの追加列(実環境同期, 2026-12-26 確認)**: 顧客V1 に `Furigana`(Text)、業者マスタ に `InvoiceNumber`・`PostalCode`・`Address`(いずれも Text) を追加。実環境の最大長は Furigana/InvoiceNumber/Address=255、業者マスタ PostalCode=10 だが、既存列の制約キー規約(maxLength は新規リスト限定)に合わせ `lists.json` には maxLength を記載しない。
  実環境の業者マスタ「インボイス番号」の内部名は日本語エンコード名 `_x30a4__x30f3__x30dc__x30a4__x30` (SharePoint の32文字切詰め) で、`lists.json` の `InvoiceNumber` とは一致しない。新規環境のみ ASCII 名で作成される。
  顧客V1 の実環境「紹介元顧客名」(`ReferredByCustomerName`) は `ReferredByCustomerId` (実環境は Lookup 型) に付随して SharePoint が自動生成する読取専用の射影列 (参照先 Title) のため、独立列としては `lists.json` に追加しない。
  なお実環境の `ReferredByCustomerId` は Lookup 型、`lists.json` は Text 型で型が乖離しており、本変更では触れない(別途対応)。
  業者マスタの `Status`(実環境の表示名「ANDPAD ID」・選択肢 有/無)、`VendorNameNormalized`(表示名「担当者又は代表」) も `lists.json` と乖離しているが本変更の対象外。
- **社内担当者マスタ（InternalStaffMaster）のスキーマ正本同期と「コンシェルジュ担当」追加 (2026-12-28)**: 2026-12-26 に検証環境(nojima-crm-sandbox)へ先行新設した `社内担当者マスタ` (`InternalStaffMaster`: 担当者名 `Title`[ビルトイン] / 役割 `Roles` [MultiChoice, 必須: 物件所有者・営業担当・プランナー担当・デザイナー担当・ディレクター担当・コンシェルジュ担当] / 有効 `IsActive`[Boolean] / 表示順 `SortOrder`[Number] / 備考 `Notes`[Note]) を `lists.json`・`crm_contract.json`・`provision`・`schema_diff` 正本へ同期し、役割選択肢に `コンシェルジュ担当` を追加した。なお、実環境の `Title` 表示名「担当者名」・`IsActive` 既定値 `1`・既定ビューの `SortOrder→ID` 昇順は `lists.json` 規約（ビルトイン `Title` 除外・Boolean `default` 不可・ビュー非索引列ソート不可）に合わせて省略しており、実環境構成スクリプト `tools/sandbox_setup/apply_internal_staff_master.js` 側で補完する。`商談` (`Opportunities`) の `SalesOwnerLookup`（表示名「商談所有者」、Indexed）および Power Apps `Screen1` 表示追随は引き続き別 PR で扱う（詳細は `docs/home/SANDBOX_INTERNAL_STAFF_MASTER_UPDATE.md`）。
- **Salesforce 取込追跡性の HIGH スキーマ拡張(2026-12-28, 追加のみ・実環境未適用)**:
  - `CustomersV1` に `SalesforceId` (`Salesforce ID`, Text, `required=false`, `indexed=true`, `unique=false`) と `Email` (`メールアドレス`, Text, `required=false`, `indexed=false`, `unique=false`) を末尾追加。既存 `CustomerId` は不変。
  - `SalesforceId` を `indexed=true, unique=false` とする方針: Salesforce の 15 桁 ID は大文字/小文字を区別するが、SharePoint の `EnforceUniqueValues` および OData `eq` は大文字/小文字を区別しないため、`unique=true` はケース違いの別レコードを誤衝突させる。さらに非 SF 顧客は空欄であり、重複候補は保留とするため、SharePoint 側は閾値安全のための索引のみ張り、15 桁形式 (`^[0-9A-Za-z]{15}$`) と大文字/小文字厳密一致の一意性は契約/アプリ層 (`tools/contract/contract.py`) で担保する。`CustomersV1` の既存列規約に合わせ `lists.json` 上の `maxLength` は記載しない。
  - `CustomerImportLedger` は既存 11 列（既存 44 行および必須 Lookup `TargetCustomerId`）を無変更のまま維持し、`SourceSystem` / `SourceDigest` / `TotalCount` / `CreatedCount` / `UpdatedCount` / `SkippedCount` / `DuplicateHeldCount` / `ErrorCount` / `RunResult` / `RunExecutedAt` / `ErrorSummary` の任意 11 列を末尾追加（索引計 7 列 <= 20）。本 PR は定義・契約・手順・テストのみであり、実環境への列適用やバックフィル実行は別承認・別作業で行う。
- **ドッグラン顧客区分・ペット情報リスト統合(2026-12-28, HIGH・追加のみ)**:
  - `CustomersV1` に `BusinessDivision` (`事業区分`, Choice: `建設` / `ドッグラン` / `建設・ドッグラン`, `default="建設"`, `indexed=true`, `required=false`) を末尾追加し、`顧客検索` ビュー表示列への追加と `事業区分別` ビューを新設。Salesforce 外部 ID は PR #347 で追加済みの既存 `CustomersV1.SalesforceId` に統一し重複列は設けない。
  - 新リスト `ペット情報` (`PetInfo`) を 13 列・2 ビューで追加。`PetId` は `autoNumber` (`prefix="PET-"`, `width=4`, `mode="tenant-adapter-retry-required"`, `retryLimit=3`)、`Customer` は `CustomersV1.CustomerId` への必須・索引 Lookup（`CustomerCode` と対で保持）、`RabiesVaccinationDate` は `ワクチン接種管理` ビューの先頭ソート列のため `indexed=true`、Salesforce 外部 ID 列は `CustomersV1` と統一した `SalesforceId` (`indexed=true`, `unique=false`, 15桁厳密形式) とする。
