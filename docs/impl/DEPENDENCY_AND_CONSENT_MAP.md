# PR 依存関係と同意・承認マップ（Issue #22）

状態: docs のみ。テナントには触れていない。PR はいずれも DRAFT・未マージ。**PR #23 の最新版 `ENV_PLAN.md` §0/§9 によれば、サンドボックスの最終承認ゲート G1〜G9 は現状すべて未取得（BLOCKED）。**本書は 2026-11-17 時点の `origin/*` ブランチを `git diff --name-only`（三点比較）と `git merge-tree --write-tree` で調べた結果（実出力は `docs/impl/E2E_PLAN_TEST_EVIDENCE.md`）。ブランチは動くので、マージ前に再確認すること（`python -I tools/e2e/check_plan_refs.py` が再確認の一部を自動化する）。

凡例: PR 番号 #15 など。Issue 番号（#1, #4, #12, #13, #14, #19, #22）と PR 番号が混在している。**#19 は Issue**（カルテ実装方式）で、実装は PR #21。`DATA_MODEL_DECISIONS.md`（PR #25）が #19 の成果物として挙げる `docs/customer_karte/README.md` は、PR #21 のブランチにある。

## 1. 対象 PR

| PR | ブランチ | ベース | 内容 | 主なファイル |
|---|---|---|---|---|
| #15 | `data/model-design-20261116` | main | データモデル設計 docs（Refs #13） | `docs/data_model/DATA_MODEL.md`、`ID_AND_DEDUP.md`、`PERMISSIONS.md`、`SALESFORCE_MIGRATION.md` |
| #16 | `ux/home-draft-20261117` | main | ホームUX 仕様/runbook/テスト計画（Refs #12） | `docs/home_ux/HOME_UX_SPEC.md` ほか4件 |
| #17 | `qa/synthetic-1000-20261116` | main | 合成1000件の検証 + #5〜#11 の依存マップ（Refs #14） | `docs/qa/PR_DEPENDENCY_MAP.md`、`tools/qa/*` 12件 |
| #18 | `ui/home-mock-20261117` | main | ホームのローカルモック（Refs #12） | `mock/crm_home/index.html`、`docs/ui_mock/*` 10件 |
| #20 | `ui/home-v2-20261117` | **#18 のブランチ** | ホームモック v2（積み重ね） | `mock/crm_home_v2/*`、`docs/ui_mock_v2/*` |
| #21 | `ui/customer-karte-20261117` | main | 顧客カルテのローカル試作と実装方式（Refs #19, #12, #13） | `docs/customer_karte/*`、`mock/customer_karte/*` 8件 |
| #23 | `impl/feasibility-20261117` | main | 実装可否調査(READ-ONLY)・サンドボックス環境計画 | `docs/impl/FEASIBILITY_READONLY.md`、`docs/impl/ENV_PLAN.md` |
| #24 | `impl/provisioning-20261117` | main | ガード付き Lists プロビジョニング（既定ドライラン、デモサイト拒否） | `tools/provision/*`、`docs/impl/PROVISIONING_RUNBOOK.md` |
| #25 | `impl/data-decisions-20261117` | main | v1 データモデル決定、Lists スキーマ、合成シード | `provisioning/schema/lists.json`、`tools/seed/*`、`docs/impl/DATA_MODEL_DECISIONS.md` |
| 本PR | `impl/e2e-plan-20261117` | main | E2E 計画・条件・本マップ・参照チェッカー | `docs/impl/E2E_SANDBOX_TEST_PLAN.md` ほか |

メモ（スタック #5〜#11。詳細は PR #17 の `docs/qa/PR_DEPENDENCY_MAP.md`）: #5 は独立、#6 がスタックの根、#7・#8 は #6 に、#9 は main 宛てだが #6/#7 を含み、#10・#11 は #7 に積み重なる（Issue #4 系）。**本書の対象 PR とはファイルの重なりが無い**（下記の実測は対象PRのみ。#5〜#11 の相互関係は #17 の文書を参照し、本書では再検証しない）。

### 1.1 ファイル所有表（チェッカーが各行のパスが当該ブランチに存在することを検証する）

| PR | パス | 役割 |
|---|---|---|
| #15 | `docs/data_model/DATA_MODEL.md` | Q1-Q17 の元 |
| #15 | `docs/data_model/ID_AND_DEDUP.md` | ID・名寄せ設計 |
| #15 | `docs/data_model/PERMISSIONS.md` | 権限設計 |
| #16 | `docs/home_ux/HOME_UX_SPEC.md` | ホームUX仕様 |
| #16 | `docs/home_ux/HOME_UX_TEST_PLAN.md` | ホームUXテスト計画 |
| #17 | `docs/qa/PR_DEPENDENCY_MAP.md` | #5〜#11 の依存マップ |
| #17 | `tools/qa/gen_synthetic.py` | 既存5List用の合成1000件生成（別系統） |
| #18 | `mock/crm_home/index.html` | ホームモック |
| #20 | `mock/crm_home_v2/index.html` | ホームモック v2 |
| #21 | `docs/customer_karte/IMPLEMENTATION_OPTIONS.md` | カルテ実装方式 |
| #21 | `mock/customer_karte/index.html` | カルテ試作 |
| #23 | `docs/impl/FEASIBILITY_READONLY.md` | 実装可否調査 |
| #23 | `docs/impl/ENV_PLAN.md` | サンドボックス計画・承認チェックリスト |
| #24 | `docs/impl/PROVISIONING_RUNBOOK.md` | プロビジョニング手順 |
| #24 | `tools/provision/provision.py` | 計画生成・ガード |
| #24 | `tools/provision/Invoke-Provision.ps1` | 実行（PnP.PowerShell） |
| #24 | `tools/provision/allowed_sites.txt` | 許可リスト（プレースホルダ） |
| #25 | `provisioning/schema/lists.json` | Lists スキーマ（3 List） |
| #25 | `tools/seed/gen_seed.py` | 合成シード生成 |
| #25 | `tools/seed/test_seed.py` | シード・スキーマのテスト |
| #25 | `docs/impl/DATA_MODEL_DECISIONS.md` | v1 決定事項 |
| #25 | `provisioning/sample/customers.csv` | 同梱サンプル |

## 2. 依存グラフ

実線は「内容として必要」、点線は「参照・整合のみ（マージ順に強制力なし）」。

```
main (b249d03: 全PRの分岐元)
 |
 |-- #15 データモデル docs ......... (参照) .....> #25 決定事項が #15 を根拠として引用
 |        '..................... (参照) .....> #21 カルテが #15/#16 を引用
 |-- #16 ホームUX docs ............. (参照) .....> #21
 |-- #17 QA/#5-#11依存マップ (独立)
 |-- #18 ホームモック
 |     '-- #20 ホームモックv2 (ベース=#18。#20 は #18 の最新コミット 68cdd16 を未取込)
 |-- #21 カルテ試作
 |
 |-- #23 実装可否 + ENV_PLAN (承認ゲートとガードレール要件を定義)
 |     '-- #24 プロビジョニング (ENV_PLAN §5 の要件を実装。ENV_PLAN は #24 を参照)
 |            '-- (入力) provisioning/schema/lists.json  <-- #25 が提供
 |-- #25 決定事項 + スキーマ + シード
 |            '-- (検証) #24 の provision.py でスキーマ検証済み(SEED_TEST_EVIDENCE.md)
 |
 '-- 本PR E2E計画 (#23 + #24 + #25 を参照。実機実施はすべての承認ゲート後)
```

結合関係の要点
- **#24 ⇄ #25**: 実行にはどちらも必要。#24 の runbook はスキーマの旧パス `provision/schema/lists.json` を書いており、実ファイルは `provisioning/schema/lists.json`（#25）。マージ後も runbook の修正が必要。
- **#23 → #24**: ENV_PLAN §5 のガードレール（許可リスト、拒否リスト、ドライラン既定、承認参照）を #24 が実装している。#24 の `allowed_sites.txt` は `<tenant>` プレースホルダのまま（承認後に差し替え）。
- **#15 → #25**: `DATA_MODEL_DECISIONS.md` は #15 の `docs/data_model/*` を根拠にし、Q1-Q17 番号を使う。#15 のマージ後に番号の突合せが必要（#25 §8 に記載）。
- **#18 → #20**: #20 は #18 のブランチにスタック。

## 3. 競合の確認（`git`で実測）

| 調査 | 結果 |
|---|---|
| 全PR（#15,#16,#17,#18,#21,#23,#24,#25）の `git diff --name-only origin/main...origin/<branch>` の相互の重複ファイル | **0件**（各PRが別ディレクトリ/別ファイル。#25 だけがルートの `.gitignore` を変更し、#24 の `tools/provision/.gitignore` は別ファイル） |
| #20 のベース（#18）との関係 | #20 は #18 の古い2コミットを含み、**最新の 68cdd16 を含まない**（`merge-base --is-ancestor` は偽）。`mock/crm_home/*` は #20 では変更されないため、3-way の合成は衝突しない |
| `git merge-tree --write-tree` の全組合せ（#15,#16,#17,#18,#20,#21,#23,#24,#25 の36組） | **衝突 0** |
| 分岐元 | 全ブランチが main の `b249d03` から分岐 |

結論: **ファイル衝突は無い。順序が問題になるのは「内容の整合」と「スタック」の2点だけ**。

## 4. 推奨マージ順

各PRは単独でも衝突しない。以下は**内容の整合**を保つための推奨。マージはPOの承認で行う（本PRはマージしない）。

| 順 | PR | 理由 |
|---|---|---|
| 1 | #15 | #25 と #21 が根拠として引用する設計docs。先に入れると引用先が main に存在する |
| 2 | #16 | #21 が引用。独立でもよい |
| 3 | #23 | 承認ゲートとガードレール要件の定義。#24/#25/本PR の前提文書 |
| 4 | #25 | スキーマと決定事項。#24 の入力 |
| 5 | #24 | ツール。#25 のスキーマパスを runbook で参照（旧パスの修正を同時に行うのが望ましい） |
| 6 | 本PR | #23〜#25 のファイルを参照する計画。チェッカーは main に3件が入った後は全て main 上で検証できる |
| 7 | #17 | 独立（QA。#5〜#11 の依存マップ）。いつでも可 |
| 8 | #18 → #20 | #20 は #18 にスタック。#18 を先にマージ。#18 を squash/rebase でマージすると #20 に重複コミットが出るため、**#20 のベースを main へ付け替える**か、マージコミット方式を使う |
| 9 | #21 | カルテ試作。#15/#16 の後が望ましい |

注意
- #24 と #25 は**どちらかだけでは E2E に使えない**（スキーマとツールが別PR）。#23/#24/#25 は同時期にマージする。
- 本PRのチェッカーは、参照先ブランチが未マージの間は `origin/<branch>` を、マージ後は `origin/main` を参照できるようにしてあり、未取得ならスキップする。
- 未マージの間に使うコードは、実施記録に SHA を固定すること（`E2E_SANDBOX_TEST_PLAN.md` EG7）。

## 5. 同意・承認が必要な操作（実行前にブロックされるもの）

承認者は PO（本プロジェクトの意思決定者）。「管理者」はテナント/SharePoint管理者（実在のロールは未確認: `FEASIBILITY_READONLY.md` F2/Q8）。M365 コネクタは `Sites.Read.All` のみで、サイト・List の作成/変更は**できない**（`FEASIBILITY_READONLY.md` F3）。コネクタの権限拡大は求めない。

| # | 操作 | 承認者 | 実施者 | 定義元 | 状態（BLOCKED until） |
|---|---|---|---|---|---|
| A0 | 11/17 デモ完了の確認 | 担当者/PO | PO | PR #23 `ENV_PLAN.md` §9（G1） | BLOCKED（未取得）。これが取れるまで A2 以降は不可 |
| A1 | Q1〜Q9 の管理センター確認（読み取り） | PO が依頼 | 管理者 | PR #23 `FEASIBILITY_READONLY.md` §2 | BLOCKED until: 管理者が結果を Issue #22 に記録 |
| A2 | サンドボックスサイト作成 | PO（URL・種類・所有者）＋サイト作成権限のある管理者 | 管理者 | PR #23 `ENV_PLAN.md` §2, §9, §10 | BLOCKED until: **A0（11/17デモ完了確認）**、A1(Q6) 確認、ENV_PLAN §9 の承認、URL衝突確認 |
| A3 | 外部共有・ゲスト招待 | PO | 管理者 | PR #23 `ENV_PLAN.md` §1, §3 | **実施しない**（サイト単位でオフ。許可されない前提）。変更する場合は別承認 |
| A4 | PnP.PowerShell の導入（開発者端末。現状は未導入 F5） | PO | 開発者 | PR #23 `ENV_PLAN.md` §5-8、PR #24 `PROVISIONING_RUNBOOK.md` | BLOCKED until: A2 完了、PO承認 |
| A5 | （PnP.PowerShell 経路を選ぶ場合のみ）Entra アプリ登録と、PnP.PowerShell 用の**委任権限の管理者同意**（`-ClientId`） | PO ＋ 同意できる管理者（誰が同意するかは未確認） | 管理者 | PR #24 `PROVISIONING_RUNBOOK.md` Prerequisites、PR #23 `ENV_PLAN.md` §11 | BLOCKED until: 同意者の確定、A4。`ENV_PLAN.md` §11 は同意不要の見込みの手動UI作成を第一候補とする（その場合 A4/A5/A9 は不要になり、プロビジョニングは手作業。ツール経路の検証は別途）。方式の選択はPO |
| A6 | 許可リストへの実サイトURL追加（`<tenant>` 置換。確定URLは `ENV_PLAN.md` §0。PO最終承認の**後**のみ。綴り `nojima` 注意） | PO＋レビュアー | 開発者 | PR #24 `PROVISIONING_RUNBOOK.md` 手順2、`tools/provision/allowed_sites.txt` | BLOCKED until: A2 完了。デモサイトは許可不可（コードで拒否） |
| A7 | テスト用アカウントの作成・サンドボックス権限付与（所有者/メンバー/閲覧者/権限なし） | PO（氏名承認、人数最小） | 管理者 | PR #23 `ENV_PLAN.md` §3, §6, §9 | BLOCKED until: A2。デモサイト非到達のアカウント構成が未決（ENV_PLAN §6） |
| A8 | ライセンスの割当・変更、Power Apps トライアル登録、テナント設定の変更 | **PO必須**（承認なしで実行しない） | 管理者 | PR #23 `ENV_PLAN.md` §9、`FEASIBILITY_READONLY.md` §6-0 | S1（標準Lists）では**不要**。BLOCKED until: S2 を行う判断と Q2〜Q4 確認 |
| A9 | プロビジョニング実行（`-Execute`） | PO: `PO-APPROVED:#22-issuecomment-<id>` の承認参照 | 開発者/所有者 | PR #24 `PROVISIONING_RUNBOOK.md` 手順5 | BLOCKED until: A2, A4, A5, A6, A7（実行アカウント）。PR #24/#25 のマージまたは SHA 固定 |
| A10 | 冪等性の再実行 | 同上（同じ承認参照の範囲） | 開発者/所有者 | PR #24 `PROVISIONING_RUNBOOK.md` 手順6 | BLOCKED until: A9 成功 |
| A11 | シード投入（合成データ） | PO（投入方法の承認） | 所有者 | 本PR `E2E_SANDBOX_TEST_PLAN.md` §4。生成器は PR #25 `tools/seed/gen_seed.py` | **BLOCKED（ツール不在）**: SharePoint への投入ツールは PR #23〜#25 に無い。ローダー新設は別PR・別承認 |
| A12 | ロールグループ変更・List別の固有権限（継承分離）・アイテム単位権限 | PO決定（P3）＋別Issue・別承認 | 所有者/管理者 | PR #25 `DATA_MODEL_DECISIONS.md` §4.1 P3, §6、PR #23 `ENV_PLAN.md` §3 | **BLOCKED**: PO決定 P3 と、継承分離を行うツールが未整備 |
| A13 | デモサイトの基準値確認（件数・権限の閲覧のみ） | PO | 管理者 | PR #23 `ENV_PLAN.md` §6 | BLOCKED until: PO承認。閲覧のみ（変更なし） |
| A14 | 撤去（サイト削除、完全削除） | PO（期限と承認者） | 管理者 | PR #23 `ENV_PLAN.md` §7 | BLOCKED until: 検証完了または期限。完全削除はPO承認後 |
| A15 | 実顧客データの投入 | PO決定 Q10, Q13, Q1/Q5, P3, P4 | - | PR #25 `DATA_MODEL_DECISIONS.md` §4.1 | **禁止**（合成データのみ）。別Issueで要件確定後 |
| A16 | 本番（既存「顧客」List）への新規列追加・デモ/本番サイトへの適用 | PO＋別Issue・別承認 | - | PR #25 `DATA_MODEL_DECISIONS.md` §3 | **禁止**（デモ/本番への適用はツールが拒否。別計画） |
| A17 | SPFx アプリカタログ配備、Power Platform 環境設定、Purview/DLP（Q5, Q3, Q9） | PO＋各管理者 | 管理者 | PR #23 `FEASIBILITY_READONLY.md` §2, §5 | 範囲外（S3/S2）。BLOCKED until: 段階S1の結果 |
| A18 | 本書の3文書・PRのマージ | PO | PO | 本PR | BLOCKED until: PO のレビュー。**本PRはマージしない** |

状態の読み方: BLOCKED until に挙げた条件がすべて満たされるまで、その行の操作は実行しない。条件の連鎖は A0 → A1 → A2 → (A4, A5, A6, A7) → A9 → A10 → A11（ツール待ち） → 検証。

## 6. 実施に必要な最小の承認セット（S1）

1. PO: A2, A6, A7, A9, A11（方式）、A14（期限）、A4（導入）。
2. 管理者: A1, A2, A5, A7, A14。
3. 開発者: A4, A6, A9, A10。
ライセンス確認の記録（EG12。S1 開始の前提）は必要だが、A8（ライセンス割当・変更/Power Apps）、A12（List別権限）、A17 は S1 では不要または別承認。

## 7. 未確認事項（本書では推測で確定しない）
- A5 で誰が管理者同意を付与できるか（Entra のロール）。
- 検証用アカウントをデモサイトに到達させない構成が可能か（ENV_PLAN §6 の検討事項）。
- PowerShell 側のガードは構文確認のみで、実行は未検証（`PROVISIONING_RUNBOOK.md` Known limits）。
