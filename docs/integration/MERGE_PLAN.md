# Draft PR #23-#32 統合・衝突分析と推奨マージ順（Refs #22 / Lane A）

作成: 2026-11-18 / 対象: open draft PR #23〜#32 / base: `origin/main` (b249d03)
範囲: 分析のみ。コード・他PRは未変更。GitHub は READ-ONLY（`gh pr view/list`、`git fetch`）。SharePoint/M365/テナントへは一切接続していない。データは合成のみ。
検証は使い捨てローカルブランチ（`scratch/merge-trial-*`、push しない）上のローカル merge のみ。

## 1. PR 一覧とベース

| PR | ブランチ | base | 変更 | 内容 | リスク(PR記載) |
|---|---|---|---|---|---|
| #23 | impl/feasibility-20261117 | main | 2 docs | 実装可否 + サンドボックス環境計画（G1-G9） | LOW(docs) |
| #24 | impl/provisioning-20261117 | main | 8 | ガード付き Lists プロビジョニング(py + PS1) | **MEDIUM** |
| #25 | impl/data-decisions-20261117 | main | 9 | v1 データモデル決定 + `lists.json` + シード生成 | **MEDIUM** |
| #26 | impl/views-spec-20261117 | main | 12 | 標準SPビュー/カルテ/権限 spec (docs+JSON) | MEDIUM(未検証挙動) |
| #27 | impl/e2e-plan-20261117 | main | 6 | E2E計画 + 依存/承認マップ + 参照チェッカー | LOW |
| #28 | impl/loader-spec-20261117 | main | 4 | シードローダー設計(docs + spec checker) | LOW(設計のみ) |
| #29 | impl/ref-integrity-20261117 | main（**#25 のコミットを内包**） | 12 | 参照整合性提案 + オフライン checker | **MEDIUM** |
| #30 | impl/seed-v2-20261117 | main（**#25 のコミットを内包**） | 10 | シード v2 + `DedupState` default | **MEDIUM** |
| #31 | tanihidegit/provision-default-v1 | **#24 のブランチ** | 6 | Choice default を planner/executor へ | **MEDIUM-HIGH**（本分析の評価。PR本文に等級記載なし） |
| #32 | tanihidegit/sandbox-readiness-v1 | main | 4 | 実行前チェック/V1-V24 runbook/突合せ | LOW-MEDIUM（本分析の評価） |

重要な構造:
- **#29 と #30 は #25 の兄弟**（どちらも base=main だが #25 の 2 コミットを祖先に持つ。`git merge-base --is-ancestor` で確認）。GitHub 上の「変更ファイル」には #25 の分が重複表示されるが、**#29 固有は 3 ファイルのみ**（`docs/impl/REFERENTIAL_INTEGRITY_PROPOSAL.md`、`tools/integrity/*` 2件）。**#30 固有は 9 ファイル**（seed/CSV/lists.json/docs）。
- **#31 は #24 にスタック**（#24 のコミットを祖先に持つ）。#24 を先に merge しブランチ削除すると #31 の base が閉じる/ずれるため、**#24 merge 後に #31 の base を main へ付け替える**こと（PO/担当操作）。
- #26 は #25 の `lists.json` を `git show` で参照（コピーなし）。#31 のテストも PR #30 の `lists.json` を `git show` で参照（無ければ fail closed）。**ローカルに該当 ref が無い環境では挙動が変わる**ため、merge 後は参照先を作業ツリーのファイルへ向けるフォローアップ推奨。

## 2. ファイル重複マトリクス（◎=その PR 固有 / ○=#25 継承分）

| ファイル | 23 | 24 | 25 | 26 | 27 | 28 | 29 | 30 | 31 | 32 |
|---|---|---|---|---|---|---|---|---|---|---|
| `.gitignore` | | | ◎ | | | | ○ | ○ | | |
| `provisioning/schema/lists.json` | | | ◎ | | | | ○ | **◎(+1行)** | | |
| `provisioning/sample/{customers,properties,work_history}.csv` | | | ◎ | | | | ○ | **◎(再生成)** | | |
| `tools/seed/gen_seed.py` / `test_seed.py` | | | ◎ | | | | ○ | **◎** | | |
| `docs/impl/DATA_MODEL_DECISIONS.md` | | | ◎ | | | | ○ | **◎(4行)** | | |
| `docs/impl/SEED_TEST_EVIDENCE.md` | | | ◎ | | | | ○ | **◎** | | |
| `tools/provision/provision.py` / `test_provision.py` / `Invoke-Provision.ps1` / fixture | | ◎ | | | | | | | **◎(変更)** | |
| `docs/impl/PROVISIONING_RUNBOOK.md` / `PROVISION_TEST_EVIDENCE.md` | | ◎ | | | | | | | **◎(変更)** | |
| `docs/impl/REFERENTIAL_INTEGRITY_PROPOSAL.md`, `tools/integrity/*` | | | | | | | ◎ | | | |
| `docs/impl/ENV_PLAN.md`, `FEASIBILITY_READONLY.md` | ◎ | | | | | | | | | |
| `docs/impl/STANDARD_SP_SPEC.md`, `docs/impl/views/*`, `tools/specs/*` | | | | ◎ | | | | | | |
| `docs/impl/E2E_*`, `DEPENDENCY_AND_CONSENT_MAP.md`, `SYNTHETIC_VERIFICATION_CONDITIONS.md`, `tools/e2e/*` | | | | | ◎ | | | | | |
| `docs/impl/SEED_LOADER_DESIGN*.md`, `tools/loader_spec/*` | | | | | | ◎ | | | | |
| `docs/impl/{EXECUTION_PREFLIGHT,LIVE_VALIDATION_RUNBOOK,RECONCILIATION_REPORT}.md`, `tools/readiness/*` | | | | | | | | | | ◎ |

「実質衝突」になりうる組:
1. **#25 / #29 / #30**（同一ファイル群）— #29 は #25 に対し追加のみ、#30 だけが #25 の内容を変更。#29 と #30 は編集箇所が重ならず**自動マージ成功**（§4）。
2. **#24 / #31**（スタック）— #31 が #24 の 5 ファイルを変更。順序固定（#24 → #31）。
3. 上記以外の**同名ファイルの重複はゼロ**。
4. セマンティックな依存（テキスト衝突なし）: #30 の `DedupState` default は #31 が executor に反映するまで未適用（#30 PR 本文に明記）→ **#31 を #30 より先に merge**。

## 3. 推奨マージ順序と各段の依存

| 段 | PR | 依存（前提） | 理由 / 注意 |
|---|---|---|---|
| 1 | #23 | なし | 承認ゲート G1-G9・ガードレール要件の定義元。docs のみ |
| 2 | #24 | #23(参照) | プロビジョニング基盤。MEDIUM |
| 3 | #25 | なし（#15 の docs を参照のみ） | スキーマ・シード基盤。#26/#29/#30 の土台 |
| 4 | #31 | **#24 必須**（スタック）、#25/#30 の `lists.json` と整合 | #24 merge 後に base を main へ付替え。#30 より先 |
| 5 | #30 | **#25 必須**、**#31 を先に** | #30 本文「executor が default を適用するまで merge 不可」 |
| 6 | #29 | #25 必須 | #30 とは独立（順序入替可）。スキーマ変更なし |
| 7 | #26 | #25(`lists.json` 参照) | docs/JSON のみ |
| 8 | #28 | #25/#26 の契約を参照（checker が view contract を検証） | 設計のみ。ローダー実装は別PR・別承認 |
| 9 | #27 | #23-#25 を参照 | 参照チェッカーがブランチ/パス存在を検証。**merge 時に再実行** |
| 10 | #32 | #23-#31 を参照 | 状況突合せ文書。最後に merge（merge 順で内容が古くなる） |

並べ替え可能: #29 ⇄ #30 ⇄ #26 ⇄ #28、#27 ⇄ #32。固定: #24→#31、#25→{#26,#29,#30}、#31→#30。

## 4. 実マージ検証結果（ローカル使い捨てブランチ・push なし）

方法: `origin/main` から使い捨てブランチを作成し、`origin pull/N/head` を `git merge --no-ff` で順に merge。
- **試行1** 順序 #23,#24,#31,#25,#26,#27,#28,#32,#29,#30
- **試行2（推奨順）** 順序 #23,#24,#25,#31,#30,#29,#26,#28,#27,#32
- 結果: **両順序ともテキスト衝突ゼロ。両試行の最終ツリーは完全一致（`git diff` 0）**。#29 と #30 は同じ `gen_seed.py`/CSV 等を触るが自動統合された。

各PR単独（その PR のブランチをそのままチェックアウト）と統合後（推奨順）のテスト結果（`python -I <test>`、全 exit 0）:

| テスト | 単独PR | 統合後 |
|---|---|---|
| `tools/provision/test_provision.py` | #24: 28 OK / #31: 53 OK | **53 OK** |
| `tools/seed/test_seed.py` | #25: 15 OK / #29: 15 OK / #30: 18 OK | **18 OK** |
| `tools/integrity/test_referential_integrity.py` (#29) | 17 OK | **17 OK**（v2 シードに対する `existing_deterministic_seed_is_clean` を含む） |
| `tools/specs/test_views_spec.py` (#26) | PASS | **PASS**（9 files） |
| `tools/e2e/test_check_plan_refs.py` (#27) | 16 OK | **16 OK** |
| `tools/loader_spec/test_check_loader_spec.py` (#28) | 7 OK | **7 OK** |
| `tools/readiness/test_sandbox_readiness.py` (#32) | 14 OK | **14 OK** |
| `tools/e2e_record/test_record.py`（main 既存） | — | **27 OK** |

注: PR 本文の件数と異なるもの（#25 本文 13→実測 15、#31 本文 39→実測 53、#32 本文 7→実測 14）。後続コミットでテストが増えたため（減少ではない）。
`tools/run_tests.ps1` は旧 Excel v2 用のみで新規 Python テストを束ねない（**統合ランナー未整備**。§6）。
注意: 上記は PR ブランチ ref がローカルに存在する環境での結果。#26/#31 のテストは `git show` で他PRの ref を読む。

統合後に残る既知の不整合（衝突ではなく要フォロー）:
1. `PROVISIONING_RUNBOOK.md`（#24）は schema パスを旧 `provision/schema/lists.json` と記載（実体は `provisioning/schema/lists.json`、L40/L45）。merge 後も未修正。
2. #26/#31 のテストが `git show` で他PRブランチを参照。merge 後は作業ツリーのファイル参照へ切替えるべき。
3. #25 の `DATA_MODEL_DECISIONS.md` の Q 番号は #15（未 merge、本分析対象外）に依存。
4. SharePoint への実投入ツールは未実装（#28 は設計のみ）。実機 V1-V24 は全て BLOCKED。

## 5. 11/30 までの逆算クリティカルパス（今日 11/18、残り12日）

**★ = PO 承認/決定が必要**。承認が取れるまで該当ステップは実行しない。日付は目安（本分析の推定。PO/管理者の都合で変動）。

| 目安日 | ステップ | 担当 | 備考 |
|---|---|---|---|
| 11/18-19 | ★PO: 統合順の承認 + 独立レビュー対象の指名（§7） | PO | A18。merge は PO 操作。本レーンは merge しない |
| 11/19-20 | 順次 merge（§3 の順）+ #24 merge 後に #31 の base 付替え、runbook パス修正 | PO/開発 | draft 解除と PO 承認後 |
| 11/19 | ★G1 11/17 デモ完了確認、★G5 作業アカウント、★G6 所有者 | PO | ENV_PLAN §9 |
| 11/19-20 | ★G2 サンドボックスサイト作成承認、★G3 管理者同意（PnP）、★G4 ライセンス確認、★G7 外部共有オフ確認 | PO + テナント管理者 | 管理者リードタイムが最大の不確実性 |
| 11/20 | ★G8 スクリプト導入・実行者承認（#24/#31 レビュー後）、★G9 撤去期限 | PO | `-ApprovalRef PO-APPROVED:#22-…` が必要（A9） |
| 11/20-21 | `allowed_sites.txt` に実サンドボックス URL 追加（G2 後のみ）→ dry-run → ★`-Execute`（A9）→ 冪等再実行（A10） | 開発者/所有者 | デモサイトはコードで拒否 |
| 11/21-24 | ★A11 シード投入方式承認。**投入ツールが未実装** → ローダー実装 PR（#28 設計準拠）か手動 CSV import かを判断 | PO + 開発 | **最大のクリティカル項目（ツール不在）** |
| 11/24-26 | V1-V24 実機検証（#32 runbook の Phase1 検索→カルテ→工事履歴を最優先）・結果記録（`tools/e2e_record`） | 開発/検証者 | |
| 11/25-26 | ★P3 権限（営業の全顧客閲覧可否/金額閲覧者）、★Q10 過去データ移行範囲、★Q13 連絡先保持、★P4 保持/匿名化 | PO | **実顧客データ投入の前提（A15）。11/30 運用開始に必須** |
| 11/27 | Go/No-Go。本番(既存List)への適用は別Issue・別承認（A16） | PO | |
| 11/28-30 | 実顧客データ限定運用の準備（限定対象・ロールバック手順） | PO + 開発 | 実データ投入は Q10/Q13/P3/P4 決定後のみ |

リスク: G1-G9 取得に管理者リードタイムを要し、ローダー実装・V1-V24 実機・権限決定が逐次になるため **11/30 実顧客限定運用の余裕は小さい**。承認 1 日の遅れが直接後ろ倒しになる。縮退案として「手動 CSV import（Q10 を customers+works に限定）+ 標準ビューのみ」を PO へ事前提示することを推奨。

## 6. 次候補 Issue（最大3件）
1. 統合テストランナー（全 Python テストを 1 コマンドで実行）+ `git show` 参照の作業ツリー参照への置換 + runbook パス修正。
2. シードローダー実装（#28 設計準拠、dry-run 既定・サンドボックス allowlist・PO 承認参照ゲート）。別PR・別承認。
3. G1-G9 / Q10・Q13・P3・P4 の PO 決定用 1 枚サマリ（決定期限つき）。

## 7. 独立レビュー要否の提案

| PR | 提案 | 観点 |
|---|---|---|
| **#31** | **必須（別担当）** | 実行系コード。PowerShell executor が Choice XML を生成し `Add-PnPFieldFromXml` へ渡す（テナント変更経路）。XML エスケープ、guard（demo サイト・ルート拒否、allowlist、ApprovalRef）が緩んでいないか、py と PS の guard 同値性（#24 で「要確認」と明記）。PS は実機未検証 |
| **#24** | **必須（別担当）** | テナント変更経路の guard 本体。デモサイト拒否の迂回（エンコード/パス正規化）、additive-only の保証、ログに機微情報が出ないこと |
| **#30** | 推奨 | #31 との順序依存、seed 決定性、実在個人を思わせる値が無いこと、`lists.json` default の影響 |
| **#29** | 推奨 | 将来 Restrict 削除設計の妥当性。スキーマ非変更で低め、checker が運用ゲートになる点を確認 |
| **#25** | 推奨 | v1 決定が後続の土台。Q10/Q13/P3/P4 の PO 判断項目の取りこぼし確認 |
| #26 | 任意（サンドボックスで検証） | SharePoint 挙動 24 項目が未検証。実機 V で確認すれば足りる |
| #23/#27/#28/#32 | 不要（docs/設計）。ただし #28 の実装 PR は必須 | #32 は merge 順後に内容の陳腐化確認のみ |

HIGH 区分の PR は無いが、**実テナントに触れうる #24/#31 は事実上最高リスク**として扱うことを推奨。
