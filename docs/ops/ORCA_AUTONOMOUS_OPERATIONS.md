# Orca 自律実行・例外承認方式（運用ルール）

- 決定者: CTO（2026-11-20 正式決定）／適用: 本リポジトリ（全プロジェクト共通方針の project-local 反映）
- 優先順位: **安全規則 > 本書**。矛盾する場合は常に下記の既存規則が勝つ。
  - 共通基準 `tanihidegit/ai-development-team-standard`（v1.2）の `RISK_GATES.md` / `WORKFLOW.md` / `RESOURCE_ROUTING.md` / `DEFINITION_OF_DONE.md`
  - 本リポジトリ Issue #22 の安全ゲート（既存公開SharePoint/Excel/Lists変更禁止、実顧客データ禁止、権限・ライセンス変更禁止、PR無断merge禁止）
  - Issue #60 の安全境界（検証サイトのみ・合成データのみ・旧デモ READ-ONLY）
- 真実の源（SSOT）は GitHub（Issue / PR / branch / SHA）。チャット履歴は正本にしない。

## 1. 運用原則（CTO決定 1〜10 の要約）

| # | 原則 | 本リポジトリでの適用 |
|---|---|---|
| 1 | Primary = 管制塔。GitHub最新SSOTを確認し次の安全な作業を自動選択・実行 | 着手前に `git fetch`・open PR・Issue #60/#22 を確認する |
| 2 | 担当AI/モデルは適性・利用枠・ブラウザ接続可否で自動選択（固定しない） | `RESOURCE_ROUTING.md` の GREEN/YELLOW/RED と再ルーティング表に従う |
| 3 | LOW/MEDIUM は Issue→実装→テスト→PR→次Issue まで自走 | **merge は §3 の条件を満たす場合のみ**（§4 矛盾①） |
| 4 | レビューはリスク比例で最小限。重複レビュー・形式的承認待ちをしない | `RISK_GATES.md` の必須ゲートは維持。省略するのは**同一内容の重複レビューと形式的な承認待ちのみ**（§4 矛盾②） |
| 5 | ブラウザ操作は正式な接続方式を自動選択 | 認証回避・Cookie/トークン抽出は**禁止** |
| 6 | HIGH／権限変更／秘密情報／実顧客データ／本番公開／破壊的・不可逆／管理者承認が要る操作は停止して PO に確認 | §2 の停止ゲート |
| 7 | 障害時は安全な代替経路を自動検討。同じ失敗を繰り返さない。PO にしかできない操作のみ依頼 | 既知の失敗は Issue にルーティング情報として記録 |
| 8 | 結果・判断・残課題を Issue/PR に記録 | 作業ごとに Issue/PR コメントへ（完了／判断／残課題） |
| 9 | 完了後は次の安全な Issue へ自動で進む | PO の逐次指示を待たない |
| 10 | 同時進行は原則最大3レーン | 各レーンは独立 Issue・独立 branch/worktree（`WORKFLOW.md` §4.1） |

## 2. 停止ゲート（自律実行しない・POに確認する）

次のいずれかに該当したら着手せず停止し、GitHub に記録して PO に確認する。

- `RISK_GATES.md` の **HIGH**（スキーマ/移行、認証・認可、セキュリティ、データ削除・復旧、データ破損し得る移行 等）。ただし Issue #60 の PO 決定により、安全・認証・権限・個人情報・破壊的移行に関係しない単純変更はリスクを再分類してよい（真の HIGH は維持）。
- 権限・ライセンス・テナント設定の変更、管理者同意が必要な操作
- 秘密情報（資格情報・トークン・Cookie）の取得・保存・操作
- 実顧客データの取得・投入、外部共有
- 本番公開（sandbox 下書き Page.aspx の **公開は PO 承認待ち**）、旧デモ環境の変更
- 破壊的・不可逆な操作（削除、上書き、force push 等）

## 3. LOW / MEDIUM の自走範囲

- 経路: Issue → 実装 → 自動テスト＋短い実機 smoke → PR →（条件充足で）merge → 次 Issue。
- merge 条件（全て必要）: CI green／exact HEAD が検証済み／`RISK_GATES.md` の該当リスクの経路を満たす／Issue #22・#60 の禁止事項に抵触しない。
- LOW: 関連テストのみで可。独立レビュー任意。
- MEDIUM: 自動テスト＋**独立レビュー（1回）は必須**（`RISK_GATES.md`）。省けるのは重複・反復レビューと、些細な指摘の即時対応（バックログ化可）のみ。独立レビューそのものを省略しない（CTO裁定 2026-11-20）。
- 同一内容の重複レビュー、自動の fix↔re-review ループ、広範なバックグラウンド書込み自動化はしない（`WORKFLOW.md` §4.2）。
- 書込み担当は Issue/branch ごとに1つ（`WORKFLOW.md` §4.1）。リース付与は Issue コメントに「machine / branch / baseline SHA / 本書への参照」を記録して示す。

## 4. 既存規則との矛盾点と解決（安全規則優先）

| # | 新方式 | 既存規則 | 解決（暫定） |
|---|---|---|---|
| ① | AI が LOW/MEDIUM を自走 merge | Issue #22「PR無断merge禁止」。リポジトリは private・無料プランのため **ブランチ保護は技術的に有効化不可**（API 403 確認） | #22 を優先。**CTO裁定（2026-11-20）により #22 の禁止は維持。PO が #22 で merge 権限を明示付与するまで、AI は merge せず「merge-ready」で報告して止める**。保護ルールが無いため、CI・exact HEAD の確認は AI 自身の責務 |
| ② | レビューを最小限に | `RISK_GATES.md`: MEDIUM は独立レビュー必須 | `RISK_GATES.md` の必須ゲートを全 Issue で維持（CTO裁定）。重複レビューのみ不要 |
| ③ | Primary が担当AI・作業を自動選択 | `WORKFLOW.md` §4.1: 実行リースの付与者は ChatGPT（CTO/最終仲裁） | 本決定を CTO によるリース付与の包括委任として扱い、各 Issue にリース記録を残す。委任範囲が不明確・競合・stale の場合は停止して CTO/PO に戻す |
| ④ | 管制塔が一括運用 | 共通基準は ChatGPT 主導の HQ 構成 | 共通リポジトリは凍結維持、ADR 反映は DEFER（CTO裁定）。本書は project-local |
| ⑤ | 「リポジトリ保護規則の範囲」で自走 | 保護規則が存在しない | ①のとおり、保護規則の代替として本書 §3 の merge 条件を使う |

## 5. 現在の優先案件（Issue #60）

- 対象: SharePoint sandbox（`https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`）の既存下書き Page.aspx で、顧客カルテの 3 Lists 統合と C1001/C1002 の実機 QA。
- 範囲: 合成データのみ。旧デモサイトは READ-ONLY。**公開は PO 承認待ち**。
- QA 手順: `docs/qa/sandbox/SANDBOX_QA_RUNBOOK.md`（V1-V24）。
- 報告は「今すぐ触れるもの／次に動くもの／PO判断が必要なもの」に絞る。

## 6. 記録様式（Issue/PR コメント）

```
完了:   <何を、どの SHA/PR で>
判断:   <選んだ担当AI/経路とその理由、リスク分類>
残課題: <未検証項目・バックログ・PO判断待ち>
```
