# Excel v3 移行ランブック（v1 使用中の状態から）

> [!CAUTION]
> **手順書のみ・未実行・要PO承認**。本PRでは SharePoint・xlsx・権限・資格情報に一切触れない。実行は [EXCEL_V3_APPLY_PROCEDURE_PO_APPROVAL](../dashboard/EXCEL_V3_APPLY_PROCEDURE_PO_APPROVAL.md) の承認ゲート後。Refs #60 #112
> 設計: [excel_v3_differential_plan](excel_v3_differential_plan.md) / 検証: [excel_v3_test_plan](excel_v3_test_plan.md) / 既存手順: [EXCEL_V3_SETUP_PROCEDURE](../dashboard/EXCEL_V3_SETUP_PROCEDURE.md)・[TROUBLESHOOT](../dashboard/EXCEL_V3_TROUBLESHOOT.md)（本書はそれらに Payments 等を加えた**上位手順**。重複する細部は参照）

対象環境は承認された **sandbox（検証）サイト**のみ。本番サイトへの適用は別承認。前提: デスクトップ版 Excel（M365 Apps）。

## 1. 事前確認（作業前）

| # | 確認 | 期待 | 不一致時 |
|---|---|---|---|
| 1 | Excel が M365 Apps（ファイル→アカウント） | 「Microsoft 365 Apps」 | 中止。Excel 2016 以前は SharePoint 接続・SSO が使えない場合あり |
| 2 | sandbox サイトの閲覧権限 | 対象リストを開ける | 中止し PO へ（権限は変更しない） |
| 3 | 対象リストが sandbox に**実在**し、データがある | CustomersV1/Properties/WorkHistory、Payments（PR #221 の schema を適用済みであること） | Payments が無ければ Payments 接続（§5）は**スキップ**。リスト作成は本作業の範囲外 |
| 4 | schema が `lists.json` と一致 | `tools/schema_diff` の結果が差分0 | 差分があれば Excel 接続前に解消（列が無いと M がエラー/空になる） |
| 5 | 各リストの**件数を記録**（SharePoint 側） | テスト T1 の基準値 | — |
| 6 | PO 確認事項（[差分計画 §7](excel_v3_differential_plan.md) #1〜#10）が回答済み | 決定済み | 未決のものは既定案で進めず PO に確認 |
| 7 | **M コード修正の別PRがマージ済み**（§4.3 実行開始前提条件） | マージ済み | **移行を開始しない**（金額・物件名が null 表示になる） |

## 2. 作業の流れ（概要）

```
1 事前確認 → 2 バックアップ(v1保存) → 3 v3 を別名で配置 → 4 接続先設定(M)
 → 5 Payments 接続追加 → 6 初回リフレッシュ → 7 テスト → 8 周知・切替
                       └────── 失敗時は §7 切り戻し ──────┘
```

## 3. バックアップ手順（v1 を参照用に保存）

**v1 は上書き・削除しない。** v3 は別ファイルで運用し、v1 はそのまま稼働させる（並行期間）。

1. v1 の所在を記録（SharePoint ドキュメントライブラリのパス、ファイル名、最終更新日時、サイズ）。v1 は PR #96 で SharePoint にアップロード済みの `CRM_役割別ダッシュボードv1_架空.xlsx`。
2. バージョン履歴を確認（SharePoint の「バージョン履歴」で現在版の番号を記録）。
3. v1 を**同じライブラリ内の別フォルダ**（例 `archive/`）または別名（`…v1_架空_退避YYYYMMDD.xlsx`）に**コピー**（移動ではなくコピー）。作成先は PO 承認のフォルダ。
4. コピーを開いて開けることのみ確認（編集・保存しない）。読み取り専用にしたい場合は ライブラリ設定ではなく**運用ルール**（編集禁止の周知）で扱い、権限は変更しない。
5. v2 も同様にコピー（v2 使用中メンバーがいる場合）。
6. 確認: ファイル数が +コピー分のみ増え、元ファイルの更新日時が変わっていない。

> ローカル保管: リポジトリの `dist/dashboard/` に v1/v2/v3 雛形がある（Git 管理）。顧客実データを含む xlsx は**リポジトリに入れない**（v3 で実データを取り込んだ後のファイルは SharePoint 上のみ）。

## 4. v3 の配置と Power Query データソース定義

### 4.1 配置
1. 承認された sandbox ライブラリに v3 を**新規ファイル**としてアップロード（同名があれば**中止**。上書きしない）。
2. 共有・権限は変更しない。確認: ファイル数 +1 のみ。

### 4.2 接続先（データソース定義）

| 項目 | 値 |
|---|---|
| コネクタ | `SharePoint.Tables(SiteUrl, [ApiVersion = 15])`（Excel 標準の SharePoint リストコネクタ） |
| `SiteUrl` | `https://<テナント>.sharepoint.com/sites/<sandbox>`（**`/Lists/` の手前まで**。末尾 `/`・`AllItems.aspx`・`?…` は付けない） |
| リスト指定 | `Site{[Title = "<リスト名>"]}[Items]`（リスト名は表示名と**完全一致**） |
| 認証 | 組織アカウント（Entra ID）。初回更新時にサインイン。SSO 済みなら自動 |
| 資格情報の保存 | Excel の「データ ソースの設定」に PC 単位・サイト URL 単位で保存 |
| 権限 | ユーザー自身の閲覧権限で取得（見える行はユーザーの権限に従う）。サービスアカウント・アプリ登録・シークレットは**使わない** |
| 追加コスト | なし（§8） |

> 注意: 既存雛形の `Title = "CustomersV1"` 等は**内部名**で書かれている。SharePoint 実機の「リスト名」（Title）は `lists.json` の表示名（`顧客V1(検証用)`、`入金管理` 等）になっている場合があるため、**URL 内の `/Lists/<…>/` で実際のリスト名を確認**してから設定する（[TROUBLESHOOT §2](../dashboard/EXCEL_V3_TROUBLESHOOT.md)）。キー不一致は `Expression.Error: キー…に一致する行が見つかりません`。

### 4.3 取得列（`lists.json` の内部名）

> [!CAUTION]
> **実行開始前提条件（必須）**
> 1. **別PRで v3 雛形の M コード修正が merged されていること**。修正内容:
>    - `SalesAmountMillionYen` → `Amount` に変更
>    - `PropertyName` → `BuildingName` に変更
>    - `MissingField.UseNull` で黙殺していた不明列を、実 schema（`lists.json`）の列名に修正（あわせて `MissingField.Error` 化）
> 2. **別PR未完了の状態で本 v3 移行を開始してはならない。** 現雛形のまま実行すると、Excel 上で金額・物件名が **null（空）表示**になり、エラーも出ないため気づけない。
> 3. 別PRの期限は [差分計画 §7 #7](excel_v3_differential_plan.md) で PO が決定する（未決なら移行開始日も未確定）。

**実行前チェックリスト（すべて ✔ で §5 以降へ進む）**

| ✔ | 確認 | 方法 |
|:-:|---|---|
| ☐ | M コード修正の別PRが **main にマージ済み** | PR の状態を GitHub で確認。マージ SHA を記録 |
| ☐ | 使用する v3 ファイルが**マージ後に再生成**したもの（旧雛形ではない） | 生成日時・コミットを記録。`SalesAmountMillionYen`／`PropertyName` が M コード内に残っていない |
| ☐ | M コードの全取得列名が `lists.json` の内部名と一致 | 各クエリの `Table.SelectColumns` の列名を `lists.json` と1つずつ照合（または別PRのオフラインチェック結果）。不一致が 0 |
| ☐ | `MissingField.Error` になっている（`UseNull` が残っていない） | M コードを目視（詳細エディター） |
| ☐ | sandbox のリスト実体が `lists.json` と一致 | `tools/schema_diff` 差分 0（§1 #4） |

1 つでも ☐ なら**中止**し、PO へ報告する。

- 列は `Table.SelectColumns` で**必要な内部名だけ**選ぶ。`MissingField.Error` を使い、列欠落を黙って null にしない（差分計画 §2.4）。
- 雛形の `SalesAmountMillionYen`→`Amount`、`PropertyName`→`BuildingName` の置換が必要（雛形の修正は別PR）。置換前の雛形のまま接続すると金額・物件名が空になる点に注意。
- Lookup 列（`Customer`/`Property`/`WorkId` 等）と User 列（`*Person`）は**選ばない**。結合は `CustomerCode`／`PropertyCode`／`WorkCode`／`OpportunityCode`（Text）。

## 5. Payments 接続の追加手順

前提: sandbox に `Payments`（入金管理）が存在し、閲覧権限がある。無ければ**ここで中止**（リスト作成・権限付与は別PR/別承認）。

1. データ → データの取得 → SharePoint Online リストから…（または既存クエリの複製）→ `SiteUrl` を入力。
2. ナビゲーターで **`入金管理`（または Payments）** を選択 →「データの変換」。
3. Power Query エディターで次を設定:
   - 列選択: `PaymentId, WorkCode, CustomerCode, PaymentType, PaymentStatus, InvoiceDate, DueDate, ReceivedDate, Amount, ReceivedAmount, PaymentMethod`（`MissingField.Error`）。
   - **`BankAccount`／`Memo` は取り込まない**（機微情報・個人情報の可能性。Excel は配布されやすい）。
   - 型: 日付3列=日付、`Amount`/`ReceivedAmount`=数値（通貨は円整数）。
   - 結合: `WorkHistory` と `WorkCode` で LeftOuter（Payments を左）。結合後に `WorkHistory` 側の不要列は展開しない。
   - フィルター: 金額集計用クエリでは `PaymentStatus <> "取消"`。
4. クエリ名を `Payments` にし、「閉じて次に読み込む」→ 既存シート `入金データ` のテーブルへ。
5. 接続のプロパティ →「ファイルを開くときにデータを更新する」ON（他クエリと同じ）。
6. 確認: 行数が SharePoint の Payments の件数と一致（取消行の扱いを含めて [T1](excel_v3_test_plan.md)）。

## 6. 初回リフレッシュ手順

1. 順序: `CustomersV1` → `Properties` → `WorkHistory` → `Payments`（Payments は WorkHistory に依存するため最後）。
2. データ →「すべて更新」（`Ctrl+Alt+F5`）。右下ステータスで完了を待つ。長時間かかる場合は中断せず待つ（実測は [T3](excel_v3_test_plan.md)）。
3. 完了後に [テスト計画](excel_v3_test_plan.md) T1〜T5 を実行。
4. 保存。以降の更新: 開く時（自動）／`Ctrl+Alt+F5`／定期（Excel を開いている間のみ、10 分以上推奨）。ブラウザ版 Excel では更新不可。

### エラー時の一次対応（詳細は [TROUBLESHOOT](../dashboard/EXCEL_V3_TROUBLESHOOT.md)）

| 症状 | 切り分け |
|---|---|
| `Access denied` / 401 / 403 | データ ソースの設定→アクセス許可のクリア→再サインイン。権限が無ければ PO（権限は変更しない） |
| `Expression.Error: キー…に一致する行` | リスト名の不一致（§4.2 注意） |
| `Expression.Error: 列 '○○' が見つかりません` | SharePoint 側で列の内部名が変わった/削除された。`tools/schema_diff` で差分確認。**列を作り直さず**schema 側の整合を PO と協議 |
| 金額・件数が 0 / 空 | `MissingField.UseNull` の黙殺、選択肢の綴り違い（差分計画 §2.2・§2.4） |
| `DataSource.Error … 404` | SiteUrl の誤り |
| 入金データだけ空 | Payments 閲覧権限なし、または Payments 未作成（エラーにならない場合あり） |

## 7. 切り戻し（ロールバック）

v1 を一切変更しないため、切り戻しは「v3 を使わない」だけで完結する。

| 状況 | 切り戻し |
|---|---|
| 初回リフレッシュ失敗・数値不一致 | v3 を閉じて**保存せず**破棄 → 作業前のファイル（§3 のコピーまたは未更新の v3）に戻る。v1 で運用継続 |
| 保存後に不整合が判明 | SharePoint のバージョン履歴から v3 を直前版へ復元（v3 自身のみ）。v1/v2 は触らない |
| Payments だけ失敗 | `Payments` クエリと `入金データ`/`入金サマリー` を削除し、段階1の3リスト構成で継続（他クエリに影響しない順序のため） |
| 全面撤回 | v3 ファイルを PO 承認のうえ削除（バージョン履歴・ごみ箱で復元可能）。**v1 の退避コピーは残す** |

- 切り戻し判断の基準（PO 承認時に確定）: 例）T1 件数が不一致のまま原因不明／認証が通らない／整合チェックが NG。
- 切り戻しで SharePoint のリスト・権限・schema には触れない（変更していないため）。

## 8. M365 範囲でのコスト確認

| 項目 | 必要なもの | 追加コスト |
|---|---|---|
| Power Query | Excel（M365 Apps デスクトップ）標準機能 | なし |
| SharePoint リスト接続 | SharePoint Online の閲覧権限（既存 M365 ライセンス） | なし |
| 認証 | Entra ID（既存） | なし |
| 更新 | Excel を開いて実行（サーバー側スケジュールなし） | なし |
| **不要なもの** | Power BI／Premium／オンプレゲートウェイ／Power Automate Premium コネクタ／サービスアカウント | 使わない |

- Excel を閉じている間は更新されない。サーバー側の自動更新が必要になった場合は Power Automate／Power BI を**別途検討・要承認**（本計画の範囲外）。
- SharePoint のリストビューしきい値（5,000 件）: Power Query の SharePoint コネクタは通常ページング取得できるが、大規模時の挙動は**未検証**（現状の件数規模では問題なしと想定。件数が数千件に達したら T3 で再計測）。

## 9. 周知文面（配布用の骨子）
- 開くたびに自動で最新化されます（「コンテンツの有効化」を押してください）。
- 最新化: `Ctrl+Alt+F5`。デスクトップ版 Excel のみ。
- 見える行はご自身の SharePoint 閲覧権限に従います。入金シートは権限のある方のみ。
- `データ` 系シートは手入力しない（更新で上書き）。数値がおかしい時は編集せず管理者へ。
- 旧 v1/v2 は参照用に残してあります。
