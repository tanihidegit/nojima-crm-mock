# Lists → Power Query → Excel「更新ボタン方式」 接続手順

対象サイト: https://nojimak.sharepoint.com/sites/nojima-crm-mock （専用サイトのみ。事務所サイト msteams_3a3cc1 は接続禁止）
原則: Listsが唯一の正本。Excelの取得シートは読み取り専用扱いで、直接編集しない（更新で上書きされる）。

## 0. 前提（サイト側・先に必要）
実機で確認済み(2026/11/06): 「顧客」「商談」は存在するが列はタイトルのみ。契約・工事・ToDoは未作成。
→ SPEC.md の列定義どおりに Lists を作成し、data/*.csv の架空データを投入してから接続する。
列名（表示名）は SPEC.md と完全一致させること（M コードが列名で参照する）。

## 1. 対応表（Excelシート = Power Queryクエリ名 = List名）
| シート/クエリ | List | 主な型 |
|---|---|---|
| 顧客 | 顧客 | 顧客ID/顧客名/顧客区分/担当営業/所在地=テキスト, 登録日=日付 |
| 商談 | 商談 | 見込金額=数値, 受注予定日=日付 |
| 契約 | 契約 | 当初契約金額/変更契約額=数値, 契約日=日付。最終契約額はクエリ内で計算 |
| 工事 | 工事 | 最終売上計上額=数値, 着工日/完成引渡日/売上計上日=日付。会計年度・最終契約額はクエリ内で計算 |
| ToDo | ToDo | 期限=日付 |
結合キーは契約ID（工事→契約）。担当者・実績担当者はテキスト列（モックでは）。

シート名・列の並びを現行ブックと同一にするため、既存のダッシュボード数式（`工事!$H:$H` 等の全列参照）はそのまま動く。
現行の列位置: 契約 A契約ID B商談ID C顧客ID D契約日 E当初 F変更 G最終契約額 / 工事 A..I=CSV順, J会計年度, K最終契約額。

## 2. 接続手順（Excelデスクトップ版）
1. 専用サイトのExcel（下記5で保存したもの）を Excelデスクトップ版で開く。**最初は契約のみ。**
2. データ → データの取得 → その他のデータ ソースから → SharePoint Online リスト
3. サイトURL に `https://nojimak.sharepoint.com/sites/nojima-crm-mock` を入力（リストURLではなくサイトURL）。実装: 2.0 (推奨) → サインイン（専用サイトにアクセス権のある組織アカウント）。
4. 「契約」を選択 → データの変換 → 詳細エディター に下記M（契約）を貼り付け、クエリ名「契約」。
5. 閉じて次に読み込む → テーブル → 既存ワークシート「契約」の A1（既存データを置換）。※読み込み前に旧データシートを削除し、同名で再作成すると列位置が保たれる。
6. 型・値の確認 → データ → すべて更新 → 値が反映されることを確認。
7. 契約が PASS してから 顧客・商談・工事・ToDo を同様に追加（工事は 契約 クエリに依存するため契約が先）。

## 3. M コード（`SiteUrl` は変更しない。列名は表示名）
```m
// 契約
let
  Source = SharePoint.Tables("https://nojimak.sharepoint.com/sites/nojima-crm-mock", [ApiVersion = 15]),
  L = Source{[Title = "契約"]}[Items],
  Sel = Table.SelectColumns(L, {"契約ID","商談ID","顧客ID","契約日","当初契約金額","変更契約額"}, MissingField.Error),
  Typed = Table.TransformColumnTypes(Sel, {{"契約ID", type text},{"商談ID", type text},{"顧客ID", type text},{"契約日", type date},{"当初契約金額", Int64.Type},{"変更契約額", Int64.Type}}),
  Calc = Table.AddColumn(Typed, "最終契約額", each [当初契約金額] + [変更契約額], Int64.Type)
in Calc
```
```m
// 工事（契約クエリ参照）
let
  Source = SharePoint.Tables("https://nojimak.sharepoint.com/sites/nojima-crm-mock", [ApiVersion = 15]),
  L = Source{[Title = "工事"]}[Items],
  Sel = Table.SelectColumns(L, {"工事ID","工事名","契約ID","着工日","完成引渡日","工事状況","実績担当者","最終売上計上額","売上計上日"}, MissingField.Error),
  Typed = Table.TransformColumnTypes(Sel, {{"工事ID", type text},{"工事名", type text},{"契約ID", type text},{"着工日", type date},{"完成引渡日", type date},{"工事状況", type text},{"実績担当者", type text},{"最終売上計上額", Int64.Type},{"売上計上日", type date}}),
  // 会計年度: 4/1始まり。売上計上日が空(未完成)は null=集計対象外
  FY = Table.AddColumn(Typed, "会計年度", each if [売上計上日] = null then null else Date.Year([売上計上日]) - (if Date.Month([売上計上日]) < 4 then 1 else 0), Int64.Type),
  Merged = Table.NestedJoin(FY, {"契約ID"}, 契約, {"契約ID"}, "c", JoinKind.LeftOuter),
  Out = Table.ExpandTableColumn(Merged, "c", {"最終契約額"}, {"最終契約額"})
in Out
```
顧客・商談・ToDo は同形式（Table.SelectColumns → TransformColumnTypes。日付列=type date、金額=Int64.Type）。

## 4. 検証（STEP 3〜5）
- 契約: 4行、最終契約額 = 当初+変更（K001 8,800,000 / K002 23,000,000 / K003 40,000,000 / K004 16,500,000）。型: 金額=数値、契約日=日付。
- 全体接続後の期待値（SPEC.md）: FY2025=8,800,000 / FY2026=63,000,000 / 個人別 佐藤8.8M・鈴木23M・高橋40M / 施工中 佐藤1件 16.5M / ToDo 3・1・1。
- 差額テスト: Lists上で P004 を「完成引渡済・最終売上計上額16,500,000・売上計上日2027-01-31」に変更 → すべて更新 → FY2026 63,000,000→79,500,000 (+16,500,000)、佐藤 FY2026 +16,500,000、施工中 1→0。 確認後 元に戻して再更新し63,000,000に復帰。
- 更新後も ダッシュボードの数式が残っていること（セルに数式、#REF!なし）。個人別合計=年度別合計。

## 5. 保存と運用
- 保存: 専用サイトの「ドキュメント」ライブラリ。
- 正式な更新手順: **Excelデスクトップ版で開く → データ → すべて更新**。ブラウザ版の更新・自動更新・リアルタイム同期は保証しない（未確認）。
- Excelの取得シートは編集しない。入力は必ず Lists で行う（Excel→Listsの書き戻しは行わない設計）。
