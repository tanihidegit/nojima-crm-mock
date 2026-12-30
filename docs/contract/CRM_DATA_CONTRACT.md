# CRM データ契約 (Customers V1 / Properties / WorkHistory) — Issue #60 Lane A

単一の情報源: `provisioning/schema/lists.json`。実装: `tools/contract/contract.py`。機械可読版: `docs/contract/crm_contract.json`
(`python tools/contract/contract.py --emit`、古くなるとテストが落ちる)。対象は検証サイト
`https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` のみ・合成データのみ。**本契約は読取専用** (UI は書き込まない)。

利用者: UI (Lane B: SharePoint REST 同一オリジン読取) / loader / schema_diff (#59)。

## 1. DTO (内部名 = 契約上の名前。表示名は使わない)

共通: `Id` (int, >=1, SharePoint の item id), `Title` (text, 必須。顧客名/物件名/工事名/アフター案件名)。
キー列は 必須・一意・インデックス済み・Text。キー形式: 顧客 `^C[0-9]{4,}$` / 物件 `^B[0-9]{4,}$` / 工事 `^W[0-9]{4,}$` / 商談 `^OPP-[0-9]{4,}$` / アフター `^AS-[0-9]{4,}$` / ペット `^PET-[0-9]{4,}$`。

| List (internalName) | 列 internalName : 型 [必須/一意/Idx] |
|---|---|
| CustomersV1 | CustomerId:Text [必須/一意/Idx]、CustomerType:Choice(個人,法人)、CustomerStatus:Choice [Idx]、SalesRep:Text [Idx]、Area:Text [Idx]、RegisteredOn:DateTime、LastContactOn:DateTime、NameNormalized:Text [Idx]、DedupState:Choice [Idx] (既定=通常)、MergedIntoId:Text、RunId:Text [Idx]、LastContactNote:Note、ImportVersion:Number、PostalCode:Text、Address:Text、Phone:Text、MobilePhone:Text、CustomerNotes:Note、ContractedFlag:Choice [Idx]、ReferredByCustomerId:Text、CustomerAlert:Choice、Furigana:Text、SalesforceId:Text [Idx] (15桁外部ID・任意・非unique)、Email:Text (任意・非Idx)、BusinessDivision:Choice(野島建設,ドッグラン,Nw) [Idx] (既定=野島建設) |
| Properties | PropertyId:Text [必須/一意/Idx]、Customer:Lookup→CustomersV1.CustomerId [必須/Idx]、CustomerCode:Text [必須/Idx]、City:Text [必須/Idx]、BuildingType:Choice、BuiltYear:Number、RunId:Text [Idx]、BuiltAgeBand:Choice [Idx] |
| WorkHistory | WorkId:Text [必須/一意/Idx]、Customer:Lookup→CustomersV1.CustomerId [必須/Idx]、CustomerCode:Text [必須/Idx]、Property:Lookup→Properties.PropertyId [Idx]、PropertyCode:Text [Idx]、ContractCode:Text [Idx]、WorkClass:Choice [必須/Idx]、WorkType:Choice [Idx]、StartDate:DateTime、CompletedOn:DateTime [Idx]、CompletionFiscalYear:Calculated(Number)、WorkStatus:Choice [必須/Idx]（9値、OPP2WORK 初期値はデザイナー打合せ開始、列の既定値なし）、Amount:Currency、AssignedTo:Text、Source:Choice |
| AfterService | AfterServiceId:Text [必須/一意/Idx]、CustomerCode:Text [必須/Idx]、PropertyCode:Text [必須/Idx]、RelatedWorkCode:Text [Idx]、Customer:Lookup→CustomersV1.CustomerId (任意・画面ナビ用)、Property:Lookup→Properties.PropertyId (任意・画面ナビ用)、Status:Choice [必須/Idx] (既定=未対応)、Category:Choice [必須/Idx]、Priority:Choice (既定=中)、AssignedTo:Text、ReceivedOn:DateTime [必須/Idx]、ScheduledOn:DateTime [Idx]、CompletedOn:DateTime、WarrantyType:Choice、IsBillable:Choice [必須] (既定=無償)、Summary:Text [必須]、ResolutionNote:Note |
| Payments | PaymentId:Text [必須/一意/Idx] (PAY-NNNN)、WorkId:Lookup→WorkHistory.WorkId [必須/Idx]、CustomerId:Lookup→CustomersV1.CustomerId [必須/Idx]、WorkCode:Text [Idx]、CustomerCode:Text [Idx]、Opportunity:Lookup→Opportunities.OpportunityId [Idx]、OpportunityCode:Text [Idx]、PaymentType:Choice [必須/Idx]、PaymentStatus:Choice [必須/Idx] (既定=請求前)、InvoiceDate:DateTime、DueDate:DateTime [Idx]、ReceivedDate:DateTime、Amount:Currency (任意)、Source:Choice (Opportunity自動/手動/過去取込)、ReceivedAmount:Currency、PaymentMethod:Choice、BankAccount:Text (呼称のみ)、Memo:Note、RunId:Text [Idx] |
| CustomerImportLedger | LedgerId:Text [必須/一意/Idx] (CIL-32桁大文字16進)、SourceRowKey:Text [必須/Idx] (不透明キーのみ: `SF:<15桁SalesforceId>`・`XW1-<大文字16進20桁>`・`C<数字4〜8桁>`)、SourceRunId:Text [必須/Idx] (固定Run ID形式のみ: `{SF|XW|XL|CRM}-{IMPORT|BACKFILL|DRYRUN|ENRICHED|STAGED|APPLY|ROLLBACK}-YYYYMMDD[-NN]` または小文字UUID)、TargetCustomerId:Lookup→CustomersV1.CustomerId [必須/Idx]、PlannedAction:Choice、Action:Choice(dry-run/pending/applied/failed/conflict/stale/rolled_back)、ExpectedPriorImportVersion:Number、ExpectedNextImportVersion:Number、TargetImportVersion:Number、ImportedAt:DateTime、SourceSystem:Choice(Excel/Salesforce/Other) [Idx]、SourceDigest:Text(<=128)、TotalCount/CreatedCount/UpdatedCount/SkippedCount/DuplicateHeldCount/ErrorCount:Number(min=0,整数)、RunResult:Choice(dry-run/succeeded/partial/held/failed) [Idx]、RunExecutedAt:DateTime [Idx]、ErrorSummary:Text(<=255,コード要約のみ) |
| PetInfo | PetId:Text [必須/一意/Idx] (PET-NNNN)、Customer:Lookup→CustomersV1.CustomerId [必須/Idx]、CustomerCode:Text [必須/Idx]、PetName:Text [必須]、BirthDate:DateTime、Gender:Choice(オス,メス)、BreedCategory:Choice(超小型犬,小型犬,中型犬,大型犬,超大型犬)、BreedName:Text、RabiesVaccinationDate:DateTime [Idx]、MixedVaccinationDate:DateTime、Notes:Note、SalesforceId:Text [Idx] (15桁外部ID・任意・非unique)、RunId:Text [Idx] |

WorkHistoryのProperty/PropertyCode列は旧レコード互換でoptionalのまま維持します。新規作成フローは保存前に両方が同じ有効なProperties.PropertyIdを指すことを必須検証し、未設定・不一致・候補不明なら作成を停止します。既存の物件未設定行は自動補完しません。

(正は常に lists.json。Choice の選択肢は `crm_contract.json` の `fields[].choices`。)

`CustomerImportLedger` の冪等性キーは `(SourceRowKey, SourceRunId)`。schema/contractのuniqueは列単位のため、SharePoint行キーには一意な `LedgerId` を使う。作成/更新アダプターは `write_ledger_item` を呼び、必須のpair-scoped exclusive lockを保持したまま `collect_ledger_pages` で全ページを取得し、`validate_ledger_pair_uniqueness` の後にだけcreateまたはupdate callbackを実行する。RunId全体の排他は同一ペアの重複防止に代用しない。同一ペアの再試行は同じLedgerIdの既存行だけを更新でき、`TargetCustomerId` は必須Lookupである。更新時は `validate_ledger_destination_unchanged` が既存DTOとの宛先変更を拒否する。ここで定義するのはオフライン検証可能な契約境界であり、実SharePoint接続・リスト作成・権限設定は含まれない。

2026-12-28 Salesforce 取込追跡拡張 (HIGH, 追加のみ・実環境未適用):
* `CustomersV1.SalesforceId` は任意・索引付き・非 unique の `Text` 列。非空時は 15 桁 ASCII 英数字 (`^[0-9A-Za-z]{15}$`) のみ受理し、不正値は固定コード `SALESFORCE_ID_FORMAT` で拒否する（入力値は出力しない）。SharePoint の `EnforceUniqueValues` と OData `eq` は大文字/小文字を区別せず結果もページングされるため、単一ページ検索だけで一意性を判定してはならない。必ず `collect_customers_by_salesforce_id`（既定 `$top=50` で `customer_by_salesforce_id` から全ページを走査し、`CUSTOMER_PAGING_LOOP` / `CUSTOMER_PAGE_LIMIT` / `KEY_DUPLICATE` / `validate_salesforce_id_uniqueness` を検査したうえで `filter_exact_salesforce_id` を適用）または全件走査 `collect_customer_pages` を使って重複検査（大文字/小文字区別・空欄許容・重複時 `SALESFORCE_ID_DUPLICATE`）を行う。`CustomersV1.CustomerId` は変更しない。
* `CustomersV1.Email` は任意・非索引の `Text` 列（`Vendors.Email` と同一規約）。個人識別情報のためエラーや台帳へ出力しない。
* **台帳PII防止（PR #347 独立レビュー是正）**: `SourceRowKey` は `SF:<15桁>` / `XW1-<20桁大文字16進>` / `C<4〜8桁数字>`、`SourceRunId` は `{SF|XW|XL|CRM}-{IMPORT|BACKFILL|DRYRUN|ENRICHED|STAGED|APPLY|ROLLBACK}-YYYYMMDD[-NN]` または小文字UUID に完全一致するものだけを許可し、メール・電話・氏名・パス・秘密語は拒否する。拒否時は入力値を一切含まない固定コード `LEDGER_ROW_KEY_FORMAT` / `LEDGER_RUN_ID_FORMAT` のみを返す（`ledger_items_by_run` の検索値も同じ検証）。自由記述 `Notes`（Note）列は台帳から**廃止**（スキーマ/契約から削除、`write_ledger_item` は `Notes` キーを `LEDGER_NOTES_FORBIDDEN` で拒否）。台帳 `Title` は書込み時に `^CIL-[0-9A-F]{32}$` かつ `LedgerId` と同値のみ許可（`LEDGER_TITLE_FORMAT`）。読取時は旧行互換のため Title を検証しない。apply CLI（`sp_staged_apply` / `sp_enriched_apply`）も `--run-id` を入口で検証（`RUN_ID_FORMAT`）し、台帳 create/patch 前に同じ検査（`assert_safe_ledger_write_fields`）を適用する。既存 SharePoint 上の旧 `Notes` 列は本 PR では変更しない（読取対象外。撤去は別途管理者承認の運用作業）。
* `CustomerImportLedger` の追加 11 列はすべて任意であり、既存 44 行（追加列は空欄）と完全互換。`SourceDigest` は `sha256:<64小文字16進>`（任意で `<tag>:` 接頭辞、秘密語禁止）の不透明指紋のみ (`LEDGER_SOURCE_DIGEST_FORMAT`)、`ErrorSummary` は `CODE` または `CODE=N` のセミコロン列挙のみ (`LEDGER_ERROR_SUMMARY_FORMAT`) に限定して PII/秘密情報の混入を構造的に防ぐ。件数 6 列は非負整数のみとし、`TotalCount` 指定時は内訳合計が `TotalCount` を超えると `LEDGER_COUNT_INCONSISTENT` で拒否する。さらに二重計上を防ぐため、同一 `SourceRunId` 内で件数 6 列のいずれかを持てるのは最大 1 行（単一アンカー行）のみとし、`collect_ledger_pages` および `write_ledger_item` が `validate_ledger_run_summary_anchor` により 2 行目以降の件数記録を `LEDGER_ANCHOR_DUPLICATE` で拒否する（件数を含む書込みでは `write_ledger_item` に `run_lock(run_id)` の供給を必須とし、未指定時は `LEDGER_RUN_LOCK_REQUIRED` で拒否する）。索引クエリとして `ledger_items_by_run` (`SourceRunId`)・`ledger_items_by_source` (`SourceSystem`, `RunExecutedAt desc,Id`) を提供する。

2026-12 schema extension: `Properties` gains optional canonical address/building fields (`PostalCode`, `StreetAddress`, `AddressNormalized`, `BuildingName`); `WorkHistory`, `Opportunities`, and `AfterService` gain optional M365 `User` columns while legacy text assignee columns remain compatible. `AfterService.RelatedWork` is a Lookup to `WorkHistory.WorkId`. `Vendors` is the independent vendor master and `SubcontractAssignments` stores one property/work/trade/vendor assignment per row. See [the end-to-end input and lifecycle design](../customer_data/PROPERTY_OPPORTUNITY_AFTERCARE_IMPLEMENTATION.md). These additions are schema-only and are not applied to a SharePoint tenant by this PR.

型の検証規則 (`validate_item`): Text=str(<=2000)、Choice=str かつ選択肢内 (`strict_choices=False` で未知値を許容)、
DateTime=ISO 8601 文字列、Number/Currency=有限の数値 (bool/文字列/NaN は不可)、必須は null/空文字で不可、
未知の追加プロパティ (`odata.*` など) は無視。エラーは固定コードのみで **入力値を含めない**。

### Lookup の落とし穴 (重要)
* REST の素のプロパティ `CustomerId` (Properties/WorkHistory 上) は **Lookup 先の item id (整数)** であり業務キーではない。
  CustomersV1 上の `CustomerId` はテキストのキー。名前が衝突するので、**必ず `$expand` した入れ子を読む**:
  `Customer: {"Id": 7, "CustomerId": "C1001"}` → DTO `Customer = {id: 7, key: "C1001"}`。
* 非正規化テキスト列 `CustomerCode` / `PropertyCode` が展開キーと食い違えば `LOOKUP_INCONSISTENT` (データ不整合検知)。
* 検索の絞り込みに Lookup 列は使わない。`CustomerCode` (インデックス済みテキスト) を使う。

## 2. クエリ規約 (相対パス・同一オリジン。`tools/contract/contract.py` が唯一の生成元)

ベース: `/_api/web/lists/getbyurl('Lists/<internalName>')/items?...` (リストの URL 名が違う場合は最初の実スナップショットで確認し `LIST_URL` を直す)。
`$select`/`$expand` は契約から生成 (`select_expand`)。Lookup は `Customer/Id,Customer/CustomerId` を `$expand=Customer`。

| 用途 | $filter | $orderby | 備考 |
|---|---|---|---|
| 顧客検索(前方一致) | `startswith(NameNormalized,'<q>')` | `NameNormalized,Id` | 部分一致 (contains) はインデックスが効かないため禁止。読み込み済みページへのクライアント側絞込のみ可 |
| 顧客 by ID | `CustomerId eq 'C1001'` | `Id` | キー形式を先に検証 |
| 顧客 by Salesforce ID | `SalesforceId eq '0015F00000AbCdE'` | `Id` | `customer_by_salesforce_id`（既定 `$top=50`）。重複判定・厳密一致は必ず全ページ走査する `collect_customers_by_salesforce_id` を使用 |
| 顧客一覧 | なし | `NameNormalized,Id` | `$top` 必須 |
| 台帳 by RunId | `SourceRunId eq 'SF-IMPORT-20261228'` | `SourceRowKey,LedgerId` | `ledger_items_by_run` |
| 台帳 by SourceSystem | `SourceSystem eq 'Salesforce'` | `RunExecutedAt desc,Id` | `ledger_items_by_source` |
| 物件 by 顧客 | `CustomerCode eq 'C1001'` | `PropertyId` | |
| 工事履歴 by 顧客 | `CustomerCode eq 'C1001'` | `CompletedOn desc,Id` | |
| アフター管理 by 顧客 | `CustomerCode eq 'C1001'` | `ReceivedOn desc,Id` | `after_service_by_customer`。Lookup ではなく `CustomerCode` で絞込 |
| アフター管理 by 物件 | `PropertyCode eq 'B0001'` | `ReceivedOn desc,Id` | `after_service_by_property`。Lookup ではなく `PropertyCode` で絞込（本 PR の静的標準ビュー `物件別アフター履歴` は `GroupBy PropertyCode` (`Collapse="TRUE"`)＋`OrderBy ReceivedOn` 降順。単一物件の URL フィルター連携 `?FilterField1=PropertyCode&FilterValue1=<PropertyId>&FilterType1=Text` は SharePoint 検証環境の `物件` リスト `PropertyId` 列へ適用済みだが、リポジトリ `Properties.PropertyId.column.json` への反映は別 PR（PR #197 / Item #62）で追従中・本 PR 単体時点のリンク先は `WorkHistory` のみ） |

* **閾値安全 (5,000 件)**: すべての `$filter`/`$orderby` 列はスキーマ上 `indexed:true` であること。満たさなければビルダーが `NOT_INDEXED` で拒否 (テストで担保)。
* **OData エスケープ**: 値は文字列リテラル化し `'`→`''`、制御文字/空/61文字以上は `QUERY_VALUE` で拒否、全体を URL エンコード (`& # + %` が壊れない)。
  `$top` は 1..100 の整数のみ (既定 50)。
* **ページング**: `$top` + 応答の次リンク (`odata.nextLink` / verbose では `d.__next`)。`parse_page` は
  同一オリジンの **相対パス かつ 同じリストの items のみ** 許可 (絶対URL・他ホスト・他リスト・`..` は `NEXT_LINK` で拒否)。
  UI は最大 `maxPages` (50) 回までで打ち切り、`$skip` は使わない。1 ページの件数が `$top` を超えたら `PAGE_SHAPE`。
  ページ内のキー重複は `KEY_DUPLICATE`。
* 応答は minimal/nometadata (`value[]`) と verbose (`d.results[]`) の両方を受理。ヘッダは `Accept: application/json;odata=nometadata` 推奨。
* 読取のみ (GET)。UI から POST/MERGE/DELETE は送らない。

## 3. 他コンポーネントとの整合
* loader: 同じ lists.json を使う (テストで loader fixture の列名一致を確認)。書込時の Lookup は `<Name>LookupId` (Graph) — 読取の入れ子とは別形。
* schema_diff (#59): 実リストの内部名/型/Lookup/一意/インデックスの照合。契約が前提とする不変条件 (キー列は一意+インデックス、
  `CustomerCode`/`NameNormalized`/`CompletedOn` はインデックス) が実リストで満たされているかを確認する手順は
  `docs/contract/SCHEMA_DIFF_RUNBOOK.md`。

## 4. テスト
`python -I tools/contract/tests/test_contract.py` — REST fixture → DTO、嘘の fixture (型違い/必須欠落/未知の選択肢/キー形式/Lookup 不整合/
重複/他オリジン nextLink) が固定コードで落ちること、全クエリが索引列のみであること、OData エスケープ、`crm_contract.json` の鮮度、
ネットワーク/プロセス import 禁止 (AST)、変異テスト (本体を改変したコピーが検出されること)。
