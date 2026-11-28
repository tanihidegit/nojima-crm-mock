# 野島建設 CRM レイアウトシステム

## 1. 8px ベースライン
すべての余白・高さ・アイコン枠は **8px の倍数**(例外: 4px = 密な内側余白)。

| トークン | 値 | 用途 |
|---|---|---|
| `--crm-space-1` | 4px | アイコンとラベルの間 |
| `--crm-space-2` | 8px | バッジ内側、密な要素間 |
| `--crm-space-3` | 12px | 入力欄の内側 |
| `--crm-space-4` | 16px | カード内側・要素間の標準 |
| `--crm-space-5` | 24px | カード間(ギャップ) |
| `--crm-space-6` | 32px | セクション間 |
| `--crm-space-8` | 48px | ヒーロー上下余白 |

- タップ領域は最小 **44×44px**(モバイル)。アイコンボタンは 24px アイコン + 余白 10px。
- 行の高さ: テーブル 40px、リスト 48px、ボタン 32px(PC)/ 44px(モバイル)。

## 2. カード
| 項目 | 値 |
|---|---|
| 背景 / 枠 | `--crm-card` / 1px `--crm-line` |
| radius | 8px(`--crm-radius-md`)。小部品 4px、モーダル・ヒーロー 12px、バッジ pill |
| 内側余白 | 16px(モバイル 12px) |
| 影 | `--crm-shadow-card` |
| ギャップ | 16px(モバイル)/ 24px(PC) |

```css
.crm-card { background: var(--crm-card); border: 1px solid var(--crm-line);
  border-radius: var(--crm-radius-md); padding: var(--crm-space-4); box-shadow: var(--crm-shadow-card); }
```

## 3. グリッド
- 12 カラム、gutter 24px(768 未満は 16px)、コンテンツ最大幅 1280px、左右マージン 16px(PC は 24px)。
- カードは 12 カラム内で 3 / 4 / 6 / 12 カラムを使う(KPI = 3、リスト = 6、全幅 = 12)。

## 4. レスポンシブ breakpoint
| 幅 | 名称 | 列 | 方針 |
|---|---|---|---|
| 〜374px | xs | 1 | 例外的に狭い端末。横スクロールを作らない |
| **375px〜** | sm(モバイル) | 4 | 1 カラム縦積み。ナビはボトムタブ、KPI は 2 列 |
| **768px〜** | md(タブレット) | 8 | 2 カラム。サイドナビは折りたたみ |
| **1024px〜** | lg(PC) | 12 | 3〜4 カラム。サイドナビ常時表示 |
| **1440px〜** | xl(ワイド) | 12 | コンテンツ最大幅 1280px を中央寄せ。余白が増えるだけでカード数は増やさない |

```css
@media (min-width: 768px)  { /* md */ }
@media (min-width: 1024px) { /* lg */ }
@media (min-width: 1440px) { /* xl */ }
```
mobile-first で書く(基準は 375px)。

## 5. 参照
- 既存モック: `docs/home/mocks/`, `docs/dashboard/mock/`(参照のみ。本書は新規モックの基準で、既存モックは変更しない)
- 色: [CRM_COLOR_PALETTE.md](./CRM_COLOR_PALETTE.md) / 文字: [CRM_TYPOGRAPHY.md](./CRM_TYPOGRAPHY.md)
