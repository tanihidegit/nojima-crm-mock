# 顧客カルテ 商談一覧Webパーツ テスト計画

- **状態**: 計画（実機未実施）。実施は [runbook](opportunity_webpart_runbook.md) 反映後。**未実施を PASS にしない**。
- 設計: [opportunity_webpart_design.md](opportunity_webpart_design.md)

## テストデータ（sandbox・架空顧客）

| 区分 | 条件 | C番号 |
|---|---|---|
| D1 | 商談が複数件（進行中・成約・失注・契約解除を各1件以上） | 実施時に記入 |
| D2 | 商談が1件 | 実施時に記入 |
| D3 | 商談が0件 | 実施時に記入 |

## ケース

| # | 区分 | 手順 | 期待結果 | 結果 |
|---|---|---|---|---|
| T1 | 正常系 | D2 の顧客を選ぶ（段A または B） | 当該顧客の商談のみ表示。他顧客の商談がない。`CustomerCode` が一致 | 未実施 |
| T2 | 空状態 | D3 の顧客を選ぶ | 行が0件。注記「商談レコードなし」が見える。前顧客の行が残らない | 未実施 |
| T3 | 複数件 | D1 の顧客を選ぶ | 全商談が表示。`進行中` が上位（グループ化可の場合）、同順位内は `ExpectedCloseOn` 降順 | 未実施 |
| T4 | 状態表示 Outcome | D1 の各 Outcome 行を見る | 進行中=⚪、成約=✅、失注=❌、契約解除=⚠ | 未実施 |
| T5 | 状態表示 Phase | 7段階の商談を表示 | 各 Phase が段階ごとの色のバッジで、フェーズ名の文字付き | 未実施 |
| T6 | 遷移 | `OpportunityId` をクリック | 該当商談の詳細（DispForm）が開く。IDが一致 | 未実施 |
| T7 | 顧客切替 | D1→D2→D3 と切替 | 各回で当該顧客のみ。複数選択（和集合）になっていない | 未実施 |
| T8 | 表示項目 | 列を確認 | OpportunityId, Phase, Outcome, SalesOwner, ExpectedCloseOn, EstimatedAmount, WorkCategory, NextActionNote が表示 | 未実施 |
| T9 | 配置 | ページ全体を見る | 顧客情報→物件→商談→工事履歴の順。既存Webパーツに影響がない | 未実施 |
| T10 | 権限（別PR後） | 営業/工事/設計で表示 | 営業=編集可、工事・設計=閲覧のみ | 別PR |

## 判定

- T1〜T9 が PASS で、段A または段B のいずれかで顧客絞り込みが成立すること。
- 段A不成立は不合格ではない（段Bで運用、v2で解消。design §5.2）。ただし段Aの結果は記録する。
- 失敗時は design の未確認事項に追記して再検討。

## オフライン確認

- 本PRは docs のみ。`python -m pytest` は既知失敗**22件**（`mock/customer_karte/test_karte.py` 18件 + `mock/customer_karte/test_sp_rest.py` 1件 + `tools/karte_bundle/test_bundle.py` 3件。origin/main でも同一を確認）以外に変化がないこと。
