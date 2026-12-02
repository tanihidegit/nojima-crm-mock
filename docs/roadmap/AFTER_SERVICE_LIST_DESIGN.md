# AfterService リスト設計書

> 状態: 設計案（LOW / docs のみ）。AfterService基本schemaはPR #199で実装済み。Property/Work参照・社内Person列の追加は今回のschema差分。SharePoint実機適用は含まない。
> 前提: PO 確定決定 Item #39（e964）。Salesforce `Claim__c` は READ-ONLY 棚卸しで 1,183 件相当。

## 1. 目的と責務境界

`AfterService` は、住宅引渡後に発生する定期点検、不具合、クレーム、保証請求の受付・調査・手配・対応履歴を管理する独立リストとする。Salesforce `Claim__c` の 1,183 件相当が移行候補である。

| 業務 | 正本 | ルール |
|---|---|---|
| 新築および有償の小口リフォーム | `WorkHistory`（`WorkClass=小口`） | 見積・受注・施工・売上・原価・入金まで一元管理する。小口の受注を `AfterService` に登録しない。 |
| 引渡後の点検・不具合・クレーム・保証請求 | `AfterService` | 受付から完了までのサービス対応を管理する。無償対応は工事売上・原価・入金として計上しない。 |
| アフター案件から有償修繕へ発展 | `AfterService` と `WorkHistory` | サービス記録は保持し、工事レコードを別途作成する。`RelatedWorkCode` に `WorkHistory.WorkId` を記録して追跡する。金額・原価・入金の正本は `WorkHistory` / `Payments` とし、AfterService 側で重複計上しない。 |

関連付けは `Property` Lookup → `Properties.PropertyId` と `PropertyCode` を用い、点検/不具合ごとに独立したAfterService行を作成する。対象工事が分かる場合は `RelatedWork` Lookup → `WorkHistory.WorkId` と `RelatedWorkCode` を対にする。既存のテキスト担当列を残し、新規入力では追加した `AssignedToPerson` (M365 User) を優先する。

この境界は PO 確定決定 Item #39（e964）に基づく。従来資料にある「小口とアフターを同じリストへ置く」案は採用しない。

## 2. リスト設計

### 2.1 キーと関連

不変テキストキーを Power Query 等の結合正本とし、Lookup は画面ナビゲーションの補助に限る。表示名の変更に影響されないよう、Lookup の表示名や Title を結合キーにしない。

| 列 | SharePoint 型 | 必須 | 一意 | 索引 | 用途 |
|---|---|---:|---:|---:|---|
| `AfterServiceId` | 1行テキスト | ○ | ○ | ○ | 主キー。採番形式はスキーマ PR で既存 ID 契約と合わせて確定。 |
| `CustomerCode` | 1行テキスト | ○ | — | ○ | `CustomersV1.CustomerId` と同値の不変結合キー。 |
| `PropertyCode` | 1行テキスト | ○ | — | ○ | `Properties.PropertyId` と同値の不変結合キー。 |
| `RelatedWorkCode` | 1行テキスト | — | — | ○ | 有償修繕に発展した場合の `WorkHistory.WorkId`。それ以外は空欄。 |
| `Customer` | Lookup (`CustomersV1.CustomerId`) | — | — | SharePoint 管理 | 任意の画面ナビ用。キー文字列を正本にし、Lookup 列は1列のみ追加。 |
| `Property` | Lookup (`Properties.PropertyId`) | — | — | SharePoint 管理 | 任意の画面ナビ用。キー文字列を正本にし、Lookup 列は1列のみ追加。 |

親参照未解決のレコードを移行時に誤結合しないよう、コード列は Lookup の値とは独立して検証する。1ビューの Lookup / Person 列は合計12列以下とし、本設計の関連 Lookup は最大2列。担当 `AssignedTo` は初期案ではテキストとし、Person 列にする場合もこの上限に算入する。

### 2.2 業務列

| 列 | 型 | 必須 | 索引 | 値・用途 |
|---|---|---:|---:|---|
| `Status` | Choice | ○ | ○ | `未対応` / `調査中` / `手配中` / `対応中` / `完了` / `クローズ`。 |
| `Category` | Choice | ○ | ○ | `定期点検` / `不具合・修繕` / `クレーム` / `保証請求` / `設備トラブル` / `その他`。Salesforce 元値との対応は移行前に確認。 |
| `Priority` | Choice | — | — | 優先度の値は業務確認後に確定（要追加確認）。 |
| `AssignedTo` | 1行テキスト | — | — | 担当者識別。Person 型採用の要否は権限・運用検証後に決める。 |
| `ReceivedOn` | 日付のみ | ○ | ○ | 受付日。 |
| `ScheduledOn` | 日付のみ | — | ○ | 点検・訪問・対応予定日。 |
| `CompletedOn` | 日付のみ | — | — | 完了日。 |
| `WarrantyType` | Choice | — | — | `火災` / `10年設備` / `20年長期` / `シロアリ` 等。正式値と適用条件は要追加確認。 |
| `IsBillable` | Choice | ○ | — | `無償` / `有償発展`。有償発展時は `RelatedWorkCode` を設定し、会計金額は本リストに持たない。 |
| `Summary` | 1行テキスト | ○ | — | 対応の短い要約。実顧客情報・機微情報は設計資料、サンプル、PRに記載しない。 |
| `ResolutionNote` | 複数行テキスト（プレーン） | — | — | 対応結果。運用上必要な範囲に限定し、機微情報を記録しない。 |

Choice の未確認選択肢は推測で固定しない。列の内部名・最大長・入力規則・採番形式は HIGH スキーマ PR で確定し、既存の schema 定義と契約に整合させる。

### 2.3 5,000件閾値を考慮した索引

1,183件相当の移行開始前に、頻繁に絞り込む列を索引化する。SharePoint のインデックス列上限20列に対し、以下7列を本案の索引対象として予約する。

| # | 列 | 用途 |
|---:|---|---|
| 1 | `AfterServiceId` | 主キー検索、重複照合 |
| 2 | `CustomerCode` | 顧客カルテ・顧客別履歴 |
| 3 | `PropertyCode` | 物件別履歴 |
| 4 | `RelatedWorkCode` | 有償修繕との連携・孤児確認 |
| 5 | `Status` | 未完了一覧・ボード |
| 6 | `Category` | 点検予定・種別別抽出 |
| 7 | `ReceivedOn` | 受付日範囲検索・運用集計 |

`ScheduledOn` も頻繁に使う見込みのため、上記7列に加えて索引化する場合は計8列。SharePoint の環境別制約は実装時に管理者が確認し、20列枠を超えない。`Person` / `Lookup` の複合フィルターでは最初の索引列に選択性の高い列を置き、5,000件を超える前に実クエリで検証する。

## 3. 標準ビュー・ボード

ビューの条件に `Neq`（不等号）を使わず、許容値を `Eq` と `Or` で列挙する。状態値の追加・変更時は該当ビュー条件も同じ PR で更新する。

| ビュー | 表示・フィルター | 用途 |
|---|---|---|
| 未完了アフターボード（KANBAN） | `Status Eq 未対応 Or 調査中 Or 手配中 Or 対応中` を条件式で列挙。カードは `Status` ごとにグループ化し、`Priority`、`ScheduledOn`、`PropertyCode`、`Summary` を表示。 | 対応中案件の見える化。完了・クローズは条件に含めない。 |
| 定期点検予定 | `Category Eq 定期点検`、`Status Eq 未対応 Or 調査中 Or 手配中 Or 対応中`、`ScheduledOn` 昇順。 | 期限が近い点検の確認。予定日未設定は別途入力対象として抽出。 |
| 物件別アフター履歴 | 本 PR での静的標準ビュー実装は `GroupBy PropertyCode`（`Collapse="TRUE"`）＋ `OrderBy ReceivedOn` 降順（SharePoint 静的 CAML には動的パラメータを埋め込めないため）。単一物件の URL フィルター連携（`?FilterField1=PropertyCode&FilterValue1=<PropertyId>&FilterType1=Text`）は SharePoint 検証環境の `物件` リスト `PropertyId` 列へ適用済みだが、リポジトリの `provisioning/views/column_formatting/Properties.PropertyId.column.json` への反映は別 PR（PR #197 / Item #62）で追従中（本 PR 単体時点の現行書式のリンク先は `WorkHistory` のみ）。 | 物件単位でのアフター履歴のグルーピング展開確認（および別 PR 反映後の物件リストからの単一物件ドリルダウン）。 |
| 顧客カルテ連携 | `CustomerCode` をカルテ側の結合キーに用い、関連するアフター件数・最新受付日・未完了件を表示する案。 | SharePoint の標準ビュー間連動は未確認。まず顧客コードで絞れるリンクまたは Power Query 集計を用意する。 |

ボードやフォームで表示する Lookup / Person 列は必要最小限にする。標準ビューで動的な顧客・物件選択連動ができるかは実機で別途検証する。

## 4. Excel Power Query 集計連携

`AfterService`、`Properties`、`CustomersV1`（有償発展の照合時は `WorkHistory`）を読み込み、`PropertyCode` / `CustomerCode` / `RelatedWorkCode` のテキストキーで結合する。SharePoint Lookup の表示値を結合キーにしない。

| 出力 | 主な条件・指標 |
|---|---|
| アフター管理DB | 受付・カテゴリ・状態・担当・予定・完了・物件・顧客の一覧。集計粒度はアフター1件。 |
| 未対応・手直し中一覧 | `Status Eq 未対応 Or 調査中 Or 手配中 Or 対応中`。期限超過は `ScheduledOn` と基準日から Excel 側で算出する。 |
| 築年数・おうち記念日点検対象 | `Properties` の引渡日を起点に1年・5年・10年の対象日を Excel 側で算出し、点検済み履歴を `PropertyCode` と `Category` で照合する。元となる日付・保証条件が欠けている場合は対象判定を「要確認」とする。 |
| 整合チェック | 顧客・物件・工事の孤児キー、キー重複、状態別件数を表示する。金額集計は AfterService から行わない。 |

Power Query は参照・集計用とし、実顧客データのサンプルを docs やリポジトリに保存しない。更新頻度、利用権限、抽出対象は Excel v4 設計で別途確定する。

## 5. 関連資料

- [Issue #95 スプリント計画](ISSUE_95_SPRINT_PLAN.md)
- [スキーマ追加計画](../migration/SCHEMA_ADDITIONS_PLAN.md)
- [Salesforce 棚卸し整合](../migration/SALESFORCE_ALIGNMENT_1129.md)
- [顧客ライフサイクル設計](../customer_data/CUSTOMER_LIFECYCLE_DESIGN.md)
- [顧客カルテ実装方式](../customer_karte/IMPLEMENTATION_OPTIONS.md)
