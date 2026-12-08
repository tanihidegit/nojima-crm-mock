# アフター管理運用フロー設計

> 状態: 運用設計案（docs のみ・LOW）。2026-11-29 オーナー承認方針 Item #39 に基づく。schema・コード・権限・実データの変更は含まない。
> 関連: [有償小口リフォーム運用フロー](small_reform_workflow_design.md)、[商談→工事遷移](opportunity_to_work_transition.md)、[Payments 設計](../payments/payment_management_design.md)、[業務ID・タイトル表記](../conventions/business_id_naming.md)。

## 1. 目的・責務

引渡後の定期点検、不具合、クレーム、保証判定と対応完了までを `AfterService` リストで追跡する。対象は売上を伴わない対応であり、有償修繕を受注した場合は別途 `WorkHistory`（`WorkClass=小口`）を作成する。

| 情報 | AfterService の列・扱い |
|---|---|
| ID | `AfterServiceId`（必須）。表示用採番規則は未確定のため機械値を推測しない |
| タイトル | `Title`。[業務ID・タイトル表記ルール](../conventions/business_id_naming.md) に従い、既存件名を保持する。空欄時は区分＋受付日で生成する案を参照し、承認済みの運用に従う |
| 状態 | `Status`（必須 Choice）。現行値を用い、具体的な遷移は §2 |
| 発生区分 | `Category`（必須 Choice。現行選択肢はスキーマを正とする） |
| 対応者 | `AssignedTo` または `AssignedToPerson`。運用上どちらを正とするか確認事項 |
| 受付・期限・完了 | `ReceivedOn` 必須、`ScheduledOn` は対応予定日、`CompletedOn` は完了日。期限の定義は運用案として `ScheduledOn` を使用 |
| 物件・顧客 | `PropertyCode` / `CustomerCode` を必須で照合し、可能な場合 `Property` / `Customer` Lookup も整合させる |
| 保証・有償 | `WarrantyType` は保証種別、`IsBillable` は `無償` / `有償発展`。保証内外の判定根拠は `Summary` / `ResolutionNote` に記録 |

定期点検（例: 1・2・5・10年）、不具合・クレームの受付、保証範囲内外の判定を対象とする。点検時期と自動起票の要否・起票タイミングはオーナー確認事項であり、本書では機械値や自動処理を決めない。

## 2. 対応フロー

1. 受付または点検結果から起票し、ID、顧客・物件、`Category`、`ReceivedOn`、要約を記録する。既存 Choice にない値は追加・推測せず確認する。
2. 担当者を割り当て、対応予定日を設定する。現行 `Status` の「未対応」から「調査中」「手配中」「対応中」等へ進め、実際の選択肢に従う。
3. 点検・調査結果から保証範囲内／外を判断し、根拠と顧客説明を記録する。保証外で有償提案となった時点で `IsBillable=有償発展` とし、顧客承諾前に工事受注扱いしない。
4. 無償対応は対応結果を記録し、完了条件（作業・顧客確認・必要な再点検の完了）を満たした後、現行完了状態にして `CompletedOn` を記録する。
5. 有償修繕の顧客承諾後は `AfterService` を保持して、小口リフォーム側に新しい `WorkHistory`（`WorkClass=小口`）を作成する。`RelatedWork` / `RelatedWorkCode` で関連付け、金額・売上は工事側だけに記録する。

## 3. 請求・物件設備との境界

無償 AfterService は `Payments` の請求対象外であり、Payments 行を作成しない（[Payments 設計 §5](../payments/payment_management_design.md) の工事金額と請求管理の原則に従う）。保険金請求、保険会社との精算は本運用の範囲外。物件に紐づく設備の状態更新は別途既存手順がある場合のみ連携し、自動更新は約束しない。

## 4. オーナー確認事項

- タイトルは[業務ID・タイトル表記ルール](../conventions/business_id_naming.md)に従い、既存件名を保持する。空欄時は同ルール記載の「区分＋受付日」案を参照する。
- 1・2・5・10年等の対象点検時期、起票主体・起票時期、自動起票の要否。
- `AssignedTo` と `AssignedToPerson` の記入正本、および期限超過の通知・エスカレーション方法。
- 保証判定の承認者、保証範囲外の見積承諾記録場所、設備状態更新の要否。

