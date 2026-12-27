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

## 状態モデル（独立HIGHレビュー指摘反映・**schema 変更なし**）
- Phase は SF 準拠 1〜7 のみ。終端状態は `Outcome`。`失注`→Outcome=失注。直前フェーズが CSV に無く（既存契約は失注時に直前 Phase を保持）、推測で埋めないため **review.csv（`LOST_PRIOR_PHASE_UNKNOWN`）に保留し、人の確認なしには投入しない**。`08.清算完了`→Phase=`7.契約`・Outcome=成約。
- `【リフォーム工事】`（2件）は既存の `リフォーム工事(100万円以上)` に正規化（`opp_to_work` の変換表・契約・Power Automate 設計は変更不要）。金額が空で 100万円境界は不明のため `warn=REFORM_NORMALIZED_TO_100MAN_PLUS`。
- 契約の確度≠100（1件）は保留せず SF 値のまま投入し `warn` に記録（失注の確度≠0 は review に併記）。
- `金額` は数値検証し、不正値は review.csv（`AMOUNT_INVALID`）。

## 2026-12-28 実データ dry-run（PII なし）
269件中 投入可 0 件。**唯一の保留要因は `CUSTOMER_UNRESOLVED`（取引先ID→CustomerId 台帳が未提供）**。台帳が届けば269件が投入可になる見込み。

## 実投入の残り前提
1. 顧客取込ワーカーの台帳（`sf_account_id,customer_id`）。
2. （schema 変更は不要になったため、検証環境への選択肢反映も不要）
3. ライブ実行の前提: `NojimaCRM_Dev` はリポジトリの許可サイトに未登録、`CRM_GRAPH_TOKEN`／ピンファイル／オペレーターロック／承認参照が当環境にない。
4. 実投入スクリプト（5件テスト→残り）は台帳確定後に `tools/customer_import/sp_staged_apply.py` の安全ゲート方式で追加する（未実装）。
