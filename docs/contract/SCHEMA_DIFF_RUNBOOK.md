# 実Lists 照合 → 不足列の追加計画 (1枚手順) — Issue #60 (3)

対象: 検証サイト `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` の 3 Lists (CustomersV1 / Properties / WorkHistory)。
**この手順は全て読取専用・オフライン。資格情報を AI/リポジトリに渡さない。Lists の削除・再作成は禁止。旧デモサイト (nojima-crm-mock) は触らない。**
ツール: `tools/schema_diff/schema_diff.py` (PR #59、merge 後に main) + 契約 `docs/contract/CRM_DATA_CONTRACT.md`。
フォーマット詳細は `docs/schema_diff/README.md` (#59)。

## 0. 適合確認 (済)
#59 の schema_diff を `provisioning/schema/lists.json` に対して実行済み: スキーマ由来の `simple` スナップショット → exit 0 (一致)、
意図的に劣化させたスナップショット (列欠落 / `Properties.CustomerCode` の索引なし / `WorkHistory.WorkId` の一意なし) → exit 1 で
`COLUMN_MISSING` `INDEXED_DIFF` `UNIQUE_DIFF` を検出し、fix plan は `add_column` `set_indexed` `set_unique` のみ (削除なし)。
(本番テナントでは未検証。実スナップショットで初めて書式差が出る可能性あり → その場合 exit 2 / `*_UNVERIFIABLE` で止まる。推測しない。)

## 1. スナップショット取得 (運用者 or Chrome エージェント、読取のみ・GET)
1. 運用者がブラウザで検証サイトにサインイン済みであること (資格情報は運用者のブラウザ内のみ)。
2. 推奨 (a) Graph Explorer: `GET https://graph.microsoft.com/v1.0/sites/{site-id}/lists?$expand=columns`
   (権限 Sites.Read.All。`indexed` `enforceUniqueValues` `required` `defaultValue` `choice.choices` `lookup.listId/columnName` が取れる)。
   応答 JSON をそのまま `snapshot_graph.json` に保存。
3. 取れない項目がある場合 (b) SharePoint REST を 3 List 分、ブラウザで開く (GET):
   `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/_api/web/lists/getbyurl('Lists/<URL名>')/fields?$select=InternalName,Title,TypeAsString,Required,Indexed,EnforceUniqueValues,Choices,DefaultValue,LookupList,LookupField,Hidden,ReadOnlyField&$format=json`
   `docs/schema_diff/README.md` の封筒形式で包む。
4. **項目データ (`/items`) は取得しない。** 列定義のみ。スナップショットに顧客データが含まれていないことを目視確認。
5. リストの URL 名 (webUrl 末尾) が `CustomersV1` / `Properties` / `WorkHistory` と一致するか確認 (契約 `LIST_URL` の前提。違えば契約側の定数と UI の設定を直す)。

## 2. 照合
```
python tools/schema_diff/schema_diff.py --snapshot snapshot_graph.json --json-report diff.json --fix-plan plan.json
```
終了コード: 0=一致 / 1=差分 (または未検証プロパティあり) / 2=入力不正。出力は列名・型のみ (値なし)。

## 3. 差分の読み方 (契約への影響)
| コード | 意味 | 対応 |
|---|---|---|
| `INTERNAL_NAME_MISMATCH` | 表示名は一致するが内部名が違う (日本語名の `_x....` 等) | **最優先**。loader/UI は内部名を使う。列を ASCII 内部名で新規作成 (既存列は消さない)。PO 承認なしに旧列を廃止しない |
| `COLUMN_MISSING` | 列がない | `add_column` (fix plan) |
| `UNIQUE_DIFF` / `INDEXED_DIFF` | キー列の一意・索引なし | **冪等性と 5,000 件閾値の前提**。索引 → 一意の順。重複データがないことを先に確認 |
| `TYPE_MISMATCH` / `LOOKUP_TARGET_*` | 型 / Lookup 先違い | 自動修正しない (`manual`)。新規列で作り直し、移行は人手 |
| `CHOICE_MISSING` | 選択肢不足 | `add_choices` |
| `REQUIRED_*` / `DEFAULT_DIFF` | 必須 / 既定値違い | 設定のみ変更。既存行が空でないか確認してから必須化 |
| `*_UNVERIFIABLE` | スナップショットが値を持たない | 一覧設定画面で確認し再出力 (`--allow-unknown` は最終手段) |
| `COLUMN_EXTRA` / `LIST_EXTRA` | 余剰 (info) | 無視可。削除提案はしない |

契約が前提とする不変条件 (必ず緑にする): 3 キー列 (CustomerId/PropertyId/WorkId) は 必須+一意+索引、`NameNormalized` `CustomerCode`
`CompletedOn` `PropertyId` は索引、`Customer` は CustomersV1.CustomerId への Lookup、`Property` は Properties.PropertyId への Lookup。

## 4. 追加計画の実行 (ここから先は PO 承認と別手順)
`plan.json` は **提案のみ** (`destructive:false` `neverDelete:true`)。適用は、PO 承認 + 運用者 (または承認済み provision 経路) による
手動/ガード付き実行。AI は実行しない。適用後は 1→2 を再実行して exit 0 を確認し、`tools/e2e_record` の記録に結果 (exit code・日時・スナップショット SHA256) を残す。

## 5. sandbox_client (main) の読取機能に関する不足 → Issue #57 へ提案 (実装は HIGH の別 PR)
現状の read は `lists?$select=id,name,webUrl` と キー指定の `items?$filter=...` のみ。次が無い:
1. **列定義の読取** (`GET /sites/{id}/lists/{id}/columns` または `lists?$expand=columns`) — スナップショットの自動取得用。読取専用サブコマンドとして `run_sandbox.py --snapshot` (列定義のみ・項目データなし・出力はファイル)。
2. **リストの webUrl 末尾の検証** — 契約 `LIST_URL` との一致確認 (既に取得している webUrl を使えるはず)。
3. **件数の読取** (閾値監視 3,000/5,000 件の警告) — Graph の list には件数がないため REST `ItemCount` か、`$top=1&$count` の可否を検証して決める。
4. **UI 契約の読取クエリの実機検証** (`startswith` / `CustomerCode eq` / `$orderby` が索引で動くか) — 少量合成データでの 1 回限り確認として。
これらは本 PR では実装しない (HIGH 領域のため #57 後続の独立レビュー対象)。
