# 顧客一覧（CustomersV1）日常運用手順 runbook

> 状態: 運用手順（docs のみ・LOW）。本書は `provisioning/schema/lists.json` の `CustomersV1` を正本として参照し、スキーマ、コード、テナント、権限、実データを変更しない。Refs #60。
>
> 顧客IDとタイトルの表記は[業務ID採番・タイトル表記ルール](../conventions/business_id_naming.md)、Excel からの管理者インポートは[顧客データ インポート運用手順](../customer_data/customer_data_import_runbook.md)を正本とする。本書は日常の手入力・更新の手順であり、インポートの実行許可ではない。

## 1. 役割と基本原則

`CustomersV1` は CRM 全体の顧客マスタである。商談、物件、工事履歴、アフター管理は、この顧客をルックアップまたは対応する顧客コードで参照する。重複した顧客を各リストへ個別作成せず、既存の顧客を確認してから紐付ける。

一連の業務は「商談入力 → 契約 → 物件作成 → 工事履歴移行 → アフター管理」である。顧客は各ステージの参照元であり、商談・物件・工事のルックアップと対応する Code 列が同じ顧客を指すことを確認する。商談から工事への遷移条件、物件必須チェック、工事への書戻しは[商談→工事 遷移フロー仕様](opportunity_to_work_transition.md)に従う。

顧客の重複候補、統合、取込競合、Lookup と Code の不一致は、日常入力で推測して修正しない。記録を止めてデータオーナーへ確認する。`RunId`、`ImportVersion` などの取込・照合列は、通常の手入力で機械値を補わない。

## 2. 現行スキーマの列契約

次表は `lists.json` の `CustomersV1.fields` の全列である。必須列は `CustomerId` のみである。Choice 列には表記が完全一致する値だけを設定する。

| 内部名 | 表示名 | 型 | 必須 | 選択肢 / 日常運用での扱い |
|---|---|---|:---:|---|
| `CustomerId` | 顧客ID | Text | はい | `C1031` からの連番。重複・再利用不可 |
| `CustomerType` | 顧客区分 | Choice | いいえ | `個人` / `法人` |
| `CustomerStatus` | 顧客ステータス | Choice | いいえ | `OB` / `商談中` / `見込み` / `小口のみ` |
| `SalesRep` | 担当営業 | Text | いいえ | 担当者を入力 |
| `Area` | 所在地 | Text | いいえ | 所在地を入力 |
| `RegisteredOn` | 登録日 | DateTime | いいえ | 登録日を記録 |
| `LastContactOn` | 最終接点日 | DateTime | いいえ | 接点更新時に記録 |
| `NameNormalized` | 顧客名(正規化) | Text | いいえ | 名寄せ・検索用途。入力規則はオーナー確認事項 |
| `DedupState` | 名寄せ状態 | Choice | いいえ | `通常` / `重複候補` / `統合済`。既定値は `通常` |
| `MergedIntoId` | 統合先顧客ID | Text | いいえ | 統合時の扱いはオーナー確認事項 |
| `RunId` | 実行ID | Text | いいえ | 取込実行用。日常手入力では設定しない |
| `LastContactNote` | 最新連絡メモ | Note | いいえ | 最新の連絡内容を記録 |
| `ImportVersion` | インポート版 | Number | いいえ | 取込用。日常手入力では設定しない |
| `PostalCode` | 郵便番号 | Text | いいえ | 連絡先情報として入力 |
| `Address` | 住所 | Text | いいえ | 連絡先情報として入力 |
| `Phone` | 電話番号 | Text | いいえ | 連絡先情報として入力 |
| `MobilePhone` | 携帯番号 | Text | いいえ | 連絡先情報として入力 |
| `CustomerNotes` | 備考 | Note | いいえ | 顧客に関する補足を記録 |
| `ContractedFlag` | 契約済フラグ | Choice | いいえ | `契約済` / `未契約` |
| `ReferredByCustomerId` | 紹介元顧客ID | Text | いいえ | 紹介元が確定した場合に記録。照合方法はオーナー確認事項 |

`Title` は SharePoint 標準列で、顧客名を入力する。タイトル表記は上記の業務ID・タイトル表記ルールに従う。本表にない列名・Choice 値を新たに使う場合は、スキーマへ追加する別 PR のオーナー承認を先に得る。

## 3. 新規顧客の起票

1. `CustomerId` の既存最大値を確認し、仮データ `C1001`〜`C1030` の次である `C1031` から、未使用の連番を採番する。既存 ID の変更・再利用はしない。SharePoint の item ID は顧客IDではない。
2. `Title` に顧客名を入力し、`CustomerId` を保存する。必要に応じて `CustomerType`、`CustomerStatus`、`SalesRep`、`Area`、`RegisteredOn` を、表の完全一致する値・列名で入力する。
3. 連絡先5列 `PostalCode`（郵便番号）、`Address`（住所）、`Phone`（電話番号）、`MobilePhone`（携帯番号）、`CustomerNotes`（備考）を確認済みの情報で入力する。未確認の個人情報を推測で補完しない。
4. 契約成立前は `ContractedFlag` に `未契約` を選び、契約が成立した時点で `契約済` に更新する。Choice の既定値はスキーマで定義されていないため、作成時に実際の状態を明示して選択する。
5. 既存顧客との重複候補または採番の競合が見つかった場合は保存を止め、`DedupState` や統合先を推測で変更せず、オーナー確認へ回す。

Excel 原本から複数件を作成・更新する場合は、本書の手入力手順を代用せず、管理者・データオーナーの承認と dry-run を前提とする[顧客データ インポート運用手順](../customer_data/customer_data_import_runbook.md)に従う。

## 4. 顧客情報の更新

1. `CustomerId` と `Title` で対象顧客を検索し、同姓同名や重複候補でないことを確認する。
2. 連絡先の変更は該当する5列だけを更新し、更新根拠と最新接点がある場合は `LastContactOn` と `LastContactNote` に記録する。`CustomerId` は更新しない。
3. 契約成立を確認したときだけ `ContractedFlag` を `契約済` へ更新する。契約取消・解除時にどの値へ変更するかは現行 Choice に定義されていないため、勝手に値を新設せずオーナー確認へ回す。
4. 取込実行中、重複統合中、または Lookup と Code の対応不明なときは、`RunId`、`ImportVersion`、`DedupState`、`MergedIntoId` を日常更新で上書きしない。関係する手順・データオーナーへ引き継ぐ。

## 5. 一覧ビューの活用

現行スキーマには「顧客検索」（`NameNormalized` 昇順）と「ステータス別」（`CustomerStatus`、`CustomerId` 順）のビューが定義されている。日常運用では次を目安にする。

- 氏名または `CustomerId` で対象を絞り、起票前の重複確認に「顧客検索」を使う。
- `CustomerStatus`、`SalesRep`、`Area` でフィルタし、担当別・地域別の確認に使う。
- `CustomerId` の昇順／降順でソートし、直近の採番と欠番の有無を確認する。
- `ContractedFlag` を `契約済` または `未契約` でフィルタし、契約状況別に表示する。共有ビューとして保存・公開する場合は、現行 `lists.json` にそのビュー定義がないためオーナー確認後に別 PR で扱う。

ビューの絞り込みに、未定義の状態値や備考の自由文を機械的な判定条件として使わない。

## 6. 顧客カルテ・商談・物件との連携

顧客カルテは[顧客カルテ設計](../customer_karte/README.md)を参照する。オーナー承認済みの画面要件として、顧客カルテの物件IDをクリックしたときは、その物件IDの物件詳細へ遷移する。これは顧客と物件の関係をたどるための導線であり、クリック先で顧客IDや物件IDを書き換えない。実装・遷移 URL の方式は本 runbook では定義しない。

商談には既存顧客を Lookup で紐付ける。契約後に物件を作成するときも同じ顧客を紐付け、商談→工事遷移では商談・物件・工事の顧客対応が一致していることを検証する。物件または商談の顧客が未解決・不一致の場合、工事を作成せず、[商談→工事 遷移フロー仕様](opportunity_to_work_transition.md)の確認手順に従う。

## 7. オーナー確認事項

- `NameNormalized` の生成・更新責任、`MergedIntoId` を伴う顧客統合手順、`ReferredByCustomerId` の照合方法は、現行スキーマには入力規則がない。値を推測せずオーナーに確認する。
- 契約取消・解除時の `ContractedFlag` の扱いは、現行 Choice が `契約済` / `未契約` のみであるため、変更前にオーナー確認する。
- `ContractedFlag` 別の共有ビューは現行スキーマに定義されていない。永続的なビュー追加はスキーマ変更の別 PR とし、本 PR では追加しない。
- 顧客カルテの物件IDリンクは承認済みの画面要件であるが、現行の[顧客カルテ設計](../customer_karte/README.md)はローカルモック／未接続の記載を含む。実装対象、遷移 URL、権限と公開時期は別途オーナーが確定する。
