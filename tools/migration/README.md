# tools/migration — Salesforce → 新CRM 移行ツール（dry-run 専用プロトタイプ）

Issue #95（Salesforce 退避計画）の実装準備。SF 由来 CSV を新3 Lists（`CustomersV1`／`Properties`／`WorkHistory`）の
形へ**ローカルファイルとして**変換し、不整合を `migration_report.json` に記録する。対応表は
[LEGACY_FIELD_MAPPING_SF.md](../../docs/migration/LEGACY_FIELD_MAPPING_SF.md)（案）に従う。

## dry-run の意味

- 入力 CSV を読み、出力 CSV 3本＋レポート JSON を**指定したローカルディレクトリへ書くだけ**。
- ネットワーク接続・Salesforce／SharePoint／M365 への読み書き・認証・トークンは**一切行わない**（標準ライブラリのみ）。
- 本ツールに「投入（apply）」機能は無い。出力 CSV を Lists へ入れる工程は別 PR・PO／管理者承認・#11 承認後。
- `provisioning/schema/lists.json` は**読み取りのみ**（出力列の順序と読替え表の変換先検査に使用）。

## 使い方

```sh
python tools/migration/sf_to_crm.py \
  --input tools/migration/samples/dummy_sf_export.csv \
  --out-dir ./out_dryrun \
  --value-map tools/migration/samples/sample_value_map.json   # 省略可
```

| オプション | 説明 |
|---|---|
| `--input` | SF 由来 CSV（UTF-8／BOM 付き／CP932）。必須列は `Account.Id`・`Account.Name` |
| `--out-dir` | 出力先。既存の出力があると停止（`--overwrite` で上書き） |
| `--value-map` | PO 承認済みの読替え表 JSON。省略時は Phase／契約状態／アフター状態を**空欄**にして手動突合へ回す |
| `--run-id` | 全 List の `RunId`（既定 `SF-DRYRUN-001`、英数・`-`・`_` のみ） |
| `--i-confirm-synthetic` | `samples/` 配下以外の入力を使うときに必須（架空データの確認） |

終了コード: `0` 成功／`2` 入力・引数エラー／`3` 個人情報らしき値（電話・メール・郵便番号）を検出し**出力せず中止**。

### 入力列（SF 標準項目名の仮置き。実項目の提供後に突合）

`Account.Id, Account.Name, Account.BillingCity, Account.Type, Account.Owner, Account.CreatedDate, LastActivityDate,
LastActivitySubject, Opportunity.Id, Opportunity.Name, Opportunity.StageName, Opportunity.CloseDate,
Contract.ContractNumber, Contract.Status, Contract.CustomerSignedDate, Contract.ContractEndDate, Planner__c,
Designer__c, AfterService_Status__c, AfterService_Completed__c, OrderDate__c`。
1 行 = 1 件の商談／契約（同一 Account が複数行になり得る）。無い列は空欄扱い。

### 出力

`new_customers_v1.csv`・`new_properties.csv`・`new_work_history.csv`（UTF-8・LF、先頭列 `Title` ＋ schema の列順。PR #101 の
WorkHistory 8 列・`LastContactNote`、PR #89 の `SalesRecordedOn`・`RunId` を含む）と `migration_report.json`。

## Payments 試作（任意・既定は無効）

`--payments`（＋承認済み読替え表 `--payments-map`）で `new_payments.csv` と `手動確認_PAYMENTS_UNRESOLVED.csv` も出力する。
列写像・エラー扱いは [sf_payments_mapping_design](../../docs/migration/sf_payments_mapping_design.md)、テストは
[test_plan](../../docs/migration/sf_to_crm_payments_test_plan.md)。入力は商談の仮置き列（`Opportunity.Amount`／`Payment_Received_Date__c` 等）。
入金事実はステージ（Closed Won 等）から推定せず、`Payment_Received_Date__c`＋`Amount_Received__c` が揃う場合のみ 入金済／一部入金 にする。金額は `Decimal`、日付は暦日検証あり。検証 FAIL 時は既存3 List も含め何も出力しない。`--check-only` で書込なしの検証ができる。

## 変換の要点

- 顧客は `Account.Id` ごとに 1 件、`C001…` を採番（旧 ID は `id_crosswalk` に保持）。物件は顧客ごとに代表 1 件（`B0001…`、City が空なら生成せず記録）。
- 既定値: `WorkClass=通常`／`WorkStatus=図面確定`（契約が『完了』に読み替えられた場合のみ `引き渡し`）／`Source=過去取込`。
- **自動設定しない**: `CustomerStatus`、`Amount`（`Opportunity.Amount` は流用しない）、`WorkType`、`BuildingType`。
- `Contract.ContractEndDate` は `ContractSignedOn` に**入れない**（意味不一致）。`Contract.CustomerSignedDate` のみ使用。
- 読替え表の変換先が `lists.json` の既存選択肢に無い場合は中止（新選択肢の追加は別 PR・HIGH）。

## レポート（`migration_report.json`）

件数・行番号・ID・コードのみ（顧客名・住所は載せない）。`manual_reconcile_required` は常に `true`
（`CustomerId` 採番・`CustomerStatus` は人の確定が必須。`always_manual` 参照）。`issues[].kind` は
`manual_reconcile`（手動突合必須）／`warning`／`error`（行を取込対象外）。主なコード:
`DUPLICATE_ROW`、`DUPLICATE_OPPORTUNITY_ID`、`DUPLICATE_NAME_CANDIDATE`（`DedupState=重複候補`）、`ACCOUNT_ID_NAME_CONFLICT`、
`VALUE_MAP_NOT_APPROVED`／`VALUE_UNMAPPED`、`SIGNED_ON_MEANING_MISMATCH`、`CLOSE_DATE_MAY_BE_ACTUAL`、
`CUSTOMER_TYPE_UNRESOLVED`、`AREA_MIXED_ADDRESS`、`PROPERTY_CITY_MISSING`、`INVALID_DATE`、`UNVERIFIED_CUSTOM_FIELD`。

## 実行禁止事項

- **実顧客データ（SF のエクスポート実物）の入力・コミット・チャット／Issue への貼付禁止。** サンプルは完全架空のみ。実データを扱う実行は都度 PO・管理者承認が必要（[SF_EXPORT_PLAN](../../docs/migration/SF_EXPORT_PLAN.md)）。
- 出力 CSV の SharePoint／Lists／Dataverse への投入、本番・検証環境への適用、権限変更は本ツールの範囲外。
- 読替え表（`sample_value_map.json`）は**架空のサンプル**。実際の読替え表は PO 承認後に別途用意する。
- `schema/lists.json` の変更は別 PR（HIGH・独立レビュー）。

## テスト

```sh
PYTHONPATH=. python tools/migration/tests/test_sf_to_crm.py      # または python tools/ci/run_all_tests.py
```

`samples/expected_outputs/` はサンプル入力＋`sample_value_map.json` の期待出力（入力や変換規則を変えたら再生成して差分をレビューする）。

## Wellness（ドッグラン）顧客・ペット

`sf_dogrun_to_crm.py` は Wellness 顧客（`CustomerType=W`、外部ID `NAxxxxx`）を `CustomersV1` と
`PetInfo` に変換する専用ツールです。既定の dry-run は CSV 2本と実行レポートをローカルに出力します。

```sh
python -I tools/migration/sf_dogrun_to_crm.py \
  --input tools/migration/tests/fixtures/sf_dogrun_export.csv \
  --out-dir ./out_dogrun
```

ペットは `PetName` 等のセミコロン区切り並列列、または `PetInfo` の
`名前|サイズ|犬種|性別|生年月日|狂犬病接種日|混合接種日` 形式（複数頭はセミコロン区切り）を受け付けます。
dry-run で既存顧客との照合を行うには `--existing-customers`（および既存 `PetId` を継続採番する
`--existing-pets`）に CRM のCSVエクスポートを指定します。既にドッグランとして取り込み済みの
`SalesforceId` はスキップし、既存の建設顧客は `建設・ドッグラン` への更新候補としてレポートへ記録します。

`--apply --site-url <site> --access-token <Entra bearer token>` を明示した場合だけ、SharePoint REST API に
書き込みます（トークンは `SP_ACCESS_TOKEN` 環境変数でも可）。認証情報は保存せず、新規顧客を作成して
SharePoint のLookup IDを解決してからペットを作成します。

```sh
python -I tools/migration/tests/test_sf_dogrun_to_crm.py
```

## 物件 `BuiltAgeBand`（築年帯）旧値一括移行

`builtageband_migration.py` は SharePoint `Properties`（`物件`）リストに残存する `BuiltAgeBand` 旧値（`築2年未満` / `2〜10年` / `10〜20年` / `平成6年以前` 等）を、`provisioning/schema/lists.json`（新 8 区分）および `Flow09`/`Flow10` と同一の `CompletionDate` 基準（PR #340 暦年差）で安全に移行するツールです。

- 既定は **dry-run（書込なし）** で `builtageband_migration_plan.csv` と `builtageband_migration_report.json` を出力します。
- 保護 2 区分（`未実施` / `要望なし`）および `CompletionDate` 欠損行は常にスキップします（`BuiltYear` へのフォールバックなし）。
- `--legacy-only` を指定すると、観察済み旧値＋空欄（`CompletionDate` あり）の 691 件相当のみを対象にし、既存 SSOT 値はスキップします。
- `--apply` 指定時のみ、再読取＋`Modified`/ETag 検証＋上限キャップ（`--max-updates` 既定 50）付きで `BuiltAgeBand` 1 列のみを MERGE 更新します。

手順詳細は [built_age_band_migration_runbook.md](../../docs/flows/built_age_band_migration_runbook.md) を参照してください。

```sh
python -I tools/migration/tests/test_builtageband_migration.py
```
