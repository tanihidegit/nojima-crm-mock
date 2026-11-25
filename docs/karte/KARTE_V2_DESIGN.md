# カルテUI v2 設計案（11/30後）

- **状態**: 設計案（docs＋ローカルHTMLモックのみ）。SharePoint・Power Apps・旧デモには接続していない。**実装・schema変更・本番展開は含まない**。
- **作成**: 2026-11-25（基準: `origin/main` = `e8e0642`）。
- **背景**: 11/30 MVP は標準Webパーツ版（PO決定 2026-11-22）。標準Webパーツには**顧客を選んで物件・工事を連動表示する機能も、選択解除も成立しない**（[Issue #60](https://github.com/tanihidegit/nojima-crm-mock/issues/60) の記録、[STANDARD_WEBPART_KARTE_QA.md](../qa/STANDARD_WEBPART_KARTE_QA.md)）。本書は 11/30 後にそれを補う v2 の案。
- **モック**: [karte_v2_proposal.html](mocks/karte_v2_proposal.html)（v2 の画面案）・[karte_mvp_workaround.html](mocks/karte_mvp_workaround.html)（現行の回避策）。スクリーンショットは [screenshots/](screenshots/)。
- **既存設計との関係**: 実装方式の比較は [IMPLEMENTATION_OPTIONS.md](../customer_karte/IMPLEMENTATION_OPTIONS.md)（Issue #19）、ローカルUI試作は PR #40（`laneC-karte-qa`）。本書は**それらを読み取り専用で参照**し、変更・上書きしない。#19 の段階別推奨（標準 → Power Apps → SPFx）と矛盾しない。
- **注意**: ライセンス・機能の記述は筆者の一般的な理解で、テナントで確認していない。**「要確認」は導入前に管理者センター・公式ドキュメントで確認する**。

## 1. v2 の画面構成（モック）

| ペイン | 内容 | 使う列 | 現行3 Listsで可能か |
|---|---|---|---|
| 左 | 顧客一覧＋検索ボックス＋「選択」「選択解除」 | `CustomerId`・`Title`・`Area`・`SalesRep` | 可 |
| 中央 | 選択顧客の詳細カード | C番号・氏名・地域・`LastContactOn` | 可 |
| 中央 | `LastContactNote`（連絡メモ） | （新列） | **不可。#95 後** |
| 右 | 関連工事タイムライン（工事ごとの流れ） | `WorkHistory` の `WorkStatus`・`StartDate`・`CompletedOn` | 工事状況のみ可 |
| 右 | `OpportunityPhase`→`ContractStatus`→**`WorkStatus`**→`AfterServiceStatus` | 商談・契約・アフターは新列 | 商談・契約・アフターは**不可。#95 後** |
| 下 | 関連物件一覧 | `Properties` の `PropertyId`・`City`・`BuildingType`・`BuiltYear` | 可 |
| 共通 | クリア: 左の選択解除＋中央・右・下の表示クリア | — | 画面側の状態管理（SPFx/Power Apps で可能） |

モックでは、#95 の列追加が前提の項目を**破線・淡色・「11/30後反映予定」**で示している。

## 2. 技術選択肢

| 観点 | SPFx Webパーツ | Power Apps キャンバス | カスタム SharePoint ページ（標準Webパーツ＋書式JSON＋ビュー） |
|---|---|---|---|
| 顧客を選んで連動 | ○（REST/Graph で自作） | ○ | ✕（Webパーツ間連動が確実でない。#60） |
| 選択解除・クリア | ○ | ○ | △（フィルタクリア操作で代替。回避策参照） |
| タイムライン（横軸） | ◎ | ○ | ✕ |
| 追加ライセンス | 不要（要確認） | 標準コネクタのみなら M365 付属範囲（要確認） | 不要 |
| 開発・保守 | 高（TypeScript/React・ビルド・SPFx 追従・管理者による配備） | 中（作成者の属人化、委任警告） | 低 |
| 件数の目安 | 顧客約1,000件は問題ない見込み | 委任制限（500/2,000件）に注意。委任可能な式・インデックス前提（要確認） | しきい値 5,000件超に注意 |
| M365 の範囲内で可能か | 可（配備に管理者関与） | 可（標準コネクタのみ。Premium/Dataverse は有償の可能性。要確認） | 可 |
| コスト0で済むか | ライセンス費0。**人件費は発生**（要確認: 最新の公式記述） | ライセンス費0の見込み。**作成・保守の工数は発生** | 0 |

### 2.1 M365 範囲内・コスト0の判断（案）
- **ライセンス費0で成立しうるのは、SPFx（追加費用なし）と Power Apps キャンバス（SharePoint 標準コネクタのみ）**。いずれも**要確認**（現行の条項、テナントの管理設定、利用者の範囲）。
- **0にならないもの**: Premium コネクタ（HTTP 等）、Dataverse 直接、モデル駆動アプリ、Power BI Pro 等。v2 の顧客カルテでは**使わない前提**にする（[IMPLEMENTATION_OPTIONS.md](../customer_karte/IMPLEMENTATION_OPTIONS.md) §2・§6、[POWER_BI_EVAL_NOTE.md](../dashboard/POWER_BI_EVAL_NOTE.md)）。
- 「コスト0」は**ライセンス費の話**で、作成・保守の工数は別。属人化（作成者の退職・交代）への備えを別Issueで決める。

### 2.2 推奨（案・PO判断待ち）
1. **第一候補: Power Apps キャンバス（標準コネクタのみ）**。#19 の推奨段階 2 と同じ。工数が相対的に小さく、「選択→連動→クリア」が素直に作れる。
2. **SPFx は、Power Apps で性能・UI 要件を満たせない場合**に限定（保守体制の確保が条件。#19 段階 3）。
3. **カスタム SharePoint ページのみ**は、連動が成立しない現行の制約の再現になるため v2 の解にならない。11/30 は回避策で運用。

別Issue化の候補（本PRでは起票しない・PO承認後）: ①方式の最終決定とライセンス確認、②v2 実装、③作成者・保守体制。

## 3. Issue #95 のスキーマ追加が前提となる項目

[Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)（11/30後・**HIGH・独立レビュー必須**）で扱う列に依存する。**本PRでは schema を変更しない**。

| v2 の項目 | 必要なもの | 現状（`provisioning/schema/lists.json`） |
|---|---|---|
| `OpportunityPhase`（商談フェーズ） | 商談の列・または商談 List | なし |
| `ContractStatus`（契約状況） | 契約の列 | なし（`WorkHistory.ContractCode` は契約コードのみ） |
| `AfterServiceStatus`（アフター状況） | アフターの列 | なし |
| `LastContactNote`（連絡メモ） | 顧客V1 への列追加 | なし（`LastContactOn` のみ） |
| 設計担当・粗利率・原価 | 列追加 | なし |

列名・型は #95 の設計で確定する。**モックの列名は仮**。

## 4. 11/30 MVP と v2 の比較

| 項目 | 11/30 MVP（標準Webパーツ） | v2（11/30後・案） |
|---|---|---|
| 顧客検索（C番号・氏名） | ○（リスト検索。実機 E2E 4/4 PASS・READ ONLY・2026-11-25） | ○ |
| 顧客を選んで物件・工事が連動 | **✕**（毎回、各リストで同じ C番号をフィルタ） | ○ |
| 選択解除・クリア | △（フィルタクリア操作で全件に戻る。「選択解除」ボタンは無い） | ○ |
| 顧客詳細カード | △（リスト行・詳細で確認） | ○ |
| 関連工事のタイムライン | ✕（工事状況別ボードで状況を見る） | ○（工事状況は現行列で可） |
| 商談・契約・アフター状況 | **✕**（列が無い。#95 後） | ○（#95 の列追加後） |
| `LastContactNote`（連絡メモ） | ✕（`LastContactOn` のみ） | ○（#95 後・要設計） |
| 関連物件一覧 | ○（物件リストを C番号で検索） | ○（連動） |
| 追加ライセンス | 不要 | 不要の見込み（要確認） |
| 保守負荷 | 低 | 中〜高（方式による） |
| 実機検証 | 一部実施（READ ONLY） | **未実施**（本書はモックのみ） |

## 5. 前提・制約・未確認

- 本書とモックは**実機・Power Apps・SPFx で検証していない**。
- データはすべて合成（「(架空)」。顧客約30件）。実顧客データは含まない。
- 権限（閲覧範囲）、委任制限、Lookup 列の委任可否、Power Apps の配布方法は**要確認**。
- PR #40 は未マージの場合がある。本書は PR #40 のファイルを**変更しない**。

## 6. 関連

[KARTE_MVP_WORKAROUND.md](KARTE_MVP_WORKAROUND.md)（11/30 の回避策）／[ROLE_USAGE_GUIDE.md](../ops/ROLE_USAGE_GUIDE.md)／[IMPLEMENTATION_OPTIONS.md](../customer_karte/IMPLEMENTATION_OPTIONS.md)／[EVIDENCE_MATRIX.md](../go-nogo/EVIDENCE_MATRIX.md)／Issue #60・#95・#19
