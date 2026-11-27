# Sprint 2 詳細計画 — Opportunities / Contracts

**期間**: 2026-12-08〜12-14（案、7日）  
**追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)  
**設計**: [Opportunities List](OPPORTUNITIES_LIST_DESIGN.md) / [Contracts List](CONTRACTS_LIST_DESIGN.md)

> [!CAUTION]
> 本書は計画のみ。schema PR の実装は Sprint 2 の別作業であり、本書作成では schema を変更しない。実機適用・Salesforce 実データ・権限変更・本番展開は行わない。schema 変更は HIGH、Codex 等の独立レビュー必須。マージは PO 判断。

## 目標・前提

商談・契約を WorkHistory の単一行項目から独立 List に分離し、1顧客に複数商談、1工事に複数契約を記録できる設計と schema PR を準備する。設計案の Salesforce 実項目との突合、Choice 確定、既存列との移行・併存方針の確認が前提。PO の項目提供が間に合わない値は「未確定」として保留し、推測で schema に固定しない。

## 日別計画

| 日 | 作業 | 成果・完了条件 |
|---|---|---|
| Day 1（12/8） | Opportunities schema PR（HIGH）を作成。設計書の列・Choice・Lookup を反映し、既存列への変更がないことを確認 | PR 起票、schema_diff・関連 CI 実行、既存列の差分なし |
| Day 2（12/9） | Opportunities の Codex 独立レビューと指摘対応 | BLOCKER/MAJOR 0、全指摘に回答。残る選択肢判断は PO へ提示 |
| Day 3（12/10） | Contracts schema PR（HIGH）を作成。追加契約・変更契約を別レコードで保持 | PR 起票、schema_diff・関連 CI 実行、WorkHistory 既存列の変更なし |
| Day 4（12/11） | Contracts の Codex 独立レビューと指摘対応 | BLOCKER/MAJOR 0、全指摘に回答。PR はマージしない |
| Day 5（12/12） | WorkHistory の既存 Opportunity / Contract 列に非推奨化マーカーを付ける案を文書化。既存列定義自体は変更しない | 対象列・新正本・併存期間・移行前提・削除を別判断とすることを明示 |
| Day 6（12/13） | 非推奨マーカーの一貫性レビュー、Opportunity/Contract 移行照合表と未決事項を更新 | 二重入力防止案、旧値の意味差・欠損・複数レコード復元不能を記録 |
| Day 7（12/14） | 商談→契約→工事→アフターの統合ダッシュボード設計 | 指標・参照元・未入力時表示・重複防止の設計資料。実データ接続や実装なし |

## 独立レビュー・PR の完了条件

- Opportunities と Contracts は目的を分けた PR とし、各々 Codex の独立レビューを記録する。
- PR #101 の WorkHistory 列を削除・改名・型変更しない。既存 choice 値も変更しない。
- PR #143 の ActivityLogs の設計・レビュー範囲と混同しない。
- schema の新 List は追加のみ。実機適用、実通信、実顧客データは扱わない。
- 指摘が残る場合は解消担当・期限・ブロッカーを明記し、完了扱いにしない。マージ判断は PO が行う。

## Sprint 2 統合ダッシュボード設計の範囲（Day 7）

| 流れ | 表示候補 | データ元案 |
|---|---|---|
| 商談 | Phase 別件数、見込金額、成約予定日、担当 | Opportunities |
| 契約 | 契約種別・Status・Amount・SignedOn | Contracts |
| 工事 | WorkStatus、着工・完成引渡し、確定売上 | WorkHistory（契約金額と確定売上は分離） |
| アフター | 対応状況・受付／完了日 | 将来の AfterService 案。未整備なら空欄・未対応として設計 |

ダッシュボード設計では、商談見込金額と契約金額を足し合わせない、変更契約を二重計上しない、1工事に複数契約がある時の集計粒度を明記する。原価・粗利率の入力元と集計定義が確定するまでは指標に含めない。実装・実データ接続は対象外。

## リスクと判断

- 既存 PO 確定の Salesforce フェーズ7段階と本案 Phase 6値に差がある。Day 1 前に PO が採用値と対応表を確定する。未確定なら当該 Choice の確定を保留する。
- 契約 Status の既存値には「完了」があるが、本案の値にはない。意味変換・集約規則を推測せず PO 確認する。
- Salesforce 項目が未提供なら、設計・レビュー可能な項目だけ進め、不明な列や制約は未確定として PR に明示する。
- 7日間に2つの schema PR と独立レビューが完了しない場合、品質条件を下げず Sprint 延長として記録する。
