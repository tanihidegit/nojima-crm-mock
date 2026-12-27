# P1 商談ID採番（v43適用要件）

> **2026-12-27 方針変更**: Flow（`CRM_ID_AllocateAndCreate`）が未作成で Flow 権限もないため、
> Canvas の ID 採番は Flow 無しの Max+1 数式方式へ復元した（v40–v42 export / v77 Screen2）。
> プレフィックスは `lists.json` 準拠（顧客 `C`+4桁 / 物件 `B`+4桁 / 商談 `OPP-`+5桁）。公開済み検証 v01 の読み取り取得物も `OPP-00001` 形式を使用する。
> 競合時は既存の重複チェックで通知し再押下させる（同時登録は稀なため追加リトライなし）。
> `lists.json` の `autoNumber.mode=tenant-adapter-retry-required` と retryLimit は CI ツール用契約として維持し、商談の最小桁数だけを公開済み検証 v01 に合わせて5へ更新する。
> 以下の Power Apps 側の記述はこの方針で置き換えられる。

## 状態

リポジトリ上のCanvasエクスポートは `CRM_ID_AllocateAndCreate` 呼出へ更新済み。
Power Apps Studio での保存・公開、SharePoint の既存行更新、本番操作は含まない。

## 検出事項

公開記録 v40 / export v41 の `Screen2.Button1.OnSelect` は `OP-NNNN` を生成する。
SSOT `Opportunities.OpportunityId` と公開済み検証 v01 の正規形式は `OPP-NNNNN` であるため、
この経路をそのまま利用してはならない。

## 必須の置換

商談の新規作成は、画面で `Max(Filter(...))` を実行する方式を廃止し、
`tools/crm_intake/intake.py` と同じ契約を実装した承認済みのテナントアダプター
（Power Automate またはサービス）だけへ委譲する。

1. 画面は利用者入力の `OpportunityId` を送らない。ID欄は非表示または読取専用にする。
2. アダプターは `OPP-` + 最低5桁の候補を生成し、`OpportunityId` の
   required / indexed / unique 制約下で作成する。
3. HTTP 409 または一意制約エラー時は最大3回、現在最大値を再読取して再試行する。
   4回目は `ID_ALLOCATION_RETRY_EXHAUSTED` として作成せず、画面に失敗を返す。
4. `CustomerId` Lookup を必須とし、`CustomerCode` は参照先 `CustomerId` からのみ
   ミラーする。Codeだけの入力または不一致は保存しない。

`OPP-` への文字列置換だけでは競合再試行がないため、この要件を満たさない。
Studio での適用前に独立レビューと sandbox の同時二重送信試験を行う。アダプターの
共通契約は [`CRM_ID_ALLOCATE_AND_CREATE_ADAPTER.md`](CRM_ID_ALLOCATE_AND_CREATE_ADAPTER.md) を参照する。
