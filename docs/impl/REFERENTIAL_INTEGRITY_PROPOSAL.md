# 参照整合性・削除保護の変更提案（Issue #22）

状態: **設計とオフライン検査のみ。** SharePoint/M365 には接続せず、`provisioning/schema/lists.json`、PR #24 の executor、既存 List を変更しない。この文書の AfterCases とスキーマ拡張は、PO 承認後に**別 Draft PR**で実施する変更提案である。

対象の正本は PR #25（`c6e8511` 時点）の検証用 v1 スキーマである。現在の `CustomersV1`、`Properties`、`WorkHistory` の3 List は維持する。PR #25 は未マージなので、この PR も main へ単独でマージして実行可能にするものではない。

## 1. 結論

- 物理削除の既定方針は **Restrict（子が1件でもあれば親を削除不可）** とする。Cascade delete は工事履歴・アフター履歴を失わせるため採用しない。
- v1 の3 Lookup はインデックス済みだが、現行 `lists.json` には `RelationshipDeleteBehavior` がなく、PR #24 の executor も設定しない。従って、実機で親削除が拒否される保証は**ない**。
- SharePoint の Lookup 制約を一次防御、UI/将来アプリの削除前照会を二次防御、`tools/integrity/referential_integrity.py` の定期照合を検出統制とする。文字列ミラー列だけでは SharePoint の参照整合性は強制できない。
- アフターは PR #25 で v1 対象外であり、既存スキーマに追加しない。将来の `AfterCases` は顧客を必須、物件・工事を任意の親として提案する。

## 2. 現状評価（PR #25、変更なし）

| 子 List | 親 | Lookup / 文字列ミラー | 必須 | 現状の参照整合性 |
|---|---|---|---|---|
| `Properties` | `CustomersV1` | `Customer` → `CustomerId` / `CustomerCode` | 両方必須 | Lookup は親選択を助けるが、削除制限・Lookupと文字列の同値検証は未設定 |
| `WorkHistory` | `CustomersV1` | `Customer` → `CustomerId` / `CustomerCode` | 両方必須 | 同上 |
| `WorkHistory` | `Properties` | `Property` → `PropertyId` / `PropertyCode` | 両方任意 | 過去工事の物件不明を許容。片方だけ入力・別顧客の物件選択を schema だけでは防げない |
| `AfterCases`（提案） | `CustomersV1` | `Customer` → `CustomerId` / `CustomerCode` | 両方必須 | 未実装 |
| `AfterCases`（提案） | `Properties` / `WorkHistory` | `Property` / `PropertyCode`、`Work` / `WorkCode` | いずれも任意 | 未実装。入力時に同一顧客配下か検査する |

`CustomerCode` / `PropertyCode` は、Power Query や復旧後の結合に必要な業務IDであり残す。ただし Lookup の変更で文字列列が自動同期する設計ではない。現行 E2E 計画の R-07/U-05 が予見するとおり、SharePoint 標準フォームから不一致を保存できる可能性がある。

## 3. SharePoint Lists とアプリ側の責任境界

| 制御 | SharePoint Lists の関係制約 | アプリ/UI・運用の保護 | オフライン検査 |
|---|---|---|---|
| 親の物理削除 | 子 Lookup に `RelationshipDeleteBehavior=Restrict` を設定し、サーバー側で拒否する | 削除ボタンを表示せず、削除 API の前に子件数を表示する | `delete_blockers()` が Lookup とミラーの両方を走査 |
| 子の親参照 | Lookup が存在する親の選択を強制する | `Customer` 選択時に `CustomerCode` を同じ値で書く。物件候補を顧客で絞る | `find_integrity_issues()` が孤児・ミラー不一致・別顧客の物件を検出 |
| 物件/工事の任意参照 | 任意 Lookup は空を許す | Lookup と文字列は「両方空」または「両方同値」に限定 | `PARTIAL_*_RELATION` / `MISMATCH_*_MIRROR` |
| 権限 | 削除制限の設定には管理権限が必要 | 一般メンバーに物理削除権限を付与しない（権限レベルは別承認） | エクスポートを読取専用で照合。権限変更はしない |

SharePoint の Lookup フィールドは `RelationshipDeleteBehavior=Restrict` により、子が参照する親の削除を防げる。`Restrict` / `Cascade` は、Lookup がインデックス済み、単一値、同一 Web の List を指すことが前提である。`None` は制約なしであり、現在のスキーマはこれを明示していない。出典: [SharePoint Field schema](https://learn.microsoft.com/sharepoint/dev/schema/field-element-field) と [RelationshipDeleteBehavior protocol](https://learn.microsoft.com/en-us/openspecs/sharepoint_protocols/ms-wssfo3/a437c710-184d-4b4d-a292-4cec25a2825f)。

これは **Lookup 値** にだけ効く。`CustomerCode` / `PropertyCode` / `WorkCode` は Text なので、孤児・相互不一致・顧客横断参照はアプリの入力保護と定期照合で扱う。制約設定の可否・管理権限・既存 List が大きい場合の挙動はサンドボックスで要検証であり、本PRでは設定しない。

## 4. 削除方針

1. 通常運用は物理削除ではなく、名寄せ対象なら `DedupState=統合済` と `MergedIntoId` を使う。既存子の付替えは承認済みの手順・監査記録ができるまでは実施しない。
2. 親を物理削除する例外操作は、`Properties`、`WorkHistory`、将来の `AfterCases` が0件であることを確認してから行う。親の直下だけでなく、ミラー列だけが一致する不整合行も削除をブロックする。
3. UI の事前照会は便利だが、同時更新との競合（TOCTOU）を防げない。最終判定は SharePoint の `Restrict` 失敗を成功として扱い、エラー時に再照会する。アプリの事前照会を通ったことを削除の根拠にしない。
4. 物件は工事履歴・アフターが0件になるまで、工事はアフターが0件になるまで物理削除しない。Cascade は採用しない。
5. 既に孤児が見つかった場合は、削除・自動修復を止め、検出結果、対象ID、復元可能性を Issue #22 に記録する。実顧客データを使って照合しない。

## 5. 将来のスキーマ変更提案（このPRでは未実装）

### 5.1 v1 の Lookup 拡張

既存の3 Lookup に、プランナーと executor が明示的に扱える設計を追加する。現行 `FIELD_KEYS` は未知キーを拒否するため、単に JSON に属性を足してはならない。次の変更は `schemaVersion=2`、PR #24 planner/executor の対応、既存スキーマテストの改訂を**同じ独立 Draft PR**で行う。

```json
{
  "relationshipDeleteBehavior": "Restrict",
  "allowMultipleValues": false
}
```

対象は `Properties.Customer`、`WorkHistory.Customer`、`WorkHistory.Property`。いずれも現在 `indexed: true` であるが、実機で単一値 Lookup であることと、設定が適用・再実行可能であることを確認する。`RelationshipDeleteBehavior` は `Restrict` だけを許可し、`Cascade` を CI テストで拒否する。

この変更は既存 `CustomersV1` を変更するテナント操作になるため、PR #23 の承認ゲートとサイト作成後の実機検証が前提である。PR #25 を書き換えず、main に取り込まれた後の後続 PR とする。

### 5.2 AfterCases（v2、提案）

| 列 | 種別 | 必須 | 制約 |
|---|---|---|---|
| `AfterCaseId` | Text | はい | unique + indexed。不変 |
| `Customer` / `CustomerCode` | Lookup → `CustomersV1.CustomerId` / Text | はい | 単一値 Lookup、Restrict、両者同値 |
| `Property` / `PropertyCode` | Lookup → `Properties.PropertyId` / Text | いいえ | 両方空または同値。入力時に顧客が一致 |
| `Work` / `WorkCode` | Lookup → `WorkHistory.WorkId` / Text | いいえ | 両方空または同値。入力時に顧客・物件が一致 |
| `AfterStatus` | Choice | はい | 値・保持期間・保証内/有償の定義は PO 決定後 |

`AfterCases` の具体的な選択肢、金額・連絡先の列、保持期間、権限は Q6/Q8/Q13/P3/P4 の未決事項である。この表はそれらを決めたことを意味しない。`AfterCases` の3 Lookup も Restrict とし、アフター履歴を誤って削除させない。

## 6. オフライン検査の契約

`tools/integrity/referential_integrity.py` は、SharePoint API・認証・書込みを持たない stdlib の検査器である。JSON export を入力にし、見つけた問題を JSON で出力する。

```text
python -I tools/integrity/referential_integrity.py --input export.json
```

- 正常なら exit 0、整合性問題ありなら exit 2。入力不能は exit 1。
- `customers` / `properties` / `work_history` を v1 として検査し、`after_cases` があれば将来の契約として追加検査する。
- 孤児、Lookupと文字列IDの不一致、片側だけの任意参照、物件と顧客の横断、工事とアフターの横断、ID重複を識別する。
- `delete_blockers(data, parent_type, parent_id)` は削除の事前確認に使える子行を返す。ただし権限判定・SharePoint の原子的な制約の代替ではない。
- SharePoint の export は Lookup の**業務ID**を `Customer` / `Property` / `Work` に正規化してから与える。標準 export が表示名または数値 List item ID だけを返す場合の変換は、ローダー/実機検証の別設計事項である。

## 7. 実機検証・既存計画への対応

| 対応 | 目的 | 状態 |
|---|---|---|
| E2E R-01〜R-03 | Lookup、文字列ミラー、親子の一致 | 既存シードは本検査器でも PASS。実機は要検証 |
| E2E R-07 / U-05 | Lookupと文字列IDの不一致を保存できるか | 要検証。保存できても本検査器は検出する |
| E2E X-03 / X-04 / X-06 | 親削除、復元、子→親の削除順 | Restrict 導入前後に要検証。孤児なら安全性 FAIL |
| PR #26 V23 | 不一致のエクスポート比較 | 本検査器が比較の再現可能な実装を提供 |
| PR #26 V19 / V20 | 削除不可のカスタム権限とコミュニケーションサイトの挙動 | 別の権限設計。Restrict の代替ではない |
| PR #26 V22 | `Amount` の露出 | 参照整合性では解決しない。List/権限境界の課題 |

テナントに対する試験は、サンドボックス作成、管理者同意、許可サイト、テストアカウントのゲートをすべて通過した後だけに行う。この PR のテストはすべてローカルである。

## 8. 受入条件と残課題

後続スキーマ PR は、少なくとも次を満たすこと。

1. `Restrict` が指定された Lookup は indexed / single-value / same-Web であることを静的に検査する。
2. v1 の3 Lookup と v2 の AfterCases Lookup がすべて `Restrict` で、`Cascade` が0件であることを検査する。
3. planner は `relationshipDeleteBehavior` と冪等に比較し、executor は既存の別設定を黙って上書きしない。
4. 1000件規模の合成 export を本検査器に通し、孤児・不一致が0件であることを確認する。
5. 失敗時の削除・作成ログと、復元の責任者を Issue #22 に記録する。

残る BLOCKED/要検証事項: SharePoint Online の該当テナントでの関係制約設定権限、既存 List のサイズ制約、標準フォームからのミラー同時更新、削除拒否の UI/API エラー、復元時の Lookup 挙動、AfterCases の業務要件と権限である。

## 9. 自己レビュー記録

- スコープ: `lists.json`、PR #24 の provisioning 実装、M365 テナントには変更なし。
- 既存 v1 スキーマを読み、現行3 Lookup が index 済みで、削除動作のキーが未定義であることを確認した。
- 既存の決定「v1 は統合・削除をしない」と矛盾しない。ここでの Restrict は例外的な物理削除を安全側に止めるための将来拡張である。
- `AfterCases` は v1 対象外であることを明記し、仮のスキーマを実装・プロビジョニングしていない。
- ローカル unit test で正常な既存シード、孤児・不一致・横断参照・削除ブロック・非破壊性を確認する。
