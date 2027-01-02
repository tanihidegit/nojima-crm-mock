# CRM 自動連携 Flow 07/08 E2E テストケース（実機適用前）

> v2候補の追加試験・実機ゲートは [運用候補runbook](crm_auto_linkage_operational_runbook.md) を正本とする。
> 下表の接頭辞ケースは `dataScope=synthetic` 時の期待値。
> オフライン試験は、Pythonの参照判定式ではなく、実際のJSON内WDLとアクショングラフを限定インタープリターで実行する。
> Power Automateサービス自身での検証や実機E2Eの代替ではない。

対象: `flow07_contract_to_opportunity_won.json` / `flow08_work_handover_to_afterservice.json`。
本書は **コード・ドキュメントのみ**。SharePoint 実環境の変更、フロー有効化は含まない（実機検証は
[`crm_auto_linkage_sandbox_runbook.md`](crm_auto_linkage_sandbox_runbook.md) の手順で別承認後に行う）。
オフライン回帰: `tools/powerapps/tests/test_auto_linkage_e2e_cases.py`（実JSONのゲート・検索・更新・作成順序を合成ストアで実行）。

## 前提: 商談→物件の紐づけ

Flow 07 は `Opportunities.PropertyCode` と契約の物件IDの一致を要求する。系統A（商談起点）の成約商談は
PropertyCode が空のため、事前に `tools/opportunity_import/build_opp_property_ledger.py` の台帳で紐づけが必要
（runbook「商談→物件紐づけ台帳」参照）。台帳未適用の商談は F07-05 のとおり変更されない（fail-closed）。

## Flow 07 ケース

| ID | 条件 | 期待 |
|---|---|---|
| F07-01 | 契約済・`[AUTO-LINK-TEST]`・顧客/商談/物件コード全一致・WorkId 空・進行中 | 商談が `7.契約 / 成約` になる |
| F07-02 | 契約状態が `起案中` / `取消` | トリガー不成立・変更なし |
| F07-03 | Title が `[AUTO-LINK-TEST]` で始まらない | トリガー不成立（実データ保護） |
| F07-04 | 契約の顧客ID/商談ID/物件IDのいずれかが空 | 変更なし |
| F07-05 | 商談の PropertyCode が契約の物件IDと不一致（空を含む） | 変更なし |
| F07-06 | 商談の CustomerCode が契約の顧客IDと不一致 | 変更なし |
| F07-07 | 物件の CustomerCode が契約の顧客IDと不一致 | 変更なし |
| F07-08 | 商談が 0 件／2 件以上ヒット、または物件が 0 件／2 件以上 | 変更なし |
| F07-09 | 商談 Outcome が `失注` / `契約解除` | 変更なし |
| F07-10 | 商談の WorkId が設定済み | 変更なし |
| F07-11 | 既に `7.契約` かつ `成約`（再保存） | 再更新しない（冪等） |

## Flow 08 ケース

| ID | 条件 | 期待 |
|---|---|---|
| F08-01 | 引き渡し・CompletedOn あり・`[AUTO-LINK-TEST]`・RelatedWorkCode 該当なし・Customer/PropertyCode あり | AfterService を 1 件起票（RelatedWorkCode=WorkId） |
| F08-02 | 工事状態が `引き渡し` 以外 | トリガー不成立 |
| F08-03 | CompletedOn が空 | トリガー不成立 |
| F08-04 | Title が `[AUTO-LINK-TEST]` で始まらない | トリガー不成立 |
| F08-05 | 同一 WorkId の AfterService が既存（再保存） | スキップ・件数不変 |
| F08-06 | 工事の CustomerCode または PropertyCode が空 | 起票しない |

## 実機検証での受入（別承認後）

runbook「最小の管理者操作」4・6 を各ケース ID に対応づけて実施し、実行履歴・ID・件数を証跡保存する。
F07-01〜11 / F08-01〜06 すべて期待どおりでなければ有効化しない。
