# Salesforce Wellness（ドッグラン）顧客・ペットデータ移行完了レポート（2026-12-29）

- 対象 SharePoint サイト: `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`
- 実行 ID (`RunId`): `SF-DOGRUN-001`
- 実顧客データ CSV は `.gitignore` 対象のローカル領域（`data/real/sf_dogrun/`）にのみ保管し、リポジトリには含めていない。

## 1. スキーマ追加・移行ツール修正

### SharePoint `顧客V1` スキーマ追加（PR #347 準拠）
- `SalesforceId`（表示名: `Salesforce ID`、Text、Indexed=true、Required=false）
- `Email`（表示名: `メールアドレス`、Text、Indexed=false、Required=false）

### `tools/migration/sf_dogrun_to_crm.py` 修正内容
- SharePoint リストタイトルを実環境に合わせて `顧客V1` へ修正
- REST `list_items` のページネーション対応（`$top=5000` + `odata.nextLink` / `@odata.nextLink`、同一サイト外リンク拒否）
- POST / PATCH ペイロードから空文字列・`None` を除外（DateTime / Number / Choice / Lookup 型エラー防止）
- PATCH 更新に `IF-MATCH: *` ヘッダ追加および 204 No Content 空ボディ対応
- 実 Salesforce エクスポート対応:
  - 顧客分類 `W`（ドッグラン）および `NW`（建設・ドッグラン）に対応
  - 列エイリアス拡充（`外部ID（取引先/個人取引先）`、`個人取引先: 顧客分類`、`個人取引先: メール` 等）
  - 日本語テンプレート形式（`＜ペット①＞...`）およびフリーテキスト形式の `ペット情報` パーサ実装（性別・犬種の種別の正規化、日付フォーマット対応、注記の `Notes` 保全）
  - 既存 `顧客V1` に `SalesforceId` 未設定の場合の正規化名フォールバック突合（重複作成防止）
- ユニットテスト: `python -I tools/migration/tests/test_sf_dogrun_to_crm.py`（8/8 OK）

## 2. Salesforce エクスポート・dry-run 結果

- 抽出条件（`DogRun` リストビューと同一）: `外部ID（取引先/個人取引先）` が `NA0` で始まり、`顧客分類` が `W` または `NW`
- 対象件数: **304 件**（`W`: 296 件、`NW`: 8 件）
  - Salesforce レポートの 255 文字制限により途中切れしていた 6 件（`NA01381`, `NA01460`, `NA01469`, `NA01505`, `NA01540`, `NA01550`）は、個別アカウント画面から全文を取得し欠損なく復元（計 22 頭分）
- 既存 `顧客V1`（2,484 件）との突合結果:
  - 全 304 件が既存 `顧客V1` に 1 対 1 で一致（新規重複作成 0 件）
  - `建設・ドッグラン`（`NW`）: **8 件**（うち 6 件は既存の物件／商談／進行中物件あり）
  - `ドッグラン`（`W`）: **296 件**（仮レコード 14 件を含む）
- dry-run 変換結果:
  - 新規顧客作成: 0 件
  - 既存顧客更新: 304 件（`SalesforceId`: 304 件、`Email`: 236 件、`BusinessDivision`: 304 件）
  - `ペット情報` 生成: 345 件（性別・犬種の種別の不正選択肢 0 件）
  - 警告: 2 件（ソース日付誤記 `NA01333` 狂犬病、`NA01339` 混合。日付欄は空欄とし原文を `Notes` に保全）

## 3. SharePoint CRM 取込・実機検証結果

| 対象リスト | 成功 | スキップ | エラー | 検証結果 |
|---|---:|---:|---:|---|
| `顧客V1`（更新） | 304 | 0 | 0 | 総件数 2,484 件維持（重複 0）。`BusinessDivision`: `ドッグラン` 296 / `建設・ドッグラン` 8 / 未設定 2,180。`SalesforceId` 一意 304 件、`Email` 236 件 |
| `ペット情報`（作成） | 345 | 0 | 0 | 総件数 345 件。Lookup 整合性（`Customer/CustomerId == CustomerCode`）345/345（不一致 0 件） |

### `ペット情報` 項目充足状況（345 件）
- `Gender`: オス 71 件 / メス 59 件 / 空欄 215 件
- `BreedCategory`: 小型犬 180 件 / 中型犬 22 件 / 大型犬 1 件 / 空欄 142 件
- `BreedName`: 325 件 / `BirthDate`: 25 件 / `RabiesVaccinationDate`: 315 件 / `MixedVaccinationDate`: 324 件

## 4. 残事項・備考
- ソース日付誤記 3 件（`NA01333`, `NA01339`, `NA01355`）は `ペット情報.Notes` に原文を保全済み（必要に応じ現場確認）。
- 既存建設顧客 2,180 件の `BusinessDivision`（現在未設定）への「建設」一括設定は本作業の対象外。
