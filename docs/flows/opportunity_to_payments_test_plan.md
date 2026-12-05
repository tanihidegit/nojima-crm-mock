# 商談成約→Payments 自動作成フロー 検証/テスト仕様

仕様: [opportunity_to_payments_generation.md](opportunity_to_payments_generation.md)。テストデータは架空のみ。実行は検証用サイトのみ。
**前提**: `PaymentsCreationLock`/`PaymentsLockToken`、追加 ErrorCode、設定（固定 or `PaymentSplitConfig`）が配備済みであること（別 schema PR）。未配備の間は本計画は実行不可（設計レビュー用）。

## 前提データ
- 顧客 C1001（物件あり）。商談は新規作成。`EstimatedAmount` は円整数（例 30,000,000 / 10,000,001 / 0 / 空）。
- 各ケース前に Payments の件数、対象 `WorkCode` の行を記録。

## A. 正常系
| # | 操作 | 期待 |
|---|---|---|
| A1 | 新築工事・E=30,000,000 を Phase=`7.契約`/Outcome=`成約` に更新 | 遷移フロー完了後、Payments が**3件**: 契約金 3,000,000(+7日)、中間金 12,000,000(+60日)、最終金 15,000,000(+180日)。PaymentStatus=`請求前`、WorkId/WorkCode/CustomerId/CustomerCode が工事・商談と一致、同一 RunId(`OPP2PAY-…-T{n}`) |
| A2 | `WorkId` 設定前に Phase/Outcome を更新（OPP2PAY が先に起動） | 無言スキップ。`WorkId` 書き戻し後のトリガーで生成される（永久未生成にならない） |
| A3 | `WorkHistory.CompletedOn` ありの工事 | 最終金 DueDate=CompletedOn（中間金 DueDate より前なら中間金と同日に補正） |
| A4 | Phase のみ `7.契約`、Outcome=進行中 / 失注 / 契約解除 | 作成されない |
| A5 | PaymentId | `^PAY-[0-9]{4,}$`、一意、3行が連番 |

## B. 金額整合
| # | 操作 | 期待 |
|---|---|---|
| B1 | E=10,000,001（割り切れない） | 契約金=1,000,000、中間金=4,000,000、最終金=5,000,001。**Σ=E** |
| B2 | E=7（極小） | 契約金0円にならない仕様どおり停止、または各 Amount≥1 の検証で停止（`PAYMENTS_TOTAL_MISMATCH`/`AMOUNT`系）。0円行が作られない |
| B3 | E=29,999,999 | Σ=E、最終金が残額 |
| B4 | E に小数（例 1000.5） | 作成せず `PAYMENTS_AMOUNT_UNDEFINED`（NON_INTEGER）。丸め請求しない |
| B5 | 作成後再読取 | 件数=分割数、Σ Amount=EstimatedAmount |

## C. 分割比率（契約タイプ別）
| # | WorkCategory | 期待 |
|---|---|---|
| C1 | 新築工事 | 10/40/50（3件） |
| C2 | リフォーム工事(100万円以上) | 30/70（**2件**、中間金行なし）※PO承認済み比率に更新 |
| C3 | 増改築工事 / 大規模リノベーション | リフォームと同じ比率 |
| C4 | 小口工事(100万円未満) | 作成されない。`PAYMENTS_GENERATION_SKIP`（`OUT_OF_SCOPE_KOGUCHI`）を記録 |
| C5 | 設定の比率合計≠100%（設定リスト採用時） | 作成されず `PAYMENTS_CONFIG_INVALID` |
| C6 | 設定を実行後に変更 | 過去 RunId の Payments は再計算されない |

## D. 冪等性
| # | 操作 | 期待 |
|---|---|---|
| D1 | A1 の商談を再保存 / フロー再実行 | Payments 件数**不変**、`PAYMENTS_GENERATION_SKIP` |
| D2 | 手動救済起動を押す | 件数不変 |
| D3 | 契約金のみ1件存在（途中失敗を模擬） | 追加作成もスキップもせず `PAYMENTS_PARTIAL_EXISTS`、PO確認キューへ |
| D4 | 全行 `取消` の商談で自動トリガー | 再生成されない（`CANCELLED_EXISTS`）。手動起動でのみ再生成 |
| D5 | EstimatedAmount を成約後に変更して再保存 | 再計算されない |
| D6 | 契約金・最終金が取消以外で各1件まで（Payments 設計書 §3.3） | 重複なし |

## E. エラー
| # | 操作 | 期待 |
|---|---|---|
| E1 | E=0 / 空 / 負 | Payments 作成なし、`PAYMENTS_AMOUNT_UNDEFINED`、PO確認キュー、自ロック解放 |
| E2 | 工事の顧客≠商談の顧客 | 作成なし、`WORK_CUSTOMER_MISMATCH` |
| E3 | 2行目の Create で失敗を注入 | 1行目が `取消`＋`Memo=ROLLBACK:…`（削除されない）、`PAYMENTS_CREATE_FAILED`。再実行は `PAYMENTS_PARTIAL_EXISTS` で停止 |
| E4 | 作成後に件数/合計不一致を注入 | 同 RunId の行を取消、`PAYMENTS_TOTAL_MISMATCH` |
| E5 | ログ内容 | 氏名・連絡先・金額を含まない |

## F. ロック競合
| # | 操作 | 期待 |
|---|---|---|
| F1 | 工事作成（OPP2WORK）と Payments 作成（OPP2PAY）を同一商談で同時起動 | 最終的に**両方成功**: WorkHistory 1件、Payments 3件、いずれも重複なし。OPP2PAY が先に起動した場合は無言スキップ後に再トリガーで生成 |
| F2 | F1 で ETag 競合(412)が発生 | 412 を `LOCK_HELD`/`LOCK_FENCED` と誤判定せず再取得→バックオフ再試行（最大3回） |
| F3 | OPP2PAY を同一商談で2多重起動 | `PaymentsCreationLock` の ETag 条件付き更新で一方のみ成功、他方は `LOCK_HELD`。Payments 3件のみ |
| F4 | fencing: 保持者Aを L3 直後で停止→期限超過→Bが奪取（`PaymentsLockToken`+1）→B完了→A再開 | A は L4 で `LOCK_FENCED`、A の行は削除されず `取消`（`Memo=LOCK_FENCED`）。**B の行は取消されない**。有効 Payments は3件 |
| F5 | 期限切れ奪取で `PaymentsLockToken` を+1せず上書きしていないか（実装レビュー項目） | +1 必須 |
| F6 | `OPP2WORK` が `WorkCreationLock` 保持中に OPP2PAY が `PaymentsCreationLock` を取得 | 条件2により `WorkId` 設定前は取得せず無言スキップ。`WorkCreationLock`/`LockToken` は変化しない |
| F7 | OPP2PAY が `WorkCreationLock`/`LockToken`/`WorkId` を書いていないこと | 変更履歴で確認 |
| F8 | 遷移フローが `WRITEBACK_FAILED` | OPP2PAY は動かず、C4 復旧後の `WorkId` 設定で自動再開 |

## G. 順序（成約時イベント）
| # | 期待 |
|---|---|
| G1 | ActivityLogs/変更履歴の時系列が 設計書 §7.2 の 3→4→7 の順（WorkHistory 作成 < `WorkId` 書戻し < Payments 作成）。Payments が WorkHistory より先に存在しない |

## 実行方法
- 設計レビュー段階: 本表を Codex レビューの観点とする。
- 実装後: サンドボックスで全ケース実施。**実機ケース（F1〜F4,F8）は schema PR 適用後のみ**。オフライン単体（比率計算・丸め・設定検証）は `tools/` 配下の別PRで pytest を追加する（本PR範囲外）。
