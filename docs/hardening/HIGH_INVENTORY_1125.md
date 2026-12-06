# HIGH 領域 棚卸し (2026-11-25 時点)

- 基準: `origin/main` = `f9c721c`(#111)。**docs のみ・コード/HIGH 領域は無変更・実通信なし・実機適用なし。**
- 根拠: PR #73/#74/#83/#85/#87/#88/#89/#101 の本文、`git log`、現行コード、`docs/*`、Issue #57/#75/#95。推測は書かず、確認できなかった点は「未確認」と明記する。
- 関連: 順序案は [NEXT_HARDENING_PLAN.md](NEXT_HARDENING_PLAN.md)、コードパス解説は [CRITICAL_PATHS_IN_CODE.md](CRITICAL_PATHS_IN_CODE.md)。
- HIGH の定義: `tools/integration/land_check.py` の `HIGH_PREFIXES`(`tools/provision/`・`tools/loader/`・`tools/sandbox_client/`)と `HIGH_FILES`(`allowed_sites.txt`)。`lists.json` はこの機械判定には**含まれない**(PR #87/#89/#101 が HIGH 扱いと自己申告している運用上の HIGH)。→ §3 参照。

## 0. タスク記述との読み替え(要確認事項)
| 依頼文の記述 | 実際 | 根拠 |
|---|---|---|
| `schema/lists.json` | **`provisioning/schema/lists.json`** | #101 本文の注記。ルート直下に `schema/` は無い |
| `tools/loader` の Note 型検証(#101) | **`tools/contract/contract.py`** の `_check_value`(`MAX_NOTE=20000`)。`tools/loader/loader.py` の `_convert` に `Note` 分岐は無い(Text 同様に素通し) | #101 本文「`contract.py`: Note 型の検証を追加」、現行コード。loader への #101 の変更は fixtures のみ |
| `tools/sandbox_client` RunLock (#242 draft) | Windows 固定ローカル NTFS 上の外部 lock file。`CREATE_NEW` で取得し、保持した Win32 handles と handle disposition で解放。checkout の外、明示 drive-letter path、非 reparse components、current-user owner と owner-only DACL が必要 | 現在のコードと PR #242 draft。Issue #75 の旧 empty-directory/unlink+rmdir failure mode は directory-lock implementation を前提としており、現行 file-lock lifecycle には該当しない。Crash-stale file fails closed; operator procedure is in `ACCESS_CHECKLIST.md`. |

## 1. 領域別の現状表
「バージョン」はコード/データ中に実在する識別子のみ(別途のリリース番号は存在しない)。

| 領域 | バージョン識別子 | 最終変更 PR(`git log`) | 直近のハードニング履歴 | 既知リスク(根拠付き) |
|---|---|---|---|---|
| `tools/provision`(`provision.py`, `Invoke-Provision.ps1`) | `planVersion=1` / `schemaVersion=1` | スクリプト本体: **#85**。テスト: **#88**、**#101**(`test_provision.py` のみ) | #85 PS7 の Int64 許容(`planVersion`/`seq`) → #88 `decode_ps_output` を Windows ANSI CP 非依存化(テストのみ) | ①`-Execute`(PnP 接続)の実機挙動は未検証(`PROVISIONING_RUNBOOK` Known limits、`PNP_STAGE_A_RUNBOOK`)。②既存 List/Field は schema と突合しない(`skipped-exists` のみ)。③インデックスは同一 run で作った列のみ。④List 名≠内部名の再実行検知は best-effort・実機未検証 |
| `tools/loader`(`loader.py`, `site_guard.py`, `client.py`) | なし(manifest に SHA/件数) | コード: PR 番号なしの個別コミット(`eaa8e89` ほか)。**#89/#101 は fixtures のみ** | `execute()` が毎回生入力から信頼を再導出、`site_guard` は provision ガードを import(読込不可なら全拒否) | ①`_convert` に Note の長さ検証なし(contract 側のみ)。②ネットワークコードなし(実クライアントは `sandbox_client`)。③`LOADER.md` の非目標: ロールバック実行・manifest 署名・接続 dry-run |
| `tools/sandbox_client`(`graph_client.py`, `run_sandbox.py`) | なし(`CRM_SANDBOX_LIVE` ゲート) | `graph_client.py`: **#74**、`run_sandbox.py`: **#242 draft** | `f978feb` 初版(arming gate・read-back 冪等・pin SHA・RunLock・期限)→ #73/#74; #242 drafts external Windows NTFS handle-bound RunLock | ① crash-stale lock file contains nonce/PID/UTC and stays fail-closed until inspected; see `ACCESS_CHECKLIST.md`. The old #75 empty-directory window was specific to unlink+rmdir directory locks. ②watchdog limits noted above. ③real sockets/tenant remain unverified. ④Graph response shape, lookup write format, indexed filters, and date formats remain unverified. |
| `provisioning/schema/lists.json` | `schemaVersion=1`。3 List / **43 列**(CustomersV1 12・Properties 7・WorkHistory 24) | **#101**(前: #89) | #89 `SalesRecordedOn`・`RunId`×3 → #101 WorkHistory 8 列・`LastContactNote` を追加のみ | ①**実機未適用**(#11 承認待ち)。②列追加後に UI の contract(`crm_contract.json` の `select`)が先行すると未適用 List で存在しない列エラーになり得る(#89 レビュー観点)。③#101 の列名・選択肢は暫定(Salesforce 実項目の確認後に**追加**で調整)。④`indexed=true` の列が増えた(5000 件閾値への影響は #89 は「軽微」と評価、#101 の増分 4 本は未評価) |
| `tools/provision/allowed_sites.txt` | なし | `4f51323`(2026-11-18 sandbox サイトを登録) | 完全一致のみ・ワイルドカード拒否・名前に `sandbox` 必須かつ `mock` 禁止・デモ/ルートはコードで hard-deny | ①現在 1 行のみ(`nojimak.sharepoint.com/sites/nojima-crm-sandbox`)。`run_sandbox._only_site()` は **ちょうど 1 行**を要求(2 行目を足すと `ALLOWLIST_INVALID`)。②`PNP_STAGE_A_RUNBOOK` 2-A: 綴り違い(`nojima`/`nojimak`)は不一致で拒否される → 文字まで同一の確認が運用手順 |

## 2. 未解決の改善候補(見つかっているが MVP 対象外)
| ID | 内容 | 出典 | 11/30 の扱い |
|---|---|---|---|
| H-1 | RunLock crash recovery: verify and manually remove an abandoned nonce/PID/UTC lock file after confirming the PID is gone and no operator is active | Issue #75 (old directory-lock description; implementation replaced in PR #242 draft) | Current code fails closed; see `ACCESS_CHECKLIST.md`. No automatic stale-lock takeover. |
| H-2 | Windows の宙に浮いたシンボリックリンクの狭い窓(#57 MINOR3) | Issue #57 | 後回し(N1)。**注**: 現行 RunLock は `os.path.lexists` で既存エントリを拒否する設計に変わっており、MINOR3 が現行コードで解消済みかは**未確認**(要レビュー判断) |
| H-3 | watchdog の DNS / TLS ハンドシェイク段階の期限 | #74 本文 | 未起票。初回 live は単独・検証サイト限定 |
| H-4 | `run_sandbox.py --snapshot`、webUrl 末尾検証、件数読取、UI 契約の読取クエリの実機検証 | #57 コメント / N4 | 後回し(手動スナップショット P8 で代替) |
| H-5 | #25 MINOR: unique/required・Lookup 対象型の固定、DateTime/Number/Currency 書式未指定、SharePoint 主張の unverified ラベル、A5 未定義 | #57 / N2 | 後回し |
| H-6 | #45 MINOR: 同名ビュー 5 件が `lists.json` と不一致、`DedupState=通常` フィルタ(要業務判断)、CAML エスケープ | #57 / N3 | 条件付き後回し(ビューを適用するなら A8 を先に実施) |
| H-7 | `Invoke-Provision.ps1` の既存 List/Field の drift 検知、既存列へのインデックス付与 | `PROVISIONING_RUNBOOK` Known limits | 未起票 |
| H-8 | `loader._convert` の Note 長さ検証(contract と二重化するか) | 現行コード(本棚卸しで確認) | 未起票。#101 時点で Note 列はサンプル CSV 上空欄 |
| H-9 | `RunId` 値の付与と SalesRecordedOn の seed 出力(承認後の別 PR) | #89 本文 | 承認後(#11) |
| H-10 | #101 の Choice 値・表示名の確定(Salesforce 実項目確認後に追加で調整) | #101 本文 | #95 の後続 |
| H-11 | schema_diff による実機スナップショットと新スキーマの差分確認(適用前) | #101 レビュー観点 5 | 実機適用の前提 |

## 3. CI カバレッジの隙間
現行 CI: `.github/workflows/tests.yml`(`on: pull_request` のみ、ubuntu-latest / windows-latest、Python 3.12、`python -I tools/ci/run_all_tests.py`、ネットワーク・secrets なし)。スイート 25 件、xfail 登録は現在 0 件(#84 が `sandbox_client_r3`、#85 が `provision` の xfail を除去)。

| # | 隙間 | 根拠 | 影響 |
|---|---|---|---|
| G-1 | **`push`(main)/`schedule` トリガーなし**。PR 外の main 直接変更・マージ後の合成状態を CI が見ない | `tests.yml` | #89 は「#87 をマージした後の組合せは CI で確認してください」と明記しており、PR 間の合成は人手 |
| G-2 | **`-Execute` 経路(PnP 接続・List/列/ビュー作成)は一切テストされない**。dry-run とガードのみ | `PROVISIONING_RUNBOOK`、#85 本文(実通信なし) | 実機初回 live で初めて出る不具合を CI は検出できない |
| G-3 | PowerShell は runner 既定のシェルのみ。#85 は pwsh 7 と Windows PowerShell 5.1 の**両方**で手元確認したが、CI は runner 付属に依存し 5.1 を固定していない | #85 本文 | シェル差(Int64 型など)の再発を CI が固定しない |
| G-4 | `land_check.py` は **Python のテストのみ**実行(PowerShell テストは対象外) | `tools/integration/README.md` Limits | HIGH PR の PS 変更は land_check では検証されない |
| G-5 | HIGH の機械判定に **`provisioning/schema/lists.json` と `tools/contract/` が含まれない**(`HIGH_PREFIXES`/`HIGH_FILES`)。タイトル `HIGH` の自己申告頼み | `land_check.py` | #89/#101 は自己申告で HIGH 扱いだが、申告漏れを検出できない |
| G-6 | **独立レビューの成立を CI は検証しない**。#83/#87/#88/#89 のレビュー成立は「未確認」と記録 | `EVIDENCE_MATRIX`「未解決 HIGH 指摘」行 | 「未解決 HIGH 指摘 0 件」は UNVERIFIED(棚卸し記録がなかった。本書が一次棚卸し) |
| G-7 | allowlist の**内容**(登録サイトが実在し sandbox か)は CI で検証不能。構文・ガードのみ | `test_provision.py`(ファイル内容の固定)、`PNP_STAGE_A_RUNBOOK` 2-A | 登録値の誤りは運用手順(文字まで同一の確認)に依存 |
| G-8 | `karte` 系 3 スイートは `allow_skip`(ブラウザ依存)。ローカルでは karte_bundle / karte / karte_sp_rest / sandbox_client_r2 が環境起因で FAIL する例が #85/#89 本文にある | #85・#89 本文 | HIGH 領域の `sandbox_client_r2` がローカルで赤になり得る(原因は環境起因との記載。CI 側結果は PR ごとに確認) |
| G-9 | `watchdog`(#74)の実ソケット動作は注入 opener のオフラインテストのみ(7 件) | #74 本文 | 実 TLS/DNS での挙動は未検証 |
| G-10 | 実機スキーマとの突合(`schema_diff` の実機スナップショット)は手動(P8) | `CRITICAL_PATH_1127` N4 | 適用前の差分確認は CI 外 |

## 4. 関連 PR 一覧(HIGH 関連・本棚卸しの対象)
| PR | 領域 | 要旨 | マージ日(UTC) |
|---|---|---|---|
| #73 | sandbox_client | RunLock: 自分のロックのみ解放 | 2026-11-21 |
| #74 | sandbox_client | 総期限 watchdog(ヘッダ trickle 対策) | 2026-11-21 |
| #83 | tools/mapping(HIGH 申告) | PO 決定 #1〜#8 に合わせた変換修正 | 2026-11-22 |
| #85 | provision | PS7 Int64 許容 | 2026-11-22 |
| #87 | tools/mapping(HIGH 申告) | 売上計上日≠完成引渡日の検査を撤去 | 2026-11-22 |
| #88 | provision(テストのみ) | decode_ps_output の CP 非依存化 | 2026-11-22 |
| #89 | lists.json | `SalesRecordedOn`・`RunId` 追加 | 2026-11-22 |
| #101 | lists.json / contract | WorkHistory 8 列・`LastContactNote`・Note 検証 | 2026-11-25 |

注: `tools/mapping`(#83/#87)は `land_check` の HIGH プレフィックス外だが PR 側が HIGH 申告している。本書の領域表(§1)には含めていない(依頼の対象領域外)。

## 5. 2026-11-26 追補（GitHub 状態確認）

### 確認済み
- GitHub `main` の確認時点 HEAD: `3d381ddfabc955a2977ffa7e9a5f2b523506dee1`（2026-11-26、PR #132）。この追補前の文書は `f9c721c`(#111) を基準としており、main との差分をこの追補で記録する。
- Issue #60 は OPEN。#75 は OPEN（Issue 本文は旧 directory-lock failure mode を記載）。PR #242 draft はその lifecycle を単一の外部 nonce/PID/UTC file と handle-bound cleanup に置換する。#80 は CLOSED。#80 のコメントでは、修正は #83/#87 で main 反映済み、旧データ8項目の突合せは未実施と記録。
- PR #101/#106/#117 はいずれも MERGED。各 PR の GitHub 記録に独立レビュー結果のコメントがあり、offline-tests の ubuntu-latest / windows-latest は全て SUCCESS。
  - #101: WorkHistory 8列と CustomersV1.LastContactNote の追加、Note 検証等。レビュー記録は BLOCKER/HIGH/MEDIUM/LOW 各0、対象5 suites PASS。
  - #106: Choice列書式3本と WCAG AA 検証。レビュー記録は BLOCKER/HIGH なし、MEDIUM/LOW の改善提案あり。CI両OS SUCCESS。
  - #117: 架空サンプルを30件に拡張。レビュー記録は全重大度の指摘なし、データ整合性確認、CI両OS SUCCESS。
- 上記「独立レビュー」は GitHub にその見出しで登録された記録の存在を確認したという意味に限定する。レビュー投稿者はいずれも repository owner `tanihidegit` のため、別人による独立性は確認できない。実機適用・実データでの検証を示すものでもない。
- 指定ファイル `docs/hardening/HIGH_INVENTORY_1125.md` を変更する open PR は、確認時点で見つからなかった。open PR #133/#134 は別の docs ファイルを変更。
- Issue #60 の 11/26 コメントは、旧デモの顧客15件（期待5件）不一致が継続中であり、P5 GO ブロッカーと記録。11/26 の件数と `LastItemUserModifiedDate` は 11/25 と不変。行の由来・監査ログ等は未確認で、データを開いて調査した記録はない。

### 未確認・未解決
- #75 の事象を実環境で再現したか、空ロックの自動回復案を採用するかは未確認。現状記録はフェイルクローズと運用手順。
- #80 の旧データ8項目突合せの実施結果は未確認（Issue コメント上は11/30後の作業）。
- PR #101/#106/#117 のレビューコメントは owner による投稿であり、第三者レビュー成立は未確認。CI は GitHub 上の該当 PR に対する結果で、実機・実テナント適用を検証しない。
- main の `docs/hardening/HIGH_INVENTORY_1125.md` に記載されたコード・スキーマの現況を、今回の調査で全ファイル再読込して再検証したわけではない。上記 PR のレビュー記録と Issue 状態を照合した追補である。
- 2026-11-26 時点の Issue #60 全体の完了判定、SharePoint sandbox の現行スキーマ・データ、権限・監査証跡は未確認。
