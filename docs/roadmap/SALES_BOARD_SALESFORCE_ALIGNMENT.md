# 営業ボード Salesforce 整合設計（7段階フェーズ・Outcome分離・SF実値確定版）

- **状態**: PO 確定仕様（Item #39 e964: 案 A 独立 `Opportunities` リスト採択＋SF 実値確定＋`Outcome`/`LostReason` 分離）反映版
- **追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95) / [Issue #60](https://github.com/tanihidegit/nojima-crm-mock/issues/60)
- **正本**: `provisioning/schema/lists.json` / [Opportunities List 設計書](OPPORTUNITIES_LIST_DESIGN.md)
- **関連**: [SharePoint ボードビュー定義案](../dashboard/SP_BOARD_VIEW_PROPOSAL.md) / [SharePoint ボードビュー適用手順](../dashboard/SP_BOARD_VIEW_APPLY_PROCEDURE_PO_APPROVAL.md) / [顧客データ管理 設計決定記録](../customer_data/CUSTOMER_LIFECYCLE_DESIGN.md) / [Issue #95 スプリント計画](ISSUE_95_SPRINT_PLAN.md)

> [!CAUTION]
> **実機適用は別途 PO 承認ゲート後に実施する。** SharePoint 実機操作、実通信、本番展開、権限変更、実顧客データ（実名・住所・金額・実在担当者名等）の記載は一切行っていない。既存 3 リスト（`CustomersV1` / `Properties` / `WorkHistory`）および 11/30 限定利用 MVP は完全不変を維持する。

---

## 1. 背景と現状・Salesforce 商談画面の差分

現行 Salesforce（`nojima-k`）の商談画面および項目棚卸し実値に基づき、検証環境（`nojima-crm-sandbox`）の営業用ボード・商談管理を Salesforce 実仕様へ整合させる。

### 1.1 現状（11/30 MVP 時点の検証環境・完全不変）

- 対象サイト: `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`（合成データ 30 件で動作確認済み）
- 既存の顧客向けボード: `顧客V1(検証用)`（`CustomersV1`）の `顧客ステータス別ボード`
- ボード列（`CustomerStatus`・Choice 4 値）: `OB` / `商談中` / `見込み` / `小口のみ`
- 役割分離:
  - `CustomerStatus` は「顧客と当社の関係区分（ライフサイクル上の顧客セグメント）」として不変維持する。
  - 営業商談の 7 段階進捗および終了結果（成約・失注・契約解除）は独立リスト `Opportunities`（`商談`）で管理する。

### 1.2 Salesforce 商談実仕様との突合結果（PO 確定）

| 観点 | 既存 `CustomersV1`（不変） | 確定 `Opportunities`（SF 実値準拠） |
|---|---|---|
| 管理単位（粒度） | 1 顧客 = 1 項目 | 1 商談 = 1 項目（1 顧客に複数商談可） |
| 営業フェーズ（`Phase`） | `CustomerStatus` 4 値（関係区分） | **7 段階・既定値 `1.資料請求/問い合わせ`**:<br>1. `1.資料請求/問い合わせ`<br>2. `2.初回接客`<br>3. `3.資金計画`<br>4. `4.土地提案/決定`<br>5. `5.プラン申込/概算見積り`<br>6. `6.プラン修正/本見積り`<br>7. `7.契約`（※旧 `クローズ済み` を改訂） |
| 終了結果（`Outcome`） | なし | **4 値・必須・索引・既定値 `進行中`**: `進行中` / `成約` / `失注` / `契約解除` |
| 失注理由（`LostReason`） | なし | **6 値・任意・索引**: `融資不可` / `競合` / `家族の反対` / `計画中止` / `連絡不通` / `その他` |
| ヨミ管理（`YomiRank`） | なし | **4 値・任意・索引**: `Close` / `A` / `B` / `C`（※`Probability` と二重入力にしない） |
| 希望時期（`DesiredTiming`） | なし | **5 値・任意・索引**: `すぐにでも` / `半年以内` / `1年以内` / `2,3年以内` / `未定` |
| 工事区分（`WorkCategory`） | なし | **5 値・任意・索引**: `新築工事` / `リフォーム工事(100万円以上)` / `小口工事(100万円未満)` / `増改築工事` / `大規模リノベーション` |
| 決定権者（`DecisionMaker`） | なし | **Text（最大 255 文字）・任意**（自由記述へ統一） |
| 反響媒体（`LeadSource`） | なし | **10 値・任意・索引**: `WEB検索` / `LINE` / `Instagram` / `YouTube` / `知人の紹介` / `業者からの紹介` / `イエタッグ` / `折込チラシ` / `建築現場を見て` / `その他` |
| 親顧客キー | `CustomerId` | `CustomerId`（Lookup → `CustomersV1.CustomerId`）＋ **`CustomerCode`（Text 必須・索引・Power Query 結合正本）** |

---

## 2. 反映方式の決定（案 A 採択・案 C 禁止）

| 評価軸 | **案 A（採択確定）**: 独立リスト `Opportunities` 新設 | 案 B（見送り）: `CustomersV1` 列＋ビュー追加 | 案 C（禁止）: `CustomerStatus` 書換え |
|---|---|---|---|
| 1 顧客・複数商談 | **対応可**（OB 再商談・複数案件分離） | 非対応 | 非対応 |
| 既存 3 リスト・11/30 MVP 影響 | **影響ゼロ**（完全非破壊） | 列追加あり・将来移行手戻り発生 | **破壊的（禁止）** |
| 採用判定 | **PO 承認確定（Item #39 e964）** | 不採用 | 実施不可 |

---

## 3. 営業フェーズ別ボード・ビュー設計（`Outcome` 分離・`Neq` 禁止準拠）

### 3.1 標準 CAML ビュー（`provisioning/schema/lists.json` 定義済み）

`provision.py` / `Invoke-Provision.ps1` で構成可能な標準一覧ビュー 4 本を `lists.json` に定義している（全ビュー `<Neq>` 不使用・先頭フィルター/ソート列は索引済み・Lookup/Person 列は最大 2 列 <= 上限 12 列）。

- **`進行中の商談`**: `Outcome = 進行中`（索引列への `Eq`）、`ExpectedCloseOn` 昇順（Lookup/Person: 1 列）
- **`フェーズ別商談`**: `Outcome = 進行中`、`Phase` グループ化、`ExpectedCloseOn` 昇順（Lookup/Person: 1 列）
- **`顧客別商談`**: `CustomerCode`・`ExpectedCloseOn` 昇順（Lookup/Person: 2 列）
- **`終了商談一覧`**: `Outcome = 成約 OR 失注 OR 契約解除`（`Eq` の `Or` 結合、`Neq` 不使用）、`ExpectedCloseOn` 降順（Lookup/Person: 2 列）

### 3.2 SharePoint UI ボードビュー設定仕様（`営業フェーズ別ボード`）

SharePoint 標準カンバンボード（`ViewType2: KANBAN`）は CAML `create_view` の対象外のため、実機適用後に SharePoint UI 上で作成する。

| 設定項目 | 確定仕様（`Opportunities`） | 備考 |
|---|---|---|
| ビュー名 | `営業フェーズ別ボード` | 既定ビューにはしない |
| 表示形式 | ボード | 標準 SharePoint ボードビュー |
| ボード列（グループ） | `Phase`（7 段階・完全一致表記） | `1.資料請求/問い合わせ` 〜 `6.プラン修正/本見積り` → `7.契約` |
| フィルター | **`Outcome = 進行中`**（索引列 `Eq` のみ・`Neq` 不使用） | 失注・契約解除・成約済み案件をボードから自然に除外し、進行中商談に集中できる |
| 列内ソート | `ExpectedCloseOn` 昇順（完了予定日が近い順） | 索引列。標準ボードでの列内ソート挙動は実機適用時に確認 |
| Lookup/Person 列数 | 最大 **1 列**（`CustomerId` のみ、または `CustomerCode` で **0 列**） | SharePoint 上限 12 列を大幅に下回る |

### 3.3 カード表示項目仕様（視認性重視の 6 項目）

| 優先順 | カード位置 | 内部名（表示名） | 表示例（架空） |
|:---:|---|---|---|
| 1 | カードタイトル | `Title`（商談名） | `【新築工事】株式会社ＡＢＣ住建(架空) / 1.資料請求/問い合わせ` |
| 2 | 本文 1 行目 | `CustomerCode`（顧客ID(文字列)） | `C1001`（Lookup 表示制約を回避し確実表示） |
| 3 | 本文 2 行目 | `WorkCategory`（工事区分） | `新築工事` |
| 4 | 本文 3 行目 | `SalesOwner`（商談所有者） | `小川美咲` |
| 5 | 本文 4 行目 | `YomiRank`（ヨミ管理） | `A`（※現場主入力。`Probability` は詳細パネルへ逃がし二重入力を防止） |
| 6 | 本文 5 行目 | `ExpectedCloseOn`（完了予定日） | `2027-03-31` |

- **詳細パネル（カードクリック展開）へ逃がす項目**: `Outcome`（終了区分）、`LostReason`（失注理由）、`DesiredTiming`（希望時期）、`DecisionMaker`（決定権者）、`LeadSource`（反響媒体）、`Probability`（確度 %・任意補助）、`EstimatedAmount`（見込金額）、`NextActionNote`（次アクション・メモ）、`WorkId`（関連工事）。
- **閲覧者権限の安全ルール**: ボードのカードドラッグは Choice 値変更（編集操作）であるため、**閲覧者（ReadOnly）アカウントでドラッグ編集・新規追加 UI が出ないことを実機確認するまで幹部（閲覧者）には公開しない**。

---

## 4. SharePoint 標準 UI での再現範囲 vs 段階導入

| Salesforce 画面要素 | 実仕様 | 再現区分 | SharePoint 標準 UI での実現方法 | 段階導入先 |
|---|---|---|---|---|
| 営業フェーズ 7 段階ボード | `1.資料請求/問い合わせ` 〜 `7.契約` + `Outcome=進行中` 絞込 | **標準で即再現** | 標準ボードビュー（`Phase` グループ化＋`Outcome=進行中` フィルター） | 列書式色付け（後続） |
| 基本情報・SF 実値項目 | 商談名、取引先、所有者、フェーズ、終了区分、失注理由、工事区分、ヨミ管理、希望時期、決定権者、反響媒体 等 | **標準で即再現** | `Opportunities` 17 列＋標準詳細フォーム | 入力フォーム JSON レイアウト整形（後続） |
| 工事区分定義バナー | `増改築工事` / `大規模リノベーション` の定義案内 | **標準ページで再現** | モダンページ上部テキスト Web パーツ＋リスト Web パーツ併設 | モダンページ標準運用 |
| 成功へのガイダンス | 各フェーズの定義・次アクション指針 | **標準で静的再現** | モダンページの折りたたみ案内枠＋列説明文 | カスタム UI PoC（T3） |
| 活動の記録／新規 ToDo | 接点記録・次回アクション予定 | **段階導入（Sprint 1 済）** | `ActivityLogs` リスト | 実機適用後＋通知連携 |
| 物件情報／実績 | 顧客・工事に紐づく関連タブ | **既存リスト参照** | 既存 `Properties` / `WorkHistory`（`CustomerCode` / `WorkId` 結合） | カルテ v2 / Power Query |
| Chatter／ファイル／フェーズ履歴 | 共有メモ・添付・変更履歴 | **標準代替可** | リストコメント・ドキュメントライブラリ・バージョン履歴 | 運用ルール整備後 |
| 入金管理／商談 StepMap | 入金状況・商談チェック項目 | **後続フェーズ** | 標準 MVP 範囲外 | 後続設計（`Contracts` / `Payments`） |

---

## 5. PO 承認後の実行チェックリスト

### Step 0: 仕様確定（完了: Item #39 e964）
- [x] 採用方式を **案 A（独立 `Opportunities` リスト新設）** として確定。
- [x] `Phase` 7 段階（7 段階目=`7.契約`・既定値 `1.資料請求/問い合わせ`）、`Outcome` 4 値（既定値 `進行中`）、`LostReason` 6 値の分離を確定。
- [x] `YomiRank` / `DesiredTiming` / `WorkCategory` / `DecisionMaker`（Text 255）/ `LeadSource` の Salesforce 実値と `CustomerCode` 併用を確定。

### Step 1: HIGH スキーマ PR 作成・独立レビュー（実施中）
- [x] `provisioning/schema/lists.json`・`docs/contract/crm_contract.json`・`provisioning/sample/opportunities.csv`・`tools/sanity/preflight_1130.py`・各テストを更新（既存 3 リスト完全不変）。
- [ ] Codex 独立レビュー（固定 HEAD SHA）を実施し、BLOCKER / MAJOR 0 件を確認。
- [ ] PO がレビュー結果を確認し、マージを判断する。

### Step 2: 検証環境（`nojima-crm-sandbox`）への反映（別途 PO 承認後）
- [ ] 対象サイト URL が `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` であることを確認（旧デモ `nojima-crm-mock` は触らない）。
- [ ] 反映前スナップショットを記録（既存 3 リスト各 30 件・既存ビュー名・既定ビュー）。
- [ ] PO 承認済み手順で `Opportunities` リスト・17 列・13 索引・標準 4 ビュー・架空サンプル 18 件を適用し、UI 上で `営業フェーズ別ボード`（`Phase` 7 列、`Outcome = 進行中`）を作成する。

### Step 3: READ-ONLY 検証・ロールバック条件
- [ ] 既存 3 リストの件数・既存列・既存ビューが不変であることを確認する。
- [ ] 閲覧者（ReadOnly）権限でボードを開き、ドラッグ編集・「＋新規」不可を確認する。
- [ ] 異常時は新設した `Opportunities` リストおよび追加ページ枠のみを削除してロールバックする（既存 3 リスト影響ゼロ）。

---

## 6. 仕様確定一覧（旧未決事項の解消記録）

| # | 旧未決事項 | 確定結果（Item #39 e964 / Codex 設計協議） |
|---|---|---|
| 1 | 実機反映方式 | **案 A（独立 `Opportunities` 新設）で確定** |
| 2 | `ヨミ管理`（`YomiRank`）選択肢 | **`Close` / `A` / `B` / `C`**（indexed。`Probability` との二重入力を避け現場主入力とする） |
| 3 | `希望時期`（`DesiredTiming`）型・選択肢 | **Choice**（indexed）: **`すぐにでも` / `半年以内` / `1年以内` / `2,3年以内` / `未定`** |
| 4 | `決定権者`（`DecisionMaker`）型 | **Text（maxLength 255、任意）へ統一** |
| 5 | 成約／失注／契約解除の判別 | **`Phase` 7 段階目を `7.契約` へ改訂し、`Outcome`（`進行中`/`成約`/`失注`/`契約解除`、既定 `進行中`）＋ `LostReason`（6 値）へ分離** |
| 6 | `工事区分`（`WorkCategory`）選択肢 | **Choice**（indexed）: **`新築工事` / `リフォーム工事(100万円以上)` / `小口工事(100万円未満)` / `増改築工事` / `大規模リノベーション`** |
| 7 | `反響媒体`（`LeadSource`）選択肢 | **Choice**（indexed）: **`WEB検索` / `LINE` / `Instagram` / `YouTube` / `知人の紹介` / `業者からの紹介` / `イエタッグ` / `折込チラシ` / `建築現場を見て` / `その他`** |
| 8 | `商談所有者`（`SalesOwner`）型 | **Text**（indexed、`CustomersV1.SalesRep` と統一） |
| 9 | 親顧客参照キー | **`CustomerId`（Lookup → `CustomersV1.CustomerId`）＋ `CustomerCode`（Text 必須・索引・Power Query 結合正本）の併用** |
| 10 | ボードでの進行中絞込 | **`Outcome = 進行中`（`Eq` のみ、`Neq` 禁止準拠）** |
| 11 | 成功へのガイダンス（フェーズ 2〜7 公式文言） | 引き続き PO 提供待ち（モダンページ案内枠の文言差し替えで後から反映可・スキーマ変更不要） |
