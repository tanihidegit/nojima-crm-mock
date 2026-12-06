# HIGH 領域の主要コードパス (新規 Ongoing 担当者向け)

- 基準: `origin/main` = `f9c721c`。**読むための地図であり、仕様の正は各 PR 本文・`docs/*`・コード**。行番号は載せない(変わるため。関数名・定数名で検索する)。
- 棚卸しは [HIGH_INVENTORY_1125.md](HIGH_INVENTORY_1125.md)、次の計画は [NEXT_HARDENING_PLAN.md](NEXT_HARDENING_PLAN.md)。
- 共通の安全前提: 合成データのみ・検証(sandbox)サイトのみ・デモ/本番サイト(`nojima-crm-mock`)は hard-deny・実通信はゲート(`CRM_SANDBOX_LIVE`)と承認参照(`PO-APPROVED:…`)が揃うまで行わない。

## 全体の流れ(どこで何が守られるか)
```
lists.json ──provision.py(build_plan)──> plan.json ──Invoke-Provision.ps1──> SharePoint(List/列/ビュー作成)
     │                                        (dry-run 既定 / -Execute は承認参照が必要)
     └──loader.validate()──> 行検証 ──loader.execute()──> GraphClient ──> SharePoint(行の create-only)
                                (site_guard 経由で allowed_sites.txt を毎回再読込)   ↑ run_sandbox.py(RunLock・pin・arming)
contract.py: lists.json から UI 用データ契約(docs/contract/crm_contract.json)を生成・検証(単一ソース=schema)
```

## 1. tools/provision
ファイル: `provision.py`(Python・ネットワーク無し)、`Invoke-Provision.ps1`(PnP.PowerShell・**同じガードを PS 側で再実装**)、`allowed_sites.txt`、`test_provision.py`。

| 主要パス | 何をするか | 注意点 |
|---|---|---|
| `provision.py: normalize_site_url` → `check_site` → `authorize` | https のみ・禁止文字拒否・ポートは 443 のみ・パスの多重エンコードを安定するまでデコード・`..`/空セグメント拒否。テナントルートと `/sites/nojima-crm-mock` は hard-deny。対象は厳密に `/sites/<name>` | allowlist に何を書いてもデモ/ルートは通らない(コード側で拒否) |
| `provision.py: parse_allowlist` / `load_allowlist` | 1 行 = 完全一致の URL。`*` 不可。サイト名は `sandbox` を含み `mock` を含まない。UTF-8 は厳格 | 不正行が 1 行でもあれば例外(部分適用しない) |
| `provision.py: check_approval` / `Invoke-Provision.ps1: Assert-ApprovalRef` | `-Execute` は `PO-APPROVED:<issue/comment ref>`(数字を含む)が必要 | 正規表現は Python と PS で同一内容を保つ |
| `provision.py: validate_schema` / `build_plan` | `schemaVersion==1` 検証。**List 依存順に決定的な plan** を生成(`create_list`/`add_field`/`set_index`/`create_view`)。`planVersion:1`・`schemaSha256`・`dryRun:true` を持つ。destructive な操作は無い | plan は冪等・削除なし。#101 では 66→79 ステップ(追加 13・既存 66 は内容/順序不変) |
| `Invoke-Provision.ps1: Assert-PlanShape` | `planVersion`・各 step の `seq` の型/値を検証 | **#85(PS7 Int64)**: 下記 |
| `Invoke-Provision.ps1: Assert-PlanValues` | 名前(`^[A-Za-z][A-Za-z0-9_]{0,31}$`)・型・Choice・Lookup・default・表示名の制御文字を XML/URL に埋め込む前に検証 | `rowLimit` は 1〜5000 |
| `Invoke-Provision.ps1: Assert-SiteAllowed` / `Assert-NoRedirectBeforeConnect` / `Assert-ConnectedWebMatchesTarget` | 接続前の allowlist 照合、接続前のリダイレクト確認、接続後に実際の接続先が対象と一致するか再確認 | 実機挙動は**未検証**(`PROVISIONING_RUNBOOK` Known limits) |

### #85: PS7 の Int64 修正
- 原因: PowerShell 7 は JSON の整数を `Int64` で読むため、旧検証 `-isnot [int]` が `planVersion`/`seq` を拒否し、接続前に `PLAN_UNSUPPORTED_VERSION` で失敗していた(`-Execute` も同じ検証が前にあるため pwsh 7 では実行不可)。
- 修正: `Assert-PlanShape` の 2 箇所(`planVersion`・step `seq`)を `([int] または [long])` に変更。**値検査(`-ne 1`・連番一致)は不変**。double(`1.0`)・文字列(`"1"`)・bool は引き続き拒否(fail-closed)。
- テスト: `test_provision.py` の `PlanIntegerTypeTests`(実プランの dry-run、pwsh が Int64 で読む前提の固定、`planVersion`=1.0/"1"/2/true/巨大値、`seq`=1.0/"1"/欠番の拒否)。同 PR で `tools/ci/run_all_tests.py` の provision xfail を除去。
- 触るときの注意: 型許容を広げる変更は「他の検証を緩めていないか」が毎回のレビュー観点(#85 本文)。

### #88: `decode_ps_output`(テストヘルパー)
- 場所: `test_provision.py` の `decode_ps_output(data, fallback_encodings=None)`(**本番スクリプトではなくテスト内**)。
- 動作: UTF-8 厳格 → Windows ANSI(`locale.getpreferredencoding`・`mbcs`・`cp932`)の厳格デコード → 失敗時は `errors='replace'` の文字列に生バイト列の repr を付けて返す(テストが明示的に落ちるように)。
- #88 の要点: runner(windows-latest)の ANSI CP は cp1252 で、`mbcs` が全バイトをデコードできてしまい 2 テストが落ちていた(ja-JP/cp932 のローカルでは再現しない)。`fallback_encodings` を追加し、該当 2 テストだけ `["cp932"]` を明示。**省略時の動作は従来どおり**。#85 で xfail が外れて顕在化した潜在不具合(#85 起因ではない)。

### allowed_sites.txt の現在の設計
- 内容: コメント 7 行 + サイト **1 行**(`https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`。2026-11-18、PO が作成・確認(外部共有 OFF・合成データのみ)と CTO 指示のコメント)。
- 読み手は 3 つ: `provision.py`(`--allowlist` 指定)、`Invoke-Provision.ps1`(`Get-AllowlistPatterns`、既定でスクリプトと同じフォルダ)、`tools/loader/site_guard.py`(`ALLOWLIST_PATH` に**固定**・呼出し側がパスやパターンを渡す口は無い。`execute` 内で毎回読む)。
- `run_sandbox.py: _only_site()` は allowlist が**ちょうど 1 行**でなければ `ALLOWLIST_INVALID`。
- 変更は「レビュー済みコミット」だけ(手元編集不可。`PNP_STAGE_A_RUNBOOK` 2-A、S4)。`land_check` は `allowed_sites.txt` を HIGH 扱いにする。

## 2. tools/sandbox_client
ファイル: `graph_client.py`(Graph 書込クライアント、stdlib のみ)、`run_sandbox.py`(運用者の入口: `discover` / `load`)。設計は `graph_client.py` の docstring が `docs/realclient/REAL_CLIENT_DESIGN.md`(PR #47)を参照するが、**そのファイルは main に存在しない**(`docs/realclient/` は `ACCESS_CHECKLIST.md` と `PNP_STAGE_A_RUNBOOK.md` のみ)。本節はコードの docstring を根拠にした。

| 主要パス | 何をするか |
|---|---|
| `graph_client.arm(environ)` | `CRM_SANDBOX_LIVE=I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX` が必要で、`CI` 等の環境変数があれば拒否(`NOT_ARMED`)。実 transport は arming トークン無しでは送信できない |
| `UrllibTransport.request` / `_send` | Graph ホスト(`graph.microsoft.com`)以外は `TRANSPORT_HOST_REFUSED`。リダイレクト追従なし・環境プロキシ無視・本文サイズ上限(5MiB)・総期限(既定 120s)。失敗は例外の中身を出さず固定コードで投げ直す |
| `GraphClient.connect` / `_resolve` / `_verify_site` | 実際に解決したサイトの URL と site/web GUID が pin(`SiteExpectation`)と一致しなければ、読み書きの前に拒否 |
| `GraphClient.create_item` / `_find` / `_remember` | create-only。タイムアウトした POST は**盲目的に再送せず**、先に読み戻して確認(冪等性)。再試行は有限(429/503 は Retry-After を尊重) |
| `run_sandbox.read_pin` | pin ファイルは厳密なキー(`url`/`site_guid`/`web_guid`)・重複キー拒否。`--pin-sha256` が承認記録の SHA-256 と一致しなければ拒否(trust-on-first-use は不可) |
| `run_sandbox.load` | `--execute` でなければ dry-run(transport を作らず何も送らない)。`--execute` は pin SHA・承認参照・arming・`RunLock` が全て必要 |

### #73: RunLock(自分のロックだけを解放)
- 問題(#57 round3 MINOR 2): 旧 `__exit__` が「パス上にあるもの」を無条件に削除し、ロックが置換されると第三の実行が取得できた。
- 現行実装(コードの docstring): canonical lock path は `tools/sandbox_client/.sandbox_run.lock`(`run_sandbox.py` と同じディレクトリ)であり、**リポジトリ checkout 内**にある。Git 管理外/ignore 対象であっても repository 外ではない。ロックは nonce 名の 1 ファイル(PID と UTC 開始時刻)を含む**ディレクトリ**で、公開は「完全に作った private ディレクトリを lock パスへ 1 回の atomic rename」。
  - 取得: パスに**何か**(ファイル・ディレクトリ・宙に浮いたリンク含む)あれば `RUN_LOCKED`(フェイルクローズ)。
  - 解放: 自分の nonce ファイルを unlink(置換されていればその名前は解決されないので何も消さない)→ リンク/reparse point でなければ `rmdir`(空でなければ失敗して残す=他人のロックは消さない)。
  - `RUN_LOCKED_HINT`: 強制削除は PID の生存確認(`tasklist`/`ps -p`)と他の操作者がいないことの確認後のみ。手順は `docs/realclient/ACCESS_CHECKLIST.md`。
- 注意: #73 本文は「PID・UTC・nonce を持つ**ファイル**」と記載するが、マージされた内容(`4b47960`)は既に**ディレクトリ型**で現行コードと同じ。本文が古い。実装の正はコード。
- 運用制約との不一致: Issue #57 はリポジトリ/共有フォルダー外の操作者専用ロック領域を要求するが、現行コードは checkout 内の上記パスを固定使用する。これは文書変更だけでは解消できず、外部の操作者専用パスを使うコード変更と独立レビューが必要。解消までは「repository 外の lock を使用」と案内したり、この要件を満たすと扱ったりしないこと。
- 既知の残件: **Issue #75**(unlink 後〜rmdir 前の異常終了で空ロックディレクトリが残る。安全側に倒れるだけ。PO 決定で許容)。

### #74: watchdog(ヘッダ/本文 read の期限切断)
- 修正済みの挙動: `_Watchdog` は期限到達時に追跡中の全 socket を `shutdown` し、`_WatchedHTTPSHandler` は HTTPS 接続・TLS handshake が終わった後に socket を watchdog へ登録する。従って headers を読む `open()` 中の trickle も期限到達で切断される。本文は `read1()` 後に期限を確認する。watchdog はリクエストを処理するスレッドごと(`threading.local`)で、`_send` の `finally` で停止する。
- 限界: 120 秒は既定の総期限設定だが、hard wall-clock 上限ではない。**DNS 解決は watchdog/socket timeout の対象外**。TLS handshake 中は socket 未登録なので watchdog による切断対象外だが、接続処理には `min(timeout, deadline)` の socket timeout が渡される。既に追跡中の socket は期限で shutdown され、header/body の読み取りを中断する。
- テスト: `tests/test_watchdog.py`(7 件、オフライン)。実ソケットでの検証は未実施。

## 3. tools/loader
ファイル: `loader.py`(検証と execute)、`site_guard.py`(provision のガードを import)、`client.py`(抽象 `Client`・テスト用 `FakeClient`)。**ネットワークコードは無い**(実クライアントは `sandbox_client`)。

| 主要パス | 何をするか |
|---|---|
| `loader.load_schema` / `validate` | `lists.json` と `provisioning/sample/*.csv` を読み、ヘッダ完全一致・必須・ID 形式(`[CBW]\d{4,}`)・重複・Choice 値・日付(ISO)・数値・親参照・コード列の整合・合成マーカー(`架空`)・PII 形式拒否を検証。1 件でも失敗すれば `LoaderError`(fail closed) |
| `loader._convert` | 値の型変換。**Choice / DateTime / Number・Currency のみ検査**し、それ以外(Text・**Note** 含む)は素通し |
| `loader.execute(client, site_url, approval_ref)` | 呼出し側のオブジェクトを信用せず、**毎回生の入力から信頼を再導出**(client は `Client` か、承認参照の書式、`site_url` は素の `str` で allowlist 通過、行は `validate()` で再構築、`connect` 後に `connected_site_url` が一致)。事前に全行を読み、既存かつ内容が違えば `CONFLICT`(1 件も書かない)。create のみ・upsert なし。例外は固定コードに変換 |
| `site_guard._load` / `_wrap` | `tools/provision/provision.py` を動的 import して使用。読込不可なら全拒否。元ガードの文言(入力を含み得る)は伝播させず `"guard refused the input"` に統一 |

### #101: Note 型検証(場所の注意)
- **loader ではなく `tools/contract/contract.py` の `_check_value`**。`type == "Note"` は `str` かつ `len <= MAX_NOTE`(20000)で、他は `FIELD_TYPE`。対象は `CustomersV1.LastContactNote`(UI 契約側の DTO 検証)。他の型の挙動は不変。
- loader 側の #101 の変更は fixtures(`lists.json`・`customers.csv`・`work_history.csv`)のみ。`loader._convert` には Note 検証は無い(inventory H-8)。
- `tools/schema_diff/schema_diff.py` は SharePoint の列定義から `allowMultipleLines is True` を `Note`、それ以外を `Text` と読む。

## 4. provisioning/schema/lists.json
実在パスは `provisioning/schema/lists.json`(`schema/` ではない)。`schemaVersion: 1`、3 List(`CustomersV1` 12 列・`Properties` 7 列・`WorkHistory` 24 列、計 43)。各列は `internalName`/`displayName`/`type`/`required`/`indexed`/`unique`/`choices`/`lookupList`/`lookupField`。**単一ソース**: contract・provision plan・loader の ヘッダ検証・schema_diff の期待値・seed(`gen_seed.py` の HEADERS)・サンプル CSV・loader fixtures がここに追随する。

| 追加 | 列 | 型・性質 | 由来 |
|---|---|---|---|
| **#89** | `WorkHistory.SalesRecordedOn`(売上計上日) | DateTime・任意・indexed・非 unique(`CompletedOn` と同形) | PO 決定 #6。売上計上日と完成引渡日は**別項目**(#87 で一致検査を撤去) |
| **#89** | `CustomersV1`/`Properties`/`WorkHistory` の `RunId`(実行ID) | Text・任意・indexed・非 unique | 決定 #8(部分ロールバック=RunId で該当実行分を抽出)。docs/verify §7.4 の提案 |
| **#101** | `WorkHistory`: `OpportunityPhase`・`OpportunityExpectedCloseOn`・`ContractStatus`・`ContractSignedOn`・`PlannerName`・`DesignerName`・`AfterServiceStatus`・`AfterCompletedOn` | Choice(3)・DateTime(3)・Text(2)。すべて任意・default なし。indexed は `OpportunityExpectedCloseOn`・`ContractSignedOn`・`PlannerName`・`DesignerName` の 4 本 | Issue #95(Salesforce 廃止移行 第 1 弾) |
| **#101** | `CustomersV1.LastContactNote`(最新連絡メモ) | Note(複数行)・任意 | 同上。検証は contract の `MAX_NOTE` |

- 運用ルール(#89・#101 で踏襲): **追加のみ**(既存列の削除・型変更・順序変更・List 再作成なし。fields 末尾に追記)、必須化・空欄 fail-closed はしない、実機適用は #11 承認後、派生ファイル(contract・サンプル・fixtures・`gen_seed.py`)を同 PR で更新。
- 既存列の保護: #101 のテストが既存列の定義を **sha256 の指紋**で固定し、変更・並べ替えがあれば失敗する(`SalesforceRetirePhase1SchemaTests`)。
- 派生物の再生成: `tools/contract/contract.py --emit` / `--check`、`tools/seed/gen_seed.py`。
- plan 側の確認: `provision.py build_plan` の差分が「`add_field` と `set_index` のみ・削除 0・`destructive:false`」であること(#89: 58→66、#101: 66→79)。
- 実機に先に UI contract を出すと、未適用の List に存在しない列を問い合わせてエラーになり得るため、**contract(UI)の反映は列適用と同順序**(#89 レビュー観点)。
- `tools/mapping/legacy_to_seed.py` は seed のヘッダを `lists.json` から導出するため、列追加後は seed に空の新列が出る(値は出さない)。

## 5. 変更するときのチェックリスト(HIGH 領域共通)
1. PR タイトル/本文に `HIGH・要独立レビュー` と HEAD SHA を書く(#85・#89・#101 の様式)。マージはしない。
2. 変更範囲の宣言(どの HIGH ファイルを触り、何を触らないか)。
3. 旧実装/旧 main に対して**新テストが落ちること**を確認して記録する(#85・#87・#101)。
4. 実通信・実データ・本番展開・権限変更なし。実機適用は #11 承認後。
5. `python -I tools/ci/run_all_tests.py` の結果を記録(ローカルでブラウザ依存の 4 件が落ちる場合は、main でも同結果であることを併記。#85・#89・#101)。
6. HIGH ファイル判定は `land_check` の `HIGH_PREFIXES`/`HIGH_FILES` と、PR タイトルの `HIGH`。`lists.json` と `tools/contract/` は機械判定外(自己申告)。
