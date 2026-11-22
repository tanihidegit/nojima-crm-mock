# Issue #60 DoD / 11/27 GO・NO-GO 証跡対応表（Evidence Matrix）

- **対象**: Issue #60（11/30限定利用MVP）の DoD、および 11/27 PO 最終 GO/NO-GO に必要な証跡
- **記録日**: 2026-11-22
- **基準**: `origin/main` = `c913ac8` と Issue #60 のコメント（〜2026-11-22 の独立QA記録）。初版は `8f65703`（#74 merge 時点）基準。
- **更新（PO決定 2026-11-22）**: カルテUI の方式は「標準のリストWebパーツ版（公開済み「顧客カルテ（検証用）.aspx」）」を MVP とする。Site Assets の `.html` 方式は、SharePoint が隔離 iframe（`origin=null`）で表示するため REST 接続不可と実機確認済み（Issue #60 issuecomment-7072230243）のため **MVP 対象外（方式変更）**。該当行（1-d / 1-e / 4 章の該当項目）を置換した。
- **安全境界**: 合成データのみ・承認済み sandbox（`nojima-crm-sandbox`）のみ・旧デモ（`nojima-crm-mock`）は READ-ONLY
- **位置づけ**: [GO_NOGO_1127.md](../go_nogo/GO_NOGO_1127.md)（2026-11-18 時点の判定基準・PO決定事項11件）を**置き換えない**。同書の項目に「いま証跡があるか」を突き合わせた現況表。判定しきい値・PO決定事項の中身は同書を正とする。
- **ルール**: 証跡が無いものを PASS にしない。「やっていない」と「確認できていない」は別に書く。

## 凡例

| 現状 | 意味 |
|---|---|
| **PASS** | 証跡（Issue コメント / main の doc・テスト）で確認済み。範囲は「根拠」欄に限る |
| **UNVERIFIED** | 実施の主張はあるが独立確認がない、または未確認 |
| **未着手** | 実施記録が見つからない |
| **人の作業待ち** | 手順・ツールは揃っているが、PO / 管理者の操作・決裁が前提 |

| 担当区分 | 意味 |
|---|---|
| **AI可** | 資格情報なし・PO決裁なしで AI が docs / 既存ツールの範囲で実施できる |
| **PO必須** | PO の判断・承認（Issue #22 / #60 への明示コメント）が必要 |
| **資格情報必須** | テナント管理者・sandbox 所有者のサインインや権限が必要（AI は不可） |

---

## 1. Issue #60 DoD 別 対応表

DoD（Issue #60 本文。①の「カルテ」は PO決定 2026-11-22 により、標準Webパーツ版の「顧客カルテ（検証用）.aspx」と読み替える。確認項目は [STANDARD_WEBPART_KARTE_QA.md](../qa/STANDARD_WEBPART_KARTE_QA.md)）:
①実Listsの合成データで「顧客検索→カルテ→物件・工事履歴」が E2E PASS ／ ②旧CRM機能の統合計画と対応表が GitHub に残る ／ ③デモ環境無変更 ／ ④実データ未投入 ／ ⑤未検証項目と GO 条件の明記

| # | DoD 項目 | 証跡の所在 | 現状 | 不足している証跡 | 誰が何をすれば埋まるか |
|---|---|---|---|---|---|
| 1-a | 実Listsのデータ整合（C1001→物件 B0001＋工事 W00001/W00002、C1002→物件 B0002＋工事0件、全行「(架空)」） | Issue #60 コメント（2026-11-22 独立QA / Claude in Chrome・READ-ONLY）。同旨が 2026-11-19 の下書きQAと 2026-11-22 の公開後QAにもある | **PASS**（データ。標準3Listsの Web パーツ構成での確認） | 画面証跡は作業端末のローカル保存のみ。`docs/qa/screenshots/02a〜05` は Issue コメントに名前があるが **main には無い**。Lane B（Antigravity）の独立再確認は自宅PCのChrome接続不可で **UNVERIFIED のまま** | AI可: 証跡を docs に取り込む PR（画像の取り扱いは PO 確認）。資格情報必須: Lane B 再実行（`chrome://inspect/#remote-debugging` の許可は PO / 自宅PC操作） |
| 1-b | 公開ページ「顧客カルテ（検証用）.aspx」の公開状態 | Issue #60 コメント（2026-11-22: 発行日 26/11/22、下書きバッジなし） | **PASS**（公開されている事実）。**誰がいつ公開を決裁したかは未記録** | 公開の PO 承認記録（Issue #22 / #60 への明示コメント）。公開者の特定 | PO必須: 公開を追認するか、取り下げるかを Issue に記録 |
| 1-c | 顧客**検索**（標準リストの検索・フィルター・ビューで確認する。MVP方式変更後も項目自体は有効） | 標準リストの検索・フィルタは QA 記録に操作ログなし。ビュー（顧客検索）適用は「DEFER」と記録（2026-11-19） | **UNVERIFIED** | 「C1001 等で検索 → 絞り込み」の実機結果 | 資格情報必須: sandbox でビュー適用後に確認（`provisioning/views/` は main にある）。PO が MVP 必須外とするならその旨を記録（PO必須） |
| 1-d | ~~顧客選択→カルテ連動 UI、選択解除→全件表示（Site Assets 配置版）~~ → **MVP対象外（方式変更）** | Issue #60 issuecomment-7072230243（2026-11-22 実機: `index.html?datasource=sp` は `origin=null` / `inIframe=true` で REST 接続不可、顧客一覧 0 件、自己診断は未実行）。決定: PO決定 2026-11-22 | **MVP対象外（方式変更）**。Site Assets 版の選択・選択解除・自己診断は「実施不能」と確認済み（PASS でも UNVERIFIED でもなく、方式上成立しない）。標準Webパーツ版の選択解除の挙動は 2026-11-19 / 11-21 の同一セッション内 PASS 記載のみで、2026-11-22 の独立QAでは操作対象が無く UNVERIFIED のまま | **代替の受入基準案**（案・PO承認待ち）: 標準Webパーツ版で [STANDARD_WEBPART_KARTE_QA.md](../qa/STANDARD_WEBPART_KARTE_QA.md) の A〜F を確認し、結果を Issue #60 に記録する。顧客連動なし（選択絞り込みなし）はビュー/フィルター/検索で代替（同書 G 章） | 資格情報必須ではなく通常の閲覧権限で実施可（sandbox の READ-ONLY 確認）。PO必須: 代替基準案の承認 |
| 1-e | ~~「未選択＝全件表示」の運用許容~~ → 標準Webパーツ版での**顧客連動なし**の運用許容 | Issue #60 コメント（2026-11-19/11-22）で「PO判断」として提示。PO決定 2026-11-22 で標準Webパーツ版を MVP とした | **人の作業待ち**（方式は決定済み。標準Webパーツ版は顧客選択での連動絞り込みを持たない前提で、ビュー/フィルター/検索による運用を許容するかの明示記録が無い） | 運用許容の PO 記録（同書 G 章の運用案への可否） | PO必須: 許容 / 不許容を Issue に記録 |
| 1-f | 実機E2E V1〜V24 の実施記録 | `docs/verify/blank_results.json` / `docs/e2e/blank_results.json` は main 上で **全項目 NOT_RUN（空テンプレート）**。実施済みの記録は無い | **未着手**（V15/V16 相当のみ標準ページで部分的に観察。V1〜V24 の記録形式では未記入） | `tools/e2e_record/record.py` で検証可能な記入済み結果 JSON | 資格情報必須＋PO必須: 実施者が `docs/qa/sandbox/SANDBOX_QA_RUNBOOK.md` に沿って記入。AI可: 記入済み JSON の検証・整形 |
| 2 | 旧5 Lists ↔ 新3 Lists マッピング・統合方式比較 | main: `docs/mapping/`（#62）、`tools/mapping/`（テストは #62 時点で 20 件と記録） | **PASS**（文書とオフライン変換チェックが main にある） | マッピングに関する PO 決定（GO_NOGO の No.1〜6）の承認記録。**2026-11-22 更新**: 台帳 #1〜#8 は PO 確定済み、MIGRATION_SEED_SPEC §10 A〜F も推奨案で確定（Issue #60 コメント）。#6 は「売上計上日と CompletedOn は別項目」へ変更（会計責任者確認は不要）。`SalesRecordedOn` 相当列の追加は未承認（`lists.json`=HIGH、別PR・提案、独立レビューと初回live前のPO/管理者承認が必要）。`tools/mapping` の売上計上日検査の見直しは別PR（HIGH） | PO必須: 確定内容の Issue #22 への転記、`SalesRecordedOn` 列追加の承認（#11 と同時を推奨）（下表 2 章 参照） |
| 3 | 旧CRM（商談・契約・ToDo・ダッシュボード）READ-ONLY 連携の設計 | main: `docs/legacy_link/`（#65）、`tools/legacy_link/`（16 テストと記録） | **PASS**（設計・オフライン DTO まで）。**実画面への接続は未着手** | 実機での READ-ONLY パネル表示。PO決定（No.7〜9）の承認記録 | PO必須: No.7〜9 の決裁。AI可: 決裁後の実装計画整理（実画面接続は資格情報必須） |
| 4 | デモ環境（`nojima-crm-mock`）無変更 | Issue #60 / QA コメントに「旧デモ変更なし」の自己申告。main: `tools/sandbox_client/`（allowlist で旧デモを拒否）。`docs/realclient/ACCESS_CHECKLIST.md` EG10 | **UNVERIFIED**（コード上の防止と自己申告のみ。件数 5/6/4/4/5・権限グループ・更新日時の**事前/事後の記録が見つからない**） | デモサイトの件数・更新日時・権限の基準値と現在値の比較記録 | 資格情報必須: 管理者が READ-ONLY で件数・更新日時を確認し Issue に記録（EG10）。AI可: 記録テンプレートの用意 |
| 5 | 実データ未投入 | QA 記録: 確認した全行に「(架空)」表記（2026-11-22）。main: `data/*.csv` は架空、`tools/dq/`（#36）に PII パターン検知 | **PASS（確認した行の範囲）**。Lists 全件の網羅確認は未実施。Graph による 53 行 seed の live 実行記録は無い（`ACCESS_CHECKLIST.md` は全項目「未実施・未確認」） | Lists 全行が合成データであることの全件確認。実データ移行は「未承認」のまま | 資格情報必須: 全件確認（管理者）。PO必須: 実データ移行はこれまで通り別途明示 GO まで投入禁止 |
| 6 | 未検証項目と GO 条件の明記 | main: `docs/go_nogo/GO_NOGO_1127.md`（#66）、本表 | **PASS（存在）／要更新**。同書の PR 状況表は 2026-11-18 時点で、現在は merge 済みの PR が open として並んでいる | 本表は現況。同書の古い状況表の更新は未実施 | AI可: 同書の状況表を現況に更新する docs PR（別PR） |

> 方針変更の影響（2 回目・2026-11-22）: カルテUI は標準Webパーツ版を MVP とし、Site Assets `.html` 方式は MVP 対象外。1-d の旧受入基準（カルテUI の選択・選択解除・自己診断 7 項目）は置換済み。旧基準の達成を待つ必要は無い。
>
> 方針変更の影響: SPFx は管理者承認が必要なため停止し、**標準 Lists＋標準ページ**を MVP 路線にした（Issue #60、2026-11-19）。GO_NOGO_1127.md のしきい値（V1〜V24 のうち 20 以上 PASS 等）は元の路線で書かれており、標準ページ路線でそのまま適用するか、PO が MVP 必須の絞り込みを決めるかは **PO必須** の論点。

---

## 2. 11/27 GO/NO-GO 判定に必要な証跡（GO_NOGO_1127.md §2.1 のしきい値ごと）

| 判定領域 | しきい値（同書） | 証跡の所在（main / ツール） | 現状 | 不足している証跡 | 誰が何をすれば埋まるか |
|---|---|---|---|---|---|
| E2E | V1〜V24 のうち 20 以上 PASS、V1〜V14 は 100% | `docs/verify/`・`docs/qa/sandbox/SANDBOX_QA_RUNBOOK.md`、`tools/e2e_record/record.py validate` | **未着手**（結果 JSON は空テンプレート） | 記入済み結果 JSON | 資格情報必須＋PO必須（1-f 参照） |
| 一意制約 | CustomerId / PropertyId / WorkId の重複登録拒否 100% | `docs/verify/SANDBOX_VERIFICATION_PLAN.md`（索引→一意の順、5000 件閾値） | **未着手** | 重複登録が拒否された実機キャプチャ | 資格情報必須（sandbox 所有者） |
| アクセス制御 | Owner / Staff / ReadOnly の 3 区分が全 PASS、外部共有リンク無効 | 同計画書 | **未着手** | 3 アカウントでの実機確認 | 資格情報必須＋PO必須（権限変更は PO の明示承認） |
| バックアップ復元 | ごみ箱からの復元成功 100% | 同計画書 | **未着手** | 復元ログ | 資格情報必須 |
| 監査ログ | `tools/verify/audit_verifier.py` が exit 0 | main: `tools/verify/`。入力となる live 実行ログは存在しない | **未着手**（検証ツールのみ。live 実行が無いため検証対象が無い） | live 実行ログ（JSONL）とその検証出力 | 資格情報必須＋PO必須（初回 live 実行は PO の GO が前提） |
| スキーマ整合 | `tools/schema_diff/schema_diff.py` が exit 0 | main: `tools/schema_diff/`、`docs/schema_diff/` | **人の作業待ち**（ツールは main にある。実機スナップショットを取得した記録が無い） | `evidence/snapshots/actual_schema.json` 相当の READ-ONLY スナップショットと差分レポート | 資格情報必須: 管理者がスナップショット取得。AI可: 取得後の差分実行・結果の docs 化 |
| 未解決 HIGH 指摘 | 0 件 | Issue #57（sandbox_client 後続改善、OPEN）。#73 / #74 は main に merge 済み | **UNVERIFIED**（#57 の残 MINOR・未解決指摘の棚卸し記録が無い） | open HIGH 指摘の一覧と「0 件」の確認 | AI可: Issue / PR を棚卸しして docs 化。PO必須: 残件の許容判断 |
| 旧環境保全 | 件数 5/6/4/4/5 とスキーマが不変 | DoD 4 に同じ | **UNVERIFIED** | DoD 4 に同じ | 資格情報必須（管理者） |
| PO 決定事項 | 全 11 項目クローズ | `GO_NOGO_1127.md` §2.2（11 項目の推奨案） | **人の作業待ち**（Issue #22 / #60 に 11 項目の承認記録が見つからない） | 項目ごとの承認コメント | PO必須: 11 項目を承認 / 修正。AI可: 承認コメントを書きやすい決裁用の一覧化（open PR #44 の PO 決定パケットも参照。再実装しない） |
| 実データ移行 | 未承認のまま投入しない | `docs/mapping/LEGACY_TO_V1_MAPPING.md` 第10章チェックリスト | **未着手**（今回の範囲外。投入は禁止のまま） | 11/30 利用結果を踏まえた PO の明示 GO | PO必須 |

---

## 3. 関連 PR・CI の現況（再実装しない既存成果）

| 対象 | 状態（2026-11-22 時点、gh で確認） | 本表との関係 |
|---|---|---|
| main の CI workflow | **未配備**（`.github/workflows` は main に無い） | DoD の証跡としては各 PR の手元テスト結果とコメントに依存 |
| #72 `ci/offline-runner-on-main` | open（CI を main に載せる PR） | merge 判断は PO / CTO（本タスクは触らない） |
| #71 Orca 自律運用方針 | open（PO / CTO 確認待ち） | 例外承認の運用ルール。証跡の取り方の前提 |
| #44 PO 決定パケット | open・draft | PO決定事項の決裁資料。重複作成しない |
| #53 / #47 / #54 | open・draft（`realclient` 系） | #53 は superseded。live 経路は `tools/sandbox_client/run_sandbox.py` のみ（`docs/realclient/ACCESS_CHECKLIST.md`） |
| #76 RunLock docs | open | `docs/realclient/` の追記。証跡の欠落ではない |

---

## 4. 次に埋めるべき順（人の作業が先行する）

1. **PO**: 公開ページの追認 / 顧客連動なし運用の許容と標準Webパーツ版の代替受入基準案の承認（1-b, 1-d, 1-e）、PO 決定事項 11 件（2 章）。
2. **sandbox 所有者 / 管理者（資格情報必須）**: ~~カルテUI 配置と自己診断（1-d）~~（MVP対象外。方式変更）、スキーマのスナップショット取得（2 章）、旧デモの件数・更新日時の記録（DoD 4）。
3. **AI**: 上記の記録が Issue に出た時点で、本表の現状欄を更新する docs PR。`GO_NOGO_1127.md` の PR 状況表の更新（DoD 6）。

> 本表は「今ある証跡」だけを根拠にしている。実施主体が確認していないものを PASS に格上げしない。状態が変わった行は、根拠となる Issue コメント / PR 番号を添えて更新すること。
