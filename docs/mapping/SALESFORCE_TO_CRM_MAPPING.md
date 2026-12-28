# Salesforce → CRM 列マッピング（CSV受領前設計）

- 文書ID: `DOC-MAPPING-SALESFORCE-CRM-001`
- 対象: Issue #95
- 前提: 実CSV未受領。Salesforce標準Accounts・Opportunities・Contactsの一般的な列を候補とし、実列名・カスタム項目・値集合はオーナー承認まで確定しない。
- 正本: 内部名、型、Choice値は [`provisioning/schema/lists.json`](../../provisioning/schema/lists.json) を正とする。ID表示規則は [`business_id_naming.md`](../conventions/business_id_naming.md) を正とする。
- 関連: 旧5 Listsからの対応は [`LEGACY_TO_V1_MAPPING.md`](LEGACY_TO_V1_MAPPING.md) を変更せず、本書でSalesforce系の対応を分離する。

## 共通ルール

- Salesforce `Id` はCRMの業務ID（`CustomerId`）ではない。`CustomersV1` には外部 ID 専用列 `SalesforceId`（15桁 Text・任意・索引付き・非 unique）と `Email`（Text・任意・非索引）が 2026-12-28 の HIGH スキーマ拡張で追加済みである。`CustomerId` には転記せず、対応履歴は `CustomerImportLedger`（PII 非含有）およびアクセス制限された移行台帳で保持する。
- `Title` はSharePoint標準列であり `lists.json` のfields配列にはない。`CustomerName`、`AccountId` というCRM InternalNameは使わない（Salesforce 15桁ID の格納先は `CustomersV1.SalesforceId`）。
- `確認後` は、実CSVのヘッダー・値集合・業務意味をオーナーが承認してから変換することを表す。未確認値は空欄での推測登録ではなく隔離する。
- `Lookup` は参照先を解決してから設定し、併設する文字列コード列がある場合は同じ業務IDを設定する。
- `User` 型はM365の実在ユーザー解決が必要である。解決不能な表示名を推測で設定しない。

## 1. CustomersV1

次表は `CustomersV1` の `lists.json` 定義24列をすべて記載する。先頭の標準 `Title` は定義24列に含まれないが、Account名の格納先として併記する。

| CRM InternalName | Salesforce候補 | 変換規則／オーナー確認事項 |
|---|---|---|
| `Title`（SharePoint標準） | `Account.Name` | 顧客名（社名／個人名）。`CustomerName` ではない。 |
| `CustomerId` | なし | システム管理の文字列（Text）フィールド（例: `C1031`）。Excel一致は既存 `C1031`〜`C1074` を保持し、承認済み新規のみ `C1075` から連番。**絶対に変更しない**。Salesforce `Id` は `SalesforceId` 列および台帳へ。 |
| `CustomerType` | `Account.Type` | `個人` / `法人` のいずれかへ値変換。値集合と変換表を確認後。 |
| `CustomerStatus` | Opportunityの最新状態、またはAccountカスタム項目 | `OB` / `商談中` / `見込み` / `小口のみ`。導出ルールと優先順位は確認後。 |
| `SalesRep` | `Account.Owner.Name` または `Opportunity.Owner.Name` | 担当主体と表記揺れを確認後にテキストで格納。 |
| `Area` | `Account.BillingCity` 等 | 市区町村等の運用粒度を確認後。住所からの推測はしない。 |
| `RegisteredOn` | `Account.CreatedDate` | 日付部へ変換する候補。CRM登録日とSalesforce作成日が同義か確認後。 |
| `LastContactOn` | `Account.LastActivityDate`、活動CSV | 最終接点の定義・タイムゾーン・活動対象を確認後。 |
| `NameNormalized` | `Account.Name` | 検索・名寄せ用に正規化して生成する。原名は `Title` を正とする。 |
| `DedupState` | 名寄せ判定結果 | 一意一致は `通常`、人手判定待ちは `重複候補`、統合承認済みだけ `統合済`。 |
| `MergedIntoId` | 名寄せ判定結果 | 統合承認済みの場合だけ正となる既存 `CustomerId`。それ以外は空欄。 |
| `RunId` | 移行実行ID | CSV行の値ではなく、承認済み実行単位で生成する。 |
| `LastContactNote` | Account/Activity/Taskのメモ候補 | 活動・Taskの退避範囲と個人情報の扱いを確認後。 |
| `ImportVersion` | 移行台帳 | 冪等性管理値。既存運用との整合を確認後に設定する。 |
| `PostalCode` | `Account.BillingPostalCode` | 郵便番号を正規化する。 |
| `Address` | `BillingStreet` + `BillingCity` + `BillingState` + `BillingCountry` | 固定順で連結。請求先住所を顧客住所としてよいか確認する。 |
| `Phone` | `Account.Phone`、補助候補 `Contact.Phone` | Account優先の可否、複数Contactの扱いを確認後。 |
| `MobilePhone` | `Contact.MobilePhone` | 代表Contactの選定規則を確認後。Account標準には通常存在しない。 |
| `CustomerNotes` | `Account.Description` | 文字数、機微情報、既存メモとの上書き方針を確認後。 |
| `ContractedFlag` | 契約済を表すカスタム項目、または承認済み商談状態 | `契約済` / `未契約`。標準列に確定対応はない。 |
| `ReferredByCustomerId` | 紹介元を示す承認済みカスタム項目 | CRM顧客IDへ解決できる場合のみ設定する。 |
| `CustomerAlert` | なし | 顧客注意区分。`故人` / `クレーマー` / `要注意`。空欄＝通常顧客。Salesforceからは移行せず、オーナー判断で人手設定する。 |
| `Furigana` | なし(実環境で手動追加された列) | 顧客名のふりがな。Salesforceからは移行せず、必要に応じ人手で設定する。 |
| `SalesforceId` | `Account.Id`（15桁） | Salesforce 15桁外部ID（`^[0-9A-Za-z]{15}$`、大文字/小文字区別）。任意・索引付き・非 unique。大文字/小文字厳密一致の重複防止は契約/アプリ層で担保する。 |
| `Email` | `Contact.Email` または承認済み顧客メール列 | 顧客メールアドレス（任意・非索引）。複数 Contact がある場合の代表選定はオーナー確認後。ログ・台帳へ出力しない。 |

## 2. Opportunities

| CRM InternalName | Salesforce候補 | 変換規則／オーナー確認事項 |
|---|---|---|
| `Title`（SharePoint標準） | `Opportunity.Name` | 原則そのまま。既存タイトル規則へ正規化するか確認後。 |
| `OpportunityId` | なし | CRM業務IDを承認済みの採番規則で付与。Salesforce `Opportunity.Id` は台帳で対応付ける。 |
| `CustomerId` | `Opportunity.AccountId` | Opportunity側のLookupフィールド。参照先 `CustomersV1.CustomerId` はシステム管理のTextフィールド（例: `C1031`）であり、Accountを先に名寄せ・解決する。 |
| `CustomerCode` | 解決済み `CustomerId` | Textフィールド。Lookup先と同じCRM `CustomerId` を設定する。 |
| `Phase` | `Opportunity.StageName` | 下表の承認済み変換表のみ使用。未対応値は隔離。 |
| `Outcome` | `StageName` / 承認済み解約カスタム項目 | オープン=`進行中`、受注=`成約`、失注=`失注`、明示解約のみ`契約解除`。 |
| `LostReason` | `Opportunity.LossReason` 等 | `融資不可` / `競合` / `家族の反対` / `計画中止` / `連絡不通` / `その他`への表を確認後。 |
| `WorkCategory` | Opportunityの種別／商品カスタム項目 | Choice値に対応する承認済み列がある場合のみ変換。 |
| `SalesOwner` | `Opportunity.Owner.Name` | 表記揺れを確認後にテキストで格納。 |
| `YomiRank` | カスタム項目 | `Close` / `A` / `B` / `C`。標準列なし。 |
| `Probability` | `Opportunity.Probability` | 0〜100の数値として検証する。 |
| `ExpectedCloseOn` | `Opportunity.CloseDate` | 完了予定日の候補。完成引渡実績とはみなさない。 |
| `DesiredTiming` | 希望時期カスタム項目 | Choice値への変換表を確認後。 |
| `DecisionMaker` | Contact Role、主担当Contact、カスタム項目 | 人物選択・複数時の優先順を確認後。 |
| `LeadSource` | `Opportunity.LeadSource` | CRM Choice値への変換表を確認後。 |
| `EstimatedAmount` | `Opportunity.Amount` | 見込金額として数値検証後に格納。 |
| `NextActionNote` | `NextStep`、活動メモ候補 | `NextStep`採用可否とメモの個人情報を確認後。 |
| `WorkId` | 解決済み工事 | `WorkHistory.WorkId` Lookup。工事作成後のみ設定。 |
| `Property` | 解決済み物件 | `Properties.PropertyId` Lookup。Property対応が承認された場合のみ。 |
| `PropertyCode` | 解決済み `PropertyId` | Lookup先と同じCRM `PropertyId`。 |
| `PaymentsCreationLock` | なし | 取込対象外。既存アプリのロック制御列。 |
| `PaymentsLockToken` | なし | 取込対象外。既存アプリのロック制御列。 |
| `WorkCreationLock` | なし | 取込対象外。既存アプリのロック制御列。 |
| `LockToken` | なし | 取込対象外。既存アプリのロック制御列。 |
| `SalesOwnerPerson` | `Opportunity.Owner` | M365ユーザーへ解決できた場合のみ設定。`SalesOwner`テキストとは別管理。 |

### StageName → Phase / Outcome

| 実StageNameの意味／代表例 | `Phase` | `Outcome` |
|---|---|---|
| 問い合わせ・見込発掘（`Prospecting`） | `1.資料請求/問い合わせ` | `進行中` |
| 初回接客・見込判定（`Qualification`） | `2.初回接客` | `進行中` |
| 資金計画・要件分析（`Needs Analysis`） | `3.資金計画` | `進行中` |
| 土地提案・決定 | `4.土地提案/決定` | `進行中` |
| プラン申込・概算見積（`Proposal/Price Quote`） | `5.プラン申込/概算見積り` | `進行中` |
| 修正・本見積・交渉（`Negotiation/Review`） | `6.プラン修正/本見積り` | `進行中` |
| 契約・受注（`Closed Won`） | `7.契約` | `成約` |
| 失注（`Closed Lost`） | 最終到達フェーズをオーナー確認 | `失注` |
| 明示的な契約解除 | 最終到達フェーズをオーナー確認 | `契約解除` |

## 3. Properties

Salesforce標準3オブジェクトに物件はない。次表のBilling住所対応は、請求先住所が施工物件であるとオーナーが承認した場合に限る。

| CRM InternalName | Salesforce候補 | 変換規則／オーナー確認事項 |
|---|---|---|
| `Title`（SharePoint標準） | `Account.Name` 等 | `顧客名様邸`規則。物件名／複数物件の扱いは確認後。 |
| `PropertyId` | なし | システム管理の文字列（Text）フィールド。移行後の新規物件は `B0071`〜（現在実物件40件: `B0031`〜`B0070`）から連番で採番する。Salesforce ID対応は外部台帳で管理する。 |
| `Customer` | 解決済みAccount | `CustomersV1.CustomerId` Lookup。 |
| `CustomerCode` | 解決済み `CustomerId` | Textフィールド。Lookupと同じCRM ID。 |
| `City` | `BillingCity` | 物件住所として承認された場合のみ。必須のため不明なら隔離。 |
| `BuildingType` | 物件種別カスタム項目 | 標準対応なし。 |
| `BuiltYear` | 建築年カスタム項目 | 標準対応なし。 |
| `RunId` | 移行実行ID | 承認済み実行単位で生成。 |
| `BuiltAgeBand` | `BuiltYear`からの導出 | 基準日と導出規則を確認後。 |
| `PostalCode` | `BillingPostalCode` | 物件住所として承認された場合のみ。 |
| `StreetAddress` | `BillingStreet` + `BillingCity` + `BillingState` | 物件住所として承認された場合のみ。 |
| `AddressNormalized` | `StreetAddress` | 住所正規化で生成。 |
| `BuildingName` | 物件名カスタム項目 | 標準対応なし。 |
| `EntranceDirection` | カスタム項目 | 標準対応なし。 |
| `TotalFloorAreaTsubo` | 面積カスタム項目 | 単位換算の承認が必要。 |
| `ConstructionMethod` | 工法カスタム項目 | 標準対応なし。 |
| `UaValue` | 性能カスタム項目 | 標準対応なし。 |
| `QValue` | 性能カスタム項目 | 標準対応なし。 |
| `AcConversionValue` | 性能カスタム項目 | 標準対応なし。 |
| `SrUnitCount` | 設備カスタム項目 | 標準対応なし。 |
| `InsuranceInfo` | 保険カスタム項目 | 標準対応なし。 |
| `PropertyNotes` | 物件備考カスタム項目 | 標準対応なし。 |

## 4. WorkHistory

| CRM InternalName | Salesforce候補 | 変換規則／オーナー確認事項 |
|---|---|---|
| `Title`（SharePoint標準） | Opportunity/Contract/Project名 | 既存タイトル規則に従う。元の名称をどう扱うか確認後。 |
| `WorkId` | なし | CRM採番。既存IDを再利用せず、採番起点は確認後。 |
| `Customer` | 解決済みAccount | `CustomersV1.CustomerId` Lookup。 |
| `CustomerCode` | 解決済み `CustomerId` | Textフィールド。Lookupと同じCRM ID。 |
| `Property` | 解決済み物件 | `Properties.PropertyId` Lookup。物件対応の承認後のみ。 |
| `PropertyCode` | 解決済み `PropertyId` | Lookupと同じCRM ID。 |
| `ContractCode` | Contract ID等 | Contract CSV／カスタム項目の有無を確認後。 |
| `WorkClass` | 承認済み種別または金額規則 | 必須。`通常` / `小口`を推測しない。 |
| `WorkType` | Product/工種カスタム項目 | Choice値への対応を確認後。 |
| `StartDate` | 着工日カスタム項目 | 標準Opportunity列にはない。 |
| `CompletedOn` | 完成引渡日カスタム項目、限定候補 `CloseDate` | 実績日が確認できる場合のみ。`CloseDate`は通常見込日。 |
| `WorkStatus` | 工事状況カスタム項目 | 必須。標準StageNameをそのまま流用しない。 |
| `Amount` | 売上計上額カスタム項目 | Opportunity `Amount` は見込額のため、同義との承認なしに転記しない。 |
| `AssignedTo` | Opportunity Owner / 工事担当カスタム項目 | 実績担当者の定義を確認後。 |
| `Source` | 移行メタデータ | Salesforce退避分はChoice `過去取込`。 |
| `SalesRecordedOn` | 売上計上日カスタム項目 | `CompletedOn`と別項目。標準対応なし。 |
| `RunId` | 移行実行ID | 承認済み実行単位で生成。 |
| `OpportunityPhase` | 解決済みOpportunity `Phase` | Opportunity移行済みならそのCRM値を転記。 |
| `OpportunityExpectedCloseOn` | 解決済みOpportunity `ExpectedCloseOn` | `CloseDate`由来のCRM値を転記。 |
| `ContractStatus` | 契約状況カスタム項目 | `未契約` / `仮契約` / `本契約` / `完了` / `解約`の対応表を確認後。 |
| `ContractSignedOn` | 契約日カスタム項目 | 標準対応なし。 |
| `PlannerName` | プランナー／設計担当カスタム項目 | 標準対応なし。 |
| `DesignerName` | デザイナー／設計担当カスタム項目 | 標準対応なし。 |
| `AfterServiceStatus` | Case/Service/アフターCSV | 標準3オブジェクト対応なし。 |
| `AfterCompletedOn` | Case/Service/アフターCSV | 標準3オブジェクト対応なし。 |
| `Opportunity` | 解決済みCRM Opportunity | `Opportunities.OpportunityId` Lookup。 |
| `OpportunityCode` | 解決済み `OpportunityId` | Lookupと同じCRM ID。Salesforce `Id` ではない。 |
| `AssignedToPerson` | 工事担当者 | M365ユーザー解決後のみ。 |
| `PlannerPerson` | プランナー | M365ユーザー解決後のみ。 |
| `DesignerPerson` | デザイナー | M365ユーザー解決後のみ。 |

## 5. 標準列で格納先がないもの

次の一般的な標準列は、現在の対象リストに直接対応するInternalNameがない。情報を捨てる、備考へまとめる、別リスト／外部台帳で退避する、スキーマ追加する、のいずれかをオーナーが承認するまで移行しない。

| Salesforce標準列 | 現行CRMでの扱い |
|---|---|
| `Account.Id`（`CustomersV1.SalesforceId` へ 15 桁格納済みを除く `Opportunity.Id` / `Contact.Id`） | CRM業務IDへ転記せず、外部ID対応台帳で保持する。 |
| `Account.Website` / `Industry` / `AnnualRevenue` / `Fax` | 直接格納先なし。 |
| `Account.ShippingStreet` / `ShippingCity` / `ShippingState` / `ShippingPostalCode` | Property住所候補だが、施工物件との同一性は未確認。 |
| `Contact.FirstName` / `LastName` / `Name` | 決定権者等として採用する役割が承認された場合のみ `DecisionMaker` 候補。 |
| `Contact.Title` / `Department` / `MailingAddress`（`Contact.Email` は承認後に `CustomersV1.Email` へ格納可） | 直接格納先なし。個人情報のため備考転記もしない。 |
| `Opportunity.Type` / `ForecastCategory` / `CampaignId` | `WorkCategory` 等への意味対応は未確定。 |
| `Task` / `Event` / `Case` の活動・添付・履歴 | 標準3オブジェクトCSVの範囲外。対象オブジェクト、保管先、保持方針を確認後。 |

## 6. AfterService、原価・粗利率の扱い

`AfterService` は `AfterServiceId`、顧客／物件／工事の参照、受付日、対応状況、種別、担当、保証、有償区分、要約等を持つが、Accounts・Opportunities・Contactsだけでは対応を確定できない。Case、Service、Task、別台帳などの実CSVと関連キーを受領後、別途オーナー承認したマッピングで扱う。

原価・粗利率は現行 `WorkHistory` に対応するInternalNameがない。Opportunityの見込金額や売上計上額から推計・逆算して格納してはならない。Issue #95のHIGHなスキーマ追加と独立レビューが完了するまで、本表の対象外とする。
