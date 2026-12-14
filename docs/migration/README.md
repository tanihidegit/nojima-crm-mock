# docs/migration — 移行・Salesforce 準拠の文書群

> [!CAUTION]
> すべて**案・文書のみ**。実データ取得・schema 変更・実機適用は都度 PO・管理者の同意必須。

## Salesforce 準拠改修の全体図（2026-11-29）

```
 item #32 物件種別ボード削除 ─┐
 item #33 WorkStatus 8 フェーズ ┼─→ 統合整合性（本ディレクトリ・Home chat）
 item #34 商談 7 段階フェーズ  ─┘      │
                                       ├─ 新旧写像 → 非推奨宣言 → 移行順序
                                       └─ schema(追加のみ) → データ変換 → UI 反映 → 旧定義削除(11/30 後)
```

| 文書 | 内容 |
|---|---|
| [SALESFORCE_ALIGNMENT_1129](SALESFORCE_ALIGNMENT_1129.md) | **起点**。3 chat のスコープ・新旧写像総覧・旧定義の非推奨化・移行順序 |
| [OPPORTUNITY_PHASE_MIGRATION](OPPORTUNITY_PHASE_MIGRATION.md) | 商談 5 段階 → SF 準拠 7 段階。sandbox値マッピング、旧列の扱い |
| [WORK_STATUS_MIGRATION](WORK_STATUS_MIGRATION.md) | 工事 3 段階 → 8 フェーズ。sandbox値マッピング、Choice 追加／削除順 |
| [HOUSING_ONLY_POLICY](HOUSING_ONLY_POLICY.md) | 物件は住宅のみ。物件種別ボード不要、`BuildingType` の扱い |
| [SF_TERMINOLOGY_GAP](SF_TERMINOLOGY_GAP.md) | 「クローズ済み」vs「契約」「完了」の用語統一案、CANONICAL_TERMS 反映候補 |

## 既存の移行文書（Salesforce 本体データの取込み計画）

| 文書 | 内容 |
|---|---|
| [SF_EXPORT_PLAN](SF_EXPORT_PLAN.md) | Salesforce エクスポート計画 |
| [LEGACY_FIELD_MAPPING_SF](LEGACY_FIELD_MAPPING_SF.md) | SF 列 → 新 schema 対応表 |
| [SCHEMA_ADDITIONS_PLAN](SCHEMA_ADDITIONS_PLAN.md) | schema 追加計画 |
| [LEGACY_EXCEL_INTAKE_INVENTORY](LEGACY_EXCEL_INTAKE_INVENTORY.md) | Salesforce導入前の旧Excelを受領後に構造・キー・参照・不明値を安全に棚卸しする確認票 |

## Issue #95 残りリストの進捗（schema 追加）

[Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95) の残り 4 リストについて、`provisioning/schema/lists.json` への追加状況。いずれも**実機未適用**（適用は PO 承認後に別途）。

| リスト | List 名（internalName） | schema | 設計書 | 備考 |
|---|---|---|---|---|
| 活動ログ | `ActivityLogs` | 追加済（PR #143） | [ACTIVITY_LOG_DESIGN](../sales_activity/ACTIVITY_LOG_DESIGN.md) | |
| アフター | `AfterService` | 追加済（PR #199） | [AFTER_SERVICE_LIST_DESIGN](../roadmap/AFTER_SERVICE_LIST_DESIGN.md) | |
| 入金 | `Payments` | **本 PR で追加**（HIGH・独立レビュー待ち） | [payment_management_design](../payments/payment_management_design.md) | SF 入金管理の実項目は未突合。列写像の設計は [sf_payments_mapping_design](sf_payments_mapping_design.md)、`sf_to_crm.py --payments` で dry-run 試作（既定は無効・顧客/物件/工事の出力は不変） |
| 協力業者 | `Vendors`／`SubcontractAssignments` | 追加済 | [SUBCONTRACTORS_NORMALIZED_DESIGN](../roadmap/SUBCONTRACTORS_NORMALIZED_DESIGN.md) | |

## 共通方針

- Choice 値は**追加のみ**。旧値の置換・改名はしない。削除は参照ゼロ確認後、別 PR・PO 承認。
- 一対一にならない値は推測で埋めず、旧値保持または空欄で保留して人が確認する。
- 変換は dry-run → 承認 → 実行。schema 変更と変換は別 PR。
