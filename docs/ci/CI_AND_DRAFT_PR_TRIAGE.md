# CI と Draft PR 整理提案 (Refs #60 #22)

2026-11-22 時点。**提案のみ。close/merge は PO 承認後に実施する。**

## CI
- `.github/workflows/tests.yml` + `tools/ci/run_all_tests.py`: main に実在する 22 スイートを ubuntu/windows で実行 (ネットワーク・secrets 無し)。
- 既知の赤は握りつぶさず `XFAIL` として表示し、直って通ったら XPASS で失敗させる。現在の XFAIL:
  1. `provision` — `tools/provision/Invoke-Provision.ps1:190` が PowerShell 7 で JSON 整数 (Int64) の `planVersion` を `-isnot [int]` で拒否 (`PLAN_UNSUPPORTED_VERSION`)。PS 5.1 では通る。**HIGH 領域のため未修正。** 提案: `-isnot [int] -and -isnot [long]` に緩和し独立レビュー。
  2. `sandbox_client_r3` (POSIX のみ) — dangling symlink ロックの mutant テストが POSIX で失敗。**HIGH 領域のため未修正。** 実コードかテスト前提の差かを独立レビューで確認する。
- `karte` 系はブラウザ依存で skip され得る (SKIP として可視化)。

## Draft PR 整理案
| PR | 提案 | 理由 |
|---|---|---|
| #35 CI runner | close (本PRで置換) | 旧14スイート前提で main では常時赤 |
| #26 views spec docs / #38 (#26 stack) | close | views は #55 (views_gen) で main 済み |
| #27 e2e plan | close | #58 で main 済み |
| #28 loader spec / #37 (#28 stack) | close | `tools/loader` 実装が main 済み |
| #32 sandbox readiness | close | #48 (V1-V24 runbook) で置換済み |
| #29 ref integrity | 保留 (設計のみ・要PO判断) | main に同等の整合性設計が見当たらない。docs のみ land するなら rebase 必要 |
| #44 PO decision packet / #34 merge-plan | #66 (GO/NO-GO) と重複確認の上 close 推奨 | 決定事項は #66 に集約 |
| #47, #53, #54 realclient/readiness | 維持 (Draft) | HIGH・資格情報ゲート待ち |
| #5-#11, #16-#21, #23, #40, #45 | 古い 11/13-17 系。PO が不要と確認でき次第 close | 内容は後続 PR で main へ統合済みのものが多い |
