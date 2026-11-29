# Opportunities List 設計案

**状態**: Sprint 2 の schema PR に向けた設計案（docs のみ）  
**追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)  
**基準**: `origin/main` `fed26a9`（2026-11-27）

> [!CAUTION]
> 本書は設計案であり、List/schema の変更・実機適用・移行・実データの使用は含まない。schema PR は HIGH として独立レビューを受け、実機適用は #11 の初回 live 承認後に別途判断する。

## 1. 目的と設計原則

PR #101 は WorkHistory に商談のフェーズ・見込日を持たせたが、WorkHistory 1行につき商談情報は1組しか表現できない。顧客が複数の商談を持つ場合、また失注商談や工事未確定の商談を記録する場合に不足するため、商談を独立 List にする案を示す。

- 商談は顧客に必ず属し、工事との紐付けは成約後に任意で行う。
- 1顧客に複数商談、1工事に関連する商談複数件を許容する。
- `OpportunityId` は業務キーとして保持し、SharePoint の内部 `Id` と区別する。
- 金額・確度・日付は未入力を許容する。見込金額を確定売上と混同しない。
- 定義・選択肢は案。Salesforce 実項目との突合と PO 確認を schema PR 前に行う。

## 2. List と列定義案

List 名: `Opportunities`。列型は SharePoint 標準列型を想定する。

| 内部名 | 表示名案 | 型 | 必須 | 備考 |
|---|---|---|:---:|---|
| `OpportunityId` | 商談ID | Text | はい | 業務キー。採番・一意性の実装方法は schema PR で確定 |
| `Title` | 商談名 | 標準 Title / Text | はい | SharePoint 標準列 |
| `CustomerId` | 顧客 | Lookup → `CustomersV1.CustomerId` | はい | 商談の親顧客 |
| `WorkId` | 工事 | Lookup → `WorkHistory.WorkId` | いいえ | 成約時に紐付け。商談中は空欄可 |
| `Phase` | 商談フェーズ | Choice | はい | 案: 資料請求／初回提案／見積提示／交渉中／成約／失注 |
| `EstimatedAmount` | 見込金額 | Number（円） | いいえ | 通貨表示・丸め規則は実装時に確認。確定売上ではない |
| `Probability` | 成約確度 | Number（0–100） | いいえ | パーセント値。範囲制約の実装可否は schema PR で確認 |
| `ExpectedCloseOn` | 成約予定日 | DateTime | いいえ | 日付のみの運用を想定。タイムゾーン・表示形式は実装時確認 |
| `AssignedTo` | 担当者 | Person | いいえ | 営業担当。未割当を許容 |
| `LostReason` | 失注理由 | Choice | いいえ | 価格／競合／タイミング／その他。失注時のみ使用する案 |

## 3. 既存列との関係と移行

PR #101 で WorkHistory に次の列が追加済み（実機未適用）: `OpportunityPhase`（見込み／提案中／商談中／成約／失注）、`OpportunityExpectedCloseOn`。

1. 新 List 作成時は既存 WorkHistory 列を削除・改名・型変更しない（既存列を変更しない原則）。
2. 移行は別途承認された後、各 WorkHistory 行の既存値を対応する Opportunity レコードへ写す。旧値は情報が粗いため、値を機械的に一意な詳細 Phase に変換できない場合は「要確認」として保留し、推測で補完しない。
3. 1工事に複数商談がある履歴は、旧列から件数や分割を復元できない。利用者または Salesforce の記録で確認できるものだけ複数レコード化し、未確認分は移行対象外として記録する。
4. `OpportunityExpectedCloseOn` は対応する商談の `ExpectedCloseOn` に移す。複数商談に同じ日付を複製しない。
5. `OpportunityId` と新しい顧客・工事 Lookup の対応表、件数照合、未対応値一覧を移行仕様に残す。移行の実行は本書の対象外。

### `WorkHistory.OpportunityPhase` の扱い

**推奨: 互換期間は併存し、新 List の運用・移行検証後に非推奨化する。** WorkHistory を商談情報の正本として長期併存させると二重入力・値不一致が起こるため、併存は移行・画面切替の期間に限定する。Sprint 2 Day 5–6 は既存列の定義を変えず、schema/docs に非推奨マーカーを付ける案をレビューする。削除は別途判断・承認が必要。

移行後の正本案は `Opportunities.Phase` と `Opportunities.ExpectedCloseOn`。WorkHistory の `OpportunityPhase` / `OpportunityExpectedCloseOn` は既存レコードとの互換・照合用に残し、新規入力を停止する時期と停止方法は PO が決定する。

## 4. Choice の整合確認

2026-11-27 の顧客ライフサイクル設計記録は Salesforce 由来の7段階（資料請求/問い合わせ、初回接客、資金計画、土地提案/決定、プラン申込/概算見積り、プラン修正/本見積り、契約）を記録している。本書の6値は Sprint 2 の列案であり、そのまま確定値として扱わない。schema PR 前に PO が6値へ集約するか7段階を採用するかを決め、各値の対応表を残す。既存 `OpportunityPhase` の値も保持し、値の置換はしない。

## 5. 未決事項・受入条件

- Salesforce のオブジェクト・実項目・フェーズ値との突合（PO 提供待ち）。
- SharePoint Lookup の参照先・索引、業務キーの一意性、数値範囲制約を schema / contract / loader でどこまで表現できるか。
- 「成約」商談と WorkHistory の作成関係（1商談→1工事か、複数工事を許すか）。
- 失注以外の終了・保留状態が必要か。

schema PR の受入条件: 既存 List の列・選択肢は無変更、合成データのみ、列定義と Choice 対応表が PO 確認済み、schema_diff と関連 CI が成功、独立レビューの指摘を解消すること。

## 6. 確定内容（PO 承認 Item #34・2026-11-29）

PO 承認により案A（独立 List `Opportunities`＋7段階営業ボード、`CustomersV1` 不変・Salesforce 構造準拠）を採用。本書 §2・§4 の案は次で置き換える（既存 List・既存列・既存 Choice は無変更、追加のみ）。

| 表示名 | 内部名 | 型 | 必須 | 選択肢 / 制約 | 索引 |
|---|---|---|:---:|---|:---:|
| 商談名 | `Title` | 標準 Title | はい | 例: `【新築工事】<架空顧客名> / 1.資料請求/問い合わせ`（schema には宣言しない標準列） | — |
| 商談ID | `OpportunityId` | Text | はい | 一意。`OPP-0001` 形式 | 一意 |
| 取引先名 | `CustomerId` | Lookup → `CustomersV1.CustomerId` | はい | | 索引 |
| フェーズ | `Phase` | Choice | はい | `1.資料請求/問い合わせ` / `2.初回接客` / `3.資金計画` / `4.土地提案/決定` / `5.プラン申込/概算見積り` / `6.プラン修正/本見積り` / `クローズ済み` | 索引 |
| 工事区分 | `WorkCategory` | Choice | いいえ | `新築工事` / `増改築工事` / `大規模リノベーション` / `その他` | — |
| 商談所有者 | `SalesOwner` | Text（`CustomersV1.SalesRep` と同型） | いいえ | | 索引 |
| ヨミ管理 | `YomiRank` | Choice | いいえ | `A` / `B` / `C` / `D` / `未設定` | — |
| 確度(%) | `Probability` | Number | いいえ | 0〜100 | — |
| 完了予定日 | `ExpectedCloseOn` | DateTime | いいえ | | 索引 |
| 希望時期 | `DesiredTiming` | Choice | いいえ | `半年以内` / `1年以内` / `2年以内` / `未定` | — |
| 決定権者 | `DecisionMaker` | Choice | いいえ | `本人` / `妻` / `夫` / `夫婦` / `親族` / `法人代表` / `その他` | — |
| 見込金額 | `EstimatedAmount` | Number | いいえ | 確定売上ではない | — |
| 次アクション・メモ | `NextActionNote` | Note | いいえ | 最大2000文字 | — |
| 関連工事 | `WorkId` | Lookup → `WorkHistory.WorkId` | いいえ | 成約後の紐付け用 | 索引 |

- ビュー: `営業フェーズ別ボード`（CAML `GroupBy` = `Phase`、`ExpectedCloseOn` 昇順、先頭の FieldRef は索引列 `Phase`）。
- 失注は専用 Phase を持たず `クローズ済み` に含める（Salesforce 7段階準拠）。失注理由列は本 PR の対象外。
- 合成データ: `provisioning/sample/opportunities.csv`（14件・全フェーズ各2件・既存サンプル顧客/工事のみ参照・全行 `(架空)`）。
- `WorkHistory.OpportunityPhase` の扱い（§3）は変更しない。実機適用は別途承認後。
