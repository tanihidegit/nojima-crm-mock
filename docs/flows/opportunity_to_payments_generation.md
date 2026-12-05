# 商談成約 → Payments（入金管理）自動作成フロー設計

> 状態: **設計のみ（HIGH・Codex独立レビュー必須）**。Power Automate フロー実体・本番/検証テナントへの適用・`provisioning/schema/lists.json` の変更は**含まない**。Refs #60 #115
> 関連: [商談→工事 遷移フロー](opportunity_to_work_transition.md)（WorkCreationLock / LockToken の正本）、[Payments 設計書](../payments/payment_management_design.md)、[テスト計画](opportunity_to_payments_test_plan.md)、[ロールバック](opportunity_to_payments_rollback.md)
> 前提PR: #221（Payments schema）、#187（商談→工事 遷移・fencing）、#225（sf_to_crm Payments 写像）

## 0. 設計上の重要な前提（先に読む）

1. **PaymentsCreationLock / PaymentsLockToken は現行 schema に存在しない**。`Opportunities` への列追加（§4.1）は**別 HIGH schema PR**で行う。本PRは `schema.json`／`lists.json` を変更しない。列が未配備の環境では本フローを有効化しない（§4.5 フォールバックなし）。
2. **Payments は `WorkId`（Lookup）＋`WorkCode` が必須**（Payments 設計書 §2・§3.1）。工事に紐づかない Payments は作れない。よって「工事作成と完全並列」はできず、**ロックと実行は独立（別ロック列・別フロー）だが、Payments 作成の前提条件として工事（`Opportunities.WorkId` 非null）が先に存在する必要がある**（§1.2、§7）。
3. **Payments 設計書 §1.2 の記述「遷移フローは Payments を自動作成しない」は、本フローで置き換わる**（遷移フロー本体は引き続き Payments を作らない。作るのは本フロー＝別フロー）。設計書 §1.2 の文言更新は §7.4 に差分案を記載し、本PRで最小修正する。
4. 分割比率・DueDate 起算は PO 承認が必要な業務ルール。本書の既定値（10/40/50、+7/+60/+180日）は**依頼どおりの初期値**で、承認前は設計案の扱い（§10 未決）。
5. 金額は税込/税抜が未決（Payments 設計書 §9-1）。本フローは `EstimatedAmount` を**そのまま分割するだけ**で税処理をしない。

## 1. トリガー

### 1.1 条件（すべて満たすとき実行）

Opportunities のアイテム作成/更新時に評価:

1. `Phase = '7.契約'` **AND** `Outcome = '成約'`
2. `WorkId` が非null（工事作成済み。§1.2）
3. `WorkCategory` が対象（§3 の契約タイプ写像。`小口工事(100万円未満)` は §3.3）
4. **未生成**: 当該工事（`Payments.WorkCode eq '{WorkId}'`）に**取消以外の Payments が0件**（§5 冪等）。
5. 次のいずれか: (a) Phase/Outcome が今回の更新で変化（*Has Column Changed*）、(b) `WorkId` が今回の更新で設定された（遷移フローの書き戻し）、(c) 手動再実行（§1.3）

一次絞り込み式の例（`WorkId` 非null まで）:
`@and(equals(triggerOutputs()?['body/Phase/Value'],'7.契約'), equals(triggerOutputs()?['body/Outcome/Value'],'成約'), not(empty(triggerOutputs()?['body/WorkIdId'])))`

> 「旧状態からの状態変更」だけをトリガー条件にしない。遷移フローの書き戻し（`WorkId` セット）より前に Phase/Outcome の変更トリガーが走ると `WorkId` が空で条件2を満たせず、以後 Phase/Outcome が変化しないため**永久に生成されない**。(b) と §1.3 の救済経路でこれを塞ぐ。

### 1.2 遷移フローとの関係（並列の設計）

| 項目 | 設計 |
|---|---|
| フロー定義 | 遷移フロー（`OPP2WORK`）と**別フロー**（`OPP2PAY`）。同一 Opportunities トリガーを両方が受ける |
| ロック | **別ロック列**（`WorkCreationLock`/`LockToken` と `PaymentsCreationLock`/`PaymentsLockToken`）。互いに待たない・奪わない |
| 順序依存 | `OPP2PAY` は `WorkId` が非null になるまで**開始しない**（条件2）。`OPP2WORK` の L5 コミット（`WorkId` セットとロック解放を1回の更新）で発生するトリガーが `OPP2PAY` の主起動点（条件5-b） |
| 並列に動く範囲 | 同一商談への**他の編集**・`OPP2WORK` の後片付け・系統2再実行などと並行しても、`OPP2PAY` は自分のロック列だけで排他される。`OPP2WORK` 実行中（`WorkId` 未設定）に `OPP2PAY` が起動した場合は条件2で**無言スキップ**（ログ不要）し、`WorkId` 書き戻し後のトリガーで再評価される |
| 推奨 | 依頼の「並列」は**ロック・フロー定義の独立**として採用。実行順序は `OPP2WORK` → `OPP2PAY` の**事実上の直列（データ依存）**。直列化のための待機ループ・Delay は入れない |

### 1.3 救済（手動）起動
`WorkId` 設定済みかつ Payments 未生成の商談を拾う手動/日次救済（遷移フロー系統2に相当）。トリガー取りこぼし・列未配備期間に成約した商談の補完用。同じ §2〜§6 を同一フローで実行する（ロジックを複製しない）。

## 2. 分割ロジック

### 2.1 既定の分割（新築）

`EstimatedAmount` を**整数円（Decimal）**で扱う。

| PaymentType | 比率 | 金額 | DueDate |
|---|---:|---|---|
| 契約金 | 10% | `floor(E × 0.10)`（円未満切捨て） | 契約日 + 7日 |
| 中間金 | 40% | `floor(E × 0.40)` | 契約日 + 60日 |
| 最終金 | 50% | **`E − 契約金 − 中間金`**（端数・誤差を吸収） | 引渡予定日、無ければ 契約日 + 180日 |

- 最終金は**残額方式**で決める（§6.2）。比率 50% を直接掛けない。
- **契約日** = `WorkHistory.ContractSignedOn`（遷移フローが成約実行日で設定。`Opportunities` に契約日列は無い）。空なら実行日（JST）。
- **引渡予定日** = 現行 schema に専用列が無い。`WorkHistory.CompletedOn` が入っていればそれを採用、無ければ 契約日+180日。専用列（予定引渡日）の追加は別PR・PO判断（§10）。
- DueDate は「最終金 ≥ 中間金 ≥ 契約金」の順序を満たすこと。引渡予定日が中間金 DueDate より前になる場合は 最終金 DueDate = 中間金 DueDate（順序保証）とし、`Memo` に補正理由コードのみ記録。
- 日付は JST 日付で計算（`convertFromUtc(utcNow(),'Tokyo Standard Time','yyyy-MM-dd')`）。

### 2.2 各行の転記列

| Payments 列 | 値 |
|---|---|
| PaymentId | `PAY-` + 4桁以上連番（既存最大+1。**§4 のロック保持中に3行を連続採番**。`^PAY-[0-9]{4,}$`、V1 一意） |
| WorkId / WorkCode | `Opportunities.WorkId`（LookupId）/ WorkHistory.WorkId 文字列（V2: 一致） |
| CustomerId / CustomerCode | Opportunities.CustomerId / CustomerCode。**WorkHistory の顧客と一致を検証**（V3）。不一致は作成せず `WORK_CUSTOMER_MISMATCH` |
| PaymentType | `契約金` / `中間金` / `最終金` |
| PaymentStatus | `請求前`（既定。請求書発行は人手） |
| InvoiceDate / ReceivedDate / ReceivedAmount | 空 |
| DueDate | §2.1 |
| Amount | §2.1（Currency、円整数） |
| Memo | 個人情報・金額を書かない。補正理由コード等の固定文字列のみ |
| RunId | `OPP2PAY-{yyyyMMddHHmmss}-T{PaymentsLockToken}`（ロールバックの単位。3行で同一値） |

### 2.3 合計検証
作成前に `Σ Amount == EstimatedAmount` を検証（§6.2 の残額方式により正常時は必ず一致。不一致は実装不備として停止）。作成後に Payments を `RunId` で再読取し、件数=分割数・合計一致を確認（§6.3）。

## 3. 分割比率のカスタマイズ

### 3.1 契約タイプ別の比率（初期案・PO承認待ち）

契約タイプは `Opportunities.WorkCategory` から導出（専用列は追加しない）。

| 契約タイプ | WorkCategory | 契約金 | 中間金 | 最終金 | 備考 |
|---|---|---:|---:|---:|---|
| 新築 | 新築工事 | 10% | 40% | 50% | 既定（依頼どおり） |
| リフォーム | リフォーム工事(100万円以上)／増改築工事／大規模リノベーション | 30% | — | 70% | 中間金なし（2分割）。**比率は仮置き（PO承認要）** |
| 小口 | 小口工事(100万円未満) | — | — | — | **§3.3** |

> リフォーム 30/0/70 と中間金の有無は依頼文に比率の指定がないための**仮置き**。承認前に実装しない。中間金0%の場合は中間金行を**作らない**（0円行は作らない）。

### 3.2 設定の持ち方
- **推奨**: SharePoint 設定リスト `PaymentSplitConfig`（契約タイプ・種別・比率・DueDate起算日数・有効フラグ）。PO が編集可能。**リスト新設は別 schema PR**（本PR範囲外）。
- **暫定（設定リスト未配備）**: 本書 §3.1 の表を**固定仕様**とし、フローの定数（環境変数）で保持。変更は本書改訂PR＋レビューを経る。
- 設定読込時の検証: 比率合計＝100%、各比率 0〜100、`契約金`・`最終金` は必須行、有効行が1つも無ければ生成せず `PAYMENTS_CONFIG_INVALID`。比率は**フロー実行時点の値をスナップショット**として RunId 単位で ActivityLogs に記録（後で変更されても過去分は再計算しない）。
- 金額計算は Decimal 前提（Power Automate は float のため、`mul`/`div` を使わず**整数円×比率(整数パーミル)÷1000 を `div` 後に切捨て**。比率は整数%（またはパーミル）で保持し浮動小数を持ち込まない）。

### 3.3 小口工事（要PO判断・本PRでは生成しない）
遷移フローは `小口工事(100万円未満)` を対象外とし工事を作らない（`WorkId` 無し）。Payments は `WorkId` 必須のため**生成不可**。小口は `PaymentType=小口` 1行（請求即入金が多い）が自然だが、(a) 小口用工事（`WorkClass=小口`）の作成導線、(b) Payments の `WorkId` 必須の例外、のいずれかが必要で、どちらも別PR・PO判断。本フローは小口を**スキップして `PAYMENTS_GENERATION_SKIP`（理由: `OUT_OF_SCOPE_KOGUCHI`）を記録**する（テスト計画に含む）。

## 4. 排他制御

### 4.1 追加列（別 schema PR の前提）

| 対象 | 列 | 型 | 備考 |
|---|---|---|---|
| Opportunities | `PaymentsCreationLock` | Text（任意） | `WorkCreationLock` と同形式 `{系統}:{RunId}\|{期限ISO8601}`、期限=取得+10分 |
| Opportunities | `PaymentsLockToken` | Number（任意、初期空=0） | fencing 世代。取得/奪取のたび +1 |

**本PRでは追加しない**。別 HIGH PR（schema・contract・fixture・sanity hash 再生成を伴う）で追加し、本書はその前提として読む。

### 4.2 方式
遷移フロー §7.1 L1〜L5 と**同一方式**（ETag `If-Match` による原子的取得＋ `PaymentsLockToken` +1、期限切れ奪取も +1 必須、保持中の全書込は `If-Match`＋token 確認、412 の分岐は §7.1.1 を準用）。以下だけが異なる。

| 手順 | OPP2PAY での内容 |
|---|---|
| L1 読取 | `Phase`/`Outcome`/`WorkId`/`PaymentsCreationLock`/`PaymentsLockToken`/ETag。`WorkId` が null → 無言スキップ。ロック期限内 → `LOCK_HELD` スキップ |
| L2 取得 | `PaymentsCreationLock`＋`PaymentsLockToken+1` を ETag 条件付きで同時書込（`WorkCreationLock`/`LockToken`には触れない） |
| L3 作成 | 再取得→§1.1 再検証→§6 の検証→既存検索（§5）→ Payments を**3行（または設定行数）Create**。全行に同一 `RunId`（`-T{T}` 付き） |
| L4 検証 | 再取得し `PaymentsLockToken == T` かつ保持者一致、§1.1 再検証、作成行の件数・合計再確認 |
| L5 コミット | `If-Match` 付き1回の更新で `PaymentsCreationLock` をクリア（`PaymentsLockToken` は世代として残す）。Payments 側には「商談へ書き戻す参照」が無いため、**コミットの正本は Payments 行の存在（`RunId` 一致）**であり、ロックのクリアは解放のみ |

**WorkCreationLock との相互排他は不要**で、取らない（§7.2）。

### 4.3 fencing の限界（遷移フローと同じ性質、かつ強い注意点）
遷移フローは `Opportunities.WorkId` への書込がコミット点なので「コミットできる保持者は1つ」と言える。**Payments には商談側のコミット列が無く**、行の Create は商談 ETag で条件付けできない。したがって旧保持者（fenced）が L3 で既に作った行は**残る**。fenced 判定時の扱い（§4.4）と §5 の「作成前再検索」「作成後の件数検証」の組合せで重複を検知・無効化する。これは**弱い保証**であり、レビューで重点確認する。

### 4.4 LOCK_FENCED 時の処理
- 自分が作った Payments（`RunId` 一致）を**削除せず `PaymentStatus=取消`＋`Memo` に理由コード `LOCK_FENCED`** で無効化（各行 ETag `If-Match`）。
- ただし後続保持者 B が既に同じ行を「既存あり」と判定してスキップしている可能性があるため、**自分の行を取消す前に `RunId` が自分のものか再確認**し、B が作った行（別 RunId）には触れない。
- 商談の `PaymentsCreationLock`/`PaymentsLockToken` は触らない。ActivityLogs に記録（§6.4）。

### 4.5 フォールバックなし
ロック列未配備の環境では**フローを無効化**する（遷移フローのような G1〜G5 補償策は設けない。Payments の誤重複は金額二重請求に直結するため、非原子的な補償で運用しない）。

## 5. 冪等性

1. **判定キー**: `Payments.WorkCode eq '{WorkId文字列}'` かつ `PaymentStatus ne '取消'` が**1件以上** → 作成せずスキップ。
2. スキップ時 ActivityLogs（§6.4）: `ErrorCode=PAYMENTS_GENERATION_SKIP`（非エラー、`Outcome=成果あり`でなくその他。§6.4）。`LOCK_HELD` は記録しない（遷移フロー同様）。
3. **部分生成の扱い**: 1〜(N-1)件だけ存在する場合（作成途中の異常終了）は**スキップも追加作成もしない**。`PAYMENTS_PARTIAL_EXISTS` を記録し、PO確認キューへ（§6.1）。自動で残りを補完しない（金額整合の責任を人に残す）。復旧は rollback §3。
4. **Payments 設計書 §3.3** の「`契約金`・`最終金` は取消以外1件まで」を作成前に再確認（既存検索が0件でもロック保持中に再検索して確認）。
5. 取消済みのみの商談: 取消以外が0件なので**再生成の対象**になる。ただし**自動再生成は行わない**（誤生成の取消後に自動で再作成されると運用と衝突）。再生成は手動起動（§1.3）のみ。トリガー条件5-a/5-b 経由では「取消済み Payments が1件でもある」場合スキップし `PAYMENTS_GENERATION_SKIP`（理由 `CANCELLED_EXISTS`）。
6. `EstimatedAmount` が成約後に変更された場合: 生成済みなら**再計算しない**（金額差は Payments 設計書 §5 R1 の検知に任せる）。

## 6. エラーハンドリング

### 6.1 エラー一覧と動作

| コード | 条件 | 動作 |
|---|---|---|
| `PAYMENTS_AMOUNT_UNDEFINED` | `EstimatedAmount` が null / 0 / 負 | **Payments を作らない**。PO確認キューへ（本節末）。自ロック解放 |
| `PAYMENTS_CONFIG_INVALID` | 設定の比率合計≠100%、必須行欠落 | 作らない。PO確認 |
| `PAYMENTS_PARTIAL_EXISTS` | §5-3 | 作らない。PO確認 |
| `WORK_CUSTOMER_MISMATCH` / `CUSTOMER_MISSING` | 顧客不整合（Payments 設計書 V2/V3） | 作らない |
| `PAYMENTS_CREATE_FAILED` | Create 途中失敗 | §6.3 ロールバック |
| `PAYMENTS_TOTAL_MISMATCH` | 作成後の再読取で件数/合計が不一致 | §6.3 ロールバック |
| `LOCK_FENCED` | §4.4 | 自分の行を取消 |
| `PAYMENTS_GENERATION_SKIP` | §5（非エラーの記録） | 記録のみ |
| `LOCK_HELD` | ロック期限内 | 記録しない |

**PO確認キュー**: ActivityLogs の `ErrorCode` で絞るビュー（遷移フロー §8.1「要物件確認」と同方式）。ビュー新設と ErrorCode choices 追加は別 schema PR。

### 6.2 丸め・Decimal
- 計算は**整数円**。`契約金 = floor(E×契約率)`、`中間金 = floor(E×中間率)`、`最終金 = E − Σ(他)`。最終金は常に非負（比率合計=100% を §3.2 で保証、`E` が極小で他が `E` 超になるケースは各行を `min` で丸めた後 最終金 ≥ 0 を確認し、負なら `PAYMENTS_TOTAL_MISMATCH` で停止）。
- `EstimatedAmount` が**非整数**（円未満）の場合: Opportunities.EstimatedAmount は Number 型。小数は**停止**（`PAYMENTS_AMOUNT_UNDEFINED`、理由コード `NON_INTEGER`）。勝手に丸めて請求額を決めない。
- 1行あたり `Amount ≥ 1` を要求。0円行は作らない。

### 6.3 作成失敗時のロールバック（取消マーク）
- 3行のうち一部だけ作成された状態で失敗した場合: 今回の `RunId` の行を**削除せず** `PaymentStatus=取消`、`Memo=ROLLBACK:{ErrorCode}`（理由必須。Payments 設計書 §4.1）に行 ETag 条件付き更新する。
- 取消にできた行・できなかった行を ActivityLogs（`PAYMENTS_CREATE_FAILED`）に件数のみ記録。取消に失敗した行が残る場合は `PAYMENTS_PARTIAL_EXISTS` 状態となり、以後の自動再実行は §5-3 で止まる（二重生成防止）。
- 商談の `PaymentsCreationLock` はクリアせず期限失効に任せるか、自ロックなら解放する（実装時 L5 と同条件の `If-Match` 更新）。
- ロールバック不能・手動復旧は [rollback 文書](opportunity_to_payments_rollback.md)。

### 6.4 ActivityLogs 記録
既存列のみ使用。Title `商談→Payments {OpportunityId}`、`ActivityType=その他`、`CustomerId`、`WorkId`、`Outcome`（成功=`成果あり`、スキップ/失敗=`その他`）、`ErrorCode`、`Summary=[OPP2PAY] {OpportunityId} RunId=... splits=...`。**氏名・連絡先・金額を載せない**。

> `PAYMENTS_GENERATION_SKIP`・`PAYMENTS_AMOUNT_UNDEFINED`・`PAYMENTS_PARTIAL_EXISTS`・`PAYMENTS_CREATE_FAILED`・`PAYMENTS_TOTAL_MISMATCH`・`PAYMENTS_CONFIG_INVALID` は**現行 ErrorCode choices に存在しない**（`WORK_CUSTOMER_MISMATCH` も同様）。追加は別 HIGH schema PR。追加前は実装・有効化しない。成功ログ用に ErrorCode は空のまま `Outcome=成果あり` で記録する。

## 7. 既存仕様との整合

### 7.1 WorkCreationLock と PaymentsCreationLock の両立
- 列・token・期限は完全に独立。`OPP2WORK` が `WorkCreationLock` を保持中でも `OPP2PAY` は `PaymentsCreationLock` を取得できる（ただし条件2により `WorkId` 設定後）。
- **注意（ETag 競合）**: 両ロックは同じ Opportunities 行の ETag を共有する。一方のロック更新・L5 コミットで他方の ETag が変わり 412 になる。これは遷移フロー §7.1.1 の「通常の更新競合」と同じで、**412 受領時は再取得してバックオフ再試行（最大3回）**。ロック奪取/書込の失敗を「相手が保持中」と解釈しない。同一商談への2フローの同時書込が頻発する場合は再試行回数の見直しが必要（要実機検証）。
- `OPP2PAY` は `WorkCreationLock`/`LockToken`/`WorkId` を**書かない**。`OPP2WORK` は `PaymentsCreationLock`/`PaymentsLockToken` を書かない。

### 7.2 成約時イベントの正しい順序

| # | イベント | 主体 | 備考 |
|---|---|---|---|
| 1 | Phase=`7.契約` ＋ Outcome=`成約` に更新 | 人 | トリガー元 |
| 2 | `WorkCreationLock` 取得（L1/L2） | OPP2WORK | 並行して OPP2PAY が起動しても `WorkId` null で無言スキップ |
| 3 | WorkHistory 作成（L3） | OPP2WORK | ContractSignedOn 設定 |
| 4 | `WorkId` 書き戻し＋ロック解放（L5、1回の更新） | OPP2WORK | ここがコミット点。ActivityLogs 成功記録 |
| 5 | L5 更新が再トリガー → OPP2PAY 条件成立 | OPP2PAY | ここで初めて Payments 生成可 |
| 6 | `PaymentsCreationLock` 取得（L1/L2） | OPP2PAY | |
| 7 | Payments 作成（L3）→検証（L4）→ロック解放（L5） | OPP2PAY | 同一 RunId |
| 8 | ActivityLogs 記録（成功/スキップ/失敗） | OPP2PAY | OPP2WORK の記録とは別行 |

順序 3→4→7 が逆転しない（Payments が WorkHistory より先に存在しない）ことが不変条件。

### 7.3 `WorkId` 書き戻し失敗時
遷移フローが `WRITEBACK_FAILED`（工事は残るが `WorkId` 空）の場合、OPP2PAY は動かない。遷移フローの C4 復旧（OpportunityCode 検索による書き戻し）後の `WorkId` 設定トリガーで自動再開する（条件5-b）。

### 7.4 既存ドキュメントの更新（本PRで最小修正）
- `docs/payments/payment_management_design.md` §1.2: 「遷移フローは Payments を自動作成しない」→「遷移フロー本体は作成しない。成約後の分割入金行は別フロー [opportunity_to_payments_generation.md] が生成する（設計。初期は請求前・人手で請求書発行）」へ注記追加。§3.3 の重複防止規則は本フローが遵守。
- `docs/flows/opportunity_to_work_transition.md`: 変更しない（相互リンクのみ追加せず、整合は本書 §7 で完結。別PRで遷移文書に参照を足してもよい）。

## 8. 実装系統
- Power Automate（本番推奨）: トリガー=SharePoint「アイテムが作成または変更されたとき」（Opportunities）、**同時実行制御=有効・並列度1**（フロー内）。SharePoint のみ接続、外部送信なし、サービスアカウント実行。
- 手動救済: §1.3。同一フローを呼ぶのみ。
- 全停止スイッチ: 環境変数 `PaymentsGenerationEnabled`（Payments 設計書 §6.3 の方針）。

## 9. セキュリティ・運用
- 変更対象は Payments の新規行と Opportunities の `PaymentsCreationLock`/`PaymentsLockToken` のみ。**行の物理削除は行わない**（取消のみ）。
- ログ・Memo に氏名・連絡先・口座・金額を載せない。
- 実装・適用は PO 承認後（Issue #11 方針）。サンドボックスで検証してから本番。

## 10. 未決事項（PO確認）
1. 分割比率（特にリフォーム）と DueDate 起算日数の承認。設定リストを採るか固定仕様か。
2. 小口の扱い（§3.3）。
3. 引渡予定日の専用列追加の要否（現状は `CompletedOn` 代用＋180日）。
4. 税込/税抜（`EstimatedAmount` の意味）。成約後に工事確定額（`WorkHistory.Amount`）が変わった場合の再生成可否。
5. 取消後の再生成を手動のみとする運用（§5-5）の承認。
6. 別 schema PR の内容: `PaymentsCreationLock`/`PaymentsLockToken`、ErrorCode choices、PO確認ビュー、`PaymentSplitConfig`（採用時）。
