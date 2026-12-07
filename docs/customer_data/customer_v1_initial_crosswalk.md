# CustomersV1 初回クロスウォークと段階移行案

## 対象と安全境界

この案は検証環境 `CustomersV1` の既存列だけを使う段階移行の準備資料である。対象ブックは `令和5年度` シート、2行目を分類見出し、3行目を列見出しとする78列構成。見出し対応は [`CUSTOMER_WORKBOOK_FIELD_MAPPING.md`](CUSTOMER_WORKBOOK_FIELD_MAPPING.md) に記録されたヘッダー比較に基づく。書き込み、スキーマ変更、氏名等の個人情報の出力は本案の対象外。実投入はPower Apps検証とPR #260の完了、オーナー承認、バックアップとLookup整合確認の後に限る。

## 現行列クロスウォーク

| CustomersV1列 | 初回候補 | 変換・制約 |
|---|---|---|
| `CustomerId` | 新規の仮ID | 下記の安定ID案をオーナー確定後に適用。必須・一意制約を事前照合。 |
| `Title` | row 3 `氏名` | NFKC・前後空白除去を候補処理に使う。空欄は隔離。法人らしい接尾表記は自動で個人扱いせず確認へ。 |
| `NameNormalized` | `氏名` | NFKC、前後空白除去、連続空白の圧縮、英字casefoldを照合用に行う。原氏名を診断出力へ含めない。 |
| `CustomerType` | 氏名表記からの候補 | `株式会社`、`有限会社`、`合同会社`、`医療法人`、`㈱` 等は法人候補として隔離・確認。明確な法人表記なしを個人とする規則もPO確定まで適用しない。 |
| `CustomerStatus` | 空欄を推奨 | `OB`、`商談中`、`見込み`、`小口のみ` の初期値と分類根拠はPOが確定するまで推定・一括設定しない。 |
| `SalesRep` | row 3 `営業` | NFKCと前後空白除去。空欄数を集計し、表記ゆれは許可名簿との照合で要確認。個人名を集計レポートへ出さない。 |
| `Area` | row 3 `住所` | 既知の市区町村名だけを抽出して格納し、番地・町域・建物・郵便番号を切り捨てる。住所空欄は空欄のまま、値ありの抽出不能は要確認。市区町村統計は許可リストに限る。 |
| `RegisteredOn` | 対応列なし | 初回は空欄。Excel行の作成時期を登録日と推定しない。 |
| `LastContactOn` | 対応列なし | 初回は空欄。契約・完成年月日を接点日と解釈しない。 |
| `DedupState` | 正規化名の一致判定 | 同一 `NameNormalized` が複数なら全候補を `重複候補` として人手確認。自動統合しない。その他は `通常` 候補。 |
| `MergedIntoId` | 対応なし | 空欄。統合先はオーナー承認と履歴照合後のみ。 |
| `RunId` | 実行管理値 | 承認済み実行単位の不透明なUUID。プレビューでは生成・保存しない。 |
| `LastContactNote` | 対応なし | 備考・特記事項を接点メモとみなさず、内容は取り込まない。 |
| `ImportVersion` | 初回版 | 新規行は1の候補。既存行更新では現行値+1。実値はバックアップ/事前照合後に決定する。 |

## 安定キー案

`SourceRowKey` は行位置だけに依存させず、承認済みの元台帳顧客コードが存在する場合はその値を秘密情報として取り扱う。コードが無い場合、同名だけでは衝突するため、POが認めた安定した非PIIのソース識別子を追加で定義する。候補は固定プレフィックス `XW1-` とソース名前空間内の不透明な連番/UUIDであり、顧客名・電話・住所をIDへ埋め込まない。`CustomerId` も `XW1-` 名前空間の採番候補とし、既存仮顧客ID全件との衝突照合をバックアップ後・投入前に実施する。プレフィックス、採番台帳の所在、行挿入/並替え時の再現性をPOが確定するまで候補IDで書き込まない。

## 抽出・隔離ルール

- `Area` は富山県東部ほか、レビュー済みの市・区・町・村名の明示的な許可リストと照合する。郡名を含む完全表記を先に照合し、`上市町` → `中新川郡上市町`、`立山町` → `中新川郡立山町`、`舟橋村` → `中新川郡舟橋村`、`入善町` → `下新川郡入善町`、`朝日町` → `下新川郡朝日町` の省略表記も同じ正規名へ変換する。住所全体を出力せず、市区町村名だけを保持する。県名や全半角差は正規化してよいが、曖昧一致・推測はしない。値があるのに抽出不能な行は要確認とし、匿名集計には行番号を載せない。
- 空の住所は `Area` 任意列の空欄として扱い、抽出不能と分離して `area_blank` / `AREA_EMPTY` に集計する。氏名があり、重複・法人候補・住所リスト外の懸念がない行は住所空欄でも変換可能カウントに含め、Areaは空欄のままとする。
- 法人候補表記は自動変換対象から除外し、法人/個人の選択をオーナーが確認する。表記がないことだけを個人の確証としない。
- `SalesRep` は空値を空値のまま扱い、許可名簿との不一致・別表記の統合を勝手に行わず件数で要確認にする。
- 完成年月日は列見出し上、月精度の可能性がある。`RegisteredOn`/`LastContactOn` には流用しない。`WorkHistory.CompletedOn` は今回の顧客列限定範囲外。
- 郵便番号、電話、携帯、備考、工事種別、物件属性、金額、設計/現場担当、工事カテゴリ、設備仕様、未ラベル列など現行顧客列に明確に対応しない項目はすべて除外する。住所からは許可された行政区分のみを使う。

## 既存仮データの保護と切替条件

Power Apps検証および `Properties.Customer` / `WorkHistory.Customer` Lookup参照を維持するため、投入前に現行CustomersV1と参照先の件数・キー・Lookup健全性をアクセス制限付きでバックアップし、復元手順を確認する。Excel候補は既存データを置換せず、全件ID照合を行い、既存顧客の更新対象は明示承認されたものだけに限定する。バックアップの照合完了、Lookup参照の保存・再確認、少量の承認済み段階投入、Power Apps検証、ロールバック確認が揃うまで次段へ進まない。PR #260およびPower Apps検証の完了前に実環境作業を開始しない。これは本番投入承認ではない。

## POが最終決定する事項

1. 法人候補および法人表記のない行の区分方法。
2. 市区町村抽出不能/複数候補行の隔離先と解決担当。
3. 顧客ステータス4値の初期付与条件。確定までは空欄。
4. `XW1-` 等のID接頭辞、既存仮IDとの予約範囲、安定キー台帳。
5. 営業担当の許可名簿、空欄の扱い、表記ゆれの承認方法。
6. 既存顧客との同一性判定、重複候補の確認者と統合承認。
7. バックアップの保持場所/期間、Lookup検証基準、段階投入件数と停止条件。

## dry-run 集計の定義

`convertible`、`needs_review`、`quarantined` は相互排他的で合計がデータ行数となる。空氏名は `quarantined`。氏名があり、重複正規化名、法人表記候補、または値のある住所から許可市区町村を抽出できない場合は `needs_review`。それ以外は `convertible` で、住所空欄もここに含める（Areaは未設定）。重複候補数、法人候補数、住所空欄数、住所抽出不能数は別途それぞれ独立した事由件数として報告し、同一行の事由が複数あれば各件数に計上する。重複判定は `NameNormalized` と同じNFKC/空白圧縮/casefold済み値を使う。完成年月日はrow 3の見出し名を検索し、存在しなければ空欄として集計する。

## オーナー確定細目と安全段階投入

Item #164で確定した初回対象は、匿名dry-runで確認した44件とする。法人候補1件・許可リスト外住所1件は隔離し、自動投入しない。`CustomerStatus`、住所空欄の`Area`、登録日/最終接点/メモ/統合先は空欄、`ImportVersion=1`、重複がない行の`DedupState=通常`とする。`XW1-`の不透明キーを採番し、投入前にバックアップ中のCustomersV1全件と衝突照合する。重複候補は統合しない。

`tools/customer_import/sp_staged_apply.py` はオフライン計画を提供する。例: `python -m tools.customer_import.sp_staged_apply plan --workbook synthetic.xlsx --backup-file snapshot.json --backup-sha256 <sha256> --run-id <opaque-run-id>`。計画出力の`input_sha256`を承認記録に固定し、適用時は同じ値を`--input-sha256`で再提示する。出力には件数、指紋、アクションと不透明IDだけを含め、候補の顧客列値は表示しない。実行系は`--execute`に加え、`CRM_SANDBOX_LIVE=I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX`、CI外、外部NTFSロック(`CRM_SANDBOX_LOCK_PATH`)、許可サイトのpinとそのSHA-256、PO承認参照、`CRM_GRAPH_TOKEN`、事前スナップショットのSHA-256を要求する。トークンは環境変数だけで受け取る。

承認済み実行の形式は次の通り（承認後・独立HIGHレビュー後の運用者のみ）。バックアップ: `python -m tools.customer_import.sp_staged_apply backup --execute --output <restricted-path> --pin <pin.json> --pin-sha256 <pin-sha256> --approval PO-APPROVED:<reference>`。計画で得た入力指紋を使い、まず少量を適用: `python -m tools.customer_import.sp_staged_apply apply --execute --workbook <approved-workbook> --input-sha256 <approved-input-sha256> --run-id <source-run-id> --limit 5 --backup-file <restricted-path> --backup-sha256 <backup-sha256> --pin <pin.json> --pin-sha256 <pin-sha256> --approval PO-APPROVED:<reference>`。ロールバック: `python -m tools.customer_import.sp_staged_apply rollback --execute --run-id <source-run-id> --backup-file <restricted-path> --backup-sha256 <backup-sha256> --pin <pin.json> --pin-sha256 <pin-sha256> --approval PO-APPROVED:<reference>`。全コマンドで必要な接続先IDはpinのURL/GUIDから固定され、引数で別サイトを指定できない。バックアップ出力先はcheckout外のアクセス制限済みNTFSディレクトリとし、JSONとSHA-256 manifestを一組で保管する。

PR #263 の Graph 実行では、各コマンドに `--customers-list-id <GUID> --properties-list-id <GUID> --history-list-id <GUID> --ledger-list-id <GUID>` を追加する。これらは対象sandbox内で確認した4つのSharePoint List GUIDであり、起動時にpinされたサイトのGraph応答と表示名を照合する。list名の文字列指定や別サイトのGUIDは拒否される。

段階投入前に承認済みバックアップとLookup参照を保全する。まず`--limit 5`相当の少量で検証し、件数・Lookup健全性・Power Apps表示を確認してから次段を判断する。問題時は新規行を自動削除せず、台帳とバックアップを用いて個別に復元し、Lookup整合を再確認する。復元判断と実操作は独立HIGHレビュー完了後の別承認を要する。本PRの未接続オフライン実装を実環境運用可能とみなさず、接続・適用・ロールバックは実施しない。
