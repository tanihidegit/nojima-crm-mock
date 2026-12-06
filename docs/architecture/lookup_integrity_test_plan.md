# ルックアップ整合性 テスト計画

- **状態**: **docs-only・LOW**。正本仕様 [lookup_integrity_canonical_spec.md](lookup_integrity_canonical_spec.md)（以下「正本」）の保証を、どの層のどのテストで確認するかを定める。**本 PR ではテストコード・フィクスチャを追加しない**（【提案】のテストは別 PR）。
- **表記**: 【既存】= `main` にあるテスト／シナリオ。【提案】= 未実装のテスト案。【実機】= SharePoint 実機が必要（Antigravity 復帰後。本 PR では実施しない）。
- **実行**: オフラインは `python -I tools/ci/run_all_tests.py`（CI と同じ。`python -m pytest` でも可）。ネットワーク・資格情報は不要。

## 1. 層とテストの対応

| 正本の層 | 確認するもの | テスト層 | 場所 |
|---|---|---|---|
| スキーマ層 | Lookup/Code の対・必須・索引・unique | スキーマ自己検査【提案】、`schema_diff`【既存・構造のみ】 | `tools/schema_diff/tests/` |
| loader 層 | `ORPHAN_REFERENCE` / `CODE_MIRROR_MISMATCH` / 親子顧客一致 | 単体【既存＋提案】 | `tools/loader/tests/test_loader.py` |
| フロー層 | fencing・排他ロック・世代 | 設計シナリオ【既存 S-FC1〜S-FC10】、`tools/opp_to_work` 単体【既存】 | `docs/flows/opportunity_to_payments_test_plan.md`、`tools/opp_to_work/tests/` |
| 運用層 | F1〜F5 補完済み行保護、取消時の同時空化 | 設計シナリオ【既存 S-FC3 系・S3-06】 | 同上、`docs/e2e/crm_lifecycle_test_scenarios.md` |
| 監査層 | エラーコード記録・監査クエリ | 単体【提案】＋実機【実機】 | runbook §4 |

## 2. 単体テスト（loader / 整合性検証レベル）

### 2.1 既存テストで担保すべき項目の棚卸し

次の項目が `tools/loader/tests/test_loader.py`・`tools/opp_to_work/tests/`・`tools/dq/test_validate_seed.py` で検査されているかを実装 PR で確認し、未カバーなら 2.2 へ回す（本 PR では確認項目の定義のみ。カバー状況は断定しない）。

| ID | 確認項目 | 対応する現行コード |
|---|---|---|
| U-L1 | Properties / WorkHistory で `Customer` と `CustomerCode` が不一致のとき `CODE_MIRROR_MISMATCH` | loader |
| U-L2 | Payments で `CustomerId`／`WorkId` と `CustomerCode`／`WorkCode` が不一致のとき `CODE_MIRROR_MISMATCH` | loader |
| U-L3 | 存在しない親を指すとき `ORPHAN_REFERENCE` | loader |
| U-L4 | 物件の顧客≠工事の顧客で `PROPERTY_CUSTOMER_MISMATCH`、工事の顧客≠入金／ログの顧客で `WORK_CUSTOMER_MISMATCH` | loader |
| U-I1 | `*_CODE_MIRROR_MISMATCH`（Customer／Property／Opportunity）、`*_CODE_WITHOUT_LOOKUP`、`BIDIRECTIONAL_LINK_MISMATCH` | `integrity.py` |
| U-D1 | AfterService で Lookup が設定され Code と不一致のとき `CUSTOMER_LOOKUP_INVALID` / `PROPERTY_LOOKUP_INVALID` / `WORK_LOOKUP_INVALID` | `validate_seed.py` |

### 2.2 追加する単体テスト【提案】

| ID | ケース | 期待 | 正本 |
|---|---|---|---|
| U-N1 | 全 Lookup 列（`lists.json`）について、`<対象>Code` 相当の Text 列が同一リストにあること。例外（`ActivityLogs.CustomerId`/`WorkId`、`Opportunities.WorkId`）は許容リストで明示し、許容外の欠落で失敗 | 正本 §2 の表と `lists.json` の乖離をテストが検出（**ドキュメントのドリフト防止**） | §3.1 |
| U-N2 | 先リストの業務キー列（`CustomerId` 等）が `unique` かつ `indexed` | 全リストで成立 | §4 層1 |
| U-N3 | 正本 §2 のマトリクスの行数・必須区分が `lists.json` と一致（表を機械照合） | 一致 | §2 |
| U-L5 | 両方空（任意の Lookup）は検査エラーにならない | findings なし | §5.2 |
| U-L6 | Lookup 設定・Code 空 ／ Lookup 空・Code 設定（任意列）が不整合として検出される | 指定コードで finding | §5.2 |
| U-L7 | AfterService の `Customer` 空・`CustomerCode` 設定は不整合にならない（Lookup 未補完） | finding なし | §5.2 例外 |
| U-L8 | SubcontractAssignments・`Payments.Opportunity`・`WorkHistory.Opportunity` の Lookup/Code 不一致（現状 loader 対象外） | 現状は検出されないことを既知ギャップとして xfail で固定し、D4 実装時に有効化 | G4 |
| U-L9 | 先リストに同一 Code の行が 2 行あるデータで、どちらかを選ばず停止 | `DUPLICATE_ID`（loader 既存）で停止 | §6.2 |
| U-L10 | 出力に値（氏名・金額・電話）を含めず `(code, list, id)` のみ | 既存方針の回帰 | §3.2 |
| U-E1 | `ActivityLogs.ErrorCode` choices に正本 §3.2 の提案コードがまだ無いことを現状として記録（D1 実装時に反転） | 現状: 欠落を記録 | G2 |

テストは**合成データのみ**（`FICTION_MARKER`「架空」を含む）。実顧客名・実 ID は使わない。

## 3. フロー層 fencing テストとの整合（既存 S-FC1〜S-FC10）

fencing のシナリオ本体は `opportunity_to_payments_test_plan.md` が正本で、本書では重複して書かない。Lookup 整合の観点で、各 S-FC に**追加で確認する期待**だけを対応づける。

| 既存 | Lookup/Code 観点での追加期待 |
|---|---|
| S-FC1 / S-FC1b | A が作成した行も B が廃棄する行も、`WorkId`/`WorkCode`・`CustomerId`/`CustomerCode`・`Opportunity`/`OpportunityCode` が**同時に**設定されている。廃棄時に片方だけ変えない |
| S-FC2〜S-FC2g | 世代が混在しても、有効行の Lookup/Code は全行で商談の工事・顧客と一致（`PAYMENT_WORK_LINK_MISMATCH` が出ない） |
| S-FC3〜S-FC4b | **補完済み行（F1〜F5）の Lookup/Code は、保護対象行でも変更・空化されない**。先行世代の後片付けで Code だけ書き換える処理がない |
| S-FC5〜S-FC9 | 412・再取得の後も、再開した側は現在の `LockToken`/`PaymentsLockToken` を再検証してから Lookup を書く（古いトークンで上書きしない） |
| S-FC10 | `ErrorCode` choices の確認。`LOCK_FENCED` は choices にある（`lists.json` で確認）。**`LOOKUP_CODE_MISMATCH` は現行 choices に無い**（正本 G2）。S-FC10 の記述が後者を含む意図なら修正が必要（D7） |
| OPP2WORK の逆リンク | `Opportunities.WorkId` は WorkCreationLock 解放と同一 MERGE で設定。途中失敗で「工事はあるが商談の `WorkId` が空」のとき、`WorkHistory.OpportunityCode` で既存工事を再検索して冪等に完了できる（`opportunity_to_work_test_plan.md` の該当シナリオと照合） |

**新規シナリオ【提案】**（fencing とは別枠。番号は仮）:

| ID | シナリオ | 期待 |
|---|---|---|
| S-LC1 | AfterService 派生工事の取消で逆リンクを解除 | `RelatedWork` と `RelatedWorkCode` が**同一書込で両方空**。`IsBillable` が `有償発展` のまま残らない |
| S-LC2 | 取消前の整合性前提確認（ギャップマトリクス §3.1.1 手順 0）で、Lookup の指す工事 ≠ `RelatedWorkCode` | 取消を中断し手動解決へ。書込なし |
| S-LC3 | 補助フロー（提案）が Lookup 変更を受けて Code を同期。サービスアカウントの書込で再トリガーしない | 1 回で収束。無限ループなし |

## 4. SharePoint 実機での UI / API 整合テスト【実機・Antigravity 復帰後】

**前提**: sandbox サイトのみ。READ ONLY から始め、書込を伴う項目は PO 承認後（`site_guard` の許可リスト内）。本 PR では実施しない。結果は `evidence/` に記録する（値は含めない）。

| ID | 項目 | 期待 | 正本 |
|---|---|---|---|
| R-1 | UI で Lookup だけを変更（テスト行） | Code は連動しないことを確認（標準機能の限界を実測）。監査クエリで検出される | §3.4 |
| R-2 | UI で Code だけを変更 | Lookup は連動しない。検出される | §3.4 |
| R-3 | Code 列のフォーム読み取り専用化／列の権限制御が可能か | 可否を記録。不可なら補助フロー・監査で代替 | §7 |
| R-4 | REST: `$expand` で Lookup を展開し業務キーと Code を同時取得（`contract.py` の `$select`/`$expand`） | 同一行で比較できる。フラット値と展開値の違いを確認 | §3.3 |
| R-5 | CAML: Code の `Eq`（Text）と Lookup の `LookupId='TRUE'` の結果が同じ行集合 | 一致 | §3.3 |
| R-6 | 先リストの行を取消状態にしても Lookup が切れないこと。物理削除はテスト用に作成した行のみで、関連項目の削除動作（制限／連鎖）を確認 | 動作を記録（`lists.json` に表現が無いことも記録） | §6.3 |
| R-7 | schema_diff（実機 vs `lists.json`）で Lookup 先・必須・索引・unique が一致 | 差分なし／記録 | §3.1 |
| R-8 | 監査クエリ（runbook §4 Q1〜Q9）が sandbox で期待どおり 0 件 | 0 件。件数と実行時間を記録 | runbook |
| R-9 | F5（`Editor` がサービスアカウント以外）の判定 | 補完済み行が保護される | §4 層4 |

## 5. 異常パターン検出テスト

単体（オフライン・合成データ）で検出・停止を確認し、実機は R- で補完する。

| ID | パターン | 作り方（合成） | 期待（検出コード。提案名は正本 §3.2） | 書込 |
|---|---|---|---|---|
| X-1 | **dangling reference**（Lookup 先が存在しない） | 子の `Customer` が存在しない親キーを指す | `ORPHAN_REFERENCE`（loader）／`LOOKUP_DANGLING`（提案） | しない |
| X-2 | **dangling（Lookup 空・Code 残存）** | 親行の削除を模擬（Lookup 空・Code あり） | `LOOKUP_CODE_MISMATCH`（`ONE_SIDED`）。Code で再マップ候補が 1 件なら修復候補に列挙 | しない（検出のみ） |
| X-3 | **duplicate Code**（同一 Code の先が 2 行） | 先リストの `CustomerId` を重複させる | `DUPLICATE_ID`（loader）。自動で 1 つを選ばない | しない |
| X-4 | Lookup と Code が別の行を指す | `Customer`=C1001 / `CustomerCode`=C1002 | `CODE_MIRROR_MISMATCH` | しない |
| X-5 | 親子の顧客不一致 | 物件の顧客 C1001、工事の顧客 C1002 | `PROPERTY_CUSTOMER_MISMATCH` | しない |
| X-6 | 双方向リンク不一致 | 商談の `WorkId` が指す工事の `Opportunity` が別商談 | `BIDIRECTIONAL_LINK_MISMATCH` | しない |
| X-7 | 片方だけ空（Code のみ／Lookup のみ） | 任意の Lookup 列で一方を空に | 正本 §5.2 の判定どおり | しない |
| X-8 | 修復の冪等性 | 修復手順（シミュレーション）を 2 回実行 | 2 回目は差分 0・書込 0 | 初回のみ |
| X-9 | 取消後の片方残り | `RelatedWork` のみ空で `RelatedWorkCode` が残存 | `LOOKUP_CODE_MISMATCH`／`BILLABLE_MISSING_RELATED_WORK` | しない |

## 6. 未確認・要確認の事項

- **S-FC10 の記述（D7）**: `LOOKUP_CODE_MISMATCH` が choices にあるかを PR #231 の変更から再確認する。`main`（`c540b05`）の `lists.json` には**無い**。
- loader 対象外の組（G4）のテストは、実装（D4）まで xfail 固定。
- 実機項目（R-1〜R-9）はすべて【実機】で未実施。結果が出るまで正本の【未確認】は外さない。
