# カルテ 11/30 MVP 運用回避策（標準Webパーツ版）

- **状態**: 現場運用の案（docs＋ローカルHTMLモックのみ）。SharePoint に変更を加えない。**実機で未確認の画面表記・URL書式は「想定」「要実機確認」**と書く。
- **作成**: 2026-11-25（基準: `origin/main` = `e8e0642`）。
- **対象**: 11/30 限定利用の指名利用者（営業・工事・設計）。対象サイトは承認済み sandbox のみ。旧デモ（`nojima-crm-mock`）は開かない。
- **モック**: [karte_mvp_workaround.html](mocks/karte_mvp_workaround.html)（操作の再現）。v2 案は [KARTE_V2_DESIGN.md](KARTE_V2_DESIGN.md) / [karte_v2_proposal.html](mocks/karte_v2_proposal.html)。

## 1. 制約（なぜ回避策が要るか）

標準Webパーツ版（MVP）は、**顧客を選んで物件・工事が連動して絞り込まれる動作**も、**「選択解除」ボタン**も成立しない（[Issue #60](https://github.com/tanihidegit/nojima-crm-mock/issues/60) の記録、[STANDARD_WEBPART_KARTE_QA.md](../qa/STANDARD_WEBPART_KARTE_QA.md)）。実機で確認済みの挙動は次のとおり（READ ONLY・2026-11-25、[EVIDENCE_MATRIX.md](../go-nogo/EVIDENCE_MATRIX.md) §0-A）。

- 検索→詳細→工事履歴→物件の E2E は C1003 で PASS 4/4。
- 列フィルターで絞り込める。解除すると全件表示に戻る（未選択＝全件）。
- 別の行をクリックすると複数選択（和集合）になる。単独にするには前の選択を外す。

## 2. 回避策

### 2.1 「顧客選択」を疑似する
1. 顧客V1(検証用) の検索ボックスに C番号（例 `C1003`）または氏名を入れ、対象顧客を特定する。
2. カルテページの物件・工事履歴の表（または各リスト）で、列ヘッダーの **フィルター** から `CustomerCode`（C番号）を選び、同じ C番号に絞る。
3. （想定・要実機確認）URL パラメータで開く場合、ビューURLに `?FilterField1=CustomerCode&FilterValue1=C1003` を付ける。**書式と挙動は SharePoint の現行仕様で要確認**。確実でなければ 2. の操作を使う。

注意: 顧客V1 側で行を選んでも、物件・工事は**自動では絞られない**。毎回、同じ C番号を指定する。

### 2.2 工事リスト側「Customer Lookup でフィルタ」
1. 工事履歴リストを開く。
2. 列 `Customer`（顧客 Lookup）のヘッダー ▼ → **フィルター** → 対象の C番号にチェックする。
3. 複数にチェックすると和集合になる。単独顧客を見るときは他のチェックを外す。
4. 見終わったら 2.4 でクリアする。

### 2.3 Excel 役割別ダッシュボードで担当顧客別に見る
- PR #96 の役割別Excel雛形（架空30件）で、担当営業・担当別に顧客と工事を一覧できる（[EXCEL_ROLE_SHEETS_DESIGN.md](../dashboard/EXCEL_ROLE_SHEETS_DESIGN.md)、[EXCEL_APPLY_PROCEDURE_PO_APPROVAL.md](../dashboard/EXCEL_APPLY_PROCEDURE_PO_APPROVAL.md)）。
- これは SharePoint 上の連動表示の**代替ではなく別の閲覧手段**。適用は PO 承認が必要で、**本PRでは実行していない**。適用済みかは要確認。
- 売上は旧 Lists＋Excel v2 が正本。本サイトの `売上計上額` は検証用（[ROLE_USAGE_GUIDE.md](../ops/ROLE_USAGE_GUIDE.md) §0）。

### 2.4 選択解除＝フィルタクリア
1. 列フィルターのパネルの **クリア**、または表示されたフィルターチップの **×** を押す。
2. フィルターがすべて消えれば全件表示に戻る。
3. URL パラメータで開いた場合は、パラメータなしのURLで開き直す（想定・要実機確認）。
4. 保存ビュー自体は**変更しない**（ビューの保存・上書きはしない）。

## 3. してはいけないこと

- 行・ビュー・ファイルを削除しない。ボードのカードをドラッグしない（ステータスを書き換える編集操作）。
- 実顧客データらしき値が見えたら閲覧を止め、画面を保存して PO に連絡。
- 想定と違う画面になったら操作を止めて PO に連絡（推測で別の操作をしない）。

## 4. ROLE_USAGE_GUIDE との関係

| 本書 | [ROLE_USAGE_GUIDE.md](../ops/ROLE_USAGE_GUIDE.md) |
|---|---|
| 2.1 顧客選択の疑似 | §1.1（C番号の検索）・§1.3（担当顧客のフィルター）と同じ操作の、顧客→物件・工事へ展開した案 |
| 2.2 工事リストの Customer フィルタ | §2.2（担当工事のフィルター）・§3.2（関連顧客の確認）の補足 |
| 2.3 Excel 雛形 | §4（役割別 Excel 雛形・ダッシュボードの扱い） |
| 2.4 フィルタクリア | §5（制限・既知の見え方） |
| 制限（連動しない） | §5 と同じ。**本書は ROLE_USAGE_GUIDE・判定基準・PO決定を変更しない** |

役割別の日常操作は ROLE_USAGE_GUIDE を正とし、本書は「カルテとして顧客1件を軸に見たいとき」の補足とする。

## 5. できないこと（11/30 では対応しない）

- 顧客を選ぶだけの連動表示・「選択解除」ボタン → v2（11/30後）。
- 商談**一覧**の表示は既存 `Opportunities` リストで可能 → [opportunity_webpart_design.md](opportunity_webpart_design.md)（#95 不要。設計のみ、実機未反映）。
- 契約・アフター状況、連絡メモ（`LastContactNote`）→ [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)（11/30後・schema 追加・HIGH）。
- 工事のタイムライン表示（横軸）→ v2。現行は工事状況別ボードで状況を見る。

## 6. 未確認・要PO確認

- URL パラメータ書式と、フィルタ状態の保持・解除の実機挙動（想定）。
- Excel 雛形の適用有無（PO 承認待ち）。
- 編集権限の有無・編集してよいか（ROLE_USAGE_GUIDE §0）。
- 本書の操作を限定利用の手順に採用するか。
