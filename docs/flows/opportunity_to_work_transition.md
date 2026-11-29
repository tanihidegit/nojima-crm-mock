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
| Property は設定済みだが Lookup 先物件が削除/無効化されている、または PropertyCode が Properties に存在しない（`PROPERTY_NOT_FOUND`） | **警告扱い（作成＋通知）**。新規 WorkHistory の Property/PropertyCode は**空のまま作成を続行**（古いコードは転記しない）。ActivityLogs に `PROPERTY_NOT_FOUND` で記録し、`SalesOwner`（営業担当者）へメール通知（本文は OpportunityId/WorkId のみ）。物件の復旧または再選択後に人が WorkHistory.Property を補完 |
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

### 7.1 系統1/系統2 の同時実行ガード（共有保証）
「並列度1」はフロー定義1つの内部にしか効かない。系統1（SharePoint トリガー）と系統2（別起動経路）が同時に走ると、
両者がほぼ同時に「WorkId 未設定・既存検索0件」と判定して二重作成し得る。そのため並列度1だけに頼らず、次を**両系統共通の冒頭ガード順序**として固定する。

| 順 | ガード | 失敗時 |
|---|---|---|
| G1 | 実行直前に Opportunities を **Get item で再取得**し、最新の `Phase`/`Outcome` を再判定（トリガー時点の値は使わない） | 条件外なら中断 |
| G2 | 最新 `WorkId` が**非null**なら新規作成せず中断。系統1は**無言スキップ**、系統2は「既に工事あり（W…）」を**画面に表示して終了**（冪等スキップ） | 中断 |
| G3 | `WorkHistory.OpportunityCode eq '{OpportunityId}'` で既存検索。1件以上あれば作成せず、その行へ WorkId を書き戻すのみ（§5） | 書き戻しのみ |
| G4 | Create item（WorkHistory）→ Update item（Opportunities.WorkId） | §8 |
| G5 | **作成後の重複検知**: 再度 `OpportunityCode` で検索し2件以上なら、**SharePoint ID が最小の行を正**として WorkId に採用し、他は削除せず `DUPLICATE_WORKID` を記録（人がロールバック手順で削除） | `DUPLICATE_WORKID` |

**推奨**: 系統2のボタンは独自実装で WorkHistory を作らず、**系統1と同一のフローを呼ぶだけ**にして同じ並列度1の下で直列化し、上記 G1〜G5 を共通実装する（ロジックの二重管理も避ける）。

**G2〜G4 は原子的ではない**（SharePoint にトランザクションは無い）。G2 と G4 の間の極短い窓に二重作成が起こり得るため、窓を塞ぐ案を2つ併記する。

| 案 | 内容 | 長所 | 短所 |
|---|---|---|---|
| 案A（スキーマ追加） | Opportunities に一時ロック列 `WorkCreationLock`(Text, 任意) を追加。G2 の直後に自分の RunId を書き込み→再取得して自分の RunId なら続行、他者の値なら中断。終了時にクリア（失敗時は 10 分超の古いロックを無視） | 窓がほぼ消える | HIGH領域のスキーマ追加が必要（本PRでは未実施。採用時は別PR） |
| 案B（追加なし・**本PR推奨**） | 上記 G1→G2（WorkId 再取得）＋ G3（OpportunityCode 検索）＋ G5（作成後の重複検知）で多段防御。窓は残るが二重作成しても検知・無害化できる | スキーマ変更なし | 極稀に一時的な重複行（G5 で検知しログ・手動削除） |

本PRは案Bを採用し、案Aは運用で重複が観測された場合の追加策とする（PO判断）。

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
| `DUPLICATE_WORKID` | 失敗 | 重複作成を検知（§7.1 G5）。人が削除 |
| `PROPERTY_EMPTY` | 警告（非エラー） | Opportunities.Property 未設定。**作成する**（通知なし） |
| `PROPERTY_NOT_FOUND` | 警告 | Lookup 先物件が削除/無効。Property 空で**作成する**＋営業担当者へメール通知 |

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
