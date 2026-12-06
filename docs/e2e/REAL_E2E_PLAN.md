# 【実機E2E検証計画・手順書】実SharePoint Listsにおける顧客検索・カルテ・工事履歴の結合検証

- **文書バージョン**: 1.0 (初版)
- **作成日**: 2026-11-18
- **対象読者**: プロダクトオーナー（PO）、現場検証担当者、ブラウザ自動操作エージェント
- **対象環境**: サンドボックス専用サイト（承認候補: `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`）
  - ※CTO報告によりブラウザエージェントが 3 リスト（`CustomersV1`, `Properties`, `WorkHistory`）を作成済みですが、**当開発チームには資格情報がなく未検証（unverified）** の状態です。
- **最優先ゴール**: 実機 SharePoint Lists 上での **「顧客検索 → 顧客カルテ表示 → 工事履歴表示」のコア業務E2Eフロー**、および **新規登録・編集・権限境界** の実機検証。
- **基本原則**:
  - **リストの削除・再作成は絶対に禁止**（never delete/recreate lists）。
  - **実顧客データ・個人情報の投入・使用は厳禁**（合成・架空データのみ使用）。
  - 実機テナントアクセスは当リポジトリからは行わず、手動ブラウザ操作または独立した安全クライアントのみで実施。
- **関連Issue**: Master Issue #22

---

> [!CAUTION]
> ### 直ちに操作を中断する「緊急停止条件（STOP CONDITIONS）」
> 以下のいずれかに該当した場合は、**直ちにブラウザのタブまたはウィンドウを閉じ、操作を中断してPO・セキュリティ管理者に報告**してください。
>
> 1. **URL不一致による停止**:
>    - ブラウザのアドレスバーのURLが、承認されたサンドボックスサイト（`.../sites/nojima-crm-sandbox`）**以外**（例: 既存幹部デモサイト `.../sites/nojima-crm-mock`、本番テナント、その他サイト）を指している場合。
> 2. **実顧客データ・個人情報検出による停止**:
>    - 画面上に**実在する顧客名、実在の取引先名、社員の個人情報（実電話番号、個人メールアドレス等）が1文字でも表示された場合**。
> 3. **既存デモサイトへの干渉による停止**:
>    - 既存幹部デモサイト（`nojima-crm-mock`）の Lists、ページ、設定にアクセス・書き込みを試みた場合。
> 4. **承認ゲート未解除による停止**:
>    - Issue #22 におけるPO承認ゲート（EG1〜EG12）が未取得の場合。

---

## 1. 事前チェック: 3つのリストとスキーマ定義の突合せ (Pre-check)

ブラウザエージェントによって作成された 3 つのリストが、リポジトリのスキーマ定義 `provisioning/schema/lists.json` と合致しているか確認します。

### 1.1 対象リストと重要確認項目
| リスト内部名 (internalName) | 日本語表示名 | 主な必須列・キー列 (internalName) | インデックス設定必須列 |
|---|---|---|---|
| `CustomersV1` | 顧客 | `Title` (氏名), `CustomerId` (一意ID), `DedupState`, `NameNormalized` | `CustomerId`, `DedupState`, `NameNormalized` |
| `Properties` | 物件 | `Title` (物件名), `PropertyId` (一意ID), `Customer` (Lookup), `CustomerCode` | `PropertyId`, `CustomerCode` |
| `WorkHistory` | 工事履歴 | `Title` (工事名), `WorkId` (一意ID), `Customer` (Lookup), `CompletedOn`, `WorkStatus` | `WorkId`, `CustomerCode`, `CompletedOn`, `WorkStatus` |

### 1.2 手動（ブラウザUI）による確認手順 (Click-level)
1. サンドボックスのトップページを開き、右上の歯車アイコン（設定）をクリックします。
2. **「サイト コンテンツ」** をクリックします。
3. リスト一覧に `CustomersV1` (または 顧客), `Properties` (または 物件), `WorkHistory` (または 工事履歴) の3つが存在することを確認します。
4. 各リストをクリックして開き、右上の歯車アイコン -> **「リストの設定」** をクリックします。
5. **「列」セクション** を確認し、以下の点を目視照合します：
   - 各列の名前をクリックし、URL末尾の `Field=...` から内部名（`internalName`）が `lists.json` と一致しているか。
   - 列のデータ型（1行テキスト、Choice、Lookup、日付等）が `lists.json` の `type` と一致しているか。
   - `CustomerId`, `PropertyId`, `WorkId` に「一意の値を適用する (Enforce unique values)」が設定されているか。
6. リスト設定画面下部の **「インデックス付きの列」** をクリックし、上記表のインデックス必須列がすべて登録されているか確認します。

### 1.3 将来の自動検証 (`tools/schema_diff`) 手順 (Read-only Snapshot)
実機スキーマの抽出ツールが利用可能になった場合、以下の手順で安全に差分検証を実施します：
1. ブラウザエージェントまたは管理者が、実機SharePointから読み取り専用でメタデータをエクスポート（スナップショットJSON保存）。
   - ※書き込み・認証トークンのリポジトリ保存は行いません。
2. 差分検出コマンドを実行：
   ```sh
   python -I tools/schema_diff/diff.py --schema provisioning/schema/lists.json --actual <snapshot.json>
   ```
3. 差分（missing column, type mismatch, index missing）が 0 件であることを確認してから次工程に進みます。

---

## 2. 標準ビューおよびカルテナビゲーションの有効化 (View & Navigation Setup)

> [!NOTE]
> 本セクションで使用する列書式およびビュー設定は、PR #45（`tools/views_gen`）により生成されたものです。SharePoint 実機での動作は **要確認 (unverified)** です。

### 2.1 列書式 (Column Formatting) の適用手順 (Click-level)
SharePoint のリスト画面から、PR #45 の生成 JSON を直接貼り付けて「顧客カルテ画面遷移リンク」を有効化します。

#### ① CustomersV1 リストの「Title (氏名)」列
- **使用ファイル**: `provisioning/views/column_formatting/CustomersV1.Title.column.json`
- **目的**: 氏名をクリックすると顧客カルテ画面へ遷移し、同一行内に「工事履歴」「物件」の絞り込みリンクを表示する。
- **操作手順**:
  1. `CustomersV1` リスト画面を開きます。
  2. 列ヘッダーの **「Title」**（または「氏名」）の右側にある **「▼」** アイコンをクリックします。
  3. メニューから **「列の設定」** -> **「この列の書式設定」** をクリックします（画面右側にパネルが開きます）。
  4. パネル下部の **「詳細モード」** リンクをクリックします。
  5. 入力エリア内の既存テキストをすべて削除し、`CustomersV1.Title.column.json` の内容をコピー＆ペーストします。
  6. パネル下部の **「プレビュー」** を押し、エラーが出ないことを確認して **「保存」** をクリックします。

#### ② Properties リストの「Customer (顧客)」および「PropertyId」列
- **使用ファイル**: `provisioning/views/column_formatting/Properties.Customer.column.json`, `Properties.PropertyId.column.json`
- **操作手順**: 上記と同様に各列ヘッダーの「▼」->「列の設定」->「この列の書式設定」->「詳細モード」から貼り付けて保存します。

#### ③ WorkHistory リストの「Customer (顧客)」列
- **使用ファイル**: `provisioning/views/column_formatting/WorkHistory.Customer.column.json`
- **目的**: 工事履歴から親の顧客カルテへワンクリックで戻るナビゲーション。
- **操作手順**: 上記と同様に「Customer」列に貼り付けて保存します。

### 2.2 標準ビュー (Views) の作成手順 (Click-level)
`provisioning/views/views.json` に定義された業務ビューを作成します。

#### ① CustomersV1: 「顧客検索」ビュー（規定ビュー候補）
1. `CustomersV1` リスト画面右上にあるビュー切り替えメニュー（既定では「すべてのアイテム」）をクリックし、**「新しいビューの作成」** をクリックします。
2. ビュー名に **`顧客検索`** と入力します。
3. 「このビューを既定のビューにする」のチェック（必要に応じて）を確認し、「作成」をクリックします。
4. ビュー画面右上の「ビューの編集」から以下を設定して保存します：
   - **表示列**: `CustomerId`, `Title`, `CustomerType`, `CustomerStatus`, `SalesRep`, `Area`, `LastContactOn`
   - **フィルター**: 次の条件でアイテムを表示 `DedupState` が 次の値に等しい `通常`
   - **並び替え**: 最初の列で並び替え `NameNormalized`（昇順）
   - **アイテムの上限**: アイテムの合計数を次の数に制限する `100`

#### ② WorkHistory: 「直近1年の完成」ビュー
1. `WorkHistory` リスト画面右上から **「新しいビューの作成」** をクリックします。
2. ビュー名に **`直近1年の完成`** と入力します。
3. ビュー編集画面で以下を設定して保存します：
   - **表示列**: `WorkId`, `Title`, `Customer`, `Property`, `WorkType`, `CompletedOn`, `WorkStatus`
   - **フィルター**: `CompletedOn` が 次の値以上 `[今日]-365`（CAML: `<Geq><FieldRef Name="CompletedOn"/><Value Type="DateTime"><Today OffsetDays="-365"/></Value></Geq>`）
   - **並び替え**: `CompletedOn`（降順）

---

## 3. 少量合成バッチの先行投入 (Small Synthetic Batch Seeding)

53行の全量シードを投入する前に、最小限の架空データ（3顧客、3物件、5工事履歴）で結合とナビゲーションの健全性を確認します。

### 3.1 投入データセット（架空データであることを明示）
`provisioning/sample/` から抽出した検証用レコードです：

- **顧客 (CustomersV1)**:
  - `C1001`: 株式会社ＡＢＣ住建(架空) / 法人 / OB / 草加市
  - `C1002`: 株式会社ｱｵﾊﾞ住建(架空) / 法人 / 見込み / 川越市
  - `C1003`: 株式会社あおば住建(架空) / 法人 / OB / 越谷市
  - `C1004`: 株式会社アオバ住建(架空) / 法人 / 小口のみ / 春日部市（同音異名テスト用）
- **物件 (Properties)**:
  - `B0001`: C1001 物件1(架空) / 草加市 (Customer: C1001)
  - `B0002`: C1002 物件1(架空) / 川越市 (Customer: C1002)
  - `B0003`: C1003 物件1(架空) / 越谷市 (Customer: C1003)
- **工事履歴 (WorkHistory)**:
  - `W00001`: 浴室改修(架空) (Customer: C1001, Property: B0001, CompletedOn: 2026-07-19)
  - `W00002`: 設備更新(架空) (Customer: C1001, Property: B0001, WorkStatus: 計画)
  - `W00003`: 増築(架空) (Customer: C1003, Property: B0003, CompletedOn: 2026-07-11)
  - `W00004`: 照明器具交換(架空) (Customer: C1004, Property: B0004, WorkStatus: 完成引渡済)
  - `W00005`: 雨どい補修(架空) (Customer: C1005, Property: B0006, WorkClass: 小口)

### 3.2 投入方式 A: `run_sandbox.py` による安全投入 (推奨)
`docs/realclient/ACCESS_CHECKLIST.md` に従って、単一運用者・安全ゲートのもとで実行します。

1. **Dry-run 実行（ネットワーク通信ゼロ・ローカル検証）**:
   ```sh
   python -I tools/sandbox_client/run_sandbox.py load --pin pin.json --approval PO-APPROVED:#22-issuecomment-XXXXXX
   ```
   - 期待結果: エラーなくパースが完了し、`DRY RUN` の件数が表示されること。
2. **`discover` による独立確認**:
   - 一時アクセストークンを環境変数 `CRM_GRAPH_TOKEN` に設定。
   - ゲート変数設定: `export CRM_SANDBOX_LIVE=I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX` (PowerShell: `$env:CRM_SANDBOX_LIVE="..."`)
   - `python -I tools/sandbox_client/run_sandbox.py discover` を実行し、取得した Site GUID / Web GUID を管理センターの独立値と突合。
3. **pin ファイルの SHA-256 確定と Issue #22 記録**:
   - `pin.json` の SHA-256 を算出し、Issue #22 にコメント記録。
4. **Live 実行 (単一運用者・ロック保護)**:
   - `CRM_SANDBOX_LOCK_PATH` で checkout 外の operator-only NTFS lock file を設定する。Windows 固定ローカル NTFS、owner/DACL、経路上の reparse point を検証し、`CREATE_NEW` で取得・同一 handle の disposition で解放する。stale file の復旧は `docs/realclient/ACCESS_CHECKLIST.md` を参照。
   ```sh
   python -I tools/sandbox_client/run_sandbox.py load --pin pin.json --approval PO-APPROVED:#22-issuecomment-XXXXXX --execute --pin-sha256 <SHA256>
   ```
   - 期待結果: 顧客4件、物件3件、工事履歴5件が作成され、再実行時は作成数 0（冪等性）となること。

### 3.3 投入方式 B: 手動 CSV インポートによる縮退投入 (クライアント未準備時)
Graph クライアントが利用できない場合、SharePoint 標準の CSV インポート機能を使用します：
1. `CustomersV1` リストを開き、上部コマンドバーの **「インポート」** -> **「CSV から」** をクリックします。
2. 上記 4 顧客のデータを投入します。
3. 続いて `Properties`、`WorkHistory` の順にインポートし、Lookup 列（Customer 列）が顧客レコードに正しく関連付けられることを確認します。

---

## 4. 実機 E2E 検証シナリオ (E2E Scenarios: V-step IDs)

ランブック（PR #48 / #27）および `tools/e2e_record` に準拠した V-step ID による検証手順です。

### 【V4】顧客検索（表記揺れ・部分一致・0件ヒット）
- **対象アカウント**: `U-MEM`（メンバー / 編集スタッフ）
- **操作手順**:
  1. サンドボックスの `CustomersV1` リスト「顧客検索」ビューを開きます。
  2. リスト右上の検索ボックスに **`アオバ`**（全角カタカナ）と入力して Enter を押します。
     - **期待結果**: C1002（株式会社ｱｵﾊﾞ住建）、C1004（株式会社アオバ住建）が表示されること。
  3. 検索ボックスに **`ｱｵﾊﾞ`**（半角カタカナ）と入力して Enter を押します。
     - **期待結果**: 全角同様に正しくヒットすること。
  4. 検索ボックスに **`あおば`**（ひらがな）と入力して Enter を押します。
     - **期待結果**: C1003（株式会社あおば住建）が表示されること。
  5. 検索ボックスに **`存在しない顧客名xyz`** と入力して Enter を押します。
     - **期待結果**: 「検索結果が見つかりませんでした」（0件表示）となり、エラー画面にならないこと。
- **エビデンス**: `evidence/v04_customer_search.png`
- **合否判定**: `[ ] PASS / [ ] FAIL / [ ] BLOCKED / [x] NOT_RUN`

### 【V5】顧客カルテの表示とリンク検証 (Open Karte)
- **対象アカウント**: `U-MEM`
- **操作手順**:
  1. 検索結果から `C1001`（株式会社ＡＢＣ住建）の氏名リンクをクリックします。
  2. 顧客カルテ画面（`DispForm.aspx?ID=...`）が開き、顧客区分（法人）、ステータス（OB）、担当営業（小川美咲）が正常に表示されることを確認します。
  3. 氏名の横にある **「工事履歴」リンク** をクリックします。
     - **期待結果**: `WorkHistory` リストが開き、フィルター `FilterField1=CustomerCode&FilterValue1=C1001` が適用され、C1001 の工事（W00001, W00002）のみが表示されること。
  4. ブラウザの「戻る」ボタン、または工事履歴の「Customer」リンクをクリックして顧客カルテに戻れることを確認します。
- **エビデンス**: `evidence/v05_karte_navigation.png`
- **合否判定**: `[ ] PASS / [ ] FAIL / [ ] BLOCKED / [x] NOT_RUN`

### 【V6】工事履歴のソート表示確認 (Sorted Work History)
- **対象アカウント**: `U-MEM`
- **操作手順**:
  1. `WorkHistory` リストを開き、「すべての工事履歴」ビューを表示します。
  2. 「完成日 (CompletedOn)」列ヘッダーをクリックし、「新しい日付順（降順）」でソートされていることを確認します。
  3. 「直近1年の完成」ビューに切り替え、過去1年以内の工事履歴のみが表示されることを確認します。
- **エビデンス**: `evidence/v06_workhistory_sort.png`
- **合否判定**: `[ ] PASS / [ ] FAIL / [ ] BLOCKED / [x] NOT_RUN`

### 【V7】同姓同名の識別・曖昧性解消 (Same-Name Disambiguation)
- **対象アカウント**: `U-MEM`
- **操作手順**:
  1. 「顧客検索」ビューで「あおば住建」と検索します。
  2. C1002（川越市）、C1003（越谷市）、C1004（春日部市）が並んで表示されることを確認します。
  3. 顧客ID、所在地、担当営業が明確に識別できることを確認します。
- **エビデンス**: `evidence/v07_same_name_disambiguation.png`
- **合否判定**: `[ ] PASS / [ ] FAIL / [ ] BLOCKED / [x] NOT_RUN`

### 【V8】1レコードの新規登録および編集 (Create / Edit One Record)
- **対象アカウント**: `U-MEM`
- **操作手順**:
  1. `CustomersV1` リスト画面で上部コマンドバーの **「+ 新規」** をクリックします。
  2. 以下の架空データを入力して「保存」をクリックします：
     - Title: `テスト顧客001(架空)`
     - CustomerId: `C9999`
     - CustomerType: `個人`
     - CustomerStatus: `見込み`
     - DedupState: `通常`
  3. 保存後、リスト一覧に `C9999` が追加されたことを確認します。
  4. 追加した行を選択し、「編集」をクリックして CustomerStatus を `商談中` に変更して保存します。
  5. 変更が即座に反映されることを確認します。
  6. **テスト後クリーンアップ**: 登録した `C9999` レコードを削除（または「無効」に変更）します。
- **エビデンス**: `evidence/v08_create_edit.png`
- **合否判定**: `[ ] PASS / [ ] FAIL / [ ] BLOCKED / [x] NOT_RUN`

### 【V9】権限別アクセス制御の確認 (Permissions: Owner / Staff / Readonly)
- **対象アカウント**: `U-OWN`（所有者）, `U-MEM`（メンバー/編集）, `U-VIS`（閲覧者/読み取り専用）
- **操作手順**:
  1. **所有者 (`U-OWN`)**: 「リストの設定」「サイトのアクセス許可」が表示され、管理操作が可能であることを確認。
  2. **編集スタッフ (`U-MEM`)**: 「+ 新規」「編集」ボタンが表示され、リスト設定の管理リンクは表示されないことを確認。
  3. **閲覧スタッフ (`U-VIS`)**:
     - リスト画面に **「+ 新規」「編集」ボタンが表示されない** ことを確認。
     - アイテムをクリックして閲覧のみ可能であり、編集フォームが開かないことを確認。
- **エビデンス**: `evidence/v09_permissions.png`
- **合否判定**: `[ ] PASS / [ ] FAIL / [ ] BLOCKED / [x] NOT_RUN`

---

## 5. 結果集計と報告手順 (Result Recording & Reporting)

検証の実施中および完了後、結果を `tools/e2e_record` 規格に準拠して記録・報告します。

### 5.1 結果JSONへの転記
1. `docs/e2e/blank_results.json` を開き、実施したステップの `status` を `PASS`, `FAIL`, または `BLOCKED` に更新します。
2. `observed_at`（ISO 8601日時）、`executor_label`（実施者名）、`evidence_ref`（エビデンスファイル名）を記入します。

### 5.2 バリデーション実行
コミットまたは報告の前に、バリデーションツールで構文・整合性を検証します：
```sh
python -I tools/e2e_record/record.py validate docs/e2e/blank_results.json
```
- **期待結果**: `Validation OK: 0 errors, 0 warnings.` と表示されること。

### 5.3 要約サマリー出力と Issue #22 への報告
サマリーコマンドを実行して Markdown 形式の集計表を取得し、Issue #22 にコメント投稿します：
```sh
python -I tools/e2e_record/record.py summary docs/e2e/blank_results.json
```
