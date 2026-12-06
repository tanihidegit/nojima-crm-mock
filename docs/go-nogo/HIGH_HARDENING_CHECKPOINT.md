# HIGH 領域ハードニング チェックポイント（2026-11-25）

- **目的**: [DRYRUN_REPORT_1125](DRYRUN_REPORT_1125.md) §2 (3)「未解決 HIGH の棚卸し」の確認用に、[HIGH_INVENTORY_1125](../hardening/HIGH_INVENTORY_1125.md) の要点と独立レビュー記録を 1 枚にまとめる。
- **基準**: `origin/main` = `1702957`（#120）。**docs のみ・コード/HIGH 領域は無変更。**
- **出典**: HIGH_INVENTORY_1125、[FINAL_SUMMARY_1127](FINAL_SUMMARY_1127.md) §5、各 PR 本文・コメント（`gh pr view`）、`git log`。推測しない。
- **「独立レビュー」の定義**: PO決定（2026-11-22、Issue #60）により、別AI（Codex）のレビューを独立レビューと認める（GitHub 上の投稿者は同一アカウント。FINAL_SUMMARY §5）。

## 1. 完了した HIGH 関連 PR（10 本）

| PR | 領域 | 要旨 | マージ（UTC） | 独立レビュー（Codex）の記録 |
|---|---|---|---|---|
| #73 | sandbox_client | RunLock: 自分のロックのみ解放 | 2026-11-21 | MEDIUM 指摘（TOCTOU）→修正（`1e08cbe`）→再レビューの MEDIUM→修正（`662fc9c`）まで PR コメントに記録。**最終の再レビュー結果（指摘 0）の記録は PR コメントに見当たらない** |
| #74 | sandbox_client | 総期限 watchdog | 2026-11-21 | HIGH/MEDIUM 指摘→修正後（`0ce28c4`）再レビュー→merge（FINAL_SUMMARY §5） |
| #83 | tools/mapping | PO決定 #1〜#8 に合わせた変換修正 | 2026-11-22 | 初回「修正要」（BuildingType・売上計上日）→ `460d479` で対応→merge |
| #85 | provision | PS7 の Int64 許容 | 2026-11-22 | `3be03ef` PASS（指摘なし。pwsh 7.7.0 / Windows PowerShell 5.1） |
| #87 | tools/mapping | 売上計上日≠完成引渡日の検査を撤去 | 2026-11-22 | `08a6d57` BLOCKER/HIGH/MEDIUM なし |
| #88 | provision（テスト） | decode_ps_output の CP 非依存化 | 2026-11-22 | `b5d1110` 指摘なし |
| #89 | lists.json | `SalesRecordedOn`・`RunId` 追加 | 2026-11-22 | `e754302` BLOCKER/HIGH/MEDIUM なし（コメントのみ） |
| #101 | lists.json / contract | WorkHistory 8 列・`LastContactNote`・Note 検証 | 2026-11-25 | `1b12c51` 指摘 0 件（既存列の変更・削除 0、追加のみ） |
| #106 | views | Choice 列の列書式 JSON 3 本・WCAG AA テスト（未適用） | 2026-11-25 | `ca12ceb` BLOCKER/HIGH なし |
| #117 | provisioning/sample | 既定 30 件へ拡張（追加のみ・架空データ） | 2026-11-25 | base `main@0dbaaa0c`／head `b0e49a8`: BLOCKER/HIGH/MEDIUM/LOW なし。CI `offline-tests`（ubuntu／windows）SUCCESS（PR コメント） |

- **全件 Codex 独立レビュー済み（指摘 0、または指摘は修正で解消済み）。** 例外の注記: #73 は最終の再レビュー結果の記録が見つからない（上表）。この 1 点は PO が Issue #60 の記録で確認する。
- 補足: #84（xfail 解除・BLOCKER〜LOW なし）も FINAL_SUMMARY §5 に記録あり（依頼の 10 本の外）。
- #83・#87・#88・#89 は EVIDENCE_MATRIX／HIGH_INVENTORY（G-6）で「レビュー成立は未確認」とされていた。FINAL_SUMMARY §5 に各 PR の対象 HEAD と結果の記録があり、本書はそれを転記している。CI は独立レビューの成立を検証しない（G-6）ため、根拠は PR コメントである。

## 2. 11/30 MVP 時点のステータス

| # | 項目 | 内容 | 11/30 の扱い | ステータス |
|---|---|---|---|---|
| H-1 | RunLock stale lock file (Issue #75's directory-lock case is superseded by PR #242 draft) | A crash can leave the nonce/PID/UTC lock file and block later runs; this is fail-closed and requires operator review and manual cleanup per `ACCESS_CHECKLIST.md`. | PR #242 draft implements handle-bound file lifecycle. | Current behavior documented; fresh HIGH review pending. |
| H-2 | Windows の宙に浮いたシンボリックリンク（#57 MINOR3） | 現行 RunLock は `lexists` で拒否する設計に変わり、解消済みかは**未確認** | 後回し | 未確認（要レビュー判断） |
| H-3 | watchdog の DNS／TLS ハンドシェイク段階 | #74 本文 | 未起票。初回 live は単独・検証サイト限定 | 11/30 後 |
| H-4 | `--snapshot`・webUrl 末尾検証・件数読取・UI 契約の読取クエリの実機検証 | #57 コメント／N4 | 手動スナップショット（P8）で代替 | 11/30 後 |
| H-5 | #25 MINOR（unique/required 等） | #57／N2 | 後回し | 11/30 後 |
| H-6 | #45 MINOR（同名ビュー 5 件の不一致・`DedupState=通常` フィルタ・CAML エスケープ） | #57／N3 | 条件付き後回し（ビューを適用するなら A8 を先に実施） | 条件付き |
| H-7 | 既存 List/Field の drift 検知・既存列へのインデックス付与 | PROVISIONING_RUNBOOK | 未起票 | 11/30 後 |
| H-8 | `loader._convert` の Note 長さ検証 | 現行コード | 未起票。Note 列はサンプル CSV 上空欄 | 11/30 後 |
| H-9 | `RunId` 値の付与・`SalesRecordedOn` の seed 出力 | #89 本文 | 承認後（#11） | 11/30 後 |
| H-10 | #101 の Choice 値・表示名の確定 | #101 本文 | #95 の後続 | 11/30 後 |
| H-11 | schema_diff による実機スナップショットと新スキーマの差分確認 | #101 レビュー観点 | 実機適用の前提 | 11/30 後 |

出典: HIGH_INVENTORY_1125 §2。**上表の「許容」は Issue #75 のみ**（PO 決定。FINAL_SUMMARY §5）。open の HIGH Issue のうち、独立レビュー記録がないものは #75（許容）と #57（残りは MINOR）。**#80** は #83・#87 で対応した可能性があるが close 未確認（EVIDENCE_MATRIX §2）。

### 領域別の実機状況（HIGH_INVENTORY §1 の要点）

| 領域 | 識別子 | 実機での状況 |
|---|---|---|
| `tools/provision` | planVersion=1 / schemaVersion=1 | `-Execute`（PnP 接続）の実機挙動は未検証 |
| `tools/loader` | なし（manifest に SHA/件数） | ネットワークコードなし。ロールバック実行・manifest 署名は非目標 |
| `tools/sandbox_client` | `CRM_SANDBOX_LIVE` ゲート | 実ソケット・実テナントでの検証は #74 時点で未実施（本書の追加確認なし） |
| `provisioning/schema/lists.json` | schemaVersion=1・3 List／43 列 | **実機未適用**（#11 は 11/30 後に持ち越し） |
| `allowed_sites.txt` | なし | 1 行のみ（sandbox）。2 行目を足すと `ALLOWLIST_INVALID` |

注: 上の実機状況の記述は #74 時点・2026-11-25 の棚卸し時点の記録で、その後 EVIDENCE_MATRIX §0-A が 30 件投入と E2E 4/4 を記録している（READ ONLY・手動UI）。

## 3. CI カバレッジの隙間（HIGH_INVENTORY §3 の要約・11/30 前は対応しない）

G-1 push／schedule トリガーなし、G-2 `-Execute` 経路は未テスト、G-3 PowerShell 5.1 固定なし、G-4 land_check は PS テスト対象外、G-5 `lists.json`・`tools/contract/` が HIGH 機械判定外、G-6 独立レビュー成立を CI は検証しない、G-7 allowlist の内容は検証不能、G-8 karte 系は allow_skip、G-9 watchdog は注入 opener のオフライン試験のみ、G-10 実機スキーマ突合は手動。

## 4. Issue #60 への記録に向けて

- GO 必須(3)の要件: 棚卸し表が Issue #60 に記録され、**未解決 HIGH は 0 件、または残件を PO が許容と記録**（#75 は許容済み）。許容は件名・理由・回復手順つきで記録する。
- 棚卸し自体は 2026-11-22 に Issue #60 へ記録済み（FINAL_SUMMARY §3-3）。CRITICAL_PATH P13（記録の確認）が未完扱い。本書は確認用の要約で、**Issue への転記は人の作業**。
- 未確認として残る点: H-2（#57 MINOR3 の解消有無）、#80 の close、#73 の最終再レビュー結果の記録。
- 本書は既存 docs を変更しない。判定は PO。
