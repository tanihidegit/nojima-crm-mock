# 商談 → 工事 遷移フロー仕様（成約時の WorkHistory 自動作成）

> 状態: **設計**。Item #69 PO承認済み（2026-12-02）。関連する列・選択肢は `provisioning/schema/lists.json` に反映済み。Power Automate フロー実体と監視ビューは未実装で、独立レビュー・両OS CI確認後に別途実装する。Refs #60 #45 #95 #203
> 画面表示IDとタイトル表記の共通正本は [業務ID採番・タイトル表記ルール](../conventions/business_id_naming.md)。本書の工事履歴タイトル規則は同正本に引用している。
> 本書は仕様のみ。Power Automate フロー実体・本番テナントへの適用は含まない（別PR・PO承認後）。
> 関連: `docs/migration/SALESFORCE_ALIGNMENT_1129.md`（SF準拠: Phase 7段階 / Outcome 4値）、[Power Automate 実装設計書](opportunity_to_work_power_automate_design.md)、`docs/flows/opportunity_to_work_test_plan.md`、`docs/flows/opportunity_to_work_rollback.md`、`docs/ui/opportunity_work_linkage.md`

## 1. 目的とリンク構造

商談フェーズ運用手順は [opportunity_phase_runbook.md](opportunity_phase_runbook.md) 参照。
協力業者割当手順は [subcontract_assignment_runbook.md](subcontract_assignment_runbook.md) 参照。
工事履歴の日常運用手順は [workhistory_runbook.md](workhistory_runbook.md) 参照。
物件一覧・ビュー・ボード運用手順は [properties_board_runbook.md](properties_board_runbook.md) 参照。
顧客一覧運用手順は [customers_runbook.md](customers_runbook.md) 参照。

| 方向 | 列 | 型 | 備考 |
|---|---|---|---|
| 商談 → 顧客 | Opportunities.CustomerId / CustomerCode | Lookup / Text | 既存・必須 |
| 商談 → 物件 | Opportunities.**Property** / **PropertyCode** | Lookup / Text | **新規**・任意（遷移時は両方必須） |
| 商談 → 工事 | Opportunities.WorkId | Lookup | 既存・任意（遷移後に書き戻す） |
| 工事 → 顧客 | WorkHistory.Customer / CustomerCode | Lookup / Text | 既存・必須 |
| 工事 → 物件 | WorkHistory.Property / PropertyCode | Lookup / Text | 既存列は旧行互換で任意。新規作成フローは両方必須 |
| 工事 → 商談 | WorkHistory.**Opportunity** / **OpportunityCode** | Lookup / Text | **新規**・任意（過去取込は空） |
| 物件 → 顧客 | Properties.Customer / CustomerCode | Lookup / Text | 既存 |

`*Code`（Text）は Lookup の冗長保持（ロード/突合用）。Lookup と Code が食い違わない（ミラー）ことを本フローは保証する。
商談↔工事は相互参照（循環Lookup）になる。プロビジョニングは `tools/provision/provision.py::_order_lists` が循環時にスキーマ順へフォールバックし、
Lookup 列は全リスト・通常列の作成後に追加される（既存テストで担保）。
`tools/loader` は Opportunities を投入しないため、Opportunities を指す Lookup（WorkHistory.Opportunity）は検証・書き込み対象外とした（loader.py の `_LOADED_LISTS`）。

## 2. 現行スキーマと作成フローの責任分界

`WorkHistory.Property` / `PropertyCode` のSharePoint列は旧レコード互換のため optional のまま維持する。これは既存行の保存・読取要件であり、新規WorkHistoryの作成条件を意味しない。新規作成直前にOpportunityの両列が同じ既存Properties.PropertyIdを指し、Properties側のCustomerIdもOpportunityのCustomerIdと一致することをフローが検証する。条件を満たさない場合は保存せず、物件確認キューへ記録する。過去のProperty未設定行を自動補完しない。

## 2.1 現行スキーマと依頼文の差異

依頼文の値のうち、現行 `lists.json` の選択肢に**存在しない**ものがある。`WorkHistory.Source` の `Opportunity転記` / `Opportunity転記(廃棄)`、`ActivityLogs.ActivityType` の `PropertyIssue`、および本仕様で使う `ActivityLogs.ErrorCode` はスキーマに反映済みである。
PO承認済み Q1/Q2（WorkType に `新築` を追加、`OpportunityPhase` を SF 7段階へ整合）も反映済み。それ以外の差異は既存選択肢へ読み替える。

| 依頼文の値 | 現行の選択肢 | 本仕様での扱い |
|---|---|---|
| WorkClass=`請負` | `通常` / `小口` | **`通常`** を使用（請負＝通常。小口は別導線） |
| ContractStatus=`契約済` | 未契約/仮契約/**本契約**/完了/解約 | **`本契約`** を使用 |
| OpportunityPhase=`7.契約` | **Q2 承認で SF 7段階に変更**（`1.資料請求/問い合わせ`〜`7.契約`。Opportunities.Phase と同一値） | 読み替えなし。**`7.契約` をそのまま転記** |
| Source=`Opportunity転記` | システム入力/過去取込/**Opportunity転記**/**Opportunity転記(廃棄)** | **現行スキーマに存在**。新規作成行に `Opportunity転記`、廃棄マーク行に `Opportunity転記(廃棄)` を設定 |
| WorkType=`新築工事` 等 | **Q1 承認で `新築` を追加**（新築/外壁・屋根/内装リフォーム/水回り/増改築/設備/補修・点検/その他） | §4 のマッピング（新築工事 → `新築`） |

PO承認済み（反映済み）:
- Q1: WorkType に「新築」を追加（**追加のみ**）。
- Q2: WorkHistory.OpportunityPhase を SF 7段階へ整合。旧5値（見込み/提案中/商談中/成約/失注）は廃止（**既存値の変更＝破壊的**）。`失注` は Phase ではなく Opportunities.Outcome。移行は `docs/migration/OPPORTUNITY_PHASE_MIGRATION.md` の写像表に従う。

## 3. トリガー条件

Opportunities のアイテム作成/更新時に評価する。次をすべて満たす場合のみ遷移する。

1. `Phase = '7.契約'` **AND** `Outcome = '成約'`
2. 次のいずれか: (a) Phase または Outcome が**今回の更新で変化した**（`Get changes for an item` の *Has Column Changed*）、(b) `WorkId` が未設定
3. `WorkCategory` が遷移対象（§4。`小口工事(100万円未満)` は対象外）
4. **冪等ガード**: `WorkId` が既に設定済なら**新規作成せず終了**（スキップ。ログ不要）

`Outcome` が `失注` / `契約解除` / `進行中` の場合は何もしない。
後から `契約解除` に変わっても既存工事を自動で削除・変更しない（人が判断。ロールバック手順書参照）。

## 4. 転記ルール（新規 WorkHistory）

| WorkHistory 列 | 値 |
|---|---|
| Title | `【{WorkCategory}】{顧客名} / {OpportunityId}` |
| WorkId | 採番: `W` + 5桁連番（既存最大+1。同時実行数=1で衝突回避） |
| Customer / CustomerCode | Opportunities.CustomerId（LookupId）/ CustomerCode |
| Property / PropertyCode | Opportunities.Property / PropertyCode（§6の検証成功時だけ転記） |
| WorkType | 下表 |
| WorkClass | `通常`（固定。§2） |
| Amount | Opportunities.EstimatedAmount（Number→Currency。空なら空） |
| AssignedTo | Opportunities.SalesOwner |
| Source | `Opportunity転記` |
| WorkStatus | `デザイナー打合せ開始`（初期値） |
| OpportunityPhase | `7.契約`（Opportunities.Phase をそのまま転記。読み替えなし） |
| OpportunityExpectedCloseOn | Opportunities.ExpectedCloseOn |
| Opportunity / OpportunityCode | 元商談（LookupId）/ OpportunityId |
| ContractStatus | `本契約`（§2） |
| ContractSignedOn | 実行日（今日。`convertFromUtc(utcNow(),'Tokyo Standard Time','yyyy-MM-dd')`） |
| RunId | `OPP2WORK-{yyyyMMddHHmmss}`（ロールバック用に必ず付与） |

### WorkCategory → WorkType マッピング

| Opportunities.WorkCategory | WorkHistory.WorkType | 備考 |
|---|---|---|
| 新築工事 | 新築 | Q1 承認で追加された選択肢 |
| リフォーム工事(100万円以上) | 内装リフォーム | 外壁・屋根/水回り等は着工後に人が修正 |
| 増改築工事 | 増改築 | |
| 大規模リノベーション | 増改築 | 暫定 |
| 小口工事(100万円未満) | — **本フロー対象外** | 小口は別導線（WorkClass=`小口`） |

`Property` / `PropertyCode` は上記転記前に§6の必須検証を通す。片方でも未設定、両者不一致、参照先が存在しない、または顧客が不一致の場合はWorkHistoryを作成しない。

## 5. 書き戻し（双方向リンク確立）

WorkHistory 作成成功後、元 Opportunities の `WorkId` に新アイテムの ID（LookupId）をセットする。
書き戻しの更新で再びトリガーが走るが、§3-4 の冪等ガードで終了する（ループしない）。

書き戻しに失敗した場合、WorkHistory は残る。この状態（WorkId 未設定）で再実行すると二重作成になり得るため、
**作成の前に必ず `WorkHistory.OpportunityCode eq '{OpportunityId}'` で既存を検索**し、有効な既存行が **1 件のみ** であれば作成せずその既存アイテムへの書き戻しだけを行う。**複数の有効な既存行が見つかった場合はどれにも書き戻さず fail-closed（`DUPLICATE_WORKID` を集約 1 件記録して手動照合へ送る、§7.1 / §8）** とする。

## 6. 欠損時の扱い

| 状況 | 動作 |
|---|---|
| Property / PropertyCode が両方未設定、または片方のみ設定（`PROPERTY_REQUIRED`） | **失敗・作成停止**。ActivityLogs に `ActivityType=PropertyIssue`、`ErrorCode=PROPERTY_REQUIRED` を記録し、営業/物件責任者が既存物件を照合または作成してOpportunityの両列を一致させる。候補なしや同一住所の別建物は人手判断へ回す |
| Lookup先が削除/無効、PropertyCodeがPropertiesに存在しない、またはLookupとCodeが不一致（`PROPERTY_NOT_FOUND`） | **失敗・作成停止**。古いコードをWorkHistoryへ転記しない。ActivityLogsに `ActivityType=PropertyIssue`、`ErrorCode=PROPERTY_NOT_FOUND` を記録し、人が有効な既存物件を選び直す |
| Property の顧客 ≠ 商談の顧客 | 作成しない。ActivityLogs に `ActivityType=その他`、`ErrorCode=PROPERTY_CUSTOMER_MISMATCH` を記録（loader の既存チェックと同じ整合） |
| CustomerId 欠損 | 作成しない（必須列）。失敗ログ `CUSTOMER_MISSING` |

## 7. 実装系統（同一ロジック）

### 系統1: Power Automate（本番推奨）
- トリガー: SharePoint「アイテムが作成または変更されたとき」（Opportunities）。**同時実行制御=有効・並列度1**。
- 手順（標準ロック経路 L1–L5）: 条件（§3）→ 排他ロック取得（§7.1 L1/L2）→ 顧客・Properties Lookup/Code 検証（§6）→ 既存検索（§5、複数有効一致は `DUPLICATE_WORKID` で fail-closed）→ L3a 再確認・Create item（WorkHistory）→ L4/L5 書き戻し（Opportunities.WorkId）。検証失敗は作成・書戻し前に停止し、自ロックを解放して ActivityLogs へ記録する。
- Phase/Outcome の変化判定は「Get changes for an item」。トリガー条件式の一次絞り込み例:
  `@and(equals(triggerOutputs()?['body/Phase/Value'],'7.契約'), equals(triggerOutputs()?['body/Outcome/Value'],'成約'), empty(triggerOutputs()?['body/WorkIdId']))`
- 実行アカウントはサービスアカウント。接続は SharePoint のみ（外部送信なし）。

### 系統2: 商談詳細の「工事へ移行」ボタン（緊急手動用）
- 同じ §3〜§6 を手動起動で実行（ボタンから系統1と同じフローを「手動/HTTP」トリガーで呼ぶ）。
- 系統1が止まった時、または Phase/Outcome を直前に誤編集した時の救済専用。

### 7.1 系統1/系統2 の排他制御（WorkCreationLock による原子的ロック）

> **反映状況**: `WorkCreationLock` / `LockToken`、`WorkHistory.Source` の `Opportunity転記(廃棄)`、`ActivityLogs.ActivityType` の `PropertyIssue` と `ErrorCode` 選択肢は `provisioning/schema/lists.json` に存在する。これらのスキーマ定義とフロー実装は別の作業であり、Power Automate フロー実体および監視ビュー 2 本（`Opportunities`「成約済み(工事未作成)」・`ActivityLogs`「要物件確認」）は未実装（監視ビューは別 HIGH スキーマ PR）。

「並列度1」はフロー定義1つの内部にしか効かない。系統1（SharePoint トリガー）と系統2（手動ボタン）は別プロセスで同時に走り得るため、
読み取り→判定→作成を分けた「再確認ガード」では二重作成を**論理的に排除できない**（非原子的）。そこで**標準方式は排他ロック列**とする。

#### 標準: 案A — `WorkCreationLock` + `LockToken`（fencing token）
追加列（Opportunities、`provisioning/schema/lists.json` に反映済）: `WorkCreationLock`(Text, 任意) と `LockToken`(Number, 任意・初期空=0)。列定義の存在は Power Automate フロー実装済みを意味しない。

- `WorkCreationLock` = `{系統}:{RunId}|{期限(ISO8601, 取得時刻+10分)}`（例 `F1:OPP2WORK-20261130120000-ab12|2026-11-30T12:10:00+09:00`）。空=ロックなし。
- `LockToken` = 世代番号（fencing token）。**ロックを取得/奪取するたびに必ず +1**。保持者は取得時に得た値を以後すべての書込で提示する。
- 期限だけでは「期限切れ判定後も旧保持者が動き続ける」ため並行実行を防げない。**旧保持者の書込を LockToken で拒否する（fencing）**のが安全性の根拠で、期限は活性（異常終了からの復旧）のためだけに使う。

| 手順 | 内容 |
|---|---|
| L1 読取 | 商談を Get item し、`WorkId`・`WorkCreationLock`・`LockToken`・**ETag** を取得。`WorkId` 非null→冪等スキップ。ロックあり＆期限内→`LOCK_HELD` でスキップ。ロックなし、または**期限切れ**→L2 へ |
| L2 取得/奪取（原子的） | **L1 の ETag を `If-Match`** にした1回の条件付き更新で、`WorkCreationLock=自分の識別子+新期限` と **`LockToken = 読取値+1`** を**同時に**書く（SharePoint REST `MERGE` + `IF-MATCH`、Power Automate は「SharePoint に HTTP 要求を送信」）。2xx のときだけ成功。成功後の `LockToken` を**自分の fencing token T**として保持。HTTP 412 は「ロック保持者がいる」とは限らない（通常の商談編集でも ETag は変わる）ため、**412 受領時は L1 から再読取**し、ロックが他者保持・期限内なら `LOCK_HELD` でスキップ、ロックが空/期限切れなら L2 を再試行（§7.1.1 と同じバックオフ、最大 N=3 回）。**期限切れロックの奪取も同じ手順**（旧保持者のロックを消す前に必ず LockToken を +1 する。+1 なしの上書きは禁止） |
| L3 作成 | 商談を再取得し §3 ライフサイクルと §6 顧客・確認済み物件を先に検証（不整合時はログ記録＋自ロック解放で停止）→ §5 の既存検索（`OpportunityCode`）。有効候補が複数なら `DUPLICATE_WORKID` を集約 1 件記録し自ロック解放で fail-closed。1 件なら行 ETag 条件付きで `-ADOPTED-T{T}` 採用。0 件なら L3a で直前に商談を再取得し `WorkId` 空・`LockToken == T` & 保持者一致・§3・§6 を再確認したうえで Create item（WorkHistory）。RunId に `-T{T}` を付ける（例 `OPP2WORK-…-T7`）。作成した行の SharePoint ID と ETag を控える |
| L4 検証（コミット直前） | 商談を再取得（新しい ETag を取得）し、① `WorkId` 非null 判定（§7.1.1 手順2）→ ② `LockToken == T` かつ `WorkCreationLock` が自分の識別子（§7.1.1 手順4）→ ③ §3 ライフサイクル再検証 → ④ 対象 `WorkHistory` 行の非廃棄・存在再確認の順に検証する（`transition.py` 正本準拠。①② の fencing 判定より前に複数一致チェックを置かない） |
| L5 コミット（fencing 付き書込） | **1回の条件付き更新**（`If-Match`=L4 で得た ETag）で `WorkId` のセットと `WorkCreationLock` のクリアを同時に行う。**ロック保持中の商談への全書込は `If-Match` ETag を送り、書込直前に LockToken==T を確認する**。成功＝コミット完了（`LockToken` は消さず世代として残す）。412 の扱いは §7.1.1 |

#### 7.1.1 `If-Match` 失敗（412）の分岐 — 通常の更新競合と LOCK_FENCED の区別
412 は、他者が商談を普通に編集しただけ（担当者・メモの更新など）でも起こる。412 だけで `LOCK_FENCED` と判定してはならない。**412 受領時は必ず次の順で判定**する。

1. 商談を**再取得**し、**最新の `WorkId`** と `LockToken`・`WorkCreationLock` を読む。
2. **`WorkId` が既に非null**（他プロセス/ユーザーが先に書いた）→ **自分の書込みを中止**する（再試行しない）。
   - `WorkId` が**自分の作成した行**を指している場合は、前回の書込みが成功していて応答だけ失われたケース。コミット済みとして正常終了（ロック解放が残っていれば L5 と同じ条件付き更新でクリア）。
   - `WorkId` が**他の行**を指している場合は、自分の WorkHistory に **`-ABANDONED-WONRACE`**（RunId 末尾。`Source='Opportunity転記(廃棄)'` も併せて設定）を**行 ETag 条件付き更新**で付け、ActivityLogs に **`ErrorCode=WRITE_OBSOLETE`** を記録して終了する。行は削除しない。
3. `WorkId` が null → **再取得した `LockToken` が自分の token T と一致し、`WorkCreationLock` の保持者が自分** → **通常の concurrency conflict**。新しい ETag で**バックオフ（1秒→2秒→3秒）後に再試行**する（最大 **N=3 回**、推奨値）。各再試行の直前にも手順1〜2（`WorkId` 再検証）をやり直す。この間 LOCK_FENCED にも廃棄にもしない。
4. `WorkId` が null で、**`LockToken` が T と不一致、または `WorkCreationLock` の保持者が別プロセス** → **`LOCK_FENCED`** と判定し、§7.1.2（Abandoned マーク）を実行して終了する。
5. N 回再試行しても 412 が続く（かつ 3. の状態が続く）→ fenced ではないので**行は削除/廃棄しない**。`WRITEBACK_FAILED` を記録し、ロックは期限で自然失効させる。復旧は §5 / C4（OpportunityCode 検索による書き戻し）。

**採用拒否ルール（L3 採用・L4 の共通チェック）**: 使おうとする WorkHistory 行の RunId が `-ABANDONED`・`-ABANDONED-SWEEP`・`-ABANDONED-WONRACE` のいずれかで終わる場合、その行は**採用しない**（後片付けの段階1で採用を止めた行を含む）。この行に対しては ActivityLogs に `LOCK_FENCED` を記録する。保持者自身のロックは有効なままなので、**新規行を作成して継続**する（C4 再実行が廃棄行だけを見つけて永久に進めなくなることを避ける）。

#### 7.1.2 LOCK_FENCED 時の処理 — **自動削除はしない（Abandoned マーク）**
旧保持者 A が fenced と判定された場合、A は自分の WorkHistory を**削除しない**。「確認してから削除」を別操作で行うと、その間に後続保持者 B が同じ行を採用して `WorkId` に書く競合（削除済み ID を参照）が起こり、採用/削除を原子化できないため。代わりに:

- A は自分が作成した行（L3 で控えた ID）に**廃棄マークを付ける**: `Source = 'Opportunity転記(廃棄)'`（PR #201 で `lists.json` 同期済）、および `RunId` の末尾に `-ABANDONED` を付与（RunId は既存の Text 列で、旧環境でも使える**暫定かつ実効的なマーク**）。この更新は**その WorkHistory 行の ETag を `If-Match`** にして行う（行単位の条件付き更新）。
- ActivityLogs に `ErrorCode=LOCK_FENCED` を記録する（`WorkId` 列に A の行の WorkId を含める）。
- **A は商談の `WorkCreationLock`/`WorkId` には触らない**（新しい保持者のもの）。

**採用（adopt）と廃棄の競合の解消**: B が L3 の既存検索で `OpportunityCode` 一致・`WorkId` 未接続の行を見つけた場合、B はその行を使う前に**同じ行へ `-ADOPTED-T{T}` を RunId に付ける行単位の条件付き更新（`If-Match` 行 ETag）**を行い、成功した場合のみ採用する。A の廃棄マークも同じ行 ETag を条件にするため、**同じ行に対して採用と廃棄は同時に成功しない**（先に成功した方が確定）。A は 412 を受けたら行を再読取し、`-ADOPTED-` が付いていれば廃棄しない（`LOCK_FENCED` のログのみ）。`-ABANDONED` の行を B は**採用しない**。

**運用ルール（有効データの判定）**: `Opportunities.WorkId` が参照する WorkHistory が廃棄マーク（`Source='Opportunity転記(廃棄)'` または RunId が `-ABANDONED` で終わる）の場合、その参照は**実データとして無効**とみなす（集計・画面表示から除外し、保守対象として §7.1.3 に載せる）。正式な参照先は B がコミットした行（`WorkId` が指す、廃棄マークなしの行）。

#### 7.1.3 廃棄行・孤児行の後片付け（2段階スケジュールフロー・設計のみ）
「一覧を作る→PO が確認→削除」の間に C4 再実行などでその行が採用され `WorkId` が付くと、古い一覧で削除して参照切れになる。そのため**削除の前に採用を止め、削除の直前に参照ゼロを再確認する**2段階にする。Power Automate の日次スケジュールフロー（**本PRは設計のみ**）。

**対象（候補）**: (a) 廃棄マーク付き（`-ABANDONED` / `-ABANDONED-WONRACE`）で `LOCK_FENCED`/`WRITE_OBSOLETE` に紐づく行、(b) 廃棄マークがなく `Source='Opportunity転記'` で、どの商談の `WorkId` からも参照されず作成から 24 時間以上経つ孤児行（ロック保持者の異常終了で残ったもの）。

| 段階 | 処理 | 備考 |
|---|---|---|
| 段階1 廃棄マーク（採用を止める） | 候補 (b) の各行に、**行 ETag 条件付き更新**（`If-Match`）で RunId 末尾に `-ABANDONED-SWEEP` を付ける（`Source='Opportunity転記(廃棄)'` も併せて）。(a) は既にマーク済みなので対象外（段階2へ）。412 の行は再読取し、`WorkId` から参照されていれば（採用された）**マークせず候補から外す** | 以降の L3 採用/L4 は §7.1.1 の採用拒否ルールでこの行を採用しない |
| 段階2 参照ゼロ確認＋削除 | 段階1から**次回以降のバッチ（24 時間以上後。ロック期限 10 分より十分長く、読取済みの保持者は失効/fenced 済み）**で実行。対象行 X の `WorkId` を参照する商談が**0件**であることを再確認する: `<Where><Eq><FieldRef Name="WorkId" LookupId="TRUE"/><Value Type="Lookup">{X の SharePoint ID}</Value></Eq></Where>`（Opportunities 全件、`WorkId` は索引済み）。**0件のときだけ削除**（ごみ箱へ）。**1件でもあれば削除せず**、ActivityLogs に警告を記録して次回バッチへ回す | 参照されていたら、マーク後の採用が起きている異常（実装不備）として PO に通知 |

**PO への一覧は2つに分けて表示**する（SharePoint ビュー/レポート）:
1. 「**段階1完了済・参照ゼロ確認待ち**」: 廃棄マーク済みで、まだ段階2を通っていない行
2. 「**段階2削除候補**」: 段階2の参照ゼロ確認を通過した行（PO が内容を確認のうえ削除。自動削除する運用にする場合も、同一ステップで参照ゼロを再確認する）

削除は上記の手順でのみ行い、古い一覧だけを根拠に削除してはならない。ロールバック手順書の WorkHistory 削除手順に従う。

保証の範囲: SharePoint には複数アイテムにまたがるトランザクションが無く、**WorkHistory の Create 自体は商談の ETag では条件付けできない**。fencing が保証するのは「**コミット点（L5）で成功できる保持者は1つだけ**」であり、`WorkId` が指す正式な行は1件に定まる。fenced になった側が作った行は削除せず廃棄マークで無効化し、後片付けで除去する（一時的に有効でない行が残る窓はあるが、**有効な WorkHistory は1件**）。

原子性の根拠: ETag は項目の更新ごとに変わるため、L1 で読んだ ETag を条件にした L2 は同時起動でも成功するのは1つだけ。新コード: `LOCK_HELD`（スキップ・ログ不要）、`LOCK_FENCED`（旧保持者の中断・ロールバック・要ログ）。
系統2のボタンは独自実装で WorkHistory を作らず、**系統1と同一のフローを呼ぶだけ**にして L1〜L5 を一箇所に実装する。

> **反映状況**: `provisioning/schema/lists.json` に `WorkCreationLock`・`LockToken`（Opportunities）が存在する。Power Automate フロー実体および監視ビュー 2 本（別 HIGH スキーマ PR）は未実装で、別 PR で対応する。

#### フォールバック（補償策）— ロック列が未設置の旧環境向け
`WorkCreationLock` 未配備の環境でのみ、次の補償策を使う。**この補償策は原子性を保証しない。ロック列が標準であり、フォールバックは暫定。**

| 順 | ガード | 失敗時 |
|---|---|---|
| G1 | 実行直前に Opportunities を Get item で再取得し、最新の `Phase`/`Outcome` を再判定 | 条件外なら中断 |
| G2 | 最新 `WorkId` が非nullなら中断（系統1は無言スキップ、系統2は「既に工事あり」表示） | 中断 |
| G3 | `WorkHistory.OpportunityCode eq '{OpportunityId}'` で既存検索。0件なら G4 へ進む。1件なら作成せず書き戻しのみ（旧環境フォールバックでは G4 の §6 検証より先に既存採用を実行）。複数の有効行ならどれも選ばず集約 1 件の `DUPLICATE_WORKID` を記録し、人手照合へ回す | 1件のみ書き戻し / 複数は停止 |
| G4 | §6 顧客・確認済み物件検証 → Create item（WorkHistory）→ Update item（Opportunities.WorkId） | §8 |
| G5 | 作成後に再度 `OpportunityCode` で検索し2件以上なら、最新商談の `WorkId` が重複候補のいずれかを指す場合のみ ETag `If-Match` 条件付きで `WorkId` をクリア（412 競合時は他者の手動リンクを保護）し、集約 1 件の `DUPLICATE_WORKID`（`ActiveMatches=<N> ManualReconciliationRequired`）を記録する。行は削除しない | `DUPLICATE_WORKID` |

G2〜G4 の間に窓が残り、一時的な重複行が起こり得る（G5 で事後検知し、参照を未設定にして手動照合へ回す）。ロック列を配備した環境では G1〜G5 は使わない。ロック環境でも複数の有効行を検出した場合は採用を行わず、ロックを解放して `DUPLICATE_WORKID` を記録する。

## 8. 失敗時の運用

失敗時は ActivityLogs に1件記録する（既存列のみ使用）。

| 列 | 値 |
|---|---|
| Title | `商談→工事 遷移失敗 {OpportunityId}` |
| ActivityType | `その他`（`PROPERTY_REQUIRED` / `PROPERTY_NOT_FOUND`〔および legacy の `PROPERTY_EMPTY`〕は `PropertyIssue`。`PROPERTY_CUSTOMER_MISMATCH` は `その他`。§8.1） |
| CustomerId | 商談の顧客 |
| WorkId | 空（未作成）または作成済み工事 |
| Outcome | `その他`（成功時の記録は `成果あり`） |
| ErrorCode | エラーコード（下表。**Choice・索引**。検索/ビューはこの列を使う。§8.1） |
| Summary | `[OPP2WORK] {OpportunityId} RunId={...}`（人が読む補足。**絞り込みには使わない**） |

エラーコード:

| コード | 区分 | 意味 / WorkHistory |
|---|---|---|
| `CUSTOMER_MISSING` | 失敗 | 顧客欠損。作成しない |
| `PROPERTY_CUSTOMER_MISMATCH` | 失敗 | 物件の顧客≠商談の顧客。作成しない |
| `CREATE_FAILED` | 失敗 | 作成失敗 |
| `WRITEBACK_FAILED` | 失敗 | 書き戻し失敗（工事は残る） |
| `DUPLICATE_WORKID` | 失敗 | OpportunityCode に複数の有効行を検知。WorkId は選択せず、人が照合して余剰行を処理 |
| `PROPERTY_REQUIRED` | 失敗 | Opportunities.Property / PropertyCode が両方揃わない、または同じ物件を指さない。WorkHistoryは作成しない。ActivityLogsで人手確認へ |
| `PROPERTY_NOT_FOUND` | 失敗 | Lookup参照先がない/無効、PropertyCodeがPropertiesに存在しない、またはLookupとCodeが不一致。WorkHistoryは作成しない |
| `LOCK_HELD` | スキップ（非エラー） | 他系統がロック保持/先に更新済み。冪等スキップ（§7.1） |
| `WRITE_OBSOLETE` | 中断（要ログ） | 412 後の再検証で `WorkId` が既に他の行を指していた。自分の書込みを中止し自分の行に `-ABANDONED-WONRACE` を付けて終了（§7.1.1） |
| `LOCK_FENCED` | 中断（要ログ） | 再取得した LockToken/保持者が不一致（§7.1.1）。作成済み WorkHistory は**削除せず廃棄マーク**（§7.1.2）して終了 |

物件未解決エラーはWorkHistory作成前に停止し、Outcome=`その他`のActivityLogsへ固定コードを記録する。Power Automateの失敗分岐または確認キューで担当者へ提示し、本文に個人情報を載せない。

### 8.1 ActivityLogs の ErrorCode と確認ビュー
`Summary` は Note（複数行テキスト）型で、SharePoint のビューフィルターは複数行テキスト列を条件にできず、Choice・単一行テキスト等の列で絞る。
大規模リストでは部分一致フィルターも使えない。そのため**絞り込みは専用の列で行う**。
（参考: Microsoft「Use filtering to modify a SharePoint view」 https://support.microsoft.com/en-us/sharepoint/data-and-lists/use-filtering-to-modify-a-sharepoint-view ）

- ActivityLogs の **`ErrorCode`**(Choice・索引・任意) には `PROPERTY_REQUIRED` を含む現行コードが登録済み。`PROPERTY_EMPTY` はlegacy値として残し、新規フローは出力しない。現行 choices は `CUSTOMER_MISSING`、`PROPERTY_CUSTOMER_MISMATCH`、`CREATE_FAILED`、`WRITEBACK_FAILED`、`DUPLICATE_WORKID`、`PROPERTY_EMPTY`、`PROPERTY_REQUIRED`、`PROPERTY_NOT_FOUND`、`LOCK_FENCED`、`WRITE_OBSOLETE`、`SWEEP_REF_NONZERO`（`LOCK_HELD` は記録しない）。
- ActivityLogs.`ActivityType` には物件未解決エラー用の **`PropertyIssue`** が登録済み。
- ビュー「要物件確認」の CAML 案は `PROPERTY_REQUIRED` と `PROPERTY_NOT_FOUND` をOR条件で抽出する（`<Neq>` 不使用）:
  `<Where><Or><Eq><FieldRef Name="ErrorCode"/><Value Type="Choice">PROPERTY_REQUIRED</Value></Eq><Eq><FieldRef Name="ErrorCode"/><Value Type="Choice">PROPERTY_NOT_FOUND</Value></Eq></Or></Where><OrderBy><FieldRef Name="ActivityDateTime" Ascending="FALSE"/></OrderBy>`
- `PropertyIssue`、ErrorCode の基本 choices（`SWEEP_REF_NONZERO` を含む）、`WorkHistory.Source` の転記/廃棄 choices は PR #201 で schema/contract/fixture に反映済み。`PROPERTY_REQUIRED` は PR #204 が Item #69 の物件必須ゲート確認を受けて schema/contract/fixture に追加した。これらの一覧列挙と、下記監視ビューの実装状況は分けて扱う。ビュー「要物件確認」（および `Opportunities`「成約済み(工事未作成)」）は `provisioning/schema/lists.json` に未登録で、別 HIGH スキーマ PR が必要。`tools/opp_to_work/integrity.py` の `PROPERTY_NOT_FOUND_VIEW_CAML` 定数も現時点で `PROPERTY_NOT_FOUND` 単独フィルタのまま。

手動フォロー チェックリスト:
- [ ] ActivityLogs を `ErrorCode` が空でない行で絞り、未対応を確認
- [ ] 商談の WorkId が空か、WorkHistory に `OpportunityCode` 一致の行があるか確認
- [ ] 原因（顧客/物件の不整合など）を直す
- [ ] 系統2のボタンで再実行（二重作成されないこと）
- [ ] WorkHistory の Customer/Property/Opportunity と Code 列が一致していることを確認
- [ ] 対応済みを ActivityLogs に追記

## 9. セキュリティ・運用メモ
- 変更対象は Opportunities.WorkId と WorkHistory の新規1行のみ。削除は行わない。
- ログに氏名・連絡先・金額を載せない（ID とエラーコードのみ）。
- 本仕様の実装・本番適用は PO 承認後（Issue #11 方針）。

## 10. PO承認記録（2026-12-02）

Item #69でPO承認済み: 新規WorkHistoryは保存前にPropertyとPropertyCodeが同じ有効なPropertyIdを指す場合のみ作成する。列定義は旧行互換でoptionalのまま維持し、既存Property未設定行を自動修正しない。旧仕様との差分は [Issue #203](https://github.com/tanihidegit/nojima-crm-mock/issues/203) で解消した。
