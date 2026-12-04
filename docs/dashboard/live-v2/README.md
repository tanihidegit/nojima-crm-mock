> **【v3 へ移行・本ディレクトリは参照用】** 役割別（営業/工事/設計）ダッシュボードは最新スキーマ整合の [仕様 v3](../role_dashboards_spec_v3.md) に移行した（[runbook](../role_dashboards_runbook_v3.md) / [移行計画](../role_dashboards_migration_plan.md)）。本ディレクトリは旧スキーマ想定・合成データのモックで、**削除せず参照用に残す**。以降の記述は更新しない。

# ダッシュボード v2 ビジュアルリッチ版(docs/dashboard/live-v2)

> **LOW・docs のみ・ローカルのみ・合成データ(架空30件×3+活動30件)。SharePoint 実機・本番へは一切適用しない。**
> 既存の `docs/dashboard/live/`(v1)は**無変更**。v2 は並置の新規ディレクトリ。

## 1. 何ができたか

`provisioning/sample` の CSV(SSOT)から、ブラウザ内で集計して描く 11 画面。ホーム v3(PR #164/#165)のビジュアルと CRM デザインシステム(カラー/アイコン)を適用した。

| タブ | ファイル | 主な内容 |
|---|---|---|
| 会社全体 | `dash_live_v2_company.html` | KPI 5つ / 顧客・工事ステータス / 工種 / 地域 / 進行中工事 |
| 営業 | `dash_live_v2_sales.html` | 担当者別 / ステータス別 / 顧客リスト(担当・ステータス絞り込み) |
| 工事 | `dash_live_v2_work.html` | ステータス別 / 工種 / 担当 / 工事一覧(絞り込み) |
| 設計 | `dash_live_v2_design.html` | 計画中工事・着工予定月・建物種別・築年数別 |
| 月次 | `dash_live_v2_monthly.html` | 直近12か月の着工/完成の折れ線・契約金額 |
| 地域 | `dash_live_v2_area.html` | 地域別 顧客/工事・地域×工事状況ヒートマップ |
| 商談 | `dash_live_v2_opportunity.html` | フェーズ別・ファネル・成約率 |
| 契約 | `dash_live_v2_contract.html` | 契約状況別・月次成約金額 |
| アフター | `dash_live_v2_after.html` | 対応状況別・未完了の経過日数・平均対応日数 |
| 活動 | `dash_live_v2_activity.html` | 種類別・成果・担当別・直近30日・次アクション |
| 物件 | `dash_live_v2_properties.html` | 建物種別・築年数・市区町村・工事履歴の有無 |

(依頼文は「全10画面」だが、列挙されたファイル名が 11 のため 11 画面を作成。)

共通の見た目: ヒーロー(タイトル・要点チップ)/ タブ切替 / 浮かぶ KPI タイル(アイコン+スパークライン)/ SVG グラフ / ダークモード(OS 設定、または右上「テーマ切替」)。`?month=YYYY-MM` で基準月、`?theme=dark|light` でテーマを強制できる。

## 2. v1 → v2 の差分

| 観点 | v1(`live/`) | v2(`live-v2/`) |
|---|---|---|
| 見た目 | 機能中心の素朴なカード | ヒーロー+タブ+KPIタイル。CRM デザインシステムのトークン(`--crm-*`)とアイコン(sprite) |
| 画面数 | 8(company/sales/work/opportunity/contract/after/activity/properties) | 11(設計・月次・地域を追加。v1 の 8 画面は全て対応) |
| ダークモード | OS 設定のみ | OS 設定+手動切替(`data-theme`) |
| 色 | JS に直書き | 全て `var(--…)`。系列色もダーク対応。色だけに頼らずラベル・数値を併記 |
| 構成 | ページごとに src/*.html + 個別 build | 共通 `shell.html` + `common.js`(画面定義を集約)+ 1 本の `sync_from_sample.py` |
| 描画 | DOM に直接 | 純関数が HTML 文字列を返す → node で全画面をテスト可能 |
| a11y | — | 全グラフ `role="img"`+`aria-label`、`aria-current` のタブ、フォーカスリング、reduced-motion 対応 |
| 外部依存 | なし | なし(CDN・外部フォント・画像なし) |

「今月の新規顧客」は v1 同様 `LastContactOn` ベースだが、誤解を避けるため v2 では「今月の接触顧客」と表記した。#95 列(商談/契約/アフター)は sample CSV が空欄のため、v1 の `build95.py` と**同一規則のダミー値**で埋める(画面に注記。テストで v1 の出力と一致を確認)。

## 3. データの流れ(SSOT 追随)

```
provisioning/sample/*.csv (SSOT)
   │  sync_from_sample.py   ※1画面分ずつではなく全画面を一括再生成。--check で差分検出
   ▼
data/{customers,properties,work_history,activity_logs}.json   ← レビュー用に同梱
   │
   ▼  src/shell.html + src/style.css + src/common.js + アイコン sprite(docs/design-system/icons) + データ JSON を内包
dash_live_v2_*.html   ← 単体で開ける
```

- サンプルを変えたら `python -I docs/dashboard/live-v2/sync_from_sample.py` で JSON と全 HTML を再生成。
- `--check` は書き込まず、`data/*.json` と HTML が SSOT/src と一致するかだけ検証(不一致は終了コード 1)。
- 画面の編集は `src/common.js` の `pages.<key>` を直す(1画面=1関数)。

## 4. 使い方

1. `dash_live_v2_company.html` をブラウザで開く(ダブルクリックで可。サーバ不要)。
2. 上部のタブで画面を切り替える。営業/工事は絞り込みの select で一覧が変わる。
3. スクリーンショット: `python -I docs/dashboard/live-v2/take_screenshots.py [--dark]`(ローカルの headless Edge/Chrome。`BROWSER` で指定可)。`screenshots/` に 11 枚(1366px 幅)。

## 5. テスト実行手順

```sh
python -I docs/dashboard/live-v2/tests/test_live_v2.py          # 26 件(標準ライブラリのみ・通信なし)
python -I docs/dashboard/live-v2/sync_from_sample.py --check    # 生成物が最新か
```

- 静的 14 件: 11 画面の存在 / SSOT 一致 / 30×3 / CSV 突合 / 埋込データ=JSON / 外部通信なし / ダーク対応 / パレット値=`CRM_COLOR_PALETTE.md` / 色直書きなし / アイコン=デザインシステム実体 / レスポンシブ・a11y / ダミー規則が v1 と一致 / **`live/` 無変更(git)** / タイトル重複なし。
- 描画 12 件(`node` があるときのみ。無ければ skip): 全画面が NaN/undefined なしで描画 / KPI≥3・SVG グラフ≥1 / タブの現在地 / KPI が CSV と一致 / 営業・工事の絞り込み / ファネル単調減少・成約率 / 契約合計 / `?month=` / HTML エスケープ / 空データ / ダミー注記の出る画面。
- CI(`tests.yml`)には組み込んでいない(v1 と同様)。ローカル実行が前提。

## 6. 注意・既知の扱い

- デザインシステムの `CRM_COLOR_PALETTE.md` が参照する `crm-tokens.css` は現 main に存在しないため、値は md の表から `src/style.css` に転記し、テスト(test_08)で md と一致を担保している。
- 金額・商談・契約・アフターはダミー(実機 schema・実データとは独立)。実データは Issue #11 承認後。
- ヒーローの装飾は自作の簡易 SVG(`CRM_ILLUSTRATIONS.md` の素材は未使用)。
- 実機化(SPFx / Power BI 等)の方針は v1 `live/README.md` §4 を踏襲。本ディレクトリでは扱わない。
