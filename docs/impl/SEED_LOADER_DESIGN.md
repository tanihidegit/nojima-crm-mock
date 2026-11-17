# 合成シード・ローダー設計（実装禁止）— Issue #22

状態: **設計のみ**。このPRには SharePoint へ接続・書込み・認証・データ投入を行うコードは含めない。M365 テナント、公開デモ、本番、既存の `nojima-crm-mock` サイトに対する実行も禁止する。将来の実装は、別 Draft PR、別レビュー、PO の実行承認を必要とする。

この設計の対象は、PR #25 の決定的な架空 CSV を、PO 承認済みの新規サンドボックスへ投入する将来の手段だけである。実顧客データ、デモデータ、他サイトのデータを入力にしてはならない。

## 1. 正本と前提

未マージの参照先は GitHub の各 Draft PR を正本とし、実行時には使う SHA を承認記録に固定する。

| 正本 | 固定する内容 | この設計での扱い |
|---|---|---|
| PR #23 `ENV_PLAN.md` | サンドボックス URL、G1〜G9、外部共有オフ | 承認ゲートの根拠 |
| PR #24 `allowed_sites.txt` / `provision.py` | URL 正規化・完全一致 allowlist・デモ/ルート拒否 | 将来のローダーも同じ拒否規約を満たす |
| PR #25 `lists.json` / `gen_seed.py` | 3 List、列、CSV、合成データ | 入力契約。CSV を勝手に拡張しない |
| PR #26 `STANDARD_SP_SPEC.md` | V1〜V24 の標準 Lists 仮説 | 実機検証への対応 |
| PR #27 `E2E_SANDBOX_TEST_PLAN.md` / `DEPENDENCY_AND_CONSENT_MAP.md` | EG1〜EG12 と A0〜A18 | 承認・実施順序 |

現在の対象サイト候補は **`https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`** だけである。ただしサイトの実在確認、作成、allowlist への実 URL 記入はいずれも未承認である。この文書は URL を設定変更しない。

## 2. 非目標と禁止事項

- **IMPLEMENTATION_PROHIBITED**: このPRではローダー本体、PowerShell、PnP、Graph、HTTP クライアント、認証処理を実装しない。
- リスト作成、列変更、権限変更、管理者同意、ライセンス変更、外部共有、実行、ロールバック実行をしない。
- デモ/本番サイトへの読み書き、コピー、比較用の接続も行わない。デモの閲覧は PR #27 の A13/EG10 の承認済み読み取りに限る。
- CSV の行をログ、Issue、PR コメントへ貼り付けない。架空データでも個別の氏名、金額、住所相当の値を記録しない。

## 3. 将来の入力・出力契約

### 3.1 入力

将来の CLI はネットワーク操作前に、次のローカル入力を検証する。既定は `--dry-run` であり、dry-run は資格情報を要求せず、ネットワークにも接続しない。

| 入力 | 必須条件 | 不一致時 |
|---|---|---|
| manifest | UTF-8 JSON、`schemaVersion`、生成器 SHA、`lists.json` SHA-256、3 CSV SHA-256、行数、`runId`、承認参照を含む | FAIL、接続しない |
| CSV | PR #25 のヘッダと完全一致。UTF-8 BOM の有無は読取時に正規化する | FAIL、接続しない |
| schema | `lists.json` の SHA-256 が manifest と一致し、internalName/必須列/選択肢が一致 | FAIL、接続しない |
| site | §4 の単一 allowlist と完全一致する URL | FAIL、接続しない |
| mode | `--dry-run`、または将来の明示的な `--execute` | `--execute` 以外は dry-run。execute 条件未達は FAIL |

`runId` は manifest 内容（CSV SHA-256、schema SHA-256、生成器 SHA、正規化済み対象 URL）から決定的に導出する。実行時刻、ローカル絶対パス、実行者名、トークンをハッシュ入力に含めない。`runId` は監査の相関 ID で、同じ入力を別のサイトへ誤投入する許可にはならない。

### 3.2 書込み順と自然キー

将来の実装は順序を固定する: `CustomersV1` → `Properties` → `WorkHistory`。同一 run 内で親 CSV を先に全件検証し、親 ID が無い子は書込み前に FAIL とする。

| List | 自然キー | 親参照の検査 |
|---|---|---|
| `CustomersV1` | `CustomerId` | 一意、空不可 |
| `Properties` | `PropertyId` | `Customer` と `CustomerCode` が同一の既存/入力 `CustomerId` を指す |
| `WorkHistory` | `WorkId` | `Customer`/`CustomerCode` は顧客と一致。`Property`/`PropertyCode` がある場合は同一物件・同一顧客を指す |

SharePoint の lookup ID は環境ごとに異なるため、CSV の事業 ID から投入時に解決し、SharePoint item ID を CSV や自然キーに保存しない。

## 4. 対象サイトの拒否規約

将来のローダーは PR #24 の URL 正規化と **完全一致** のみを再利用または同値に実装する。許可候補は次の1件だけであり、PO の A2/A6 承認後にだけ許可ファイルへ記入できる。

```text
https://nojimak.sharepoint.com/sites/nojima-crm-sandbox
```

必須の拒否規約:

1. `https`、標準ポート、`/sites/<name>` の2セグメントだけを受理し、小文字へ正規化後に一行の allowlist と完全一致させる。ワイルドカード、ホストの部分一致、サブサイト、テナント root、クエリ、フラグメント、別ポート、エンコード済みパスは拒否する。
2. `nojima-crm-mock`、`noijma-crm-sandbox`、および allowlist 外のすべてを hard deny する。allowlist に誤って書かれてもデモ/本番を許可してはならない。
3. 接続可能な将来の実装では、接続後に読み取った canonical URL、サイト title、サイト template を承認済み manifest と照合し、一つでも異なれば書込み前に終了する。この読み取り自体も execute 承認後だけに行う。
4. 実行引数、manifest、監査開始レコードの target URL が全て同一でなければ終了する。URL を環境変数や既定値から暗黙に補完しない。

## 5. 冪等性、重複投入防止、競合

dry-run はローカル契約だけを検査し、`wouldCreate`、`wouldSkipSame`、`wouldFailConflict` を List 別件数で出す。dry-run に SharePoint 状態を使う「接続 dry-run」を将来追加する場合も、明示的な別モードと execute と同じ承認を要する。

execute が承認された後の判定規約は次のとおりである。

| 既存状態 | CSV の自然キー/正規化行 hash | 動作 |
|---|---|---|
| 存在しない | 新規 | create 候補 |
| 存在する | 同一 | skip。監査に `SKIPPED_IDENTICAL` を残す |
| 存在する | 異なる | `CONFLICT` として fail。更新しない |
| 入力内で重複 | 同一/異なるを問わない | fail。書込みしない |

行 hash は列名を `lists.json` の順序で並べ、LF・UTF-8・空値表現を正規化して計算する。`Amount` を含む hash は監査に値や hash の照合可能な原文を出さず、manifest の全体 SHA-256 のみを記録する。既存行の比較では、ローダー管理 metadata（`loaderRunId`、`loaderRowHashVersion`、`loaderRowHash`）を専用に保持できる方式を、実装 PR で別途設計・権限評価する。SharePoint に metadata 列を追加できない場合は、同一性を推測せず `CONFLICT` とする。

更新、upsert、削除、既存データの修復は本設計の範囲外である。変更済み seed を投入するには新しい manifest と PO 承認、実装レビューが必要である。

## 6. 監査ログと秘匿化

監査ログは append-only のローカル JSON Lines（将来の保存先は PO が承認）とし、repo へ commit しない。開始・検査・各 List 集計・終了・失敗・rollback 計画を別イベントにする。

| フィールド | 例/型 | 方針 |
|---|---|---|
| `eventVersion` | integer | スキーマ移行用 |
| `eventType` | `RUN_STARTED`, `PREFLIGHT_FAILED`, `LIST_SUMMARY`, `RUN_FINISHED`, `ROLLBACK_PLANNED` | 列挙値のみ |
| `eventAtUtc` | RFC 3339 UTC | 実行時刻 |
| `runId` | SHA-256 短縮表示 | 相関のみ |
| `approvalRef` | `PO-APPROVED:#22-issuecomment-…` | 承認根拠 |
| `targetUrlFingerprint` | SHA-256 短縮表示 | URL 原文ではなく fingerprint |
| `schemaSha256`, `manifestSha256` | SHA-256 短縮表示 | 入力同定 |
| `listInternalName` | 3 List のいずれか | 集計対象 |
| `attempted`, `created`, `skippedIdentical`, `conflicts`, `failed` | non-negative integer | 個別行を出さない |
| `result`, `reasonCode` | 列挙値 | 例外本文・資格情報を出さない |
| `rollbackInventoryRef` | 暗号化/アクセス制限された外部参照 | 作成 item の実 ID は一般ログに出さない |

**redaction 規約**: CSV 行、氏名、住所相当、金額、メール、電話、access token、cookie、authorization header、client secret、tenant ID、SharePoint item ID を監査ログ/標準出力/Issue/PR に出力しない。障害報告は reasonCode と集計だけにし、原データの保管先へのリンクも PO 承認済みの制限先以外に残さない。

## 7. ロールバック方針

ロールバックは自動削除しない。失敗時は直ちに後続 List を停止し、既存 item を変更せず、当該 run で **作成成功が監査 inventory に証明できる item だけ**を `rollback candidate` とする。

1. まず read-only の rollback plan を作り、runId、target URL fingerprint、List、作成時の item ID、作成件数、除外理由を PO/所有者へ提示する。
2. 削除をする将来の手段は、A14 の撤去承認とは別に、対象 run・件数・承認者を明示した PO 承認を必要とする。親子順は `WorkHistory` → `Properties` → `CustomersV1` とし、各段階で残存子件数を再確認する。
3. inventory が欠ける、URL が不一致、手動作成/既存 item が混在、または子が残る場合は自動/半自動削除を行わず、サンドボックス全体の撤去を含む管理者判断へエスカレーションする。
4. デモ/本番の rollback、既存 item の削除、schema/権限の rollback は対象外である。

## 8. 承認・権限ゲート

設計の合格は実行許可ではない。将来の execute 前に、PR #27 の EG1〜EG12 と A0〜A18、PR #23 の G1〜G9 を全て承認記録で照合する。

| 段階 | 必須条件 | 実行可否 |
|---|---|---|
| 設計/ローカル dry-run | 本PRのレビューのみ。ネットワークなし | 可（現在ここ） |
| 接続 dry-run | A0〜A7、EG1〜EG12、SHA 固定、PO の接続承認 | 未承認 |
| execute | 接続 dry-run の記録、A9、A11、正しい `PO-APPROVED:` 参照、最小権限の専用アカウント | 未承認 |
| rollback plan | execute の監査 inventory、PO/所有者レビュー | 未承認 |
| rollback execute | 対象 run/件数を明記した追加の PO 承認、管理者/所有者の確認 | 未承認 |

PowerShell/PnP、Graph、CLI for Microsoft 365 のどれを選んでも、必要な管理者同意・アプリ権限・ライセンスは PR #23 §11/§12 の **要確認** のままである。最小権限と実際の委任範囲を管理者が確認するまで実装/接続しない。

## 9. SharePoint の制約と実装側の責任

SharePoint lookup は参照を表せるが、PR #25 の schema と PR #24 の executor は親削除制限を宣言していない。したがって自然キー/lookup の整合検査、入力内孤児の拒否、既存状態との差分検査、削除前の子件数検査は **ローダー/アプリケーション側の保護** であり、SharePoint が自動保証すると扱ってはならない。

同様に、SharePoint の unique lookup、transaction、全 List 横断の atomic commit、列単位権限は前提にしない。部分成功は監査 inventory と停止規約で可視化し、実機で観測する。List threshold、検索 index、権限トリミングの挙動は仕様上の断定をしない。

## 10. 将来の実装 PR の受入基準

実装 PR は、本書を変更せずに以下を自動テストで証明するまで Draft のままにする。

1. 完全一致 allowlist 以外、誤綴り、demo、root、subsite、encoding、別 port、wildcard を拒否する。
2. `--dry-run` がネットワーク/資格情報/書込みを行わず、入力エラーでゼロ件操作になる。
3. 同一 manifest の再実行は create 0、異なる同一自然キーは fail、入力重複/孤児は書込み前 fail になる。
4. 監査ログに §6 の必須フィールドだけが出て、禁止語/資格情報/CSV 値/個別 item ID が出ない。
5. 途中失敗で後続 List を停止し、rollback plan が current-run 作成物だけを含む。
6. synthetic-only 検査（架空マーカー、PII 形式拒否）と schema/CSV/manifest SHA 検査が通る。

## 11. V1〜V24 実機検証への対応表

下表は「ローダーがどのような合成データ・監査を提供すれば検証可能か」の対応であり、SharePoint の実挙動を保証しない。全項目 **要検証** で、実機検証の実施は PR #27 のゲート後である。

| ID | ローダー設計上の対応 | 状態 |
|---|---|---|
| V1 | `CustomerCode` を含む親子データの件数を List 別に監査し、URL filter 用の値はログに露出しない | 要検証 |
| V2 | lookup 解決結果を件数のみ記録し、SharePoint item ID を公開ログに出さない | 要検証 |
| V3 | view GUID は入力/ローダーの対象外。実機テストで取得する | 要検証 |
| V4 | 作成済み List URL は接続後照合の対象だが、実機で確認する | 要検証 |
| V5 | 顧客 row と format 対象フィールドを揃える。書式適用はローダー対象外 | 要検証 |
| V6 | `WorkHistory.Customer` lookup を事業 ID から解決する | 要検証 |
| V7 | 顧客 display form の書式はローダー対象外。顧客データだけを供給する | 要検証 |
| V8 | form header の URL/field 挙動はローダー対象外 | 要検証 |
| V9 | form section の省略列挙動はローダー対象外 | 要検証 |
| V10 | 表記ゆれ用の架空 seed は別の seed 改善 PR の manifest で識別する | 要検証 |
| V11 | 1,000件 manifest の件数を監査し filter pane を実機確認する | 要検証 |
| V12 | `計画`/`施工中` の件数を監査し、Or view の性能は実機測定する | 要検証 |
| V13 | 日付境界を含む manifest を指定し、CAML の評価は実機測定する | 要検証 |
| V14 | `DedupState` の値別件数を監査し、default/blank は実機観測する | 要検証 |
| V15 | List web part 接続はローダー対象外。親子レコードを用意する | 要検証 |
| V16 | lookup/text key の表示はローダー対象外。対応する両値を整合させる | 要検証 |
| V17 | 1,000件の deterministic manifest で grouping を実機測定する | 要検証 |
| V18 | List 別件数とページング前提の rowLimit は別仕様として実機確認する | 要検証 |
| V19 | 権限レベル作成はローダー対象外、専用アカウント承認後に実機確認する | 要検証 |
| V20 | サイト群/権限挙動はローダー対象外、A7 後に実機確認する | 要検証 |
| V21 | 固有権限はローダー対象外。公式確認と実機記録を分離する | 要検証 |
| V22 | `Amount` は監査で値を秘匿し、閲覧可否は専用閲覧者で実機確認する | 要検証 |
| V23 | `CustomerCode`/`PropertyCode` と lookup の不一致を preflight で拒否する | 要検証 |
| V24 | 検索反映遅延と権限トリミングは時刻付き集計で観測し、保証しない | 要検証 |

## 12. 未解決事項と次工程

- PR #25 の `DedupState` default、拡張 seed（かな/幅/長い名前/未完了案件）は別 Lane の schema/seed PR が正本になる。ローダーは schema SHA を照合するため、その PR が確定するまで実装を始めない。
- 親削除制限、metadata の保存先、監査ログの保管期限/アクセス権、rollback item inventory の暗号化方式は PO/管理者の設計判断が必要である。
- 実機 V1〜V24、管理者同意、ライセンス、専用テストアカウント、サイト存在はいずれも BLOCKED である。

次に安全にできることは、別 PR での seed/schema 改善と、その確定 SHA を用いた実装受入テストの設計である。ローダーの実装・接続・実行は、この設計だけを根拠に開始してはならない。
