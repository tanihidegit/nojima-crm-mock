# Power Apps 顧客カルテ 2,000件委任上限 改善設計書＋数式修正案（P0#3）

> **対象アプリ**: `野島建設CRM_顧客カルテ_検証v01`（App ID: `10158858-4777-463e-9f0d-d21a582b28d3`、対象画面: `Screen1`）  
> **対象データソース**: SharePoint sandbox サイト（`https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`）の `'顧客V1(検証用)'`（内部名 `CustomersV1`、2026-12-29 時点 2,484 件）および `'社内担当者マスタ'`（内部名 `InternalStaffMaster`）  
> **本 PR の範囲と制約**: 設計書・`fx.yaml` 修正案・オフライン静的検証の追加のみ。**SharePoint 実環境の変更・Power Apps の実機公開は実施しない。**

---

## 1. 背景と課題（P0#3）

2026-12-29 の Wellness（ドッグラン）顧客データ統合完了時点で、`顧客V1` の総件数は **2,484 件**（`docs/migration/DOGRUN_MIGRATION_SUMMARY_20261229.md`）となっている。  
一方、現行の Power Apps 顧客カルテ（`Screen1`）では、左ペインの顧客ギャラリー `galCustomers.Items` が **`FirstN(..., 2000)`** で明示的に上限 2,000 件に制限されているため、**初期表示の顧客リストで 2,001 件目〜2,484 件目の 484 件に到達できない**問題がある。

さらに現行画面には、業務上もっとも頻出する「**担当営業**」「**事業区分**」「**顧客ステータス**」のサーバー側委任フィルタが未実装であり、検索ボックスへの前方一致入力以外に 2,484 件を絞り込む手段がない。

---

## 2. 現行 `Screen1` の調査結果と `FirstN` 制限箇所の特定

リポジトリ内（`docs/powerapps/` 配下）の全 `Screen1*.fx.yaml` を確認し、以下の箇所で `FirstN(..., 2000)` が設定されていることを特定した。

| ファイル | 行番号 | コントロール・プロパティ | 備考 |
|---|---:|---|---|
| `docs/powerapps/contract_v1/Screen1.published-20261229.fx.yaml` | **L136** | `galCustomers.Items` | **現行最新公開版（ベースライン）** |
| `docs/powerapps/p1_export_v42/Screen1.fx.yaml` | L135 | `galCustomers.Items` | 過去公開版（v42） |
| `docs/powerapps/p1_export_v41/Screen1.fx.yaml` | L135 | `galCustomers.Items` | 過去公開版（v41、`顧客名(正規化)` 検索追加時） |
| `docs/powerapps/p1_export_v40/Screen1.fx.yaml` | L135 | `galCustomers.Items` | v40 で初導入（`P1_CANVAS_V40_DEPLOYMENT.md` L27） |

### 2.1 現行の `galCustomers.Items`（`Screen1.published-20261229.fx.yaml` L136）

```powerfx
FirstN(
    SortByColumns(
        Filter(
            '顧客V1(検証用)',
            IsBlank(Trim(txtCustomerSearch.Text))
                || StartsWith(顧客ID, Trim(txtCustomerSearch.Text))
                || StartsWith(タイトル, Trim(txtCustomerSearch.Text))
                || StartsWith('顧客名(正規化)', Trim(txtCustomerSearch.Text))
        ),
        "CustomerId",
        SortOrder.Ascending
    ),
    2000
)
```

### 2.2 現行実装の構造的問題点

1. **`FirstN(..., 2000)` が Gallery 標準インクリメンタル読込を阻害し、2,000 件で強制打ち切りしている**
   - Power Apps の Vertical Gallery は、`Items` に **委任可能な `SortByColumns(Filter(SharePointリスト, ...), ...)` を直接バインド**した場合、サーバー側ページング（100 件単位の段階取得）により **Data Row Limit（2,000 件）を超えて全件（2,484 件以上）へスクロール到達できる**。
   - しかし `FirstN(..., 2000)` でラップすると、App Checker 上は委任警告が出ないにもかかわらず、取得上限が厳密に 2,000 件で固定され、2,001〜2,484 件目（484 件）が初期表示から切り捨てられる。
2. **サーバー側構造化フィルタ（担当営業・事業区分・顧客ステータス）が未実装**
   - `provisioning/schema/lists.json` 上、`SalesRep`（担当営業）・`BusinessDivision`（事業区分）・`CustomerStatus`（顧客ステータス）はいずれも **`indexed: true`** だが、UI からサーバー側絞込に活用されていない。
3. **件数ラベル `lblSearchTitle.Text`（L81）がインクリメンタル読込前提になっていない**
   - 現行は `"顧客検索・一覧（" & galCustomers.AllItemsCount & "件）"`。`FirstN` 撤去後に 100 件ずつ遅延読込されると、初期表示で「（100件）」と表示され利用者が全 100 件と誤認するリスクがある。
   - なお `CountRows(Filter('顧客V1(検証用)', ...))` は SharePoint コネクタで **非委任（2,000 件上限＋委任警告発生）** のため使用禁止とする。
4. **クリアボタン（`btnClearSearch` L114 / `btnClearAll` L50）の連動範囲**
   - 現状 `Reset(txtCustomerSearch)` のみ。新設 3 ドロップダウンのリセットを含める必要がある。

---

## 3. 委任対応アーキテクチャ設計

### 3.1 `CustomersV1` 対象列のスキーマ・索引・委任可否マトリクス

正本 `provisioning/schema/lists.json`（`CustomersV1`）との照合結果は以下のとおり。

| 表示名（Power Fx） | 内部名（SharePoint） | 型 | 索引 (`lists.json`) | SharePoint 委任演算子 | 用途 |
|---|---|---|---|---|---|
| `顧客ID` | `CustomerId` | Text（必須・一意） | `true` | `StartsWith`, `=`, `SortByColumns` | 検索・昇順ソートキー |
| `タイトル` | `Title` | Text（必須） | 標準列（※5,000件超前に索引確認） | `StartsWith`, `=` | 顧客名検索 |
| `顧客名(正規化)` | `NameNormalized` | Text | `true` | `StartsWith`, `=` | 顧客名検索（新規顧客フォールバック含む） |
| `担当営業` | `SalesRep` | Text | `true` | `StartsWith`, `=` | サーバー側フィルタ（`ddFilterSalesRep`、姓前方一致） |
| `事業区分` | `BusinessDivision` | Choice | `true` | `.Value = ...` | サーバー側フィルタ（`ddFilterDivision`） |
| `顧客ステータス` | `CustomerStatus` | Choice | `true` | `.Value = ...` | サーバー側フィルタ（`ddFilterStatus`） |
| `ID` | `ID` | Counter（主キー） | `true` | **`=` のみ（`>`, `<` は非委任）** | `galCustomers.Default` の `LookUp(..., ID = ...)` |

> **アプリ設定「データ行の制限」（`DefaultConnectedDataSourceMaxGetRowsCount`）の維持**:  
> `docs/powerapps/screen2_salesowner_v77/AppSettings.id-allocation-v77.json` に記載のとおり、他画面の安全条件として設定値 **2000** は変更せず維持する。本改善はデータ行制限の引き上げに依存せず、委任クエリ＋Gallery 標準インクリメンタル読込で 2,000 件超を解決する。

---

### 3.2 サーバー側委任フィルタの追加（担当営業・事業区分・顧客ステータス）

左ペインに 3 つのドロップダウン（`ddFilterDivision`・`ddFilterStatus`・`ddFilterSalesRep`）を追加し、既定値を `"すべて"`（`AllowEmptySelection: =false`）とする。

#### (1) 候補コレクションの初期化（`Screen1.OnVisible`）— 委任警告 0 件設計

```powerfx
ClearCollect(colFilterDivisions, { Value: "すべて" });
Collect(colFilterDivisions, Choices('顧客V1(検証用)'.事業区分));

ClearCollect(colFilterStatuses, { Value: "すべて" });
Collect(colFilterStatuses, Choices('顧客V1(検証用)'.顧客ステータス));

ClearCollect(
    colStaffMasterCache,
    SortByColumns(社内担当者マスタ, "SortOrder", SortOrder.Ascending, "ID", SortOrder.Ascending)
);
ClearCollect(colFilterSalesReps, { Value: "すべて", MatchPrefix: "" });
Collect(
    colFilterSalesReps,
    ForAll(
        Filter(colStaffMasterCache, 有効 = true),
        {
            Value: 担当者名,
            MatchPrefix: First(Split(Trim(Substitute(担当者名, "　", " ")), " ")).Value
        }
    )
)
```

**設計判断の根拠**:
- **`担当営業` に `Distinct('顧客V1(検証用)', 担当営業)` を使わない理由**: `Distinct` は SharePoint で非委任であり、委任警告が発生するうえ先頭 2,000 件しか走査できない。すでにアプリ接続済みの `社内担当者マスタ`（数十名規模）をソースとする。
- **`社内担当者マスタ` を 2 段階取得する理由**: `Filter(社内担当者マスタ, 有効 = true)` を SharePoint へ直接実行すると Boolean 列の委任警告が発生する（`docs/home/SANDBOX_INTERNAL_STAFF_MASTER_UPDATE.md` L110 参照）。先に `SortByColumns(社内担当者マスタ, "SortOrder", ..., "ID", ...)` で全件（数十件）をローカルコレクション `colStaffMasterCache` へ `ClearCollect` し、メモリ上で `Filter(colStaffMasterCache, 有効 = true)` することで **委任警告 0 件** を実現する。
- **`ForAll(..., { Value: 担当者名, MatchPrefix: First(Split(Trim(Substitute(担当者名, "　", " ")), " ")).Value })` を使う理由（P1-2 表記不一致・委任両立設計）**:
  - **表記不一致の解消**: `社内担当者マスタ.担当者名` はフルネーム（例: `若宮 兼太郎`・`友井 裕介`、全角スペース区切り混在あり）である一方、`顧客V1.SalesRep` の実データは姓のみ（例: `若宮`・`友井`・`部長`・`柏原`・`坂下`）が大半を占める。当初案の完全一致（`担当営業 = ddFilterSalesRep.Selected.Value`）ではほぼ全件 0 ヒットになるため、**姓（空白区切り先頭トークン）による `StartsWith` 前方一致**へ変更する。
  - **全角スペース・前後空白の吸収**: `Substitute(担当者名, "　", " ")` で全角スペースを半角へ正規化し、`Trim(...)` で前後・連続空白を除去してから `First(Split(..., " ")).Value` を取得する。これにより「若宮 兼太郎」「若宮　兼太郎」「坂下」「部長」のいずれも正しい前方一致キー（`若宮` / `坂下` / `部長`）へ正規化される（先頭空白による空文字化＝全件誤ヒットも防止）。
  - **委任警告 0 件とインクリメンタル読込の両立**: SharePoint 向け `Filter('顧客V1(検証用)', StartsWith(担当営業, First(Split(...)).Value))` のように `Filter` 述語内へ `First` / `Split` を直接記述すると、Power Apps で非委任警告が発生する。また `galCustomers.Items` 全体を `With(...)` でラップすると Gallery 標準の 100 件単位インクリメンタル読込が阻害される。ローカルコレクション `colFilterSalesReps` 構築時（`Screen1.OnVisible`）に `MatchPrefix` を事前計算し、ドロップダウン `ddFilterSalesRep` に `Value: ="Value"`（表示列をフルネームに固定）を設定することで、`Filter` 側は純粋なスカラー参照 `StartsWith(担当営業, ddFilterSalesRep.Selected.MatchPrefix)` となり、**委任警告 0 件＋2,000 件超ページング＋表記不一致解消**を同時に満たす。
  - **既知のトレードオフと将来整備**: 同姓担当者（例: `佐藤 太郎` と `佐藤 花子`）や片方の姓が他方の接頭辞となるケース（例: `林` と `林田`）は、`顧客V1.SalesRep` 側が姓のみ保持である限り `StartsWith` で同姓／接頭辞側がまとめて抽出される。将来的に `顧客V1.SalesRep` をフルネームまたは `InternalStaffMaster` 参照（Lookup）へ正規化した後は完全一致へ移行可能。
- **`事業区分` / `顧客ステータス` に `Choices(...)` を使う理由**:
  - `Choices('顧客V1(検証用)'.事業区分)` は Choice 列のメタデータを直接読むため委任警告 0 件。
  - PR #361（`06c3c9a`）でスキーマ正本が `["野島建設", "ドッグラン", "Nw"]` へ改称された過渡期においても、接続先 SharePoint の実定義（改称前 `建設`/`ドッグラン`/`建設・ドッグラン`、改称後 `野島建設`/`ドッグラン`/`Nw`）へ自動追従し、ハードコードによる選択肢ドリフトを防ぐ。
- **既存データに関する運用前提・注意事項**:
  1. `DOGRUN_MIGRATION_SUMMARY_20261229.md` のとおり、sandbox の既存顧客 2,484 件のうち 2,180 件は `BusinessDivision` が未設定（空）である。`ddFilterDivision = "すべて"` のときは空値を含む全 2,484 件が返却される。特定区分を選択した場合はその区分が設定済みの項目のみ抽出される（既存 2,180 件への一括設定は別データ整備タスク）。
  2. `顧客V1.SalesRep` には `坂下`（131件）・`村井`（70件）・`板澤`（53件）・`村椿`（33件）・`水上`（33件）など、`社内担当者マスタ` に未登録の担当者が存在する。これらをドロップダウン候補へ含めるため、専用データ移行ツール [`tools/migration/sync_internal_staff_from_salesrep.py`](../../tools/migration/sync_internal_staff_from_salesrep.py) および運用手順書 [`INTERNAL_STAFF_MASTER_SALESREP_SYNC_RUNBOOK.md`](INTERNAL_STAFF_MASTER_SALESREP_SYNC_RUNBOOK.md) に従い、実機反映前に未登録担当者の登録を実施する（なお `InternalStaffMaster` のスキーマ `provisioning/schema/lists.json` 自体の変更は**不要**）。
  3. （関連観察・PR #370 にて対応済み）`Screen1` のペットタブ表示条件は PR #370（`af2b71e`）で `"Nw"` へ追従済み。

#### (2) サーバー側フィルタ式の構造（委任安全パターン）

各フィルタ条件は以下の形式で記述する。

```powerfx
(IsBlank(ddFilterSalesRep.Selected.Value) || ddFilterSalesRep.Selected.Value = "すべて" || IsBlank(ddFilterSalesRep.Selected.MatchPrefix) || StartsWith(担当営業, ddFilterSalesRep.Selected.MatchPrefix))
&& (IsBlank(ddFilterDivision.Selected.Value) || ddFilterDivision.Selected.Value = "すべて" || 事業区分.Value = ddFilterDivision.Selected.Value)
&& (IsBlank(ddFilterStatus.Selected.Value) || ddFilterStatus.Selected.Value = "すべて" || 顧客ステータス.Value = ddFilterStatus.Selected.Value)
```

- `IsBlank(ddFilter*.Selected.Value)`・`ddFilter*.Selected.Value = "すべて"`・`IsBlank(ddFilterSalesRep.Selected.MatchPrefix)` は SharePoint 列を参照しないローカル式のため、クエリ送信前に定数評価され **委任警告を出さない**（`OnVisible` 完了前の瞬間的な Blank 状態でも安全に全件側へフォールバックする）。
- 値選択時はそれぞれ SharePoint OData の `$filter=startswith(SalesRep,'...')`・`BusinessDivision eq '...'`・`CustomerStatus eq '...'` としてサーバー側で評価される。

---

### 3.3 検索ボックスの委任対応（`StartsWith` による前方一致維持と禁止パターン）

#### 採用式

```powerfx
(
    IsBlank(Trim(txtCustomerSearch.Text))
    || StartsWith(顧客ID, Trim(txtCustomerSearch.Text))
    || StartsWith(タイトル, Trim(txtCustomerSearch.Text))
    || StartsWith('顧客名(正規化)', Trim(txtCustomerSearch.Text))
)
```

#### 設計判断と比較

| 方式 | 委任可否 | 評価 |
|---|---|---|
| **`StartsWith` 3 列 OR（採用・現行踏襲）** | **委任可（警告 0 件）** | `顧客ID`（`C2484` 等）・`タイトル`・`顧客名(正規化)` を前方一致でサーバー側検索。英字社名（例: `ABC建設`）やテスト顧客ID（`TEST-CUST-0001`）の誤振り分けが起きない。v41〜2026-12-29 公開版で App Checker 警告 0 件実証済み。 |
| `If(IsMatch(..., "^[Cc][0-9]+$"), Filter(..., StartsWith(顧客ID, ...)), Filter(...))`（ID/氏名分岐案） | 委任可 | 単一列クエリ化で 5,000 件超の List View Threshold（LVT）対策に有利だが、`TEST-` 等の非 `C` 接頭辞 ID に弱く数式も 2 重化する。2,484 件規模では不要とし、5,000 件超フェーズでの最適化オプションとして保持。 |
| `Search(...)` / `in` 演算子（部分一致） | **非委任（禁止）** | SharePoint コネクタで非委任となり、先頭 2,000 件ローカル検索へフォールバックして 484 件が検索不能になるため **採用禁止**。 |
| `IsBlank(列名)`（列への `IsBlank` 適用） | **非委任（禁止）** | SharePoint で非委任。なお本案の `IsBlank(Trim(txtCustomerSearch.Text))` はローカルコントロール参照であり列参照ではないため委任可。 |

- `txtCustomerSearch.DelayOutput: =true` を維持し、キー入力ごとの過剰な SharePoint リクエストを抑制する。

---

### 3.4 ページング／インクリメンタル読み込みの検討と比較

2,000 件超（現在 2,484 件）へのアクセス方式として以下 3 案を比較検討した。

| 案 | 方式 | 委任警告 | 2,000 件超到達 | SharePoint 変更 | 採否と理由 |
|---|---|---:|:---:|:---:|---|
| **案A** | **`FirstN` 撤去＋Gallery 標準インクリメンタル読込（100件単位）＋サーバー側 3 軸フィルタ** | **0 件** | **○（2,484件全件可）** | **不要** | **◎ 採用**。`galCustomers.Items` を委任可能な `SortByColumns(Filter(...), "CustomerId", SortOrder.Ascending)` に直接バインドし、既存の `DelayItemLoading: =true` / `LoadingSpinner: =LoadingSpinner.Data` を活かす。初期取得が 2,000 件→100 件に軽量化されつつ、スクロールで 2,001〜2,484 件目までシームレスに取得できる。 |
| **案B** | 明示ページング（`前へ/次へ` ボタン＋キーセットページング） | 組み込み `ID > varCursor` は **非委任（警告あり）**。カスタム数値索引列を追加すれば 0 件 | カスタム数値列追加時のみ ○ | **要**（数値列追加＋2,484件バックフィル） | **△ 将来検討**。SharePoint 組み込み `ID` 列は `=` のみ委任可で `>` / `<` は非委任という制約がある。本タスクの「SharePoint 実環境を変更しない」制約に抵触するため現フェーズでは不採用。 |
| **案C** | `ForAll + Sequence + ClearCollect` による 2,000 件分割全件ロード | 組み込み `ID >` は **非委任**（カスタム数値列必須） | カスタム数値列追加時のみ ○ | **要** | **× 不採用**。初期起動時間・メモリ消費・他ユーザー更新の反映遅延が悪化し、SharePoint 変更も必要。 |

#### 案A 採用に伴う UX 配慮（件数表示 `lblSearchTitle`）

インクリメンタル読込では `galCustomers.AllItemsCount` が「現在クライアントへ読込済みの件数」（100 → 200 → ... → 2,484）を返す。非委任の `CountRows` を使わず利用者の誤解を防ぐため、`lblSearchTitle.Text` を以下へ改善する。

```powerfx
="顧客検索・一覧（"
    & If(
        galCustomers.AllItemsCount >= 100 && Mod(galCustomers.AllItemsCount, 100) = 0,
        "読込済 " & galCustomers.AllItemsCount & "件〜",
        galCustomers.AllItemsCount & "件"
    )
    & If(
        !IsBlank(Trim(txtCustomerSearch.Text))
            || (!IsBlank(ddFilterDivision.Selected.Value) && ddFilterDivision.Selected.Value <> "すべて")
            || (!IsBlank(ddFilterStatus.Selected.Value) && ddFilterStatus.Selected.Value <> "すべて")
            || (!IsBlank(ddFilterSalesRep.Selected.Value) && ddFilterSalesRep.Selected.Value <> "すべて"),
        "・絞込中",
        ""
    )
    & "）"
```

- 初期未絞込（2,484 件）: `顧客検索・一覧（読込済 100件〜）` → スクロールで `読込済 200件〜` … 最終ページ到達で `顧客検索・一覧（2484件）`。
- 絞込結果が 100 件未満（例: `C2484` で 1 件）: `顧客検索・一覧（1件・絞込中）`。
- 補足エッジケース: 絞込結果がちょうど 100 の倍数（例: 100 件ぴったり）のときは `読込済 100件〜` と表示されるが、実害はなく、非委任の `CountRows` による 2,000 件上限誤表示より安全である。

#### 中長期ロードマップ（5,000 件 List View Threshold 超過前）

現在 2,484 件のため SharePoint の 5,000 件ビュー閾値（LVT）には余裕があるが、将来 5,000 件を超える前に以下を実施する計画とする。
1. `Title` 列への SharePoint 索引追加（または氏名検索を既に索引済みの `NameNormalized` 単一列へ集約）。
2. 既定フィルタ（例: 担当営業または事業区分の初期選択）の導入検討。
3. ページジャンプ UI が必要になった場合は、案B として索引付き数値列（例: `CustomerSeqNo`）を追加しキーセットページングへ拡張する。

---

### 3.5 左ペイン UI レイアウト変更（既存座標との非干渉設計）

左ペイン外枠 `rectLeftPanel`（`X=16, Y=80, Width=380, Height=672`、下端 `Y=752`）の内側（`X=32..380`, `Width=348`）に 2 段のフィルタ行を配置し、`galCustomers` を `Y=174→282`（`Height=566→458`、下端 `Y=740` 維持）へ調整する。

| コントロール名 | 種別 | X | Y | Width | Height | ZIndex | Visible | 役割 |
|---|---|---:|---:|---:|---:|---:|---|---|
| `lblSearchTitle` | label | 32 | 92 | 348 | 28 | 6 | 既存 | 読込済件数＋絞込中表示 |
| `txtCustomerSearch` | text | 32 | 126 | 300 | 38 | 7 | 既存 | ID/氏名 前方一致検索 |
| `btnClearSearch` | button | 336 | 126 | 44 | 38 | 8 | 既存 | 検索＋3フィルタ一括解除 |
| **`lblFilterDivision`**（新規） | label | 32 | 170 | 170 | 18 | 107 | `!varShowPropModal && !varShowPetModal` | 見出し「事業区分」 |
| **`ddFilterDivision`**（新規） | dropdown | 32 | 188 | 170 | 32 | 108 | `!varShowPropModal && !varShowPetModal` | 事業区分フィルタ |
| **`lblFilterStatus`**（新規） | label | 210 | 170 | 170 | 18 | 109 | `!varShowPropModal && !varShowPetModal` | 見出し「顧客ステータス」 |
| **`ddFilterStatus`**（新規） | dropdown | 210 | 188 | 170 | 32 | 110 | `!varShowPropModal && !varShowPetModal` | 顧客ステータスフィルタ |
| **`lblFilterSalesRep`**（新規） | label | 32 | 224 | 348 | 18 | 111 | `!varShowPropModal && !varShowPetModal` | 見出し「担当営業」 |
| **`ddFilterSalesRep`**（新規） | dropdown | 32 | 242 | 348 | 32 | 112 | `!varShowPropModal && !varShowPetModal` | 担当営業フィルタ（フル幅） |
| `galCustomers`（座標調整） | gallery | 32 | 282 | 348 | 458 | 9 | 既存 | 委任対応・インクリメンタル顧客リスト |

> **モーダル重なり防止**: 既存の物件追加モーダル（`ZIndex: 62..78`）およびペット追加モーダル（`ZIndex: 81..105`）の上に新規コントロール（`ZIndex: 107..112`）が透過表示されないよう、既存 `btnOpenContractNav`（`ZIndex: 106`）と同じ `Visible: =!varShowPropModal && !varShowPetModal` を全 6 コントロールへ付与する。

---

## 4. Power Apps `fx.yaml` 修正案

現行最新公開版 `docs/powerapps/contract_v1/Screen1.published-20261229.fx.yaml` をベースとした完全な修正案および unified diff パッチを以下に格納している（既存の公開版スナップショットは不変のまま保持）。

- **修正案フル YAML**: [`docs/powerapps/customer_delegation_v1/Screen1.delegation-proposal.fx.yaml`](customer_delegation_v1/Screen1.delegation-proposal.fx.yaml)
- **差分パッチ（unified diff）**: [`docs/powerapps/customer_delegation_v1/Screen1.delegation-proposal.patch`](customer_delegation_v1/Screen1.delegation-proposal.patch)

### 主要変更点の抜粋

#### 4.1 `galCustomers.Items`（`FirstN` 撤去＋3 軸サーバー側委任フィルタ＋前方一致検索）

```yaml
    galCustomers As gallery.galleryVertical:
        '#CopilotOverlayLabel': ="フィルター済み"
        BorderColor: =App.Theme.Colors.Darker40
        Default: =If(!IsBlank(varReturnCustomer), LookUp('顧客V1(検証用)', ID = varReturnCustomer.ID), Blank())
        DelayItemLoading: =true
        Fill: =RGBA(255, 255, 255, 1)
        Height: =458
        Items: |-
            =SortByColumns(
                Filter(
                    '顧客V1(検証用)',
                    (IsBlank(ddFilterSalesRep.Selected.Value) || ddFilterSalesRep.Selected.Value = "すべて" || IsBlank(ddFilterSalesRep.Selected.MatchPrefix) || StartsWith(担当営業, ddFilterSalesRep.Selected.MatchPrefix))
                        && (IsBlank(ddFilterDivision.Selected.Value) || ddFilterDivision.Selected.Value = "すべて" || 事業区分.Value = ddFilterDivision.Selected.Value)
                        && (IsBlank(ddFilterStatus.Selected.Value) || ddFilterStatus.Selected.Value = "すべて" || 顧客ステータス.Value = ddFilterStatus.Selected.Value)
                        && (
                            IsBlank(Trim(txtCustomerSearch.Text))
                            || StartsWith(顧客ID, Trim(txtCustomerSearch.Text))
                            || StartsWith(タイトル, Trim(txtCustomerSearch.Text))
                            || StartsWith('顧客名(正規化)', Trim(txtCustomerSearch.Text))
                        )
                ),
                "CustomerId",
                SortOrder.Ascending
            )
        Layout: =Layout.Vertical
        LoadingSpinner: =LoadingSpinner.Data
        TemplatePadding: =4
        TemplateSize: =78
        Width: =348
        X: =32
        Y: =282
        ZIndex: =9
```

#### 4.2 リセット処理（`btnClearAll.OnSelect` / `btnClearSearch.OnSelect`）

```yaml
# btnClearAll.OnSelect
OnSelect: =Reset(txtCustomerSearch); Reset(ddFilterDivision); Reset(ddFilterStatus); Reset(ddFilterSalesRep); Set(varSelectedPropertyId, Blank()); Set(varSelectedProperty, Blank()); ClearCollect(colDealsAll, 商談)

# btnClearSearch.OnSelect
OnSelect: =Reset(txtCustomerSearch); Reset(ddFilterDivision); Reset(ddFilterStatus); Reset(ddFilterSalesRep); Set(varSelectedPropertyId, Blank()); Set(varSelectedProperty, Blank())
```

#### 4.3 新規フィルタコントロールの `OnChange`（各ドロップダウン共通）

```yaml
OnChange: =Set(varSelectedPropertyId, Blank()); Set(varSelectedProperty, Blank())
```

---

## 5. テスト計画および委任警告 0 件の確認方法

### 5.1 オフライン静的検証（本 PR に同梱・CI 統合済み）

```powershell
python -I tools/powerapps/customer_delegation_check.py
python -I tools/powerapps/tests/test_customer_delegation_check.py
python -I tools/ci/run_all_tests.py
```

`tools/powerapps/customer_delegation_check.py` は以下を自動検証する（`provisioning/schema/lists.json` 照合含む）:
1. `galCustomers.Items` に `FirstN(`・`Search(`・` in `・`Distinct(`・`CountRows(`・`AddColumns(`・`DropColumns(`・`ShowColumns(`・`Split(`・`First(`・`With(` が含まれないこと（また `担当営業 = ddFilterSalesRep.Selected.Value` のような完全一致への退行を禁止）。
2. `galCustomers.Items` が `SortByColumns(Filter('顧客V1(検証用)', ...), "CustomerId", SortOrder.Ascending)` に直接バインドされていること。
3. 3 軸フィルタ（`StartsWith(担当営業, ddFilterSalesRep.Selected.MatchPrefix)`・`事業区分.Value =`・`顧客ステータス.Value =`）と 3 列検索（`StartsWith(顧客ID, ...)`・`StartsWith(タイトル, ...)`・`StartsWith('顧客名(正規化)', ...)`）がすべて揃い、対応する `CustomersV1` 列（`CustomerId`・`NameNormalized`・`SalesRep`・`BusinessDivision`・`CustomerStatus`）が `lists.json` で `indexed: true` であること。
4. `galCustomers` で `DelayItemLoading: =true` および `LoadingSpinner: =LoadingSpinner.Data` が有効であること。
5. `Screen1.OnVisible` が `Choices('顧客V1(検証用)'.事業区分)`・`Choices('顧客V1(検証用)'.顧客ステータス)`・`colStaffMasterCache`（SharePoint 直 `Filter(社内担当者マスタ, 有効 = true)` 禁止、`Distinct('顧客V1(検証用)', ...)` 禁止）でフィルタ候補を初期化し、`colFilterSalesReps` に全角空白正規化付きの `MatchPrefix` を事前計算しており、`ddFilterSalesRep` が `Value: ="Value"` で表示列を明示していること。
6. 左ペイン新規 6 コントロールが `rectLeftPanel` 内に収まり、既存コントロールおよび相互間で座標重複がなく、`Visible: =!varShowPropModal && !varShowPetModal` を持つこと。
7. `btnClearAll.OnSelect` / `btnClearSearch.OnSelect` が全 4 入力（検索ボックス＋3 ドロップダウン）を `Reset(...)` すること。
8. 既存の契約登録ナビ・契約一覧タブの定義を破壊していないこと。

### 5.2 Power Apps Studio での委任警告ゼロ確認手順（実機適用時に実施）

1. **アプリ設定の確認**:
   - Power Apps Studio → **設定 > 全般 > データ行の制限** が `2000` のままであることを確認（任意検証として一時的に `1` または `50` へ下げて動作確認する **委任限界テスト** を実施後、`2000` へ戻す）。
2. **数式バーの青い波線（委任警告）目視確認**:
   - `Screen1.OnVisible`、`galCustomers.Items`、`lblSearchTitle.Text`、`ddFilterDivision.Items`、`ddFilterStatus.Items`、`ddFilterSalesRep.Items` を順に選択し、**青い二重下線・黄色三角アイコンが 0 件** であることを確認する。
3. **App Checker（アプリチェッカー）の増減確認**:
   - 適用前のベースライン（`CONTRACT_REGISTRATION_20261229.md` 記録: 数式エラー `0` 件、既存警告 `18` 件、`Screen1` 委任警告 `0` 件）と比較し、**`Screen1` の新規委任警告が 0 件（全体警告数の増加 0 件、エラー 0 件）** であることを確認する。
4. **Power Apps Monitor による OData 委任クエリ確認**:
   - Studio 上部メニュー **高度なツール > モニター** を開き、プレビュー画面で検索・3 軸フィルタを操作する。
   - `getRows` イベントの `request.url` に `$filter`（例: `startswith(SalesRep,'若宮')`・`BusinessDivision eq 'ドッグラン'`・`startswith(CustomerId,'C24')`）および `$orderby=CustomerId asc`・`$top=100` が含まれており、クライアント側フィルタ落ちしていないことを確認する。

### 5.3 実機プレイヤー受け入れテストケース（実機公開前に検証）

| No | テスト観点 | 操作手順 | 期待結果 |
|---:|---|---|---|
| T1 | 2,000件超へのスクロール到達 | 全フィルタ `"すべて"`・検索空欄で `galCustomers` を最下部までスクロール | 初期 `読込済 100件〜` から 100 件ずつ追加読込され、2,001 件目以降を経て最終 `2484件`（末尾顧客ID）まで到達できる |
| T2 | 2,001件目以降の直接検索 | 2,001 件目以降に位置する顧客の `顧客ID`（例: `C2484` 付近の末尾顧客）および氏名先頭文字を `txtCustomerSearch` に入力 | 1 件〜該当件数が即時表示され、詳細パネル・物件/商談/工事/契約タブが正常表示される |
| T3 | 委任証明（Data Row Limit 一時縮小テスト） | Studio 上で一時的にデータ行の制限を `5` に変更し、2,001 件目以降の顧客ID検索・`事業区分 = ドッグラン` 絞込を実行（テスト後 `2000` へ戻す） | 制限 5 件未満の位置にない 2,001 件目以降の顧客がヒットする（サーバー側委任の決定的証明） |
| T4 | 事業区分フィルタ | `ddFilterDivision` で `ドッグラン`（296件）等を選択 | `読込済 100件〜・絞込中` → スクロールで `296件・絞込中` まで全件表示。該当区分以外の顧客が混入しない |
| T5 | 顧客ステータスフィルタ | `ddFilterStatus` で `OB` / `商談中` / `見込み` / `小口のみ` を切替 | 選択ステータスに一致する顧客のみ表示され、詳細バッジのステータスと一致する |
| T6 | 担当営業フィルタ（フルネーム→姓前方一致＋未登録者補完） | `ddFilterSalesRep` でフルネーム有効担当者（例: `若宮 兼太郎`・`友井 裕介`、全角スペース含む）および補完登録した未登録担当者（`坂下` 等）を選択（`IsActive=false` は非表示確認） | プルダウンにはフルネーム（`Value` 列）が表示され、選択すると姓前方一致（`startswith(SalesRep,'若宮')` 等）で姓のみ登録の `顧客V1` レコードも漏れなくヒットすること |
| T7 | 複合フィルタ＋検索 | `事業区分`＋`顧客ステータス`＋`担当営業`＋`txtCustomerSearch` を同時指定 | AND 条件で絞り込まれ、件数ラベルに `・絞込中` が付与される |
| T8 | クリア連動 | `btnClearSearch`（解除）および `btnClearAll`（全表示 / クリア）を押下 | 検索欄が空、3 ドロップダウンがすべて `"すべて"`、物件絞込 `varSelectedPropertyId` が解除される |
| T9 | モーダル非干渉 | 物件追加モーダル（`+ 物件を追加`）およびペット追加モーダル（`+ ペットを追加`）を開く | 3 フィルタおよびラベルが非表示になり、モーダル上に透過・重畳しない |
| T10 | 既存機能回帰 | 上部ナビ「契約登録」・契約一覧「閲覧・編集」・顧客選択連動 | `Screen1.published-20261229` の既存導線にデグレードがないこと |

---

## 6. 実機適用・ロールバック手順（次回公開フェーズ向け参考）

> ※ 本 PR では実機適用・公開を実施しない。実機反映はオーナー承認後の別作業として実施する。

### 適用手順
1. 適用前のライブ公開版を `pac canvas download --name "野島建設CRM_顧客カルテ_検証v01" --file-name backup_pre_delegation.msapp` でバックアップする。
2. Power Apps Studio で `野島建設CRM_顧客カルテ_検証v01` を開き、`docs/powerapps/customer_delegation_v1/Screen1.delegation-proposal.patch` に従って `Screen1` を更新する（または `pac canvas unpack` → パッチ適用 → `pac canvas pack` → Studio 取り込み）。
3. 5.2 節の App Checker（エラー 0 / 委任警告増加 0）・Monitor OData 検証・5.3 節の T1〜T10 を実施する。
4. 検証完了後に公開し、公開版エクスポートを `docs/powerapps/` 配下へ保存する。

### ロールバック手順
1. Power Apps → アプリ → `野島建設CRM_顧客カルテ_検証v01` → **バージョン** → 適用直前の公開版を「復元」→ 公開。
2. SharePoint リストのスキーマ・データは一切変更していないため、SharePoint 側の戻し作業は不要。
