# 合成データ・スキーマ テスト証跡（Issue #22 / #13）

実行日: 2026-11-17（合成シード v2 のローカル再実行）。CIなし。テナントへはアクセスしていない。Python 3.13.14、標準ライブラリのみ。

## 生成
```
$ python -I tools/seed/gen_seed.py
{'customers': 1008, 'properties': 1690, 'work_history': 1280} sample: {'customers': 13, 'properties': 20, 'work_history': 20}
```

## テスト
```
$ python -I tools/seed/test_seed.py
SchemaTests: 8 passed (including `DedupState` explicit default).
SeedTests: 10 passed (including 1,000-customer deterministic fixture,
表記ゆれ・長名、計画/施工中工事、親子参照、重複候補、サンプル)。

----------------------------------------------------------------------
Ran 18 tests in 0.127s

OK
```

## プランナー(PR #24 tools/provision/provision.py, origin/impl/provisioning-20261117)での検証
`git show origin/impl/provisioning-20261117:tools/provision/provision.py | python -I - --schema provisioning/schema/lists.json` を実行（ネットワークなし）。結果: 現行プランナーのスキーマ検証は通過、rc=0、計画 create_list 3 / add_field 30 / set_index 20 / create_view 5。修正前は `REFUSED: Customers: duplicate/reserved field Title`。

重要: 現行プランナーはスキーマ中の `default` を拒否しないが、計画の `add_field` にも出力しない。従って `DedupState=通常` を実機の列既定値として設定する executor 対応は、PR #24 の後続 Draft PR で必要である（このPRでは実装しない）。

検証内容: スキーマJSONの形式、Title/組込み列/OData_系の非宣言、既存「顧客」名との非衝突、Neq不使用、Lookup解決、インデックス、`DedupState`既定値、seedの参照整合、顧客ステータスと工事の整合、工事名と工種の整合、重複候補8組、1000件規模の固定ハッシュ、表記ゆれ・長名、計画/施工中工事、電話/番地/メール様文字列なし、決定性、サンプル、絶対パスなし。未完了アフターを v1 schema に偽装していないことは `SEED_V2_SCOPE.md` に記録した。

## 自己レビュー

- 既存の3 List・既存ヘッダー以外を生成していない。`計画`/`施工中` は既存 `WorkStatus` の選択肢であり、未完了行の `CompletedOn`/`Amount` は空である。
- 参照先（顧客・物件）と文字列IDの一致、顧客ステータス規則、CSVサンプルをテストで再確認した。
- アフター専用モデルは v1 に無いため、仮の列や行を追加していない。提案のみを `SEED_V2_SCOPE.md` に隔離した。
- 残る MEDIUM finding は、PR #24 executor が `DedupState` の列既定値を実機に反映できない点である。実機実行、テナント変更、シード投入は行っていない。
