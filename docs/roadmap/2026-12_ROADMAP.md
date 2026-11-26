# 2026年12月ロードマップ（案）

> [!CAUTION]
> **計画のみ（docs）。** `provisioning/`・`tools/`・`schema/` は変更しない。列・Listの実機適用、Salesforce 退避、実データ投入、本番展開はいずれも PO／管理者の個別承認が必要（初回 live は #11）。日付・工数は**案**で、11/30 の立ち上がり結果で見直す。

- **作成**: 2026-11-26（基準: `origin/main` = `0e08b42`）
- **追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)（11/30後の移行計画）、[#60](https://github.com/tanihidegit/nojima-crm-mock/issues/60)（11/30 MVP）、[#19](https://github.com/tanihidegit/nojima-crm-mock/issues/19)（カルテ実装方式比較）
- **関連**: [SCHEMA_ADDITIONS_PLAN](../migration/SCHEMA_ADDITIONS_PLAN.md)・[KARTE_V2_DESIGN](../karte/KARTE_V2_DESIGN.md)・[SUPPORT_RUNBOOK_1130](../ops/SUPPORT_RUNBOOK_1130.md)・[ROLLBACK_PROCEDURE_1130](../ops/ROLLBACK_PROCEDURE_1130.md)・[FEEDBACK_LOG](../ops/FEEDBACK_LOG.md)
- **スプリント分解**: [ISSUE_95_SPRINT_PLAN](ISSUE_95_SPRINT_PLAN.md)／**フィードバックの扱い**: [FEEDBACK_TO_BACKLOG](FEEDBACK_TO_BACKLOG.md)

## 0. 前提と制約

| 項目 | 内容 |
|---|---|
| 前提 | 11/27 GO 判定 → 11/30 限定利用開始（現有 3 Lists：顧客V1・物件・工事履歴）。Salesforce 廃止方針（PO決定 2026-11-23）は維持 |
| 外部コスト | **ゼロ**。M365 の既存ライセンス範囲（SharePoint・Lists・Excel・標準の Power Apps／SPFx 開発）に限る。Power BI Pro 等の追加ライセンスは本計画に含めない（#95 の「Power BI 導入検討」は別タスク） |
| 禁止事項 | 実データを使う作業、実機への schema 適用、本番展開、権限変更は本計画のタスクに含めない（必要になった時点で PO 承認を取る） |
| 変更区分 | schema 追加・移行は **HIGH（独立レビュー必須）**。docs・合成データ・ローカルモックは LOW |

## 1. 全体タイムライン

| 期間 | テーマ | 主な出力 |
|---|---|---|
| 12/1–12/7 | T1 運用安定化 | フィードバック収集、改善 Issue 化、不具合の一次切り分け |
| 12/8–12/15 | T2 #95 第2弾 | ActivityLogs／Opportunities の設計 → schema PR → 独立レビュー |
| 12/16–12/31 | T3 カスタム UI PoC | カルテ v2 プロトの実機化（SPFx か Power Apps かを PoC で判断） |
| 〜1/4 | （T2 の延長） | #95 スプリント 3–4：ダッシュボード v2、本番適用準備（[ISSUE_95_SPRINT_PLAN](ISSUE_95_SPRINT_PLAN.md)） |

```
12/1        12/8        12/15       12/22       12/29   1/4
|--T1-------|--T2 設計→schema PR→レビュー--|
                         |--------T3 PoC (〜12/31)-------|
            (#95 Sprint1)(Sprint2) (Sprint3)  (Sprint4)
```

> T2 と T3 は 12/15–12/31 で重なる。**同一担当が両方を抱えない**こと（人員が 1 人なら T3 を縮小して T2 を優先する。判断ポイント D3 参照）。

## 2. テーマ1：11/30 利用開始後の運用安定化（12/1–12/7）

**目的**: 限定利用の最初の 1 週間で、止まる・迷う・誤るポイントを潰し、改善要望を Issue 化できる状態にする。

| 日 | 作業 | 成果物・記録先 |
|---|---|---|
| 12/1（月） | 朝の確認（[DAILY_ROUTINE](../ops/DAILY_ROUTINE.md)）、初日の問い合わせ一次対応（[SUPPORT_RUNBOOK_1130](../ops/SUPPORT_RUNBOOK_1130.md)） | FEEDBACK_LOG に追記 |
| 12/2–12/4 | フィードバック収集を継続。致命（業務停止）は当日エスカレーション（[ESCALATION_MATRIX](../ops/ESCALATION_MATRIX.md)） | 同上 |
| 12/5（金） | 週次の仕分け（[FEEDBACK_TO_BACKLOG](FEEDBACK_TO_BACKLOG.md) の手順） | 改善 Issue 案のリスト |
| 12/7（月） | 仕分け結果を PO に提示し、T2・T3 の優先度に反映 | 優先度表の更新（本書 §5 の判断ポイントに追記） |

- **リスク**
  - 実顧客データがフィードバックに混入する → 書き方の規則（合成データ・C番号のみ）を初日に周知。混入時は行を削除し、画面の保存画像は別保管。
  - 標準Webパーツのカルテで「顧客選択→連動」が成立しない（#60 既知）ことへの不満が集中する → 回避策（[KARTE_MVP_WORKAROUND](../karte/KARTE_MVP_WORKAROUND.md)）の再周知。根本対応は T3。
  - ロールバック判断が遅れる → [ROLLBACK_PROCEDURE_1130](../ops/ROLLBACK_PROCEDURE_1130.md) の発動条件を初日に共有。
- **依存**: 11/27 GO 判定、11/30 の利用者アカウント・権限（PO／管理者の領分）。
- **判断ポイント**
  - D1（12/5）: 設定・docs で直せるもの／schema 変更（HIGH）に回すもの／見送りの仕分け。
  - D2（12/7）: 利用が定着しているか。定着していなければ T2 の着手を遅らせて T1 を延長する。

## 3. テーマ2：Issue #95 の第2弾実装（12/8–12/15）

**目的**: 第1弾（WorkHistory 8 列・CustomersV1 1 列、PR #89 系）に続き、**新 Lists `ActivityLogs`／`Opportunities`** を設計し、`provisioning/schema/lists.json` への追加 PR を出して独立レビュー（Codex）を通す。**実機適用は含まない。**

| 日 | 作業 | 区分 |
|---|---|---|
| 12/8–12/9 | ActivityLogs／Opportunities の列設計の確定（[SCHEMA_ADDITIONS_PLAN §1.1](../migration/SCHEMA_ADDITIONS_PLAN.md) を起点に、T1 のフィードバックを反映） | docs（LOW） |
| 12/10–12/11 | schema PR（`lists.json` 追加のみ、既存列は変更しない）＋ schema_diff テスト | **HIGH** |
| 12/12–12/15 | Codex による独立レビュー → 指摘対応（BLOCKER/MAJOR 0 が条件） | **HIGH** |

- **ActivityLogs の位置づけ**: FEEDBACK_LOG の例に出る「連絡メモ・次回予定の列が無い」（影響：高）と KARTE_V2_DESIGN の `LastContactNote` を満たすための新 List 案。SCHEMA_ADDITIONS_PLAN には未記載のため、**12/8 の設計で §1 に追補する**（列案は [ISSUE_95_SPRINT_PLAN](ISSUE_95_SPRINT_PLAN.md) Sprint 1）。
- **リスク**
  - Salesforce の実項目が未突合（PO 提供待ち）で、Phase 等の選択肢値が確定しない → 選択肢は「仮値＋要確認」で定義し、実値は後続 PR で追加（選択肢の追加は後方互換）。
  - 列名・型の手戻り → 既存 List と同じ命名規約（`〜Id`・`〜Code`・`RunId`）に揃える。
  - レビュー待ちで期間超過 → 設計 docs を先にレビューに出し、schema PR のレビュー負荷を減らす。
- **依存**: T1 の仕分け結果（D1）、PO による Salesforce 実項目の提供（#95 の前提）、既存 schema_diff テスト基盤（[docs/schema_diff](../schema_diff/README.md)）。
- **判断ポイント**
  - D3（12/8）: `Contracts` を新 List にするか WorkHistory 拡張にするか（PLAN §1.2 は PO 選択）。第2弾に含めるかも同時に決める。
  - D4（12/15）: レビュー通過後にマージ可否を判断するのは **PO**（本計画の作業者はマージ・承認しない）。

## 4. テーマ3：カスタム UI PoC（12/16–12/31）

**目的**: [KARTE_V2_DESIGN](../karte/KARTE_V2_DESIGN.md) のローカルプロト（`docs/karte/prototype`・モック）を、**テスト用サイト／合成データ**上で実機化し、実装方式（SPFx か Power Apps）を判断する材料を得る。#19 の段階別推奨（標準 → Power Apps → SPFx）と矛盾しない。

| 期間 | 作業 | 受入の目安 |
|---|---|---|
| 12/16–12/19 | 方式 2 案の最小 PoC：顧客一覧で選択 → 物件・工事が連動、選択解除でクリア | 標準Webパーツで成立しなかった 2 点（連動・解除）が動く |
| 12/22–12/26 | 評価：権限（列・アイテム）、ライセンス、運用負荷、1366×768 表示、保守担当の負担 | 比較表（#19 の方式比較書に追記する形） |
| 12/29–12/31 | 方式の推奨案をまとめ PO へ。年内は**縮小運用**（休暇期間のため範囲を絞る） | 推奨案 1 ページ＋次の一手 |

- **リスク**
  - ライセンス要否が未確認（「要確認」が KARTE_V2_DESIGN に残る）→ Power Apps の**プレミアム接続が必要になる設計は採らない**（外部コスト 0 の制約）。SPFx は開発環境（Node 等）と配布権限（アプリカタログ）が管理者領分。
  - SPFx のアプリカタログ登録・Power Apps の共有は**権限変更**に当たる → 実施は PO／管理者の個別承認。本計画では「手順書」までを作業範囲とする。
  - 年末年始で人員が薄い。
- **依存**: T2 の ActivityLogs／Opportunities schema（新列の表示は破線のまま PoC し、実列の連動は Sprint 3 で行う）、テスト用サイトの用意（管理者）。
- **判断ポイント**
  - D5（12/19）: 2 案の PoC を続けるか、1 案に絞るか。
  - D6（12/31）: 推奨方式の決定（PO）と、2026 年 1 月の実装 Issue の起票。

## 5. 判断ポイント一覧

| ID | 期日 | 判断 | 判断者 |
|---|---|---|---|
| D1 | 12/5 | フィードバックの仕分け（設定／schema／見送り） | PO（作業者が案を出す） |
| D2 | 12/7 | 利用定着の確認、T2 開始可否 | PO |
| D3 | 12/8 | Contracts の方式、第2弾の範囲 | PO |
| D4 | 12/15 | schema PR のマージ可否 | PO |
| D5 | 12/19 | PoC を 1 案に絞るか | PO＋管理者 |
| D6 | 12/31 | カスタム UI の推奨方式 | PO |

## 6. 横断リスク

| リスク | 影響 | 対応 |
|---|---|---|
| 11/30 の立ち上がりが遅れる | T1 延長、T2/T3 後ろ倒し | D2 で再計画。本書は日付より**順序**（T1→T2→T3）を優先 |
| 実データ不在で検証が甘くなる | 移行・ダッシュボードの不具合を本番で初めて発見 | Sprint 2 の dry-run 強化（合成データの網羅）で緩和 |
| HIGH 変更のレビュー滞留 | schema が確定せず後続が止まる | 設計 docs を先出し、PR を小さく分割 |
| 担当者の兼務 | 品質低下 | T2 優先、T3 縮小（D3・D5） |
