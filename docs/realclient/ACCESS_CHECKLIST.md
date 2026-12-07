# サンドボックス live 実行: PO・管理者が用意するもの（アクセス・資格情報チェックリスト）— Issue #22

対象: PO、テナント管理者。状態: **すべて未実施・未確認**（当方にテナントの資格情報・ツールは無く、サンドボックス作成は CTO の報告で**当方では未検証**）。live 経路は **`tools/sandbox_client/run_sandbox.py`（段階 B）と `tools/provision/Invoke-Provision.ps1`（段階 A）** のみ。#53 の別実装（`tools/realclient`、`CRM_GRAPH_ACCESS_TOKEN`、`CRM_REALCLIENT_LIVE` 等）は superseded で使わない。**テナント全体のスコープ・デモ/本番サイトへの権限は付与しない**。実テナントの挙動に依存する記述は「未検証」。

## 共通（PO）
- [ ] **EG1/G2**: サンドボックスの最終承認（Issue #22 のコメント）。承認参照 `PO-APPROVED:#22-issuecomment-<id>`。
- [ ] 段階 A と段階 B のそれぞれへの **PO の「最初の live 実行を行ってよい」**（EG8 / A9 / A11）。
- [ ] **EG9**: 撤去期限と削除承認者（資格情報の失効日もこれ以内）。実行者（最小人数）の指名。
- [ ] **EG10**: デモサイトの基準値（件数 5/6/4/4/5・権限グループ）を、テナントを変更する前に閲覧のみで記録。

## 段階 A: Lists の作成（PnP.PowerShell の**対話サインイン**。`Invoke-Provision.ps1 -Execute`）
必要なもの:
- [ ] **サイトの所有者/管理者のアカウント**で対話サインインできること（サンドボックスの所有者。他サイトの権限は不要）。
- [ ] **PnP 用 Entra アプリの `-ClientId`**（公開クライアント、委任権限。ClientId は秘密ではない）。**管理者同意が済んでいるかは未確認**（リポジトリに証跡なし）。管理者が Entra で同意状況を確認して Issue #22 に記録する。同意が取れない/不要にしたい場合は、手動 UI で List を作る代替（ENV_PLAN §11）を PO が選べる（インデックス・既定値・ビューは手作業になる）。
- [ ] PnP.PowerShell 7.x の導入（G8）と実行者の端末。
- 出力: 変更ログ（`tools/provision/out/`、Git 管理外）。値・承認参照は `[REDACTED]`。

## 段階 B: シード 53 行の投入（Graph。`run_sandbox.py`）
必要なもの（**これだけ**。変数名は main に合わせる）:
- [ ] **サンドボックス専用の Entra アプリ**（デモ/本番と共用しない）。Graph の**アプリケーション権限は `Sites.Selected` のみ**（`Sites.ReadWrite.All` 等は付与しない）。**サンドボックス1件にだけ** `write`（または、より狭いロールが可能ならそれ）を付与。`write` は更新・削除も許す（このクライアントは create のみ）。付与方法・効き方は**未検証**。付与後、**他のサイト（デモ含む）にアクセスできない**ことを管理者が read-only で確認して記録。
- [ ] **アクセストークン**: そのアプリの短期トークン（Graph リソース、テナント固定の authority で取得）を、**管理者/運用者がリポジトリ外で取得**し、実行時に環境変数 **`CRM_GRAPH_TOKEN`** にだけ設定する（コマンド引数・ファイル・Git・ログ・チャットに書かない）。**このクライアントはトークンを取得しない**（取得方法はクライアントシークレット/証明書など管理者の選択。**未検証**）。
- [ ] **ゲート変数**（実行時のみ）: `CRM_SANDBOX_LIVE=I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX`（`discover` と `load --execute` に必要。CI 環境では拒否される）。
- [ ] **pin ファイル**（`url` / `site_guid` / `web_guid` のみ。識別子で秘密ではない）:
  1. `discover`（read-only）の出力は**信頼の起点ではない**（初回接続の値）。管理者が**管理センター/Graph で GUID を独立に確認**する。
  2. 確認済みの値でレビュー済みのコミットに pin ファイルを入れる。
  3. **pin ファイルの SHA-256 を承認記録（Issue #22）に記録**。実行時は `--pin-sha256 <その値>` が必須で、一致しないと拒否。
- [ ] 承認参照（上記）を `--approval` に渡す。サイトは allowlist（コミット済み。#51）に載っていること。

運用上の注意（独立レビューの指摘への対応）:

Windows で専用 lock directory を新規作成し、current-user owner と継承可能な owner-only DACL を設定する例（PowerShell。専用の新規空ディレクトリに限る）:

```powershell
$lockDir = Join-Path $env:LOCALAPPDATA ("NojimaSandboxOperatorLock-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $lockDir | Out-Null
$currentSid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
& icacls.exe $lockDir /setowner "*$currentSid"
if ($LASTEXITCODE -ne 0) { throw "icacls /setowner failed" }
& icacls.exe $lockDir /inheritance:r
if ($LASTEXITCODE -ne 0) { throw "icacls /inheritance:r failed" }
& icacls.exe $lockDir /grant:r "*${currentSid}:(OI)(CI)F"
if ($LASTEXITCODE -ne 0) { throw "icacls /grant:r failed" }
& icacls.exe $lockDir
if ($LASTEXITCODE -ne 0) { throw "icacls verification failed" }
$env:CRM_SANDBOX_LOCK_PATH = Join-Path $lockDir "run.lock"
```

数値 SID は `*` を先頭に付け、`/grant:r` の権限文字列は `SID:(OI)(CI)F` の形で渡す。`/inheritance:r` は継承 ACE を除去し、`(OI)(CI)` は作成されるファイルとサブディレクトリへの継承を指定する。例は新規ディレクトリのみに使うこと。既存ディレクトリでは明示 ACE が残る場合があるため実行せず、`icacls` の表示で owner と全 ACE が current-user のみであることを確認する。追加のユーザー、グループ、deny ACE が表示された場合は使用せず、管理者として無理に変更しない。管理者 token で起動した場合も owner はプロセスの current-user SID と一致する必要がある。構文は [Microsoft の icacls リファレンス](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/icacls)に従う。

  `discover` または `load --execute` の前に `CRM_SANDBOX_LOCK_PATH` を、checkout/共有領域の外にある操作者専用の**既存ディレクトリ内**の `.sandbox_run.lock` 絶対パスに設定する。Windows では `C:\...` のような明示 drive-letter path が必要で、`\rooted` のような drive-less rooted path は拒否される。ディレクトリは事前に current user が所有し、DACL は明示的な current-user ACE だけを許可する状態にする（このコードはディレクトリ ACL を変更しない）。ACE はロックファイルへ継承できるよう `(OI)(CI)` を付ける。管理者として起動した Windows プロセスでは既定 owner SID が Administrators になり得るため、設定ディレクトリの owner を実行トークンの current user に設定すること。取得時に作るロックファイルは owner を current user に設定してから owner/DACL を検証する。実装は Windows の `DRIVE_FIXED` と判定される固定ローカル NTFS のみ許可し、UNC、ネットワーク/リムーバブル/非 NTFS、経路上の reparse point、owner/DACL 検証に失敗した場合はロック取得を拒否する。Windows が固定ドライブ (`DRIVE_FIXED`) と判定した USB/VHD もこのポリシーでは許可される（NTFS かつローカル固定ドライブであることが条件）。親ディレクトリハンドルは delete sharing なしで保持し、ロックファイルを `CREATE_NEW` で原子的に取得し、取得した同一ハンドルへの disposition で解放する。設定がない場合も段階 B は fail closed。dry-run は引き続き既定でロックを使用しない。

  ロックは nonce/PID/UTC を含む1ファイルで、`CREATE_NEW` による排他的な作成が原子的な取得点になる。書込が途中で失敗した場合も作成済みの同じファイルハンドルへの disposition で片付ける。既存/stale lock は `RUN_LOCKED`、path/volume/owner/DACL のポリシー不適合は `LOCK_POLICY_INVALID` として fail closed にする。既存のロックや未確認の stale lock は自動削除しない。終了時は保持中の同一ファイルハンドルから nonce/PID を読み戻して照合し、`SetFileInformationByHandle` の disposition で削除するため、パスを再解決して他人のファイルを削除しない。実行後に解放だけが失敗した場合は `RUN_COMPLETED_LOCK_CLEANUP_FAILED` と表示する。これは書込み完了を示し、再実行してはならない。stale lock は後続実行をブロックするため、操作者が他の実行がないことと記録 PID が終了済みであること（Windows: `tasklist /FI "PID eq <pid>"`）を確認してから、そのファイルだけを手動削除する。PID が稼働中、または判定不能なら削除せず `RUN_LOCKED` のままにする。nonce は同じロックファイルを所有しているかの確認であり、単調増加する fencing token ではない。Issue #57 は単一実行の排他と nonce による安全な解放を求めており、書き込み先に fencing token を渡す分散ロック機能は要求していない。
- **pin ファイルは改行を LF に固定**する（autocrlf 等で改行が変わると SHA-256 が一致せず拒否される。リポジトリ側では `-text` 指定を推奨）。pin ファイルに**重複キー**があると拒否される（後勝ちでは読まない）。
- キー列（`CustomerId`/`PropertyId`/`WorkId`）の**インデックスと一意値の強制**が実機で有効か（#27 D7）を、段階 A の後に確認してから段階 B を行う。クライアントは `Prefer: HonorNonIndexedQueriesWarningMayFailRandomly` を**送らない**（インデックスの無い列での絞り込みは、黙って部分結果を返さず、エラーで止まる）。**未検証**: Graph がインデックスの無い列の `$filter` をどう扱うか。
- 接続の問題（タイムアウト等）は `TRANSPORT_ERROR` と表示される（設定不備の `CONFIG_INVALID` とは別）。

実行（順序）:
1. `python -I tools/sandbox_client/run_sandbox.py load --pin pin.json --approval PO-APPROVED:#22-issuecomment-<id>`（既定 dry-run。ネットワークなし）
2. `discover`（read-only。ゲート + トークン必須）で GUID を**独立確認**（上記 pin の 1）。
3. `load ... --execute --pin-sha256 <承認記録の値>`（ゲート + トークン必須）。クライアントは接続直後に URL・GUID を固定値と照合し、違えば書込み前に失敗する。再実行は 0 件作成。
4. 件数のみの出力を Issue #22 に記録。トークン・付与は直ちに失効/取消し（EG9）。

## 撤去（EG9）
- [ ] 期限までに、サンドボックスの撤去（管理者）と、アプリの `Sites.Selected` 付与の取消し・アプリ登録/シークレットの削除。撤去前に**対象サイトの URL とサイト GUID が承認記録と一致すること**を確認。
