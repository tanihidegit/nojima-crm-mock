# ダッシュボード 実データ連動プロトタイプ(docs/dashboard/live)

> **LOW・ローカルのみ・架空データ30件×3。SharePoint 実機・本番へは一切適用しない。**

## 1. 意図

既存の dashboard mock(`docs/dashboard/mock/`(dashboard_sales/work/design)・`docs/dashboard/mocks/`(dash_company/monthly/area))は集計値が静的にハードコードされている。
本プロトタイプは `provisioning/sample` の30件CSV(customers / properties / work_history)から**ブラウザ内で動的に集計**し、
「サンプルデータを入れ替えれば画面の数字・グラフが追随する」ことを示す。実機化時の集計ロジックの当たりを付けるのが目的。

| 画面 | ファイル | 内容 |
|---|---|---|
| 会社全体 | `dash_live_company.html` | 顧客数 / 今月の新規顧客 / 進行中・完成・計画工事 / ステータス別・工種別・地域別 |
| 営業 | `dash_live_sales.html` | SalesRep別・CustomerStatus別・顧客リスト(担当/ステータス絞り込み) |
| 工事 | `dash_live_work.html` | WorkStatus別・WorkType別・担当別・工事一覧 |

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
- 指標の定義(進行中=施工中、完成=完成引渡済 等)は既存 mock/`DASHBOARD_PROPOSAL.md` に合わせた。差異があれば実機化時に mock 側を正とする。
- 既存ファイルは変更していない(追加のみ)。
