# `CRM_ID_AllocateAndCreate` アダプター契約

Power Apps の顧客・物件・商談の新規作成は、画面内の `Max+1` ではなく、この
アダプターにのみ委譲する。実装コアは
[`tools/crm_intake/tenant_adapter.py`](../../tools/crm_intake/tenant_adapter.py) の
`allocate_and_create` であり、Power Automate から呼ぶサービス/承認済み接続は
同じ入出力・失敗コードを守る。

## 入力・出力

| 入力 | 内容 |
|---|---|
| `listName` | `CustomersV1` / `Properties` / `Opportunities` 等、SSOTに `autoNumber` があるリスト |
| `payloadJson` | ID列を含まない作成値。Lookup は item IDで渡し、アダプターが `*Code` をミラーする。 |

成功時は `{ "businessId": "C10000" }` のように確定業務IDを返す。IDを含む入力、
Lookup/Code不整合、必須参照の欠落、4回目の一意競合は失敗にし、既存行を更新しない。

## 採番・競合処理

1. リストを再読取し、SSOTの prefix と数値suffixで最大値を算出する。文字列ソートは使わないため、`C9999` の次は `C10000`、`B9999` の次は `B10000` になる。
2. required / indexed / unique のID列を含めて作成する。
3. HTTP 409 / 一意制約違反なら最大3回、必ず再読取して候補を作り直す。4回目は `ID_ALLOCATION_RETRY_EXHAUSTED` で停止する。
4. 成功以外で既存行へのPatch・再採番・自動修正を行わない。

## Power Apps 側

`p1_export_v40` / `v41` / `v42` の顧客・物件・商談の新規作成は
`CRM_ID_AllocateAndCreate.Run(...)` を呼ぶ。編集時は従来どおり対象行を更新できるが、
業務IDを送らず変更もしない。StudioでFlow接続を追加するまでは公開しないこと。

この文書とコードは sandbox 用の実装契約であり、実テナントへの接続・公開・既存データ
更新は含まない。適用には独立レビュー、PO承認、sandboxでの競合試験が必要である。
