# Power Apps 検証アプリ（v52 ライブ版）残存委任警告・商談ID採番・商談区分マスタ整理 設計書

- **作成日**: 2026-12-24（Asia/Tokyo）
- **対象アプリ**: `野島建設CRM_顧客カルテ_検証v01`（App ID: `10158858-4777-463e-9f0d-d21a582b28d3`）
- **取得ソース**: `pac canvas download --name 10158858-4777-463e-9f0d-d21a582b28d3 --extract-to-directory ...`（読み取り専用）
- **対象ビルド情報**:
  - `Header.json > LastSavedDateTimeUTC`: `2026-12-24 02:55:59 UTC`（`2026-12-24 11:55:59 JST`、v52 以降・`アフター管理` 接続済）
  - `Properties.json`: `ParserErrorCount = 0` / `BindingErrorCount = 0` / `DefaultConnectedDataSourceMaxGetRowsCount = 2000`
  - 接続データソース（全 11 件）: `顧客V1(検証用)`, `物件`, `工事履歴`, `協力業者割当`, `業者マスタ`, `設備メーカー仕様`, `商談`, `物件図面`, `商談区分マスタ`, `点検記録`, `アフター管理`
- **安全制約遵守**: Power Apps Studio は未起動。SharePoint スキーマ・実データ・検証アプリへの保存/公開・権限・PR 作成/マージは一切実施していない。

---

## エグゼクティブサマリー

| # | 調査・設計テーマ | v52 ライブ版の実態 | 推奨アクション | 承認区分 |
|---|---|---|---|---|
| 1 | **残存委任警告 5 件** | `AppCheckerResult.sarif` 上の委任警告は **正確に 5 件**（`Screen2.Button1.OnSelect` 1 件、`scrMasterSettings` 4 件）。v51 時点の `scrPropertyDetail` 2 件（`CountRows`）は v52 で既に解消済。 | `Screen2` は Phase 1 として `SortByColumns` + `First` + 重複検知へ置換（即時適用可）。`scrMasterSettings` の 4 件は画面残置なら委任式へ置換、画面廃止なら一括消滅。 | 式置換のみ: **即時適用可**（検証アプリ限定） |
| 2 | **商談ID（`OP-0001〜`）採番** | `Screen2.Button1.OnSelect` のみ非委任 `Max(Filter(...))` で、さらに `Refresh`・保存前重複チェック・保存中ロック（二重押下防止）がすべて未実装。他 6 エンティティもクライアント側採番のため同時登録重複リスクあり。 | **二段階移行**: Phase 1（即時）で Power Apps 側を委任化＋`Refresh`＋事前 `LookUp`＋二重押下防止。Phase 2（本命）で **M365 標準ライセンス内の Power Automate（同時実行度=1）＋ SharePoint `OpportunityId` 一意制約/索引**（または専用カウンタリスト `SequenceCounters`）へ移行。 | Phase 1: **即時適用可** / Phase 2（一意制約・フロー新設・`OP-`/`OPP-`確定）: **PO 承認要** |
| 3 | **商談区分マスタ（`scrMasterSettings`）整理** | 遷移元は `Screen2.btnOpenMasterSettings` の **1 箇所のみ**。`商談区分マスタ` リストおよび 4 区分（フェーズ・工事区分・希望時期・決定権者）は他画面・入力フォームから **0 箇所参照（完全未使用）**。現状のままボタン露出すると「設定しても反映されない」誤解を招く。 | Step A（最小変更・即時可）: `btnOpenMasterSettings.Visible = false` で導線非表示化＋残置画面の委任警告 4 件解消。Step B（PO 承認後・最終推奨）: ボタン削除 → `scrMasterSettings` 画面削除 → `商談区分マスタ` 接続削除（SharePoint リスト本体は非削除）。 | Step A（非表示＋警告解消）: **即時適用可** / Step B（画面・接続削除）: **PO 承認要** |

---

## 1. 残存委任警告 5 件の全量特定と解消案

### 1.1 App Checker（`AppCheckerResult.sarif`）解析結果

v52 ライブ版の `AppCheckerResult.sarif`（総指摘 137 件）のルール別内訳は次の通りである。
- **数式エラー**: **0 件**（`ParserErrorCount = 0`, `BindingErrorCount = 0`）
- **委任警告（`app-SuggestRemoteExecutionHint*`）**: **5 件**（下表 W1〜W5）
- **その他（性能/保守/アクセシビリティ）**: アクセシビリティ 115 件、`app-CollectDelegatableDataSource` 3 件、`app-CollectingReadOnlyTable` 8 件、`app-UnusedVariables` 1 件、`app-InefficientDelayLoading` 1 件、`app-CrossScreenEventDependencies` 2 件、`app-ScreenHasManyControls` 1 件、`app-ForAllWithMutation` 1 件

### 1.2 残存委任警告 5 件 全量一覧

| ID | 画面 | コントロール | プロパティ | SARIF `ruleId` | 警告箇所 (`arguments` / `snippet` / 文字位置) | 現行数式（該当部） | データ件数増加時の影響 | リスク |
|---|---|---|---|---|---|---|---|---|
| **W1** | `Screen2` | `Button1` | `OnSelect` | `app-SuggestRemoteExecutionHint-OpNotSupportedByService` | `Max` / `Max(Filter(商談, StartsWith(商談ID, "OP-")), IfError(Value(Mid(商談ID, 4, 10)), 0))` (offset 202, len 77) | `With({_max: Max(Filter(商談, StartsWith(商談ID, "OP-")), IfError(Value(Mid(商談ID, 4, 10)), 0)), ...})` | `商談` がデータ行上限（2,000 件）を超えると、先頭 2,000 件内の最大値しか取得できず 2,001 件目以降で **既存商談IDを重複払い出し** する。 | **高** |
| **W2** | `scrMasterSettings` | `txtMsSort` | `Default` | `app-SuggestRemoteExecutionHint-OpNotSupportedByService` | `Max` / `Max(Filter(商談区分マスタ, Category = drpMsCategory.Selected.Value), SortOrder)` (offset 35, len 72) | `If(IsBlank(locItem), Text(Coalesce(Max(Filter(商談区分マスタ, Category = drpMsCategory.Selected.Value), SortOrder), 0) + 1), Text(locItem.SortOrder))` | `商談区分マスタ` が 2,000 件超になった場合、新規追加時の既定 `SortOrder` が既存値と重複し得る（実運用では数十件規模のため現実影響は軽微、かつ画面自体が現在未使用）。 | **低** |
| **W3** | `scrMasterSettings` | `btnMsSave` | `OnSelect` | `app-SuggestRemoteExecutionHint-OpNotSupportedByColumn` | `ID` / `ID` (offset 231, len 2) | `!IsBlank(LookUp(商談区分マスタ, Category = drpMsCategory.Selected.Value && Title = Trim(txtMsTitle.Text) && ID <> Coalesce(locItem.ID, 0)))` | SharePoint コネクタは `ID` 列の `=` のみ委任可能で `<>` は非委任。2,000 件超で重複名称チェックがすり抜ける（マスタ件数は数十件規模かつ現在未使用）。 | **低** |
| **W4** | `scrMasterSettings` | `btnMsSave` | `OnSelect` | `app-SuggestRemoteExecutionHint` | `LookUp` / `<>` (offset 234, len 2) | 同上 `LookUp` 内の `<>` 演算子 | W3 と同一原因（1 つの `LookUp` 内の `ID <> ...` が列・演算子・結合の 3 件の警告として計上されている）。 | **低** |
| **W5** | `scrMasterSettings` | `btnMsSave` | `OnSelect` | `app-SuggestRemoteExecutionHint` | `LookUp` / `&&` (offset 228, len 2) | 同上 `LookUp` 内で非委任述語を結合する `&&` 演算子 | W3・W4 と同一原因。 | **低** |

> 補足: v51 時点で存在した `scrPropertyDetail` の委任警告 2 件（`lblInspHeader.Text` / `lblInspEmpty.Visible` の `CountRows`）は、v52 で `galPropInspection.AllItemsCount` へ置換され解消済みであることを `Src/scrPropertyDetail.pa.yaml`（L2701, L2767）および `AppCheckerResult.sarif` で確認した。

---

### 1.3 各警告の具体置換数式案（SharePoint コネクタ委任対応・警告 0 件）

#### (1) W1 解消案: `Screen2 > Button1 > OnSelect`（Phase 1: Power Apps 単独委任化）

- **根拠**: `References/DataSources.json` 上、`商談` リストの `OpportunityId`（表示名 `商談ID`）は `type=string`, `sort=asc,desc`。SharePoint コネクタでは `StartsWith(商談ID, "OP-")` と `SortByColumns(..., "OpportunityId", SortOrder.Descending)` がともにサーバー委任可能であり、`First(...)` で最大 1 件のみを取得すれば `Max` 委任警告が消滅する。
- **併せて補強する安全策**: `Refresh(商談)`、保存直前の `LookUp(商談, 商談ID = _id)` 重複検知、および `varDealSaving` による二重押下防止（`Button1.DisplayMode = If(varDealSaving, DisplayMode.Disabled, DisplayMode.Edit)`、`Screen2.OnVisible = Set(varDealSaving, false)`）。

```powerfx
// Screen2 > Button1 > OnSelect（Phase 1: 委任警告解消＋事前重複検知＋二重押下防止）
If(
    !varDealSaving,
    If(
        IsBlank(DataCardValue2.Selected),
        Notify("顧客は必須です。顧客を選択してください。", NotificationType.Error, 6000),
        IsBlank(Trim(DataCardValue1.Text)),
        Notify("商談名を入力してください。", NotificationType.Error, 6000),
        Set(varDealSaving, true);
        Refresh(商談);
        With(
            {
                _latestId: First(
                    SortByColumns(
                        Filter(商談, StartsWith(商談ID, "OP-")),
                        "OpportunityId",
                        SortOrder.Descending
                    )
                ).商談ID,
                _code: LookUp('顧客V1(検証用)', ID = DataCardValue2.Selected.Id).顧客ID
            },
            With(
                {
                    _nextNum: If(IsBlank(_latestId), 0, IfError(Value(Mid(_latestId, 4, 10)), 0)) + 1
                },
                With(
                    {_id: "OP-" & Text(_nextNum, "0000")},
                    If(
                        IsBlank(_code),
                        Notify("顧客IDを解決できません。登録を中止しました。", NotificationType.Error, 6000),
                        !IsBlank(LookUp(商談, 商談ID = _id)),
                        Notify("商談IDの採番が競合しました（" & _id & "）。再度登録ボタンを押してください。", NotificationType.Error, 6000),
                        IfError(
                            Patch(
                                商談,
                                Defaults(商談),
                                Form1.Updates,
                                {商談ID: _id, '顧客ID(文字列)': _code}
                            );
                            Refresh(商談);
                            Notify("商談を登録しました: " & _id, NotificationType.Success, 5000);
                            NewForm(Form1);
                            Reset(TextInput1),
                            Notify("登録に失敗しました: " & FirstError.Message, NotificationType.Error, 8000)
                        )
                    )
                )
            )
        );
        Set(varDealSaving, false)
    )
)
```

- **残存リスク（Phase 1 の限界）**:
  - 4 桁ゼロ埋め（`OP-0001`〜`OP-9999`）の範囲では文字列降順＝数値降順で正確だが、`OP-10000` 到達時は辞書順で `"OP-9999" > "OP-10000"` となる。
  - 5,000 件超では SharePoint の `OpportunityId` 列インデックス設定が必須。
  - 2 ユーザーが同一秒に保存した場合のレースコンディションは、Power Apps 単独では完全に防げない（抜本対策は §2 の Phase 2 で解消）。

#### (2) W2 解消案: `scrMasterSettings > txtMsSort > Default`（画面を残置する場合）

- **根拠**: `SortOrder` は `type=number`, `sort=asc,desc`。`Filter`（`Category = ...`）＋`SortByColumns(..., "SortOrder", SortOrder.Descending)`＋`First(...).SortOrder` に置換することで委任警告 0 件となる。

```powerfx
// scrMasterSettings > txtMsSort > Default
If(
    IsBlank(locItem),
    Text(
        Coalesce(
            First(
                SortByColumns(
                    Filter(商談区分マスタ, Category = drpMsCategory.Selected.Value),
                    "SortOrder",
                    SortOrder.Descending
                )
            ).SortOrder,
            0
        ) + 1
    ),
    Text(locItem.SortOrder)
)
```

> 注: §3 の Step B（`scrMasterSettings` 画面自体を PO 承認後に削除）を採択する場合は、本置換は不要となり W2〜W5 が一括消滅する。

#### (3) W3〜W5 解消案: `scrMasterSettings > btnMsSave > OnSelect`（画面を残置する場合）

- **根拠**: `LookUp` のサーバー側条件を **委任可能な等号条件のみ**（`Category = ... && Title = ...`）に限定して単一レコード `_dup` を取得し、`ID <> Coalesce(locItem.ID, 0)` は取得済み単一レコードに対するクライアント側スカラー比較へ分離する。これにより W3（`ID`）・W4（`<>`）・W5（`&&`）の **3 件が同時に消滅** する。
- **注意**: `With({_t: Filter(...)}, LookUp(_t, ID <> ...))` のようにテーブルを `With` に挟む書き方は、Power Apps の委任伝播解析で警告が残る場合があるため、必ず **単一レコードを返す `LookUp`** へ分離すること。

```powerfx
// scrMasterSettings > btnMsSave > OnSelect
If(
    IsBlank(Trim(txtMsTitle.Text)) || !IsMatch(txtMsSort.Text, "[0-9]+"),
    Notify("名称と表示順（半角数字）を入力してください", NotificationType.Error),
    With(
        {
            _dup: LookUp(
                商談区分マスタ,
                Category = drpMsCategory.Selected.Value && Title = Trim(txtMsTitle.Text)
            )
        },
        If(
            !IsBlank(_dup) && _dup.ID <> Coalesce(locItem.ID, 0),
            Notify("同じ名称が既にあります", NotificationType.Error),
            IfError(
                Patch(
                    商談区分マスタ,
                    If(IsBlank(locItem), Defaults(商談区分マスタ), LookUp(商談区分マスタ, ID = locItem.ID)),
                    {
                        Title: Trim(txtMsTitle.Text),
                        Category: drpMsCategory.Selected.Value,
                        SortOrder: Value(txtMsSort.Text),
                        IsActive: tglMsActive.Value
                    }
                ),
                Notify(FirstError.Message, NotificationType.Error),
                UpdateContext({locItem: Blank()});
                Reset(txtMsTitle);
                Reset(txtMsSort);
                Reset(tglMsActive);
                Notify("保存しました", NotificationType.Success)
            )
        )
    )
)
```

> 補足: もし SharePoint 側に同一 `(Category, Title)` の重複行が既に複数存在し得る前提で厳密検知したい場合は、`ClearCollect(colMsDupCheck, Filter(商談区分マスタ, Category = drpMsCategory.Selected.Value && Title = Trim(txtMsTitle.Text)));` を実行したうえで `!IsBlank(LookUp(colMsDupCheck, ID <> Coalesce(locItem.ID, 0)))` で判定しても委任警告 0 件となる。

### 1.4 補足: 委任警告 5 件以外の 2,000 件上限リスク（参考・SARIF 検知分）

App Checker の委任警告には計上されないが、データ件数 2,000 件超で欠落リスクがある既存箇所を参考として整理する（今回の 5 件修正とは別バックログ推奨）。

| 箇所 | 現行式 | SARIF 区分 | 2,000 件超時の影響と将来の改善方向 |
|---|---|---|---|
| `Screen1.OnVisible` / `btnClearAll.OnSelect` | `ClearCollect(colDealsAll, 商談)` | `app-CollectDelegatableDataSource` | `商談` が 2,000 件超になると `galDeals` に後続商談が表示されない。既存商談の `CustomerCode` バックフィル後、`galDeals.Items` を `Filter(商談, '顧客ID(文字列)' = galCustomers.Selected.顧客ID)`（または `取引先名.Id = galCustomers.Selected.ID`）の直接委任へ切替推奨。 |
| `Screen1.galCustomers.Items` | `FirstN(SortByColumns(Filter('顧客V1(検証用)', ...), "CustomerId", SortOrder.Ascending), 2000)` | なし（意図的上限） | 未検索時は先頭 2,000 件のみ表示（検索時は `StartsWith` がサーバー委任されるため検索ヒット自体は 2,000 件超でも動作）。 |
| `scrPropertyDetail.OnVisible` / `scrVendorRegister` | `ClearCollect(colActiveVendors, ...)` / `ClearCollect(colVendorIdsRaw, ...)` | `app-CollectDelegatableDataSource` | `業者マスタ` が 2,000 件を超えると全件ロード不可（建設会社の取引業者数規模では当面問題なし）。 |

---

## 2. 商談ID（`OP-0001〜`）の非委任 `Max` 採番・重複リスクの改善設計

### 2.1 v52 ライブ版における全エンティティ ID 採番式の横断比較

全 6 画面（`.pa.yaml`）および `References/DataSources.json` から抽出した現行 ID 採番実装の比較は以下の通りである。

| エンティティ（データソース） | 画面 / コントロール | ID列（内部名 / 形式 / 必須） | v52 現行採番式（要点） | 委任警告 | 2,000件超耐性 | 同時登録重複耐性 | 主な弱点・差異 |
|---|---|---|---|---|---|---|---|
| **商談** (`商談`) | `Screen2` / `Button1.OnSelect` (L931) | `商談ID` (`OpportunityId`) / `OP-0001〜` / **必須** | `Max(Filter(商談, StartsWith(商談ID, "OP-")), IfError(Value(Mid(商談ID, 4, 10)), 0))` → `"OP-" & Text(_max + 1, "0000")` | **あり（W1）** | **×**（2,000件超で見落とし） | **×**（`Refresh`・重複確認・保存中ロックすべて無し） | 設計正本（`lists.json`）は `OPP-0001`・`unique: true` だが実機は `OP-0001〜0003`。唯一の `Max` 採番。 |
| **顧客** (`顧客V1(検証用)`) | `Screen3` / `Form2 > DataCardValue12.Default` (L151) | `顧客ID` (`CustomerId`) / `C0001〜`（現在 `C2062` 等） / **必須** | `First(SortByColumns('顧客V1(検証用)', "CustomerId", SortOrder.Descending)).顧客ID` → `"C" & Text(IfError(Value(Mid(_latest, 2, 4)), 0) + 1, "0000")` | なし | △（`C9999` まで委任可。`C10000` で文字列降順逆転＋`Mid(...,2,4)` 切詰め） | **×**（フォーム表示時に算出・保存直前再取得なし。複数人同時オープンで高確率衝突） | `SubmitForm(Form2)` 依存。画面を開いたまま待機すると番号が陳腐化する。 |
| **物件** (`物件`) | `Screen1` / `btnPropModalSave.OnSelect` (L1129) | `物件ID` (`PropertyId`) / `B0001〜` / **必須** | `First(SortByColumns(物件, "PropertyId", SortOrder.Descending)).物件ID` → `"B" & Text(IfError(Value(Substitute(_latest, "B", "")), 0) + 1, "0000")` | なし | △（`B9999` まで委任可） | **×**（`varPropSaving` あり・保存時算出だが `Refresh`/重複確認なし） | 編集時は既存 `物件ID` を維持。 |
| **業者マスタ** (`業者マスタ`) | `scrVendorRegister` / `OnVisible` (L15) & `btnVendorSave.OnSelect` (L1301) | `業者ID` (`VendorId`) / `V0001〜` / **必須** | `Refresh(業者マスタ)` → `ClearCollect(colVendorIdsRaw, SortByColumns(業者マスタ, "VendorId", SortOrder.Descending))` → ローカル `Max` → 保存前に `LookUp(業者マスタ, 業者ID = _newVendorId)` で重複検知停止 | なし | △（降順先頭 2,000 件のため `V9999` まで実質動作） | △（`Refresh`＋事前 `LookUp`＋`varVendorSaving` あり。ミリ秒同時競合は残存） | アプリ内で最も防御的なクライアント採番。 |
| **協力業者割当** (`協力業者割当`) | `scrPropertyDetail` / `btnAddAssign` (L756) & `btnAssignSave.OnSelect` (L2188) | `業者割当ID` (`AssignmentId`) / `SA-0001〜` / **必須** | `First(SortByColumns(協力業者割当, "AssignmentId", SortOrder.Descending))` → `"SA-" & Text(_num + 1, "0000")` | なし | △（`SA-9999` まで委任可） | **×**（`varAssignSaving` あり・保存時再計算だが `Refresh`/重複確認なし） | 開時に予告ID表示、保存時に再計算。 |
| **設備メーカー仕様** (`設備メーカー仕様`) | `scrPropertyDetail` / `btnAddEquip` (L970) & `btnEquipSave.OnSelect` (L1541) | `設備ID` (`EquipmentId`) / `EQ-0001〜` / **必須** | `First(SortByColumns(設備メーカー仕様, "EquipmentId", SortOrder.Descending)).設備ID` → `"EQ-" & Text(Value(Last(Split(..., "-")).Value) + 1, "0000")` | なし | △（`EQ-9999` まで委任可） | **×**（保存時再計算だが `Refresh`/ロック/重複確認なし） | `Split` 数値化に `IfError` なし（不正値混入に弱い）。 |
| **アフター管理** (`アフター管理`) | `scrPropertyDetail` / `btnAddAfterService` (L2843) & `btnAfterSave.OnSelect` (L3548) | `アフターID` (`AfterServiceId`) / `AS-0001〜` / **必須** | `First(SortByColumns(アフター管理, "AfterServiceId", SortOrder.Descending))` → `"AS-" & Text(_num + 1, "0000")` | なし | △（`AS-9999` まで委任可） | **×**（`varAfterSaving` あり・保存時再計算だが `Refresh`/重複確認なし） | v52 で新規実装。 |
| **工事履歴 / 点検記録** | `Screen1` / `scrPropertyDetail` | `WorkId` / `InspectionId` | 閲覧のみ（アプリ内登録なし） | — | — | — | — |

### 2.2 前提条件と既存仕様上の重要論点

1. **M365 予算制約**: 追加ライセンス不可（Dataverse / Azure Functions / Premium コネクタ禁止）。使用可能範囲は **SharePoint Lists + Power Apps + Power Automate 標準コネクタ** のみ。
2. **設計正本との契約整合**:
   - `provisioning/schema/lists.json` および `docs/flows/crm_p1_input_and_search_runbook.md` では、`Opportunities.OpportunityId` に `required: true`, `indexed: true`, `unique: true`, `autoNumber: {prefix: "OPP-", width: 4, mode: "tenant-adapter-retry-required", retryLimit: 3}` が定義されている。
   - **未確定のプレフィックス乖離**: 実機検証リストの既存データは `OP-0001`〜`OP-0003`（`P1_CANVAS_V40_DEPLOYMENT.md` 記録）である一方、設計正本は `OPP-0001` としている。Phase 2 移行前に PO と **「既存互換で `OP-` を正式採用するか、新規から `OPP-` へ統一するか」** を確定する必要がある（既存行のリナンバリングは禁止: `docs/conventions/business_id_naming.md` §1）。
3. **SharePoint 組み込み `ID` とのずれ**: 実機検証では `OP-0003` の SharePoint 組み込み `ID` が `14`（過去テスト削除による欠番）であり、組み込み `ID` をそのまま表示番号に使うと `OP-0003` の次が `OP-0015` のように番号が飛ぶ（業務上の欠番許容の合意が必要）。

### 2.3 改善方式の比較（M365 標準ライセンス範囲内）

| 比較項目 | 案A: Power Apps 単独委任化<br>(`SortByColumns`+`First`+`Refresh`+`LookUp`) | 案B: SharePoint 組み込み `ID` 活用<br>（B-1: 必須解除＋2段階 Patch / B-2: 仮値 `TMP-GUID`→2段階 Patch） | **案C（推奨）: Power Automate 標準コネクタ直列採番＋SharePoint 一意制約**<br>（C-1: 専用カウンタリスト `SequenceCounters` / C-2: 既存リスト最大値＋`retryLimit=3`） | 案D: SharePoint 一意制約＋Power Apps 再試行誘導 |
|---|---|---|---|---|
| **追加コスト** | 0 円（標準のみ） | 0 円（標準のみ） | 0 円（**PowerApps (V2) トリガー + SharePoint 標準コネクタ + 同時実行度=1** は標準機能） | 0 円（標準のみ） |
| **委任警告** | **0 件** | **0 件** | **0 件**（採番がサーバー側へ完全移譲） | **0 件** |
| **2,000 件超耐性** | △（`OP-9999` まで可。10,000件超で文字列降順逆転） | **◎**（件数無制限） | **◎**（C-1 はカウンタリスト常時十数行で 5,000 件しきい値とも無縁。C-2 も索引＋`$orderby=ID desc & $top=1` で安全） | △（10,000件超で文字列降順逆転） |
| **同時登録重複耐性** | **×〜△**（レースコンディション残存） | **◎**（SharePoint サーバーが `ID` を原子的に払い出し） | **◎**（`Concurrency Control = 1` で完全直列化＋SP `EnforceUniqueValues=true` の二重防御） | **○**（SP 一意制約で重複登録自体は防止。競合時はエラー→再押下が必要） |
| **途中失敗時のデータ汚染** | なし（単一 `Patch`） | **△〜×**（1回目成功・2回目失敗で `商談ID` 空欄または `TMP-GUID` が残留。`business_id_naming.md` §4「仮値を黙って生成しない」と緊張） | **◎**（フロー内で確定 ID を生成してから単一 `Create item` を実行するため、未確定・仮IDレコードが `商談` に一切残らない） | なし（単一 `Patch`） |
| **番号の連続性・削除再利用防止** | 削除済み最新番号が再利用され得る | テスト削除等で番号が飛ぶ（`OP-0003`→`OP-0015`）。`business_id_naming.md` §1「SP の item ID と混同しない」方針と緊張 | **◎**（C-1 なら削除済み番号も再利用せず、番号飛びも最小限。既存 `OP-0003` の次を `OP-0004` から連続継続可能） | 削除済み最新番号が再利用され得る |
| **他エンティティ横展開** | 各画面へ個別実装（競合は残る） | 各リストの必須解除が必要 | **◎**（1 つの採番フロー／カウンタリストで顧客・物件・商談・業者・割当・設備・アフター全 7 エンティティを統一可能） | 各リストの一意制約設定が必要 |
| **レスポンス / 運用負荷** | 高速（〜1秒）・フロー管理不要 | 中（2回 Patch、1〜2秒） | 中（フロー経由 1.5〜3秒）・フロー接続/実行専用ユーザー管理が必要 | 高速（〜1秒） |
| **PO 承認要否** | 低（検証アプリ式修正のみ） | 高（B-1: スキーマ必須解除＋欠番許容承認 / B-2: 仮値許容承認） | 中〜高（フロー新設＋SP 一意制約設定［＋C-1 なら小規模カウンタリスト新設］承認） | 中（SP 一意制約設定承認） |

### 2.4 推奨案（1 本）と現実的な二段階移行手順

#### 推奨案（本命）: **案C（Power Automate 標準コネクタ［同時実行度=1］＋ SharePoint `OpportunityId` 索引/一意制約＋専用カウンタリスト `SequenceCounters` 併用［案C-1］）**

- **選定理由**:
  1. **M365 標準ライセンス内で完結**（追加課金ゼロ）しながら、**委任上限（2,000 件）・SharePoint 5,000 件ビューしきい値・10,000 件超の桁上がり（`OP-9999` → `OP-10000`）・同時登録重複・削除済みID再利用** の 5 課題をすべて根本解消できる唯一の方式である。
  2. `business_id_naming.md` §1/§4（「SP 内部 `ID` と混同しない」「仮値・機械値を生成しない」）および `crm_p1_input_and_search_runbook.md`（「`tenant-adapter-retry-required`・重複0件・片側Code 0件」）の双方と完全に整合する。
  3. 今後、顧客（`C`）・物件（`B`）・業者（`V`）・業者割当（`SA-`）・設備（`EQ-`）・アフター（`AS-`）の同時登録競合を解消する際も、**同じ `SequenceCounters` リスト＋共通フロー** へそのまま横展開できる。
- ※ もし PO が新規リスト（`SequenceCounters`）の追加を望まない場合は、同一アーキテクチャの **案C-2（既存 `商談` リストの `OpportunityId` 一意制約＋Power Automate 同時実行度=1＋`$orderby=ID desc & $top=1`＋最大 3 回リトライ）** へ簡略化できる（ただし削除済み最新番号の非再利用は C-1 のみ保証）。

#### 推奨フロー設計概要（案C-1）

1. **専用リスト `SequenceCounters`**（管理用・非公開または管理者のみ直接編集、フロー実行アカウントで読み書き）:
   - 列: `Title`（= `EntityKey`, 例: `"Opportunity"`, 一意索引）, `Prefix`（例: `"OP-"`）, `LastNumber`（数値, 例: `3`）, `MinWidth`（数値, 例: `4`）
2. **Power Automate インスタントフロー `CRM_CreateOpportunity`**（標準コネクタのみ）:
   - **トリガー**: `PowerApps (V2)`（入力: 商談名、顧客ItemID、フェーズ、工事区分、商談所有者、確度、希望時期、決定権者、見込金額、メモ等）。トリガー設定で **同時実行制御（Concurrency Control）= ON、並列度（Degree of Parallelism）= `1`** を設定。
   - **ステップ 1（顧客整合検証）**: `Get item`（`顧客V1(検証用)`, `ID = 顧客ItemID`）で `CustomerId` をサーバー側で確定（片側 Code 防止）。存在しなければ `{ok: false, error: "顧客が見つかりません"}` を返却。
   - **ステップ 2（原子的採番）**: `SequenceCounters` から `Title eq 'Opportunity'` を取得 → `nextNum = LastNumber + 1` → `newOppId = concat(Prefix, formatNumber(nextNum, '0000'))`（`nextNum >= 10000` でも自動拡張され切詰めなし）→ `Update item` で `LastNumber = nextNum` に更新。
   - **ステップ 3（商談登録＋一意制約リトライ）**: `商談` リストへ `Create item`（`OpportunityId = newOppId`, `CustomerLookup Id = 顧客ItemID`, `CustomerCode = 確定顧客ID`, その他項目）。万一外部手動登録等で HTTP 400/409 一意制約違反が起きた場合は `Do Until` で最大 3 回（`retryLimit = 3`）インクリメント再試行。
   - **ステップ 4（応答）**: `Respond to a PowerApp or flow` で `{ok: true, opportunityId: newOppId, itemId: <作成ID>, error: ""}` を返却。
3. **Power Apps 側（`Screen2 > Button1.OnSelect`）**:
   - `With({_res: CRM_CreateOpportunity.Run(...)}, If(_res.ok, Notify("商談を登録しました: " & _res.opportunityId, NotificationType.Success); NewForm(Form1); Reset(TextInput1), Notify("登録に失敗しました: " & _res.error, NotificationType.Error)))`
   - 委任警告 **0 件**、クライアント側 `Patch`・採番ロジックが完全消滅。

#### 二段階移行手順（安全・無停止）

| フェーズ | 実施内容 | 依存・承認ゲート | 検証方法 |
|---|---|---|---|
| **Phase 1（即時適用可）** | `Screen2 > Button1.OnSelect` を §1.3(1) の委任式（`Refresh` + `SortByColumns` + `First` + 事前 `LookUp` + `varDealSaving`）へ置換し、検証アプリを保存・公開。 | **承認不要**（検証アプリ内の数式改善のみ。スキーマ/データ/フロー変更なし） | App Checker で `Screen2` の委任警告 1 → 0 件、エラー 0 件を確認（プレビューのみ、実データ書込不要）。 |
| **Phase 2-1（PO 承認・設計確定）** | ① 商談IDプレフィックス確定（`OP-` 継続 vs `OPP-` 統一）、② `商談.OpportunityId` の SharePoint 索引・一意制約設定許可、③ `SequenceCounters` リスト＋標準 Power Automate フロー新設・実行専用アカウント運用方針の承認を取得。 | **PO 承認必須**（SharePoint スキーマ・フロー新設） | 承認記録・既存 `商談` 全行の `OpportunityId` 重複ゼロ事前確認（読み取り専用 GET）。 |
| **Phase 2-2（sandbox 構築・受入試験）** | `nojima-crm-sandbox` に一意制約/索引・`SequenceCounters`（初期値＝既存最大番号）・`CRM_CreateOpportunity` フローを作成し、検証アプリの `Button1.OnSelect` をフロー呼出しへ切替。 | Phase 2-1 完了 | 2 ブラウザ同時二重送信テストで重複 0 件・片側 Code 0 件・連番整合を確認（検証用テストレコードは命名識別）。 |
| **Phase 2-3（横展開・任意）** | 同じ `SequenceCounters`＋採番フロー方式を `顧客V1` / `物件` / `業者マスタ` / `協力業者割当` / `設備メーカー仕様` / `アフター管理` へ順次適用。 | 個別承認 | 同上。 |

---

## 3. 商談区分マスタ画面（`scrMasterSettings`）の整理設計

### 3.1 アプリ全体の全量参照棚卸し（v52 ライブ版）

展開した全ファイル（`Src/*.pa.yaml`, `Controls/*.json`, `Properties.json`, `References/DataSources.json`）に対し、`scrMasterSettings`・`商談区分マスタ`・`52b905d5-3593-449b-b04d-663f0841e4ba` および全 `Navigate()` 呼び出し（全 18 箇所）を網羅検索した結果は以下の通りである。

| 対象ファイル / 画面 | 参照箇所 | 内容 | 他機能からの利用有無 |
|---|---|---|---|
| `Src/Screen2.pa.yaml` (L960–968) | `btnOpenMasterSettings` | `Text = "選択肢の設定（管理者）"`, `OnSelect = Navigate(scrMasterSettings)` | **唯一の遷移元ボタン**（他 5 画面・`App.StartScreen` からの遷移なし） |
| `Src/scrMasterSettings.pa.yaml` (L1–161) | 画面本体（14 コントロール） | `drpMsCategory`（`["フェーズ", "工事区分", "希望時期", "決定権者"]`）、`galMsMaster`、`txtMsTitle`、`txtMsSort`（**W2**）、`tglMsActive`、`btnMsSave`（**W3〜W5**）、`btnMsNew`、`btnMsBack` | 画面内ローカル変数 `locItem` のみ。他画面から参照される出力・グローバル変数なし |
| `Src/Screen2.pa.yaml` (`Form1`) | `DataCardValue3` / `4` / `8` / `9` | フェーズ・工事区分・希望時期・決定権者の 4 列すべてが SharePoint 正規 Choice 準拠の固定 `Table(...)` へ統一済み（v51 公開済） | **`商談区分マスタ` 参照なし（0 箇所）** |
| `Src/App.pa.yaml` / `Screen1` / `Screen3` / `scrPropertyDetail` / `scrVendorRegister` | — | 全量検索結果: **0 件** | **参照なし（0 箇所）** |
| `References/DataSources.json` / `Properties.json` | データソース接続 `商談区分マスタ` | SharePoint リスト `List2` (`52b905d5-3593-449b-b04d-663f0841e4ba`) への接続定義 | `scrMasterSettings` 以外から未参照 |

### 3.2 残すべき項目の有無と放置リスク

- **残すべき項目**: **なし（0 件）**。`drpMsCategory` が扱う 4 区分（フェーズ・工事区分・希望時期・決定権者）すべてが `Screen2` で SharePoint 正規 Choice 基準へ移行済みであり、アプリ内の他機能（顧客・物件・工事・業者・設備・点検・アフター）は一切 `商談区分マスタ` を参照していない。
- **放置リスク**:
  1. **運用混乱（サイレント不整合）**: `Screen2` 上部に「選択肢の設定（管理者）」ボタンが見えたままのため、管理者が画面から項目を追加・並び替え・無効化しても `Screen2` の商談登録フォームには一切反映されない。
  2. **委任警告の温床**: アプリ全体の残存委任警告 5 件のうち **4 件（80%）** がこの未使用画面に集中している。

### 3.3 安全な整理手順（最小変更・エラー 0 件維持）

ロールバック容易性と PO 承認範囲に応じて、**Step A（非破壊・最小変更）** と **Step B（PO 承認後の完全整理）** の 2 段階を確定する。

#### Step A: 最小変更による安全な非表示化＋警告解消（即時適用可・1 プロパティで即戻し可能）

1. `Screen2 > btnOpenMasterSettings`:
   - `Visible`: `=false`
   - `DisplayMode`: `=DisplayMode.Disabled`（誤操作防止）
   - ※ コントロールと `scrMasterSettings` 画面自体は削除しないため、万一 PO が将来「マスタ画面を再活用したい」と判断した場合も `Visible = true` に戻すだけで即時復元可能。
2. `scrMasterSettings`（残置する場合の App Checker クリーン化）:
   - `txtMsSort.Default` を §1.3(2) の委任式へ置換（W2 解消）。
   - `btnMsSave.OnSelect` を §1.3(3) の委任式へ置換（W3〜W5 解消）。
   - （任意）`lblMsHeader.Text` に `"商談区分マスタ設定（現在未使用：選択肢はSharePoint列定義が正本）"` と注記を付与し、Studio 開発者の誤用を防止。
3. **確認**:
   - App Checker で **数式エラー 0 件・委任警告 0 件**（§1.3(1) の W1 修正と同時適用時）。
   - プレビューで `Screen2` に「選択肢の設定（管理者）」ボタンが表示されず、商談登録フォーム（顧客・フェーズ・工事区分・希望時期・決定権者等）の表示・戻るボタンに変化がないことを確認。

#### Step B: PO 承認後の画面・接続の完全整理（最終推奨・技術的負債の完全除去）

PO から「`scrMasterSettings` のアプリ内廃止および `商談区分マスタ` 接続解除」の承認を得た後、**参照切れエラーを起こさない厳密な順序** で以下を実行する。

1. **遷移ボタン削除**: `Screen2 > btnOpenMasterSettings` を削除（`scrMasterSettings` への唯一の参照を先に除去）。
2. **画面削除**: ツリービューから `scrMasterSettings` 画面を削除（これにより W2〜W5 の委任警告 4 件が一括消滅）。
3. **データソース接続解除**: 左ペイン「データ」タブから `商談区分マスタ` を削除（アプリ内参照が 0 件になってから切断するため、数式エラー 0 件を維持）。
4. **確認・公開**:
   - App Checker で **数式エラー 0 件・委任警告 0 件** を確認。
   - プレビューで `Screen1 → Screen2 → 顧客カルテへ戻る`、および他画面（`Screen3` / `scrPropertyDetail` / `scrVendorRegister`）の遷移・表示にエラーが出ないことを確認し、保存・公開。
5. **SharePoint リスト本体の扱い（厳守）**:
   - **SharePoint 検証サイトの `商談区分マスタ`（`List2`）本体および格納データは削除しない**（アプリからの接続解除のみ）。SharePoint リストの退避・廃止は別タスクとして PO 承認後に実施する。

---

## 4. 次の Power Apps Studio 適用ステップ（承認区分別ロードマップ）

他チャットの Studio 編集ロック競合が解消したクリーンなセッションで、以下の順序で適用することを推奨する。

### 4.1 そのまま安全適用できる変更（検証アプリのみ・スキーマ/データ/フロー変更なし）

| 順序 | 対象画面・コントロール | 変更内容 | 効果 | ロールバック |
|---|---|---|---|---|
| 1 | `Screen2 > Button1` (`OnSelect` / `DisplayMode`) ＋ `Screen2.OnVisible` | §1.3(1) の委任式（`Refresh` + `SortByColumns` + `First` + 事前 `LookUp` + `varDealSaving`）へ置換 | **委任警告 W1 解消**・2,000件超対応・二重押下防止 | バージョン復元（v52 へ戻す） |
| 2 | `Screen2 > btnOpenMasterSettings` (`Visible` / `DisplayMode`) | `Visible = false`, `DisplayMode = DisplayMode.Disabled` | 未使用マスタ画面への誤遷移・運用混乱を即遮断 | `Visible = true` へ戻すのみ |
| 3 | `scrMasterSettings > txtMsSort.Default` & `btnMsSave.OnSelect` | §1.3(2)(3) の委任式へ置換（※Step B を即時承認済みなら 2・3 の代わりに Step B へ直行可） | **委任警告 W2〜W5 解消** → **アプリ全体 委任警告 0 件・エラー 0 件達成** | バージョン復元 |

**適用時検証ゲート（実データ非変更）**:
- App Checker: 数式エラー **0 件** / 委任警告 **0 件**。
- Studio プレビュー（F5）: `Screen1 → Screen2` で「選択肢の設定（管理者）」ボタンが非表示であること、4 選択肢列（フェーズ/工事区分/希望時期/決定権者）が SP 正規順で動作すること（登録ボタンは未押下）。
- 公開後 `pac canvas download` で差分検証し、`Screen2` / `scrMasterSettings` 以外の画面が無変更であることを確認。

### 4.2 PO 承認が必要な変更（別フェーズ・別ゲート）

| 項目 | 承認が必要な意思決定内容 | 対象範囲 |
|---|---|---|
| **A. `scrMasterSettings` 完全廃止（Step B）** | `scrMasterSettings` 画面・`btnOpenMasterSettings`・アプリ内 `商談区分マスタ` 接続の削除可否（SharePoint リスト `List2` 本体は残置）。 | 検証アプリのみ |
| **B. 商談IDプレフィックス確定** | 既存実機 `OP-0001〜0003` に合わせて `OP-` を正式採用するか、設計正本（`lists.json`）に合わせて新規から `OPP-` へ統一するか（既存行は再採番しない）。 | 仕様正本 / 検証環境 |
| **C. サーバー側採番移行（Phase 2: 案C）** | ① `商談.OpportunityId` の SharePoint 索引・一意制約（`EnforceUniqueValues=true`）設定、② Power Automate 標準フロー `CRM_CreateOpportunity`（同時実行度=1）新設および実行専用ユーザー方針、③ 専用カウンタリスト `SequenceCounters` 新設可否（C-1 vs C-2）。 | SharePoint スキーマ / Power Automate / 検証アプリ |
| **D. 他 6 エンティティへの採番横展開** | 顧客・物件・業者・割当・設備・アフターへの同方式展開時期と優先度。 | 全体計画 |

---

## 5. 副次発見メモ（スコープ外・参考）

- `Src/Screen2.pa.yaml`（L831–844）の `メモ・次アクション_DataCard1` の `Visible` プロパティが `=DataCardValue9.Selected.Value = "その他"` となっており、決定権者で `"その他"` を選んだときしか `メモ・次アクション` 入力欄が表示されない状態になっている（`TextInput1.Visible` と同じ条件が誤って設定されている可能性が高い）。本タスクのスコープ外のため設計変更には含めていないが、別件として仕様意図を PO へ確認することを推奨する。

---

## 6. Phase 1 適用・検証・公開・後始末証跡（2026-12-24 16:12–16:31 JST、v53 ライブ公開）

PO 一任済みの安全な Phase 1 範囲（検証アプリ内のみ・非破壊）を `野島建設CRM_顧客カルテ_検証v01`（App ID: `10158858-4777-463e-9f0d-d21a582b28d3`）へ適用・検証・保存・公開し、Power Apps Studio を閉鎖して編集ロックを解放した。SharePoint スキーマ・実データ・権限・本番・旧デモ・PR への変更は一切行っていない。`scrMasterSettings` 画面本体および `商談区分マスタ` データソース接続は PO 承認事項として残置している。

### 6.1 適用変更一覧（v52 → v53）

| 対象画面 | コントロール / プロパティ | 適用内容 | 目的・効果 |
|---|---|---|---|
| `Screen2` | `Screen2.OnVisible` | `=Set(varDealSaving, false)` を追加 | 画面表示時に保存中フラグを確実に初期化 |
| `Screen2` | `Button1.DisplayMode` | `=If(varDealSaving, DisplayMode.Disabled, DisplayMode.Edit)` を追加 | 保存処理中の二重押下を UI レベルでも防止 |
| `Screen2` | `Button1.OnSelect` | 非委任 `Max(Filter(商談, StartsWith(商談ID, "OP-")), ...)` を、`!varDealSaving` ガード＋`Refresh(商談)`＋`First(SortByColumns(Filter(商談, StartsWith(商談ID, "OP-")), "OpportunityId", SortOrder.Descending)).商談ID`＋事前 `LookUp(商談, 商談ID = _id)` 重複検知＋`OP-` プレフィックス維持の委任式へ置換 | **委任警告 W1 解消**・2,000 件超対応・二重押下防止（`OP-` 維持） |
| `Screen2` | `btnOpenMasterSettings.Visible` | `=false` を設定 | 未使用マスタ画面への誤遷移導線を非破壊で遮断 |
| `scrMasterSettings` | `txtMsSort.Default` | `Max(Filter(商談区分マスタ, ...), SortOrder)` を `First(SortByColumns(Filter(商談区分マスタ, Category = drpMsCategory.Selected.Value), "SortOrder", SortOrder.Descending)).SortOrder` へ置換 | **委任警告 W2 解消**（既存表示順最大 70 に対する算出値 `"71"` 一致を確認） |
| `scrMasterSettings` | `btnMsSave.OnSelect` | `LookUp(商談区分マスタ, Category = ... && Title = ... && ID <> ...)` を `With({_dup: LookUp(商談区分マスタ, Category = drpMsCategory.Selected.Value && Title = Trim(txtMsTitle.Text))}, If(!IsBlank(_dup) && _dup.ID <> Coalesce(locItem.ID, 0), ...))` へ分離 | **委任警告 W3〜W5（`ID` / `<>` / `&&` の 3 件）を一括解消** |

### 6.2 App Checker・プレビュー検証結果

- **App Checker（Power Apps Studio 上）**:
  - 「数式」カテゴリ: **`エラーは検出されませんでした`**（アプリ全体の **数式エラー 0 件・委任警告 0 件** を達成）。
- **Studio プレビュー（F5、実データ作成/更新/削除なし）**:
  - `Screen2`: 「顧客カルテへ戻る」「商談を登録」（活性状態）および商談フォーム全項目が正常表示され、**「選択肢の設定（管理者）」ボタン（`btnOpenMasterSettings`）が非表示**であることを確認。「工事区分」ドロップダウンを展開し SP 正規 4 択（`新築工事` / `増改築工事` / `大規模リノベーション` / `その他`）の表示を確認（登録ボタン未押下）。
  - `scrMasterSettings`: 表示順既定値が `"71"`（置換前と同一）で正常表示されることを確認（保存ボタン未押下）。

### 6.3 保存・公開バージョンおよび `pac canvas download` ライブ差分証跡

- **公開バージョン**: **バージョン 53（ライブ）**（直前: バージョン 52 `2026/12/24 11:56:00` JST）
- **時刻・環境情報（Maker Portal バージョン一覧 / 詳細 / 公開通知）**:
  - 変更済み（保存）: `2026/12/24 16:27:54` JST（`Header.json > LastSavedDateTimeUTC: 12/24/2026 07:27:53`）
  - 公開完了通知: `2026/12/24 16:29:24` JST（`Publish successful: 野島建設CRM_顧客カルテ_検証v01 is now available to everyone.`）
  - Power Apps リリース: `3.26121.9` / ライセンス種別: `標準`（追加ライセンスなし）
- **公開後の `pac canvas download` ライブ版検証**:
  - `Properties.json`: `ParserErrorCount = 0` / `BindingErrorCount = 0`、`商談区分マスタ` を含む全 11 データソース接続を維持。
  - `AppCheckerResult.sarif`: **`app-SuggestRemoteExecutionHint*`（委任警告）= 0 件**（v52 の 5 件から完全 0 件化をライブバイナリでも確認）。
  - 全 7 `.pa.yaml` 差分照合（v52 vs v53）:
    - **変更あり（2 ファイルのみ）**: `Screen2.pa.yaml`（`OnVisible`, `Button1.DisplayMode`, `Button1.OnSelect`, `btnOpenMasterSettings.Visible`）および `scrMasterSettings.pa.yaml`（`txtMsSort.Default`, `btnMsSave.OnSelect`）。
    - **完全無変更（6 ファイル）**: `_EditorState.pa.yaml`, `App.pa.yaml`, `Screen1.pa.yaml`, `Screen3.pa.yaml`, `scrPropertyDetail.pa.yaml`, `scrVendorRegister.pa.yaml`。

### 6.4 Power Apps Studio 閉鎖・編集ロック解放証跡

1. 初回 Studio 起動時に前回セッション由来の読み取り専用ロックが表示されたため、他チャット未使用の確認に基づき「オーバーライド」で編集権を取得して `(編集中)` 状態を確認した。
2. v53 の公開完了（`16:29:24 JST`）後、Studio コマンドバーの「戻る」→ 確認ダイアログ「移動」を押下して Studio セッションを正規終了した。
3. Maker Portal のバージョン一覧で **バージョン 53 `ライブ`** を確認したのち、ブラウザタブを `about:blank` へ遷移し、Power Apps Studio の編集タブが 0 枚であることを `list_pages` で確認して完了した。

### 6.5 残る PO 承認事項（本作業では未変更）

1. `scrMasterSettings` 画面本体・`btnOpenMasterSettings`・アプリ内 `商談区分マスタ` データ接続の完全削除（Step B。SharePoint リスト本体は別途扱い）。 → **下記 §7 にてオーナー承認（「進めて」指示）に基づき完了済（v54 ライブ公開）**。
2. 商談ID 採番の Phase 2（Power Automate 標準コネクタ同時実行度=1 ＋ SharePoint `OpportunityId` 一意制約/索引 ＋ `SequenceCounters` リストまたは `retryLimit=3`）への移行および他 6 エンティティへの横展開（プレフィックスは確定済みの `OP-` を前提に設計正本との整合も確認）。

---

## 7. Step B 完全削除・検証・公開・後始末証跡（2026-12-24 20:10–20:22 JST、v54 ライブ公開）

オーナー承認（「進めて」指示）に基づき、検証アプリ `野島建設CRM_顧客カルテ_検証v01`（App ID: `10158858-4777-463e-9f0d-d21a582b28d3`、環境: `野島建設株式会社　友道事務所 (default)`）に対し、§3.3 Step B の完全削除を厳密な順序で適用・検証・保存・公開し、Power Apps Studio を正規終了して編集ロックを解放した。SharePoint サイト（`nojima-crm-sandbox`）上の「商談区分マスタ」リスト本体および実データ・スキーマ・権限・資格情報・本番環境・旧デモ環境・Git PR への変更は一切行っていない。

### 7.1 削除前最終確認（v53 ライブ版 `pac canvas download`）

- 適用前に `pac canvas download --name 10158858-4777-463e-9f0d-d21a582b28d3` で現行ライブ版 v53（`Header.json > LastSavedDateTimeUTC: 12/24/2026 07:27:53`）を取得し、`Src/*.pa.yaml` 全ファイルで `scrMasterSettings` / `商談区分マスタ` / `52b905d5-3593-449b-b04d-663f0841e4ba` / `btnOpenMasterSettings` を網羅検索した。
- 参照箇所は `Screen2.pa.yaml` の `btnOpenMasterSettings`（L1012, L1016）、`scrMasterSettings.pa.yaml` 本体、および `_EditorState.pa.yaml`（L16）のみであり、他 4 画面（`Screen1` / `Screen3` / `scrPropertyDetail` / `scrVendorRegister`）および `App.pa.yaml` からの参照が **0 件** であることを再確認した。

### 7.2 適用変更一覧（v53 → v54、参照切れゼロの厳密順序）

| 順序 | 削除対象 | 操作内容（検証アプリ内のみ） | 結果 |
|---|---|---|---|
| 1 | `Screen2 > btnOpenMasterSettings` | ツリービューの「その他のオプション」→「削除」でボタンを削除 | `scrMasterSettings` への唯一の参照を除去（`Screen2` 残存コントロール: `TextInput1`, `Button3`, `Button1`, `Form1`） |
| 2 | `scrMasterSettings` 画面本体 | ツリービューの「その他のオプション」→「削除」で画面を削除 | 画面一覧から完全削除（残存 5 画面: `Screen1`, `scrPropertyDetail`, `Screen2`, `Screen3`, `scrVendorRegister`） |
| 3 | アプリ内データソース接続 `商談区分マスタ` | 左ペイン「データ」→ `商談区分マスタ` の「その他のオプション」→「削除」でアプリ内接続のみ解除 | `アプリから 商談区分マスタ を正常に削除しました` を確認（SharePoint リスト本体・実データは非変更・残置。残存 SharePoint 接続: 10 件） |

### 7.3 App Checker・F5 プレビュー検証結果

- **App Checker（Power Apps Studio 上）**:
  - 「数式」カテゴリ: **`エラーは検出されませんでした`**（アプリ全体の **数式エラー 0 件・委任警告 0 件** を維持）。
  - 「ランタイム」「データ ソース」カテゴリ: いずれも指摘 **0 件**。
- **Studio プレビュー（F5、テストレコードの作成・更新・削除なし）**:
  - **`Screen1`（顧客カルテ）**: 顧客検索・一覧（1029 件）、選択顧客 `銭谷 嘉晃`（`C1032 ｜ OB`）、関連物件 1 件（`銭谷 嘉晃様邸` `B0032`）、商談 2 件、工事履歴 1 件が正常表示され、エラーなし。
  - **`Screen2`（商談登録）**: `Screen1` の「商談登録」から正常遷移。`顧客カルテへ戻る`・`商談を登録`（活性状態）およびフォーム全項目（商談名・顧客 `選択済み: 銭谷 嘉晃`・フェーズ・工事区分・商談所有者・確度(%)・希望時期・決定権者・見込金額）が正常表示され、`btnOpenMasterSettings`（「選択肢の設定（管理者）」）が存在しないことを確認（登録ボタン未押下、「顧客カルテへ戻る」で復帰）。
  - **`scrPropertyDetail`（物件詳細）**: `Screen1` の「物件詳細」から正常遷移。`銭谷 嘉晃様邸`（`B0032` / `C1032`）、業者割当 34 件・設備仕様 1 件・工事履歴 1 件・タブ群（概要・工事履歴 / 業者・設備 / 性能・仕様 / 点検・アフター）・施工図面セクションが正常表示され、エラーなし。

### 7.4 保存・公開バージョンおよび `pac canvas download` ライブ差分証跡

- **公開バージョン**: **バージョン 54（ライブ）**（直前: バージョン 53 `2026/12/24 16:27:54` JST）
- **時刻・環境情報（Maker Portal バージョン一覧 / 公開通知）**:
  - 変更済み（保存）: `2026/12/24 20:20:14` JST（`Header.json > LastSavedDateTimeUTC: 12/24/2026 11:20:13`）
  - 公開完了通知: `2026/12/24 20:21:02` JST（`Publish successful: 野島建設CRM_顧客カルテ_検証v01 is now available to everyone.`）
  - 更新者: `谷口 秀樹` / Power Apps リリース: `3.26121.9` / ライセンス種別: `標準`
- **公開後の `pac canvas download` ライブ版検証（v53 vs v54）**:
  - `Src/scrMasterSettings.pa.yaml`: **完全消失**（`Src/` 内ファイル数 8 → 7）。
  - `References/DataSources.json` および `Properties.json`（`LocalConnectionReferences`）: **`商談区分マスタ`（`52b905d5-3593-449b-b04d-663f0841e4ba`）が完全除外**（接続 SharePoint リスト 11 件 → 10 件）。
  - `Properties.json`: **`ParserErrorCount = 0` / `BindingErrorCount = 0`**。
  - `AppCheckerResult.sarif`: 総指摘 126 件（v53 の 137 件から 11 件減）、**エラー 0 件・委任警告（`app-SuggestRemoteExecutionHint*`）= 0 件**。
  - 展開全ファイル横断検索（`scrMasterSettings|商談区分マスタ|52b905d5-3593-449b-b04d-663f0841e4ba|btnOpenMasterSettings`）: **残存参照 0 件**。
  - `.pa.yaml` 差分照合（v53 vs v54）:
    - **削除（1 ファイル）**: `scrMasterSettings.pa.yaml`。
    - **変更あり（2 ファイルのみ）**: `Screen2.pa.yaml`（`btnOpenMasterSettings` 定義ブロックの削除のみ）、`_EditorState.pa.yaml`（`- scrMasterSettings` 行の削除のみ）。
    - **完全無変更（5 ファイル）**: `App.pa.yaml`, `Screen1.pa.yaml`, `Screen3.pa.yaml`, `scrPropertyDetail.pa.yaml`, `scrVendorRegister.pa.yaml`。

### 7.5 Power Apps Studio 閉鎖・編集ロック解放証跡

1. 初回 Studio 起動時よりロック競合なく `(編集中)` 状態で作業を実施。
2. v54 の公開完了通知（`20:21:02 JST`）確認後、Studio コマンドバーの「戻る」→ 確認ダイアログ「移動」を押下して Studio セッションを正規終了した。
3. Maker Portal の「バージョン」タブで **バージョン 54 `ライブ`（`2026/12/24 20:20:14`）** を確認したのち、ブラウザタブを `about:blank` へ遷移し、`list_pages` で Power Apps Studio の編集タブが **0 枚** であることを確認して編集ロックを完全解放した。
