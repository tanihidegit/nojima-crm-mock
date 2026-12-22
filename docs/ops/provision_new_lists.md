# 新規4リストのprovision運用手順

対象: `provisioning/schema/lists.json` に定義済みで、検証環境に未作成だった4リスト。

| 内部名 | 表示名 | 列数 | ルックアップ参照先 |
|---|---|---|---|
| Payments | 入金管理 | 20 | WorkHistory(WorkId) / CustomersV1(CustomerId) / Opportunities(OpportunityId) |
| ActivityLogs | 活動履歴 | 11 | CustomersV1(CustomerId) / WorkHistory(WorkId) |
| MonthlyPaymentsSnapshot | 月次入金スナップショット | 11 | なし |
| MonthlyPaymentsSnapshotLine | 月次入金スナップショット明細 | 12 | なし |

`provision.py` はスキーマ内の全リストを汎用的に処理するため、コード変更は不要。`--lists` で対象を4件に絞る。

## 前提

- 参照先の `CustomersV1` / `WorkHistory` / `Opportunities` が対象サイトに作成済みであること(計画上は dependency-only 扱いで、変更されない)。
- 対象は allowlist(`tools/provision/allowed_sites.txt`)に載った sandbox サイトのみ。デモサイト(`nojima-crm-mock`)は常に拒否される。
- 追加のみ(非破壊)。既存リストは `onExists: skip` で変更されない。

## 手順

1. ドライラン計画を生成する(ネットワーク接続なし)。

   ```
   python tools/provision/provision.py --schema provisioning/schema/lists.json \
     --lists Payments,ActivityLogs,MonthlyPaymentsSnapshot,MonthlyPaymentsSnapshotLine \
     --out plan.json
   ```

   `scope.lists` が4件、`scope.dependencyOnlyLists` が `CustomersV1, Opportunities, WorkHistory` であることを確認する。

2. サイトガードを確認する(任意)。`--check-site <sandbox URL> --allowlist tools/provision/allowed_sites.txt` を付ける。
3. 実行前にドライランする(`-Execute` なし)。

   ```
   ./tools/provision/Invoke-Provision.ps1 -PlanPath plan.json -TargetSiteUrl <sandbox URL> -ClientId <app id> `
     -Lists Payments,ActivityLogs,MonthlyPaymentsSnapshot,MonthlyPaymentsSnapshotLine
   ```

4. PO承認後に実行する。`-ApprovalRef 'PO-APPROVED:#<issue>-issuecomment-<id>'` と `-Execute` を追加する。
5. 作成後、SharePoint上で各リストの列数・ルックアップ参照先・インデックス(Payments 12 / Line 8 / ActivityLogs 4 / Snapshot 3)を確認する。

## サンプルデータ

- `provisioning/sample/payments.csv`(33行)、`provisioning/sample/activity_logs.csv`(30行)。いずれも架空データ。
- 列はスキーマと完全一致し、Choice値もスキーマ内の選択肢に収まる(`NewListsProvisionTests` で検証)。
- 月次入金スナップショット2リストはサンプルなし(月次バッチが生成する)。
- 投入順: Payments / ActivityLogs は WorkHistory・CustomersV1(・Opportunities)の投入後に行う。

## ロールバック

本ツールは削除を行わない。不要になった場合は sandbox サイト上でリストを手動削除する。デモサイトには実行しないこと。

## テスト

`python -I tools/provision/test_provision.py NewListsProvisionTests`
