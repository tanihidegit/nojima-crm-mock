# 列書式 JSON（Choice 列のバッジ表示）

> [!CAUTION]
> **SharePoint には適用していない（実機未適用・要PO承認）。** 適用は [VIEWS_APPLY_PROCEDURE_PO_APPROVAL.md](../../../docs/qa/VIEWS_APPLY_PROCEDURE_PO_APPROVAL.md) の承認ゲートが揃うまで誰も実行しない。本ディレクトリは表示設定の下書きで、`provisioning/schema/lists.json`・`provisioning/views/views.json`（ビュー定義）は変更していない。

## 目的
Choice 列の値を、背景色＋テキストのバッジで見分けやすくする（アイコンなし。色だけに頼らず値のテキストを必ず表示する）。

| ファイル | 対象列 | 配色 |
|---|---|---|
| `customer_status.json` | `CustomersV1.CustomerStatus` | 見込み=青 / 商談中=橙 / OB=緑 / 小口のみ=灰 |
| `work_status.json` | `WorkHistory.WorkStatus` | 着工前4フェーズ(図面確定〜発注会完了)=灰 / 施工中3フェーズ(着工〜大工完了)=橙 / 引き渡し=緑 |
| `opportunity_phase.json` | `WorkHistory.OpportunityPhase`（PR #101 で追加した列） | 見込み(薄青)→提案中(青)→商談中(橙)→成約(濃緑・白文字)→失注(灰) の段階色 |

未知の値（将来の選択肢追加）は灰（`#E7E7E7` / `#333333`）で表示する。選択肢は `provisioning/schema/lists.json` と一致することをテストで確認している。

## スキーマのバージョン
`$schema` は `https://developer.microsoft.com/json-schemas/sp/v2/column-formatting.schema.json`（モダン列書式 v2）。`txtContent` は `@currentField`、色は `=if(@currentField == '値', '#色', …)` の入れ子。**実機での表示は未確認**（既存の列書式と同じ `unverified` 扱い）。

## 配色（WCAG AA、コントラスト比 4.5:1 以上）
テストが各背景/文字の組を計算して確認する。

| 色 | 背景 | 文字 |
|---|---|---|
| 青 | `#DCEBFA` | `#0A3D73` |
| 橙 | `#FDE7C8` | `#6B3300` |
| 緑 | `#DAF0DC` | `#0B4A1A` |
| 灰 | `#E7E7E7` | `#333333` |
| 薄青(提案中) | `#BBD6F2` | `#0A3D73` |
| 濃緑(成約) | `#1E7B34` | `#FFFFFF` |

## JSON Schema での検証
- 公式スキーマ全体は取得・同梱していない（ネットワーク不要・標準ライブラリのみのCI方針）。代わりに本書式が使う要素だけを検証する部分集合 `column-formatting.subset.schema.json` を置き、テストが標準ライブラリの簡易検証器で適合を確認する。
- 公式スキーマでの検証（手元で任意に実施する場合）: `jsonschema` と公式スキーマを取得し検証する。**これは未実施。**

```sh
python -I tools/views/tests/test_formatters.py   # 書式のスキーマ適合・WCAG AA・選択肢一致・ビュー名衝突なし
```

## 適用（未実施）
手動UI（列の設定 →「列の書式設定」→ 詳細モードに JSON を貼り付け）を想定。1 リストで確認してから他へ。ロールバックは列の書式を空に戻す。
