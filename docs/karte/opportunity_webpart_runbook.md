# 顧客カルテ 商談一覧Webパーツ 設置・確認手順

- **状態**: 手順書案。**SharePoint 実機への反映は本PRに含まない**（別作業・Antigravity 復帰後）。画面表記は想定・要実機確認。
- 設計: [opportunity_webpart_design.md](opportunity_webpart_design.md)、検証: [opportunity_webpart_test_plan.md](opportunity_webpart_test_plan.md)。
- 対象は承認済み sandbox のみ。旧デモ（`nojima-crm-mock`）は開かない。スクリーンショットの保存先は `docs/karte/screenshots/opportunity_webpart/`。

## 0. 作業前

1. origin/main の最新を確認し、対象サイトが承認済み sandbox であることを確認する。
2. カルテページの現状をスクリーンショット（`00_before.png`）。
3. 実顧客データらしき値が見えたら作業を止めて PO に連絡。

## 1. ビュー `カルテ用商談` の作成（Opportunities リスト）

1. Opportunities リスト → ビュー切替 → **ビューの作成**（複製元は `顧客別商談`）。**既存ビューは編集しない**。
2. 名前: `カルテ用商談`。列: `OpportunityId`, `Phase`, `Outcome`, `SalesOwner`, `ExpectedCloseOn`, `EstimatedAmount`, `WorkCategory`, `NextActionNote`。段B用に `CustomerCode` も列に含める。
3. 並べ替え: `ExpectedCloseOn` 降順。`進行中` を上位にしたい場合は design §4 の手順1（`Outcome` グループ化）を試す。
4. フィルター: なし（顧客絞り込みは Webパーツ側。design §5）。
5. 項目数の上限: 30。

## 2. Webパーツの追加（カルテページ）

1. カルテページを編集し、既存の**工事履歴**Webパーツのセクションを確認。
2. 推奨順序（design §3）: 顧客情報 → 物件 → **商談** → 工事履歴。工事履歴の上に商談用セクションを追加する。
3. **＋** → **リスト** Webパーツ → リスト `商談`(Opportunities) → ビュー `カルテ用商談`。
4. タイトル: `商談`。直下に**テキスト** Webパーツで「商談レコードなし（該当する商談がない場合は何も表示されません）」と注記（design §7）。
5. §3・§4 を済ませてから**再発行**（公開）。

## 3. JSON 列書式の適用

1. ビュー `カルテ用商談` の列ヘッダー ▼ → **列の設定** → **書式の設定**（想定。位置は要実機確認）。
2. `OpportunityId`: `provisioning/views/column_formatting/Opportunities.OpportunityId.column.json` を貼り付け（既存）。
3. `Phase`: design §6.1 の JSON。
4. `Outcome`: design §6.2 の JSON。
5. 各適用後に**プレビュー**で確認してから保存。
6. スクリーンショット: `03_phase_badge.png` / `03_outcome_icon.png` / `03_link.png`（プレビュー画面と、ページ上の表示）。

## 4. 顧客絞り込み（design §5.2）

### 4.1 段A: 動的フィルター接続（要実機確認）
1. 商談Webパーツの編集（鉛筆）→ **動的フィルター**（想定）を ON。
2. ソース: 顧客V1 Webパーツ。商談側の絞り込み列: `CustomerCode`（または `CustomerId`）、顧客V1側の値: `CustomerId`。
3. 再発行し、顧客V1で1件選んだときに商談が連動するか確認。結果（成立/不成立）を記録。不成立なら 4.2。

### 4.2 段B: 手動フィルター（確実）
- [KARTE_MVP_WORKAROUND.md](KARTE_MVP_WORKAROUND.md) §2.1/2.2/2.4 と同じ。商談の列ヘッダー `CustomerCode` ▼ → フィルター → C番号を選ぶ。解除はクリア。保存ビューは変更しない。

## 5. 動作確認（複数顧客の切替）

1. 商談が複数件ある顧客・1件の顧客・0件の顧客を各1件選ぶ（C番号を控える）。
2. 各顧客で 4.1 または 4.2 により絞り、**他顧客の商談が出ない**ことを確認。
3. 顧客を切り替えたとき、直前の顧客の行が残らないこと（複数選択＝和集合に注意。#60 記録）。
4. 結果を test_plan の表に記録。スクリーンショット: `05_customer_<C番号>.png`。

## 6. 読み取り専用バリエーション（Antigravity 作業用）

編集権限がない、または変更を加えられない場合。**ページ・ビュー・書式を保存しない**。

1. Webパーツが設置済みのカルテページを**閲覧モード**で開く。
2. 顧客を切り替える（4.2 の手動フィルターのみ。保存ビューは更新しない）。
3. 確認するのは、絞り込み、Phase/Outcome の表示、リンク遷移、空状態（test_plan T1〜T8）。
4. 結果を**コメントに記録**（Issue #109 または sandbox の作業ログ）: 日時、C番号、見た表示、PASS/FAIL、スクリーンショット名。
5. 想定外の画面、実顧客らしき値、権限昇格の要求があれば中止して PO へ。

## 7. ロールバック

- ページの**バージョン履歴**で公開前の版に戻す。
- ビュー `カルテ用商談` は削除せず、名称を `[廃止]` に変更（または非表示）。列書式は JSON を空にすると既定表示に戻る。
- 行・ビュー・ファイルの削除はしない。

## 8. 未確認

- 動的フィルターの画面表記と挙動。
- 書式JSONの貼り付け位置（列書式 / ビュー書式）。
- 権限別の見え方（別PR）。
