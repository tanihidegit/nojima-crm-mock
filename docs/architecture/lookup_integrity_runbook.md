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

## 4. 監査クエリ（読み取り専用・SharePoint 検証環境で実機確認予定）

**共通前提**: 書込・列変更を含まない読み取りのみ。列名は最新 `origin/main` の `provisioning/schema/lists.json`（確認時 `25c1e36`）の内部名に合わせる。スキーマ上の全 Lookup/Code 対は Properties.`Customer`/`CustomerCode`、WorkHistory.`Customer`/`CustomerCode`・`Property`/`PropertyCode`・`Opportunity`/`OpportunityCode`、Opportunities.`CustomerId`/`CustomerCode`・`Property`/`PropertyCode`、AfterService.`Customer`/`CustomerCode`・`Property`/`PropertyCode`・`RelatedWork`/`RelatedWorkCode`、SubcontractAssignments.`Property`/`PropertyCode`・`Work`/`WorkCode`・`Vendor`/`VendorCode`、Payments.`WorkId`/`WorkCode`・`CustomerId`/`CustomerCode`・`Opportunity`/`OpportunityCode`（15 組）。Code なし Lookup は ActivityLogs.`CustomerId` / `WorkId` と Opportunities.`WorkId`。Payments の工事 Lookup は `WorkId`、Code は `WorkCode`（`Work` Lookup は存在しない）。Properties の業務キーは `PropertyId`（`PropertyCode` は存在しない）。WorkHistory のキーは `WorkId` で `PropertyCode` は存在する。Opportunities には `WorkId` Lookup、`PropertyCode`、`CustomerCode` があり、`WorkCode` は存在しない。Payments.Source の自動生成 choice は `Opportunity自動`。以下の URL は `https://{tenant}.sharepoint.com/sites/{site}/_api/web/lists/getByTitle('{DisplayTitle}')/items` をベースとし、`{tenant}`・`{site}` は対象テナント／サイトに置換する。`{DisplayTitle}` は `lists.json` のリスト `name` を使う。実際の GET は URL の `$select`・`$expand`・`$filter` を URL エンコードする（例は読みやすさのため未エンコード）。Lookup を展開して先の業務キーを取得し、フラット値（整数 Id）と展開値（`{Id, <業務キー>}`）を取り違えない。REST の `$filter` は列間比較に使えないため、Lookup/Code や親子リストの横断比較は各リストから取得後に loader・Power Automate（フロー実装は別 PR）・Excel Power Query（PR #226 と連携）で結合する。SharePoint 単体にリスト間 JOIN はない。本節はスキーマ内部名との整合までを記述し、REST/CAML の実機での実行確認は SharePoint 検証環境で別途行う（Antigravity 復帰後）。実機未検証（【未確認】）。

### REST/CAML と結果判定

各例の `$select` は Lookup Id（`<列>/Id`）と Code／先業務キーを併記する。CAML は完全な `<View>` 形式とし、複数リスト集計は Q ごとに示したキーで Code または参照先キーを結合する。CAML の結果も列間比較・集計は取得後に行う。

#### Q1 — Lookup-Code 整合性

- **REST GET**: `https://{tenant}.sharepoint.com/sites/{site}/_api/web/lists/getByTitle('入金管理')/items?$select=Id,WorkCode,WorkId/Id,WorkId/WorkId&$expand=WorkId`。Code を持つ各 Lookup/Code 組（正本 §2）に同型の取得を行う。Payments の Lookup 内部名は `WorkId`、展開した WorkHistory の業務キーも `WorkId`。
- **CAML**: `<View><Query></Query><ViewFields><FieldRef Name='ID'/><FieldRef Name='WorkCode'/><FieldRef Name='WorkId' LookupId='TRUE'/></ViewFields></View>`。各組について実スキーマの Code と Lookup の FieldRef に置換し、先リストを Lookup Id で取得して突合する。
- **複数リスト集計**: WorkHistory の `ID,WorkId` を取得して Payments.WorkId の Lookup Id と `WorkHistory.ID` を結び、Payments の `WorkCode` と結合先の `WorkHistory.WorkId` を比較。残りの組も先リストの項目 Id と業務キーを loader または Power Query で結合。Power Automate 集計は別 PR。
- **期待／判定**: 全対象組の「Lookup 先業務キー = 同一行 Code」が成立し差分 0 件で PASS。1 件以上の差分は FAIL、`LOOKUP_CODE_MISMATCH` として ActivityLogs への記録案をチケット化（choices 追加状況は正本 §3.2 に従い、現状で未定義なら ActivityLogs への書込はしない）。
- **権限**: 管理者（全監査組の読み取りロール）。

#### Q2 — Lookup と Code の片方空

- **REST GET**: `https://{tenant}.sharepoint.com/sites/{site}/_api/web/lists/getByTitle('入金管理')/items?$select=Id,WorkCode,WorkId/Id,WorkId/WorkId&$expand=WorkId`。Lookup を持つ各対象リストで同様に取得し、Lookup が null と Code 非空、または Lookup 非 null と Code 空を抽出する。サーバー絞り込み例（Code 側）: `&$filter=WorkCode ne null and WorkCode ne ''`。Lookup 側 null 判定は取得後に行う。
- **CAML**: `<View><Query><Where><Or><And><IsNull><FieldRef Name='WorkId' LookupId='TRUE'/></IsNull><And><IsNotNull><FieldRef Name='WorkCode'/></IsNotNull><Neq><FieldRef Name='WorkCode'/><Value Type='Text'></Value></Neq></And></And><And><IsNotNull><FieldRef Name='WorkId' LookupId='TRUE'/></IsNotNull><Or><IsNull><FieldRef Name='WorkCode'/></IsNull><Eq><FieldRef Name='WorkCode'/><Value Type='Text'></Value></Eq></Or></And></Or></Where></Query><ViewFields><FieldRef Name='ID'/><FieldRef Name='WorkCode'/><FieldRef Name='WorkId' LookupId='TRUE'/></ViewFields></View>`。Code の空文字／null は両方検査する。
- **複数リスト集計**: 片方空は同一リスト内で判定。AfterService は仕様上 Code 設定・Lookup 空を許容するため、別一覧として Power Query 等で集計し「Lookup 未補完」と分類する。Power Automate 集計は別 PR。
- **期待／判定**: 不許可の片方空が 0 件で PASS。許可列以外で発生すれば FAIL。AfterService の Lookup 未補完は監査一覧に分け、単独では FAIL にしない。
- **権限**: 管理者（監査ロールは対象リストの読み取り権限がある範囲のみ）。

#### Q3 — Lookup 空・Code 残存の参照切れ候補

- **REST GET**: `https://{tenant}.sharepoint.com/sites/{site}/_api/web/lists/getByTitle('入金管理')/items?$select=Id,WorkCode,WorkId/Id,WorkId/WorkId&$expand=WorkId&$filter=WorkCode ne null and WorkCode ne ''`。結果から `WorkId` が null の行を候補化し、先リストで Code 検索する。
- **CAML**: `<View><Query><Where><And><IsNull><FieldRef Name='WorkId' LookupId='TRUE'/></IsNull><And><IsNotNull><FieldRef Name='WorkCode'/></IsNotNull><Neq><FieldRef Name='WorkCode'/><Value Type='Text'></Value></Neq></And></And></Where></Query><ViewFields><FieldRef Name='ID'/><FieldRef Name='WorkCode'/><FieldRef Name='WorkId' LookupId='TRUE'/></ViewFields></View>`。
- **複数リスト集計**: 候補 Code を WorkHistory の `WorkId` に照合し、0 件のみを dangling 確定、1 件は再マップ候補、複数は重複として分類する。loader／Excel Power Query で anti-join、Power Automate は別 PR。
- **期待／判定**: dangling 確定 0 件で PASS。1 件以上は FAIL として手動解決キューへ（Lookup が空で Code が残るだけでは先の物理削除を断定しない）。
- **権限**: 管理者。

#### Q4 — 親子の顧客一致

- **REST GET**: `https://{tenant}.sharepoint.com/sites/{site}/_api/web/lists/getByTitle('工事履歴')/items?$select=Id,WorkId,CustomerCode,Customer/Id,Customer/CustomerId,PropertyCode,Property/Id,Property/PropertyId&$expand=Customer,Property`。Properties は `https://{tenant}.sharepoint.com/sites/{site}/_api/web/lists/getByTitle('物件')/items?$select=Id,PropertyId,Customer/Id,Customer/Title,CustomerCode&$expand=Customer`、CustomersV1 は `https://{tenant}.sharepoint.com/sites/{site}/_api/web/lists/getByTitle('顧客V1(検証用)')/items?$select=Id,CustomerId,Title` で取得する。Payments は `?$select=Id,WorkCode,CustomerCode,WorkId/Id,WorkId/WorkId&$expand=WorkId`、ActivityLogs は `?$select=Id,CustomerId/Id,WorkId/Id&$expand=CustomerId,WorkId` で取得する。
- **CAML**: WorkHistory は `<View><Query></Query><ViewFields><FieldRef Name='ID'/><FieldRef Name='WorkId'/><FieldRef Name='CustomerCode'/><FieldRef Name='Customer' LookupId='TRUE'/><FieldRef Name='PropertyCode'/><FieldRef Name='Property' LookupId='TRUE'/></ViewFields></View>`。Properties は `<View><Query></Query><ViewFields><FieldRef Name='ID'/><FieldRef Name='PropertyId'/><FieldRef Name='Customer' LookupId='TRUE'/><FieldRef Name='CustomerCode'/></ViewFields></View>`、CustomersV1 は `<View><Query></Query><ViewFields><FieldRef Name='ID'/><FieldRef Name='CustomerId'/><FieldRef Name='Title'/></ViewFields></View>`。Payments は `ID,WorkCode,CustomerCode,WorkId`、ActivityLogs は `ID,CustomerId,WorkId` の FieldRef を指定する。
- **複数リスト集計**: WorkHistory.Customer.LookupId（REST の `Customer/Id`）を CustomersV1 の `Id` と結合し、(a) WorkHistory.CustomerCode と CustomersV1.CustomerId の文字列一致、(b) Lookup 参照先 ID の一致を両方確認する。同じ照合を Properties.Customer.LookupId / CustomerCode に対しても行う。さらに WorkHistory.PropertyCode = Properties.PropertyId で物件顧客と工事顧客を比較し、Payments.WorkCode = WorkHistory.WorkId で顧客コードを比較する。ActivityLogs は CustomerId と WorkId の各 Lookup Id を CustomersV1／WorkHistory の項目 ID に結び、活動顧客と工事の Customer Lookup 先 ID を比較する。loader／Power Query で各リストを結合し、Power Automate は別 PR。
- **期待／判定**: PASS は全 WorkHistory 行で Customer Lookup Id → CustomersV1.Id と WorkHistory.CustomerCode → CustomersV1.CustomerId が両方一致し、全 Properties 行でも同じ2条件が一致、他の親子比較も不一致 0 件。どれかに不一致があれば FAIL とし、`LOOKUP_CODE_MISMATCH` 件数を報告して手動確認へ回す。
- **権限**: 管理者または Properties・CustomersV1・WorkHistory・Payments・ActivityLogs の読み取り権限を持つ監査ロール。

#### Q5 — 先リストの業務キー重複

- **REST GET**: `https://{tenant}.sharepoint.com/sites/{site}/_api/web/lists/getByTitle('工事履歴')/items?$select=Id,WorkId`。CustomersV1/CustomerId、Properties/PropertyId、Opportunities/OpportunityId、Vendors/VendorId も各々取得する。
- **CAML**: `<View><Query></Query><ViewFields><FieldRef Name='ID'/><FieldRef Name='WorkId'/></ViewFields></View>`。各リストでは該当業務キーの FieldRef に置換。
- **複数リスト集計**: リストごとに業務キーで group by し count > 1 を抽出（リスト間で同じ値でも重複扱いしない）。loader／Power Query で集計、Power Automate は別 PR。
- **期待／判定**: 全リストで重複キー 0 件で PASS。1 件以上は FAIL、該当キーを記録せず ID のみで管理者が確認。
- **権限**: 管理者（監査ロールは全5リストの読み取りを要する）。

#### Q6 — 商談・工事の逆リンク

- **REST GET**: `https://{tenant}.sharepoint.com/sites/{site}/_api/web/lists/getByTitle('商談')/items?$select=Id,OpportunityId,WorkId/Id,WorkId/WorkId&$expand=WorkId`。WorkHistory は `?$select=Id,WorkId,Opportunity/Id,Opportunity/OpportunityId,OpportunityCode&$expand=Opportunity`。
- **CAML**: `<View><Query></Query><ViewFields><FieldRef Name='ID'/><FieldRef Name='OpportunityId'/><FieldRef Name='WorkId' LookupId='TRUE'/></ViewFields></View>`。WorkHistory 側は `ID,WorkId,Opportunity,OpportunityCode` を選択。
- **複数リスト集計**: Opportunities.WorkId の参照先項目 ID と WorkHistory.ID を結合し、WorkHistory.Opportunity の参照先 ID が現在の商談 ID と一致するか比較。逆に WorkHistory.Opportunity が設定済みで商談 WorkId 空のものを抽出する。loader／Power Query、Power Automate は別 PR。
- **期待／判定**: 設定済みの両向きリンクが相互一致し、工事側リンクのみの行が 0 件で PASS。それ以外は FAIL。
- **権限**: 管理者。`WorkId` 等の逆リンク変更はフローのみ。

#### Q7 — 商談単位の工事・自動生成 Payments 重複

- **REST GET**: `https://{tenant}.sharepoint.com/sites/{site}/_api/web/lists/getByTitle('工事履歴')/items?$select=Id,WorkId,OpportunityCode&$filter=OpportunityCode ne null and OpportunityCode ne ''`。Payments は `?$select=Id,OpportunityCode,PaymentType,GenerationId,Source,Opportunity/Id&$expand=Opportunity&$filter=Source eq 'Opportunity自動' and OpportunityCode ne null and OpportunityCode ne ''`。
- **CAML**: 工事側は `<View><Query><Where><IsNotNull><FieldRef Name='OpportunityCode'/></IsNotNull></Where></Query><ViewFields><FieldRef Name='ID'/><FieldRef Name='WorkId'/><FieldRef Name='OpportunityCode'/></ViewFields></View>`。Payments は `<View><Query><Where><And><Eq><FieldRef Name='Source'/><Value Type='Choice'>Opportunity自動</Value></Eq><And><IsNotNull><FieldRef Name='OpportunityCode'/></IsNotNull><Neq><FieldRef Name='OpportunityCode'/><Value Type='Text'></Value></Neq></And></And></Where></Query><ViewFields><FieldRef Name='ID'/><FieldRef Name='OpportunityCode'/><FieldRef Name='PaymentType'/><FieldRef Name='GenerationId'/><FieldRef Name='Source'/><FieldRef Name='Opportunity' LookupId='TRUE'/></ViewFields></View>`。Payments は schema の choice `Source='Opportunity自動'` で自動生成行を絞る。
- **複数リスト集計**: WorkHistory は OpportunityCode ごとに工事数を集計。Payments は `Source='Opportunity自動'` の行だけを対象に OpportunityCode + PaymentType で group by し count > 1 を抽出する（手動・過去取込は除外）。Opportunity Lookup が非空かつ OpportunityCode と対応すること、GenerationId が非空で同一商談・支払種別内に複数世代が混在しないことも確認する。Power Query／loader で集計し、フロー集計は別 PR。
- **期待／判定**: 同一商談の工事重複および自動生成 Payments 重複なしで PASS。重複または現行と旧 GenerationId の混在は FAIL とし `GENERATION_OVERLAP` 手順へ。
- **権限**: 管理者（Payments の予定・世代情報の監査読み取りロール）。

#### Q8 — 有償発展の工事リンク必須

- **REST GET**: `https://{tenant}.sharepoint.com/sites/{site}/_api/web/lists/getByTitle('アフター管理')/items?$select=Id,IsBillable,RelatedWorkCode,RelatedWork/Id,RelatedWork/WorkId&$expand=RelatedWork&$filter=IsBillable eq '有償発展'`。
- **CAML**: `<View><Query><Where><Eq><FieldRef Name='IsBillable'/><Value Type='Choice'>有償発展</Value></Eq></Where></Query><ViewFields><FieldRef Name='ID'/><FieldRef Name='IsBillable'/><FieldRef Name='RelatedWorkCode'/><FieldRef Name='RelatedWork' LookupId='TRUE'/></ViewFields></View>`。
- **複数リスト集計**: 該当行で RelatedWork または RelatedWorkCode が空かを判定し、両方設定済みなら RelatedWorkCode と WorkHistory.WorkId の一致も突合する。loader／Power Query、Power Automate は別 PR。
- **期待／判定**: 有償発展で両方設定済みかつ一致なら PASS。いずれか空・不一致は FAIL（取消済み状態との整合も確認）。
- **権限**: 管理者（監査ロールは AfterService と WorkHistory の読み取りが必要）。

#### Q9 — 期限切れロック

- **REST GET**: ロック両方とも Opportunities にある。`https://{tenant}.sharepoint.com/sites/{site}/_api/web/lists/getByTitle('商談')/items?$select=Id,OpportunityId,WorkCreationLock,LockToken,PaymentsCreationLock,PaymentsLockToken&$filter=WorkCreationLock ne null or PaymentsCreationLock ne null`。ロック値の形式を実機で確認し、期限は取得後に現在時刻と比較する。
- **CAML**: `<View><Query><Where><Or><IsNotNull><FieldRef Name='WorkCreationLock'/></IsNotNull><IsNotNull><FieldRef Name='PaymentsCreationLock'/></IsNotNull></Or></Where></Query><ViewFields><FieldRef Name='ID'/><FieldRef Name='OpportunityId'/><FieldRef Name='WorkCreationLock'/><FieldRef Name='LockToken'/><FieldRef Name='PaymentsCreationLock'/><FieldRef Name='PaymentsLockToken'/></ViewFields></View>`。どちらのロックも Opportunities の内部列。
- **複数リスト集計**: Q9 は Opportunities 内で両ロック期限を判定するため JOIN 不要。Power Query で対象行をまとめることはできる。自動解放フローは別 PR とし、本監査では書き込まない。
- **期待／判定**: 空でないロックがすべて有効期限内または既に解放され、期限切れ保持が 0 件で PASS。残存は FAIL として日次救済へ渡し、Lookup 修復より先に解決する。
- **権限**: 管理者（ロック情報の読み取りを許可された監査ロール）。

- **頻度**: 日次（ギャップマトリクス §3 の日次救済の後）。手動修復の直後は該当行のみ即時。
- **規模**: 現行 sandbox は各リスト 30 件程度。本番規模ではページング（`$top` と `__next`）が必要で、リストビューのしきい値（5,000）に注意。内部名・Lookup/Code の列構成は `provisioning/schema/lists.json` と整合。本節で保証するのは schema 整合までであり、REST/CAML の実行確認は SharePoint 検証環境で別途実施する（Antigravity 復帰後）。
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
