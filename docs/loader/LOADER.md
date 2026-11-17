# 合成シード・ローダー（ガード付き / dry-run 専用）— Issue #22, #28

状態: **実装は dry-run とローカル検証、および抽象クライアント経由の冪等ロジックのみ**。SharePoint / M365 / ネットワークへ接続するコードは**存在しない**。実クライアントは対象外（PO 承認ゲート G1〜G9, A9, A11 と別 PR・別レビューが必要）。設計は `docs/impl/SEED_LOADER_DESIGN.md`（PR #28）。合成データ専用。

## 使い方（dry-run が既定）

```
python -I tools/loader/loader.py --site https://<tenant>.sharepoint.com/sites/<sandbox> --allowlist <allowlist.txt> [--out plan.json]
```

- `--site` は allowlist と完全一致する必要がある。`--allowlist` は必須（既定値なし）。
- 出力は件数と業務 ID のみ（`runId`, `targetUrlFingerprint`, List 別 `rows`/`wouldCreate`/`ids`）。**列の値は出力しない**。
- `--execute` は常に拒否される（実クライアント未実装）。

## 構成（tools/loader/）

| ファイル | 役割 |
|---|---|
| `loader.py` | CSV/スキーマ検証、依存順（CustomersV1 → Properties → WorkHistory）、CSV→フィールド payload 変換、dry-run 計画、`execute()`（抽象クライアント） |
| `client.py` | `Client` 抽象インターフェース、テスト用 `FakeClient`（メモリ内）。実装は他に無い |
| `site_guard.py` | PR #24 `tools/provision/provision.py` のサイト/allowlist/承認ガードを **import** して使う薄いラッパー。ガードを読み込めなければ全拒否（fail closed） |
| `tests/test_loader.py`, `tests/fixtures/` | 72 テスト（偽造試行・ゲート・変異・AST import 検査を含む）。合成の小フィクスチャ（顧客2・物件2・工事2） |

## 検証（すべて満たさなければ fail closed、クライアント呼出し 0 回）

ヘッダ完全一致 / 空入力 / ID 形式 / ID 重複 / 必須欠落 / Choice 値・日付・数値 / 親参照の孤児 / `Customer`⇔`CustomerCode`、`Property`⇔`PropertyCode` の不一致 / 工事の物件が工事の顧客に属すること / 架空マーカー（`架空`）必須 / 電話・メール・郵便番号様の値の拒否。リポジトリ標準の入力（`provisioning/`）を検証するときは `tools/dq/validate_seed.py`（PR #36）があれば併せて実行する。診断は `コード / List / 業務ID` のみで、値を含まない。

## 冪等性（`execute()`、FakeClient でのみ実行可能）

1. 先に全行を preflight 読取り。既存で行 hash が**異なれば CONFLICT**。**1 件も書かず**に失敗（更新・upsert はしない）。
2. 既存で同一なら `skippedIdentical`。再実行は create 0。
3. 新規のみ依存順に create。失敗したら以降を中止（部分成功は件数で可視化）。
4. 承認参照 `PO-APPROVED:<ref>` が無い/不正、クライアントが `Client` でない、サイトが allowlist に無い、入力データが再検証に失敗する場合は、クライアント呼出し 0 回で拒否（下記「実行ゲート」）。
5. lookup は業務 ID（親 List, 親キー）で渡し、実 item ID の解決はクライアント側。SharePoint item ID を保存・出力しない。

## 実行ゲート（`execute(client, site_url, approval_ref)`）— 信頼は毎回、生の入力から再導出する

Python のオブジェクトは偽造できる（`object.__new__`、`object.__setattr__`、`copy`、`pickle`、サブクラス）ため、**呼出し側が作ったオブジェクトを権限として信用しない**。以前の `VerifiedSite` / `ValidatedRows` / `check_rows()` は廃止した。`execute()` は引数の型・出所に依存せず、次を**毎回自分で**行う。順序は固定で、ソース順序テストと、ゲート行を削除した変異コピーで保護している。

1. `client` が `Client`（抽象）であること。
2. 承認参照の書式（#24 のガードを import）。
3. `site_url` は **素の `str`**（サブクラス・他の型は拒否）。**コミット済みの `tools/provision/allowed_sites.txt`**（`site_guard.ALLOWLIST_PATH`）を execute 内で #24 のガード経由で読み、allowlist・デモ・ルート拒否を適用して正規化 URL を得る。呼出し側が allowlist や patterns を渡す口はない（シグネチャ検査テストで固定）。
4. 行は **execute 内で、コミット済みスキーマ + サンプル CSV から `validate()` で再構築**（ヘッダ・必須・Choice/日付/数値・ID・重複・親参照・コード列の整合・工事の物件が同じ顧客・合成マーカー/PII 形式拒否・DQ ゲート（あれば））。`rows` 引数は存在しないため、偽造した計画を渡せない。ファイルは1回読み、以降はメモリ上の値のみを使う（TOCTOU 対策）。
5. `client.connect(<正規化済み allowlist URL>)` の後、`client.connected_site_url()`（実際の接続先）が **素の `str`** で、再度 allowlist ガードを通って **正規化 URL と一致**することを確認。不一致・取得失敗・例外は `disconnect()` して、**最初の read/write の前**に停止（PR #42 の `Get-PnPWeb.Url` 検証と同じ考え方）。
6. preflight 読取り → create → 常に `disconnect()`。

クライアントが投げた例外は**種類を問わず**固定コード（`CONNECT_FAILED` / `CONNECTED_SITE_MISMATCH` / `PREFLIGHT_FAILED` / `WRITE_FAILED`）に変換し、生のメッセージ・原因（`__cause__`）を伝播させない（`disconnect()` の失敗は握りつぶす）。テストで番兵文字列を使い、メッセージ・findings・traceback に現れないことを確認している。

将来の実クライアントは `connect` / `connected_site_url` / `disconnect` / `get_row_hash` / `create_item` を実装しないと生成できない（抽象メソッド）。**実クライアントは本 PR の対象外**（PO ゲートと別レビューが必要）。トークン/型は便宜であって権限ではない、という方針は実クライアントにも適用する。

## 依存関係と順序

- **#24 が先**（ガード import）。レビュー指摘（接続前の redirect/最終テナント再検証、空/不正計画、承認値のログ出力）の修正 PR（Lane B）が **#24/#31 に入ってから**実クライアントを検討する。本ローダーは接続しないため redirect は対象外だが、**将来の実クライアントは書込み前に正規化済み canonical URL を再検証し、redirect を追従してはならない**。
- #25（スキーマ/CSV）と #36（DQ ゲート、任意）。#28（設計）。
- ガードが無い環境では `site_guard` が全拒否するため、サイト関連テストは失敗する（skip しない）。

## 非目標

実クライアント、認証、PnP/Graph、ロールバック実行、manifest 署名、接続 dry-run、metadata 列による行 hash 保持（設計 §5 の別設計項目）。
