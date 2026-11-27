# Issue #95 スプリント計画（12/8–1/4・案）

> [!CAUTION]
> **計画のみ（docs）。** 本書は作業の分解で、schema 変更・実機適用・Salesforce 退避・実データ投入は含まない。schema 追加と移行は **HIGH（独立レビュー必須）**、実機適用は PO／管理者の個別承認（初回 live は #11）。マージ・承認は PO が行う。

- **追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)。整合先: [#60](https://github.com/tanihidegit/nojima-crm-mock/issues/60)（11/30 MVP）、[#19](https://github.com/tanihidegit/nojima-crm-mock/issues/19)（カルテ実装方式）
- **上位**: [2026-12_ROADMAP](2026-12_ROADMAP.md)（テーマ2・3）
- **起点**: [SCHEMA_ADDITIONS_PLAN](../migration/SCHEMA_ADDITIONS_PLAN.md)（第1弾＝WorkHistory 8 列・CustomersV1 1 列は定義済み・**実機未適用**）
- **外部コスト**: ゼロ（M365 範囲）。Power BI は含めない。

## 共通ルール

| 項目 | ルール |
|---|---|
| ブランチ・PR | 1 PR 1 目的。schema は `provisioning/schema/lists.json` への**追加のみ**（既存列の変更・削除をしない） |
| リスク区分 | PR タイトルに LOW／HIGH を明記。HIGH は Codex 等の独立レビューで BLOCKER/MAJOR 0 が条件 |
| データ | 合成データのみ。Salesforce の実項目は PO 提供待ち。未確認の値は「仮値・要確認」と明記 |
| 完了の定義 | 受入条件を満たし、CI（schema_diff・テスト）が通り、レビュー指摘が残っていない |

## Sprint 1（12/8–12/14）ActivityLogs List の schema 追加 PR＋独立レビュー

**目的**: 連絡メモ・次回予定を残す新 List `ActivityLogs`（FEEDBACK_LOG 例・KARTE_V2 の `LastContactNote` を満たす）を schema に追加する。

| # | タスク | 区分 | 受入条件 |
|---|---|---|---|
| 1-1 | ActivityLogs 列設計を SCHEMA_ADDITIONS_PLAN に追補（docs PR） | LOW | 列名・型・必須・空欄許容が表で確定。既存 List の命名規約に合致 |
| 1-2 | `lists.json` に ActivityLogs を追加（schema PR） | **HIGH** | 追加のみ。schema_diff テスト緑。既存 List に差分なし |
| 1-3 | 独立レビュー（Codex）→ 指摘対応 | **HIGH** | BLOCKER/MAJOR 0。ロールバック（List 削除）手順が PR に明記 |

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

## Sprint 2（12/15–12/21）マイグレーション dry-run 強化（実 SF データなし）

**目的**: 実 Salesforce データを使わず、マッピング・名寄せ・ロード手順が壊れないことを合成データで検証する。

| # | タスク | 区分 | 受入条件 |
|---|---|---|---|
| 2-1 | Opportunities の schema PR（Sprint 1 の学びを反映）＋独立レビュー | **HIGH** | BLOCKER/MAJOR 0 |
| 2-2 | 合成の「旧 SF 形式」データセット作成（欠損・重複・文字化け・桁あふれ・Phase 未知値を含む） | LOW | 異常ケースの一覧表と期待結果が docs にある |
| 2-3 | `tools/migrate`・`tools/loader` 系の dry-run を拡張（実通信なし・ローカル出力のみ） | LOW〜MEDIUM | 異常ケースが**検出されて止まる**ことをテストで確認。再実行しても結果が同じ（冪等） |
| 2-4 | RunId 単位のロールバック手順を dry-run 上で確認 | LOW | RunId で全件特定でき、削除対象が一覧できる |

**リスク**: 合成データが実データの癖を再現しきれない → 実項目提供後に差分ケースを追加する前提で、ケース表に「未検証」欄を設ける。**実通信・実機適用は行わない**（dry-run は常にローカル）。

**判断ポイント**: dry-run が通っても「実データで安全」とは言わない。結果の記述は「合成データで検証済み・実データ未検証」とする。

### 顧客関係指標列の追加（2026-11-27 PO確定）

CustomersV1に以下の列を追加する:
- `ReferredByCustomerId`: 紹介元顧客ID
- `RelatedCustomerIds`: 家族・世帯リンク（JSON）
- `WorkCount`: WorkHistory件数の計算列（リピート回数）

参照: docs/customer_data/CUSTOMER_LIFECYCLE_DESIGN.md §6

## Sprint 3（12/22–12/28）ダッシュボード v2（新列の実データ連動）

**目的**: PR #94 で破線ダミーとした指標（商談フェーズ別件数・担当別粗利率・プランナー別件数・アフター対応状況）を、新列からの集計に切り替える**ローカル実装**まで。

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
| 1. スキーマ追加（HIGH） | S1・S2：ActivityLogs・Opportunities。Contracts／AfterService は D3 の判断後（本計画外） |
| 2. データ移行（HIGH） | S2：**dry-run まで**。実退避は PO／管理者の個別承認後 |
| 3. ダッシュボード本実装 | S3：ローカル実装まで |
| 4. Power BI 検討 | 本計画外（別タスク。追加ライセンスが必要になり得るため） |
