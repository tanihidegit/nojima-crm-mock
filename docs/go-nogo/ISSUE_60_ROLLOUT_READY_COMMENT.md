# Issue #60 ロールアウト前日 最終まとめコメント案（手動貼り付け用）

> 以下を Issue #60 にコメントとして貼り付ける。AI は Issue へ投稿しない。
> 既存の [ISSUE_60_FINAL_COMMENT.md](ISSUE_60_FINAL_COMMENT.md)（11/27 判定時点）の続報。判定内容は変更しない。

---

## 11/30 ロールアウト前日（2026-11-29）最終まとめ

**状態**: CONDITIONAL-GO（変更なし）／ 基準 `origin/main` = `ccb49c3` ／ 前日 preflight: **PASS 8 / FAIL 0 / SKIP 0**（詳細 `docs/go-nogo/PREFLIGHT_1130_RESULT.md`）

### 1. 経緯
- 2026-11-27: GO/NO-GO 判定（`docs/go-nogo/FINAL_DECISION_1127.md`）。**CONDITIONAL-GO**（P5 許容・ActivityLogs 除外・E1/F は並行確認）
- 2026-11-28: 本 Issue に GO/NO-GO 判定の PO 記録。P5 は READ-ONLY 確認で 15 件すべて合成データと確認のうえ許容、QA F PASS、QA E1 は 12 月へ、ActivityLogs は 11/30 スコープ外（#158）。判定書 #159 マージ
- 2026-11-28〜29: docs・モックの追加（ホーム v3、ダッシュボード v2、通知設計、モバイル案、監視モック、QuickStart 等）。**11/27 以降のマージは 29 本**（gh 集計、#168 まで。すべて docs／モック／ローカルツール。HIGH 領域・実機適用なし）

### 2. 11/30 の体制と範囲
- 範囲: CustomersV1 / Properties / WorkHistory（合成データ 30 件・Lookup 確認済み）、顧客検索→カルテ→工事履歴の READ-ONLY、ボードビュー 2 本
- 利用者: 11/28 の PO 記録では**管理者（PO）1 名**。ただし ROLLOUT_CHECKLIST_1130 等の既存文書は「指名 3〜5 名」前提の表記のまま → 当日の実人数は PO が確認（下記 PO アクション 1）
- 手順の正本: `ROLLOUT_CHECKLIST_1130.md`・`DAY_OF_TIMELINE_1130.md`
- 連絡先: `EMERGENCY_CONTACTS_1130.md` は**書式のみ**。実値は PO 手元の別紙（Issue・リポジトリには書かない）

### 3. ロールバック手順（確認済みの範囲）
- 手順書: `docs/ops/ROLLBACK_PROCEDURE_1130.md`（発見 5 分→影響評価 15 分→実行 30 分→事後）、エスカレーションは `docs/ops/ESCALATION_MATRIX.md`
- 内容: 編集可能な利用者の権限を閲覧のみに戻し、11/29 凍結状態へ戻す。**権限変更・復元は PO の手動 UI と個別承認が前提**
- **未検証**: ごみ箱復元の実績、遮断・ロールバックの具体的な画面操作（手順書上「想定／要PO確認」）。ドリルは未実施

### 4. 既知の未解決と許容理由
| 項目 | 状態 | 許容理由／扱い |
|---|---|---|
| QA E1 閲覧者権限 | UNVERIFIED | 当面 PO 1 名のみの利用。**利用者を追加する前に必ず確認**（12 月） |
| P5 旧デモ +10 件 | 許容（PO 記録） | 全件合成データと 11/28 に確認。旧デモは READ-ONLY のまま |
| ActivityLogs・`SalesRecordedOn`／`RunId`・#101 の 9 列の実機適用 | 11/30 スコープ外 | #11 承認後 |
| live 系（V1〜V24・一意制約・権限・復元・監査ログ・schema_diff） | 限定利用後 | 未実施を PASS にしない |
| GitHub CI（offline-tests） | **課金／支出上限で未起動** | コードの失敗ではない。ローカルで preflight 8/8 PASS・テスト 32 件 PASS。解消は PO の課金設定 |
| #75（RunLock 空ロック） | PO 許容済み | フェイルクローズ、修正は 11/30 後 |
| 古い Draft PR（open 29 本） | 11/30 後に整理 | 棚卸しは `docs/pr_triage/` |

### 5. PO アクション（明日朝の最終確認）
1. **当日の利用者の確定**: 11/28 記録（PO 1 名）と文書の「3〜5 名」の差を解消し、人数・アカウントを確認。1 名超なら E1 を先に実施
2. **旧デモ・3 リストの READ-ONLY 確認**: 件数・最終更新日時が 11/29 の記録と一致（差は理由が説明できなければ開始しない）
3. **緊急連絡先の記入確認**: PO 手元の別紙に記入済みか（代理の有無を含む）
4. **preflight の再実行**: 朝に最新 main で `python tools/sanity/preflight_1130.py`。FAIL があれば開始しない
5. **開始／見送りの判断記録**: 08:00 の判断を本 Issue に記録（DAY_OF_TIMELINE §）。CI 課金は当日の阻害要因ではないが、解消の要否を PO が判断

### 変わらない安全境界
実顧客データ投入・権限変更・初回 live・外部公開・実機への列／リスト適用は、引き続き PO の個別承認が必要。本コメントはこれらを承認しない。
