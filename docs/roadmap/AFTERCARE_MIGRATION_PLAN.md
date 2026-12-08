# Aftercare 移行・導入計画（Salesforce → Aftercare List）

- **状態**: 計画案（docs のみ・LOW）。実データ取扱・実通信・実機適用は含まない
- **追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95) / [Issue #60](https://github.com/tanihidegit/nojima-crm-mock/issues/60)
- **関連**: [Aftercare List 設計](AFTERCARE_LIST_DESIGN.md) / [UI モック](AFTERCARE_UI_MOCK.md) / [Issue #95 Sprint 計画](ISSUE_95_SPRINT_PLAN.md) / [Sprint 2 詳細計画](SPRINT_2_PLAN.md)

> [!CAUTION]
> 本書は計画のみ。Salesforce への接続、実データの抽出・投入、schema 変更、権限変更は行わない。それぞれ PO／管理者の個別承認後に別途実施する。

## 1. 対象

画面表示ID・タイトル表記の共通正本は [業務ID採番・タイトル表記ルール](../conventions/business_id_naming.md) を参照する。

- Salesforce 実データのアフター管理 **1,183 件**（棚卸し item #35）。
- 前提として、`Opportunities`（商談）・`Contracts`（契約）の schema（Sprint 2）と、`WorkHistory.WorkStatus` 8 フェーズ（PR #177）が先行して整備されていること。

## 2. 実装時期の提案

| スプリント | 日程 | Aftercare での作業 |
|---|---|---|
| Sprint 2 | 12/8–12/14 | **PO 判断の取得のみ**（List 方針・Choice 原値・保証期間の管理場所）。実装は入れない（Opportunities／Contracts が主対象のため） |
| **Sprint 3（推奨）** | 12/22–12/28 | Aftercare schema PR（HIGH・独立レビュー）→ 合成データ dry-run → `dash_live_after` の参照元切替（ローカル実装） |
| Sprint 3 以降 | 1月〜 | 実データ移行（承認後）、`AfterServiceStatus` 新規入力停止・非推奨化 |

**Sprint 3 を推奨する理由**: ①Sprint 2 は Opportunities／Contracts で枠が埋まっている ②`Aftercare` は `WorkHistory`（および顧客）への必須 Lookup を持つため、工事側の整備（#177）後が安全 ③Sprint 3 はダッシュボード v2（新列の実データ連動）で、`dash_live_after` の切替と同時に進められる。

## 3. SF → Aftercare マッピング表

> [!IMPORTANT]
> Salesforce 側の API 名・選択肢原値は棚卸し結果（item #35）で確定するまで **仮置き**。下表の「SF 項目（仮）」は推測を含み、実オブジェクトの項目一覧と突合してから確定する。

| Aftercare 列 | 型 | SF 項目（仮） | 変換・規則 | 欠損時 |
|---|---|---|---|---|
| `AftercareId` | Text | SF レコード ID（または新規採番） | SF ID を保持するか新規採番かを要 PO 確認。再実行時の冪等性のため SF ID を別列で持つ案も検討 | 必須。生成 |
| `Title` | Text | 件名／名前 | そのまま。空は区分＋受付日で生成 | 生成 |
| `CustomerId` | Lookup | 取引先（顧客）参照 | `CustomersV1.CustomerId` へ突合（§4） | **保留一覧へ**（取込しない） |
| `WorkId` | Lookup | 物件／工事参照 | `WorkHistory.WorkId` へ突合（§4） | **保留一覧へ**（取込しない） |
| `Status` | Choice | 状況／対応状況 | 値マップ表（§3.1）。未マップは保留 | 保留 |
| `Category` | Choice | 種別／区分 | 値マップ表（§3.1）。未マップは `その他` | `その他` |
| `ReportedOn` | DateTime | 受付日／作成日 | JST 変換・日付形式統一。作成日で代用する場合は注記 | 作成日で代用（要 PO 承認） |
| `RespondedOn` | DateTime | 初回対応日（有れば） | 有る場合のみ | 空欄 |
| `CompletedOn` | DateTime | 完了日／完了日時 | `ReportedOn` 以降を検証 | 空欄 |
| `AssignedTo` | Person | 所有者／担当者 | SF ユーザー→M365 ユーザー対応表で変換 | 空欄＋未対応一覧 |
| `WarrantyApplicable` | Boolean | 保証対象（有れば） | 真偽へ正規化 | 空欄（`いいえ` 扱いにしない） |
| `Summary` | Note | 内容／説明 | 10,000 字超は切詰めず、超過件数を報告（要 PO 判断） | 空欄 |
| `NextFollowUpDate` | DateTime | 次回予定日（有れば） | 有る場合のみ | 空欄 |
| `PriorityLevel` | Choice | 優先度（有れば） | `高`/`中`/`低` へ | 空欄 |
| `RunId` | Text | （移行側付与） | 実行単位の ID。ロールバック用 | 必須（移行時） |

### 3.1 Choice 値マップ（案・要確定）

| 項目 | 新 List の値 | SF 原値との対応 |
|---|---|---|
| `Status` | `未対応` / `対応中` / `完了` / `保留` / `キャンセル` | SF の選択肢一覧を取得後に 1 対 1 で確定。対応が曖昧な値は保留一覧へ |
| `Category` | `定期点検` / `修理` / `クレーム` / `相談` / `保証対応` / `その他` | 同上。マップ外は `その他`（元値は `Summary` 先頭に注記する案） |

## 4. 顧客・工事の突合

1. 突合キー候補: SF の取引先 ID／物件 ID → CRM 側の既存移行対応表（`CustomersV1`／`WorkHistory` 移行時に保持した SF ID または `CustomerCode`／`WorkId`）。
2. 突合は完全一致のみ。名称の部分一致・推測補完はしない。
3. 1 件のアフターが複数工事に該当し得る場合、または工事が特定できない場合は **保留一覧**に出し、PO／現場で確定後に再投入する。
4. 突合の前提となる顧客・工事の移行が未完了の場合、`Aftercare` の投入は行わない。

## 5. 移行手順（概要）

| 段階 | 内容 | 承認 |
|---|---|---|
| 1. 抽出 | SF からアフター管理 1,183 件を CSV で取得（PO／管理者が実施、実データは repo にコミットしない） | PO／管理者 |
| 2. 突合 | §4 の顧客・工事突合。保留／除外一覧を作成 | — |
| 3. 変換 | §3 のマッピングで整形。検証ルール（日付順序・Choice・文字数）を適用 | — |
| 4. dry-run | **合成データのみ**で loader を検証（実データ不使用）。`RunId` ロールバックの確認 | — |
| 5. 本投入 | 承認後、`RunId` を付与して投入。件数照合 | PO 承認ゲート |
| 6. 検証 | 件数・サンプル目視・ダッシュボード指標の SF 値との比較 | PO |
| 7. 切替 | `AfterServiceStatus` の新規入力停止、旧列の非推奨化 | PO |

### 5.1 件数照合（完了条件）

`抽出件数 1,183 ＝ 取込件数 ＋ 保留件数 ＋ 除外件数`。保留・除外の理由別内訳を報告し、取込件数と `RunId` 単位の件数が一致すること。

### 5.2 `WorkHistory.AfterServiceStatus` の扱い

[List 設計 §3](AFTERCARE_LIST_DESIGN.md) のとおり、既存列は変更せず併存。移行完了後に新規入力を停止し、非推奨化・削除は別途 PO 判断とする。SF のアフター管理 1,183 件は **`Aftercare` にのみ**取り込み、`AfterServiceStatus` へ二重投入しない。

## 6. リスクと未決事項

| リスク／未決 | 対応案 |
|---|---|
| SF の項目・選択肢が仮置きと異なる | 抽出前に項目一覧（スキーマ）を PO から受領し §3 を更新。確定前は schema PR を出さない |
| 顧客・工事の突合率が低い | 保留一覧を現場へ返し確定。突合不能分は投入対象外として明記 |
| `Summary` が 10,000 字超 | 切詰めず件数報告 → PO 判断（添付化・分割等） |
| 個人情報を含む実データの取扱い | repo へコミットしない。合成データで検証。取扱手順は PO／管理者の承認下 |
| SharePoint リストビューしきい値（5,000 件） | 1,183 件は余裕があるが、`ReportedOn`／`CustomerId`／`WorkId`／`Status` の索引を設ける |
| 二重管理の再発 | 新規入力停止日を PO が決定し周知。ダッシュボードは二重カウントしない（UI モック §2.3） |

### 6.1 PO 判断事項（再掲）

1. SF 項目一覧・Choice 原値の提供と、`Status`／`Category` のマップ確定。
2. `AftercareId` の採番方針（SF ID 保持か新規採番か）。
3. 突合不能・複数該当分の扱い、`Summary` 超過分の扱い。
4. 実データ抽出・投入の承認、実施日。
5. 実装を Sprint 3 とする方針の承認。
