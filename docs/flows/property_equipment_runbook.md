# 設備メーカー（PropertyEquipment）日常運用手順 runbook

> 状態: 運用手順（docs のみ・LOW）。本書は [`provisioning/schema/lists.json`](../../provisioning/schema/lists.json) の `PropertyEquipment` を列定義の正本として参照し、スキーマ、コード、テナント、権限、実データを変更しない。Refs #60。
>
> 設備ID・タイトルの表記は[業務ID採番・タイトル表記ルール](../conventions/business_id_naming.md)、物件の起票・連携は[物件一覧・ビュー・ボード運用手順](properties_board_runbook.md)、商談から工事への全体フローは[商談→工事遷移フロー仕様](opportunity_to_work_transition.md)を参照する。

## 1. 役割と基本原則

`PropertyEquipment` は、物件ごとの設備メーカー仕様を**縦持ち**で管理するリストである。**1レコードを1設備**とし、同じ物件にキッチン、UB、エアコンなど複数の設備がある場合は、それぞれを別レコードにする。設備メーカー、仕入先、型番・仕様、保証に関する記録を、物件または業者マスタだけに混在させない。

各設備は必ず `Properties` の1物件に紐づける。`Property` は `Properties.PropertyId` を参照する Lookup 列であり、`PropertyId` という名前の Lookup 列ではない。`Property` と `PropertyCode` は同じ物件を指すように同時に設定し、SharePoint の item ID を設備ID、物件ID、またはタイトルに使わない。

オーナー確定ルールとして、**メーカー（製造元）**と**仕入先（販売/仕入業者）**を明確に分離して管理する。

- **メーカー（`Manufacturer`）**: 設備の**製造元**（例: タカラスタンダード、TOTO、LIXIL、パナソニック等）。アリタ・ヤマイチ等の販売・仕入業者名をここに入れない。仕様・型番等の根拠から確定できない場合は推測で埋めず空欄とする。
- **仕入先（`Vendor` / `VendorCode`）**: 設備の**販売・仕入業者**（例: (株)アリタ、ヤマイチ等）。`Vendors` に登録済みの場合に `Vendor`（SharePoint 列表示名は現行スキーマ互換のため `メーカーマスタ`、`Vendors.VendorId` を参照）と `VendorCode` を同じ業者に対応させて設定する。

`Manufacturer` は物件に設置された設備の製造元メーカー名、`Vendors` は業者マスタであり、どちらかの登録だけで他方のレコードを自動作成したことにはならない。

## 2. 現行スキーマの列契約

次表は `lists.json` の `PropertyEquipment.fields` の全列である。Choice 列には表の完全一致する値だけを設定する。SharePoint 標準の `Title` は、下表のスキーマ fields とは別に、§3 の表記規約に従う。

| 内部名 | 表示名 | 型 | 必須 | 選択肢 / 日常運用での扱い |
|---|---|---|:---:|---|
| `EquipmentId` | 設備ID | Text | はい | `EQ-0001` からの連番。重複・変更・再利用不可 |
| `Property` | 物件 | Lookup | はい | `Properties.PropertyId` を選択。`PropertyCode` と同じ物件にする |
| `PropertyCode` | 物件ID(文字列) | Text | はい | `Property` が参照する物件の `PropertyId` を記録 |
| `CustomerCode` | 顧客ID(文字列) | Text | いいえ | 確認済みの顧客IDを記録。顧客IDが不明なら推測しない |
| `WorkCode` | 工事ID(文字列) | Text | いいえ | 関連する確認済みの工事IDを記録。関連工事がない場合は空欄 |
| `EquipmentCategory` | 設備区分 | Choice | はい | `キッチン` / `UB` / `トイレ` / `洗面台` / `エコキュート` / `エアコン` / `その他` |
| `Manufacturer` | メーカー | Text | いいえ | 確認済みの**製造元メーカー名**（例: タカラスタンダード、TOTO、LIXIL）を記録。販売・仕入業者名を入れない |
| `Vendor` | メーカーマスタ | Lookup | いいえ | 登録済みの**仕入先（販売/仕入業者、例: アリタ・ヤマイチ等）**を `Vendors.VendorId` から選択。`VendorCode` と同じ業者にする（画面UI上は混同防止のため「仕入先」と表記） |
| `VendorCode` | 業者ID(文字列) | Text | いいえ | `Vendor` が参照する仕入先業者の `VendorId` を記録 |
| `ModelSpec` | 仕様・型番 | Note | いいえ | 確認済みの型番・仕様を記録。Choice値は定義されていない |
| `WarrantyNote` | 保証メモ | Note | いいえ | 確認済みの保証内容・期限に関するメモを記録。Choice値は定義されていない |
| `RunId` | 実行ID | Text | いいえ | 自動化等で承認済みの値がある場合のみ扱う。日常起票で機械値を推測しない |

## 3. 設備レコードの起票

1. 対象物件を `Properties` で確認し、同じ設備が既に登録されていないかを `PropertyCode`、設備区分、メーカー、型番・仕様で確認する。重複候補は推測で統合・削除せず、事実を確認する。
2. 既存の最大設備IDを確認し、未使用の次の連番を `EquipmentId` に設定する。採番は `EQ-0001` から4桁ゼロ埋めで行う（例: `EQ-0001` の次は `EQ-0002`）。既存IDは変更・再利用しない。
3. `Title` を「`〇〇様邸 / 設備区分`」とする。`〇〇様邸` には対象の物件タイトルを、設備区分には `EquipmentCategory` で選んだ値を用いる。例は「`山田様邸 / キッチン`」である。
4. `Property` で対象物件を選び、同じ `Properties.PropertyId` を `PropertyCode` に設定する。物件との連携は、物件の起票・確認手順を定める[物件一覧・ビュー・ボード運用手順](properties_board_runbook.md)に従う。`Property` と `PropertyCode` の片方だけを設定して保存しない。
5. 必須の `EquipmentCategory` は、`キッチン`、`UB`、`トイレ`、`洗面台`、`エコキュート`、`エアコン`、`その他` から実態に合う値を完全一致で選ぶ。未定義の設備区分を新設しない。
6. 確認済みの場合に限り、`Manufacturer` に**製造元メーカー名**、`ModelSpec` に型番・仕様、`WarrantyNote` に保証内容・期限に関するメモを入力する。関連する顧客・工事が確認できる場合は `CustomerCode`・`WorkCode` を記録する。販売・仕入業者名を `Manufacturer` に入れず、仕様等から確定できないメーカー名は推測で埋めない。
7. 仕入先（販売/仕入業者）に対応する `Vendors` の業者マスタがある場合は、`Vendor` を選び、同じ `VendorId` を `VendorCode` に設定する。業者マスタが未登録または照合できない場合、架空の業者を作成せず、`Vendor`・`VendorCode` は空欄のままオーナー確認へ回す。
8. 保存後、`EquipmentId`、`Title`、`Property` / `PropertyCode`、`EquipmentCategory` を確認する。任意で入力した `Vendor` / `VendorCode` も同じ仕入先業者を指すこと、製造元メーカー・仕入先・型番・保証メモが確認済みの事実と一致することを確認する。

## 4. 設備情報の更新

1. `EquipmentId`、`PropertyCode`、`Title`、設備区分で対象レコードを特定し、同じ物件の別設備を更新しないことを確認する。
2. 型番または仕様が変更・判明した場合は、根拠を確認して `ModelSpec` を更新する。既存の内容を推測で置き換えず、変更前の記録をどう残すかはオーナー確認事項に従う。
3. 保証期限または保証条件が更新された場合は、確認済みの内容を `WarrantyNote` に更新する。現行スキーマには保証期限専用の日付列がないため、未定義の列・Choice値・自動計算で補わない。
4. 製造元メーカー名または仕入先の業者マスタへの紐づけを変更する場合は、`Manufacturer`（製造元）と `Vendor` / `VendorCode`（仕入先）を混同せず事実に基づいて更新する。`Vendor` を変更した場合、`VendorCode` だけを古い業者IDのまま残さない。
5. `EquipmentId` は更新しない。物件を付け替える、設備区分を変更する、同一物件の重複候補を統合する場合の判断は本書で推測せず、オーナー確認へ回す。

## 5. 一覧ビューの活用

現行 `lists.json` の `PropertyEquipment` には保存済みのビュー定義がない。日常確認では、対象環境で利用できる標準の検索・一時フィルタを使う。

- 物件別の確認では `Property` または `PropertyCode` で絞り、対象物件の設備メーカー一覧として `EquipmentId`、`Title`、`EquipmentCategory`、`Manufacturer`、`ModelSpec`、`WarrantyNote` を確認する。
- 設備区分別の確認では `EquipmentCategory` を `キッチン`、`UB`、`トイレ`、`洗面台`、`エコキュート`、`エアコン`、`その他` のいずれかで絞る。表示用の別名や未定義のChoice値を作らない。
- メーカーまたは型番の確認には `Manufacturer` と `ModelSpec` を用いる。`ModelSpec` と `WarrantyNote` は Note 列のため、対象環境でのフィルタ可否を確認し、できない場合に代替の列・Choice値・機械値を追加しない。
- 共有ビューを新設・公開する場合は、名称、表示列、フィルタ、公開範囲が現行スキーマに定義されていないため、オーナー確認後に別PRで扱う。

## 6. 物件詳細画面との関係

2026-12-09承認の方針では、物件詳細画面に業者・メーカーの入力欄を設ける。設備メーカー一覧は、対象物件の `PropertyEquipment` レコードを `Property` / `PropertyCode` で関連付けて表示する想定である。物件ごとに横持ちの列を増やすのではなく、設備ごとの縦持ちレコードを一覧として扱う。

この方針は画面の具体的なUI、入力先、表示列、保存方法、編集権限、実装時期を定めるものではない。`Vendors` はメーカーの業者マスタ、`PropertyEquipment` は物件に設置された設備のメーカー・型番・仕様・保証を記録する責務として区別し、画面からの入力で相互レコードを自動作成するとは扱わない。

## 7. オーナー確認事項

- `WarrantyNote` に保証期限を記録する際の書式、変更前の保証情報の保持方法、期限到来の通知・自動更新の要否。現行スキーマに保証期限専用の日付列はない。
- 同一物件で同じ設備区分の設備が複数ある場合のタイトルの識別方法、設備の交換・撤去・物件付け替え時の履歴管理と重複解消手順。
- `CustomerCode`・`WorkCode` をどの契機で設定・更新するか、および日常入力での責任者。現行スキーマではいずれも任意である。
- メーカーが `Vendors` に未登録の場合の登録責任、`Vendor` / `VendorCode` の同期方法、メーカー名変更時の扱い。
- 物件詳細画面の業者・メーカー入力欄について、具体的なUI、入力先、表示列、編集権限、実装時期。承認済み方針は参照するが、本書では未定義の画面仕様を補わない。
- 物件別・設備区分別の共有ビューの正式名称、表示列、フィルタ、公開範囲、作成時期。現行 `PropertyEquipment` の `lists.json` にはビュー定義がない。

未確定事項を未定義の列、Choice値、仮のURL、または機械値で補わない。スキーマ・ビュー・画面・自動化の変更は本docs PRと分離して扱う。
