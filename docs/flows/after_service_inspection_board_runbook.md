# アフター管理「点検予定ボード」runbook

> 状態: **検証専用のリポジトリ定義（Flow は未インポート・オフ運用）**。2026-12-26 に接続参照を `nojima-crm-sandbox` 用へ固定し、全件数値 suffix 採番と 409 再試行を是正した。SharePoint 実テナントへの列追加、Flow のインポート、有効化、既存データ更新は未実施であり、本番環境には接続しない。
> 関連: [定期点検リマインド設計（PropertyInspection 版）](property_inspection_reminder.md)、[アフター管理運用フロー設計](afterservice_workflow_design.md)、フロー定義 `docs/notifications/flows/flow06_inspection_schedule_generate.json`。

## 1. 成果物

| 区分 | 内容 |
|---|---|
| スキーマ | `AfterService.InspectionClass`（表示名「点検区分」, Choice, indexed, 任意）。選択肢順: 1ヶ月点検 / 1年点検 / 2年点検 / 10年点検 / 20年点検 |
| ビュー | `点検予定ボード`（board, groupBy=`InspectionClass`, filter `Category = 定期点検`）。カード書式 `provisioning/views/view_formatting/AfterService.InspectionBoard.board.json`（タイトル・顧客ID・物件ID・対応予定・対応状況） |
| スキーマ（完了チェック） | `AfterService.InspectionCompleted`（表示名「点検完了」, Boolean(はい/いいえ), 既定 いいえ, indexed）。点検を実施したら担当者がチェックする。flow06 は新規生成時に `false` をセットする |
| ビュー（未実施点検） | `未実施点検`（リスト, 昇順=対応予定日）。条件: `種別 = 定期点検` AND `対応予定日 < 今日` AND (`点検完了 = いいえ` OR 未設定) AND 対応状況が完了系でない。表示: タイトル・顧客ID・物件ID・点検区分・対応予定日・対応状況。古い未実施が上に並ぶ。(いいえ OR 未設定) を表現するため CAML は spec に verbatim 指定 |
| フロー | `CRM - 点検予定自動生成`（`flow06_inspection_schedule_generate.json`、参考定義・未インポート） |

点検日は `Properties.CompletionDate` からの月数加算（1 / 12 / 24 / 120 / 240 ヶ月, `addToTime(..., 'Month')`）で算出する。ボードのレーン順は `InspectionClass` の Choice 順（1ヶ月→1年→2年→10年→20年）で、「1ヶ月点検」は Choice に含まれる。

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
- `AfterServiceId` 採番: `AS-` + 4 桁連番（9,999 超は `AS-10000` と桁が増える）。`AfterServiceId` をページング付きで全件読取り、`AS-` に続く数値 suffix のみを整数として最大化する。文字列ソート・SharePoint item ID 順・手動の試行回数加算は使わない。一意制約の HTTP 409 のみ、候補を再読取して**初回 + 最大3回**（最大4作成試行）まで再試行する。409 以外、Lookup/Code 不一致、ID空欄は fail-closed で作成しない（`lists.json` の `autoNumber.retryLimit` と同じ。ループ並列度 1・トリガー同時実行 1で競合を抑制）。
- パラメータ `skipPastMilestones`（**既定 `true`**・オーナー推奨）: 点検日が今日より前のマイルストーンを生成しない。`false` にすると過去分も生成し、翌朝の期限超過フローで一斉に期限超過化されるため実機導入では使わない。

## 4. 既存フローとの競合回避

- 本フローは `Properties` を**更新しない**（読取のみ）ため、築年帯フローが `Properties` を更新して本フローを再起動しても、重複確認により `AfterService` は増えない（冪等）。
- `AfterService` へ作成する際、`CompletedOn`・期限超過に関わる列は設定しない。完了日・期限超過の既存フローは作成イベントで反応する可能性があるため、**インポート前にテナントの該当 2 フローのトリガー条件を確認すること**（要確認）。
- 点検日が過去になる物件（竣工が古い物件）では、作成直後から期限超過扱いになる可能性がある。既定の `skipPastMilestones = true` で運用する（実機 861 件では将来分 795 件のみ生成し、過去分 3,510 件は生成しない。2026-12-24 時点の試算）。

## 5. 実検証環境の読み取り専用事前確認ゲート（手順 0 の前に必須）

実テナントは**読み取りのみ**で次を確認し、差異があれば適用を止めてオーナーへ報告する（変更操作はこのゲート通過後）。

1. `Properties` の既存列: `CompletionDate` の有無・型（DateTime）・日付のみ（DateOnly）設定の有無。既に存在する場合は型・設定が本定義と一致するか確認し、勝手に再作成しない。
2. `AfterService.Status` の実選択肢: 実検証環境は 5 段階構成の可能性があり、`lists.json` は 6 段階（未対応 / 調査中 / 手配中 / 対応中 / 完了 / クローズ）。差異を確認し、フローが設定する初期値 `未対応` が実環境の選択肢に存在することを確認する（無ければフロー定義の値を実環境に合わせる）。
3. 実リスト名・URL（2026-12-24 確認済み: §6.1 の対応表）: `/Lists/List`（Properties 側の実体）・`/Lists/AfterService` が runbook / フロー定義のプレースホルダー（`<tenant>`・`<sandbox-site>`・リスト名）と一致するか確認し、差し替える。

## 6. テナント適用手順（未実施・PM/オーナー承認後）

> 2026-12-24 の読み取り専用事前確認ゲートの結果を反映済み（総合判定: 条件付き）。

### 6.1 実機との対応表・差異（確認済み）

| 項目 | 実機 | リポジトリ/フロー定義 |
|---|---|---|
| サイト | `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` | `dataset` はプレースホルダー（導入時に置換） |
| 物件 `Properties` | 表示名 `物件` / URL `/Lists/List` / GUID `274d16a4-25c7-426c-9df6-236f291cb48e` | トリガー `table` を GUID（または表示名）へ置換 |
| アフター管理 `AfterService` | 表示名 `アフター管理` / URL `/Lists/AfterService` / GUID `6d279634-c169-4acd-9e54-212dd861bd5a` | `Get_items`/`PostItem` の `table` を GUID（または表示名）へ置換 |
| `AfterService.Status` | **5 段階**: `未対応` / `返事待ち（見積り提示済）` / `手配済み（工事中、手配中）` / `完了（入金済）` / `期限超過`（既定 `未対応`） | `lists.json` は 6 段階（未対応/調査中/手配中/対応中/完了/クローズ）で**乖離あり**。flow06 の初期値 `未対応` は実機にも存在するため整合。**完了値は `完了（入金済）`**（旧記述の「完了/クローズ」は誤り） |
| `Properties.BuiltAgeBand` | 現行 8 区分（`1ヶ月点検` / `1年点検` / `2年点検` / `10年点検` / `20年点検` / `20年以上` / `未実施` / `要望なし`） | `lists.json`（PR #339/#340）と実機 Choice 定義は一致。ただし 2026-12-29 監査時点で実データに旧値 689 件が残存。詳細は [built_age_band_flow_remediation_runbook.md](built_age_band_flow_remediation_runbook.md) |

- `lists.json` の `AfterService.Status` の実機同期は HIGH 領域のため**本変更では行わない**（別 PR で独立 HIGH レビュー付きで実施）。既存ビュー `定期点検予定` の ViewQuery も旧 6 段階を参照しており、実機の新 Status を抽出できない（本変更の対象外）。

### 6.2 前提条件（flow06 有効化前に完了していること）

1. **築年帯フロー 3 本の停止・是正（Phase 0）が完了**している（`物件_築年帯自動設定` は 45,365 回後に停止済み、`物件 築年帯自動振り分け` は累計 42,261 回超で `ExecutionThrottling` 警告中、`物件 築年帯年次更新` は次回 2027-01-01 00:05 JST に差分なし全件更新予定。詳細手順と置換案 `flow09`/`flow10` は [built_age_band_flow_remediation_runbook.md](built_age_band_flow_remediation_runbook.md) を参照）。未是正のまま運用すると `flow06` が連鎖発火する。
2. 既存フロー `アフター管理_点検予定日超過_期限超過自動設定` の `$filter` が `Status ne '期限超過' and Status ne '完了（入金済）'` に修正済みである（旧 `完了`/`クローズ` 除外では完了済み案件が翌朝 `期限超過` に上書きされる）。
3. `skipPastMilestones=true`（既定）で運用する。実機 861 件の竣工日からは将来分 **795 件**（1ヶ月・1年点検 0、2年 3、10年 271、20年 521）のみ生成され、過去分 3,510 件は生成しない（2026-12-24 基準の試算）。
4. 既存テストレコード `AS-9001`（`ID=12`）が残存するため、flow06 の採番（`ID desc` 先頭 + 1）は **`AS-9002` から開始**する（`AS-0001` にはならない）。許容する前提で運用する。
5. `shared_sharepointonline` / `shared_office365` は検証環境の埋込み接続参照へ固定している。接続 ID と sandbox URL は `flow06_inspection_schedule_generate.json` で静的検査する。Flow は未インポートのため、本番接続への置換・本番公開・権限変更は行わない。
6. 物件 `築年帯年次更新`（次回 2027-01-01 00:05 JST）は差分なしで全件更新するため、有効化後は flow06 が一斉起動する（冪等で重複作成はしないが API コールが集中する）。

### 6.3 実適用手順（Phase 2・PO 承認後・非破壊）

**手順 0（スキップ・再作成厳禁）**: `Properties.CompletionDate`（竣工年月日）は**実機に作成済み**（DateOnly・任意・非索引、1,027 件中 861 件投入済み。内部名・型は本定義と一致）。列の追加・再作成・型変更は行わない。

**手順 1: `AfterService.InspectionClass` 列追加**
- 実機 `アフター管理`（`/Lists/AfterService`）に「点検区分」(`InspectionClass`, Choice, インデックス付き, 任意, 選択肢は §1 の順) を追加。
- 確認項目: 内部名が `InspectionClass`、5 選択肢の順序、インデックス列数 9/20（現状 8）、既存 1 件に影響がない。

**手順 1b: `AfterService.InspectionCompleted` 列追加（手順 1 の後）**
- 「点検完了」(`InspectionCompleted`, はい/いいえ, 既定 いいえ, インデックス付き) を追加。既存行は未設定(null)となるため、`未実施点検` は「いいえ OR 未設定」で判定する。インデックス列数は手順 1 の後 +1 になる点を事前確認すること。

**手順 2: 「点検予定ボード」ビュー作成**
- ボードビュー、グループ化=点検区分、フィルター 種別 = 定期点検、カード項目 = タイトル・顧客ID(文字列)・物件ID(文字列)・対応予定日・対応状況。`AfterService.InspectionBoard.board.json` をカード書式として適用。`rowLimit` は **1000**（§ボード運用上の注意）。
- 確認項目: 既存ビュー（`すべてのアイテム` / `定期点検予定` / `アフター対応ボード`）に変更がない、既定ビューが変わっていない、レーンが 1ヶ月→20年の順。

**手順 3: flow06 をオフでインポート → 接続設定 → 1 物件テスト → 本有効化**
1. §6.2 の前提をすべて確認する。
2. **オフ状態**でインポートし、接続（SharePoint・Office 365 Outlook）、`dataset`（サイト URL）、`table`（§6.1 の GUID）、失敗通知の宛先を設定。`skipPastMilestones=true` を確認。
3. **Lookup 書込の実ペイロード確認**: `item/PropertyId` / `item/CustomerId` は実機コネクタの動的スキーマで `item/Property#Id` / `item/Customer#Id` になる可能性がある。インポート後に 1 件テストで実ペイロードを確認し、必要ならデザイナーで再マッピングする（式は現行のまま）。トリガー側の Customer Lookup 取得値（`body/Customer/Id` 等）も併せて確認。
4. テスト用 1 物件のみで実行し、確認: 将来分のみ作成される・`AS-` 連番（`AS-9002` 起点）・`Property`/`Customer` Lookup 値・同一物件の再更新で件数が増えない（冪等）・既存フローがエラーなく動作。
5. 問題なければ本有効化し、有効化後の初回周回（5 分間隔）で想定件数（795 件前後）に収まることを確認する。

**手順 3: 「未実施点検」ビュー作成**（手順 1b の後）
- リスト形式。フィルターは §1 のとおり（CAML は `provisioning/views/views.json` の `未実施点検` を参照）。並び順=対応予定日 昇順。
- 対応状況の除外値: リポジトリのスキーマ(`lists.json`)の Choice は `完了` / `クローズ`。実機では `完了（入金済）` が使われているため（§6.2-2）、実機適用時は実機の Choice 名に合わせて除外条件を確認・調整すること（未確認）。

### ボード運用上の注意

- `点検予定ボード` の `rowLimit` は **1000**（実機は 2026-12-26 に 500 から 1000 へ変更済み。実機投入後の生成件数は 920 件（2年 3・10年 298・20年 622）で、500 ではレーンが途中で切れたため引き上げた。`tools/views_gen` の spec から `provisioning/views/views.json` を再生成）。竣工年月日の追加や点検の進行で 1000 件を超える場合は、期間・状況でフィルターする運用を併用する（`rowLimit` 上限は 5000）。
- ビュー定義は `Category = 定期点検` のみで、完了（実機値 `完了（入金済）`）を除外していない。完了済みを隠したい場合は運用でフィルターを追加する（既定は非破壊で追加していない）。
- 既存の `アフター対応ボード`（リポジトリ spec 上の `対応状況別ボード`）は、自動生成の定期点検（数百件）で埋まらないよう、2026-12-26 に実機ビューへ「種別 ≠ 定期点検」相当のフィルターを追加した。Neq は索引を使えないため、`Category` が 不具合・修繕 / クレーム / 保証請求 / 設備トラブル / その他 のいずれか、という Or 条件で表現している（spec と実機を一致）。定期点検は `点検予定ボード` で確認する。

### 点検予定ボードの表示期間フィルター（2026-12-27 追加）

- 要件: 「10年点検」「20年点検」は竣工年月日からちょうど N 年目を迎える物件（= `ScheduledOn` が今日から 12ヶ月以内）のみボードに表示する。flow06 は `skipPastMilestones=true` で将来の全マイルストーンを生成する（築 0〜10 年の全物件が 10年点検を、築 0〜20 年の全物件が 20年点検を持つ）ため、生成は変えずビュー側で絞る。
- ビュー条件: `Category = 定期点検` AND `ScheduledOn >= 今日` AND `ScheduledOn <= 今日+365日`（CAML `<Today OffsetDays="0"/>` / `"365"`）。`tools/views_gen` の spec（`afterservice_views.json`）→ `provisioning/views/views.json` に反映済み。`ScheduledOn` は indexed。
- 実機（検証環境 `nojima-crm-sandbox`、ビュー ID `3a44d4ed-ec5e-49b7-8dce-8be713c9a16c`）は 2026-12-27 に `ViewQuery` のみ更新（レコード無変更）。表示件数: 修正前 10年点検 297 / 20年点検 621 / 2年点検 2 → 修正後 10年点検 35 / 20年点検 26 / 2年点検 2（期間 2027-01-11〜2027-12-26）。
- 注意: 対応予定日が今日より前の（期限超過）点検はボードに出ない。未実施の超過分は `未実施点検` ビューで確認する。実機のボード `rowLimit` は 500 のまま（本変更で表示件数は 63 件のため問題なし）。

## 7. 受入確認

- [ ] 竣工年月日が設定された物件を 1 件作成すると、5 件の `AfterService`（`定期点検`）が `AS-` 連番で作成される。
- [ ] 同じ物件を更新しても件数が増えない。
- [ ] ボードに 1ヶ月→1年→2年→10年→20年の順でレーンが並ぶ。
- [ ] 生成された `AfterService` の `点検完了` が いいえ(false) になっている。
- [ ] `対応予定日` が過去で `点検完了` 未チェックの定期点検が `未実施点検` に古い順で表示され、チェックを付けると消える。
- [ ] 既存 6 フローがエラーなく動作し続ける。
