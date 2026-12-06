# 次のハードニング計画 (11/30 後の順序案)

- 提案のみ。**着手・マージ・実機適用は PO 承認後**。本書自体は docs のみで、コード/HIGH 領域は変更しない。
- 前提となる事実は [HIGH_INVENTORY_1125.md](HIGH_INVENTORY_1125.md)(項目 ID H-n / G-n はそこを参照)。コードパスは [CRITICAL_PATHS_IN_CODE.md](CRITICAL_PATHS_IN_CODE.md)。
- **作業量は著者の目安(推定)**であり、PR/Issue に記録された見積りではない。S = 半日以内 / M = 1〜2 日 / L = 3 日以上(レビュー待ち除く)。
- 「独立レビュー」はこれまでの運用(HIGH 領域の変更は別 AI/別人レビュー必須。#74/#85/#88/#89/#101 の本文)に従う。

## 1. 優先順位の付け方
`影響範囲 × 既知リスク`:
- 影響範囲 = 変更/欠陥が波及する先(実機のデータ・権限・全員の CI)。
- 既知リスク = 根拠が文書化済みで、かつ実機初回 live・Salesforce 廃止移行(#95)で踏む可能性が高いもの。
- 11/30 MVP は「live なしの最小路線」が基本(`CRITICAL_PATH_1127` §5)。したがって下表は **11/30 後、実機適用(#11)に進む前**の順。

## 2. 順序案
| 順 | 項目(inventory ID) | 内容 | 領域 | 作業量 | 独立レビュー | 理由 |
|---|---|---|---|---|---|---|
| 1 | 実機スキーマとの差分確認の手順固定(H-11, G-10) | 適用前に実機の列定義スナップショットを取り、`schema_diff` で「追加のみ・destructive なし」を確認する手順を runbook 化(コード変更なしの docs が中心) | docs(HIGH 非接触) | S | 不要(docs)。ただし手順の妥当性は管理者が確認 | #89/#101 の追加列を実機に載せる唯一の安全確認。既に schema_diff とテストは存在(#101: 70 件) |
| 2 | CI の穴埋め(LOW): `push`(main)トリガー追加・HIGH 判定拡張の**提案** (G-1, G-5) | `tests.yml` に `push: branches: [main]` を足す案、`land_check.HIGH_PREFIXES` に `provisioning/schema/` と `tools/contract/` を足す案 | CI / `tools/integration`(後者は HIGH ではないが判定基準を変える) | S〜M | **要**(基準変更は人が確認。`tools/integration` は HIGH プレフィックス外だが、HIGH 判定を担うため) | PR 間の合成状態を main で検出できない(#89 が明記した実例)。コスト小・効果大 |
| 3 | `Invoke-Provision.ps1` の dry-run 差分強化 (H-7, G-2) | 既存 List/Field の drift を報告(読取のみ・変更しない)する検討。まず設計 docs | provision | M(設計 S + 実装 M) | **必須** | 実機に既に 3 List がある場合(`PNP_STAGE_A_RUNBOOK` K2)、`-Execute` が実質 no-op になり drift が見えない。`PROVISIONING_RUNBOOK` が Known limit と明記 |
| 4 | `RunLock` stale-file recovery / release review (H-1, H-2) | Issue #75 describes the superseded directory lock; PR #242 draft uses a single nonce/PID/UTC file and handle-based deletion. Stale files fail closed and require the documented operator procedure; automatic takeover remains out of scope. | sandbox_client | M | **必須**(排他制御の変更) | See `ACCESS_CHECKLIST`; Issue #57's requested single-run and nonce-owned release properties are implemented without a downstream fencing token. |
| 5 | watchdog の DNS/TLS 段階 (H-3, G-9) | DNS 解決・TLS ハンドシェイクの総期限。実ソケットでの検証は sandbox QA のみ | sandbox_client | M〜L | **必須** | #74 が「未対応」と明記。初回 live は単独・少量・検証サイト限定のため緊急度は低い |
| 6 | `loader._convert` の Note 検証整理 (H-8) | contract(`MAX_NOTE=20000`)とのずれを解消するか、現状維持を決定として記録 | loader | S | **必須**(HIGH) | 現状は contract 側のみ。Note 列に実データを載せる(#95 後続)前に決めたい |
| 7 | #25/#45 の MINOR 解消 (H-5, H-6) | unique/required 固定・書式・ビュー同名不一致・CAML エスケープ | lists.json / views / tests | M | schema を触る場合は**必須** | ビューを適用すると決めた時点で前倒し(`CRITICAL_PATH_1127` N3「条件付き」) |
| 8 | Salesforce 廃止移行の後続列調整・RunId/SalesRecordedOn の値出力 (H-9, H-10) | Salesforce 実項目確認後に**追加のみ**で調整。値出力は承認後 | lists.json / tools/seed / tools/mapping / tools/migration | 項目数に依存(M〜L) | **必須**(列追加ごと) | #95 の本体。#101 の方針(追加のみ・既存列は指紋テストで固定)を踏襲 |
| 9 | `run_sandbox.py --snapshot` 等の実機検証自動化 (H-4) | 列定義の読取・webUrl 末尾検証・件数読取 | sandbox_client | L | **必須** | PO が自動取得を求めた場合のみ(`CRITICAL_PATH_1127` §5-5)。手動 P8 で代替可能 |

### allowed_sites.txt の扱い
- 変更は原則「サイトを追加する」ときだけで、**単独 PR・独立レビュー必須・PO の確認(URL を文字まで同一)**。順序案には載せない(必要が生じた時点で別途)。
- 注意: `run_sandbox._only_site()` は allowlist が**ちょうど 1 行**であることを要求する。2 サイト目を追加する場合はコード側の判断も同時に必要(同じ PR に含めるかを事前に決める)。

## 3. 並行可否と依存
- 1・2 は他に依存せず先に着手可。3〜6 は HIGH のため、**同時に複数の HIGH PR を並べない**(レビュー担当と衝突検知のため。`land_check` の「同一パス PR は後続を再確認」の運用に従う)。
- 7・8 は実機適用(#11 承認)と PO の業務判断(ビュー適用・Salesforce 項目確定)に依存。
- いずれも **#11 の承認なしに実機適用はしない**。
- 8(スキーマ追加)を行うたびに、(a) 既存列の指紋テストが通る、(b) `contract.py --check` が OK、(c) dry-run plan が「追加のみ・destructive:false」であること、を #101 と同じ形で PR 本文に記録する。

## 4. 独立レビューの要否まとめ
| 種別 | 要否 |
|---|---|
| `tools/provision`・`tools/loader`・`tools/sandbox_client`・`allowed_sites.txt` のコード/設定変更 | **必須**(別 AI/別人) |
| `provisioning/schema/lists.json` の変更 | **必須**(#89・#101 の運用) |
| `tools/contract`・`tools/mapping`・`tools/seed` の schema 追随のみ | レビュー対象に含めて同時確認(#89・#101 は同一 PR 内で扱った) |
| docs のみ・CI 設定の提案 | 通常レビュー(LOW) |
| HIGH PR の独立レビュー成立の記録 | 現状 CI で検証されない(G-6)。PR コメントにレビュー者・対象 HEAD SHA を残す運用を推奨 |

## 5. 未確認事項(計画の前提として PO/管理者に確認が要るもの)
1. #83・#87・#88・#89 の独立レビューが成立したか(`EVIDENCE_MATRIX` は「未確認」と記録)。
2. Issue #80 の 8 項目と #83/#87 の個別突合(`CRITICAL_PATH_1127` N6「未確認」)。
3. sandbox の 3 List が既に実機にあるか(`PNP_STAGE_A_RUNBOOK` K2「未確認」)。
4. Independent HIGH review of the final PR #242 head and CI completion.
5. 本書の作業量(S/M/L)は著者の目安。
