# Salesforce 準拠改修 統合整合性（2026-11-29）

> [!CAUTION]
> **docs のみ（案）。** schema・既存列・UI・実データには一切触れない。実機適用・データ変換の実行は都度 PO 承認必須。物件種別・フェーズ名の最終値は各チャットの成果物と PO 決定が正本で、本書の値は**仮置き**。

- 追跡: [Issue #60](https://github.com/tanihidegit/nojima-crm-mock/issues/60)／[Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)
- 個別書: [商談フェーズ移行](OPPORTUNITY_PHASE_MIGRATION.md)／[工事 WorkStatus 移行](WORK_STATUS_MIGRATION.md)／[住宅のみ方針](HOUSING_ONLY_POLICY.md)／[用語ギャップ](SF_TERMINOLOGY_GAP.md)

## 1. 目的

3 チャットが並行で Salesforce（以下 SF）準拠の改修を進めている。方向性のぶれ・二重定義・マイグレーション順序の衝突を防ぐため、Home chat が**統合 docs のみ**を持つ。

## 2. 3 チャットの作業スコープと Home chat の責務

| item | 担当スコープ | 主な変更対象（他 chat 側） | 本書での扱い |
|---|---|---|---|
| #32 | 物件種別ボード削除（住宅前提） | UI／ダッシュボードの物件種別ボード | 背景補強のみ（[HOUSING_ONLY_POLICY](HOUSING_ONLY_POLICY.md)） |
| #33 | 工事 `WorkStatus` を SF 準拠 8 フェーズ化 | `WorkHistory.WorkStatus`、工事 UI | 新旧写像・投入順を提示（[WORK_STATUS_MIGRATION](WORK_STATUS_MIGRATION.md)） |
| #34 | 商談を SF 準拠 7 段階フェーズ化 | `OpportunityPhase`／Opportunities List、商談 UI | 新旧写像・投入順を提示（[OPPORTUNITY_PHASE_MIGRATION](OPPORTUNITY_PHASE_MIGRATION.md)） |

Home chat の責務（本 PR 限り）:

1. 3 件で**用語・値・順序が食い違わない**ための単一の参照点を置く。
2. 新旧の対応表と非推奨宣言を一箇所に固定する。
3. schema／既存列／他 chat の docs・pages は**変更しない**（参照のみ）。差分が出たら他 chat 成果物を正とし、本書を追従修正する。

## 3. 基準となる既存資産（main）

| 資産 | 内容 | 状態 |
|---|---|---|
| PR #101（merged・実機未適用） | `OpportunityPhase` 5 値（見込み／提案中／商談中／成約／失注） | **非推奨化対象** |
| PR #152（merged） | [Opportunities List 設計](../roadmap/OPPORTUNITIES_LIST_DESIGN.md) `Phase` 6 値案（資料請求／初回提案／見積提示／交渉中／成約／失注） | 設計案のまま。7 段階採用なら**置換される案** |
| [顧客ライフサイクル設計](../customer_data/CUSTOMER_LIFECYCLE_DESIGN.md) | SF 画像由来の商談 7 段階（資料請求/問い合わせ〜契約）、新築・小口別の工事 WorkStatus 案 | **新定義の根拠** |
| [データ契約](../contract/CRM_DATA_CONTRACT.md) | `WorkStatus` 3 値（計画／施工中／完成引渡済） | **非推奨化対象** |
| sandbox | `dist/seed/sandbox` の WorkHistory 28 行・Properties 28 行（依頼文は「30 件」。リポジトリ実体は 28 行） | 変換検証の対象 |

## 4. 新旧マッピング（総覧）

詳細・件数は個別書。**確定値ではなく PO 承認前の案**。

### 4.1 商談フェーズ: 旧 5 段階 → 新 7 段階（+失注）

| 旧 OpportunityPhase | 新 7 段階（既定の写像） | 確度 |
|---|---|---|
| 見込み | 1 資料請求/問い合わせ | 中（2 初回接客の可能性あり） |
| 提案中 | 5 プラン申込/概算見積り | 低（3〜5 に分散し得る） |
| 商談中 | 6 プラン修正/本見積り | 低 |
| 成約 | 7 契約 | 高 |
| 失注 | （7 段階に無い）終了区分「失注」として別保持 | 高 |

### 4.2 工事: 旧 WorkStatus 3 段階 → 新 8 フェーズ（仮置き）

| 旧 WorkStatus | 新フェーズ候補 | 確度 |
|---|---|---|
| 計画 | 受注済／施工準備 | 低（日付・契約有無で判定） |
| 施工中 | 基礎着工／上棟／造作 | 低（現場確認が必要） |
| 完成引渡済 | 完成／引渡／アフター待ち | 中（引渡日・AfterServiceStatus で判定） |

新 8 フェーズの名称は #33 の確定を正とする。本書の仮置き 8 値: 受注済／施工準備／基礎着工／上棟／造作／完成／引渡／アフター待ち。

## 5. 旧定義の非推奨化宣言

> **`OpportunityPhase` 5 値、`WorkStatus` 3 値、および [OPPORTUNITIES_LIST_DESIGN](../roadmap/OPPORTUNITIES_LIST_DESIGN.md) の `Phase` 6 値案は、main に残るが新規使用は非推奨とする。2026-11-30 以降に削除を検討する（削除は別 PR・PO 承認後）。**

- 「残る」: 選択肢・列・既存データは本 PR で変更しない。互換性（既存ダッシュボード・seed・検証スクリプト）を守る。
- 「新規使用は非推奨」: 新しい UI・docs・集計・seed は新定義を参照する。旧値を新規に書き込まない。
- 「11/30 後に削除」: 日付は削除検討の**起点**であり自動削除ではない。削除は §6 の完了と PO 承認が前提。
- 本宣言は docs 上の方針であり、データ契約（`crm_contract.json`）自体は本 PR で変更しない。

## 6. マイグレーション順序

依存関係の都合上、次の順で進める。各段階は別 PR・別承認。

| 段階 | 内容 | 担当 | 備考 |
|---|---|---|---|
| 0 | 本書・個別書のレビュー、新値名称の PO 確定 | Home／PO | #33・#34 の名称と一致させる |
| 1 | **schema 変更**: 新 Choice 値を**追加のみ**（旧値は残す） | #33／#34 | 追加のみ＝後方互換。provisioning は HIGH 領域、PO 承認必須 |
| 2 | **データ変換**: 旧→新の値マッピング適用（dry-run→承認→実行） | 別途 | 変換前バックアップ・件数照合・ロールバック手順を用意 |
| 3 | **UI 反映**: フォーム・ビュー・ダッシュボードを新値へ | #32／#33／#34 | 新値が入った後に切替。先行させない |
| 4 | 旧定義の削除（旧 Choice 値・旧 6 値案） | 別途 | 11/30 後。参照ゼロを確認したうえで PO 承認 |

禁止事項（全段階共通）: 旧値の**置換**（上書き）による一括変更、実機への無承認適用、変換と schema 変更の同一 PR 化。

## 7. 整合性チェックリスト（他 chat の PR 受領時）

- [ ] 新フェーズ名が本書・[CANONICAL_TERMS](../glossary/CANONICAL_TERMS.md) と一致しているか（差があれば本書側を更新）
- [ ] 旧値を削除・改名していないか（追加のみか）
- [ ] 物件種別の扱いが [HOUSING_ONLY_POLICY](HOUSING_ONLY_POLICY.md) と矛盾しないか
- [ ] 「契約」「完了」等の語が [SF_TERMINOLOGY_GAP](SF_TERMINOLOGY_GAP.md) の方針に沿うか
