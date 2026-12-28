# ルックアップ紐づけ正本仕様（Lookup / Code 整合・二重入力防止）

- **状態**: **docs-only・LOW**。各 docs に分散していた Lookup/Code 冗長保持の設計意図・整合ルール・二重入力防止の技術保証を一本化する**正本仕様（案）**。Codex 独立レビュー待ち。
- **基準**: `origin/main` `c540b05`（PR #231 マージ後）。列の事実は `provisioning/schema/lists.json` を機械的に走査して確認した。
- **根拠となるオーナー確定（2026-12-06）**: 各ステージ間は**ルックアップ紐づけで連携し、二重入力なし**。関連 Issue: #60 / #124。
- **実施していないこと**: スキーマ・コード・実データ・資格情報・権限の変更、SharePoint への接続、フロー作成、マージ。`schema.json` / `lists.json` は変更しない。
- **姉妹文書**: テスト計画 [lookup_integrity_test_plan.md](lookup_integrity_test_plan.md)、運用手順 [lookup_integrity_runbook.md](lookup_integrity_runbook.md)。
- **表記**: 【現行】= `main` のコード・スキーマで確認済み。【提案】= 本書が新たに提案する決定事項（PO / HIGH ゲート通過までは正本ではない）。【未確認】= 実機（SharePoint）で未検証。

## 0. 先に読むべき既知のギャップ（レビュー依頼事項）

本書を書く過程で、依頼文の前提と現行 `main` が食い違う点を確認した。正本として誤解を固定しないよう冒頭に明記する。

| # | 事実（現行） | 本書の扱い |
|---|---|---|
| G1 | **すべての Lookup に Code 列があるわけではない**。Code 列を持たない Lookup が 3 本ある（`ActivityLogs.CustomerId` / `ActivityLogs.WorkId` / `Opportunities.WorkId`）。Lookup 全 18 本のうち 15 本が Lookup+Code の対 | §1 の原則を「**業務キーとして結合に使う Lookup には Code を併設**」に絞り、Code なしの 3 本は例外として §2 に明示。新たに Code を足すかは §8 の PO 判断 |
| G2 | **`LOOKUP_CODE_MISMATCH` は `ActivityLogs.ErrorCode` の choices に存在しない**（現行 17 個。`lists.json` で確認）。ギャップマトリクス §3.1.1 は「なし／H3 対象」としているが、`opportunity_to_payments_test_plan.md` の S-FC10 は「PR #231 で choices 追加済み」と読める記述になっている | `LOOKUP_CODE_MISMATCH` は**【提案】のエラーコード**として扱う。S-FC10 の記述は `LOCK_FENCED` のみが対象のはずで、`LOOKUP_CODE_MISMATCH` を含むかは**要確認**（テスト計画 §6 にも記載） |
| G3 | **現行実装が使うコード名は `LOOKUP_CODE_MISMATCH` ではない**。loader は `CODE_MIRROR_MISMATCH`、sandbox 整合性検証は `*_CODE_MIRROR_MISMATCH`（`CUSTOMER_` / `PROPERTY_` / `OPPORTUNITY_`）、DQ は `*_LOOKUP_INVALID` | §3.2 で現行コードと提案コードの対応表を示す。コード名の統一（改名か別名か）は §8 の PO 判断。**本 PR では実装を変えない** |
| G4 | **loader の Lookup↔Code 検証は 4 リスト・6 組に限られる**（Properties/WorkHistory の Customer・Property、Payments の CustomerId・WorkId。`tools/loader/loader.py`）。Opportunities / AfterService / SubcontractAssignments / `WorkHistory.Opportunity` / `Payments.Opportunity` は loader の対象外 | §2 の「検証主体」列で、組ごとに**どの層が見ているか**を示し、未検証の組を明確にする |
| G5 | `schema_diff` は**列の存在・型・必須・索引・Lookup 先**など構造の差分を見る。**Lookup と Code が対になっていること自体は検査しない** | §3.1 で「構造整合」と「値整合」を分離して記述。対の存在検査は【提案】 |
| G6 | `payment_management_design.md` は `WorkCode` を「必須」と読める記述だが、`lists.json` の `Payments.WorkCode` / `CustomerCode` は **required=false** | §2 は `lists.json` に従い「任意」と記載。必須化は HIGH スキーマ変更（別 PR）。設計書側の文言整合は §8 |

## 1. A-1. Lookup / Code 冗長保持の設計原則

**1.1 原則**

1. **業務キーとして結合に使う Lookup 列には、対応する Code 列（Text）を併設する**【現行】。Code は参照先の業務キー（`CustomerId` = `C1003`、`WorkId` = `W…`、`PropertyId`、`OpportunityId`、`VendorId`）を文字列で複製して保持する。
2. **結合の正本は Code、画面ナビの利便は Lookup**【現行・`payment_management_design.md` §3 と同方針】。Power Query／loader／フローの結合は不変テキストの Code を正本キーとし、Lookup は SharePoint UI の画面遷移・選択入力のために置く。Lookup の Id（SharePoint 項目 ID・整数）は環境間で一致しないため、結合キーにしない。
3. **Code 列の用途は 3 つ**: (a) loader・移行ツールの照合用（Lookup Id を持たない CSV でも突合できる）、(b) 画面表示用（Lookup 列は Lookup 先の 1 列しか出せず、ビュー内 Lookup 列に上限 12 がある）、(c) SharePoint CAML／REST の絞り込みの簡便化用（Code は `Text` なので `Eq` 一発。Lookup は `LookupId='TRUE'` と整数 Id を要し、環境差の影響を受ける）。
4. **Lookup と Code は常に一致する**。一致しない状態は不整合であり、書込まない（防止）／検出して手動解決へ回す（検知）。違反の記録名は §3.2 の対応表に従う。
5. **空値の扱い**: 両方空は正常（任意の紐づけが未設定）。**片方だけが空は不整合**。詳細は §5。
6. **二重入力の禁止**: 人が入力するのは「Lookup の選択」または「フローが埋める Code」のどちらか一方の起点だけにする。同じ情報を人が 2 箇所に手で入れる運用は採らない（§4・§5）。

**1.2 命名の揺れ（【現行】の事実・変更しない）**

Lookup 列名は `Customer`（Properties / WorkHistory / AfterService）、`CustomerId`（ActivityLogs / Opportunities / Payments）、`Property`、`Work`（SubcontractAssignments・`ActivityLogs.WorkId` は `WorkId`）などが混在する。対応する Code 列は `<対象>Code`。`Opportunities.WorkId` / `Payments.WorkId` のように Lookup 列名が `WorkId` でも、Code 列は `WorkCode` である。SharePoint 内部名の末尾 `Id`（例 `CustomerIdId`、`WorkIdId`）は REST の Lookup Id 側の名前で、`lists.json` の `internalName` とは別物。フロー設計では両者を混同しない。

## 2. A-2. 全リスト Lookup / Code マトリクス

`lists.json`（`origin/main` `c540b05`）から機械的に抽出。**必須** = Lookup 列の `required`、**Code 必須** = Code 列の `required`。**検証主体**は、その組の値一致を現行コードが見ているか（L=loader、I=sandbox 整合性検証 `tools/opp_to_work/integrity.py`、D=DQ `tools/dq/validate_seed.py`、F=PA フローの前提確認【設計のみ】、—=現行コードに検査なし）。

| リスト | Lookup 列 | 先リスト（先の列） | Code 列 | Lookup 必須 | Code 必須 | 検証主体 | 設計根拠 |
|---|---|---|---|---|---|---|---|
| Properties | `Customer` | CustomersV1（`CustomerId`） | `CustomerCode` | ○ | ○ | L / I / D | 物件は必ず 1 顧客に属する。顧客の変更時に物件側を追従させる起点 |
| WorkHistory | `Customer` | CustomersV1（`CustomerId`） | `CustomerCode` | ○ | ○ | L / I | 工事の顧客。Payments / ActivityLogs の顧客一致の基準点 |
| WorkHistory | `Property` | Properties（`PropertyId`） | `PropertyCode` | 任意 | 任意 | L / I | 物件未確定の工事を許容。ただし片方だけ設定は不整合（`PROPERTY_CODE_WITHOUT_LOOKUP`・I） |
| WorkHistory | `Opportunity` | Opportunities（`OpportunityId`） | `OpportunityCode` | 任意 | 任意 | I | 商談→工事の転記元。旧行・手動行は空を許容。冪等キーに使う |
| WorkHistory | （なし） | — | `ContractCode` | — | 任意 | — | 契約リストが `lists.json` に無いため **Code のみ**で Lookup なし。本書の対象外（§8） |
| ActivityLogs | `CustomerId` | CustomersV1（`CustomerId`） | **なし** | ○ | — | I / D | 監査ログ。ログ時点の顧客を指す。Code を持たない（G1） |
| ActivityLogs | `WorkId` | WorkHistory（`WorkId`） | **なし** | 任意 | — | I | 工事に紐づくログのみ設定。Code を持たない（G1） |
| Opportunities | `CustomerId` | CustomersV1（`CustomerId`） | `CustomerCode` | ○ | ○ | I | 商談の顧客。フロー L1 が `CustomerIdId` と `CustomerCode` を読む |
| Opportunities | `WorkId` | WorkHistory（`WorkId`） | **なし** | 任意 | — | I | 商談→工事の**逆リンク**。冪等キー（WorkCreationLock 解放と同一の MERGE で設定）。Code を持たない（G1） |
| Opportunities | `Property` | Properties（`PropertyId`） | `PropertyCode` | 任意 | 任意 | I | 成約時は必須化（`PROPERTY_REQUIRED`）。成約前は任意 |
| AfterService | `Customer` | CustomersV1（`CustomerId`） | `CustomerCode` | 任意 | ○ | D | **Code が主・Lookup が従**（Code 必須・Lookup 任意・非索引）。移行時に Lookup 未設定を許容するため |
| AfterService | `Property` | Properties（`PropertyId`） | `PropertyCode` | 任意 | ○ | D | 同上 |
| AfterService | `RelatedWork` | WorkHistory（`WorkId`） | `RelatedWorkCode` | 任意 | 任意 | D / F | 有償発展の派生工事リンク。`IsBillable='有償発展'` なら必須（`BILLABLE_MISSING_RELATED_WORK`・提案）。取消時は**両方同時に空**にする |
| SubcontractAssignments | `Property` | Properties（`PropertyId`） | `PropertyCode` | ○ | ○ | — | 協力業者割当は物件に紐づく |
| SubcontractAssignments | `Work` | WorkHistory（`WorkId`） | `WorkCode` | 任意 | 任意 | — | 工事未確定の割当を許容 |
| SubcontractAssignments | `Vendor` | Vendors（`VendorId`） | `VendorCode` | ○ | ○ | — | 割当は必ず業者に紐づく |
| Payments | `WorkId` | WorkHistory（`WorkId`） | `WorkCode` | ○ | 任意（G6） | L | 入金は必ず 1 工事に紐づく。結合の正本は `WorkCode`（`payment_management_design.md`） |
| Payments | `CustomerId` | CustomersV1（`CustomerId`） | `CustomerCode` | ○ | 任意（G6） | L | 工事の顧客と一致させる（`WORK_CUSTOMER_MISMATCH`・L）。顧客を直接変えて工事とずらさない |
| Payments | `Opportunity` | Opportunities（`OpportunityId`） | `OpportunityCode` | 任意 | 任意 | — | 自動生成予定行の冪等キー。旧行・手動行は空を許容 |
| CustomerImportLedger | `TargetCustomerId` | CustomersV1（`CustomerId`） | — | ○ | — | C | 台帳行の適用先顧客。Lookup自体を宛先の正本とし、別コード列を持たない |
| PropertyEquipment | `Property` | Properties（`PropertyId`） | `PropertyCode` | ○ | ○ | — | 設備仕様は必ず物件に紐づく |
| PropertyEquipment | `Vendor` | Vendors（`VendorId`） | `VendorCode` | 任意 | 任意 | — | 仕入先（販売・仕入業者）の業者マスタ登録がある場合に紐づける（製造元メーカー名は `Manufacturer` 列） |
| PropertyInspection | `Property` | Properties（`PropertyId`） | `PropertyCode` | ○ | ○ | — | 点検記録は必ず物件に紐づく |
| Contracts | `CustomerLookup` | CustomersV1（`CustomerId`） | — | 任意 | — | — | 契約の顧客参照（lists.json は業務キー `CustomerId` を参照。実環境の Lookup 先は `Title` で相違）。業務ID列 `CustomerId` はテキストで併存 |
| Contracts | `OpportunityLookup` | Opportunities（`OpportunityId`） | — | 任意 | — | — | 契約の商談参照。業務ID列 `OpportunityId` はテキストで併存 |
| Contracts | `PropertyLookup` | Properties（`PropertyId`） | — | 任意 | — | — | 契約の物件参照。業務ID列 `PropertyId` はテキストで併存 |
| PetInfo | `Customer` | CustomersV1（`CustomerId`） | `CustomerCode` | ○ | ○ | — | ペットは必ず 1 顧客に属する。顧客 Lookup と業務キー `CustomerCode` を対で保持 |

**集計**: Lookup 26 本 = 対あり 19 本＋Code なし 7 本（Contracts の 3 本を含む）。Lookup 先は `CustomersV1`・`Properties`・`WorkHistory`・`Opportunities`・`Vendors` の 5 リスト。各先リストの業務キー（`CustomerId` / `PropertyId` / `WorkId` / `OpportunityId` / `VendorId`）は `unique=true`・索引付き【現行】。

**検証主体が「—」の組（現行コードに値一致の検査がない）**: `SubcontractAssignments` の 3 組、`Payments.Opportunity`、`AfterService.RelatedWork`、`PropertyEquipment.Property`、`PropertyEquipment.Vendor`、`PropertyInspection.Property`（D は存在確認が中心で値一致は部分的）。これらは §4 の保証が**実装未確認**であり、§7（テスト）で穴として扱う。

## 3. A-3. 整合性チェック仕様

### 3.1 構造整合（schema_diff）

- 【現行】`tools/schema_diff/schema_diff.py` は期待スキーマ（`lists.json`）と実機（Graph / REST / スナップショット）を比較し、列の存在・型・必須・索引・unique・Lookup 先・選択肢の差分を報告する。Lookup 先が解決できない場合は「未解決」として扱う。
- 【提案】構造検査を 1 つ足す: 「`lookupList` を持つ Lookup 列 `X` に対し、`<対象>Code` 相当の Text 列が同一リストに存在するか」を**期待スキーマ側**で検査する（G1 の 3 本は許容リストで明示）。実機差分ではなく設計の自己整合の検査なので、`provisioning/schema/lists.json` の単体テストで足りる。実装は別 PR。
- 【提案】`ActivityLogs.ErrorCode` の choices に、本書が使う監査コード（§3.2）が含まれているかを schema_diff の選択肢差分で検出する（現状は G2 のとおり欠落）。

### 3.2 値整合（loader 時の Lookup–Code 検証）と記録コード

| 検査 | 現行コード（実装） | 提案コード（本書の正本名） | 実装主体 |
|---|---|---|---|
| Lookup 先が存在しない | `ORPHAN_REFERENCE`（loader）／`ORPHAN_*_LOOKUP`（I） | `LOOKUP_DANGLING`（【提案】・§6） | L / I |
| Lookup の指す行の業務キー ≠ Code | `CODE_MIRROR_MISMATCH`（loader）／`*_CODE_MIRROR_MISMATCH`（I） | `LOOKUP_CODE_MISMATCH` | L / I / F |
| Code だけある／Lookup だけある | `*_CODE_WITHOUT_LOOKUP`（I） | `LOOKUP_CODE_MISMATCH`（理由コード `ONE_SIDED`） | I |
| 親子の顧客不一致（物件↔顧客、工事↔顧客） | `PROPERTY_CUSTOMER_MISMATCH` / `WORK_CUSTOMER_MISMATCH` / `ACTIVITY_WORK_CUSTOMER_MISMATCH` / `OPPORTUNITY_CUSTOMER_MISMATCH` / `LINKED_WORK_CUSTOMER_MISMATCH` | 現行名を維持 | L / I |
| 双方向リンク不一致（商談↔工事） | `BIDIRECTIONAL_LINK_MISMATCH`（I） | 現行名を維持 | I |

- loader / sandbox 検証のコード名は**内部検証用の定数**（値を含めず `(code, list, id)` のみを出す）。`ActivityLogs.ErrorCode` に書く名前は別物で、現状 choices にあるのは `PROPERTY_CUSTOMER_MISMATCH` のみ。`LOOKUP_CODE_MISMATCH` の choices 追加は **HIGH のスキーマ変更**（別 PR・§8）。
- 記録は**コード・リスト名・ID のみ**（氏名・金額・電話などの値は書かない）【現行方針】。

### 3.3 CAML / REST での Lookup Id と Code の併用パターン

結合・絞り込みは次の優先順位で書く。

| 目的 | 推奨 | 理由 |
|---|---|---|
| 業務キーで行を特定（冪等判定・重複検索） | **Code 列の `Eq`**（Text・索引あり）例: `<FieldRef Name='OpportunityCode'/><Value Type='Text'>…</Value>` | 環境・再作成で変わる Lookup Id に依存しない |
| 画面ナビで「この顧客の物件」 | Lookup の `LookupId='TRUE'` + 整数 Id（`opportunity_webpart_design.md` §ビュー参照） | UI のカレント項目から Id が得られる。Id は項目 ID（整数）で `C1003` ではない |
| 整合性検査（監査） | Lookup を `$expand` して**先の業務キー**を取り、同一行の Code と比較（`$select=X/Id,X/<lookupField>` + `$expand=X`。`tools/contract/contract.py` の方式） | Id と Code を同時に見られる唯一の方法。`Id` だけでは Code と比較できない |
| 書込（フロー） | Lookup は `<列名>Id`（整数）で書き、**同じ MERGE で Code を書く** | 片方だけ書く窓を作らない（§5） |

【現行】Lookup のフラット値（`CustomerId` に整数）と展開値（`{Id, CustomerId}`）を取り違えないこと（`contract.py` のコメントにも注意あり）。

### 3.4 SharePoint UI / API での Edit 時の整合保証【未確認を含む】

- SharePoint 標準の編集画面は、Lookup と Code を**連動させない**（Code は単なる Text 列）。UI で Lookup を変えても Code は変わらず、Code を直接編集しても Lookup は変わらない。**標準機能のみでは UI 編集時の整合は保証できない**。
- よって UI 編集の保証は次の組合せで行う: (i) 運用層: 通常ユーザーに **Code 列を編集させない**（フォームで読み取り専用／ビューで非表示。権限は §7）、(ii) 検知: 日次の監査クエリ（runbook §4）、(iii) 補助フロー【提案・別 PR】: Lookup 変更を契機に Code を同期（§5）。
- 実機で UI 編集時に Code が連動しないこと、フォームの読み取り専用設定の可否は **Antigravity 復帰後に実測**する（テスト計画 §4）。それまでは【未確認】。

## 4. A-4. 二重入力防止の技術保証（複層）

| 層 | 保証の中身 | 現行／提案 | 根拠・参照 |
|---|---|---|---|
| 1. スキーマ層 | Lookup の必須／任意、Code の冗長保持、業務キー列の `unique=true` + 索引（重複行そのものを作れない）。Code 列は索引付き（検索の簡便化） | 【現行】 | `lists.json`。`Code` 列自体には unique を付けない（Lookup 側のリストで一意だから） |
| 2. loader 層 | 投入前の `ORPHAN_REFERENCE` / `CODE_MIRROR_MISMATCH` / 親子顧客一致の検証、ID 形式・重複検出。**検査対象は 4 リスト 6 組に限る（G4）** | 【現行（範囲限定）】 | `tools/loader/loader.py`、`docs/loader/LOADER.md` |
| 3. フロー層 | **WorkCreationLock + LockToken**（OPP2WORK）と **PaymentsCreationLock + PaymentsLockToken**（OPP2PAY）。ETag 付き MERGE による楽観排他、期限切れ奪取時のトークン +1、L4/L5 のコミット直前再検証、Payments 行の `GenerationId` による世代 fencing。逆リンク（`Opportunities.WorkId`）は WorkCreationLock 解放と**同一の MERGE** で設定し、「工事はあるのに商談が知らない」窓を作らない | 【設計＋一部実装済み】 | `opportunity_to_work_power_automate_design.md`、`opportunity_to_payments_generation.md`、`tools/opp_to_work`（lock_preview） |
| 4. 運用層 | **補完済み行保護（F1〜F5）**: 担当者が入力した Payments 予定行（`Amount`／`DueDate`／`InvoiceDate`・`ReceivedDate`・`ReceivedAmount`／`PaymentStatus`≠`請求前`／`Editor`≠サービスアカウント）は、再生成・廃棄・取消で**上書き・廃棄しない**。取消時は Lookup と Code を**両方同時に空**にし、`IsBillable` を見直す（片方だけ残さない） | 【設計】 | `opportunity_to_payments_generation.md`（F1〜F5）、ギャップマトリクス §3.1.1（0 整合性前提確認・3 逆リンク解除） |
| 5. 監査層 | `ActivityLogs` に ID・コードのみを記録（PII なし）。現行 choices に `LOCK_FENCED` / `WRITE_OBSOLETE` / `PAYMENTS_PROTECT_FILLED_ROW` 等がある。`LOOKUP_CODE_MISMATCH` / `BILLABLE_MISSING_RELATED_WORK` / `AFTERSERVICE_CANCEL_BLOCKED` は**未追加（G2）** | 【一部現行・一部提案】 | `lists.json`、ギャップマトリクス §3.1.1・§4 H3 |

**層の効く範囲（どの二重入力をどの層が止めるか）**

| 二重入力・不整合のパターン | 止める層 |
|---|---|
| 同じ顧客／物件／工事／商談の行が 2 行できる | 1（`unique`）。フローは 3 の冪等判定（Code 検索）で事前に止める |
| 同一商談から工事が 2 件できる（Flow-A と Flow-B の同時起動） | 3（WorkCreationLock + LockToken、`Opportunities.WorkId` 逆リンク） |
| 同一商談から Payments 予定行が重複・世代違いで混在する | 3（PaymentsLockToken fencing、`GenerationId`） |
| 担当者が補完した Payments 行を再生成が上書きする | 4（F1〜F5） |
| Lookup だけ変えて Code が古いまま／その逆 | 2（投入時）、5（検知）。**UI 編集時の予防は 4 の権限運用＋補助フロー【提案】**に依存し、標準機能だけでは保証されない（§3.4） |
| 削除された先リストの行を参照し続ける（dangling） | 5（検知）→ runbook の修復。**予防は §6 の削除前参照確認**【提案】 |
| 顧客を Payments だけ別に直して工事とずれる | 2（`WORK_CUSTOMER_MISMATCH`）、4（直接変更しない運用） |

## 5. A-5. Lookup 正規化ルール

**5.1 同期の向き**

- Lookup が変わったら Code を**自動同期**する。Code は Lookup 先の業務キーで機械的に決まるため、人が入力しない（二重入力なし）。
- 【提案・別 PR で検討】**補助フロー（Power Automate）**: 対象リストの「項目が変更されたとき」で、Lookup 先の業務キーを取得して Code に書く。トリガー・並列度・無限ループ防止（変更者がサービスアカウントなら同期をスキップ、Code が既に一致なら書かない）は別 PR の設計に委ねる。本書は要件だけを定める（要件: 冪等・1 回の MERGE・失敗時は `LOOKUP_CODE_MISMATCH` を記録して停止）。
- **Code が変わったら Lookup の再マップが必須**（Lookup 先を Code で検索して Id を設定）。手動（管理者）または補助フロー。Code に該当する先が 0 件／複数なら**書かずに停止**し、手動解決へ（§6）。

**5.2 空値の規則**

| Lookup | Code | 判定 | 処理 |
|---|---|---|---|
| 空 | 空 | **正常**（紐づけ未設定。必須列を除く） | なし |
| 設定 | 一致 | 正常 | なし |
| 設定 | 不一致 | 不整合 | `LOOKUP_CODE_MISMATCH`。どちらが正かは**先リストの業務キー**で決める（Lookup 先の業務キーを正とし Code を直すのが原則） |
| 設定 | 空 | 不整合（片方空） | 同上（理由 `ONE_SIDED`）。Code を補完 |
| 空 | 設定 | 不整合（片方空） | Code で先を検索し 1 件に特定できる場合のみ Lookup を補完。特定できなければ手動 |

**例外（AfterService）**: Code が主・Lookup が従（Lookup 任意）。`Customer` 空・`CustomerCode` 設定は移行時に許容される状態であり、**不整合として扱わず「Lookup 未補完」**として補完対象にする（D の現行挙動と一致: Lookup が設定されている場合のみ一致を要求する）。

**5.3 書込時の原則**: Lookup と Code は**同じ 1 回の書込（MERGE / Create）で同時に設定する**。取消・逆リンク解除も**同時に空**にする（ギャップマトリクス §3.1.1）。2 回に分けると、途中失敗で片方空の不整合を作る。

## 6. A-6. 冪等性ガード

1. **既存 Lookup の再設定**: 設定しようとする Lookup Id と Code が既に現在値と同じなら**書かない**（no-op）。ETag を伴う MERGE は、読取り→比較→差分があるときのみ書く。再試行時は「書込済み」を Code 検索で判定してから続行する（ギャップマトリクス §3 の「再試行前検索」）。
2. **同一 Code に複数の Lookup 先が存在する異常**: 先リストの業務キーは `unique=true` なので通常発生しない。発生するのは (a) 一意制約が実機で外れている、(b) 同じ Code の行が別名で作られた、(c) 移行時の重複、のいずれか。検出は先リストの業務キー重複検索（runbook §4 Q5）。検出したら**書かずに停止**し `LOOKUP_CODE_MISMATCH`（理由 `DUPLICATE_TARGET`）を記録、手動解決へ。自動で「どれか 1 つ」を選ばない。
3. **dangling reference（削除・取消された先への参照）**: SharePoint の Lookup は先の行が消えると空表示・参照切れになり得る。Code 列には文字列が**残る**ため、「Lookup 空・Code 設定」として検知できる（§5.2）。方針: **先の行は物理削除せず、取消状態にする**（Payments／工事の取消は既に物理削除しない方針）。物理削除が必要な場合は事前に被参照確認（ギャップマトリクス §3.1.1「共通の被参照確認条件」）を通す。Lookup 先リストの「関連項目の削除動作（制限／連鎖）」が `lists.json` に表現されているかは **【未確認】**（実機で確認。runbook §2）。
4. **修復の冪等性**: 修復フローは「現在値を読む→期待値と比較→差分のみ 1 回の MERGE」。2 回実行しても結果が変わらない。複数該当・0 件は書かない。

## 7. A-7. 役割別の Lookup 操作権限（【提案】）

現行の権限は `docs/ops/ROLE_USAGE_GUIDE.md`（11/30 限定利用: 営業／工事／設計）と `docs/ops/PERMISSION_CHANGE_LOG.md` が管理する。本書は**Lookup / Code 列に関する要件のみ**を追加で定める。実際の SharePoint 権限・列の読み取り専用化の設定変更は本 PR では行わない（PO 承認・別作業）。

| 役割 | 設定してよい Lookup | Code 列 | 備考 |
|---|---|---|---|
| 営業 | `Opportunities.CustomerId` / `Opportunities.Property`、`Properties.Customer`、顧客・物件・商談の新規作成時の紐づけ | **編集しない**（フロー／補助フローが同期） | 成約時は物件必須（`PROPERTY_REQUIRED`） |
| 工事 | `WorkHistory.Customer` / `Property` / `Opportunity`（手動作成の工事のみ）、`SubcontractAssignments.Work` | 編集しない | 自動生成された工事の Lookup は**編集しない**（フローが設定。冪等キー） |
| 設計 | 現行 `lists.json` に**設計専用の Lookup 列は存在しない**。WorkHistory の `Property` 等の閲覧・確認のみ | 編集しない | 設計用の Lookup が将来必要になれば別 PR で追加（HIGH）。「設計関連 Lookup」は現時点で該当列なし |
| 管理者 | **全 Lookup の設定・削除・再マップ**。Code と Lookup を同時に直す唯一の主体。一括の再マップは runbook §3 の手順で、書込前に差分を記録 | 編集可（Lookup と同時） | サービスアカウント（PA）の書込も同一ルール（同一 MERGE） |

- `Opportunities.WorkId`（逆リンク）、`WorkCreationLock` / `LockToken` / `PaymentsCreationLock` / `PaymentsLockToken`、`Payments.GenerationId` は**フローのみが書く**。人の編集は禁止（フォームで読み取り専用）。
- Code 列を「ユーザー編集不可」にする実装（フォームの読み取り専用／列の権限）が SharePoint 標準で可能かは **【未確認】**（テスト計画 §4）。不可の場合は、変更検知（監査クエリ）と補助フローで代替する。

## 8. 未決事項（PO / HIGH ゲート）

| # | 事項 | 区分 |
|---|---|---|
| D1 | `LOOKUP_CODE_MISMATCH`（および `LOOKUP_DANGLING`、`BILLABLE_MISSING_RELATED_WORK`、`AFTERSERVICE_CANCEL_BLOCKED`）を `ActivityLogs.ErrorCode` choices に追加するか（G2・H3）。既存の内部コード（`CODE_MIRROR_MISMATCH` 等）との名前統一 | **HIGH**（スキーマ変更・別 PR） |
| D2 | Code を持たない Lookup 3 本（G1）に Code を足すか、現状の例外として固定するか | **HIGH** |
| D3 | `Payments.WorkCode` / `CustomerCode` の必須化（G6） | **HIGH** |
| D4 | loader の検証範囲を AfterService / SubcontractAssignments / Opportunities 系の組に拡張（G4） | LOW〜MEDIUM（コード変更・別 PR） |
| D5 | `schema_diff` に「Lookup と Code の対」検査を追加（§3.1） | LOW（コード変更・別 PR） |
| D6 | 補助フロー（Lookup→Code 自動同期）の設計・実装（§5） | MEDIUM〜HIGH（別 PR） |
| D7 | `opportunity_to_payments_test_plan.md` S-FC10 の記述の整合（`LOOKUP_CODE_MISMATCH` を含むか） | LOW（docs） |
| D8 | `ContractCode`（Lookup なし）の扱い。契約リスト導入時に対象化 | 将来 |
| D9 | 実機での UI 編集時挙動・先リスト削除動作の確認（§3.4・§6） | Antigravity 復帰後 |

## 9. 本書が根拠にした読み取り範囲

`provisioning/schema/lists.json`（全リストの Lookup／Code／必須／索引／unique／`ErrorCode` choices）、`tools/loader/loader.py`、`tools/opp_to_work/integrity.py`、`tools/dq/validate_seed.py`、`tools/schema_diff/schema_diff.py`、`tools/contract/contract.py`、`docs/architecture/lifecycle_idempotency_recovery_gap_matrix.md`、`docs/flows/*.md`、`docs/payments/payment_management_design.md`、`docs/karte/opportunity_webpart_design.md`、`docs/ops/ROLE_USAGE_GUIDE.md`。いずれも読み取りのみ。SharePoint 実機・資格情報には触れていない。
