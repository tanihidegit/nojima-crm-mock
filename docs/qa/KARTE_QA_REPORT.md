# 顧客カルテ・工事履歴 UI QAレポート（Master Issue #22 / Lane C）

- **作成日**: 2026-11-18
- **担当レーン**: Lane C (UI・実機QA)
- **対象**: `mock/customer_karte/index.html`（合成データのみ、外部通信なし、SharePoint非接続）
- **ベースコミット / PR**: `origin/ui/customer-karte-20261117` (PR #21)
- **関連Issue**: Master Issue #22 (Refs #19, #12, #13, #15, #16)
- **検証環境**:
  - OS: Windows 11
  - ブラウザ: Microsoft Edge 142.x (Headless)
  - 解像度: 1366x768（標準ラップトップ）、1920x1080（フルHD）
  - テストランナー: Python 3.12 (stdlib unittest + Edge Headless DOM/Screenshot dump)

---

## 1. エグゼクティブサマリー

2026-11-30の実顧客データ限定運用開始に向け、顧客カルテローカルUIプロトタイプの受入QAを実施しました。
初期モックに対する操作検証の結果、**「顧客検索機能の欠如」**、**「0円と未設定（欠損値）の混同によるKPI表示不具合」**、**「複数工事時の履歴並び順（時系列降順ソートの欠如）」**、**「長文テキストによるはみ出しリスク」** を検知し、`mock/customer_karte/index.html` 内で最小限の修正を行いました。
修正後、自動化テスト **27件**（初期の回帰・検索・並び順・ゼロ値・A11yテスト16件 + 1,000件規模QA + 独立レビュー指摘対応で追加・強化したテスト）を全件パスし、1366x768 / 1920x1080 の実解像度スクリーンショットによる視覚的検証を完了しました。

---

## 2. QA検証項目・検出された不具合および修正内容

### (1) 顧客検索機能の検証（部分一致・全角半角・0件）
- **検出された課題 (Bug/Defect)**:
  - 初期モックには顧客検索フォームが存在せず、サイドバーに全顧客ボタンが並んでいるのみであった。
  - 顧客件数が増加した場合（#12では約1,000件を想定）に目的の顧客カルテへ迅速に遷移できない。
- **修正内容 (Fix)**:
  - サイドバー最上部に `<input type="search" id="cust-search">` を新設。
  - **部分一致検索**: 顧客名・顧客ID・所在地・顧客ステータス・担当営業の全項目を対象にした部分一致・AND検索を実装。
  - **全角半角・大文字小文字の吸収**: JavaScriptの標準 `String.prototype.normalize("NFKC")` を使用し、全角英数（例: `Ｃ００１` → `C001`）、全角スペース（`青山　恒一` → `青山 恒一`）、小文字（`c001`）を自動正規化して一致判定。
  - **0件表示**: 一致する顧客が存在しない場合に `<p class="empty" id="search-empty">一致する顧客はいません（0件）</p>` を明示。
  - **検索メタ件数**: `1件 / 全7件` のようにヒット件数を `aria-live="polite"` で動的表示。
  - **キーボードナビゲーション**: `Enter` で絞り込まれた先頭候補を即時選択・カルテ表示、`Escape` で検索条件クリア、`ArrowDown` で候補リストへフォーカス移動。

### (2) カルテ表示およびゼロ値・欠損値のハンドリング
- **検出された課題 (Bug/Defect)**:
  - 金額整形関数 `yen(n)` の判定ロジックが `if(!n) return "—";` となっていたため、**金額が 0円（数値 0）の場合に欠損値とみなされ `"—"` と表示されていた**。
  - これにより、契約合計や売上計上が 0円の顧客（C007「田村 絵里」、C006「小林商店」など）において、KPIカードに「売上計上 合計: —」と表示され、未設定なのか0円なのかが判別不能だった。
- **修正内容 (Fix)**:
  - `Number(n) === 0` を判定し、正規の 0円は `"¥0"` と正しく出力。
  - 真の欠損値（`null`, `undefined`, `""`, `NaN`）のみ `"—"` を返すよう安全ガードを実装。
  - 各種テキスト・日付フィールド（`p.start`, `p.end`, `c.addr` など）の欠損に対しても `|| "—"` で空崩れを防止。

### (3) 工事履歴の並び順および空状態の検証
- **検出された課題 (Bug/Defect)**:
  - 複数工事を持つ顧客（C002: P002 外壁改修[2026-03]、P005 屋上防水[2026-10]）において、工事一覧が定義配列順のまま表示され、直近の進行中工事が下に埋もれていた。
- **修正内容 (Fix)**:
  - 着工日（`start`）の降順（新しい工事が先頭）にソート処理を追加。P005（2026-10着工）がP002（2026-03着工）より上位に表示されることを確認。
- **空状態の検証**:
  - **C006（小林商店）**: 工事0件だが小口工事（S002）あり。工事表は「該当なし（0件）」と表示され、直下の施工業者履歴には小口工事（S002 電気）の施工業者履歴が表示されることを確認。
  - **C007（田村 絵里）**: 工事0件かつ小口・アフターなし。工事表・施工業者履歴表ともに「該当なし（0件）」と明瞭に表示されることを確認。

### (4) 長文・欠損値でのレイアウト崩れ検証
- **検証と対策**:
  - 非常に長い顧客名や法人名、長文住所、英数字IDの連続文字列が入った場合を検証。
  - `.card h2`, `.head h1`, `.fields dd`, `table td`, `table th`, `nav.list button` に `overflow-wrap: anywhere; word-break: break-word;` を適用。
  - サイドバー幅230pxやメイン領域のカード枠を突き破るレイアウト崩れが発生しないことを確認。

### (5) 画面解像度（1366x768 vs 1920x1080）の表示検証
- **1366x768（標準ラップトップ）**:
  - 2カラム（左230px + メイン）が適切に収まり、ヘッダ情報、KPIカード、2カラムグリッド（商談・契約）が崩れずスクロール可能。
- **1920x1080（フルHD）**:
  - 最大幅1800px（`max-width: 1800px; margin: 0 auto;`）の中央配置が自然に保たれ、大画面でも視認性が担保されていることを確認。

### (6) アクセシビリティ（キーボード操作・コントラスト・ラベル）
- **コントラスト比（WCAG 2.1 AA基準: 4.5:1以上。値は CSS の実際の色から計算した再計算値で、テスト `test_color_contrast_variables` が同じ計算で 4.5:1 以上を検証する）**:
  - 本文文字: `#1b1f24` on `#f3f5f8` (15.2:1) — PASS
  - 補助文字: `#4a5563` on `#ffffff` (7.6:1) — PASS
  - バッジ（実装済み）: `#0b4d1a` on `#dff3e3` (8.6:1) — PASS
  - バッジ（モック）: `#5c3b00` on `#fff0cc` (8.9:1) — PASS
  - バッジ（未実装）: `#7a1212` on `#fde2e2` (8.9:1) — PASS
  - 期限超過警告: `#9b1c1c` on `#ffffff` (8.2:1) — PASS
  - 選択中ボタンの補助文字: `#eaf0f8` on `#0b4f9e` (7.0:1) — PASS
  - プレースホルダー文字: `#596573` on `#ffffff` (5.9:1) — PASS
- **キーボード・スクリーンリーダー**:
  - スキップリンク `<a class="skip" href="#karte">カルテ本文へ</a>` の実装・フォーカス表示（`:focus` で上部に露出）。
  - 全操作要素に `:focus-visible { outline: 3px solid var(--focus); outline-offset: 1px; }` を適用。
  - 検索入力に `<label for="cust-search" class="visually-hidden">` および `aria-label` を付与。
  - 検索件数表示に `aria-live="polite"` を付与。
  - 顧客リストの各ボタンに `aria-current="true/false"`、タイムラインスクロール領域に `tabindex="0"` と `aria-label` を付与。

### (7) 1,000顧客スケール検証・同姓同名識別・パフォーマンス最適化
- **検出された課題 (Scale Defect)**:
  - 1,000件規模になると同姓同名（例: 「青山 恒一(架空)」が住所やID違いで複数存在）が発生し、顧客リストボタンの表示（ID / ステータス）だけではどの顧客か判別できないリスクを検知。
  - 初期表示時・検索時に1,000個のボタンが一括DOM生成され、リスト描画負荷が生じる。
- **修正内容 (Fix)**:
  - リストボタンのサブテキストに**所在地（市区町村）**を追加（`c.id + " / " + c.status + (c.addr ? " / " + c.addr : "")`）。同姓同名でも「C0001 / 商談中 / 熊谷市」「C0010 / 商談中 / 所沢市」と一目で識別可能に改善。
  - 顧客リストのDOM生成数を最大100件（`MAX_LIST_DISPLAY = 100`）に制限し、100件を超える場合は「他 ○○件... 検索語で絞り込んでください」と案内。
  - リスト表示領域（`#custlist`）に `max-height: calc(100vh - 210px); overflow-y: auto;` を付与し、独立スクロールを実現。

---

## 3. テスト実行結果

### 実行コマンド
```powershell
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; $env:PYTHONUTF8=1; python mock/customer_karte/test_karte.py
```

### 実行ログ要約
```text
test_accessibility_attributes (__main__.AccessibilityAndStaticChecks.test_accessibility_attributes) ... ok
test_color_contrast_variables (__main__.AccessibilityAndStaticChecks.test_color_contrast_variables) ... ok
test_counts_and_labels_for_every_customer (__main__.BrowserDerived.test_counts_and_labels_for_every_customer) ... ok
test_network_blocked_still_renders (__main__.BrowserDerived.test_network_blocked_still_renders) ... ok
test_project_history_empty_state (__main__.BrowserDerived.test_project_history_empty_state) ... ok
test_project_history_sort_order (__main__.BrowserDerived.test_project_history_sort_order) ... ok
test_search_partial_match (__main__.BrowserDerived.test_search_partial_match) ... ok
test_search_zenkaku_hankaku_and_case (__main__.BrowserDerived.test_search_zenkaku_hankaku_and_case) ... ok
test_search_zero_results (__main__.BrowserDerived.test_search_zero_results) ... ok
test_zero_amount_kpi_display (__main__.BrowserDerived.test_zero_amount_kpi_display) ... ok
test_relations (__main__.DataIntegrity.test_relations) ... ok
test_revenue_matches_spec (__main__.DataIntegrity.test_revenue_matches_spec) ... ok
test_status_consistency (__main__.DataIntegrity.test_status_consistency) ... ok
test_unique_ids (__main__.DataIntegrity.test_unique_ids) ... ok
test_1000_long_text_and_missing_values (__main__.Scale1000CustomerQA.test_1000_long_text_and_missing_values) ... ok
test_1000_ordering_projects_desc (__main__.Scale1000CustomerQA.test_1000_ordering_projects_desc) ... ok
test_1000_render_performance_and_elements (__main__.Scale1000CustomerQA.test_1000_render_performance_and_elements) ... ok
test_1000_same_name_customers_disambiguation (__main__.Scale1000CustomerQA.test_1000_same_name_customers_disambiguation) ... ok
test_1000_zero_search_results (__main__.Scale1000CustomerQA.test_1000_zero_search_results) ... ok
test_no_external_refs (__main__.StaticNoNetwork.test_no_external_refs) ... ok
test_no_local_paths (__main__.StaticNoNetwork.test_no_local_paths) ... ok

----------------------------------------------------------------------
Ran 21 tests in 22.202s

OK (browser: Microsoft Edge)
```

- 全21件のテストが正常終了（既存16テスト + 1000件スケールテスト5件すべて合格）。
- 外部通信なし・ローカルパス非依存を静的テストで保証。

---

## 4. エビデンス・スクリーンショット（合成データのみ）

保存先: `docs/qa/screenshots/`

| ファイル名 | 解像度 | 内容 |
|---|---|---|
| `karte_C002_1366x768.png` | 1366x768 | C002（みどり不動産）初期表示（複数工事・着工降順並び） |
| `karte_C002_1920x1080.png` | 1920x1080 | C002 フルHD表示 |
| `search_partial_1366x768.png` | 1366x768 | 顧客検索「みどり」部分一致絞り込み時（1件表示） |
| `search_partial_1920x1080.png` | 1920x1080 | 顧客検索「みどり」フルHD表示 |
| `search_zenkaku_1366x768.png` | 1366x768 | 全角英数「Ｃ００１」正規化検索（青山 恒一ヒット） |
| `search_empty_1366x768.png` | 1366x768 | 0件検索「存在しない架空顧客999」（空メッセージ表示） |
| `karte_C006_empty_project_1366x768.png` | 1366x768 | C006（小林商店）工事0件空状態＋小口施工業者履歴 |
| `karte_C007_empty_all_1366x768.png` | 1366x768 | C007（田村 絵里）工事0件・履歴0件・売上¥0表示 |
| `scale_1000_karte_C0001_1366x768.png` | 1366x768 | 1,000件規模でのC0001カルテ表示 |
| `scale_1000_same_name_1366x768.png` | 1366x768 | 1,000件規模での同姓同名「青山 恒一」検索（所在地による識別） |
| `scale_1000_long_text_1366x768.png` | 1366x768 | 1,000件規模でのC0020長文法人名・住所表示（崩れなし） |
| `scale_1000_zero_results_1366x768.png` | 1366x768 | 1,000件規模での0件検索結果表示 |

※個人情報・実顧客データは一切含まれず、すべて合成データ（架空データ）です。

※個人情報・実顧客データは一切含まれず、すべて `index.html` 埋め込みの合成データ（架空データ）です。

---

## 5. 未解決事項・残リスク・次期推奨Issue

1. **SharePoint / Power Appsへの逆輸入・実装方式（IMPLEMENTATION_OPTIONS.md参照）**:
   - 本プロトタイプで実現した「1画面で複数Listを横断表示」「部分一致・全角半角正規化検索」「動的KPI集計」「タイムライン統合」は、SharePoint標準Webパーツのみでは再現が困難であり、Power Appsキャンバスアプリでの構築が有力候補となる。
   - Power Apps構築時には、顧客約1,000件・工事数千件規模での「委任（Delegation）制限（最大2,000件）」の考慮が必要。
2. **大容量データ（1,000件以上）時のDOM仮想化**:
   - 現在のローカルHTMLモックは全件DOM生成を行っているが、本番環境で1,000件以上の顧客データを扱う場合は仮想スクロール（Virtual Scroll）またはページングを検討すべき。
3. **データモデルにおける工事→顧客の直接リレーション（#15 Q1/Q3）**:
   - 現行Lists構造では工事から顧客へ辿るために契約（Contracts）を介す必要がある。工事に顧客Lookup列を冗長保持するかどうかの設計決定（#15）が待たれる。

---

## 付録: 独立レビュー（PR #40 コメント）への対応
- **a11y**: 一覧ボタンの `role="listitem"` を削除し、コンテナは `role="group"` + `aria-label` に変更（ボタンの役割を維持）。
- **選択状態**: 表示中の顧客IDを変数で保持（DOM から復元しない）。先頭100件の外の顧客を開いても一覧に残り `aria-current` が付く（101行目として追加）。
- **欠損値**: 期限/予定日が空の ToDo・点検は「期限超過」にしない。契約額・売上の合計は欠損を 0 として加算し NaN にしない。タイムラインの並びは日付欠損でも安定。
- **長文住所のサンプル**: 実在しそうな町名を避け、明らかに架空の表記（架空県架空市…）に変更し、スクリーンショットを撮り直した。
- **テスト**（27件。下記は変異確認済み＝該当ロジックを外すと失敗する）: 一覧100件の打ち切りと「他 900件」、先頭100件外の選択の維持、HTML を含むデータ・検索語が要素にならないこと（`textContent` を `innerHTML` に変えると失敗）、期限空の ToDo が超過にならないこと、工事の並び（着工日降順・同日はID降順・欠損は最後。1,000件データは顧客あたり工事1件のためテスト内で追加して検証。並び替えを外すと失敗）、ボタンの役割の保持、コントラスト比の計算。
- **チェックリスト**（`sandbox/SANDBOX_CONDITIONS_CHECKLIST.md`）: ゲート解除の断定を削除（ゲートは PO/管理者が Issue #22 に承認を記録して初めて取得）、事前記入の回答を空欄化、番号の重複を修正、未検証の UI パス/グループ名・マーカー範囲の記述を訂正。
