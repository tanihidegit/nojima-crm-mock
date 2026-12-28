# Salesforce → CRM データ移行 runbook

- 文書ID: `DOC-FLOW-SALESFORCE-MIGRATION-001`
- 対象: Issue #95（Salesforce 廃止に伴う退避・移行計画）
- 状態: HIGH スキーマ拡張（`CustomersV1.SalesforceId` / `Email`・`CustomerImportLedger` 追跡列）および `SF-IMPORT-20261228` 後追いバックフィル計画を含む設計・手順。SharePoint 実環境への列適用、実データの更新・バックフィル・統合・削除は本書の対象外。
- 運用環境: sandbox を本番として扱う（Item #189）。実顧客データを扱う各実行は PO/管理者の個別承認を要する。
- スキーマ正本: [`provisioning/schema/lists.json`](../../provisioning/schema/lists.json)。`CustomersV1.CustomerId` は絶対に変更しない。

## 1. データソース整理

| ソース | 管理期間 | 主な内容 |
|---|---|---|
| `顧客データ.xlsx` | 〜3年前 | 顧客基本情報（富山県東部メイン） |
| Salesforce CSV | 直近3年 | Accounts・Opportunities・Contacts |
| SharePoint現状 | 移行済み | Excel分44顧客・40物件・157業者・941割当・36設備 |

Excel由来の実顧客は `C1031`〜`C1074` の44件、実物件は `B0031`〜`B0070` の40件であり、Salesforce 側に同一人物・同一物件が含まれる可能性がある。これらを削除または再採番してはならない。移行後の新規物件は、IDの連続性を保って `B0071` から採番する。Salesforceの原本CSV、エクスポート日時、実行者、対象オブジェクト、件数、SHA256 は、アクセス制限した退避台帳に記録する。CSVや退避ファイルをリポジトリ、PR、CIログへ入れない。

## 2. 対象エンティティとフィールド対応

詳細な列単位の表は [`SALESFORCE_TO_CRM_MAPPING.md`](../mapping/SALESFORCE_TO_CRM_MAPPING.md) を正とする。本節は移行時の判断基準を示す。

### 2.1 CustomersV1

`CustomersV1` の `lists.json` 定義は24列である（2026-12-28 の HIGH スキーマ拡張で `SalesforceId`・`Email` を末尾追加）。顧客名は定義外の SharePoint 標準 `Title` 列に格納するため、`CustomerName` というInternalNameは使用しない。

| CustomersV1 InternalName | Salesforce候補／移行時の扱い |
|---|---|
| `CustomerId` | Excel一致は既存IDを維持、新規だけ `C1075` から採番。**絶対に変更・再採番しない**。 |
| `CustomerType` | `Account.Type` を `個人` / `法人` に変換（値集合は確認後）。 |
| `CustomerStatus` | Opportunityの状態または承認済みAccountカスタム項目から導出（規則は確認後）。 |
| `SalesRep` | `Account.Owner.Name` または `Opportunity.Owner.Name`（優先規則は確認後）。 |
| `Area` | `BillingCity` 等。所在地の粒度を確認後に設定。 |
| `RegisteredOn` | `Account.CreatedDate`候補。CRM登録日との意味が同じか確認後。 |
| `LastContactOn` | `LastActivityDate`または活動CSV候補。最終接点定義を確認後。 |
| `NameNormalized` | `Account.Name`から検索・名寄せ用に生成。 |
| `DedupState` | 名寄せ結果から `通常` / `重複候補` / `統合済`。 |
| `MergedIntoId` | 統合承認済みの場合のみ正となる既存 `CustomerId`。 |
| `RunId` | CSV値ではなく移行実行IDとして生成。 |
| `LastContactNote` | Account／活動／Taskのメモ候補。範囲・機微情報を確認後。 |
| `ImportVersion` | 冪等性台帳と連携する取込版。既存運用を確認後。 |
| `PostalCode` | `BillingPostalCode`。正規化する。 |
| `Address` | `BillingStreet` / `BillingCity` / `BillingState`等を固定順で結合。 |
| `Phone` | `Account.Phone`（Contactの電話で補完するかは確認後）。 |
| `MobilePhone` | `Contact.MobilePhone`。代表Contactの選定を確認後。 |
| `CustomerNotes` | `Account.Description`。上書き・機微情報を確認後。 |
| `ContractedFlag` | 契約済みを表す承認済みカスタム列等から `契約済` / `未契約`。 |
| `ReferredByCustomerId` | 紹介元カスタム項目がCRM顧客IDへ解決できる場合のみ。 |
| `CustomerAlert` | 顧客注意区分。Salesforceからは自動移行せずオーナー判断で人手設定。 |
| `Furigana` | ふりがな。任意・非索引。 |
| `SalesforceId` | Salesforce 15桁レコードID（例: `Account.Id`）。任意・索引付き・非 unique（大文字/小文字区別のため契約層で厳密一致・重複防止を担保）。 |
| `Email` | `Contact.Email` または承認済み顧客メール列。任意・非索引。個人情報のためログ・台帳へ出力しない。 |

| Salesforce候補 | CRM 内部名 | 変換・判断 |
|---|---|---|
| `Account.Name` | `Title`（SharePoint標準列） | 社名／個人名を格納する。`CustomerName` へのマッピングはしない。 |
| `Account.Phone` | `Phone` | 正規化して格納する。Contactの電話で補完するかはオーナー確認事項。 |
| `Contact.MobilePhone` | `MobilePhone` | Accountに複数Contactがある場合の代表者選定はオーナー確認事項。 |
| `Account.BillingPostalCode` | `PostalCode` | 郵便番号を正規化する。 |
| `Account.BillingStreet` / `BillingCity` / `BillingState` | `Address` | 順序を固定して結合する。物件住所とみなしてよいかは別途確認する。 |
| `Account.Description` | `CustomerNotes` | 文字数、機微情報、上書き規則を確認後に格納する。 |
| 契約済を表す承認済みカスタム列 | `ContractedFlag` | `契約済` / `未契約` へ変換する。標準Salesforce列ではないため列名・値はオーナー確認事項。 |

`CustomerId` はSalesforce IDを転記せず、既存IDと衝突しない CRM の表示IDを用いる。`C1031`〜`C1074` は維持し、新規のみ `C1075` から連番とする。Salesforce の 15 桁 ID は新設した専用外部 ID 列 `CustomersV1.SalesforceId`（Text・任意・索引付き・非 unique）へ保持し、取込履歴・件数・結果・エラー要約は個人情報なしで `CustomerImportLedger` へ記録する。原本 CSV や詳細突合表は引き続きアクセス制限された保管領域のみで管理する。

### 2.2 Opportunities

`Opportunity.StageName` は以下の7段階 `Phase` へ変換する。ただし実際の値集合はCSV受領時に確認し、表にない値は自動変換せず隔離する。

| Salesforce `StageName` の意味／代表値 | `Phase` |
|---|---|
| 問い合わせ・見込発掘（例: `Prospecting`） | `1.資料請求/問い合わせ` |
| 初回ヒアリング・見込判定（例: `Qualification`） | `2.初回接客` |
| 資金計画・要件分析（例: `Needs Analysis`） | `3.資金計画` |
| 土地提案・土地決定 | `4.土地提案/決定` |
| プラン申込・概算見積（例: `Proposal/Price Quote`） | `5.プラン申込/概算見積り` |
| プラン修正・本見積・交渉（例: `Negotiation/Review`） | `6.プラン修正/本見積り` |
| 契約・受注（例: `Closed Won`） | `7.契約` |

`Outcome` は未クローズなら `進行中`、受注確定なら `成約`、`Closed Lost` 相当なら `失注`、解約を明示する承認済みカスタム値がある場合だけ `契約解除` とする。`CloseDate` は `Opportunities.ExpectedCloseOn`（完了予定日）への候補であり、実際の完成引渡日を意味することが確認できたレコードだけ `WorkHistory.CompletedOn` に転記する。見込日を完成実績として扱ってはならない。

### 2.3 Properties / WorkHistory

Salesforceの標準 Accounts・Opportunities・Contacts には、物件、着工、完成実績、契約、設計担当、アフター、原価の完全な標準対応はない。`Properties` は Account の請求先住所を物件とみなしてよいか、`WorkHistory` は Opportunity/Contract等の追加CSVがあるかをオーナー確認後に決める。一般的な候補と、実在しない対応先は詳細マッピングに明記している。

特に、`WorkHistory.Amount` は売上計上額であり Opportunity の見込金額 `Amount` と同義とは限らない。原価・粗利率には現行 `WorkHistory` の格納先がないため、Issue #95 のHIGH領域でのスキーマ設計・独立レビューまで本移行では作成も推測も行わない。

## 3. 重複排除とID採番

1. Salesforce Account を正規化した氏名／社名と住所で候補抽出する。住所が欠ける場合は正規化した `Phone` を補助キーにする。
2. `C1031`〜`C1074` のExcel由来44顧客を優先的に照合し、完全一致・要確認・不一致の一覧を作る。氏名のみ一致、複数候補、住所と電話が矛盾するものは自動統合しない。
3. 同一人物とオーナー承認で判定された場合、Excel側の `CustomerId` と既存顧客を正とし維持する。Salesforceデータは差分候補として比較し、承認された空欄補完または更新だけを実施する。
4. 同一人物と判定できない Salesforce 顧客だけ `C1075` から採番する。物件対応が承認され、新規物件を作成する場合は既存の実物件 `B0031`〜`B0070` を維持し、`B0071` から採番する。既存IDを再利用しない。Salesforce `Id` は外部対応台帳で一意に保持し、CSVの行順に依存してIDを決めない。
5. `NameNormalized`、`DedupState`、`MergedIntoId` は [`business_id_naming.md`](../conventions/business_id_naming.md) の「不明なら推測で確定しない」原則に従う。自動判定不能なら `DedupState=重複候補` としてオーナー確認へ回す。

## 4. 実施手順

すべての書込みは、CSV受領後のPO/管理者承認、対象サイトの確認、dry-run結果の承認後に限る。既存 `tools/customer_import/` はExcel取込向けのバックアップ、SHA256、eTag、台帳、再照合の考え方を提供するが、Salesforce CSVを直接投入する実装ではない。本PRで同ツールを変更・実行しない。

### Phase 0: 承認と退避

1. Salesforce退避対象（Accounts・Opportunities・Contacts、および存在すれば Contract/Case/Property相当）と列一覧をオーナーが承認する。
2. CSV原本をアクセス制限した保管先へ退避する。各ファイルのSHA256、件数、エクスポート条件、日時、実行者を移行台帳に記録する。
3. SharePointの全リストを読取り専用で取得し、少なくとも `CustomersV1`、`Properties`、`WorkHistory`、`Opportunities`、`AfterService` と関連リストを退避する。各退避ファイルにSHA256、行数、リスト名、取得時刻、item ID/eTagの一覧を記録する。
4. 退避の復元可能性、SHA256一致、Lookup参照健全性を検証してから次へ進む。

### Phase 1: 仮データの削除計画

削除は実行前に対象ID、件数、依存Lookup、退避SHA256をオーナー承認する。`lists.json` 上の依存は、`AfterService` が顧客／物件／工事、`Payments` が顧客／工事／商談、`SubcontractAssignments` が物件／工事／業者、`PropertyEquipment` が物件／業者をLookup参照するため、これらの子を親より先に削除する。

`WorkHistory.Opportunity` と `Opportunities.WorkId` は相互に任意Lookupを持つ。仮データに両方の参照が存在する場合は、削除前に承認済みのunlink手順で当該Lookupと対応する文字列コード（`OpportunityCode`）を解除し、eTagを再取得する。未解除の相互参照がある状態で、いずれか一方を削除してはならない。

unlink完了後、次のLookup逆順で実施する。

1. アフター管理（`AfterService`）: 仮顧客／仮物件／仮工事参照の子を削除する。
2. 活動履歴（`ActivityLogs`、存在する場合）: 仮顧客または仮工事参照の子を削除する。
3. `Payments`（存在する場合）: 仮顧客、仮工事、仮商談を参照する子を削除する。
4. `SubcontractAssignments`（存在する場合）: 仮物件または仮工事を参照する子を削除する。
5. `PropertyEquipment`（存在する場合）: 仮物件を参照する子を削除する。
6. 工事履歴（`WorkHistory`）: unlink済みの仮物件参照レコードを削除する。
7. 商談（`Opportunities`）: unlink済みの仮顧客／仮物件参照レコードを削除する。
8. 物件（`Properties` の `B0001`〜`B0030`）を削除する。
9. 顧客（`CustomersV1` の `C1001`〜`C1030`）を削除する。
10. 合成データ（`V0058` / `SA-0491` / `EQ-0036`）を削除する。

| 対象 | 件数／ID | 確認 |
|---|---|---|
| 顧客 | `C1001`〜`C1030`（30件） | Excel実顧客 `C1031`〜`C1074` を含めない。 |
| 物件 | `B0001`〜`B0030`（30件） | 参照するWorkHistory/AfterServiceがゼロになったこと。 |
| 工事履歴 | 30件 | AfterService、ActivityLogs、Payments、SubcontractAssignmentsからの参照と `Opportunity` 相互Lookupを先に解消する。 |
| 商談 | 8件 | Paymentsからの参照と `WorkId` 相互Lookupを先に解消する。 |
| 活動履歴 (`ActivityLogs`) | 仮顧客／仮工事参照がある場合のみ | `WorkHistory` 削除前に、対象の活動履歴だけを削除する。 |
| アフター管理 | 10件 | 先に削除する。 |
| Payments | 仮顧客／仮工事／仮商談参照がある場合のみ | `C1001`〜`C1030`、対象工事、または仮商談を参照するレコードだけを削除する。 |
| 工事別協力業者割当 (`SubcontractAssignments`) | 仮物件／仮工事参照がある場合のみ | `B0001`〜`B0030` または対象工事を参照する割当だけを削除する。 |
| 設備 (`PropertyEquipment`) | 仮物件参照がある場合のみ | `B0001`〜`B0030` を参照する設備だけを削除する。 |
| 合成データ | `V0058` / `SA-0491` / `EQ-0036`（各1件） | 割当・設備の依存関係を確認して削除する。 |

削除後は、実顧客 `C1031`〜`C1074` と実物件 `B0031`〜`B0070` を含む対象外レコードの件数・ID・eTagが退避時と一致し、孤児Lookupがないことを確認する。次の新規物件採番が `B0071` であることも確認する。削除に失敗した場合は先へ進まず、退避と実行ログをもとに復旧判断を行う。

### Phase 2: Salesforce CSVの受領と前処理

1. 文字コード、ヘッダー、オブジェクト別件数、`Id`一意性、必須参照（Opportunityの`AccountId`等）を検査する。
2. 実列名と値集合を詳細マッピングの「オーナー確認事項」と突合し、未承認のカスタム列・StageName・選択肢は隔離する。
3. 住所、電話、氏名を正規化し、重複候補、参照切れ、変換不能な日付・金額を隔離する。データを補完・推測して通過させない。
4. Salesforce ID ↔ CRM ID、ソースファイルSHA256、行キー、判定結果を再実行可能なアクセス制限台帳に固定する。

### Phase 3: Excel既存顧客との突合

1. `C1031`〜`C1074` との氏名＋住所（またはPhone）照合結果をオーナーが承認する。
2. 一致なら既存IDを保持し、更新候補フィールド単位の差分を提示する。Salesforceの空欄で既存値を消さない。
3. 未一致で承認済みの新規だけ `C1075` から連番を予約する。採番表とSalesforce ID対応台帳を固定する。

### Phase 4: 顧客・物件・商談・工事の取込

1. 顧客を先に作成または承認済み差分だけ更新し、`CustomersV1.CustomerId`（Text）をキーに、各Lookupと文字列 `CustomerCode` の整合を検証する。
2. Property対応が承認された場合のみ物件を作成し、`Properties.Customer`（Lookup）と `CustomerCode`（Text）を同じ顧客へ結び付ける。新規物件IDは `B0071` から連番とし、承認前は物件を推測生成しない。
3. Opportunitiesを `CustomersV1` の解決後に移行する。`StageName`/`Outcome` が未対応なら隔離し、必須 `Phase`・`Outcome` を推測で埋めない。
4. WorkHistory、契約、設計担当、アフターは、対応するCSVと列定義が承認された範囲だけ移行する。Lookup先（顧客→物件→商談）を解決してから書き込む。

### Phase 5: 照合・冪等性・完了判定

1. オブジェクト別の受領・隔離・新規・更新・不変件数を台帳と照合する。Lookupの参照先、文字列コード、選択肢を全件検証する。
2. 初回実行で変更対象外だった既存レコードのeTagが不変であること、更新対象では承認した差分だけeTagが変わったことを確認する。
3. 同一CSV・同一対応台帳・同一Run条件でdry-runを再実行し、書込み計画が0件となることを確認する。eTag、ID、件数が不変でなければ完了にしない。
4. Salesforce原本SHA256、SharePoint退避SHA256、実行台帳、照合レポート、隔離一覧、承認記録を保管して完了報告する。

## 5. オーナー確認事項

| 確認事項 | 確認が必要な理由 |
|---|---|
| Salesforce CSVの実オブジェクト、ヘッダー、値集合、エクスポート条件 | CSV未受領のため、標準列以外は推測できない。 |
| `Account`と`Contact`の代表者・電話・携帯の優先規則 | 1 Accountに複数Contactがあり得る。 |
| `ContractedFlag`、契約日、契約状況、設計担当、原価・粗利率の実列と値 | 標準Accounts/Opportunities/Contactsには保証された対応がない。原価・粗利率は現スキーマの格納先もない。 |
| Property（物件）のSalesforce対応 | 別オブジェクトまたは別管理の可能性があり、Billing住所を物件とみなせない。 |
| WorkHistory・AfterServiceのSalesforce対応状況 | Contract、Case、Service等の有無と関連キーが未確認。 |
| `StageName`、失注理由、解約の実値とPhase/Outcomeの対応 | 必須Choice列に不正な推測値を登録しないため。 |
| `CloseDate`の意味 | 見込完了日と完成引渡実績を混同しないため。 |
| Salesforce IDの保管場所・保持期間・アクセス権 | 現行リストに外部ID列がないため、再実行照合の正本を承認する必要がある。 |
| 仮データ削除の対象・関連リスト・実行時承認 | sandboxを本番として扱い、削除は実顧客データに影響し得るため。 |

## 6. 本PRの境界

2026-12-28 の HIGH スキーマ拡張 PR は、`CustomersV1`（`SalesforceId`・`Email`）と `CustomerImportLedger`（追加 11 列）のスキーマ/契約/プロビジョニング定義、本 runbook、および合成データによるオフラインテストのみを対象とする。SharePoint / Power Apps 実環境への列適用、実データの更新・バックフィル・統合・削除、既存フローや権限変更は行わない。

## 7. `SF-IMPORT-20261228` 後追いバックフィル計画・冪等性・重複候補保留ルール

オーナー承認方針（**Salesforce ID・Email・取込台帳を先に整備し、重複候補は保留する**）に基づき、既に先行取込された `RunId = SF-IMPORT-20261228` に対する後追いバックフィル計画、再実行の冪等性、および重複候補を保留する運用ルールを定める。

### 7.1 対象範囲と不変条件

| 項目 | ルール |
|---|---|
| 対象レコード | `CustomersV1` のうち `RunId = SF-IMPORT-20261228` に該当し、原本 Salesforce CSV と 1 対 1 で一意に特定できる顧客レコードのみ |
| 絶対不変項目 | **`CustomersV1.CustomerId` は全件絶対に変更しない**（更新ペイロードに `CustomerId` を含めない）。既存 Excel 由来顧客（`C1031`〜`C1074`）および既存 `CustomerImportLedger` 44 行は一切変更・削除しない |
| バックフィル対象列 | `CustomersV1.SalesforceId`（厳密 15 桁 `[0-9A-Za-z]{15}`）、`CustomersV1.Email`（空欄補完のみ）、および `CustomerImportLedger` の新規追跡行 |
| 実環境適用との関係 | 本節は**計画・手順**であり、実行は (a) 本 HIGH スキーマ PR の独立レビュー・マージ、(b) 別承認による SharePoint 列追加と `schema_diff` 差分 0 確認、(c) 全件バックアップ・dry-run 承認の後に行う |

### 7.2 後追いバックフィル実行ステップ

1. **事前バックアップ（読取専用）**:
   - `CustomersV1` と `CustomerImportLedger`（既存 44 行を含む全件）を管理者権限で読取専用エクスポートし、SHA-256、件数、item ID、ETag をアクセス制限保管領域へ保存する。復元可能性を確認できるまで次へ進まない。
   - 原本 Salesforce CSV の SHA-256 を算出し、台帳 `SourceDigest` に設定する不透明識別子（例: `sf-accounts:sha256:<64hex>`。ファイルパス・顧客名を含めない）を確定する。
2. **新規バックフィル RunId の発行**:
   - 先行取込の識別子 `SF-IMPORT-20261228` と後追いバックフィル実行を区別するため、台帳の `SourceRunId` には新規の固定 ID（例: `SF-BACKFILL-20261228-01`）を発行する（中断再開時は同一 `SourceRunId` を継続、ロールバック後のやり直し時は新しい `SourceRunId` を発行）。
3. **オフライン照合と dry-run（通信なし）**:
   - 原本 CSV の 15 桁 `Account.Id`（大文字/小文字を厳密保持）と `CustomersV1` バックアップの `RunId = SF-IMPORT-20261228` 行を照合し、各行を次のいずれかへ分類する。
     - **1 対 1 確定・補完対象（`更新`）**: 対象顧客が一意に特定でき、`SalesforceId` または `Email` が空欄で補完対象がある行。
     - **設定済み一致（`スキップ`）**: 既に同じ 15 桁 `SalesforceId`（大文字/小文字厳密一致）および同じ `Email` が入っている行。書込み対象外。
     - **重複候補・曖昧（`保留`）**: 複数顧客に一致、複数 SF ID が同一顧客に一致、または既存顧客（`C1031`〜`C1074` 等）と氏名・電話・住所・メールで重複疑いがある行。§7.4 に従い書込まず保留する。
     - **既存値不一致・形式不正（`conflict` / `エラー`）**: 対象行に異なる非空 `SalesforceId` / `Email` が既に入っている、または 15 桁英数字形式に反する行。自動上書きせず停止・隔離する。
   - dry-run 出力は件数・`CustomerId`・エラーコード要約のみとし、氏名・メール・電話・住所・秘密情報を一切出力しない。データオーナーが dry-run 集計（`TotalCount`, `CreatedCount`, `UpdatedCount`, `SkippedCount`, `DuplicateHeldCount`, `ErrorCount`）を承認する。
4. **段階適用（空欄補完のみ・楽観排他）**:
   - 各確定行に対し、`CustomersV1` の現在値・`ImportVersion`・ETag を再読込する。
   - **空欄補完限定（fill-blank-only）**: 既に非空の値が入っている列は上書きしない。空欄の `SalesforceId` / `Email` のみを、`If-Match: <ETag>` 付き PATCH で 1 回で更新し、`ImportVersion` を `+1` する（`CustomerId` は送信しない）。
   - 更新前に `CustomerImportLedger` へ `Action = pending`、`PlannedAction = 更新`、`SourceSystem = Salesforce`、`SourceDigest`、`ExpectedPriorImportVersion`、`ExpectedNextImportVersion`、`TargetCustomerId`（必須 Lookup）を記録し、更新成功後に `Action = applied`、`TargetImportVersion`、`RunResult`、`RunExecutedAt`、`ErrorSummary`（コードのみ）へ確定する。
5. **台帳サマリ件数の記録規則（二重計上防止）**:
   - `CustomerImportLedger` の既存 44 行（`SourceSystem` 空欄または `Excel` 相当）は一切変更しない。
   - `TotalCount` / `CreatedCount` / `UpdatedCount` / `SkippedCount` / `DuplicateHeldCount` / `ErrorCount` の 6 件数列は、**同一 `SourceRunId` 内の先頭アンカー行 1 件のみ**に記録し、同一 Run 内の他行は空欄にする（Excel / Power Query の `SUM` による二重計上を防ぐ）。この単一アンカー制約は契約関数 `validate_ledger_run_summary_anchor`（`collect_ledger_pages` および `write_ledger_item` に組み込み済み、`run_lock` 必須）により強制し、同一 `SourceRunId` の 2 行目以降へ件数を書き込もうとした場合は `LEDGER_ANCHOR_DUPLICATE` で拒否する。
   - 全件保留または全件エラーにより解決済み `TargetCustomerId` が 0 件となった実行では、`TargetCustomerId` 必須 Lookup 制約を破らず SharePoint 台帳行を作らない。代わりにアクセス制限下の PII 非含有監査レポートに `SourceRunId`・`SourceDigest`・件数・`RunResult`・`RunExecutedAt`・`ErrorSummary` を記録して停止する。
6. **完了照合**:
   - 同一入力・同一 `SourceRunId` で再 dry-run を実行し、書込み計画が 0 件となることを確認する。
   - 既存 44 行の `CustomerImportLedger`、対象外 `CustomersV1`、および全顧客の `CustomerId` が事前バックアップと 100% 一致していることを検証する。

### 7.3 冪等性ルール（再実行安全性）

1. **台帳ペア一意性**: `CustomerImportLedger` の冪等キーは `(SourceRowKey, SourceRunId)`（Salesforce 由来は `SourceRowKey = "SF:" + <15桁SalesforceId>`、`LedgerId = CIL-<SHA256(SourceRowKey + "\0" + SourceRunId)[:32].upper()>`）。同一ペアが `Action = applied` であれば再実行時は必ず `スキップ`（書込み 0 件）とし、宛先 `TargetCustomerId` の変更は `LEDGER_DESTINATION_CHANGED` で拒否する。
2. **15 桁 SalesforceId の全ページ走査＋大文字/小文字厳密照合**: SharePoint REST の `$filter=SalesforceId eq '...'` は大文字/小文字を区別せずページングも発生するため、単一ページの取得結果で一意性を判定してはならない。必ず契約関数 `collect_customers_by_salesforce_id`（全ページを `odata.nextLink` 終端まで走査し、ループ検知 `CUSTOMER_PAGING_LOOP`・上限超過時フェイルクローズ `CUSTOMER_PAGE_LIMIT`・全ページ重複検証 `validate_salesforce_id_uniqueness`・厳密一致 `filter_exact_salesforce_id` を一括適用）または全件走査 `collect_customer_pages` を使用する。大文字/小文字だけが異なる別の 15 桁 ID を同一顧客と誤認してはならない。
3. **重複防止（フェイルクローズ）**: バックフィルまたは新規取込前に、対象 `SalesforceId`（大文字/小文字厳密一致）がすでに別の `CustomerId` に紐づいていないことを `collect_customers_by_salesforce_id` / `collect_customer_pages` で全ページ検証する。別 `CustomerId` への既存割当やページ上限超過を検知した場合は即時停止（`SALESFORCE_ID_DUPLICATE` / `CUSTOMER_PAGE_LIMIT`）し、自動上書き・自動統合を行わない。
4. **ETag 楽観排他と中断再開**: HTTP 412（競合）は `Action = conflict` を記録して停止し、古い値で上書きしない。`pending` が残る中断実行は `ExpectedPriorImportVersion` / `ExpectedNextImportVersion` と現行 `CustomersV1.ImportVersion` を照合して回復し、曖昧な状態は自動再開せず停止する。
5. **台帳PII防止（フェイルクローズ）**: 台帳の `SourceRowKey` は不透明キー（`SF:<15桁SalesforceId>` 等）、`SourceRunId` は固定Run ID形式（例 `SF-BACKFILL-20261228-01`）のみを書き込む。氏名・メール・電話・住所・ファイルパス・秘密語を含み得る文字列は契約検証が `LEDGER_ROW_KEY_FORMAT` / `LEDGER_RUN_ID_FORMAT` で拒否し、エラーに入力値は出力されない。自由記述 `Notes` は台帳から廃止済みで、書込みは `LEDGER_NOTES_FORBIDDEN`。台帳 `Title` は契約・書込み・CLI で `LedgerId` と同値の不透明値に強制される。`tools/customer_import` の `sp_staged_apply` / `sp_enriched_apply` は `--run-id` を CLI 入口（plan/apply/rollback）とライブラリ入口で検証し、違反は入力を出さない固定コード `RUN_ID_FORMAT` で書込み前に停止する。台帳の create/patch 全経路は書込み前に `SourceRowKey`/`SourceRunId`/`Title`（`^CIL-[0-9A-F]{32}$`・`LedgerId` と同値）/`Notes` 禁止/`SourceDigest`/`ErrorSummary` を検証する（`LEDGER_*_FORMAT`）。既存 44 行の SharePoint 上の値/旧 `Notes` 列は変更しない（本是正は SharePoint / Power Apps / 実データに触れない）。

### 7.4 重複候補を保留するルール（オーナー承認事項）

1. **保留判定基準**: 次のいずれかに該当するレコードは**重複候補として保留（HOLD）**とし、自動統合・自動上書き・削除を行わない。
   - 正規化氏名（`NameNormalized`）が既存顧客（特に Excel 由来 `C1031`〜`C1074`）または同一バッチ内の他行と一致する。
   - 電話番号・携帯番号・住所・メールアドレスのいずれかが別レコードと一致する、または氏名一致に対して住所/電話/メールが矛盾する。
   - 1 つの Salesforce 15 桁 ID が複数の `CustomersV1` 行に候補一致する、または複数の Salesforce 15 桁 ID が 1 つの `CustomersV1` 行に候補一致する。
2. **保留時の禁止事項**:
   - `MergedIntoId` の自動設定、`DedupState = 統合済` への自動遷移、既存顧客列の自動上書き、既存顧客の削除、および `CustomerId` の変更を禁止する。
3. **保留の記録方法（PII 非出力）**:
   - バックフィル対象の曖昧行には `SalesforceId` / `Email` を書き込まず保留とし、`CustomerImportLedger.DuplicateHeldCount` に件数を計上、`ErrorSummary` へコードのみ（例: `DUPLICATE_CANDIDATE_HELD=5`）を記録する。
   - 既に `CustomersV1` 上に作成済みの重複候補行は `DedupState = 重複候補`・`MergedIntoId` 空欄のまま据え置く。
   - オーナー確認用の詳細突合一覧（氏名・住所・メール等を含む）はアクセス制限された保管領域のみに限定し、SharePoint 台帳・リポジトリ・PR・CI ログへ出力しない。
4. **保留解除の条件**:
   - データオーナーが 1 件ずつ正本顧客（原則として既存 Excel 由来 `C1031`〜`C1074` を維持）と更新可否を明示承認した後、別の承認済み手順でのみ解消を実施する。
