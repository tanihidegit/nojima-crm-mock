# Salesforce 列 → 新 schema 対応表（案・文書のみ）

> [!CAUTION]
> **案のみ（docs）。** Salesforce の実項目・カスタム項目・選択リスト値は本環境から参照できていない。以下の Salesforce 側項目は**標準オブジェクトの一般的な項目名**に基づく仮置きで、PO／管理者の実項目提供後に突合する。実データの取得・投入は行わない（実行は都度 PO・管理者承認必須。[SF_EXPORT_PLAN](SF_EXPORT_PLAN.md)）。

- **追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)／[Issue #60](https://github.com/tanihidegit/nojima-crm-mock/issues/60)
- **新 schema の根拠**: PR #89（`WorkHistory.SalesRecordedOn`・全3 List の `RunId`、merged）、PR #101（WorkHistory 8 列＋CustomersV1 `LastContactNote`、merged・**実機未適用**。列表は [LEGACY_TO_V1_MAPPING 追加列](../mapping/LEGACY_TO_V1_MAPPING.md)）。両PRの定義と矛盾しない（列名・型・選択肢は変更せず、本書は対応のみを示す）。
- **フラグ凡例**
  - ✅ 直接対応: 意味・型が対応し、変換は機械的
  - 🔁 変換あり: 値の読替え・型変換が必要（読替え表は PO 承認）
  - ⚠️ **手動突合 必須**: 意味の不整合・値体系の不一致・情報欠落の恐れがあり、人が確認して確定する
  - ➖ 対応先なし: 新3 Lists に格納先が無い（保留・原本保管）

## 1. Account → CustomersV1／Properties

| Salesforce（案） | 新 List.列 | 新型 | フラグ | 変換・備考 |
|---|---|---|:---:|---|
| Account.Name | CustomersV1.`Title` | Text（既定列） | ✅ | 顧客名。`NameNormalized` は変換で生成（全角→半角・空白除去・法人格除去） |
| Account.Id／AccountNumber（旧ID） | CustomersV1.`CustomerId` | Text | ⚠️ **手動突合 必須** | `C\d{3,}` 形式への採番規則と旧 ID の保持先が未確定。既存 CustomersV1 との同一顧客判定（名寄せ）と同時に確定 |
| Account.BillingCity | CustomersV1.`Area` | Text | ✅ | 市区町村。都道府県・番地が混在している場合は ⚠️ |
| Account.BillingCity | Properties.`City` | Text | 🔁 | 代表物件を顧客ごとに自動生成する方針（LEGACY_TO_V1_MAPPING §3.2）。物件単位の住所が SF にある場合は要確認 |
| Account の個人／法人区分（RecordType／Type／カスタム） | CustomersV1.`CustomerType` | Choice（個人／法人） | ⚠️ **手動突合 必須** | 区別の持ち方が未確認。判別不能は空欄で保留 |
| Account.Owner（所有者） | CustomersV1.`SalesRep` | Text | 🔁 | 氏名テキストに解決。退職者・共有キューは ⚠️ |
| Account.CreatedDate | CustomersV1.`RegisteredOn` | DateTime | 🔁 | 日付（`YYYY-MM-DD`）へ。SF 作成日が顧客の実登録日と一致しない可能性あり（要確認） |
| （導出） | CustomersV1.`CustomerStatus` | Choice | ⚠️ **手動突合 必須** | 新設補完（完了工事→OB／商談中→商談中／他→見込み）。SF 側の状態があっても読替え表を PO が承認するまで自動設定しない |
| 最新活動の件名・内容（Task／Event） | CustomersV1.`LastContactNote`（PR #101） | Note | 🔁 | 最新1件の要約のみ。全履歴は ➖（原本保管）。個人情報を含み得るため取込範囲は PO 判断 |
| 最新活動日（Task.ActivityDate／Event） | CustomersV1.`LastContactOn` | DateTime | 🔁 | 最新の活動日。日付形式へ |
| （移行バッチ識別） | 全 List.`RunId`（PR #89） | Text | ✅ | 投入時に付与（SF 側の項目ではない） |
| 電話・メール・Contact 各項目 | （なし） | — | ➖ | 新3 Lists に列なし。対象とするかは PO 判断（SF_EXPORT_PLAN §8） |

## 2. Opportunity → WorkHistory（商談）

商談専用 List は未作成のため、PR #101 は WorkHistory 上の列で商談の状態を保持する。**1 件の Opportunity が 1 件の WorkHistory 行に対応するとは限らない**（工事化前の商談の受け皿は未確定）。

| Salesforce（案） | 新 List.列 | 新型 | フラグ | 変換・備考 |
|---|---|---|:---:|---|
| Opportunity.StageName | WorkHistory.`OpportunityPhase` | Choice（見込み／提案中／商談中／成約／失注） | ⚠️ **手動突合 必須** | SF のフェーズ値（実値未確認）→ 新5値の読替え表が必要。一対一にならない値は空欄で保留し、PO が表を承認（新選択肢が要る場合は追加のみ） |
| Opportunity.CloseDate | WorkHistory.`OpportunityExpectedCloseOn` | DateTime | 🔁 | 日付へ。成約・失注済みの商談では「実際の完了日」を意味するため、見込日として扱ってよいか確認 |
| Opportunity.Name | WorkHistory.`Title` | Text（既定列） | ⚠️ **手動突合 必須** | 工事名と商談名は別概念。工事化済みの商談との結合ルールが必要 |
| Opportunity.AccountId | WorkHistory.`Customer`／`CustomerCode` | Lookup／Text | 🔁 | Account→CustomersV1 の突合結果（§1）に依存。未解決は孤児参照になるため投入不可 |
| Opportunity.Amount | （なし） | — | ➖ | 見込金額の列は未定義（SCHEMA_ADDITIONS_PLAN §1.1）。`WorkHistory.Amount` は売上計上額で**意味が異なるため流用しない** |
| Opportunity.OwnerId | CustomersV1.`SalesRep`／WorkHistory.`AssignedTo` | Text | ⚠️ **手動突合 必須** | 商談担当と工事の実績担当は別役割の可能性。置き場を PO が決める |
| Opportunity.Id（旧ID） | （なし） | — | ➖ | 旧 ID の保持列は未定義。退避原本に保管 |

## 3. Contract → WorkHistory（契約）

| Salesforce（案） | 新 List.列 | 新型 | フラグ | 変換・備考 |
|---|---|---|:---:|---|
| Contract.Status | WorkHistory.`ContractStatus` | Choice（未契約／仮契約／本契約／完了／解約） | ⚠️ **手動突合 必須** | SF 標準の Status 値は新5値と体系が異なる可能性が高い。読替え表を PO が承認するまで自動設定しない |
| Contract.ContractEndDate（契約終了日） | WorkHistory.`ContractSignedOn` | DateTime | ⚠️ **手動突合 必須（意味不一致）** | **「終了日」と「契約日（締結日）」は意味が異なる**。契約日に相当する SF 項目（顧客署名日・開始日・カスタム項目等）が別にある場合は**そちらを対応させる**のが妥当。終了日を `ContractSignedOn` へ入れる場合は PO が意味を承認し、終了日の格納先（現状列なし）を決める |
| Contract.ContractNumber | WorkHistory.`ContractCode` | Text | ✅ | 契約コードとして保持（既存列）。既存の契約コード形式との整合は要確認 |
| Contract.AccountId | WorkHistory.`Customer`／`CustomerCode` | Lookup／Text | 🔁 | §1 の突合結果に依存 |
| 契約額・原価に相当する項目 | （なし） | — | ➖ | 契約額・原価・粗利率の列は未定義（SCHEMA_ADDITIONS_PLAN §1.2）。原価データの所在が未確認 |

## 4. 設計担当・アフター・売上計上（SF 側の所在が未確認のもの）

| Salesforce（案） | 新 List.列 | 新型 | フラグ | 備考 |
|---|---|---|:---:|---|
| （カスタム項目・要確認）プランナー | WorkHistory.`PlannerName` | Text | ⚠️ **手動突合 必須** | SF に該当項目があるか未確認。氏名の表記ゆれ・退職者の扱いを確認 |
| （カスタム項目・要確認）デザイナー | WorkHistory.`DesignerName` | Text | ⚠️ **手動突合 必須** | 同上 |
| （Case／カスタム・要確認）アフター対応状況 | WorkHistory.`AfterServiceStatus` | Choice（対応不要／対応中／完了／再訪予定） | ⚠️ **手動突合 必須** | SF の値体系との読替え表が必要 |
| （Case／カスタム・要確認）アフター完了日 | WorkHistory.`AfterCompletedOn` | DateTime | ⚠️ **手動突合 必須** | 1 工事に複数アフターがある場合の採用ルールが必要 |
| （受注日／計上日に相当する項目・要確認） | WorkHistory.`SalesRecordedOn`（PR #89） | DateTime | ⚠️ **手動突合 必須** | `CompletedOn`（完成引渡日）とは**別項目**（PO決定 #6）。SF のどの日付が該当するか確認 |

## 5. 逆引き（新 schema 側から）

| 新 List.列（導入元） | 対応する SF 項目（案） | フラグ |
|---|---|:---:|
| WorkHistory.`OpportunityPhase`（#101） | Opportunity.StageName | ⚠️ |
| WorkHistory.`OpportunityExpectedCloseOn`（#101） | Opportunity.CloseDate | 🔁 |
| WorkHistory.`ContractStatus`（#101） | Contract.Status | ⚠️ |
| WorkHistory.`ContractSignedOn`（#101） | Contract.ContractEndDate（意味不一致・要確認） | ⚠️ |
| WorkHistory.`PlannerName`（#101） | 未確認（カスタム） | ⚠️ |
| WorkHistory.`DesignerName`（#101） | 未確認（カスタム） | ⚠️ |
| WorkHistory.`AfterServiceStatus`（#101） | 未確認（Case／カスタム） | ⚠️ |
| WorkHistory.`AfterCompletedOn`（#101） | 未確認（Case／カスタム） | ⚠️ |
| CustomersV1.`LastContactNote`（#101） | Task／Event の最新活動 | 🔁 |
| WorkHistory.`SalesRecordedOn`（#89） | 未確認（受注日／計上日） | ⚠️ |
| 全 List.`RunId`（#89） | なし（移行時に付与） | ✅ |

## 6. 運用ルール

- ⚠️ の列は、**読替え表（SF 値→新選択肢）を PO が承認するまで自動投入しない**。読み替えられない行は空欄にして「手動突合 必須」リストへ回す（新列はすべて任意のため空欄は許容）。
- 新選択肢が必要な場合は**追加のみ**（既存値の変更・削除はしない。`lists.json` の変更は別 PR・HIGH・独立レビュー）。
- 突合結果の報告は件数と分類のみ。顧客名・住所などの実データは報告・リポジトリに載せない。
- 実機適用（#101 の列）は #11 承認後。それ以前に実データを投入しない。
