# CRM P1 顧客カルテ起点の連携・二重入力監査

実施日: 2026-12-22（ローカル、合成データのみ）

## 結論

顧客→物件→商談→工事→アフターの新規入力境界は、`tools/crm_intake/tests/test_intake.py` で C2061 → B1056 → `OPP-*` → `W*` → `AS-*` を作成し、Lookup と Code の一致を確認した。既存の商談→工事遷移は `tools/opp_to_work/tests/test_opportunity_lifecycle_acceptance.py` で、成約条件、相互Lookup、冪等再実行、アフターへの参照を確認した。

SharePoint 実機、Power Apps、Power Automate には接続も書込みもしていない。したがって以下の「確認済み」はリポジトリのスキーマ・ローカル実装・合成テストについてのみであり、実機のPASSを意味しない。

## 確認済みの連携

| 経路 | 根拠 | 状態 |
|---|---|---|
| 顧客→物件 | `Properties.Customer` / `CustomerCode`、入力ゲート | ローカルで一致を確認 |
| 顧客→商談 | `Opportunities.CustomerId` / `CustomerCode`、入力ゲート | ローカルで一致を確認 |
| 商談→工事→商談 | `WorkHistory.Opportunity` / `OpportunityCode` と `Opportunities.WorkId`、OPP2WORKのロック・ETagテスト | ローカルで冪等・相互参照を確認 |
| 物件→工事 | `WorkHistory.Property` / `PropertyCode` | ローカルで一致を確認 |
| 工事→アフター | `AfterService.RelatedWork` / `RelatedWorkCode` | ローカルで一致を確認 |
| 物件→業者・設備 | `SubcontractAssignments` / `PropertyEquipment` のLookup/Code構造 | スキーマ監査のみ。カルテREST画面には未表示 |

## 残るリスク

| 重要度 | 内容 | 対応 |
|---|---|---|
| 高 | 実機の SharePoint 標準フォームは Lookup と Code を自動同期しない。入力ゲートを経由しない直接編集は不整合を作り得る。 | Power Apps/Flow アダプターの実装、またはフォーム制御を別承認作業で行い、実機で検証する。権限変更は本PRではしない。 |
| 高 | schema の `autoNumber` はテナント機能ではない。最大値+1は同時書込みで衝突し得る。ローカル受入モデルは最大3回の再読取り・再試行を検証するが、実機アダプターのHTTP 409/一意制約再試行は未配備。 | 実機フロー/アダプターで一意制約エラー時の最大3回再試行、4回目のfail-closed、同時二重送信受入試験を実装・独立レビューする。 |
| 高 | 既存の `CustomerStatus` / `RegisteredOn` 空欄は、列既定値だけでは埋まらない。 | 退避CSV、Created日付を使う限定バックフィル、読み戻し、対象ID限定ロールバックをPO承認後のsandbox手順として実施する。本PRでは実データを更新しない。 |
| 中 | 5,000件を超える顧客一覧は、非委任Power Apps検索またはクライアント全件検索では完全性を保証できない。 | RESTカルテは5,000件超でfail-closedする。顧客ID等のインデックス付きサーバー検索を別設計・別実機受入で追加する。 |
| 中 | 顧客カルテの SharePoint REST モードは読み取り専用で、現状は CustomersV1 / Properties / WorkHistory を取得する。商談、アフター、業者、設備は実Listsからはまだ読まない。 | カルテの対象範囲を拡張する別UI PRで、各リストを Code 等値フィルターとページングで追加する。 |
| 中 | ローカルカルテの契約・物件画面は合成モック専用で、実機の商談→工事フローを起動しない。 | 表示上の操作を実機連携済みと誤認しない。実装・公開はPO承認後に別作業で行う。 |
| 低 | 業者・設備は物件とのデータ構造を持つが、現在の顧客カルテには参照表示のみの合成表現がある。 | 表示要件と委任/件数要件を確定してから実機読取りを追加する。 |

## 証跡

- `python -I tools/crm_intake/tests/test_intake.py` — 8 tests PASS（競合再読取り・最大3回再試行・WorkId互換を含む）
- `python -I tools/opp_to_work/tests/test_opportunity_lifecycle_acceptance.py` — 5 tests PASS
- `python -I tools/opp_to_work/tests/test_opp_to_work.py` — 42 tests PASS
- `python -I tools/after_service/tests/test_after_service.py` — 49 tests PASS
- `python -I mock/customer_karte/test_sp_rest.py` — 19 tests PASS（安全なページングと5,000件超のfail-closedを含む）
- `python -I tools/ci/run_all_tests.py` — 50 suites: 47 PASS、`views_gen` はブラウザー非依存の 2 skip、`sandbox_client_operator_lock` は既存の環境依存 1 skip を CI が unexpected skip として FAIL（34 tests、機能失敗なし）。`terminology_check` は advisory warning。対象P1の各スイートは PASS。

`schema/lists.json` を含むため、本PRは HIGH 領域として独立レビュー対象である。実データ、実機リスト、権限、公開設定には変更を加えていない。
