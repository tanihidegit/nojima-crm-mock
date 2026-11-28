# 野島建設 CRM デザインシステム(ホーム v3 向けビジュアル素材)

ホーム v3 のビジュアルリッチ化を支える再利用素材集。**docs のみ**で、実環境への適用・既存モックの変更は含まない。すべて自作(CC0 相当・商用可)、外部画像・CDN・Web フォント不使用。

## 目次
| ファイル | 内容 |
|---|---|
| [CRM_COLOR_PALETTE.md](./CRM_COLOR_PALETTE.md) | primary / accent / neutral / semantic、ダークモード値、WCAG AA コントラスト対応表 |
| [crm-tokens.css](./crm-tokens.css) | 上記色 + 余白・radius・フォントの CSS 変数(ダーク対応) |
| [CRM_ICONS.md](./CRM_ICONS.md) + `icons/` | 26 個の SVG アイコン(24 / 48px × stroke / fill) |
| [CRM_ILLUSTRATIONS.md](./CRM_ILLUSTRATIONS.md) + `illustrations/` | ヒーロー背景 1 + Empty state 3 |
| [CRM_TYPOGRAPHY.md](./CRM_TYPOGRAPHY.md) | システムフォント、サイズスケール、見出し階層 |
| [CRM_LAYOUT_SYSTEM.md](./CRM_LAYOUT_SYSTEM.md) | 8px グリッド、余白、カード radius、breakpoint(375/768/1024/1440) |

## 使い方
1. HTML の `<head>` で `crm-tokens.css` の内容を取り込む(SharePoint では `<style>` に貼り付け。外部読み込みはしない)。
2. 色・余白は `var(--crm-*)` で参照し、直書きしない。
3. アイコンは SVG をインライン埋め込みして `color` で着色する。
4. 新規モック作成時は、色 → タイポ → レイアウトの順に各 md のルールを確認する。

```html
<div class="crm-card" style="color: var(--crm-ink)">
  <span style="color: var(--crm-primary)"><!-- icons/24/stroke/customer.svg --></span>
  <h3>顧客</h3>
</div>
```

## 既存資産との関係
- 色の基準値は `docs/home/` と `docs/dashboard/mock/` のモックで使用済みの変数(`--pri` `--ink` `--bg` `--line` ほか)に合わせている。これらのモックは参照のみで変更していない。
- 既存モックを本システムへ移行するかは別 Issue で扱う(本 PR のスコープ外)。

## 制約・注意
- HIGH 領域(実環境適用・権限・本番展開)には触れない。
- 追加・変更時は該当 md の表を更新し、SVG は外部参照を含めない。
