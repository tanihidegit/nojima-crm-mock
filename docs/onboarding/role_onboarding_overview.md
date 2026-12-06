# 役割別オンボーディング概要

- 対象: SharePoint の CRM sandbox を利用する営業・工事・設計の新規メンバー。
- 現状: 11/30 MVP は管理者（オーナー）1名の限定利用。役割グループ・権限付与の実機反映は完了済みとは扱わず、展開時に管理者が承認・確認する。
- 正本: [役割別ダッシュボード仕様](../dashboard/role_dashboards_spec_v3.md)、[権限付与 runbook](../dashboard/role_dashboards_runbook_v3.md)、[業務ライフサイクル](../flows/crm_full_lifecycle_overview.md)。

## 共通

1. ホームで自分の役割に関係する入口・お知らせ・検索を確認する。
2. 顧客カルテで顧客・物件・商談・工事の関連情報を確認し、同じ情報を重複登録しない。
3. ダッシュボードは状況確認用。自分担当の絞り込みは便利機能であり、アクセス制御ではない。権限のないデータを見られる保証に使わない。
4. ボードのカード移動は Phase / WorkStatus を更新する操作。練習では実案件を動かさず、[練習シナリオ](sample_exercises.md)を使う。

| 役割 | 主な担当 | 主な画面・リスト |
|---|---|---|
| 営業 | 商談管理、顧客対応、成約後の工事への引き継ぎ | 商談一覧・Phase ボード、顧客カルテ、ActivityLogs |
| 工事 | WorkHistory の進捗管理、引渡し後のアフター対応 | 工事進捗管理ボード、WorkHistory、AfterService |
| 設計 | 図面・デザイナー打ち合わせ、WorkHistory の設計関連情報更新 | 設計ダッシュボード、WorkHistory、ActivityLogs |

## 役割別の開始手順

- [営業](sales_onboarding.md)
- [工事](construction_onboarding.md)
- [設計](design_onboarding.md)
- 管理者は[展開 runbook](onboarding_runbook.md)を先に確認する。
