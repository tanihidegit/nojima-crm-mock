# 商談成約 → Payments（入金管理）予定行 自動作成フロー設計

> 状態: **設計のみ（HIGH・Codex独立レビュー必須）**。Payments schema補足で `Amount` 任意化と `Opportunity` / `OpportunityCode` / `Source` を追加するが、フロー実体・テナント適用は含まない。`GenerationId`、Opportunities 側の Payments ロック列、ActivityLogs の ErrorCode choice、`要補完Payments` ビューは別 schema 作業が残るため、全前提の独立レビュー・適用が完了するまでフローを有効化しない。Refs #60 #115 / PR #227
> 関連: [商談→工事 遷移フロー](opportunity_to_work_transition.md)（WorkCreationLock / LockToken の正本）、[Payments 設計書](../payments/payment_management_design.md)、[テスト計画](opportunity_to_payments_test_plan.md)、[ロールバック](opportunity_to_payments_rollback.md)
> 前提PR: #221（Payments schema）、#187（商談→工事 遷移・fencing）、#225（sf_to_crm Payments 写像）

## 0. PO決定と設計の前提

**PO決定（2026-12-05）**: 成約後の Payments は「**予定行（契約金/中間金/最終金の3行）を自動作成し、金額・期日など不足分は担当者が補完**」する。金額の自動分割は行わない。

前提と、本PRで**実装できない**（別 HIGH schema PR が必要な）事項:

| # | 事項 | 現行 schema | 必要な別PR |
|---|---|---|---|
| 1 | `Payments.Opportunity`（Lookup）/ `OpportunityCode`（Text） | schema補足で追加済み | 冪等キーとテキストミラー |
| 2 | `Payments.Source`（Choice、`Opportunity自動` 等） | schema補足で追加済み | `Opportunity自動` / `手動` / `過去取込` |
| 3 | **`Payments.Amount` が必須（required）** | schema補足で任意化済み | 空の予定行を保存可能 |
| 4 | `Opportunities.PaymentsCreationLock` / `PaymentsLockToken` | 無い | 列追加 |
| 4b | **`Payments.GenerationId`（Text、索引）**: 作成した保持者の `PaymentsLockToken` 値（§6.3）。fenced 世代の部分作成行を識別する | 無い | 独立した別 HIGH schema 作業で追加（本補足の範囲外） |
| 5 | ActivityLogs `ErrorCode`: `PAYMENTS_GENERATION_SKIP` / `PAYMENT_WORK_LINK_MISMATCH` / `PAYMENTS_MANUAL_RECREATE_AFTER_CANCEL` / **`PAYMENTS_PROTECT_FILLED_ROW` / `PAYMENTS_FENCED_ALL_FILLED`** / `LOCK_FENCED`（既存だが Payments 側の用途追加）ほか（§7）。`LOOKUP_CODE_MISMATCH` / `BILLABLE_MISSING_RELATED_WORK`（[gap matrix §3.1.1](../architecture/lifecycle_idempotency_recovery_gap_matrix.md)）と同じ枠で追加 | 無い（`LOCK_FENCED` は存在） | choices 追加（同一の別 HIGH schema PR 枠） |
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
| GenerationId | 保持者の `PaymentsLockToken` 値 T（10進整数を Text で保持、3行同一。比較は整数化して行う）。※別PRで列追加（§0-4b）。人手作成行は**空** |
| RunId | `OPP2PAY-{yyyyMMddHHmmss}-T{PaymentsLockToken}`（3行同一。ロールバック単位。GenerationId と同じ T を含むが、世代判定は索引付きの GenerationId 列で行う） |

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

## 4. 冪等性と取消後の再作成

**冪等キーは Opportunity Lookup**（`PaymentId` 一意だけでは、再試行・多重起動で新しい採番の行が増えるため冪等を保証しない）。

### 4.1 有効行の定義と冪等判定（世代 GenerationId と補完済み保護）
- **有効行** = `Payments.Opportunity`（LookupId=当該商談）に紐づき、**`PaymentStatus ≠ 取消`** かつ **`RunId` に廃棄マーク（`-ABANDONED` 系: `-ABANDONED-FENCED` / `-ABANDONED-FAILED` / `-ABANDONED-SWEEP`）が無い**行。取消済み・廃棄マーク行は**冪等判定から除外**する。
- 補助判定: 同じ工事の `WorkCode` に紐づく有効行（同条件）も数える（和集合）。Opportunity Lookup 未設定の手動作成行の取りこぼしによる二重作成を防ぐ。補助判定でのスキップは理由 `EXISTS_BY_WORKCODE`。

#### 4.1-A 補完済み判定（人の入力を保護する共通ルール）
行が次の**いずれか**に当たれば**補完済み**（担当者が入力・状態変更した行）とみなす。判定は**行を読取った時点の ETag とともに**行い、安全側（疑わしければ補完済み）に倒す。

| # | 条件 |
|---|---|
| F1 | `Amount` が非 NULL かつ 0 より大きい |
| F2 | `DueDate` が非 NULL |
| F3 | `InvoiceDate` または `ReceivedDate` が非 NULL、あるいは `ReceivedAmount` が 0 より大きい |
| F4 | `PaymentStatus` が `請求前` 以外（`請求中`/`未入金`/`一部入金`/`入金済`。担当者・別フローが状態を進めた。`取消` は有効行ではないため対象外） |
| F5 | （追加判定・安全側）SharePoint 標準列の最終更新者 `Editor` がフローのサービスアカウント以外、または当該 PaymentId に対する人の編集・状態変更記録が監査ログ（SharePoint 変更履歴/M365 監査ログ。**有効な環境のみ**）にある |

- 自動作成直後の予定行は `Amount`/`DueDate` 等がすべて空で `PaymentStatus=請求前` のため、F1〜F4 のどれにも当たらない。`Memo` の参考金額表示（§3）はフロー自身が書くので判定に使わない。
- **共通ガード**: フローが行に**廃棄マーク（`-ABANDONED-*`＋`取消`）を付けるすべての経路**（§4.1 の先行世代無効化、§6.3 の fenced 自世代廃棄、日次の `-ABANDONED-SWEEP`、§6.3 の GENERATION_OVERLAP 整理、§8 の作成失敗ロールバック）は、**補完済み行には付けない**。補完済み行は維持し、PO確認キュー（ActivityLogs `ErrorCode=PAYMENTS_PROTECT_FILLED_ROW`、理由コード付き。氏名・金額なし）へ追加する。
- **競合（判定直後に人が補完）の防止**: 廃棄マークは**必ず「読取時の行 ETag を `If-Match` にした条件付き更新」**で行う。人の編集で ETag が変わるため、判定後に補完されたら 412 になる。412 は行を**再読取して §4.1-A を再判定**し、補完済みなら廃棄せず維持（PO確認キューへ）、未補完のままなら新 ETag でもう一度（最大3回）。
- 担当者通知は本PR範囲外（別PRの補助フロー）。当面は PO確認キュー（ActivityLogs のビュー）の目視運用。同一商談・同一理由の記録は1日1件に集約する。

#### 4.1-B 世代による分類
L3 で、ロック保持者の token を T とし、当該商談の有効行を `GenerationId` ごとに分けて判定する（`GenerationId` の比較は整数化して行う）:

| 有効行の GenerationId | 意味 | L3 の扱い |
|---|---|---|
| 空 | 担当者の手動作成行（世代なし。フローは廃棄・取消しない） | 常に有効行として数える（維持対象） |
| `> T` | 自分より新しい保持者がいる＝**自分が fenced** | 作成せず `LOCK_FENCED`（§6.3） |
| `== T` | **自分の世代**（同一保持中の再開・412 後の再試行） | 欠けている `PaymentType` だけを追加作成（キー: Opportunity＋PaymentType の被覆。同じ型を重複作成しない） |
| `< T` かつ **補完済み**（§4.1-A） | **維持対象**（fenced 世代でも人の入力を含むため有効行のまま残す） | 有効行として数える。その `PaymentType` は**作成しない**（既存を利用）。PO確認キューへ（`PAYMENTS_PROTECT_FILLED_ROW`） |
| `< T` かつ未補完で、`PaymentType` 3種が揃う世代（先行世代 P を除く） | 完全セット（コミット済みと扱う） | 有効セット。**作成せずスキップ**（`EXISTS`） |
| `< T` かつ未補完で、3種が揃わない（1〜2種） | **fenced 世代の部分作成行** | **有効行として数えず無視**。後片付け対象（§6.3） |

- **被覆（coverage）で判定する**: 有効セットが「完全」かは、**手動行・補完済みの維持行（任意の世代）・コミット済みの完全セット・自世代の行**の `PaymentType` が 契約金/中間金/最終金の3種を**各1件ずつ**覆うかで決める。世代が混在してよい（例: A の補完済み契約金＋B の中間金・最終金）。3種そろえば作成せず、足りない型だけを自世代 T で作成する。
- **先行世代の無効化**: L1 で「期限切れの非空ロック」を奪取した場合（L2 の奪取）、L1 で読んだ `PaymentsLockToken`（=T−1、先行保持者の世代 P）は**コミットされなかった世代**である（コミットなら L5 でロックが空になっているため）。奪取者は L3 の判定の**前**に、世代 P の有効行（空でない `GenerationId == P`）を**1行ずつ**次のとおり処理する:
  - **未補完行**（§4.1-A に当たらない）: 行 ETag 条件付きで `-ABANDONED-FENCED`＋`取消`＋`Memo=ROLLBACK:LOCK_FENCED`。P の3行が揃っていても、**奪取で打切られた世代は完全セットとして信頼しない**（先行保持者が再開すると L4 で fenced になり自分の行を廃棄するため、「完全」に見える未補完行を採用すると有効行が0件になる）。
  - **補完済み行**: **無効化しない**。維持対象としてそのまま有効行に残し、PO確認キューへ（`PAYMENTS_PROTECT_FILLED_ROW`）。
  先行保持者自身の廃棄更新と競合しても同じ状態に収束する（412 は再読取・再判定。既にマーク済みなら何もしない）。空ロックからの取得（先行がコミット済み、または初回）では先行世代の無効化は行わない。
- **維持対象があるときの作成**: B は維持対象（補完済み行・手動行）が覆っている `PaymentType` を**避け**、不足する型だけを作成する（例: A の契約金が補完済み→B は中間金＋最終金の2行のみ作成し、契約金は既存を利用）。B の作成行数は 3−（維持対象が覆う型の数）。
- **作成の保留（不整合）**: 次のいずれかなら B は**追加作成せず保留**し、PO確認キューへ（`PAYMENTS_PROTECT_FILLED_ROW`、理由 `INCONSISTENT`。自動修正しない）: (i) 維持対象に同じ `PaymentType` の有効行が2件以上、(ii) 維持対象の `Amount` 合計が `EstimatedAmount`（正の整数円のとき）を超える。保留中はロックを解放し、次の起動契機で再評価する。
- **全行補完済み**: 維持対象だけで3種が覆われる場合は**追加作成せず**、PO確認キューへ「先行世代全行補完済み、処理対象なし」（`PAYMENTS_PROTECT_FILLED_ROW`、理由 `ALL_FILLED`）。有効セット＝先行世代の補完済み行。
1. 有効行の被覆が3種そろう（完全セット、または維持対象の組合せ）、または手動行＋有効行が3件以上 → 作成せずスキップ。ActivityLogs `ErrorCode=PAYMENTS_GENERATION_SKIP`（理由 `EXISTS`）。`LOCK_HELD` は記録しない。
2. **手動行のみ**が1〜2件（世代なし）で他に有効行が無い → 追加作成せずスキップ＋PO確認キュー（`PAYMENTS_GENERATION_SKIP`、理由 `PARTIAL`）。残りは自動補完せず、担当者が行を追加するか、ロールバックで取消後に §4.2 で再作成。**フローが作成した世代付きの部分行（未補完・fenced 世代）は `PARTIAL` 停止の対象にしない**（上表）。**補完済みの世代付き行が1〜2件ある場合は維持対象として不足型のみ作成する**（`PARTIAL` 停止ではない）。
3. 判定は L3（ロック保持後）で再実施する。取得前の判定だけに依存しない。
4. 有効セットが0件（fenced 世代の未補完残骸のみ、または fenced 保持者が自行を廃棄して0件になった）の状態は、**次の起動契機（§1.1 の (a)(b) と日次救済 (c)）で自動再作成され収束**する（担当者取消ガード §4.2 の対象外。担当者の取消ではないため）。

### 4.2 取消後 Payments の扱い（取消後再作成）
- **取消済み Payments（`PaymentStatus=取消`）または RunId に `-ABANDONED` 系マークのある行は、冪等判定から除外**（§4.1）。
- **取消後の自動再作成ガード**: 有効行が0件でも、**担当者の取消**（`PaymentStatus=取消` かつ RunId に `-ABANDONED` 系マーク無し）が当該商談にある場合、自動フローは作成せず `PAYMENTS_GENERATION_SKIP`（理由 `CANCELLED_BY_OWNER`）で記録する。担当者が意図して取消した後に、日次救済等で勝手に再作成されるのを防ぐ。**フロー自身の廃棄マーク行（fenced・作成失敗の残骸）だけが残る場合はこのガードの対象外**で、自動リトライで再作成してよい。
- **担当者が手動で予定行を再作成する手順**:
  1. 手動作成行に `PaymentStatus=請求前` を設定する。
  2. `Opportunity`（Lookup）と `WorkId`/`WorkCode`/`CustomerId`/`CustomerCode` を設定する（冪等判定に載せるため、`Opportunity` の設定は必須運用）。
  3. `Memo` に `手動再作成・取消ID={取消した Payments の PaymentId}` を記録する（個人情報・金額を書かない）。
  4. ActivityLogs に `ErrorCode=PAYMENTS_MANUAL_RECREATE_AFTER_CANCEL` を記録する。記録は Payments 作成時チェック（Payments 設計書 §6.2 P5）の補助判定（`Memo` が `手動再作成・取消ID=` で始まる行の作成）で行う。手動行が1件でも有効行として存在する間、**自動フロー側は再トリガーしない**（手動行の存在＝§4.1 の冪等スキップ条件。手動作成が定型3行未満でも §4.1-2 で追加作成しない）。
- 取消ID は、取消対象の行が複数ある場合は代表1件でよい（全件は rollback の記録に残る）。取消ID の参照先が存在しない場合は P5 が差戻す（自動補完しない）。
- 再作成は**手動起動の経路のみ**とし、フローの手動モードで冪等ガード（§4.2 取消後ガード）を迂回する場合は、実行者と理由を ActivityLogs に残す（承認の持ち方は実装時に決める。未決）。
- 3行の作成はアトミックでない（SharePoint にトランザクションが無い）。有効行が3件揃うまでの窓が存在するため、判定は件数ではなく**有効行の有無**が主で、部分状態は §4.1-2 で停止する。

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
| L3 作成 | 再取得し **`PaymentsLockToken == T` を確認（§6.3）**→§1.1 再検証→§6.2 の工事リンク検証→（期限切れ奪取なら先行世代の**未補完行のみ**無効化、補完済み行は維持、§4.1）→§4 冪等判定（世代別・被覆分類・取消後ガード）→**維持対象が覆う型を除く不足型だけ** Create（同一 RunId `-T{T}`、**同一 GenerationId=T**）。**各行の Create の直前にも token を再確認**し、不一致なら以降を作らず §6.3 |
| L4 検証（コミット直前） | 再取得（新 ETag）し `PaymentsLockToken == T` かつ保持者一致、§1.1 再検証、自世代の行と維持対象の `PaymentType` が3種を**各1件ずつ**覆うことを再読取で確認（維持対象がある場合は作成行数が3より少ない）。**不一致は `LOCK_FENCED`（§6.3）** |
| L5 解放（fencing 付き） | L4 の ETag を `If-Match` にして `PaymentsCreationLock` をクリア（`PaymentsLockToken` は残す）。直前に token==T を再確認。412 は §6.3 の順で判定 |

### 6.2 工事リンク検証（`PAYMENT_WORK_LINK_MISMATCH`）
次のいずれかなら Payments を作らず `PAYMENT_WORK_LINK_MISMATCH` を記録し、**WorkHistory 側の是正後の再トリガーを待つ**（`WorkId` 設定済みでも `WorkHistory` が未作成/廃棄/Lookup 不整合の場合を含む）:
- `Opportunities.WorkId` の参照先 WorkHistory が存在しない、または廃棄マーク
- `WorkHistory.OpportunityCode ≠ Opportunities.OpportunityId`
- `WorkHistory` の顧客 ≠ 商談の顧客（Payments V3）
- `WorkId`（Lookup）と WorkCode（Text）の不一致

`WorkId` が null の場合は §1.2 の無言スキップ（ログなし）で、本コードは記録しない。自ロックは解放し、**自動リトライはせず**次の契機（WorkId 設定・商談更新・日次救済）まで待つ。

### 6.3 fencing（遷移フロー §7.1 と同方式）

期限切れロックを奪取された旧保持者が、L3 の判定を通過した後に再開して予定行を作成・コミットすると、重複作成になり得る。期限は活性（異常終了からの復旧）のためだけで、**安全性の根拠は fencing token**とする。遷移フロー [§7.1 / §7.1.1 / §7.1.2 / §7.1.3](opportunity_to_work_transition.md) と同方式を `PaymentsLockToken` に適用する（指摘引用の「PR #220 §3.1.1」は取消手順の記述で、fencing の正本は遷移フロー §7.1）。

- Opportunities に `PaymentsCreationLock` / **`PaymentsLockToken`**（遷移フローの `LockToken` に相当する別列。別 HIGH schema PR で追加。`LockToken` は遷移フロー専用で共有しない）。
- ロックの**取得・奪取のたびに +1**。期限切れ奪取も同じ手順（+1 なしの上書きは禁止）。保持者は取得時の値を T として保持し、以後すべての書込で提示する。
- **L3 作成の直前**（Create の前）と **L4/L5 のコミット直前**に、商談を再取得して `PaymentsLockToken == T` かつ保持者が自分であることを確認する。**L3 の冪等判定（§4.1）も同じ再取得の後に行う**。
- 不一致なら **`LOCK_FENCED`** と判定（遷移フロー §7.1.1 と同じ順序で判定する。412 だけで fenced としない。通常の商談編集でも ETag は変わる。412 は再取得し、`PaymentsLockToken` が T と一致かつ保持者が自分ならバックオフ再試行（最大3回））。
- fenced 時の動作:
  - ActivityLogs に `ErrorCode=LOCK_FENCED` を記録（`WorkId` を含める。金額・氏名なし）。
  - 自分が作成した予定行（**`GenerationId == T`（今回の `RunId` `-T{T}`）の行のうち、補完済みでない行のみ**）を**削除せず廃棄マーク**する（§4.1-A の共通ガード。補完済み行は維持して PO確認キュー `PAYMENTS_PROTECT_FILLED_ROW`。**自世代の全行が補完済み**なら廃棄せず `PAYMENTS_FENCED_ALL_FILLED` を記録して終了）: 行 ETag 条件付き（`If-Match`）で、RunId の末尾に **`-ABANDONED-FENCED`** を付け、`PaymentStatus=取消`、`Memo=ROLLBACK:LOCK_FENCED`。（Payments には廃棄を表す `Source` 値が無いため、廃棄の判定は RunId マークと `取消` の併用とする。）
  - 後続保持者 B の行（`GenerationId ≠ T`、別 RunId）・手動行（`GenerationId` 空）・商談の `PaymentsCreationLock`/`PaymentsLockToken` には**触れない**（世代で識別するため、他世代の行を誤って廃棄しない）。
  - 採用と廃棄の競合: 遷移フロー §7.1.2 の `-ADOPTED-T{T}` 方式は、予定行を**採用しない**（B は既存の有効行を見つければ**作らずスキップ**する）ため不要。A の廃棄更新が 412 で失敗した場合は行を再読取し、既に取消／別の保持者の行なら何もしない。
- **部分作成と世代（GenerationId）**: A が一部（例: 契約金・中間金）だけ作って停止し、B が奪取した場合、B の L3 は A の行を `GenerationId=T_A < T_B` の**fenced 世代の部分行**として**無視**し（§4.1）、自分の `T_B` で3行を作成する（A の行は「既存あり」として扱わない）。A は再開後、L4/L5 で fenced になり `GenerationId==T_A` の**未補完行のみ**廃棄する（担当者が補完済みの行は B の無効化でも A の廃棄でも触れない）。結果、有効セットは B（`T_B`）の3行のみ。複数保持者が順次奪取する場合（A→B→C）も、最後の C の世代だけが有効セットになり、中間の A/B の行は廃棄される。
  - 前提: 世代 `g < T` の保持者が有効保持者であり得ないのは、L2 が「ロック空 or 期限切れ」のときだけ取得を許し、取得ごとに token を +1 するため（有効期限内のロックには奪取しない）。期限は取得時刻＋10分の**サーバー時刻**基準とする。
  - **複数世代の有効行が同時に見える窓**（A が Create 応答待ちの最中に B が判定した場合など）は残り得る。B は L4 で `GenerationId ≠ T` の有効行を観測した場合 `PAYMENTS_GENERATION_SKIP`（理由 `GENERATION_OVERLAP`）を記録し自行は廃棄せず、A の L4 廃棄または日次の廃棄マーク（下記）で収束させる。有効な完全セットが複数世代にあるときは**最大の GenerationId のみ有効**として、下位世代の**未補完**行に `-ABANDONED-SWEEP` を付ける（§4.1-A の共通ガード）。補完済みの行は維持して PO確認キューへ（同じ `PaymentType` が両方補完済みなら自動処理せず PO 判断）。
- **2段階の後片付け**（遷移フロー §7.1.3 と同方式）:
  1. **廃棄マーク**（上記。採用・冪等判定の対象から外す）。日次バッチ（古い世代の後片付け）は、`GenerationId` が当該商談の最大世代より小さい廃棄行（`-ABANDONED-FENCED` 等）を段階1→段階2の対象とする。`-ABANDONED-SWEEP` は、`Source=Opportunity自動` で有効行にも廃棄行にもならない孤児（ロック保持者の異常終了。例: 3行のうち一部だけ作成され `-ABANDONED` が付かなかった行）を、日次バッチが行 ETag 条件付きで同様に廃棄マークする。
  2. **有効行ゼロ確認→削除**: 次回以降のバッチ（24時間以上後）で、当該商談に有効行（現世代・最大 GenerationId の完全セット）が存在することを再確認し、廃棄行に**入金・補完（Amount/DueDate 入力）が無い**ことを確認した行のみを削除候補とする。**既定は削除せず `取消` のまま保持**（Payments 設計書 §3.3-4 の履歴保全原則）。物理削除は PO が承認した場合だけ、同一ステップで再確認してごみ箱へ。古い一覧だけで削除しない。補完済み（Amount 入力あり）の行は削除対象にしない。
- 保証の範囲: Payments 側にはコミット列が無く、行 Create は商談 ETag で条件付けできない。fencing が保証するのは「**fenced になった保持者の行は L4/L5 の検証で必ず廃棄マークされ、有効な予定行は1セットに収束する**」ことであり、廃棄マーク前の短い窓で有効でない行が見える可能性は残る。窓は**冪等判定（§4.1）で後続保持者が重複作成しない**ことと、予定行が金額空・`請求前`で**請求・入金に使われる前に人が確認する**ことで緩和する。Payments 側のコミット列は別PRで検討する。
- 緩和の併用: ①Opportunity 側 ETag＋ロック（L2）、②L3 の世代別冪等再判定（§4.1）、③L4 で `GenerationId==T` の行が3件であることの検証、④fenced 時の自世代のみの廃棄マーク、⑤先行世代の無効化、⑥日次の最大世代基準の廃棄マークと未生成救済（§4.1-4）。
- **収束の保証**: 有効な予定行セットは (i) 後続保持者 B の完了、または (ii) 日次救済による再作成のいずれかで**最終的に1セット**になる。fenced 保持者の廃棄後に有効行が一時的に0件になり得るが、遷移フローの `WorkId` コミット点のような即時の単一性は保証しない（Payments 側のコミット列は別PRで検討）。

### 6.4 WorkCreationLock との両立
列・token・期限は独立。ただし同じ Opportunities 行の ETag を共有するため、他方の更新で 412 になる。**412 は `LOCK_HELD`/`LOCK_FENCED` と解釈せず再取得→バックオフ再試行（最大3回）**。実機で頻発する場合は再試行回数を見直す。

## 7. エラーハンドリング

| コード | 条件 | 動作 |
|---|---|---|
| （なし／Memo=`原金額未確定`） | `EstimatedAmount` 0/null/負/小数 | **作成続行**（§3）。エラー扱いにしない |
| `PAYMENT_WORK_LINK_MISMATCH` | §6.2 | 作らない。WorkHistory 是正後の再トリガー待ち。PO確認キュー |
| `PAYMENTS_GENERATION_SKIP` | §4（理由 `EXISTS`/`EXISTS_BY_WORKCODE`/`PARTIAL`/`CANCELLED_BY_OWNER`） | 記録のみ（非エラー） |
| `CUSTOMER_MISSING` | 商談の顧客欠損 | 作らない（既存コード再利用） |
| `PAYMENTS_CREATE_FAILED` | Create 途中失敗 | §8 |
| `PAYMENTS_PROTECT_FILLED_ROW` | 補完済み行の保護（§4.1-A。理由: `PRIOR_GENERATION`/`INCONSISTENT`/`ALL_FILLED` 等） | 記録のみ（非エラー・PO確認キュー）。補完済み行は廃棄・取消しない。`INCONSISTENT` は不足型の作成を保留 |
| `PAYMENTS_FENCED_ALL_FILLED` | fenced になった保持者の自世代の全行が補完済み（§6.3） | 廃棄せず記録のみ（PO確認キュー） |
| `LOCK_FENCED` | §6.3 | 自分の行に `-ABANDONED-FENCED`＋`取消`、ActivityLogs 記録（削除しない） |
| `PAYMENTS_MANUAL_RECREATE_AFTER_CANCEL` | §4.2 担当者の手動再作成を P5 が検知 | 記録のみ（非エラー）。自動フローは再トリガーしない |
| `LOCK_HELD` | 期限内ロック | 記録しない |

- 新規 ErrorCode（`PAYMENTS_GENERATION_SKIP`/`PAYMENT_WORK_LINK_MISMATCH`/`PAYMENTS_CREATE_FAILED`/`PAYMENTS_MANUAL_RECREATE_AFTER_CANCEL`）は**現行 choices に無く別 schema PR**（`LOCK_FENCED` は既存）。`PAYMENTS_PROTECT_FILLED_ROW` / `PAYMENTS_FENCED_ALL_FILLED` も Item #118 の別 HIGH schema PR の対象に含める。追加前は有効化しない。
- ActivityLogs: Title `商談→Payments {OpportunityId}`、ActivityType=`その他`、CustomerId、WorkId、Outcome（成功=`成果あり`、他=`その他`）、ErrorCode、Summary=`[OPP2PAY] {OpportunityId} RunId=...`。**氏名・連絡先・金額を載せない**。成功は ErrorCode 空。

## 8. 作成失敗時のロールバック
一部のみ作成された状態で失敗: 今回 `RunId` の行を**削除せず** RunId 末尾に `-ABANDONED-FAILED`、`PaymentStatus=取消`、`Memo=ROLLBACK:{コード}`（行 ETag 条件付き。取消には理由必須＝Payments 設計書 §4.1）。**補完済み（§4.1-A）の行は取消さず維持**し PO確認キュー（`PAYMENTS_PROTECT_FILLED_ROW`）へ回す。取消に失敗した行が残れば §4.1-2 の部分作成状態となり自動再実行は止まる（二重作成防止）。廃棄マーク行は冪等判定から除外されるため、全行が廃棄された場合は自動リトライで再作成できる（担当者取消ガードの対象外、§4.2）。詳細・手動復旧は [rollback](opportunity_to_payments_rollback.md)。予定行は金額空・未請求のため、**入金済み行を含むケースは通常発生しない**（担当者が補完・請求した後は rollback §2 で行単位判断）。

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
