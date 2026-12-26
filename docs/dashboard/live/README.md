# ダッシュボード 実データ連動プロトタイプ(docs/dashboard/live)

> **LOW・ローカルのみ・架空データ30件×3。SharePoint 実機・本番へは一切適用しない。**

## 1. 意図

既存の dashboard mock(`docs/dashboard/mock/`(dashboard_sales/work/design)・`docs/dashboard/mocks/`(dash_company/monthly/area))は集計値が静的にハードコードされている。
本プロトタイプは `provisioning/sample` の30件CSV(customers / properties / work_history)から**ブラウザ内で動的に集計**し、
「サンプルデータを入れ替えれば画面の数字・グラフが追随する」ことを示す。実機化時の集計ロジックの当たりを付けるのが目的。

| 画面 | ファイル | 内容 |
|---|---|---|
| 会社全体 | `dash_live_company.html` | 顧客数 / 今月の新規顧客 / 施工中・引き渡し・着工前工事 / ステータス別・工種別・地域別 |
| 営業 | `dash_live_sales.html` | SalesRep別・CustomerStatus別・顧客リスト(担当/ステータス絞り込み) |
| 工事 | `dash_live_work.html` | WorkStatus別・WorkType別・担当別・工事一覧 |

| 商談(#95ダミー) | `dash_live_opportunity.html` | 商談フェーズ別件数 / ステージ移行ファネル / 成約率 |
| 契約(#95ダミー) | `dash_live_contract.html` | 契約状況別件数 / 月次成約金額(ダミー) |
| アフター(#95ダミー) | `dash_live_after.html` | アフター対応状況別 / 未完了の経過日数 / 平均対応時間 |

- 完全ローカル(外部CDN・通信なし)。vanilla JS + インラインSVG。ファイルをダブルクリックで開ける。
- `?month=YYYY-MM` で「今月」の基準月を変更できる(既定はデータ内の最新 `LastContactOn` の月=2026-11。表示を決定的にするため)。

## 2. 構成とデータの流れ

```
provisioning/sample/*.csv  (SSOT)
        │  build.py(変換: Customer→CustomerId, AssignedTo→SalesRep 等)
        ▼
data/{customers,properties,work_history}.json   ← レビュー用に同梱
        │  build.py(src/ のテンプレートへ埋め込み)
        ▼
dash_live_*.html   ← src/common.js・src/style.css・データJSONを内包した単体HTML
```

- 編集は `src/` で行い、`python -I docs/dashboard/live/build.py` で再生成する(`--check` で未再生成を検出)。
- テスト: `python -I docs/dashboard/live/tests/test_data_consistency.py`(16件。30×3・Lookup解決・CSV突合・集計合計=30・外部通信なし・埋込データ一致・node があれば JS 集計との突合)。

## 3. 制約・既知の扱い

- **Issue #95 の新列**(`OpportunityPhase` / `ContractStatus` / `AfterServiceStatus` 等)は sample CSV が空欄のため値0/空欄として扱い、該当グラフには「**#95適用後に反映**」と注記する。JS 側でも読込時に空欄へ正規化する。
- 「今月の新規顧客」は登録日(`RegisteredOn`)が JSON に出ていないため **`LastContactOn` で代替(ダミー)**。実機化時は `RegisteredOn` に差し替える。
- **karte プロトタイプの JSON とのずれ**: `docs/karte/prototype/data/*.json` は #117(sample を30件へ再生成)に追随しておらず、顧客IDが一部(C1026〜C1029 / C1059・C1175・C1378・C1436)異なる。
  本プロトタイプは SSOT である `provisioning/sample` を直接の源にしたため影響を受けない。karte 側の追随は別PRで行う(本PRでは触れない)。

## 4. 実機化する際の方針(比較)

| 案 | 概要 | 長所 | 短所 | 評価 |
|---|---|---|---|---|
| A. 静的埋込(スナップショット) | 夜間にエクスポート → 本プロトと同様にJSON埋込HTMLをSharePointに置く | 最小工数・権限不要・現mockの延長 | 鮮度が日次、再生成運用が要る | **第1弾(暫定)に最適** |
| B. SPFx Webパーツ | SharePoint REST/Graph でリストを直接読み、本プロトの `common.js` 集計をそのまま移植 | 常時最新・既存ログイン権限で閲覧制御・ページ内に配置 | 開発/ビルド/アプリカタログ展開が要る(**HIGH領域**=要独立レビュー) | **本命(第2弾)** |
| C. Power Apps / Power BI | ローコードでリスト接続 | 非エンジニアが保守可 | ライセンス、デザイン自由度、既存方針(`POWER_BI_EVAL_NOTE.md`)との整合要 | 要件次第(副案) |

推奨: **A で運用価値を先に出し、B で常時最新化**。集計関数(`countBy` / `kpis`)は DOM 非依存のため B へそのまま移植可能。
いずれも実機適用は PO 承認手順(`*_APPLY_PROCEDURE_PO_APPROVAL.md`)に従い、本PRの範囲外。

## 5. 既存の静的 mock との関係

- 既存 mock(`docs/dashboard/mock/`, `mocks/`)= **見た目・レイアウト合意用の静的画面**。本プロトは置き換えではなく、**「実データで動かすとこうなる」の検証用**。
- 指標の定義(進行中=着工・上棟・大工完了、完成=引き渡し、着工前=図面確定〜発注会完了 等)は既存 mock/`DASHBOARD_PROPOSAL.md` に合わせた。差異があれば実機化時に mock 側を正とする。
- 既存ファイルは変更していない(追加のみ)。

## 6. #95 列対応プロト(ダミー値・本ディレクトリ内で完結)

上記3画面は sample CSV の #95 列が空欄のため「#95適用後に反映」と注記している。商談・契約・アフターの3画面は、**#95 列をダミー値で埋めた `data/work_history_with_95.json`** から表示する拡張プロト。

```
data/work_history.json (sample CSV 由来・#95列は空欄)
        │  build95.py(WorkStatus と行順から決定的にダミー付与)
        ▼
data/work_history_with_95.json ──▶ dash_live_{opportunity,contract,after}.html (src/common95.js で集計)
```

- 付与するのは `OpportunityPhase` / `ContractStatus` / `AfterServiceStatus` と補助の `OpportunityExpectedCloseOn` / `ContractSignedOn` / `Amount` / `AfterCompletedOn`。値は `provisioning/schema/lists.json` の Choice に一致。
  引き渡し=成約/完了(アフターは 完了・対応中・再訪予定・対応不要 を巡回)、着工・上棟・大工完了=成約/本契約、図面確定〜発注会完了=見込み・提案中・商談中・失注を巡回。
- **ダミーは本ディレクトリのみ**。`provisioning/sample`(SSOT)・実機 schema・既存3画面は無変更。実機適用・実データ連携は Issue #11 承認後(PO承認手順に従う)。
- 集計定義(ダミー前提): ファネル=各ステージ以上に到達した件数(失注は提案中まで到達扱い) / 成約率=成約÷(成約+失注) / 月次成約金額=契約日の月ごとの本契約・完了の合計(直近12か月表示) / 経過日数=完成日→基準日 2026-11-26(固定) / 平均対応時間=完成日→アフター完了日の平均。
- 再生成: `python -I docs/dashboard/live/build95.py`(`--check` で未再生成検出)。テスト: `python -I docs/dashboard/live/tests/test_95_dashboards.py`(19件。node があれば JS 集計も突合)。
- スクリーンショット: `screenshots/dash_live_{opportunity,contract,after}_1366.png`。

## 7. 活動分析ダッシュボード(ActivityLogs・ダミー値)

PR #143 で追加した ActivityLogs(活動履歴)の架空30件から、営業活動を集計する画面 `dash_live_activity.html` を追加した。

```
provisioning/sample/activity_logs.csv (SSOT・架空30件)
        │  build_activity.py(+ data/customers.json で顧客名解決)
        ▼
data/activity_logs.json ──▶ dash_live_activity.html (src/activity.html に埋め込み・vanilla JS・SVG)
```

- 表示: 今月の活動件数(ActivityType別) / 担当者別件数 / 顧客別の活動頻度 Top 10 / 次アクション予定(NextActionDate が近い順) / 直近30日の日別バー / Outcome別の円グラフ(SVG)。
- 集計定義: 今月=基準日 2026-11-26(固定)の月 / 次アクション=基準日以降の予定を近い順に最大10件 / 直近30日=基準日を含む30日 / Top 10 は同数なら顧客ID順。ActivityType の「その他」は今月に該当があるときだけ表示。
- **既存の dash_live_* は無変更**(ナビは本画面側にのみ全画面へのリンクを持つ)。外部CDN・通信なし。実機適用・実データ連携は Issue #11 承認後。
- 再生成: `python -I docs/dashboard/live/build_activity.py`(`--check` で未再生成検出)。テスト: `python -I docs/dashboard/live/tests/test_activity_dashboard.py`(17件。node があれば JS 描画値も突合)。
- スクリーンショット: `screenshots/dash_live_activity_1366.png`。

## 8. 物件分析ダッシュボード(Properties・ダミー値)

Properties(物件)の架空30件から、物件の分布を集計する画面 `dash_live_properties.html` を追加した。

```
provisioning/sample/properties.csv (SSOT・架空30件) + work_history.csv(関連工事の有無)
        │  build_properties.py(+ data/customers.json で顧客数)
        ▼
data/properties.json ──▶ dash_live_properties.html (src/properties.html に埋め込み・vanilla JS・SVG)
```

- 表示: BuildingType 別件数 / 築年数別(新築=築3年未満・築10年未満=3〜9年・10〜20年未満・20年以上。物件リストの築年帯 `BuiltAgeBand` は4区分（`築5年未満` / `5〜10年` / `10〜20年` / `20年以上`）だが、本ダッシュボードの築年数別集計は `BuiltYear` から算出する別区分) / 市町村別の物件分布(富山東部の8市町とそれ以外に分けて表示) / 1顧客あたり物件数のヒストグラム(物件0の顧客を含む) / 関連工事がある物件 vs ない物件(円グラフ)。
- 築年数は `基準年 2026(固定) − BuiltYear`。Properties に CompletedOn 列は無いため BuiltYear を用いる。
- **散布図(建築面積 × 築年数)は未実装**: Properties に建築面積の列が無いため、画面に注記を表示してスキップしている(列が追加されデータに `BuildingArea` が入れば描画する分岐は実装済み)。
- 注意: sample の City は富山東部(10件)と埼玉県内の市(20件)が混在する架空データ。地域別はそのまま市町村ごとに集計している。
- `data/properties.json` は既存 `build.py` の出力と同一内容(テストで突合)。既存 `build.py` と既存 dash_live_* は無変更。外部CDN・通信なし。実機適用・実データ連携は Issue #11 承認後。
- 再生成: `python -I docs/dashboard/live/build_properties.py`(`--check` で未再生成検出)。テスト: `python -I docs/dashboard/live/tests/test_properties_dashboard.py`(19件。node があれば JS 描画値も突合)。
- スクリーンショット: `screenshots/dash_live_properties_1366.png`。
