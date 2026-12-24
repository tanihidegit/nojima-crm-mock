# アフター管理「点検予定ボード」runbook

> 状態: **リポジトリ定義のみ（テナント未適用）**。竣工年月日列の新設と flow05 の廃止統合を含む。スキーマ・ビュー定義・フロー定義 JSON は作成済み。SharePoint 実テナントへの列追加、フローのインポート、ボードビュー作成は未実施で、実テナントでの挙動は未確認。
> 関連: [定期点検リマインド設計（PropertyInspection 版）](property_inspection_reminder.md)、[アフター管理運用フロー設計](afterservice_workflow_design.md)、フロー定義 `docs/notifications/flows/flow06_inspection_schedule_generate.json`。

## 1. 成果物

| 区分 | 内容 |
|---|---|
| スキーマ | `AfterService.InspectionClass`（表示名「点検区分」, Choice, indexed, 任意）。選択肢順: 1ヶ月点検 / 1年点検 / 2年点検 / 10年点検 / 20年点検 |
| ビュー | `点検予定ボード`（board, groupBy=`InspectionClass`, filter `Category = 定期点検`）。カード書式 `provisioning/views/view_formatting/AfterService.InspectionBoard.board.json`（タイトル・顧客ID・物件ID・対応予定・対応状況） |
| フロー | `CRM - 点検予定自動生成`（`flow06_inspection_schedule_generate.json`、参考定義・未インポート） |

既存の `定期点検予定`（リスト表示）ビューは削除せず残し、ボードを別ビューとして追加している（非破壊）。

## 2. オーナー承認済みの決定事項

1. **`Properties.CompletionDate`（竣工年月日・DateTime・任意）を新設**した（`lists.json` の `Properties` 末尾に追加、サンプル CSV・契約 JSON・テスト更新済み）。サンプルデータの値は空欄（日付を推測で埋めない）。実データ（803 件）の投入は別作業。
2. **旧 flow05（`PropertyInspection` 版）は廃止し本フロー（flow06）へ統合**した。`flow05_inspection_reminder.json` は削除、`property_inspection_reminder.md` は deprecated と明記。`PropertyInspection` リスト自体は削除していない（既存データ・Power Apps タブ用）。
3. **点検区分の選択肢**は依頼どおり（1ヶ月/1年/2年/10年/20年）。`PropertyInspection.InspectionType` とは別列で相互変換はしていない。
4. **既存 6 フロー**の定義はこのリポジトリに無くテナント側のみに存在するため、競合を静的に確認できていない。設計上の配慮は §4。

## 3. フロー仕様（flow06）

- トリガー: `Properties` の作成または更新（SharePoint「項目が作成または変更されたとき」、同時実行 1）。トリガー条件で `CompletionDate`（竣工年月日）が設定済み（1900 年以降）の物件のみ通す。
- 起算日: `CompletionDate`（JST の日付に変換）。点検日 = `addToTime(起算日, N, 'Month')`（月末は月末側へ丸め。例: 1/31 + 1ヶ月 = 2/28）。

| 点検区分 | 月数 |
|---|---|
| 1ヶ月点検 | 1 |
| 1年点検 | 12 |
| 2年点検 | 24 |
| 10年点検 | 120 |
| 20年点検 | 240 |

- トリガー条件: `CompletionDate` が非空、かつ JST 変換後の年が 1900 以上（`coalesce` で空欄時もエラーにならない式。条件は `{"expression": ...}` 形式）。
- 本処理は `Scope_Main`。`Foreach`/`Scope` 内では `Terminate` が使えない／後続通知がスキップされるため、`PropertyId`・`CustomerCode`・`ID` の欠損やリトライ上限（3 回）超過の未作成は配列変数 `varErrors` に追記するのみとし、`Scope_Main` 直後のトップレベル `Condition_FailureOrErrors`（Scope_Main が成功以外、または `varErrors` が非空）で所有者へメール通知（エラー内容を含む）し `Terminate(Failed)` する（サイレント成功しない）。
- 各区分で `AfterService` を `PropertyCode eq 物件ID and InspectionClass eq 区分` で検索し、無ければ作成する（重複防止。物件ID は OData 用にシングルクォートをエスケープ）。
- 作成値: `Title` = `{物件タイトル} {点検区分}` / `Category` = 定期点検 / `InspectionClass` / `CustomerCode`（物件から）/ `PropertyCode` = 物件ID / `Property`(Lookup, 書込は `item/PropertyId`) = 物件アイテム ID / `Customer`(Lookup, 書込は `item/CustomerId`) = 物件の顧客 Lookup ID（非空時のみ）/ `ScheduledOn` = 点検日 / `Status` = 未対応 / `IsBillable` = 無償 / `ReceivedOn` = 実行日(JST) / `Summary` = `{Title}（自動生成）`（`ReceivedOn`・`Summary`・`IsBillable` は `lists.json` で必須のため設定）。
- `AfterServiceId` 採番: `AS-` + 4 桁連番（9,999 超は `AS-10000` と桁が増える）。文字列ソート・`startswith` フィルターは使わず（辞書順破綻・5,000 件閾値回避）、索引付きの `ID desc` 先頭 1 件の番号 + 1 + リトライ回数で採番し、一意制約違反時は番号をずらして最大 3 回リトライ（`lists.json` の `autoNumber.retryLimit` と同じ。ループ並列度 1・トリガー同時実行 1 で競合を避ける）。
- パラメータ `skipPastMilestones`（既定 `false`）: `true` にすると点検日が今日より前のマイルストーンを生成しない。

## 4. 既存フローとの競合回避

- 本フローは `Properties` を**更新しない**（読取のみ）ため、築年帯フローが `Properties` を更新して本フローを再起動しても、重複確認により `AfterService` は増えない（冪等）。
- `AfterService` へ作成する際、`CompletedOn`・期限超過に関わる列は設定しない。完了日・期限超過の既存フローは作成イベントで反応する可能性があるため、**インポート前にテナントの該当 2 フローのトリガー条件を確認すること**（要確認）。
- 点検日が過去になる物件（竣工が古い物件）では、作成直後から期限超過扱いになる可能性がある。803 件規模の初回一括では `skipPastMilestones = true` での運用を推奨する（最大 4,015 件の自動生成を避けられる）。

## 5. 実検証環境の読み取り専用事前確認ゲート（手順 0 の前に必須）

実テナントは**読み取りのみ**で次を確認し、差異があれば適用を止めてオーナーへ報告する（変更操作はこのゲート通過後）。

1. `Properties` の既存列: `CompletionDate` の有無・型（DateTime）・日付のみ（DateOnly）設定の有無。既に存在する場合は型・設定が本定義と一致するか確認し、勝手に再作成しない。
2. `AfterService.Status` の実選択肢: 実検証環境は 5 段階構成の可能性があり、`lists.json` は 6 段階（未対応 / 調査中 / 手配中 / 対応中 / 完了 / クローズ）。差異を確認し、フローが設定する初期値 `未対応` が実環境の選択肢に存在することを確認する（無ければフロー定義の値を実環境に合わせる）。
3. 実リスト名・URL: `/Lists/List`（Properties 側の実体）・`/Lists/AfterService` が runbook / フロー定義のプレースホルダー（`<tenant>`・`<sandbox-site>`・リスト名）と一致するか確認し、差し替える。

## 6. テナント適用手順（未実施・PM/オーナー承認後）

0. `Properties` に列「竣工年月日」(`CompletionDate`, 日付のみ) を追加する。
1. `AfterService` に列「点検区分」(`InspectionClass`, Choice, インデックス付き, 選択肢は §1 の順) を追加する。サイト: `nojimak.sharepoint.com/sites/nojima-crm-sandbox`、リスト `/Lists/AfterService/`。
2. 「点検予定ボード」ビューを作成する: ボードビュー、グループ化=点検区分、フィルター 種別 = 定期点検、カード項目 = タイトル・顧客ID(文字列)・物件ID(文字列)・対応予定日・対応状況。必要なら `AfterService.InspectionBoard.board.json` をカード書式として貼り付ける。
3. flow06 をインポートし、接続・サイト URL を設定。まず `skipPastMilestones = true` と対象 1 物件でテストし、§7 を確認してから有効化する。

### ボード運用上の注意

- `点検予定ボード` は `rowLimit: 100` のため、100 件を超えるとボードに表示されない（803 物件 × 5 区分 = 最大 4,015 件）。件数が多い間は期間・担当・状況でフィルターするか、完了済みレコードを除外する運用とする。
- ビュー定義は `Category = 定期点検` のみで、`完了` / `クローズ` を除外していない。完了済みを隠したい場合は運用でフィルターを追加する（既定は非破壊で追加していない）。

## 7. 受入確認

- [ ] 竣工年月日が設定された物件を 1 件作成すると、5 件の `AfterService`（`定期点検`）が `AS-` 連番で作成される。
- [ ] 同じ物件を更新しても件数が増えない。
- [ ] ボードに 1ヶ月→1年→2年→10年→20年の順でレーンが並ぶ。
- [ ] 既存 6 フローがエラーなく動作し続ける。
