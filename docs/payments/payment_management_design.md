# Payments（入金管理）リスト 設計書

- **状態**: 設計＋schema 追加（HIGH・独立レビュー必須）。SharePoint 実機への適用・実データ移行・Power Automate フロー実体は**含まない**。
- **追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)（SF 廃止の移行計画）／[Issue #60](https://github.com/tanihidegit/nojima-crm-mock/issues/60)
- **正本**: `provisioning/schema/lists.json` の `Payments`（表示名 `入金管理`）。サンプル: `provisioning/sample/payments.csv`（全件架空）。
- **関連**: [PAYMENT_LIST_DESIGN（初期案）](../roadmap/PAYMENT_LIST_DESIGN.md) / [PAYMENT_MIGRATION_PLAN](../roadmap/PAYMENT_MIGRATION_PLAN.md) / [PAYMENT_UI_MOCK](../roadmap/PAYMENT_UI_MOCK.md) / [商談→工事 遷移](../flows/opportunity_to_work_transition.md)

> [!NOTE]
> 初期案（`docs/roadmap/PAYMENT_LIST_DESIGN.md`）との差分: 列名・選択肢は本書（と `lists.json`）を正とする。`Status`→`PaymentStatus`、`PaidDate`→`ReceivedDate`、`ScheduledDate`→`DueDate`、`Notes`→`Memo`。選択肢は `請求前/請求中/入金済/一部入金/未入金/取消`。**「延滞」は保存せず `DueDate` と状態から導出**する（§4.3）。初期案にあった `ContractId`・`InvoiceNumber`・`RecordedBy` は本 PR では追加しない（Contracts 未実装／別途判断）。

## 1. 目的と業務フロー

### 1.1 目的

1 工事に対する**請求と入金の事実**（契約金／中間金／最終金／追加工事費／小口）を 1 回ごとに 1 行で持ち、次を実現する。

1. 工事ごとの入金進捗（請求済・入金済・未回収）が `WorkHistory` から辿れる。
2. 期日超過・入金漏れを Power Automate とビューで早期に拾える。
3. 月次の「入金予定／入金実績／未回収残」を売上（`WorkHistory.Amount`／`SalesRecordedOn`）と並べて見られる。

会計の正本ではない（PO決定 #6: 旧 Lists＋Excel v2 が売上正本）。本リストは工事単位の入金進捗の**参照用**で、売上計上額を置き換えない。

### 1.2 業務フロー

```
商談(Opportunities)  成約 → 工事(WorkHistory) 自動作成 [遷移フロー]
        │
        ▼
 契約時  契約金 行を作成 ........ 請求前 ─(請求書発行)→ 請求中 ─(入金確認)→ 入金済
 施工中  中間金 行を作成(任意回)  ...同上
 引渡時  最終金 行を作成 ........ ...同上
 追加時  追加工事費 行を作成 ..... ...同上
 小口    小口 行を 1 件作成 ...... （請求と同日入金が多い）
```

- 行を作成するのは経理・営業担当（人手入力）。商談→工事の遷移フローは Payments を**自動作成しない**（分割率が個別契約で異なるため）。
  - 追記（PO決定 2026-12-05）: 成約後の Payments 予定行（契約金/中間金/最終金・金額/期日は空・`請求前`）は、遷移フローとは**別フロー** [商談成約→Payments 予定行 自動作成フロー設計](../flows/opportunity_to_payments_generation.md) が自動作成し、金額・期日は担当者が補完する（設計のみ。schema 補足で `Amount` 任意化・Opportunity/OpportunityCode/Source を追加。自動フローの残りの schema 前提が整うまで有効化しない）。遷移フロー本体は Payments を作成しない。
- 1 行 = 1 回の請求。分割は行を増やして表す（1 行に複数回分を詰めない）。
- 取消は行削除ではなく `PaymentStatus=取消`（履歴を残す）。

## 2. 列定義（`lists.json` と同一）

| 内部名 | 表示名 | 型 | 必須 | 索引 | 備考 |
|---|---|---|:---:|:---:|---|
| `PaymentId` | 入金ID | Text | ○ | ○(一意) | `PAY-0001` 形式（`^PAY-[0-9]{4,}$`） |
| `WorkId` | 関連工事 | Lookup→`WorkHistory.WorkId` | ○ | ○ | 画面ナビ用 Lookup |
| `CustomerId` | 取引先名 | Lookup→`CustomersV1.CustomerId` | ○ | ○ | 同上 |
| `WorkCode` | 工事ID(文字列) | Text | — | ○ | `WorkId` の冗長保持。結合（Power Query／ロード）の正本キー |
| `CustomerCode` | 顧客ID(文字列) | Text | — | ○ | 同上 |
| `PaymentType` | 入金種別 | Choice | ○ | ○ | 契約金／中間金／最終金／追加工事費／小口／その他 |
| `PaymentStatus` | 入金状態 | Choice(既定 請求前) | ○ | ○ | 請求前／請求中／入金済／一部入金／未入金／取消 |
| `InvoiceDate` | 請求日 | DateTime | — | — | |
| `DueDate` | 支払期日 | DateTime | — | ○ | 延滞判定・期日順ビューの軸 |
| `ReceivedDate` | 入金日 | DateTime | — | — | 一部入金のときは**直近の入金日** |
| `Opportunity` | 商談 | Lookup→`Opportunities.OpportunityId` | — | ○ | 自動生成の冪等キー。旧行・手動行では空を許容 |
| `OpportunityCode` | 商談ID(文字列) | Text | — | ○ | Lookup のテキストミラー。旧行・手動行では空を許容 |
| `Amount` | 請求額 | Currency | — | — | 予定行では空を許容。円整数。税込／税抜は未決（§8） |
| `Source` | 登録元 | Choice | — | — | `Opportunity自動`／`手動`／`過去取込` |
| `ReceivedAmount` | 入金済額 | Currency | — | — | 累計入金額 |
| `PaymentMethod` | 支払方法 | Choice | — | — | 銀行振込／現金／手形／その他 |
| `BankAccount` | 入金口座 | Text | — | — | **口座の呼称のみ**（例「○○銀行 本店 普通」）。口座番号・名義は入れない（個人情報・機微情報、§7） |
| `Memo` | メモ | Note | — | — | 個人情報を書かない |
| `RunId` | 実行ID | Text | — | ○ | ロード／移行バッチの識別（ロールバック・再実行用） |

索引 11／20、Lookup 3／12（ビュー内 Lookup・Person 列は 12 以下）。Opportunity 関連列と Source は追加、`Amount` の必須制約は解除する。既存行の値は移行・バックフィルしない。

結合は Lookup ではなく `WorkCode`／`CustomerCode`（不変テキスト）を正本とする（AfterService・Opportunities と同方針）。Lookup と冗長コードが食い違う行は不整合として扱う（§3.2）。

## 3. 工事履歴（WorkHistory）との紐づけと重複入力防止

### 3.1 紐づけ

- `Payments.WorkId`（Lookup）＋`WorkCode`（Text）は必須で、**必ず 1 工事に紐づく**。工事に紐づかない入金は登録せず、保留リスト（PO 判断）に回す。
- `Payments.CustomerId/CustomerCode` は `WorkHistory.CustomerCode`（工事の顧客）と一致させる。顧客を直接変えて工事とずらさない。
- 工事側に入金の集計列は**持たない**（二重管理を避ける）。集計はビュー／Power Query で `WorkCode` 結合して算出する。

### 3.2 検証ルール（ロード・テスト・フローで共通）

| # | ルール | 違反時 |
|---|---|---|
| V1 | `PaymentId` は `^PAY-[0-9]{4,}$`、一意 | 拒否（`ID_INVALID`／`DUPLICATE_ID`） |
| V2 | `WorkId` は存在する工事。`WorkCode == WorkId` | 拒否（`ORPHAN_REFERENCE`／`CODE_MIRROR_MISMATCH`） |
| V3 | `CustomerCode == CustomerId`、かつ工事の顧客と一致 | 拒否（`CODE_MIRROR_MISMATCH`／`WORK_CUSTOMER_MISMATCH`） |
| V4 | `ReceivedAmount ≤ Amount` | 超過分は Memo に記録し、要確認リストへ |
| V5 | 状態別の必須項目（§4.2） | 拒否または要確認 |

実装: ローダー `tools/loader`（ドライランのみ・書込み非対応）が V1〜V3 と Choice／必須を検証する。V4・V5 はサンプルの受入テスト（`tools/seed/test_seed.py`）で固定。

### 3.3 重複入力防止

1. **種別ごとの件数上限**: 1 工事につき**取消以外**の `契約金`・`最終金`・`小口` は各 1 件まで。`中間金`・`追加工事費`・`その他` は複数可。
2. **同額・同期日の二重登録**: 同一 `WorkId`＋`PaymentType`＋`InvoiceDate`＋`Amount` の行が既にある場合は登録前に警告（Power Automate の作成時チェック、§6）。
3. **分割合計の照合**（§5）: 非取消行の `Amount` 合計が工事の確定額を超えたら要確認。
4. 修正は行の上書きではなく、誤り行を `取消` にして正しい行を追加する（履歴を保つ）。

## 4. PaymentStatus の遷移ルール

### 4.1 遷移図

```
          請求書発行            全額入金
 請求前 ─────────────▶ 請求中 ─────────────▶ 入金済 (終端)
   │                  │  │ ▲                    ▲
   │                  │  │ │一部入金            │残額入金
   │                  │  ▼ │                    │
   │                  │ 一部入金 ───────────────┘
   │                  │     ▲
   │        期日超過   ▼     │一部入金
   │  (入金ゼロ) 未入金 ─────┘ ── 全額入金 ──▶ 入金済
   │
   └──▶ 取消 (終端)  ◀── 請求中／未入金／一部入金 からも可
```

| 遷移 | 条件（トリガー） | 更新する列 |
|---|---|---|
| 請求前 → 請求中 | 請求書を発行した | `InvoiceDate`・`DueDate` を入力 |
| 請求中 → 入金済 | 全額入金を確認 | `ReceivedAmount=Amount`、`ReceivedDate`、`PaymentMethod` |
| 請求中 → 一部入金 | 一部のみ入金 | `0<ReceivedAmount<Amount`、`ReceivedDate`（直近） |
| 請求中 → 未入金 | `DueDate` を過ぎて入金ゼロ | 状態のみ（Power Automate が日次で更新、§6） |
| 未入金 → 一部入金／入金済 | 入金を確認 | 上記と同じ |
| 一部入金 → 入金済 | 残額が入金され `ReceivedAmount=Amount` | `ReceivedAmount`、`ReceivedDate` |
| 請求前／請求中／未入金／一部入金 → 取消 | 請求の取りやめ・誤登録 | `Memo` に理由（必須）。`ReceivedAmount>0` の一部入金を取消す場合は返金処理を別途確認 |

- **禁止**: 入金済 → 他状態（終端。訂正は取消行＋新規行）、取消 → 他状態（終端）、請求前 → 入金済（必ず請求中を経る。同日処理は可）。
- `一部入金` は期日を過ぎても `一部入金` のまま（残額の督促は §6 のフローが `DueDate` で判定する）。

### 4.2 状態ごとの不変条件

| 状態 | `InvoiceDate` | `DueDate` | `ReceivedAmount` | `ReceivedDate` |
|---|---|---|---|---|
| 請求前 | 空 | 予定として任意 | 空／0 | 空 |
| 請求中 | 必須 | 必須 | 0 | 空 |
| 未入金 | 必須 | 必須（過去日） | 0 | 空 |
| 一部入金 | 必須 | 必須 | `0 < 額 < Amount` | 必須 |
| 入金済 | 必須 | 任意 | `= Amount` | 必須 |
| 取消 | 任意 | 任意 | 空／0（※返金前の入金がある場合は別途確認） | 空 |

### 4.3 「延滞」は保存しない

延滞は `PaymentStatus ∈ {請求中, 未入金, 一部入金}` かつ `DueDate < 今日` で**導出**する。状態として保存するのは「入金ゼロで期日超過」の `未入金` のみ。理由: 延滞を状態にすると、日付の経過だけで状態が変わり二重の真実になるため。

## 5. 商談（Opportunities）EstimatedAmount と Payments.Amount の照合ルール

金額の意味は 3 つで、**混ぜない**。

| 金額 | 所在 | 意味 | 確定度 |
|---|---|---|---|
| `Opportunities.EstimatedAmount` | 商談 | 見込金額 | 見込（成約前は変動） |
| `WorkHistory.Amount` | 工事 | 工事の確定額（売上計上額） | 確定（引渡後に入る運用） |
| `Payments.Amount` | 入金 | 各回の請求額 | 請求の事実 |

照合は商談 → 工事（`Opportunities.WorkId`／`WorkHistory.OpportunityCode`）→ 入金（`WorkCode`）の鎖で、**検知のみ**行い自動修正しない。

| ルール | 比較 | 差異のとき |
|---|---|---|
| R1 | `Σ Payments.Amount`（`取消`・`追加工事費` を除く）と **`WorkHistory.Amount` が入っていればそれ**、無ければ `Opportunities.EstimatedAmount` | 不一致は「要確認」リスト。許容幅（％または定額）は PO 決定（§8）。初期は完全一致を原則とし、追加工事費・値引は種別で切り分ける |
| R2 | `Σ Payments.Amount`（取消除く、追加工事費含む）が `WorkHistory.Amount` を超える | 超過分が追加工事費として説明できるか確認 |
| R3 | `WorkHistory.Amount` ありで非取消の Payments が 0 件 | 入金行の作成漏れ |
| R4 | `Σ ReceivedAmount > Σ Amount` | 過入金。返金・誤入力を確認 |
| R5 | 工事完了（`CompletedOn`）後に `最終金` が `請求前` のまま一定日数超 | 請求漏れ（日数は運用で決定） |

サンプルでの確認: `OPP-0018`＝`W00001`（見込 28,060,000＝`契約金 8,418,000＋中間金 11,224,000＋最終金 8,418,000`）と `OPP-0008`＝`W00008` は R1 が一致。`OPP-0007`／`W00006` は商談の見込 36,000,000 に対し工事確定額が 162,000 で、**既存サンプルの時点で R1 に該当**（要確認の実例。サンプルは架空で、データの正誤を本 PR で直さない）。

## 6. M365 範囲: Power Automate による請求・入金リマインダー（設計概要）

**設計のみ**。フロー実体の作成・有効化は別 PR（PO 承認後、サンドボックスで検証）。通信先は M365 テナント内（SharePoint／Teams／Outlook）に限る。

### 6.1 通知先の決め方

`Payments` に担当者列は追加しない。宛先は `WorkId` → `WorkHistory.AssignedToPerson`（M365 User）を引く。経理宛は固定の共有メールボックス／Teams チャネル（運用で指定）。

### 6.2 フロー一覧

| ID | トリガー | 条件 | 処理 |
|---|---|---|---|
| P1 請求準備 | 日次 | `請求前` かつ `DueDate − 14日 ≤ 今日` | 担当者へ「請求書の発行準備」リマインダー |
| P2 入金確認 | 日次 | `請求中` かつ `DueDate − 3日 ≤ 今日 ≤ DueDate` | 経理へ「入金確認」リマインダー |
| P3 未入金化 | 日次 | `請求中` かつ `DueDate < 今日` かつ `ReceivedAmount` 空／0 | `PaymentStatus=未入金` に更新し、担当者と経理へ督促リマインダー |
| P4 残額督促 | 週次 | `一部入金` かつ `DueDate < 今日` | 担当者へ残額（`Amount − ReceivedAmount`）を通知 |
| P5 作成時チェック | アイテム作成／更新 | §3.2 V1〜V5・§3.3 の重複条件 | 違反は `Memo` ではなく通知で差戻し。自動で値を書き換えない |

### 6.3 設計原則

- **冪等**: P3 は条件を満たす行のみ更新し、再実行しても結果が変わらない。通知は「行ID＋日付」で 1 日 1 回に制限する。
- **通知本文は最小限**: `PaymentId`・`WorkCode`・種別・金額・期日のみ。顧客名・口座情報は載せない（[商談→工事 Power Automate 設計](../flows/opportunity_to_work_power_automate_design.md) と同方針）。
- **失敗は握りつぶさない**: 例外は管理者へ通知し、行の削除・上書きで復旧しない。
- **更新の衝突**: 更新時は ETag（If-Match）を使い、412 は再取得して再評価する。
- **無効化手段**: 全フローを 1 つの環境変数／スイッチで止められるようにする。

## 7. 取り扱い上の注意（個人情報・機微情報）

- `BankAccount` は「どの口座に入ったか」を識別する**呼称**のみ。口座番号・名義・暗証に類する情報は入力禁止（サンプルも架空の呼称）。ローダーは電話番号・郵便番号・メール様の文字列を拒否する。
- `Memo` に個人情報・交渉内容の詳細を書かない。
- 移行時は SF 側の備考から口座情報を除去する（[移行計画](../roadmap/PAYMENT_MIGRATION_PLAN.md) §1）。

## 8. 月次集計・ダッシュボード連携の方向性

- **データ源**: `Payments` を Power Query で `WorkCode`／`CustomerCode`（テキスト）結合して読み込む。Lookup 列は使わない。
- **指標（案）**:
  - 入金予定額: `DueDate` の月ごとに `Amount` 合計（`取消`除く）
  - 入金実績: `ReceivedDate` の月ごとに `ReceivedAmount` 合計
  - 未回収残: `請求中`／`未入金`／`一部入金` の `Amount − ReceivedAmount` 合計、期日超過分を別掲
  - 売上と入金の併記: `WorkHistory.SalesRecordedOn`（売上計上月）と `ReceivedDate`（入金月）は**別概念**として 2 系列で並べる（[移行計画 §3](../roadmap/PAYMENT_MIGRATION_PLAN.md)）
- **ビュー（schema 定義済み）**: `入金一覧`（既定: `DueDate` 昇順）／`入金状態別ボード`（`PaymentStatus` でグループ）／`期日順`（`DueDate` 昇順・未回収＝`請求中`＋`未入金`＋`一部入金`）。`入金済`・`取消`・`請求前` は `期日順` に出ない。
  - 注: 依頼文の「未入金のみ」は、運用上の「未回収」に当たる 3 状態へ広げて実装した。`未入金` 単独（入金ゼロで期日超過）に絞る場合は `期日順` の条件を 1 つに減らすだけで済む（要レビュー判断）。
- **本 PR の範囲外**: ダッシュボードの実装・既存 Excel／HTML への反映。方向性の合意後に別 PR。

## 9. 未決事項（PO 確認）

1. 金額の税込／税抜、消費税・値引・手数料の扱い。
2. R1 の許容幅（完全一致か、％／定額か）。R5 の日数。
3. `未入金` を Power Automate で自動付与するか、手動運用か（既定案は自動）。
4. 過入金・返金の扱い（本書は検知のみ。返金行の表現は別途）。
5. Salesforce 入金管理の実項目名・選択肢値の突合（SF 項目が確定するまで `tools/migration/sf_to_crm.py` に入金の列写像は**追加しない**。現行の移行ツールは顧客・物件・工事のみ）。
6. 工事に紐づかない入金（SF 1,056 件のうち）の扱い。

## 10. 受入条件（schema 補足）

- `Payments.Amount` のみ必須から任意へ変更し、任意の Lookup `Opportunity`・Text `OpportunityCode`・Choice `Source` を追加する。他の List・既存 Payments 列/選択肢・サンプル行は変更しない。
- サンプルは全件架空で、`work_history.csv` と `WorkCode`／`CustomerCode` が双方向に整合する。
- Contract（`docs/contract/crm_contract.json`）、sanity の contract hash、ローダー、views 生成物を再生成し、オフラインテストが通る。
- HIGH 領域のため Codex 等による独立レビューの指摘解消後にマージ。実機適用は PO 承認後に別途。
