# BuiltAgeBand 配備対象の選択

**配備候補は `NojimaBuiltAgeBandRemediation_1_0_0_3.zip` だけ。実際のimport/公開/ONは個別承認後。**

| アーカイブ | 位置づけ |
|---|---|
| `NojimaBuiltAgeBandRemediation_1_0_0_1.zip` | 非推奨・配備禁止。PatchItem版。履歴証拠として保持 |
| `NojimaBuiltAgeBandRemediation_1_0_0_2.zip` | 非推奨・配備禁止。初回レビューの固定HEAD `165c15a` に対応するETag版。無変更で保持 |
| `NojimaBuiltAgeBandRemediation_1_0_0_3.zip` | 今回レビュー対象。ETagスキップ可視化・説明修正を含む新version。SHA-256 `4cd2b618368c1504fd0bff2fe8556b0d09e23fca138cbbf3c65b0bb00eae323f` |

v1.0.0.2の同じversion/名前で内容を差し替えず、新しいv1.0.0.3にした。旧ZIPを削除・改名して使わない。エクスプローラーの更新順や `*.zip` 一括選択でimport対象を決めず、管理者は上記の1ファイルだけを明示選択する。

```powershell
python -X utf8 tools/powerapps/built_age_band_package.py --verify-deployment dist/flows/NojimaBuiltAgeBandRemediation_1_0_0_3.zip
Get-FileHash -Algorithm SHA256 -LiteralPath dist/flows/NojimaBuiltAgeBandRemediation_1_0_0_3.zip
```

配備検証は現在のファイル名・solution version・安全条件・現在のソースから生成した全パーツとの完全一致を要求する。旧ZIPを新しい名前に変えた場合や同versionで内容を変えた場合も拒否する。`--verify`はPAC再梱包等の構造検証用であり、配備可否の判定には`--verify-deployment`を使う。

詳細は [1/5再開レビュー資料](../../docs/flows/built_age_band_restart_20270105.md) を参照。停止・PO承認ゲートは未解除。
