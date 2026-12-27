# P1 商談ID採番（v43適用要件）

> **2026-12-27 方針変更**: Flow（`CRM_ID_AllocateAndCreate`）が未作成で Flow 権限もないため、
> Canvas の ID 採番は Flow 無しの Max+1 数式方式へ復元した（v40–v42 export / v77 Screen2）。
> プレフィックスは `lists.json` 準拠（顧客 `C`+4桁 / 物件 `B`+4桁 / 商談 `OPP-`+5桁）。公開済み検証 v01 の読み取り取得物も `OPP-00001` 形式を使用する。
> 競合時は既存の重複チェックで通知し再押下させる（同時登録は稀なため追加リトライなし）。
> `lists.json` の `autoNumber.mode=tenant-adapter-retry-required` と retryLimit は CI ツール用契約として維持し、商談の最小桁数だけを公開済み検証 v01 に合わせて5へ更新する。
> 以下の Power Apps 側の記述はこの方針で置き換えられる。

## 状態

リポジトリ上の Canvas エクスポートは Flow を呼ばず、候補が500件未満のときだけ画面内で数値 suffix の全件 `Max+1` を計算する。
Power Apps Studio での保存・公開、SharePoint の既存行更新、本番操作は含まない。

## 検出事項

SSOT `Opportunities.OpportunityId` と公開済み検証 v01 の正規形式は `OPP-NNNNN` である。
過去の4桁 `OPP-` IDと5桁 IDが混在しても、文字列の降順で最新 ID を選んではならない。たとえば
`OPP-0001` は `OPP-00002` より文字列上は大きく見えるが、数値 suffix の最大値は後者の `2` である。

## 必須の置換

商談の新規作成は、画面で次の Flow 無しの `Max+1` 方式を使う。テナントアダプター／Power Automate は
未作成であり、この経路には存在しない。

1. `Refresh(商談)` の後、`StartsWith(商談ID, "OPP-")` の候補件数が500件以上なら、保存を停止する。
   `Mid`/`Value` の数値suffix変換は SharePoint 非委任のため、最小行取得上限の500件以上では
   全件最大値を保証できない。画面は管理者へサーバー側採番方式の導入を依頼する明確なエラーを表示し、`Patch` を実行しない。
2. v77成果物の [`AppSettings.id-allocation-v77.json`](screen2_salesowner_v77/AppSettings.id-allocation-v77.json) は、
   公開済み検証v01から read-only `pac canvas download` で取得した `Properties.json` の
   `DefaultConnectedDataSourceMaxGetRowsCount=2000` を読む。Canvasの **Data row limit** を2000へ固定する（最低500）。この設定は採番安全条件であり、
   値を変更する場合は独立した委任レビューと500/501境界回帰テストの再検証を要する。
3. 候補が500件未満の場合のみ、全候補から `IfError(Value(Mid(商談ID, 5, 10)), 0)` を取り、
   `Max` で数値 suffix を求める。`OPP-` + `Text(_max + 1, "00000")` を生成し、既存の4桁／5桁 IDは再採番・更新しない。
4. 生成候補が既存の `商談ID` と重なる場合は保存せず通知し、利用者に再押下を求める。
   この画面内方式には自動リトライがないため、同時登録の競合を解消しない。
5. `CustomerId` Lookup を必須とし、`CustomerCode` は参照先 `CustomerId` からのみ
   ミラーする。Codeだけの入力または不一致は保存しない。

Studio での適用前に独立レビューと sandbox の同時二重送信試験を行う。既存ID、
SharePoint の実データ、権限、公開済みアプリはこの文書更新の対象外である。
