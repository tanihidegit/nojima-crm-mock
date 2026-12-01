# 標準ビュー・列書式の sandbox 適用手順（要PO承認の手順・文書のみ）

> [!CAUTION]
> **本書は文書化のみ。本タスクでは実行していない。** sandbox（SharePoint サイト）の設定変更を伴うため、下記「承認ゲート」が揃うまで誰も実行しない。実行は sandbox 所有者（資格情報必須）が行う。
> 禁止（再掲）: 旧デモ（`nojima-crm-mock`）への適用、実顧客データ、権限・資格情報の変更、承認前の実通信。

- **背景**: PO決定 2026-11-22 で標準のリストWebパーツ版を MVP とした。標準Webパーツ版の「ビュー」（顧客別物件 / 顧客別工事履歴 / 進行中の工事 ほか）と列書式は、`tools/views_gen`（#45）が生成した定義 `provisioning/views/` が出典。
- **事実**: 定義は全て `status: unverified`（どの SharePoint テナントにも適用・照合されていない）。`tools/views_gen/README.md` のとおり、適用（apply）コードは無く、適用は別PRと PO 承認が前提。未確認の挙動: CAML の順序/妥当性、URL フィルター（`FilterField1`/`FilterValue1`）、Title 列への書式、リストビューしきい値、Or 条件のインデックス利用、1 ビュー 12 ルックアップ制限、列書式 JSON スキーマ完全準拠。
- **注意**: 公開済みページの Webパーツが使っているビューは、既に手作業で作られている可能性がある（作成経緯は未確認）。適用前に既存ビューの名前・内容を確認し、**同名ビューを上書きしない**。

## 承認ゲート（全て必要）

1. PO の明示承認（Issue #22 または #60 のコメントに「ビュー/列書式を sandbox に適用してよい」旨と対象リスト・ビュー名）。
2. 実行者は sandbox 所有者 1 名。対象は `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` のみ。
3. 適用前の状態記録（既存ビュー名・件数・更新日時）。変更前のスクリーンショットまたはビュー一覧エクスポート。
4. 定義の整合確認（オフライン、ネットワーク不要）が通っている。
5. ロールバック手順の合意（下記）。

## 手順（承認後に実施する想定）

### 1. 事前（オフライン・リポジトリ側）
```sh
python -I tools/views_gen/generate.py --check   # コミット済み出力と再生成の一致を確認（exit 0）
python -I tools/views_gen/validate.py           # 出力のスキーマ検証
python -I tools/views_gen/tests/test_views_gen.py
```
- `provisioning/views/views.json` の `schemaSha256` / `specSha256` を承認コメントに転記する（承認対象の版を固定するため）。
- リンク URL パラメータ（`--pattern NAME=TEMPLATE`、`{web}/` 始まりの相対パス）を使う場合は、PO が値を承認してから生成する。絶対 URL・テナントホストは生成器が拒否する。

### 2. 適用方式の選択（PO決定が必要）
| 方式 | 内容 | 注意 |
|---|---|---|
| A. 手動UI（推奨） | sandbox 所有者が、`views.json` の定義（列・フィルター・並び順）を見ながら、リストの「ビューの作成」と「列の書式設定」で 1 件ずつ作成。列書式は `provisioning/views/column_formatting/*.json` を貼り付け | 最小権限で完結。件数が少ない（Properties 2・WorkHistory 5 ほか）。誤適用の影響範囲が小さい |
| B. PnP 経由 | 適用スクリプトを別PRで作成し、PO 承認後に sandbox 所有者が対話サインインで実行 | 本リポジトリに適用コードは無い（新規実装が必要で HIGH 領域）。同意・資格情報は [ACCESS_CHECKLIST.md](../realclient/ACCESS_CHECKLIST.md) の段階Aに従い、未達なら A |

### 3. 適用順序（方式 A の例）
1. `Properties`: 「顧客別物件」→ 必要なら「物件別…」系ビュー。
2. `WorkHistory`: 「顧客別工事履歴」→「進行中の工事」。
3. `CustomersV1`: 「顧客検索」（`DedupState = 通常`）を必要に応じて。
4. 列書式: `Properties.Customer` / `Properties.PropertyId` / `WorkHistory.Customer` / `CustomersV1.Title`。**Title 列への書式は未確認**のため、まず 1 リストで確認する。
- 1 ビューごとに、既定ビューを変えない・既存ビューを上書きしない。
5. 追加の列書式（Choice 列のバッジ表示。未適用・要PO承認。`views.json` には含まれない別管理）: [`tools/views/formatters/`](../../tools/views/formatters/README.md)
   - `customer_status.json` → `CustomersV1.CustomerStatus` / `work_status.json` → `WorkHistory.WorkStatus` / `opportunity_phase.json` → `WorkHistory.OpportunityPhase`
   - 検証（オフライン）: `python -I tools/views/tests/test_formatters.py`。実機表示は未確認のため、1 リストで確認してから他へ。

### 3.1 工事履歴（WorkHistory）ビュー整理・リンク化・ボード改称仕様（オーナー承認 Item #50 / Item #53）

sandbox 検証環境の「工事履歴（`WorkHistory`）」リストにおけるオーナー確定仕様は以下のとおり（`provisioning/schema/lists.json`・`provisioning/views/`・`tools/views_gen/` 側の生成物／コード追従は別 PR・HIGH 領域で実施する）。

1. **ID 表示の 1 本化（案A・非破壊）**:
   - 全 4 ビュー（`すべてのアイテム`・`顧客別工事履歴`・`進行中の工事`・`進捗管理ボード`）で `工事履歴ID`（`WorkId`）列を非表示とし、画面上の表示 ID を `物件ID(文字列)`（`PropertyCode`）に 1 本化する。
   - `工事履歴ID`（`WorkId`）列自体は削除せず、必須・固有の値（一意）のシステムキーとして裏側に保持する（同一物件への複数回工事登録を壊さない設計）。
2. **`物件ID(文字列)`（`PropertyCode`）の物件詳細リンク化**:
   - 列書式設定 JSON により、`物件ID(文字列)` クリックで「物件」リストの対象詳細ページ（`DispForm.aspx?ID=[$Property.lookupId]`、Lookup 未設定等のフォールバックは `FilterField1=PropertyId&FilterValue1=@currentField`）へ直接遷移させる（既存の `顧客ID(文字列)` リンクと同一構造）。
   - `進行中の工事` ビューにも `物件`（`Property`）列を含め、`[$Property.lookupId]` による直遷移を有効化する。
3. **ボードビュー名の改称とカード表面リンク化**:
   - ボードビュー名を `工事状況別ボード` から **`進捗管理ボード`** へ改称する（レーン軸は引き続き `工事状況` 8 段階のまま）。
   - `進捗管理ボード` はビュー書式設定 JSON により、カード表面からも `物件ID(文字列)`・`顧客ID(文字列)` をクリック遷移可能とし、`工事履歴ID`（`WorkId`）はカード上も非表示とする。

### 4. 適用後の確認
- [STANDARD_WEBPART_KARTE_QA.md](STANDARD_WEBPART_KARTE_QA.md) の C 章（ビューの挙動）と G 章（フィルター/検索の運用）を実施し、結果を Issue #60 に記録。
- 件数・更新日時が、データ側（行）では変わっていないこと（ビュー設定は行を変更しない）。
- しきい値・CAML・URL フィルターなど README 記載の未確認事項のうち、実機で確認できたものを記録（確認できなかったものは未確認のまま）。

### 5. ロールバック
- 追加したビューのみを削除（既定ビュー・既存ビューは触らない）。列書式は列の設定から書式を空に戻す。
- 削除操作も PO の承認範囲内に限る。データ（行）は変更・削除しない。

## 停止条件
- 想定外のサイト・旧デモが表示された、実顧客データらしき値が見えた、権限昇格や管理者同意を求められた場合は、直ちに停止して PO に報告。
