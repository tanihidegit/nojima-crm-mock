# 有償小口リフォーム運用フロー テスト計画

> 状態: 設計（docs のみ・LOW）。実機への書込みや実顧客データは使わない。合成データで手順・期待値を確認する。関連: [フロー設計](small_reform_workflow_design.md)、[runbook](small_reform_workflow_runbook.md)。

## 1. 前提と実施方法

- `WorkHistory.WorkClass` は `通常` / `小口`、`WorkStatus` の完了値は `引き渡し`。スキーマを変更せず現行値で確認する。
- Payments の自動生成は小口直接受付の対象外。Payments は担当者による作成・補完を確認し、自動生成を期待しない。
- dry-run は実データを書き換えず、合成顧客・物件・工事IDを使った画面手順またはローカルの記録で実施する。

## 2. 正常系: 受付から請求までの縦断

| 手順 | 操作 | 期待結果 |
|---|---|---|
| 1 | 既存の合成顧客と物件を特定して小口依頼を受付記録 | Property と顧客が一意に対応し、受付記録から追跡可能 |
| 2 | 合成見積を作成し提示、顧客承諾を記録 | 提示内容と承諾事実を確認でき、未承諾のまま施工に進まない |
| 3 | WorkHistory を直接作成し WorkClass=小口、顧客・物件参照・WorkType・Amount・担当を設定 | 一件の工事として作成され、WorkClass と参照コードが整合 |
| 4 | WorkStatus を既存進捗値に沿って更新 | 進捗ボードとアイテムの状態が一致 |
| 5 | 完了後、WorkStatus=引き渡し、Amount 確定、CompletedOn 設定 | 完了状態・金額・完成引渡日が記録される |
| 6 | 経理担当が単発または分割のPayments行を作成・補完 | 各行が対象 WorkHistory / 顧客に紐付き、R1 の基準合計（取消行・追加工事費行を除く）を WorkHistory.Amount と照合できる |

## 3. 境界・例外シナリオ

| ケース | 判定・操作 | 期待結果 |
|---|---|---|
| 既存 AfterService の保証期間内・無償対応 | `IsBillable=無償` のサービス対応として判断 | AfterService のみで追跡し、小口 WorkHistory と Payments は作らない |
| AfterService から有償修繕に発展 | 顧客承諾後に独立した小口工事を作成 | AfterService を保持し、RelatedWork / RelatedWorkCode で工事へ関連付け。金額は WorkHistory / Payments 側のみ |
| 新規の有償依頼（AfterService起点なし） | 業務目的が工事受注か確認 | WorkHistory（WorkClass=小口）で管理 |
| 有償・無償の判定が不明 | 工事・営業責任者へ確認 | 判定まで誤ったリストへ登録せず保留 |
| 物件なし、または顧客との参照不一致 | 作成前に照合 | 物件・顧客を解決するまで WorkHistory を作成しない |
| 見積承諾後・着工前にキャンセル | WorkHistory が既にある場合は記録を保持し、状態・Paymentsを人が確認 | 物理削除せず、不要請求を停止。現行 WorkStatus にキャンセル値がないため状態値を捏造しない |
| 施工中の追加工事で Amount 変更 | 追加範囲と金額について顧客合意を記録し Amount を更新 | Payments の既存行を自動変更しない。請求前後を経理が照合し、差額行の要否を判断 |

## 4. Payments 整合チェック

1. 工事完了後、`WorkHistory.Amount` を基準に、対象工事の Payments を `WorkCode` / `WorkId` で突合する。
2. 単発・分割どちらでも、各 Payments 行の顧客・工事参照が一致し、R1 に従い取消行と追加工事費行を除いた Payments 合計を WorkHistory.Amount と照合する。追加工事費を含む合計が WorkHistory.Amount を超える場合は R2 に従って超過分を確認する。
3. `Amount` または期日が未補完の行は請求へ進めず、要補完として経理が補完する。
4. WorkClass=小口の工事に対し、Opportunities起点の自動生成が起動しないことを確認する。自動生成を追加実装するテストではない。
5. 金額変更後に既存 Payments が自動再計算されないことを前提に、請求前なら経理が請求行を修正・差額行作成の要否を判断し、R1 の基準合計を WorkHistory.Amount と再照合する。追加工事費が含まれる場合の超過確認は R2 に従い、請求中・入金済みなら既存のPayments変更・取消手順で扱う。

## 5. 受入条件

- 直接受付の小口案件が WorkClass=小口の WorkHistory に一意に記録される。
- 無償 AfterService と有償工事の境界が明確で、発展案件は双方をリンクし二重計上しない。
- WorkStatus / Amount / CompletedOn が現行スキーマの値と列に収まる。
- Payments は自動生成の前提を誤認せず、手動作成後の工事・顧客リンクと金額照合を確認できる。
- キャンセル・金額変更で記録を物理削除せず、担当者間の判断・引継ぎが残る。
