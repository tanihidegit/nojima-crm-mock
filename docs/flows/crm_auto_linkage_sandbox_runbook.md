# CRM 自動連携 — 検証環境適用手順

> **2027-01-02: 以下は v1 合成データ限定定義の履歴です。現行 v2 の適用・検証手順は
> [運用候補のrunbook](crm_auto_linkage_operational_runbook.md) を参照してください。**
> v2 は初期 `Stopped` / `dryRun=true` / `dataScope=synthetic`。実機は未更新です。
> 本書の過去の「未配備」や一意列の記載を、現在の状態や本番承認として利用しないでください。

対象は `nojima-crm-sandbox` の合成データだけです。本手順は本番、実顧客データ、既存レコードの一括更新、権限変更、フローの自動有効化を許可しません。

## 構成

`docs/notifications/flows/crm_auto_linkage_sandbox.binding.json` を適用台帳とし、全フローを **Off のまま** インポートする。

1. `CRM自動連携_07_契約済みを成約へ同期` は `契約済`（`OData__x5951__x7d04__x72b6__x614b_/Value`）かつ `[AUTO-LINK-TEST]` の契約を検証し、`Contracts` の文字列コード列（`OData__x9867__x5ba2_ID`・`OData__x5546__x8ac7_ID`・`OData__x7269__x4ef6_ID`）と商談・物件のコード列（`CustomerCode`・`PropertyCode`）が全一致し、商談の `WorkId`（Lookup）が未設定のときだけ商談を `7.契約 / 成約` にする。`Contracts` の Lookup 列（`_x9867__x5ba2__x53c2__x7167_` 等）および実在しない `Opportunities.CustomerId` は参照しない。工事の作成は既存の商談→工事フローだけが担当する。
2. 既存の商談→工事フローは、`Opportunities.WorkId` が空で、検証済み物件がある場合だけ `WorkHistory` を作る。作成後は商談と工事の双方の Lookup/Code を確認する。
3. `CRM自動連携_08_引渡工事からアフターを起票` は `[AUTO-LINK-TEST]` の引渡済み工事を一度だけ `AfterService` へつなぐ。`RelatedWorkCode` が既にある工事は必ずスキップする。
4. 既存の `CRM - 点検予定自動生成` は物件竣工日の定期点検を作る。08 の初回アフターとは `RelatedWorkCode` の有無で役割を分け、同一受付を二重作成しない。

## 最小の管理者操作

管理者は次だけを実施する。接続作成者・所有者・サイト権限を変更しない。

1. 読取専用で binding のサイト URL、6 List GUID、必須列、`WorkHistory.WorkId` / `AfterService.AfterServiceId` の一意制約を確認する。不一致、未適用列、または実データが見つかった場合は停止する。
2. Power Automate で同一の埋込み SharePoint 接続を使い、07・08・既存06を **Off** でインポートする。接続の再認証は既存接続の所有者だけが行い、新規共有・権限付与はしない。
3. `AUTO-LINK-TEST` 接頭辞の顧客、物件、商談、契約を各1件だけ用意する。契約行は必須列 `ContractId`（一意）・`ClientRequestId`（一意）・`_x5951__x7d04__x72b6__x614b_`（契約状態、初期値 `起案中`）・`_x7a0e__x8fbc__x91d1__x984d_`（税込金額）と、文字列コード列 `_x9867__x5ba2_ID`・`_x5546__x8ac7_ID`・`_x7269__x4ef6_ID` を設定する。既存行を流用、更新、削除しない。
4. 07を有効にし、契約の契約状態（SharePoint 内部名 `_x5951__x7d04__x72b6__x614b_`、コネクタ出力キー `OData__x5951__x7d04__x72b6__x614b_/Value`）を `契約済`（選択肢: `起案中` / `契約済` / `取消`）に更新する。`Contracts` の文字列コード列（`OData__x9867__x5ba2_ID`・`OData__x5546__x8ac7_ID`・`OData__x7269__x4ef6_ID`）と商談の `CustomerCode`・`PropertyCode` および物件の `CustomerCode` が全一致し、商談の `WorkId`（Lookup）が空のときだけ商談が `7.契約 / 成約` に更新されることを確認する。`Contracts` の Lookup 列（`_x9867__x5ba2__x53c2__x7167_`・`_x5546__x8ac7__x53c2__x7167_`・`_x7269__x4ef6__x53c2__x7167_`）や実在しない `Opportunities.CustomerId` は照合・受入条件に含めない。失注・契約解除の商談、`WorkId` 設定済み商談、コード不一致、物件なしでは変更がないこと、および同一契約の再保存で不要な再更新が発生しないことも確認する。
5. 既存の商談→工事フローが工事を1件だけ作ること、`WorkHistory.OpportunityCode` と `Opportunities.WorkId` が相互に一致すること、`ContractCode` が運用上必要なら既存コア側で記録されることを確認する。競合または書戻し失敗時は新しい工事を手で作らず停止する。
6. 工事を引渡しにして `CompletedOn` を入力してから08を有効にする。`AfterService` が1件だけ生成され、出力された `CustomerCode`・`PropertyCode`・`RelatedWorkCode` が元の工事の `CustomerCode`・`PropertyCode`・`WorkId` とそれぞれ一致することを確認する。Lookup、ID、または `RelatedWork` 列の値は受入条件に含めない。同じ工事を再保存して件数が増えないことを確認する。
7. 検証後は 06/07/08 をOffに戻し、今回作成した `[AUTO-LINK-TEST]` 行だけを管理者が手動で削除する。削除前にID、件数、実行履歴を証跡として保存する。

## 停止条件と未解決事項

- `RelatedWorkCode`、商談の `Property` / `PropertyCode`、または一意制約が未適用なら08を有効にしない。`RelatedWorkCode` は検証環境のアフター管理リストにある「関連工事ID」列（文字列）の内部名であり、重複判定と工事関連の唯一のキーにする。`RelatedWork` / `RelatedWorkId` Lookup は要求しない。スキーマや権限の変更はこの手順の対象外。
- 07は `Contracts` の文字列コード列（顧客ID・商談ID・物件ID）と商談・物件のコード列（`CustomerCode`・`PropertyCode`）のみで照合し、`Contracts` の Lookup 列（`_x9867__x5ba2__x53c2__x7167_`・`_x5546__x8ac7__x53c2__x7167_`・`_x7269__x4ef6__x53c2__x7167_`、いずれも任意）や実在しない `Opportunities.CustomerId` は参照しない。SharePoint の日本語エンコード内部名は先頭がアンダースコア（`_x...`）のため、Power Automate の `shared_sharepointonline` コネクタ出力では先頭に `OData_` 接頭辞が付与される（`_x5951__x7d04__x72b6__x614b_` → `OData__x5951__x7d04__x72b6__x614b_/Value`、`_x9867__x5ba2_ID` → `OData__x9867__x5ba2_ID`、`_x5546__x8ac7_ID` → `OData__x5546__x8ac7_ID`、`_x7269__x4ef6_ID` → `OData__x7269__x4ef6_ID`）。管理者が実行履歴のトリガー生 JSON キーと binding の `contractsConnectorKeyMap` に差異を確認した場合は、定義を修正するまで有効化しない。
- 07は既存の商談→工事フローを呼び出す前段であり、そのコア未配備・停止・失敗を回復しない。そこは既存の `opportunity_to_work_*` 手順で復旧する。
- 本番移送、実顧客データ、所有者/接続/権限の変更は別承認と別 runbook が必要である。

## 検証環境の適用前確認（2026-12-27）

この確認は `nojima-crm-sandbox` のリスト設定と Power Automate のフロー一覧を**読取専用**で確認した結果である。07/08 は未配備であり、既存の有効フロー（商談→工事、点検予定生成、成約時の顧客・契約日更新、引渡し時の完了日更新など）を変更してはならない。

`AfterService` の実リストには `アフターID`、`顧客ID(文字列)`、`物件ID(文字列)`、`関連工事ID`、顧客Lookup、物件Lookupがある。一方、binding が必須とする `CustomerCode`、`PropertyCode`、`RelatedWork`、`RelatedWorkCode` はこのリスト設定に存在しないため、08 の重複判定と作成ペイロードはそのままでは不成立である。

さらに、このリポジトリには Flow 定義 JSON はあるが、Power Platform CLI / Power Automate がインポート入力として要求する solution package (`.zip`) はない。次の二点を別承認のスキーマ・パッケージ作業で満たすまで、07/08のインポート、有効化、E2E用合成レコード作成を行わない。

1. 実リストの内部名を含む列スナップショットを再取得し、Flow 08 を現行スキーマへ明示的にマッピングするか、必要な列・一意性保証を検証環境へ追加する。
2. 接続参照と環境変数を明示したインポート可能な unmanaged solution `.zip` を作成し、管理者がまず Off でインポートできることを確認する。

### 追補: Flow 07 実内部列名プリフライト結果（2026-12-27 13:31）

`nojima-crm-sandbox` の実リスト `Contracts`（GUID: `a2e71d8b-d8dc-405b-ab80-763a36dc44f2`）および `Opportunities`（GUID: `a4717e2c-6ae4-4927-abcb-416e927bc396`）を SharePoint REST API で読取確認した結果は次のとおりである。

- **`Contracts` の実内部列名と `shared_sharepointonline` コネクタ出力キーの対応**（先頭 `_` に `OData_` 接頭辞が付与される）:
  - 契約状態（Choice、必須、選択肢 `起案中` / `契約済` / `取消`）: 内部名 `_x5951__x7d04__x72b6__x614b_` → コネクタ出力 `OData__x5951__x7d04__x72b6__x614b_/Value`
  - 顧客ID（Text、任意）: 内部名 `_x9867__x5ba2_ID` → コネクタ出力 `OData__x9867__x5ba2_ID`
  - 商談ID（Text、任意）: 内部名 `_x5546__x8ac7_ID` → コネクタ出力 `OData__x5546__x8ac7_ID`
  - 物件ID（Text、任意）: 内部名 `_x7269__x4ef6_ID` → コネクタ出力 `OData__x7269__x4ef6_ID`
  - 税込金額（Currency、必須）: 内部名 `_x7a0e__x8fbc__x91d1__x984d_` → コネクタ出力 `OData__x7a0e__x8fbc__x91d1__x984d_`
  - 参考（Flow 07 では参照しない任意 Lookup 列）: 顧客参照 `_x9867__x5ba2__x53c2__x7167_`、商談参照 `_x5546__x8ac7__x53c2__x7167_`、物件参照 `_x7269__x4ef6__x53c2__x7167_`
- **`Opportunities` の実内部列名**:
  - 顧客参照は `CustomerLookup`（Lookup）＋ `CustomerCode`（Text）であり、`CustomerId` は存在しない。
  - `Property`（Lookup）、`PropertyCode`（Text）、`WorkId`（Lookup）はすべて実在を確認済み。`WorkId` は Lookup 型のため、Flow 07 では `WorkId/Id`・`WorkId#Id`・`WorkId/Value` を `string(coalesce(..., ''))` で文字列化して空判定を行う。
  - `Phase` 選択肢は `1.資料請求/問い合わせ` 〜 `7.契約`、`Outcome` 選択肢は `進行中` / `成約` / `失注` / `契約解除` であることを確認済み。

## Flow 07/08 有効化手順（事前台帳・E2E ケース対応）

本節はコード・手順の定義のみ。実機での有効化は別承認（および上記「適用前確認」の 2 条件充足）後に管理者が行う。リポジトリ作業者は SharePoint のデータ変更・フロー有効化をしない。

### 0. 商談→物件紐づけ台帳（Flow 07 の前提）

Flow 07 は `Opportunities.PropertyCode` と契約の物件IDの一致を要求する。系統A（商談起点）の成約商談は PropertyCode が空のため、有効化前に台帳を作る（読取のみ・オフライン）。

1. 管理者が `Opportunities`（OpportunityId, CustomerCode, Outcome, PropertyCode）、`Properties`（PropertyId, CustomerCode）、`WorkHistory`（WorkId, CustomerCode, PropertyCode, OpportunityCode）を CSV export する。
2. `python -I tools/opportunity_import/build_opp_property_ledger.py --opportunities o.csv --properties p.csv --works w.csv --out-dir <リポジトリ外>` を実行する（リポジトリ内の出力先は拒否される）。
3. `opp_property_ledger.csv`（確定のみ。根拠 `basis` 付き）と `unmatched.csv`（保留・理由付き）、`summary.json` を人が確認する。保留分は自動推測せず手動で解決する。
4. 台帳の `property_code` を `Opportunities.PropertyCode`／`Property` に反映する作業は、別承認の移行手順（更新前バックアップ・件数照合つき）で行う。本ヘルパーは更新しない。

### 1. 有効化の順序と合格条件

1. 前提確認: 06/07/08 が Off でインポート済み、`RelatedWorkCode`・商談の `Property`/`PropertyCode`・一意制約が適用済みであること。未充足なら停止。
2. 台帳（節 0）が反映済みの成約商談だけを対象にする。
3. 07 を有効化し、`docs/flows/crm_auto_linkage_e2e_test_plan.md` の F07-01〜F07-11 を `[AUTO-LINK-TEST]` 合成データで実施する。全件が期待どおりでなければ 07 を Off に戻す。
4. 08 を有効化し、F08-01〜F08-06 を同様に実施する。重複起票（F08-05）が 1 件でも出たら直ちに Off に戻す。
5. 検証後は 06/07/08 を Off に戻し、合成行のみ削除する（上記「最小の管理者操作」7）。本番移送・実顧客データへの適用は別承認・別 runbook。

### 2. 変更区分

本整備は `tools/opportunity_import/`・`tools/powerapps/tests/`・`docs/` のみを追加し、HIGH 領域（`tools/provision`・loader・sandbox_client・`allowed_sites.txt`・`schema/lists.json`）は変更しない。これらを変更する場合は独立レビューが必須。
