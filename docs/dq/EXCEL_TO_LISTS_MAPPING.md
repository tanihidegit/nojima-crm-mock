# Excel v2 to Lists mapping

This table records column names only. It is based on the Power Query output
tables in `野島建設CRM_売上ダッシュボード_v2.xlsx` and the current v1
`provisioning/schema/lists.json`; it does not claim that a production import is
configured.

| Excel v2 table / column | Lists target / column | Status |
| --- | --- | --- |
| T_顧客 / 顧客ID | CustomersV1 / CustomerId | map |
| T_顧客 / 顧客名 | CustomersV1 / Title | map |
| T_顧客 / 顧客区分 | CustomersV1 / CustomerType | map |
| T_顧客 / 担当営業 | CustomersV1 / SalesRep | map |
| T_顧客 / 所在地 | CustomersV1 / Area | map (city-level only) |
| T_顧客 / 登録日 | CustomersV1 / RegisteredOn | map |
| T_工事 / 工事ID | WorkHistory / WorkId | map |
| T_工事 / 工事名 | WorkHistory / Title | map |
| T_工事 / 着工日 | WorkHistory / StartDate | map |
| T_工事 / 完成引渡日 | WorkHistory / CompletedOn | map |
| T_工事 / 工事状況 | WorkHistory / WorkStatus | map after Choice translation |
| T_工事 / 実績担当者 | WorkHistory / AssignedTo | map |
| T_工事 / 最終売上計上額 | WorkHistory / Amount | map after amount-definition confirmation |

## PO確認事項

- Excel v2 has no property ID / customer-to-property relation. Confirm the
  source and key for `Properties.PropertyId`, `Properties.Customer`, and
  `WorkHistory.Property` before import.
- Excel v2 工事 is contract-led (`契約ID`); the v1 schema needs
  `WorkHistory.Customer` and `CustomerCode`. Confirm the approved join path
  from contract to customer and whether it is one-to-one.
- Confirm the mapping from Excel v2 工事状況 values to the Lists `WorkStatus`
  Choice values, and whether `最終売上計上額` is the correct `Amount` measure.
- Confirm whether 顧客区分 maps exactly to `CustomerType`, and the source or
  default for `CustomerStatus`, `NameNormalized`, `DedupState`, and `Source`.
- 商談, 契約, ToDo, 会計年度, and 売上計上日 have no target columns in the
  current v1 schema; decide whether they remain Excel-only or require a schema
  revision.
