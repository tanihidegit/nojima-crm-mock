# 商談成約→Payments 予定行 自動作成フロー 検証/テスト仕様

仕様: [opportunity_to_payments_generation.md](opportunity_to_payments_generation.md)（PO決定: 予定行3件を自動作成、金額・期日は担当者が補完）。テストデータは架空のみ。実行は検証用サイトのみ。
**前提**: 別 schema PR で `Payments.Opportunity/OpportunityCode/Source`、`Amount` 任意化、`PaymentsCreationLock/PaymentsLockToken`、追加 ErrorCode、ビュー `要補完Payments` が配備済みであること。未配備の間は設計レビュー専用。

## 前提データ
- 顧客 C1001（物件あり）。商談は新規作成。`EstimatedAmount` は 30,000,000 / 0 / 空 / 1000.5 を用意。
- 各ケース前に Payments 件数と、対象 `WorkCode` の行を記録。

## A. 正常系（予定行3件）
| # | 操作 | 期待 |
|---|---|---|
| A1 | 新築工事・E=30,000,000 を Phase=`7.契約`/Outcome=`成約` に更新 | OPP2WORK 完了後、Payments が**3件**（契約金/中間金/最終金）。WorkId/WorkCode は工事、CustomerId/CustomerCode は商談、Opportunity/OpportunityCode は元商談と一致。PaymentStatus=`請求前`、Source=`Opportunity自動`、同一 RunId |
| A2 | A1 の各行の補完項目 | **Amount・DueDate・InvoiceDate・ReceivedDate・ReceivedAmount・PaymentMethod・BankAccount がすべて空** |
| A3 | A1 の Memo | `EstimatedAmount from Opportunity: ¥30,000,000`（3行同一）。Amount には転記されない |
| A4 | Outcome が 進行中/失注/契約解除 | 作成されない |
| A5 | PaymentId | `^PAY-[0-9]{4,}$`、一意、3行が連番 |
| A6 | 3行の PaymentType | 各1件ずつ（重複・欠落なし） |

## B. 要補完の管理
| # | 操作 | 期待 |
|---|---|---|
| B1 | A1 直後にビュー `要補完Payments` | 3行が表示（Amount IS NULL）。取消行は出ない |
| B2 | 担当者が Amount と DueDate を入力 | その行はビューから消える（両方入力済み）。Amount のみ/DueDate のみでは残る |
| B3 | Amount 空のまま `請求中` へ更新 | 作成時チェック（Payments 設計書 P5）で差戻し。フローは自動補完しない |
| B4 | 自動作成フローによる同額同日の重複警告 | **出さない**（金額空で比較不要） |
| B5 | 担当者通知 | 本PR範囲外（実行しない） |

## C. 原金額未確定（エラーにしない）
| # | 操作 | 期待 |
|---|---|---|
| C1 | E=0 | **作成続行**: 予定行3件、Amount 空、Memo=`原金額未確定` |
| C2 | E=空（null） | 同上 |
| C3 | E=1000.5（小数）/ 負 | 同上（参考金額は Memo に書かない） |
| C4 | C1〜C3 で ActivityLogs | エラー記録は出ない（成功記録のみ、金額なし） |

## D. 冪等性（Opportunity Lookup が冪等キー）
| # | 操作 | 期待 |
|---|---|---|
| D1 | A1 の商談を再保存/フロー再実行 | Payments 件数**不変**、`PAYMENTS_GENERATION_SKIP`（EXISTS） |
| D2 | 手動救済起動 | 件数不変 |
| D3 | 有効行が1〜2件のみ存在（途中失敗・手動作成の模擬） | 追加作成もしない。`PAYMENTS_GENERATION_SKIP`（PARTIAL）＋PO確認キュー |
| D4 | 担当者が全行を `取消`（廃棄マーク無し）した商談で自動トリガー/日次救済 | 再作成されない（`PAYMENTS_GENERATION_SKIP`、`CANCELLED_BY_OWNER`）。再作成は §S-CR のみ |
| D5 | **PaymentId 衝突なしの再試行**: 同一商談で OPP2PAY を再試行（PaymentId 採番は別値になる） | `PaymentId` 一意だけでは重複を防げないが、Opportunity Lookup 判定で**増えない** |
| D6 | 補完（Amount 入力）後に再実行 | 件数・値とも変化なし（上書きしない） |
| D7 | EstimatedAmount を成約後に変更 | 予定行の Memo/Amount は更新されない |

## E. 工事リンク（OPP2WORK 直列・PAYMENT_WORK_LINK_MISMATCH）
| # | 操作 | 期待 |
|---|---|---|
| E1 | `WorkId` 未設定の間に OPP2PAY が起動 | 無言スキップ（ログなし）。`WorkId` 書き戻し後の再トリガーで作成 |
| E2 | `WorkId` あり・参照先 WorkHistory が廃棄マーク/不存在 | 作成なし、`PAYMENT_WORK_LINK_MISMATCH`、自動リトライなし。是正後の再トリガーで作成 |
| E3 | `WorkHistory.OpportunityCode` ≠ 商談の OpportunityId | 同上 |
| E4 | 工事の顧客 ≠ 商談の顧客 | 同上 |
| E5 | WorkId Lookup と WorkCode が不一致 | 同上 |
| E6 | OPP2WORK が `WRITEBACK_FAILED` | OPP2PAY は動かず、復旧後の `WorkId` 設定で再開 |
| E7 | 作成された全3行の WorkId/WorkCode | 空でない（必須）。工事に紐づかない Payments が作られない |

## F. ロック競合
| # | 操作 | 期待 |
|---|---|---|
| F1 | OPP2WORK と OPP2PAY を同一商談で同時起動 | 最終的に WorkHistory 1件・Payments 3件。OPP2PAY が先なら無言スキップ後に再トリガー |
| F2 | 412 発生 | `LOCK_HELD`/`LOCK_FENCED` と誤判定せず再取得→バックオフ再試行（最大3回） |
| F3 | OPP2PAY 2多重起動 | `PaymentsCreationLock` ETag で一方のみ成功、他方 `LOCK_HELD`。Payments 3件のみ |
| F4 | fencing: 保持者A停止→期限超過→B奪取（`PaymentsLockToken`+1）→B完了→A再開 | A は L3 の冪等再判定または L4 で停止。A が作った行（RunId 一致のみ）は取消、**B の行は取消されない**。有効行は3件 |
| F5 | 期限切れ奪取で `PaymentsLockToken` を+1せず上書きしていないか | +1 必須（実装レビュー項目） |
| F6 | OPP2PAY が `WorkCreationLock`/`LockToken`/`WorkId` を書かない | 変更履歴で確認 |

## G. 失敗時
| # | 操作 | 期待 |
|---|---|---|
| G1 | 2行目の Create で失敗を注入 | 1行目は `取消`＋`Memo=ROLLBACK:…`（削除されない）、`PAYMENTS_CREATE_FAILED`。再実行は §4.1-2 で停止。1行目は RunId 末尾 `-ABANDONED-FAILED` で冪等判定から除外される |
| G2 | L4 で3行未満を注入 | 同 RunId の行を取消 |
| G3 | ログ | 氏名・連絡先・金額を含まない |

## H. 順序
| # | 期待 |
|---|---|
| H1 | 時系列が WorkHistory 作成 < `WorkId` 書戻し < Payments 作成。Payments が WorkHistory より先に存在しない |

## S-CR. 取消後の手動再作成（取消ガードと冪等ガード）
| # | 操作 | 期待 |
|---|---|---|
| S-CR1 | A1 の3行を担当者が `取消` → 担当者が予定行を手動作成（`PaymentStatus=請求前`、Opportunity/WorkId/WorkCode/CustomerId 設定、Memo=`手動再作成・取消ID=PAY-xxxx`） | 取消済み3行は冪等判定から除外。手動行は有効行として数えられる。P5 が `PAYMENTS_MANUAL_RECREATE_AFTER_CANCEL` を記録。**自動フローは再トリガーせず**（手動行の存在＝冪等スキップ。作成件数が3未満でも追加作成しない） |
| S-CR2 | S-CR1 の前（手動行作成前）に自動トリガー/日次救済 | 取消後ガードで作らない（`CANCELLED_BY_OWNER`） |
| S-CR3 | 手動行を `Opportunity` Lookup 無し（WorkCode のみ）で作成 | `WorkCode` 補助判定で有効行として検知（`EXISTS_BY_WORKCODE`）。二重作成されない。P5 が Opportunity Lookup 設定を差戻す |
| S-CR4 | Memo の取消ID が存在しない PaymentId | P5 が差戻し（自動補完しない） |
| S-CR5 | 手動再作成の行を別の担当者が取消して再度手動作成 | 同様に冪等スキップ、記録が追加される |
| S-CR6 | 3行すべてが `-ABANDONED-FENCED`/`-ABANDONED-FAILED`（フロー廃棄）の商談で自動トリガー | 担当者取消ガードの対象外。再作成される（新 RunId `-T{n+1}`） |
| S-CR7 | 取消済み行と廃棄行の混在 | 担当者取消があるため `CANCELLED_BY_OWNER` で作らない |

## S-FC. fencing（期限切れ奪取後の旧保持者）
| # | 操作 | 期待 |
|---|---|---|
| S-FC1 | 保持者Aを L3（2行目作成後）で停止 → 期限（10分）超過 → Bが奪取（`PaymentsLockToken`+1、ETag 条件付き）→ Bが3行を作成して L5 完了 → Aを再開 | A は次の Create 直前の token 確認、または L4 で `LOCK_FENCED` を検知し作成中止。A が作成済みの行（A の RunId のみ）は削除されず、RunId 末尾 `-ABANDONED-FENCED`＋`取消`＋`Memo=ROLLBACK:LOCK_FENCED`。ActivityLogs に `LOCK_FENCED`。**最終的に有効な Payments は B の1セット（3行）**。B の行は取消されない |
| S-FC2 | A が L3 の冪等判定を通過した後に B が奪取・完了し、A が再開して Create を試みる | A は Create 直前の token 再確認で fenced。B の行と合わせて有効行が3件を超えない |
| S-FC3 | A の廃棄更新が 412（行 ETag 不一致） | 行を再読取し、既に取消/B の行なら何もしない。B の行は取消さない |
| S-FC4 | 412（通常の商談編集による競合）で `LOCK_FENCED` を誤判定しない | 再取得して token==T かつ保持者が自分ならバックオフ再試行（最大3回）。廃棄しない |
| S-FC5 | 期限切れ奪取で `PaymentsLockToken` を+1せず上書きしていないか（実装レビュー項目） | +1 必須 |
| S-FC6 | 2段階後片付け: 孤児行（`-ABANDONED` 無し・有効セットに入らない）を日次バッチが `-ABANDONED-SWEEP` | 行 ETag 条件付き。24時間以上後のバッチで B の有効セット存在・廃棄行に入金/補完なしを確認。**既定は削除せず `取消` 保持**。補完済み行は削除対象外 |
| S-FC7 | `LOCK_FENCED` の ErrorCode | 別 schema PR で choices 追加済みであること（`LOOKUP_CODE_MISMATCH`/`BILLABLE_MISSING_RELATED_WORK` と同じ枠） |

## 実行方法
- 設計レビュー段階: 本表を Codex レビューの観点とする。実機ケース（E・F）は別 schema PR 適用後のみ。
- 旧案の金額分割・丸め・比率別・金額整合テストは**削除**（自動分割をしないため）。
