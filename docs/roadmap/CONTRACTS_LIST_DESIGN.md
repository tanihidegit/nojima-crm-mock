# Contracts List 設計

**状態**: 検証環境(nojima-crm-sandbox)の実装済みリスト `契約`(Lists/List4)を正本とし、`provisioning/schema/lists.json` の `Contracts` に反映済み  
**追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)、[#274](https://github.com/tanihidegit/nojima-crm-mock/issues/274)

> [!NOTE]
> 旧設計案(WorkId / ContractType / 旧 Status による Lookup 構成)は破棄した。本書は検証環境の実態に合わせている。実環境の列内部名は日本語エンコード形式で、lists.json の英語名と異なる(`provisioning/README.md` 参照)。

## 1. 目的と設計原則

契約を顧客・商談・物件に紐付く独立レコードとして管理する。冪等な作成のため `ClientRequestId` を持ち、採番の回復状態を `NumberingRecoveryStatus` で追跡する。

- `ContractId` / `ClientRequestId` は必須・一意(index 付き)。
- 金額は当該契約の税込金額(`TotalAmountIncTax`)。原価・粗利は対象外。
- テキストの業務ID(`CustomerId` / `OpportunityId` / `PropertyId`)と Lookup(`*Lookup`)を併せ持つ。

## 2. 列定義

List 名: `契約`(内部 `Contracts` / 実環境 URL `Lists/List4`)。

| lists.json 内部名 | 表示名 | 型 | 必須 | 備考 |
|---|---|---|:---:|---|
| `ContractId` | ContractId | Text | はい | 一意・index |
| `ClientRequestId` | ClientRequestId | Text | はい | 一意・index。冪等キー |
| `CustomerId` | 顧客ID | Text | いいえ | 業務ID |
| `OpportunityId` | 商談ID | Text | いいえ | 業務ID |
| `PropertyId` | 物件ID | Text | いいえ | 業務ID |
| `ContractDate` | 契約日 | DateTime | いいえ | |
| `ContractStatus` | 契約状態 | Choice | はい | 起案中(既定)／契約済／取消 |
| `TotalAmountIncTax` | 税込金額 | Currency | はい | |
| `CustomerLookup` | 顧客参照 | Lookup → 顧客V1 `CustomerId`(実環境は `Title`) | いいえ | index |
| `OpportunityLookup` | 商談参照 | Lookup → 商談 `OpportunityId`(実環境は `Title`) | いいえ | index |
| `PropertyLookup` | 物件参照 | Lookup → 物件 `PropertyId`(実環境は `Title`) | いいえ | index |
| `NumberingRecoveryStatus` | 採番回復状態 | Choice | いいえ | Pending(既定)／Completed／RecoveryRequired |

`Title` は標準列。ビュー「すべてのアイテム」の行数上限は 30。

## 3. WorkHistory の既存列との関係

WorkHistory の `ContractStatus`(未契約／仮契約／本契約／完了／解約)と `ContractSignedOn` は既存のまま変更しない。`Contracts.ContractStatus`(起案中／契約済／取消)とは値の意味が異なるため、機械的な値コピーはしない。集約規則と切替は未決で、決定までは併存する。

## 4. 未決事項

- 内部名のリネーム／再作成の要否(実環境は日本語エンコード名)。
- WorkHistory 側契約列との集約規則、確定売上の集約元。
- テキストID列と Lookup 列の整合(商談の顧客と契約の顧客の一致)の検証方法。
- 取消後の金額の扱い、`NumberingRecoveryStatus` の運用手順。
