# v41 → v42: 工事履歴の商談リンク表示と新規顧客 Title の補強（コード・仕様のみ）

> Power Apps Studio での反映は未実施。`p1_export_v42/` は v41 からの差分ソース（Screen1 / Screen3 のみ）。

## 1. 工事履歴の商談リンク
- 原因: `WorkHistory.Opportunity`（Lookup）は loader が対象外（`tools/loader/loader.py` で Opportunities 未ロードのため列を書かない・検査しない）。アプリ側も工事履歴カードに商談を表示しておらず、リンク不備に気づけなかった。
- 対応: 環境差で ID が変わる Lookup ではなく、Code 列 `OpportunityCode` を Screen1 `lblWorkSub` に表示（`商談ID: OPP-xxxx`）。
- 検査: `tools/powerapps/linkage_title_check.py` が `Opportunity`==`OpportunityCode`、参照先の存在、顧客・WorkId の整合をサンプルデータで検査。

## 2. 新規顧客 Title
- v41 の `Form2.OnSuccess` 補完＋表示フォールバックを維持し、空白のみの値も空扱い（`Trim`）に補強。既存 Title は上書きしない。
- 同チェッカーが Screen1/3 の該当式の存在を検査。

## 反映手順（人手）
`p1_canvas_v41_to_v42.patch` の 2 式を Studio で適用 → 公開。ロールバックは v41 を復元。
