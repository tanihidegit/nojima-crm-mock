# Issue #95 残項目: Salesforce → CRM 移行写像のオフライン拡張計画

- **基準**: `origin/main` SHA `9789eb074e10f27552b8dac238cc0f093ad906cc`（2026-12-06 に fetch）。
- **対象・リスク**: docs-only・LOW。PO 承認前の提案・設計整理であり、スキーマ・コード・実機・Salesforce 実データには触れていない。
- **対象領域**: Contracts、Planner / Designer、Cost / GrossMargin の残3領域。
- **既存資料**: [既存 Salesforce 列対応表](LEGACY_FIELD_MAPPING_SF.md)、[Payments 写像設計](sf_payments_mapping_design.md)、[Payments テスト計画](sf_to_crm_payments_test_plan.md)、[移行文書一覧](README.md)、[Contracts List 設計案](../roadmap/CONTRACTS_LIST_DESIGN.md)。既存 schema は `provisioning/schema/lists.json`、既存変換器は `tools/migration/sf_to_crm.py` を読み取り確認した。
- **責務分担**: `sf_to_crm.py --payments`（PR #225）は既存 Payments の opt-in dry-run 変換に限る。ここでは Contracts / 担当者 / 原価・粗利の将来のオフライン検証方針を提案するだけで、既存変換器の仕様変更・実装を含めない。オープン中 PR #232 は Contracts・原価粗利のスキーマ差分仕様書を担当する。本書は Salesforce → CRM の移行元候補、対応判断、架空CSV検証ケース、PO承認ゲートを扱い、PR #232 のファイルは作成・編集しない。

> [!CAUTION]
> Salesforce 側の候補オブジェクト名・列名は存在確認済みの実項目ではない。列名を含めすべて仮説であり、PO / Salesforce 管理者の確認と承認前に自動写像してはならない。実データ抽出、Salesforce 接続、SharePoint / M365 接続・書込み、本番投入は本作業で行わない。

## 1. 対応方針

- CRM 側候補は現行文書・schema の名前を示すだけで、未作成の Contracts 列を現存列として扱わない。
- ID は承認済み crosswalk で解決し、名前・金額・日付から推測して Lookup を作らない。Lookup と `*Code` の両方を出す場合は同一対象を指すことを検証する。
- 未承認の列・選択肢・意味変換は fail-closed（行を出力せず確認キュー）または明示的 skip とし、黙って補完しない。
- 以下のCRM候補名は現行 `lists.json` または [Contracts List 設計案](../roadmap/CONTRACTS_LIST_DESIGN.md)上の案。新規 schema を前提にした実装指示ではない。

## 2. Salesforce → CRM 残3領域の写像案

### 2.1 Contracts（契約）

Salesforce 候補は標準 `Contract` と関連 `Opportunity` / `Account`、または存在未確認のカスタム契約・変更契約オブジェクト。実際にどのオブジェクトが正本かは PO / 管理者の確認待ち。

| Salesforce 側候補（仮） | CRM 側候補 | 対応案・未確定事項 |
|---|---|---|
| `Contract.Id` / 業務契約番号 | `ContractId` / `ContractCode` | CRM 業務ID採番と旧ID保持先が未確定。ID形式を流用せず、採番・重複判定方針の承認後に crosswalk を作る。 |
| `Contract.AccountId` | `Customer` / `CustomerCode`（設計案では `CustomerId` Lookup） | Account→Customers の承認済み対応のみ。未解決は出力しない。 |
| 契約の工事参照（例: カスタム Work ID） | `Work` / `WorkCode`（設計案では `WorkId` Lookup） | Salesforce に工事参照があるか不明。Opportunity経由を許すか、工事がない契約を許すか PO 決定が必要。 |
| `Contract.OpportunityId` | `Opportunity` / `OpportunityCode`（設計案では `OpportunityId` Lookup） | 任意候補。商談を経由しない契約の扱い、商談顧客と契約顧客の一致を確認する。 |
| 契約種別の標準/カスタム項目 | `ContractType` | 本契約／追加契約／変更契約などへの値マップは未承認。変更契約を上書きせず別レコードにするか含め PO 決定。 |
| `Contract.Status` | `Status` | CRM案の選択肢（未契約／仮契約／本契約／解約）とSalesforce値の対応表は未承認。単純コピー禁止。完了と解約を混同しない。 |
| 契約金額候補（標準/カスタム） | `ContractAmount` または設計案の `Amount` | 税込/税抜、契約単位、変更契約の増減額/改定後総額が未確定。値の意味を承認するまで転記しない。 |
| 顧客署名日等（実項目未確認） | `SignedOn` | 日付の意味、タイムゾーン、未署名時の扱いを確認する。 |
| `Contract.ContractEndDate` | `SignedOn` へは**写さない** | 終了日と署名日は意味が異なる。終了日が必要なら別の対応先・列を PO が決定する。`ContractEndDate` を契約日として推測することは禁止。 |
| `Contract.ContractNumber` | 現行 `WorkHistory.ContractCode`（参考） | これは工事行にある既存列で、複数契約を保持する設計ではない。1工事1契約と仮定して集約・上書きしない。 |

### 2.2 Planner / Designer（設計担当）

現行 schema の `WorkHistory` には Text候補 `PlannerName` / `DesignerName` と Person候補 `PlannerPerson` / `DesignerPerson` がある。既存 `sf_to_crm.py` の読取参照では、`Planner__c` / `Designer__c` を文字列として取り込み、`UNVERIFIED_CUSTOM_FIELD` を報告する実装が見えるが、値の正規化や担当者解決は承認済み仕様ではない。

| Salesforce 側候補 | CRM 側候補 | 方針・未確定論点 |
|---|---|---|
| `Planner__c` / `Designer__c` 等のカスタム参照 | `PlannerPerson` / `DesignerPerson`（Person Lookup候補） | Salesforce項目がM365ユーザーを一意に指すか不明。メールアドレス等の照合キーと許可範囲をPOが承認するまで解決しない。 |
| 担当者メール / ユーザー名（実項目未確認） | Person候補列 | M365 Person列を使うか、文字列列を正とするか要決定。ゲスト・共有アカウント・重複メールの扱いも決める。 |
| 担当者の表示名 / テキスト | `PlannerName` / `DesignerName` | 表記揺れ、同姓同名、旧表示名の扱いを定義する。Person Lookupとの二重保持時の正本も要決定。 |
| 未割当 / Salesforceユーザー無効・退職 | 空欄 / 手動確認キュー | 退職者を現担当に再割当する推測は禁止。旧担当履歴として表示名を保持するか、空欄にするか、別の非アクティブ識別を使うかPO決定。未割当は未割当のまま区別する。 |
| 営業・工事など既存担当列 | `CustomersV1.SalesRep`、`WorkHistory.AssignedTo` / `AssignedToPerson` | Planner / Designer と営業・工事担当は役割が異なる。流用・相互コピーしない。 |

### 2.3 Cost / GrossMargin（原価・粗利）

CRM上には `Opportunities.EstimatedAmount`（商談見込額）、`WorkHistory.Amount`（既存工事金額）、`Payments.Amount`（入金管理の金額）がある。各列は目的・レコード粒度が異なる可能性があり、契約額・原価・粗利の代理値には使わない。

| Salesforce 側候補 | CRM 側候補 | 確認事項と安全ルール |
|---|---|---|
| 契約額、受注額、見積額 | 契約金額候補 / `WorkHistory.Amount` 等 | 税込/税抜、値引・税、契約改定前後のどの値か、集計粒度を定義する。契約額を工事売上として流用しない。 |
| 予算原価、見込原価、確定原価 | 原価候補列（PR #232 の仕様範囲を参照） | 予算と確定実績の別、材料・外注・社内工数等の含有範囲、確定タイミングを決める。片方から他方を推定しない。 |
| 粗利額 / 粗利率候補 | 粗利候補列または導出値 | 粗利の式、税基準、値引・取消・変更契約、丸め規則をPO承認する。保持列か計算列かを先に決める。入力値の粗利と再計算値の不一致時は自動上書きしない。 |
| `Opportunities.EstimatedAmount` | 見込額の参考に限定 | 確定契約額・売上・原価・粗利へ自動写像しない。 |
| `WorkHistory.Amount` | 既存工事金額の参考に限定 | 既存列の業務定義を確認するまで、売上/契約額/原価のいずれにも同一視しない。 |
| `Payments.Amount` | 請求・入金対象額の参考に限定 | 支払・入金額から売上や粗利を逆算しない。分割入金を契約額とみなさない。 |

金額が未承認、負値、欠損、または定義不一致の場合は、値を0で埋めたり別金額列から補完したりせず、PO承認済みルールに従い行単位で保留する。変更減額は負値を禁止する設計なのか、差額として許可するのか、改定後総額として非負値を持つのかをPOが決める。

## 3. オフライン架空CSV検証ケース設計

以下は将来の実装時に合成CSVだけで検証する受入案であり、現行テストや実装済み動作の主張ではない。メール値・ID・金額はすべて架空とする。全ケースでネットワークアクセスなしを確認し、入力・出力に実顧客情報を含めない。

| # | ケース / 入力特徴 | 期待出力 | 期待コード（案） | 検証観点 |
|---:|---|---|---|---|
| 1 | 1 Opportunity、1 Account、1 Contract。全Lookupが架空crosswalkで一致 | 契約1行。Contract/Customer/Work/Opportunity参照が一致 | なし | 1商談1契約の基本写像、列順とID再現性 |
| 2 | 同一工事に本契約＋追加工事の別Contract ID、Opportunityは同一 | 独立した契約2行。既存契約を上書きしない | なし | 1:N粒度、ContractId一意性、合計金額の扱いを混同しない |
| 3 | 変更契約レコードに負の差額と改定後総額の候補を別々に入力 | 定義承認前は対象金額を保留。行出力可否はfail-closed | `CONTRACT_AMOUNT_SEMANTICS_UNAPPROVED` | 減額差額と改定総額を区別し、勝手に合算しない |
| 4 | `ContractEndDate` のみあり、署名日候補なし | `SignedOn` 空欄。行は日付を保留して出力 | `SIGNED_ON_SOURCE_MISSING` | 終了日から署名日を推測しない |
| 5 | Contract日付が空 | 日付空欄で行を保留、他の安全列のみ出すか全行を保留 | `CONTRACT_DATE_MISSING` | 日付必須性はPO定義。欠損で現在日等を補わない |
| 6 | 金額空欄、他列は有効 | 金額は空欄。承認ルールに応じて手動確認へ | `CONTRACT_AMOUNT_MISSING` | 空とゼロの区別、必須/任意条件 |
| 7 | 通常契約に負の金額 | 金額行を出さず手動確認へ | `CONTRACT_AMOUNT_NEGATIVE` | Decimal解析、負値許可の種別・規則を適用 |
| 8 | ステータスが取消/解約。署名済み金額も存在 | 承認済み対応がなければ状態・金額を保留 | `CONTRACT_STATUS_UNMAPPED` | 取消と解約の同義性、履歴保持、金額取消ルール |
| 9 | Plannerメールが架空M365対応表に一意一致 | 承認方式に応じPerson Lookupまたはテキストを出力 | なし | 完全一致のみ、担当先IDの一意性 |
| 10 | Designerメールが未登録 | Person Lookupを空にして確認キュー | `DESIGNER_UNRESOLVED` | 別ユーザーや表示名への推測フォールバック禁止 |
| 11 | Plannerが退職者/無効アカウントとして架空名簿に存在 | 未割当へ自動変更せず、指定方針に応じ保留/旧担当表示 | `PLANNER_INACTIVE` | 履歴保存と現担当割当を区別 |
| 12 | Salesforce担当者が未割当（null/空） | 空欄または明示的未割当状態 | `PLANNER_UNASSIGNED` / `DESIGNER_UNASSIGNED` | 欠損・未割当と未登録ユーザーを区別 |
| 13 | `CustomerId` Lookupと`CustomerCode`が別顧客を指す | 行を出力しない | `LOOKUP_CODE_MISMATCH` | Lookup/Codeの整合を fail-closed で確認 |
| 14 | 同一Contract IDの完全重複行と、内容の異なる重複行 | 完全重複は1行へ縮約。差分重複は当該IDを保留 | `DUPLICATE_CONTRACT_ID` | 入力順に依存しない重複解決、曖昧行を採用しない |
| 15 | 原価のみ有効だが税込/税抜または予算/確定の承認列がない | Cost/GrossMargin列は出力せず、契約等の独立安全列のみ出力可能 | `COST_BASIS_UNAPPROVED` / `GROSS_MARGIN_BASIS_UNAPPROVED` | 未確定列のfail-closed/skip、他領域への誤波及なし |
| 16 | 原価・売上・粗利が承認済み定義で計算整合する合成行 | Decimalで規則どおり計算/照合し、丸め後も承認許容差内 | なし | 例: 粗利額=税抜売上−確定原価、率の分母と丸めは承認値を使用 |
| 17 | 入力行順を反転し同一内容を2回 dry-run | 両出力・確認キューがバイト単位で同一 | なし | 冪等性、安定採番・順序、上書きなし |
| 18 | `Opportunity.EstimatedAmount` / `WorkHistory.Amount` / `Payments.Amount` だけ存在し、契約原価列なし | 契約額/原価/粗利を自動生成しない | `COST_SOURCE_UNAPPROVED` | 既存近似金額からの自動推測禁止 |

エラーコードは実装前の提案であり、実装・仕様・PO承認を意味しない。エラー詳細には行番号・コード・架空レコードキーのみを含め、氏名・住所・自由記述を載せない。

## 4. 実装前の PO 承認ゲート

### スキーマPRを起票する前に確定

- Salesforceで正本となる契約オブジェクト、変更/追加契約の識別方法、商談・顧客・工事の関係と各Lookupの必須性。
- 契約ID採番、旧Salesforce ID保持、重複・再実行時の一意性ルール。
- CRMのStatus / ContractType候補とSalesforce値の全対応表。取消、解約、失注、完了の区別。
- `ContractEndDate`、署名日、契約開始/終了日の意味と格納先。終了日を署名日へ転記しないこと。
- 金額が税込/税抜のどちらか、税・値引の扱い、ContractAmountの粒度、変更減額の表現、負値許容、丸め/通貨。
- 原価が予算か確定実績か、費目範囲、粗利の式・分母・丸め、保持列か計算列か、不一致時の扱い。
- 担当者をM365 Person LookupまたはTextのどちらで保持するか。メール照合キー、退職者、未割当、重複/無効ユーザー、履歴保持のルール。
- 1工事複数契約時のWorkHistory集約ルール、既存列との併存期間、Lookup/Code整合、任意・必須列。
- エラー時の行保留範囲、skip可能列、レポートに許される識別子・情報量、架空テスト受入条件。

### 個別の運用承認（相互に代替しない）

1. **スキーマPR**: 上記業務定義と列一覧をPOが承認してから起票。スキーマ変更は独立レビュー・CI・別承認が必要。
2. **実データ抽出**: 対象組織、オブジェクト、列、期間、最小権限、保管先、削除期限、個人情報レビューを明示した別承認を取得する。承認前は接続・抽出しない。
3. **dry-run**: 実データを使う場合は抽出承認に加え、入力ファイル・実行環境・出力保護・報告項目を限定した個別承認を得る。合成CSVのローカル検証とは別ゲート。
4. **本番投入**: dry-run結果・件数/参照整合・バックアップ/ロールバック・作業者・実施時間・監視/停止条件をPOと管理者が確認し、独立した本番投入承認を得る。dry-run承認を本番承認とみなさない。

## 5. 関連資料

- [Salesforce旧列マッピング](LEGACY_FIELD_MAPPING_SF.md)
- [Payments写像設計](sf_payments_mapping_design.md) / [Paymentsオフラインテスト計画](sf_to_crm_payments_test_plan.md)
- [Contracts List 設計案](../roadmap/CONTRACTS_LIST_DESIGN.md)
- [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)
- オープン中 PR #232: Contracts・原価粗利のスキーマ差分仕様書（本書は同ファイルを変更せず、相対リンクも設定しない）
