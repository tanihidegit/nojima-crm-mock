# 野島建設 CRM タイポグラフィ

M365(SharePoint / Teams)内で表示されるため、**Web フォントは読み込まず**システムフォントを使う(外部 CDN 不可の制約とも整合)。トークンは [`crm-tokens.css`](./crm-tokens.css)。

## フォントスタック
```css
font-family: "Segoe UI", "Segoe UI Variable", "Yu Gothic UI", "Meiryo UI",
             system-ui, -apple-system, "Hiragino Sans", sans-serif;   /* --crm-font */
font-family: "Cascadia Mono", Consolas, "Courier New", monospace;      /* --crm-font-mono: ID・コード用 */
```
- 日本語は Yu Gothic UI → Meiryo UI の順(Windows)、Mac は Hiragino Sans にフォールバック。
- 数値の桁揃えが必要な表・KPI は `font-variant-numeric: tabular-nums;`。

## サイズスケール(8px baseline に整合)
| トークン | size | line-height | weight | 用途 |
|---|---|---|---|---|
| display | 32px | 40px | 600 | ヒーロー見出し(ホーム上部のみ) |
| h1 | 24px | 32px | 600 | ページタイトル |
| h2 | 20px | 28px | 600 | セクション見出し |
| h3 | 16px | 24px | 600 | カード見出し |
| body | 14px | 20px | 400 | 本文・テーブル(既定) |
| body-lg | 16px | 24px | 400 | 強調本文、モバイル本文 |
| caption | 12px | 16px | 400 | 補助・注記・バッジ |
| kpi | 28px | 36px | 600 | KPI 数値(tabular-nums) |

- 行間は body 約 1.43、見出し約 1.25〜1.33。
- モバイル(幅 < 768px)は body を 16px にして iOS の自動ズームを避ける。

## 見出し階層
1. ページに `h1` は 1 つ(例: 「ホーム」「顧客カルテ」)。
2. セクション = `h2`、カード = `h3`。レベルを飛ばさない。
3. 見た目だけ変えたい場合は見出しタグを保ったままクラスでサイズを変える。

## 使い方の指針
- 太字は `600` まで(`700` 以上は日本語で潰れやすい)。
- 文字色は `--crm-ink`(本文)/ `--crm-sub`(補助)のみ。12px 未満にしない。
- 数値・英字は半角に統一。日付は `2026/11/30`、金額は `1,234,000円`。
- コントラストは [CRM_COLOR_PALETTE.md](./CRM_COLOR_PALETTE.md) の AA 対応表に従う。
