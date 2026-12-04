# ライフサイクル横断 冪等性・復旧ギャップマトリクス（Item #104）

- **状態**: **docs-only・LOW**。契約・物件・工事履歴・アフター管理の冪等性・復旧について、既存成果に対する**差分と未実装事項**だけを記録する。
- **基準**: `origin/main` `7895a84`（PR #208 / #217 / #218 / #219 反映後）。
- **実施していないこと**: スキーマ・コード・実データ・資格情報・権限の変更、SharePoint / Salesforce への接続・アクセス、フロー・アプリの作成、マージ。本書は読み取りのみで作成した。
- **スコープ外（Payments）**: Payments（入金管理）は設計 PR [#221](https://github.com/tanihidegit/nojima-crm-mock/pull/221)（`feat/payments-list-design`）で別管理中のため、本書の対象外とする。Payments のライフサイクル（冪等性・復旧・取消）は別添扱いとし、§2.5・§3 B9・§3.1 に **TBD** として場所だけ確保した。**#221 マージ後に本書を更新する**（更新までは Payments について本書から何も読み取らないこと）。
- **本書の位置づけ**: 以降の PR（HIGH スキーマ PR、PA 実装 PR、移行 PR）が参照する**設計チェックリスト**。各「提案」は決定ではなく、PO / HIGH ゲートを通すまで正本ではない。

## 0. 既存成果との重複回避

既存の記述は繰り返さず、リンクで参照する。本書が追加するのは §1 の差分、§3 の書込境界別の復旧判定表と §3.1 の取消・ロールバック判定、§4 のゲート表、§5 の実環境確認項目である。

| 既存成果 | 既に書かれていること（本書では再掲しない） | 本書が追加するもの |
|---|---|---|
| [`lifecycle_idempotency_audit.md`](../flows/lifecycle_idempotency_audit.md)（#208） | 段階別の不足の指摘、追補が必要な 5 項目（契約複数可否・物件キー・アフターイベントID・書込境界表・移行キー） | 5 項目のうち「書込境界表」を §3 で具体化。残る項目は §4 のゲートに分解 |
| [`opportunity_input_flow_audit.md`](../flows/opportunity_input_flow_audit.md)（#217） | 入力フロー全体の実行可否マトリクス、成果物ドリフト、P0〜P2 ブロッカー | 冪等性・復旧に特化した差分（§1）。ブロッカー表の再掲はしない |
| [`opportunity_to_work_power_automate_design.md`](../flows/opportunity_to_work_power_automate_design.md)（#200） | 商談→工事の L1–L5 ロック、412 分岐、`WorkId` 採番リトライ、部分失敗カタログ | 同方式を契約・物件・アフターへ**そのまま流用できるか**の判定（§2） |
| [`PROPERTY_OPPORTUNITY_AFTERCARE_IMPLEMENTATION.md`](../customer_data/PROPERTY_OPPORTUNITY_AFTERCARE_IMPLEMENTATION.md) | 契約成立時の物件冪等作成方針、RunId・対応表、部分失敗の原則 | 方針を実行可能にするための**保存先列・ロック・ログの欠落**（§1） |
| [`CONTRACTS_LIST_DESIGN.md`](../roadmap/CONTRACTS_LIST_DESIGN.md) / [`AFTER_SERVICE_LIST_DESIGN.md`](../roadmap/AFTER_SERVICE_LIST_DESIGN.md) / [`AFTER_SERVICE_MIGRATION_PLAN.md`](../roadmap/AFTER_SERVICE_MIGRATION_PLAN.md) | リスト列、責務境界、移行投入・ロールバックの一般手順 | 他文書との**矛盾・循環**（§1 D1, D2, D5） |

## 1. 分類凡例と新規に確認した差分

### 1.1 状態の凡例

| 記号 | 意味 | 根拠の種類 |
|---|---|---|
| **S** | 実装済み（合成 / offline） | `tools/` のコードと合成データのテストで実行可能。実環境では未実行 |
| **D** | 設計のみ | docs に記述があるが、コード・スキーマ・フローは存在しない |
| **N** | 未定義 | 設計書にも記述がない、または文書間で矛盾して決められない |
| **U** | 実環境で未検証（live / unverified） | sandbox・本番で挙動を確認していない。S・D と併記され得る（例 `S/U`） |

実環境の確認状況は Item #75 の棚卸し（[`powerapps_crm_inventory_20261203.md`](../../evidence/powerapps_crm_inventory_20261203.md)）を最新の根拠とする。Power Automate フローは 0 件、CRM 用アプリは 0 件であり、**フローに関する記述はすべて U** である。

### 1.2 #208 / #217 に対する差分（本書で新たに確認した事実）

| # | 差分 | 根拠 | 影響 |
|---|---|---|---|
| **D1** | **契約・工事・物件の作成順序が循環する。** `Contracts.WorkId` は必須 Lookup（[`CONTRACTS_LIST_DESIGN.md`](../roadmap/CONTRACTS_LIST_DESIGN.md) §2）。一方、`WorkHistory` の新規作成は確認済み物件が前提（PO 承認 Item #69、[`transition.py`](../../tools/opp_to_work/transition.py) `_validate_customer_and_property` 176 行〜）。物件は「契約成立時のフローが `Contract/OpportunityId` を冪等キーに作成する」（入力設計 26 行）とされる。契約が工事を要し、工事が物件を要し、物件が契約をキーにする。 | 3 文書の突合 | **契約を物件作成の冪等キーにできない**（契約レコードがその時点で存在し得ない）。キーは `OpportunityId` 単独か、契約リスト側の必須条件を変えるかの PO 決定が必要（§4 G1） |
| **D2** | **`WorkHistory.ContractCode` は存在するが、遷移ハーネスは設定しない。** 列は索引付き・非一意で定義済み。`transition.py` の作成ペイロードは `ContractStatus` / `ContractSignedOn` のみを設定（253–254 行）。 | `provisioning/schema/lists.json`（`ContractCode`）、`transition.py` 226 行〜 | 契約キーでの工事再発見は**現状どの経路でも不可能**。#208 の「契約主体の保存モデルが未確定」を補強する具体的な未接続箇所 |
| **D3** | **`Properties.RunId` と `WorkHistory.RunId` はあるが、`AfterService` と `ActivityLogs` に `RunId` 列がない。** AfterService の移行計画は「一意な `AfterServiceId` と移行 RunId を付ける」「今回の RunId で作成した行だけを特定する」を要求する。 | `lists.json`（`AfterService` 19 列 / `ActivityLogs` 11 列に `RunId` なし）、[`AFTER_SERVICE_MIGRATION_PLAN.md`](../roadmap/AFTER_SERVICE_MIGRATION_PLAN.md) 82–99 行 | **移行計画のロールバック手順（RunId 単位の行特定）が AfterService で実行不能**。HIGH スキーマ PR が必要。`Properties.RunId` / `WorkHistory.RunId` も索引付き・非一意で、**バッチ識別子であって安定キーではない** |
| **D4** | **監査ログは物件・契約・アフターのキーを持てない。** `ActivityLogs` の参照列は `CustomerId`（必須）と `WorkId` のみ。`_log_activity` は顧客が解決できない場合 `None` を返し、ActivityLogs 行を作らない（`transition.py` 117–175 行、`cust_sp_id is None` 分岐）。RunId は `Summary` 文字列に埋め込まれ、構造化されていない。 | `lists.json`、`transition.py` 117–175 行 | 物件・アフターの失敗・曖昧判定を**キーで検索できる監査証跡が存在しない**。顧客未解決時は SharePoint 側に痕跡が残らない（メモリ上の `record_audit_event` のみ・S/U） |
| **D5** | **ActivityLogs 自体は冪等でない。** `_log_activity` は呼び出しごとに `create_item` し、(商談, ErrorCode, 試行) の重複排除キーがない。ActivityLogs には業務キー列がなく、`loader.py` でも「キーなし・ファイル順採番」の plan-only 扱い（36–40 行）。 | `transition.py` 117–175 行、`tools/loader/loader.py` 34–40 行 | 再試行回数に比例してログ行が増える。監査は**追記専用の事実記録**としては成立するが、「同一事象の再記録」と「新規事象」を区別できない |
| **D6** | **書込み系の冪等ローダ・クライアントは 3 リスト限定。** `loader.py` の `DATASETS` は `CustomersV1` / `Properties` / `WorkHistory`、`graph_client.py` の `KEY_RE`（`[CBW][0-9]{4,}`）と `KEY_COLUMN` も同 3 リスト。`AfterService`（`AS-…`）・`Opportunities`（`OPP-…`）・`Contracts` を同一キー再照合で投入する経路がない。read-back による二重 POST 防止（タイムアウト後は読み戻し）は 3 リストでのみ S。 | `loader.py` 29–40 行、`graph_client.py` 38–40 行、`tools/sandbox_client/tests/test_idempotency.py` | 移行・Graph 経路の冪等性は**アフター・商談に未拡張**。PA 経路（REST）とは別系統なので両方に必要 |
| **D7** | **ロック列のスコープが「工事作成」限定。** `Opportunities.WorkCreationLock` / `LockToken` は商談→工事用で、物件作成・契約作成を同一ロックで直列化する設計は存在しない。TTL は 600 秒（`transition.py` 33 行）。 | `transition.py` 33 行、#200 §4.2 | 物件作成を工事作成と同じロック下に置くなら、TTL 内に 2 段書込を完了させるか、ロック範囲の拡張設計（HIGH）が要る。別ロックなら競合順序の定義が要る |
| **D8** | **採番衝突リトライは `WorkId` のみ。** `WorkId` は最大値＋1 採番と一意制約衝突の最大 3 回リトライ（#200 §5.2）。`PropertyId` / `AfterServiceId` / `ContractId` の採番方式・衝突時動作は未定義（AfterService 設計は「採番形式はスキーマ PR で確定」）。ごみ箱内行による ID 再利用の注意（§5.2 の運用上の注意）も他リストでは未検討。 | #200 §5.2、`AFTER_SERVICE_LIST_DESIGN.md` §2.1 | 一意制約はあっても、採番の競合を**どう再試行するかが決まらない** |

---

## 2. 対象別マトリクス

各表の列は「現状（根拠）」「状態」「ギャップ・差分」。状態は §1.1 の記号。**工事履歴のみ S の実装が存在し、契約・物件・アフターは D / N が中心**である。

### 2.1 契約（Contract）

| 観点 | 現状（根拠） | 状態 | ギャップ・差分 |
|---|---|---|---|
| 安定キー | `Contracts` リストは `lists.json` に**存在しない**。設計案では `ContractId`（採番・一意性は schema PR で確定）。`WorkHistory.ContractCode` は列のみ（D2）。 | **N** | リスト・キー・一意制約・採番がない。D1 の循環の解消が先 |
| 重複防止 | 商談 1 : N 契約の可否が未決（[`CONTRACTS_LIST_DESIGN.md`](../roadmap/CONTRACTS_LIST_DESIGN.md) §4）。暫定の `WorkHistory.ContractStatus='本契約'` 転記は工事作成と同一書込のため、工事の冪等性に従属する（S/U）。 | **N**（暫定のみ S） | 追加契約・変更契約を**同一契約の再送と区別するキー**（種別＋連番など）が未定。金額の二重計上防止規則もない |
| ロック・再試行・fencing | 専用のロックなし。暫定転記は L1–L5・`LockToken` fencing の保護下（S）。 | **D**（暫定のみ S） | 独立 `Contracts` で複数契約を同時登録する場合の排他が未設計。商談ロックの流用可否は D7 |
| 部分失敗 | 暫定: 工事作成成功＋商談書戻し失敗は `WRITEBACK_FAILED` として C4 復旧（S/U）。独立リストの契約作成〜工事紐付けの失敗は未定義。 | **N** | 「契約作成済・工事参照未設定」「工事に集約値が未反映」などの中間状態の判定・停止・手動解決が未定義（§3 B1, B6） |
| 監査証跡 | 暫定転記は `ActivityLogs` と SharePoint バージョン履歴に依存。契約キーで検索できる証跡はない（D4）。 | **N** | `Contracts` 変更履歴を上書きしない原則はあるが、監査項目（誰が・いつ・どの契約を）の定義がない |
| 未解決ゲート | PO: Salesforce 契約オブジェクトの実項目・1 商談 N 契約・集約規則・`ContractStatus` と `Contracts.Status` の意味差。HIGH: `Contracts` スキーマ PR（独立レビュー必須）。 | — | §4 G1 / G2 / H1 |

### 2.2 物件（Property）

| 観点 | 現状（根拠） | 状態 | ギャップ・差分 |
|---|---|---|---|
| 安定キー | `PropertyId` 一意・必須・索引（S の検証対象）。住所は候補検出用で一意キーではない。**契約・商談のキー列は `Properties` にない**。`RunId` はバッチ識別（D3）。 | **S**（`PropertyId` の検証）/ **N**（作成冪等キー） | 「どの契約・商談から作った物件か」を残す列がなく、**再実行時に作成済み行を機械的に再発見できない**（#208 の指摘を、`RunId` が代替にならない理由で補強） |
| 重複防止 | 同一物件判定は人手（住所・建物名・竣工年の候補）。自動作成・自動統合は禁止。契約成立時の冪等作成フローは**設計のみ**。商談→工事側は物件の**存在・顧客一致の検証ゲート**のみ実装（S）で、作成はしない。 | **D** / ゲートのみ **S** | 作成側の重複防止（再検索キー）が未実装。保存先がなければ、再検索は住所照合に頼ることになり、同一住所の建替え等で誤採用・誤停止の両リスクがある |
| ロック・再試行・fencing | 物件専用のロックなし。`PropertyId` の採番・衝突リトライ未定義（D8）。 | **N** | D7（ロック範囲）と D8（採番）の決定が必要。複数リストにまたがる原子性は SharePoint にない（#208 残リスク） |
| 部分失敗 | 入力設計は「停止し人が判断」「再試行前に子レコードの有無を確認」と原則のみ。物件作成〜`Opportunities.Property` / `PropertyCode` 書戻しの中間状態判定は未定義。商談側は両方一致が工事作成の必須条件（G 系・S）なので、**片方だけ書かれた状態は工事作成が `PROPERTY_REQUIRED` で止まる**（フェイルクローズ、S）。 | **D**（復旧）/ **S**（停止） | 停止はするが、**復旧（どちらを正とするか）は手動**。判定表は §3 B2, B3 |
| 監査証跡 | `PROPERTY_REQUIRED` / `PROPERTY_NOT_FOUND` は `ActivityType='PropertyIssue'` で記録（S）。物件の**作成・採用・統合判断**を記録する証跡は設計外。監視ビュー「要物件確認」は `lists.json` 未反映（別 HIGH）。 | **S**（失敗ログ）/ **N**（作成監査） | D4: 物件キーでログを引けない。作成者・判断者の記録がない |
| 未解決ゲート | PO: 物件作成の冪等キー保存可否・曖昧候補の運用。HIGH: `Properties` キー列追加、監視ビュー追加。 | — | §4 G3 / H2 / H3 |

### 2.3 工事履歴（WorkHistory）

商談→工事は唯一の S 実装であり、設計・テスト・復旧手順は既存文書に揃っている（[#200 設計](../flows/opportunity_to_work_power_automate_design.md)、[遷移仕様](../flows/opportunity_to_work_transition.md)、[ロールバック](../flows/opportunity_to_work_rollback.md)）。以下は**他対象から見た境界の差分**のみを書く。

| 観点 | 現状（根拠） | 状態 | ギャップ・差分 |
|---|---|---|---|
| 安定キー | 3 層キー（`Opportunities.WorkId` / `WorkHistory.OpportunityCode` / `WorkId`＋`RunId`）。`OpportunityCode` は索引のみで**非一意**（`lists.json`）。 | **S/U** | 重複は一意制約でなくフロー側の再検索（`DUPLICATE_WORKID` で fail-closed）で防ぐ。**手動登録の工事行（`OpportunityCode` 空）はこの再検索に現れない** |
| 重複防止 | L3 で `OpportunityCode` 再検索、0 件で作成、1 件で採用、複数で停止（`transition.py` 620 行〜）。 | **S/U** | 契約由来（`ContractCode`）・アフター有償発展由来の工事作成は**別経路**で、この再検索キーが使えない（D2, §2.4） |
| ロック・再試行・fencing | `WorkCreationLock`＋`LockToken` +1 fencing、ETag `If-Match`、通常競合リトライ N=3、`WRITE_OBSOLETE` / `LOCK_FENCED`、TTL 600 秒（`transition.py` 33–34 行、1004–1194 行）。 | **S/U** | ETag・412 の実機挙動、トリガー JSON、`WorkId` 衝突時のエラー応答形式は #200 §10 で**全件未確認（U）**。フロー 0 件 |
| 部分失敗 | `WRITEBACK_FAILED` → C4 復旧、廃棄行の 2 段階スイープ、ロールバックは人が確認して実施。 | **S/U** | **有償発展工事・契約由来工事の作成失敗は同カタログの対象外**（トリガーが「成約」商談限定）。ごみ箱復元と `WorkId` 再利用の衝突は #200 §5.2 に注意のみ（実機 U） |
| 監査証跡 | `ActivityLogs`（PII なし・集約 1 件）＋`record_audit_event`。 | **S**（合成）/ **U** | D4・D5 を参照。`WorkHistory` は物件・契約・アフターのイベントの**受け皿になっていない** |
| 未解決ゲート | PO: 実機フロー配備の承認（#11 初回 live）。HIGH: 監視ビュー `成約済み(工事未作成)`、`WorkHistory` の索引 19/20（残 1）の扱い。 | — | §4 G6 / H3。**索引の残枠が 1 のため、新しい検索キー列を足す設計はここで詰まる**（§4 H2 と競合） |

### 2.4 アフター管理（AfterService）

| 観点 | 現状（根拠） | 状態 | ギャップ・差分 |
|---|---|---|---|
| 安定キー | `AfterServiceId` 一意・必須・索引・形式 `^AS-[0-9]{4,}$`（S: 契約検証・重複 ID の負の対照）。**受付イベントを表すキーはない**。 | **S**（ID 検証）/ **N**（イベントキー） | ID が再送ごとに変わると一意制約でも二重作成を防げない（#208 残リスクの再掲ではなく、**対策候補**を §3 B7 に置く）。移行時は `Claim__c` の元 ID を保持する列がない（`AFTERCARE_MIGRATION_PLAN.md` は旧設計で SF ID 別列を「要 PO 確認」） |
| 重複防止 | 「再実行は `AfterServiceId` で upsert 相当」（入力設計 37 行）は方針のみ。起票の自動化フローは未設計。人手起票は SharePoint 標準フォーム（S/U）。 | **D** | 起点別（電話受付・定期点検の自動起票・SF 移行・有償発展の逆リンク）に安定キーの導出規則がない。**定期点検は 1・5・10 年の節目から決定的に導出できる可能性**があるが、起点日の列（`Properties` の引渡日）の確定待ち（設計書 §4 は「欠けていれば要確認」） |
| ロック・再試行・fencing | ロック列なし。親が存在しない（顧客・物件・工事は参照のみ）ため、**調停者は `AfterServiceId` 一意制約のみ**。採番衝突リトライ未定義（D8）。 | **N** | 一意制約違反時のエラー応答形式は実機 U。違反＝「既存行を再取得して採用判定」に倒す規則が必要 |
| 部分失敗 | 有償発展は「`WorkHistory` を別途作成し `RelatedWorkCode` で紐付け」（設計書 §1）。**どちらを先に作り、どちらが失敗したらどうするかは未定義**。オフライン受入テストは正常系と負の対照（孤児・不一致・欠損・重複）のみ（S）。 | **D**（手順）/ **S**（検証） | §3 B8 で境界を分解。金額二重計上の禁止（設計書 §1）は**中間状態（工事のみ作成済み）でも守られるか**が未確認 |
| 監査証跡 | 状態更新は SharePoint バージョン履歴に依存（U）。`RunId` 列なし（D3）。`ActivityLogs` から `AfterServiceId` で引けない（D4）。自由記述 `Summary` / `ResolutionNote` は PII 混入リスク（受入テストに PII 検知の負の対照あり: S）。 | **N** | 受付イベントの重複判定結果（採用／新規）を残す先がない |
| 未解決ゲート | PO: 受付起点別イベント ID・既存行採用条件・Choice 未確認値（`Priority` / `WarrantyType`）。HIGH: イベントキー列・`RunId` 列追加。sandbox 実機は `RelatedWork` 参照列と `AssignedToPerson` が未適用（Item #75）。 | — | §4 G4 / H2 / H4 |

### 2.5 入金（Payments）— 別 PR 管理中・本書の範囲外

| 観点 | 現状 | 状態 | 扱い |
|---|---|---|---|
| 安定キー・重複防止・ロック・部分失敗・監査証跡 | 設計 PR #221 で別管理中。本書は #221 の内容を読んでおらず、判定していない。 | **TBD** | **TBD: PR #221 マージ後に追補**。追補時は §3 B9 と §3.1 C6 も同時に埋める |

---

## 3. 書込境界別の復旧判定表（設計提案）

#208 の追補項目 4「書込済み／未書込／競合／曖昧の判定、再試行前検索、親への参照確立後の完了判定、手動解決キュー」を境界ごとに具体化する。**全行が提案（D）**であり、B4・B5 のみ既存の S 実装を参照する。「再試行前検索」は読み取りのみで、書込前に必ず実施する。

判定の共通規則（提案）:

1. **書込済み**: 検索キーで**ちょうど 1 行**見つかり、親への参照と参照整合が成立。→ 成功扱いで終了（再書込しない）。
2. **未書込**: 検索キーで 0 行、かつ検索が成功した。→ 作成へ進む（検索失敗は未書込とみなさない）。
3. **競合**: 一意制約違反、ETag / ロック不一致、または検索キー一致が 2 行以上。→ 再取得して 1 に再判定。2 行以上は fail-closed で停止し手動解決。
4. **曖昧**: 検索キーを保存する列がない、または一致が部分的（片方の参照のみ書込済み等）。→ 自動で採用・統合・削除しない。手動解決。

| 境界 | 書込内容 | 検索キー（再試行前検索） | 書込済み | 未書込 | 競合 / 曖昧の扱い | 状態・前提ゲート |
|---|---|---|---|---|---|---|
| **B1** 契約作成 | `Contracts` 行（顧客・工事・商談参照） | `ContractId` またはキー案（商談＋契約種別＋連番） | 1 行・参照整合 | 0 行 | 同一商談・同一種別の複数一致は停止。**リスト自体がなく判定不能** | **N**。G1, G2, H1 |
| **B2** 物件作成 | `Properties` 行 | 契約・商談由来キー（**保存列がない**） | キー列で 1 行 | キー列で 0 行 | **キー列がなければ常に曖昧**（住所一致は候補提示のみ）。住所一致が 1 件でも自動採用しない | **N**。G3, H2 |
| **B3** 商談への物件参照書戻し | `Opportunities.Property` ＋ `PropertyCode` | 商談の両列の値 | 両列が同一の実在 `PropertyId` を指す | 両列とも空 | **片方のみ**／顧客不一致は曖昧。工事作成は `PROPERTY_REQUIRED` / `PROPERTY_NOT_FOUND` / `PROPERTY_CUSTOMER_MISMATCH` で停止（S）。復旧は手動で両列を揃える | 停止 **S**、復旧 **D**。U |
| **B4** 工事作成 | `WorkHistory` 行 | `OpportunityCode`（L3 再検索） | 1 行（採用） | 0 行（作成） | 複数＝`DUPLICATE_WORKID`、競合＝412 分岐（S） | **S/U**。実機フロー 0 件 |
| **B5** 商談への工事書戻し | `Opportunities.WorkId` ＋ロック解放 | 商談の `WorkId` | 設定済み | 空 | `WRITEBACK_FAILED` → C4 復旧（S） | **S/U** |
| **B6** 契約集約値の工事反映 | `WorkHistory.ContractStatus` / `ContractSignedOn` / `ContractCode` | `Contracts` の工事別一覧 | 集約規則どおり | 未反映 | 集約規則（初回本契約日等）が未承認のため**判定不能**。暫定転記（本契約固定）は B4 に内包（S） | **N**。G2。D2 |
| **B7** アフター起票 | `AfterService` 行 | イベントキー案（起点別、§2.4）、補助として `PropertyCode` ＋ `Category` ＋ `ReceivedOn` | キー列で 1 行 | キー列で 0 行 | キー列がなければ**常に曖昧**（`ReceivedOn` 一致は別受付の可能性）。一意制約違反は再取得して再判定 | **D / N**。G4, H2 |
| **B8** 有償発展の工事作成と逆リンク | `WorkHistory`（別行）＋ `AfterService.RelatedWork` / `RelatedWorkCode` ＋ `IsBillable='有償発展'` | 親 `AfterServiceId`（工事側に親キー列は**ない**）、`RelatedWorkCode` | 親の `RelatedWorkCode` が実在工事を指し、工事 1 行のみ | 親の `RelatedWorkCode` 空 | **工事は作成済みだが親に未リンク**の孤児工事は、親キーを持たないため機械的に特定できない（曖昧）。商談由来でない工事は B4 の再検索対象外。**工事を先に作る場合は孤児化し、親を先に `有償発展` へ更新する場合は参照先なしの中間状態が残る**。順序の決定が必要 | **N**。G5, H2 |
| **B9** 入金作成・工事／契約への紐付け | `Payments` 行ほか | — | — | — | **別 PR（#221）管理中・本書の範囲外** | **TBD**: PR #221 マージ後に追補 |

#### 手動解決キュー（提案）

自動で解消しない状態（B2, B3 片方書込, B7, B8 の曖昧、全境界の複数一致）は、**ID とコードのみ**（PII なし）を `ActivityLogs` に記録して担当者へ通知する。ただし D4 のとおり現行 `ActivityLogs` はこれらのキーを構造化して持てないため、**キュー自体の保存先が HIGH ゲート**（§4 H3）である。既存の `ActivityLogs` を使う暫定運用は、`Summary` 文字列へのキー埋め込みに依存し、検索・集計が困難なので推奨しない。

### 3.1 取消・ロールバック判定（論理ライフサイクルのみ・設計提案）

**責務分離**: スキーマ移行・移行投入（loader による一括投入）のロールバックは**移行 PR で別管理**し、本書は扱わない（[`opportunity_to_work_rollback.md`](../flows/opportunity_to_work_rollback.md)、[`AFTER_SERVICE_MIGRATION_PLAN.md`](../roadmap/AFTER_SERVICE_MIGRATION_PLAN.md) 参照）。本書は**個々の論理ライフサイクル操作（B1〜B9）の取消可否**だけを判定する。全行が提案（D）で、実機確認（U）は §5 を参照。

**判定基準**（上から順に評価し、1 つでも「不可」なら取消不可＝人が確認して補正）:

| 基準 | 取消可の条件 | 取消不可・要手動の条件 |
|---|---|---|
| 冪等キーの有無 | 検索キーで対象行を**ちょうど 1 行**特定できる | キー列がない・複数一致（曖昧。自動削除しない） |
| 副作用の可逆性 | 作成行が未参照、または参照を先に外せる | 他行が参照済み、金額が下流で集計済み、人が編集済み |
| 外部システム連携 | SharePoint 内で完結 | Salesforce 等の外部更新・通知送信済み（本書では取消対象外） |

| # | 操作 | 取消可否 | ロールバック方針（失敗パターン → 動作） | 根拠・前提 |
|---|---|---|---|---|
| C1 | 契約作成（B1） | **未確定**（リスト自体が N） | 作成のみ失敗 → 再試行前検索で未書込判定し再作成。工事への集約反映後は B6 の集約規則決定まで取消不可 | G1, G2, H1 |
| C2 | 物件作成（B2） | **条件付き可** | 作成後に商談参照が未書戻し → 作成キーで特定できる場合のみ削除可。**キー列がなければ不可**（曖昧のため手動）。商談・工事・アフターが参照済みなら不可 | G3, H2 |
| C3 | 商談への物件参照書戻し（B3） | **可** | 片方のみ書込 → 両列を空に戻す、または揃える（人が判断）。工事作成前なら副作用なし。工事作成後は参照済みのため不可 | S（フェイルクローズ） |
| C4 | 工事作成（B4）・工事書戻し（B5） | **条件付き可（既存手順）** | 書戻し失敗 → C4 復旧、廃棄行は 2 段階スイープ。**入金・アフター・契約が参照済みなら不可** | S/U。既存 [ロールバック文書](../flows/opportunity_to_work_rollback.md) に従う。ごみ箱復元と `WorkId` 再利用の衝突は U |
| C5 | アフター起票（B7）・有償発展の逆リンク（B8） | **条件付き可** | 起票のみ → イベントキーで特定できれば取消可（キーなしは不可・手動）。有償発展工事は**入金が 1 件もない場合のみ**取消可、入金ありは不可。詳細は下記 §3.1.1 | G4, G5, H2。入金判定は #221 依存（TBD） |
| C6 | 入金作成（B9） | **TBD** | **TBD: PR #221 マージ後に追補** | 別 PR 管理中・範囲外 |
| — | 集約値の工事反映（B6） | **不可（判定不能）** | 集約規則が未承認のため、取消でなく規則決定後の再計算で是正 | G2 |

**共通規則**: 取消は自動削除でなく、①再試行前検索 → ②参照の被参照確認 → ③人の承認、の順で行う。外部システム連携を伴う操作と、スキーマ・移行投入の巻き戻しは本書の取消対象外（移行 PR 管理）。

#### 3.1.1 C5 詳細: アフターから派生した有償発展工事が未入金の場合（設計提案）

**用語の注意**: 現行 `lists.json` の `AfterService` に `DerivedWorkId` 列はなく、親→工事の参照は `RelatedWork` / `RelatedWorkCode` である（本節の「派生工事の特定」はこれを指す）。`Payments` の列名・状態値（`PaymentStatus`、`ReceivedAmount`、`WorkId` 等）は未マージの #221 の想定で**暫定名**であり、#221 マージ後に実名へ合わせて更新する（TBD）。以下はすべて提案（D）。

**条件**: (a) AfterService から有償発展の `WorkHistory` が作成済みで逆リンク済み、(b) その `WorkHistory` に紐づく Payments が**全件未入金**（状態が請求前／未入金／請求中のいずれかで、入金額合計が 0）。Payments が 0 件の場合も未入金として扱うが、「#221 の対象外だったために 0 件」の可能性を除くため、PO が確認する。

**判定手順（読み取りのみ・書込前に必須）**
0. **整合性前提確認（Lookup と Code の一致）**: ①親 AfterService の `RelatedWork`（Lookup の Id）から `WorkHistory` を取得する。②取得した `WorkHistory.WorkId` が親の `RelatedWorkCode` と**文字列として一致**することを確認する。③不一致（または片方のみ空）なら `LOOKUP_CODE_MISMATCH` を記録し、**取消を中断して手動解決キュー（PO 確認）へ回す**。以降の手順はこの確認を通過した場合のみ進める
1. 親 AfterService の `RelatedWorkCode` で派生工事を 1 行に特定する（手順 0 で `RelatedWork` の指す行と同一であること）。0 行または 2 行以上は**曖昧として停止**（B8 の孤児工事・複数一致と同じ扱い）
2. 当該工事の Payments を全件取得する。**取得に失敗した場合は未入金とみなさず停止**
3. 入金額合計が 0 かつ全件が未入金系の状態であることを確認する。1 件でも入金済み・一部入金・不明な状態値があれば**取消不可**
4. 被参照確認（下記）を通過すること

**取消手順（取消可の場合・この順序、各段で再検索して冪等にする）**
1. Payments 全件を取消状態へ更新する（物理削除しない）。ログ: `CANCEL_PAYMENT`
2. 派生工事を取消扱いにする（物理削除しない。識別マークを付与）。ログ: `CANCEL_WORK_FROM_AFTERSERVICE`。使用する列（`ContractStatus` の取消値、`RunId` へのマーク `-CANCELLED-FROM-AFTERSERVICE` 等）は**列・選択肢の追加が要るかを H2 で確認**する（現行スキーマの選択肢に未確認）
3. **（自動）** 親 AfterService の逆リンクを解除する。`RelatedWork`（Lookup Id）と `RelatedWorkCode` を**両方とも空**に更新する（**片方だけ空で残さない**＝整合性後処理）。同一の更新（同一トランザクション相当・1 回の書込）で `IsBillable` も見直す（下記「`IsBillable` の扱い」）。あわせて `Status` を現行 `lists.json` に実在する選択肢のうち未確定扱いに近い **`調査中`** に設定する（`再評価中` という選択肢は存在せず、使用しない）。ログ: `UNLINK_WORK_FROM_AFTERSERVICE`
4. **（PO 判断）** 親 AfterService の最終的な `Status` は、PO が手動解決キューを見て実在選択肢（`未対応` / `調査中` / `手配中` / `対応中` / `完了` / `クローズ`）から継続対応・取消（`クローズ`）・再発防止対応などを**手動で**設定する。自動では決めない。`IsBillable` の最終確定（`無償` のままとするか、有償として再度工事を紐付けるか）も PO が確定する

**`IsBillable` の扱い（手順 3 と同時に実施）**: 現行 `AfterService.IsBillable` の選択肢は **`無償` / `有償発展` の 2 値のみ**で、`保留` や `要再評価` は**存在しない**。`有償発展` のまま `RelatedWork` / `RelatedWorkCode` を空にすると、「有償発展なのに工事リンクなし」（`BILLABLE_MISSING_RELATED_WORK`）の不整合になる。選択肢は次のとおり。
- **案A（推奨・自動）**: 逆リンク解除と同じ書込で `IsBillable` が `有償発展` だった場合のみ、実在値の **`無償`** へ戻す。派生工事は取消済み・入金なしのため二重計上は起きず、リンクなしの `有償発展` も残らない。`無償` は暫定値であり、PO が手順 4 で確定する。元の値が `有償発展` だったことは `UNLINK_WORK_FROM_AFTERSERVICE` のログに ID・コードのみで残す（金額・氏名は記録しない）
- **案B（非推奨）**: `有償発展` のまま残し、`BILLABLE_MISSING_RELATED_WORK` を警告として記録し手動解決キューへ追加する。不整合状態を意図的に残すため、PO 確認までの間、他の検証（B8 の欠損検出）が誤検知する
- 将来 `保留` 等の選択肢を足す案は、`IsBillable` の Choice 追加（スキーマ変更）が必要なため本書の範囲外（HIGH の別 PR）。
- **整合性後処理（まとめ）**: 逆リンク解除後は、`RelatedWork` と `RelatedWorkCode` が両方空であり、かつ `IsBillable` が `有償発展` でないことを確認する。確認に失敗した場合は `BILLABLE_MISSING_RELATED_WORK` として停止し、手動解決キューへ回す。

順序の理由: 先に親の逆リンクを外すと、工事が親キーを持たないため孤児化して機械的に特定できなくなる。工事と入金を取消済みにしてから最後に外す。途中失敗時は、取消済みの段を再検索で「書込済み」と判定して続きから再開する。

**取消不可の場合**: 入金済みがある場合、派生工事は確定扱いとし、取消は返金フロー＋PO 承認を経た別手順とする（返金フローは**本書の範囲外**）。ログ: `AFTERSERVICE_CANCEL_BLOCKED`（理由コードのみ。金額・氏名は記録しない）。

**共通の被参照確認条件（§3.1 の判定基準 ② の具体化）**: 取消前に、派生工事を参照する他レコード（`ActivityLogs`、他の AfterService の `RelatedWork`、契約・Payments 以外の参照）を列挙する。参照が**親 1 件のみ**で、解除しても循環参照・孤児を生まない場合に限り取消可。他の AfterService など想定外の参照が見つかれば `AFTERSERVICE_CANCEL_BLOCKED` で停止し手動解決へ回す。

**ログ・エラーコード（提案）**: `CANCEL_PAYMENT` / `CANCEL_WORK_FROM_AFTERSERVICE` / `UNLINK_WORK_FROM_AFTERSERVICE` / `AFTERSERVICE_CANCEL_BLOCKED` / `LOOKUP_CODE_MISMATCH`。いずれも ID・コードのみ記録（PII なし）。現行 `ActivityLogs` はこれらのキーを構造化して持てない（D4、§4 H3）ため、記録先は H3 が前提。

**`ActivityLogs.ErrorCode` の現行 choices とのギャップ（`lists.json` で確認済み）**: 現行 `ErrorCode` の選択肢は `CUSTOMER_MISSING` / `PROPERTY_CUSTOMER_MISMATCH` / `CREATE_FAILED` / `WRITEBACK_FAILED` / `DUPLICATE_WORKID` / `PROPERTY_REQUIRED` / `PROPERTY_EMPTY` / `PROPERTY_NOT_FOUND` / `LOCK_FENCED` / `WRITE_OBSOLETE` / `SWEEP_REF_NONZERO` の 11 個。

| 本節で使うコード | 現行 choices | 扱い |
|---|---|---|
| `LOOKUP_CODE_MISMATCH` | **なし** | H3 対象（追加が必要） |
| `BILLABLE_MISSING_RELATED_WORK` | **なし** | H3 対象（追加が必要） |
| `AFTERSERVICE_CANCEL_BLOCKED` | **なし** | H3 対象（追加が必要） |
| `CANCEL_PAYMENT` / `CANCEL_WORK_FROM_AFTERSERVICE` / `UNLINK_WORK_FROM_AFTERSERVICE` | **なし** | 操作ログのキー。`ErrorCode`（エラー用）か別列かを H3 で決める |

既存 choices で足りる語は使わず、上表の「なし」のコードだけを H3 の対象とする。

**H3（スキーマゲート）**: 上表のコードは現行 `ActivityLogs.ErrorCode` choices に未登録のため、本 C5 を**実運用する前に** choices 追加のスキーマ変更（HIGH・別 PR）が必要である。本 PR は仕様を docs で規定するのみで、choice の実装は別 PR とする（`schema.json` / `lists.json` は本 PR で変更しない）。§4 H3 にも同旨を反映する。

---

## 4. 未解決の PO / HIGH ゲート

本 PR はいずれも解消しない。**PO**はプロダクトオーナーの業務決定、**HIGH**はスキーマ・コード・実環境に及ぶため独立レビューと承認が必要な作業。

| ID | 種別 | ゲート | ブロックされる境界・対象 | 待機中に許されること |
|---|---|---|---|---|
| **G1** | PO | 契約・工事・物件の作成順序と、物件作成の冪等キー（契約キー or 商談キー）の決定（D1） | B1, B2, 契約・物件 | キー案を比較する docs のみ |
| **G2** | PO | 1 商談 : N 契約の可否、契約種別ごとの一意スコープ、集約規則、`ContractStatus` 非推奨化の方針 | B1, B6, 契約 | 設計案の精緻化（LOW） |
| **G3** | PO | 物件作成の冪等キーの**保存先**（`Properties` 列追加か、対応表を別に置くか）、曖昧候補の運用責任者 | B2, 物件 | 人手の既存物件選択（現行運用）を維持 |
| **G4** | PO | 受付起点別イベント ID の導出規則、既存 `AfterServiceId` 採用条件、`Claim__c` 元 ID の保持方法、`Priority` / `WarrantyType` 値 | B7, アフター | 人手起票の継続 |
| **G5** | PO | 有償発展時の作成順序（工事先行か、親更新先行か）と孤児工事の判定責任 | B8, アフター・工事 | 有償発展は人手で 1 件ずつ実施 |
| **G6** | PO | 初回 live 承認（#11）。実機フロー配備・移行投入の前提。移行投入中のフロー停止・再開合意 | 全境界の U 解消、移行 | offline 検証のみ |
| **H1** | HIGH | `Contracts` スキーマ PR（独立レビュー、schema_diff と CI 成功）。D1 の解消後 | B1, B6 | なし |
| **H2** | HIGH | 冪等キー・`RunId` 列の追加（`Properties` 作成キー、`AfterService` イベントキー・`RunId`、`WorkHistory` の親キー）。`WorkHistory` は索引 19/20 で**残 1**、AfterService は 10/20、`Properties` は 8/20。列追加は索引枠を要する | B2, B7, B8 | なし |
| **H3** | HIGH | 監視ビュー 2 本（`成約済み(工事未作成)`・`要物件確認`）と、手動解決キュー用の保存先（`ActivityLogs` 参照列の拡張を含む）、および C5 用の `ActivityLogs.ErrorCode` choices 追加（`LOOKUP_CODE_MISMATCH` / `BILLABLE_MISSING_RELATED_WORK` / `AFTERSERVICE_CANCEL_BLOCKED`。§3.1.1 の表参照。実運用前に別 PR 必須） | 手動解決、全境界の監査 | なし |
| **H4** | HIGH | sandbox の既存リスト実機追従（`AfterService.RelatedWork` / `AssignedToPerson` 未適用、`Opportunities` の非追加専用ドリフト）。PO 承認 `PO-APPROVED:` 後のスコープ付き段階適用 | 実機での全 U 確認 | read-only のスキーマ差分のみ |
| **H5** | HIGH | 移行投入のコード拡張（`loader` / `graph_client` の対象リスト拡張、行単位チェックポイント、ソースキー対応表） | 移行（D6） | 合成データでの dry-run |

---

## 5. 実環境で確認すべき項目（live / unverified）

実環境確認は **read-only の手順から**始め、書込を伴う検証は G6 の承認後に限る。以下は、設計提案が成立するかを左右する項目で、[#200 §10](../flows/opportunity_to_work_power_automate_design.md) の既存項目と重複しないものに限る。

| # | 確認項目 | 影響する判定 | 方法の種別 |
|---|---|---|---|
| U1 | 一意制約違反時のエラー応答形式（`Properties` / `AfterService`、REST と Graph の双方） | B2, B7 の「競合」判定、採番リトライ（D8） | 書込（承認後） |
| U2 | 一意列（`PropertyId` / `AfterServiceId`）の実機での必須・索引・一意の有無 | B2, B7（Item #75 は `Properties` の `PropertyId` が必須・索引・一意と確認済み。`AfterService` は `RelatedWork` 欠落のみ記録で、一意性の記録は個別に確認が必要） | read-only |
| U3 | ごみ箱内の行が一意制約・再検索に与える影響（`PropertyId` / `AfterServiceId` の再利用） | B2, B7, ロールバック後の再実行 | 書込（承認後） |
| U4 | `ActivityLogs` の参照列追加時の索引・Lookup 列数（ビューあたり 12 列以下）への影響 | H3 の設計 | read-only（フルダンプ） |
| U5 | 複数リストへの連続書込中のスロットリング（429/503）と、読み戻しによる適用判定が 3 リスト以外でも成立するか | D6, B7, B8 | 書込（承認後） |
| U6 | 手動編集の `WorkHistory` 行（`OpportunityCode` 空）と、フローの再検索の相互作用 | B4 の重複防止の範囲 | read-only（件数）／書込 |

---

## 6. 本書が根拠にした読み取り範囲

次のファイルを読み取りのみで参照した（実環境・実データへのアクセスなし）。

- `provisioning/schema/lists.json`（列・一意・索引・`RunId` の有無、`Contracts` の不在）
- `tools/opp_to_work/transition.py`（`_log_activity`、`_build_work_payload`、ロック・fencing）、`tools/loader/loader.py`、`tools/sandbox_client/graph_client.py`、`tools/sandbox_client/tests/test_idempotency.py`、`tools/opp_to_work/tests/test_opportunity_lifecycle_acceptance.py`
- `docs/flows/` の #208 / #217 / #200 関連文書、`docs/customer_data/PROPERTY_OPPORTUNITY_AFTERCARE_IMPLEMENTATION.md`、`docs/roadmap/` の Contracts / AfterService 設計・移行計画、`evidence/powerapps_crm_inventory_20261203.md` 経由の Item #75 の記述（#217 の引用経由）

行番号は `7895a84` 時点。コード・スキーマが変わった場合は再確認が必要。
