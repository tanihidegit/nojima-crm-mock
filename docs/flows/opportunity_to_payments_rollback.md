# 商談成約→Payments 自動作成 ロールバック手順

仕様: [opportunity_to_payments_generation.md](opportunity_to_payments_generation.md)。**手順の設計のみ**（実行は PO 承認後、検証サイト→本番の順）。
原則: **Payments 行は物理削除しない**（Payments 設計書 §3.3-4・§4.1）。取り消しは `PaymentStatus=取消`＋`Memo` に理由。履歴を残す。

## 1. 対象の特定
1. 商談の `WorkId`（→ WorkHistory.WorkId 文字列）で `Payments.WorkCode eq '{WorkId}'` を検索。
2. `RunId` が `OPP2PAY-…` の行が**今回の誤生成の単位**。複数 RunId がある場合は RunId ごとに扱う（B が正、A が fenced の疑いなど）。
3. ActivityLogs の `[OPP2PAY] {OpportunityId} RunId=...` で時系列を確認。

## 2. 取消可否の判定（行ごと）
| 行の状態 | 扱い |
|---|---|
| `請求前`（ReceivedAmount 空/0） | **取消可** |
| `請求中`/`未入金`（入金0） | 取消可（請求書発行済みなら請求取消の連絡を営業/経理が確認してから） |
| `一部入金`／`入金済`（ReceivedAmount>0） | **本手順では取消さない**。返金フロー（別フロー・本書範囲外、Payments 設計書 §9-4 未決）へ引き継ぐ。該当RunIdの未入金行だけを取消すかはPO判断 |
| 既に `取消` | 何もしない |

入金済み行が混在する場合は**RunId 単位の一括取消を行わず**、行単位で判定する。

## 3. 取消手順（行単位、ETag 条件付き）
1. 対象行を再読取し、PaymentStatus と ReceivedAmount を再確認（古い一覧で操作しない）。
2. `If-Match`=行 ETag で `PaymentStatus=取消`、`Memo=ROLLBACK:{理由コード} {担当/日付}`（個人情報・金額を書かない）を更新。ReceivedAmount は変更しない。
3. 412 は再取得して手順1から。行が既に入金で更新されていれば §2 の入金行扱いへ。
4. ActivityLogs に取消件数のみ記録（金額・氏名なし）。

## 4. PaymentsLockToken / PaymentsCreationLock の扱い
- **`PaymentsLockToken` は巻き戻さない（減算・リセット禁止）**。fencing は単調増加が前提で、巻き戻すと旧保持者の書込が通るため。
- `PaymentsCreationLock` が残っている場合のみ、期限切れ（または保持プロセスの停止を確認）後に、`If-Match` 付き更新で**空にクリア**してよい。クリア時も `PaymentsLockToken` は触らない（次の取得で +1 される）。
- `WorkCreationLock`/`LockToken`/`WorkId` は**触らない**（工事側は遷移フローの [rollback](opportunity_to_work_rollback.md) の対象）。

## 5. 再生成が必要な場合
- 全行取消後は自動再生成されない（設計 §5-5）。原因（EstimatedAmount・契約タイプ・分割設定）を直し、**手動起動のみ**で再生成する。新しい RunId（`-T{n+1}`）になる。
- 部分生成（`PAYMENTS_PARTIAL_EXISTS`）: 既存行を §3 で取消 → 原因解消 → 手動再生成。

## 6. 工事が先にロールバックされる場合
遷移フロー rollback で WorkHistory が廃棄された場合、その `WorkCode` の Payments は孤児参照になる。先に本書 §2〜3 で Payments の取消を判断し、そのうえで工事側を処理する。順序: **Payments 取消判定 → 工事ロールバック**。

## 7. 範囲外
- 入金済み Payments の返金・過入金処理（別フロー）。
- 売上正本（旧 Lists＋Excel v2）の訂正。
- schema（列追加の取り下げ）。

## 8. 確認チェックリスト
- [ ] 対象 RunId の全行が `取消`（または入金行は返金フローへ引継ぎ済み）
- [ ] `PaymentsLockToken` が減っていない
- [ ] `PaymentsCreationLock` が空（または有効な保持者のみ）
- [ ] ActivityLogs に取消記録
- [ ] 取消行の Memo に個人情報・金額がない
