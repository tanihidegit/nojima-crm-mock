# CRM_ID_AllocateAndCreate Flow ランブック

Canvas (`p1_export_v40`〜`v42`、検証 v01 v77) が呼ぶ `CRM_ID_AllocateAndCreate.Run(listName, payloadJson)` の実体。
定義: [`flow10_crm_id_allocate_and_create.json`](../notifications/flows/flow10_crm_id_allocate_and_create.json)、
接続・Lookup 契約: [`crm_id_allocate_and_create_validation.binding.json`](../notifications/flows/crm_id_allocate_and_create_validation.binding.json)、
契約: [`CRM_ID_ALLOCATE_AND_CREATE_ADAPTER.md`](../powerapps/CRM_ID_ALLOCATE_AND_CREATE_ADAPTER.md)。

> **状態: 定義のみ(未インポート・未有効化)。** `lists.json` の `autoNumber`(`tenant-adapter-retry-required`)は変更しない。
> 適用には Flow 作成権限、独立レビュー、PO承認、sandbox での競合試験が必要。本番公開・既存データ更新は対象外。

## 対象

| listName | ID | 書式 | Lookup |
|---|---|---|---|
| `CustomersV1` | `CustomerId` | `C` + 4桁以上 | なし |
| `Properties` | `PropertyId` | `B` + 4桁以上 | `CustomerItemId` → `Customer`(REST `CustomerId`)、`CustomerCode` |
| `Opportunities` | `OpportunityId` | `OPP-` + 4桁以上 | `CustomerItemId` → `CustomerId`(REST `CustomerIdId`)、`CustomerCode` |

書式は `lists.json` の `autoNumber` と一致(テストで検証)。他リスト(WorkHistory/AfterService 等)は本Flowの対象外
(AfterService は flow06、WorkHistory は承認済み入力アダプターが採番)。

## 処理

1. `listName` が対象外なら `LIST_NOT_SUPPORTED` で失敗。
2. `payloadJson` にID列が含まれていれば `ID_MANAGED` で失敗(クライアントIDは受け付けない)。
3. Properties/Opportunities は `CustomerItemId` と `CustomerCode` 必須(`LOOKUP_REQUIRED`)。CustomersV1 を `ID eq CustomerItemId and CustomerId eq CustomerCode` で検索し、1件でなければ `LOOKUP_CODE_MISMATCH`。
4. Until(最大4回 = 初回 + 409再読取3回):
   全ページ再読取 → 接頭辞一致かつ数値 suffix のみ抽出 → `max+1`(文字列ソートなし。`C9999`→`C10000`)→ SharePoint REST `POST /items` で作成。
5. HTTP 409(一意制約違反)のみ再試行。409以外は即停止し `CREATE_FAILED:<status>`。4回とも409なら `ID_ALLOCATION_RETRY_EXHAUSTED`。
6. 成功時 `{ "businessId": "..." }` を返す。**既存行へのPatchは行わない**。失敗時は Terminate(Failed)で、Canvas の `IfError` が通知し ID なし登録を行わない。

## 導入手順(sandbox)

1. `nojima-crm-sandbox` で Power Automate にインポート(接続は binding の埋込み SharePoint 接続)。リスト名(`listTitle`)は `lists.json` の表示名。環境でタイトルが異なる場合は `Compose_Config` を合わせる。
2. 初回は「SharePoint HTTP 要求」の Lookup REST 列名(`CustomerId` / `CustomerIdId`)をテナントの内部名で確認する(未確認)。
3. 受入(架空データのみ、試験後に削除): 各リストで作成 → ID形式/Lookup/Code、ID持込み拒否、Lookup不一致拒否、並列2リクエストで409再試行、`C9999` 相当での桁拡張。
4. Canvas v40〜v42 / v77 を Studio で Flow に接続・公開(Flow 未接続・失敗時は従来どおり登録禁止)。

## 運用・ロールバック

- Flow を無効化すると新規作成は fail-closed で停止する(ID なし作成は発生しない)。
- 失敗は実行履歴の `LOOKUP_*` / `ID_*` / `CREATE_FAILED` コードで判別。
- 同時実行の安全性は SharePoint の一意制約+409再読取に依存する(ロックは使わない)。
