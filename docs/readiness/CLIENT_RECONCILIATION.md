# Graph クライアントの突き合わせ: main の `tools/sandbox_client`（#52）と #53 `tools/realclient`（Issue #22）

結論: **ライブ可能なクライアントは main の `tools/sandbox_client` の 1 つだけにする**（#53 は第二の live 経路で重複のため **superseded**。閉じずに本文へ明記）。#53 にあって main に欠けていた安全性だけを、`tools/sandbox_client/` の最小修正として移植した（このPR。HIGH、draft）。第二のクライアントは追加しない。実テナントの挙動は**すべて未検証**。

## 1. 安全性の突き合わせ（修正前の main / #53 / このPR後の main）

| 安全性 | 修正前の main（`tools/sandbox_client`） | #53 | このPR後 |
|---|---|---|---|
| 凍結した `SiteExpectation`（GUID の pin） | **あり**（`__slots__` + 代入拒否。URL・サイトコレクション GUID・Web GUID）。テナント ID の pin は**なし**。構築時に `site_guard.ALLOWLIST_PATH`（モジュール可変）を読む | あり（テナント ID も保持。設定ファイル由来） | 同左（変更なし）。テナントは**トークン発行側で固定**（下記 §3）。`execute()` がコミット済み allowlist を毎回読み直すので、可変グローバルの影響は2層目で吸収 |
| 接続後の自己検証 | **あり**（`_verify_site`: webUrl・ホスト・2つの GUID。`connected_site_url()` は再取得して再検証） | あり（+ 接続のたびに allowlist を新しく読む） | 同左。allowlist の再読込は `loader.execute()` が行う（クライアント内では行わない。差分として記録） |
| エラーの衛生（`__cause__`/`__context__` が None） | **なし**（`raise ... from None` を `except` ブロック内で使用。`__context__` に元の例外が残り、URL・トークン断片に到達できる） | あり | **追加**: すべて `except` の外で固定コードを `raise`。テストで `__cause__`/`__context__` が両方 None、トレースバックに番兵文字列なし |
| リダイレクト・off-host の `nextLink`・`Authorization` の転送 | **あり**: 3xx は `REDIRECT_REFUSED`、ホスト/scheme/ポート/userinfo を固定、`@odata.nextLink` は**追従しない**（1 ページ目のみ→足りなければ `LIST_MISSING` で失敗）、Authorization は Graph ホストにだけ送る。環境プロキシは**使用していた** | あり（`nextLink` は接頭辞検証つき、プロキシ無効） | **追加**: 環境プロキシを無効化（トークンはプロキシを経由しない）、fragment/パスワード/バックスラッシュも拒否 |
| 有限リトライ・`Retry-After` | あり（429/503 を 5 回/計 20 回/待機 900 秒、`Retry-After` は 120 秒で頭打ち）。ただし **POST への 429/503 を読み戻しなしで再送**していた（適用済みの場合に重複作成） | あり | **追加**: POST の 429/503 は待機後に**読み戻し**を挟み、無ければ再送（上限あり）。`Retry-After` の解析は例外を出さない（テストで全角数字・上付き数字などを確認） |
| 読み戻しによる冪等性 | あり（`get_row_hash`、既存キーの拒否、タイムアウト後の読み戻し）。**入力（key/fields/lookups/hash）を検証していなかった** | あり（検証つき） | **追加**: `create_item` は key・フィールド名/型・lookup の親リスト/キー・行 hash を検証し、不正なら POST 前に拒否 |
| 設定の SHA-256 による承認 | **なし**（pin ファイルを読むだけ）。TOFU（`discover` の初回値をそのまま pin）が可能 | あり（`--expected-config-sha256` 必須） | **追加**: `load --execute` は `--pin-sha256`（承認記録の値）が必須で、pin ファイルのバイト列と一致しないと拒否。pin ファイルのキーは厳密（`url`/`site_guid`/`web_guid` のみ）。`discover` は信頼の起点ではないと明記（管理者が管理センターで独立に確認） |
| 資格情報は環境変数のみ | **あり**（`CRM_GRAPH_TOKEN`。引数・ファイルに置かない） | あり（複数の変数名） | 同左（変数名は main の `CRM_GRAPH_TOKEN` に統一） |
| `--live` ゲート（CI 拒否・環境変数・武装） | **なし**（`--execute` フラグと承認参照のみ。`discover` は環境変数のトークンがあれば接続） | あり | **追加**: `discover` と `load --execute` は `CRM_SANDBOX_LIVE=I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX` が必須（CI 環境では拒否）。実トランスポートは `arm()` のトークンが無いと**送信できない**（クライアントを transport なしで作っても送れない） |
| 応答サイズ・JSON の型 | **なし**（本文は無制限。JSON が配列等だと `AttributeError` が漏れ、`discover` はトレースバックを出す） | あり | **追加**: 本文を 5 MB で打切り、JSON は**オブジェクトのみ**（それ以外は `RESPONSE_INVALID`）。接続失敗時は必ずトークンを破棄。`discover` も固定コードのみ |
| リスト解決 | `name` の一致のみ（Graph の `name` が表示名だと失敗する可能性。**未検証**） | `webUrl` の末尾で解決 | **追加**: `webUrl` の URL 名（`/Lists/<internalName>`）で解決（表示名に依存しない）。同じ境界検査（サイト配下の接頭辞）を適用 |
| テスト | 11 件（**変異に弱い**: レビューで 15 変異中 8 が生存） | 74 件（変異 10 本） | 11 + **74 件**（ソケット遮断。変異コピーで、削除すると失敗することを確認: 初回 11 本 + 独立レビューで生存した 6 変異と第2ラウンドの修正分） |

## 2. #53 から**採用しなかった**もの（理由）
- 独自の `ClientSecretProvider`（トークン取得）: main は「運用者が最小権限でトークンを取得して `CRM_GRAPH_TOKEN` に入れる」方式。トークン取得コードを増やさない（秘密の取扱いを減らす）。
- テナント ID の pin: トークンを**テナント固定の authority**で取得する運用で固定（アクセストークンの `tid` 読取りは公式に保証されないため補助にもしない。**未検証**）。
- クライアント内での allowlist 再読込: `loader.execute()` がコミット済み allowlist から毎回再導出して検証する（2層目）。クライアント内に可変グローバル（`ALLOWLIST_PATH`）の読取りを増やさない。

## 3. 受け入れた残余リスク
- `create_item` の入力検証は内部 API としての防御で、`execute()` がデータを内部で再構築するのが本来の防壁。
- 同一プロセス内の敵対コード（モジュール変数の差し替え等）はスコープ外。サーバー側の最終防壁は**サンドボックス1件にだけ効く資格情報**（`Sites.Selected`。効き方は**未検証**）。
- `Sites.Selected` の `write` は更新・削除も許す（このクライアントは create のみ）。より狭いロールが可能か管理者が確認する。
- 1 ページ目のみの一覧取得: List が多いサイトでは `LIST_MISSING` で失敗する（安全側）。サンドボックスは 3 List。
- Graph の応答形式（複合サイト ID、Lookup の書込み、日付/通貨の読み戻し、キー列の `$filter`）は**未検証**。違いは CONFLICT/失敗として書込み前に止まる。

## 4. 手順の統一
live は `tools/sandbox_client/run_sandbox.py`（段階 B）のみ。PO/管理者が用意するものは `docs/realclient/ACCESS_CHECKLIST.md`。#53 の `CRM_GRAPH_ACCESS_TOKEN`/`CRM_REALCLIENT_LIVE`/`expected_site.json` は使わない。

## 5. 独立レビュー（#56 @ee6a004）への第2ラウンド対応
- pin ファイルの**重複キー**は拒否（`object_pairs_hook`）。SHA が一致していても拒否。
- 応答の要素が**オブジェクトでない**場合は `RESPONSE_INVALID`（素の `AttributeError` を出さない）。
- `TimeoutError` は `TRANSPORT_ERROR`（`CONFIG_INVALID` と区別）。
- 既定 120 秒の総期限 watchdog は、TLS 接続後に登録された socket を期限到達時に shutdown するため、header trickle を含む header/body read を中断する。本文は `read1()` ごとにも期限を確認する。これは hard wall-clock 上限ではない。DNS 解決は期限の対象外であり、TLS handshake 中は watchdog socket の登録前だが、接続処理には `min(timeout, 期限)` の per-operation socket timeout が渡される。サイズ上限（5 MB）と併用。
- **実行ロック**（同時に2つの live 実行をしない）。`CRM_SANDBOX_LOCK_PATH` で checkout/共有領域の外にある操作者専用 NTFS lock file を明示する。Windows 固定ローカル NTFS、全経路の非 reparse point、current-user owner と owner-only DACL を handle で検証し、親 handles は delete sharing なしで保持する。`CREATE_NEW` が原子的な取得点で、nonce/PID/UTC の書込後にサービスへ接続する。解放は同じ file handle の内容を nonce/PID と照合し、`SetFileInformationByHandle` disposition で削除する。設定なし・既存 lock・検証失敗は fail closed。dry-run は引き続きロック不要。手動復旧は ACCESS_CHECKLIST.md。
- **`Prefer: HonorNonIndexed...` ヘッダを削除**（決定: 送らない。インデックスの無い列での絞り込みは、黙って部分結果を返して重複作成につながるより、エラーで止まるほうが安全）。キー列のインデックスは段階 A で作成され、段階 B の前に確認する。
- 生存していた 6 変異（総スロットル回数・総待機時間の上限、create 時の `DUPLICATE_KEY`、URL の password 検査、リスト URL の `%`/`?`/`..` 検査、タイムアウト後の再 POST 回数の上限）を殺すテストを追加（回数は**厳密に**固定: 常時 503 の POST は 6 回、常時タイムアウトは 2 回）。
