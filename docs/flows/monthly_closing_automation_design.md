# Payments 月次締め処理 自動化設計

> 状態: 設計のみ。SharePoint 実機、Power Automate フロー、Excel ブック、Power BI レポートは本書では作成・変更しない。実装前に Codex 独立レビューと PO／経理責任者の業務確認を行う。
> 根拠: Issue #60 #139。Payments schema（PR #221）、商談→Payments 予定行生成（PR #227）、Payments ダッシュボード統合（PR #228）を前提とする。
> 正本: `provisioning/schema/lists.json` の `Payments`。関連: [Payments 設計](../payments/payment_management_design.md)、[商談→Payments 生成フロー](opportunity_to_payments_generation.md)、[ダッシュボード統合](../dashboard/payments_dashboard_integration_v3.md)。

## 1. 目的・対象

経理担当者（管理者ロール兼務）が月次の請求対象確認、未回収確認、入金集計、工事別未回収一覧、役割別レポートを再現可能な手順で実行する。構成は Microsoft 365 テナント内の SharePoint、Power Automate、Excel Power Query を基本とし、Power BI は別途ライセンス・データ更新要件を確認して採用する。実データの売上・会計正本を本運用で置き換えない。

締め期間は JST の暦月（当月1日 00:00 以上、翌月1日 00:00 未満）。DueDate の月次抽出は `DueDate >= 月初 AND DueDate < 翌月初` とし、締め対象の一括請求候補は依頼条件どおり `DueDate <= 月末` を基準にする。日時列の境界は JST 日付で評価する。月末時点の一覧スナップショットを保存し、再実行時は同じ締め月と実行IDを指定する。

月末日当日の処理はデータ確認・候補抽出までとし、確定更新は月末日または翌営業日の経理確認後に行う。休日カレンダー、承認期限、請求書発行日・支払期日の具体値は PO／経理責任者が決定する。休日に当たる場合は次の営業日に実行し、対象期間の締日は変更しない。

## 2. 状態・集計ルール

- schema の `PaymentStatus` 選択肢は `請求前 / 請求中 / 入金済 / 一部入金 / 未入金 / 取消`。**「一括請求中」は存在しないため、遷移先は `請求中`** とする。
- `請求前 → 請求中` は請求書を発行した場合の遷移であり、`InvoiceDate` と `DueDate` が必須。フローは請求対象を抽出・確認し、請求書発行の確定がない行を状態変更しない。
- 対象候補は `DueDate <= 締め月末` かつ `PaymentStatus = 請求前`。ただし `DueDate` 空、`Amount` 空／0、`WorkCode` 不整合、重複疑い、取消済み、請求日未確定は例外リストへ送り自動更新しない。請求前の行でも InvoiceDate が既にある等の不変条件違反があれば要確認。
- 遷移直前に行を再取得し状態・必須列を検査する。成功時に `InvoiceDate`、確定した `DueDate`、`PaymentStatus=請求中` を一体で更新する。ETag/If-Match を用い、412 は再読込して再判定する。
- 月次レポートの期末未回収残高（KPI-R1）は、締め月末日の 23:59:59（JST）時点において `PaymentStatus IN ('請求中', '未入金', '一部入金') AND (ReceivedAmount < Amount OR ReceivedAmount IS NULL)` の Payments を対象とする。DueDate による絞り込みはせず、翌月期日の請求中・一部入金も含める。期日超過未回収（KPI-R2）は別 KPI とし、`DueDate <= 月末 AND PaymentStatus IN ('請求中', '未入金', '一部入金')` を対象とする。両 KPI の残額計算は `Σ max(Amount - COALESCE(ReceivedAmount, 0), 0)` とする。Amount が空の行は計算せず例外として扱う。
- 予定額は DueDate 月、入金実績は ReceivedDate 月で別々に集計する。売上計上月（WorkHistory.SalesRecordedOn）や会計上の売上と混同しない。税区分未決のため金額レポートには「税込／税抜未確定」を表示する。
- 月次実行は冪等とする。対象月・Payment item ID を実行台帳に記録し、完了済み行は再処理しない。手動修正は理由と実行者を記録し、行の削除で履歴を消さない。

## 3. 月末タスク

| # | タスク | 自動化・成果物 | 経理確認 |
|---|---|---|---|
| 1 | 請求対象の抽出と確定 | Power Automate が締め月、DueDate、状態、必須項目で候補を抽出。承認・請求書発行確認後のみ `請求前 → 請求中`（「一括請求中」ではない）へ更新し、処理結果・例外を記録 | 請求内容と発行済みを照合。未補完・重複・不整合は除外して担当者へ差戻し |
| 2 | 未入金リマインダー | 未回収・期日超過を抽出し Teams/Outlook 通知する設計。**通知フローは別 PR で検討**し、本PRの実装対象外 | 通知先・文面・頻度・個人情報を別途承認 |
| 3 | 月次入金サマリ | Excel Power Query で Payments を更新。DueDate 月の請求予定、ReceivedDate 月の入金実績、期末未回収残高を別指標で出力 | 更新日時・対象期間・取得件数を確認 |
| 4 | 工事別未回収一覧 | WorkCode をキーに WorkHistory と結合。未回収状態の残額・DueDate・PaymentType を出力。結合不能行は別表 | 工事ID、件数、合計、結合不能を原リストと照合 |
| 5 | 月次レポート | 営業・工事・経理の役割別 KPI を作成し SharePoint の制限付き領域に保存 | 読取権限・金額注記・出力対象を確認 |

通知先は M365 内の指定済み共有チャネル／共有メールボックスに限定し、顧客名・口座情報・不要な個人情報を通知に含めない。アクセス権は各ロールの最小権限にする。

## 4. 翌月初タスク

1. 前月末以降の新規 Payments 予定行が商談→Payments フローで作成されているか確認する。自動生成行は `請求前` の予定行で、Amount・DueDate 等が空のことがある。件数を Opportunities の成約・関連 WorkCode と照合し、未作成・重複・未補完は例外として追跡する。月次締めフローは予定行を生成・補完しない。
2. `DueDate < 実行日` の未回収行（請求中・未入金・一部入金）を期日超過として警告一覧化する。`未入金` への日次状態更新は既存 Payments 設計の別フロー範囲であり、本フローから重複更新しない。
3. Power Query の更新結果、データ期間、更新時刻、エラー／除外行を確認してレポートを確定する。

## 5. 役割別月次 KPI

| 役割 | 指標例 | 定義・注意 |
|---|---|---|
| 営業 | 担当工事の請求予定額、期日超過件数、未回収残額 | WorkCode を介して担当商談・工事と結合。担当者スコープ未実装の間は個人別に見せず、管理者が確認する |
| 工事 | 工事別請求額、未回収残額、期日超過工事件数 | 工事ごとの未回収行を集計。入金情報は当該役割に許可された範囲だけを出力 |
| 経理／管理者 | DueDate 月別請求予定額、ReceivedDate 月別入金実績、期末未回収残高、状態・種別別件数、例外件数 | Amount と ReceivedAmount を別指標として提示。経理の管理者権限で全件確認 |

`請求予定額` は取消除外の Amount 合計、`入金実績` は ReceivedDate 月の ReceivedAmount 合計とする。KPI-R1 は全期日の月末時点未回収残額、KPI-R2 は月末までに期日を迎えた未回収残額として別々に表示する。どちらも §2 の残額計算式を使い、分母0は「—」。Power Query の結合は不変テキスト WorkCode を正本キーとする。値が欠落・不整合の場合に推定補完しない。

### 5.1 期末未回収残高の時点とスナップショット

- **時点定義**: `MonthEndSnapshotDate` の月末日 23:59:59（JST）時点の Payments 状態を固定する。締め処理はこの時点の値で月次スナップショットを作成する。
- **固定項目**: `PaymentId`, `WorkCode`, `CustomerCode`, `Amount`, `ReceivedAmount`, `PaymentStatus`, `DueDate`, `InvoiceDate`, `ReceivedDate`（いずれもスナップショット作成時の値）および `MonthEndSnapshotDate`（YYYY-MM-末）。月末締め処理と同時に保存し、翌営業日以降に元 Payments が更新されてもスナップショットの値を変更しない。したがって、元 Payments の後日の状態に依存せず、固定スナップショットから締め時点の対象行と残高を再現できること。
- **保存先**: HIGH schema PR #254 で、集計サマリ `MonthlyPaymentsSnapshot` と明細 `MonthlyPaymentsSnapshotLine` を定義する。明細には `SnapshotLineId`、親 `SnapshotId`、および上記10項目を保存する。`SnapshotLineId` は `contract.py` が単一行を検証する primary key とする。
- **ペア一意性と冪等性**: `(SnapshotId, PaymentId)` の組み合わせ一意性は `contract.py` の契約ではなく、application / Power Automate 層で保証する。snapshot 作成フローは冪等に実行し、同一 `(SnapshotId, PaymentId)` ペアの明細を重複挿入しないこと。再実行時は既存ペアを重複追加せず照合し、保存済みの締め時点値を変更しない。
- **複合キー制約**: 現行contract.pyは複数列uniqueを直接表現しない。MonthlyPaymentsSnapshotLineは`SnapshotLineId`で行を識別し、`(SnapshotId, PaymentId)`重複の検査と排他は月次締めの書込フローが担う。CustomerImportLedgerはPR #260でschema/contractを定義したが、永続adapterおよびcustomer importのページ取得・作成/更新境界への結線は未実装である。`write_ledger_item`はコールバック契約helperで、実取込では全ページ検査・複数runner間のpair lock・retry時のTargetCustomerId固定を強制していない。これらはadapter/分散排他方式の調査設計と別HIGH統合PR、合成回帰テスト完了まで未保証とする。
- **営業日実行との整合**: 月末が休日で処理を次営業日に行う場合も、スナップショットは月末 23:59:59（JST）の値でなければならない。次営業日までに Payments が更新されうるため、月末時点で候補を保存するか、月末時点の値を取得できる履歴機構を別途用意する。後日の現行値だけから月末値を推測しない。
- **計算式と KPI**: KPI-R1 の対象は `PaymentStatus IN ('請求中', '未入金', '一部入金') AND (ReceivedAmount < Amount OR ReceivedAmount IS NULL)` であり、DueDate は問わない。KPI-R2 は `DueDate <= MonthEndSnapshotDate AND PaymentStatus IN ('請求中', '未入金', '一部入金')`。いずれも残額は `Σ max(Amount - COALESCE(ReceivedAmount, 0), 0)` で再計算する。一部入金は差額、過入金は 0 として扱う。

実施手順は [monthly_snapshot_runbook.md](monthly_snapshot_runbook.md) を参照。

## 6. 実装境界・未決事項

- 本PRは文書仕様だけで、schema、SharePoint、フロー、ブック、レポートは変更しない。
- Power Automate の請求更新は設計のみ。請求書の生成・送付、承認方法、フロー接続アカウント、実行台帳の保存先は別途決定し、PO／経理責任者承認後に実装する。
- Power BI は Microsoft 365 範囲の候補だが、ライセンス・ゲートウェイ・更新頻度・権限設計を確認した別判断まで必須要件にしない。
- PO 確認事項: 休日カレンダーと実行時刻、請求書発行確認者、請求日・支払期日の決め方、請求単位での一括処理の範囲、営業／工事へのデータ開示、保存期間、税区分、レポート確定者。
- 実機適用前にテスト計画・runbook を用いたテナント検証を行い、独立レビューと受入承認を得る。
