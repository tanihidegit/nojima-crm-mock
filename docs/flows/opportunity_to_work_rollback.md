# 商談→工事 遷移フロー ロールバック手順

誤って作成された WorkHistory の取消と、Opportunities.WorkId の巻き戻し。**削除は人が確認して行う**（フローは削除しない）。
実施前に対象を一覧化し、PO/担当者が了承した行だけ処理する。

## 0. 影響範囲の特定
- WorkHistory: `Source = 'Opportunity転記'` かつ `RunId` が `OPP2WORK-…`（バッチ単位）、または `OpportunityCode = {OPP-xxxx}`（個別）。
- 対象の WorkHistory が**後続作業済み**（WorkStatus が `デザイナー打合せ開始` 以外、ActivityLogs が紐づく、Amount/日付を人が編集済み）なら**削除せず**手順4へ。

## 1. WorkHistory の削除（作成直後の誤作成のみ）
1. 対象行の `WorkId`・`OpportunityCode` を控える（変更前の記録をチケットへ）。
2. 先に **商談側の WorkId をクリア**（手順2）。参照が残るまま削除しない。
3. WorkHistory の該当行を削除（SharePoint のごみ箱へ入る。復元可能期間内は元に戻せる）。完全削除はしない。
4. 関連する ActivityLogs（WorkId が当該行）があれば、工事との紐づけだけを外すか、PO判断で保持。

## 2. WorkId 書き戻しの巻き戻し
- Opportunities の該当行 `WorkId` を空にする（バージョン履歴で旧値＝空を確認）。
- 空にすると、Phase=`7.契約`・Outcome=`成約` のままでは**再び遷移トリガーの対象**になる。誤作成の原因が「成約の誤入力」なら、**先に Outcome/Phase を正しい値へ戻す**（`進行中` または `失注`）。
- 一括時は `RunId` 単位で WorkHistory を抽出し、対応する商談を `OpportunityCode` で引き当てる。書き込みは1件ずつ確認しながら行う。

## 3. 誤削除の復元
- SharePoint のごみ箱から WorkHistory を復元する。復元後に商談 WorkId を再設定（LookupId が変わり得るため、系統2で冪等再実行、または手動で選び直す）。

## 4. 作成済みを保持して整える場合
- 工事を残し、商談を `成約` のまま WorkId を正しい行へ付け替える。誤複製の WorkHistory だけを手順1で削除。
- `契約解除` に変更された場合: 工事は自動で消さない。WorkStatus・ContractStatus（`解約`）を人が更新し、アフター/請求の扱いを決める。

## 5. 確認チェックリスト
- [ ] WorkHistory の `Source='Opportunity転記'` 行数と、商談の `WorkId` 設定済み（成約）行数が一致
- [ ] 取り消した商談の WorkId が空で、再トリガーされる状態（Phase/Outcome）でないこと
- [ ] ActivityLogs に取消の記録（`[OPP2WORK] ROLLBACK {OPP-xxxx}`、ID のみ）
- [ ] 売上ダッシュボード/KPI の集計が想定どおりに戻った

## 6. 全体ロールバック（フロー自体の停止）
- Power Automate フロー（系統1）を**オフ**にする。スキーマ列（Opportunity/Property 等）は任意列のため残して問題なし（削除しない）。
