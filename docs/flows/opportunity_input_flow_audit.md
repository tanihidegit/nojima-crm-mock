# 顧客・商談入力フロー監査および成果物突合マトリクス

- **状態**: **docs-only・LOW**（監査記録および現状突合マトリクス）。SharePoint / Salesforce への実環境アクセス、フロー・アプリの作成またはデプロイ、スキーマ変更、実顧客データ・資格情報の利用、マージは一切行っていない。
- **基準コミット**: `origin/main` `3d46fb5`（2026-12-03 時点の最新 `main`。PR #195 / #197 / #199 / #200 / #201 / #202 / #204 / #205 / #206 / #207 / #208 / #209 / #210 / #211 / #214 / #216 反映済み）。
- **突合正本**:
  - スキーマ・データ契約: [`provisioning/schema/lists.json`](../../provisioning/schema/lists.json)、[`docs/contract/crm_contract.json`](../contract/crm_contract.json)、[`tools/contract/contract.py`](../../tools/contract/contract.py)
  - 入力・ライフサイクル設計: [`PROPERTY_OPPORTUNITY_AFTERCARE_IMPLEMENTATION.md`](../customer_data/PROPERTY_OPPORTUNITY_AFTERCARE_IMPLEMENTATION.md)、[`CUSTOMER_RECORD_ARCHITECTURE.md`](../customer_data/CUSTOMER_RECORD_ARCHITECTURE.md)、[`OPPORTUNITIES_LIST_DESIGN.md`](../roadmap/OPPORTUNITIES_LIST_DESIGN.md)、[`CONTRACTS_LIST_DESIGN.md`](../roadmap/CONTRACTS_LIST_DESIGN.md)、[`AFTER_SERVICE_LIST_DESIGN.md`](../roadmap/AFTER_SERVICE_LIST_DESIGN.md)
  - 遷移・冪等性・Power Automate 設計: [`opportunity_to_work_transition.md`](opportunity_to_work_transition.md)、[`opportunity_to_work_power_automate_design.md`](opportunity_to_work_power_automate_design.md)、[`opportunity_to_work_rollback.md`](opportunity_to_work_rollback.md)、[`opportunity_to_work_test_plan.md`](opportunity_to_work_test_plan.md)、[`lifecycle_idempotency_audit.md`](lifecycle_idempotency_audit.md)
  - 合成データ遷移ハーネス: [`tools/opp_to_work/`](../../tools/opp_to_work/README.md)（`store.py` / `transition.py` / `integrity.py` / `sandbox_acceptance.py` / `tests/`）
  - Canvas ブループリント・実機棚卸し: [`CANVAS_CRM_V01_IMPLEMENTATION_BLUEPRINT.md`](../powerapps/CANVAS_CRM_V01_IMPLEMENTATION_BLUEPRINT.md)、[`evidence/powerapps_crm_inventory_20261203.md`](../../evidence/powerapps_crm_inventory_20261203.md)、[`evidence/powerapps-sandbox-inventory-20261203.md`](../../evidence/powerapps-sandbox-inventory-20261203.md)、[`evidence/sharepoint-schema-audit-20261202.md`](../../evidence/sharepoint-schema-audit-20261202.md)
  - スコープ付きプロビジョニング計画: [`SANDBOX_SCOPED_PROVISIONING_STAGE_PLAN_20261203.md`](../verify/SANDBOX_SCOPED_PROVISIONING_STAGE_PLAN_20261203.md)、[`PROVISIONING_RUNBOOK.md`](../impl/PROVISIONING_RUNBOOK.md)

---

## 1. 監査結論（要約）

現行 `origin/main`（`3d46fb5`）では、**オフライン合成データ上で自動遷移を実行・検証できるのは `Opportunities -> WorkHistory`（およびロールバック・2段階スイープ）のみ**であり、**sandbox 実環境でエンドツーエンドに自動稼働する入力フローは未構築**である。

1. **実環境（`nojima-crm-sandbox` / Power Platform Default 環境）**: Item #75 棚卸しにより、CRM 用 Power Apps は **0 件**、CRM 専用ソリューションは **0 件**、CRM 用 Power Automate フローは **0 件** と確認済み。SharePoint リストは 5 本存在するが、`Opportunities`・`WorkHistory`・`AfterService` に設計正本とのスキーマ乖離があり、`ActivityLogs`・`Vendors`・`SubcontractAssignments` は未作成。
2. **設計正本・スキーマ（`provisioning/schema/lists.json`）**: 8 リスト（`CustomersV1` / `Properties` / `WorkHistory` / `ActivityLogs` / `Opportunities` / `AfterService` / `Vendors` / `SubcontractAssignments`）は定義済みだが、**`Contracts` リストは設計文書のみでスキーマ未定義**。運用監視ビュー（`Opportunities` の「成約済み(工事未作成)」、`ActivityLogs` の「要物件確認」）も `lists.json` 未反映。
3. **オフライン実行可能範囲（`tools/opp_to_work`）**: 既存の 36 テストおよび 5 シナリオ（`sandbox_acceptance.py` A0–A4）は `CustomersV1` / `Properties` / `WorkHistory` / `ActivityLogs` / `Opportunities` の 5 リストのみを扱い、**`AfterService` を読み込まず、商談新規作成〜物件ゲート〜工事履歴〜引渡し〜アフター管理の一貫受入テストが欠落**していた（本 PR で隔離されたオフライン合成受入テスト `tools/opp_to_work/tests/test_opportunity_lifecycle_acceptance.py` を追加して補完）。
4. **成果物間のドリフト解消状況（PR #217 後追記）**: PR #217 監査で検出した PR #200 文書（§9）の旧注記残存および `transition.py` と PA 設計書間の 4 件の文書・コード差（L3 検証順序、L4 重複再検証、候補別ログ粒度、`PROPERTY_CUSTOMER_MISMATCH` の `ActivityType`）は、docs-only 整合 PR にて `transition.py` 正本基準へ解消済み。スキーマ・コード変更を要する残課題（監視ビュー 2 本の `lists.json` 追加＝別 HIGH スキーマ PR、`integrity.py` の `PROPERTY_NOT_FOUND_VIEW_CAML` 追従＝別コード PR）のみ引き続き残存。

---

## 2. エンドツーエンド入力フロー 実行可否・責任・ゲート・冪等性マトリクス

| 段階 | 意図する業務パス | 入力・更新主体（誰／何） | `main` スキーマ・契約 | オフライン実行可否 | sandbox 実機状態（Item #75 観測） | 主要ゲート・不変条件 | 冪等性・失敗時復旧の現状 |
|---|---|---|---|---|---|---|---|
| **0. 顧客検索・登録**<br>`CustomersV1` | 顧客ID（`CustomerId`）で検索し既存を選択。未登録時のみ重複候補（`DedupState`）確認後に新規作成。 | **人**（担当営業・SharePoint標準リスト）。Canvas v0.1 は参照表示のみ（書込なし）。 | **定義済**（12 列、7/20 索引、`CustomerId` 一意・必須） | **実行可**（合成ストア・契約検証） | 存在（`/Lists/V1`、30 件）。`CustomerId` 必須・索引・一意。他 11 列詳細はフルダンプ未確認。 | `CustomerId` 形式 `^C[0-9]{4,}$`。自動統合禁止（`DedupState` で人手判断）。 | **人手確認前提**。採番機構・顧客統合フローは未実装（設計のみ）。 |
| **1. 商談作成・編集**<br>`Opportunities` | 問合せごとに商談を新規作成し、`Phase`（1〜7）と `Outcome`（`進行中`/`成約`/`失注`/`契約解除`）を更新。再取引は別商談で追加。 | **人**（担当営業・SharePoint標準リスト）。Canvas v0.1 対象外。 | **定義済**（22 列、16/20 索引、`OpportunityId` 一意・必須、`WorkCreationLock`/`LockToken` 同期済） | **実行可**（合成ストア・遷移ハーネス・本PR受入テスト） | 存在（`/Lists/Opportunities`、8 件）だが**構造乖離大**: `OpportunityId` 非必須・非索引・非一意、顧客参照が `CustomerLookup -> Title`、`CustomerCode`/`Outcome`/`LostReason`/`WorkId`/`Property`/`PropertyCode` 等が欠落。 | `Outcome='失注'` 時は直前 `Phase` 保持＋`LostReason` 必須、`Outcome!='失注'` で `LostReason` 空。`Phase='7.契約' AND Outcome='進行中'` は工事未作成。 | `OpportunityId` 一意制約（SSOT）。実機では未付与のため重複防止未効。採番自動化は未設計。 |
| **2. 契約**<br>（独立 `Contracts` vs `WorkHistory` 内包） | 意図設計は複数契約（本/追加/変更契約）を `Contracts` に保持（`CONTRACTS_LIST_DESIGN.md`）。暫定の商談→工事遷移は `WorkHistory.ContractStatus='本契約'`・`ContractSignedOn=実行日` を設定。 | **設計のみ**（独立 `Contracts`）。暫定の `WorkHistory` 契約列は **Flow-Core** が転記（未配備）。 | **未定義**（`Contracts` リスト・`ContractId` は `lists.json` に不在）。`WorkHistory` に `ContractCode`/`ContractStatus`/`ContractSignedOn` のみ存在。 | **設計のみ**（`WorkHistory` 内包列のみ遷移ハーネスで転記検証可） | `Contracts` 未存在。 | 商談 1 件に対し複数契約を許容するか、金額二重計上防止規則が未確定。 | **不足**（PR #208 監査済）。契約主体の主キー・一意制約・親書戻し失敗時の再開手順が未定義。 |
| **3. 物件照合・登録・紐付け**<br>`Properties` | 同一 `CustomerId` の物件候補を住所正規化・建物名・竣工年で照合。同一物件なら既存 `PropertyId` 再利用、新築/建替え・曖昧候補は人手確認。新規工事作成前に `Opportunities.Property`＋`PropertyCode` を両方一致させる。 | **人**（担当営業・物件責任者が既存選択または登録・商談へ設定）。入力設計が想定する「契約成立時の物件自動冪等作成フロー」は**設計のみ（未実装）**。 | **定義済**（12 列、8/20 索引、`PropertyId` 一意・必須、住所・建物列は PR #204 で追加済）。**契約/商談の冪等キー列は未定義**。 | **一部実行可**（商談→工事前の物件検証ゲート `PROPERTY_REQUIRED` / `PROPERTY_NOT_FOUND` / `PROPERTY_CUSTOMER_MISMATCH` は実行可。住所候補照合・自動作成フローは未実装） | 存在（`/Lists/List`、30 件）。`PropertyId` 必須・索引・一意、`Customer`/`CustomerCode` 整合済。PR #204 追加の住所 4 列・`BuiltAgeBand` 等の実機有無はフルダンプ未確認。 | **新規 `WorkHistory` 作成の必須ゲート（PO 承認 Item #69）**: `Opportunities.Property` と `PropertyCode` が実在する同一 `Properties.PropertyId` を指し、顧客も一致しない限り作成停止。過去工事の物件空欄は後方互換維持。 | **一部不足**（PR #208 監査済）。`Properties` に契約/商談キー列がなく、物件作成〜商談書戻し間の失敗時に機械的な既存行再発見ができない。 |
| **4. 工事履歴作成・工程更新**<br>`WorkHistory` | ① 商談が `Phase='7.契約' AND Outcome='成約'`（対象 4 区分・`WorkId` 空・物件検証通過）で `WorkHistory` を 1 件作成し `Opportunities.WorkId` へ書戻し（双方向リンク）。<br>② 着工後は 8 段階の `WorkStatus`（`図面確定`→…→`引き渡し`）と日付（`StartDate`/`CompletedOn`）を更新。 | ① 作成・書戻し: **Power Automate Flow-A（自動）/ Flow-B（手動）→ Flow-Core**（設計のみ・未配備）。Canvas v0.1 は二重作成防止のため非実装。<br>② 工程更新: **人**（工事/設計担当・SharePoint標準リスト）。 | **定義済**（30 列、**19/20 索引**、計算列 `CompletionFiscalYear` は非索引、`WorkId` 一意・必須、`Opportunity`/`OpportunityCode`・Person 3 列・`Source='Opportunity転記(廃棄)'` 同期済）。 | **実行可**（`tools/opp_to_work` で L1–L5 排他ロック・fencing・G1–G5・412 リトライ・C4 復旧・2 段階スイープ・ロールバック・ごみ箱復元を全 36 テスト＋本 PR ライフサイクルテストで検証） | 存在（`/Lists/List1`、30 件）。`WorkId`/`Customer`/`Property` 基本列あり。**`Opportunity` 参照列欠落**（`OpportunityCode`・8 段階・Person 列・総索引数は要フルダンプ）。**Power Automate フロー 0 件**。 | ・`Phase='7.契約' AND Outcome='成約'`<br>・`WorkCategory` が対象 4 値（`小口工事(100万円未満)` は除外、空/未知は fail-closed）<br>・`WorkId` 未設定<br>・顧客＋確認済み物件ゲート通過<br>・`契約解除` 変更時に既存工事を自動削除・自動変更しない<br>・進行済み/編集済み工事のロールバック拒否 | **商談→工事は具体設計・オフライン検証済**: 3 層キー（`Opportunities.WorkId` / `WorkHistory.OpportunityCode` / `WorkId`＋`RunId`）、ETag `IF-MATCH`＋`WorkCreationLock`/`LockToken` +1 fencing、412 分岐（通常競合リトライ N=3 / `WRITE_OBSOLETE` / `LOCK_FENCED`）、重複有効一致時 fail-closed（`DUPLICATE_WORKID`）、C4 書戻し復旧、2 段階スイープ（Flow-C）。**実機動作は未確認**。 |
| **5. アフター管理・有償発展**<br>`AfterService` | 引渡し後の定期点検・不具合・クレーム・保証請求を 1 受付 = 1 リスト項目で登録。`Property`/`PropertyCode` 必須、該当時は `RelatedWork`/`RelatedWorkCode` で工事と接続。有償修繕へ発展時は `IsBillable='有償発展'` とし、別 `WorkHistory` を作成して `RelatedWork` で紐付け（金額二重計上禁止）。 | **人**（アフター/営業担当・SharePoint標準リスト）。sandbox トップナビ・CRM メニューから導線設置済（PR #202）。Canvas v0.1 対象外。自動起票フローは未設計。 | **定義済**（19 列、10/20 索引、`AfterServiceId` 一意・必須、`RelatedWork`/`RelatedWorkCode`・`AssignedToPerson` 反映済、標準 3 ビュー＋ボード書式定義済） | **本 PR でオフライン受入テスト追加**（契約検証・6 リスト参照整合・有償発展 `WorkHistory` 連携・負の対照）。既存 `tools/opp_to_work/store.py` 自体は 5 リスト固定のまま。 | 存在（`/Lists/AfterService`、10 件、3 ビュー）。`AfterServiceId`/`CustomerCode`/`PropertyCode`/`RelatedWorkCode` あり。**`RelatedWork` 参照列・`AssignedToPerson` が欠落**（Item #75・PR #206 確認済）。 | `AfterServiceId` 形式 `^AS-[0-9]{4,}$`。`CustomerCode`/`PropertyCode` 必須。有償小口は `WorkHistory`（`WorkClass='小口'`）が正本であり、`AfterService` に会計金額を持たない。状態更新でリスト項目を複製しない。 | **不足**（PR #208 監査済）。`AfterServiceId` 一意制約はあるが、受付起点ごとの安定イベントキー・再送と別受付の区別・親書戻し失敗時の再開手順が未定義。 |

---

## 3. マージ済み成果物の突合と確認されたドリフト

### 3.1 成果物別の到達点（`origin/main` `3d46fb5`）

| 成果物 | 代表 PR / ファイル | 現状分類 | 意図パスに対する評価 |
|---|---|---|---|
| **Canvas CRM v0.1 ブループリント** | PR #211 [`CANVAS_CRM_V01_IMPLEMENTATION_BLUEPRINT.md`](../powerapps/CANVAS_CRM_V01_IMPLEMENTATION_BLUEPRINT.md) | 設計のみ（docs-only） | `CustomersV1 -> Properties -> WorkHistory` の**参照表示のみ**。`Opportunities`・`AfterService`・書込・フロー起動を明示除外し、成約→工事作成は Flow-Core へ委譲。実機アプリ 0 件（Item #75）。 |
| **Power Automate 実装設計** | PR #200 [`opportunity_to_work_power_automate_design.md`](opportunity_to_work_power_automate_design.md) | 設計のみ（docs-only） | Flow-Core / Flow-A / Flow-B / Flow-C の 4 フロー構成、REST ワイヤ名衝突表、L1–L5、412 分岐、2 段階スイープ、PII ガードを定義。実機フロー 0 件（Item #75）、§10 実機確認項目は全件未確認。 |
| **合成データ遷移ハーネス** | PR #195 / #201 / #204 / #205 / #217 [`tools/opp_to_work/`](../../tools/opp_to_work/README.md) | **オフライン実行可**（41 テスト〔コア 36 + 受入 5〕+ 5 シナリオ PASS） | `Opportunities -> WorkHistory` のオフライン動作を高密度に検証。PA 設計（#200）との文書ドリフトは `transition.py` 正本基準で整合済み（`integrity.py` の CAML 定数のみ別コード PR 待ち）。`store.py` 自体は 5 リスト固定（`AfterService` は隔離受入テストで補完）。 |
| **ライフサイクル冪等性監査** | PR #208 [`lifecycle_idempotency_audit.md`](lifecycle_idempotency_audit.md) | 監査済（docs-only） | `Contracts`・`Properties`・`AfterService`・移行再開の冪等性不足を明文化。追補設計（LOW）は未着手。 |
| **スコープ付きプロビジョニング** | PR #207 / #216 [`tools/provision/`](../../tools/provision/provision.py)、PR #214 [`SANDBOX_SCOPED_PROVISIONING_STAGE_PLAN_20261203.md`](../verify/SANDBOX_SCOPED_PROVISIONING_STAGE_PLAN_20261203.md) | **オフライン計画/テスト済**（実機未実行） | `--lists` / `-Lists` 許可リストと `scope.dependencyListTitles` 解決（`/Lists/V1`, `/Lists/List`, `/Lists/List1` 対応）は `main` へマージ済み。ただし実機適用は未実施で、`Opportunities` 非追加専用ドリフト修復は別手順が必要。 |
| **AfterService スキーマ・ビュー・導線** | PR #199 / #202 / #204 / #206 / #209 | スキーマ/ビュー定義済・sandbox 導線済 | リポジトリ正本と sandbox 導線は整備済みだが、sandbox 実機に `RelatedWork` 参照列と `AssignedToPerson` が未適用。 |

### 3.2 突合で検出した具体的な文書・コード間ドリフト

1. **PA 設計書（#200）§9 の旧注記残存 → 解消済（docs-only 整合）**: [`opportunity_to_work_power_automate_design.md`](opportunity_to_work_power_automate_design.md) §9（および [`opportunity_to_work_transition.md`](opportunity_to_work_transition.md) §5・[`lifecycle_idempotency_audit.md`](lifecycle_idempotency_audit.md)）の PR #205 以前の旧注記を更新し、`transition.py` が L3・G3・G5 すべてで fail-closed（`DUPLICATE_WORKID`）実装済みであることを明記した。
2. **`tools/opp_to_work/transition.py` と PA 設計書（#200）間の 4 差分 → 文書側を `transition.py` 正本へ整合済（コード非変更）**:
   - **L3 の検証順序**: `_run_with_atomic_lock`（`transition.py` 765–788 行）は `_validate_customer_and_property` を既存行検索 `_find_work_by_opportunity` より**先**に実行する（`test_existing_propertyless_work_history_is_not_automatically_corrected` 準拠）。PA 設計 §3.3・§4.2 L3・`transition.md` §7.1 L3・`test_plan.md` D6 をこの正本順序へ整合し、旧環境互換 `_run_fallback_g1_g5`（G3→G4 順）との差異も明記した（P5/P6 の片方欠損=`PROPERTY_REQUIRED`・不一致=`PROPERTY_NOT_FOUND` も整合）。
   - **L3a / L4 コミット直前の再検証順序**: `transition.py` L4 ループ（1004–1194 行）は `WorkId` 非null 判定 → `LockToken`/保持者 fencing → ライフサイクル再検証 → 対象 `WorkHistory` 単一行再取得の順に評価し、`OpportunityCode` 全件再検索は行わない（C3d/C3j の fencing・`WRITE_OBSOLETE` 処理保護のため、①② より前に複数一致チェックを置かない）。PA 設計 §4.2 L3a・L4 および `transition.md` §7.1 L4 をこの正本挙動へ整合した（PA の §5.2 `WorkId` 衝突リトライ時のみ L3a で `OpportunityCode` 再確認を推奨）。
   - **`DUPLICATE_WORKID` 監査ログ粒度**: `transition.py`（438–447 / 585–594 / 788–800 行）および `test_plan.md` C3b/C3k に合わせ、PA 設計 §4.2 L3・§6.1 F8 を **集約 1 件の `ActivityLogs`**（`ActiveMatches=<N> ManualReconciliationRequired`、PII なし）＋ PA 実行履歴 Compose での候補 ID 保持へ整合した。
   - **`PROPERTY_CUSTOMER_MISMATCH` の `ActivityType`**: `transition.py`（149–154 行）に合わせ、PA 設計 §3.3・§6.1 F2/F3・§6.4・`transition.md` §6/§8・`test_plan.md` D2/D3 を `PROPERTY_REQUIRED` / `PROPERTY_NOT_FOUND`（および legacy `PROPERTY_EMPTY`）=`PropertyIssue`、`PROPERTY_CUSTOMER_MISMATCH`=`その他` へ整合した。なお [`integrity.py`](../../tools/opp_to_work/integrity.py)（37–42 行）の `PROPERTY_NOT_FOUND_VIEW_CAML` は `PROPERTY_NOT_FOUND` 単独フィルタのままのため、[`opportunity_to_work_transition.md`](opportunity_to_work_transition.md) §8.1 の `OR(PROPERTY_REQUIRED, PROPERTY_NOT_FOUND)` への追従は**別コード PR** として残す。
3. **監視ビューの `lists.json` 未登録（残存・別 HIGH スキーマ PR 必須）**: PA 設計 §7.1 S7 / §7.4 および [`opportunity_work_linkage.md`](../ui/opportunity_work_linkage.md) §2 が日次監視の前提とする `Opportunities`「成約済み(工事未作成)」ビューと、`ActivityLogs`「要物件確認」ビュー（現在 `ActivityLogs.views` は 0 件）は、`provisioning/schema/lists.json` にまだ含まれておらず、別途 **HIGH スキーマ PR**（PO 承認必須）が必要。
4. **段階適用計画（#214）の PR ステータス残存**: [`SANDBOX_SCOPED_PROVISIONING_STAGE_PLAN_20261203.md`](../verify/SANDBOX_SCOPED_PROVISIONING_STAGE_PLAN_20261203.md) §4.2 は PR #207 を OPEN・`dependencyOnlyLists` 解決ブロッカーありと記しているが、現行 `main`（`3d46fb5`）では PR #207（`25082f3`）および PR #216（`3171a18`、`scope.dependencyListTitles` 実装）が既にマージ済みである。
5. **列書式 JSON のリスト URL 前提と実機パスの差**: [`provisioning/views/column_formatting/`](../../provisioning/views/column_formatting/Properties.PropertyId.column.json) は `/Lists/Properties/`・`/Lists/WorkHistory/` を前提としているが、sandbox 実機（Item #75）の URL パスは `/Lists/V1`・`/Lists/List`・`/Lists/List1` であり、実機適用時には URL パス整合確認が要る。

---

## 4. 受入ギャップと本 PR での補完内容

既存 `tools/opp_to_work/sandbox_acceptance.py`（A0–A4）は既存合成商談から `WorkHistory` までの遷移のみを検査し、**新規商談起票 → 物件ゲート停止 → 物件登録・紐付け → 成約遷移・冪等再実行 → 工事引渡し・ロールバック保護 → アフター管理起票（無償・有償発展）** を通すオフライン受入テストが存在しなかった。

本 PR では Excel 作業と完全に隔離した [`tools/opp_to_work/tests/test_opportunity_lifecycle_acceptance.py`](../../tools/opp_to_work/tests/test_opportunity_lifecycle_acceptance.py) を追加し、非実環境・完全合成データで以下を自動検証する（`tools/opp_to_work/tests/test_opp_to_work.py` 経由で CI 両 OS 実行対象）。

- 新規商談作成〜フェーズ進行（`進行中` 非起動）〜物件未設定成約の `PROPERTY_REQUIRED` 停止〜物件作成・紐付け〜`Outcome='成約'` 遷移（`ContractStatus='本契約'`・双方向リンク・F1/F2 冪等再実行）〜`引き渡し` 進行後のロールバック拒否〜`AfterService` 起票（`無償` 点検および `有償発展` からの別 `WorkHistory` 連携）。
- 境界条件: 小口工事（`小口工事(100万円未満)`）の除外、`Outcome='失注'` 時の直前 `Phase` 保持、`Outcome='契約解除'` 時の既存 `WorkHistory` 非削除。
- `provisioning/sample/after_service.csv` を含む 6 リスト横断の契約検証（`tools/contract/contract.py::validate_item(..., strict_choices=True)`）・参照整合・負の対照（孤児物件、顧客不一致、有償発展時の `RelatedWorkCode` 欠損、ID 重複、PII 混入検知）。
- `provisioning/schema/lists.json` に対する本監査レポートの基準事実（`Contracts` 不在、`Properties` 冪等キー列不在、`WorkHistory` 19/20 索引、監視ビュー不在など）の自動整合検証。

---

## 5. 実機運用・自動フロー実装に向けた不足前提（ブロッカー一覧）

| 優先度 | 領域 | 不足している前提・完了条件 | 関連根拠 |
|---|---|---|---|
| **P0（最優先）** | **sandbox スキーマ実機追従** | ① 既存 5 リストの読取専用フル列ダンプ＋`schema_diff` 実行（特に `WorkHistory` の現在総索引数と 20 索引上限の余裕確認）。<br>② `Opportunities` 非追加専用ドリフト（`OpportunityId` の必須/索引/一意付与、`CustomerLookup -> Title` から `CustomerId -> CustomerId`＋`CustomerCode` への移行・既存 8 件バックフィル）の PO 承認手順確定。<br>③ PO 承認（`PO-APPROVED:`）後のスコープ付き段階適用（`Vendors` → `Properties` → `WorkHistory,Opportunities` → `AfterService` → `ActivityLogs` → `SubcontractAssignments`）。 | Item #75 [`powerapps_crm_inventory_20261203.md`](../../evidence/powerapps_crm_inventory_20261203.md)、PR #214 / #216 |
| **P1（設計追補・LOW / 監視ビュー HIGH）** | **契約・物件・アフターの冪等性設計** | ① `Contracts` を独立リスト化するか `WorkHistory` 契約列で当面運用するかの PO 決定（1 商談 : N 契約の可否・一意スコープ）。<br>② 物件作成〜商談紐付け間の冪等キー／権威ある対応表の設計。<br>③ `AfterService` 受付起点ごとの安定イベント ID と再送／別受付の判定規則。<br>④ 監視 2 ビュー（`成約済み(工事未作成)`・`要物件確認`）の別 **HIGH スキーマ PR**、および `integrity.py` の `PROPERTY_NOT_FOUND_VIEW_CAML` 追従（別コード PR）。（※§3.2 の文書 4 差分は `transition.py` 正本基準で解消済） | PR #208 [`lifecycle_idempotency_audit.md`](lifecycle_idempotency_audit.md)、PA 設計 #200 §7.4 |
| **P2（Power Platform・ガバナンス）** | **Power Automate / Canvas 構築前提** | ① Power Platform 環境方針（Default vs 開発環境）とソリューション管理方針の確定。<br>② サービスアカウント最小権限・接続参照・DLP ポリシー（`Send an HTTP request to SharePoint`・子フロー呼出可否）の確認。<br>③ PA 設計 §10 の sandbox 実機確認（トリガー JSON 形状、`Get changes`、`ETag`/412、REST 参照列書込名、`ActivityLogs.AssignedToId`、`WorkId` 衝突エラー応答形式）。<br>④ Canvas v0.1 の 500/2000 件超委任実測、Microsoft 365 標準ライセンス・共有権限・編集権限範囲の PO 確認。 | PA 設計 #200 §10、Canvas ブループリント #211、[`ROLE_USAGE_GUIDE.md`](../ops/ROLE_USAGE_GUIDE.md) §8 |
