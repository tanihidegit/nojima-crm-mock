# 定期点検リマインド Power Automate フロー設計書

> 状態: **廃止（deprecated）**。オーナー承認により、点検予定の自動生成は `AfterService` 向けの `docs/notifications/flows/flow06_inspection_schedule_generate.json`（[after_service_inspection_board_runbook.md](after_service_inspection_board_runbook.md)）に統合した。`flow05_inspection_reminder.json` は削除済み。本書は設計経緯として残す。G1 は決定変更: `Properties.CompletionDate`（竣工年月日・日付型）を新設した（`BuiltYear` からの推定は行わない）。
> 関連: [点検・アフター閲覧タブ仕様](../powerapps/PROPERTY_INSPECTION_VIEW_SPEC.md)、[通知フロー仕様（4本）](../notifications/POWER_AUTOMATE_FLOW_SPECS.md)、[アフター管理運用フロー設計](afterservice_workflow_design.md)、[物件ボード runbook](properties_board_runbook.md)、[テスト計画](property_inspection_reminder_test_plan.md)、[初期データ投入スペック](property_inspection_initial_import_spec.md)。

## 0. 先に解決すべき前提ギャップ（着手ブロッカー）

依頼の要件と現行 `lists.json` の突合で、次の 3 点が**そのままでは実装できない**ことを確認した。いずれもオーナー確認／別 PR（HIGH 領域）が必要で、本書では推測で確定しない。

| # | ギャップ | 現状（`lists.json`） | 要件 | 提案（要承認） |
|---|---|---|---|---|
| G1 | **竣工年月日の列が無かった（旧決定「`BuiltYear` から `YYYY-01-01` を算出し `CompletionDate` は追加しない」は撤回済み。現決定: `Properties.CompletionDate` を新設し起算日に使う。本行は設計経緯として残す）** | `Properties` には `BuiltYear`（Number・築年＝年のみ）と `BuiltAgeBand` しかない。日付型の竣工日列は無い | 「竣工年月日が設定済みの 803 件」を日単位で起算 | `Properties` に `CompletionDate`（DateTime・竣工年月日）を追加し、803 件を移行する。**列名・正本（竣工日か引渡日か）は未確定**（[物件ボード runbook §3](properties_board_runbook.md) の未決事項と同一）。承認までは本書内で `CompletionDate`（仮称）と表記する。`BuiltYear` から月日を推測して補完しない |
| G2 | **`InspectionType` の Choice が要件と不一致（決定: `1ヶ月点検`・`5年点検`・`10年点検` を `lists.json` に追加済み。`1年点検` は新設せず `12ヶ月点検` を使う）** | `3ヶ月点検 / 6ヶ月点検 / 12ヶ月点検 / 2年点検 / 3年点検 / 4年点検 / 最終巡回 / クレーム` | 1ヶ月・3ヶ月・6ヶ月・1年・2年・3年・5年・10年 | 不足分（`1ヶ月点検`・`5年点検`・`10年点検`）の追加が必要。`1年点検` は既存 `12ヶ月点検` と同義のため、**新設せず `12ヶ月点検` を使う案**を推奨（既存の Power Apps タブ・名簿取込と整合）。`4年点検` は既存データ用に残す（自動生成対象外） |
| G3 | **`InspectionId` に自動採番設定が無い** | Text・一意・必須のみ。`autoNumber` 無し。形式は `IN-0001`（`IN-` + 4桁ゼロ埋め連番。C1031～/B0031～/V0001～/SA-0001～/EQ-0001～/OP-0001～と同じ業務ID連番パターン） | フローがレコードを作成する | フローが採番する（§4.4）。競合時リトライは `crm_intake` の契約（最大 3 回）に倣う。`lists.json` に `autoNumber` を追加する案は別 PR |

> 以降の設計は G1〜G3 が承認・反映された後の姿で記述する。反映前は §6 のとおり**ドライラン（レコード作成なし・通知のみ）**で運用できる。

## 1. 目的・スコープ

竣工日を起点に定期点検の予定を自動生成し、点検日の 7 日前から担当者へ通知する。

- 対象リスト: `Properties`（読取）、`PropertyInspection`（作成・重複確認）。
- 範囲外: 点検実施結果の入力（Power Apps タブ／手入力）、`AfterService` 起票、顧客への通知、金額・請求。
- 使用コネクタ: SharePoint、Teams（または Office 365 Outlook）、スケジュール。**E3/E5 範囲の標準コネクタのみ・追加コスト無し**。

## 2. 点検タイミング定義

起算日 = `CompletionDate`（G1）。点検日 = `addToTime(起算日, N, 'Month')`。月末起算は `addToTime` が月末側へ丸める（例: 1/31 + 1 ヶ月 = 2/28）。この丸めは仕様として受け入れる。

| 点検種別（`InspectionType`） | 起算からの月数 | 備考 |
|---|---|---|
| `1ヶ月点検` | 1 | G2 で追加が必要 |
| `3ヶ月点検` | 3 | 既存 |
| `6ヶ月点検` | 6 | 既存 |
| `12ヶ月点検`（＝1 年点検） | 12 | 既存。依頼の「1年点検」に相当 |
| `2年点検` | 24 | 既存 |
| `3年点検` | 36 | 既存 |
| `5年点検` | 60 | G2 で追加が必要 |
| `10年点検` | 120 | G2 で追加が必要 |

フロー内ではこの表を `Compose_Milestones`（配列）に持つ。

```json
[
 {"type":"1ヶ月点検","months":1},{"type":"3ヶ月点検","months":3},
 {"type":"6ヶ月点検","months":6},{"type":"12ヶ月点検","months":12},
 {"type":"2年点検","months":24},{"type":"3年点検","months":36},
 {"type":"5年点検","months":60},{"type":"10年点検","months":120}
]
```

### 2.1 判定ウィンドウ

`今日(JST) ∈ [点検日 − 7日, 点検日]`（両端含む）。判定は**日付のみ**（時刻は切り捨て）。

- 通知・レコード作成の発火は上記ウィンドウ内の毎日。ただし重複チェック（§4.3）により**レコード作成は初回のみ**。
- 7 日窓の途中でフローが停止しても、翌日以降の窓内であれば拾える（取りこぼし耐性）。窓を過ぎた未作成分は §5.3 の週次確認対象とする。
- 窓内で既に `InspectionStatus` が `実施済`/`対象外` のものは通知対象外（重複チェックで既存レコードがあるためスキップされる）。

## 3. フロー全体像

| 項目 | 内容 |
|---|---|
| フロー名 | `CRM通知_05_定期点検リマインド`（既存 `CRM通知_01〜04` の続番） |
| 種別 | スケジュールクラウドフロー |
| トリガー | Recurrence: 毎日 09:00、`Tokyo Standard Time` |
| 同時実行 | `Apply_to_each` は並列度 **1**（採番競合・重複防止） |
| 日付 | `varToday` = `formatDateTime(convertTimeZone(utcNow(),'UTC','Tokyo Standard Time'),'yyyy-MM-dd')` |
| 接続 | SharePoint / Teams（または Outlook）。接続参照・サイト URL は環境変数 |
| 実行アカウント | 専用サービスアカウント（`PropertyInspection` へ追加権限、`Properties` へ読取権限） |

```mermaid
flowchart TD
  T["Recurrence 毎日09:00 JST"] --> M["Scope_Main"]
  M --> A["Get_items Properties\n(CompletionDate ne null)"]
  A --> B["Apply_to_each 物件 (並列度1)"]
  B --> C["Apply_to_each マイルストーン8件"]
  C --> D{"今日が 点検日-7日〜点検日 ?"}
  D -- いいえ --> C
  D -- はい --> E["Get_items PropertyInspection\n(同一物件・同一種別)"]
  E --> F{"既存あり?"}
  F -- あり --> S["スキップ(件数のみ記録)"]
  F -- なし --> G["Create item PropertyInspection\n予定"]
  G --> H["配列 varRows に追加"]
  H --> C
  B --> I{"varRows 件数 > 0 ?"}
  I -- はい --> J["Create_HTML_table → Teams/メール送信"]
  I -- いいえ --> Z["終了(送信しない)"]
  M -. 失敗/タイムアウト .-> X["Scope_Catch → Teams 失敗通知"]
```

## 4. アクション詳細

### 4.1 物件取得

`Get_items`（`Properties`）

- Filter Query: `CompletionDate ne null`（G1 反映後の内部名に合わせる）
- Top Count: 5000、**ページネーション有効**（しきい値 5000）。物件 1,027 件・対象 803 件のため 1 ページで収まるが、増加に備える。
- 選択列（Select Query）: `ID, PropertyId, CustomerCode, CompletionDate, BuildingName, City, StreetAddress`
- 住所・建物名は**通知表示用**。本文の取扱いは §5.2 の個人情報方針に従う。

### 4.2 判定（物件 × マイルストーン）

内側ループ `Apply_to_each`（`Compose_Milestones`）内で次を計算する。

| 変数 | 式 |
|---|---|
| `dueDate` | `formatDateTime(addToTime(items('Apply_to_each_物件')?['CompletionDate'], items('Apply_to_each_MS')?['months'], 'Month'), 'yyyy-MM-dd')` |
| `windowStart` | `formatDateTime(addDays(variables('dueDate'), -7), 'yyyy-MM-dd')` |
| 条件 | `@and(greaterOrEquals(variables('varToday'), variables('windowStart')), lessOrEquals(variables('varToday'), variables('dueDate')))` |

注意:

- `CompletionDate` は SharePoint が UTC の日付時刻で返す。**日付のみ列として登録し、JST へ変換してから**月加算する（`convertTimeZone(..., 'UTC', 'Tokyo Standard Time')`）。日付のみ列でも JST 0:00 が UTC 前日 15:00 として返る場合があり、1 日ずれる。sandbox で実測確認（未確認事項）。
- 文字列比較は `yyyy-MM-dd` 同士のため辞書順＝日付順。

### 4.3 重複チェック

`Get_items`（`PropertyInspection`）

- Filter Query: `PropertyCode eq '<PropertyId>' and InspectionType eq '<type>'`
- Top Count: 1（存在判定のみ）。
- 結果が 1 件以上ならスキップ。**ステータスを問わない**（`実施済`・`対象外`・`未実施` も既存扱い。再作成しない）。
- 名簿取込（初期データ投入）済みの点検は同じキーで既存扱いになるため、取込を**先に**実行する運用が必須（§7）。
- 同一実行内の同一キー重複は並列度 1 と物件×種別の一意性で防止される。キー一意の DB 制約は無いため、競合は §4.4 のリトライとは別に週次監査（テスト計画 T-12）で検出する。

### 4.4 点検レコード作成

`Create_item`（`PropertyInspection`）

| 列 | 値 |
|---|---|
| `InspectionId` | 採番値（`IN-` + 4 桁ゼロ埋め。現在最大 + 1。後述。**InspectionId: IN-0001形式、自動採番**） |
| `Property` | 物件の SharePoint アイテム ID（`items('Apply_to_each_物件')?['ID']`） |
| `PropertyCode` | `PropertyId`（文字列ミラー。必須） |
| `CustomerCode` | 物件の `CustomerCode` |
| `InspectionType` | マイルストーンの `type` |
| `InspectionStatus` | `予定` |
| `ScheduledOn` | `dueDate`（JST 日付） |
| `RunId` | `REMIND-<varToday>`（作成元の識別・ロールバック用） |

採番: `Get_items`（`PropertyInspection`、`$orderby=InspectionId desc`、Top 1）で最大値を取得し +1 する。`InspectionId` は一意制約があるため、作成失敗（一意違反）時は**最大 3 回まで**再読取・再試行し、3 回で失敗した行はエラー配列へ入れ処理を継続する（[crm_intake の AUTO_NUMBER 契約](../../tools/crm_intake/intake.py) と同方針）。並列度 1 でも他系統（手入力・名簿取込）と競合し得るため、この再試行は省略しない。

ロールバック: `RunId eq 'REMIND-<日付>'` で一括抽出して削除できる。

### 4.5 通知

作成成功行を `varRows`（配列）に追加し、物件ループ完了後に 1 回だけ送信する。0 件なら送信しない（[共通設計](../notifications/POWER_AUTOMATE_FLOW_SPECS.md) §0 と同じ）。

`Create_HTML_table` の列:

| 列 | 内容 |
|---|---|
| 点検種別 | `InspectionType` |
| 点検予定日 | `ScheduledOn`（yyyy/MM/dd） |
| 残日数 | `dueDate − 今日` |
| 物件ID | `PropertyId`（リンク: 物件詳細） |
| 顧客ID | `CustomerCode` |
| 市区町村 | `City` |
| 点検ID | `InspectionId`（リンク: レコード） |

送信先（**どちらかを選択。オーナー確認事項**）:

1. Teams: `Post message in a chat or channel`（点検担当チャネル。HTML 表は `Post message` の本文に埋込）。
2. メール: `Send an email (V2)`、件名 `【CRM】定期点検リマインド N件（yyyy/MM/dd）`、宛先は環境変数 `InspectionNotifyTo`。

> 担当者への個別割当（物件ごとの営業担当）は `Properties` に担当者列が無いため本設計では行わない。**全点検対象を点検担当チャネル／配信先 1 つへ送る**。個別宛先が必要なら担当者列の追加が別途必要（確認事項）。

### 4.6 エラーハンドリング

- 本処理は `Scope_Main`、`Scope_Catch`（Run after: `has failed` / `has timed out`）。
- `Scope_Catch`: Teams（運用チャネル）へ `フロー名・実行日(JST)・失敗アクション名・実行履歴 URL` を投稿する。`result('Scope_Main')` から失敗アクション名のみ抽出。
- 行単位の失敗（採番 3 回失敗など）は `varErrors` に `PropertyId|type|エラーコード` を蓄積し、物件ループ後に件数 > 0 なら **通知本文の末尾**と Teams エラーチャネルに通知する（全体を失敗させない）。
- 日付計算で例外が出る物件（不正な `CompletionDate`）は `Condition` で `empty` / 年が 1900 未満を事前除外し、`varErrors` に記録する。

## 5. 運用・安全

### 5.1 初回実行時の注意（一括生成の抑止）

名簿由来の過去物件は点検日が既に過去であり、窓（点検日 −7 〜 当日）に入らないため**過去分は自動生成されない**。これは意図どおり。一方、**初回起動日にちょうど窓内の物件が一斉に生成される**ため、初回は §6 のドライランで件数を確認してから本番化する。

### 5.2 個人情報

通知本文には業務 ID（物件ID・顧客ID・点検ID）、市区町村、点検種別、日付のみを載せる。顧客氏名・番地・電話・メールは載せない（詳細は Power Apps で ID から開く）。

### 5.3 取りこぼし監視

7 日窓内にフローが連続して失敗した場合に備え、週 1 回のビュー確認を運用に置く（`ScheduledOn` が過去かつ `InspectionStatus=予定` の一覧は既存閲覧タブ・リストビューで確認）。窓を過ぎた未作成分の自動補填は行わない（過去分の一括生成を避けるため）。

### 5.4 フロー実行回数

物件 803 × マイルストーン 8 = 約 6,400 回の判定は `Condition` で、SharePoint API 呼出は窓内の該当時のみ。`Filter array` で事前に日付判定を済ませる実装に変えても同等（実装時に選択）。日次 1 回のため Power Automate の API 制限（E3/E5 の 1 日あたり上限）内に収まる見込みだが、sandbox で実測する。

## 6. ドライランと段階導入

1. G1〜G3 反映前: `Create_item` を無効化し、判定結果と通知だけを実行する（「ドライラン」）。`varRows` 件数を確認。
2. sandbox（`nojima-crm-sandbox`）で合成データを用い、[テスト計画](property_inspection_reminder_test_plan.md) を実施。
3. 初期データ投入（§7）完了後に本番相当で有効化。

## 7. 依存: 初期データ投入

重複チェックの前提として、名簿の点検実績を先に `PropertyInspection` へ投入する。スペックは [property_inspection_initial_import_spec.md](property_inspection_initial_import_spec.md)。**投入前にリマインドフローを有効化しない**（既に実施済みの点検を「予定」として二重生成するため）。

## 8. オーナー確認事項

- G1: 竣工年月日列の名称・正本（竣工日／引渡日）、803 件の移行方法。
- G2: `1ヶ月点検`・`5年点検`・`10年点検` の追加可否、および `1年点検` を `12ヶ月点検` で代用する可否。
- 通知先: Teams かメールか、チャネル／宛先、担当者個別通知の要否。
- 窓の定義（7 日前〜当日）を超過した点検の扱い（自動補填しない案の可否）。
- 4 年点検・最終巡回は自動生成対象外でよいか。
- `InspectionId` 採番を `lists.json` の `autoNumber` に寄せるか、フロー採番か。
