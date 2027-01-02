# 物件「築年帯自動振り分け」フロー是正・停止・置換 runbook（P0）

> 2027-01-02更新: **本版はコード・手順案、実機変更なし**。既存Flow09/10はPO決定で停止中。[1/5再開レビュー資料](built_age_band_restart_20270105.md)の現況/承認ゲートを優先し、過去の移行件数や期日をそのまま再実行しない。HIGH領域 `provisioning/schema/lists.json` は未変更。
> 対象環境（実機適用時・PO/管理者承認後のみ）: `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` / Power Automate `Default-6688ec74-1f29-4f33-b0d1-95b704a57218`（本番接続・実顧客データ禁止）。
> 関連定義: [flow09_property_built_age_band_sync.json](../notifications/flows/flow09_property_built_age_band_sync.json)、[flow10_property_built_age_band_annual_sweep.json](../notifications/flows/flow10_property_built_age_band_annual_sweep.json)、[built_age_band_sandbox.binding.json](../notifications/flows/built_age_band_sandbox.binding.json)、[after_service_inspection_board_runbook.md](after_service_inspection_board_runbook.md)。

> **B5 更新（2027-01-02）**: OPC Part URIを維持し、ETag条件付きMERGEを追加したunmanaged solution `.zip`（v1.0.0.2）を生成済み → [built_age_band_package_import_runbook.md](built_age_band_package_import_runbook.md)（`dist/flows/NojimaBuiltAgeBandRemediation_1_0_0_2.zip`）。環境変数バインドは引き続き未実装（`definition.parameters`）。

---

## 1. 監査事実と正本（SSOT）

2026-12-29 実機監査（`crm_status_report_20261229.md`, 06:20〜06:35 JST）および最新 `main`（`provisioning/schema/lists.json`・PR #339/#340）から確定している事実は次のとおり。

### 1.1 スキーマ正本（`provisioning/schema/lists.json` — HIGH 領域・変更禁止）

`Properties.BuiltAgeBand`（表示名 `築年帯`, Choice, 索引あり, 任意）の正本選択肢は **現行 8 区分** である（旧 4 区分 `築5年未満` / `5〜10年` / `10〜20年` / `20年以上` へ差し戻さない）。

| 区分種別 | 選択肢（SSOT 順） | 自動算定・上書き可否 |
|---|---|---|
| 自動算定 6 区分 | `1ヶ月点検` / `1年点検` / `2年点検` / `10年点検` / `20年点検` / `20年以上` | `CompletionDate` が有効かつ差分があるときのみ更新対象 |
| 保護 2 区分 | `未実施` / `要望なし` | **自動算定禁止・上書き禁止**（PR #340 方針: 手動または別途承認フロー専用） |

### 1.2 実機データの状態と想定更新件数（2026-12-29 時点）

- リスト: `物件`（`/Lists/List`, GUID `274d16a4-25c7-426c-9df6-236f291cb48e`）、総件数 **1,027 件**
  - `CompletionDate`（竣工年月日）: あり **963 件** / なし **64 件**
  - Choice 列定義自体は実機も新 8 区分へ更新済み。
  - 一方、レコード値は以下のとおり旧値が残存し、『築年帯別ボード』が **13 レーン崩壊** している:
    - 現行選択肢に該当する既存値: `20年以上` **272 件**（新 7 レーン `1ヶ月点検`〜`20年点検`・`未実施`・`要望なし` は各 **0 件**）
    - 観察済み旧値（ゴーストレーン **689 件**）: `10〜20年` **322 件** / `2〜10年` **295 件** / `平成6年以前` **70 件** / `築2年未満` **2 件**
    - 空欄（未割り当て）: **66 件**（うち `CompletionDate` あり **2 件**、なし **64 件**）
- **重要（想定更新件数 `varPlannedUpdateCount` の正確なレンジ）**:
  - `272 + 689 + 2 = 963` 件すべてに `CompletionDate` が入っている。
  - 既存 `20年以上` **272 件** の中には、旧ロジックでは `age >= 20` で `20年以上` だったが、PR #340 基準では `age <= 20`（例: 築ちょうど 20 年の 2006 年竣工など）で `20年点検` へ再分類される行が含まれ得る（また万一 `CompletionDate` と不整合な行があれば同様に差分更新対象となる）。
  - したがって、`flow10` の `varPlannedUpdateCount` は次のレンジになる（異常日付・未来日がない前提）:
    - **`allowLegacyValueMigration = false`（既定）**: **2 件〜最大 274 件**（空欄かつ `CompletionDate` あり **2 件** ＋ 既存 `20年以上` **272 件** のうち新基準と不一致の件数）。旧値 689 件はロックされ更新されない。
    - **`allowLegacyValueMigration = true`（移行時）**: **691 件〜最大 963 件**（旧値 **689 件** ＋ 空欄かつ `CompletionDate` あり **2 件** ＋ 既存 `20年以上` **272 件** のうち新基準と不一致の件数）。`CompletionDate` 欠損 **64 件** は常にスキップされる。
  - Phase 3 の `dryRun=true` 事前実行では、実測の `varPlannedUpdateCount` がこのレンジ内であることを確認し、既存 `20年以上` 272 件から `20年点検` 等へ動く件数も含めて PO 確認を取ること。

### 1.3 テナント既存 3 フローの状態と問題点

| 既存フロー名 | 2026-12-29 状態 | 監査所見 | リポジトリ上の扱い |
|---|---|---|---|
| `物件 築年帯自動振り分け` | **ON** | 累計 **42,261 回超**（昨日 3,482 回＋12/27 以前 38,779 回）。2026-12-23 08:39:08 以降 **「パフォーマンス低下（ExecutionThrottling）」自動無効化寸前警告**。旧築年帯ロジックのまま稼働し自己再発火している。 | Phase 0 で最優先 **OFF** → 承認後 `flow09` へ置換 |
| `物件_築年帯自動設定` | **OFF** | 12/25 までに **45,365 回** 実行後に停止済み（トリガー条件が旧区分のまま新区分を書き込み毎分更新していた旧ループ原因フロー）。 | **OFF 維持**・再有効化禁止（アーカイブ/削除候補） |
| `物件 築年帯年次更新` | **ON** | スケジュール型（次回 **2027-01-01 00:05 JST**）。差分チェックなしで全件更新するため、旧値書込みと `CRM - 点検予定自動生成`（`flow06`）一斉連鎖起動の危険がある。 | **2027-01-01 00:05 JST より前**に Phase 0 で **OFF** → 承認後 `flow10` へ置換 |

---

## 2. 原因分析（確定事実と未確認事項の分離）

1. **確定している構造的原因（監査証跡＋runbook 履歴より）**:
   - **自己再トリガー無限ループ**: `Properties` の「作成または変更時（`GetOnUpdatedItems`）」トリガーが `BuiltAgeBand` を `PatchItem` で書き戻す際、トリガー条件側に「現在値 ≠ 算出目標値」の差分遮断がない（または旧選択肢前提の条件と新選択肢の書込値が食い違う）ため、更新のたびに再起動して 4 万回超のスロットリングへ至る。
   - **複数ライター競合（ピンポン）**: `物件 築年帯自動振り分け` と `物件_築年帯自動設定`（および `物件 築年帯年次更新`）が同一列 `Properties.BuiltAgeBand` へ異なるルールで書き込む構成になっていた。
   - **無条件一括更新の連鎖**: `物件 築年帯年次更新` が差分判定なしで全件更新すると、`flow06`（`CRM - 点検予定自動生成`）およびアイテム変更トリガーが全物件分一斉に起動し、API コールが集中する。
   - **計算列で代替できない理由**: `WorkHistory.CompletionFiscalYear`（PR #354）と異なり、`BuiltAgeBand` は現在年に依存し、かつ SharePoint ボードビューの `groupBy` および Power Apps `Choices(物件.築年帯)` が Choice 型を要求するため、SharePoint 計算列では代替できない。
2. **未確認事項（実機エクスポート待ち）**:
   - 上記 3 フローの定義 JSON はリポジトリに存在しない（テナント側のみ）。したがって、実機の正確なトリガー条件式・参照列（`CompletionDate` か `BuiltYear` か）・アクション詳細・接続主体は Phase 0 の読取専用エクスポートで確認するまで断定しない。

---

## 3. 阻害点と PO / オーナー確認事項（推測マッピング禁止）

以下の阻害点（**B1〜B5**）が解消されるまで、提案フロー（`flow09` / `flow10`）の有効化・`dryRun=false` 化・旧 689 件の一括更新を行わない。

| ID | 阻害点 | 不明・未確定の内容 | 必要な情報・承認 |
|---|---|---|---|
| **B1** | テナント既存 3 フローの定義未取得 | `物件 築年帯自動振り分け` / `物件_築年帯自動設定` / `物件 築年帯年次更新` の実 JSON が Git 未管理。正確なスロットリング起因式・接続・通知先が未確認。 | Phase 0 で 3 フローを読取専用エクスポート（バックアップ）し、本案との差分を確認。 |
| **B2** | 算定基準と欠損時の扱い未確定 | ① PR #340（`tools/seed/gen_seed.py`）の**暦年差**（`今年(JST) - 竣工年`: 0年=`1ヶ月点検`, 1年=`1年点検`, 2年=`2年点検`, 3〜10年=`10年点検`, 11〜20年=`20年点検`, 21年以上=`20年以上`）を採用するか、`flow06`（`addToTime(CompletionDate, 1/12/24/120/240, 'Month')`）に揃えた**満年月日基準**にするか。② `CompletionDate` 欠損 64 件に対し空欄維持（既定・本案）とするか `BuiltYear` フォールバックを認めるか。 | PO 承認で算定基準（暦年差 vs 満年月日）と `CompletionDate` 欠損 64 件の方針を確定。**確定前は `BuiltYear` への推測フォールバックを行わない。** |
| **B3** | `未実施` の自動遷移ルール未定義 | PR #340 で「`未実施` の自動移行は別途 Power Automate 対応、`要望なし` は手動」とされたが、`AfterService.InspectionCompleted`（現在 920 件すべて `null`）との連動条件が未定義。 | `flow09` / `flow10` は `未実施` / `要望なし` を生成も上書きもしない（保護維持）。自動遷移仕様は別設計で PO 承認。 |
| **B4** | 既存 docs の 4 区分ドリフト | `docs/flows/properties_board_runbook.md` 等の既存 docs に旧 4 区分（`築5年未満` / `5〜10年` 等）の記述が残存している。 | `lists.json` の 8 区分を正本とし、ボード運用 runbook の改訂を別途整合（本 PR では誤認防止の注記のみ反映）。 |
| **B5** | デプロイパッケージ・環境変数未生成＆2027-01-01 期限 | リポジトリには参考 Flow JSON のみあり、Power Automate インポート用 unmanaged solution `.zip`（および環境変数定義）は未生成。また `物件 築年帯年次更新` の次回実行（**2027-01-01 00:05 JST**）が迫っている。 | **2027-01-01 00:05 JST より前**に Phase 0 の手動 OFF を先行実施し、置換は solution `.zip` 準備・PO 承認後に実施。 |

---

## 4. 新フロー設計（コード側の是正案）

### 4.1 `flow09`（`CRM自動連携_09_物件築年帯自動振り分け（安全版）`）

- 役割: `物件 築年帯自動振り分け` および `物件_築年帯自動設定` を統合置換する単一のイベント駆動ライター。JSON 自体に `"state": "Stopped"` を明記し Off でインポートさせる。
- スロットリング・誤更新防止の多層防御:
  1. **ポーリング抑制と直列化**: `recurrence = 15 分`（毎分実行を廃止）、`concurrency.runs = 1`、`splitOn = @triggerOutputs()?['body/value']`。
  2. **トリガー段の 6 重ゲート（条件不一致ならフロー実行 0 回）**:
     - `ID` が非空の正の整数であること（`string(coalesce(...))` + `isInt` + `> 0`）
     - `CompletionDate` 非空
     - `CompletionDate`（JST）の年 `>= 1900`
     - `CompletionDate`（JST）`<= 今日(JST)`（未来日・誤入力を遮断）
     - 現在の `BuiltAgeBand/Value` が保護 2 区分（`未実施` / `要望なし`）でない、かつ許可集合（空欄＋自動算定 6 区分。`allowLegacyValueMigration=true` の場合のみ観察済み旧 4 値 `築2年未満` / `2〜10年` / `10〜20年` / `平成6年以前` を追加許可。未知文字列は常に除外）
     - **自己再トリガー遮断（差分ゲート）**: `currentBand != targetBand`。自身が更新した直後のイベントおよび他列編集はトリガー段で即 `false` となり、フロー実行・API コールともに **0 回**。
  3. **ID ゲート＋最新再読取＋同時更新ガード**: `Scope_Main` 内で `Condition_Valid_Trigger_Id` を通過したときのみ `Get_Property_Latest`（`GetItem`）を実行し、`Latest.ID == Trigger.ID` かつ `Latest.Modified == Trigger.Modified` を検証。トリガー後に別更新が入っていれば古いイベントを安全スキップし、後続の最新イベントで評価する（stale overwrite 防止）。
  4. **二重チェック＋キルスイッチ＋最小部分パッチ**:
     - `dryRun`（既定 **`true`**）が `false` のときのみREST MERGEを実行。
     - bodyは **`BuiltAgeBand` の1列のみ**。最新GetItemのETagをIF-MATCHに指定し、空/ワイルドカードは拒否。再読取後の競合も412で拒否する。
     - 書込retryはnone。412/429/503/timeout/応答不明時は停止して独立再読取し、自動再送しない。GetItemの有界retryは維持。
  5. **失敗可視化**: `Scope_Main` 外の `Condition_FailureOrErrors` で異常時のみ所有者通知＋`Terminate(Failed)`（サイレント失敗なし）。

### 4.2 `flow10`（`CRM自動連携_10_物件築年帯年次更新（差分限定・安全版）`）

- 役割: `物件 築年帯年次更新` を置換する年次/手動の差分限定スイープ。JSON 自体に `"state": "Stopped"` を明記し Off でインポートさせる。
- 防御・可視化設計:
  - `Recurrence`（年 1 回・`Tokyo Standard Time`、`state: "Stopped"` でインポート）。
  - `GetItems` で `CompletionDate ne null` のみ取得し、`Apply_to_each_Property` を `concurrency.repetitions = 1` で完全直列処理。
  - **ID ゲート**: `Condition_Needs_Diff_Update` で正の整数 `ID` を検証してから `Get_Property_Latest_In_Sweep` を呼び出し、`Condition_Latest_Safe_To_Patch` で `Latest.ID == Item.ID`・`Latest.Modified == Item.Modified`・保護 2 区分除外・`allowLegacyValueMigration` に従う旧値許可＋未知値除外・`Latest.BuiltAgeBand != targetBand` をすべて再検証（`flow09`/Python と完全一致）。
  - **サーキットブレーカーと可視化/通知**:
    - `maxUpdatesPerRun`（既定 **50**）を超えた差分行は `varCapReachedCount` へ、同時更新・再読取不一致によるスキップは `varConcurrentSkipCount` へ分離計上。
    - ループ直後の **`Compose_Sweep_Summary`** に `plannedUpdateCount` / `updatedCount` / `capReachedCount` / `concurrentSkipCount` / `skippedCount` / `remainingNeedsRerun` を JSON 出力し、**`Notify_Owner_Sweep_Summary`**（`SendEmailV2`）で管理者へ通知（`dryRun=true` 実行時、実更新あり時、上限到達時、同時更新スキップ時のいずれも必ず通知）。
    - なお `dryRun=false` かつ変更対象 0 件（`plannedUpdateCount == 0`, `updatedCount == 0`, `capReachedCount == 0`, `concurrentSkipCount == 0`）のゼロ変更確認実行では `Condition_Notify_Sweep_Summary` が `false` となり不要なメールは送信しない。ゼロ変更確認はメールではなく Power Automate の **実行履歴（run history）内の `Compose_Sweep_Summary` 出力** で確認する。

### 4.3 パラメータ切替方法（`dryRun` / `allowLegacyValueMigration` / `maxUpdatesPerRun`）

参考 JSON（`flow09` / `flow10`）内の `dryRun`・`allowLegacyValueMigration`・`maxUpdatesPerRun` は **現時点では `definition.parameters`（通常の `@parameters('...')` 参照）のままであり、Dataverse 環境変数へのバインドは未実装（計画のみ：`environmentVariableBindingStatus: "planned-not-yet-bound"`）** である。Power Automate の実行画面 UI からは直接変更できないため、以下の手順で切り替える。

1. **将来の推奨計画（unmanaged solution `.zip` 化時・未実装）**: `built_age_band_sandbox.binding.json` の `parameterDeploymentMode.plannedEnvironmentVariables`（いずれも現 JSON では `boundInCurrentJson: false`）に従い、将来の solution 化 PR で Dataverse 環境変数（`nojima_BuiltAgeBandDryRun` / `nojima_BuiltAgeBandAllowLegacyMigration` / `nojima_BuiltAgeBandMaxUpdatesPerRun`）へバインドを差し替える。
2. **現行参考 JSON での運用手順（環境変数バインド未実装の間）**:
   - 切替前に必ず対象フローを **OFF** にする。
   - JSON の `parameters.<name>.defaultValue` を変更して再インポート（またはデザイナー上で対応値を更新して保存）する。
   - 作業完了後は再び **OFF** にし、既定の安全値（`dryRun=true`, `allowLegacyValueMigration=false`, `maxUpdatesPerRun=50`）へ戻して再デプロイ・保存する。

---

## 5. 実機適用手順（リポジトリ作業と完全分離・PO/管理者承認後のみ実施）

> **重要**: 本 PR では以下の実機操作を一切行わない。実機作業は必ず管理者が PO 承認後に順番どおり実施する。

### Phase 0: 緊急停止と読取バックアップ（**最優先・2027-01-01 00:05 JST より前**）

1. Power Automate 環境（`Default-6688ec74-1f29-4f33-b0d1-95b704a57218`）で、以下の 3 フローの現行定義を読取専用でエクスポート／画面保存する（B1 解消）:
   - `物件 築年帯自動振り分け`
   - `物件_築年帯自動設定`
   - `物件 築年帯年次更新`
2. SharePoint `物件`（`/Lists/List`）の現在の `ID`, `PropertyId`, `CompletionDate`, `BuiltYear`, `BuiltAgeBand`, `Modified` を読取専用で CSV バックアップする（ロールバック証跡）。
3. **`物件 築年帯自動振り分け` を OFF にする**（スロットリング・自動無効化警告の即時停止）。
4. **`物件 築年帯年次更新` を OFF にする**（2027-01-01 00:05 JST の差分なし全件更新・`flow06` 連鎖起動の遮断）。
5. **`物件_築年帯自動設定` が OFF のまま**であることを確認する（再有効化禁止）。
6. 15 分以上待機し、クラウドフロー活動で築年帯系フローの実行回数が **0** になったこと、および `物件` の `Modified` が止まったことを確認する。

### Phase 1: PO 仕様確定ゲート（B1〜B3 解消）

1. Phase 0 で取得した既存 3 フローの実定義を確認し、想定外の副作用（他リスト更新・通知等）がないことを確定する。
2. PO から以下 3 点の書面承認を得る:
   - 算定基準: PR #340 の暦年差（本案）か、満年月日基準か（後者の場合は別 PR で式とテストを改訂してから進む）。
   - `CompletionDate` 欠損 64 件の扱い: 空欄維持（本案）か、`BuiltYear` 補助を使うか。
   - 旧値 689 件（`10〜20年` 322 / `2〜10年` 295 / `平成6年以前` 70 / `築2年未満` 2）および既存 `20年以上` 272 件中の新基準不一致行を新 8 区分へ移行することの承認。

### Phase 2: 検証インポートと 1 件ドライラン・冪等確認

1. `flow09` および `flow10` を **Off 状態（`"state": "Stopped"`）**、かつ **`dryRun=true`, `allowLegacyValueMigration=false`** のまま検証環境へインポートする（solution 化済みなら環境変数で管理、未導入なら §4.3 の再デプロイ手順を使用）。
2. 接続（`shared_sharepointonline` / `shared_office365`）が `nojima-crm-sandbox` 専用であることを確認する。
3. テスト用物件レコード 1 件のみで `flow09` の挙動を確認する:
   - `dryRun=true`: トリガー発火しても書込用REST MERGEが実行されないこと。
   - §4.3 の手順で `dryRun=false` へ切り替えて 1 件テスト:
     - `CompletionDate` 空欄 / 未来日 → トリガー不発・無更新。
     - `BuiltAgeBand = 未実施` / `要望なし` → トリガー不発・上書きされない。
     - 正常 `CompletionDate` + 空欄 → 1 回だけ期待区分へ更新され、**直後のポーリングで 2 回目が起動しないこと（自己再トリガー 0 回）**。
     - 同じ物件の `PropertyNotes` 等を編集 → 既に一致しているためトリガー不発（実行 0 回）。

### Phase 3: 旧 689 件の段階移行と本稼働（承認後）

1. `flow09` は **OFF** のまま、§4.3 の手順（環境変数更新または OFF 状態での再デプロイ）で `flow10` を **`dryRun=true`, `allowLegacyValueMigration=true`** に設定して手動実行する。
2. 実行履歴の **`Compose_Sweep_Summary`** および **`Notify_Owner_Sweep_Summary` メール** で `varPlannedUpdateCount` を確認し、§1.2 の想定レンジ（**691〜963 件**。内訳: 旧値 689 件＋空欄かつ `CompletionDate` あり 2 件＋既存 `20年以上` 272 件中の新基準不一致件数）と整合することを検証する。
3. 問題なければ §4.3 の手順で `flow10` を **`dryRun=false`, `allowLegacyValueMigration=true`, `maxUpdatesPerRun=50`** に設定して段階的に手動実行する（1 回あたり最大 50 件、各回 15 分以上間隔を空けて `flow06` 稼働とスロットリング無発生を確認）。
4. 各バッチ後の `Notify_Owner_Sweep_Summary` メール / `Compose_Sweep_Summary` で `varCapReachedCount` と `varConcurrentSkipCount` を確認し、**`remainingNeedsRerun == false`（`capReachedCount == 0` かつ `concurrentSkipCount == 0`）** になるまで手動再実行を繰り返す。最終確認のゼロ変更再実行（`dryRun=false`、残件 0）では通知メールは送信されないため、Power Automate の **実行履歴（run history）で `Compose_Sweep_Summary` の出力** を開き、`plannedUpdateCount == 0`・`updatedCount == 0`・`capReachedCount == 0`・`concurrentSkipCount == 0` を確認する。
5. 移行完了後、§4.3 の手順で **`flow10` の `allowLegacyValueMigration` を `false` に戻し**（通常運用パラメータへ復帰）、`築年帯別ボード` から旧ゴースト 4 レーンが消滅して新 8 区分＋未割り当て（`CompletionDate` 欠損 64 件）に収束したことを確認する。
6. §4.3 の手順で `flow09` を **`dryRun=false`, `allowLegacyValueMigration=false`** として有効化し、24 時間監視して過剰実行・スロットリング警告がないことを確認する。

### 年次実行（2027-01-01 以降）の cap 到達・同時更新スキップ時の再開手順

`flow10` は年 1 回（12 ヶ月間隔）の `Recurrence` かつ 1 回の上限が `maxUpdatesPerRun=50` のため、1 月 1 日の年次実行で 51 件以上が区分跨ぎした場合や同時編集が重なった場合、未処理の残件が `varCapReachedCount` または `varConcurrentSkipCount` に計上される。**そのまま放置すると次回自動実行まで 1 年間停滞する**ため、以下の運用を必須とする。

1. 毎年 1 月 1 日（または年次実行日）に `Notify_Owner_Sweep_Summary` メールを確認する。
2. 件名・本文に `上限保留 > 0`（`varCapReachedCount > 0`）または `同時更新スキップ > 0`（`varConcurrentSkipCount > 0`）が記載されている場合、管理者は 15 分以上間隔を空けて `flow10` を手動再実行する（1 回あたり最大 50 件ずつ処理）。
3. `remainingNeedsRerun == false`（`capReachedCount == 0` かつ `concurrentSkipCount == 0`）になるまで当日〜翌営業日以内に手動再実行を完了させ、最終のゼロ変更確認実行（`dryRun=false`、メール非送信）は Power Automate の **実行履歴（run history）内の `Compose_Sweep_Summary`** で `plannedUpdateCount == 0`・`updatedCount == 0` を確認する。

### ロールバック手順

- 想定外の更新やスロットリング兆候を検知したら、直ちに `flow09`・`flow10` を **OFF** にする。
- Phase 0 で取得した読取バックアップ CSV と実行履歴から差分アイテムを特定し、PO 承認のもと対象行の `BuiltAgeBand` のみを復元する。

---

## 6. オフライン検証コマンド（CI 証跡）

```powershell
python -X utf8 tools/powerapps/built_age_band_sync.py
python -X utf8 tools/powerapps/tests/test_built_age_band_flow.py
python -I tools/ci/run_all_tests.py
```
