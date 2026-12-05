# CRM ライフサイクル統合テスト 実行手順書（runbook）

- **状態**: **docs-only・LOW・手順のみ**。本書は実機で実行するための手順を定めるだけで、本 PR では何も実行しない。実行は **Antigravity 復帰後（12/9 以降）**、承認された **sandbox（検証）サイトのみ**。Refs #60 #117
- **シナリオ**: [crm_lifecycle_test_scenarios.md](crm_lifecycle_test_scenarios.md)（S1〜S8、以下「シナリオ」）。判定は [crm_lifecycle_acceptance_criteria.md](crm_lifecycle_acceptance_criteria.md)。
- **安全境界（不変）**: 実顧客データの投入・権限変更・初回 live・外部公開・列/リストの実機適用は PO の個別承認が要る（[FINAL_DECISION_1127](../go-nogo/FINAL_DECISION_1127.md)）。**本書は承認を与えない**。承認が無い範囲は read-only 項目のみ実施し、書込み項目は「未実施」と記録する。

## 1. 役割と実行形態

| 形態 | 担当 | 範囲 | 備考 |
|---|---|---|---|
| A. Antigravity 自動実行（想定） | Antigravity（12/9 復帰後） | SharePoint の read-only 確認（件数・列値・ビュー・権限の見え方）、スクリーンショット取得 | 実機操作は Antigravity、記録は証跡（日付・実施者・前後状態）を残す（migration_plan §5）。**未実施の自動化手順は本書で保証しない**（スクリプトは本 PR に含まない） |
| B. 手動実行 | PO または指名の実施者 | 書込み項目（登録・更新）と、画面での目視確認 | 書込みは G6（初回 live 承認 #11）後に限る |
| C. offline 確認 | 開発側 | `python -m pytest`、`tools/schema_diff`（read-only）、`tools/opp_to_work` のハーネス | 実機の挙動は証明しない（S/U の U は残る） |

> 書込みを伴う手順を Antigravity に自動化させる場合は、書込み対象リスト・テスト帯 ID（`C9xxx` 等）・件数上限を PO が事前に承認する。本書のテスト帯以外には書き込まない。

## 2. 実施前チェックリスト（ゲート）

すべて「確認済み」にしてから開始する。1 つでも未確認の項目に依存するシナリオは**開始せず**、理由を記録する。

| ☐ | 確認 | 確認方法（read-only） | 依存シナリオ | NG のとき |
|---|---|---|---|---|
| ☐ | 承認: 実機での書込み検証について PO 承認（#11・G6）が記録されている | Issue #60 の記録を確認。承認日・範囲を転記 | S1〜S5 の書込み | 書込み項目を実施しない |
| ☐ | 環境が **sandbox** である（本番・旧デモでない） | サイト URL の確認（実 URL・資格情報はドキュメントに書かない） | 全て | 中止 |
| ☐ | P-LIST: 9 リストの存在と列一致 | `tools/schema_diff` の read-only 比較、またはリスト設定の目視 | 全て | 差分の列名を記録し、該当シナリオを実施不可 |
| ☐ | `Payments` が存在（作成は別 PR/別承認） | リスト一覧で確認 | S1-06〜、S3〜S6、S8 | 該当を実施不可。リスト作成はしない |
| ☐ | P-FLOW: 商談→工事フローの配備有無 | Power Automate のフロー一覧（read-only） | S1-05 | 未配備と記録し **Partial PASS 経路**（手動/ハーネス作成＋ Lookup/Code 手動設定）へ。配備済みなら Full PASS 経路 |
| ☐ | P-AS-COL: `AfterService.RelatedWork` / `RelatedWorkCode` / `AssignedToPerson` の有無 | リスト列一覧 | S1-10、S4 | 無ければ S1-09 の `RelatedWorkCode` 検証と S1-10 は **スキップ（Not Applicable）**、S4 は実施不可（#220 H4）。列が追加されたら再評価 |
| ☐ | P-ROLE / P-PAY-PERM: 4 ロールのテストアカウントと権限付与 | [runbook v3 §3.1](../dashboard/role_dashboards_runbook_v3.md) の付与状況と `docs/ops/PERMISSION_CHANGE_LOG.md` | S6 | 付与されていなければ S6 を実施不可。**付与操作は本テストでは行わない** |
| ☐ | P-EXCEL: Excel v3 の M コード修正の別 PR が main にマージ済み | GitHub で PR の状態とマージ SHA を確認・記録 | S8 | **S8 を開始しない** |
| ☐ | P-DASH: ダッシュボード 3 ページ＋管理者ページの公開状態と PR #228 の Payments KPI 反映状況、ActivityLogs の適用状況 | ページ・リスト一覧 | S1-N1、S2-04、S5-08、S6 | 該当の確認を実施不可 |
| ☐ | P-OWNER: `*Person`（User 型）入力 | テスト行に自分/テストアカウントを設定 | S6 | 「自分担当」が空に見える旨を記録 |
| ☐ | テスト帯 ID が既存データと衝突しない | 対象リストで `C9xxx`/`P9xxx`/`OPP-9xxx`/`PAY-9xxx`/`AS-9xxx` を検索 | 全て | PO が帯を決め直す |
| ☐ | テスト前の件数・状態スナップショット（9 リスト） | 全アイテムの件数、更新日時の最大値を記録 | 全て | 記録なしでは開始しない |

## 3. 共通の実行ルール

1. **1 シナリオずつ**、シナリオ表の順で実行する。各ステップの結果（PASS / FAIL / 実施不可 / N/A）と、実際に使った ID（採番値）、日時、実施者を結果表（§7）に記録する。
2. **書込みは 1 件ずつ**。複数行の一括更新・フィルタ付き一括操作をしない。更新の前に対象行の ID を再確認する。
3. **削除しない**。誤作成の行は `PaymentStatus=取消`（Payments）、`Outcome=失注`/`契約解除`、廃棄・取消の既存手順で終える。ごみ箱復元は `WorkId` 再利用の衝突があり得る（#200 §5.2・#220 U3）ため、ごみ箱操作も行わない。
4. **権限・スキーマ・ビュー・フロー設定を変更しない**。Web パーツやビューは確認のみ（ボードのドラッグ編集もしない）。
5. **PII を記録しない**。ID・コード・選択肢値・金額（架空）のみ。スクリーンショットにも実名・口座情報が写らないこと。
6. 想定外の挙動（重複行、片側のみの参照、意図しない自動更新）は、**修復せず停止**して証跡を残し、PO に報告する（#220 の fail-closed 原則）。自動で直さない。
7. 「実施不可」を PASS にしない。前提未充足・列未適用・フロー未配備・権限未付与は**事実として記録**し、解消後に再実施する。

## 4. シナリオ別の実行手順

SharePoint UI の操作語は標準画面を想定している。画面表記は**実機未確認**で、実機で異なる場合は差異を結果欄に記録する。

### 4.1 S1（書込み・約 90 分）

1. **S1-01〜03（登録）**: 各リストで「新規」→ 値を入力して保存。保存後に項目の詳細（DispForm）を開き、`CustomerId`/`PropertyId`/`OpportunityId` が一意で、`*Code` と Lookup が同じ行を指すことを確認する。
2. **S1-04（Phase 遷移）**: 商談を開き `Phase` を 1 段ずつ変更して保存。**各保存後に `WorkHistory` を `OpportunityCode` で検索し 0 件であること**を確認してから次へ進む。`7.契約` と `Outcome=成約` の同時更新で工事が作られる。
3. **S1-05（工事）**: **S1-05 は Full PASS か Partial PASS かを必ず結果に明記する**（scenarios §2.1）。
   - **Full PASS 経路（フロー配備済み）**: 保存後に `WorkHistory` を `OpportunityCode=OPP-9001` で検索（数分待つ。待機時間を記録）。1 件であること、商談の `WorkId` に書き戻されていること、`WorkCreationLock` が空であることを確認。続いて商談を**再保存**して件数が 1 のままであることを確認。
   - **Partial PASS 経路（フロー未配備）**: 「フロー未配備」と記録し、仕様どおりの値を持つ 1 件を手動/ハーネスで登録する。**手動登録行は `OpportunityCode` が空になり得るため、`Opportunity`（Lookup）と `OpportunityCode`（Text）を `OPP-9001` に手動設定**し、Lookup と `*Code` の一致・1 件のみ・商談の `WorkId` 書戻し（手動）を確認する。`OpportunityCode` が空のままなら FAIL とし、S1-06 以降へ進まない。これを**自動作成の PASS（Full PASS）と記録しない**。
4. **S1-06（入金行）**: `Payments` に 3 行を新規作成。作成後に `WorkCode==WorkId`、`CustomerCode==CustomerId`、種別件数、`Amount` 合計を目視確認。**成約のタイミングで Payments が自動作成されていない**ことを S1-05 の直後に先に確認しておく（作成前の件数 0 を記録）。
5. **S1-07〜08（進捗）**: `WorkStatus` を 8 段階順に更新（1 段ごとに保存）。入金は `請求前→請求中`（日付を入力）→`入金済`。各保存後に設計 §4.2 の不変条件を確認。
6. **S1-09〜10（アフター）**: `AfterService.RelatedWork`/`RelatedWorkCode` 列の有無（P-AS-COL）で分かれる（acceptance と同一）。
   - **列あり（Full PASS）**: S1-09 は `RelatedWorkCode` 必須で検証、S1-10 も `RelatedWork`＋`RelatedWorkCode` を検証して通常 PASS。有償小口は S4 と同じ手順。
   - **列なし（Partial PASS）**: S1-10 は **スキップ（Not Applicable）**、S1-09 は `RelatedWorkCode` の検証のみスキップ。**停止はしない**（S1-11 へ進む）。列が追加されたら S1-09/10 を再評価する。
7. **S1-11（鎖の突合）**: 管理者で `C9001` から全リストを検索し、孤児が無いことを確認。判定範囲は列の有無で分岐（scenarios・acceptance と同一）。
   - **列あり（S1-09/S1-10 実施済）**: `AfterService.RelatedWork` を含む全 Lookup/Code 一致で PASS。
   - **列なし（S1-09/S1-10 が N/A）**: `AfterService.RelatedWork` の突合は N/A とし、顧客→物件→商談→工事→Payments の鎖のみ突合して Partial PASS。
8. **S1-N1（負の対照）**: 別商談で `PropertyCode` を空にして成約にする（工事は作られないはず）。フロー配備済みで ActivityLogs が適用済みなら `PropertyIssue`/`PROPERTY_REQUIRED` を確認。**停止した商談は後で `Outcome` を `失注` にして終える**（`PropertyCode` を埋めて再成約する復旧手順の確認は別途 PO 指示）。

### 4.2 S2（書込み・約 30 分）

`OPP-9002` を `5.プラン申込/概算見積り` まで進め、`Outcome=失注`・`LostReason` を設定。直後と、`Phase`/`LostReason` の再編集後に、`WorkHistory`・`Payments`・`AfterService` を顧客コードで検索して**新規行が無い**ことを確認。ActivityLogs（適用済みの場合のみ）に PII のない経緯を 1 件記録。

### 4.3 S3（書込み・約 45 分）

1. 成約済み `OPP-9003`（工事あり・Payments 2 パターン）を用意（S1 と同様に作成）。
2. `Outcome` を `契約解除` に更新し、**工事が削除・変更されていない**ことを確認（更新日時が変わっていないこと）。
3. 工事の `ContractStatus` を人手で `解約` に更新し、`Source`/`RunId` に廃棄マークが付いていないことを確認。
4. 未入金パターンは各 Payments を `取消`（`Memo` に理由）へ。入金済パターンは**取消せず停止**を記録。
5. アフター派生工事がある場合のみ、#220 §3.1.1 の判定手順 0〜4 を**読み取りで**実施（列を更新しない）。

### 4.4 S4（書込み・約 60 分）

P-AS-COL が満たされる場合のみ。S4-02 は実施した順序と中間状態を `ActivityLogs` に記録し（`ActivityType=その他`〔必須 Choice の既存値〕、`Summary`〔自由記述〕に `SCENARIO_S4_RECORD_OK: <要約>`、PII なし。`SCENARIO_RECORD` 等は choices に無く、choice 追加は別 HIGH schema PR）、PO 確認キュー（scenarios §0.1）へ追加する。記録とキュー追加が揃えば PASS、欠ければ FAIL。**G5 の決定前は順序の是非を判定せず保留（Pending）**とし、PASS/FAIL 判定は PO 回答後に付ける。S4-05 の不整合行は**テスト帯のみ**で作り、自動修復しない。S4-06 は読み取りのみ。S4-07 は H3 実装後。

### 4.5 S5（書込み・約 60 分）

`W-S5` に Payments 3 行を作成し、`DueDate` を過去/今日/未来で用意。遷移は 1 行ずつ。**状態遷移の制御（禁止遷移の拒否）があるかは「確認」のみ**で、拒否されなくても FAIL にしない。フロー P1〜P5 は未配備のため実施不可と記録。

### 4.6 S6（read-only・約 45 分）

ロールごとに**別のブラウザープロファイル（またはプライベートウィンドウ）**でサインインし、シナリオ表の対象を開く。確認のみで、**保存・編集・権限変更を行わない**。アクセス拒否が出た場合は、拒否されたリスト/ページ名と画面のスクリーンショットを記録（修正のための付与は本テストで行わない。付与は [runbook v3 §3.1](../dashboard/role_dashboards_runbook_v3.md) の別手順）。管理者のスクリーンショットは権限状態のみ（付与操作は記録しない）。

### 4.7 S7（read-only 中心・約 30 分）

`C9001` のカルテで、物件・商談・工事の導線と ID リンクを確認。段 B（`CustomerCode` 列フィルター）で絞り込み、0 件顧客で空状態を確認。段 A は試行結果のみ記録。Payments/アフターのカルテ内表示は設計外なので「無い」ことを確認。

### 4.8 S8（read-only・約 60 分）

P-EXCEL を再確認。デスクトップ版 Excel（M365 Apps）で `dist/dashboard/` の v3 ファイル（別名の入金対応版がある場合はそれ）を開き、接続先 URL を PO が sandbox のものに書き換え済みであることを確認（URL・資格情報は**記録に書かない**）。「すべて更新」→件数・金額・ピボットを SharePoint の値と突合。S5 で状態を更新した後にもう一度更新して連動を確認。Excel 側でセルを編集して SharePoint に書き戻さない（Power Query は読取り専用）。

## 5. 手動実行時の確認項目チェックリスト（共通・各シナリオで併用）

| ☐ | 項目 | 見る場所 |
|---|---|---|
| ☐ | ID の一意性（`CustomerId`/`PropertyId`/`OpportunityId`/`WorkId`/`PaymentId`/`AfterServiceId`） | 一覧のソート/検索で重複なし |
| ☐ | Lookup と `*Code`（Text）が一致（ミラー） | 詳細画面で両方を並べて確認 |
| ☐ | 子が親の顧客と一致（物件の顧客＝商談の顧客＝工事の顧客＝入金の顧客） | 検索 |
| ☐ | 想定外の自動作成・自動更新が無い（Payments の自動作成、工事の二重作成） | 作成前後の件数 |
| ☐ | 冪等性（再保存で件数が増えない） | 検索 |
| ☐ | `Choice` の値が `lists.json` の選択肢と同一（綴り違い無し） | 画面表示 |
| ☐ | 金額が円整数で、`ReceivedAmount≤Amount`、取消行が除外される | Payments ビュー |
| ☐ | PII が無い（`Summary`/`Memo`/`BankAccount`/`NextActionNote`） | 目視 |
| ☐ | 想定外の編集・権限変更をしていない | 変更履歴（バージョン履歴）・`PERMISSION_CHANGE_LOG.md` |
| ☐ | 結果表に ID・日時・実施者・証跡パスを記録 | §7 |

## 6. テスト後の整理（承認が要る）

- テスト帯の行は**削除しない**。PO が整理方針（残す / 取消・失注のまま保持 / 管理者のみが削除）を決める。
- 実施結果は Issue #60 に記録（「実施済み」と「実施不可」を分ける）。
- 見つけた差異（スキーマ列の未適用、フロー未配備、設計と実機の不一致）は**修正せず**、設計 docs の未確認事項に追記する別 PR とする。
- 実機で見つけた設計との差異は、`opportunity_to_work_power_automate_design.md` §10 や `lifecycle_idempotency_recovery_gap_matrix.md` §5（U1〜U6）の **U を解消する根拠**として転記する（例: 一意制約違反のエラー応答形式）。

## 7. 結果記録テンプレート（コピーして使う）

| シナリオ/ステップ | 結果（PASS / FAIL / 実施不可 / N/A / 未実施） | 実際の ID（採番値） | 実施日時・実施者 | 証跡（スクリーンショット等のパス） | 差異・メモ |
|---|---|---|---|---|---|
| S1-01 | | | | | |
| S1-02 | | | | | |
| …（シナリオ表の全ステップ） | | | | | |

> 結果は PR にコミットしない（実施後に別途、証跡ディレクトリと Issue #60 に記録）。実 URL・資格情報・実顧客情報を記録に含めない。

## 8. 実行順序の推奨

1. read-only の S6 → S7 → S8（権限・カルテ・Excel）は書込み承認前でも前提が満たされれば実施できる。ただし S7・S8 は S1〜S5 のテストデータがあると確認範囲が広がる。
2. 書込み承認後: S1 → S2 → S3 → S5 → S4 → S8 の再確認。S4 は列の適用が前提で、S4-02 の順序判定は PO の G5 回答後（それまで保留）。
3. 失敗時は後続を止める依存: S1-05 FAIL（Partial PASS 経路で `OpportunityCode` 空のままの場合を含む）なら S1-06 以降（工事が無い）と S3・S5・S8 を止める。

## 9. 本書が参照した設計

`lifecycle_idempotency_recovery_gap_matrix.md`（#220）、`opportunity_to_work_transition.md`・`opportunity_to_work_rollback.md`（#187 系）、`payment_management_design.md`（#221）、`role_dashboards_spec_v3.md`・`role_dashboards_runbook_v3.md`・`role_dashboards_migration_plan.md`（#222・#224）、`opportunity_webpart_design.md`（#223）、`docs/excel/`（#226）。いずれも読み取りのみ。
