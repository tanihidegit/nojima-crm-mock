# 野島建設CRM サンドボックス QuickStart（2026-11-30）

**対象**: 管理者（PO）限定利用
**サイト**: https://nojimak.sharepoint.com/sites/nojima-crm-sandbox
**データ**: 合成データ（架空）30件 ※実顧客データはまだ入力しない

> 本書は 2026-11-28 CONDITIONAL-GO 確定・サンドボックス動作確認済みを前提とした最短手順。詳細は [ROLE_USAGE_GUIDE.md](ROLE_USAGE_GUIDE.md)、日次の流れは [DAILY_ROUTINE.md](DAILY_ROUTINE.md)、困ったときは [SUPPORT_RUNBOOK_1130.md](SUPPORT_RUNBOOK_1130.md) を参照。旧デモ（`nojima-crm-mock`）は開かない。

---

## 1. アクセス方法

ホームページは現在下書き状態（未公開）のため、以下のURLから直接アクセスする:

| 画面 | URL |
|---|---|
| 顧客一覧（CustomersV1） | https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/Lists/CustomersV1 |
| 物件一覧（Properties） | https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/Lists/Properties |
| 工事履歴（WorkHistory） | https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/Lists/WorkHistory |

## 2. 顧客カルテの見方

顧客カルテへの直接リンクはない。ボードまたは一覧から顧客を開いて遷移する。

1. CustomersV1リストを開く
2. 顧客名をクリック → 詳細画面が顧客カルテ
3. 関連物件・工事履歴はLookup列から確認
4. ボードビューに切り替えると、ステータス別のカンバン表示になる

注記:
- 顧客を選んでも物件・工事が連動して絞り込まれることはない（既知の制限）。物件・工事は各リストで同じC番号を検索して確認する。詳細は ROLE_USAGE_GUIDE §1.1・§5 を参照。
- 公開済みページ「顧客カルテ（検証用）.aspx」の扱いは ROLE_USAGE_GUIDE §5 を参照。
- 建物種別が空の合成データが2件ある（無視してよい）。

## 3. ボードビューの使い方

- CustomersV1リストのビュー切替 →「顧客ステータス別ボード」を選択（工事履歴は「工事状況別ボード」）
- カードをクリックして詳細確認（**ドラッグはしない**。ドラッグはステータスを書き換える編集操作になる）
- ボード上の「商談中」は顧客ステータスの区分であり、商談フェーズではない（ROLE_USAGE_GUIDE §1.2 を参照）
- 実機で適用が確認できているビューはボード2本のみ。他のビューが無い場合は検索・列フィルターで代替（SUPPORT_RUNBOOK §2.2 を参照）

> **物件の表示（2026-11-29 PO決定）**: 物件は基本的に住宅のみのため『物件種別ボード』は作らない。物件リストは一覧ビュー（「すべてのアイテム」「顧客別物件」）で確認する。ボードは「顧客ステータス別ボード」「工事状況別ボード」の2種のみ。

## 4. 11/30時点の制限事項

以下は現時点では未対応:
- ActivityLogsへの活動ログ入力（12月から）
- 商談フェーズ管理（Opportunitiesリスト: 12月以降）
- 実顧客データの投入（別途PO承認後）
- 閲覧者ロールの追加（12月以降）
- ホームページ公開（準備中）

注記: 12月以降の各機能の提供時期は確約ではない。12/7（月）の1週間後レビューでPOが次段階を判断する（SUPPORT_RUNBOOK を参照。商談・契約・粗利・アフター等は Issue #95）。

## 5. 11/30以降にやること

1. 合成データを実顧客データに差し替え（POが判断）
2. 幹部ユーザーを閲覧者として追加（QA E1実施後。閲覧のみアカウントでのドラッグ編集不可は未確認のため、確認が済むまで幹部には公開しない: ROLE_USAGE_GUIDE §5）
3. ホームページを公開して入口を整備

---
*このQuickStartは合成データ確認済みの限定利用手順です。実データ投入前にPO確認が必要です。*
