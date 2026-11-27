# ActivityLogs 11/30スコープ外の記録

- 決定日: 2026-11-28
- 決定者: PO (tanih)
- 関連PR: #143 (schema定義)、#145 (ダッシュボード案)、#149 (Excel雛形)、#150 (カルテ統合案)

## 決定内容

ActivityLogs（PR #143でschema定義済み）は2026-11-30限定利用MVPの実機適用対象外とする。

## 理由

- PR #143はschema定義のみ。実機サンドボックスへの適用未実施。
- 閲覧・入力のE2E受入確認未実施。
- 11/30の限定利用では CustomersV1 / Properties / WorkHistory の3リストのみを実機対象とする。

## 11/30時点の扱い

- schema/lists.jsonへのActivityLogs定義は残す（実装準備済みの状態を維持）
- SharePointへの実機適用は行わない
- PR #145/#149/#150のダッシュボード・Excel・カルテ統合案はローカルプロトタイプとして保持

## 次のマイルストーン

Issue #95 Sprint 2（2026-12-15〜）でActivityLogsの実機適用・E2E・受入確認を実施する。
