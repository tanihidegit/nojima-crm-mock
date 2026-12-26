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
