# 野島建設CRM サンドボックス QuickStart（2026-11-30）

**対象**: 管理者（PO）限定利用
**サイト**: https://nojimak.sharepoint.com/sites/nojima-crm-sandbox
**データ**: 合成データ（架空）30件 ※実顧客データはまだ入力しない

> 本書は 2026-11-28 CONDITIONAL-GO 確定・サンドボックス動作確認済みを前提とした最短手順。詳細は [ROLE_USAGE_GUIDE.md](ROLE_USAGE_GUIDE.md)、日次の流れは [DAILY_ROUTINE.md](DAILY_ROUTINE.md)、困ったときは [SUPPORT_RUNBOOK_1130.md](SUPPORT_RUNBOOK_1130.md) を参照。旧デモ（`nojima-crm-mock`）は開かない。

---

## 1. アクセス方法

ホーム v2.0 は公開済み。各画面には以下のURLから直接アクセスできる:

| 画面 | URL |
|---|---|
| ホーム v2.0 | https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/SitePages/TopicHome.aspx |
| 顧客一覧（顧客V1） | https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/Lists/V1 |
| 物件一覧 | https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/Lists/List |
| 工事履歴（ホーム・上部ナビ表記: 進行中物件） | https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/Lists/List1 |
| 商談 | https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/Lists/Opportunities/view.aspx |
| 顧客カルテ（検証用） | https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/SitePages/顧客カルテ（検証用）.aspx |

## 2. 顧客カルテの見方

顧客カルテ（検証用）.aspx は公開済み。上記の直接リンクから開ける。

1. 顧客カルテ（検証用）.aspx を開く。
2. 顧客を選ぶと、物件・工事履歴が動的に絞り込まれる。
3. 顧客一覧や工事履歴は各リストの直接リンクからも確認できる。

注記:
- 顧客カルテの顧客選択による物件・工事履歴の動的絞り込みは実機で動作確認済み。詳細は ROLE_USAGE_GUIDE §1.1・§5 を参照。
- 建物種別が空の合成データが2件ある（無視してよい）。

## 3. ボードビューの使い方

- CustomersV1リストのビュー切替 →「顧客ステータス別ボード」を選択（工事履歴は「進捗管理ボード」〔旧称: 工事状況別ボード、Item #53 で改称〕）
- カードをクリックして詳細確認（**ドラッグはしない**。ドラッグはステータスを書き換える編集操作になる）。工事履歴「進捗管理ボード」のカード表面からは `物件ID(文字列)`・`顧客ID(文字列)` をクリックして物件詳細・顧客詳細へ直接遷移できる
- ボード上の「商談中」は顧客ステータスの区分であり、商談フェーズではない（ROLE_USAGE_GUIDE §1.2 を参照）
- 顧客ステータス別ボードと工事履歴「進捗管理ボード」（工事履歴の8段階）の実機適用を確認済み。工事履歴の全4ビュー（`すべてのアイテム`・`顧客別工事履歴`・`進行中の工事`・`進捗管理ボード`）では `工事履歴ID`（`WorkId`）をシステムキーとして裏側保持しつつ画面非表示とし、表示IDを `物件ID(文字列)`（クリックで物件詳細へ直接遷移、`進行中の工事` にも `物件` 列を追加）に1本化済み（Item #50 / #53）。他のビューが無い場合は検索・列フィルターで代替（SUPPORT_RUNBOOK §2.2 を参照）

> **物件の表示（2026-11-29 PO決定 / 2026-11-30 Item #48 追記）**: 物件は基本的に住宅のみのため『物件種別ボード』は作らない。代わりに 2026-11-30 承認（Item #48）により、物件リストに `築年帯`（`BuiltAgeBand`）列と非既定パブリックボードビュー『築年帯別ボード』（`BuiltAgeBand` グループ化・フィルタなし）を追加し、`顧客ID(文字列)`（`CustomerCode`）列を工事履歴と統一して顧客リンク化している。一覧確認は「すべてのアイテム」「顧客別物件」を利用する。

## 4. 11/30時点の制限事項

以下は現時点では未対応:
- ActivityLogsへの活動ログ入力（12月から）
- 商談フェーズ管理（Opportunitiesリスト: 12月以降）
- 実顧客データの投入（別途PO承認後）
- 閲覧者ロールの追加（12月以降）
- 役割別 Excel v3 の sandbox へのアップロード（未実施）

注記: 12月以降の各機能の提供時期は確約ではない。12/7（月）の1週間後レビューでPOが次段階を判断する（SUPPORT_RUNBOOK を参照。商談・契約・粗利・アフター等は Issue #95）。

## 5. 11/30以降にやること

1. 合成データを実顧客データに差し替え（POが判断）
2. 幹部ユーザーを閲覧者として追加（QA E1実施後。閲覧のみアカウントでのドラッグ編集不可は未確認のため、確認が済むまで幹部には公開しない: ROLE_USAGE_GUIDE §5）
3. 役割別 Excel v3 をアップロード（PO判断後）

---
*このQuickStartは合成データ確認済みの限定利用手順です。実データ投入前にPO確認が必要です。*
