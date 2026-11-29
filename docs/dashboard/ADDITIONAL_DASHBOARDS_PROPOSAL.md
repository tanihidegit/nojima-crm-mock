# 追加ダッシュボード案（全社KPI・月次売上・地域別）

- **位置づけ**: 案（要PO承認）。docs とローカルHTMLモックのみ（LOW）。SharePoint／Excel実物／`tools/`・`schema/`・`provisioning/`・旧デモには触れていない。
- **根拠**: PR #92/#93/#94 の役割別ダッシュボード（営業・工事・設計。[ROLE_DASHBOARDS_PROPOSAL.md](ROLE_DASHBOARDS_PROPOSAL.md)）に、役割をまたぐ3画面を追加提案する。11/30 MVP は「現行の新3 Lists＋Excel手入力」で表現できる範囲に限り、商談・契約額は Issue #95（Salesforce廃止の移行計画）の列追加後に自動化する。
- **モック**（各1ファイル・外部通信/外部CDNなし・架空30件。PR #92〜#94のモックと同一データ・同一スタイル）: [mocks/dash_company.html](mocks/dash_company.html) / [mocks/dash_monthly.html](mocks/dash_monthly.html) / [mocks/dash_area.html](mocks/dash_area.html)。ブラウザで直接開く。既存モック（`mock/`）は変更していない。
- **表記ルール**（既存モックと同じ）: 実線の枠＝新Listsの列で今すぐ可能／破線の淡色枠＝11/30後（ダミー値、`ダミー` 札付き）／右上ラベル＝実現方法（`リスト自動` ＝ SharePointリスト・ビューが自動反映、`Excel手入力` ＝ Excelで集計し数値を載せる、`11/30後` ＝未実装）。
- **未確認の前提（共通）**: ダッシュボードページ上での数値・Excel埋め込みの具体的な表示方法は sandbox で未検証（[DASHBOARD_APPLY_PROCEDURE_PO_APPROVAL.md](DASHBOARD_APPLY_PROCEDURE_PO_APPROVAL.md) と同じ）。`リスト自動` ラベルは「そう実現できる想定」であり、実機確認済みの意味ではない。

## 1. 全社KPIダッシュボード（[mocks/dash_company.html](mocks/dash_company.html)）

| 要素 | モック上の扱い | 実現方法（11/30 MVP） | 使う列 | 11/30後（#95） |
|---|---|---|---|---|
| 顧客総数 | 実線 | リスト自動（件数） | 顧客V1 件数 | 変更なし |
| アクティブ顧客数 | 実線＋「○○時点」 | Excel手入力 | CustomerStatus（定義案: 小口のみ以外。**PO確認**） | 数式化 |
| 進行中工事件数 | 実線 | リスト自動 | WorkStatus（引き渡し以外の7フェーズ） | 変更なし |
| 完成件数（年初来） | 実線＋「○○時点」 | Excel手入力 | CompletedOn（暦年1/1〜。**会計年度4/1との違いをPO確認**） | 数式化 |
| 商談件数・成約件数・成約率 | 破線・ダミー | 載せない | 列なし | 商談/契約列（#95）で自動化 |
| 月次売上推移（12か月） | 実線 | Excel手入力（完成月ベース） | Amount＋CompletedOn | 契約額列またはPower BI検討 |
| 地域別顧客分布 | 実線 | リスト自動（集計はExcel） | Area | 変更なし |

右上ラベルで実現方法を明示し、手入力値には基準日（モックでは 2026-11-23）を併記する。**売上の正本は旧Lists＋v2**（PO決定#6・[ROLE_DASHBOARDS_PROPOSAL.md](ROLE_DASHBOARDS_PROPOSAL.md) §6-2）。月次売上推移の数値は新工事履歴由来の見本で、二重表示に注意（モック脚注で明記）。

## 2. 月次売上ダッシュボード（[mocks/dash_monthly.html](mocks/dash_monthly.html)）

| 要素 | 実現方法 | 使う列／代替 | 備考 |
|---|---|---|---|
| 月次完成件数 | Excel手入力 | **CompletedOn で代替**（本来は SalesRecordedOn） | SalesRecordedOn は既存列だが運用で値が入るか未確認。入れば切替 |
| 月次契約額合計 | 破線・ダミー（11/30後） | ContractAmount（#95） | 現状は列なし |
| 月次平均工期 | Excel手入力 | StartDate→CompletedOn（日数） | 完成が無い月は0表示 |
| 担当者別件数 | Excel手入力 | SalesRep／AssignedTo | モックは1行結合のため実績担当者で表示 |
| 工種別件数 | Excel手入力 | WorkType | 既存列 |
| 月次比較 | Excel手入力（基準値をPOが入力） | 前年同月データなし | 基準値欄は編集可（初期値はダミー）。差＝実績−基準値。**基準値の決め方をPO確認** |

## 3. 地域別ダッシュボード（[mocks/dash_area.html](mocks/dash_area.html)）

- 対象: 富山県東部の市町村（富山市・魚津市・滑川市・黒部市・入善町・立山町・舟橋村・朝日町）。架空30件には**上市町**が含まれるが指定一覧に無いため、`データ上のみ` 札を付けて最終行に表示した（要否はPO確認）。立山町・舟橋村・朝日町は架空データに0件（0はグレー文字で表示）。
- 市町村×顧客ステータスの顧客数ヒートマップ（表＋青の濃淡）、市町村別の工事件数（状況内訳）、進行中／完成の比率。**地図画像・地図タイルは使わない**（ライセンス回避。地図表示は破線枠で「未実装」と明記）。
- 実現方法: 顧客数はリスト（Area列）→ Excelで色付け。工事は顧客V1.Area→工事履歴をCustomerCodeで結合（11/30はExcel手入力）。商談件数は #95 後（ダミー）。
- 注意: Area列の値の表記ゆれ（「魚津」「魚津市」等）は実データで未確認。実データ投入前にPOが選択肢の統一を判断する。

## 4. 既存3画面との関係

| 画面 | 想定閲覧者（案・要確認） | 主な軸 |
|---|---|---|
| 営業／工事／設計（#92〜#94） | 各役割の担当 | フェーズ・担当・築年数 |
| 全社KPI | 幹部 | 全体の件数・売上推移 |
| 月次売上 | 幹部・経理系 | 月・担当・工種 |
| 地域別 | 営業・幹部 | 市町村 |

幹部向けページに置く場合は、ボードビュー等の編集UIの権限確認（[SP_BOARD_VIEW_APPLY_PROCEDURE_PO_APPROVAL.md](SP_BOARD_VIEW_APPLY_PROCEDURE_PO_APPROVAL.md) §3）と同じ観点で、閲覧者に編集が出ないことを確認してから見せる。

## 5. SharePoint配置手順書（要PO承認・未実行）

[COMPANY_KPI_APPLY_PROCEDURE_PO_APPROVAL.md](COMPANY_KPI_APPLY_PROCEDURE_PO_APPROVAL.md) / [MONTHLY_SALES_APPLY_PROCEDURE_PO_APPROVAL.md](MONTHLY_SALES_APPLY_PROCEDURE_PO_APPROVAL.md) / [AREA_APPLY_PROCEDURE_PO_APPROVAL.md](AREA_APPLY_PROCEDURE_PO_APPROVAL.md)。いずれも文書化のみで、実行していない。

## 6. PO確認事項（推奨付き）

1. **追加3画面の要否・優先順**: 推奨: 全社KPI → 月次売上 → 地域別。11/30 MVPに全て載せず、全社KPIのみ先行も可。
2. **アクティブ顧客の定義**: 推奨: 顧客ステータスが「小口のみ」以外。
3. **年初来の期間**: 暦年1/1〜か会計年度4/1〜か。推奨: 会計年度（社内の年度別売上と揃える）。モックは暦年。
4. **月次比較の基準値**: 前年同月が無いため、何を基準にするか（目標値／過去平均）。推奨: 目標値をPOが手入力。
5. **市町村の範囲**: 上市町を対象に含めるか。推奨: 含める（架空データに存在、実データも同じ可能性）。
6. **売上の出どころ**: [ROLE_DASHBOARDS_PROPOSAL.md](ROLE_DASHBOARDS_PROPOSAL.md) §6-2 と同じ（推奨: v2を正本として引用）。
7. **11/30後の自動化**: 商談・契約額の列追加は [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95) で判断。

## 7. 範囲外

SharePointページ・Excel実物の作成、Power BI、`views.json`／`schema/`／`tools/` の変更、商談・契約額列の追加（HIGH・別PR）、実データの使用。
