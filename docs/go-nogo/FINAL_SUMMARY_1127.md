# Issue #60 11/30 限定利用MVP 最終総括（11/27 GO/NO-GO 用 1ページ）

> **現況追記（2026-12-06）**: 以下は 2026-11-27 時点の履歴記録。Issue #75 の directory-lock failure mode は PR #242 draft の handle-bound file lock で置換中で、crash-stale file は nonce/PID/UTC を保持して fail-closed する。PR #242 の最終 HEAD に対する独立 HIGH レビューと GitHub CI 完了が残っている。

- **対象**: Issue #60 / Master Issue #22。11/27 PO 最終 GO/NO-GO と 11/30 ロールアウト前の総括
- **基準**: `origin/main` = `f9c721c`（#111 merge 時点）、記録日 2026-11-25
- **根拠の範囲**: 既存の PR・docs・Issue #60 のコメントのみ。推測はしない。証跡が無いものは PASS にせず「UNVERIFIED／未実施」と書く
- **DoD の出典**: Issue #60 本文の DoD（①〜⑤）と [GO_NOGO_1127 §1](../go_nogo/GO_NOGO_1127.md)・[EVIDENCE_MATRIX §1](EVIDENCE_MATRIX.md)。`SPEC.md` に「§3 DoD」節は無く、DoD は Issue #60 側が正
- **安全境界（不変）**: 合成データのみ・承認済み sandbox（`nojima-crm-sandbox`）のみ・旧デモ（`nojima-crm-mock`）は READ-ONLY。実データ投入・権限変更・外部公開・初回 live は PO の個別承認が前提（いずれも未付与）

## スコープ境界（ダッシュボード／4画面）

- PO 明示指示（Issue #60）に基づく優先順位: **第1優先＝#60 の 11/30 MVP と顧客カルテ**、第2優先＝CRM 統合ホーム・営業/工事/設計ダッシュボード。添付4画面は公式 UI/UX デザイン基準として**受理済み**だが、**11/27 GO および 11/30 限定利用開始の必須ゲートではない**（後日 PO が明示的に決めた場合を除く）。ホーム・ダッシュボード・4画面の各ページは現時点で**未実装または未公開**（モック・架空数値は実装済みと見なさない）。
- 下記 §2 の「役割別ダッシュボード」「ホーム CRM 化」は下書き・**未公開**のまま。GO 必須4項目（§3）には含まない。

## 0. 結論（3行）

1. **コード・docs・合成データでの実機確認は揃った**（E2E 4/4、3リスト各30件、Lookup 30/30、ボードビュー2本 PASS）。
2. **11/27 の GO 必須4項目のうち、記録が未完のものがある**（QA A〜F の Issue 転記、旧デモ件数の基準値、HIGH 棚卸しの確認）。未記録を PASS にしない。最終判断は PO。
3. **live 系（V1〜V24 全体・一意制約・権限・復元・監査ログ・実機 schema_diff）は 11/30 後**（PO決定 2026-11-22）。

## 1. DoD と達成状況

| # | DoD（Issue #60） | 状況 | 根拠 |
|---|---|---|---|
| ① | 実Listsの合成データで 顧客検索→カルテ→物件・工事履歴 が E2E PASS | **PASS（範囲限定）**: C1003・READ ONLY で 4/4。**顧客検索（標準ビューでの検索操作）の他条件、V1〜V24 全体は UNVERIFIED／未着手** | EVIDENCE_MATRIX §0-A（V1・V2）、§1 の 1-c・1-f |
| ② | 旧CRM機能の統合計画と対応表が GitHub に残る | **PASS**（文書・オフライン変換・スキーマ定義が main。実機未適用） | `docs/mapping/`（#81・#86）、`tools/mapping/`（#83・#87）、`docs/legacy_link/`、`docs/migration/`（#97・#104） |
| ③ | デモ環境（`nojima-crm-mock`）無変更 | **UNVERIFIED**: コード上は書込み経路なし（`tools/sandbox_client/` の allowlist）。件数 5/6/4/4/5 の基準値記録は**未完** | EVIDENCE_MATRIX §1 の DoD 4、CRITICAL_PATH P5 |
| ④ | 実データ未投入 | **PASS（確認した行の範囲）**: 確認行は全て「(架空)」。Lists 全件の網羅確認は未実施。実データ移行は未承認のまま | EVIDENCE_MATRIX §1 の DoD 5 |
| ⑤ | 未検証項目と GO 条件の明記 | **PASS**: [GO_NOGO_1127](../go_nogo/GO_NOGO_1127.md)（§2.1 改定済み）、[EVIDENCE_MATRIX](EVIDENCE_MATRIX.md)、[JUDGMENT_PACKET_1126](JUDGMENT_PACKET_1126.md)。ただし GO_NOGO_1127 §1 の表は 11/18 時点のスナップショットのまま | 同左 |

## 2. 実機検証結果（2026-11-25 記録。PO／sandbox 所有者の手動UI、AI は SharePoint へ書込みなし）

| 項目 | 結果 |
|---|---|
| E2E（検索→詳細→工事履歴→物件。C1003・READ ONLY） | **PASS 4/4** |
| 合成データ投入（CustomersV1 / Properties / WorkHistory） | **各30件**投入済み |
| 参照（Lookup）解決 | **30/30** |
| 既存ボードビュー2本（顧客ステータス別・工事状況別） | **PASS（READ ONLY）**、各30件カード、既存ビュー維持・同名上書きなし |
| 役割別ダッシュボード | 下書き v0.1（3セクション・**未公開**）。幹部承認用は v3 保持・v2 はゴミ箱（復元可） |
| 検証環境ホームページの CRM 化 | 下書き保存済み・**未公開** |

**PASS にしないもの**: 閲覧者権限の確認（ボードのドラッグ編集不可 E1/F2）＝未了のうちは幹部に公開しない／ページ・ホーム公開＝PO個別承認／Excel雛形アップロード／V1〜V24 全体／旧デモ無変更（DoD③）／QA A〜F の公式記録（Issue #60 への転記）。

## 3. 11/27 判定しきい値との対応（[GO_NOGO_1127 §2.1](../go_nogo/GO_NOGO_1127.md) の live 無し最小路線）

| # | GO 必須項目 | しきい値 | 現状（2026-11-25） |
|---|---|---|---|
| 1 | 標準Webパーツ版 QA A〜F | A・B・E 全 PASS、C は適用済みなら PASS／未適用は「未確認（未適用）」、D・F は記録して PO が許容判断 | E2E 4/4・ボード2本は**材料**。**QA A〜F の Issue #60 記録は未完**（P10）。ビューは適用済みボード2本 |
| 2 | 旧環境保全 | 件数 5/6/4/4/5・スキーマ・更新日時の基準値を記録し 11/26 に不変確認 | **基準値の記録は未完**（P5）。無変更の主張は自己申告のみ |
| 3 | 未解決 HIGH の棚卸し | 0 件、または PO が許容と記録 | 棚卸しは 2026-11-22 に Issue #60 へ記録済み（#75 は PO が許容）。HIGH PR は §5 のとおり独立レビュー記録あり。CRITICAL_PATH の P13（記録の確認）は未完扱い |
| 4 | PO 決定の確定 | 11/30 に必要な決定が確定、または 11/30後持ち越し（PO決定） | #1〜#9・§10 A〜F・#12・#13 確定。#10・#11 は 11/30後に持ち越し（承認未付与）。§7 参照 |

live 系（GO_NOGO_1127 §2.1-B）は**必須ではない**。実施していないものは「未実施」と記録し、PASS として数えない。

## 4. マージ済み PR 一覧（#72〜#111）

> 欠番の #75・#80・#95 は Issue。リスク区分は各 PR タイトルの自己申告。**HIGH** は §5 を参照。

| PR | 要点 |
|---|---|
| #72 | オフライン CI ランナーと PR workflow を main のスイートに整合（LOW） |
| #73 | RunLock が自分のロックだけを解放するよう修正 |
| #74 | sandbox_client の応答期限上限をヘッダ段階にも適用（**HIGH**） |
| #76 | RunLock の当時のロック形式に合わせ、空ロックディレクトリの復旧手順を追記（PR #242 draft で directory-lock lifecycle を置換中） |
| #77 | Issue #60 DoD / 11/27 証跡対応表（EVIDENCE_MATRIX の初版） |
| #78 | PO決定差分パケット整理 |
| #79 | カルテUI MVP を標準Webパーツ版へ変更、QA チェックリスト追加 |
| #81 | PO決定 #1〜#8 反映と移行・seed 変換仕様 |
| #82 | PnP 対話サインイン 段階A 実行ランブック |
| #83 | PO決定 #1〜#8 に合わせた変換ロジック修正（**HIGH**） |
| #84 | sandbox_client_r3 の古い xfail 解除（**HIGH近傍**） |
| #85 | PowerShell 7 の Int64 planVersion/seq を許容（**HIGH**） |
| #86 | PO追加確定（§10 A〜F、#6=売上計上日は別項目）を反映 |
| #87 | #6 変更に合わせ「売上計上日≠完成引渡日」検査を撤去（**HIGH**） |
| #88 | decode_ps_output テストを Windows ANSI CP 非依存に（**HIGH**） |
| #89 | `SalesRecordedOn`（WorkHistory）と `RunId`（3 List）を追加のみで定義。実機適用は #11 承認後（**HIGH**） |
| #90 | 11/27 クリティカルパス追加、EVIDENCE_MATRIX 更新 |
| #91 | 11/30 の GO 必須項目を live 無しの最小路線へ改定 |
| #92 | CRM ダッシュボード案・ローカル HTML モック・適用手順 |
| #93 | モックのデモ規模を東富山分布の完全架空30件へ差し替え |
| #94 | Salesforce 代替の役割別ダッシュボード案・モック3本 |
| #96 | 役割別 Excel 雛形（架空30件）とボードビュー／ページ適用手順（未実行） |
| #97 | 11/26 判定パケット・11/27 進行表・仕上げ手順・移行スキーマ計画 |
| #98 | sandbox 貼付用の架空 CSV 3本（28件×3）・生成スクリプト・貼付手順 |
| #99 | 11/25 実機検証結果の反映 |
| #100 | 11/30 限定利用の役割別操作マニュアルと開始チェックリスト |
| #101 | Salesforce 廃止移行 第1弾: WorkHistory 8列・CustomersV1 1列を追加のみで定義（**HIGH**） |
| #102 | カルテUI v2 提案モックと 11/30 MVP 運用回避策 |
| #103 | 追加ダッシュボード案（全社KPI・月次売上・地域別）モック3本・設計・配置手順 |
| #104 | Power BI 評価メモ拡充・Salesforce 退避計画・SF列→新schema 対応表 |
| #105 | 11/27 幹部ミーティング資料（スライド・HTML・話者ノート） |
| #106 | Choice 列の列書式 JSON 3本・WCAG AA テスト（未適用・要PO承認）（**HIGH-ish**） |
| #107 | PO向けクイックスタート・改善メモ・1日の動き |
| #108 | CRM ホーム画面 v2 の設計・モック・適用手順・移行計画 |
| #109 | カルテUI v2 ローカル動作プロトタイプ（架空30件） |
| #110 | 11/30 直前サニティチェック `preflight_1130`（8項目・テスト32件） |
| #111 | SF→新schema dry-run 変換ツール `sf_to_crm.py`（実通信なし・架空サンプルのみ・テスト46件） |

## 5. 独立レビューを受けた HIGH PR

PO決定（2026-11-22、Issue #60 コメント）により、**別AI（Codex）の実施を「独立レビュー」として認める**（GitHub 上の投稿者は同一アカウント）。各 PR のコメントに記録あり。

| PR | レビュー対象 HEAD | 結果（PR コメントの記録） |
|---|---|---|
| #74 | 指摘対応後 `0ce28c4` で再レビュー依頼 | HIGH/MEDIUM 指摘への修正後 merge |
| #83 | `391bdcf` → 修正 `460d479` | 初回「修正要」（BuildingType・売上計上日）→ 対応後 merge |
| #84 | `72f90f6` | BLOCKER/HIGH/MEDIUM/LOW なし |
| #85 | `3be03ef` | PASS（指摘なし。pwsh 7.7.0 と Windows PowerShell 5.1 で確認） |
| #87 | `08a6d57` | BLOCKER/HIGH/MEDIUM なし |
| #88 | `b5d1110` | 指摘なし |
| #89 | `e754302` | BLOCKER/HIGH/MEDIUM なし（コメントのみ） |
| #101 | `1b12c51` | 指摘 0 件（既存列の変更・削除 0、追加のみ） |
| #106 | `ca12ceb` | BLOCKER/HIGH なし |

2026-11-27 時点で独立レビュー記録のない open HIGH Issue: **#75**（当時の RunLock 空ロックdir。PO が**許容**と決定）、#57（残りは MINOR）。現況は冒頭の 2026-12-06 追記を参照。

## 6. 未解決事項

| 項目 | 状態 | 扱い |
|---|---|---|
| カルテUI「選択解除」 | **UNVERIFIED**。Site Assets 版（`.html`）は隔離 iframe（`origin=null`）で REST 接続不可と実機確認済みで**方式上成立せず MVP 対象外**。標準Webパーツ版は顧客連動も選択解除も成立しない。独立 QA（Lane B）は Chrome 接続不可で未実施 | 運用回避策 [KARTE_MVP_WORKAROUND](../karte/KARTE_MVP_WORKAROUND.md)。連動・選択解除は v2（11/30後、[KARTE_V2_DESIGN](../karte/KARTE_V2_DESIGN.md)、ローカル試作 #109） |
| 顧客検索ビューでの検索操作（1-c） | UNVERIFIED（C1003 の E2E 以外） | 11/27 判定では PO が許容可否を判断 |
| 閲覧者権限（E1/F2）・ページ／ホーム公開・Excel 雛形アップロード | 未了。**未了のうちは幹部に公開しない** | PO個別承認（公開）、人の作業 |
| P5 旧デモ件数の基準値、P10 QA A〜F の記録、P13 HIGH 棚卸し確認 | 未完 | 11/26〜11/27 に人の作業 |
| V1〜V24、一意制約、権限分離、復元ドリル、監査ログ、実機 schema_diff | **11/30後**（PO決定）。`SalesRecordedOn`／`RunId`／#101 の9列は定義のみで**実機未適用** | #10・#11 承認後 |
| 古い Draft PR 19 本 | 11/30後に PO が一括 close を判断 | 11/27 判定対象外 |
| Power BI、実データ移行、Salesforce 退避の実行 | 未承認／11/30後 | Issue #95 |

## 7. PO 判断事項の履歴（台帳: [PO_DECISIONS_2026-11-22](PO_DECISIONS_2026-11-22.md)）

| 日付 | 決定 |
|---|---|
| 2026-11-18 | 現行カルテ基盤＋旧CRM価値の統合、旧デモ保持、11/30 限定実利用を目標。実装・試用最優先、LOW/MEDIUM は独立レビュー必須としない |
| 2026-11-22 | カルテUI は標準Webパーツ版を MVP（Site Assets 版は対象外）。連動なし運用を承認 |
| 2026-11-22 | #1〜#8 確定（物件=顧客ごとに代表1件、旧5 Lists は READ-ONLY 連携、工事ID=`W`+5桁、工事区分=通常、ほか）。MIGRATION_SEED_SPEC §10 A〜F を推奨案で確定 |
| 2026-11-22 | **#6 変更**: 売上計上日と完成引渡日は別項目。`SalesRecordedOn` は任意列で開始 |
| 2026-11-22 | **最小路線**: 11/30 の GO 必須は live 無し。#9（PnP 経路）は確定・11/30前は実行しない。#10・#11 は 11/30後に持ち越し |
| 2026-11-22 | HIGH PR は別AI（Codex）のレビューを独立レビューと認める。#75 は許容。既存合成データで 11/30 の確認は足りる |
| 2026-11-23 | Salesforce 廃止方針（Issue #95）: 11/30 MVP は SharePoint ボードビュー＋役割別 Excel。商談・契約・設計担当・アフター・粗利は 11/30後。Power BI は 11/30後に検討 |

承認が**未付与**のもの: #10（`Sites.Selected`／Graph seed）、#11（初回 live）、列の実機適用、実顧客データ投入、権限変更、外部公開。

## 8. 11/30 以降のロードマップ

1. **11/30 ロールアウト**: [ROLLOUT_CHECKLIST_1130](ROLLOUT_CHECKLIST_1130.md)、[役割別操作マニュアル](../ops/)、`preflight_1130`（#110）。
2. **限定利用後に承認が得られた範囲で live 系を実施**: #10・#11 → 段階A（[PNP_STAGE_A_RUNBOOK](../realclient/PNP_STAGE_A_RUNBOOK.md)）→ 列の実機適用（`SalesRecordedOn`・`RunId`・#101 の9列）→ スナップショット → `schema_diff` → V1〜V24。
3. **[Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95) Salesforce 廃止移行**: スキーマ追加（#101 第1弾）→ SF→新schema 変換（#111 dry-run）→ 既存データ退避 → 商談・契約・設計担当・アフター・粗利。Power BI 評価。
4. **[Issue #19](https://github.com/tanihidegit/nojima-crm-mock/issues/19) カルテUI v2**: 顧客選択連動・選択解除（標準 / Power Apps / SPFx の比較。ローカル試作 #102・#109）。
5. **ダッシュボード・ホーム v2**: 列書式（#106）・ホーム（#108）・追加ダッシュボード（#103）の適用は PO 承認後。
6. **整理**: 古い Draft PR 19 本の一括 close 判断、#75 の修正、#57 の MINOR。実データ移行は 11/30 の運用結果を踏まえた PO の明示 GO まで投入禁止。

## 9. 追記: ロールアウト前日状態（2026-11-29）

> 本書の §0〜§8 は 2026-11-25 時点の記録。以下は 11/29 時点の追記のみ（上の記述は書き換えていない）。

- **判定**: 11/27 に **CONDITIONAL-GO**（[FINAL_DECISION_1127](FINAL_DECISION_1127.md)）。Issue #60 への PO 記録・判定書の main 反映は 11/28（#159）。上記 §3 の「現状」列は 11/25 時点のまま
- **11/28 の PO 記録で §3・§6 の状態が変わった点**: P5 は合成データ確認のうえ許容／QA F は PASS／**QA E1 は UNVERIFIED のまま 12 月（利用者追加時）に実施**／ActivityLogs は 11/30 スコープ外。11/30 の利用者は同記録では **PO 1 名**（既存 docs の「3〜5 名」とは差がある。当日 PO が確認）
- **前日 preflight**: PASS 8 / FAIL 0 / SKIP 0 → [PREFLIGHT_1130_RESULT](PREFLIGHT_1130_RESULT.md)
- **GitHub CI**: 課金／支出上限により offline-tests が未起動（コードの失敗ではない）。ローカル実行で代替。CI の緑は証跡に数えない
- **Issue #60 への最終まとめコメント案**: [ISSUE_60_ROLLOUT_READY_COMMENT](ISSUE_60_ROLLOUT_READY_COMMENT.md)（手動貼り付け用）
