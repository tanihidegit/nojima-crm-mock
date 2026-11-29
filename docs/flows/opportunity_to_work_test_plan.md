# 商談→工事 遷移フロー 検証/テスト仕様

仕様: `docs/flows/opportunity_to_work_transition.md`。テストデータは架空データのみ。実行は検証用サイトのみ。

## 前提データ
- 顧客 C1001（物件 B0001 あり）/ C1002（物件 B0002 あり）/ 物件なしの顧客1件。商談は新規に作成する。
- 各ケース開始前に WorkHistory の件数と `OpportunityCode` 一覧を記録（比較用）。

## A. 単体（正常系）
| # | 操作 | 期待 |
|---|---|---|
| A1 | OPP(新築工事, C1001, Property=B0001) を Phase=`7.契約`, Outcome=`成約` に更新 | WorkHistory が**1件**増える。§4 の転記列が仕様どおり（Customer, Property, WorkType=`その他`, WorkClass=`通常`, Amount=EstimatedAmount, AssignedTo=SalesOwner, Source=`Opportunity転記`, WorkStatus=`図面確定`, ContractStatus=`本契約`, ContractSignedOn=今日, Opportunity/OpportunityCode=元商談, RunId 付与） |
| A2 | WorkCategory=`リフォーム工事(100万円以上)` | WorkType=`内装リフォーム` |
| A3 | WorkCategory=`増改築工事` / `大規模リノベーション` | WorkType=`増改築` |
| A4 | WorkCategory=`小口工事(100万円未満)` | **作成されない**（対象外）。ログも出ない |
| A5 | Phase のみ `6`→`7`（Outcome=進行中） | 作成されない |

## B. 書き戻し
| # | 操作 | 期待 |
|---|---|---|
| B1 | A1 の後、元商談を開く | WorkId = 新 WorkHistory（LookupId 一致）。WorkHistory.Opportunity と相互に辿れる |
| B2 | WorkHistory.OpportunityCode と Opportunities.OpportunityId | 一致（ミラー） |
| B3 | Customer/CustomerCode、Property/PropertyCode | それぞれ Lookup と Code が一致 |

## C. 冪等
| # | 操作 | 期待 |
|---|---|---|
| C1 | A1 の商談を再保存（別項目の編集）／フロー再実行 | WorkHistory 件数**不変**（WorkId 設定済みスキップ） |
| C2 | 系統1 実行後に系統2（手動ボタン）を押す | 件数不変 |
| C3 | 系統1 と系統2 をほぼ同時に起動 | 1件のみ作成（並列度1＋作成前検索） |
| C4 | WorkId をわざと空にして再実行（書き戻し失敗の模擬） | 既存 `OpportunityCode` を検出し**新規作成せず**書き戻しのみ |

## D. 失敗/欠損
| # | 状況 | 期待 |
|---|---|---|
| D1 | Property 未設定 | WorkHistory は Property 空で作成。ActivityLogs に `PROPERTY_EMPTY`（警告） |
| D2 | PropertyCode が Properties に存在しない | Property 空で作成、`PROPERTY_NOT_FOUND` を記録。PropertyCode は転記しない |
| D3 | 物件の顧客≠商談の顧客 | **作成されない**。`PROPERTY_CUSTOMER_MISMATCH` を ActivityLogs に記録、商談の WorkId は空のまま |
| D4 | WorkHistory 作成を失敗させる（権限剥奪等の模擬） | `CREATE_FAILED` を記録。商談は不変。復旧後に系統2で再実行し1件作成 |
| D5 | 書き戻し失敗 | WorkHistory は残る。`WRITEBACK_FAILED` を記録。C4 の手順で復旧 |

## E. Edge（作成しない）
| # | 状況 | 期待 |
|---|---|---|
| E1 | Phase=`7.契約`, Outcome=`失注` | 作成なし |
| E2 | Phase=`7.契約`, Outcome=`契約解除` | 作成なし（既存工事があっても自動変更しない） |
| E3 | `成約` → `契約解除` に変更 | 既存 WorkHistory は**そのまま**。ロールバック手順書で人が判断 |
| E4 | `成約` → `進行中` に戻して再度 `成約` | WorkId 設定済みなら作成なし |

## F. オフライン（CI で回るもの）
- `python -m pytest tools/schema_diff tools/loader tools/provision tools/seed tools/sanity tools/e2e tools/migration tools/dq`
- サンプルの相互整合: Opportunities.WorkId ↔ WorkHistory.Opportunity、Property ↔ PropertyCode、顧客一致（`tools/seed/test_seed.py` で検証）。

## 合格基準
A–E 全ケース合格、ActivityLogs に想定外の失敗行がないこと、WorkHistory の `Source='Opportunity転記'` 行がすべて OpportunityCode を持つこと。
