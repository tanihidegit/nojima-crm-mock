# 商談 → 工事 遷移フロー仕様（成約時の WorkHistory 自動作成）

> 状態: **設計（HIGH領域: provisioning/schema/lists.json を変更）**。Codex 独立レビュー待ち・PO ゲート待ち。Refs #60 #45 #95
> 本書は仕様のみ。Power Automate フロー実体・本番テナントへの適用は含まない（別PR・PO承認後）。
> 関連: `docs/migration/SALESFORCE_ALIGNMENT_1129.md`（SF準拠: Phase 7段階 / Outcome 4値）、`docs/flows/opportunity_to_work_test_plan.md`、`docs/flows/opportunity_to_work_rollback.md`、`docs/ui/opportunity_work_linkage.md`

## 1. 目的とリンク構造

| 方向 | 列 | 型 | 備考 |
|---|---|---|---|
| 商談 → 顧客 | Opportunities.CustomerId / CustomerCode | Lookup / Text | 既存・必須 |
| 商談 → 物件 | Opportunities.**Property** / **PropertyCode** | Lookup / Text | **新規**・任意 |
| 商談 → 工事 | Opportunities.WorkId | Lookup | 既存・任意（遷移後に書き戻す） |
| 工事 → 顧客 | WorkHistory.Customer / CustomerCode | Lookup / Text | 既存・必須 |
| 工事 → 物件 | WorkHistory.Property / PropertyCode | Lookup / Text | 既存・任意 |
| 工事 → 商談 | WorkHistory.**Opportunity** / **OpportunityCode** | Lookup / Text | **新規**・任意（過去取込は空） |
| 物件 → 顧客 | Properties.Customer / CustomerCode | Lookup / Text | 既存 |

`*Code`（Text）は Lookup の冗長保持（ロード/突合用）。Lookup と Code が食い違わない（ミラー）ことを本フローは保証する。
商談↔工事は相互参照（循環Lookup）になる。プロビジョニングは `tools/provision/provision.py::_order_lists` が循環時にスキーマ順へフォールバックし、
Lookup 列は全リスト・通常列の作成後に追加される（既存テストで担保）。
`tools/loader` は Opportunities を投入しないため、Opportunities を指す Lookup（WorkHistory.Opportunity）は検証・書き込み対象外とした（loader.py の `_LOADED_LISTS`）。

## 2. 現行スキーマと依頼文の差異（要PO確認）

依頼文の値のうち、現行 `lists.json` の選択肢に**存在しない**ものがある。選択肢の追加は loader/schema_diff/views 等に波及するため、
本PRは **最小変更（Source への `Opportunity転記` 追加のみ）** とし、残りは既存選択肢へ読み替える。

| 依頼文の値 | 現行の選択肢 | 本仕様での扱い |
|---|---|---|
| WorkClass=`請負` | `通常` / `小口` | **`通常`** を使用（請負＝通常。小口は別導線） |
| ContractStatus=`契約済` | 未契約/仮契約/**本契約**/完了/解約 | **`本契約`** を使用 |
| OpportunityPhase=`7.契約` | 見込み/提案中/商談中/**成約**/失注 | **`成約`** を使用（WorkHistory 側は旧5値のまま） |
| Source=`Opportunity転記` | システム入力/過去取込 | **選択肢を追加**（本PRのスキーマ変更） |
| WorkType=`新築工事` 等 | 外壁・屋根/内装リフォーム/水回り/増改築/設備/補修・点検/その他 | §4 のマッピング（新築は `その他`） |

PO判断事項:
- Q1: WorkType に「新築」を追加するか（追加するなら別PRで schema・sample・views を更新）。
- Q2: WorkHistory.OpportunityPhase を SF 7段階へ揃えるか。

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
| Property / PropertyCode | Opportunities.Property / PropertyCode（未設定なら空。§6） |
| WorkType | 下表 |
| WorkClass | `通常`（固定。§2） |
| Amount | Opportunities.EstimatedAmount（Number→Currency。空なら空） |
| AssignedTo | Opportunities.SalesOwner |
| Source | `Opportunity転記` |
| WorkStatus | `図面確定`（初期値） |
| OpportunityPhase | `成約`（§2） |
| OpportunityExpectedCloseOn | Opportunities.ExpectedCloseOn |
| Opportunity / OpportunityCode | 元商談（LookupId）/ OpportunityId |
| ContractStatus | `本契約`（§2） |
| ContractSignedOn | 実行日（今日。`convertFromUtc(utcNow(),'Tokyo Standard Time','yyyy-MM-dd')`） |
| RunId | `OPP2WORK-{yyyyMMddHHmmss}`（ロールバック用に必ず付与） |

### WorkCategory → WorkType マッピング

| Opportunities.WorkCategory | WorkHistory.WorkType | 備考 |
|---|---|---|
| 新築工事 | その他 | **暫定**。「新築」選択肢が無いため（Q1） |
| リフォーム工事(100万円以上) | 内装リフォーム | 外壁・屋根/水回り等は着工後に人が修正 |
| 増改築工事 | 増改築 | |
| 大規模リノベーション | 増改築 | 暫定 |
| 小口工事(100万円未満) | — **本フロー対象外** | 小口は別導線（WorkClass=`小口`） |

## 5. 書き戻し（双方向リンク確立）

WorkHistory 作成成功後、元 Opportunities の `WorkId` に新アイテムの ID（LookupId）をセットする。
書き戻しの更新で再びトリガーが走るが、§3-4 の冪等ガードで終了する（ループしない）。

書き戻しに失敗した場合、WorkHistory は残る。この状態（WorkId 未設定）で再実行すると二重作成になり得るため、
**作成の前に必ず `WorkHistory.OpportunityCode eq '{OpportunityId}'` で既存を検索**し、1件以上あれば作成せず、
その既存アイテムへの書き戻しだけを行う。

## 6. 欠損時の扱い

| 状況 | 動作 |
|---|---|
| Property 未設定（`PROPERTY_EMPTY`） | **非エラー（警告扱い）**。WorkHistory は Property/PropertyCode 空で作成を続行。ActivityLogs に警告1件（Summary に `PROPERTY_EMPTY`）。後で人が物件を紐付ける。通知なし |
| Property は設定済みだが Lookup 先物件が削除/無効化されている、または PropertyCode が Properties に存在しない（`PROPERTY_NOT_FOUND`） | **警告扱い（作成＋SharePoint 内で要確認化）**。新規 WorkHistory の Property/PropertyCode は**空のまま作成を続行**（古いコードは転記しない）。ActivityLogs を **`ActivityType=PropertyIssue`、`ErrorCode=PROPERTY_NOT_FOUND`**（Outcome=`その他`）で記録する。商談担当者（`SalesOwner`）は SharePoint ビュー「要物件確認(PROPERTY_NOT_FOUND)」（§8.1: `ErrorCode` の Choice 等価フィルター）を**物件確認タスク**として参照し、物件の復旧または再選択後に人が WorkHistory.Property を補完する。メール/Teams 通知は標準ルートに含めない（Teams/Outlook 通知は「別PRで検討（M365 標準通知の範囲内、追加課金なし）」） |
| Property の顧客 ≠ 商談の顧客 | 作成しない。失敗ログ `PROPERTY_CUSTOMER_MISMATCH`（loader の既存チェックと同じ整合） |
| CustomerId 欠損 | 作成しない（必須列）。失敗ログ `CUSTOMER_MISSING` |

## 7. 実装系統（同一ロジック）

### 系統1: Power Automate（本番推奨）
- トリガー: SharePoint「アイテムが作成または変更されたとき」（Opportunities）。**同時実行制御=有効・並列度1**。
- 手順: 条件（§3）→ 既存検索（§5）→ Properties 検証（§6）→ Create item（WorkHistory）→ Update item（Opportunities.WorkId）。
- Phase/Outcome の変化判定は「Get changes for an item」。トリガー条件式の一次絞り込み例:
  `@and(equals(triggerOutputs()?['body/Phase/Value'],'7.契約'), equals(triggerOutputs()?['body/Outcome/Value'],'成約'), empty(triggerOutputs()?['body/WorkIdId']))`
- 実行アカウントはサービスアカウント。接続は SharePoint のみ（外部送信なし）。

### 系統2: 商談詳細の「工事へ移行」ボタン（緊急手動用）
- 同じ §3〜§6 を手動起動で実行（ボタンから系統1と同じフローを「手動/HTTP」トリガーで呼ぶ）。
- 系統1が止まった時、または Phase/Outcome を直前に誤編集した時の救済専用。

### 7.1 系統1/系統2 の排他制御（WorkCreationLock による原子的ロック）

> **本節は仕様変更（spec change）**。`lists.json` への `WorkCreationLock` 追加は**別PRで実装**し、本PRはスキーマ非変更（文書のみ）。Power Automate フロー実体も別PR（実体PR）が本仕様に追従する。

「並列度1」はフロー定義1つの内部にしか効かない。系統1（SharePoint トリガー）と系統2（手動ボタン）は別プロセスで同時に走り得るため、
読み取り→判定→作成を分けた「再確認ガード」では二重作成を**論理的に排除できない**（非原子的）。そこで**標準方式は排他ロック列**とする。

#### 標準: 案A — `WorkCreationLock` + `LockToken`（fencing token）
追加列（別PR・Opportunities）: `WorkCreationLock`(Text, 任意) と `LockToken`(Number, 任意・初期空=0)。

- `WorkCreationLock` = `{系統}:{RunId}|{期限(ISO8601, 取得時刻+10分)}`（例 `F1:OPP2WORK-20261130120000-ab12|2026-11-30T12:10:00+09:00`）。空=ロックなし。
- `LockToken` = 世代番号（fencing token）。**ロックを取得/奪取するたびに必ず +1**。保持者は取得時に得た値を以後すべての書込で提示する。
- 期限だけでは「期限切れ判定後も旧保持者が動き続ける」ため並行実行を防げない。**旧保持者の書込を LockToken で拒否する（fencing）**のが安全性の根拠で、期限は活性（異常終了からの復旧）のためだけに使う。

| 手順 | 内容 |
|---|---|
| L1 読取 | 商談を Get item し、`WorkId`・`WorkCreationLock`・`LockToken`・**ETag** を取得。`WorkId` 非null→冪等スキップ。ロックあり＆期限内→`LOCK_HELD` でスキップ。ロックなし、または**期限切れ**→L2 へ |
| L2 取得/奪取（原子的） | **L1 の ETag を `If-Match`** にした1回の条件付き更新で、`WorkCreationLock=自分の識別子+新期限` と **`LockToken = 読取値+1`** を**同時に**書く（SharePoint REST `MERGE` + `IF-MATCH`、Power Automate は「SharePoint に HTTP 要求を送信」）。2xx のときだけ成功。成功後の `LockToken` を**自分の fencing token T**として保持。HTTP 412＝先に更新された→`LOCK_HELD` でスキップ。**期限切れロックの奪取も同じ手順**（旧保持者のロックを消す前に必ず LockToken を +1 する。+1 なしの上書きは禁止） |
| L3 作成 | §6 検証 → §5 の既存検索（`OpportunityCode`）。**直前に商談を再取得し `LockToken == T` かつ `WorkCreationLock` が自分**であることを確認（L3a。不一致→`LOCK_FENCED`）。その後 Create item（WorkHistory）。RunId に `-T{T}` を付ける（例 `OPP2WORK-…-T7`） |
| L4 検証（コミット直前） | 商談を再取得（新しい ETag を取得）し、**`LockToken == T` かつ `WorkCreationLock` が自分の識別子**、`WorkId` が空であることを再確認。不一致→`LOCK_FENCED`（下記） |
| L5 コミット（fencing 付き書込） | **1回の条件付き更新**（`If-Match`=L4 で得た ETag）で `WorkId` のセットと `WorkCreationLock` のクリアを同時に行う。**ロック保持中の商談への全書込は `If-Match` ETag を送り、書込直前に LockToken==T を確認する**。412 または LockToken 不一致→`LOCK_FENCED`。成功＝コミット完了（`LockToken` は消さず世代として残す） |

**LOCK_FENCED（旧保持者が奪取された場合）**: 作成途中/作成済みの自分の WorkHistory を**即ロールバック**し、ActivityLogs に `ErrorCode=LOCK_FENCED` で記録して終了する。ロールバック手順:
1. 自分が作った行（作成時に控えた SharePoint ID）について、**商談の最新 `WorkId` がその行を指していないことを確認**してから削除する（後続の保持者が既存行を採用＝adopt していた場合は削除しない）。
2. 商談の `WorkCreationLock`/`WorkId` には**触らない**（新しい保持者のもの）。

**後続保持者の整合**: 奪取後の保持者は L3 の既存検索で、旧保持者が残した `OpportunityCode` 一致行（`WorkId` 未接続）を**重複作成せず採用（書き戻し）**してよい。旧保持者がその後 L4/L5 で fenced になっても、手順1により採用済みの行は削除されない。いずれの順序でも**最終的に WorkHistory は1件**。

保証の範囲: SharePoint には複数アイテムにまたがるトランザクションが無く、**WorkHistory の Create 自体は商談の ETag では条件付けできない**。したがって fencing が保証するのは「**コミット点（L5）で成功できる保持者は1つだけ**」であり、旧保持者が fenced になる前に作った行は上記ロールバック/採用で収束させる（一時的に2行になる窓はあり得るが、コミット後に残るのは1行）。

原子性の根拠: ETag は項目の更新ごとに変わるため、L1 で読んだ ETag を条件にした L2 は同時起動でも成功するのは1つだけ。新コード: `LOCK_HELD`（スキップ・ログ不要）、`LOCK_FENCED`（旧保持者の中断・ロールバック・要ログ）。
系統2のボタンは独自実装で WorkHistory を作らず、**系統1と同一のフローを呼ぶだけ**にして L1〜L5 を一箇所に実装する。

> **スキーマ/実装は別PR**: `lists.json` への `WorkCreationLock`・`LockToken`（Opportunities）追加と Power Automate フロー実体は別PR。本PRは**spec change（スキーマ非変更・文書のみ）**。

#### フォールバック（補償策）— ロック列が未設置の旧環境向け
`WorkCreationLock` 未配備の環境でのみ、次の補償策を使う。**この補償策は原子性を保証しない。ロック列が標準であり、フォールバックは暫定。**

| 順 | ガード | 失敗時 |
|---|---|---|
| G1 | 実行直前に Opportunities を Get item で再取得し、最新の `Phase`/`Outcome` を再判定 | 条件外なら中断 |
| G2 | 最新 `WorkId` が非nullなら中断（系統1は無言スキップ、系統2は「既に工事あり」表示） | 中断 |
| G3 | `WorkHistory.OpportunityCode eq '{OpportunityId}'` で既存検索。1件以上あれば作成せず書き戻しのみ（§5） | 書き戻しのみ |
| G4 | Create item（WorkHistory）→ Update item（Opportunities.WorkId） | §8 |
| G5 | 作成後に再度 `OpportunityCode` で検索し2件以上なら、SharePoint ID が最小の行を正として WorkId に採用、他は削除せず `DUPLICATE_WORKID` を記録（人がロールバック手順で削除） | `DUPLICATE_WORKID` |

G2〜G4 の間に窓が残り、一時的な重複行が起こり得る（G5 で事後検知・手動収束、警告ログ）。ロック列を配備した環境では G1〜G5 は使わない。

## 8. 失敗時の運用

失敗時は ActivityLogs に1件記録する（既存列のみ使用）。

| 列 | 値 |
|---|---|
| Title | `商談→工事 遷移失敗 {OpportunityId}` |
| ActivityType | `その他`（`PROPERTY_*` 警告は `PropertyIssue`。§8.1） |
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
| `DUPLICATE_WORKID` | 失敗 | 重複作成を検知（§7.1 フォールバック G5）。人が削除 |
| `PROPERTY_EMPTY` | 警告（非エラー） | Opportunities.Property 未設定。**作成する**（通知なし） |
| `PROPERTY_NOT_FOUND` | 警告 | Lookup 先物件が削除/無効。Property 空で**作成する**＋ActivityLogs 記録（`ErrorCode` で SharePoint ビュー「要物件確認」に表示。§8.1） |
| `LOCK_HELD` | スキップ（非エラー） | 他系統がロック保持/先に更新済み。冪等スキップ（§7.1） |
| `LOCK_FENCED` | 中断（要ログ） | 旧保持者が奪取され fencing 不一致。作成途中の WorkHistory をロールバックして終了（§7.1） |

警告は遷移自体を止めず、Outcome は `その他` で記録する。
Power Automate の「失敗時に実行」分岐で記録し、フロー所有者へ通知する（本文に個人情報を載せない）。

### 8.1 ActivityLogs への ErrorCode 追加とビュー（設計・別PR実装）
`Summary` は Note（複数行テキスト）型で、SharePoint のビューフィルターは複数行テキスト列を条件にできず、Choice・単一行テキスト等の列で絞る。
大規模リストでは部分一致フィルターも使えない。そのため**絞り込みは専用の列で行う**。
（参考: Microsoft「Use filtering to modify a SharePoint view」 https://support.microsoft.com/en-us/sharepoint/data-and-lists/use-filtering-to-modify-a-sharepoint-view ）

- ActivityLogs に **`ErrorCode`**(Choice・索引・任意) を追加する: `CUSTOMER_MISSING` `PROPERTY_CUSTOMER_MISMATCH` `CREATE_FAILED` `WRITEBACK_FAILED` `DUPLICATE_WORKID` `PROPERTY_EMPTY` `PROPERTY_NOT_FOUND` `LOCK_FENCED`（`LOCK_HELD` は記録しない）。
- ActivityLogs.`ActivityType` に選択肢 **`PropertyIssue`** を追加する（物件警告用）。
- ビュー「要物件確認(PROPERTY_NOT_FOUND)」の CAML 案（`<Neq>` 不使用）:
  `<Where><Eq><FieldRef Name="ErrorCode"/><Value Type="Choice">PROPERTY_NOT_FOUND</Value></Eq></Where><OrderBy><FieldRef Name="ActivityDateTime" Ascending="FALSE"/></OrderBy>`
- **スキーマ（`ErrorCode` 列・`PropertyIssue` 選択肢）とビュー追加は別PR**。本PRは spec change で `lists.json` 非変更。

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
