# Power Apps「野島建設CRM_顧客カルテ_検証v01」物件詳細：点検・アフター閲覧タブ

対象アプリ: `野島建設CRM_顧客カルテ_検証v01`（対象画面: `scrPropertyDetail`）。対象環境は検証サイト `nojima-crm-sandbox` のみ。本書とリポジトリ内の成果物は設計・静的検証までで、SharePoint / Power Apps 実機への適用は含まない。

## 1. 目的

顧客名簿（Excel原本）の「3ヶ月点検・6ヶ月点検・12ヶ月点検・2年点検・3年点検・4年点検・クレーム・最終巡回」を、物件詳細画面から閲覧できるようにする。既存の「概要・工事履歴」「業者・設備」「性能・仕様」タブの右に **4つ目のタブ「点検・アフター」** を追加する（閲覧専用。編集・追加は本タブの範囲外）。

## 2. データ設計

| 内容 | 正本リスト | 備考 |
|---|---|---|
| 点検マイルストーン（3ヶ月〜4年点検・最終巡回・クレーム） | **`PropertyInspection`（点検記録）新規** | 1物件×1マイルストーン＝1行。`lists.json` に追加（HIGH）。 |
| 不具合・修繕・クレーム対応・保証請求などのアフター案件 | `AfterService`（アフター管理）既存 | 変更なし。`PropertyCode` で物件に紐づく。 |

`AfterService` は案件（受付〜完了）の履歴リストで、Excel の点検マイルストーン（引渡後の経過時点ごとの予定/実施）を表す列を持たない。`Category=定期点検` の行で代用すると「どの時点の点検か」を文字列に依存してしまうため、マイルストーンは独立リストにした。点検で不具合が見つかった場合は `AfterServiceCode` に `AfterService.AfterServiceId` を入れて案件へつなぐ（金額・原価の正本は従来どおり `WorkHistory` / `Payments`）。

### PropertyInspection（点検記録）

| 内部名 | 表示名 | 型 | 必須 | 索引 | 備考 |
|---|---|---|---:|---:|---|
| `InspectionId` | 点検ID | Text(一意) | ○ | ○ | 形式 `IN-0001`。 |
| `Property` | 物件 | Lookup → `Properties.PropertyId` | ○ | ○ | |
| `PropertyCode` | 物件ID(文字列) | Text | ○ | ○ | Power Apps の絞込キー（Lookup の代用ではなく併記）。 |
| `CustomerCode` | 顧客ID(文字列) | Text | — | ○ | 顧客単位の集計用。 |
| `InspectionType` | 点検種別 | Choice | ○ | ○ | 1ヶ月点検 / 3ヶ月点検 / 6ヶ月点検 / 12ヶ月点検 / 2年点検 / 3年点検 / 4年点検 / 5年点検 / 10年点検 / 最終巡回 / クレーム |
| `InspectionStatus` | 実施状況 | Choice | ○ | ○ | 予定 / 実施済 / 未実施 / 対象外（既定 予定） |
| `ScheduledOn` | 予定日 | DateTime | — | — | |
| `PerformedOn` | 実施日 | DateTime | — | — | |
| `Inspector` | 点検担当 | Text | — | — | |
| `ResultNote` | 点検結果メモ | Note | — | — | 機微情報は記録しない。 |
| `AfterServiceCode` | 関連アフターID | Text | — | — | 不具合発見時の `AfterService.AfterServiceId`。 |
| `RunId` | 実行ID | Text | — | ○ | 取込実行の識別（他リストと同じ）。 |

Excel列との対応（取込は別PR）: 3ヶ月点検→`InspectionType=3ヶ月点検` の1行（日付→`ScheduledOn`/`PerformedOn`、「済」等→`InspectionStatus`）、6ヶ月・12ヶ月・2年・3年・4年点検も同様、最終巡回→`最終巡回` の1行、クレーム→`クレーム` の1行（詳細案件は `AfterService` を参照）。Excel原本の実セル値の書式（日付/文字/○×）はリポジトリに無いため、取込仕様は原本確認後に確定する（要確認）。

## 3. 画面設計（`scrPropertyDetail`）

成果物: `docs/powerapps/scrPropertyDetail_inspection_tab.pa.yaml`（`pac canvas unpack` で得た `Src/scrPropertyDetail.pa.yaml` へ追加するフラグメント。既存の設備パッチと同じ `Control: Label@2.5.1` / `Gallery@2.15.0` / `Classic/Button@2.2.0` 形式）。

- **[A] OnVisible 追記**: `colInspectionTypes`（固定8種）、`colPropInspections`（`Filter(点検記録, '物件ID(文字列)' = varSelectedProperty.物件ID)`）、`colPropAfter`（`Filter(アフター管理, '物件ID(文字列)' = ...)`）。既存の `colPropWorks` / 設備と同じく物件ID文字列で絞る。
- **[B] タブボタン** `btnTabInspection`: `Set(varDetailTab, "点検・アフター")`。
- **[C] タブ本体**（`varDetailTab = "点検・アフター"` のときのみ表示）:
  - `lblInspSummary`: 点検 実施済/予定/未実施件数、アフター未完了件数。
  - `galPropInspection`: 固定8マイルストーンを常に並べ、該当レコードがあれば状況・予定日・実施日・担当・結果メモを表示、無ければ「未登録」。項目単位の空欄は「未入力」（設備タブと同じ規則）。
  - `galPropAfter`: `AfterService` を受付日の新しい順に表示（受付日・種別・対応状況・要約・予定/完了日・結果メモ）。0件時は `lblInspEmpty`。
- 読み取り専用。`Patch` / `SubmitForm` / `Remove` / `UpdateIf` を使わない。

### 適用時の注意（実機確認が必要）
- リポジトリには展開済みの `Src/*.pa.yaml` が無い。変数名 `varDetailTab`、既存タブ列の座標（`X`/`Y`）は実アプリのYAMLに合わせて調整する。
- データソース「点検記録」を検証アプリへ追加接続し、列の表示名（`点検種別` 等）がコネクタ上の名称と一致するか確認する。Choice は `.Value`、日付は `Text(..., "yyyy/mm/dd")`。
- 物件ID文字列列 `PropertyCode` は索引済みのため絞り込みは委任可の想定だが、委任警告の有無は実機で確認する。

## 4. 静的検証

```powershell
python tools/powerapps/inspection_spec_check.py                              # 同梱フラグメントを検証
python tools/powerapps/inspection_spec_check.py <dir>\Src\scrPropertyDetail.pa.yaml   # 実アプリへ反映後
```
`lists.json` との整合（点検種別8種・列表示名・状況値）と閲覧専用性を検査する。`tools/ci/run_all_tests.py` に `powerapps_inspection_spec` として登録済み。

## 5. 未決事項
- Excel原本の点検列の実値書式と取込（`PropertyInspection` へのロード）仕様。取込は別PR。
- 「クレーム」を点検種別に含めるか、`AfterService` のみで扱うか（本案は一覧性のため両方に載せ、詳細は `AfterService` を正本とする）。
- 編集・入力UI（追加/更新）は本PRの対象外。
