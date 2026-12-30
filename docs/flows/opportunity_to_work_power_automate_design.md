# 商談 → 工事履歴 Power Automate 実装設計書

- **状態**: **docs-only・LOW**（Power Automate 実装設計書）。Power Automate フロー実体、スキーマ変更、SharePoint / Microsoft Lists 実環境適用、実顧客データ利用の許可を与えるものではない。
- **基準**: `origin/main` `18edfa7`（2026-12-04 最新確認。PR #201 / #204 / #205 / #208 / #217 反映後）。`tools/opp_to_work/transition.py` の現行オフライン正本実装および `provisioning/schema/lists.json` と突合済み。
- **照合正本**:
  - スキーマ / 契約: [`provisioning/schema/lists.json`](../../provisioning/schema/lists.json)、[`docs/contract/crm_contract.json`](../contract/crm_contract.json)、[`docs/contract/CRM_DATA_CONTRACT.md`](../contract/CRM_DATA_CONTRACT.md)
  - 既存フロー仕様・手順: [遷移フロー仕様](opportunity_to_work_transition.md)、[ロールバック手順](opportunity_to_work_rollback.md)、[検証/テスト仕様](opportunity_to_work_test_plan.md)、[UI連動メモ](../ui/opportunity_work_linkage.md)
  - PR #195 合成データ検証実装: [`tools/opp_to_work/README.md`](../../tools/opp_to_work/README.md)、[`store.py`](../../tools/opp_to_work/store.py)、[`transition.py`](../../tools/opp_to_work/transition.py)、[`integrity.py`](../../tools/opp_to_work/integrity.py)、[`sandbox_acceptance.py`](../../tools/opp_to_work/sandbox_acceptance.py)
  - 既存 Power Automate / 運用ゲート: [Power Automate フロー仕様（通知4本）](../notifications/POWER_AUTOMATE_FLOW_SPECS.md)、[顧客CRM 実装ロードマップ](../customer_data/CUSTOMER_IMPLEMENTATION_ROADMAP.md)、[ActivityLogs 11/30スコープ外の記録](../gates/ACTIVITY_LOGS_SCOPE_1130.md)、[Orca 自律実行・例外承認方式](../ops/ORCA_AUTONOMOUS_OPERATIONS.md)

> [!CAUTION]
> **安全境界（非対象）**: 本設計書は文書のみであり、`provisioning/schema/lists.json`・`docs/contract/crm_contract.json`・HIGH 領域ファイル（`tools/provision/`・`tools/loader/`・`tools/sandbox_client/`・`allowed_sites.txt`）は変更しない。SharePoint・Power Automate・Microsoft Lists の実環境操作、実顧客データ、資格情報、サイト権限、DLP 設定の変更は一切含まない。実テナントの挙動（リスト URL 名、トリガー出力 JSON 形状、412 応答ヘッダ、DLP 制約など）は **未確認** であり、§10 の sandbox チェックリストで確認した後にのみ次段階へ進む。

---

## 1. 全体アーキテクチャとフロー構成

### 1.1 設計原則（既存 Power Automate 共通設計との整合）

| 項目 | 設計方針 | 根拠 / 備考 |
|---|---|---|
| コネクタ範囲 | **SharePoint 標準コネクタのみ**（E3/E5 範囲、追加課金なし）。失敗時オーナー通知のみ Office 365 Outlook（または Teams）を任意追加 | [遷移フロー仕様 §7](opportunity_to_work_transition.md)、[通知フロー仕様 §0](../notifications/POWER_AUTOMATE_FLOW_SPECS.md) |
| パッケージング | Power Platform **ソリューション管理**（DEV/sandbox → 本番移行用）。サイト URL・List 識別子は**環境変数**、接続は**接続参照（Connection References）**で分離 | URL / 資格情報のハードコード禁止 |
| 実行アカウント | 専用のサービスアカウント（対象リストへの最小権限。外部送信なし） | 個人アカウント退職による停止を防止 |
| タイムゾーン | `Tokyo Standard Time`（JST）。日付は `formatDateTime(convertTimeZone(utcNow(),'UTC','Tokyo Standard Time'),'yyyy-MM-dd')` | 日付境界ズレ防止 |
| エラー構造 | `Scope_Main` / `Scope_Catch`（Run after: `has failed` / `is timed out`） | [通知フロー仕様 §0](../notifications/POWER_AUTOMATE_FLOW_SPECS.md) |
| ロジック単一化 | 系統1（自動）と系統2（手動ボタン）は**同一のコア子フロー**を呼び出し、`CallerSystem`（`F1` / `F2`）のみをパラメータで渡す | 実装の二重化と排他漏れを構造的に防止 |
| 外部データ / 個人情報 | 監査ログ・失敗通知に氏名・住所・電話番号・メールアドレス・金額を載せない（業務 ID と固定エラーコードのみ） | [遷移フロー仕様 §9](opportunity_to_work_transition.md)、PR #195 PII ガード |

### 1.2 4フロー構成（親3本 + コア子フロー1本）

| フロー名（案） | 種別 | トリガー | 同時実行制御 | 役割 |
|---|---|---|---|---|
| `CRM連携_00_商談工事遷移コア`（Flow-Core） | 子フロー（手動/子フロー呼出） | 親フローからの呼出（入力: `OpportunityItemId`, `CallerSystem`, `PhaseOrOutcomeChanged`, `SchemaMode`） | 呼び出し元に委譲（排他は L1–L5 で保証） | §3〜§6・L1–L5（または暫定 G1–G5）の単一実装。結果を JSON 返却 |
| `CRM連携_01_商談成約_工事履歴作成`（Flow-A / 系統1） | 自動化クラウドフロー | SharePoint「アイテムが作成または変更されたとき」（`Opportunities`） | **有効・並列度 1** | 商談作成/更新を検知し、一次条件＋列変更判定のうえ Flow-Core (`F1`) を呼出 |
| `CRM連携_02_商談成約_手動移行`（Flow-B / 系統2） | インスタントクラウドフロー | SharePoint「選択したアイテムに対して」（`Opportunities`）または UI ボタン経由 | 既定（排他は L1–L5 で保証） | 系統1停止時・書戻し失敗復旧（C4）・誤編集救済時に Flow-Core (`F2`) を呼出 |
| `CRM連携_03_廃棄孤児工事_2段階後片付け`（Flow-C） | スケジュールクラウドフロー | `Recurrence`（日次・深夜帯 JST、例: 02:30） | **有効・並列度 1** | §7.1.3 の2段階スイープ（段階1: 廃棄マーク、段階2: 24時間以上後の参照ゼロ確認＋ごみ箱移動）。**初期運用は一覧抽出のみ（削除は PO 承認後）** |

```mermaid
flowchart TD
    subgraph Entry["起動系統（同一コアを共有）"]
        F1["Flow-A (系統1: F1)\nSharePoint 作成/変更トリガー\n並列度=1 + Trigger Conditions"]
        F2["Flow-B (系統2: F2)\n選択アイテム / 手動救済ボタン"]
    end

    CORE["Flow-Core\nCRM連携_00_商談工事遷移コア"]
    L12["L1/L2: 商談最新読取\nETag IF-MATCH で原子的ロック取得\n(LockToken + 1 / TTL 10分)"]
    L3["L3/L3a: ライフサイクル再検証\n顧客・確認済み物件ミラー検証\nOpportunityCode既存検索→採用 or L3a再確認→WorkHistory作成"]
    L45["L4/L5: コミット直前再検証(WorkId/LockToken/ライフサイクル/対象行)\n1回の IF-MATCH MERGE で\nWorkIdId設定 + WorkCreationLock解放"]
    CATCH["異常・競合処理\n412分岐 (再試行 / WRITE_OBSOLETE / LOCK_FENCED)\nActivityLogs記録 + 所有者通知 (ID/コードのみ)"]
    SWEEP["Flow-C (日次)\n段階1: 24h超孤児へ -ABANDONED-SWEEP\n段階2: 次回以降 参照0再確認→ごみ箱"]

    F1 --> CORE
    F2 --> CORE
    CORE --> L12 --> L3 --> L45
    L12 -.->|412/競合/失敗| CATCH
    L3 -.->|検証失敗/作成失敗/fenced| CATCH
    L45 -.->|412/fenced/書戻し失敗| CATCH
    CATCH -.->|廃棄・孤児行の保守| SWEEP
```

---

## 2. トリガー条件とライフサイクル評価

### 2.1 3層フィルタリング設計

Power Automate の実行回数浪費・無限ループ・ロック中の状態変化を防ぐため、評価を 3 層に分ける。

1. **第1層: トリガー条件式（Flow-A Trigger Conditions）** — 対象外の更新（`進行中`・`失注`・`契約解除`・すでに `WorkId` 設定済み・`WorkId` 書戻しによる自己再発火）でフロー自体を起動しない。
   ```text
   @and(
     equals(triggerOutputs()?['body/Phase/Value'], '7.契約'),
     equals(triggerOutputs()?['body/Outcome/Value'], '成約'),
     empty(coalesce(triggerOutputs()?['body/WorkId/Id'], triggerOutputs()?['body/WorkIdId']))
   )
   ```
   > **sandbox 確認必須（未確認）**: SharePoint コネクタのトリガー出力 JSON で Lookup 列 `WorkId` が `body/WorkId/Id`（展開オブジェクト）か `body/WorkIdId`（整数）かはコネクタ世代・設定で変わり得るため、`coalesce(...)` を置きつつ sandbox の初回実行履歴で生 JSON を確定する。
2. **第2層: 列変更判定（Flow-A 内 `Get changes for an item or a file (properties only)`）**
   - `Since`: `sub(int(triggerOutputs()?['body/{VersionNumber}']), 1)`（新規作成時＝バージョン `1.0` の場合は変更ありとして扱う。小数値 `1.0` を `float` 経由で評価するか `triggerOutputs()?['body/{TriggerWindowStartToken}']` を利用する — **sandbox で実測確認**）。
   - `HasColumnChanged: Phase` または `HasColumnChanged: Outcome` が `true`、**または** `WorkId` が未設定（書戻し失敗後の再試行・手動保存での救済）であれば Flow-Core へ進む。
3. **第3層: Flow-Core 内の最新リスト項目再検証（PR #195 Codex P1 反映）**
   - SharePoint のカスタムロック列は人手編集をブロックしない。ロック取得直前（L1）、ロック取得直後（L3）、`WorkHistory` 作成直前（L3a）、および `WorkId` コミット直前（L4）に最新の `Opportunities` を再取得し、以下の全条件を再評価する。

### 2.2 全状態・境界ケース判定マトリクス

| # | `Phase` | `Outcome` | `WorkCategory` | `WorkId` | 動作 | 監査ログ | 対応ケース |
|---|---|---|---|---|---|---|---|
| 1 | `7.契約` | `成約` | `新築工事` / `リフォーム工事(100万円以上)` / `増改築工事` / `大規模リノベーション` | 空 | **遷移実行**（`WorkHistory` 作成または既存採用 → `WorkId` 書戻し） | 正常時は不要（顧客・物件検証失敗時は作成前に停止し記録） | A1–A3, B1–B3, C4 |
| 2 | `7.契約` | `成約` | `小口工事(100万円未満)` | 空 | **対象外スキップ**（小口は別導線 `WorkClass='小口'`） | なし | A4 |
| 3 | `7.契約` | `成約` | 空または未知値 | 空 | **Fail-Closed スキップ**（PR #195 確定。`WorkType` を推測しない） | なし（任意で運用点検） | PR #195 追加テスト |
| 4 | `7.契約` | `進行中` | 任意 | 空 | **スキップ**（契約手続き中は未作成） | なし | A5 |
| 5 | `1〜6` または `7.契約` | `失注` | 任意 | 空 | **スキップ**（`Phase` は直前値を保持、`LostReason` は変更しない） | なし | E1 |
| 6 | `7.契約` | `契約解除` | 任意 | 空 / 設定済 | **スキップ**。成約後に `契約解除` へ変わっても**既存 `WorkHistory` を自動削除・自動変更しない**（人が [ロールバック手順 §4](opportunity_to_work_rollback.md) で判断） | なし | E2, E3 |
| 7 | `7.契約` | `成約` | 対象4値 | **設定済** | **冪等スキップ**（再保存・書戻し再発火・`成約→進行中→再成約`・系統2二重押下でも新規作成しない） | なし | C1, C2, E4 |
| 8 | 処理中に `契約解除` / `失注` / `進行中` / 小口へ変化 | 同左 | 同左 | 空 | **PR #195 Codex P1 保護**: L3/L3a なら作成せず自ロック解放。L4（作成後）なら自作成行へ `-ABANDONED` を付与し自ロック解放、`WorkId` は書戻さない | なし（廃棄行は Flow-C 対象） | PR #195 回帰テスト |

> **一括取込（移行ローダー）時の注意**: [通知フロー仕様 §4](../notifications/POWER_AUTOMATE_FLOW_SPECS.md) と同様、一括データ投入・移行バッチの実行中は **Flow-A をオフ** にする。再開時は対象外の過去成約分へ `WorkId` が正しく投入済みであることを確認する。

---

## 3. 関連 Lists 列と Lookup / テキストキーの扱い

### 3.1 現行 `provisioning/schema/lists.json` 実照合サマリー（無変更確認済み・列数/索引数は 2026-12-22 に再照合）

| List 内部名（表示名） | 列数（+`Title`） | 索引数 / 上限20 | 一意列 | Lookup / User 列 | 本フローでの役割 |
|---|---:|---:|---|---|---|
| `CustomersV1`（顧客V1(検証用)） | 25 (+`Title`) | 10 / 20 | `CustomerId` | 0 | 顧客存在確認・`CustomerId` 照合・`Title`（顧客名）取得 |
| `Properties`（物件） | 22 (+`Title`) | 8 / 20 | `PropertyId` | 1 (`Customer`) | 物件存在確認・`PropertyId` ミラー照合・所有顧客一致検証 |
| `WorkHistory`（工事履歴） | 30 (+`Title`) | **19 / 20**（計算列 `CompletionFiscalYear` は非索引） | `WorkId` | 6 (`Customer`, `Property`, `Opportunity`, `AssignedToPerson`, `PlannerPerson`, `DesignerPerson`) | 既存検索・新規作成・行 ETag 採用/廃棄マーク・2段階後片付け |
| `ActivityLogs`（活動履歴） | 11 (+`Title`) | 4 / 20 | なし | 3 (`AssignedTo`[User], `CustomerId`, `WorkId`) | 失敗・警告・競合・ロールバックの監査記録（schema は main 反映済。テナント適用状況は別途確認） |
| `Opportunities`（商談） | 70 (+`Title`) | **16 / 20（残4）** | `OpportunityId` | 4 (`CustomerId`, `WorkId`, `Property`, `SalesOwnerPerson`) | トリガー元・排他ロック保持・`WorkId` 書戻し先 |

### 3.2 Lookup 列のワイヤ名衝突マップ（実装時の最重要注意点）

SharePoint REST API（`Send an HTTP request to SharePoint`）では、Lookup / User 列の書き込み・生 ID 読み取り時に内部名の末尾へ `Id` が付く。本スキーマでは **`Opportunities.CustomerId` や `WorkHistory.Customer` が業務テキストキー名と衝突**するため、以下の対応表を厳守する（[`CRM_DATA_CONTRACT.md` §1](../contract/CRM_DATA_CONTRACT.md) 整合）。

| List | 列内部名 | 型 | 参照先 | REST GET（`$expand` なし） | REST GET（`$expand` 展開） | REST POST / MERGE 書込プロパティ | ミラー用テキスト列 |
|---|---|---|---|---|---|---|---|
| `Opportunities` | `CustomerId` | Lookup（必須） | `CustomersV1.CustomerId` | `CustomerIdId` (int) | `CustomerId/Id`, `CustomerId/CustomerId` | **`CustomerIdId`** (int) | `CustomerCode`（必須・索引） |
| `Opportunities` | `Property` | Lookup（任意） | `Properties.PropertyId` | `PropertyId` (int / null) | `Property/Id`, `Property/PropertyId` | **`PropertyId`** (int / null) | `PropertyCode`（任意・索引） |
| `Opportunities` | `WorkId` | Lookup（任意） | `WorkHistory.WorkId` | `WorkIdId` (int / null) | `WorkId/Id`, `WorkId/WorkId` | **`WorkIdId`** (int / null) | なし（逆方向が `WorkHistory.OpportunityCode`） |
| `WorkHistory` | `Customer` | Lookup（必須） | `CustomersV1.CustomerId` | `CustomerId` (int) | `Customer/Id`, `Customer/CustomerId` | **`CustomerId`** (int) | `CustomerCode`（必須・索引） |
| `WorkHistory` | `Property` | Lookup（任意） | `Properties.PropertyId` | `PropertyId` (int / null) | `Property/Id`, `Property/PropertyId` | **`PropertyId`** (int / null) | `PropertyCode`（任意・索引） |
| `WorkHistory` | `Opportunity` | Lookup（任意） | `Opportunities.OpportunityId` | `OpportunityId` (int / null) | `Opportunity/Id`, `Opportunity/OpportunityId` | **`OpportunityId`** (int / null) | `OpportunityCode`（任意・索引） |
| `ActivityLogs` | `CustomerId` | Lookup（**必須**） | `CustomersV1.CustomerId` | `CustomerIdId` (int) | `CustomerId/Id`, `CustomerId/CustomerId` | **`CustomerIdId`** (int) | なし |
| `ActivityLogs` | `WorkId` | Lookup（任意） | `WorkHistory.WorkId` | `WorkIdId` (int / null) | `WorkId/Id`, `WorkId/WorkId` | **`WorkIdId`** (int / null) | なし |
| `ActivityLogs` | `AssignedTo` | User（**必須**） | サイトユーザー | `AssignedToId` (int) | `AssignedTo/Id`, `AssignedTo/Title` | **`AssignedToId`** (int) | なし |

> **注意**: REST の `WorkHistory` 作成ペイロードで `CustomerId` は `CustomersV1` の SharePoint 整数 ID（LookupId）、`CustomerCode` は `'C1001'` の文字列である。同様に `OpportunityId` は `Opportunities` の SharePoint 整数 ID、`OpportunityCode` は `'OPP-0001'` の文字列である。混同すると HTTP 400 型エラーまたは誤参照になる。

### 3.3 Lookup とテキストキー（`*Code`）のミラー検証規則（PR #195 準拠）

[`tools/opp_to_work/transition.py::_validate_customer_and_property`](../../tools/opp_to_work/transition.py) の実装と完全一致させる。

1. **顧客検証（必須）**:
   - `Opportunities.CustomerIdId`（LookupId）が null、または `Opportunities.CustomerCode`（トリム後）が空 → **`CUSTOMER_MISSING`**（作成拒否）。
   - `CustomersV1` を `items({CustomerIdId})` で取得（404 なら欠損）。`CustomersV1.CustomerId != Opportunities.CustomerCode` ならミラー不整合として **`CUSTOMER_MISSING`**（作成拒否）。
2. **物件検証（6パターン）**:

| パターン | `Opp.Property` (LookupId) | `Opp.PropertyCode` (Text) | `Properties` 照合結果 | 動作 | 記録コード |
|---|---|---|---|---|---|
| P1 | null | 空 | — | **新規作成を拒否**。物件を特定・確認し、Opportunity の Lookup とコードを整合させた後に再実行 | `PROPERTY_REQUIRED` |
| P2 | 値あり | 値あり | 該当あり・`Prop.CustomerId == Opp.CustomerIdId`・`Prop.CustomerCode == Opp.CustomerCode`・`Prop.PropertyId == Opp.PropertyCode` | **正常転記**（`PropertyId=Prop.Id`, `PropertyCode=Prop.PropertyId`） | なし |
| P3 | 値あり | 任意 | 該当あり・**顧客不一致**（`Prop.CustomerId != Opp.CustomerIdId` または `Prop.CustomerCode != Opp.CustomerCode`） | **作成拒否**（商談不変・ロック解放） | `PROPERTY_CUSTOMER_MISMATCH`（失敗） |
| P4 | 値あり | 任意 | `Properties` に存在しない（削除/無効化） | **新規作成を拒否**。物件参照を修復後に再実行 | `PROPERTY_NOT_FOUND` |
| P5 | 値あり | 空または不一致 | 該当あり・顧客一致だが ①`Opp.PropertyCode` が空（Lookup のみ設定）、または ②`Opp.PropertyCode != Prop.PropertyId`（ミラー不一致） | **新規作成を拒否**。Lookup とコードを修復後に再実行 | ①: `PROPERTY_REQUIRED` / ②: `PROPERTY_NOT_FOUND` |
| P6 | null | 値あり | `Properties` を `PropertyId eq '{escaped}'` で検索: ①未存在→P4扱い、②存在かつ顧客不一致→P3扱い、③存在かつ顧客一致だが Opportunity 側 Lookup 欠損（Code のみ設定） | いずれも**新規作成を拒否**し、商談の物件参照を修復後に再実行 | ①: `PROPERTY_NOT_FOUND` / ②: `PROPERTY_CUSTOMER_MISMATCH` / ③: `PROPERTY_REQUIRED` |

**確認済み物件ゲート（`transition.py` 正本準拠）**: `Opportunities.Property` と `PropertyCode` の両方が同一の実在する `Properties` 行を指し（`PropertyCode == PropertyId`）、同じ顧客に属することを確認できた場合のみ、後続の既存採用・新規 `WorkHistory` 作成へ進む。確認できない場合は作成・書戻しを行わず、自ロックを解放して `ActivityLogs` へ記録する（`PROPERTY_REQUIRED` / `PROPERTY_NOT_FOUND` は `ActivityType='PropertyIssue'`、`PROPERTY_CUSTOMER_MISMATCH` は `ActivityType='その他'`、`CUSTOMER_MISSING` は §6.4 フォールバック監査）。`WorkHistory.Property` / `PropertyCode` はスキーマ上 optional を維持するため、既存過去行の読み取り・契約検証では物件空欄を理由に自動変更しない。また標準ロック経路（L3）では既存検索より先に商談の顧客・物件検証を行うため、商談側の物件参照が未設定のままでは未接続の旧物件空欄 `WorkHistory` への自動リンクも行わない（`test_existing_propertyless_work_history_is_not_automatically_corrected` 準拠）。商談側の確認済み物件検証を通過した後に一意な既存有効 `WorkHistory` 行が見つかった場合は、過去行の物件列を自動修正せず既存行を採用する。

### 3.4 5,000 件閾値安全クエリと OData エスケープ規約

すべての `$filter` / `$orderby` は `lists.json` で `indexed: true` の列のみを使用する（[`CRM_DATA_CONTRACT.md` §2](../contract/CRM_DATA_CONTRACT.md) 準拠）。値リテラルは必ず `replace(string(variables('val')), '''', '''''')` でシングルクォートをエスケープする。

| 用途 | 対象 List | REST クエリ例（`odata=minimalmetadata` または `nometadata`） | 索引列の確認 |
|---|---|---|---|
| 既存工事検索（§5 / L3 / G3） | `WorkHistory` | `$select=Id,WorkId,RunId,Source,OpportunityId,OpportunityCode&$filter=OpportunityCode eq '{escapedOppId}'&$orderby=Id asc&$top=50`（`odata.nextLink` を最後まで追跡し、全ページを分類） | `OpportunityCode` (`indexed: true`) |
| 最大 `WorkId` 取得（採番用） | `WorkHistory` | `$select=Id,WorkId&$orderby=WorkId desc&$top=1` | `WorkId` (`indexed: true, unique: true`) |
| 物件キー検索（P6 時） | `Properties` | `$select=Id,PropertyId,CustomerId,CustomerCode&$filter=PropertyId eq '{escapedPropCode}'&$top=2` | `PropertyId` (`indexed: true, unique: true`) |
| 段階1スイープ抽出（Flow-C） | `WorkHistory` | `$select=Id,WorkId,RunId,Source,Created,Modified&$filter=startswith(RunId,'OPP2WORK-')&$orderby=Id asc&$top=100`（`odata.nextLink` でページング） | `RunId` (`indexed: true`)。※`Source` は `indexed: false` のため単独フィルタ禁止 |
| 段階2参照ゼロ確認（Flow-C） | `Opportunities` | `$select=Id,OpportunityId,WorkIdId&$filter=WorkIdId eq {workSpId}&$top=1`（または CAML `<Eq><FieldRef Name="WorkId" LookupId="TRUE"/><Value Type="Lookup">{workSpId}</Value></Eq>`） | `WorkId` (`indexed: true`) |

> **ETag 取得の落とし穴（重要）**: `Accept: application/json;odata=nometadata` はレスポンス本文から `odata.etag` を省く。単一アイテム `GET` では HTTP 応答ヘッダ `outputs('HTTP_Get_Opp')?['headers']?['ETag']` を読めるが、**一覧 `GET`（L3 の既存行採用や Flow-C 段階1で行単位 ETag が必要なクエリ）では `Accept: application/json;odata=minimalmetadata` を指定し、各要素の `item()?['odata.etag']` を取得する**（または対象行を直前に単一 `GET` して `headers['ETag']` を取得する）。

---

## 4. 重複防止キーと並行実行ロック

### 4.1 重複防止の3層キー体系

| 層 | キー / 列 | 保証する範囲 | 形式 / 規則 |
|---|---|---|---|
| 第1層（商談側確定フラグ） | `Opportunities.WorkId` (Lookup) | コミット済み商談の再実行・再保存・自己再発火をスキップ | 非 null なら即終了 |
| 第2層（工事側逆参照キー） | `WorkHistory.OpportunityCode` (Text, indexed) | `WorkId` 書戻し失敗後（C4）の再実行で既存行を採用し二重作成を防止 | `^OPP-[0-9]{4,}$` |
| 第3層（工事一意キー + 実行追跡） | `WorkHistory.WorkId` (unique) + `RunId` (indexed) | 工事 ID の重複禁止、および `RunId` 接尾辞による採用/廃棄/fencing の状態機械管理 | `W`+5桁、`OPP2WORK-{yyyyMMddHHmmss}[-{suffix}][-T{LockToken}][-ADOPTED-T{T}\|-ABANDONED*]` |

### 4.2 標準方式（ロック列配備後）: 原子的 ETag ロック + `LockToken` Fencing（L1〜L5）

Flow-A の「並列度 1」は Flow-A 内部にしか効かず、Flow-B（手動）や再試行と同時起動し得る。標準方式では [遷移フロー仕様 §7.1](opportunity_to_work_transition.md) および PR #195 `lock_preview` 実装に従い、`Opportunities.WorkCreationLock` と `Opportunities.LockToken` を用いた **ETag 条件付き原子的ロック + Fencing Token** を実装する。

- **ロック文字列**: `{F1|F2}:{baseRunId}|{expiresAtJST}`（例: `F1:OPP2WORK-20261202090000-ab12|2026-12-02T09:10:00+09:00`）。TTL = **600 秒（10 分）**。
- **`LockToken`**: 世代番号（整数、初期空 = `0`）。**ロック取得時・期限切れ奪取時のいずれも必ず `+1`** し、コミット後も消さずに残す（+1 なしの上書きは厳禁・C3f）。
- **保持者識別子**: `varHolderId = concat(variables('varSystem'), ':', variables('varBaseRunId'))`。

#### L1〜L5 Power Automate ステップ実装詳細

| 段階 | Power Automate アクション構成 | 条件・HTTP ヘッダ・分岐 |
|---|---|---|
| **L1 読取** | `Send an HTTP request to SharePoint` (`GET .../Opportunities/items({id})?$select=Id,OpportunityId,CustomerIdId,CustomerCode,PropertyId,PropertyCode,Phase,Outcome,WorkCategory,SalesOwner,ExpectedCloseOn,EstimatedAmount,WorkIdId,WorkCreationLock,LockToken`) | `headers['ETag']` を `varOppEtag` へ保存。① `Phase != '7.契約'` or `Outcome != '成約'` or `WorkCategory` 対象外 → スキップ終了。② `WorkIdId != null` → 冪等スキップ終了。③ `WorkCreationLock` 非空かつ `now < expiresAt` → **`LOCK_HELD`** でスキップ（ログ不要）。④ 空または期限切れ → L2 へ |
| **L2 取得 / 期限切れ奪取** | `Send an HTTP request to SharePoint` (`POST .../Opportunities/items({id})`) | Headers: `X-HTTP-Method: MERGE`, `IF-MATCH: @{variables('varOppEtag')}`, `Content-Type: application/json;odata=nometadata`。<br>Body: `{"WorkCreationLock":"@{variables('varLockValue')}","LockToken":@{add(coalesce(variables('varCurrentToken'),0),1)}}`。<br>**2xx** → `varMyToken` 確定、`varRunIdWithToken = concat(varBaseRunId, '-T', varMyToken)`。<br>**412** → L1 から再読取。`WorkIdId != null` → スキップ、他者期限内ロック → `LOCK_HELD`、空/期限切れ（通常編集競合）→ バックオフ（`Delay` 1s→2s→3s、最大 N=3）で L2 再試行。N 回超過時は `WRITEBACK_FAILED` 記録 |
| **L3 検証 & 既存採用** | 1. 商談を再取得し §2.2 ライフサイクル（`Phase='7.契約'`・`Outcome='成約'`・対象 `WorkCategory`）を再検証。条件外なら自ロック解放してスキップ。<br>2. **既存検索より先に** §3.3 の顧客＋確認済み物件検証（`_validate_customer_and_property`）を実行。不整合時は `ActivityLogs` 記録＋自ロック解放で失敗終了（商談側の確認済み物件が揃わない限り、未接続の旧物件空欄 `WorkHistory` の自動リンクも行わない）。<br>3. `WorkHistory` を `OpportunityCode eq '{escaped}'` で全ページ取得し、有効候補と廃棄行へ分類する。 | 廃棄行（`Source == 'Opportunity転記(廃棄)'` または `RunId` が `-ABANDONED` / `-ABANDONED-SWEEP` / `-ABANDONED-WONRACE` 終端）は有効候補から除く。<br>・**全ページ取得失敗時**: 作成・書戻しを停止し、`WRITEBACK_FAILED` を記録して自ロック解放。<br>・**有効候補が複数（`> 1`）**: 一切選択・書戻し・新規作成をせず **fail-closed**。自ロックを解放し、正本 `transition.py` および [検証仕様 C3k](opportunity_to_work_test_plan.md) に従い **集約 `ActivityLogs` を 1 件**作成する（`ActivityType='その他'`, `ErrorCode='DUPLICATE_WORKID'`, `WorkIdId=null`, `Summary='[OPP2WORK] {OpportunityId} ErrorCode=DUPLICATE_WORKID ActiveMatches={N} ManualReconciliationRequired RunId={runId}'`、PII なし）。Power Automate 側で候補別診断（SharePoint item ID / `WorkId` / `Source`）を残す場合は、`ActivityLogs` を候補数ぶん増やさず、PII なしの構造化 Compose（実行履歴）と所有者通知へ出力する。運用者が正本を 1 件に確定し余剰を廃棄扱いにするまで再実行しない。<br>・**有効候補 0 件かつ廃棄行のみ存在**: 廃棄行ごとに `LOCK_FENCED` を記録したうえで L3a（新規作成）へ進む（§7.1.1 採用拒否ルール）。<br>・**有効候補が 1 件**: 当該行へ ETag `IF-MATCH` で `RunId` 末尾に `-ADOPTED-T{varMyToken}` を付与して採用（412 時は再読取し、削除/廃棄済みなら `LOCK_FENCED` を記録して L3a へ。非廃棄編集競合なら 1 回だけ再試行）。 |
| **L3a 作成直前確認 & Create** | 有効既存行を採用できなかった場合（`work_item` 未確定）のみ:<br>1. 商談を再取得し `WorkIdId == null`・`LockToken == varMyToken`・`holder == varHolderId`・§2.2 ライフサイクル・§3.3 顧客/確認済み物件キーを**作成直前に再確認**。<br>2. 最大 `WorkId` を取得し `WorkHistory` を `POST` 作成（§5.2 の `WorkId` 一意衝突リトライ時は最大 3 回、L3a の商談再確認と `OpportunityCode` 既存確認からやり直す）。 | `WorkIdId != null` → `SKIPPED_ALREADY_LINKED`。トークン/保持者不一致 → `LOCK_FENCED` 記録し終了（作成しない）。ライフサイクル条件喪失 → 自ロック解放してスキップ終了。顧客/物件検証失敗 → `ActivityLogs` 記録＋自ロック解放で終了。作成成功 → `varWorkSpId`, `varWorkId`, `varWorkEtag` (`headers['ETag']`), `varCreatedByUs=true` を保持（物件不整合は作成前に停止するため作成後の物件警告ログは発生しない）。作成失敗 → `CREATE_FAILED` 記録＋自ロック解放。なお `transition.py` は L3 検索直後に単一作成するため L3a 内で `OpportunityCode` 再検索は行わない（Power Automate の §5.2 衝突リトライ時のみ再検索を推奨）。 |
| **L4 コミット直前検証** | 商談を再取得（最新 `varOppEtag` を更新）し、`transition.py` 正本と同一の順で ①〜④ を評価する。 | ① **`WorkIdId != null` を最優先判定** → §4.3 手順2（自作成行かつ `owns_lock` または `LockToken == varMyToken` なら残ロック解放して `COMMITTED`、他者採用コミット済みなら廃棄せず `LOCK_FENCED` のみ、別行 Y なら自作成行へ `-ABANDONED-WONRACE` ＋ `WRITE_OBSOLETE`）。<br>② **`LockToken != varMyToken` または保持者不一致** → 自作成行へ `-ABANDONED`（行 ETag `IF-MATCH`）＋ `LOCK_FENCED` 記録（商談には触らない）。<br>③ **ライフサイクル条件喪失**（PR #195 Codex P1）→ 自作成行へ `-ABANDONED` ＋自ロック解放しスキップ終了。<br>④ **対象 `WorkHistory` 行の単一再取得**（`GET .../WorkHistory/items({varWorkSpId})`）→ 削除/廃棄済みなら `LOCK_FENCED` 記録＋自ロック解放。<br>※`transition.py` の L4 は商談と対象 `WorkHistory` 1 行のみ再取得し、`OpportunityCode` 全件再検索は行わない（C3d / C3j の fencing・競合時、旧保持者の未廃棄行と勝者の行が一時的に並存するため、①② の `WorkId` / `LockToken` 判定より前に複数一致チェックを置くと fencing / `WRITE_OBSOLETE` 処理が壊れる）。 |
| **L5 原子的コミット** | `Send an HTTP request to SharePoint` (`POST .../Opportunities/items({id})`) | Headers: `X-HTTP-Method: MERGE`, `IF-MATCH: @{variables('varOppEtag')}`。<br>Body: `{"WorkIdId":@{variables('varWorkSpId')},"WorkCreationLock":""}`（**1回の更新で書戻しとロック解放を同時実行、`LockToken` は残す**）。<br>**2xx** → コミット完了。<br>**412** → §4.3 の 412 分岐へ |

### 4.3 L5 `If-Match` 412 分岐（通常編集競合 vs `WRITE_OBSOLETE` vs `LOCK_FENCED`）

412 は別ユーザーが商談メモ等を普通に編集しただけでも発生する。**412 単体で `LOCK_FENCED` と断定してはならない**（C3h / C3j）。L5 で 412 を受けたら `Do until` ループ（最大 `N=3`、バックオフ `1秒 → 2秒 → 3秒`）で必ず次の順に判定する。

1. 商談を単一 `GET` で再取得する。
2. **最新 `WorkIdId` を最優先確認**:
   - `WorkIdId == varWorkSpId` かつ自分がまだロック保持中（または `LockToken == varMyToken`）→ 前回書込み成功後の応答ロスト。残ロックがあれば `IF-MATCH` でクリアし **正常終了（`COMMITTED`）**。
   - `WorkIdId == varWorkSpId` かつ `LockToken != varMyToken` → 後続保持者が自分の行を採用してコミット済み（C3e）。**絶対に廃棄せず** `LOCK_FENCED` のみ記録して終了。
   - `WorkIdId` が**別行 Y** を指している → 自分の書込みを中止し、`varCreatedByUs == true` の場合のみ自作成行へ **`-ABANDONED-WONRACE`**（＋ `Source='Opportunity転記(廃棄)'`）を行 ETag `IF-MATCH` で付与し、`ErrorCode=WRITE_OBSOLETE` を記録して終了（削除しない）。
3. `WorkIdId == null` かつ `LockToken == varMyToken` かつ `WorkCreationLock` の保持者が自分 → **通常の編集競合**。`varRetryCount < 3` ならバックオフ（1s → 2s → 3s）待機後に L4（再取得＋全検証）へ戻る。
4. `WorkIdId == null` かつ `LockToken != varMyToken` または保持者が別プロセス → **`LOCK_FENCED`**。`varCreatedByUs == true` なら自作成行へ **`-ABANDONED`**（行 ETag `IF-MATCH`、412 時は再読取し `-ADOPTED-` なら廃棄しない）を付与し `LOCK_FENCED` を記録して終了。商談の `WorkCreationLock` / `WorkId` には触らない。
5. 通常編集競合のまま N=3 回超過 → fenced ではないため**廃棄も削除もしない**。`WRITEBACK_FAILED` を記録し、ロックは TTL（10分）で自然失効させ、C4 再実行（系統2）で復旧する。

### 4.4 no-lock フォールバック案（旧スキーマ互換・非標準経路）

この節の G1〜G5 は旧スキーマ互換の no-lock fallback 経路（または明示的な no-lock 実行）を説明する。標準のロック経路 L1〜L5 は L3 で顧客・物件を検証してから既存行を検索し、複数の有効一致があれば `DUPLICATE_WORKID` を記録して fail-closed となる。fallback の G3 は単一有効一致を採用する前に G4 の顧客・物件検証へ進まないという順序差があるが、複数有効一致は同様に fail-closed で、最小 SharePoint ID を選択しない。通常運用では標準経路 L1〜L5 を用い、どちらの経路でも複数候補は手動照合へ送る。

| 順 | 実装内容 | 制約・失敗時 |
|---|---|---|
| G1 | 実行直前に `Opportunities` を再取得し `Phase='7.契約'` / `Outcome='成約'` / 対象 `WorkCategory` を再判定 | 条件外なら中断 |
| G2 | 最新 `WorkIdId` が非 null なら中断 | 系統1は無言スキップ、系統2は「既に工事あり」返却 |
| G3 | `WorkHistory` を `OpportunityCode eq '{escaped}'` で全件検索。非廃棄行が 1 件のみなら採用・書戻し（注: オフライン互換実装 `_run_fallback_g1_g5` では G3 の既存採用が G4 の §3.3 検証より先に実行されるため、標準ロック経路 L3 と順序が異なる） | 複数なら集約 1 件の `DUPLICATE_WORKID` を記録し fail-closed、手動照合 |
| G4 | §3.3 検証 → `WorkHistory` 作成 → `Opportunities.WorkIdId` 更新 | `CREATE_FAILED` / `WRITEBACK_FAILED` 記録 |
| G5 | 事後検索でも複数の非廃棄行が見つかった場合は、最新商談の `WorkId` が重複候補のいずれかを指す場合のみ ETag `IF-MATCH` 条件付きで `WorkId` をクリア（412 競合時は他者の手動リンクを保護）し、集約 1 件の `DUPLICATE_WORKID`（`ActiveMatches=<N> ManualReconciliationRequired`）を記録（PR #205 反映済） | 人が正本を照合・指定し、余剰行を [ロールバック手順](opportunity_to_work_rollback.md) に従って処理 |

> **重要**: G2〜G4 間には非原子窓が残るため、系統1・系統2 を併用する本番運用および現行 main（`WorkCreationLock` / `LockToken` 同期済み）では **標準方式（L1〜L5）を必須前提** とし、G1〜G5 はロック列未配備の旧環境互換専用と位置付ける。

---

## 5. WorkHistory 作成と `Opportunities.WorkId` 書き戻し

### 5.1 `WorkHistory` 作成ペイロード（SharePoint REST POST）

エンドポイント（プレースホルダー）:
`POST https://<tenant>.sharepoint.com/sites/<sandbox-site>/_api/web/lists/getbyurl('Lists/WorkHistory')/items`

| `WorkHistory` 列（REST プロパティ名） | 転記元 / 固定値 | Power Automate 式 / 変換規則 | 型・制約（`lists.json`） |
|---|---|---|---|
| `Title` | 合成文字列 | `concat('【', variables('varOpp')?['WorkCategory'], '】', variables('varCustomer')?['Title'], ' / ', variables('varOpp')?['OpportunityId'])` | Text（必須） |
| `WorkId` | 連番採番（§5.2） | `W` + 5桁ゼロ埋め（例: `W00001`） | Text（必須・索引・**一意**、`^W[0-9]{4,}$`） |
| `CustomerId`（※Lookup 書込名） | `CustomersV1.Id` | `int(variables('varCustomer')?['Id'])` | Lookup → `CustomersV1.CustomerId`（必須・索引） |
| `CustomerCode` | `CustomersV1.CustomerId` | `variables('varCustomer')?['CustomerId']` | Text（必須・索引） |
| `PropertyId`（※Lookup 書込名） | 確認済み `Properties.Id` | §3.3 の P2 を満たす確認済み SharePoint 整数 ID（新規作成で null / 省略は禁止） | Lookup → `Properties.PropertyId`（スキーマ上は任意・索引。既存行互換のため） |
| `PropertyCode` | 確認済み `Properties.PropertyId` | 同じ確認済み物件の文字列コード | Text（スキーマ上は任意・索引。既存行互換のため） |
| `WorkClass` | 固定値 | `'通常'`（`小口` は本フロー対象外） | Choice（必須・索引） |
| `WorkType` | `Opportunities.WorkCategory` 写像 | `新築工事`→`新築` / `リフォーム工事(100万円以上)`→`内装リフォーム` / `増改築工事`→`増改築` / `大規模リノベーション`→`増改築` | Choice（任意・索引） |
| `WorkStatus` | 固定初期値 | `'デザイナー打合せ開始'`（9フェーズの先頭） | Choice（必須・索引） |
| `Amount` | `Opportunities.EstimatedAmount` | 空なら `null`、値ありなら数値そのまま（Number → Currency） | Currency（任意） |
| `AssignedTo` | `Opportunities.SalesOwner` | そのまま（空なら `null`） | Text（任意） |
| `Source` | 固定値 | `'Opportunity転記'` | Choice（任意） |
| `RunId` | 実行識別子 | ロック方式: `OPP2WORK-{yyyyMMddHHmmss}[-{suffix}]-T{LockToken}` / 暫定: `OPP2WORK-{yyyyMMddHHmmss}` | Text（任意・索引） |
| `OpportunityPhase` | `Opportunities.Phase` | `'7.契約'`（読み替えなし） | Choice（任意） |
| `OpportunityExpectedCloseOn` | `Opportunities.ExpectedCloseOn` | 空なら `null`、値ありなら ISO8601 そのまま | DateTime（任意・索引） |
| `ContractStatus` | 固定値 | `'本契約'` | Choice（任意） |
| `ContractSignedOn` | 実行日（JST） | `formatDateTime(convertTimeZone(utcNow(),'UTC','Tokyo Standard Time'),'yyyy-MM-dd')` | DateTime（任意・索引） |
| `OpportunityId`（※Lookup 書込名） | `Opportunities.Id` | `int(variables('varOpp')?['Id'])` | Lookup → `Opportunities.OpportunityId`（任意・索引） |
| `OpportunityCode` | `Opportunities.OpportunityId` | `variables('varOpp')?['OpportunityId']` | Text（任意・索引） |

### 5.2 `WorkId` 連番採番と一意制約衝突リトライ

1. `WorkHistory` を `GET ...?$select=Id,WorkId&$orderby=WorkId desc&$top=1` で照会する（`WorkId` は `indexed: true`）。
2. 0 件なら `W00001`、1 件取得できたら数値部分を抽出し `+1` して 5 桁ゼロ埋めする:
   ```text
   concat('W', formatNumber(add(int(substring(body('HTTP_Get_MaxWorkId')?['value']?[0]?['WorkId'], 1)), 1), '00000'))
   ```
3. **衝突耐性**: 人手での `WorkHistory` 直接登録や Flow-B 並行起動と重なると、`WorkId` の `unique: true` 制約で `Create` が HTTP 400/409（重複エラー）を返し得る。
   - 重複エラー時は最大 **3 回**、L3a（ロック保持・ライフサイクル・顧客/確認済み物件・`OpportunityCode` 既存再確認）から最大 `WorkId` 再取得をやり直してリトライする（オフライン `transition.py` はインメモリ採番が単一実行のため衝突リトライを持たず、Power Automate 実機構築時の衝突耐性として位置付ける）。
   - 3 回超過または重複以外のエラーは `CREATE_FAILED` を記録し自ロックを解放して終了する。
4. **運用上の注意（未確認・制約）**:
   - 現行 `WorkId` は 5 桁固定（`W00001`〜`W99999`）であれば文字列降順ソートが数値最大と一致するが、桁数混在（例: 4 桁と 5 桁）や 10 万件超過時は文字列ソートが崩れる。既存データに桁数混在がないことを sandbox / 移行前に確認する。
   - SharePoint の `GET /items` はごみ箱内の削除済み行を返さないため、最大番号の行がソフト削除された直後に新規採番すると同じ `WorkId` が再利用され、後のごみ箱復元時に一意制約で失敗し得る（[ロールバック手順 §3](opportunity_to_work_rollback.md) 復元時の注意点）。将来的に高頻度化・厳密単調増加が必要なら専用採番カウンタ（§7.3 将来候補）を検討する。

### 5.3 `Opportunities.WorkId` 書き戻しペイロード（L5）

```http
POST https://<tenant>.sharepoint.com/sites/<sandbox-site>/_api/web/lists/getbyurl('Lists/Opportunities')/items(@{variables('varOppSpId')})
Accept: application/json;odata=nometadata
Content-Type: application/json;odata=nometadata
X-HTTP-Method: MERGE
IF-MATCH: @{variables('varOppEtag')}

{
  "WorkIdId": @{variables('varWorkSpId')},
  "WorkCreationLock": ""
}
```

- 書き戻し成功により `Opportunities` の更新イベントが再発生するが、Flow-A の第1層トリガー条件式（`WorkId` 非空除外）と第3層 L1 ガードの二重防御によりループしない。
- `LockToken` はクリアしない（世代番号として単調増加を維持）。

---

## 6. 部分失敗・補償・復旧・ロールバック・監査ログ

### 6.1 部分失敗カタログと補償・復旧マトリクス

| # | 障害・競合シナリオ | 発生箇所 | 残留状態 | 記録コード | 自動補償（フロー内） | 運用復旧手順 |
|---|---|---|---|---|---|---|
| F1 | 顧客欠損・削除・`CustomerCode` ミラー不一致 | L3 / L3a / G4前 | 工事未作成・商談不変 | `CUSTOMER_MISSING` | 作成拒否＋自ロック解放。※`ActivityLogs.CustomerId` 必須 Lookup を組めないため **§6.4 フォールバック監査へ記録** | 顧客リスト項目/ミラー修復後、系統2で再実行 |
| F2 | 物件の顧客 ≠ 商談の顧客 | L3 / L3a / G4前 | 工事未作成・商談不変 | `PROPERTY_CUSTOMER_MISMATCH` | 作成拒否＋自ロック解放＋`ActivityLogs` 記録（`ActivityType='その他'`） | 商談の物件または物件の顧客を修正後、系統2で再実行 |
| F3 | 物件未設定 / Lookup 先削除 / `PropertyCode` ミラー破損 | L3 / L3a / G4前 | 工事未作成・商談不変 | `PROPERTY_REQUIRED` / `PROPERTY_NOT_FOUND` | **新規作成を拒否**＋自ロック解放＋`ActivityLogs` 記録（`ActivityType='PropertyIssue'`） | 担当営業が物件を特定し商談の Lookup / コードを修復後、系統2で再実行 |
| F4 | `WorkHistory` 作成失敗（権限不足・一時障害・採番リトライ超過） | L3a / G4 | 工事未作成・商談不変 | `CREATE_FAILED` | 自ロック解放＋`ActivityLogs` 記録 | 原因解消後、系統2で再実行 |
| F5 | `WorkHistory` 作成後に `Opportunities.WorkId` 書戻し失敗（一時障害・412 N回超過） | L5 / G4 | 工事残留（未廃棄）・商談 `WorkId` 空・ロックは TTL 10分で失効 | `WRITEBACK_FAILED` | **工事は削除・廃棄しない**。`ActivityLogs` 記録 | 「成約済み(工事未作成)」ビューで検知 → 系統2（C4）実行で既存行を採用し書戻しのみ実施 |
| F6 | 期限超過後に後続保持者 B が奪取・コミットし、旧保持者 A が再開 | L3a / L4 / L5 | 正式工事は B の1件のみ。A 作成行は廃棄マーク付で残留 | `LOCK_FENCED` / `WRITE_OBSOLETE` | A は商談に触らず、自作成行へ行 ETag `IF-MATCH` で `-ABANDONED`（別行 Y 確定時は `-ABANDONED-WONRACE`）を付与（B が採用済みなら廃棄しない） | 有効データに影響なし。Flow-C（§6.2）の2段階後片付けで安全に除去 |
| F7 | ロック保持中に人が `Outcome` を `契約解除`/`失注`/`進行中` や小口へ変更 | L3 / L3a / L4 | L3/L3a: 未作成。L4: 廃棄行のみ残留、`WorkId` 空 | （状態スキップ） | L3/L3a: 自ロック解放。L4: 自作成行へ `-ABANDONED`＋自ロック解放（`WorkId` 未接続） | L4 廃棄行は Flow-C で除去 |
| F8 | 複数の有効 `OpportunityCode` 一致行 | L3 / フォールバック G3・G5 | 商談 `WorkId` 未設定維持（G5 は競合手動リンクを保護しつつ条件付きクリア）・既存行不変で停止 | `DUPLICATE_WORKID` | 自ロック解放＋集約 `ActivityLogs` 1 件記録（`ActivityType='その他'`, `ActiveMatches=<N> ManualReconciliationRequired`、PII なし）。Power Automate の実行履歴 Compose に候補 ID/コードを PII なしで保持 | 運用者が正本を明示し余剰行を廃棄扱いにした後に再実行 |
| F9 | 後片付け段階2で廃棄行に対する `Opportunities.WorkId` 参照が 1 件以上残存 | Flow-C 段階2 | 廃棄行が参照された異常状態（削除せず保持） | `SWEEP_REF_NONZERO` | **削除をブロック**し `ActivityLogs` に警告記録＋PO 通知 | 実装不備/手動参照付け誤りを調査し、参照先を正本へ修正後に次回バッチで処理 |

### 6.2 廃棄行・孤児行の2段階後片付け（Flow-C、§7.1.3 実装詳細）

「一覧出力 → PO 確認 → 削除」の隙間に C4 再実行が孤児行を採用すると参照切れが発生するため、**採用遮断（段階1）と参照ゼロ確認＋ごみ箱移動（段階2）を最低 24 時間以上分離**する。

| 段階 | 抽出条件 | アクション | 412 / 異常時 |
|---|---|---|---|
| **段階1: 廃棄マーク（採用遮断）** | `WorkHistory` を `startswith(RunId,'OPP2WORK-')` で取得し、`Source == 'Opportunity転記'`・未廃棄・作成（`Created`）から **24 時間以上経過**・全 `Opportunities.WorkId` から参照 0 件の行 | 行 ETag `IF-MATCH` で `RunId` 末尾へ `-ABANDONED-SWEEP` と `Source = 'Opportunity転記(廃棄)'` を設定 | 412 時は行と参照を再取得し、採用済 (`-ADOPTED-`) または `WorkId` 参照ありなら**マークせず候補除外** |
| **段階2: 参照ゼロ再確認＋ごみ箱移動** | 廃棄マーク済（`-ABANDONED` / `-ABANDONED-WONRACE` / `-ABANDONED-SWEEP` または `Source='Opportunity転記(廃棄)'`）かつ、**`Modified` から 24 時間以上経過**（ロック TTL 10分より十分長い） | 削除直前に `Opportunities` へ `WorkIdId eq {workSpId}` で参照数を確認。<br>**0 件のときのみ**: ① 関連 `ActivityLogs` の `WorkIdId` を `null` に切り離し（`Summary` 内の `WorkId=Wxxxxx` で監査追跡を維持、PR #195 準拠）、② `POST .../WorkHistory/items({id})/recycle()` で**ごみ箱へ移動**（完全削除は禁止） | **1 件でも参照あり** → 削除せず `SWEEP_REF_NONZERO` を記録して PO 通知・次回バッチ送り |

- **PO 確認用ビュー/出力の2分割**: ①「段階1完了済・参照ゼロ確認待ち」、②「段階2削除候補」。初期ロールアウトでは Flow-C に `ExecuteDelete = false`（環境変数）を設定し、一覧出力のみ実行する。

### 6.3 人手ロールバック安全境界（[ロールバック手順](opportunity_to_work_rollback.md) + PR #195 Codex P2 反映）

誤成約・誤作成の取消は**フローから自動削除せず人が確認して実施**する。削除可否判定では PR #195 Codex Round 1/2 P2 の学習をそのまま運用チェックリストへ組み込む。

- **削除拒否条件（1つでも該当したら `KEEP_AND_RECONCILE` 扱いとし削除しない）**:
  1. `Source` が `Opportunity転記`（または `Opportunity転記(廃棄)`）以外（システム入力・過去取込は対象外）
  2. `WorkStatus != 'デザイナー打合せ開始'`（工程が進行済み）
  3. **`WorkHistory` の全 `DateTime` 列 6 本**（`StartDate`, `CompletedOn`, `SalesRecordedOn`, `ContractSignedOn`, `OpportunityExpectedCloseOn`, `AfterCompletedOn`）のいずれかに値追加または SharePoint バージョン履歴 v1.0 からの変更あり
  4. **`Amount` がバージョン履歴 v1.0 から人手編集済み**
  5. `[OPP2WORK]` 以外の後続 `ActivityLogs` が当該工事へ紐付いている
- **安全な取消順序**:
  1. **先に `Opportunities` を更新**: 誤成約なら `Outcome` / `Phase`（必要に応じ `LostReason`）を正しい値へ戻し、同時に `WorkId` を空にする（`Phase='7.契約' AND Outcome='成約'` のまま `WorkId` を空にすると Flow-A が即座に再発火するため順序厳守）。
  2. 関連する `ActivityLogs` の `WorkId` 参照を外す（監査テキストは保持）。
  3. 対象 `WorkHistory` をごみ箱へ移動（完全削除しない）。
  4. `ActivityLogs` へ `[OPP2WORK] ROLLBACK {OPP-xxxx} WorkId={Wxxxxx}` を記録（ID のみ・PII なし）。
- **誤削除からの復元**: ごみ箱復元で SharePoint 内部 ID が変わり得るため、復元後に系統2（Flow-B）を冪等実行して `Opportunities.WorkId` を自動再接続する（`OpportunityCode` 一致により二重作成されない）。

### 6.4 監査ログ設計と PII 非混入原則

#### `ActivityLogs` 書き込み仕様

| `ActivityLogs` 列 | 値 | 備考 |
|---|---|---|
| `Title` | 失敗（物件不整合・重複診断含む）: `商談→工事 遷移失敗 {OpportunityId}` / 異常参照: `廃棄行参照異常 {WorkId}` / ロールバック: `商談→工事 ロールバック {OpportunityId}` | 顧客名・住所・金額を含めない（`transition.py` 正本準拠） |
| `ActivityType` | 物件未解決エラー（`PROPERTY_REQUIRED` / `PROPERTY_NOT_FOUND`〔および legacy の `PROPERTY_EMPTY`〕）は `'PropertyIssue'`。`PROPERTY_CUSTOMER_MISMATCH` およびその他の失敗・重複診断は `'その他'` | `transition.py` L149–154 および [遷移フロー仕様 §8 / §8.1](opportunity_to_work_transition.md) と一致 |
| `ActivityDateTime` | `convertTimeZone(utcNow(),'UTC','Tokyo Standard Time','yyyy-MM-ddTHH:mm:ss')` | 必須・索引 |
| `AssignedToId` | サービスアカウントの Site User ID（環境変数または起動時 `ensureuser` で解決） | **必須 User 列**（sandbox で要確認） |
| `CustomerIdId` | `Opportunities.CustomerIdId`（LookupId） | **必須 Lookup 列** |
| `WorkIdId` | 関連 `WorkHistory.Id`（未作成・削除済なら `null`） | 任意 Lookup 列 |
| `Outcome` | `'その他'`（成功記録を行う場合のみ `'成果あり'`） | Choice |
| `ErrorCode` | スキーマで定義された Choice 値（`CUSTOMER_MISSING`, `DUPLICATE_WORKID` 等）。`LOCK_HELD` は記録しない | 任意 Choice・**索引**（ビュー絞り込み用） |
| `Summary` | `[OPP2WORK] {OpportunityId} ErrorCode={code} RunId={runId} WorkId={workId}` | 人間可読補足。Note 型のためビュー絞り込みには使わない |

#### `ActivityLogs` へ書き込めないケースのフォールバック監査

1. **`CUSTOMER_MISSING` 発生時**: `ActivityLogs.CustomerId` が必須 Lookup のため、`CustomersV1` の有効な LookupId がない状態では `ActivityLogs` 作成自体が失敗する。この場合、`Scope_Catch` で **Power Automate 実行履歴の入出力（構造化 Compose: `timestamp`, `event`, `opportunityId`, `runId`, `errorCode`）を残し、フロー所有者へ PII なしの失敗通知（ID と `CUSTOMER_MISSING` のみ）を送信**する。
2. **`ActivityLogs` 実機未配備の段階**: [`ACTIVITY_LOGS_SCOPE_1130.md`](../gates/ACTIVITY_LOGS_SCOPE_1130.md) のとおり、`ActivityLogs` は 11/30 限定利用 MVP 対象外（Issue #95 Sprint 2 予定）。Flow-A の本番運用開始前に `ActivityLogs` の実機配備（§8 Gate 2）を完了することを標準前提とし、未配備の sandbox 試験中のみ実行履歴＋所有者通知へフォールバックする。

#### PII 非混入ルール（必須チェック）

- 監査ログ（`ActivityLogs.Title` / `Summary`）および所有者通知メール/Teams 本文には、**業務 ID（`OPP-xxxx`・`Wxxxxx`・`Cxxxx`・`Bxxxx`）・`RunId`・固定 `ErrorCode` のみ**を記載する。
- 顧客名（`CustomersV1.Title`）、電話番号、郵便番号、番地、メールアドレス、見込金額・売上計上額は一切含めない（PR #195 [`integrity.py`](../../tools/opp_to_work/integrity.py) の `LOG_PII_LEAK` / `LOG_CUSTOMER_NAME_LEAK` と同一基準）。

---

## 7. スキーマ変更履歴と実装済み列

> [!IMPORTANT]
> 本書は docs-only であり、schema / code は変更しない。以下の S1–S6 列・Choice 値は**現行 `origin/main` に既に実装済み**（PR #201 / #204 反映）である一方、**S7（監視ビュー 2 本）は現行 `lists.json` に未反映であり、別途 HIGH スキーマ PR が必要**である（§7.4 参照）。現行定義は [`lists.json`](../../provisioning/schema/lists.json) および [`crm_contract.json`](../contract/crm_contract.json) を正本とする。既存行は任意列のまま読み取り互換を保ち、確認済み Property 要件は §3.3 に従う。

### 7.1 main に取り込まれた列（旧計画の記録）

以下の枠数・値は当時の提案スナップショットであり、現行 main の構成は直前の §3.1 実照合表と `lists.json` を参照する。S6 の `SWEEP_REF_NONZERO` も現行 `ErrorCode` Choice に追加済み。

| # | 対象 List | 変更種別・列/値 | 型・制約 | 目的 | 索引枠への影響 | 必須度 / 判断 |
|---|---|---|---|---|---|---|
| S1 | `Opportunities` | 列追加 `WorkCreationLock`（工事作成ロック） | `Text`, required: `false`, indexed: `false` | 系統1/2 排他ロック文字列（`{F1\|F2}:{RunId}\|{ISO8601}`） | 0（15/20 維持） | **必須**（標準ロック L1–L5） |
| S2 | `Opportunities` | 列追加 `LockToken`（ロック世代トークン） | `Number`, required: `false`, indexed: `false`, `min: 0` | Fencing 世代番号（取得/奪取ごとに +1） | 0（15/20 維持） | **必須**（標準ロック L1–L5） |
| S3 | `WorkHistory` | Choice 追加 `Source` += `Opportunity転記(廃棄)` | Choice 選択肢追加のみ（非破壊） | 廃棄行の画面・集計除外および Flow-C 後片付け識別 | 0（18/20 維持） | **必須**（§7.1.2 / §7.1.3） |
| S4 | `ActivityLogs` | Choice 追加 `ActivityType` += `PropertyIssue` | Choice 選択肢追加のみ（非破壊） | 物件未解決エラー（`PROPERTY_REQUIRED` / `PROPERTY_NOT_FOUND`、および legacy `PROPERTY_EMPTY`）の分類 | 0（3/20 → 下記S5で4/20） | **現行 main へ実装済み**（§8.1） |
| S5 | `ActivityLogs` | 列追加 `ErrorCode`（エラーコード） | `Choice`, required: `false`, **indexed: `true`** | Note 列 `Summary` の代替となる 5,000 件閾値安全な等価フィルタ列（現行 11 値: `PROPERTY_REQUIRED` / `PROPERTY_EMPTY` / `SWEEP_REF_NONZERO` を含む） | +1（3/20 → **4/20**） | **現行 main へ実装済み**（§8.1 運用ビュー） |
| S6 | `ActivityLogs` | 当時の追加案: `ErrorCode` に `SWEEP_REF_NONZERO`（`ROLLBACK` は任意） | Choice 選択肢追加 | Flow-C 段階2の参照異常を Choice で検知 | 当時の差分では 0 | **`SWEEP_REF_NONZERO` は現行 main へ実装済み** |
| S7 | `Opportunities` / `ActivityLogs` | ビュー追加: 「成約済み(工事未作成)」（[`opportunity_work_linkage.md` §2](../ui/opportunity_work_linkage.md)）、「要物件確認」（§8.1: `PROPERTY_REQUIRED` OR `PROPERTY_NOT_FOUND`） | 標準 CAML ビュー（`<Neq>` 不使用・Lookup ≤ 2） | 日次取りこぼし 0 件監視・物件確認タスク一覧 | 0（既存索引列 + S5 を利用） | **未反映（別 HIGH スキーマ PR が必要、§7.4 参照）** |

- **後方互換性**: S1〜S7 はすべて **任意列の追加** または **Choice 選択肢の追加のみ** であり、既存列の型・必須・Choice 値・既存ビューは一切破壊しない。
- **SharePoint 制限定量確認**:
  - 現行 main 実値: `Opportunities` 16/20、`WorkHistory` 19/20、`ActivityLogs` 4/20（全 List 上限 20 以内）。
  - Lookup / Person 列: `Opportunities` 4、`WorkHistory` 6、`ActivityLogs` 3（SharePoint 上限 12 以内）。

### 7.2 旧差分案（適用不要・現行スキーマに反映済み）

```diff
--- a/provisioning/schema/lists.json
+++ b/provisioning/schema/lists.json
@@ WorkHistory.fields[Source].choices
           "choices": [
             "システム入力",
             "過去取込",
-            "Opportunity転記"
+            "Opportunity転記",
+            "Opportunity転記(廃棄)"
           ],
@@ ActivityLogs.fields[ActivityType].choices
           "choices": [
             "訪問",
             "電話",
             "メール",
             "商談",
             "契約",
-            "その他"
+            "その他",
+            "PropertyIssue"
           ],
@@ ActivityLogs.fields (append)
+        ,{
+          "internalName": "ErrorCode",
+          "displayName": "エラーコード",
+          "type": "Choice",
+          "required": false,
+          "indexed": true,
+          "unique": false,
+          "choices": [
+            "CUSTOMER_MISSING",
+            "PROPERTY_CUSTOMER_MISMATCH",
+            "CREATE_FAILED",
+            "WRITEBACK_FAILED",
+            "DUPLICATE_WORKID",
+            "PROPERTY_EMPTY",
+            "PROPERTY_NOT_FOUND",
+            "LOCK_FENCED",
+            "WRITE_OBSOLETE",
+            "SWEEP_REF_NONZERO"
+          ],
+          "lookupList": null,
+          "lookupField": null
+        }
@@ Opportunities.fields (append)
+        ,{
+          "internalName": "WorkCreationLock",
+          "displayName": "工事作成ロック",
+          "type": "Text",
+          "required": false,
+          "indexed": false,
+          "unique": false,
+          "choices": [],
+          "lookupList": null,
+          "lookupField": null
+        },
+        {
+          "internalName": "LockToken",
+          "displayName": "ロック世代トークン",
+          "type": "Number",
+          "required": false,
+          "indexed": false,
+          "unique": false,
+          "min": 0,
+          "choices": [],
+          "lookupList": null,
+          "lookupField": null
+        }
```

### 7.3 将来検討候補（本フェーズ対象外・要業務量確認）

- **専用採番カウンタ（`WorkId` 発番）**: 同時登録頻度が上がる場合や、ごみ箱復元による番号衝突を完全に排除したい場合、単一行カウンタリスト（ETag `IF-MATCH` でアトミックに `+1`）を導入する案。初期フェーズでは §5.2 の最大値+1＋一意制約リトライ（最大3回）で運用し、衝突ログ発生率を見て判断する。
- **`WorkHistory.Source` の索引化**: `WorkHistory` の索引は現行 main で **19/20** である。`CompletionFiscalYear` は計算列のため索引化できず、`Source` は非索引のまま `RunId` 索引（`startswith(RunId,'OPP2WORK-')`）で代替する。`Source` を直接絞る必要が生じた場合は、既存索引の見直しを PO が判断する。

### 7.4 別 HIGH スキーマ PR および非文書フォローアップ一覧（本 docs-only PR 対象外）

本書の整合対象外として、スキーマ・コード・実機適用を伴う以下の項目はそれぞれ独立した PR / 承認手順で扱う。

| 区分 | 対象 | 必要な変更内容 | 現行 `origin/main` の状態 |
|---|---|---|---|
| **別 HIGH スキーマ PR（必須）** | [`provisioning/schema/lists.json`](../../provisioning/schema/lists.json)（`Opportunities.views` / `ActivityLogs.views`）＋生成ビュー | **監視ビュー S7 の追加**: ① `Opportunities`「成約済み(工事未作成)」（`Phase='7.契約' AND Outcome='成約' AND WorkId IsNull`）、② `ActivityLogs`「要物件確認」（`ErrorCode='PROPERTY_REQUIRED' OR ErrorCode='PROPERTY_NOT_FOUND'`、`<Neq>` 不使用）。 | `Opportunities` は既存 4 ビューのみ、`ActivityLogs.views` は 0 件で未登録。 |
| **別 HIGH スキーマ PR（将来・PO 判断後）** | `provisioning/schema/lists.json`（`Contracts` / `Properties`） | PR #208 監査で抽出された独立 `Contracts` リスト定義の要否、`Properties` への契約/商談冪等キー列追加の要否。 | 未承認・設計追補待ち（[`lifecycle_idempotency_audit.md`](lifecycle_idempotency_audit.md)）。 |
| **別コード PR（LOW〜MEDIUM）** | [`tools/opp_to_work/integrity.py`](../../tools/opp_to_work/integrity.py) | `PROPERTY_NOT_FOUND_VIEW_CAML`（L37–42）を `PROPERTY_NOT_FOUND` 単独フィルタから [遷移フロー仕様 §8.1](opportunity_to_work_transition.md) の `OR(PROPERTY_REQUIRED, PROPERTY_NOT_FOUND)` へ追従（必要に応じ S7 ビュー追加と連動）。 | 単一 `PROPERTY_NOT_FOUND` フィルタのまま。 |
| **別コード PR（要設計合意時のみ）** | [`tools/opp_to_work/transition.py`](../../tools/opp_to_work/transition.py) | もし将来的に ① L3 の過去物件空欄行採用順序や `_run_fallback_g1_g5`（G3→G4）との差異統一、② `DUPLICATE_WORKID` の候補別複数 `ActivityLogs` 出力、③ `PROPERTY_CUSTOMER_MISMATCH` の `ActivityType='PropertyIssue'` 化へ仕様変更したい場合は、コード＋テスト（`test_opp_to_work.py`）＋文書を同時改訂する。現行正本は本書の記述どおり `transition.py` に一致。 | 現行 `transition.py` 41 tests PASS（本書と整合済み）。 |
| **Stage 2 / 3（HIGH・実機適用）** | sandbox 実機（`nojima-crm-sandbox` / Power Platform） | スコープ付きプロビジョニング段階適用（`Opportunities` 非追加専用ドリフト修復含む）および §10 の実機未確認チェックリスト検証。 | 未実施（PO・管理者承認待ち）。 |

---

## 8. ロールアウト順と承認ゲート

[`CUSTOMER_IMPLEMENTATION_ROADMAP.md`](../customer_data/CUSTOMER_IMPLEMENTATION_ROADMAP.md)・[`ACTIVITY_LOGS_SCOPE_1130.md`](../gates/ACTIVITY_LOGS_SCOPE_1130.md)・[`ORCA_AUTONOMOUS_OPERATIONS.md`](../ops/ORCA_AUTONOMOUS_OPERATIONS.md) の段階設計および安全規則に準拠し、以下の順序で進める。**前段のゲート通過と明示承認なしに次段へ進まない。**

| 段階 | 作業内容 | リスク分類 | 必須承認者 / レビュー | 完了条件（出口ゲート） |
|---|---|---|---|---|
| **Stage 0（完了）** | 遷移仕様確定（[遷移フロー仕様](opportunity_to_work_transition.md)）＋合成データ検証実装（PR #195 / #205 / #217、41 tests / 5 scenarios PASS）＋Power Automate 実装設計（本書） | LOW / MEDIUM | PR #195 / #205 / #217 完了済。本書は docs-only LOW | CI green、設計書と `tools/opp_to_work/transition.py` / `lists.json` の整合確認済み |
| **Stage 1（列・Choice 完了 / 監視ビュー S7 未反映）** | `WorkCreationLock`, `LockToken`, `Source='Opportunity転記(廃棄)'`, `ActivityType='PropertyIssue'`, `ActivityLogs.ErrorCode` を現行 main へ追加済み（PR #201 / #204）。監視ビュー S7 は別 HIGH スキーマ PR が必要（§7.4） | 列・Choice 完了 / ビュー別 HIGH PR | 列・Choice は main 反映済。S7 ビューは PO 承認＋別 HIGH PR | 実運用環境への適用状態は別途 sandbox schema 差分確認で判定 |
| **Stage 2（sandbox スキーマ適用）** | `nojima-crm-sandbox` への `Opportunities`・`ActivityLogs`・追加列/ビューの適用（[`PNP_STAGE_A_RUNBOOK.md`](../realclient/PNP_STAGE_A_RUNBOOK.md) / [`SCHEMA_DIFF_RUNBOOK.md`](../contract/SCHEMA_DIFF_RUNBOOK.md)） | **HIGH（実環境変更）** | **Microsoft 365 管理者 ＋ PO 承認** | 適用前スナップショット取得済み、適用後 `schema_diff` ドリフト 0 件。**合成データのみ・実顧客データ禁止** |
| **Stage 3（sandbox フロー実装 & 受入試験）** | ソリューション内で Flow-Core / Flow-A / Flow-B / Flow-C（`ExecuteDelete=false`）を作成し、§10 の実機未確認項目を検証。[`opportunity_to_work_test_plan.md`](opportunity_to_work_test_plan.md) 全ケース（A1–A5, B1–B3, C1–C4 / C3–C3j, D1–D5, E1–E4）＋ロールバック/復元を合成データで実施 | **MEDIUM〜HIGH（書込み自動化）** | **独立レビュー ＋ PO 承認** | 全ケース合格、実データ・PII 混入 0、412 競合・fencing・C4 復旧の証跡（合成 ID のみ）を記録 |
| **Stage 4（限定利用）** | sandbox または承認済み限定範囲で Flow-A / Flow-B を有効化。Flow-C は一覧抽出のみ（削除は PO 目視承認後）。日次で「成約済み(工事未作成)」ビュー 0 件・`ActivityLogs.ErrorCode`・廃棄候補件数を監視 | **HIGH（運用開始）** | **PO ＋ 運用保守担当者承認** | 規定期間（例: 2週間）で未復旧エラー 0、重複作成 0、運用エスカレーション（[`ESCALATION_MATRIX.md`](../ops/ESCALATION_MATRIX.md)）動作確認 |
| **Stage 5（本番展開・切替）** | 本番環境変数・本番サービスアカウントへ切替。一括データ移行完了後に Flow-A 有効化。Flow-C の自動ごみ箱移動有効化は別途 PO 判断 | **HIGH（本番公開）** | **データオーナー ＋ Microsoft 365 管理者 ＋ PO 承認** | 本番 `schema_diff` 0 件、サービスアカウント最小権限確認、バックアップ・即時停止（Flow-A オフ）およびロールバック手順の最終確認完了 |

### 停止条件（Go / No-Go ブロッカー）

次のいずれかに該当する場合は該当段階で停止し、PO / 管理者へエスカレーションする。
- `Opportunities` または `ActivityLogs` が対象サイトに未配備、または `schema_diff` に未解消ドリフトがある。
- 組織の Power Platform DLP ポリシーで `Send an HTTP request to SharePoint` または子フロー呼出が制限されている。
- サービスアカウントの最小権限・接続参照・フロー所有者の保守体制が定まっていない。
- §10 の sandbox 実機確認（トリガー JSON 形状、`IF-MATCH` 412、REST Lookup 書込名、`WorkId` 衝突挙動）が完了していない。
- 一括移行バッチと Flow-A の停止/再開手順が合意されていない。

---

## 9. 合成データ検証実装（`tools/opp_to_work`）との対応表（設計根拠）

本書で具体化した制御ロジックは、[`tools/opp_to_work`](../../tools/opp_to_work/README.md)（PR #195 / #201 / #204 / #205 / #217）のオフライン単体・受入テスト 41 件（コア 36 件 + ライフサイクル一貫受入 5 件）・受入シナリオ 5 件（A0〜A4）で合成データ検証済みである。ただし、**ローカルインメモリ検証であり、SharePoint / Power Automate 実テナント動作の証明ではない**。

| 設計領域 | オフライン検証箇所（`tools/opp_to_work`） | 本書での Power Automate 反映点 |
|---|---|---|
| 正常遷移・契約検証・既存ビュー | `sandbox_acceptance.py` A0/A1、`test_a1_b1_b2_b3_*` | §2.2・§5.1 の全列マッピングと `lists.json` 索引照合 |
| 小口除外・空 `WorkCategory` Fail-Closed | `test_a4_*`, `test_empty_work_category_fails_closed_without_guessing` | §2.2 の対象外/未知値スキップ規則 |
| 書戻し失敗（D5）→ C4 復旧・再実行冪等 | `sandbox_acceptance.py` A2、`test_c1_c2_*`, `test_c4_*`, `test_d5_*` | §4.2 L3 既存検索採用・§6.1 F5 復旧手順 |
| **PR #205: 重複有効一致の Fail-Closed 化** | `test_active_opportunity_code_match_cardinality`, `test_c3b_fallback_g5_fails_closed_on_duplicate_without_autodelete`, `test_g5_conditional_workid_clear_preserves_concurrent_manual_link` | §4.2 L3 / §4.4 G3・G5 での複数有効一致時 `DUPLICATE_WORKID` 停止（集約 1 件ログ・`ActiveMatches=<N> ManualReconciliationRequired`・G5 条件付き `If-Match` クリアによる競合手動リンク保護） |
| 原子的ロック・`LockToken` +1・fencing・採用/廃棄排他 | `sandbox_acceptance.py` A3、`test_c3_*` 〜 `test_c3j_*` | §4.2 L1–L5（L4 の `WorkId` → `LockToken` → ライフサイクル → 対象行順）・§4.3 412 分岐・§3.4 `odata=minimalmetadata` による行 ETag 取得 |
| **Codex P1: ロック保持中のライフサイクル変化** | `test_lock_path_revalidates_lifecycle_after_lock_and_before_commit_codex_p1` | §2.1 第3層・§4.2 L3/L3a/L4 での最新状態再検証と自ロック解放/`-ABANDONED` |
| **Codex P2: 人手編集済み `Amount` / 全6日付列のロールバック保護** | `test_rollback_refuses_human_edited_amount_or_contract_date_codex_p2` | §6.3 バージョン履歴 v1.0 比較（`Amount` + 全 6 `DateTime` 列） |
| 確認済み Property 必須・`CUSTOMER_MISSING` 監査フォールバック・PII ガード | `sandbox_acceptance.py` A4、`test_d1_*`〜`test_d3_*`, `test_property_lookup_and_code_*`, `test_existing_propertyless_work_history_*`, `test_customer_missing_*`, `test_negative_controls_*` | §3.3 P1–P6（`PROPERTY_REQUIRED` / `PROPERTY_NOT_FOUND` は `PropertyIssue`、`PROPERTY_CUSTOMER_MISMATCH` は `その他`）・L3 検証順序・§6.4 必須 Lookup 不能時フォールバック・PII 禁止原則 |
| 2段階スイープ（参照残存保護・ActivityLogs 切り離し） | `test_c3i_*` | §6.2 段階1/2 の 24h 分離・`SWEEP_REF_NONZERO`・`ActivityLogs.WorkId` 切り離し |
| **PR #217: 商談→物件→工事→アフター一貫受入** | `test_opportunity_lifecycle_acceptance.py`（5 tests） | 6 リスト横断契約検証・`lists.json` 基準事実（監視ビュー S7 未登録含む）の自動検証 |

> **整合状況（PR #205 / #217 後・docs-only 範囲）**: PR #205（`71c60fd`）により `tools/opp_to_work/transition.py` の L3・G3・G5 はすべて複数有効一致時 fail-closed（`DUPLICATE_WORKID`、`WorkId` 未設定維持、G5 は `If-Match` 条件付きクリア）へ修正済みであり、旧注記が指していた「最小 SharePoint ID への自動採用・収束」の乖離は解消済みである。本書の L3 検証順序、L3a/L4 再検証順序、集約 1 件の `DUPLICATE_WORKID` ログ、`PROPERTY_CUSTOMER_MISMATCH` の `ActivityType='その他'`、および P5/P6 エラーコードもすべて `transition.py` 正本と整合させた。残存する非文書フォローアップ（監視ビュー S7 の別 HIGH スキーマ PR、`integrity.py` の `PROPERTY_NOT_FOUND_VIEW_CAML` 追従、§10 の sandbox 実機検証）は §7.4 および §10 に切り出して管理する。

---

## 10. 未確認事項（Stage 3 sandbox 実機検証チェックリスト）

実機構築時に以下の **未確認事項** を必ず sandbox（合成データのみ）で確認し、結果を記録してから Stage 4 以降へ進む。

- [ ] **リスト URL 名**: 対象サイトでの実 URL が `Lists/Opportunities` / `Lists/WorkHistory` / `Lists/ActivityLogs` / `Lists/CustomersV1` / `Lists/Properties` と一致するか（日本語表示名 URL の場合は環境変数で吸収）。
- [ ] **トリガー出力 JSON 形状**: Flow-A の `triggerOutputs()?['body']` における `WorkId` / `Phase` / `Outcome` / `{VersionNumber}` / `{TriggerWindowStartToken}` の正確なキー名。
- [ ] **`Get changes` のバージョン指定**: 新規作成アイテム（`1.0`）および編集アイテムでの `Since` パラメータ挙動と `HasColumnChanged` プロパティ名。
- [ ] **HTTP `ETag` と 412 捕捉**: `Send an HTTP request to SharePoint` における単一 `GET` の `headers['ETag']`、一覧 `GET`（`odata=minimalmetadata`）の `odata.etag`、および `IF-MATCH` 不一致時の HTTP 412 ステータスコードと `Configure run after` 分岐動作。
- [ ] **REST Lookup 書込名と確認済み物件必須**: `Opportunities` への `WorkIdId` 設定・`WorkCreationLock: ""` 同時 `MERGE`、`WorkHistory` への `CustomerId`/確認済み `PropertyId`/`OpportunityId` 作成。新規作成で null `PropertyId` を送らないことを合成データで確認。
- [ ] **`ActivityLogs.AssignedTo`（必須 User 列）**: サービスアカウントの Site User ID 解決（`/_api/web/ensureuser`）と `AssignedToId` 書込み動作。
- [ ] **`WorkId` 一意制約エラー形式**: 重複 `WorkId` 作成時の HTTP ステータスコード・エラーコード文字列（§5.2 採番リトライ分岐の判定条件確定用）。
- [ ] **ライセンス・DLP・権限**: ソリューション内子フロー呼出・`Send an HTTP request to SharePoint`・サービスアカウント最小権限がテナント DLP / ライセンス範囲内で動作すること。
