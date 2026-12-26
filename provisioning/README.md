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
- **社内担当者マスタ新設と商談所有者の Lookup 切替(検証環境先行, 2026-12-26)**: 検証環境(nojima-crm-sandbox)に `社内担当者マスタ` (`InternalStaffMaster`: 担当者名 `Title` / 役割 `Roles` [MultiChoice: 物件所有者・営業担当・プランナー担当・デザイナー担当・ディレクター担当] / 有効 `IsActive` / 表示順 `SortOrder` / 備考 `Notes`) を新設し、`商談` (`Opportunities`) の既存 Text 列 `SalesOwner` を非破壊で `商談所有者(旧テキスト)`（フォーム非表示）として残した上で、同マスタ参照の Lookup 列 `SalesOwnerLookup`（表示名「商談所有者」、Indexed）を追加・切替した。Power Apps 検証v01（v77）の `Screen2` も `SalesOwnerLookup` プルダウン（`有効 = true` 絞り込み）へ切替・公開済み。`lists.json` / 契約 / `Screen1` 表示追随は別 PR で扱う（詳細は `docs/home/SANDBOX_INTERNAL_STAFF_MASTER_UPDATE.md`）。
