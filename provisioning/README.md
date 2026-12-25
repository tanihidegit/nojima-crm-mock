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
