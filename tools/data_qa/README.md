# tools/data_qa — Sample データの架空性検証

`provisioning/sample/*.csv` が「完全架空・個人情報パターン0件」であることを機械的に検査します。
標準ライブラリのみ・完全ローカル・実通信なし。方針は `docs/data_qa/SYNTHETIC_DATA_POLICY.md`。

## 使用例

```sh
# 既定: provisioning/sample の3ファイルを検査(要約のみ)
python -I tools/data_qa/synthetic_check.py

# 警告もエラー扱い(CI・ロールアウト前)
python -I tools/data_qa/synthetic_check.py --strict

# JSON / Markdown を標準出力 or ファイル出力
python -I tools/data_qa/synthetic_check.py --json
python -I tools/data_qa/synthetic_check.py --md-out report.md --json-out report.json

# 任意のCSV・ID欠番も警告にする・許可リスト指定
python -I tools/data_qa/synthetic_check.py a.csv b.csv --check-gaps --whitelist wl.txt

# 単体テスト
python -I tools/data_qa/tests/test_synthetic_check.py
```

終了コード: `0`=OK(非strictでは警告含む) / `1`=ERROR(`--strict` では警告も) / `2`=入力不備。

## 検査項目と意図

| 項目 | コード | 重大度 | 意図 |
|---|---|---|---|
| 氏名が実在公人と一致 | `NAME_REAL` | error | `patterns/known_real_names.txt`(公人の簡易拒否リスト)。 |
| 顧客 Title に「(架空)」が無い | `NAME_NO_MARK` | warning | 架空であることを値自体に明示する運用。 |
| 電話番号がダミー規則外 | `PHONE_REAL_FORMAT` | error | 下8桁が全0/同一数字/連番、`5550` を含む等のみダミー扱い。 |
| メールが予約ドメイン外 | `EMAIL_REAL_DOMAIN` | error | `example.*` / `.test` / `.invalid` 等のみ許容。 |
| 12桁数字(個人番号形状) | `MYNUMBER_VALID` / `MYNUMBER_SHAPE` | error / warning | チェックデジットが正しければ error、形状のみなら warning。 |
| 地域が許容リスト外 | `ADDR_UNKNOWN_AREA` | warning | `patterns/known_dummy_areas.txt`(富山県東部+サンプル用の埼玉県の市)。 |
| 番地・丁目あり(架空町丁名以外) | `ADDR_DETAIL_REAL` / `ADDR_POSTAL` | warning | 町丁以下は `patterns/known_fictional_towns.txt` の架空名のみ。 |
| 日付が範囲外(2000年未満/2030年以降) | `DATE_EXTREME` | warning | 極端な値は実データ混入・入力ミスの兆候。 |
| 日付の形式不正/暦に無い日 | `DATE_FORMAT` / `DATE_INVALID` | error | `*On` / `*Date` 列は YYYY-MM-DD。 |
| ID 重複・空・書式不正 | `ID_DUPLICATE` / `ID_EMPTY` / `ID_FORMAT` | error | CustomerId=C数字, PropertyId=B数字, WorkId=W数字。 |
| 参照先 ID が存在しない | `ID_DANGLING` | error | 同時に渡したCSV間のみ。 |
| ID 桁数不揃い | `ID_WIDTH` | warning | |
| ID 欠番 | `ID_GAP` | warning(`--check-gaps` のみ) | 既定では集計のみ(`gaps_*`)。サンプルは意図的に飛び番を含む。 |

`patterns/known_dummy_names.txt` に一致した氏名は「ダミー確認済み」として件数のみ集計します。

## 限界(重要)

- **実在人物の完全排除はできません。** 拒否リストは公開情報の公人(歴代首相)のみの簡易版で、一般人の氏名や団体名は検出できません。
  「検出0件」は「実在しない」の証明ではなく「既知パターンに該当しない」ことの確認です。
- 氏名の架空性は、`(架空)` 表記・命名規則(実在しにくい姓の合成)・人手レビューで担保します。
- 地域名は市区町村までは実在名を許容(行政区画名であり個人情報ではない)。町丁以下は架空名のみ許容します。
- 自由記述(LastContactNote 等)は電話・メール・個人番号の形状のみ検査し、意味内容は見ません。
- 辞書は配布可能な公開情報のみ。実在の私人・取引先名を辞書に追加してはいけません(辞書自体が個人情報になるため)。

## 誤検出のホワイトリスト

`--whitelist FILE`(UTF-8、`#` 以降コメント)。1行1件:

```
# 値のみ: どのコードの指摘でも、その値なら無視
札幌市
# コード指定: そのコードの指摘のみ無視(推奨)
ADDR_UNKNOWN_AREA=札幌市
```

運用ルール: 追加は PR で理由コメント付き・レビュー必須。値は指摘の `value` と完全一致で比較します。
抑止件数はレポートの `whitelisted` に出るので、増え続けていないか確認してください。
恒常的に許容する地域・町丁・ダミー名は whitelist ではなく `patterns/*.txt` に追加します。
