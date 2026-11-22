# 段階 A 実行ランブック: PnP 対話サインインで sandbox に Lists を作る（PO 自身が実行）— Issue #60 / #22

> **【PO決定（2026-11-22）: 11/30 前は実施しない】** 段階 A・seed・Graph・列の実機適用（PO決定 #10・#11、`SalesRecordedOn`／`RunId`）は **11/30 後**とする（[Issue #60 コメント『PO決定 (2026-11-22, はい・おすすめで)』](https://github.com/tanihidegit/nojima-crm-mock/issues/60#issuecomment-7075615112)）。11/30 前は live を行わず、必要なら手動UIでの判断とする。本書は **11/30 後に PO が段階 A を行う場合の手順書**として残す（前提: 実機の既存合成データが限定利用に足りること。足りなければ撤回）。

> **最初の live 実行はこのドキュメントでは行わない。PO 承認後のみ。**
> この文書は PO が自分で実行するための手順書で、作成者（AI）はテナントに接続していない。`-Execute` と、その直前の事前接続確認（§5 の「停止点」を満たした後にだけ実施）は、**初回 live GO（[PO 決定 #11](../go-nogo/PO_DECISIONS_2026-11-22.md)）の個別承認が出るまで実行しない**。2026-11-22 時点で #11 の承認は**未付与**。

- 位置づけ: [ACCESS_CHECKLIST](ACCESS_CHECKLIST.md)（必要なもの）と [PROVISIONING_RUNBOOK](../impl/PROVISIONING_RUNBOOK.md)（ツール仕様）を**再掲せず**、PO の実行順序と停止点だけをまとめる。
- PO 決定（2026-11-22）: sandbox 資格情報の経路は **PnP 対話サインイン**（PO 決定 #9 の推奨 A）。実行は PO 自身。
- 確認した基準: `origin/main` = `6d21d73`（2026-11-22 に更新。初版は `c913ac8`）。「確認済み」はこの SHA のソースを読む／オフラインでドライランを実行して得た事実のみ。テナントの状態・同意・権限・ライセンスは**すべて未確認**。
- 禁止（変更しない）: 実顧客データ、旧デモ `nojima-crm-mock`、テナントルート、権限・資格情報の付与変更、`tools/`・`schema/` のコード。**資格情報・トークン・ClientId の値は、コマンド履歴・Issue・チャット・ログ・このリポジトリのどこにも書かない**（ClientId は秘密ではないが、記録しない運用に統一）。

---

## 0. 重要な既知事項（先に読む）

| # | 事実 | 状態 | PO への影響 |
|---|---|---|---|
| K1 | `Invoke-Provision.ps1` が PowerShell 7 の `ConvertFrom-Json`（整数を Int64 で返す）で `planVersion`／`seq` の検証に失敗し、ドライラン・`-Execute` が `PLAN_UNSUPPORTED_VERSION` で停止していた件。**#85（`77624a6`）で `origin/main` では解消**（Int32／Int64 のみ許容、他の検証は維持。`tools/` の HIGH 変更）。#85 の独立レビューが `pwsh 7.7.0` と `powershell.exe 5.1` の双方でドライランが通ることを確認（PASS、記録は PR #85）。 | **解消（main）。作成者の環境での再確認は未実施** | 実行前に、**PO が自分の PowerShell 7 で §3 の 3) を実行して通ることを確認する**（S9）。通らなければ停止。7.7.0 以外の 7.x の挙動は**未確認**。 |
| K2 | sandbox の 3 リストは CTO 報告で「作成済み」。**当チームは未検証**（[REAL_E2E_PLAN](../e2e/REAL_E2E_PLAN.md)）。 | **未確認** | 既にあるなら、`-Execute` は全ステップが `skipped-exists`（作成なし）になる。**インデックスは「同じ実行で作った列」にだけ付く**（`set_index` は既存列なら `skipped-preexisting-field`）。つまり**既存リストにはインデックス・一意制約・ビューが後から付かない**。段階 A の `-Execute` で何を達成したいかを §2-C で先に決める。 |
| K3 | `-Execute` は接続前に対象サイトへ **HEAD リクエストを 1 回送る**（リダイレクト検査。`Assert-NoRedirectBeforeConnect`）。ドライランでは送らない。 | 確認済み（ソース） | 「実通信なし」はドライラン（`-Execute` 無し）にだけ当てはまる。 |
| K4 | Entra アプリの管理者同意が済んでいるか、同意主体は誰か。 | **未確認**（リポジトリに証跡なし） | §1-B で確認。取れない場合は PO 決定 #9 の B（手動 UI で作成）に切り替える。 |

| K5 | `provisioning/schema/lists.json` に `SalesRecordedOn`（WorkHistory、任意列）と `RunId`（3 List）が**定義済み**（#89、`main` に merge 済み）。計画にはこれらの `add_field`／`set_index` が含まれる（66 ステップ）。 | 定義は確認済み。**実機への適用は未実施・未確認** | 実機への列適用は **11/30 後**で、**初回 live 承認（#11）・RunId（#8）と同時承認**まで行わない（PO決定）。既存リストに対して `-Execute` が新しい列を追加できるか、追加された列にインデックスが付くかは**未確認**（K2 の既存列の挙動のみソースで確認）。手動UI での追加の可否・手順も未確認。 |
---

## 1. 事前チェック（読み取り・ローカルのみ。テナントを変更しない）

### 1-A. 対話サインインできること（sandbox 所有者）
- [ ] 実行者は **sandbox サイト `/sites/nojima-crm-sandbox` の所有者（または Manage Lists / Design 権限）のアカウント**で、ブラウザから対話サインインできる。他サイトの権限は不要・付与しない。
- [ ] 確認方法（読み取りのみ）: そのアカウントでブラウザから sandbox サイトを開き、**アドレスバーが sandbox の URL であること**を確認する。サイト設定の変更はしない。**旧デモ（`nojima-crm-mock`）は開かない**。
- [ ] 実行者は **1 名**。同時に別の人・端末・ジョブがテナントへ書き込まないこと。

### 1-B. PnP の ClientId と管理者同意（値は書かない）
- [ ] PnP.PowerShell 用の Entra アプリ登録（公開クライアント・委任権限）が**あるか**を、Entra 管理センターの「アプリの登録」で確認する。**ClientId の値はコピーして貼らない**（実行時に自分で入力する。ここ・Issue・チャットに書かない）。
- [ ] 同意状況の確認方法: Entra 管理センター → 対象アプリ → 「API のアクセス許可」で、必要な委任権限の「状態」に管理者同意済みの表示があるか、またはテナント管理者に同意状況を確認する（画面の文言はテナントで異なる可能性があり**未確認**）。
- [ ] 必要な委任権限の**具体的な一覧は、このリポジトリのどこにも定義がない（未確認）**。`PROVISIONING_RUNBOOK` は「PnP が必要とする SharePoint の委任権限」としか書いていない。管理者が PnP.PowerShell の公式手順で確認する。
- [ ] 結果は「同意済み / 未同意 / 不明」の 3 択だけを Issue #22 に記録する（§7 のテンプレート）。**未同意・不明なら §5 の停止点で止まり、`-Execute` に進まない**。

### 1-C. ローカル環境
- [ ] リポジトリが `origin/main` の最新で、作業ツリーが clean（`git fetch` → `git status`）。
- [ ] Python 3 が使える（`python -I` を使う）。
- [ ] ドライラン用: `pwsh`（PowerShell 7）または `powershell.exe`（5.1）。K1 は main で解消済み（#85）で、どちらでも通る想定。
- [ ] `-Execute` 用（承認後のみ）: PowerShell 7 と PnP.PowerShell 7.x（G8）。導入の可否・バージョンは**未確認**（作成者の環境には未導入）。K1 は main で解消済みだが、S9 の確認（自分の PowerShell 7 でドライランが通る）が済むまで `-Execute` は実行しない。

---

## 2. 実行前に PO が決めること（コマンドを打つ前）

- [ ] **2-A**: sandbox の URL が `tools/provision/allowed_sites.txt` の 1 行と**文字まで同一**（`nojima`。綴り違いは不一致で拒否される）。ファイルは参照のみ。編集が必要なら**レビュー済みコミット**で行い、手元では編集しない。
- [ ] **2-B**: 作成予定の中身は `provisioning/schema/lists.json` の 3 リスト（`CustomersV1` / `Properties` / `WorkHistory`）。**追加のみ**（削除・変更なし。既存は `skipped-exists`）。
- [ ] **2-C**: K2 の確認。ブラウザ（読み取りのみ）で、sandbox の 3 リストが既にあるか見る。ある場合は、`-Execute` が実質 no-op であること、インデックス・一意制約・ビューが付かないことを理解したうえで、**「段階 A の `-Execute` を行う意味があるか」を PO が判断**し、Issue #60 に記録する。あるのにインデックス等が未設定の場合の扱い（手動 UI など）は、このリポジトリでは**未定**。
- [ ] **2-D**: EG10（デモサイトの基準値の記録）を、テナントを変更する前に閲覧のみで済ませる（[ACCESS_CHECKLIST](ACCESS_CHECKLIST.md)）。

---

## 3. ドライランだけで確認する手順（ネットワークなし）

リポジトリのルートで実行する。以下はすべてローカル処理で、テナントには接続しない（`-Execute` を付けない）。コマンドは `main` = `6d21d73` のソース・`--help` 相当の引数定義で確認した。

```powershell
# 1) 計画の生成（検証あり。出力先は Git 管理外）
New-Item -ItemType Directory -Force tools/provision/out | Out-Null
python -I tools/provision/provision.py --schema provisioning/schema/lists.json --out tools/provision/out/plan.out.json

# 2) サイトのゲート確認（allowlist 照合のみ。ネットワークなし）
python -I tools/provision/provision.py --schema provisioning/schema/lists.json --out tools/provision/out/plan.out.json --check-site <sandbox-url> --allowlist tools/provision/allowed_sites.txt

# 3) 実行ツールのドライラン（既定。接続も変更もしない）
powershell.exe -NoProfile -File tools/provision/Invoke-Provision.ps1 -PlanPath tools/provision/out/plan.out.json -TargetSiteUrl <sandbox-url>
```

- 3) は `pwsh`（7）でも `powershell.exe`（5.1）でも通る想定（K1 は #85 で解消。#85 の独立レビューが `pwsh 7.7.0`／5.1 で確認）。`-Execute` は PnP.PowerShell の前提で **PowerShell 7（`pwsh`）**を使うため、ドライランも `pwsh` で通ることを S9 で確認する。他の 7.x は**未確認**。
- `<sandbox-url>` は `https://<tenant>.sharepoint.com/sites/nojima-crm-sandbox` の形（2-A の行と同一）。

### 期待される出力（`6d21d73`。手順 1) は作成者のローカルで再実行して確認、2)・3) は初版（`c913ac8`）での確認結果）

| 手順 | 期待 | 異常のとき |
|---|---|---|
| 1) | 終了コード 0。`plan.out.json` に `planVersion: 1` / `destructive: false` / `dryRun: true` / `schemaSha256`（観測値 `2221ca07…bd85c3`、`6d21d73` の `lists.json` に対する値。値が違えば `lists.json` が変わっている）、`steps` **66** 件（`create_list` 3 / `add_field` 34 / `set_index` 24 / `create_view` 5。初版の 58 件は `SalesRecordedOn`・`RunId` の定義追加（#89）前の値）。リスト順は `CustomersV1`, `Properties`, `WorkHistory` | `REFUSED: …`（終了コード 2）。スキーマ不備。中止して報告 |
| 2) | 標準エラーに `GATE: dry-run:<sandbox-url>`、終了コード 0 | `REFUSED: …`（終了コード 2）。allowlist 不一致・デモ/ルート拒否など。**回避せず中止** |
| 3) | `DRY-RUN (no connection, no changes). Target accepted by guard: <sandbox-url>` と `[1] create_list CustomersV1` … `[66] create_view …` の 66 行。Choice 既定値は `(default=[REDACTED])` と表示 | `GUARD: …` / `PLAN_*` で例外終了。`PLAN_UNSUPPORTED_VERSION` は K1 の再発（#85 で解消済みのはずなので、`tools/provision` の版を確認して報告）。いずれも**接続前**の拒否 |

- 3) のビュー名（日本語）は、コンソールの文字コード次第で文字化けして見える。ドライランの合否には影響しない（表示のみ。**実際の端末では未確認**）。
- 拒否の確認（任意・ネットワークなし）: `--check-site` に旧デモ URL を渡すと `REFUSED: demo/production site is hard-denied`（終了コード 2）、`--execute` に承認参照が無いと `REFUSED: approval ref must look like …`（終了コード 2）になる（確認済み）。
- ドライランの出力に **ClientId・トークン・承認参照の値は出ない**（承認参照は変更ログ上も `[REDACTED]`）。それでも、画面出力を Issue に貼るときは件数・ステップ数・終了コードに要約する。

---

## 4. 中止条件（どの時点でも、該当したら止めて報告）

- 実行時に表示・入力される URL が sandbox 以外（旧デモ・テナントルート・他サイト）。
- 実顧客データ・個人情報が 1 文字でも見えた。
- 想定外の拒否（`GUARD:` / `PLAN_*` / `REFUSED:`）を、**ツール・allowlist・計画を書き換えて回避しようとしている**。
- 実行者が 2 名以上、または別の運用者が seed 等を同時に実行している疑い。
- 同意・承認の根拠（Issue のコメント）が見つからない。

中止したら、サインインしたまま放置せずセッションを閉じ、§7-C を記録する。**リスト・列の削除や再作成で直そうとしない**（[REAL_E2E_PLAN](../e2e/REAL_E2E_PLAN.md) の基本原則）。

---

## 5. `-Execute` 前の停止点（全項目 ✅ になるまで先に進まない）

PO が自分で埋める表。**1 つでも空欄・未確認なら `-Execute` を打たない**。

| # | 確認項目 | 根拠（Issue のコメント URL 等。値・資格情報は書かない） | ✅ |
|---|---|---|---|
| S1 | **PO 承認参照**: `PO-APPROVED:#22-issuecomment-<id>` の形式の参照が、Issue #22 の PO コメントとして実在する（形式は `^PO-APPROVED:[A-Za-z0-9_./#-]*[0-9][A-Za-z0-9_./#-]*$`。数字を 1 つ以上含む） | | ☐ |
| S2 | **初回 live GO（PO 決定 #11）の個別承認**が段階 A について出ている（**2026-11-22 時点で未付与**） | | ☐ |
| S3 | **EG1/G2**（sandbox の最終承認）が Issue #22 に記録されている | | ☐ |
| S4 | **pin / SHA**: 実行する計画の元になる `provisioning/schema/lists.json` と `allowed_sites.txt` が、レビュー済みコミットの `origin/main`（SHA を記録）と一致し、作業ツリーが clean。計画の `schemaSha256` を §3 の 1) と同じ値で記録 | | ☐ |
| S5 | **合成データ限定**: sandbox にあるのは架空データのみ（全行「(架空)」表記を確認）。実顧客データを入れていない／入れない | | ☐ |
| S6 | **実行者 1 名**（氏名ではなく役割で記録）。他の実行者・ジョブなし | | ☐ |
| S7 | **撤去期限と削除承認者（EG9）**が決まっている。期限内に Entra アプリの同意・登録の失効または削除も行う | | ☐ |
| S8 | **管理者同意**（§1-B）が「同意済み」と Issue #22 に記録済み。未同意・不明なら PO 決定 #9 の B（手動 UI）へ | | ☐ |
| S9 | **K1 が解消済み**（main では #85 で解消。**`-Execute` に使う自分の PowerShell 7 で §3 の 3) のドライランが通る**ことを確認）。通らなければ停止 | | ☐ |
| S10 | **K2 の判断**（2-C）が Issue #60 に記録済み | | ☐ |
| S11 | §3 のドライランを同じ作業ツリー・同じ計画で実行済みで、期待出力と一致 | | ☐ |

---

## 6. 承認後の `-Execute`（PO が S1〜S11 を満たしたあとだけ。**この文書では実行しない**）

引数は `Invoke-Provision.ps1` の `param` 定義（`-PlanPath` `-TargetSiteUrl` `-Execute` `-ApprovalRef` `-ClientId` `-AllowlistPath` `-ChangeLogPath`）で確認済み。`-ClientId` は**自分で入力する**（値を記録しない）。

```powershell
pwsh tools/provision/Invoke-Provision.ps1 -PlanPath tools/provision/out/plan.out.json -TargetSiteUrl <sandbox-url> -ClientId <自分で入力・記録しない> -Execute -ApprovalRef 'PO-APPROVED:#22-issuecomment-<id>'
```

- 動作（ソースで確認）: allowlist・承認参照の検査 →（接続前に HEAD を 1 回）→ `Connect-PnPOnline -Url <sandbox-url> -ClientId <…> -Interactive`（対話サインイン。ブラウザの画面が出る）→ 接続先の URL が許可サイトと一致することを検証（不一致なら切断して中止）→ 追加のみ実行。終了時に `Done. Change log: <path>`。
- サインイン画面で表示されるアカウントが **sandbox 所有者**であることを確認してから進む。
- 変更ログ: `tools/provision/out/provision-changelog-<日時>.jsonl`（Git 管理外。承認参照・詳細は `[REDACTED]`）。
- 再実行で冪等性を確認: 2 回目はすべて `skipped-exists`（`create_list` / `add_field` / `create_view`）になる想定。ただし**リスト名と内部名が違う場合の再実行検知は実機で未検証**（[PROVISIONING_RUNBOOK](../impl/PROVISIONING_RUNBOOK.md) の Known limits）。
- 実行が途中で失敗した場合の巻き戻しは、PROVISIONING_RUNBOOK の「Rollback」（変更ログで `created` のものだけを sandbox の所有者が手で削除）。**`skipped-exists` のものは触らない**。

### 失敗時のロック復旧について
段階 A（`Invoke-Provision.ps1`）には**ロック機構がない**（ソースに該当処理なし）。PR #76 のロック復旧は **段階 B（`run_sandbox.py load --execute` の `.sandbox_run.lock`）** の手順で、[ACCESS_CHECKLIST「運用上の注意」](ACCESS_CHECKLIST.md)に記載されている。段階 A では次のとおり:

1. 失敗・中断したら、**再実行せず**変更ログの最終行（`done` の有無）と、ブラウザでの List の状態（読み取り）を確認する。
2. 段階 B に進む前に、`tools/sandbox_client/.sandbox_run.lock` が残っていないことを確認する（`ls -A` / `dir /a`）。残っている場合は ACCESS_CHECKLIST の手順（①〜④、空ディレクトリの場合の `rmdir`）に従う。**PID が生きている・単独実行か不明なら削除せず、Issue #57 で相談**。
3. 空ロックディレクトリの自動回復は未実装（Issue #75、HIGH・要独立レビュー）。

---

## 7. 実行後に残す証跡（値・資格情報を含めない）

残してよいもの / 残してはいけないもの:

| 残す | 残さない |
|---|---|
| 日時（UTC）、実行者の役割、`origin/main` の SHA、計画の `schemaSha256`、PowerShell / PnP のバージョン | ClientId・トークン・クッキー・サインイン画面のスクリーンショット |
| ドライラン／`-Execute` の終了結果（成功 / 失敗）、ステップ数 | 承認参照の値そのもの（Issue のコメント URL で足りる） |
| 変更ログの**件数集計**（`created` / `skipped-exists` / `skipped-preexisting-field` / `applied` の各件数） | 変更ログの原文（`out/` は Git 管理外・添付する場合は担当者が内容を確認） |
| 作成/既存リスト名（`CustomersV1` / `Properties` / `WorkHistory`） | 実顧客データ・個人情報・テナント全体の情報 |

### 7-A. 事前確認の記録（§1・§2・§3 の後、Issue #22 へ）

```
段階A 事前確認（PnP 対話サインイン）— <日付 UTC>
- 基準: origin/main = <SHA>
- 実行者の役割: sandbox 所有者（1名）／対話サインイン: できる・できない・未確認
- 管理者同意: 同意済み・未同意・不明（確認者の役割: <役割>）
- ドライラン: PowerShell <バージョン> / 結果 <成功|失敗(エラーコード)> / 66 ステップ一致: はい・いいえ / schemaSha256: <値>
- sandbox の 3 リスト既存: はい・いいえ・未確認（2-C の判断: <実施する|実施しない|手動UI>）
- ClientId・資格情報の値: 記録しない
```

### 7-B. 実行結果の記録（`-Execute` 後。Issue #60 へ）

```
段階A 実行結果（Refs #22, #60）— <日付 UTC>
- 承認: 初回 live GO（PO 決定 #11）<コメント URL> / PO-APPROVED 参照 <コメント URL>（値は書かない）
- 基準: origin/main = <SHA> / schemaSha256 = <値> / PowerShell <ver> / PnP.PowerShell <ver>
- 実行者: 1名（役割: <役割>）/ 対象: sandbox のみ（旧デモ・ルートへの接続なし）
- 結果: 成功・失敗 / 変更ログ集計: created=<n> skipped-exists=<n> skipped-preexisting-field=<n> applied=<n>
- 再実行（冪等性）: 全件 skipped-exists・差異あり・未実施
- 合成データのみ: はい / 実顧客データ: なし
- 撤去期限: <日付> / 削除承認者: <役割> / 資格情報・同意の失効予定: <日付>
- 未確認の項目: <列挙>
- ClientId・トークン・承認参照の値: 記録していない
```

### 7-C. 中止・失敗の記録（Issue #60 へ）

```
段階A 中止／失敗 — <日付 UTC>
- どの時点か: 事前確認・ドライラン・サインイン・接続検証・実行中(ステップ <n>)
- 表示されたエラー種別: <GUARD / PLAN_* / REFUSED / その他>（メッセージ全文に値が含まれないか確認してから転記）
- 変更ログ最終行: <done の有無> / created の件数: <n>
- テナントへの変更: なし・あり（あれば作成物の名称）
- ロック残り（段階 B 前）: なし・あり（Issue #57 で相談）
- 次の判断: PO 決定 #9 の B（手動 UI）へ切替・修正待ち・再実施
```

---

## 8. この文書が確認していないこと（未確認）

- sandbox の存在・外部共有 OFF・3 リストの実在と内容（CTO 報告のみ）。
- Entra アプリの有無・ClientId・同意状況・必要な委任権限の一覧。
- PnP.PowerShell の導入、作成者の環境での PowerShell 7 の再確認（K1 は #85 のレビュー記録による）、PowerShell 7.7.0 以外の 7.x の挙動。
- 既存リストへの `SalesRecordedOn`／`RunId` の追加可否（K5）。
- `-Execute` 時の事前 HEAD・リダイレクト・接続後検証の実機挙動（PROVISIONING_RUNBOOK も未検証と記載）。
- 日本語ビュー名のコンソール表示。
