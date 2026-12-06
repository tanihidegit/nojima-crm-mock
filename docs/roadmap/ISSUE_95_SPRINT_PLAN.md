# Issue #95 スプリント計画（12/8–1/4・案）

> [!CAUTION]
> **計画のみ（docs）。** 本書は作業の分解で、schema 変更・実機適用・Salesforce 退避・実データ投入は含まない。schema 追加と移行は **HIGH（独立レビュー必須）**、実機適用は PO／管理者の個別承認（初回 live は #11）。マージ・承認は PO が行う。

- **追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)。整合先: [#60](https://github.com/tanihidegit/nojima-crm-mock/issues/60)（11/30 MVP）、[#19](https://github.com/tanihidegit/nojima-crm-mock/issues/19)（カルテ実装方式）
- **上位**: [2026-12_ROADMAP](2026-12_ROADMAP.md)（テーマ2・3）
- **起点**: [SCHEMA_ADDITIONS_PLAN](../migration/SCHEMA_ADDITIONS_PLAN.md)（第1弾＝WorkHistory 8 列・CustomersV1 1 列は定義済み・**実機未適用**）
- **外部コスト**: ゼロ（M365 範囲）。Power BI は含めない。

## 2026-12-06 状態同期（origin/main `c540b05`）

本計画の当初日程は案であり、以下を現状の基準とする。Issue #95 のスコープは継続中だが、リスト追加をすべて未完了として扱わない。

| 対象 | 2026-12-06 時点 | 根拠・扱い |
|---|---|---|
| Opportunities | **完了（main）** | PR [#175](https://github.com/tanihidegit/nojima-crm-mock/pull/175) merged 11/29。独立 List として追加済み。 |
| AfterService | **完了（main）** | PR [#199](https://github.com/tanihidegit/nojima-crm-mock/pull/199) merged 12/2。既存実装・関連契約を完了扱いとする。 |
| Payments | **完了（main、後続整備済み）** | PR [#221](https://github.com/tanihidegit/nojima-crm-mock/pull/221), [#230](https://github.com/tanihidegit/nojima-crm-mock/pull/230), [#231](https://github.com/tanihidegit/nojima-crm-mock/pull/231) merged。生成前提・商談連携も反映済み。 |
| Contracts | **未設計／PO 判断待ち** | [CONTRACTS_LIST_DESIGN](CONTRACTS_LIST_DESIGN.md) は旧来の設計案で、原価を含む確定 schema ではない。契約 List の列・Status・既存 WorkHistory との集約／移行規則を確定しない。詳細ギャップは [PR #232](https://github.com/tanihidegit/nojima-crm-mock/pull/232) の docs-only 提案を参照（未マージ時点）。 |
| 原価・粗利率 | **未設計／PO 判断待ち** | [SCHEMA_ADDITIONS_PLAN §1.2](../migration/SCHEMA_ADDITIONS_PLAN.md) と [LEGACY_FIELD_MAPPING_SF](../migration/LEGACY_FIELD_MAPPING_SF.md) で原価の出所・Salesforce 項目が未確認。入力元、契約額との定義、欠損・0 除算の扱いは PO 決定まで推測しない。 |

監査との重複を避けるため、PR #126（カルテ sample 同期）および PR #127（11/27 判定サマリー）は各 PR の完了記録を参照し、本計画では再記述しない。Contracts／原価ギャップも PR #232 の文書化対象と重ねず、本書では状態と順序のみを管理する。

### 更新後の依存・順序

```text
main 実装済み（Opportunities → AfterService / Payments）
                 │
PO が Contracts と原価データの所在・定義を確認
                 ↓
LOW docs: ギャップと判断事項を整理（PR #232 提案）
                 ↓ PO 判断・実項目照合後
HIGH: Contracts schema を別目的の PR として設計・追加・独立レビュー
                 ↓ 定義確定後
HIGH: 合成 dry-run／移行・集約仕様 → LOW: ダッシュボード指標接続
                 ↓ 別途承認
実機適用・実データ移行（本計画の docs 更新では実施しない）
```

現時点で必要なら、PR #232 の範囲である LOW の設計ギャップ文書化を先行し、その受入後に PO 判断を待つ。Payments や AfterService の既存 main 実装を再計画・再実装しない。12/8–1/4 の旧日程は実績として読み替えず、未決の Contracts と指標作業は依存解消後に再日程化する。

## 共通ルール

| 項目 | ルール |
|---|---|
| ブランチ・PR | 1 PR 1 目的。schema は `provisioning/schema/lists.json` への**追加のみ**（既存列の変更・削除をしない） |
| リスク区分 | PR タイトルに LOW／HIGH を明記。HIGH は Codex 等の独立レビューで BLOCKER/MAJOR 0 が条件 |
| データ | 合成データのみ。Salesforce の実項目は PO 提供待ち。未確認の値は「仮値・要確認」と明記 |
| 完了の定義 | 受入条件を満たし、CI（schema_diff・テスト）が通り、レビュー指摘が残っていない |

## Sprint 1（ActivityLogs）— PR #143 完了記録（2026-11-27 時点）

**目的**: 連絡メモ・次回予定を残す新 List `ActivityLogs`（FEEDBACK_LOG 例・KARTE_V2 の `LastContactNote` を満たす）を schema に追加する。PR #143 は 2026-11-27 に main へマージ済み。これは履歴記録であり、Sprint 2 の 12/8–14 の日程とは重ならない。

| # | タスク | 区分 | 状態・受入記録 |
|---|---|---|---|
| 1-1 | ActivityLogs 列設計を docs に記録 | LOW | PR #143 の変更として記録済み |
| 1-2 | `lists.json` に ActivityLogs を追加（schema PR） | **HIGH** | PR #143 は main にマージ済み。追加のみ。実機未適用 |
| 1-3 | 独立レビュー・指摘対応 | **HIGH** | PR #143 の PR 履歴を参照。実機適用は別承認後 |

**Day 1–2 進捗記録（ActivityLogs schema PR）— 完了**

| 項目 | 状態 |
|---|---|
| `lists.json` に ActivityLogs を追加（10 列・追加のみ。既存 3 List 無変更） | **完了**（HIGH・要独立レビュー） |
| `crm_contract.json` 再生成・contract／schema_diff／loader／seed のテスト追加 | **完了**（新規テストは旧 main で失敗・新実装で全通過） |
| 架空 30 件の sample／fixtures・`gen_seed.py` 対応 | **完了** |
| マッピング方針（LEGACY_TO_V1_MAPPING §10.1）・seed 方針（MIGRATION_SEED_SPEC §8-3） | **完了** |
| 独立レビュー（Codex）→ 指摘対応（1-3） | **未了**（PR 起票後。マージは PO 判断） |
| 実機適用 | **未実施**（#11 承認後。本 PR では行わない） |

- **確定した列定義は [LEGACY_TO_V1_MAPPING §10.1](../mapping/LEGACY_TO_V1_MAPPING.md) を正とする。** 下の「列案」は初期案で、PO 指定により**業務キー（`ActivityId`）・`CustomerCode` 等のテキスト複製列・`Property`・`SourceSystem`／`SourceId`／`RunId` は採用していない**（`Id` 自動採番＋`CustomerId`／`WorkId` の Lookup）。
- 既知の課題（#11 前に解消）: `provision.py` は `min`／`max`／`maxLength` を列設定へ反映しない。loader は ActivityLogs を検証・計画するだけで書き込まない。

**列案（初期案・上記の確定定義に置換済み）**

| 列（案） | 型 | 備考 |
|---|---|---|
| ActivityId | 1行テキスト（一意、`A`+5桁案） | 工事ID と同様の採番 |
| Customer / CustomerCode | Lookup＋テキスト | Properties・WorkHistory と同じ作り |
| Property / PropertyCode | Lookup＋テキスト（空欄可） | |
| ActivityType | 選択肢（仮値：訪問・電話・メール・その他。**要確認**） | |
| ActivityOn | 日付 | CustomersV1.LastContactOn の元になる日付 |
| Note | 複数行テキスト | 実顧客の機微情報を書かない運用ルールを併記 |
| NextActionOn | 日付（空欄可） | 次回予定 |
| ActivityBy | 1行テキスト（または担当者列） | CustomersV1.SalesRep と整合 |
| SourceSystem / SourceId / RunId | テキスト | 移行・突合用（他 List と同じ方針） |

**判断ポイント**: Opportunities を同じ PR に入れるか（推奨は**別 PR**：レビュー負荷を分ける）。`LastContactOn` を ActivityLogs から集計するか手入力のまま残すか（残す案を既定とする）。

**リスク**: 選択肢値の手戻り（後方互換で追加可）。Note 列への個人情報混入（運用ルールと FEEDBACK_LOG と同じ注意書き）。

## Sprint 2（当初案 12/8–12/14）Opportunities／Contracts の独立 List 設計・schema PR

**当初目的**: WorkHistory の単一商談・契約列では表せない複数商談・追加契約・変更契約に対応する List 設計と schema PR を別々に作成する。Opportunities は PR #175 で main に追加済みであり、未完了タスクから除外する。Contracts の列・原価・既存列との関係は PO 判断待ちで、schema PR の日付は未設定。実機適用・Salesforce 実データ利用は含めない。旧日別案は [SPRINT_2_PLAN](SPRINT_2_PLAN.md) を参照し、実施済みと見なさない。

| # | 日 | タスク | 区分 | 受入条件 |
|---|---|---|---|---|
| 2-1 | 完了（11/29） | Opportunities schema PR（列定義・Choice・Lookup） | **HIGH** | PR #175 merged main。 |
| 2-2 | 完了（11/29） | Opportunities 独立レビュー・指摘対応 | **HIGH** | PR #175 記録を参照。 |
| 2-3 | PO 判断後・日程未設定 | Contracts schema PR（追加契約・変更契約を別レコード化） | **HIGH** | Contracts の設計ギャップ、原価との境界、旧 WorkHistory 列の集約を確定後に起票。 |
| 2-4 | 2-3 後・日程未設定 | Contracts 独立レビューと指摘対応 | **HIGH** | BLOCKER/MAJOR 0、指摘回答済みが条件。 |
| 2-5 | 後続計画 | WorkHistory の既存 Opportunity / Contract 列の移行・非推奨案 | LOW（docs） | 実装済み Opportunities と契約設計の状態を確認し、既存定義は変更せず別計画で整理。 |
| 2-6 | 依存解消後 | 商談→契約→工事→アフター統合ダッシュボード設計 | LOW（docs） | 指標・参照元・集計粒度・未入力時を記載。原価・粗利率は PO 定義まで対象外。 |

### Sprint 2 前提・注意点

- PR #101 の `OpportunityPhase`／`OpportunityExpectedCloseOn` と `ContractStatus`／`ContractSignedOn` は削除・改名・型変更しない。新 List を正本候補とし、移行期間は併存、非推奨マーカーで新規入力停止を計画する。削除は別途 PO 判断。
- `ContractStatus` の既存「完了」と新案の Status は意味が異なる。`ContractSignedOn` は複数契約の日付を1つにできない。移行・集約規則は PO 確認前に推測しない。
- 顧客ライフサイクル設計記録の Salesforce 由来フェーズは7段階、本案の `Phase` 選択肢案は6値。Day 1 前に採用値・対応表を PO が決める。未確認なら Choice の確定を保留する。
- PR #143 の ActivityLogs は別 List・別 PR として扱い、本 Sprint 2 の対象に含めない。
- Sprint 2 の後続として必要な合成 Salesforce 形式データセット・migration/loader dry-run 強化・RunId ロールバック確認は、schema PR の受入後に別計画で行う。実通信・実データは使わない。

**リスク**: Salesforce 実項目が未提供、または独立レビューが期間内に終わらない可能性がある。品質条件を下げず、未確定箇所を記録して PO 判断または Sprint 延長とする。

### 顧客関係指標列の追加（2026-11-27 PO確定）

CustomersV1に以下の列を追加する:
- `ReferredByCustomerId`: 紹介元顧客ID
- `RelatedCustomerIds`: 家族・世帯リンク（JSON）
- `WorkCount`: WorkHistory件数の計算列（リピート回数）

### Properties.BuildingType 列の整理（2026-11-29 PO決定・11/30後 HIGH）

- 物件は基本的に住宅のみのため、建物種別分け（『物件種別ボード』）は不要。11/30 MVP では物件種別ボードを削除し一覧ビュー中心とする。
- 11/30後のスキーマ見直しで `Properties.BuildingType` 列の整理（住宅前提での廃止、または用途再定義）を検討する。`provisioning/schema/lists.json` 変更を伴う HIGH 領域のため独立レビュー必須。11/30前は列を残す。

参照: docs/customer_data/CUSTOMER_LIFECYCLE_DESIGN.md §6

## Sprint 3（当初案 12/22–12/28）ダッシュボード v2（指標定義・接続）

**当初目的**: PR #94 で破線ダミーとした指標を新列からの集計に切り替える。Opportunities／AfterService など main に実装済みの列は接続可能性を扱うが、Contracts と原価・粗利率は設計・PO 判断待ちのため未完了依存として扱う。粗利率の定義・原価元が確定するまで実装対象外。日程は依存解消後に再設定する。

| # | タスク | 区分 | 受入条件 |
|---|---|---|---|
| 3-1 | ダッシュボード生成（`docs/dashboard/live`）の指標を新列に接続（合成データ） | LOW | 破線→実線の対応表。新列が空欄でも 0 除算・欠損で落ちない（PLAN §1.2 の粗利率の扱いに従う） |
| 3-2 | Excel 版の対応（Power Query／ロール別シート）の差分設計 | LOW | 既存の適用手順書に影響がない（新規ファイルで追加） |
| 3-3 | カルテ v2（T3 PoC）との表示整合の確認 | LOW | カルテ・ダッシュボードで同じ列を同じ定義で表示 |
| 3-4 | 独立レビュー（集計ロジック） | MEDIUM | 指標の定義と計算が仕様と一致 |

**リスク**: 原価データの出どころ未確認（PLAN §1.2）→ 粗利率は「原価データが無ければ着手しない」を維持し、**未対応指標は破線のまま**残す。年末で人員が薄い。

## Sprint 4（12/29–1/4）本番適用に向けた準備（段階 A ランブック再検証）

**目的**: 新 List・新列を**実機に適用する前**の準備を整える。適用そのものは PO／管理者の承認後であり、本スプリントでは行わない。

| # | タスク | 区分 | 受入条件 |
|---|---|---|---|
| 4-1 | [PNP_STAGE_A_RUNBOOK](../realclient/PNP_STAGE_A_RUNBOOK.md) を新 List 追加の観点で再読し、差分を docs に整理 | LOW | 追加手順・確認項目・戻し手順が新 List 分まで書かれている |
| 4-2 | 事前チェックリスト（権限・バックアップ・適用順・確認クエリ）の更新 | LOW | 各項目に「誰が・いつ・何で確認するか」がある |
| 4-3 | ロールバック手順の追補（[ROLLBACK_PROCEDURE_1130](../ops/ROLLBACK_PROCEDURE_1130.md) の新 List 版） | LOW | 新 List を消しても既存 3 Lists が影響を受けないことの確認手順 |
| 4-4 | PO への承認依頼資料（適用範囲・影響・戻し方・未検証事項） | LOW | 「承認が必要な操作」と「実施者」が分かれて書かれている |

**リスク**: 年末年始で承認者・管理者が不在 → 承認待ちで 1 月に持ち越す前提で、承認依頼は 1/4 までに出す。ランブックが 11/30 時点の実状と乖離している → 11/30 後の変更点を T1 の記録から反映。

**判断ポイント**: 実機適用の時期と範囲（PO）。第1弾（WorkHistory 8 列等）と第2弾を**まとめて適用するか段階適用するか**。

## 全体の依存関係

```
T1 フィードバック仕分け(〜12/7) ─┐
PO: Salesforce 実項目の提供 ─────┤
                                 ├→ S1 ActivityLogs → S2 Opportunities＋dry-run → S3 ダッシュボード v2 → S4 適用準備
カルテ v2 PoC (T3, 12/16〜) ─────┴→ S3-3 で表示整合
```

## #95 受入との対応

| #95 のスコープ | 本計画での扱い |
|---|---|
| 1. スキーマ追加（HIGH） | Sprint 1: ActivityLogs（PR #143）。Sprint 2: Opportunities・Contracts（各 schema PR と独立レビュー）。AfterService は後続判断 |
| 2. データ移行（HIGH） | Sprint 2 では移行方針・旧列との照合条件を設計。合成 dry-run は後続計画。実退避は PO／管理者の個別承認後 |
| 3. ダッシュボード本実装 | Sprint 2 Day 7 で統合設計、Sprint 3 でローカル実装まで |
| 4. Power BI 検討 | 本計画外（別タスク。追加ライセンスが必要になり得るため） |
