# ルックアップ不整合 運用 Runbook

- **状態**: **docs-only・LOW**。Lookup/Code の不整合が起きたときの切り分け・修復・監査の手順。正本 [lookup_integrity_canonical_spec.md](lookup_integrity_canonical_spec.md)（以下「正本」）と [テスト計画](lookup_integrity_test_plan.md) に従う。
- **実施していないこと**: 本書の手順の実機実行、SharePoint 接続、スキーマ・権限変更。クエリ例は**読み取り専用**で、実機未検証（【未確認】）。
- **原則**: ①まず読む（READ ONLY）。書込前に現在値と期待値を記録する。②自動で「どれか 1 つ」を選ばない（複数該当・0 件は書かず手動解決）。③物理削除しない（取消状態にする）。④ログ・チケットには **ID とコードのみ**（氏名・金額・電話は書かない）。⑤書込は管理者（正本 §7）。本番（実顧客データ）への書込は PO 承認が必要。

## 1. 切り分け手順（不整合を見つけたとき）

| 手順 | 見ること | 判定 |
|---|---|---|
| 1 | **どのリストの、どの列の組か**。ID（`WorkId` 等）とコード名を控える（値は控えない） | 正本 §2 の表で Lookup 列・Code 列・必須区分・検証主体を確認 |
| 2 | **状態の分類**（正本 §5.2）: 一致／不一致／片方空／Lookup が指す先が無い（dangling） | 以降の分岐を決める |
| 3 | **先リストを Code で検索**（`<先キー> eq <Code>`）。0 件・1 件・2 件以上 | 1 件: 修復可能。0 件: 先が消えた／Code 誤り。2 件以上: 重複（unique 違反）→ 停止して §3.3 |
| 4 | **Lookup が指す先の業務キー**を取得（`$expand`）し、Code と比較 | 先の業務キーを**正**とする（先が取消・削除なら §3.4） |
| 5 | **原因の推定**（下表） | 修復後に再発防止を決める |
| 6 | **関連行の影響確認**: 親子の顧客一致（物件↔顧客、工事↔顧客）、Payments の `WorkCode` 結合、逆リンク（`Opportunities.WorkId`↔`WorkHistory.Opportunity`）、AfterService の `RelatedWork` | 親子不一致があれば先に顧客を確定 |
| 7 | **フロー実行中でないか**確認（WorkCreationLock／PaymentsCreationLock の保持・期限、`LockToken`）。保持中の商談は書かず期限後に再確認 | ロック保持中は手動修復と競合する |
| 8 | 補完済みの Payments 行（F1〜F5）は**金額・日付・状態を変えない**。Lookup/Code の修復のみ可（管理者） | 保護対象の誤上書き防止 |

**原因の目安**

| 症状 | 想定原因 | 再発防止 |
|---|---|---|
| Lookup だけ変わり Code が古い | UI で Lookup を手編集（標準機能は連動しない・正本 §3.4） | Code 列の編集不可運用、補助フロー（提案） |
| Code だけ変わり Lookup が古い | UI で Code を手編集、CSV 取込 | 同上 |
| 取消後に片方だけ残る | 逆リンク解除を 2 回に分けた／途中失敗 | 同一書込で両方空（正本 §5.3） |
| Lookup 空・Code 残存 | 先の行を削除した（dangling） | 物理削除禁止・削除前の被参照確認（正本 §6.3） |
| 同一 Code の先が 2 行 | 一意制約の外れ・移行重複 | 先リストの `unique` を実機で確認 |
| 物件の顧客≠工事の顧客 | 顧客を片方だけ変更 | 顧客変更は親→子の順に確定 |

## 2. 事前確認（修復の前に必ず）

1. 対象サイトが**意図した環境**（sandbox か本番か）であること。書込ツールは許可リスト外のサイトでは動かない設計（`site_guard`）。
2. **現状記録**: 対象行の現在値（Lookup Id・Code・ETag）を修復チケットに記録（ID・コードのみ）。バックアップは `docs/ops/BACKUP_STRATEGY.md`、ロールバックは `docs/ops/ROLLBACK_PROCEDURE_1130.md` を参照。
3. 先リストの Lookup の**関連項目削除動作（制限／連鎖）**を確認（【未確認】）。連鎖削除が有効なら物理削除で子が巻き込まれるため、物理削除は行わない。
4. ロック保持中でないこと（切り分け手順 7）。

## 3. 修復手順

**共通ルール**: 書込は**1 行 1 回の MERGE（`IF-MATCH` 付き）で Lookup と Code を同時に設定**する。412（行が変わった）なら再読取してやり直す。修復後は §4 のクエリで 0 件を確認し、チケットに「修復前後の ID・コード・件数」を記録する。

### 3.1 手動修復（管理者・少数件）

| 状態 | 手順 |
|---|---|
| Lookup の指す先の業務キー ≠ Code（先が実在・1 件） | **先の業務キーを正**として Code を更新（Lookup は変えない）。Code が正で Lookup が誤りと判断できる場合は、Code で先を検索して 1 件に特定できるときのみ Lookup を再マップ。迷う場合は PO |
| Lookup 設定・Code 空 | 先の業務キーを Code に補完 |
| Lookup 空・Code 設定 | Code で先を検索し **1 件に特定できる場合のみ** Lookup を補完。0 件・複数は手動解決（§3.3） |
| 両方空で必須列 | 業務確認のうえ設定（作成途中なら完了させる） |

### 3.2 自動修復（補助フロー・一括）

- 【提案・未実装】Lookup→Code の同期補助フローは別 PR（正本 §5・D6）。実装されるまで**自動修復は存在しない**。
- 件数が多い一括修復は「ドライラン（読み取りのみで差分一覧）→ PO レビュー→実行」の順。一括の再マップは管理者のみ（正本 §7）。冪等（再実行で差分 0）であること。
- 自動修復の対象は「Code→Lookup が 1 件に特定でき、親子の顧客一致にも反しない」ものに限る。複数該当・0 件・親子不一致は自動で触らない。

### 3.3 手動解決キュー（停止した場合）

複数該当・0 件・親子不一致・ロック保持・補完済み行が絡む場合は、**書かずに停止**してキューへ（保存先は H3 で設計中・ギャップマトリクス §3「手動解決キュー」）。載せる項目: リスト名・行の ID・コード名（`LOOKUP_CODE_MISMATCH` 等）・理由（`ONE_SIDED` / `DUPLICATE_TARGET` / `DANGLING` / `PARENT_MISMATCH`）・検出日。**値は載せない**。

### 3.4 dangling reference（先が削除・取消済み）

| 先の状態 | 対応 |
|---|---|
| 先が**取消状態**（行は存在） | Lookup と Code を維持するのが原則（履歴の整合）。取消された親を指す子の扱い（取消か付け替えか）は PO 判断。AfterService の派生工事取消は ギャップマトリクス §3.1.1 に従い Lookup と Code を**同時に空**にする |
| 先が**物理削除**され Code だけ残る | Code で先を検索。同じ Code の行が再作成されていれば再マップ。無ければ Code を残したまま「参照切れ」として手動解決（子は削除しない） |
| 付け替え（別の親へ） | 親子の顧客一致を確認し、Lookup と Code を**同時に**新しい親へ。Payments は `WorkCode` の結合を維持 |

## 4. 監査クエリ（読み取り専用・本番でも実行可）

**前提**: 書込・列変更を含まない読み取りのみ。`tools/contract/contract.py` の `$select`/`$expand` 方式（Lookup を展開して先の業務キーを取得）を使う。Lookup のフラット値（整数 Id）と展開値（`{Id, <業務キー>}`）を取り違えない。**以下は雛形で、実機未検証（【未確認】）**。

| ID | 目的 | クエリ（雛形） | 期待 |
|---|---|---|---|
| Q1 | Lookup と Code の不一致 | 対象リストを `$select=Id,<Code>,<Lookup>/Id,<Lookup>/<先キー>&$expand=<Lookup>` で取得し、クライアント側で `<Lookup>/<先キー> != <Code>` を抽出（SharePoint は列同士の比較をサーバー側でできない）。対象は正本 §2 の 15 組 | 0 件 |
| Q2 | 片方空 | Lookup が null かつ Code が非空 ／ Lookup が非 null かつ Code が空（CAML: `IsNull`／`IsNotNull` の組合せ）。AfterService の「Lookup 未補完」は別集計 | 0 件（AfterService の Lookup 未補完は一覧のみ） |
| Q3 | dangling | Q2 の「Lookup null・Code 非空」のうち、Code で先リストを検索して 0 件のもの | 0 件 |
| Q4 | 親子の顧客不一致 | 物件の `CustomerCode` ≠ その物件を持つ工事の `CustomerCode`。`Payments.CustomerCode` ≠ `WorkHistory(WorkCode).CustomerCode`。ActivityLogs の顧客 ≠ 工事の顧客 | 0 件 |
| Q5 | 先リストの重複キー | CustomersV1／Properties／WorkHistory／Opportunities／Vendors の業務キーでグループ化し件数 > 1 | 0 件 |
| Q6 | 逆リンク不一致 | `Opportunities.WorkId` が指す工事の `Opportunity` が当該商談でない。`WorkHistory.Opportunity` が設定済みなのに商談の `WorkId` が空（途中失敗の痕跡） | 0 件 |
| Q7 | 同一商談の工事／Payments 重複 | `WorkHistory.OpportunityCode` ごとの件数 > 1。`Payments.OpportunityCode` + `PaymentType`（自動生成行）ごとの件数 > 1（`GenerationId` 混在含む） | 0 件（世代混在は `GENERATION_OVERLAP` を参照） |
| Q8 | 有償発展の工事リンク欠落 | `AfterService.IsBillable='有償発展'` かつ `RelatedWork`／`RelatedWorkCode` が空 | 0 件 |
| Q9 | 期限切れのままのロック | `Opportunities.WorkCreationLock`／`PaymentsCreationLock` が非空で期限超過 | 0 件（残っていれば日次救済の対象。Lookup 修復と競合するため先に確認） |

- **頻度**: 日次（ギャップマトリクス §3 の日次救済の後）。手動修復の直後は該当行のみ即時。
- **規模**: 現行 sandbox は各リスト 30 件程度。本番規模ではページング（`$top` と `__next`）が必要で、リストビューのしきい値（5,000）に注意。Code 列は索引付きで絞り込みに使える（`Eq`）。
- **記録**: 件数・実行日時・クエリ ID のみ残す。**値は残さない**。0 件以外は、`LOOKUP_CODE_MISMATCH` が choices に追加されるまでチケットで管理し（正本 G2・D1）、追加後は ActivityLogs に ID・コードのみ記録する。

## 5. 修復後の確認

1. 該当する Q1〜Q9 が 0 件。
2. 修復行の Lookup・Code が先の業務キーと一致。ETag が更新されている。
3. 関連する Payments の合計・件数（`WorkCode` 結合）が変わっていない（金額・日付は修復で触れない）。
4. チケットに「リスト名／ID／コード名／修復前後の件数／実施者／日時」を記録（値なし）。
5. 同一原因が繰り返す場合は再発防止（Code 編集不可運用・補助フロー・先の削除禁止）を PO に提案。

## 6. エスカレーション

| 状況 | 連絡先 |
|---|---|
| 複数該当・0 件・親子不一致・補完済み行が絡む | PO（`docs/ops/ESCALATION_MATRIX.md`） |
| 本番の実データへの書込が必要 | PO の事前承認（本書は本番書込を許可しない） |
| 一括修復（件数が多い） | PO レビュー後、管理者が実行 |
| 先リストの削除・列構造の変更が必要 | HIGH ゲート（別 PR。本書の範囲外） |
