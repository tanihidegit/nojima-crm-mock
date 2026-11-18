# サンドボックス dry-run 証跡と、最初の LIVE 実行の手順・前提・撤去（Issue #22）

対象: CTO / PO。状態: **docs のみ**。この文書の作成中、**ネットワーク接続・資格情報の使用・テナントへのアクセスは一切行っていない**（資格情報の環境変数は未設定。下記 §1 の確認を参照）。サンドボックスサイトの作成は CTO の報告で、**当方では未検証**。実テナントの挙動に依存する記述は「未検証」と明記する。

- 対象 URL（allowlist に記載の承認済み URL。実在は未検証）: `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`
- 基準: `origin/main` @ `b3af19d`（#52 まで）
- 出力は件数・リスト名・列名・業務 ID のみ（顧客データの値は含まない。合成データ）

## 1. 「既定の dry-run は接続・通信を一切しない」ことのコード確認

| 対象 | 確認結果（コード読み） |
|---|---|
| `tools/provision/provision.py`（プランナー） | import は `argparse, hashlib, json, re, sys, urllib.parse` のみ（`:13-18`）。`socket`/`http`/`urllib.request`/`subprocess` なし。`main()`（`:318-`）はスキーマを読み、プランを出力し、`--check-site` は**ガードの判定だけ**（`--execute` は「ゲート判定にのみ影響。このツールは何も実行しない」）。**ネットワークコードが存在しない** |
| `tools/provision/Invoke-Provision.ps1`（実行側） | 既定は `-Execute` なし。`if (-not $Execute) { ... return }`（`:365-382`）で、**接続・モジュール読込みより前に終了**する。接続に関わる行は、すべてその `return` の後ろ: プローブ `Assert-NoRedirectBeforeConnect`（`:386`。`HttpWebRequest` を使う唯一の箇所）、`Import-Module PnP.PowerShell`（`:387`）、`Connect-PnPOnline`（`:388`）、接続後検証（`:389`）。`-Execute` には承認参照と `-ClientId` も必須 |
| `tools/loader/`（シード投入） | `loader.py` に `socket`/`urllib.request`/`http.client` の import なし（grep で確認）。CLI は既定が dry-run で、`--execute` は常に拒否（`EXECUTE_NOT_AVAILABLE`、`loader.py:333-336`）。ネットワークコードはローダーの外（`tools/sandbox_client/`）に分離されている |
| `tools/sandbox_client/run_sandbox.py`（Graph 実クライアント。#52） | `load` は `--execute` なしだと `loader.validate()` の結果を出力して**クライアントを作る前に return**（`:61-63`）。`GraphClient` の生成は `:66`（`--execute` 時のみ）。ネットワークを使うのは `discover`（`:42-`、`g.UrllibTransport()`、**トークン必須の read-only 操作**）と `load --execute` のみ。**今回は `discover` も `load --execute` も実行していない** |

資格情報の有無（実行前に確認）: `CRM_GRAPH_TOKEN`、`CRM_GRAPH_ACCESS_TOKEN`、`CRM_GRAPH_CLIENT_SECRET` などの環境変数は**未設定**（`env | grep -i "CRM_\\|GRAPH\\|AZURE\\|TOKEN\\|SECRET"` に該当する資格情報はなし。表示されたのは Orca/ツール側の内部変数のみで、SharePoint/Graph とは無関係）。したがって、仮に誤って live 経路に入っても認証できない。

## 2. 実行したコマンドと出力（すべて dry-run・ネットワークなし・資格情報なし）

### 2.1 プランナー（Python）
```
python -I tools/provision/provision.py --schema provisioning/schema/lists.json --out plan.json \
    --check-site https://nojimak.sharepoint.com/sites/nojima-crm-sandbox --allowlist tools/provision/allowed_sites.txt
GATE: dry-run:https://nojimak.sharepoint.com/sites/nojima-crm-sandbox        (stderr)  exit 0
```
- `tools/provision/allowed_sites.txt` の有効行は上記の 1 件のみ。
- プラン概要: `planVersion=1`、`destructive=false`、`dryRun=true`、`schemaSha256=8a6826b0f347e875925c046971ff1bd98dae2c4fd963d6db9798826bfc612c96`、**58 ステップ**。

| アクション | 件数 |
|---|---|
| `create_list` | 3（CustomersV1 → Properties → WorkHistory。Lookup の参照先を先に） |
| `add_field` | 30 |
| `set_index` | 20 |
| `create_view` | 5 |

**列（add_field）**（`*default` は Choice の既定値あり。値は出力しない）
- **CustomersV1（10列）**: CustomerId(Text), CustomerType(Choice), CustomerStatus(Choice), SalesRep(Text), Area(Text), RegisteredOn(DateTime), LastContactOn(DateTime), NameNormalized(Text), DedupState(Choice, **default**), MergedIntoId(Text)
- **Properties（6列）**: PropertyId(Text), CustomerCode(Text), City(Text), BuildingType(Choice), BuiltYear(Number), Customer(Lookup→CustomersV1)
- **WorkHistory（14列）**: WorkId(Text), CustomerCode(Text), PropertyCode(Text), ContractCode(Text), WorkClass(Choice), WorkType(Choice), StartDate(DateTime), CompletedOn(DateTime), WorkStatus(Choice), Amount(Currency), AssignedTo(Text), Source(Choice), Customer(Lookup→CustomersV1), Property(Lookup→Properties)

**インデックス（set_index、計20）**
- CustomersV1（6）: CustomerId(unique), CustomerStatus, SalesRep, Area, NameNormalized, DedupState
- Properties（4）: PropertyId(unique), Customer, CustomerCode, City
- WorkHistory（10）: WorkId(unique), Customer, CustomerCode, Property, PropertyCode, ContractCode, WorkClass, WorkType, CompletedOn, WorkStatus

**ビュー（create_view、計5）**: CustomersV1 に「顧客検索」「ステータス別」、Properties に「顧客別物件」、WorkHistory に「顧客別工事履歴」「進行中の工事」。

### 2.2 実行側（PowerShell 5.1）の dry-run（`-Execute`・`-ClientId` なし）
```
powershell -NoProfile -File tools/provision/Invoke-Provision.ps1 -PlanPath plan.json \
    -TargetSiteUrl https://nojimak.sharepoint.com/sites/nojima-crm-sandbox
DRY-RUN (no connection, no changes). Target accepted by guard: https://nojimak.sharepoint.com/sites/nojima-crm-sandbox
  [1] create_list CustomersV1
  [2] create_list Properties
  [3] create_list WorkHistory
  [4] add_field CustomersV1.CustomerId
  ... (58 行: [1]〜[58]) ...
  [56] create_view Properties/顧客別物件
  [57] create_view WorkHistory/顧客別工事履歴
  [58] create_view WorkHistory/進行中の工事
```
エラーなし。Choice の既定値は出力上 `[REDACTED]` に置換される（`#42` の方針）。

### 2.3 ローダーの dry-run（合成シード）
```
python -I tools/loader/loader.py --site https://nojimak.sharepoint.com/sites/nojima-crm-sandbox --allowlist tools/provision/allowed_sites.txt   exit 0
mode=dry-run  runId=51b685bfeedc10b5  targetUrlFingerprint=289655df536e  schemaSha256(先頭12)=317a2a2af517
1 CustomersV1  rows 13  wouldCreate 13  ids C1001 .. C1436
2 Properties   rows 20  wouldCreate 20  ids B0001 .. B0744
3 WorkHistory  rows 20  wouldCreate 20  ids W00001 .. W00584
合計 wouldCreate = 53
```
（ローダーの `schemaSha256` は `lists.json` のファイルバイトのハッシュで、プランナーのものは正規化後のスキーマのハッシュ。値が異なるのは仕様）

### 2.4 拒否の確認（ネガティブ）
| コマンド | 結果 |
|---|---|
| ローダー: `--site …/sites/nojima-crm-mock`（デモ） | `FAIL: site refused` / `SITE_REFUSED`、exit 1 |
| プランナー: `--check-site …/sites/other-sandbox` | `REFUSED: site is not in the allowlist`、exit 2 |
| ローダー: `--execute` | `EXECUTE_NOT_AVAILABLE`（実クライアントなしの CLI は常に拒否）、exit 1 |

## 3. 最初の LIVE 実行が行うこと（順序。**どれも未実行・未検証**）
live は 2 つの独立した段階で、**資格情報も別**（この点は §4 のブロッカー表を参照）。

**段階 A — Lists の作成（PnP.PowerShell。サイトの所有者/管理者による対話サインイン）**
`Invoke-Provision.ps1 -PlanPath plan.json -TargetSiteUrl <URL> -ClientId <Entra アプリ> -Execute -ApprovalRef 'PO-APPROVED:#22-issuecomment-<id>'`
1. ガード: allowlist 完全一致、デモ/ルート拒否、承認参照の書式、`-ClientId`。
2. 接続前プローブ（リダイレクト非追従。3xx は Location が承認 URL と一致しない限り拒否）→ `Connect-PnPOnline -Interactive` → **接続後に `Get-PnPWeb.Url` を検証**（不一致なら切断して書込み前に停止）。
3. 58 ステップを順に（既存は `skipped-exists`、削除系 cmdlet は無い）: `create_list` ×3 → `add_field` ×30（Choice の既定値あり列は XML で作成。Lookup は親リスト作成後）→ `set_index` ×20（**同一 run で作成した列のみ**）→ `create_view` ×5。
4. 変更ログ（JSONL。値・承認参照は `[REDACTED]`）を `tools/provision/out/`（Git 管理外）へ。**再実行で全件 `skipped-exists` になるか**を確認（未検証）。

**段階 B — シード 53 行の投入（Graph。`tools/sandbox_client`。#52）**
1. `python -I tools/sandbox_client/run_sandbox.py discover`（**read-only**）: allowlist の唯一のサイトを解決し、サイトコレクション GUID と Web GUID を表示（識別子で秘密ではない）。
2. 管理者が GUID を確認し、レビュー済みの pin ファイルを作る（URL + 2 つの GUID）。
3. `python -I tools/sandbox_client/run_sandbox.py load --pin pin.json --approval PO-APPROVED:#22-issuecomment-<id>`（既定 dry-run。`DRY-RUN OK` と行数 13/20/20 のみ）。
4. 同コマンドに `--execute`: `loader.execute()` が承認参照・allowlist（コミット済みファイルから毎回読込み）・データの再検証（13/20/20）→ `connect` → **接続後の自己検証（URL + GUID の pin）** → preflight の読み取り（既存と差分があれば CONFLICT で書込み前に停止）→ **53 件を依存順（顧客 13 → 物件 20 → 工事履歴 20）に create** → `disconnect`。再実行は 0 件作成（読み戻しの行 hash が同一なら skip）。
5. 結果の件数のみ（値なし）を Issue #22 に記録。以降は #48 のランブック（V1〜V24）で実機確認。

## 4. 前提条件チェックリスト（すべて未実施。満たすまで live を実行しない）
**承認（PO）**
- [ ] **EG1/G2**: サンドボックスの最終承認（Issue #22 のコメント）と、承認参照 `PO-APPROVED:#22-issuecomment-<id>`。
- [ ] **最初の live 実行への PO の「実行してよい」**（段階 A と段階 B のそれぞれ。EG8 / A9 / A11）。**EG9**: 撤去期限と削除承認者（資格情報の失効日もこれ以内）。
- [ ] 実行者（最小人数）の指名。

**資格情報・権限（管理者。詳細は #53 の `docs/realclient/` の PO/管理者向けチェックリスト）**
- [ ] サンドボックス専用の Entra アプリ 1 つ。Graph の**アプリケーション権限は `Sites.Selected` のみ**（`Sites.ReadWrite.All`/`FullControl.All` 等は付与しない）。サイト 1 件にだけ `write`（またはより狭いロール）を付与。他サイト（デモ含む）に届かないことを管理者が read-only で確認（付与方法・効き方は**未検証**）。
- [ ] 段階 B の Graph アクセストークン: 実行者が環境変数で**実行時にだけ**渡す（引数・ファイル・Git・ログに書かない）。
- [ ] 段階 A の PnP 用: 対話サインインするサイトの所有者/管理者のアカウントと、PnP 用の Entra アプリの `-ClientId`（管理者同意の要否と実施者は**未確認**）。
- [ ] PnP.PowerShell 7.x の導入（G8）。

**固定値の承認記録**
- [ ] サイトコレクション GUID と Web GUID（`discover` の出力を管理者が確認）。テナント ID。
- [ ] pin ファイル（#53 の方式では `expected_site.json`）の **SHA-256 を承認記録（Issue #22）に記録**。実行時は一致を確認する（#53 のエントリポイントでは `--expected-config-sha256` 必須。`run_sandbox.py` の pin ファイルは SHA 照合を持たないため、レビュー済みコミットで固定する）。
- [ ] デモサイトの基準値（EG10: 件数 5/6/4/4/5・権限グループ）を、テナント変更の前に閲覧のみで記録。

**不整合の指摘（要解消。ブロッカー）**
| # | 内容 | 影響 |
|---|---|---|
| 1 | **main の live 経路は `tools/sandbox_client/run_sandbox.py`（#52、トークンは環境変数 `CRM_GRAPH_TOKEN`、pin ファイル）**。#53（`tools/realclient/`）は別実装で、`CRM_GRAPH_ACCESS_TOKEN` 等とゲート変数 `CRM_REALCLIENT_LIVE` を使う。 | どちらか**1つ**に統一しないと、管理者に渡す資格情報・手順が食い違う。統一後に checklist の変数名を合わせる |
| 2 | #53 の PO/管理者向けチェックリスト（`docs/realclient/CREDENTIALS_CHECKLIST.md`）は、リポジトリの `.gitignore` の `*credential*` に一致するため、**#53 のコミットに含まれていない**（設計書は参照しているのに存在しない）。 | ファイル名を変える（例 `PO_ADMIN_CHECKLIST.md`）か `git add -f` で追加する必要がある。本書 §4 に同内容を要約した |
| 3 | 段階 A（PnP の対話サインイン）と段階 B（Graph トークン）は**資格情報が別**で、段階 A の管理者同意・アカウントは**未確認** | 段階 A を手動 UI での List 作成に置き換える案（ENV_PLAN §11）も残る |

## 5. 撤去・ロールバック（サンドボックスサイトのみ。デモ/本番/他サイトには触れない）
- ローダーも実行側も**削除しない**（create 系のみ。更新・削除のコードを持たない）。失敗時は直ちに停止し、後続の段階に進まない。作成成功分は変更ログ（段階 A の JSONL）と、投入件数の記録（段階 B）で確認する。
- **優先: サンドボックスサイト全体を管理者が削除**（ENV_PLAN §7。削除済みサイトの保持日数・復元は**未検証**。完全削除は PO 承認後）。**削除前に、管理センターで対象の URL とサイト GUID が承認記録と一致することを確認**し、一致しなければ削除しない（デモ/本番の取り違え防止）。
- サイトを残す場合: サイト所有者が UI で、本 run が作成した List（変更ログに `created` と記録されたもの）だけを削除し、ごみ箱を空にする。親子順は WorkHistory → Properties → CustomersV1。`skipped-exists` のものは本 run の作成物ではないため削除しない。
- 期限（EG9）までに: アプリの `Sites.Selected` 付与の取消し、アプリ登録とシークレット/トークンの失効・削除。
- 撤去後に、デモサイトの基準値（EG10）が不変であることを閲覧のみで確認。

## 6. 未検証事項
サイトの実在（CTO の報告のみ）、`Sites.Selected` の付与と効き方、Graph の応答形式（複合サイト ID・Lookup 書込み・日付/通貨の読み戻し）、PnP の対話サインインと管理者同意、`set_index` の再実行時の挙動、削除済みサイトの保持日数、段階 A の再実行（冪等性）。いずれも read-only の確認（`discover`）と、承認後の最初の live 実行で確認する。
