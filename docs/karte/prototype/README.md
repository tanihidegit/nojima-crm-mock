# カルテUI v2 ローカル動作プロトタイプ

- **状態**: ローカル確認専用。SharePoint・Power Apps・旧デモ・実機には**接続も適用もしない**。schema変更なし。
- 目的: [KARTE_V2_DESIGN.md](../KARTE_V2_DESIGN.md) と静的モック [karte_v2_proposal.html](../mocks/karte_v2_proposal.html)（PR #102）の「選択→連動→選択解除」を、vanilla JS で実際に操作して確認する。

## 使い方

```sh
cd docs/karte/prototype
python3 -m http.server 8765 --bind 127.0.0.1
# ブラウザで http://127.0.0.1:8765/karte_v2_local.html
```

`karte_v2_local.html` は単一ファイル完結なので、ファイルを直接開いても（`file://`）動く。

| 操作 | 動作 |
|---|---|
| 顧客をクリック | 中央に詳細、右に工事履歴タイムライン、下に関連物件を表示 |
| 検索ボックス | C番号・氏名・地域・営業担当で絞り込み（部分一致） |
| `↑` `↓` | 表示中の一覧内で顧客を切替（未選択なら先頭/末尾） |
| `Esc` / 「選択解除」 | 選択解除。中央・右・下の表示を全てクリア |
| `/` | 検索ボックスにフォーカス（`Shift+?` ヘルプ、`Ctrl+K` コマンドパレット＝将来用） |
| `Ctrl`+クリック / `Shift`+クリック | 複数選択 / 範囲選択。件数・ステータス別内訳を表示 |
| 「選択顧客をCSV」「全顧客をCSV」 | 顧客詳細＋工事履歴 / 全顧客一覧をCSVダウンロード |
| URL `?customer=C1003&filter=status:OB` | 初期選択・初期絞り込み（`status` `rep` `area` `type`）。検索履歴は localStorage に最大10件 |
| スマホ | 詳細部の左右スワイプで前後の顧客、ピンチズーム可 |

## v2 設計との対応

| v2 設計（KARTE_V2_DESIGN §1） | 本プロトタイプ |
|---|---|
| 左: 顧客一覧＋検索＋選択解除 | 左ペイン（30件・検索・選択解除ボタン） |
| 中央: 顧客詳細カード | 中央カード（`LastContactNote` は #95 後の列） |
| 右: 工事タイムライン（OpportunityPhase→ContractStatus→WorkStatus→AfterServiceStatus） | 右ペイン。工事ごとに4段の横軸 |
| 下: 関連物件 | 下カード（`PropertyId`・`City`・`BuildingType`・`BuiltYear`） |

**Issue #95 の新列**（`OpportunityPhase`・`ContractStatus`・`AfterServiceStatus`・`LastContactNote`）は**破線・淡色**で「schema適用後に反映」と注記。値は見た目用のダミー。`WorkStatus` と現行3 Listsの列のみ実線。

## ファイル

| パス | 内容 |
|---|---|
| `karte_v2_local.html` | 本体（外部CDN・通信なし。データは `<script type="application/json">` に埋め込み） |
| `data/customers.json` `properties.json` `work_history.json` | 架空30件×3。**SSOT は `provisioning/sample/*.csv`**（`tools/sync_from_sample.py` で再生成。詳細は `data/README.md`）。列名は `provisioning/schema` の内部名に寄せた |
| `tests/test_data_integrity.py` | データ整合性テスト |
| `screenshots/` | PC(1366px)・スマホ幅(420px)・未選択・URLパラメータ・エクスポート・一括選択 |

## テスト

```sh
python -I docs/karte/prototype/tests/test_data_integrity.py
```

CustomerId の形式・一意性、物件/工事から顧客への参照解決、工事の物件が同じ顧客に属すること、選択肢の値、日付、「(架空)」表記、v2モックとの一致、**HTMLへの埋め込みと `data/*.json` の一致**、外部URL・`fetch` 等が無いことを確認する。

## 制約

- **Fetch を使わない**ため、JSON は HTML に埋め込んでいる。`data/*.json` を編集したら HTML 内の埋め込み（`id="karte-data"`）も同じ内容に更新する（不一致はテストが検出）。
- 架空データのみ。実顧客データ・金額は含まない。「(架空)」を全名称に付与。
- 実機・SharePoint の挙動（委任制限・権限・Lookup列）は検証していない。
- `tools/ci/run_all_tests.py` の suite には**未登録**（既存の CI 基盤を変更しないため）。登録は別PRで判断する。
- 設計判断（Power Apps / SPFx）はここで行わない。KARTE_V2_DESIGN の「PO判断待ち」のまま。

変更履歴: [CHANGELOG.md](CHANGELOG.md)（v0.1→v0.2）。
