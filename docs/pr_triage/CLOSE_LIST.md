# close 推奨 PR 一覧(2026-11-28)

`DRAFT_PR_TRIAGE_1128.md` の結果。**このリストは提案であり、実行は PO 承認後**(本PRでは close しない)。
close しても head ブランチは削除されず、PR は再オープンできる。ブランチは履歴参照用に当面残す。

## close の順序
積み上げ PR は **子から先に** close する(親を先に閉じると子の base が消えて表示が崩れるため)。
1. 子: #37 #38 #20 #11 #10 #7 #9
2. 親: #28 #26 #18 #6
3. 残り: 下表の他のPR

## 一覧(24件)
| PR | HEAD | close 理由 |
|---|---|---|
| [#5 Issue #4: 11/13 demo script, fallback, Q&A, ](https://github.com/tanihidegit/nojima-crm-mock/pull/5) | `ce47f13` | 11/13デモは終了済み。現行の判定資料は `docs/go-nogo/`(OLD_DEMO_BASELINE / FINAL_SUMMARY_1127 等)に集約済み。 |
| [#6 Dashboard MVP: plan + Toyama address diff (R](https://github.com/tanihidegit/nojima-crm-mock/pull/6) | `0045a00` | Excel v3 前提の旧計画。顧客データのSSOTは `provisioning/sample`(30件)に移行済みで、`data/customers.csv` 改変は現行方針と衝突。dashboardは `docs/dashboard/`(#92-#149)で後継済み。 |
| [#7 Docs: v3 deploy runbook + 11/17 demo script ](https://github.com/tanihidegit/nojima-crm-mock/pull/7) | `25c19b7` | v3 xlsx 配備は未実施のまま陳腐化。親の#6をcloseするため孤立する。現行の適用手順は `docs/dashboard/` と `docs/home/*_APPLY_PROCEDURE_PO_APPROVAL.md`。 |
| [#9 Docs: home integration plan (File Viewer) (R](https://github.com/tanihidegit/nojima-crm-mock/pull/9) | `d6fb297` | homeは `docs/home/`(HOME_V2_DESIGN 等)に後継済み。#6/#7のコミットを内包しており、そのままではマージ不可。 |
| [#10 Deploy: v3 candidate manifest + PO upload st](https://github.com/tanihidegit/nojima-crm-mock/pull/10) | `cea7a27` | v3 xlsx は Excel雛形 v2(#96/#149)で置換済み。バイナリを含み、取り込むとリポジトリが肥大化する。 |
| [#11 Docs: 11/17 E2E checklist + integrated demo ](https://github.com/tanihidegit/nojima-crm-mock/pull/11) | `c377323` | E2E は `docs/e2e/REAL_E2E_PLAN.md`・`tools/e2e/` と `docs/go-nogo/ROLLOUT_CHECKLIST_1130.md` に後継済み。 |
| [#16 Docs: CRM home UX spec/runbook/test plan (Re](https://github.com/tanihidegit/nojima-crm-mock/pull/16) | `ba28f8c` | `docs/home/`(HOME_V2_DESIGN・LANDING_PAGES_DESIGN・適用手順)が後継。 |
| [#17 QA: synthetic 1000-record validation + PR de](https://github.com/tanihidegit/nojima-crm-mock/pull/17) | `e9d5802` | `docs/qa/synthetic_1000_karte.json`・`tools/data_qa/`・`docs/data_qa/SYNTHETIC_DATA_POLICY.md` で後継。依存マップは多数のPRが閉じた現在は無意味。 |
| [#18 UI: local CRM home mock + screenshots (Refs ](https://github.com/tanihidegit/nojima-crm-mock/pull/18) | `68cdd16` | `docs/home/mocks/home_v2.html` が後継。v1は #20 の土台でしかない。 |
| [#20 UI: home mock v2 information priority (Refs ](https://github.com/tanihidegit/nojima-crm-mock/pull/20) | `2848373` | 同上(`docs/home/mocks/` に v2 後継あり)。親の#18をcloseするため孤立する。 |
| [#21 UI: customer karte local prototype + impleme](https://github.com/tanihidegit/nojima-crm-mock/pull/21) | `5f0039f` | 8ファイルすべて main に同一パスで存在し、main 側が新しい(カルテ v0.2〜v0.4 / #102 #109 #120 #144 #150)。PR側が古いだけで、マージすると巻き戻る。 |
| [#23 Docs: implementation feasibility + sandbox e](https://github.com/tanihidegit/nojima-crm-mock/pull/23) | `4941c70` | 11/17時点の事実確認。以降の実機確認は `docs/go-nogo/OLD_DEMO_P5_READONLY_EVIDENCE_1125.md` / `docs/readiness/` に記録済み。 |
| [#26 Docs: standard SharePoint views/karte/permis](https://github.com/tanihidegit/nojima-crm-mock/pull/26) | `e56a77d` | `tools/views_gen`・`provisioning/views`(#55)と `docs/qa/VIEWS_APPLY_PROCEDURE_PO_APPROVAL.md` で main 化済み。既存整理案(`docs/ci/CI_AND_DRAFT_PR_TRIAGE.md`)も close。 |
| [#27 Docs: sandbox E2E test plan + dependency/con](https://github.com/tanihidegit/nojima-crm-mock/pull/27) | `58f9d4b` | `docs/e2e/REAL_E2E_PLAN.md`・`docs/impl/E2E_RESULT_RECORDING.md`・`tools/e2e/`(#58)で後継済み。 |
| [#28 Docs: guarded synthetic seed loader design](https://github.com/tanihidegit/nojima-crm-mock/pull/28) | `a3cc5e0` | ローダー本体が `tools/loader/`(site_guard 含む)として main に実装済み。設計のみの本PRは後追いで不要。 |
| [#32 Docs/Tools: CRM sandbox execution preflight,](https://github.com/tanihidegit/nojima-crm-mock/pull/32) | `a33b22b` | V1-V24 Runbook は #48 で置換済み、プリフライトは `tools/sanity/preflight_1130.py`(#110)で後継。 |
| [#34 Docs: draft PR #23-#32 merge order, conflict](https://github.com/tanihidegit/nojima-crm-mock/pull/34) | `27860c2` | 対象PRの大半が既に main 化または close 対象。時点依存の計画書で、現在は誤解を招く。 |
| [#35 CI: offline test runner + read-only PR workf](https://github.com/tanihidegit/nojima-crm-mock/pull/35) | `49157bd` | 旧14スイート前提で CI は常時 FAILURE(ubuntu/windows)。`tools/ci/run_all_tests.py`・`.github/workflows/tests.yml` は main に後継版が存在し、PR側が巻き戻しになる。 |
| [#37 Tools: loader spec test without git refs (st](https://github.com/tanihidegit/nojima-crm-mock/pull/37) | `fd450c7` | 親の#28をcloseするため孤立する。 |
| [#38 Tools: views spec test without git refs (sta](https://github.com/tanihidegit/nojima-crm-mock/pull/38) | `cfb6ca1` | 親の#26をcloseするため孤立する。 |
| [#40 QA: customer karte local UI verification & a](https://github.com/tanihidegit/nojima-crm-mock/pull/40) | `a8a0953` | 19ファイルすべて main に同一パスで存在(QA成果は取り込み済み)。`mock/customer_karte` は main が新しく、マージすると巻き戻る。 |
| [#44 Docs: PO decision packet for 11/30 limited u](https://github.com/tanihidegit/nojima-crm-mock/pull/44) | `558d1b6` | baseが `tanihidegit/sandbox-qa-runbook`(非main)。内容は `docs/go-nogo/PO_DECISIONS_2026-11-22.md`・`JUDGMENT_PACKET_1126.md`・`FINAL_SUMMARY_1127.md` に集約済み。 |
| [#45 Tools: offline views + column-formatting gen](https://github.com/tanihidegit/nojima-crm-mock/pull/45) | `88d3d5a` | 14ファイルすべて main に存在し main との差分なし(#55 で取り込み済み)。マージ価値なし。 |
| [#53 Tools: real Graph client P1 + credentials ch](https://github.com/tanihidegit/nojima-crm-mock/pull/53) | `567925e` | PR本文に「SUPERSEDED by #56 / do not merge」と明記。main に `tools/sandbox_client`(#52/#56でハードニング済み)があり、これを残すと実通信経路が2本になる。 |

## close 用コマンド(承認後に実行)
```sh
# 個別例: #45
gh pr close 45 -R tanihidegit/nojima-crm-mock --comment "main に同一内容が統合済みのため close(docs/pr_triage/CLOSE_LIST.md 参照)。ブランチは保持。"
```
一括(上記の順序):
```sh
for n in 37 38 20 11 10 7 9 28 26 18 6 5 16 17 21 23 27 32 34 35 40 44 45 53; do
  gh pr close "$n" -R tanihidegit/nojima-crm-mock --comment "旧Draft棚卸し(docs/pr_triage/CLOSE_LIST.md)に基づき close。後継は main 側に統合済み。ブランチは保持。"
done
```
