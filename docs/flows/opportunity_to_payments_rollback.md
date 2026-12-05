# 商談成約→Payments 予定行 自動作成 ロールバック手順

仕様: [opportunity_to_payments_generation.md](opportunity_to_payments_generation.md)。**手順の設計のみ**（実行は PO 承認後、検証サイト→本番の順）。
原則: **Payments 行は物理削除しない**（Payments 設計書 §3.3-4・§4.1）。取り消しは `PaymentStatus=取消`＋`Memo` に理由。

## 1. 対象の特定
1. 商談で `Payments.Opportunity`（Lookup）= 当該商談の行を検索（冪等キーと同じ）。`Source=Opportunity自動` かつ `RunId` が `OPP2PAY-…` の行が自動作成分。
2. 複数 RunId がある場合は RunId ごとに扱う（fenced 側の残骸の疑い）。
3. ActivityLogs の `[OPP2PAY] {OpportunityId} RunId=...` で時系列を確認。

## 2. 取消可否（行ごと。RunId 一括取消はしない）
| 行の状態 | 扱い |
|---|---|
| `請求前`（Amount 空/補完前、ReceivedAmount 空） | **取消可**（自動作成の予定行の通常ケース） |
| `請求前`/`請求中`/`未入金`（担当者が補完済み・入金0） | 取消可。請求書発行済みなら請求取消を営業/経理が確認してから |
| `一部入金`／`入金済`（ReceivedAmount>0） | **本手順では取消さない**。返金フロー（別フロー・範囲外）へ引継ぎ |
| 既に `取消` | 何もしない |

担当者が補完（Amount 入力・請求）した行は、自動作成分でも**人の入力を含む**ため、取消前に補完内容を担当者へ確認する。

## 3. 取消手順（行単位・ETag 条件付き）
1. 対象行を再読取し PaymentStatus と ReceivedAmount を再確認（古い一覧で操作しない）。
2. `If-Match`=行 ETag で `PaymentStatus=取消`、`Memo=ROLLBACK:{理由コード} {担当/日付}`。フローが取消す行は RunId 末尾に `-ABANDONED-{FENCED|FAILED|SWEEP}` も付与（担当者取消と区別する。マーク無しの取消は担当者取消として扱う）（個人情報・金額を書かない）。ReceivedAmount は変更しない。
3. 412 は再取得して手順1から。入金済みに変わっていれば §2 の入金行扱い。
4. ActivityLogs に取消件数のみ記録。

## 4. PaymentsLockToken / PaymentsCreationLock
- **`PaymentsLockToken` は巻き戻さない**（fencing は単調増加が前提）。
- `PaymentsCreationLock` が残る場合のみ、期限切れ（または保持プロセス停止を確認）後に `If-Match` 付きで空にクリア。`PaymentsLockToken` は触らない。
- `WorkCreationLock`/`LockToken`/`WorkId` は触らない（工事側は [遷移フロー rollback](opportunity_to_work_rollback.md)）。

## 5. 再作成
- 担当者が `取消` した商談は、自動では再作成されない（生成設計 §4.2 取消後ガード `CANCELLED_BY_OWNER`）。再作成は担当者の手動作成（生成設計 §4.2 の手順: `請求前`・Opportunity/WorkId 設定・Memo=`手動再作成・取消ID=…`・`PAYMENTS_MANUAL_RECREATE_AFTER_CANCEL` 記録）による。手動行が有効行として存在する間、自動フローは動かない。
- フロー自身の廃棄（`-ABANDONED-FENCED`/`-ABANDONED-FAILED`/`-ABANDONED-SWEEP`）だけが残る場合は、冪等判定から除外されるため自動リトライで再作成される（新 RunId `-T{n+1}`）。
- 部分作成（有効行が1〜2件）: 既存行を §3 で取消 → 原因解消 → 手動再作成。取消は担当者取消に該当するため自動再作成されない点に注意。

## 6. 工事が先にロールバックされる場合
遷移フロー rollback で WorkHistory が廃棄された場合、その `WorkCode` の Payments は孤児参照になる。順序: **Payments 取消判定 → 工事ロールバック**。廃棄済み工事を指す予定行は `PAYMENT_WORK_LINK_MISMATCH` の是正対象として §3 で取消す。

## 7. 範囲外
入金済み Payments の返金・過入金処理、売上正本の訂正、schema の取り下げ。

## 8. 確認チェックリスト
- [ ] 対象 RunId の全行が `取消`（または入金行は返金フローへ引継ぎ済み）
- [ ] 担当者補完済みの行は担当者に確認済み
- [ ] `PaymentsLockToken` が減っていない
- [ ] `PaymentsCreationLock` が空（または有効な保持者のみ）
- [ ] ActivityLogs に取消記録、Memo に個人情報・金額なし
