# 用語統一チェック

`docs/glossary/CANONICAL_TERMS.md` の「類義語（NG）」欄を読み（現行66件）、`docs/**/*.md` と `docs/**/*.html` の違反箇所をMarkdownで出力します。公式用語表とこのチェック結果の監査レポートは検索対象から除外します。

```powershell
python tools/terminology/check_terms.py
python tools/terminology/check_terms.py --summary-only --output docs/glossary/TERM_AUDIT_1127.md
python tools/terminology/check_terms.py --strict
```

通常実行は違反があっても終了コード0です。`--strict` は1件以上で終了コード1を返します。`tools/ci/run_all_tests.py` への登録は警告専用で、統合テストを失敗させません。違反箇所を直す場合は元文書を確認し、意味を変えず公式用語へ置き換える変更を別PRにします。

現時点では文脈判定をしないため、引用・歴史的記述・コード例にも一致する場合があります。出力の行と周辺文脈を確認してから判断してください。NG語の追加・変更には単体テストを追加します。
