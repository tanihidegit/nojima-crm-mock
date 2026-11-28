# 野島建設 CRM アイコンセット

26 個の自作 SVG アイコン。**ライセンス: CC0 相当(自作・商用可・帰属表示不要)**。外部アイコンセット・CDN・画像は一切使っていない。

## ファイル構成
```
icons/
  24/stroke/<name>.svg   24px 線画
  24/fill/<name>.svg     24px 塗り(面を currentColor 20% で塗る)
  48/stroke/<name>.svg   48px 線画
  48/fill/<name>.svg     48px 塗り
```
合計 26 × 4 = 104 ファイル。

## 仕様
- `viewBox="0 0 24 24"` 固定。24 / 48 は `width`・`height` だけが違う(CSS で任意サイズに拡縮可)。
- 色は `currentColor`。親要素の `color: var(--crm-primary)` などで着色する(ダークモード対応は色トークン側で行う)。
- 線: `stroke-width="1.75"`、`round` cap / join。24px で 1.75、48px 表示でも相似拡大(太さも 2 倍)。
- fill 版は閉じた図形だけを `currentColor` 20% で塗り、輪郭線は stroke 版と同じ。
- 各 SVG に `role="img"` / `aria-label` / `<title>` を持つ。装飾目的で使うときは `<img alt="" aria-hidden="true">`。

## 使い方
`currentColor` を効かせるには SVG を **インライン**で埋め込む(`<img src>` だと黒固定)。
```html
<span style="color: var(--crm-primary)">
  <!-- icons/24/stroke/customer.svg の中身を貼る -->
</span>
```
`<img>` で使う場合は色が `currentColor` = 黒になるので、ライトテーマの単色表示用途に限る。

## 一覧(左: stroke / 中: fill)
| stroke | fill | name | 用途 |
|---|---|---|---|
| ![aftercare](icons/24/stroke/aftercare.svg) | ![aftercare](icons/24/fill/aftercare.svg) | `aftercare` | アフター |
| ![building](icons/24/stroke/building.svg) | ![building](icons/24/fill/building.svg) | `building` | ビル |
| ![calendar](icons/24/stroke/calendar.svg) | ![calendar](icons/24/fill/calendar.svg) | `calendar` | 予定 |
| ![chart](icons/24/stroke/chart.svg) | ![chart](icons/24/fill/chart.svg) | `chart` | グラフ |
| ![check](icons/24/stroke/check.svg) | ![check](icons/24/fill/check.svg) | `check` | 完了 |
| ![construction](icons/24/stroke/construction.svg) | ![construction](icons/24/fill/construction.svg) | `construction` | 工事 |
| ![contract](icons/24/stroke/contract.svg) | ![contract](icons/24/fill/contract.svg) | `contract` | 契約 |
| ![customer](icons/24/stroke/customer.svg) | ![customer](icons/24/fill/customer.svg) | `customer` | 顧客 |
| ![dashboard](icons/24/stroke/dashboard.svg) | ![dashboard](icons/24/fill/dashboard.svg) | `dashboard` | ダッシュボード |
| ![deal](icons/24/stroke/deal.svg) | ![deal](icons/24/fill/deal.svg) | `deal` | 商談 |
| ![document](icons/24/stroke/document.svg) | ![document](icons/24/fill/document.svg) | `document` | 書類 |
| ![filter](icons/24/stroke/filter.svg) | ![filter](icons/24/fill/filter.svg) | `filter` | 絞り込み |
| ![home](icons/24/stroke/home.svg) | ![home](icons/24/fill/home.svg) | `home` | ホーム |
| ![mail](icons/24/stroke/mail.svg) | ![mail](icons/24/fill/mail.svg) | `mail` | メール |
| ![map-pin](icons/24/stroke/map-pin.svg) | ![map-pin](icons/24/fill/map-pin.svg) | `map-pin` | 現場・住所 |
| ![money](icons/24/stroke/money.svg) | ![money](icons/24/fill/money.svg) | `money` | 金額 |
| ![notification](icons/24/stroke/notification.svg) | ![notification](icons/24/fill/notification.svg) | `notification` | 通知 |
| ![phone](icons/24/stroke/phone.svg) | ![phone](icons/24/fill/phone.svg) | `phone` | 電話 |
| ![plus](icons/24/stroke/plus.svg) | ![plus](icons/24/fill/plus.svg) | `plus` | 追加 |
| ![property](icons/24/stroke/property.svg) | ![property](icons/24/fill/property.svg) | `property` | 物件 |
| ![role](icons/24/stroke/role.svg) | ![role](icons/24/fill/role.svg) | `role` | ロール |
| ![search](icons/24/stroke/search.svg) | ![search](icons/24/fill/search.svg) | `search` | 検索 |
| ![settings](icons/24/stroke/settings.svg) | ![settings](icons/24/fill/settings.svg) | `settings` | 設定 |
| ![task](icons/24/stroke/task.svg) | ![task](icons/24/fill/task.svg) | `task` | タスク |
| ![tool](icons/24/stroke/tool.svg) | ![tool](icons/24/fill/tool.svg) | `tool` | 工具 |
| ![warning](icons/24/stroke/warning.svg) | ![warning](icons/24/fill/warning.svg) | `warning` | 警告 |

## 業務ドメインとの対応
| ドメイン | アイコン |
|---|---|
| 顧客 | `customer` |
| 物件 | `property` |
| 商談 | `deal` |
| 契約 | `contract` |
| 工事 | `construction` / `tool` / `building` |
| アフター | `aftercare` |
| 横断 | `search` `notification` `settings` `role` `filter` `plus` `check` `warning` |

## 追加ルール
- 24px グリッド・余白 2px(描画領域 3〜21)・stroke 1.75 を守る。
- 追加したら本表に行を足し、4 ファイル(24/48 × stroke/fill)を揃える。
