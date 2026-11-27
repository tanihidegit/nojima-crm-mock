# Issue #60 DoD / 11/27 GO・NO-GO 証跡対応表（Evidence Matrix）

- **対象**: Issue #60（11/30限定利用MVP）の DoD、および 11/27 PO 最終 GO/NO-GO に必要な証跡
- **記録日**: 2026-11-22
- **更新（2026-11-25）**: 実機検証結果（30件投入・E2E 4/4・ボード2本 30件・ダッシュボード下書き v0.1）を **§0-A** に追記。以下は履歴。
- **基準（2026-11-24 更新）**: `origin/main` = `cb22bca`（#96 merge 時点）。以下の旧基準は履歴。
- **旧基準**: `origin/main` = `6d21d73`（#89 merge 時点）と Issue #60 のコメント（〜2026-11-22 の記録）。初版は `8f65703`（#74 merge 時点）基準、2回目更新は `c913ac8` 基準。
- **更新（2026-11-22・3回目）**: PO決定 #1〜#9 確定、MVP は標準Webパーツ版、#73/#74/#83/#84/#85/#86/#87/#88/#89 が main に merge 済みであることを反映。`SalesRecordedOn`（WorkHistory）と `RunId`（3 List）は `provisioning/schema/lists.json` に**定義済み（#89）だが実機未適用**。残作業の担当・期限は [CRITICAL_PATH_1127.md](CRITICAL_PATH_1127.md) に分離した。
- **更新（PO決定 2026-11-22）**: カルテUI の方式は「標準のリストWebパーツ版（公開済み「顧客カルテ（検証用）.aspx」）」を MVP とする。Site Assets の `.html` 方式は、SharePoint が隔離 iframe（`origin=null`）で表示するため REST 接続不可と実機確認済み（Issue #60 issuecomment-7072230243）のため **MVP 対象外（方式変更）**。該当行（1-d / 1-e / 4 章の該当項目）を置換した。
- **更新（PO決定 2026-11-22・最小路線）**: 11/30 の GO 必須項目は live なしの最小路線（標準Webパーツ版 QA A〜F・旧デモ無変更・未解決 HIGH の棚卸し・PO決定）に絞られ、V1〜V24 等の live 系は限定利用後（[GO_NOGO_1127.md](../go_nogo/GO_NOGO_1127.md) §2.1・§2.1-B、[Issue #60 コメント](https://github.com/tanihidegit/nojima-crm-mock/issues/60#issuecomment-7075615112)）。本表の live 系の行が「未着手」「人の作業待ち」「承認待ち」でも、それだけでは NO-GO 要因ではない。
- **安全境界**: 合成データのみ・承認済み sandbox（`nojima-crm-sandbox`）のみ・旧デモ（`nojima-crm-mock`）は READ-ONLY
- **位置づけ**: [GO_NOGO_1127.md](../go_nogo/GO_NOGO_1127.md)（2026-11-18 時点の判定基準・PO決定事項11件）を**置き換えない**。同書の項目に「いま証跡があるか」を突き合わせた現況表。判定しきい値・PO決定事項の中身は同書を正とする。
- **ルール**: 証跡が無いものを PASS にしない。「やっていない」と「確認できていない」は別に書く。

## 凡例

| 現状 | 意味 |
|---|---|
| **PASS** | 証跡（Issue コメント / main の doc・テスト）で確認済み。範囲は「根拠」欄に限る |
| **UNVERIFIED** | 実施の主張はあるが独立確認がない、または未確認 |
| **未着手** | 実施記録が見つからない |
| **人の作業待ち** | 手順・ツールは揃っているが、PO / 管理者の操作が前提 |
| **承認待ち** | PO / 管理者の明示承認（Issue #22 / #60 へのコメント）が前提。承認されるまで実施しない |

| 担当区分 | 意味 |
|---|---|
| **AI可** | 資格情報なし・PO決裁なしで AI が docs / 既存ツールの範囲で実施できる |
| **PO必須** | PO の判断・承認（Issue #22 / #60 への明示コメント）が必要 |
| **資格情報必須** | テナント管理者・sandbox 所有者のサインインや権限が必要（AI は不可） |

## 0-B. 2026-11-25 追記: Issue #95 スキーマ拡張 第1弾（PR・HIGH・要独立レビュー）

| # | 項目 | 状況 | 根拠・範囲 |
|---|---|---|---|
| S1 | `lists.json` へ追加のみで 9 列（WorkHistory 8・CustomersV1 1。すべて任意・空欄既定） | **PR 提出（未マージ）**。独立レビュー未実施 | 既存列の指紋テスト（`tools/contract/tests`）。旧 main では新テストが失敗、新スキーマで全通過 |
| S2 | dry-run plan（`tools/provision`）の差分 | `add_field` 9・`set_index` 4・削除 0・既存ステップ無変更 | `tools/provision/test_provision.py` の `SalesforceRetirePhase1PlanTests` |
| S3 | 実機差分（schema_diff）の想定 | 旧スナップショットに対し `add_column` のみ（破壊的操作なし） | `tools/schema_diff/tests` |
| S4 | 実機適用 | **未実施**（#11 承認後・PO/管理者）。11/30 限定利用の対象外 | 本PRは定義のみ。`SalesRecordedOn`／`RunId` の実機適用と併せて検討（Issue #95） |

## 0-A. 2026-11-25 更新: 実機検証結果の反映（記録日 2026-11-25）

根拠: Orca 作業記録（アイテム 1・2・4・6・7。証跡あり・PO承認済み）。実施は PO / sandbox 所有者の手動UIと READ ONLY 確認。AI は SharePoint へ書込みしていない。**下の §0（11/24）・1〜4 章は履歴として残す。食い違う場合は本 0-A を優先する。**

| # | 項目 | 11/24 時点 | 2026-11-25 | 根拠・範囲 |
|---|---|---|---|---|
| V1 | サンドボックス3リスト（CustomersV1 / Properties / WorkHistory）への合成データ投入 | 2件ずつ（C1001/C1002 等） | **PASS**: 各 **30 件**投入済み、参照（Lookup）解決 **30/30** | アイテム 1。合成データのみ |
| V2 | E2E 実機確認（検索→詳細→工事履歴→物件、Lookup 全件解決）。対象 C1003・READ ONLY | UNVERIFIED（1-c 顧客検索・1-d 代替受入） | **PASS 4/4** | アイテム 6。範囲は C1003 の READ ONLY 確認。V1〜V24 全体の PASS ではない（下記「PASS にしないもの」） |
| V3 | 既存ボードビュー2本（顧客ステータス別ボード・工事状況別ボード） | PASS（OB1/見込み1 等の少数件） | **PASS（READ ONLY）**: 各ビュー **30 件カード**表示 | アイテム 7。既存ビュー維持・同名上書きなし |
| V4 | 役割別ダッシュボード下書き | 部分完了（タイトル『Page』・注記なし・セクション未分離） | **下書き v0.1 完成**: 3セクション・**未公開**・SharePoint V2 形式 | アイテム 7。公開は別承認のまま |
| V5 | 幹部承認用の版の整理 | — | **v3＝保持、v2＝ゴミ箱へ** | アイテム 2。ゴミ箱は復元可能な位置づけ（完全削除ではない） |
| V6 | 検証環境ホームページの CRM 化 | — | **下書き保存済み（未公開）** | アイテム 4。公開は別承認 |

### PASS にしないもの（11/25 時点でも変わらない）

- **U6 閲覧者権限の確認（ボードのドラッグ編集不可、E1/F2）**: 本日の記録に含まれない。**未了のうちは幹部に公開しない**。
- **U7 ページ公開・ホームページ公開**: 未公開。PO 個別承認が前提。
- **U5 Excel 雛形のアップロード**: 本日の記録に含まれない。11/24 の「未アップロード（人の作業待ち）」を維持（記録が出た時点で更新）。
- **1-f 実機E2E V1〜V24 全体、旧デモ無変更（DoD 4）**: 本日の記録に含まれない。UNVERIFIED／未着手のまま。
- **QA A〜F の公式記録（Issue #60 への転記）**: V2 は E2E 4/4 の記録であり、[STANDARD_WEBPART_KARTE_QA.md](../qa/STANDARD_WEBPART_KARTE_QA.md) A〜F の記録とは別。転記状況は別途確認する。

### 0-A-1. 2026-11-25 READ-ONLY 状況報告の反映

Issue #60 の [11/22 QA記録](https://github.com/tanihidegit/nojima-crm-mock/issues/60#issuecomment-7075626688) と [11/22 #80クローズ記録](https://github.com/tanihidegit/nojima-crm-mock/issues/60#issuecomment-7075854739) に照らし、上記の 0-A は次のとおり補足する。sandbox Shared Documents の配置状況は 2026-11-25 の READ-ONLY 報告によるもので、ここでは独立確認済みとは扱わない。

- **U5 Excel 雛形**: `CRM_役割別ダッシュボードv1_架空.xlsx` は sandbox の Shared Documents に配置済みとの報告あり。従前の「未アップロード」は更新する。ただしこの配置報告は独立確認されていないため **UNVERIFIED** とし、配置の PASS にはしない。ブラウザ版での計算・グラフ表示も未確認。
- **QA A〜D・E3/E4**: 11/22 の Issue #60 コメントに記録あり。A〜D の記録と E3（オーナー画面の新規ボタン表示）・E4（件数不変 PASS）を「未実施」としない。E3 は記録であり PASS 判定ではない。
- **QA 30件版 A〜F・E1/F**: 30件環境での A〜F 全項目再転記は未確認。E1/F（閲覧者権限・編集不可）の確認も未完了であり、幹部公開条件を PASS にしない。
- **Issue #80**: 2026-11-22 に CLOSED。コメントでは旧データ8項目の個別突合せは 11/30 後に実施と記録されているため、クローズ状態と個別突合せ完了を混同しない。

### 0-A-2. 2026-11-27 判定: CONDITIONAL-GO（PO承認・追記）

[FINAL_DECISION_1127.md](FINAL_DECISION_1127.md) のとおり、PO は 2026-11-27 に **CONDITIONAL-GO** を承認した。上の 0-A の各項目に次を追記する（元の記述・状態は変更しない）。

| 0-A 項目 | 2026-11-27 判定 |
|---|---|
| V1 30件投入・参照解決 30/30 | CONDITIONAL-GO / PASS のまま（条件なし） |
| V2 E2E 4/4（C1003） | CONDITIONAL-GO / PASS のまま（範囲は C1003・READ ONLY） |
| V3 ボード2本 30件 | CONDITIONAL-GO / PASS のまま |
| V4 ダッシュボード下書き v0.1 | CONDITIONAL-GO / 条件2 で許容（未公開のまま。公開は E1/F 完了後・別承認） |
| V5 版整理 | CONDITIONAL-GO / 条件なし |
| V6 ホームページ下書き | CONDITIONAL-GO / 条件2 で許容（未公開） |
| U6 閲覧者権限（E1/F） | CONDITIONAL-GO / **条件2 で許容（QA E1/F 実施中・Antigravity 並行）**。完了まで幹部公開なし |
| QA A〜F 公式記録 | CONDITIONAL-GO / 条件2（E1/F 実施中） |
| 旧環境保全・P5（旧デモ無変更） | CONDITIONAL-GO / **許容（PO記録）**: 顧客15件（+10件）の由来確認は許容（条件1・Issue #60 に記録済み。旧デモ環境固有の履歴） |
| ActivityLogs（Issue #95） | **11/30 スコープ外**（条件3）。schema は main 入り（#143）・実機適用は Issue #11 承認後 |
| 1-f 実機E2E V1〜V24・S4 実機適用 | 11/30 スコープ外（限定利用後・#11 承認後）。PASS にしない |

### 既存行への対応（追記のみ・元の記述は変更しない）

- 1-a（データ整合）: 2件→30件に拡大。参照解決 30/30 で PASS を補強（V1）。
- 1-c（顧客検索）: 検索→詳細の実機結果は V2（C1003、4/4）で取得。**UNVERIFIED → PASS（C1003・READ ONLY の範囲）**。他条件の検索は未確認。
- U1・U2（ボード2本）: 30件規模でも PASS（V3）。
- U4（ダッシュボード下書き）: 部分完了 → 下書き v0.1 完成・未公開（V4）。ただし U4 備考にある「WebパーツのビューがボードかはUI上未確認」の個別再確認は本日記録に含まれない。

---

## 0. 2026-11-24 更新: 実機状況の反映（main = `cb22bca`）

根拠: Issue #60 コメント「ボードビュー適用 進捗／完了（2026-11-24）」「ダッシュボード適用 進捗と引継ぎ（2026-11-24）」。実施者は PO（sandbox 所有者）の手動UI。AI は SharePoint へ書込みしていない。

| # | 項目 | 現状 | 根拠・備考 |
|---|---|---|---|
| U1 | 顧客V1『顧客ステータス別ボード』 | **PASS** | OB(1)/見込み(1)、他列0。既存ビュー維持・同名上書きなし |
| U2 | 工事履歴『工事状況別ボード』 | **PASS** | 計画(1)/施工中(0)/完成引渡済(1)。既存ビュー維持・同名上書きなし |
| U3 | カルテのデータ紐付け（C1001/C1002・B0001/B0002・W00001/W00002） | **PASS** | 1-a と同旨。合成データのみ |
| U4 | ダッシュボードページ下書き | **部分完了・要PO手仕上げ** | 3つのListWebパーツ（顧客V1・工事履歴・物件）を縦積みで配置。タイトル『Page』のまま（未入力）、WebパーツのビューがボードかはUI上未確認、セクション未分離、注記テキスト未追加。手順は [FINAL_SETUP_STEPS_FOR_PO.md](../dashboard/FINAL_SETUP_STEPS_FOR_PO.md) |
| U5 | Excel雛形のアップロード | **未アップロード（人の作業待ち）** | ローカルのみ。ネイティブのファイル選択は AI 代行不可。手順は [EXCEL_APPLY_PROCEDURE_PO_APPROVAL.md](../dashboard/EXCEL_APPLY_PROCEDURE_PO_APPROVAL.md) |
| U6 | 閲覧者権限の確認（ボードのドラッグ編集不可、E1/F2） | **未了（人の作業待ち）** | **未了のうちは幹部に公開しない**（#60 記載）。未確認を PASS にしない |
| U7 | ページ公開 | **未実施（PO個別承認）** | U4・U6 完了後。公開は別承認 |

### 確定済み PO 決定の反映（2026-11-24 時点）

- **#1〜#8（台帳 [PO_DECISIONS](PO_DECISIONS_2026-11-22.md)）・§10 A〜F・#6（売上計上日と CompletedOn は別項目）: 確定**。
- **#9**: 経路確定（PnP 対話サイン→不可なら手動UI）。11/30 前は実行しない。
- **#10・#11**: **11/30後に持ち越し（PO決定による確定。承認は未付与）**。したがって `SalesRecordedOn`／`RunId` の実機適用も 11/30 後。
- **最小路線**: 11/30 の GO 必須は live なし（QA A〜F・旧デモ無変更・未解決 HIGH 棚卸し・PO決定）。live 系は限定利用後。
- **Salesforce 廃止方針（2026-11-23）**: 11/30 MVP は SharePoint ボードビュー＋役割別 Excel。商談・契約・設計担当・アフター・粗利は 11/30 後（[Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)、[SCHEMA_ADDITIONS_PLAN](../migration/SCHEMA_ADDITIONS_PLAN.md)）。Power BI は 11/30 後に検討。
- **古い Draft PR 19 本**: 11/30 後に PO が一括 close を判断（PO決定）。11/27 の判定対象外。
- 11/26 提示物・11/27 当日: [JUDGMENT_PACKET_1126.md](JUDGMENT_PACKET_1126.md)、[GO_NOGO_1127_RUN_OF_SHOW.md](GO_NOGO_1127_RUN_OF_SHOW.md)。

> 下の 1〜4 章は 2026-11-22 時点の記述を残している。上の U1〜U7 と食い違う場合は **本 0 章を優先**する（特に 1-c: ビューのうちボード2本は適用済み PASS。ただし「顧客検索」ビューによる検索操作の確認は依然 UNVERIFIED）。

---

## 1. Issue #60 DoD 別 対応表

DoD（Issue #60 本文。①の「カルテ」は PO決定 2026-11-22 により、標準Webパーツ版の「顧客カルテ（検証用）.aspx」と読み替える。確認項目は [STANDARD_WEBPART_KARTE_QA.md](../qa/STANDARD_WEBPART_KARTE_QA.md)）:
①実Listsの合成データで「顧客検索→カルテ→物件・工事履歴」が E2E PASS ／ ②旧CRM機能の統合計画と対応表が GitHub に残る ／ ③デモ環境無変更 ／ ④実データ未投入 ／ ⑤未検証項目と GO 条件の明記

| # | DoD 項目 | 証跡の所在 | 現状 | 不足している証跡 | 誰が何をすれば埋まるか |
|---|---|---|---|---|---|
| 1-a | 実Listsのデータ整合（C1001→物件 B0001＋工事 W00001/W00002、C1002→物件 B0002＋工事0件、全行「(架空)」） | Issue #60 コメント（2026-11-22 独立QA / Claude in Chrome・READ-ONLY）。同旨が 2026-11-19 の下書きQAと 2026-11-22 の公開後QAにもある | **PASS**（データ。標準3Listsの Web パーツ構成での確認） | 画面証跡は作業端末のローカル保存のみ。`docs/qa/screenshots/02a〜05` は Issue コメントに名前があるが **main には無い**。Lane B（Antigravity）の独立再確認は自宅PCのChrome接続不可で **UNVERIFIED のまま** | AI可: 証跡を docs に取り込む PR（画像の取り扱いは PO 確認）。資格情報必須: Lane B 再実行（`chrome://inspect/#remote-debugging` の許可は PO / 自宅PC操作） |
| 1-b | 公開ページ「顧客カルテ（検証用）.aspx」の公開状態 | Issue #60 コメント（2026-11-22: 発行日 26/11/22、下書きバッジなし） | **PASS**（公開されている事実）。公開の追認は PO が記録済み（Issue #60 コメント 2026-11-22「公開ページの公開は追認」）。公開者の特定は未記録 | 公開者の特定（追認は記録済み） | 対応済み（追認）。公開者の記録は任意 |
| 1-c | 顧客**検索**（標準リストの検索・フィルター・ビューで確認する。MVP方式変更後も項目自体は有効） | 標準リストの検索・フィルタは QA 記録に操作ログなし。ビュー（顧客検索）適用は「DEFER」と記録（2026-11-19） | **UNVERIFIED** | 「C1001 等で検索 → 絞り込み」の実機結果 | 資格情報必須: sandbox でビュー適用後に確認（`provisioning/views/` は main にある）。ビュー適用は [標準ビュー適用手順](../qa/VIEWS_APPLY_PROCEDURE_PO_APPROVAL.md) のとおり PO 承認が前提（**承認待ち**・適用は任意か必須かの記録なし） |
| 1-d | ~~顧客選択→カルテ連動 UI、選択解除→全件表示（Site Assets 配置版）~~ → **MVP対象外（方式変更）** | Issue #60 issuecomment-7072230243（2026-11-22 実機: `index.html?datasource=sp` は `origin=null` / `inIframe=true` で REST 接続不可、顧客一覧 0 件、自己診断は未実行）。決定: PO決定 2026-11-22 | **MVP対象外（方式変更）**。Site Assets 版の選択・選択解除・自己診断は「実施不能」と確認済み（PASS でも UNVERIFIED でもなく、方式上成立しない）。標準Webパーツ版の選択解除の挙動は 2026-11-19 / 11-21 の同一セッション内 PASS 記載のみで、2026-11-22 の独立QAでは操作対象が無く UNVERIFIED のまま | **代替の受入基準**（PO承認済み: Issue #60 コメント 2026-11-22。実施結果は未記録）: 標準Webパーツ版で [STANDARD_WEBPART_KARTE_QA.md](../qa/STANDARD_WEBPART_KARTE_QA.md) の A〜F を確認し、結果を Issue #60 に記録する。顧客連動なし（選択絞り込みなし）はビュー/フィルター/検索で代替（同書 G 章） | 人の作業待ち: 通常の閲覧権限で実施可（sandbox の READ-ONLY 確認）。基準の承認は済み。実施と結果記録が残る |
| 1-e | ~~「未選択＝全件表示」の運用許容~~ → 標準Webパーツ版での**顧客連動なし**の運用許容 | Issue #60 コメント（2026-11-19/11-22）で「PO判断」として提示。PO決定 2026-11-22 で標準Webパーツ版を MVP とした | **PASS（決定の記録）**: 連動なし運用（合成データのみで11/30）は PO が推奨どおり承認（Issue #60 コメント 2026-11-22）。運用結果の確認は 1-c / QA チェックリスト G 章で行う | なし（決定は記録済み） | 対応済み |
| 1-f | 実機E2E V1〜V24 の実施記録 | `docs/verify/blank_results.json` / `docs/e2e/blank_results.json` は main 上で **全項目 NOT_RUN（空テンプレート）**。実施済みの記録は無い | **未着手**（main 上は変化なし。V15/V16 相当のみ標準ページで部分的に観察。V1〜V24 の記録形式では未記入） | `tools/e2e_record/record.py` で検証可能な記入済み結果 JSON | 資格情報必須＋PO必須: 実施者が `docs/qa/sandbox/SANDBOX_QA_RUNBOOK.md` に沿って記入。AI可: 記入済み JSON の検証・整形 |
| 2 | 旧5 Lists ↔ 新3 Lists マッピング・統合方式比較 | main: `docs/mapping/`（#62・#81・#86）、`tools/mapping/`（#83・#87 で PO決定#1〜#8 に合わせて修正。#89 本文の記録でローカル 41 件 PASS）、`provisioning/schema/lists.json`（#89: `SalesRecordedOn`・`RunId` 定義済み。プラン 58→66 ステップ） | **PASS**（文書・オフライン変換・スキーマ定義が main にある。いずれも実機では未適用・未検証） | PO決定: 台帳 #1〜#8 は確定済み、MIGRATION_SEED_SPEC §10 A〜F も推奨案で確定、#6 は「売上計上日と CompletedOn は別項目」（会計責任者確認は不要）。**未完**: ① `SalesRecordedOn`・`RunId` の実機適用は初回live承認（#11）・RunId（#8）と**同時承認まで行わない**（承認待ち）② #83・#87・#88・#89 は HIGH（要独立レビュー）。各 PR に review の記録はあるが、**独立レビューとして成立しているかは本表では未確認（UNVERIFIED）** | PO必須: #11 承認（列適用と同時）、独立レビューの記録確認。AI可: 承認後の列適用手順・差分検証の docs 化 |
| 3 | 旧CRM（商談・契約・ToDo・ダッシュボード）READ-ONLY 連携の設計 | main: `docs/legacy_link/`（#65）、`tools/legacy_link/`（16 テストと記録） | **PASS**（設計・オフライン DTO まで）。**実画面への接続は未着手** | 実機での READ-ONLY パネル表示。PO決定（No.7〜9）の承認記録 | PO必須: No.7〜9 の決裁。AI可: 決裁後の実装計画整理（実画面接続は資格情報必須） |
| 4 | デモ環境（`nojima-crm-mock`）無変更 | Issue #60 / QA コメントに「旧デモ変更なし」の自己申告。main: `tools/sandbox_client/`（allowlist で旧デモを拒否）。`docs/realclient/ACCESS_CHECKLIST.md` EG10 | **UNVERIFIED**（コード上の防止と自己申告のみ。件数 5/6/4/4/5・権限グループ・更新日時の**事前/事後の記録が見つからない**） | デモサイトの件数・更新日時・権限の基準値と現在値の比較記録 | 資格情報必須: 管理者が READ-ONLY で件数・更新日時を確認し Issue に記録（EG10）。AI可: 記録テンプレートの用意 |
| 5 | 実データ未投入 | QA 記録: 確認した全行に「(架空)」表記（2026-11-22）。main: `data/*.csv` は架空、`tools/dq/`（#36）に PII パターン検知 | **PASS（確認した行の範囲）**。Lists 全件の網羅確認は未実施。Graph による 53 行 seed の live 実行記録は無い（`ACCESS_CHECKLIST.md` は全項目「未実施・未確認」） | Lists 全行が合成データであることの全件確認。実データ移行は「未承認」のまま | 資格情報必須: 全件確認（管理者）。PO必須: 実データ移行はこれまで通り別途明示 GO まで投入禁止 |
| 6 | 未検証項目と GO 条件の明記 | main: `docs/go_nogo/GO_NOGO_1127.md`（#66）、本表 | **PASS（存在）／要更新**。同書 §1.1 の PR 状況表と §2.2 の「未承認」は 2026-11-18 時点のまま（PO決定 #1〜#9 確定・多数の PR merge を未反映） | 本表は現況。同書の古い状況表の更新は未実施 | AI可: 同書の状況表を現況に更新する docs PR（別PR） |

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
| スキーマ整合 | `tools/schema_diff/schema_diff.py` が exit 0 | main: `tools/schema_diff/`、`docs/schema_diff/` | **人の作業待ち**（ツールは main にある。実機スナップショットを取得した記録が無い。`--snapshot` 自動取得サブコマンドは未実装（Issue #57 コメント）で、取得は管理者の手動。#89 以降の期待スキーマは `SalesRecordedOn`・`RunId` を含むため、列未適用の実機とは差分が出る） | `evidence/snapshots/actual_schema.json` 相当の READ-ONLY スナップショットと差分レポート | 資格情報必須: 管理者がスナップショット取得。AI可: 取得後の差分実行・結果の docs 化 |
| 未解決 HIGH 指摘 | 0 件 | Issue #57（sandbox_client 後続改善、OPEN）。#73 / #74 は main に merge 済み | **UNVERIFIED**（棚卸し記録が無い。#75 は OPEN。#80 は CLOSED（11/22）で #83/#87 の対応後にクローズ。旧データ8項目の個別突合せは11/30後の追跡事項。#57 は MINOR1・2 を #74・#73 で対応済み、MINOR3 と #25 / #45 の MINOR は未対応。#83・#87・#88・#89 の独立レビュー成立は未確認） | open HIGH 指摘の一覧と「0 件」の確認 | AI可: Issue / PR を棚卸しして docs 化。PO必須: 残件の許容判断 |
| 旧環境保全 | 件数 5/6/4/4/5 とスキーマが不変 | DoD 4 に同じ | **UNVERIFIED** | DoD 4 に同じ | 資格情報必須（管理者） |
| PO 決定事項 | 全 11 項目クローズ | `GO_NOGO_1127.md` §2.2（11 項目の推奨案） | **人の作業待ち**（Issue #60 に #1〜#8・§10 A〜F・#6 変更・#9（PnP対話サインイン）・#12/#13 相当の確定記録あり。**未決: #10（`Sites.Selected` / Graph seed）、#11（初回live GO）、`SalesRecordedOn`/RunId の実機適用**。GO_NOGO_1127.md §2.2 の 11 項目チェック欄は未更新で、Issue #22 への承認参照の転記も未確認） | 残項目の承認コメントと Issue #22 への転記 | PO必須: #10・#11 の承認 / 修正。AI可: 決裁用の一覧化（[PO_DECISIONS_2026-11-22.md](PO_DECISIONS_2026-11-22.md) が差分台帳。#44 は再実装しない） |
| 実データ移行 | 未承認のまま投入しない | `docs/mapping/LEGACY_TO_V1_MAPPING.md` 第10章チェックリスト | **未着手**（今回の範囲外。投入は禁止のまま） | 11/30 利用結果を踏まえた PO の明示 GO | PO必須 |

---

## 3. 関連 PR・CI の現況（再実装しない既存成果）

| 対象 | 状態（2026-11-22 時点、gh で確認） | 本表との関係 |
|---|---|---|
| main の CI workflow | `.github/workflows/tests.yml` が main にある（#72 merge 済み）。トリガーは PR（main への push では走らない。別途の worker 調査の記録） | 証跡は各 PR の CI 結果。main 自体の健全性は記録されない |
| #84 / #85 / #88 | merge 済み。xfail 解除（#84）、PS7 の Int64 `planVersion`/`seq` 対応（#85）、`decode_ps_output` テストのロケール非依存化（#88） | PNP_STAGE_A_RUNBOOK の K1 は main では解消済みのはずだが、同書は未更新（要更新。実機の PowerShell 7 での再確認は未実施） |
| #83 / #86 / #87 / #89 | merge 済み（mapping 変換ロジック、PO追加確定の docs、売上計上日検査の撤去、スキーマ列追加） | DoD 2。独立レビューの成立は未確認 |
| #71 Orca 自律運用方針 | open（非 draft）。最終更新 2026-11-19 | 例外承認の運用ルール。merge 判断は PO / CTO（本タスクは触らない） |
| open の draft PR（#5〜#54 の 29 件） | 最終更新 2026-11-10〜11-18 で停止。#44（PO決定パケット）は [PO_DECISIONS](PO_DECISIONS_2026-11-22.md) に置換、#53 は superseded、#47 は #53 に置換、#54 は dry-run 証跡の draft | 11/30 の MVP に不要と判断した根拠は [CRITICAL_PATH_1127.md](CRITICAL_PATH_1127.md) §4 |
| Issue #75 / #80 / #57 | #75 / #57 は open。#75: docs のみ対応でコード未変更。#80: CLOSED（11/22）、旧データ8項目の個別突合せは11/30後に実施。#57: 上表 | 「未解決 HIGH」の棚卸し対象 |

## 4. 次に埋めるべき順（人の作業が先行する）

詳細な担当・期限・停止するものは [CRITICAL_PATH_1127.md](CRITICAL_PATH_1127.md)。要点のみ:

1. **PO**: #10・#11 の決裁、判定しきい値を標準Webパーツ路線にどう適用するかの記録、独立レビュー成立の確認。
2. **管理者 / sandbox 所有者（資格情報必須）**: Entra 管理者同意の確認、旧デモの件数・更新日時の記録（DoD 4）、スキーマのスナップショット取得、列の実機適用（承認後）。
3. **QA 実施者**: [STANDARD_WEBPART_KARTE_QA.md](../qa/STANDARD_WEBPART_KARTE_QA.md) の実施と Issue #60 への結果記録（通常の閲覧権限・READ-ONLY）。
4. **AI**: 上記の記録が出た時点で本表を更新する docs PR。`GO_NOGO_1127.md` の PR 状況表・PO決定欄、PNP_STAGE_A_RUNBOOK の古い記述（K1・基準 SHA・プラン件数）の更新。

5. **11/30後（GO判定の対象外）**: Salesforce廃止の移行計画（商談・契約・設計担当列・アフターのスキーマ追加と既存データ退避）は [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95) で別追跡。役割別ダッシュボード（営業／工事／設計）の11/30後項目の受け皿でもある（[ROLE_DASHBOARDS_PROPOSAL.md](../dashboard/ROLE_DASHBOARDS_PROPOSAL.md)）。本表のDoD・しきい値には含めない。

> 本表は「今ある証跡」だけを根拠にしている。実施主体が確認していないものを PASS に格上げしない。状態が変わった行は、根拠となる Issue コメント / PR 番号を添えて更新すること。
