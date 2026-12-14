# Salesforce → CRM データ移行 runbook

- 文書ID: `DOC-FLOW-SALESFORCE-MIGRATION-001`
- 対象: Issue #95（Salesforce 廃止に伴う退避・移行計画）
- 状態: CSV受領前の設計。実データの取得、削除、SharePoint 書込みは本書の対象外。
- 運用環境: sandbox を本番として扱う（Item #189）。実顧客データを扱う各実行は PO/管理者の個別承認を要する。
- スキーマ正本: [`provisioning/schema/lists.json`](../../provisioning/schema/lists.json)。本書はスキーマを変更しない。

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

`CustomersV1` の `lists.json` 定義は20列である。顧客名は定義外の SharePoint 標準 `Title` 列に格納するため、`CustomerName` というInternalNameは使用しない。

| CustomersV1 InternalName | Salesforce候補／移行時の扱い |
|---|---|
| `CustomerId` | Excel一致は既存IDを維持、新規だけ `C1075` から採番。Salesforce `Id` は外部対応台帳へ。 |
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

| Salesforce候補 | CRM 内部名 | 変換・判断 |
|---|---|---|
| `Account.Name` | `Title`（SharePoint標準列） | 社名／個人名を格納する。`CustomerName` へのマッピングはしない。 |
| `Account.Phone` | `Phone` | 正規化して格納する。Contactの電話で補完するかはオーナー確認事項。 |
| `Contact.MobilePhone` | `MobilePhone` | Accountに複数Contactがある場合の代表者選定はオーナー確認事項。 |
| `Account.BillingPostalCode` | `PostalCode` | 郵便番号を正規化する。 |
| `Account.BillingStreet` / `BillingCity` / `BillingState` | `Address` | 順序を固定して結合する。物件住所とみなしてよいかは別途確認する。 |
| `Account.Description` | `CustomerNotes` | 文字数、機微情報、上書き規則を確認後に格納する。 |
| 契約済を表す承認済みカスタム列 | `ContractedFlag` | `契約済` / `未契約` へ変換する。標準Salesforce列ではないため列名・値はオーナー確認事項。 |

`CustomerId` はSalesforce IDを転記せず、既存IDと衝突しない CRM の表示IDを用いる。`C1031`〜`C1074` は維持し、新規のみ `C1075` から連番とする。Salesforce `Id` と CRM ID の対応は、スキーマ外のアクセス制限された移行台帳で管理する。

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

本書と詳細マッピングはdocs設計のみである。`provisioning/schema/lists.json`、`tools/provision`、loader、sandbox client、許可サイト、既存インポートツールには変更を加えない。実CSVの取込、SharePoint削除／書込み、原価・粗利率を含むHIGHスキーマ追加は別途承認・独立レビュー付きPRで実施する。
