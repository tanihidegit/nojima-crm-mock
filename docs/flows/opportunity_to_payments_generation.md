# 商談成約 → Payments（入金管理）予定行 自動作成フロー設計

> 状態: **設計のみ（HIGH・Codex独立レビュー必須）**。Power Automate フロー実体・テナント適用・`provisioning/schema/lists.json` の変更は**含まない**。Refs #60 #115 / PR #227
> 関連: [商談→工事 遷移フロー](opportunity_to_work_transition.md)（WorkCreationLock / LockToken の正本）、[Payments 設計書](../payments/payment_management_design.md)、[テスト計画](opportunity_to_payments_test_plan.md)、[ロールバック](opportunity_to_payments_rollback.md)
> 前提PR: #221（Payments schema）、#187（商談→工事 遷移・fencing）、#225（sf_to_crm Payments 写像）

## 0. PO決定と設計の前提

**PO決定（2026-12-05）**: 成約後の Payments は「**予定行（契約金/中間金/最終金の3行）を自動作成し、金額・期日など不足分は担当者が補完**」する。金額の自動分割は行わない。

前提と、本PRで**実装できない**（別 HIGH schema PR が必要な）事項:

| # | 事項 | 現行 schema | 必要な別PR |
|---|---|---|---|
| 1 | `Payments.Opportunity`（Lookup）/ `OpportunityCode`（Text） | **無い**（Payments は WorkId/CustomerId のみ） | 列追加（冪等キーに使用） |
| 2 | `Payments.Source`（Choice、`Opportunity自動` 等） | **無い** | 列と選択肢の追加 |
| 3 | **`Payments.Amount` が必須（required）** | 必須 | **任意化**が必要。空の予定行は現行 schema では保存できない（これが無いと本設計は動かない） |
| 4 | `Opportunities.PaymentsCreationLock` / `PaymentsLockToken` | 無い | 列追加 |
| 5 | ActivityLogs `ErrorCode`: `PAYMENTS_GENERATION_SKIP` / `PAYMENT_WORK_LINK_MISMATCH` ほか（§7） | 無い | choices 追加 |
| 6 | ビュー `要補完Payments`、`Payments` 側の PaymentStatus 以外の状態管理 | 無い | ビュー追加（§5） |

上記が配備されるまで**フローを有効化しない**（フォールバックなし）。本書は schema 変更を含まず、`schema.json` / `lists.json` は無変更。

## 1. トリガー

### 1.1 条件（すべて満たすとき）

1. `Phase = '7.契約'` **AND** `Outcome = '成約'`
2. **OPP2WORK 成功確認**: `Opportunities.WorkId` が非null、かつ `WorkHistory`（その `WorkId`）が存在し、廃棄マーク（`Source='Opportunity転記(廃棄)'`／RunId 末尾 `-ABANDONED*`）でなく、`WorkHistory.OpportunityCode == Opportunities.OpportunityId`（§6.2）
3. **未作成**（§4 冪等）
4. 起動契機（いずれか）: (a) Phase/Outcome が今回の更新で変化、(b) `WorkId` が今回の更新で設定された（OPP2WORK の L5 書き戻し）、(c) 手動/日次の救済起動

一次絞り込み式の例（`WorkId` 非null まで）:
`@and(equals(triggerOutputs()?['body/Phase/Value'],'7.契約'), equals(triggerOutputs()?['body/Outcome/Value'],'成約'), not(empty(triggerOutputs()?['body/WorkIdId'])))`

> Phase/Outcome の変更だけを契機にすると、OPP2WORK の書き戻し（`WorkId` セット）より先に走った場合に条件2が満たせず、以後 Phase/Outcome が変わらないため**永久に作られない**。契機 (b)(c) で塞ぐ。

### 1.2 OPP2WORK との関係（並列ではなく直列）

**Payments は `WorkId`/`WorkCode` が必須のため、完全並列は不可。実行は OPP2WORK のコミット後の直列**とする。

- 別フロー（`OPP2PAY`）・**別ロック列**（`PaymentsCreationLock`/`PaymentsLockToken`）で、`OPP2WORK` のロックとは互いに待たず奪わない。
- ただし条件2により `WorkId` が確定するまで開始しない。先に起動した場合は**無言スキップ**し、OPP2WORK の L5 更新（`WorkId` セット）による再トリガーで再評価する。待機ループ・Delay は入れない。
- `OPP2PAY` は `WorkCreationLock`/`LockToken`/`WorkId` を**書かない**。`OPP2WORK` は `PaymentsCreationLock`/`PaymentsLockToken` を**書かない**。

## 2. 自動作成する予定行（3行・定型）

| Payments 列 | 値 |
|---|---|
| PaymentId | `PAY-` + 4桁以上連番（既存最大+1。ロック保持中に3行を連続採番。`^PAY-[0-9]{4,}$`、V1 一意） |
| WorkId / WorkCode | 関連工事（`Opportunities.WorkId` の LookupId / WorkHistory.WorkId 文字列）。**必須・OPP2WORK 先行作成が前提**（V2: 一致） |
| CustomerId / CustomerCode | 商談（`Opportunities.CustomerId` / `CustomerCode`）。**WorkHistory の顧客と一致を検証**（V3） |
| Opportunity / OpportunityCode | 元商談（LookupId / OpportunityId）。※別PRで列追加（§0-1） |
| PaymentType | `契約金` / `中間金` / `最終金` の**3行を定型で作成**（中間金の回数は担当者が行を追加。自動では増やさない） |
| PaymentStatus | `請求前`（初期値） |
| Source | `Opportunity自動`。※別PRで列追加（§0-2） |
| Memo | §3 の参考金額 or 原金額未確定。**個人情報を書かない** |
| RunId | `OPP2PAY-{yyyyMMddHHmmss}-T{PaymentsLockToken}`（3行同一。ロールバック単位） |

## 3. 補完が必要な項目（自動設定しない）

| 列 | 自動作成時 | 備考 |
|---|---|---|
| Amount | **空**（商談から判断不可） | 担当者が補完。※現行 schema は必須のため任意化が前提（§0-3） |
| DueDate / InvoiceDate / ReceivedDate / ReceivedAmount / PaymentMethod / BankAccount | **空** | 担当者が補完 |
| Memo | `EstimatedAmount from Opportunity: ¥{#,##0}`（`EstimatedAmount` が正の整数円のとき） | **参考表示のみ**。Amount の初期値・分割根拠にしない |

- `EstimatedAmount` が 0 / null / 負 / 小数: Memo=`原金額未確定`。**作成は続行**（予定行3件、金額は空。エラーにしない）。
- 3行すべてに同一の Memo 文言を入れる。金額は ActivityLogs に載せない。
- 担当者が Amount を入れる際の目安は §9（参考）。自動計算・自動入力はしない。
- 担当者が補完した後の状態遷移・不変条件は Payments 設計書 §4（請求前→請求中は `InvoiceDate`/`DueDate` 入力）。

## 4. 冪等性

**冪等キーは Opportunity Lookup**（Payments 設計書 V1 の `PaymentId` 一意だけでは、再試行・多重起動で新しい採番の行が増えるため冪等を保証しない）。

1. 判定: `Payments.Opportunity`（LookupId=当該商談）に紐づく行（`PaymentStatus` を問わず）が**1件以上** → 作成せずスキップ。取消済み行も「存在」とみなし自動再作成しない（§4-4）。
2. スキップ時: ActivityLogs に `ErrorCode=PAYMENTS_GENERATION_SKIP`（非エラー記録。理由コード: `EXISTS`／`PARTIAL`）。`LOCK_HELD` は記録しない。
3. **部分作成**（1〜2行のみ存在）: スキップも追加作成もせず `PAYMENTS_GENERATION_SKIP`（理由 `PARTIAL`）＋PO確認キューへ。残りは自動補完せず、担当者が行を追加するか、ロールバック手順で取消後に手動再起動。
4. 再作成は**手動起動のみ**（取消後の自動再作成はしない）。
5. 判定はロック保持後（§6 L3）に再実施する（取得前の判定だけに依存しない）。

## 5. 補完待ち状態の管理

- **要補完**: Payments 予定行で `PaymentStatus=請求前` かつ `Amount` 空（または `DueDate` 空）。専用の状態値は**追加しない**（`PaymentStatus` を増やさない）。
- 提案ビュー `要補完Payments`: 条件 `Amount IS NULL OR DueDate IS NULL`（CAML 例: `<Where><Or><IsNull><FieldRef Name="Amount"/></IsNull><IsNull><FieldRef Name="DueDate"/></IsNull></Or></Where>`、`PaymentStatus ne 取消` を AND、`DueDate` 昇順）。ビュー登録は別 schema PR（§0-6）。
- **担当者通知は本PR範囲外**（別PR・Power Automate 補助フローで検討）。当面はビューの目視運用。
- 請求書発行（`請求前`→`請求中`）には Amount・InvoiceDate・DueDate が必要（Payments 設計書 §4.1・§4.2）。空のまま `請求中` にできない運用を P5（作成時チェック）の対象とする。
- 同額・同期日の重複警告（Payments 設計書 §3.3-2）は、予定行が金額空で作られるため**自動作成フローでは比較しない**（本フローの警告仕様は設けない）。補完後の手入力時チェックは Payments 設計書 §6 P5 のまま。

## 6. 排他制御

### 6.1 方針
遷移フロー §7.1 L1〜L5 と同一方式（Opportunities 行の ETag `If-Match` による原子的取得＋`PaymentsLockToken` +1、期限切れ奪取も +1 必須、保持中の書込は `If-Match`＋token 確認、412 の分岐は遷移フロー §7.1.1 を準用）。

| 手順 | OPP2PAY |
|---|---|
| L1 読取 | Phase/Outcome/WorkId/`PaymentsCreationLock`/`PaymentsLockToken`/ETag。`WorkId` null→無言スキップ。ロック期限内→`LOCK_HELD` スキップ |
| L2 取得 | `PaymentsCreationLock`＋`PaymentsLockToken+1` を ETag 条件付きで同時書込（Work 側列は触れない） |
| L3 作成 | 再取得→§1.1 再検証→§6.2 の工事リンク検証→§4 冪等判定→3行 Create（同一 RunId `-T{T}`） |
| L4 検証 | 再取得し `PaymentsLockToken == T` かつ保持者一致、§1.1 再検証、RunId で再読取して**3行**を確認 |
| L5 解放 | `If-Match` で `PaymentsCreationLock` をクリア（`PaymentsLockToken` は残す） |

### 6.2 工事リンク検証（`PAYMENT_WORK_LINK_MISMATCH`）
次のいずれかなら Payments を作らず `PAYMENT_WORK_LINK_MISMATCH` を記録し、**WorkHistory 側の是正後の再トリガーを待つ**（`WorkId` 設定済みでも `WorkHistory` が未作成/廃棄/Lookup 不整合の場合を含む）:
- `Opportunities.WorkId` の参照先 WorkHistory が存在しない、または廃棄マーク
- `WorkHistory.OpportunityCode ≠ Opportunities.OpportunityId`
- `WorkHistory` の顧客 ≠ 商談の顧客（Payments V3）
- `WorkId`（Lookup）と WorkCode（Text）の不一致

`WorkId` が null の場合は §1.2 の無言スキップ（ログなし）で、本コードは記録しない。自ロックは解放し、**自動リトライはせず**次の契機（WorkId 設定・商談更新・日次救済）まで待つ。

### 6.3 fencing の強度と保証範囲
Payments には商談側のコミット列が無く、行 Create は商談 ETag で条件付けできないため、遷移フロー（`WorkId` 書込がコミット点）より**fencing は弱い**。旧保持者が fenced 後も作った行は残り得る。本PRは次で緩和する（Payments 側のコミット列追加は**別PRで検討**）。

- 緩和1: **Opportunity 側 ETag＋ロック**で作成開始を排他（L2）。
- 緩和2: **冪等ガード（§4）**を L3 で再実施し、既存あり（他保持者の行）なら作らない。
- 緩和3: 補完待ち設計により、予定行は金額空で請求前のまま人が確認する。重複が起きても**金額確定前に検知・取消できる**（誤請求リスクが低い）。
- fenced 時: 自分が作った行（`RunId` 一致のみ）を削除せず `取消`＋`Memo=ROLLBACK:LOCK_FENCED`（行 ETag 条件付き）。他の `RunId` の行には触れない。
- 作成後の件数検証（L4）で 3行でなければ §8 の取消ロールバック。

### 6.4 WorkCreationLock との両立
列・token・期限は独立。ただし同じ Opportunities 行の ETag を共有するため、他方の更新で 412 になる。**412 は `LOCK_HELD`/`LOCK_FENCED` と解釈せず再取得→バックオフ再試行（最大3回）**。実機で頻発する場合は再試行回数を見直す。

## 7. エラーハンドリング

| コード | 条件 | 動作 |
|---|---|---|
| （なし／Memo=`原金額未確定`） | `EstimatedAmount` 0/null/負/小数 | **作成続行**（§3）。エラー扱いにしない |
| `PAYMENT_WORK_LINK_MISMATCH` | §6.2 | 作らない。WorkHistory 是正後の再トリガー待ち。PO確認キュー |
| `PAYMENTS_GENERATION_SKIP` | §4 | 記録のみ（非エラー） |
| `CUSTOMER_MISSING` | 商談の顧客欠損 | 作らない（既存コード再利用） |
| `PAYMENTS_CREATE_FAILED` | Create 途中失敗 | §8 |
| `LOCK_FENCED` | §6.3 | 自分の行を取消 |
| `LOCK_HELD` | 期限内ロック | 記録しない |

- 新規 ErrorCode（`PAYMENTS_GENERATION_SKIP`/`PAYMENT_WORK_LINK_MISMATCH`/`PAYMENTS_CREATE_FAILED`）は**現行 choices に無く別 schema PR**。追加前は有効化しない。
- ActivityLogs: Title `商談→Payments {OpportunityId}`、ActivityType=`その他`、CustomerId、WorkId、Outcome（成功=`成果あり`、他=`その他`）、ErrorCode、Summary=`[OPP2PAY] {OpportunityId} RunId=...`。**氏名・連絡先・金額を載せない**。成功は ErrorCode 空。

## 8. 作成失敗時のロールバック
一部のみ作成された状態で失敗: 今回 `RunId` の行を**削除せず** `PaymentStatus=取消`＋`Memo=ROLLBACK:{コード}`（行 ETag 条件付き。取消には理由必須＝Payments 設計書 §4.1）。取消に失敗した行が残れば §4-3 の部分作成状態となり自動再実行は止まる（二重作成防止）。詳細・手動復旧は [rollback](opportunity_to_payments_rollback.md)。予定行は金額空・未請求のため、**入金済み行を含むケースは通常発生しない**（担当者が補完・請求した後は rollback §2 で行単位判断）。

## 9. 参考: 担当者が Amount を入力する際の目安（自動計算・自動入力はしない）

**仕様ではなく参考情報**。PO 承認済みの比率ではなく、フローはこの値を一切使わない。

| 契約タイプ（目安） | 契約金 | 中間金 | 最終金 | 期日の目安 |
|---|---:|---:|---:|---|
| 新築 | 10% | 40% | 50% | 契約日+7日／+60日／引渡予定日（無ければ+180日） |
| リフォーム等 | 担当者判断（例: 30% / 中間金なし / 70%） | | | 担当者判断 |
| 小口 | 本フロー対象外（遷移フローが `小口工事` を除外し WorkId が無い） | | | |

- 合計が `EstimatedAmount` または工事確定額と一致するかは、Payments 設計書 §5 R1 の検知（既存の要確認リスト）に任せる。
- 契約日は `WorkHistory.ContractSignedOn` を参照できる。引渡予定日の専用列は無い（`CompletedOn` は実績日）。

## 10. セキュリティ・運用
- 変更対象は Payments の新規行と Opportunities の `PaymentsCreationLock`/`PaymentsLockToken` のみ。物理削除なし（取消のみ）。ログ・Memo に氏名・連絡先・口座を載せない（Memo の参考金額は Payments の既存運用範囲）。
- 全停止スイッチ: 環境変数 `PaymentsGenerationEnabled`。実装・適用は PO 承認後、サンドボックス検証を経る。

## 11. 未決事項
1. 別 schema PR の範囲と順序（§0 の 1〜6）。特に `Amount` 任意化は既存データ・ローダー・V4/V5・サンプル・R1〜R5 検知への影響確認が必要。
2. 要補完の通知（Power Automate 補助フロー）。
3. 小口の導線（工事が作られないため Payments も対象外）。
4. Payments 側のコミット列（fencing 強化）の要否。
5. 税込/税抜（Memo 参考金額の意味）。
