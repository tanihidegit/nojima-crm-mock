# Power Apps / SharePoint sandbox inventory evidence — 2026-12-03

**Source:** completed read-only Item #75 inventory, reported 2026-12-03 (source report referenced as `evidence/powerapps_crm_inventory_20261203.md`).  
**Design companion:** Item #77 minimum screen/data-source/navigation design.  
**Use:** evidence for the docs-only Canvas CRM v0.1 blueprint. No real customer data is reproduced.

## Read-only inventory observations

The inventory report says the CRM Canvas app was absent and CRM flows were absent at the time of inspection. These are time-bound observations from Item #75, not claims about later live state.

| Observed list | URL segment | Items | Observed keys and relationships |
|---|---|---:|---|
| 顧客V1(検証用) | `/Lists/V1` | 30 | `CustomerId` required, indexed, unique. |
| 物件 | `/Lists/List` | 30 | `PropertyId` required, indexed, unique; `CustomerCode` required and indexed; required, indexed `Customer` lookup to 顧客V1(検証用).`CustomerId`. |
| 工事履歴 | `/Lists/List1` | 30 | `WorkId` required, indexed, unique; `CustomerCode`, `PropertyCode`, and `ContractCode` indexed; required, indexed `Customer` lookup to 顧客V1.`CustomerId`; optional, indexed `Property` lookup to 物件.`PropertyId`. |
| 商談 | `/Lists/Opportunities` | 8 | `OpportunityId` not required, not indexed, not unique; `CustomerLookup` to 顧客V1.`Title`, not indexed. Canonical design fields `CustomerId`, `CustomerCode`, `Outcome`, `WorkId`, and `Property` were absent. |
| アフター管理 | `/Lists/AfterService` | 10 | `AfterServiceId` required, indexed, unique; `CustomerCode`, `PropertyCode`, and `RelatedWorkCode` indexed; optional, non-indexed `Customer` lookup to 顧客V1.`CustomerId`; optional, non-indexed `Property` lookup to 物件.`PropertyId`; no `RelatedWork` lookup observed. |

The list display names and URL segments above are the observed inventory labels. They are not proof that they are the same objects as repository logical data sources `CustomersV1`, `Properties`, and `WorkHistory`; verify bindings and internal names before implementation.

## Item #77 minimum design findings

- Screen/navigation: customer search/select → customer detail → related Properties → WorkHistory timeline, with a clear-selection action.
- Data-source order: CustomersV1 → Properties → WorkHistory.
- Use selected `CustomerId` as the identity anchor and `CustomerCode` for related filtering.
- Keep native Customer/Property lookups and corresponding `CustomerCode`/`PropertyCode` text fields aligned; display business IDs as lookup labels when supported by the actual source schema.
- Contract-to-WorkHistory creation stays with existing Flow-Core; Canvas should not duplicate it. Preserve Property/`PropertyCode` consistency, target status, and `WorkId`.

## Confirmed facts and unverified items

**Confirmed as reported by the completed read-only findings:** the app and CRM flows were absent during Item #75; five lists and the properties above were observed; the minimum screen sequence, three-source scope, selection anchor, related filtering key, alignment requirement, and Flow-Core boundary were specified in Item #77.

**Unverified:** actual Canvas lookup-object shape; delegation behavior of proposed Power Fx against the actual connector and columns; permissions; licensing; app sharing/distribution; and current live app/list/workflow behavior. No conclusion about these is drawn from the inventory. The inventory is a dated snapshot and must not be treated as a current-state check.

## Collection boundary

This evidence summary transcribes the completed read-only findings and contains no customer names or record-level customer data. This documentation task did not connect to Power Apps or SharePoint and made no app, list, flow, or permission changes.
