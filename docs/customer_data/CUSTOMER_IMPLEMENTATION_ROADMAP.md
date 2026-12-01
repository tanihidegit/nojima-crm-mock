# 顧客CRM 実装ロードマップ

**状態:** docs のみ・LOW。実装許可、SharePoint 適用許可、データ移行許可を与える文書ではない。
**基準:** `origin/main` `4eb1b9e`（2026-12-01）。リポジトリ内の定義と設計資料を整理した。テナント上の実在・設定状態は確認していない。

## 目的と判断の境界

この文書は、顧客ライフサイクルをCRMとして実装する順番、完了条件、依存関係を示す。顧客中心のモデル、キー規約、閲覧・帳票の責務分担は[顧客レコード全体設計](https://github.com/tanihidegit/nojima-crm-mock/blob/docs/customer-record-architecture/docs/customer_data/CUSTOMER_RECORD_ARCHITECTURE.md)を参照し、ここでは繰り返さない。同設計は[PR #190](https://github.com/tanihidegit/nojima-crm-mock/pull/190)にある。PRや設計の承認は、実装・本番適用・実データ移行の承認を意味しない。

すべての初期作業は隔離されたsandboxで行い、完全な合成データのみを使う。実顧客データ、実在の担当者情報、実テナントへの接続・書き込み、顧客ワークブックの取り込みは禁止する。合成データも個人情報から導出せず、架空値を新たに作る。SharePointや業務アプリへの適用には、後述の独立したHIGHレビューと責任者承認が必要。

## 現状の能力と未実装領域

`provisioning/schema/lists.json`は、リポジトリ内で次の5 Listsと一部ビューを定義する。これはコード上の定義であり、実テナントでの存在・展開・データ状態を示すものではない。

| リポジトリ定義済みList | 現在の用途・定義 | 実装準備上の注意 |
|---|---|---|
| `CustomersV1`（顧客V1・検証用） | 基本顧客、区分/状態、担当、エリア、重複候補状態。顧客検索・状態別ビュー | 本番顧客台帳ではない。連絡先を含む本番列追加は未承認事項。 |
| `Properties` | 顧客LookupとCustomerCodeを持つ物件台帳。顧客別物件ビュー | ID文字列とLookupの整合が必要。 |
| `WorkHistory` | 工事履歴、顧客/物件キー、状態/金額、旧来の商談・契約・アフター関連列 | 複数商談・複数契約・サービス案件の正本として扱わない。 |
| `ActivityLogs` | 顧客/工事に結び付く活動記録 | 顧客ホームへの表示追加や運用適用は別途スコープ/承認を確認。 |
| `Opportunities` | 独立商談、7段階Phase、Outcome/LostReason等。4標準ビュー | スキーマに存在するが、実機適用は別途承認。商談から工事への遷移フローもsandboxで確認する。 |

`CustomersV1`/`Properties`/`WorkHistory`等にリポジトリ定義のビューがあるが、画面利用可否や実機性能を保証しない。`tools/views/formatters`にはステータス/フェーズ書式定義がある。プロビジョニングコードとテストは存在するものの、ここでは実テナント適用の証拠とみなさない。

次は**設計案・雛形または未実装**であり、既存Listとして扱わない。

- `Contracts`: 1契約1行で複数本/変更/追加契約を保つ案。[Contracts設計](../roadmap/CONTRACTS_LIST_DESIGN.md)は業務ルールと旧集約列の移行判断を残す。
- `AfterService`: 点検/不具合/保証の独立受付・対応案。[AfterService設計](../roadmap/AFTER_SERVICE_LIST_DESIGN.md)および[移行計画](../roadmap/AFTER_SERVICE_MIGRATION_PLAN.md)は分類・項目対応等が未確定。
- `Subcontractors`: 物件×工種×割当の縦持ち案。[協力業者設計](../roadmap/SUBCONTRACTORS_NORMALIZED_DESIGN.md)は実データ分布・容量・対応表確認を前提とする。
- 顧客カルテ画面: 標準List/ビューの導線が先行候補。連動画面は未実装で、Power Apps/SPFxの選択と実機評価が必要。
- Excel v3: SharePoint接続プレースホルダー付きPower Query雛形。実接続/更新未検証で、追加Listを含まない。[Power Query設計](../dashboard/EXCEL_V3_POWERQUERY_DESIGN.md)参照。

顧客ステータス/ライフサイクルや入力方針の基礎は[顧客ライフサイクル設計](CUSTOMER_LIFECYCLE_DESIGN.md)にある。OpportunityからWorkHistoryへの変換は既存設計・[フロー手順](../flows/opportunity_to_work_transition.md)に従う。これらの設計記載は運用稼働を意味しない。

## 段階別ロードマップ

| 段階 | 先行成果物と作業 | 依存関係 | 受入条件 / ゲート |
|---|---|---|---|
| 0. 準備・判断記録 | データ責任者、PO、Lists/Power Platform管理者、運用保守担当を特定。対象業務・正本・利用者・保持/閲覧境界・停止/復旧方法を決める。既存PR #190と各設計の未決項目を決定ログに整理。 | 着手前。実データには触れない。 | 責任者と決定者が明記され、未決事項に担当/期限が付く。POが次段階のsandbox範囲を承認。 |
| 1. 低リスク検証 | 既存 schema/view 定義と契約の差分を静的照合。OpportunitiesのPhase/Outcome、キー不変条件、顧客・物件・工事ビューを合成fixtureで試す。Opportunity→WorkHistoryを二重作成防止・再試行・失敗復旧込みでsandbox検証。 | 段階0。現行5 List定義とフロー仕様。 | 必須ID一意、孤児0、CustomerCode/Lookup一致、失注Phase保持、成約後の参照整合が合成データで再現可能。再実行の重複作成0。証跡は架空値のみ。 |
| 2. 顧客・物件・工事の操作性 | まず標準ビュー、検索、顧客ID起点のリンク/入力案内をプロトタイプ化。Power AppsまたはSPFxが必要なら機能要件・委任/件数・ライセンス・保守者を評価するPoCを別計画にする。 | 段階1合格。UI方式の決定者と保守者。 | ユーザーが顧客を識別し、関連する物件/工事をキーで追える。権限境界、エラー/空結果、検索規模、アクセシビリティを合成データで確認。方式決定はPO/管理者承認。 |
| 3. 商談・契約の履歴完成 | Opportunitiesを独立商談として運用する案を確認。Contracts設計の本/追加/変更契約の粒度、金額定義、WorkHistory旧列の併存/廃止条件を決め、Contractsは必要性確認後にHIGHの別スキーマ変更として提案。 | 段階1。契約業務責任者の定義。 | 複数商談・複数契約を上書きせず記録できる仕様、商談/契約/工事の参照と金額の二重計上防止が承認済み。未決Choice/旧値を推測しない。 |
| 4. AfterService・協力業者 | サービスと小口工事の境界、関連工事リンク、必須/任意項目を確定。協力業者の割当粒度・縦持ち展開・容量を合成データで評価。List案は別HIGH schema PR、移行は別HIGH計画にする。 | 段階1、各業務責任者、段階3との金額/契約境界。 | サービス受付を工事売上と二重計上しない。有償化時に別WorkHistoryを参照。業者/工種割当の件数・キー整合・5,000件しきい値対応を測定済み。対応表・未知値処理を承認。 |
| 5. 読取専用帳票・集計 | Power Query接続設計を現行3 Listから拡張する仕様を作成。顧客/物件/工事/商談等は各々の粒度を保ち、品質検査・完全取得・更新時刻を出す。ブック保管/共有範囲、所有者、更新頻度を決める。 | 対象Listのschema・列名・アクセス方針確定、管理者の接続承認。 | sandboxの合成データでキー結合、行数・孤児・重複・型変換・ページング完全性・更新失敗表示を確認。Excelは読み取り専用でListsへ書戻さない。取得コピーの共有/廃棄方針承認。 |
| 6. 本番準備・切替判断 | HIGH変更の独立レビュー、テナント検証、データ移行リハーサル、バックアップ/復旧・監査・段階切戻し手順を別途用意。実移行・公開は独立した承認後に限る。 | 段階0–5の該当受入条件、独立レビュー、管理者/業務責任者。 | POとデータ責任者が対象/対象外、実データ利用根拠、権限、件数照合、ロールバック、運用窓口を明記して承認。これらがない限り本番接続/書込み/切替を行わない。 |

## 最初の実装スライス

最初は、既存定義だけを対象にした**sandbox合成データによるOpportunity→WorkHistory一連の受入検証**を推奨する。新規Listや本番データを持ち込まず、CustomerCode/Lookup整合、Opportunityの終了一貫性、作成済みWorkHistoryの重複防止、再試行/ロールバック、既存ビューからの追跡を小さく検証でき、顧客履歴の中心フローに直接関係する。実装前にシナリオと成功/失敗条件を固定し、結果がそろったら別PRでHIGH分類要否を判定する。

## HIGH分類・別承認が必要な変更

この文書の編集はdocs-only LOW。以下は本ロードマップPRの対象外で、変更ごとに分類し独立レビュー/承認を行う。

- `provisioning/schema/lists.json`、CRM contract、ID/Choice/索引/Lookup、移行・削除・既存列の意味変更を含むスキーマ変更（HIGH、独立レビュー）。
- provisioningや実機のSharePoint List/ビュー/ページ、Power Apps/SPFx、接続・認証、アプリ/サイト公開、権限/共有/DLP等の変更（実環境管理者および業務オーナーの承認。HIGH審査が必要なコード/構成変更は別PR）。
- 実顧客データ/ワークブック/Salesforceデータのアクセス、エクスポート、加工、sandbox持込み、本番移行、帳票配布（データ責任者・プライバシー責任者の明示承認と管理された手順。ロードマップだけでは許可されない）。
- 認証情報/秘密情報、外部連携、広範な権限、書込み自動化、削除/マージ、実データに作用する一括変更（個別リスク審査、独立レビュー、担当オーナー承認）。
- Power Apps/SPFxの方式選定・配布、Excelの実サイト接続・共有は、それぞれ運用保守者/PO/M365管理者/データ責任者の承認前に適用しない。

## 次段階へ進む停止条件

合成データで必須キー・参照整合・件数/更新完全性を証明できない、方式の保守者がいない、未確定値を推測しないと移行できない、必要な承認者が定まらない、またはExcelスナップショットの配布境界を決められない場合は、その段階で停止し決定事項を更新する。実顧客データを使って問題を調べることは代替策にしない。

## 参照

- [顧客レコード全体設計](https://github.com/tanihidegit/nojima-crm-mock/blob/docs/customer-record-architecture/docs/customer_data/CUSTOMER_RECORD_ARCHITECTURE.md) — 推奨モデル、関係キー、画面/Excel責務、未決事項
- [顧客ライフサイクル設計](CUSTOMER_LIFECYCLE_DESIGN.md)
- [Opportunity List設計](../roadmap/OPPORTUNITIES_LIST_DESIGN.md)
- [Opportunity→工事移行手順](../flows/opportunity_to_work_transition.md)
- [Contracts List設計案](../roadmap/CONTRACTS_LIST_DESIGN.md)
- [AfterService List設計・移行計画](../roadmap/AFTER_SERVICE_LIST_DESIGN.md) / [移行](../roadmap/AFTER_SERVICE_MIGRATION_PLAN.md)
- [協力業者縦持ち設計案](../roadmap/SUBCONTRACTORS_NORMALIZED_DESIGN.md)
- [Excel v3 Power Query設計](../dashboard/EXCEL_V3_POWERQUERY_DESIGN.md)
- [Power Apps / SPFx比較](../roadmap/SPFX_VS_POWERAPPS_UPDATE.md)
- [承認済み顧客アーキテクチャ PR #190](https://github.com/tanihidegit/nojima-crm-mock/pull/190)

