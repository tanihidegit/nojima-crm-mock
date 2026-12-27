# `CRM_ID_AllocateAndCreate` アダプター契約

> **2026-12-27 方針変更**: Flow（`CRM_ID_AllocateAndCreate`）が未作成で Flow 権限もないため、
> Canvas の ID 採番は Flow 無しの Max+1 数式方式へ復元した（v40–v42 export / v77 Screen2）。
> プレフィックスは `lists.json` 準拠（顧客 `C`+4桁 / 物件 `B`+4桁 / 商談 `OPP-`+5桁）。公開済み検証 v01 の読み取り取得物も `OPP-00001` 形式を使用する。
> 競合時は既存の重複チェックで通知し再押下させる（同時登録は稀なため追加リトライなし）。
> `lists.json` の `autoNumber.mode=tenant-adapter-retry-required` と retryLimit は CI ツール用契約として維持し、商談の最小桁数だけを公開済み検証 v01 に合わせて5へ更新する。
> この文書内の旧来のアダプター委譲・`Run(...)` 記述は現行方針ではない。

## 現行状態

`CRM_ID_AllocateAndCreate` Flow は未作成であり、Canvas からの
`CRM_ID_AllocateAndCreate.Run(...)` 呼出、承認済み接続、Flow 権限はいずれも存在しない。
[`tools/crm_intake/tenant_adapter.py`](../../tools/crm_intake/tenant_adapter.py) は CI 用のローカル契約実装で、
テナントにデプロイ済みのFlowや接続先を表さない。

## 現行のCanvas採番

1. `Refresh(商談)` の後、`StartsWith(商談ID, "OPP-")` の候補を読む。
2. v77成果物の [`AppSettings.id-allocation-v77.json`](screen2_salesowner_v77/AppSettings.id-allocation-v77.json) は、
   公開済み検証v01から read-only `pac canvas download` で取得した `Properties.json` の
   `DefaultConnectedDataSourceMaxGetRowsCount=2000` を証跡として保持する。Canvasの **Data row limit** は
   推奨値の2000（最低500）に固定する。この設定は採番安全条件であり、
   500未満への変更を含む値の変更時は独立した委任レビューと回帰テストの再検証を必須とする。
3. 候補が500件以上なら保存を fail-closed する。`Mid`/`Value` による数値suffix変換は
   SharePoint に委任できず、最小のアプリ行取得上限である500件以上では全件最大値を保証できないためである。
   画面は管理者へサーバー側採番方式の導入を依頼するエラーを表示し、`Patch` を実行しない。
4. 候補が500件未満の場合だけ、全候補の `Value(Mid(商談ID, 5, 10))` の数値 `Max` に1を加え、
   `OPP-` + 最低5桁で作成する。文字列の降順は使わないため、`OPP-0001` と `OPP-00002` の混在では
   次番は `OPP-00003` となる。
5. 生成候補が既存の `商談ID` と重なる場合は保存せず、利用者に再押下を求める。この方式には
   自動リトライがなく、同時登録の競合を解消しない。

既存の4桁／5桁IDは再採番・更新しない。Power Apps Studioでの保存・公開、SharePointの実データ、
権限、実テナント接続はこのリポジトリ変更の対象外である。

## 将来のサーバー側採番

500件以上の候補を扱うには、サーバー側で全件を安全に走査・採番できる実装が必要である。
将来 Flow またはサービスを導入する場合は、専用の設計・権限レビュー・独立テストを行い、
Canvas 側の `Run(...)` 呼出を追加する前に別途承認を得る。
