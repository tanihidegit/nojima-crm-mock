# CRM ID 自動生成 HIGH 是正（2026-12-26）

## SSOT と対象

GitHub `origin/main` の `99b4278209aa3ccfcfb9d1d3a03e581c795c198d` を基準にした。
読み取り専用で取得した公開済み `野島建設CRM_顧客カルテ_検証v01` は、v77 Screen2 に
`OP-` の画面内最大値採番と `Patch(商談, Defaults(商談), ...)` が残ることを確認した。
既存顧客・実データは読取りも含めて変更していない。

## 是正した作成経路

| 経路 | 是正 |
|---|---|
| 検証 v01 v77 / Screen2 / 商談 | `CRM_ID_AllocateAndCreate.Run("Opportunities", ...)` のみを呼ぶ。`CustomerItemId` を payload に渡し、業務IDが空・Flow未接続・Flow失敗なら通知して ID なし作成を禁止する。 |
| 検証 Flow 接続・Lookup | `crm_id_allocate_and_create_validation.binding.json` で sandbox URL、SharePoint 埋込み接続、`Properties.CustomerItemId → Customer / CustomerCode`、`Opportunities.CustomerItemId → CustomerId / CustomerCode` を固定した。採番は数値 suffix 全読取、初回＋409再読取3回である。 |
| AfterService 点検 Flow | `flow06_inspection_schedule_generate.json` を sandbox 固定接続に変更した。顧客 Lookup と CustomerCode が一致しなければ作成せず、`AS-` suffix 全件読取と HTTP 409 専用の最大3回再試行を実装した。 |

## 検証

- `python -X utf8 tools/powerapps/tests/test_id_generation_check.py` — 6 tests passed
- `python -X utf8 tools/crm_intake/tests/test_intake.py` — 12 tests passed
- `python -m json.tool docs/notifications/flows/flow06_inspection_schedule_generate.json`
- `git diff --check`

静的CIは v77 の旧 `OP-`・`Defaults(商談)`、未接続プレースホルダー、AfterService の item ID 降順採番、409以外の再試行、Lookup/Code 検証欠落を失敗にする。

## 残リスクと導入境界

Flow は検証環境専用の接続参照を定義したが、読み取り時点で cloud flow は存在せず、ここではインポート・有効化していない。独立レビュー後、隔離した架空顧客・架空物件だけで `CustomerItemId` と Lookup/Code、409競合、作成後削除を受入確認してから v77 を公開する。本番公開、権限変更、マージ、既存顧客データの変更は禁止範囲として実施していない。
