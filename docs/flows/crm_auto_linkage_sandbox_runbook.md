# CRM 自動連携 — 検証環境適用手順

対象は `nojima-crm-sandbox` の合成データだけです。本手順は本番、実顧客データ、既存レコードの一括更新、権限変更、フローの自動有効化を許可しません。

## 構成

`docs/notifications/flows/crm_auto_linkage_sandbox.binding.json` を適用台帳とし、全フローを **Off のまま** インポートする。

1. `CRM自動連携_07_契約済みを成約へ同期` は `契約済` かつ `[AUTO-LINK-TEST]` の契約を検証し、顧客・物件・商談の業務IDが一致するときだけ商談を `7.契約 / 成約` にする。工事の作成は既存の商談→工事フローだけが担当する。
2. 既存の商談→工事フローは、`Opportunities.WorkId` が空で、検証済み物件がある場合だけ `WorkHistory` を作る。作成後は商談と工事の双方の Lookup/Code を確認する。
3. `CRM自動連携_08_引渡工事からアフターを起票` は `[AUTO-LINK-TEST]` の引渡済み工事を一度だけ `AfterService` へつなぐ。`RelatedWorkCode` が既にある工事は必ずスキップする。
4. 既存の `CRM - 点検予定自動生成` は物件竣工日の定期点検を作る。08 の初回アフターとは `RelatedWorkCode` の有無で役割を分け、同一受付を二重作成しない。

## 最小の管理者操作

管理者は次だけを実施する。接続作成者・所有者・サイト権限を変更しない。

1. 読取専用で binding のサイト URL、6 List GUID、必須列、`WorkHistory.WorkId` / `AfterService.AfterServiceId` の一意制約を確認する。不一致、未適用列、または実データが見つかった場合は停止する。
2. Power Automate で同一の埋込み SharePoint 接続を使い、07・08・既存06を **Off** でインポートする。接続の再認証は既存接続の所有者だけが行い、新規共有・権限付与はしない。
3. `AUTO-LINK-TEST` 接頭辞の顧客、物件、商談、契約を各1件だけ用意する。既存行を流用、更新、削除しない。
4. 07を有効にし、契約を `契約済` に更新する。商談の顧客・物件 Code/Lookup が一致し `7.契約 / 成約` になったことを確認する。失注・契約解除の商談、Code/Lookup 不一致、物件なしでは変更がないことも確認する。
5. 既存の商談→工事フローが工事を1件だけ作ること、`WorkHistory.OpportunityCode` と `Opportunities.WorkId` が相互に一致すること、`ContractCode` が運用上必要なら既存コア側で記録されることを確認する。競合または書戻し失敗時は新しい工事を手で作らず停止する。
6. 工事を引渡しにして `CompletedOn` を入力してから08を有効にする。`AfterService` が1件だけ生成され、出力された `CustomerCode`・`PropertyCode`・`RelatedWorkCode` が元の工事の `CustomerCode`・`PropertyCode`・`WorkId` とそれぞれ一致することを確認する。Lookup、ID、または `RelatedWork` 列の値は受入条件に含めない。同じ工事を再保存して件数が増えないことを確認する。
7. 検証後は 06/07/08 をOffに戻し、今回作成した `[AUTO-LINK-TEST]` 行だけを管理者が手動で削除する。削除前にID、件数、実行履歴を証跡として保存する。

## 停止条件と未解決事項

- `RelatedWorkCode`、商談の `Property` / `PropertyCode`、または一意制約が未適用なら08を有効にしない。`RelatedWorkCode` は検証環境のアフター管理リストにある「関連工事ID」列（文字列）の内部名であり、重複判定と工事関連の唯一のキーにする。`RelatedWork` / `RelatedWorkId` Lookup は要求しない。スキーマや権限の変更はこの手順の対象外。
- 07は契約の文字列IDと既存 Lookup の両方を比較する。既存の `Contracts` 内部列名が binding と異なる場合は、管理者が実行履歴の動的コンテンツ名を確認し、定義を修正するまで有効化しない。
- 07は既存の商談→工事フローを呼び出す前段であり、そのコア未配備・停止・失敗を回復しない。そこは既存の `opportunity_to_work_*` 手順で復旧する。
- 本番移送、実顧客データ、所有者/接続/権限の変更は別承認と別 runbook が必要である。

## 検証環境の適用前確認（2026-12-27）

この確認は `nojima-crm-sandbox` のリスト設定と Power Automate のフロー一覧を**読取専用**で確認した結果である。07/08 は未配備であり、既存の有効フロー（商談→工事、点検予定生成、成約時の顧客・契約日更新、引渡し時の完了日更新など）を変更してはならない。

`AfterService` の実リストには `アフターID`、`顧客ID(文字列)`、`物件ID(文字列)`、`関連工事ID`、顧客Lookup、物件Lookupがある。一方、binding が必須とする `CustomerCode`、`PropertyCode`、`RelatedWork`、`RelatedWorkCode` はこのリスト設定に存在しないため、08 の重複判定と作成ペイロードはそのままでは不成立である。

さらに、このリポジトリには Flow 定義 JSON はあるが、Power Platform CLI / Power Automate がインポート入力として要求する solution package (`.zip`) はない。次の二点を別承認のスキーマ・パッケージ作業で満たすまで、07/08のインポート、有効化、E2E用合成レコード作成を行わない。

1. 実リストの内部名を含む列スナップショットを再取得し、Flow 08 を現行スキーマへ明示的にマッピングするか、必要な列・一意性保証を検証環境へ追加する。
2. 接続参照と環境変数を明示したインポート可能な unmanaged solution `.zip` を作成し、管理者がまず Off でインポートできることを確認する。
