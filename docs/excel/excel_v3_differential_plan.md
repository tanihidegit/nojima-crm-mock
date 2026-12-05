# Excel v3 差し替え計画（Payments 含む全 schema 整合）— 差分計画

> [!NOTE]
> 状態: **設計のみ（LOW・docs/仕様のみ）**。xlsx・schema・ツール・SharePoint 実機は**変更しない**。Refs #60 #112
> 正本: `provisioning/schema/lists.json`（schemaVersion 1、Payments 追加後＝PR #221 反映済み）。
> 関連: [EXCEL_V3_POWERQUERY_DESIGN](../dashboard/EXCEL_V3_POWERQUERY_DESIGN.md) / [Payments 設計](../payments/payment_management_design.md) / 移行手順 [excel_v3_migration_runbook](excel_v3_migration_runbook.md) / テスト [excel_v3_test_plan](excel_v3_test_plan.md)

## 0. 前提の確認（依頼文との差異を先に明記）

リポジトリを実読した結果、依頼文の前提と次の点が異なる。計画はこの実態に合わせた。

| # | 依頼文の前提 | 実態（根拠） | 本計画での扱い |
|---|---|---|---|
| 1 | v2 は SharePoint Lists 由来で、v3 で Opportunities 等の選択肢が変わる | **v1/v2 は静的な架空30件の貼付け**で SharePoint に接続していない（[EXCEL_V2_DESIGN](../dashboard/EXCEL_V2_DESIGN.md)）。v2 に Opportunities／Payments／AfterService は存在しない | 「選択肢変更」は v2 内の変更ではなく、**v2 が前提とした旧語彙と現 schema の差**として整理（§2.2） |
| 2 | v3 はこれから作る | `dist/dashboard/CRM_役割別ダッシュボードv3_連動.xlsx` が**雛形として既にある**（3リスト: CustomersV1/Properties/WorkHistory のみ接続、実機未検証・接続先プレースホルダー） | 本計画の「v3」は**この雛形を全 schema に拡張した完成形**。ファイル名は PO 決定まで仮（§1.3） |
| 3 | 現行 v1 は検証環境と件数が乖離 | 乖離の**実測記録はリポジトリ内に無い**。v1 は静的30件なので、検証環境の件数と一致しないのは設計上当然 | 乖離の原因は「静的 vs 接続」。実測値は [テスト計画](excel_v3_test_plan.md) T1 で取得する（**未確認**） |
| 4 | 列追加: Opportunities.Property/PropertyCode 等が v2→v3 の差分 | 列自体は `lists.json` に追加済み。ただし v2 には Opportunities が無く、WorkHistory の既存列を使うのは v3 雛形が初 | 「Excel が参照する列」の追加として扱う（§2.3） |
| 5 | `tools/excel_schema_sync` を更新 | **そのようなツールは存在しない**。近いのは `tools/schema_diff`（SharePoint 実体 vs lists.json、Payments は対応済み）。Excel の M コードと schema の整合を見るツールは無い | §6 で新規ツールの要否として指摘（別PR） |

## 1. Excel v3 の全体像

### 1.1 方針
- **M365 標準の Power Query のみ**（追加ライセンス・Power BI・ゲートウェイ不要）。Excel ↔ SharePoint Online（同一テナント）で完結。
- 結合キーは Lookup 列ではなく**冗長テキストコード**（`CustomerCode`／`PropertyCode`／`WorkCode`／`OpportunityCode`）。Lookup は Record で返り扱いにくいため（Payments 設計 §8 と同方針）。
- v1/v2 は**無変更で保持**（参照用）。v3 は別ファイル。

### 1.2 接続リスト（v3 雛形の3 → 全9 へ）

| # | internalName | 表示名 | v1 | v2 | v3 雛形 | v3 完成形 | 用途 |
|---|---|---|:-:|:-:|:-:|:-:|---|
| 1 | CustomersV1 | 顧客V1(検証用) | 静的 | 静的 | 接続 | 接続 | 営業ビュー |
| 2 | Properties | 物件 | 静的 | 静的 | 接続 | 接続 | 設計ビュー・築年算出 |
| 3 | WorkHistory | 工事履歴 | 静的 | 静的 | 接続 | 接続 | 工事ビュー・入金の親 |
| 4 | ActivityLogs | 活動履歴 | — | 静的 | **対象外** | 接続 | 活動サマリー（v2 の機能を接続化） |
| 5 | Opportunities | 商談 | — | — | — | **接続（新規）** | 商談フェーズ別件数・見込金額 |
| 6 | AfterService | アフター管理 | — | — | — | 接続（新規・任意） | 未完了アフター件数 |
| 7 | **Payments** | 入金管理 | — | — | — | **接続（新規）** | 入金ビュー（§3） |
| 8 | Vendors | 業者マスタ | — | — | — | 対象外 | 参照データのみ。Excel 集計の要件なし |
| 9 | SubcontractAssignments | 協力業者割当 | — | — | — | 対象外 | 同上 |

> 範囲は段階導入を推奨: **段階1** = 雛形の3リスト＋Payments（本計画の必須）、**段階2** = ActivityLogs／Opportunities、**段階3** = AfterService（任意）。段階ごとに [テスト計画](excel_v3_test_plan.md) を回す。

### 1.3 シート構成

| シート | v1 | v2 | v3 完成形 | 備考 |
|---|:-:|:-:|---|---|
| 営業 | ○ | ○ | ○（継続） | 数式は v1 と同構造。参照終端を 1005 行へ（雛形で実施済み） |
| 工事 | ○ | ○ | ○（継続） | WorkStatus 8 段階で集計（§2.2） |
| 設計 | ○ | ○ | ○（継続） | |
| データ | ○（A5〜 静的） | ○ | ○（Power Query テーブル） | 手入力禁止（更新で上書き） |
| ActivityLogs / 活動サマリー | — | ○ | ○（段階2） | 接続化。v2 の静的版は参照用に保持 |
| 商談サマリー | — | — | ○（段階2・新規） | フェーズ別件数、終了区分別、見込金額 |
| **入金サマリー** | — | — | **○（新規）** | §3 |
| **入金データ** | — | — | **○（新規）** | `Payments` クエリの読込先テーブル（`WorkHistory` と `WorkCode` で結合した列を含む） |

ファイル名: 雛形 `…v3_連動.xlsx` を拡張する場合は**同名上書きを避け**、別名（例 `…v3_連動_入金対応.xlsx`）で生成して PO が命名を決める（未決）。

## 2. v2 → v3 の差分

### 2.1 追加リスト
- **Payments（入金管理・19 列）**: 新規接続。v1/v2 に相当物なし。商談連携列と空の予定金額を含む詳細列は [Payments 設計 §2](../payments/payment_management_design.md)。
- 併せて Opportunities（22 列）、段階3 で AfterService（19 列）。

### 2.2 選択肢の変更（v2 が前提とした旧語彙 → 現 schema）

Excel の COUNTIFS は文字列完全一致で数える。選択肢の綴りが違うと**エラーにならず 0 件**になるため、最重要の差分。

| 列 | 現 schema の選択肢（正本） | Excel 側の影響 |
|---|---|---|
| `WorkHistory.WorkStatus`（8 段階） | 図面確定／建築確認申請許可済み／デザイナー打合せ完了／発注会完了／着工／上棟／大工完了／引き渡し | v3 雛形のビルダーは 8 段階（`WSTAT`）で集計済み。ただし [EXCEL_V3_POWERQUERY_DESIGN](../dashboard/EXCEL_V3_POWERQUERY_DESIGN.md) と [SETUP Step5](../dashboard/EXCEL_V3_SETUP_PROCEDURE.md) の「計画+施工中／完成引渡済」という旧語彙が**文書側に残存**。文書を 8 段階の集計区分（施工中=着工〜大工完了 等）に合わせる |
| `Opportunities.Phase`（SF 7 段階） | 1.資料請求/問い合わせ／2.初回接客／3.資金計画／4.土地提案/決定／5.プラン申込/概算見積り／6.プラン修正/本見積り／7.契約 | 新規の商談サマリーで使用。番号付きなので文字列ソートで順序が保たれる。`WorkHistory.OpportunityPhase` も同じ 7 値 |
| `WorkHistory.Source`（登録元） | システム入力／過去取込／**Opportunity転記**／Opportunity転記(廃棄) | 追加値。**`Opportunity転記(廃棄)` は集計から除外**する（廃棄行を売上に数えない）。除外要否は PO 確認事項（§7） |
| `Payments.PaymentStatus` | 請求前／請求中／入金済／一部入金／未入金／取消 | 入金サマリーで使用。`取消` は金額集計から除外（Payments 設計 §8） |
| `Payments.PaymentType` | 契約金／中間金／最終金／追加工事費／小口／その他 | 種別別の内訳 |

### 2.3 Excel が参照する列の追加・変更

| 対象 | 列 | 種別 | 影響 |
|---|---|---|---|
| Opportunities | `Property`(Lookup)／`PropertyCode`(Text) | 参照追加 | 結合は `PropertyCode`（Text）。Lookup 列は M で展開しない |
| WorkHistory | `Opportunity`(Lookup)／`OpportunityCode`(Text) | 参照追加 | 商談→工事→入金の鎖（Payments 設計 §5）を Excel で辿る際の結合キー |
| WorkHistory | `Source` | 選択肢追加（上表） | 除外条件に使用 |
| WorkHistory | `Amount`（Currency・円） | **列名・単位の不一致（要修正）** | §2.4 |
| WorkHistory | `AssignedToPerson` 等 M365 User 列 | 参照任意 | Record で返る。Excel では従来の Text 列 `AssignedTo` を使い、User 列は展開しない |

### 2.4 現 v3 雛形の M コードと現 schema の不一致（本計画で発見）

雛形の M（`docs/dashboard/excel_build/build_role_xlsx_v3.py`）が `Table.SelectColumns(…, MissingField.UseNull)` で選ぶ列名のうち、**現 `lists.json` に存在しない列**がある。`MissingField.UseNull` のため**エラーにならず null で通ってしまう**（金額が黙って空になる）。

| 雛形の列名 | 現 schema | 対応案 |
|---|---|---|
| `SalesAmountMillionYen`（百万円） | `Amount`（Currency・**円**） | 列名を `Amount` に変更し、百万円表示が必要なら M で `/ 1000000` を算出列にする。**単位の取り違えに注意**（円と百万円） |
| `PropertyName` | `BuildingName` | 列名置換 |
| `Title`（工事・顧客） | schema 未定義（SharePoint 既定の Title） | 使用実態を確認（未確認）。使わないなら選択から外す |

差し替え時に必ず解消する。`MissingField.UseNull` を `MissingField.Error` に変えて、列欠落を検知可能にすることを推奨（[テスト計画](excel_v3_test_plan.md) T6）。

## 3. Payments を Excel v3 で扱うビュー

データ源は `Payments` を `WorkCode` で `WorkHistory` に結合（LeftOuter）。`取消` は金額から除外。出典の指標定義は [Payments 設計 §8](../payments/payment_management_design.md)。**Payments は会計の正本ではなく参照用**（既決: [PO_DECISIONS_2026-11-22](../go-nogo/PO_DECISIONS_2026-11-22.md) の売上正本の決定。Payments 設計書が「PO決定 #6」として引用。**本書 §7 の番号とは別体系**）で、売上は `WorkHistory.Amount`／`SalesRecordedOn` を別系列で持つ。金額の税込／税抜は未決で、Excel は推測せずそのまま表示する（詳細は [§7 #6](#7-未確定事項po-確認) 参照）。

### 3.1 月次入金サマリ
| 指標 | 集計 |
|---|---|
| 入金予定額 | `DueDate` の年月ごとに `Amount` 合計（`取消` 除く） |
| 入金実績 | `ReceivedDate` の年月ごとに `ReceivedAmount` 合計 |
| 未回収残 | `請求中`／`未入金`／`一部入金` の `Amount − ReceivedAmount` 合計。期日超過分を別掲 |
| 売上との併記 | `WorkHistory.SalesRecordedOn`（売上計上月）と `ReceivedDate`（入金月）は**別概念**として 2 系列で並べる |

形式: ピボット（行=年月、値=上記）＋折れ線/棒グラフ。数式は COUNTIFS/SUMIFS、ピボットは標準機能。

### 3.2 工事別入金状況
- 1 行 = 1 工事（`WorkCode`）: 請求額計／入金済額計／未回収残／最終入金日／`WorkHistory.Amount` との差（Payments 設計 R1〜R4 の検知列として表示のみ）。
- 入金行のない工事（R3: 入金行の作成漏れ）も出すため、**WorkHistory を左**に LeftOuter。

### 3.3 未入金一覧
- 条件: `PaymentStatus ∈ {請求中, 未入金, 一部入金}` かつ `DueDate < 今日`（延滞は保存せず導出。Payments 設計 §4.3）。
- 列: `PaymentId`・`WorkCode`・種別・請求額・入金済額・残額・期日・超過日数。**顧客名・`BankAccount`・`Memo` は載せない**（個人情報・機微情報。Excel は配布されやすいため）。
- 既知の制約: 雛形同様、固定表は更新で並びが追従しない。Power Query 側で抽出する（`Payments` クエリで `Table.SelectRows`）。

## 4. v1 → v3 の全差分（v1 使用中の管理者向け）

| 項目 | v1 | v3 完成形 | 管理者がすること |
|---|---|---|---|
| データ | 架空30件の静的貼付け | SharePoint Lists を Power Query で取得 | 接続先 URL を実環境に設定。**初回に件数が大きく変わるのは正常**（静的→実データ） |
| 件数 | 固定（30） | 検証環境の件数に追従 | 更新して件数が検証環境と一致することを確認（[T1](excel_v3_test_plan.md)） |
| 数式参照範囲 | 〜35 行 | 〜1005 行 | 1,000 件超は再延長 |
| 算出列 | 生成時固定 | M で算出（会計年度・築年数等） | なし（築年数は「実行年 − BuiltYear」で年が変われば変動） |
| 工事状況 | 旧区分 | 8 段階 | 集計区分（施工中＝着工〜大工完了）を周知 |
| 新規シート | — | 活動サマリー（段階2）・商談サマリー（段階2）・入金サマリー／入金データ | 配布先と閲覧権限の確認（§5） |
| 更新操作 | 手作業 | 開く時／`Ctrl+Alt+F5`／定期 | デスクトップ版 Excel で更新（ブラウザ版不可） |
| v1 ファイル | 稼働 | **保持（上書き禁止）** | 参照用に保管（[runbook §3](excel_v3_migration_runbook.md)） |

## 5. v2 → v3 の差分（v2 使用中のメンバー向け）

| 項目 | v2 → v3 | メンバーの操作 |
|---|---|---|
| 営業/工事/設計 | 見た目・数式は同じ。値が実データになる | 開いたら「コンテンツの有効化」を押す |
| 活動サマリー | 静的 → 接続（段階2） | 同上。v2 の静的版は参照用 |
| 新シート | 入金サマリー（段階1）／商談サマリー（段階2） | 入金は**閲覧権限のあるメンバーのみ**取得可。権限が無いと入金データが空になる可能性（エラー表示にならない場合あり。[テスト T8](excel_v3_test_plan.md)） |
| 工事状況の見方 | 8 段階 | 「施工中」＝着工〜大工完了、「完成引渡」＝引き渡し |
| 手入力 | `データ` シートへの貼付け | **不可**（更新で上書き）。数値がおかしい時は編集せず管理者へ |

**権限の注意**: 入金データの見える範囲は各ユーザーの Payments 閲覧権限に従う。Payments の役割別権限は [role_dashboards_runbook_v3 §3.1](../dashboard/role_dashboards_runbook_v3.md) のとおり**別PRで付与待ち**（営業=Read／工事=Read／設計=−／管理者=Full の案）。権限付与前は入金シートを配布しない。

## 6. 既存ツールとの整合（本PRは指摘のみ・変更は別PR）

| ツール | 現状 | 指摘 |
|---|---|---|
| `tools/excel_schema_sync` | **存在しない** | 新規が必要か PO 判断（下記 N1） |
| `tools/schema_diff/schema_diff.py` | SharePoint 実体 vs `lists.json`。Payments 含む 9 リスト・139 列に対応済み（`tools/schema_diff/tests`） | **変更不要**。ただし Excel の M は見ない |
| `docs/dashboard/excel_build/build_role_xlsx_v3.py`／`check_role_xlsx_v3.py` | 3 リスト・§2.4 の列名不一致あり | **別PR**: Payments 追加、`SalesAmountMillionYen`→`Amount`、`MissingField.Error` 化、旧語彙の整理 |
| N1（提案） | — | M コード内の列名が `lists.json` に実在するかを検査する**オフラインチェック**（`check_role_xlsx_v3.py` への追加で足りる見込み）。`MissingField.UseNull` の黙殺を CI で防ぐ。別PR・コード変更のため独立レビュー要否は別途判断 |

## 7. 未確定事項（PO 確認）

各項目は **PO が YES／NO／条件付きYES（条件を併記）で回答**する。未回答の項目は既定案で進めず、該当作業を保留する。「別PR」＝本PRとは別に出す Excel 雛形・ビルダーの修正PR。

| # | 確認事項（YES/NO で答える形） | 推奨 | 影響する作業 |
|---|---|---|---|
| 1 | `WorkHistory.Source = Opportunity転記(廃棄)` の行を Excel 集計から**除外してよいか** | YES | 工事ビューの件数・売上（§2.2） |
| 2 | v3 完成形を**別名の新規ファイル**として作成・配置してよいか（雛形の上書きは禁止）。名称・配置先は条件として併記 | YES（名称は PO 指定） | runbook §4.1 |
| 3 | 段階導入（段階1＝3リスト＋Payments を先行、段階2＝ActivityLogs／Opportunities、段階3＝AfterService）でよいか | YES | §1.2 |
| 4 | 入金サマリーを**Payments 権限付与の別PRが完了するまで配布しない**でよいか | YES | §5・テスト T8 |
| 5 | 工事金額の表示単位は**円のまま**でよいか（NO の場合は百万円表示を M の算出列で追加） | YES（円） | §2.4 |
| 6 | **税区分判断**: Payments の税込／税抜は schema 設計側で未決（Payments 設計 §2・§8）。Excel では**そのまま表示し、税区分を推測・換算しない**でよいか | YES | §3 入金ビュー |
| 7 | **M コード修正別PRの期限**: 雛形 M コードの列名修正（§2.4）を行う別PRを、**v3 移行開始（runbook §2 の手順1）までにマージ完了**とし、その期限日を決められるか。期限日を条件として併記（例: 「YYYY-MM-DD までにマージ。未達なら移行開始を延期」）。未マージのまま移行を開始する運用は**不可**（runbook §4.3） | YES（期限日を指定） | 移行開始日全体のスケジュール |
| 8 | **集計区分の確定**: (a) 金額の集計粒度（請求額／入金済額／未回収残／取消の4区分）でよいか (b) 月次を既定とし四半期・年次の切替を設けるか (c) 顧客区分（個人/法人）・工事区分（通常/小口）別の内訳を設けるか。a〜c を個別に YES/NO | (a) YES (b) 月次のみ先行 (c) 段階2以降 | §3 の入金ビュー設計 |
| 9 | **除外条件の確定**: (a) `PaymentStatus=取消` を金額集計から除外し、件数のみ別掲してよいか (b) テストデータ（`RunId` が検証・ロード用マーカーの行）を除外する場合のマーカー値の指定（条件として併記） (c) 対象期間外データ（例: 会計年度外の `DueDate`／`ReceivedDate`）を期間指定で除外するか、全期間を表示するか | (a) YES (b) PO がマーカー値を指定 (c) 全期間表示＋期間切替 | §3・テスト T4・T9 |
| 10 | **各段階の完了境界**: 下表の完了判定でよいか（各段階の YES をもって次段階へ進む） | YES | 全体 |

### 7.1 各段階の完了境界（#10 の案）

| 段階 | 内容 | 完了判定（すべて満たす） |
|---|---|---|
| 1 | 別PRで M コード修正完了 | 別PRがマージ済み。`Amount`／`BuildingName` 等へ列名修正、`MissingField.Error` 化。列名が `lists.json` に実在することをオフラインチェックで確認（§6 N1 が未整備なら手動照合記録）。Codex 独立レビュー合格 |
| 2 | v3 Power Query 接続 | sandbox で全接続クエリの更新が成功。[テスト T1（件数整合）・T2（表示検証）・T3（時間計測）] が PASS または PO 許容、認証 [T7] 結果記録済み |
| 3 | ピボット・ダッシュボード更新 | 入金サマリー・工事別入金状況・未入金一覧が [T4・T5] で PASS。権限付与後に [T8]（付与前は「未確認」で PO が許容可否を判断） |
| 4 | 本番展開 | 本番サイトへの適用を PO が別途承認（本計画の範囲外）。[T10 回帰] PASS、v1/v2 の退避コピー確認済み、周知完了、切り戻し基準（runbook §7）を確認済み |

## 8. 検証状況と限界
- 本書は `lists.json`・既存 docs・既存 xlsx（構造のみ）の**実読に基づく設計**。実機 Excel／SharePoint／Power Query の動作は**未検証**。
- 件数乖離の実測、リフレッシュ時間は [テスト計画](excel_v3_test_plan.md) で実機取得する（本書では数値を主張しない）。
