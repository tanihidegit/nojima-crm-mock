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
| `tests/test_loader.py`, `tests/fixtures/` | 38 テスト。合成の小フィクスチャ（顧客2・物件2・工事2） |

## 検証（すべて満たさなければ fail closed、クライアント呼出し 0 回）

ヘッダ完全一致 / 空入力 / ID 形式 / ID 重複 / 必須欠落 / Choice 値・日付・数値 / 親参照の孤児 / `Customer`⇔`CustomerCode`、`Property`⇔`PropertyCode` の不一致 / 工事の物件が工事の顧客に属すること / 架空マーカー（`架空`）必須 / 電話・メール・郵便番号様の値の拒否。リポジトリ標準の入力（`provisioning/`）を検証するときは `tools/dq/validate_seed.py`（PR #36）があれば併せて実行する。診断は `コード / List / 業務ID` のみで、値を含まない。

## 冪等性（`execute()`、FakeClient でのみ実行可能）

1. 先に全行を preflight 読取り。既存で行 hash が**異なれば CONFLICT**。**1 件も書かず**に失敗（更新・upsert はしない）。
2. 既存で同一なら `skippedIdentical`。再実行は create 0。
3. 新規のみ依存順に create。失敗したら以降を中止（部分成功は件数で可視化）。
4. 承認参照 `PO-APPROVED:<ref>` が無い/不正、クライアントが `Client` でない、計画が空/不正ならクライアント呼出し 0 回で拒否。
5. lookup は業務 ID（親 List, 親キー）で渡し、実 item ID の解決はクライアント側。SharePoint item ID を保存・出力しない。

## 依存関係と順序

- **#24 が先**（ガード import）。レビュー指摘（接続前の redirect/最終テナント再検証、空/不正計画、承認値のログ出力）の修正 PR（Lane B）が **#24/#31 に入ってから**実クライアントを検討する。本ローダーは接続しないため redirect は対象外だが、**将来の実クライアントは書込み前に正規化済み canonical URL を再検証し、redirect を追従してはならない**。
- #25（スキーマ/CSV）と #36（DQ ゲート、任意）。#28（設計）。
- ガードが無い環境では `site_guard` が全拒否するため、サイト関連テストは失敗する（skip しない）。

## 非目標

実クライアント、認証、PnP/Graph、ロールバック実行、manifest 署名、接続 dry-run、metadata 列による行 hash 保持（設計 §5 の別設計項目）。
