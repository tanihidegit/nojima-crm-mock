# PR 棚卸し(docs/pr_triage)

古い Draft / Open PR を放置しないための棚卸し記録と運用ルール。Refs #60 #22。

## 成果物
| ファイル | 内容 |
|---|---|
| `DRAFT_PR_TRIAGE_1128.md` | 2026-11-28 時点の全旧 Draft PR(#5〜#54)の状態・MVP関連性・推奨・根拠 |
| `CLOSE_LIST.md` | close 推奨と理由、close 順序、`gh pr close` コマンド(未実行) |
| `KEEP_LIST.md` | 保留推奨と理由、再判定条件 |

## 月次棚卸しルール
- **頻度**: 月次(毎月第1営業日)。11/30 MVP 前後(11月末・12月初)は週次で臨時実施してよい。
- **対象**: 作成から 14 日以上経過した open PR(Draft 含む)。直近 14 日以内の PR は対象外。
- **実施者**: 担当エージェントが読み取りのみで一覧を作成し、PO が close/保留を承認する。エージェントが承認なしに close / merge / rebase しない。

### 手順
1. `git fetch origin main` して最新 main を確認。
2. 一覧取得: `gh pr list -R tanihidegit/nojima-crm-mock --state open --limit 200 --json number,title,createdAt,headRefOid,isDraft,headRefName`
3. 各PRを `gh pr view <n> --json body,files,baseRefName,mergeable,statusCheckRollup` で確認。
4. 変更ファイルのパスを `origin/main` と突き合わせる(同一パスが既に main にあるか、main 側が新しいか)。
5. 下表の基準で判定し、`DRAFT_PR_TRIAGE_<MMDD>.md` / `CLOSE_LIST.md` / `KEEP_LIST.md` を更新して docs PR(LOW)で提出。
6. PO 承認後に `gh pr close <n> --comment "<理由と後継>"` を実行(ブランチは削除しない)。

### 判定基準
| 判定 | 条件 |
|---|---|
| close | 内容が main に統合済み / 後継PRで置換済み / 親PRが close され孤立 / base が古く巻き戻りになる / PR 本文に SUPERSEDED 記載 / CI が恒常的に赤で後継あり |
| 保留 | main に無い設計・ツールが含まれ、次Sprint(#95 等)で参照する可能性がある。**再判定条件と期限を KEEP_LIST に必ず書く** |
| マージ検討 | main との競合が無く、MVP/Sprint に必要で、LOW かつ最新 main 基準で CI が緑。HIGH 領域は独立レビュー必須 |

### ルール
- 保留は **最大2回(2ヶ月)** まで。2回続けて参照されなければ close する。
- 積み上げPRは子から先に close(親を先に閉じない)。
- close はブランチを残す(履歴参照用)。ブランチ削除は別判断。
- 作成者は、PRを出す際に「後継/依存PR」を本文に書く(棚卸しの根拠になる)。
- HIGH 領域(認証・権限・実通信・本番適用)のPRは棚卸しでも merge 判断せず、独立レビューへ回す。
