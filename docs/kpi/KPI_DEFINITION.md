# CRM 利用 KPI 定義

- 版: 1.0(2026-11-29)/ 区分: docs のみ・LOW / 関連: Refs #60 #95
- 目的: 11/30 以降の運用で、PO が「利用されているか」「効果が出ているか」を測る。
- 計測は **M365 範囲内の指標のみ**(SharePoint リスト 3 本 + Microsoft 365 監査ログのエクスポート)。外部の解析ツール・端末への常駐ソフトは使わない。
- 集計は [`tools/kpi/compute_kpi.py`](../../tools/kpi/compute_kpi.py)(ローカル・dry-run、実機通信なし)。用語は [公式用語表](../glossary/CANONICAL_TERMS.md) に従う(例: 「成約」ではなく「契約」)。

## 1. データソース

| 略称 | 実体 | 主な列 | 備考 |
|---|---|---|---|
| CustomersV1 | 顧客リスト(`provisioning/sample/customers.csv` 形式) | CustomerId, CustomerStatus, SalesRep, LastContactOn | 顧客ステータスの分布に使う |
| WorkHistory | 工事履歴(`work_history.csv` 形式) | Customer, StartDate, CompletedOn, WorkStatus, Amount, AssignedTo, ContractSignedOn | 工期・完成金額・契約日 |
| ActivityLogs | 活動ログ(`activity_logs.csv` 形式) | ActivityType, ActivityDateTime, AssignedTo, CustomerId, Outcome | 活動・商談・契約の記録 |
| AccessEvents | M365 監査ログ(Purview)の月次エクスポートを整形した CSV | Timestamp, User, EventType | 利用度 KPI 専用。下記「イベント種別」参照 |

イベント種別(`EventType`): `view`(顧客カルテ等の閲覧)/ `customer_search`(顧客検索の実行)/ `card_update`(顧客カルテの更新保存)。監査ログの操作名からの対応付けは [実装計画](./KPI_IMPLEMENTATION_PLAN.md) で確定する。

## 2. 利用度 KPI

| KPI | 定義 | 算出元(データ列) | 頻度 |
|---|---|---|---|
| DAU | その日に 1 回以上アクセスしたユーザー数(重複なし)。期間平均・最終日値を出す | AccessEvents: Timestamp, User | 日次 |
| WAU | 期間末日までの直近 7 日間のユニークユーザー数 | AccessEvents: Timestamp, User | 週次 |
| MAU | 期間末日までの直近 30 日間のユニークユーザー数 | AccessEvents: Timestamp, User | 月次 |
| ユーザー別アクセス頻度 | ユーザーごとの「アクセスのあった日数」 | AccessEvents: User, Timestamp | 週次 |
| 顧客検索回数/日 | `customer_search` イベント数 ÷ 期間日数 | AccessEvents: EventType | 日次 |
| カード更新回数/日 | `card_update` イベント数 ÷ 期間日数 | AccessEvents: EventType | 日次 |
| 活動ログ登録件数/週 | 活動日時が期間内の件数。週(月曜起点)別と週平均 | ActivityLogs: ActivityDateTime | 週次 |

判断の目安(初期案。12 月の実測で見直す): 想定利用者に対する WAU が 8 割以上、1 人あたり週 3 日以上のアクセス。

## 3. 業務 KPI

| KPI | 定義 | 算出元(データ列) | 頻度 |
|---|---|---|---|
| 商談→契約の契約転換率 | 期間内に商談または契約の記録がある顧客のうち、期間内に契約した顧客の割合。契約 = ActivityType「契約」または ContractSignedOn が期間内。商談の記録なしで契約のみの顧客も分母に含める(100% 超を防ぐ) | ActivityLogs: ActivityType, CustomerId / WorkHistory: Customer, ContractSignedOn | 月次 |
| 平均工期 | 期間内に完成引渡済となった工事の (CompletedOn − StartDate) の平均日数。日付欠落・逆転は除外 | WorkHistory: StartDate, CompletedOn | 月次 |
| 顧客別活動密度 | 顧客ごとの期間内活動件数(多い順) | ActivityLogs: CustomerId, ActivityDateTime | 週次 |
| 担当営業別パフォーマンス | 担当営業ごとの完成工事数・完成金額・活動件数 | WorkHistory: AssignedTo, CompletedOn, Amount / ActivityLogs: AssignedTo | 月次 |
| 顧客ステータス分布 | 顧客ステータス(OB/見込み/商談中/小口のみ)別の顧客数 | CustomersV1: CustomerStatus | 月次 |

## 4. 注意・制約

- 「商談」は現行 MVP では商談管理が未実装のため、活動ログの活動種別「商談」で代用する。商談フェーズ列(OpportunityPhase)は現状空で、使えるようになった時点で定義を見直す。
- 売上計上額・確定売上とは別物。完成金額は「完成引渡済の工事の Amount 合計」で、会計上の売上ではない。
- 個人別の指標は評価目的ではなく利用支援(教育・声かけ)に使う。閲覧範囲は PO と管理者に限る。
- 利用度 KPI は監査ログの保持期間・取得権限に依存する。権限変更や実機での取得は本 PR の範囲外(HIGH 領域)で、実装計画で別途承認を得る。
