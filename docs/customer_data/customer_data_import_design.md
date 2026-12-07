# 顧客データ.xlsx → CustomersV1 バッチインポート設計

**状態:** 設計文書。CustomersV1.ImportVersionはPR #253でmainへ反映済み。本HIGH schema PRでCustomerImportLedgerを定義する。実データの取込、Excel原本の複製・出力、SharePoint接続/書込は許可しない。
**基準:** `origin/main` `47e0924521bdda4754fd5780afdb1d53286b369a` (2026-12-07取得)。
**対象:** オーナー管理の `C:\Users\tanih\デスクトップ\顧客データ.xlsx`。本書はその実ファイルをこの作業で開かず、既存のヘッダー確認記録だけを参照する。既存記録では `令和5年度` 1シート、627行、78列、見出し行2–3とされる。顧客データ行・個人情報はPRに含めない。

## 1. 前提と対応可能範囲

`CustomersV1` は検証用リストであり、必須の一意キー `CustomerId`、標準の `Title` のほか、CustomerType、CustomerStatus、SalesRep、Area、RegisteredOn、LastContactOn、NameNormalized、DedupState、MergedIntoId、RunId、LastContactNoteを持つ。顧客側の `ImportVersion` (Number, Required=false) はPR #253でmainへ反映済み。`CustomerImportLedger` は本HIGH schema PRで定義し、独立レビュー・承認後のschema適用まではSharePointリスト作成・権限設定を行わない。

既存のヘッダー評価では列C「氏名」は `Title` の候補だが、行の顧客性と個人/法人の命名規則は未確認である。住所・郵便番号・電話・携帯、契約/工事情報、担当の意味・粒度等も未決またはスキーマに未表現であり、機械的に転記しない。したがって、初回の書込対象・必須列・選択肢の対応はデータ責任者/POの承認済みクロスウォークがそろうまで **ゼロ列（dry-runのみ）** とする。列名や値域は原本・承認済み見出し定義と突合し、推定で列を割り当てない。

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

1. 取込元行を安定キーで `CustomerImportLedger` とCustomersV1へ照合し、`新規`、`更新`、`スキップ`、`要確認`、`削除候補`へ分類する。氏名だけで既存行を上書きしない。
2. 更新は承認済みクロスウォークの列に限定し、空欄で既存値を消さない（明示的クリアは個別承認）。CRM側で人が更新した項目とソース更新の優先順位を事前合意する。
3. ソースに見当たらない顧客は削除候補としてレポートするだけ。CustomersV1に削除フラグ列はないため、削除・無効化・Choice状態への代用をしない。候補を管理者が照合し、必要な無効化方式は別途決定する。
4. 既定はdry-runで、CustomersV1には一切書き込まない。`CustomerImportLedger` schemaが独立レビュー・承認後に実リストへ正式適用された場合だけ各行を `Action=dry-run` で記録し、本番承認後の成功時に同じ行を `Action=applied` へ更新する。出力/台帳はRunId、SourceRowKey、対象CustomerId、処理区分、匿名化エラーコード、件数に限り、氏名/住所/電話/自由記述を含めない。dry-run差分の承認後、バックアップ、書込承認、同一ファイル指紋の再確認を経て適用する。
5. `Action` は記録の実行状態 (`dry-run` / `applied`)、`PlannedAction` は行の処理区分 (`新規` / `更新` / `スキップ` / `削除候補`) とし、同じ列に混在させない。dry-runで作られた台帳行を本番適用成功時に更新する。適用失敗は `dry-run` のまま残し、失敗理由コードを個人情報なしで記録して再実行対象とする。

### 照合台帳仕様（HIGH schema contract）

| 列 | 型/意味 | ルール |
|---|---|---|
| `Id` | SharePoint標準の自動採番item ID | リスト組込列を使用。業務上の顧客キーには使わない。 |
| `LedgerId` | Text、必須・一意・索引済み台帳キー | `CIL-` + 32桁大文字16進。ペア一意制約が使えない環境のSharePoint行キー。 |
| `SourceRowKey` | Text、Excel行の一意識別子 | 顧客ID + 連番等の承認済み安定規則。行の並べ替えで変わらない。 |
| `SourceRunId` | Text、取込実行ID | 1回の実行で発行したUUIDまたは `日時+操作者` の一意値。全行で共通。 |
| `TargetCustomerId` | 必須 Lookup → `CustomersV1.CustomerId` | 台帳行の送信先を固定する。宛先顧客が確定しない行は台帳行を作成しない。 |
| `ExpectedPriorImportVersion` | Number | CustomersV1を書き込む前に読み取った期待版。更新の直前に必ず台帳へ永続化する。 |
| `ExpectedNextImportVersion` | Number | `ExpectedPriorImportVersion + 1`。pendingレコード作成時に計算して保存し、reconciliationの判定値にする。 |
| `TargetImportVersion` | Number | CustomersV1へ反映した版。applied確定時に保存し、CustomersV1.ImportVersionとの照合に使う。 |
| `PlannedAction` | Choice: 新規/更新/スキップ/削除候補 | 行に対する予定処理。 |
| `Action` | Choice: dry-run/pending/applied/failed/conflict/stale/rolled_back | dry-run差分記録後、本番処理開始前に`pending`、CustomersV1更新後に`applied`。ETag 412は`conflict`、より新しい版を検知した未確定行は`stale`、復旧は`rolled_back`。 |
| `ImportedAt` | DateTime | 台帳行を初回記録した時刻。dry-run記録時刻を保持し、適用時に上書きしない。 |
| `Notes` | Note | 合成データ/匿名化された処理メモ。自由記述の個人情報を含めない。 |

- `SourceRowKey` は同一論理Excel行を識別し、複数回の取込でも同じ値を使う。顧客IDがある場合はそのID、複数行を顧客に対応させる場合は顧客ID+安定した行内連番を用いる。行番号だけを使う場合は並替え/行挿入が識別子を変えるため、都度全件照合する。
- `SourceRunId` は1回の取込実行を識別し、開始時にUUIDまたは日時+操作者で発行する。台帳レコードの一意キーは `(SourceRowKey, SourceRunId)` ペアであり、`SourceRowKey` 単独では一意ではない。契約スキーマは単一列の一意制約のみ表現できるため、SharePoint側は必須かつ一意な`LedgerId`で行を識別し、アプリケーションは全ページを収集したペア照合とRunId単位の排他実行で同一ペアの重複を拒否する。作成前照合だけに依存せず、作成/更新入口で`validate_ledger_pair_uniqueness`を適用する。
- `TargetCustomerId` は台帳行作成前に承認済みの宛先へ解決する。対象Lookupが必須なため未確定の宛先では台帳行を作らない。同じペアの再試行では既存`TargetCustomerId`を保持し、`validate_ledger_destination_unchanged`が別顧客への変更を拒否する。
- 冪等性の対象は同一 `(SourceRowKey, SourceRunId)` の再試行のみ。同じペアの `Action=applied` はスキップする。同じSourceRowKeyでも異なるSourceRunIdなら新しい履歴行を作り、最新の承認済み差分を更新として適用できる（過去RunId横断の永久スキップは禁止）。中断した同一RunIdを再開するときだけ、そのRunIdで完了済みの行をスキップする。
- 同一ペアには台帳行を1つだけ持つ。pending/failed/conflict/staleから再開する場合は既存行を再利用し、新しいPrior/Nextを永続化してからActionをpendingに戻す（appliedは変更しない）。再試行ごとの履歴が必要ならAttempt履歴を別設計する。
- CustomersV1.ImportVersion (Number, Required=false) はPR #253で追加済み。初回作成はNULLから1、以降の更新ごとに現行値から+1とし、呼び出し側で初期値を扱う。CustomersV1への更新は `ImportVersion` と `RunId=SourceRunId` を同じ更新要求で保存する。成功した台帳の `applied` 行には `TargetImportVersion` として適用後版を記録し、どのRunIdがどの版を適用したか照合する。
- 実行手順はRunIdごとにdry-runを確認し、その承認後に同じRunIdを本番適用へ進める。中断RunIdは次回開始時に全件照合して再開または破棄/取消しを選ぶ。破棄する場合は影響のないpending台帳行を削除してから再実行し、新しいRunIdを発行する。
- 二段階書込は台帳pending記録→CustomersV1更新→台帳applied確定の順とする。pending作成前にCustomersV1の現行ImportVersionを読取り、`ExpectedPriorImportVersion=current`、`ExpectedNextImportVersion=current+1`、`TargetImportVersion=NULL`を台帳へ永続化する。これら期待値はCustomersV1更新より先に書き、適用後にのみTargetImportVersionへ実値を入れる。
- CustomersV1更新は読取時のSharePoint item ETagを `If-Match` ヘッダーに付ける楽観的ロックとする。`ImportVersion`がPriorのままであることを条件にNextへ進め、`RunId=SourceRunId`も同じ更新で保存する。競合更新はHTTP 412となり、台帳を`conflict`にして中断し、自動で古い値を上書きしない。
- 起動時のreconciliationでは対象SourceRunIdのpending行を全件読む。CustomersV1.ImportVersionがExpectedNextと一致し、かつCustomersV1.RunIdがそのSourceRunIdなら、CustomersV1更新済み/台帳更新失敗のクラッシュ窓と判定し、台帳をapplied、TargetImportVersion=ExpectedNextへ補正する。ExpectedPriorと一致し、対象RunIdの更新が行われていないことを確認した場合はfailedとして同ペアを再試行できる。現行版がExpectedNextより大きければstaleとし、顧客を再読込して新しい版を基準に期待値を作り直す。版だけがExpectedNextでもRunIdが異なる、版がPrior/Next以外、ETag/データが矛盾する場合は他更新との誤認を防ぐためconflictとして手動確認する。
- 複数SourceRunIdが同じ顧客を同時更新する場合、一方のみ旧ETagのIf-Matchに成功する。他方は412を受け、Action=conflictにして顧客を再読込する。データオーナー承認後、新しいExpectedPrior/ExpectedNextを記録してpendingへ戻し、最新差分を再適用する。SourceRunIdとペア一意性は維持する。再試行時の期待版変更履歴が必要な場合は別の試行番号/履歴列をschema PRで追加する。
- `ImportVersion`が意図した版を含むかの判断には、pending時に保存したExpectedPrior/ExpectedNext、現在のCustomersV1.ImportVersion、CustomersV1.RunIdを併用する。TargetImportVersionはapplied確定後の実績値なので、pending照合の期待値として使わない。RunIdだけで一致しない場合や他処理が後続更新した場合は自動でappliedにせず、RunId履歴とバックアップから管理者が突合する。
- ロールバックはバックアップまたは保存済み前バージョンからCustomersV1値とImportVersionを復元し、台帳を`rolled_back`へ遷移させる。復元後は再照合し、新規SourceRunIdを発行してクリーンな実行としてやり直す。実装で前版値を安全に復元できるまで、本番バッチは許可しない。
- 最低1年間保持する。以後は月次でSharePointアーカイブリストまたはアクセス制限付きExcelエクスポートへ退避し、件数/キー照合後に原本を削除する。保持期間・削除承認・アーカイブ権限はschema/運用決定で正式化する。
- 権限案: 管理者 Full、他役割 Read。作成/更新は管理者のみに制限し、一般利用者は閲覧のみ。別HIGH schema PRでリスト権限の継承解除/適用方式をレビューする。
- 代替の暫定案として、既存 `ActivityLogs` に `ActivityType=その他`、`Summary` に `CUSTOMER_IMPORT:SourceRowKey=X,RunId=Y,TargetCustomerId=Z,Action=A` 形式で記録できる。ただし既存必須列（CustomerId/ActivityDateTime/AssignedTo等）を満たし、ActivityLogs本来の営業活動を混在させない運用承認が前提。専用列/choice/権限/保持を持つCustomerImportLedgerを推奨し、ActivityLogs流用は暫定代替に限定する。

6. ActivityLogsには `CUSTOMER_IMPORT_*` の専用ActivityType契約がない。暫定流用を選ぶ場合も新Choice値を直接書かず、既存 `その他` を使い、必須列を満たす。専用台帳を正式化する場合は本PR外のHIGH schema変更とする。

## 7. M365内の境界

Power Queryは読取・変換・品質検査、PowerShell PnPは承認後のバッチ適用候補とし、Power Automateは現段階ではスコープ外（コネクタ/スロットル/再試行・重複防止を別途評価）とする。全方式で管理者のみが本番実行し、本人のEntra IDで監査可能にする。CustomerImportLedgerの作成・権限設定は将来の別HIGH schema PRで正式化し、本PRではListsの実作成/書込を行わない。Excel v3とListsの実接続・PnP・実テナント適用は未検証。本設計の承認は本番取込承認を意味しない。

## 参照

- [Excel見出しの既存評価](CUSTOMER_WORKBOOK_FIELD_MAPPING.md) / [Excel出力判断](EXCEL_EXPORT_DECISION.md)
- [顧客台帳・顧客別履歴の全体設計](CUSTOMER_RECORD_ARCHITECTURE.md)
- [Excel v3 Power Query](../dashboard/EXCEL_V3_POWERQUERY_DESIGN.md)
- [SharePointリスト定義](../../provisioning/schema/lists.json)
- [Salesforce移行ツール設計](../../tools/migration/README.md)（実データ保護・dry-run/手動突合の手順を参考。CustomersV1の仕様として流用しない）
