# 設計 新規メンバー手順

前提: 管理者が[展開 runbook](onboarding_runbook.md)に従い、設計グループ・アクセス範囲を確認済みであること。11/30 MVP はオーナー1名限定であり、グループ追加前に利用できるとは限らない。

## 編集可能範囲の明示

[権限付与 runbook §3.1](../dashboard/role_dashboards_runbook_v3.md)の設計役割マトリクスに基づく。ここに記載する業務上の担当範囲と、SharePoint のリスト権限は別物である。WorkHistory の Read+Edit はリスト権限であり、担当外工事への編集を技術的に遮断する行単位権限ではない。担当外の行は参照に留め、編集対象は責任者から割り当てられた自分の工事に限定する。担当者の絞り込みはセキュリティ境界ではない。

| 対象 | マトリクス上の権限 | 設計担当の操作 |
|---|---|---|
| WorkHistory | Read+Edit | 自分担当の工事について設計に関わる項目を更新する。設計段階の WorkStatus（`図面確定`、`建築確認申請許可済み`、`デザイナー打合せ完了`）や担当者情報を、責任者の割当・確認に基づいて更新する。 |
| ActivityLogs | Read+Edit | 設計変更・打ち合わせの記録を追加・編集する。専用 ActivityType `設計変更` は現行スキーマにないため、既存の `その他` を選び、概要に設計変更であることを記す。 |
| CustomersV1 / Properties | Read | 参照のみ。編集しない。 |
| Opportunities | Read | 商談情報は参照のみ。編集は営業担当が行う。 |
| Payments | -（非付与） | 権限マトリクスでは設計に付与なし。入金情報にアクセスしない。 |
| AfterService | Read | 参照のみ。アフター情報を編集しない。 |

担当者の判定には WorkHistory の User 型 `DesignerPerson`（またはプランナーとして割り当てられた場合の `PlannerPerson`）を使う。テキスト型 `DesignerName` / `PlannerName` は表示用で、[Me] フィルターや本人確認の根拠にはならない。必要な場合は User 型の割当と表示用テキストの両方を責任者の指示どおり整合させる。

### 業務上の操作境界

- 自分の `DesignerPerson`（または `PlannerPerson`）に割り当てられた WorkHistory のみ編集し、他担当の工事は参照に留める。担当割当が不明なら更新せず責任者へ確認する。
- WorkStatus は設計作業の事実に応じて設計段階内で更新する。ボードのドラッグも値を変更する操作なので、許可された更新時以外は行わない。
- 設計変更の経緯は ActivityLogs に残してトレーサビリティを確保する。設計専用 ActivityType はなく、`その他` を選び概要に「設計変更」と明記する。
- `ContractStatus` / `ContractSignedOn` など契約関連項目は営業・管理者が管理する。設計担当は更新しない。
- `EstimatedAmount` など金額・売上額は編集しない。

## Day 1–2: 設計案件を把握（参照のみ）

- ホームから設計ダッシュボードと設計中案件一覧を開く。設計中の定義は WorkStatus が `図面確定`、`建築確認申請許可済み`、`デザイナー打合せ完了` の案件。
- 自分担当工事一覧を確認し、`DesignerPerson` / `PlannerPerson` の割当を責任者と照合する。この期間は編集しない。
- 元商談・工事の関連を参照し、許可範囲外のデータが見える・アクセスできない等の問題は管理者へ報告する。
- 練習では[架空シナリオ](sample_exercises.md)を使い、実案件を変更しない。

## Day 3–5: 自分担当工事と設計変更（編集訓練）

- 管理者が編集権限・対象レコードを確認した後、自分担当の架空練習工事で設計段階の WorkStatus 遷移を練習する。実案件では責任者の指示と確認済みの事実に基づく更新に限る。
- 責任者が指示した場合に限り、練習工事の `PlannerPerson` / `DesignerPerson` と表示用 `PlannerName` / `DesignerName` を設定・確認する。
- 架空の設計変更を ActivityLogs に記録する。既存 ActivityType の `その他` を選択し、概要に「設計変更」、対象工事、変更内容、次の対応を簡潔に記す。個人情報を重複記録しない。
- `ContractStatus`、`ContractSignedOn`、金額など設計担当の範囲外項目は訓練でも変更しない。

## Day 6–7: 契約以後の境界を確認（触らない）

- 契約関連項目の管理者が営業・管理者であること、Payments は設計役割に付与されないことを確認する。
- 訓練で契約状況・契約日・金額・入金情報を開いて編集しない。アクセス拒否は想定された権限境界として管理者へ伝え、追加権限を求める操作は行わない。
- WorkHistory、ActivityLogs の記録状況と引継ぎ事項を責任者とレビューする。

参照: [役割別概要](role_onboarding_overview.md)、[設計ダッシュボード仕様](../dashboard/role_dashboards_spec_v3.md)、[業務フロー](../flows/crm_full_lifecycle_overview.md)。
