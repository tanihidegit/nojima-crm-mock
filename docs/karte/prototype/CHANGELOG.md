# CHANGELOG（カルテ v2 ローカル動作プロトタイプ）

## v0.4

右ペインを「工事 + 活動（ActivityLogs）」の統合タイムラインに拡張。vanilla JS のみ・外部CDN/通信なし。既存機能（検索・選択解除・URL params・CSVエクスポート・ショートカット）は維持。

| 区分 | 追加内容 |
|---|---|
| 統合タイムライン | 見出しを「工事・活動タイムライン」に変更。工事（着工日）と活動（ActivityDateTime）を **日付降順（最新が上）** で一本化（v0.3 の着工日昇順から変更）。年見出しも降順 |
| 活動カード | 種別でアイコン・色分け: 訪問=緑 / 電話=青 / メール=水色 / 商談=オレンジ / 契約=紫（その他=グレー）。タイトル・要約・成果・ActivityId・工事ID・担当・所要分・次アクションを表示 |
| タブ | 全て / 工事のみ / 活動のみ（件数バッジ付き）。`?tab=work` `?tab=act` でも指定可（`history.replaceState` でURLに反映） |
| 時刻表示 | 基準日から30日以内の活動は `M/D HH:MM`、それ以前は `YYYY-MM-DD` |
| 次アクション予定 | `NextActionDate >= 基準日` の活動を近い順にタイムライン上部へ黄枠でハイライト（「本日」「あと◯日」）。「工事のみ」タブでは非表示 |
| データ | `data/activity_logs.json`（`provisioning/sample/activity_logs.csv` が SSOT・架空30件・CSV行順に `ACT0001..` を採番）。HTML 内 `id="karte-activity"` に埋め込み |
| 同期ツール | `tools/sync_from_sample.py` が ActivityLogs にも対応（`--check` も埋め込みを含め検証） |
| テスト | `tests/test_activity_timeline.py` 新規15件（日付降順・工事と活動の混在ソート・タブ絞込・次アクション抽出・30日以内の時刻表示・SSOT一致）。既存の `test_timeline.py` は見出し文言の追従と、node へのデータ受け渡しを argv→stdin に変更（HTML 拡大で Windows のコマンドライン長上限を超えるため） |
| スクリーンショット | `screenshots/karte_v2_activity_C1001_1366.png`（`?customer=C1001&asof=2026-11-27`） |

### 変更しないもの
- `provisioning/sample` は無変更（読み取りのみ）。編集機能・実機接続・外部通信なし。Issue #95 新列は引き続き破線表示のみ。

## v0.3

顧客履歴（新築→数年後リフォーム等）を一目で追えるよう、右ペインの「工事履歴タイムライン」を強化。vanilla JS のみ・外部CDN/通信なし。

| 区分 | 追加内容 |
|---|---|
| タイムライン | 着工日昇順の縦タイムライン（年見出し＋ドット）。各カードに 工事名・WorkType・WorkStatus・着工〜完工(年月)・WorkId/物件/担当。色: 完成=緑／施工中=オレンジ／計画=グレー |
| 経過年数バッジ | 完工日基準で「6年前」「1年前」「4か月前」「今月完成」、施工中=「施工中」、計画=「着工予定」。基準日は実日付（`?asof=YYYY-MM-DD` で固定可） |
| 期間サマリー | タイムライン上部に 取引開始(最古の着工)・最新(最新の完工日)・期間・工事件数とステータス内訳 |
| 補足ダミー | `data/timeline_extra.json`（架空6件: C1001 に2020新築→2025リフォーム、C1003 に2004/2015/施工中、C1004 に新築）。HTML 内 `id="karte-timeline-extra"` に埋め込み、カードに「タイムライン用補足ダミー」表示。`provisioning/sample` と既存 `data/*.json` は無変更 |
| テスト | `tests/test_timeline.py` 新規17件（時系列ソート、経過年数・月数計算、ラベル、サマリー、補足データ整合）。既存18件は維持 |
| スクリーンショット | `screenshots/karte_v2_timeline_C1001_1366.png`（`?customer=C1001&asof=2026-11-27`） |

### 変更しないもの
- Issue #95 新列は引き続き表示のみ（破線）。編集機能・実機接続なし。

## v0.2

`karte_v2_local.html` を「より実使用に近い操作」へ拡張。既存機能（検索・↑↓切替・Esc解除・詳細/タイムライン/物件の連動・#95新列の破線表示）は維持。vanilla JS のみ・外部CDN/通信なし・データ変更なし。

| 区分 | 追加内容 |
|---|---|
| URLパラメータ | `?customer=C1003` で初期選択、`?filter=status:OB` で初期絞り込み（キー: `status` `rep` `area` `type`、`,` 区切り。同一キーはOR・異キーはAND・未知キーは無視）。選択/絞り込みの変更は `history.replaceState` でURLに反映 |
| 検索履歴 | Enter/確定した検索語を localStorage に最大10件保存（重複は先頭へ移動）。チップのクリックで再検索、「履歴削除」で消去。localStorage 不可でも動作 |
| エクスポート | 「選択顧客をCSV」＝顧客詳細＋工事履歴（工事1件=1行・着工昇順）、「全顧客をCSV」、一括選択時は「選択群をCSV」。UTF-8 BOM付き（Excel対応）。`=` `+` `-` `@` 始まりは `'` を前置（CSVインジェクション対策）。ダウンロード後に先頭行をプレビュー表示 |
| ショートカット | `/` 検索へフォーカス、`Ctrl+K` コマンドパレット（将来用プレースホルダー）、`Shift+?` ヘルプ。`Esc` はダイアログ→選択解除の順 |
| 一括操作 | `Ctrl/⌘+クリック` で追加・解除、`Shift+クリック` で範囲選択。件数とステータス別内訳のサマリーを表示（表示のみ・編集機能なし） |
| モバイル | ピンチズーム許可（`touch-action: pan-x pan-y pinch-zoom`）、詳細/タイムライン/物件上の左右スワイプで前後の顧客へ（ズーム中は無効）、768px/480px の追加ブレークポイント。375/768/1366px で横スクロールなしを確認 |
| テスト | `tests/test_data_integrity.py` に5件追加（13→18件）: フィルタ解釈、全顧客CSV、顧客詳細CSV、CSVクォート/式ガード、履歴上限・集計。純粋関数ブロック（`/*PURE-BEGIN*/…/*PURE-END*/`）を node で評価（node が無い環境では skip） |
| スクリーンショット | `screenshots/` に URLパラメータ / エクスポート / 一括選択 の3枚 |

### 変更しないもの
- Issue #95 の新列（OpportunityPhase / ContractStatus / AfterServiceStatus / LastContactNote）は引き続き**表示のみ**（破線・schema適用後に反映）。編集機能なし。
- 実機・SharePoint・Power Apps への接続なし。

## v0.1
- 顧客一覧＋検索＋選択解除、顧客詳細、工事履歴タイムライン（4段）、関連物件。架空30件を埋め込み、`data/*.json` との同期をテストで検証。
