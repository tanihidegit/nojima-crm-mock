# Opportunities List 設計書（Salesforce 商談画面突合版）

- **状態**: Salesforce 実画面との突合結果を反映した Sprint 2 schema PR 向け設計確定版（docs のみ・LOW）
- **追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95) / [Issue #60](https://github.com/tanihidegit/nojima-crm-mock/issues/60)
- **基準**: `origin/main` `4ebcbce`（2026-11-29）
- **関連**: [営業ボード Salesforce 整合設計（案A/B/C比較・適用計画）](SALES_BOARD_SALESFORCE_ALIGNMENT.md) / [Sprint 2 詳細計画](SPRINT_2_PLAN.md) / [顧客データ管理 設計決定記録](../customer_data/CUSTOMER_LIFECYCLE_DESIGN.md)

> [!CAUTION]
> 本書は設計書（docs のみ）であり、List / schema の変更、SharePoint 実機適用、実通信、データ移行、権限変更、実顧客データ（実名・実在担当者名等）の記載は一切含まない。schema PR は **HIGH** として独立レビュー（Codex）を受け、実機適用は PO 承認ゲート後に別途判断する。

## 1. 目的と設計原則

PR #101 は `WorkHistory` に商談フェーズ・商談見込日を持たせたが、`WorkHistory` 1件につき商談情報は 1 組しか表現できない。顧客が複数の商談を持つ場合（OB 顧客のリフォーム再エントリーや複数物件の同時検討など）、また失注商談や工事未確定の商談を記録する場合に不足するため、商談を独立リスト `Opportunities` とする設計を定める。

PO から提供された現行 Salesforce 商談画面のスクリーンショットとの突合結果を受け、本版（2026-11-29 更新）では旧案（PR #152）の仮 6 値フェーズ・仮項目を **Salesforce 実仕様の 7 段階フェーズおよび基本項目**へ更新した。

- 商談は必ず親顧客（`CustomersV1`）に属し、工事（`WorkHistory`）との紐付けは契約・工事化時に任意で行う。
- 1 顧客に複数商談、1 工事に関連する複数商談を許容する。
- `OpportunityId` は業務キーとして保持し、SharePoint の内部 `Id` と区別する。
- 金額・確度・日付・ヨミ管理等の任意列は未入力を許容する。見込金額を確定売上・契約金額と混同しない。
- フェーズ表記および基本項目は Salesforce 実画面との突合結果を正とする。スクリーンショット 1 枚から読み切れない選択肢一覧・細部は「要 PO 確認」として明示し、推測で固定しない。
- 本文中の例示はすべて完全架空・汎用表記のみを使用する。

## 2. List と列定義（Salesforce 突合版）

List 名: `Opportunities`（表示名案: `商談`）。列型は SharePoint 標準列型を想定する。

| 内部名 | 表示名案 | Salesforce 対応項目 | 型 | 必須 | 備考・確定状況 |
|---|---|---|---|:---:|---|
| `OpportunityId` | 商談ID | （CRM 業務キー） | Text | はい | 一意・索引想定。採番規則・一意性実装は schema PR で確定 |
| `Title` | 商談名 | 商談名 | 標準 Title / Text | はい | 命名例: `【新築工事】<顧客名> / <フェーズ>`（架空例: `【新築工事】山田 太郎（架空） / 1.資料請求/問い合わせ`） |
| `CustomerId` | 取引先名 | 取引先名 | Lookup → `CustomersV1.CustomerId` | はい | 親顧客参照。※`Properties`/`WorkHistory` 式の `Customer`+`CustomerCode` と `ActivityLogs` 式の `CustomerId` Lookup の整合方針は schema PR 前に確定 |
| `WorkId` | 関連工事 | 実績（関連タブ） | Lookup → `WorkHistory.WorkId` | いいえ | 契約・工事化時に紐付け。商談中は空欄可 |
| `AssignedTo` | 商談 所有者 | 商談 所有者 | Person（User）または Text | いいえ | 担当営業。未割当を許容。※`CustomersV1.SalesRep`（Text）と `ActivityLogs.AssignedTo`（User）のどちらに揃えるかは要 PO 確認 |
| `Phase` | フェーズ | フェーズ | Choice | はい | **確定 7 段階（完全一致表記、§4 参照）** |
| `ForecastCategory` | ヨミ管理 | ヨミ管理 | Choice | いいえ | 例: `A` / `B` / `C` 等。**正確な全選択肢一覧は要 PO 確認** |
| `Probability` | 確度 (%) | 確度 (%) | Number（0–100） | いいえ | 例: `10`（10%）。パーセント表記・範囲制約（0–100）の `provision.py` 反映可否は schema PR で確認 |
| `ExpectedCloseOn` | 完了予定日 | 完了予定日 | DateTime | いいえ | 日付のみの運用を想定。タイムゾーン・表示形式は実装時確認 |
| `DesiredTiming` | 希望時期 | 希望時期 | Choice または Text | いいえ | 例: `1年以内` 等。**型（Choice/Text）と正確な全選択肢一覧は要 PO 確認** |
| `DecisionMaker` | 決定権者 | 決定権者 | Choice または Text | いいえ | 例: `夫` / `妻` / `本人` 等。**型（Choice/Text）と正確な全選択肢一覧・自由入力可否は要 PO 確認** |
| `EstimatedAmount` | 見込金額 | （金額・CRM 拡張） | Number（円） | いいえ | 通貨表示・丸め規則は実装時確認。確定売上・契約金額ではない |
| `LostReason` | 失注理由 | （失注時記録・CRM 拡張） | Choice | いいえ | 案: `価格` / `競合` / `タイミング` / `その他`。`クローズ済み` のうち失注時のみ使用する案 |

### 2.1 追加検討列（schema PR 前に要 PO 確認）

| 内部名案 | 表示名案 | 型案 | 検討理由 |
|---|---|---|---|
| `CloseResult` | クローズ結果 | Choice（案: `成約` / `失注` / `保留`） | Salesforce 確定 7 段階目の表記が `クローズ済み`（単一値）のため、成約クローズと失注クローズを一覧・集計で明確に区別する列が必要か確認 |
| `WorkCategory` | 工事区分 | Choice（案: `新築工事` / `増改築工事` / `大規模リノベーション` / `小口工事`） | 商談名プレフィックス（例: `【新築工事】`）および画面バナーの工事区分定義を、集計可能な独立列として持つか確認 |
| `RunId` | 実行ID | Text（索引） | 合成データ投入・移行 dry-run 時のロールバック単位として既存 3 リスト（`CustomersV1` / `Properties` / `WorkHistory`）と揃えるか確認 |

## 3. 既存列との関係と移行方針

PR #101 で `WorkHistory` に次の列が追加済み（実機未適用）である: `OpportunityPhase`（`見込み` / `提案中` / `商談中` / `成約` / `失注`）、`OpportunityExpectedCloseOn`。

1. 新リスト作成時は既存 `WorkHistory` 列および `CustomersV1` 列を削除・改名・型変更・Choice 変更しない（既存列を変更しない原則）。
2. 移行は別途承認された後、各 `WorkHistory` 項目の既存値を対応する `Opportunities` 項目へ写す。旧 `OpportunityPhase`（5 値）は粒度が粗く、7 段階フェーズへ機械的に一意変換できないため、確定できない項目は「要確認」として保留し、推測で補完しない。
3. 1 工事に複数商談がある履歴は、旧列から件数や分割を復元できない。利用者または Salesforce の記録で確認できるものだけ複数項目化し、未確認分は移行対象外として記録する。
4. `OpportunityExpectedCloseOn` は対応する商談の `ExpectedCloseOn` に移す。複数商談に同じ日付を複製しない。
5. `OpportunityId` と新しい顧客・工事の参照列の対応表、件数照合、未対応値一覧を移行仕様に残す。移行の実行は本書の対象外。

### 3.1 `WorkHistory.OpportunityPhase` の扱い

**推奨: 互換期間は併存し、新リストの運用・移行検証後に非推奨化する。** `WorkHistory` を商談情報の正本として長期併存させると二重入力・値不一致が起こるため、併存は移行・画面切替の期間に限定する。Sprint 2 Day 5–6 は既存列の定義を変えず、schema/docs に非推奨マーカーを付ける案をレビューする。削除は別途判断・承認が必要。

移行後の正本案は `Opportunities.Phase` と `Opportunities.ExpectedCloseOn` とする。`WorkHistory` の `OpportunityPhase` / `OpportunityExpectedCloseOn` は既存データとの互換・照合用に残し、新規入力を停止する時期と停止方法は PO が決定する。

## 4. 営業フェーズ（7 段階）の確定仕様と既存案との差分

PO 提供の Salesforce 商談画面より、営業フェーズは次の **7 段階・完全一致表記**で確定した。

| 順 | 確定 `Phase` 表記（完全一致） | 旧 `OPPORTUNITIES_LIST_DESIGN.md`（PR #152）6 値案 | 旧 `CUSTOMER_LIFECYCLE_DESIGN.md`（2026-11-27）7 段階表記 | 既存 `WorkHistory.OpportunityPhase`（PR #101・5 値）との粗対応 |
|:---:|---|---|---|---|
| 1 | `1.資料請求/問い合わせ` | `資料請求` | 資料請求/問い合わせ（番号なし） | `見込み`（1対多・機械変換不可） |
| 2 | `2.初回接客` | `初回提案`（粒度差あり） | 初回接客（番号なし） | `見込み` / `提案中`（機械変換不可） |
| 3 | `3.資金計画` | （該当なし・`初回提案`等に混在） | 資金計画（番号なし） | `提案中` / `商談中`（機械変換不可） |
| 4 | `4.土地提案/決定` | （該当なし・`初回提案`等に混在） | 土地提案/決定（番号なし） | `提案中` / `商談中`（機械変換不可） |
| 5 | `5.プラン申込/概算見積り` | `見積提示` | プラン申込/概算見積り（番号なし） | `提案中` / `商談中`（機械変換不可） |
| 6 | `6.プラン修正/本見積り` | `交渉中`（粒度差あり） | プラン修正/本見積り（番号なし） | `商談中`（機械変換不可） |
| 7 | `クローズ済み` | `成約` / `失注`（2 値に分離） | **契約**（番号なし・成約のみ想定） | `成約` / `失注`（2 値に分離） |

### 4.1 既存案からの主な変更点

1. **PR #152 の 6 値案を廃止し、Salesforce 実画面の 7 段階完全一致表記を採用**: 住宅建築業務に特有の「資金計画」「土地提案/決定」「概算見積り→本見積り」の段階を欠落させず、営業現場が Salesforce と同一の感覚で進捗を判断できるようにする。
2. **番号接頭辞（`1.` 〜 `6.`）の明示**: `CUSTOMER_LIFECYCLE_DESIGN.md`（2026-11-27）では番号なしで記録されていたが、Salesforce 実画面に合わせ 1〜6 段階には半角数字＋ドット（`1.` 〜 `6.`）を付与し、7 段階目は番号なしの `クローズ済み` とする。
3. **7 段階目の表記変更（`契約` → `クローズ済み`）**:
   - 旧 7 段階表記では 7 段階目を「契約」としていたが、Salesforce 実画面では `クローズ済み` 表記である。
   - `クローズ済み` には成約クローズ（契約成立）と失注クローズの両方が含まれ得るため、成約・失注を識別する手段（`CloseResult` 列の追加、または `LostReason` / `WorkId` 紐付け有無での判定）を schema PR 前に PO 確認する。
4. **既存 Choice 列の非変更**: `WorkHistory.OpportunityPhase`（5 値）および `CustomersV1.CustomerStatus`（4 値: `OB` / `商談中` / `見込み` / `小口のみ`）は既存資産・テスト・Excel 連動を保護するため一切変更しない。

## 5. Salesforce 画面補助要素の整理（概要）

Salesforce 商談画面には基本項目とフェーズ以外にも、営業実務を支える補助要素が存在する。SharePoint 標準機能での再現範囲・制約・段階導入計画の詳細は [営業ボード Salesforce 整合設計](SALES_BOARD_SALESFORCE_ALIGNMENT.md) §4 に集約している。

| Salesforce 画面要素 | 実仕様（突合内容） | SharePoint 標準 UI での扱い（要点） |
|---|---|---|
| 工事区分定義バナー | `増改築工事` ＝ 図面作成のある確認申請必要物件、`大規模リノベーション` ＝ 図面作成のある確認申請不要物件 | モダンページのテキスト Web パーツ／案内枠で再現（リスト単体画面には固定挿入できない制約あり） |
| 成功へのガイダンス | 各フェーズの定義・次アクション指針（例: `1.資料請求/問い合わせ` ＝ 資料請求・問い合わせ受領済み、初回来店促進中・展示会参加） | モダンページの折りたたみ案内枠・一覧表で静的再現。フェーズ選択連動の動的切替は標準不可（後続カスタム UI 検討） |
| 活動の記録／新規 ToDo | 商談に紐づく接点ログ・次回タスク | Sprint 1 設計済み `ActivityLogs`（`NextActionDate` / `NextActionNote` 含む）で段階導入 |
| 物件情報／実績 | 顧客・工事に紐づく関連タブ | 既存 `Properties` / `WorkHistory` リスト（顧客カルテ経由。自動連動はカスタム UI PoC 領域） |
| Chatter／ファイル／フェーズ履歴 | 共有メモ・添付文書・変更履歴 | SharePoint リストコメント・ドキュメントライブラリ／添付・標準バージョン履歴で代替検討 |
| 入金管理／商談 StepMap | 入金状況・商談ステップ管理 | 標準リスト MVP 範囲外。後続フェーズ（`Contracts` / 請求管理、チェックリストまたはカスタム UI）で段階導入 |

## 6. 未決事項・受入条件

### 6.1 PO 判断・確認が必要な未決事項

1. **実機反映方式の選択（承認ゲート）**: 案 A（独立 `Opportunities` リスト新設・推奨）か、案 B（既存 `CustomersV1` への営業フェーズ列＋ビュー追加・クイック案）かの決定（[SALES_BOARD_SALESFORCE_ALIGNMENT.md](SALES_BOARD_SALESFORCE_ALIGNMENT.md) §2）。
2. **画像 1 枚から読み切れない Choice / 項目仕様の確定**:
   - `ヨミ管理`（`ForecastCategory`）の正確な全選択肢一覧（例: `A` / `B` / `C` 以外の有無）
   - `希望時期`（`DesiredTiming`）の型（Choice / Text）と正確な全選択肢一覧
   - `決定権者`（`DecisionMaker`）の型（Choice / Text）、正確な全選択肢一覧、自由入力可否
   - `クローズ済み` の成約／失注／保留を判別する列（`CloseResult` 等）の要否
   - 工事区分列（`WorkCategory`）の要否と商談名プレフィックス規則（`【新築工事】` 以外の表記）
   - フェーズ 2〜7 の「成功へのガイダンス」公式文言
3. **スキーマ実装上の整合確認**:
   - `AssignedTo` の型を `User`（`ActivityLogs` 準拠）とするか `Text`（`CustomersV1.SalesRep` 準拠）とするか
   - 親顧客参照を `CustomerId` 単一 Lookup（`ActivityLogs` 準拠）とするか、`Customer` + `CustomerCode` の併用（`Properties`/`WorkHistory` 準拠）とするか
   - SharePoint 参照列の索引、業務キー一意性、数値範囲制約（0–100）を schema / contract / provision / loader でどこまで表現できるか
   - 成約商談と `WorkHistory` の作成関係（1 商談 → 1 工事か、複数工事を許すか）

### 6.2 schema PR の受入条件

- 既存リスト（`CustomersV1` / `Properties` / `WorkHistory` / `ActivityLogs`）の既存列・既存 Choice は無変更であること（追加のみ）。
- 合成データのみを使用し、実顧客データ・実在担当者名を含まないこと。
- 列定義・確定 7 段階フェーズ・未決 Choice の扱いが PO 確認済みであること（未確定項目は仮固定せず保留方針を明記）。
- `schema_diff`・データ契約検証・関連オフラインテストが全通過すること。
- Codex 独立レビューで BLOCKER / MAJOR 0 件・全指摘解消済みであること（マージは PO 判断）。
