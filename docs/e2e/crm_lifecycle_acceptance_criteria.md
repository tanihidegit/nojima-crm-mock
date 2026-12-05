# CRM ライフサイクル統合テスト 受入基準（PASS / FAIL 判定）

- **状態**: **docs-only・LOW・判定基準のみ**。実機未実施。**未実施・実施不可を PASS にしない**。Refs #60 #117
- **対象**: [crm_lifecycle_test_scenarios.md](crm_lifecycle_test_scenarios.md)（S1〜S8）。手順は [runbook](crm_lifecycle_test_runbook.md)。
- 本書は PO の GO/NO-GO 判定を置き換えない。結果は PO が Issue #60 の記録とあわせて判断する（FINAL_DECISION_1127 と同じく、AI が判定を変更・緩和しない）。

## 1. 判定の語彙

| 判定 | 意味 |
|---|---|
| **PASS** | 期待結果を実機で確認し、証跡（ID・日時・実施者・スクリーンショット）を記録した |
| **FAIL** | 実機で期待結果と異なる結果が出た。不整合・重複・意図しない自動更新・権限逸脱を含む |
| **実施不可** | 前提（P-LIST / P-FLOW / P-ROLE / P-PAY-PERM / P-EXCEL / P-DASH / P-AS-COL）が満たされず実施できない。理由と未適用の列名・フロー名を記録。**PASS でも FAIL でもない** |
| **N/A** | 現行仕様に存在しない機能の確認（例: Payments 自動作成 R-AUTO）。「無いこと」を確認した場合は PASS（必須項目の「無いことの確認」）、機能が将来実装された場合のみ別途追加 |
| **未実施** | まだ実行していない（承認前・未着手） |
| **保留（Pending）** | 他の設計 PR・別承認（H3・フロー配備・G5 決定）の完了待ち。判定対象外（G5 決定前の S4-02 の順序判定を含む。決定後に PASS/FAIL を付ける） |
| **Full PASS / Partial PASS** | S1 のみの区分（§3.1）。Full＝フロー配備済み・自動作成成功・`RelatedWork` 列あり。Partial＝未配備または列未適用だが、実施可能な必須ステップが PASS・FAIL 0 |

## 2. 区分

- **必須（M）**: 設計が既に確定している挙動。FAIL なら**ライフサイクルの整合に問題がある**。シナリオ表の「必須」。
- **推奨（R）**: 運用ルール未決・実機未確認の項目。結果は**記録**し、FAIL でも直ちに NG としない（PO が設計へ反映するか判断）。
- **参考（I）**: 別設計・別 PR 待ち・offline 検証済みの範囲を参照する項目。記録のみ。

## 3. シナリオ別の PASS 基準

シナリオ全体の PASS は「**必須ステップがすべて PASS（実施不可・保留を除く）かつ FAIL が 0**」。実施不可の必須ステップがある場合、シナリオは **PASS ではなく「部分実施」** と記録する。

| シナリオ | 必須合格項目（FAIL 条件を含む） | 推奨項目 | 実施不可になりうる要因 |
|---|---|---|---|
| **S1** | S1-01〜09、S1-11、S1-N1（可能な場合）が PASS（S1-05 は Full PASS か Partial PASS かを明記。§3.1）。S1-11 は列ありなら `AfterService.RelatedWork` を含む全 Lookup/Code 一致、列なし（S1-09/10 が N/A）なら同項目は N/A で、顧客→物件→商談→工事→Payments の鎖のみ突合して Partial PASS。**FAIL 条件**: Lookup と `*Code` の不一致、成約前の途中 Phase で工事が作られる、再保存で工事が 2 件になる、成約で Payments が自動作成される（現行仕様違反＝要設計確認）、物件未設定で成約したのに工事が作られる（フェイルクローズ違反）、入金済→請求前など状態不変条件の違反 | S1-10（列あり＝必須で通常 PASS、列なし＝Not Applicable スキップ）、ActivityLogs の PII 確認 | P-FLOW 未配備（S1-05 は Partial PASS 経路＝手動/ハーネス作成＋ `OpportunityCode` 等の手動設定。「自動作成」の PASS にしない）、P-AS-COL（列なしなら S1-09 の `RelatedWorkCode` 検証と S1-10 はスキップ＝Not Applicable。列が追加されたら再評価）、ActivityLogs 未適用（S1-N1 のログ確認） |
| **S2** | S2-01〜03 が PASS。**FAIL 条件**: 失注の商談に `WorkHistory`/`Payments`/`AfterService` が作られる、再保存・Phase 変更で作られる | S2-04（ActivityLogs）、S2-05（失注率）、S2-06（再商談の運用記録） | ActivityLogs 未適用（S2-04） |
| **S3** | S3-01〜04、S3-07 が PASS。**FAIL 条件**: 契約解除で工事が自動削除・自動変更される、廃棄マーク（`Opportunity転記(廃棄)`/`-ABANDONED*`）が契約解除で付く、入金済・一部入金の Payments が取消される、取消が行削除になる | S3-05（KPI 反映） | 入金済パターンの用意不可 |
| **S4** | S4-01〜04 が PASS。S4-02 は**記録の PASS/FAIL**: PASS＝記録が正しく残り（`ActivityLogs` の `ActivityType=その他`〔必須 Choice の既存値〕かつ `Summary`〔自由記述〕に `SCENARIO_S4_RECORD_OK:` を含む。`ActivityType`/`ErrorCode` の choice 追加は別 HIGH schema PR で、将来 `ActivityType=SCENARIO_RECORD`・`ErrorCode=S4_RECORD_OK` に正規化予定）PO 確認キューに追加済み／FAIL＝記録なし、またはキュー追加漏れ。順序の是非は G5 決定前は保留（Pending）。**FAIL 条件**: `RelatedWork` と `RelatedWorkCode` の不一致、`有償発展` でリンクなしの状態を残す、同一費用の二重計上 | S4-05（不整合判定）、S4-06（取消可否の読取判定） | P-AS-COL（`RelatedWork` 列未適用）→ **S4 全体が実施不可**。G5 決定前は S4-02 の順序判定を保留（Pending）とし、PO 回答後に PASS/FAIL を付ける |
| **S5** | S5-01〜03、S5-07、S5-08（PR #228 merged の Payments ダッシュボード統合。反映済み環境で営業 KPI-P1〜P4・工事 KPI-P5/P6/P6b・管理者 A-4 が表示され S5 の値と一致、設計は KPI-P7 のみで Payments が見えないこと）、S5-10 が PASS。S5-04 は手動更新でも PASS（フロー未配備の記録つき）。**FAIL 条件**: 延滞が状態として保存される、`一部入金` が期日超過で別状態に自動変化、種別上限（契約金・最終金・小口が非取消 2 件）の違反が通る | S5-05（禁止遷移の拒否有無の記録）、S5-06（過入金の検知） | フロー P1〜P5 未配備（S5-04 の自動・S5-09）、日付パターンの用意不可、Payments ダッシュボード未反映（S5-08 は実施不可＝PASS にしない） |
| **S6** | S6-01〜07 が PASS。**FAIL 条件**: 設計アカウントで Payments が開ける・件数/金額が見える、営業/工事が Payments を編集・保存できる、営業・工事・設計のダッシュボードでアクセス拒否が出る、工事/設計が商談を編集できる（カルテ設計 §8） | S6-08（ドラッグ編集が出ない）、S6-09 | 権限未付与（P-ROLE / P-PAY-PERM）→ **実施不可**。付与は本テストで行わない |
| **S7** | S7-01〜04 が PASS。**FAIL 条件**: 他顧客の商談が表示される、顧客切替で和集合になる、0 件顧客で前顧客の行が残る、ID リンクが別行に飛ぶ | S7-05（段 A の成否は不合格要因ではない）、S7-06、S7-07（別 PR 後） | Web パーツ未適用 |
| **S8** | S8-01〜08 が PASS。**FAIL 条件**: 件数不一致、金額・物件名が null 表示（M コード修正未反映）、`取消` 行が金額集計に含まれる、`BankAccount`/`Memo`/顧客名が出る、Payments 権限のない利用者で他シートが壊れる、v1/v2 が変更されている、Excel から SharePoint を書き換えてしまう | S8-09（綴り違いの 0 件挙動の確認） | **P-EXCEL 未満**（M コード修正の別 PR 未マージ）→ **開始しない**。Payments 未作成 |

### 3.1 S1 の Full PASS / Partial PASS

| 区分 | 条件 | S1-05 | S1-09 / S1-10 |
|---|---|---|---|
| **Full PASS** | 商談→工事の自動フロー（PR #187）が sandbox に配備済みで自動作成成功、`RelatedWork`/`RelatedWorkCode` 列が適用済み | 自動作成成功（1 件・書戻し・ロック解放・再保存で 2 件目なし） | 必須。`RelatedWorkCode` 必須で通常 PASS |
| **Partial PASS** | フロー未配備、または `RelatedWork` 列未適用。実施可能な必須ステップが PASS で FAIL 0 | 手動/ハーネスで WorkHistory 作成＋ `OpportunityCode` 等 Lookup/Code を手動設定。整合性チェック PASS。`OpportunityCode` が空のままなら FAIL | 列なしなら Not Applicable（スキップ）。列が追加されたら再評価。S1-11 は `AfterService.RelatedWork` 突合を N/A とし、他の鎖のみ突合 |

Partial PASS を全体統合合格に含めるかは PO が決める（scenarios §0.1 Q4）。それまで Partial PASS は §4 の「部分 PASS」として扱い、統合 PASS（実機）に含めない。

## 4. 全体の合格基準（案）

PO が最終判断する。以下は提案。

| 水準 | 条件 |
|---|---|
| **統合 PASS（実機）** | S1・S2・S3・S5・S6・S7・S8 の必須項目がすべて PASS（FAIL 0）。S4 は P-AS-COL が満たされる場合に必須、満たされない場合は「未適用の列名つきで実施不可」と記録し、**統合 PASS は S4 を除く条件付き**と明記 |
| **部分 PASS** | 実施不可・保留が必須項目に含まれるが、FAIL が 0。範囲を明記（例: 「S6 未付与のため権限は未確認」） |
| **NO** | 必須項目に FAIL が 1 つでもある。FAIL は修復せず証跡を残して設計・実装側へ差し戻す（自動修復しない） |

- 推奨項目の FAIL は統合判定に影響しないが、**必ず結果と PO への論点**として残す。
- 実施不可を解消した後は、**当該シナリオだけを再実施**してよい（他は再実施不要）。ただしスキーマ・フロー・権限が変わった場合は、影響するシナリオを再実施する（§5）。

## 5. 回帰テストとしての位置づけ

本書のシナリオは、以降の変更に対する**業務横断の回帰テスト**として使う。実機で一度実施した後、変更ごとに影響するシナリオだけを再実施する。

| 変更 | 再実施するシナリオ | 備考 |
|---|---|---|
| `lists.json` / スキーマ変更（列・選択肢・索引） | S1 全体、影響リストを含むシナリオ、S8（綴り違いは 0 件になる） | 選択肢の綴り変更は Excel で**エラーにならず 0 件**になるため S8-09 を必ず |
| 商談→工事フロー（Power Automate・`transition.py`）の変更・配備 | S1-04/05/N1、S2、S3-01/02 | 冪等性（再保存）と物件ゲートを必ず確認 |
| Payments の列・遷移・フロー P1〜P5 配備 | S1-06/08、S3-03/04、S4-04、S5、S8-03〜05 | フロー配備後は S5-04/05/09 の「未配備」記録を更新 |
| 権限変更（付与・継承） | S6 | `PERMISSION_CHANGE_LOG.md` を更新 |
| ダッシュボード変更（ビュー・CAML・Web パーツ） | S6、S1-07/09、S2-05、S3-05 | v3 spec D1〜D8 の定義変更時は期待値も更新 |
| カルテ Web パーツ・ビュー変更 | S7 | 段 A/B/C の結果を更新 |
| Excel v3 の M コード・クエリ・ピボット変更 | S8 | 変更 PR のマージ SHA を P-EXCEL に記録 |
| H3（ActivityLogs ErrorCode 追加）の実装 | S3-06・S4-05〜07、S1-N1 | 「H3 待ち（保留）」の項目を実施可能に昇格 |
| 本番切替・実データ移行（別承認） | S1〜S8 の read-only 項目 | 書込みは承認範囲で |

### 5.1 offline 回帰との関係

- `python -m pytest` の offline テストは、スキーマ・サンプル・ハーネスの**合成データ上**の整合を担保する。**実機（SharePoint）の挙動（ETag・412・採番衝突・権限・ビュー）は証明しない**（#220 §1.1 の S/U）。
- 本シナリオの実機結果は、#220 §5 の U1〜U6 と #200 §10 の未確認項目を**解消する根拠**になる。結果を設計 docs に反映する PR は別に出す。
- 既知の offline 失敗は `docs/karte/opportunity_webpart_test_plan.md` に記載の 22 件（`mock/customer_karte/test_karte.py` 18 件＋`test_sp_rest.py` 1 件＋`tools/karte_bundle/test_bundle.py` 3 件）。**本書の追加で変化しないこと**を確認項目にする。

## 6. 設計ゲートとの対応（保留項目の解除条件）

| 保留項目 | 解除条件 | 解除後の扱い |
|---|---|---|
| S4-02 作成順序 | PO が G5（有償発展の作成順序）を決定 | 保留（Pending）を解き、決定した順序で PASS/FAIL を判定（記録の PASS/FAIL は決定前から有効） |
| S3-06 / S4-05〜07 のエラーログ | H3（`ActivityLogs.ErrorCode` choices 追加の別 HIGH PR）マージ・実機適用 | ログ確認を必須へ昇格（C5 の実書込み手順は別計画） |
| S1-05 の Full PASS | 商談→工事フローを sandbox に配備（PO 承認） | Partial PASS 経路を外し、Full PASS で再実施 |
| S1-09/10 の列検証 | `AfterService.RelatedWork`/`RelatedWorkCode` 列が実機に適用 | Not Applicable を解除して再評価 |
| S5-04/09 | フロー P1〜P5 の配備（別 PR・PO 承認） | 自動更新・通知を必須へ |
| R-AUTO（商談→Payments 自動作成） | **別途設計 PR と PO 承認**（現行設計は人手作成） | 設計確定後にシナリオ・基準を更新 |
| S7-07 / S6 の権限 | 権限別 PR・付与（runbook v3 T8〜T11） | 必須として実施 |
| S8 | M コード修正 PR のマージ（P-EXCEL） | 前提充足後に実施 |

## 7. 記録の保存と報告

- 結果は §1 の語彙で、ステップごとに記録（runbook §7）。シナリオ単位の判定と、統合の水準（§4）を Issue #60 に記載する。
- 実施不可・保留は**理由と解除条件**とセットで記載する。未確認を PASS にしない。
- FAIL は証跡（ID・スクリーンショット）を添え、修復せず PO に報告する。設計側の修正は別 PR。
- 本書・シナリオ・runbook は `61897ae` 時点。以降の設計・スキーマ変更で期待値がずれた場合は、まず本書を更新する。
