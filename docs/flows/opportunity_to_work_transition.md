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
| Property は設定済みだが Lookup 先物件が削除/無効化されている、または PropertyCode が Properties に存在しない（`PROPERTY_NOT_FOUND`） | **警告扱い（作成＋SharePoint 内で要確認化）**。新規 WorkHistory の Property/PropertyCode は**空のまま作成を続行**（古いコードは転記しない）。ActivityLogs に `PROPERTY_NOT_FOUND` を Outcome=`その他` で記録する。商談担当者（`SalesOwner`）は SharePoint ビュー「要物件確認(PROPERTY_NOT_FOUND)」（ActivityLogs を Summary に `PROPERTY_NOT_FOUND` を含む行で絞り込み）を**物件確認タスク**として参照し、物件の復旧または再選択後に人が WorkHistory.Property を補完する。メール/Teams 通知は標準ルートに含めない（Teams/Outlook 通知は「別PRで検討（M365 標準通知の範囲内、追加課金なし）」） |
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

#### 標準: 案A — `WorkCreationLock` 列（Opportunities・Text・任意・未設定=ロックなし）
追加列（別PR）: `WorkCreationLock`(Text, 任意)。値は保持者の識別子 `{系統}:{RunId}`（例 `F1:OPP2WORK-20261130120000-ab12`）。

| 手順 | 内容 |
|---|---|
| L1 取得 | 商談を Get item し、**`WorkId` が空かつ `WorkCreationLock` が空**であることと、そのときの **ETag** を取得する。条件外なら中断（`WorkId` 非nullなら冪等スキップ、ロックありなら `LOCK_HELD`） |
| L2 原子的セット | 自分の識別子を `WorkCreationLock` に書く更新を、**L1 の ETag を `If-Match` に付けた条件付き更新**で行う（SharePoint REST `MERGE` + `IF-MATCH`。Power Automate では「SharePoint に HTTP 要求を送信」アクション）。**成功（2xx）した側のみ**が作成に進む。ETag 不一致（HTTP 412）＝先に誰かが更新済み → `LOCK_HELD` として**スキップ**（系統2は「別の処理が実行中/完了」を画面表示。冪等スキップでありエラー扱いにしない） |
| L3 作成 | ロック保持中に §6 検証 → §5 の既存検索（`OpportunityCode`）→ Create item（WorkHistory） |
| L4 書き戻し＋解放 | **1回の更新で** `WorkId` のセットと `WorkCreationLock` のクリアを同時に行う（アトミックな最終更新） |
| L5 異常時 | 作成失敗時は `WorkCreationLock` をクリアして §8 の失敗ログ。フローが落ちてロックが残った場合は、**10 分超の古いロック**（`RunId` の時刻部で判定）は上書き取得してよい（L2 は同様に ETag 条件付き）。復旧は §8 のチェックリスト |

原子性の根拠: SharePoint の ETag は項目が更新されるたびに変わるため、L1 で読んだ ETag を条件にした L2 は**同時に複数起動しても成功するのは1つだけ**になる。
成功した側だけが WorkHistory を作るので、**最終的な WorkHistory は1件**。新エラー/スキップコード: `LOCK_HELD`（スキップ。ログ不要・件数不変）。
系統2のボタンは独自実装で WorkHistory を作らず、**系統1と同一のフローを呼ぶだけ**にして L1〜L5 を一箇所に実装する。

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
| ActivityType | `その他` |
| CustomerId | 商談の顧客 |
| WorkId | 空（未作成）または作成済み工事 |
| Outcome | `その他`（成功時の記録は `成果あり`） |
| Summary | `[OPP2WORK] {エラーコード} {OpportunityId} RunId={...}` |

エラーコード:

| コード | 区分 | 意味 / WorkHistory |
|---|---|---|
| `CUSTOMER_MISSING` | 失敗 | 顧客欠損。作成しない |
| `PROPERTY_CUSTOMER_MISMATCH` | 失敗 | 物件の顧客≠商談の顧客。作成しない |
| `CREATE_FAILED` | 失敗 | 作成失敗 |
| `WRITEBACK_FAILED` | 失敗 | 書き戻し失敗（工事は残る） |
| `DUPLICATE_WORKID` | 失敗 | 重複作成を検知（§7.1 フォールバック G5）。人が削除 |
| `PROPERTY_EMPTY` | 警告（非エラー） | Opportunities.Property 未設定。**作成する**（通知なし） |
| `PROPERTY_NOT_FOUND` | 警告 | Lookup 先物件が削除/無効。Property 空で**作成する**＋ActivityLogs 記録（SharePoint ビュー「要物件確認」で確認） |
| `LOCK_HELD` | スキップ（非エラー） | 他系統がロック保持/先に更新済み。冪等スキップ（§7.1） |

警告は遷移自体を止めず、Outcome は `その他` で記録する。
Power Automate の「失敗時に実行」分岐で記録し、フロー所有者へ通知する（本文に個人情報を載せない）。

手動フォロー チェックリスト:
- [ ] ActivityLogs を Summary に `[OPP2WORK]` を含む行で絞り、未対応を確認
- [ ] 商談の WorkId が空か、WorkHistory に `OpportunityCode` 一致の行があるか確認
- [ ] 原因（顧客/物件の不整合など）を直す
- [ ] 系統2のボタンで再実行（二重作成されないこと）
- [ ] WorkHistory の Customer/Property/Opportunity と Code 列が一致していることを確認
- [ ] 対応済みを ActivityLogs に追記

## 9. セキュリティ・運用メモ
- 変更対象は Opportunities.WorkId と WorkHistory の新規1行のみ。削除は行わない。
- ログに氏名・連絡先・金額を載せない（ID とエラーコードのみ）。
- 本仕様の実装・本番適用は PO 承認後（Issue #11 方針）。
