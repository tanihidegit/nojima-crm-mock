# `CRM_ID_AllocateAndCreate` アダプター契約

> **2026-12-27 方針変更**: Flow（`CRM_ID_AllocateAndCreate`）が未作成で Flow 権限もないため、
> Canvas の ID 採番は Flow 無しの Max+1 数式方式へ復元した（v40–v42 export / v77 Screen2）。
> プレフィックスは `lists.json` 準拠（顧客 `C`+4桁 / 物件 `B`+4桁 / 商談 `OPP-`+5桁）。公開済み検証 v01 の読み取り取得物も `OPP-00001` 形式を使用する。
> 競合時は既存の重複チェックで通知し再押下させる（同時登録は稀なため追加リトライなし）。
> `lists.json` の `autoNumber.mode=tenant-adapter-retry-required` と retryLimit は CI ツール用契約として維持し、商談の最小桁数だけを公開済み検証 v01 に合わせて5へ更新する。
> 以下の Power Apps 側の記述はこの方針で置き換えられる。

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

`p1_export_v40` / `v41`、および公開済み検証 v01 の v77 Screen2 の商談新規作成は
`CRM_ID_AllocateAndCreate.Run(...)` を呼ぶ。編集時は従来どおり対象行を更新できるが、
業務IDを送らず変更もしない。v77 は Flow が未接続・失敗・業務ID空欄のいずれでも
直接 Patch へフォールバックせず、IDなし登録を禁止する。

検証環境への接続先・Canvas payload の対応は
[`crm_id_allocate_and_create_validation.binding.json`](../notifications/flows/crm_id_allocate_and_create_validation.binding.json)
で固定する。これは `nojima-crm-sandbox` 専用で、`Properties.CustomerItemId → Customer / CustomerCode` と
`Opportunities.CustomerItemId → CustomerId / CustomerCode` を Flow 側で検証する。接続先を別環境へ
置換する変更、本番公開、権限変更はこの契約の対象外である。

この文書とコードは sandbox 用の実装契約であり、実テナントへの接続・公開・既存データ
更新は含まない。適用には独立レビュー、PO承認、sandboxでの競合試験が必要である。
