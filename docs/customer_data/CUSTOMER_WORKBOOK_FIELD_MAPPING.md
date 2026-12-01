# Customer workbook field mapping

## Scope and handling

This is a header-only comparison of the user-supplied `顧客データ.xlsx` with the current CRM schema. The workbook was opened read-only; this review inspected the worksheet name, dimensions, merged group-header cells, and header rows 2–3 only. No customer or project record rows were inspected, copied, or included here.

| Workbook worksheet | Header rows | Columns | Review basis |
| --- | --- | ---: | --- |
| `令和5年度` | 2 (group labels), 3 (column labels) | 78 | [`provisioning/schema/lists.json`](../../provisioning/schema/lists.json), [`docs/dq/EXCEL_TO_LISTS_MAPPING.md`](../dq/EXCEL_TO_LISTS_MAPPING.md), and [customer lifecycle design](CUSTOMER_LIFECYCLE_DESIGN.md) |

The existing mapping note describes another workbook (Excel v2 Power Query output), so its entries are comparison evidence, not proof that this workbook has the same columns or semantics. The lifecycle design records broad intended destinations but does not settle field-level transformations. Current target fields below mean the schema in [`provisioning/schema/lists.json`](../../provisioning/schema/lists.json) at this review's base revision. No header qualifies as a direct **Existing field** match on header evidence alone.

## Classification key

- **Existing field** — header meaning aligns with a current target field at the stated granularity.
- **Renamed/mappable** — likely target exists under another name; the indicated relationship still needs owner confirmation where noted.
- **Not represented** — no suitable current target field is defined.
- **Multi-value/normalization candidate** — repeated/category-style or composite information likely needs a normalized model or explicit transformation.
- **Owner decision needed** — source meaning, granularity, or business rule is not established; no import mapping is proposed.

## Header comparison

Column positions use Excel letters. Group labels are taken from merged row-2 headers when present; blank cells inside a merged range inherit that label for orientation only. Blank row-3 header cells are listed separately below and are not treated as fields.

| Position | Group label (row 2) | Header (row 3) | Classification / current-schema comparison |
| --- | --- | --- | --- |
| C | 営業 ※契約時 | 氏名 | **Renamed/mappable** → `CustomersV1.Title` is the likely name field. Confirm person/company naming convention. |
| D | 営業 ※契約時 | 郵便番号 | **Not represented** in `CustomersV1`; owner must decide whether and how to hold postal code. |
| E | 営業 ※契約時 | 住所 | **Owner decision needed**. `CustomersV1.Area` is only a text location field and the existing v2 mapping explicitly limits it to city-level; do not put a full address there without an approved privacy and granularity rule. |
| F–G | 営業 ※契約時 | 電話番号、携帯番号 | **Not represented**. No phone fields exist in `CustomersV1`; decide whether separate numbers are in scope and their access/retention rules. |
| H | 営業 ※契約時 | 備考 | **Owner decision needed**. `LastContactNote` is specifically a latest-contact note; do not equate it to a general customer/project memo without confirmation. |
| I | 営業 ※契約時 | 工事種別 | **Owner decision needed**. Possible relationship to `WorkHistory.WorkClass` or `WorkType`, but the header alone does not establish which. |
| J–K | 営業 ※契約時 | 玄関向、延面積(坪) | **Not represented** in current customer/work-history fields. A property model may be appropriate, but orientation and area units/meaning need confirmation. |
| M | 営業 ※契約時 | 契約金額 | **Owner decision needed**. `WorkHistory.Amount` is sales-recorded amount; contract amount must not be treated as equivalent without a business definition. |
| O | 設計 | 営業 | **Renamed/mappable** candidate for `CustomersV1.SalesRep` or `WorkHistory.AssignedTo`; decide record level and confirm the role. |
| P | 設計 | 設計 | **Owner decision needed**. Possible `WorkHistory.DesignerName` or `PlannerName`; header does not distinguish the role. |
| Q | 設計 | 現場 | **Owner decision needed**. Could indicate a site assignee (`WorkHistory.AssignedTo`) or another role; confirm meaning and record level. |
| R | 現場 ※発注会前 | 完成年月日 | **Owner decision needed**. `WorkHistory.CompletedOn` exists, but the header suggests month-level precision; confirm date semantics and whether precision can be preserved. |
| S–BD | 現場 ※発注会前 | 解体、地質調査、仮設トイレ、ゴミ、基礎、電気、プレカット、配管、浄化槽、大工、仮設足場、レッカー、屋根、板金、サッシ、ﾄｯﾌﾟﾗｲﾄ、ｼｬｯﾀｰ、窓枠、住設機器、FRP、断熱、換気、建材、既製品建具、外壁、コーキング、塗装、クロス、左官・タイル、造付建具、照明器具、畳、クリーニング、外構、造園、カーポート、太陽光、造成 | **Multi-value/normalization candidate**. These are separate trade/work-category columns, not one `WorkType` value. Confirm whether they represent scope, vendor assignment, ordering, or another fact and whether repeated rows or a related list is required. No per-column target mapping is proposed. |
| BE–BG | 設計（任意入力） | UA値、q値、AC換算値 | **Not represented** in current schema. These appear to be technical performance measures; confirm definitions, units, precision, and whether they belong to a property or work record before modeling. |
| BH | 設計（任意入力） | 保険 | **Owner decision needed**. The header does not identify the insurance fact, value set, or record level. |
| BI | 設計（任意入力） | 特記事項 | **Owner decision needed**. No direct mapping; distinguish design/work notes from customer contact notes before deciding on a target. |
| BJ | — | SR台数 | **Owner decision needed**. Meaning of “SR” and unit/record level are not established by the header. |
| BK | — | 工法 | **Owner decision needed**. Could be a construction method classification, but current `WorkType` meaning is not established as equivalent. |
| BM–BY | Repeating row-2 labels: キッチン/UB/トイレ/洗面台/ｴｺｷｭｰﾄ/エアコン/その他 | キッチン、仕様、ＵＢ、仕様、トイレ、仕様、洗面台、仕様、ｴｺｷｭｰﾄ、仕様、エアコン、仕様、その他 | **Multi-value/normalization candidate**. Six equipment categories each have an adjacent specification column; その他 has no adjacent 仕様 header. These are repeated attributes; `Properties.BuildingType` and `WorkHistory.WorkType` are not sufficiently specific target fields. Confirm the category/value model and which record owns each specification. |

### Unlabeled columns

Row 3 has no column label at A–B, L, N, BL, and BZ. These positions are excluded from mapping; their content and purpose were not inspected. The row-2 merged labels cover B:I, O:Q, R:BD, and BE:BI. BJ:BK and BM:BY have unmerged row-2 labels; group labels are contextual only and do not by themselves define field meaning.

## Owner decisions before any import design

1. Decide whether personal contact fields (postal code, full address, telephone, mobile) are in scope, and define target fields, access controls, and permitted address granularity.
2. Confirm the row/entity grain and meaning of the work headers, including 工事種別, role columns, 完成年月日, 契約金額, SR台数, 工法, 保険, and 特記事項.
3. Decide how subcontractor/trade categories and paired equipment/specification columns should be represented; do not flatten them into the existing single-valued `WorkType` field.
4. Define the names and units for UA値/q値/AC換算値 and whether those measures belong to a property or a specific work item.
5. Resolve the six unlabeled positions from an approved source definition before considering them further.

This document records a schema comparison only. It does not authorize schema, provisioning, tooling, data, permissions, or source-workbook changes, and it does not describe a production import configuration.