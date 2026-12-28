# 顧客データ.xlsx → CustomersV1 バッチインポート設計

**状態:** CustomersV1.ImportVersionはPR #253でmainへ反映済み、CustomerImportLedger schema/contractはPR #260で定義済み。既存の `customer_import` ハーネスにはSharePoint永続adapterがなく、同ハーネスから契約helperも呼び出していない。PR #263は別個の `sp_staged_apply.py` CLIを追加し、Graph transport、Lookup宛先検証、外部NTFSオペレーターロックを実装するが、独立runner間の分散ロック保証は行わず、未解決pendingや矛盾する状態では停止する。CLIはCI外の明示ゲートを備えるものの、この設計文書は実環境操作を承認しない。合成fixtureによるオフライン検証のみ実施し、実データの取込、Excel原本の複製・出力、SharePoint接続/書込は行わない。
**基準:** `origin/main` `f5dfebab9d6ed97c2bf51ea5174c00ccebb50c76` (2026-12-07取得)。
**対象:** オーナー管理の `C:\Users\tanih\デスクトップ\顧客データ.xlsx`。本書はその実ファイルをこの作業で開かず、既存のヘッダー確認記録だけを参照する。既存記録では `令和5年度` 1シート、627行、78列、見出し行2–3とされる。顧客データ行・個人情報はPRに含めない。

## 1. 前提と対応可能範囲

`CustomersV1` は検証用リストであり、必須の一意キー `CustomerId`、標準の `Title` のほか、CustomerType、CustomerStatus、SalesRep、Area、RegisteredOn、LastContactOn、NameNormalized、DedupState、MergedIntoId、RunId、LastContactNoteを持つ。顧客側の `ImportVersion` (Number, Required=false) はPR #253でmainへ反映済み。`CustomerImportLedger` のHIGH schema/contractはPR #260で確定済み。画面表示IDとSourceRunId等の照合値の責務分離は [業務ID採番・タイトル表記ルール](../conventions/business_id_naming.md) に従う。SharePointへの実リスト作成・権限設定・実データ書込を本設計だけで許可しない。

**既存取込フローとPR #263の範囲**: 既存の `tools/customer_import/harness.py` は永続SharePoint台帳adapterへ結線されていない。PR #263の `sp_staged_apply.py` は別個の段階投入CLIとしてGraph transport、lookup整合確認、ETag、オペレーターロックを実装するが、既存ハーネスの状態機械を置き換えるものではなく、本書単独で実環境の利用を承認するものでもない。現行CLIは新規顧客を作成してLookup先のitem IDを得た後、`TargetCustomerIdLookupId` を含むpending台帳行を作る。作成後・台帳作成前の中断は同じCustomerId/SourceRunIdで照合し、曖昧なら停止する。既存顧客の更新はpending記録を先行し、409で別runnerのpendingを引き継がず停止する。

既存のヘッダー評価だけでは行の顧客性や個人/法人の命名規則を確定できないため、初回は承認済み [`customer_v1_initial_crosswalk.md`](customer_v1_initial_crosswalk.md) のItem #164細目に限定する。同細目は要確認2件を隔離し44件を先行対象とする。住所・郵便番号・電話・携帯、契約/工事情報、担当の意味・粒度など承認範囲外の値は転記しない。列名や値域は原本ではなく、承認済みクロスウォークと現行schemaの内部名・型に照合する。

## 2. 入力契約と値検証

| 区分 | 列/値 | 取扱い |
|---|---|---|
| ソース構造として既存記録にある事実 | シート `令和5年度`、見出し行2–3、627行、78列 | 構造情報のみ。最新ファイルで再確認必須。 |
| 候補 | C列 `氏名` | `Title` 候補に限定。顧客単位の行粒度と法人表記の承認前は隔離し書き込まない。 |
| 未承認/未表現 | 住所、郵便番号、電話、携帯、備考、工事/契約/設計/業者/設備の列 | 取込対象外。既存クロスウォークや顧客ライフサイクル資料の決定を優先。 |
| 取込管理列（将来クロスウォーク承認後） | `SourceRowKey`（ブック内の安定した行キー） | 同じ論理Excel行で全実行共通のキー。原則、承認済み顧客IDまたは顧客ID+行内連番。顧客IDが確定できない場合のみシート内行番号を候補とし、挿入/並替えで変わらない保証がないため手動照合を必須にする。欠落/重複は停止。 |
| ターゲット必須 | `CustomerId` Text, unique, required | CRM発行の安定キーを使用。行順・氏名・住所から生成しない。既存IDとの対応表がなければ要手動確定。 |
| 選択肢 | CustomerType: `個人`/`法人`; CustomerStatus: `OB`/`商談中`/`見込み`/`小口のみ`; DedupState: `通常`/`重複候補`/`統合済` | 完全一致のみ許容。空値は空欄またはスキーマ既定。未知値を類推/自動追加せず行エラーにする。 |
| 日付/自由入力 | DateTimeは暦日として妥当な値のみ。Text/Noteは承認済みの長さ上限、改行、空欄規則を実装前に固定 | Excel表示形式に頼らずセル値と明示形式を検証。不正/曖昧日付は行エラー。 |

必須ターゲット値が欠落、または列欠落/重複・列名不一致があれば書込開始前に全件停止する。任意列の不正値はその行を隔離し、部分適用の可否はバッチ単位の事前合意に従う。原則は1件でも検証エラーなら全体を適用しない。

## 3. 読み込み経路

1. **Power Query via Excel v3 (PR #226の延長候補):** 現行v3はListsからExcelへの読取専用であり、書戻しを行わない。Excel内のソース読込・型/列検証・差分レポート作成までの候補とする。v3ブックを顧客マスターとして使わず、更新可能な本番書込機能があると説明しない。
2. **PowerShell PnP:** 承認されたクロスウォーク、安定キー、テスト済み入力契約の後に、管理端末で検証・dry-run・適用を行う候補。管理者専用アカウントの最小権限、ページング/スロットル再試行、RunId、重複作成防止、監査ログ、途中失敗の再開点が必要。具体コマンド/認証設定は実装PRに分離する。
3. **SharePoint一括インポート (CSV):** UTF-8 CSVを作成し、既存Listへの直接インポートではなく、管理者が検証用リスト/隔離領域で列型・Choice・一意性・件数を確認する候補。既存CustomersV1に直接上書きする一括アップロードは採用しない。

いずれも入力は原本のアクセス制御された保管場所で処理し、PR、Issue、チャット、通常ログに実データを出さない。ローカル一時ファイルはアクセス制限し、作業後に承認済み保持規則で消去する。

## 4. 名寄せと決定規則

- 比較前にUnicode NFKC、前後空白除去、連続空白統一、英字小文字化を行い、`NameNormalized` に氏名用の正規化結果を記録する案。ただし法人格除去等は誤統合を招き得るため、承認済み規則以外は行わない。
- 候補抽出は正規化姓名一致に加え、電話一致または正規化住所一致を使用する。電話/住所は現行スキーマに保存先がなく、クロスウォークとアクセス/保持方針が承認されるまで突合にも使わない。
- 強い候補でも自動統合・既存顧客の自動上書きをしない。候補を人が確認し、`DedupState=重複候補` を設定する。統合承認後のみ既存手順で `統合済` / `MergedIntoId` を更新する。既定は `通常`。
- 同一ソース内のキー重複、複数候補、同一氏名で電話/住所が相反、1つの照合キーが複数顧客へ一致する場合は隔離して人手確認する。

## 5. Excel → CustomersV1 マッピング案

| Excel列/値 | CustomersV1列 | 変換/適用条件 |
|---|---|---|
| C `氏名` | `Title` | 候補。行粒度・個人/法人の表記をPO承認後に適用。 |
| 承認済み安定ID/対応表 | `CustomerId` | 必須・一意。ID未確定行は作成不可。 |
| 氏名 | `NameNormalized` | 承認済み正規化関数で生成。元氏名の置換には使わない。 |
| 承認済みクロスウォークの顧客区分 | `CustomerType` | `個人`/`法人` の明示的値のみ。 |
| 承認済みCRM状態値 | `CustomerStatus` | 選択肢完全一致のみ。ライフサイクルを工事列から推測しない。 |
| 承認済み担当列 | `SalesRep` | 意味/担当レベル確定後。M365ユーザー列ではなくText。 |
| 承認済み市区町村レベル所在地 | `Area` | 全住所を格納しない。住所から市区町村を自動切出ししない。 |
| 承認済み登録/最終接点日 | `RegisteredOn` / `LastContactOn` | 日付意味・粒度を確認後。Excel日付シリアルを曖昧に解釈しない。 |
| 承認済み接点要約 | `LastContactNote` | 最新接点メモと確認できる場合のみ。一般備考を流用しない。 |
| `RunId` | `RunId` | 全レコードへ同一の一意なバッチIDを記録。 |
| PR #253で追加済み | `ImportVersion` (Number, Required=false) | 新規作成時1、既存顧客の承認済み更新ごとに+1。初回書込時のNULLから1への初期化を含む。`RunId` は最後に反映したSourceRunIdと同時更新する。 |
| 連絡先、契約金額、工事、仕様、業者等 | — | 現行CustomersV1の対象外。新列/List/別マッピングは別設計と承認。 |

`Title`はSharePointの標準列であり、上表は追加フィールドだけの列挙ではない。実装者は最新`lists.json`から内部名・型・選択肢を再照合する。PR #253ではCustomersV1.ImportVersionを追加済みであり、本設計文書はschemaを変更しない。

## 6. 差分適用、削除候補、監査

1. 取込元行を安定キーで `CustomerImportLedger` とCustomersV1へ照合し、`新規`、`更新`、`スキップ`、`要確認`、`削除候補`へ分類する。氏名だけで既存行を上書きしない。現行コードは永続台帳lookupを行わないため、この手順はadapter統合後に実装・検証する。
2. 更新は承認済みクロスウォークの列に限定し、空欄で既存値を消さない（明示的クリアは個別承認）。CRM側で人が更新した項目とソース更新の優先順位を事前合意する。
3. ソースに見当たらない顧客は削除候補としてレポートするだけ。CustomersV1に削除フラグ列はないため、削除・無効化・Choice状態への代用をしない。候補を管理者が照合し、必要な無効化方式は別途決定する。
4. 既定dry-runでは通信しない。既存 `customer_import` フローには永続adapter/helper結線がなく、別個のPR #263 CLIだけが直接Graph adapterを備える。CLIの書込境界はLedgerId/SourceRunIdペアとLookup宛先を全ページから照合するが、設定された同じローカルNTFSロックを共有しないrunner間の分散排他は保証しない。従って未解決pendingは自動で再利用せず停止する。実環境のリスト作成・書込には独立レビューと個別運用承認、バックアップ、同一ファイル指紋の再確認が別途必要である。出力/台帳にはRunId、SourceRowKey、対象CustomerId、処理区分、匿名化エラーコード、件数だけを含め、氏名/住所/電話/自由記述を出さない。
5. `Action` は記録の実行状態 (`dry-run` / `applied`)、`PlannedAction` は行の処理区分 (`新規` / `更新` / `スキップ` / `削除候補`) とし、同じ列に混在させない。dry-runで作られた台帳行を本番適用成功時に更新する。適用失敗は `dry-run` のまま残し、失敗理由コードを個人情報なしで記録して再実行対象とする。

### 照合台帳仕様（PR #260 HIGH schema/contract）

| 列 | 型/意味 | ルール |
|---|---|---|
| `Id` | SharePoint標準の自動採番item ID | リスト組込列を使用。業務上の顧客キーには使わない。 |
| `LedgerId` | Text、必須・一意・索引済み台帳キー | `CIL-` + 32桁大文字16進。ペア一意制約が使えない環境のSharePoint行キー。 |
| `SourceRowKey` | Text、Excel行の一意識別子 | 顧客ID + 連番等の承認済み安定規則。行の並べ替えで変わらない。 |
| `SourceRunId` | Text、取込実行ID | 1回の実行で発行した固定形式のRun ID（`SF-BACKFILL-20261228-01` 形式または小文字UUID）。操作者名・メール等の個人情報は含めない。全行で共通。 |
| `TargetCustomerId` | 必須 Lookup → `CustomersV1.CustomerId` | Graph書込時は `TargetCustomerIdLookupId` に `CustomersV1` のSharePoint item IDを指定する。宛先未解決なら台帳行を作成しない。 |
| `ExpectedPriorImportVersion` | Number | CustomersV1書込前の期待版。既存顧客更新ではpendingを先に永続化する。 |
| `ExpectedNextImportVersion` | Number | `ExpectedPriorImportVersion + 1`。pending時に保存し、reconciliationの判定値にする。 |
| `TargetImportVersion` | Number | CustomersV1へ反映した版。applied確定時に保存し、CustomersV1.ImportVersionと照合する。 |
| `PlannedAction` | Choice: 新規/更新/スキップ/削除候補 | PR #260の確定Choice。 |
| `Action` | Choice: dry-run/pending/applied/failed/conflict/stale/rolled_back | PR #260の確定Choice。ETag 412は`conflict`、より新しい版を検知した行は`stale`、復旧済みは`rolled_back`。 |
| `ImportedAt` | DateTime | 台帳行を初回記録した時刻。dry-run記録時刻を保持し、適用時に上書きしない。 |
| ~~`Notes`~~ | （廃止） | 自由記述はPII混入経路となるため台帳から廃止済み。契約/スキーマに存在せず、`write_ledger_item` と apply CLI は `LEDGER_NOTES_FORBIDDEN` で拒否する。 |
| `Title` | Text (SharePoint標準必須列) | `LedgerId`と同じ不透明値のみ。書込み前に `^CIL-[0-9A-F]{32}$` かつ `LedgerId` と同値を強制し、違反は `LEDGER_TITLE_FORMAT`（入力値は出力しない）。 |

`LedgerId` は必須・一意・索引済みText列で、schema/contractが定める `CIL-` + 32桁大文字16進 (`^CIL-[0-9A-F]{32}$`) に従う。SharePoint標準の `Title` も必須で、同じ不透明値を設定する。

- `SourceRowKey` は同一論理Excel行を識別し、複数回の取込でも同じ値を使う。顧客IDがある場合はそのID、複数行を顧客に対応させる場合は顧客ID+安定した行内連番を用いる。行番号だけを使う場合は並替え/行挿入が識別子を変えるため、都度全件照合する。
- `SourceRunId` は1回の取込実行を識別し、開始時に固定形式（`{SF|XW|XL|CRM}-{IMPORT|BACKFILL|DRYRUN|ENRICHED|STAGED|APPLY|ROLLBACK}-YYYYMMDD[-NN]` または小文字UUID）で発行する。操作者名・メール等は含めない。apply CLI は `--run-id` を入口で検証し、違反は固定コード `RUN_ID_FORMAT`。冪等性キーは `(SourceRowKey, SourceRunId)` ペアであり、`SourceRowKey` 単独では一意ではない。contract.pyは単一列uniqueのみ表現するためSharePoint行キーには必須・一意の`LedgerId`を使う。`write_ledger_item` helperはadapter提供のlock callback内で全ページ取得・重複検査後にcreate/update callbackを呼ぶ契約を表すが、既存 `customer_import` フローには未接続である。PR #263 CLIは独自に全ページ照合とローカルオペレーターロックを行うが、異なるロック先のrunnerを含む分散排他は保証しない。RunId全体の排他はペア一意性の代替にならない。
- `TargetCustomerId` は必須Lookupであり、台帳行作成前に承認済みの宛先へ解決する。宛先未確定なら作成を拒否する。`write_ledger_item` helperは再試行候補の宛先変更を拒否する契約を表すが、実取込フローに未接続であるため現時点では実行時保証ではない。オフライン取込ハーネスの同一ペア宛先変更拒否も合成状態機械のテストであり、永続台帳や複数runnerの挙動を検証するものではない。
- 冪等性の対象は同一 `(SourceRowKey, SourceRunId)` の再試行のみ。同じペアの `Action=applied` はスキップする。同じSourceRowKeyでも異なるSourceRunIdなら新しい履歴行を作り、最新の承認済み差分を更新として適用できる（過去RunId横断の永久スキップは禁止）。中断した同一RunIdを再開するときだけ、そのRunIdで完了済みの行をスキップする。
- 同一ペアには台帳行を1つだけ持つ。pending/failed/conflict/staleからの再開可否は実装ごとの安全規則に従う。PR #263 CLIは`failed`を再利用し、宛先・期待版を再検証する。`pending`、`conflict`、不整合な`stale`は自動でpendingへ戻さず停止する（appliedは変更しない）。再試行ごとの履歴が必要ならAttempt履歴を別設計する。
- CustomersV1.ImportVersion (Number, Required=false) はPR #253で追加済み。PR #263 CLIは新規行をVersion 1/SourceRunIdで作成し、必須TargetCustomerId Lookupを作れるitem IDを得た後pending台帳を作る。既存顧客更新ではpendingを先行し、ETag付き更新に `ImportVersion=prior+1` と `RunId=SourceRunId` をまとめて保存する。applied台帳には `TargetImportVersion` を記録する。新規作成後に台帳pendingを作る前に中断した場合は同一CustomerId/RunId/Version 1のみを再開候補とし、曖昧な状態は停止する。
- 実行手順はRunIdごとにdry-runを確認し、その承認後に同じRunIdを本番適用へ進める。中断RunIdは次回開始時に全件照合して再開または破棄/取消しを選ぶ。破棄する場合は影響のないpending台帳行を削除してから再実行し、新しいRunIdを発行する。
- 二段階書込は台帳pending記録→CustomersV1更新→台帳applied確定の順とする。pending作成前にCustomersV1の現行ImportVersionを読取り、`ExpectedPriorImportVersion=current`、`ExpectedNextImportVersion=current+1`、`TargetImportVersion=NULL`を台帳へ永続化する。これら期待値はCustomersV1更新より先に書き、適用後にのみTargetImportVersionへ実値を入れる。
- CustomersV1更新は読取時のSharePoint item ETagを `If-Match` ヘッダーに付ける楽観的ロックとする。`ImportVersion`がPriorのままであることを条件にNextへ進め、`RunId=SourceRunId`も同じ更新で保存する。競合更新はHTTP 412となり、台帳を`conflict`にして中断し、自動で古い値を上書きしない。
- 起動時のreconciliationでは対象SourceRunIdのpending行を全件読む。CustomersV1.ImportVersionがExpectedNextと一致し、かつCustomersV1.RunIdがそのSourceRunIdなら、更新済み/台帳更新失敗のクラッシュ窓としてappliedへ補正する。版/RunIdが矛盾する場合やcurrent>ExpectedNextはそれぞれconflict/staleとして停止する。一般設計ではExpectedPrior一致時にfailedへ戻す案もあるが、PR #263 CLIは別runnerが書込中かを証明できないためpendingを自動でfailedへ変えず停止する。新規作成後pending前の中断は上記の限定条件で別に回復する。
- 複数SourceRunIdが同じ顧客を同時更新する場合、一方のみ旧ETagのIf-Matchに成功する。他方は412を受け、Action=conflictにして顧客を再読込する。データオーナー承認後、新しいExpectedPrior/ExpectedNextを記録してpendingへ戻し、最新差分を再適用する。SourceRunIdとペア一意性は維持する。再試行時の期待版変更履歴が必要な場合は別の試行番号/履歴列をschema PRで追加する。
- `ImportVersion`が意図した版を含むかの判断には、pending時に保存したExpectedPrior/ExpectedNext、現在のCustomersV1.ImportVersion、CustomersV1.RunIdを併用する。TargetImportVersionはapplied確定後の実績値なので、pending照合の期待値として使わない。RunIdだけで一致しない場合や他処理が後続更新した場合は自動でappliedにせず、RunId履歴とバックアップから管理者が突合する。
- ロールバックはバックアップまたは保存済み前バージョンからCustomersV1値とImportVersionを復元し、台帳を`rolled_back`へ遷移させる。PR #263 CLIはバックアップ前値、同一RunId、TargetImportVersion、ETag、Lookup非参照を照合し、競合時は停止する。復元後は件数/一意性/Lookupを再照合し、新規SourceRunIdを発行する。実環境操作は独立HIGHレビューと個別運用承認を経るまで許可しない。
- 保持期間、削除承認、アーカイブ手順は運用決定が必要。決定後は件数/ペア照合を含む保持手順を文書化する。
- 権限案: 管理者 Full、他役割 Read。実環境での作成/更新権限は別途レビュー・承認する。本schema PRはテナント上の権限継承解除や実際のアクセス設定を行わない。
- `ActivityLogs` は営業活動の記録先であり、CustomerImportLedgerの代替として使用しない。台帳の型・必須項目・一意LedgerIdは本HIGH schema/contractで定義済み。


## 7. M365内の境界

Power Queryは読取・変換・品質検査、PowerShell PnPは承認後のバッチ適用候補とし、Power Automateは現段階ではスコープ外（コネクタ/スロットル/再試行・重複防止を別途評価）とする。全方式で管理者のみが本番実行し、本人のEntra IDで監査可能にする。CustomerImportLedgerのschema/contractは本PRで定義済みだが、SharePoint実リスト作成・権限設定・書込を行う実装ではない。Excel v3とListsの実接続・PnP・実テナント適用は未検証。本設計の承認は本番取込承認を意味しない。

## 参照

- [Excel見出しの既存評価](CUSTOMER_WORKBOOK_FIELD_MAPPING.md) / [Excel出力判断](EXCEL_EXPORT_DECISION.md)
- [顧客台帳・顧客別履歴の全体設計](CUSTOMER_RECORD_ARCHITECTURE.md)
- [Excel v3 Power Query](../dashboard/EXCEL_V3_POWERQUERY_DESIGN.md)
- [SharePointリスト定義](../../provisioning/schema/lists.json)
- [Salesforce移行ツール設計](../../tools/migration/README.md)（実データ保護・dry-run/手動突合の手順を参考。CustomersV1の仕様として流用しない）
