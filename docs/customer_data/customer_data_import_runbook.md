# 顧客データ.xlsx → CustomersV1 インポート運用手順

**状態:** 設計案。実環境接続・実データ処理・Lists書込は未実施で、本書のみでは実行を許可しない。
**実行者:** Microsoft 365 / SharePoint 管理者のみ。業務責任者・データオーナーが対象範囲とdry-run差分を承認する。

## 0. 開始条件

新規顧客の画面表示IDは `C1031` から連番で採番する。採番・タイトルの正本は [業務ID採番・タイトル表記ルール](../conventions/business_id_naming.md) を参照する。不明な採番・表記があれば適用を止めてオーナーに確認する。

- 最新承認済みクロスウォーク、列契約、ID規則、既存データとの突合基準がある。
- 実行対象の環境・List・サイト・所有者・変更窓・停止連絡先を確認し、管理者が本番実行を個別承認している。
- テスト計画の必須項目、隔離sandbox検証、権限/接続/復旧リハーサルが合格している。
- 実データを通常端末やPRへ複製せず、指定されたアクセス制限付き保管場所を使用する。

条件が不足する場合は停止し、dry-run出力も含めてデータ責任者へ確認する。

## 1. SharePointバックアップ

1. 対象サイト/Listの正式なURL、内部名 `CustomersV1`、件数、取得時刻を二者で確認する。
2. SharePointのListデータを管理者権限でCSVエクスポートし、UTF-8等の文字コード、列見出し、Choice/日付値、全件取得とページングを検証する。CSVは復旧可能な全列・不変ID・既存SharePoint item ID・顧客IDを含める。ビュー表示だけの部分エクスポートはバックアップとみなさない。
3. 制限付き保管領域に保存し、アクセス権、作成者、時刻、件数、保管期限、復元責任者を記録する。ファイル名/ログに顧客名等を付けない。
4. 別の検証用List/隔離領域に復元テストし、件数、キー一意性、文字コード、Choice、日付を照合する。復元可能性が確認できなければ進めない。

## 2. dry-run → 確認 → 本番

**PR #263 実装補足（本節の旧一般案より優先）**: CustomerImportLedger の TargetCustomerId は PR #260 の必須 Lookup であり、Graph では TargetCustomerIdLookupId に数値 item.id を設定する。新規顧客は先に CustomersV1 へ作成し、その後に Lookup を含む pending 台帳を作る。作成間のクラッシュは同じ CustomerId と RunId で再開する。既存顧客更新は pending 記録を先行する。どの処理でも pending の409や期待Priorのままの状態を自動で failed に戻さず、同時実行との区別ができない場合は停止する。stale 再開時の期待版は現行 CustomersV1.ImportVersion から再計算し、PATCH 後は最新 ETag を再取得する。conflict と未解決 pending は自動再利用しない。ロールバックは pending/conflict が残る RunId で停止し、既存顧客を個別復元する。新規顧客の一括自動削除はしない。

1. 原本の更新日時・シート名・ファイル版を確認し、承認された入力場所から読み取り専用で取得する。見出しと行数だけを承認済み契約に照合する。仕様外変更があれば停止。
2. 管理者がdry-runを実行し、Excel入力件数、作成/更新/スキップ/要確認/削除候補/エラー件数を集計する。現行リポジトリに永続台帳adapterはなく、この処理は未実装である。複数runner間のpair lockとretry時のTargetCustomerId固定も実行時には保証されない。adapter/分散排他の別HIGH統合後は、必須のSourceRunId・SourceRowKey・TargetCustomerId・PlannedActionを記録し、作成/更新境界で全ページのペア照合と宛先不変性検査を行う。出力に個人値がないことを確認する。
3. データオーナーが対象件数、差分分類、隔離エラー、更新列、削除候補（削除せず候補扱いであること）を承認する。重複候補は個別に人が判断する。件数差や不明値があれば修正後に最初からdry-runする。
4. 適用開始前に、前回の未完了SourceRunIdについてCustomerImportLedgerの`pending`行を全件読み、保存済み`ExpectedPriorImportVersion`/`ExpectedNextImportVersion`、現在のCustomersV1.ImportVersionとRunIdを照合する。現在版=ExpectedNextかつCustomersV1.RunId=SourceRunIdなら台帳更新だけ失敗したクラッシュ窓なので、台帳を`applied`へ補正し`TargetImportVersion=ExpectedNext`にする。現在版=ExpectedPriorで未反映が確定なら`failed`として同ペアを再試行する。現在版>ExpectedNextなら`stale`として最新値を読み直し、新しい期待版で台帳を更新してから再試行する。版がExpectedNextでもRunIdが異なる等、矛盾する状態は`conflict`として停止し、手動照合する。
5. バックアップ復元可能性、承認済みRunId、入力ファイル指紋、Listの直前状態を再確認する。承認された同一入力版・同一差分のみ適用する。中断したRunIdは同じRunIdで再開するか、影響を照合の上で破棄し、新しいRunIdを発行する。
6. 各顧客について、CustomersV1を読んで現在版とETagを取得する。台帳へ先に`Action=pending`、`ExpectedPriorImportVersion=current`、`ExpectedNextImportVersion=current+1`、`TargetImportVersion=NULL`を書き込む。その後SharePoint REST更新に`If-Match: <読取ETag>`を付け、顧客値・次のImportVersion・`RunId=SourceRunId`を1回で更新する。成功したら台帳を`applied`へ昇格し、TargetImportVersionへ実際に書き込まれた版を記録する。同一`(SourceRowKey, SourceRunId)`で既に`applied`ならスキップする。同じSourceRowKeyの新しいRunIdは更新候補として判定する。
7. ETag If-Matchが412を返した場合は既存台帳行を`conflict`へ変更して旧データを上書きしない。対象顧客を再読込して現在版とETagを再評価し、新しいExpectedPrior/ExpectedNextを同じペア行へ永続化してからActionをpendingに戻し、同じSourceRunId/SourceRowKeyの処理を再試行する。CustomersV1更新後に台帳applied更新が失敗した場合もExpectedNext/現在版/RunIdでreconciliationする。CustomersV1への反映がないと確認できた場合は同じペア行をfailedとして再利用し、期待版を更新して再試行する。部分反映/競合/判断不能なら停止する。差分がdry-run時と違えば再承認を得る。
8. 適用後に総件数、追加/更新数、一意キー、ImportVersion、Choice値、更新列、エラー件数を事前差分と照合し、管理者とデータオーナーが結果を記録する。

## 3. 問題発生時の停止・ロールバック

1. エラーが連続する、件数/キーが想定外、個人値がログへ漏れる、対象外列が変わる場合は即時停止する。後続バッチ/再試行を無効化し、RunIdと最終成功/失敗件数だけを安全な監査記録へ残す。
2. データオーナー/管理者へ連絡し、影響件数と対象キーをアクセス制限下で特定する。
3. 事前バックアップまたは保存済み前バージョンを使って対象値とImportVersionを復元し、台帳の該当行を`rolled_back`にする。単純なCSV再インポートでitem ID、Lookup、作成者/更新者、書式が変わる場合は完全なロールバックとみなさない。更新前値と版を復元できないバッチは本番実行を開始しない。
4. 復元後に件数、CustomerId一意性、ImportVersion、変更前との差分を照合し、責任者が復旧を確認する。再実行時は新しいSourceRunIdを発行する。原因と再発防止を記録し、修正・再dry-run・再承認まで再実行しない。

## 4. 権限、監査、終了処理

- 実行はSharePoint/M365管理者のみ。最小権限の管理者アカウントを用い、本人ID、対象環境/List、RunId、開始/終了時刻、操作件数、承認記録を監査する。
- 一時ファイル、エクスポート、差分詳細は指定保管領域に限定し、承認済み保持期限後に安全に消去する。PR/Issue/チャットや一般ログには実顧客値を記載しない。
- schemaに `CUSTOMER_IMPORT_*` 用ActivityLogsイベント契約はない。既存選択肢にない値を直接書かない。監査方式は実装前に別途承認された方式に従う。
- CustomerImportLedgerのschema/contractはPR #260で確定済み。2026-12-28 の HIGH スキーマ拡張で既存 11 列（既存 44 行および必須 Lookup `TargetCustomerId`）を無変更のまま維持しつつ、`SourceSystem` / `SourceDigest` / 件数 6 列 / `RunResult` / `RunExecutedAt` / `ErrorSummary` の任意 11 列を PII 非出力契約で追加した。Salesforce 取込および `SF-IMPORT-20261228` 後追いバックフィル計画・冪等性・重複候補保留ルールは [`salesforce_migration_runbook.md`](../flows/salesforce_migration_runbook.md) §7 を参照する。保持期間と権限は運用ガバナンスで確定し、実リストへ適用する。案は最低1年間保持し、その後月次でアクセス制限付き領域へ退避・照合してから削除、管理者Full・他役割Readとする。
- 既存の `customer_import` ハーネスは永続adapterに結線されていない。PR #263の `sp_staged_apply.py` は別のゲート付きGraph CLIであり、本runbookの汎用手順だけで実環境への接続・適用を許可しない。新規顧客の必須Lookupを満たす作成順、未解決pendingの停止、ETag・宛先確認は本節冒頭のPR #263補足を適用し、古い一般手順より優先する。複数の独立runnerをまたぐ分散排他方式、台帳の保持・アーカイブ・権限実設定は別途確認・承認する。ActivityLogsを照合台帳の代用にしない。
- この設計は本番実行・テナント権限変更・削除/統合・個人情報の新規保存を承認するものではない。
