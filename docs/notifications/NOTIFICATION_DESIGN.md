# 通知システム設計（NextActionDate アラート + Teams/メール連携案）

- **状態**: 提案のみ（docs / ローカルHTMLモック / フロー定義JSON）。Power Automate・SharePoint・Teams・Outlook へは**何も適用・通信していない**。11/30 MVP には含めず、12月以降（[IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md)）。
- **前提**: ActivityLogs（[../sales_activity/ACTIVITY_LOG_DESIGN.md](../sales_activity/ACTIVITY_LOG_DESIGN.md)。11/30スコープ外: [../gates/ACTIVITY_LOGS_SCOPE_1130.md](../gates/ACTIVITY_LOGS_SCOPE_1130.md)）、顧客V1・工事履歴（[../contract/CRM_DATA_CONTRACT.md](../contract/CRM_DATA_CONTRACT.md)）。列定義は複製せず参照する。
- **関連**: フロー仕様 [POWER_AUTOMATE_FLOW_SPECS.md](POWER_AUTOMATE_FLOW_SPECS.md)、モック [Teams](mocks/notification_sample_teams.html) / [メール](mocks/notification_sample_email.html)。モックの氏名・件数は全て架空。

## 1. 課題

ActivityLogs に `NextActionDate`（次回アクション日）を入れても、現場メンバーは見に行かないと気付けず、期限が過ぎがち。**見に行かなくても届く**仕組みを、追加ライセンスなしの M365（E3/E5 の範囲）で作る。

## 2. 通知対象

| # | 対象 | 判定（概念） | 宛先 | 優先度 |
|---|---|---|---|---|
| N1 | 次アクション期限 | ActivityLogs の `NextActionDate` が**今日または明日**（期限切れは件数のみ併記） | 当該 `AssignedTo` 本人 | 高 |
| N2 | 工事完成予定 | 工事履歴の `CompletedOn` が**今日〜7日以内**かつ `WorkStatus` が完了系でない | `AssignedTo`（工事担当）＋工事マネージャー | 中 |
| N3 | 顧客ステータス変更 | 顧客V1の `CustomerStatus` が変更（例: 商談中→OB 等） | 営業マネージャー | 中 |
| N4 | 朝のサマリー | N1＋N2 を担当者ごとに1通へ集約 | 担当者本人 | 高 |

- `CustomerStatus` の選択肢名・遷移は契約書／[../customer_data/CUSTOMER_LIFECYCLE_DESIGN.md](../customer_data/CUSTOMER_LIFECYCLE_DESIGN.md) に従う（本書は値を再定義しない）。
- 初期スコープは「**自分宛て＋マネージャー宛て**」のみ。全社一斉送信はしない。

## 3. 通知先とチャネル

| チャネル | 用途 | 方式 | 理由 |
|---|---|---|---|
| Teams 個人チャット（Flowボット） | N1/N2 のリマインダー（当日朝） | 「チャットまたはチャネルにカードを投稿」（Adaptive Card） | 即時に目に入る。ボタンでレコードを開ける |
| Teams チーム投稿 | N3（マネージャー向け）・週次の遅延一覧 | チャネル投稿 | 共有・議論向き。個人情報を載せすぎない |
| Outlook メール | N4 朝サマリー、Teams未使用者 | 「メールの送信 (V2)」HTML本文 | 一覧性・記録性。モバイルでも読める |

- 既定は **メール（朝サマリー）＋Teams（当日リマインダー）の併用**。個人ごとの切替は将来の任意設定（初回は全員同一）。
- 載せる情報は**最小限**: 顧客コード、次アクション内容（`NextActionNote`）、期限日、レコードへのリンク。電話番号・住所・金額は本文に入れない（リンク先で SharePoint 権限に従い表示）。

## 4. タイミング

| 方式 | 対象 | 内容 |
|---|---|---|
| **朝8:00バッチ（Recurrence）** | N1・N2・N4 | 平日 8:00 JST に1回。祝日除外は第2弾（初回は祝日も送る） |
| **リアルタイム（アイテム変更トリガー）** | N3 | 「アイテムが作成または変更されたとき」。`CustomerStatus` が変化した時のみ通知 |
| 週次（任意・第2弾） | 期限切れ滞留 | 月曜8:00 に期限切れ一覧をマネージャーへ |

- タイムゾーンは `Tokyo Standard Time` を明示（UTC事故防止）。
- 重複防止: 実行日をキーにした冪等化（[仕様 §0](POWER_AUTOMATE_FLOW_SPECS.md#0-共通設計)）。

## 5. 実装方式（M365 範囲・ライセンス追加なし）

- **Power Automate（クラウドフロー）**。E3/E5 に含まれる**標準コネクタのみ**: SharePoint、Microsoft Teams、Office 365 Outlook、スケジュール、データ操作、変数。**プレミアムコネクタ（HTTP、Dataverse 等）と外部サービスは使わない**。
- 実行主体: 当面は作成者の接続。運用ではサービス用アカウントへの切替を検討（権限変更を伴うため別承認。[IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) §4）。
- 取得はサーバー側 OData フィルター（`NextActionDate` はインデックス設計済み）で行い、5,000件閾値を避ける。
- フロー定義は [flows/](flows/) に `.json`（エクスポート形式に準拠した**参考定義**）として添付。実機インポート・適用はしない。

## 6. 非機能・リスク

| 論点 | 対応案 |
|---|---|
| 通知疲れ | 1人1日1通（サマリー）＋当日分のみ Teams。件数0の日は送らない |
| 個人情報 | 本文は最小限。試験は架空データから |
| 権限 | 通知はリンクを送るのみ。リンク先は SharePoint 権限が効く |
| フロー所有者の退職 | 共同所有者を2名以上設定 |
| 実行失敗 | Scope＋Run After「失敗」で所有者へメール。月次で実行履歴を確認 |
| 実行回数上限 | 日次4本＋変更トリガーで M365 付帯の上限内に収まる想定（**実テナント値は未確認**。実装前に確認） |

## 7. 未決事項（PO判断）

1. ActivityLogs List の本番作成時期（本通知の前提。11/30スコープ外）。
2. 通知の既定チャネル（メール／Teams／併用）。
3. N3 の宛先（営業マネージャーの特定方法）。
4. 祝日の扱い、送信元アカウント。
5. `AssignedTo`（工事履歴は Text）からメールアドレスへの解決方法（[IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) §3）。

## 8. 受入基準（12月の実装時）

- 架空データで、期限が今日/明日の行だけが担当者ごとに正しく集約される。
- 同じ日に再実行しても二重通知しない。
- 件数0の日は送信しない。
- 通知本文に電話番号・住所・金額を含まない。
