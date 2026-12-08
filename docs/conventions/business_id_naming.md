# 業務ID採番・タイトル表記ルール

- **状態**: 仕様正本（docs のみ・LOW）。2026-12-08 オーナー決定 Item #164 を反映。
- **適用範囲**: 画面で利用者に表示する業務IDとリストタイトルの表記。SharePoint の内部 item ID、schema、実データの変更は含まない。
- **スキーマ参照**: [`provisioning/schema/lists.json`](../../provisioning/schema/lists.json) の内部名・ID列を照合する。列や採番実装の変更は別PRとする。

## 1. 画面表示ID

表示IDは下表の連番形式に統一する。番号は整数として扱い、表示時に指定桁数までゼロ埋めする。開始番号は今後追加するレコードの起点であり、既存行の再採番を指示しない。

| 対象リスト | 表示ID prefix | 開始番号 | 桁数 | 命名例 | 補足 |
|---|---:|---:|---:|---|---|
| 顧客 (`CustomersV1.CustomerId`) | `C` | 1031 | 4 | `C1031` | 仮データ `C1001`〜`C1030` の後ろから追加する。 |
| 物件 (`Properties.PropertyId`) | `B` | 31 | 4 | `B0031` | 既存仮データの連番の続き。 |
| 業者 (`Vendors.VendorId`) | `V` | 1 | 4 | `V0001` | 連番で追加する。 |
| 工事別協力業者割当 (`SubcontractAssignments.AssignmentId`) | `SA-` | 1 | 4 | `SA-0001` | 連番で追加する。 |
| 設備 (`PropertyEquipment.EquipmentId`) | `EQ-` | 1 | 4 | `EQ-0001` | `PropertyEquipment` リストの設備ID。 |

IDの一意性を保ち、既存IDを変更・再利用しない。表示IDは業務上の参照用であり、SharePoint の item ID と混同しない。

## 2. 再実行照合値

再実行照合ハッシュや `SourceRunId` などの取込実行・冪等性識別値は、`CustomerImportLedger` 等の裏台帳で保持する。これらを利用者向け画面に表示せず、画面表示は本書の連番IDに統一する。`RunId` 等の既存列の運用責務・スキーマを本書で変更するものではない。

## 3. タイトル表記

| 対象 | 表記ルール | 根拠・扱い |
|---|---|---|
| 物件 (`Properties.Title`) | `顧客名様邸`（例: `山田様邸`）。顧客名フィールドを展開して使用する。 | Item #164 の決定。 |
| 工事別協力業者割当 (`SubcontractAssignments.Title`) | `物件タイトル / 工種 / 業者名`（例: `山田様邸 / 外壁 / ○○工務店`）。 | Item #164 の決定。 |
| 設備 (`PropertyEquipment.Title`) | `物件タイトル / 設備区分`（例: `山田様邸 / キッチン`）。 | Item #164 の決定。 |
| 工事履歴 (`WorkHistory.Title`) | `【{WorkCategory}】{顧客名} / {OpportunityId}`。 | 既存の [商談→工事遷移仕様](../flows/opportunity_to_work_transition.md) §4 を踏襲。 |
| 商談 (`Opportunities.Title`) | `【{工事カテゴリ}】{顧客名} / {商談フェーズ}`。 | 既存の [Opportunities設計](../roadmap/OPPORTUNITIES_LIST_DESIGN.md) §2 の例を踏襲。 |
| アフター管理 (`AfterService.Title`) | 既存の件名／名前を保持する。空欄時は区分＋受付日で生成する案。 | [アフター管理移行計画](../roadmap/AFTERCARE_MIGRATION_PLAN.md) §3 の既存案に従う。 |

上表に記載のない表示規則を追加する場合、または参照元の運用規則と不一致が判明した場合は、値や表記を推測で補わない。

## 4. 表記・採番の確認ガバナンス

分からない表記、採番、番号の範囲、フィールド対応は機械値・内部ID・仮の連番で補わず、実装・データ作成の前に必ずオーナーへ確認する。承認された値と根拠を記録してから仕様または実装へ反映する。
