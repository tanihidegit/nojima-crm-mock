# Opportunities List 設計書（Salesforce 実値確定・Outcome/LostReason 分離版）

- **状態**: PO 確定仕様（Item #39 e964）および Codex 独立設計協議を反映した実装整合版（HIGH schema PR 反映済み・実機適用は別途 PO 承認後）
- **追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95) / [Issue #60](https://github.com/tanihidegit/nojima-crm-mock/issues/60)
- **正本**: `provisioning/schema/lists.json` / `docs/contract/crm_contract.json`
- **関連**: [営業ボード Salesforce 整合設計（反映方式・ボード運用）](SALES_BOARD_SALESFORCE_ALIGNMENT.md) / [Sprint 2 詳細計画](SPRINT_2_PLAN.md) / [顧客データ管理 設計決定記録](../customer_data/CUSTOMER_LIFECYCLE_DESIGN.md)

> [!CAUTION]
> 本書および HIGH schema PR には、SharePoint 実機操作、実通信、権限変更、本番展開、実顧客データ（実名・住所・金額・実在担当者名等）の記載は一切含まない。実機適用は Codex 独立レビュー通過後、PO 承認ゲートを経て別途実施する。既存 3 リスト（`CustomersV1` / `Properties` / `WorkHistory`）および 11/30 限定利用 MVP は一切変更しない。

## 1. 目的と設計原則

画面表示ID・タイトル表記の共通正本は [業務ID採番・タイトル表記ルール](../conventions/business_id_naming.md) を参照する。

PR #101 は `WorkHistory` に商談フェーズ・商談見込日を持たせたが、`WorkHistory` 1 件につき商談情報は 1 組しか表現できない。顧客が複数の商談を持つ場合（OB 顧客のリフォーム再エントリーや複数物件の同時検討など）、また失注商談や工事未確定の商談を記録する場合に不足するため、商談を独立リスト `Opportunities`（表示名: `商談`）として定義する。

現行 Salesforce（`nojima-k`）の項目棚卸し実値および PO 確定仕様（Item #39 e964）に基づき、以下を設計原則として確定した。

- **独立リスト新設（案 A 確定）**: 既存 3 リスト（`CustomersV1` / `Properties` / `WorkHistory`）および `ActivityLogs` は無変更とし、商談を `Opportunities` として独立管理する。
- **フェーズと終了結果の二軸分離**: 営業プロセス進捗（`Phase` 7 段階: `1.資料請求/問い合わせ` 〜 `7.契約`）と商談結果（`Outcome` 4 値: `進行中` / `成約` / `失注` / `契約解除`）を分離し、失注時の直前フェーズを保持したまま `LostReason`（6 値）を記録できるようにする。
- **不変テキストキー併用**: `OpportunityId`（一意・索引）を業務キーとし、親顧客参照は `CustomerId`（Lookup → `CustomersV1.CustomerId`、`Title` 参照禁止）と不変テキストキー `CustomerCode`（必須・索引、`Properties`/`WorkHistory` と命名統一）を併用して Power Query 結合・5,000 件しきい値安全を担保する。
- **`YomiRank` と `Probability` の二重入力防止**: 営業現場の日常入力は `YomiRank`（`Close` / `A` / `B` / `C`）を主入力とし、`Probability`（0–100）は分析・自動換算用の任意補助列として位置付ける（現場に両方の必須入力を求めない）。
- **SharePoint 制約の遵守**: リスト内インデックス列は **13 列（上限 20 列以内）**、各ビューの Lookup/Person 列は **最大 2 列（上限 12 列以内）**、ビュー CAML での `<Neq>` 禁止（`Outcome = 進行中` 等の `<Eq>` / `<Or>` のみ）を徹底する。
- 本文中および合成サンプルはすべて完全架空データのみを使用する。

## 2. List と列定義（確定版・17 列＋標準 Title）

List 名: `Opportunities`（表示名: `商談`、テンプレート: `genericList`）。

| # | 内部名 | 表示名 | 型 | 必須 | 索引 | 一意 | 既定値 / 制約 | 選択肢 / 参照先 / 備考 |
|:---:|---|---|---|:---:|:---:|:---:|---|---|
| 0 | `Title` | 商談名 | 標準 Title | はい | — | — | SharePoint 組み込み | 例: `【新築工事】<顧客名>(架空) / 1.資料請求/問い合わせ` |
| 1 | `OpportunityId` | 商談ID | `Text` | はい | ○ | ○ | `^OPP-[0-9]{4,}$` | 業務キー |
| 2 | `CustomerId` | 取引先名 | `Lookup` | はい | ○ | — | — | `CustomersV1.CustomerId`（`Title` 参照禁止） |
| 3 | `CustomerCode` | 顧客ID(文字列) | `Text` | はい | ○ | — | — | Power Query 結合正本・REST `$filter` 用（`CustomerId` 展開キーと一致必須） |
| 4 | `Phase` | フェーズ | `Choice` | はい | ○ | — | 既定: `1.資料請求/問い合わせ` | `1.資料請求/問い合わせ` / `2.初回接客` / `3.資金計画` / `4.土地提案/決定` / `5.プラン申込/概算見積り` / `6.プラン修正/本見積り` / `7.契約` |
| 5 | `Outcome` | 終了区分 | `Choice` | はい | ○ | — | 既定: `進行中` | `進行中` / `成約` / `失注` / `契約解除` |
| 6 | `LostReason` | 失注理由 | `Choice` | いいえ | ○ | — | — | `融資不可` / `競合` / `家族の反対` / `計画中止` / `連絡不通` / `その他`（`Outcome=失注` 時に記録） |
| 7 | `WorkCategory` | 工事区分 | `Choice` | いいえ | ○ | — | — | `新築工事` / `リフォーム工事(100万円以上)` / `小口工事(100万円未満)` / `増改築工事` / `大規模リノベーション` |
| 8 | `SalesOwner` | 商談所有者 | `Text` | いいえ | ○ | — | — | 担当営業（`CustomersV1.SalesRep` と同じく Text 統一） |
| 9 | `YomiRank` | ヨミ管理 | `Choice` | いいえ | ○ | — | — | `Close` / `A` / `B` / `C`（※現場主入力。`Probability` と二重入力にしない） |
| 10 | `Probability` | 確度(%) | `Number` | いいえ | — | — | `min: 0`, `max: 100` | 任意補助列（分析・換算用。`YomiRank` 入力のみでも可） |
| 11 | `ExpectedCloseOn` | 完了予定日 | `DateTime` | いいえ | ○ | — | — | 日付運用 |
| 12 | `DesiredTiming` | 希望時期 | `Choice` | いいえ | ○ | — | — | `すぐにでも` / `半年以内` / `1年以内` / `2,3年以内` / `未定` |
| 13 | `DecisionMaker` | 決定権者 | `Text` | いいえ | — | — | `maxLength: 255` | SF 実態に合わせ Choice ではなく自由記述 Text に統一 |
| 14 | `LeadSource` | 反響媒体 | `Choice` | いいえ | ○ | — | — | `WEB検索` / `LINE` / `Instagram` / `YouTube` / `知人の紹介` / `業者からの紹介` / `イエタッグ` / `折込チラシ` / `建築現場を見て` / `その他` |
| 15 | `EstimatedAmount` | 見込金額 | `Number` | いいえ | — | — | — | 見込金額（円）。確定売上・契約金額と混同しない |
| 16 | `NextActionNote` | 次アクション・メモ | `Note` | いいえ | — | — | `maxLength: 2000` | 次回アクション・商談メモ |
| 17 | `WorkId` | 関連工事 | `Lookup` | いいえ | ○ | — | — | `WorkHistory.WorkId`（成約・工事化時に紐付け） |

- **合計インデックス数**: **13 / 20**（SharePoint 1 リスト上限 20 列以内。余剰 7 列）
  - 索引対象: `OpportunityId`, `CustomerId`, `CustomerCode`, `Phase`, `Outcome`, `LostReason`, `WorkCategory`, `SalesOwner`, `YomiRank`, `ExpectedCloseOn`, `DesiredTiming`, `LeadSource`, `WorkId`
- **Lookup / Person 列総数**: **2 列**（`CustomerId`, `WorkId`）— どのビューでも SharePoint 上限 12 列を確実に下回る。

### 2.1 標準ビュー定義（`provisioning/schema/lists.json`）

標準 CAML ビューとして以下 4 ビューを定義する（全ビュー `<Neq>` 禁止・先頭フィルター/ソート列は索引済み・Lookup/Person 最大 2 列）。なお、カンバン形式の `営業フェーズ別ボード`（`ViewType2: KANBAN`）は SharePoint UI 側で作成する（[SALES_BOARD_SALESFORCE_ALIGNMENT.md](SALES_BOARD_SALESFORCE_ALIGNMENT.md) §3）。

| ビュー名 | フィルター / グルーピング / 並び順（CAML 概要） | 先頭索引列 | Lookup/Person 数 | 用途 |
|---|---|---|:---:|---|
| `進行中の商談` | `Outcome = 進行中` / OrderBy `ExpectedCloseOn` | `Outcome`（Eq） | 1 (`CustomerId`) | 日常の進行中商談一覧 |
| `フェーズ別商談` | `Outcome = 進行中` / GroupBy `Phase` / OrderBy `ExpectedCloseOn` | `Outcome`（Eq） | 1 (`CustomerId`) | 標準一覧でのフェーズ別確認 |
| `顧客別商談` | OrderBy `CustomerCode`, `ExpectedCloseOn` | `CustomerCode` | 2 (`CustomerId`, `WorkId`) | 顧客単位の商談履歴確認 |
| `終了商談一覧` | `Outcome = 成約 OR 失注 OR 契約解除` / OrderBy `ExpectedCloseOn DESC` | `Outcome`（Eq×3 Or） | 2 (`CustomerId`, `WorkId`) | 成約・失注・契約解除の振り返り（`Neq` 不使用） |

## 3. 既存列との関係と移行方針

PR #101 で `WorkHistory` に追加済み（実機未適用）の `OpportunityPhase`（5 値）および `OpportunityExpectedCloseOn` との関係は以下の通りとする。

1. 既存 3 リスト（`CustomersV1` / `Properties` / `WorkHistory`）および `ActivityLogs` の列・Choice・ビュー・件数・契約は一切変更しない。
2. 移行は別途承認後に実施する。旧 `WorkHistory.OpportunityPhase`（5 値）と新 7 段階フェーズは 1 対 1 に対応しないため、確定できない項目は推測せず保留・確認とする。
3. 移行後の商談正本は `Opportunities.Phase` / `Opportunities.Outcome` / `Opportunities.ExpectedCloseOn` とし、`WorkHistory.OpportunityPhase` は互換期間終了後に PO 判断で非推奨化・整理する。

## 4. 営業フェーズ（7 段階）と終了区分（4 値）の確定仕様

旧設計（PR #174/PR #175）の 7 段階目 `クローズ済み` を **`7.契約`** へ改訂し、商談の終了結果（成約・失注・契約解除）を **`Outcome`** へ分離した。

| 順 | 確定 `Phase`（完全一致） | 位置付け | `Outcome` の典型値 |
|:---:|---|---|---|
| 1 | `1.資料請求/問い合わせ` | 既定値。反響受領・初回接点前 | `進行中` / `失注` |
| 2 | `2.初回接客` | 初回来場・ヒアリング | `進行中` / `失注` |
| 3 | `3.資金計画` | 資金計画・ローン事前審査 | `進行中` / `失注` |
| 4 | `4.土地提案/決定` | 土地紹介・敷地決定 | `進行中` / `失注` |
| 5 | `5.プラン申込/概算見積り` | プラン申込・概算提示 | `進行中` / `失注` |
| 6 | `6.プラン修正/本見積り` | 仕様調整・本見積り提示 | `進行中` / `失注` |
| 7 | `7.契約` | 契約締結到達 | `成約` / `契約解除`（契約手続き中は `進行中` も可） |

- **失注記録ルール**: どのフェーズで失注しても `Phase` は失注時点の直前フェーズを保持し、`Outcome = 失注` および `LostReason`（`融資不可` / `競合` / `家族の反対` / `計画中止` / `連絡不通` / `その他`）を記録する。これにより「どのフェーズで・何の理由で離脱したか」を正確に集計できる。

## 5. Salesforce 画面補助要素の整理（概要）

Salesforce 商談画面の補助要素の SharePoint 標準再現範囲・段階導入計画の詳細は [営業ボード Salesforce 整合設計](SALES_BOARD_SALESFORCE_ALIGNMENT.md) §4 に集約している。

| Salesforce 画面要素 | 実仕様（突合内容） | SharePoint 標準 UI での扱い（要点） |
|---|---|---|
| 工事区分定義バナー | `増改築工事` ＝ 図面作成のある確認申請必要物件、`大規模リノベーション` ＝ 図面作成のある確認申請不要物件 | モダンページのテキスト Web パーツ／案内枠で再現 |
| 成功へのガイダンス | 各フェーズの定義・次アクション指針 | モダンページの折りたたみ案内枠・一覧表で静的再現（動的切替は後続カスタム UI 検討） |
| 活動の記録／新規 ToDo | 商談に紐づく接点ログ・次回タスク | `ActivityLogs`（`NextActionDate` / `NextActionNote` 含む）で段階導入 |
| 物件情報／実績 | 顧客・工事に紐づく関連タブ | 既存 `Properties` / `WorkHistory` リスト（`CustomerCode` / `WorkId` で紐付け） |
| Chatter／ファイル／フェーズ履歴 | 共有メモ・添付文書・変更履歴 | SharePoint リストコメント・ドキュメントライブラリ／添付・標準バージョン履歴 |
| 入金管理／商談 StepMap | 入金状況・商談ステップ管理 | 標準リスト MVP 範囲外。後続フェーズで段階導入 |

## 6. 運用注記・後続タスク

1. **`YomiRank` と `Probability` の二重入力防止**:
   - 営業担当は `YomiRank`（`Close` / `A` / `B` / `C`）のみを入力すれば運用成立とする。`Probability` は任意補助列であり、ダッシュボード集計や Salesforce 移行データとの突合時にのみ使用する（手入力の重複を強制しない）。
2. **実機適用ゲート**:
   - 本 HIGH schema PR の Codex 独立レビュー完了・PO マージ承認後、別途実機適用手順（PO 承認ゲート・適用前記録・ロールバック手順付き）を経て `nojima-crm-sandbox` へ適用する。
3. **後続タスク**:
   - `schema_diff` の詳細チェック拡張（`maxLength` / `min` / `max` / ビュー差分検証等）は後続タスクとして切り出す。
   - `Opportunities` 向け列書式 JSON（`Phase` / `Outcome` / `YomiRank` バッジ）および Power Query 連携テンプレート拡張は実機適用後に段階導入する。
