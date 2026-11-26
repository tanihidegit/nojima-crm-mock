# tools/mock_nav — モック相互リンク整合性チェッカー

`docs/**/*.html` の相対リンク(`href` / `src`)を静的に解析し、リンク先の存在を検証する。
完全ローカル・標準ライブラリのみ・実通信なし。HTML は読み取りのみ(書き換えない)。

## 使い方

```sh
python -I tools/mock_nav/validate_links.py              # 検証。エラーがあれば exit 1
python -I tools/mock_nav/validate_links.py --strict     # 警告(孤立HTML)も exit 1
python -I tools/mock_nav/validate_links.py --write-docs # docs/mock_nav/ の2文書を再生成
python -I tools/mock_nav/tests/test_validate_links.py   # 単体 + 実リポジトリ統合テスト
```

`tools/ci/run_all_tests.py` に `mock_nav` として登録済み。

## 判定

| 区分 | 内容 | exit |
|---|---|---|
| ERROR | 相対リンク先のファイル/ディレクトリが無い / `#fragment` の id が無い / リポジトリ外を指す / baseline が陳腐化 | 1 |
| KNOWN | `known_broken.txt` に登録済みの既知リンク切れ | 0 |
| WARN | どの HTML からも参照されていない HTML(孤立) | 0(`--strict` で 1) |
| 対象外 | `http(s)` / `mailto` / `tel` / `data` / `javascript` 等のスキーム付き、`/` 始まり、JS 連結で組み立てるリンク | — |

対象タグ: `a` `area` `link` `script` `img` `iframe` `source` `video` `audio` `embed` `track`。

## baseline(`known_broken.txt`)

既存モックは無変更方針のため、検出済みの既存リンク切れは `known_broken.txt`(`<リンク元>\t<生の href/src>`)に登録し、
新規のリンク切れだけを CI で失敗させる。モック側を直したら **行を削除する**(残ると「陳腐化」で失敗)。

## 自動生成ドキュメント

`--write-docs` で以下を再生成する(手編集しない。実リポジトリ統合テストが最新性を検査する)。

- `docs/mock_nav/MOCK_INVENTORY.md` — 全モック HTML と相互リンクの一覧
- `docs/mock_nav/NAVIGATION_MAP.md` — ホーム(`home_v2.html`)起点のホップ数別遷移 + mermaid 図(外部 CDN 不使用)

モックを追加・変更した PR では `--write-docs` を実行して差分をコミットすること。
