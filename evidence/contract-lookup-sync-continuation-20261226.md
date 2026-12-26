# 契約画面 Lookup専用カード同期の続き（2026-12-26 / Claude worker）

対象: 検証アプリ `野島建設CRM_顧客カルテ_検証v01`（App ID 10158858-4777-463e-9f0d-d21a582b28d3）のみ。**公開はしていない（保存のみ）。** 本番・実データ・権限は未変更。合成レコードは削除していない。

## 現状確認で分かったこと
- Antigravity 停止時点の Studio 下書きは破損していた。意図した式が別プロパティに入っていた。
  - `顧客ID/商談ID/物件ID` カードの `BorderColor` に `Coalesce(...)` / `DisplayMode.View`
  - Lookup カードの `BorderColor` に `=true` や `{Id:..., Value:...}`
  - `DataCardValue14/21/28.AccessibleLabel` に Items/DefaultSelectedItems 式（未定義変数 `varContractInitCustomer` 参照）
  - App Checker: scrContractRegister に数式エラー19件。
- `pac canvas download` で取れるのは公開版（旧Button4のみ）で、Studio下書きとは別物。

## 実施した修正（Studio下書きに保存）
- 親ID文字列カードの `Update` = `Coalesce(DataCardValue14/21/28.Selected.顧客ID/商談ID/物件ID, ThisItem.xxx)`。
- ID用 ComboBox2/3/4 は `DisplayMode.View` とし、Lookup側の選択をミラー表示。
- Lookup カードの `Update` = `{Id: Selected.ID, Value: Selected.Title}`、Items/DefaultSelectedItems/DisplayFields/SearchFields/AccessibleLabel を正規化。
- `Patch` 内の `IfError(Patch(...), Refresh(...))`（型不一致で数式エラー）を `Patch(...); true` に是正。
- 重複していた `Button4_2` を削除。カード Height を明示（90）。
- 画面を貼り直した際の名前衝突で他画面の `Navigate(scrContractRegister_old …)` が壊れたため、3式を `scrContractRegister` に復旧。
- 補正後YAML: `docs/powerapps/contract_v1/scrContractRegister.studio-corrected-20261226.yaml`

## App Checker（保存後）
- 数式エラー 0 / 警告 14（委任警告）。ランタイム・アクセシビリティ・パフォーマンスは既存分。

## 受入試験（プレビュー）
- 契約一覧タブ: TEST-CUST-0001 に CT-1 / CT-2 が表示（PASS）。
- 契約登録画面: 入力欄はフォームのスクロールで表示される（PASS）。
- **未解決: 顧客参照/商談参照/物件参照の Lookup ComboBox を開くと、候補行が空白で選択できない**（FAIL）。Items は App Checker 上エラーなし。原因未特定。
- 未実施: Lookup選択→ID同期の確認、冪等回復の再試験、保存系試験。新規契約行(CT-3)の作成は未承認のため行っていない。

## 残課題
- Lookup ComboBox の候補空白の原因調査（Studio Monitor 等）。解消するまで**公開しない**。
- 合成レコード（顧客1071 / 商談15 / 物件1067 / 契約1 CT-1 / 契約2 CT-2）は削除していない。
- 委任警告14件。

---

## 追記: Lookup ComboBox候補空白の原因調査（task_15df6f95c6f4）

### 結論（暫定・未解決）
候補空白の根本原因は**未特定**。以下を切り分けた。公開・書込・合成データ削除は一切行っていない。

### 切り分け結果
| 検証 | 結果 |
|---|---|
| ComboBox設定（Items/DisplayFields/SearchFields）、App Checker | 数式エラー0。設定不備ではない |
| リテラルTable({Value:..})のItems（契約状態コンボ） | プレビューで空白 → 顧客データ固有ではない |
| 公開済み旧版アプリ（顧客新規登録の顧客注意区分） | 候補表示OK → 環境・ブラウザは正常 |
| Form3高さ拡大（500→900）／カード外へ複製 | 空白のまま → カードのクリップではない |
| UI「挿入」で作った新規ComboBox（既定のItem1..8、Table({Lbl:..}) +DisplayFields/SearchFields明示） | 表示OK |
| YAML貼付で作成したComboBox（BorderColor/Chevron*/Font/HoverFill/Pressed*/Selection*/DisplayFields/SearchFields/Items/X/Y/Width/Height）7種+Color/Fill追加3種 | **全て空白**（Color/Fillの欠落は原因ではない。DefaultSelectedItems/DisplayMode/PaddingLeft/SelectMultiple/Tooltip/Height有無を個別追加した変種も全て空白） |
| Screen3の既存ComboBoxのコード | 貼付版とほぼ同一（Control: Classic/ComboBox@2.4.0） |

### 注意（検証の信頼性）
- Studioの式バーは展開状態でEnterを押すと改行になり確定されない。確定は別領域クリックで行う必要があった。
- 数式変更後のプレビューが古い値（AAA/BBB）を保持する事象があり、データ参照Items（顧客V1 CountRows等）の評価結果をプレビューで確認できなかった。
- そのためデータ参照Itemsの可否は未確定。

### 後片付け状況
- 試験用コンボ（ComboBox5, cbT_*）は全て削除、保存済み（未公開）。
- DataCardValue14.Items は元の式に復元済み。
- Form3 Height は 900 のまま（元500）。レイアウト判断が必要。

### 次の候補
1. 公開済み旧版アプリのSource（pac download）から動作するComboBoxのYAMLを取得し、プロパティ単位で差分比較。
2. 新規画面にUI挿入のComboBoxを置き、カード外の「専用コンボ」方式（カードUpdateから参照）に作り替える。
3. 新規ブラウザセッション（Studio再起動）でプレビュー再現性を確認。

---

## 追記2: UI挿入コンボでの再現確認（task_61ff710674c5、進行中）

- UI挿入(コンボボックス)で ComboBox6 を scrContractRegister に追加。Items=AddColumns(FirstN(顧客V1,5),Lbl,"id="&Text(ID)&" t="&Title)、DisplayFields=["Lbl"] でプレビュー表示OK（候補5件）。
- **重要**: UIコンボはItems変更時に DisplayFields/SearchFields を自動で別列（例 ["Address"]）へ書換える。Items確定後に DisplayFields/SearchFields を再設定する必要がある。
- Filter(ID>0) 版や 顧客ID を含む Lbl 版、リテラル Table({Lbl:"ZZZ"}) への変更後も、プレビューは FirstN版の古い一覧を表示し続けた（新規Studioセッションでも同様）。保存済みの式は変更後のものであることを再読込で確認。→ **Studioプレビューは式変更を反映しない事象があり、プレビューのみでは検証不能**。
- 状態: ComboBox6 は試験用に残置（Items=Table({Lbl:"ZZZ"})）。カードのLookupコンボは未変更。公開なし。

---

## 追記3: 根本原因の特定・是正・公開・読取り試験（task_61ff710674c5）

### 根本原因（確定）
Classic ComboBox@2.4.0 は、ドロップダウン候補を `Items` ではなく**内部ルール `SearchItems`**（既定: `Search(Items式, SearchText, 列)`）から描画する。
- YAML貼付で作ったコンボは SearchItems が既定の `Search(ComboBoxSample, Self.SearchText, Value1)` のまま → 実Itemsと無関係のサンプルを検索するため候補が空白（スクロールバーのみ表示）。
- UI挿入コンボで数式バーから Items を変更しても SearchItems は更新されず、初回のItems（FirstN版）が残る → これまでのプレビュー/公開版で「古い一覧が出続ける」現象の正体。
- pac canvas download の Controls/*.json の `SearchItems` ルールで確認（YAML(pa.yaml)には出力されない隠しルール）。
- 検証中の「プレビューが式変更を反映しない」は上記の誤認。ComboBox6の候補が `id=38 t=...` と表示されたのは SearchItems に初回FirstN式が残っていたため。

### 是正（UI操作のみ。YAML貼付は不使用）
右ペイン「フィールド > 編集」(Dataペイン) の SearchField を選び直すと SearchItems が現在の Items 式から再生成される。
- DataCardValue14(顧客参照): SearchField=Title（顧客V1のデータ列に Lbl が無いため。※ID入力検索は Items 側 StartsWith(顧客ID) で絞込後に Title で再検索されるため、ID文字列での絞込は効かない点に注意）、DisplayFields/SearchFields は Lbl/Title。
- DataCardValue21(商談参照)/28(物件参照): SearchField=Lbl、DisplayFields=["Lbl"]。
- ComboBox2(顧客ID表示)=Title、ComboBox3(商談ID)/ComboBox4(物件ID)=Lbl、DataCardValue27(契約状態)=Value。
- Items変更後は DisplayFields/SearchFields が自動で別列に書き換わるため再設定が必要。
- 試験用コンボ ComboBox6 は削除。親ID同期式(Coalesce)、IDカードの DisplayMode.View は維持。Form3 Height は 900（画面崩れなし）。

### 公開
- 公開前の公開版: v62（2026-12-25 17:52:34公開）。戻す場合は「アプリ > バージョン」で v62 を選び復元（ライブにする）。
- 公開履歴: v72（途中状態）→ v74（カード3種是正）→ **v75（ライブ、ID表示コンボも是正）**。公開前に App Checker 数式エラー0（警告14=委任のみ）を確認。
- 保存済みYAML: docs/powerapps/contract_v1/scrContractRegister.published-v75-20261226.pa.yaml（pac canvas download による公開版v75）。※pacは現行公開版のみ取得可能なため v62 とのYAML差分比較は不可（v62のダウンロード手段なし）。

### 公開版プレイヤーでの読取り試験（書込みなし）
| 項目 | 結果 |
|---|---|
| 顧客参照コンボ候補表示 | PASS（「C1032 ｜ 銭谷 嘉晃」…、1030件スクロール） |
| 顧客選択後の親ID同期表示 | PASS（顧客ID表示欄に「C1033 ｜ 臼田 瑜史」→ 顧客変更で「C1032 ｜ 銭谷 嘉晃」、右パネルに顧客: C1033 / 臼田 瑜史 (ID:39)） |
| 物件参照候補（顧客で絞込） | PASS（B0033 ｜ 臼田 瑜史様邸）、選択後 物件ID表示欄に同期、パネルに物件 (ID:30) |
| 商談参照候補（顧客で絞込） | PASS（C1032: OP-0003 ｜ P1検証商談） |
| 顧客カルテ > TEST-CUST-0001 契約一覧 | PASS（CT-2 Ver5.0 / CT-1 Ver2.0 表示） |
| CT-2「契約詳細・回復」 | 読取り表示 PASS: Completed、採番回復状態(空)、Ver5.0。**顧客参照/商談参照/物件参照は (Id:) 空**、文字列ID（TEST-CUST-0001 / TEST-OPP-0001 / TEST-PROP-0001）のみ設定 |

### 所見
- CT-2（および CT-1）は Lookup参照列が未設定（文字列IDのみ）。Lookup同期は保存時Patchで行う設計のため、旧版で作成されたレコードは未同期。
- 契約詳細からの「回復」表示時、フォームのコンボに既存の選択状態（直前の試験選択）が残る事象を確認。保存せずに離脱した（書込みなし）。要検討: 回復画面を開く際のフォーム Reset。
- 顧客変更時に既選択の商談/物件がクリアされない（C1033→C1032で物件B0033が残る）。

### 未実施（承認待ち）
- 保存を伴う試験（冪等回復の再実行、CT-2のPending確定回復、CT-3新規作成）。
- 合成データ削除、TMP孤児行の扱い。

---

## 追記4: 書込みを伴わない是正（task_b6311c0754ad、保存のみ・未公開）

- 顧客変更時の商談/物件クリア: DataCardValue14(顧客参照) の OnChange に `Reset(DataCardValue21); Reset(DataCardValue28)` を設定。
- 回復画面の初期化: scrContractRegister の OnVisible 先頭に `ResetForm(Form3); ` を追加（既存の varSelectedContract 反映ロジックは不変）。直前の試験選択がフォームに残る問題の対処。
- App Checker: 数式エラー0（警告14=委任のみ）を確認。保存済み、**未公開**（ライブは引き続き v75）。公開は書込み試験の承認後に実施予定。
- 未検証: 上記2点の動作は公開版プレイヤーでの確認が必要（Studioプレビューは信頼不可のため）。回復画面で既存契約のLookup値をフォームに読み込む機能は未実装（読取パネルのみ）。

## 追記5（task_aaee53f3b364／オーナー承認済・検証環境TEST-合成データのみ／2026-12-26）

### 公開
- 公開前に App Checker を確認: 数式 14件は警告のみ、エラー区分なし → **数式エラー 0**。
- 公開前の版: **v75**（2026/12/26 6:43:11）。公開後のライブ: **v76**（2026/12/26 6:48:37）。問題時は版履歴から v75 を復元可能。
- 公開版YAML（pac download）: `docs/powerapps/contract_v1/scrContractRegister.published-v76-20261226.pa.yaml`（OnVisible 先頭 `ResetForm(Form3)` 含む。是正2件反映を確認）。

### 公開版プレイヤーでの確認
| # | 項目 | 結果 | 詳細 |
|---|---|---|---|
| 2a | 顧客変更で商談/物件がクリアされる | **PASS** | 顧客C1032→商談OP-0003選択→顧客C1033へ変更 → 商談参照・商談ID表示が空に、右パネル「商談: 未選択・物件: 未選択」（保存なし） |
| 2b | 回復画面の初期化（ResetForm） | **PASS** | CT-2 の「契約詳細・回復」を開くと、フォームの顧客ID/商談ID/物件ID・各参照コンボに前回選択（C1032/B0033等）が残らず空。右パネルは CT-2（ID:2）の読取表示 |
| 3 | CT-2 の Pending確定回復によるLookup同期 | **実施不可（BLOCKED）** | CT-2 は状態 Completed のため「Pending確定回復」ボタンは無効（ETagガード仕様どおり）。CT-2 のLookup参照列は空のまま（顧客1071/商談15/物件1067は未同期）。Pending状態を人為的に作ることは本承認範囲外のため実施せず。CT-2 の補完にはリスト側の直接更新または専用手順の別承認が必要 |
| 4 | 新規契約の作成（二段階保存・Lookup同期） | **PASS** | 下記 |

### 新規契約（想定名 CT-3 → 実際は CT-4）
- 新規登録で発行した ClientRequestId: `c8e2dbf7-637e-45a4-a5e0-0c76d43c8466`
- 入力: 顧客参照 TEST-CUST-0001(ID:1071)／商談参照 TEST-OPP-0001(ID:15)／物件参照 TEST-PROP-0001(ID:1067)／契約状態 起案中／税込金額 500000
- 保存結果: 「保存・採番完了: **CT-4（ID:4 / Ver:2.0）**。Lookupと文字列IDを同一処理で同期保存しました。」状態 Completed。
  - 採番は SharePoint ID=4 に基づく（ID=3 は過去の TMP 孤立行が使用していたため、CT-3 ではなく CT-4）。**作成レコードは1件のみ**。
- 右パネル「対象契約レコード」: ContractId CT-4／採番回復状態 Completed／顧客参照 Id:1071・顧客ID TEST-CUST-0001／商談参照 Id:15・商談ID TEST-OPP-0001／物件参照 Id:1067・物件ID TEST-PROP-0001 → **文字列ID（親ID同期）とLookup参照列がともに入力済み**。
- 二段階保存（TMP-<ClientRequestId> → CT-<ID>）の最終状態が CT-4 / Completed であることをUI上で確認（SharePoint上の ContractId 列直接確認は未実施）。
- 補足: 顧客Lookupの検索は SearchField=Title のため「TEST-CUST」では絞り込めず、「[合成」で候補表示（仕様。改善候補）。

### 作成/更新したレコード
- 作成: 契約 **ID:4（CT-4, ClientRequestId c8e2dbf7-…8466）** 1件
- 更新: なし（CT-1/CT-2/TMP孤立行は未変更、削除なし）

### 残課題
- CT-2 のLookup列補完（Pending回復は状態上不可）。方針の承認が必要。
- 契約一覧タブでの CT-4 表示確認、CT-4 再オープン時の表示確認は未実施。

## 追記6（task_bb82b0763784／読取のみ確認・訂正）
- 公開版プレイヤーの顧客カルテ（TEST-CUST-0001）契約一覧タブに「関連契約（4件）」: **CT-4**（起案中／Completed／¥500,000／商談 TEST-OPP-0001／物件 TEST-PROP-0001／Ver 2.0）、CT-3、CT-2、CT-1 が表示された → **CT-4 表示確認 PASS**（読取のみ、保存・更新なし）。
- **訂正（追記5）**: 「ID=3 はTMP孤立行が使用済み」は誤り。契約一覧には **CT-3（SP ID:3, 「[合成試験]契約_Lookup同期検証CT3」, Completed, Ver 2.0, 更新 2026/12/26 07:24:40, ClientRequestId 2a9bb8f8-9ab7-44be-be7d-a96be091cc63, Lookup 顧客1071/商談15/物件1067 入力済み）** が存在する。本ワーカーの保存（07:26:22）より前に別経路で作成されたもので、本ワーカーは CT-3 を作成・更新していない。CT-4 が ID:4 になったのはこのため。TMP孤立行のSharePoint IDは本ワーカーでは未特定（要SharePoint上の確認）。
- CT-1/CT-2 のLookup補完は、合成テスト行で本番化時に仮データとして一括削除されるため不要（コーディネーター判断）。
