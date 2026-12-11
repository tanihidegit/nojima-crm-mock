# 協力業者一覧（Vendors）日常運用手順 runbook

> 状態: 運用手順（docs のみ・LOW）。本書は [`provisioning/schema/lists.json`](../../provisioning/schema/lists.json) の `Vendors` を列定義の正本として参照し、スキーマ、コード、テナント、権限、実データを変更しない。Refs #60。
>
> 業者IDの表記・採番は[業務ID採番・タイトル表記ルール](../conventions/business_id_naming.md)、工事別の業者割当は[協力業者割当運用手順](subcontract_assignment_runbook.md)、工事履歴の業務全体は[工事履歴日常運用手順](workhistory_runbook.md)、商談から工事への遷移条件は[商談→工事遷移フロー仕様](opportunity_to_work_transition.md)を参照する。

## 1. 役割と基本原則

`Vendors` は協力業者・設備メーカー・建材商社などの業者マスタである。`SubcontractAssignments` の `Vendor` Lookup（`Vendors.VendorId` を参照）の候補元であり、物件詳細画面で表示する業者情報の元になる。業者名、担当者、電話番号、メールアドレスを割当行へ複製せず、正本である `Vendors` を更新する。

物件ごとの施工担当は `Vendors` 単体ではなく `SubcontractAssignments` で管理する。物件詳細の業者一覧は、対象物件に紐付く割当を参照して表示する関係であり、業者マスタへの登録だけで物件への割当を作成したことにはならない。

業者IDの重複、既存業者との重複候補、必須列の値が不明な場合は、推測で新規登録・上書きをしない。`VendorId` は SharePoint の item ID ではなく業務IDであり、既存IDを変更・再利用しない。

## 2. 現行スキーマの列契約

次表は `lists.json` の `Vendors.fields` の全列である。Choice 列には、表の完全一致する値だけを設定する。

| 内部名 | 表示名 | 型 | 必須 | 選択肢 / 日常運用での扱い |
|---|---|---|:---:|---|
| `VendorId` | 業者ID | Text | はい | `V0001` からの連番。重複・再利用不可 |
| `VendorName` | 業者名 | Text | はい | 正式な業者名を入力 |
| `VendorNameNormalized` | 正規化業者名 | Text | はい | 名寄せ・検索用。生成・入力規則はオーナー確認事項 |
| `VendorType` | 業者区分 | Choice | はい | `法人` / `個人事業主` / `未確認` |
| `Status` | 利用状況 | Choice | はい | `有効` / `休止` / `終了` |
| `VendorRole` | 取引先区分 | Choice | いいえ | `協力業者` / `設備メーカー` / `建材・商社` / `その他` |
| `MainTrades` | 主対応工種 | Note | いいえ | 自由記述。Choice 値は定義されていない |
| `ContactPerson` | 担当者 | Text | いいえ | 業者側の窓口担当者を入力 |
| `Phone` | 電話番号 | Text | いいえ | 連絡先電話番号を入力 |
| `Email` | メールアドレス | Text | いいえ | 連絡先メールアドレスを入力 |
| `Notes` | 備考 | Note | いいえ | 業者に関する補足を記録 |

`VendorRole` は取引先としての区分であり、法人・個人事業主という属性を表す `VendorType` と混同しない。`MainTrades` は Choice 列ではないため、Choice のような固定選択肢を作成・表示・入力しない。`SubcontractAssignments.TradeSubcategory` の工種 Choice とも別列である。

## 3. 業者レコードの起票

1. `VendorId` と `VendorName` で既存の業者を検索し、同一業者・重複候補・採番済みIDがないことを確認する。
2. 既存の最大業者IDを確認し、未使用の次の連番を `V0001` から4桁ゼロ埋めで `VendorId` に設定する。例えば `V0001` の次は `V0002` とする。既存IDの変更・再利用はしない。
3. `VendorName` に確認済みの業者名を入力する。必須の `VendorType` は `法人` / `個人事業主` / `未確認` から実態に合う値を、`Status` は `有効` / `休止` / `終了` から実際の利用状況を選ぶ。Choice の既定値はスキーマで定義されていないため、作成時に状態を明示して選ぶ。
4. 取引先区分を確認し、`VendorRole` に `協力業者` / `設備メーカー` / `建材・商社` / `その他` のいずれかを完全一致で選ぶ。主対応工種は `MainTrades` に確認済みの内容を記録する。`MainTrades` には固定のChoice値がないため、未定義の工種コードや機械値を補わない。
5. 確認済みの場合に限り、`ContactPerson`（担当者）、`Phone`（電話番号）、`Email`（メールアドレス）、`Notes`（備考）を入力する。未確認の連絡先や個人情報を推測で補完しない。
6. `VendorNameNormalized` は必須列である。正規化値の生成者・表記規則・更新責任は現行スキーマに定義されていないため、承認済みの入力方法がない環境では値を推測して保存せず、オーナー確認へ回す。
7. 保存後、`VendorId`、`VendorName`、`VendorType`、`Status`、`VendorRole` と連絡先を再確認する。候補選定に使う業者は、事実に基づき `Status=有効` となっていることを確認する。

## 4. 業者情報の更新

1. `VendorId` と `VendorName` で対象業者を特定し、同名の別業者や重複候補でないことを確認する。
2. 担当者変更は `ContactPerson`、電話番号変更は `Phone`、メールアドレス変更は `Email` の該当列だけを、確認済みの最新情報に更新する。補足が必要な場合は `Notes` に記録する。
3. 実際の取引関係または主対応工種が変わったときだけ、`VendorRole` または `MainTrades` を更新する。`VendorType` と `Status` は実態に基づき、表にあるChoice値だけを用いる。
4. `VendorId` は更新しない。業者名変更時の `VendorNameNormalized` の更新方法、統合・重複解消、休止・終了後の割当済みレコードの扱いは、本書で推測して変更しない。

## 5. 一覧ビューの活用

現行 `lists.json` の `Vendors` には保存済みのビュー定義がない。日常確認では、対象環境で利用できる標準の検索・一時フィルタを使い、次を目安にする。

- `VendorRole` を `協力業者`、`設備メーカー`、`建材・商社`、`その他` で表示し、取引先区分別に候補を確認する。
- `Status=有効` を基本に絞り、休止・終了の業者を新しい割当候補に選ばない。
- 工種別の候補確認では `MainTrades` の記載を参照する。`MainTrades` は Note 列なので、対象環境でフィルタできない場合は、未定義のChoice値・別列・機械値を追加して代用しない。
- 永続的な工種別ビューや取引先区分別共有ビューを追加・公開する場合は、現行スキーマにビュー定義がないため、オーナー確認後に別PRで扱う。

## 6. SubcontractAssignments との連携

工事別に協力業者を手配するときは、先に `Vendors` に正しい業者レコードがあることを確認する。`SubcontractAssignments` の新規割当では `Vendor` に `Vendors.VendorId` を選び、同じ業者IDを `VendorCode` に記録する。候補選定では `VendorRole=協力業者`、`Status=有効`、`MainTrades` を補助情報として確認する。

`SubcontractAssignments` は物件ごとの「1物件 × 1工種 × 1業者」の割当を保持する。38工種保持方針に対する具体的な工種の選択・割当行の起票・変更は、本書で定義せず[協力業者割当運用手順](subcontract_assignment_runbook.md)に従う。割当行には業者名・担当者・連絡先を複製せず、連絡時は `Vendors` の `ContactPerson`、`Phone`、`Email` を参照する。

## 7. 物件詳細画面との関係

2026-12-09 承認の方針では、物件詳細画面に業者・メーカーの入力欄を設ける。`Vendors` はその入力・表示で参照する業者マスタであり、物件別の施工業者一覧は `SubcontractAssignments` の関連一覧を通じて表示する。

設備メーカーは `Vendors` に `VendorRole=設備メーカー` として登録できるが、設備のメーカー・型番・仕様・保証は `PropertyEquipment` の責務である。業者登録、設備登録、工事別割当はそれぞれ別操作であり、登録だけで相互のレコードを自動作成しない。画面の具体的な入力先、表示条件、保存方法は本PRの対象外である。

## 8. オーナー確認事項

- 必須の `VendorNameNormalized` の生成・入力・更新責任、および業者名変更・重複統合時の運用。現行スキーマには規則がないため、機械値を推測しない。
- `MainTrades` は現行スキーマで Note（Choice値なし）である。固定の主対応工種選択肢を必要とするか、または `SubcontractAssignments.TradeSubcategory` の工種とどう対応させるか。
- `Vendors` の工種別・取引先区分別の共有ビューの正式名称、公開範囲、作成タイミング。現行スキーマにはビュー定義がない。
- 休止・終了の業者が既存の `SubcontractAssignments` や物件詳細の一覧に残る場合の表示・交代手順。
- 物件詳細画面の業者・メーカー入力欄について、具体的なUI、入力先、表示条件、編集権限、実装時期。承認済み方針は参照するが、本書では未定義の画面仕様を補わない。
