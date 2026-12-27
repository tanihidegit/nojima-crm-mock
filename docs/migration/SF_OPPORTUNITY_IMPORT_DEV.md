# SF 商談エクスポート → 商談リスト 取込（検証環境・dry-run 段階）

ツール: `tools/opportunity_import/sf_opportunity_dry_run.py`（オフライン。SharePoint へは書き込まない）。実行例:
`python tools/opportunity_import/sf_opportunity_dry_run.py --csv <SF商談CSV> --account-map <取引先ID→CustomerId台帳> [--opp-ledger <既存台帳>] --out-dir <リポジトリ外>`

## マッピング（SF 16列 → `Opportunities`、schema 変更なし）
| SF列 | 商談列 | 備考 |
|---|---|---|
| 商談名 | Title | |
| フェーズ | Phase / Outcome | `2.`〜`6.`→Phase のまま・進行中、`7.契約`→Phase 7・成約、`失注`→Outcome=失注（Phase は必須列のため下記 PO 判断待ち）、`08.清算完了`→保留 |
| 商談名の【】接頭 | WorkCategory | 新築工事／小口工事→対応値。`【リフォーム工事】`は金額なしで 100万円境界を判別不能のため保留 |
| 取引先ID | CustomerCode（／CustomerId Lookup） | 顧客取込の台帳（SF取引先ID→CustomerId）経由。未解決は孤児になるため保留 |
| 商談所有者 | SalesOwner | SalesOwnerPerson(M365) は未設定 |
| 確度 / 完了予定日 / 金額 / 次のステップ | Probability / ExpectedCloseOn / EstimatedAmount / NextActionNote | 金額・次のステップは全件空 |
| 商談ID | （列なし） | 方針どおり外部台帳 `sf_opportunity_id → OpportunityId` で保持。重複判定はこの台帳で行い、既出は上書きしない |
| 作成日・所有者ロール・会計期間・商談日数・リードソース・種別 | 対応先なし | 破棄（リードソース・種別・ロールは全件空） |

## 2026-12-28 実データ dry-run 結果（PII なし）
269件中 **投入可 0 件**（取引先ID台帳が未提供のため全件 `CUSTOMER_UNRESOLVED`）。その他の保留要因: 失注176件の Phase 未確定、`08.清算完了` 1件、`【リフォーム工事】` 2件、失注で確度≠0 が3件、契約で確度≠100 が1件。

## 投入前に必要な PO 判断・前提
1. 失注176件の `Phase`（必須列）: 既定値を決める、または Phase の必須解除（schema 変更＝HIGH・独立レビュー）。
2. `08.清算完了` の扱い（7.契約＋成約とするか）、`【リフォーム工事】`の WorkCategory。
3. 顧客取込ワーカーの SF取引先ID→CustomerId 台帳（`sf_account_id,customer_id`）。
4. ライブ実行の前提: `NojimaCRM_Dev` はリポジトリの許可サイトに未登録、`CRM_GRAPH_TOKEN`／ピンファイル／オペレーターロック／承認参照が当環境にない。
