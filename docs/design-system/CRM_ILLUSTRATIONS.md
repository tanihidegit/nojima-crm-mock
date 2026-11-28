# 野島建設 CRM イラストレーション

すべて自作の SVG(CC0 相当・商用可)。外部画像・CDN・フォント非依存。色は [CRM_COLOR_PALETTE.md](./CRM_COLOR_PALETTE.md) のライトモード値をそのまま使用している。

| ファイル | サイズ | 用途 |
|---|---|---|
| `illustrations/hero-construction.svg` | 1200×320 | ホーム v3 のヒーロー背景 |
| `illustrations/empty-no-data.svg` | 240×180 | Empty state: データなし |
| `illustrations/empty-no-results.svg` | 240×180 | Empty state: 検索結果なし |
| `illustrations/empty-error.svg` | 240×180 | Empty state: エラー |

## ヒーロー背景
![hero](illustrations/hero-construction.svg)

- モチーフ: ビル群・住宅の屋根(切妻)・クレーン・ハンマーのシルエットを、`#005a9e → #0078d4` のグラデーション上に白の透過(12〜35%)で重ねた抽象表現。
- 上に載せる文字は白(`#ffffff`)で、グラデーション全域で 4.5:1 以上(最小 `#0078d4` 上で 4.53)。見出しは 24px 以上の太字で使うこと。
- 使い方: `background: url(illustrations/hero-construction.svg) center / cover;` もしくは `<img alt="" aria-hidden="true">`(装飾扱い)。
- 高さ 320px 基準。モバイルは `cover` で左右が切れてよい(重要な情報は図に含めない)。

## Empty state(3 種)
| データなし | 検索結果なし | エラー |
|---|---|---|
| ![no-data](illustrations/empty-no-data.svg) | ![no-results](illustrations/empty-no-results.svg) | ![error](illustrations/empty-error.svg) |

| 状態 | 表示文言(例) | 主操作 |
|---|---|---|
| データなし | 「まだ顧客がありません」 | 「顧客を追加」(primary ボタン) |
| 検索結果なし | 「条件に一致する案件がありません」 | 「条件をクリア」 |
| エラー | 「読み込めませんでした。時間をおいて再度お試しください」 | 「再読み込み」 |

- イラストの下に見出し(h3 / 16px)・説明(body / `--crm-sub`)・主操作の順に縦中央揃え。余白は 16px。
- 色だけでなく形でも区別している(＋ / 虫眼鏡と × / 警告三角)。画像の代替テキストは SVG の `aria-label`、装飾扱いのときは `alt=""` にして、文言で状態を伝える。
- ダークモードでは白カード部分が浮くため、背景が `--crm-bg` のときは `filter: brightness(.9)` を推奨(必須ではない)。

## 追加ルール
- パレットの色トークン値のみ使用。ラスター画像・外部参照(`href` / `url()`)を含めない。
- 上記表に追記する。
