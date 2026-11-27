# docs HTML アクセシビリティ簡易監査

依存ライブラリ不要の Python 標準ライブラリによる静的チェックです。`docs/**/*.html` を再帰走査し、違反を JSON と Markdown で出力します。

```powershell
python tools/a11y/check_a11y.py --json-output artifacts/a11y.json --markdown-output artifacts/a11y.md
```

`--root` でリポジトリルートを指定できます。出力先を省略した JSON は標準出力に出ます。CI では `tools/a11y/tests/test_a11y.py` の回帰テストを実行します。このチェックは違反を報告するだけで、HTML は変更しません。

## チェック項目

- `img` の alt 属性、`button` の aria-label
- h1〜h6 の見出しレベル飛び
- 同じ要素のインライン `color` と `background-color` のコントラスト（通常文字 4.5:1 未満）
- 正の tabindex
- ネイティブ操作要素以外の click イベントとキーボードイベントの有無
- ファイル内の nav / main / header / footer ランドマークの有無

重要度は修正優先度の目安で、WCAG 適合判定ではありません。特にランドマークは HTML の用途により不要な場合があり、人手で確認してください。

## 限界

外部 CSS、継承・疑似要素・透明度を含む計算済み色、画像内容、動的に生成される DOM、実際のフォーカス遷移、キーボード操作、スクリーンリーダー利用は検査しません。インラインの前景色と背景色が両方明示された要素だけを計算します。結果は WCAG 2.2 AA 適合を保証しないため、修正時はブラウザと支援技術を使った確認を別途実施してください。
