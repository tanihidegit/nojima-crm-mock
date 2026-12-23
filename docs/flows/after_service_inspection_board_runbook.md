# アフター管理「点検予定ボード」runbook

> 状態: **リポジトリ定義のみ（テナント未適用）**。スキーマ・ビュー定義・フロー定義 JSON は作成済み。SharePoint 実テナントへの列追加、フローのインポート、ボードビュー作成は未実施で、実テナントでの挙動は未確認。
> 関連: [定期点検リマインド設計（PropertyInspection 版）](property_inspection_reminder.md)、[アフター管理運用フロー設計](afterservice_workflow_design.md)、フロー定義 `docs/notifications/flows/flow06_inspection_schedule_generate.json`。

## 1. 成果物

| 区分 | 内容 |
|---|---|
| スキーマ | `AfterService.InspectionClass`（表示名「点検区分」, Choice, indexed, 任意）。選択肢順: 1ヶ月点検 / 1年点検 / 2年点検 / 10年点検 / 20年点検 |
| ビュー | `点検予定ボード`（board, groupBy=`InspectionClass`, filter `Category = 定期点検`）。カード書式 `provisioning/views/view_formatting/AfterService.InspectionBoard.board.json`（タイトル・顧客ID・物件ID・対応予定・対応状況） |
| フロー | `CRM - 点検予定自動生成`（`flow06_inspection_schedule_generate.json`、参考定義・未インポート） |

既存の `定期点検予定`（リスト表示）ビューは削除せず残し、ボードを別ビューとして追加している（非破壊）。

## 2. 事前確認の結果（要オーナー判断）

1. **竣工年月日の列はどのリストにも存在しない**。`Properties` には年のみの `BuiltYear`（築年）しかなく、`CustomersV1` にも無い。`docs/flows/property_inspection_reminder.md` G1 の決定（`CompletionDate` は追加しない）に従い、本フローは起算日を `BuiltYear` の `YYYY-01-01` とした。日付精度が必要なら `Properties` へ日付列を追加する別 PR（HIGH 領域）が先に必要。フロー内の `Init_baseDate` 1 箇所を差し替えるだけで対応できる。
2. **既存の `PropertyInspection` 版フロー（flow05・`IN-XXXX`）と点検予定の保管先が重複する**。本タスクは `AfterService`（`AS-XXXX`）へ生成する指示のため flow06 として別定義にしたが、両方を有効化すると同じ点検が二重管理になる。どちらを正とするか決定してから有効化すること。
3. **点検区分の選択肢**は依頼どおり（1ヶ月/1年/2年/10年/20年）。`PropertyInspection.InspectionType`（`12ヶ月点検` 等）とは別列・別値であり、相互変換はしていない。
4. **既存 6 フロー**（築年帯・契約済フラグ・契約日・完了日・期限超過）の定義はこのリポジトリに無く、テナント側のみに存在するため競合を静的に確認できていない。確認できた範囲の設計上の配慮は §4。

## 3. フロー仕様（flow06）

- トリガー: `Properties` の作成または更新（SharePoint「項目が作成または変更されたとき」、同時実行 1）。トリガー条件で `BuiltYear` が 1900 以上の物件のみ通す。
- 起算日: `BuiltYear-01-01`。点検日 = `addToTime(起算日, N, 'Month')`。

| 点検区分 | 月数 |
|---|---|
| 1ヶ月点検 | 1 |
| 1年点検 | 12 |
| 2年点検 | 24 |
| 10年点検 | 120 |
| 20年点検 | 240 |

- 各区分で `AfterService` を `PropertyCode eq 物件ID and InspectionClass eq 区分` で検索し、無ければ作成する（重複防止）。
- 作成値: `Title` = `{物件タイトル} {点検区分}` / `Category` = 定期点検 / `InspectionClass` / `CustomerCode`（物件から）/ `PropertyCode` = 物件ID / `ScheduledOn` = 点検日 / `Status` = 未対応 / `IsBillable` = 無償 / `ReceivedOn` = 実行日(JST) / `Summary` = `{Title}（自動生成）`（`ReceivedOn`・`Summary`・`IsBillable` は `lists.json` で必須のため設定）。
- `AfterServiceId` 採番: `AS-` + 4 桁連番。既存最大値 +1 を取得して作成し、失敗時は最大 3 回リトライ（`lists.json` の `autoNumber.retryLimit` と同じ。ループ並列度 1・トリガー同時実行 1 で競合を避ける）。
- パラメータ `skipPastMilestones`（既定 `false`）: `true` にすると点検日が今日より前のマイルストーンを生成しない。

## 4. 既存フローとの競合回避

- 本フローは `Properties` を**更新しない**（読取のみ）ため、築年帯フローが `Properties` を更新して本フローを再起動しても、重複確認により `AfterService` は増えない（冪等）。
- `AfterService` へ作成する際、`CompletedOn`・期限超過に関わる列は設定しない。完了日・期限超過の既存フローは作成イベントで反応する可能性があるため、**インポート前にテナントの該当 2 フローのトリガー条件を確認すること**（要確認）。
- 点検日が過去になる物件（築年が古い物件）では、作成直後から期限超過扱いになる可能性がある。803 件規模の初回一括では `skipPastMilestones = true` での運用を推奨する（最大 4,015 件の自動生成を避けられる）。

## 5. テナント適用手順（未実施・PM/オーナー承認後）

1. `AfterService` に列「点検区分」(`InspectionClass`, Choice, インデックス付き, 選択肢は §1 の順) を追加する。サイト: `nojimak.sharepoint.com/sites/nojima-crm-sandbox`、リスト `/Lists/AfterService/`。
2. 「点検予定ボード」ビューを作成する: ボードビュー、グループ化=点検区分、フィルター 種別 = 定期点検、カード項目 = タイトル・顧客ID(文字列)・物件ID(文字列)・対応予定日・対応状況。必要なら `AfterService.InspectionBoard.board.json` をカード書式として貼り付ける。
3. flow06 をインポートし、接続・サイト URL を設定。まず `skipPastMilestones = true` と対象 1 物件でテストし、§6 を確認してから有効化する。

## 6. 受入確認

- [ ] 竣工（築）年が設定された物件を 1 件作成すると、5 件の `AfterService`（`定期点検`）が `AS-` 連番で作成される。
- [ ] 同じ物件を更新しても件数が増えない。
- [ ] ボードに 1ヶ月→1年→2年→10年→20年の順でレーンが並ぶ。
- [ ] 既存 6 フローがエラーなく動作し続ける。
