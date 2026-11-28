# 野島建設 CRM カラーパレット

> docs のみ・LOW。既存モック(`docs/home/`, `docs/dashboard/mock/`)で使われている Fluent 系の値(`--pri:#0078d4` `--ink:#323130` `--bg:#faf9f8` 等)を正とし、そこに建設業向けアクセントとダークモード値を追加した。モックは参照のみで変更していない。
> CSS 変数は [`crm-tokens.css`](./crm-tokens.css)。コントラスト比は WCAG 2.x の相対輝度式で算出した実測値。

## 1. ライトモード

### Primary / Accent
| トークン | 値 | 用途 |
|---|---|---|
| `--crm-primary` | `#0078d4` | 主要ボタン・リンク・選択状態 |
| `--crm-primary-dark` | `#005a9e` | hover / pressed、ヒーロー背景の濃色側 |
| `--crm-primary-tint` | `#e1ecf7` | 選択行・情報バッジ背景 |
| `--crm-accent` | `#b45309` | 安全オレンジ。注意喚起・工事系の強調 |
| `--crm-accent-tint` | `#fff4ce` | 注意バッジ背景 |

### Neutral
| トークン | 値 | 用途 |
|---|---|---|
| `--crm-ink` | `#323130` | 本文 |
| `--crm-sub` | `#605e5c` | 補助テキスト |
| `--crm-line` | `#e1dfdd` | 区切り線・カード枠 |
| `--crm-bg` | `#faf9f8` | ページ背景 |
| `--crm-card` | `#ffffff` | カード背景 |
| `--crm-muted` | `#edebe9` | 無効・スケルトン |

### Semantic
| 意味 | 文字 | 背景 | 単色(アイコン/ボタン) |
|---|---|---|---|
| 成功 | `--crm-ok-text` `#0b4d1a` | `--crm-ok-bg` `#dff3e3` | `--crm-ok` `#107c10` |
| 警告 | `--crm-warn-text` `#5c4300` | `--crm-warn-bg` `#fff4ce` | `--crm-accent` `#b45309` |
| エラー | `--crm-danger` `#a4262c` | `--crm-danger-bg` `#fde7e9` | `--crm-danger` `#a4262c` |
| 情報 | `--crm-info-text` `#0b3c6f` | `--crm-info-bg` `#e1ecf7` | `--crm-primary` `#0078d4` |

## 2. ダークモード
`prefers-color-scheme: dark`、または `<html data-theme="dark">` で切り替わる(`data-theme="light"` で強制ライト)。

| トークン | ライト | ダーク |
|---|---|---|
| `--crm-primary` | `#0078d4` | `#479ef5` |
| `--crm-primary-dark` | `#005a9e` | `#62abf5` |
| `--crm-primary-tint` | `#e1ecf7` | `#0b2a4a` |
| `--crm-accent` / `-tint` | `#b45309` / `#fff4ce` | `#ffd335` / `#3b2f00` |
| `--crm-ink` | `#323130` | `#f3f2f1` |
| `--crm-sub` | `#605e5c` | `#c8c6c4` |
| `--crm-line` | `#e1dfdd` | `#484644` |
| `--crm-bg` | `#faf9f8` | `#1b1a19` |
| `--crm-card` | `#ffffff` | `#292827` |
| `--crm-muted` | `#edebe9` | `#3b3a39` |
| `--crm-ok-text` / `-bg` | `#0b4d1a` / `#dff3e3` | `#6ccb5f` / `#0b2e10` |
| `--crm-warn-text` / `-bg` | `#5c4300` / `#fff4ce` | `#ffd335` / `#3b2f00` |
| `--crm-danger` / `-bg` | `#a4262c` / `#fde7e9` | `#ff99a4` / `#3d0f12` |
| `--crm-info-text` / `-bg` | `#0b3c6f` / `#e1ecf7` | `#479ef5` / `#0b2a4a` |

## 3. WCAG AA コントラスト対応表
基準: 通常テキスト 4.5:1 以上、大きい文字(18px 太字 / 24px 以上)・UI 部品の境界 3:1 以上。

### ライト
| 前景 | 背景 | 比 | 判定 |
|---|---|---|---|
| ink `#323130` | card `#ffffff` | 12.98 | AA/AAA |
| ink `#323130` | bg `#faf9f8` | 12.35 | AA/AAA |
| sub `#605e5c` | card `#ffffff` | 6.46 | AA |
| sub `#605e5c` | bg `#faf9f8` | 6.14 | AA |
| 白 `#ffffff` | primary `#0078d4` | 4.53 | AA(ぎりぎり。小さい文字のボタンは primary-dark 推奨) |
| 白 `#ffffff` | primary-dark `#005a9e` | 7.10 | AA/AAA |
| primary `#0078d4` | card `#ffffff` | 4.53 | AA(リンク文字) |
| 白 `#ffffff` | accent `#b45309` | 5.02 | AA |
| ok-text `#0b4d1a` | ok-bg `#dff3e3` | 8.64 | AA/AAA |
| warn-text `#5c4300` | warn-bg `#fff4ce` | 8.45 | AA/AAA |
| danger `#a4262c` | danger-bg `#fde7e9` | 6.15 | AA |
| info-text `#0b3c6f` | info-bg `#e1ecf7` | 9.28 | AA/AAA |
| 白 `#ffffff` | danger `#a4262c` | 7.26 | AA/AAA |
| 白 `#ffffff` | ok `#107c10` | 5.37 | AA |
| 枠 `#8a8886` | card `#ffffff` | 3.53 | UI 境界 3:1 を満たす(本文不可) |

**NG 例**: 明るいオレンジ `#d97706` を白地の文字に使うと 3.19 で不合格。`--crm-line` `#e1dfdd` は装飾の区切り線専用で、入力欄の枠など必須の境界には `#8a8886` を使う。

### ダーク
| 前景 | 背景 | 比 | 判定 |
|---|---|---|---|
| ink `#f3f2f1` | bg `#1b1a19` | 15.54 | AA/AAA |
| ink `#f3f2f1` | card `#292827` | 13.16 | AA/AAA |
| sub `#c8c6c4` | bg `#1b1a19` | 10.20 | AA/AAA |
| sub `#c8c6c4` | card `#292827` | 8.64 | AA/AAA |
| primary `#479ef5` | bg `#1b1a19` | 6.19 | AA |
| primary `#479ef5` | card `#292827` | 5.24 | AA |
| accent `#ffd335` | card `#292827` | 10.25 | AA/AAA |
| ok `#6ccb5f` | ok-bg `#0b2e10` | 7.32 | AA/AAA |
| warn `#ffd335` | warn-bg `#3b2f00` | 9.18 | AA/AAA |
| danger `#ff99a4` | danger-bg `#3d0f12` | 8.11 | AA/AAA |
| info `#479ef5` | info-bg `#0b2a4a` | 5.18 | AA |
| 枠 `#8a8886` | bg `#1b1a19` | 4.92 | UI 境界 OK |

**注意**: ダークの `--crm-line` `#484644` は背景比 1.85 で装飾専用。操作可能な部品の枠には `#8a8886` を使うこと。

## 4. 運用ルール
- 色だけで状態を伝えない。必ずアイコン・テキストを併記する(例: 警告 = `warning` アイコン + 「要確認」)。
- 色を直書きせず `var(--crm-*)` を使う。新しい色は本書に比を付けて追記してから使う。
- 値を変えたらコントラスト表も更新する。
