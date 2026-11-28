# Power Automate フロー仕様（4本）

- **状態**: 仕様のみ。Power Automate には何も作成・適用していない。設計は [NOTIFICATION_DESIGN.md](NOTIFICATION_DESIGN.md)。
- **フロー定義JSON**: [flows/](flows/)（エクスポート形式に準拠した**参考定義**。接続・サイトURLはプレースホルダー。実機インポートは未実施で、実テナントでの互換は**未確認**）。
- 使用コネクタは E3/E5 範囲の標準コネクタのみ（SharePoint / Teams / Office 365 Outlook / スケジュール）。

## 0. 共通設計

| 項目 | 内容 |
|---|---|
| 命名 | `CRM通知_01_朝サマリー` のように `CRM通知_NN_用途` |
| 環境 | 既定環境のソリューション内（DEV→本番の移行を容易に） |
| 接続 | SharePoint（承認済み sandbox）、Teams、Outlook。接続参照を使う |
| タイムゾーン | `Tokyo Standard Time`。日付は `formatDateTime(convertTimeZone(utcNow(),'UTC','Tokyo Standard Time'),'yyyy-MM-dd')` |
| 冪等化 | 変数 `RunDate`（JST日付）。第2弾で通知済みログ List（`NotifyLog`: `Key`=`フロー名\|RunDate\|ActivityId`）を導入。初回は1日1回起動のため許容 |
| エラー処理 | 本処理を `Scope_Main`、失敗用 `Scope_Catch`（Run after: has failed / timed out）で所有者へメール |
| 0件 | 対象0件なら送信しない |
| 同時実行 | Apply to each は並列度 1 |

## 1. フロー1: 朝のサマリーメール（担当者ごとに今日の予定）

| 項目 | 内容 |
|---|---|
| ファイル | [flows/flow01_morning_summary.json](flows/flow01_morning_summary.json) |
| トリガー | Recurrence: 平日 8:00（Tokyo） |
| 条件 | 対象行が1件以上ある担当者のみ送信 |

アクション:
1. `Get_items`（ActivityLogs）: Filter `NextActionDate ge '今日' and NextActionDate le '明日'`、Top Count 500。
2. `Get_items`（工事履歴）: Filter `CompletedOn ge '今日' and CompletedOn le '7日後' and WorkStatus ne '完了'`（値は契約書の Choice 値に合わせる）。
3. `Select`（担当者配列）→ `Union` で重複排除。
4. `Apply_to_each`（担当者）: `Filter_array`（当該担当者の行）→ `Create_HTML_table` → 0件なら送信しない → `Send_an_email_(V2)`（件名 `【CRM】今日の予定 N件`、本文は [メールモック](mocks/notification_sample_email.html)）。
5. `Scope_Catch`: 所有者へ失敗通知。

## 2. フロー2: NextActionDate リマインダー（当日朝）

| 項目 | 内容 |
|---|---|
| ファイル | [flows/flow02_nextaction_reminder.json](flows/flow02_nextaction_reminder.json) |
| トリガー | Recurrence: 平日 8:05（フロー1の後） |
| 条件 | `NextActionDate` が**今日**。完了扱いの `Outcome` は除外（値は設計で要確認） |

アクション:
1. `Get_items`（ActivityLogs）: Filter `NextActionDate eq '今日'`。
2. `Apply_to_each`（行）: `Post_card_in_a_chat_or_channel`（Flow bot → `AssignedTo` のメール）。Adaptive Card: 顧客コード、`NextActionNote`、期限、［レコードを開く］（`Action.OpenUrl`）。見た目は [Teamsモック](mocks/notification_sample_teams.html)。
3. `Scope_Catch`: 失敗通知。

> 明日分の予告はフロー1に含め、フロー2は**当日のみ**に絞って通知疲れを避ける。

## 3. フロー3: 工事完成予定アラート（1週間前）

| 項目 | 内容 |
|---|---|
| ファイル | [flows/flow03_construction_due.json](flows/flow03_construction_due.json) |
| トリガー | Recurrence: 平日 8:10 |
| 条件 | `CompletedOn` が**ちょうど7日後**かつ `WorkStatus` が完了系でない（以降の再通知は朝サマリーが担う） |

アクション:
1. `Get_items`（工事履歴）: Filter `CompletedOn eq '7日後' and WorkStatus ne '完了'`。
2. `Apply_to_each`（行）: Teams チャネル投稿（工事チーム）。カード: 工事ID、顧客コード、完成予定日、［工事を開く］。
3. `Scope_Catch`: 失敗通知。

注意: 工事履歴の `AssignedTo` は Text（契約書）で**メールに解決できない**。個人宛てチャットは、担当者名→メールの小さな参照 List（`StaffDirectory`）が必要（[IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) §3、要判断）。初回はチャネル投稿のみ。

## 4. フロー4: 顧客ステータス変更通知（マネージャーへ）

| 項目 | 内容 |
|---|---|
| ファイル | [flows/flow04_customer_status_change.json](flows/flow04_customer_status_change.json) |
| トリガー | SharePoint「アイテムが作成または変更されたとき」（顧客V1）。ポーリング間隔は約数分 |
| 条件 | `CustomerStatus` が変化した場合のみ |

アクション:
1. `Get_changes_for_an_item_or_a_file_(properties_only)`: `Has Column Changed: CustomerStatus`。**false なら終了**。
2. 変更前の値が取れる場合は旧→新を表示、取れなければ新値のみ（初回許容）。
3. 条件: 通知対象の遷移（例: 商談中→OB、商談中→失注）。対象一覧は営業マネージャーと確認。
4. `Post_message_in_a_chat_or_channel`（営業マネージャー or 営業チーム）: 顧客コード、旧→新、［顧客を開く］。氏名・電話は載せない。
5. `Scope_Catch`: 失敗通知。

注意: 一括取込み（移行ローダー）でも本トリガーは発火する。**取込み期間中はフローをオフ**にする運用を [../loader/](../loader/) の手順に追記する（要）。

## 5. テスト観点（実装時）

| # | 観点 | 期待 |
|---|---|---|
| T1 | 今日/明日の行のみ | 前日・明後日は対象外 |
| T2 | 担当者別集約 | 1人1通。他人の行が混ざらない |
| T3 | 0件 | 送信しない |
| T4 | 再実行 | 二重通知なし（冪等化導入後） |
| T5 | ステータス変更以外の編集 | フロー4は通知しない |
| T6 | タイムゾーン | 8:00 JST に起動、日付境界のずれなし |
| T7 | 失敗時 | 所有者へ通知が届く |
