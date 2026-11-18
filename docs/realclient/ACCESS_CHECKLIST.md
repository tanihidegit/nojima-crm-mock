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
- **同時に実行するのは1人だけ**。`load --execute` は、`tools/sandbox_client/.sandbox_run.lock`（Git 管理外）を排他的に作成し、作れなければ `RUN_LOCKED` で**書込み前に失敗**する。ロックは**通常のファイル**（シンボリックリンク/ジャンクションは辿らない。何かが既にそこにあれば `RUN_LOCKED`）で、中身は**開始した PID と UTC 時刻**。通常の終了・失敗ではロックは自動で消える。強制終了などでロックが残った場合の**手動復旧**: ① ファイルの PID と UTC 時刻を読む。② その PID のプロセスが**動いていない**ことを確認する（Windows: `tasklist /FI "PID eq <pid>"`、POSIX: `ps -p <pid>`）。③ 他の運用者が seed を実行していないことを確認する。④ そのうえでファイルを削除する。動いているプロセスが見つかったら削除しない。`RUN_LOCKED` の表示（標準エラー）にも同じ手順が出る。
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
