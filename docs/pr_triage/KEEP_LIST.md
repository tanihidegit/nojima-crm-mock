# 保留推奨 PR 一覧(2026-11-28)

`DRAFT_PR_TRIAGE_1128.md` の結果。保留 = Draft のまま open を維持し、**次回の月次棚卸し**(README 参照)で再判定する。
いずれも 11/30 MVP の必須経路ではなく、マージ検討には rebase(base を main に付け替え)が前提。

## 一覧(5件)
| PR | HEAD | 保留理由 | 再判定の条件 / 次アクション |
|---|---|---|---|
| [#8 Tools: guard build_v3 test against silent re](https://github.com/tanihidegit/nojima-crm-mock/pull/8) | `4ebaf99` | main に同等の refresh ガードが無い唯一の旧ツール変更。Excel 取込を再開する場合のみ価値があるため、base(#6)を外して rebase する前提で保留。MVP必須ではない。 | Excel取込(v3系)を再開しないと決まれば close。再開するなら base を main に rebase し、v3依存の記述を除く。 |
| [#15 Docs: CRM data model design (Refs #13)](https://github.com/tanihidegit/nojima-crm-mock/pull/15) | `59b4d51` | エンティティ・移行は `docs/impl/DATA_MODEL_DECISIONS.md`・`docs/migration/` で後継済みだが、ID重複排除と権限設計の独立文書は main に見当たらない。#95 Sprint で参照する可能性があるため、必要部分のみ新規PRで抽出して close する前提で保留。 | #95 Sprint の権限・重複排除設計に必要な部分を新規PRで抽出 → 抽出後に close。2サイクル(2ヶ月)参照されなければ close。 |
| [#29 Design CRM referential integrity safeguards](https://github.com/tanihidegit/nojima-crm-mock/pull/29) | `302d11c` | `REFERENTIAL_INTEGRITY_PROPOSAL.md` と `tools/integrity/` は main に無く、同等の整合性設計も見当たらない(既存整理案も保留)。ただし `tools/seed/*` は main が新しく、rebase 時にそこを除外する必要がある。#95 Sprint で要否判断。 | #95 Sprint 2 で整合性設計を採用するか判断。採用なら `tools/seed/*` を除外して rebase(独立レビュー前提)。不採用なら close。 |
| [#47 Docs: real SharePoint client design (sandbox](https://github.com/tanihidegit/nojima-crm-mock/pull/47) | `35e25ee` | 同設計書は main に無い(`docs/realclient/` には ACCESS_CHECKLIST / PNP_STAGE_A_RUNBOOK のみ)。HIGH領域の設計で資格情報ゲート待ち。実クライアント再開時の参照用に保留(#53 は close のため、設計書は本PRにのみ残る)。 | 実クライアント(Graph/PnP)再開が決まるまで保留。再開時は `docs/realclient/` へ設計書のみ docs PR 化。 |
| [#54 Docs: sandbox dry-run evidence and first-liv](https://github.com/tanihidegit/nojima-crm-mock/pull/54) | `d90f7e8` | コードリーディングによる dry-run 無通信の確認記録は main に無い。11/30前後のライブ実行計画の参考になるため保留(鮮度が落ちたら close)。 | 11/30 ライブ実行が完了したら実測証跡で置換されるため close。 |

注意: #29 の `tools/seed/*` は main が新しい。#8 は base が #6(close 推奨)のため、保留する場合は base を main に付け替える必要がある。
