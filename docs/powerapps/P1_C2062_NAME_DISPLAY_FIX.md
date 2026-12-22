# C2062 氏名空表示の修正記録（検証v01 バージョン41）

> 対象は検証環境のみ（Power Apps「野島建設CRM_顧客カルテ_検証v01」、App ID `10158858-4777-463e-9f0d-d21a582b28d3`）。本番・実データ一括更新・権限変更なし。

## 原因
- Screen3 の新規顧客フォーム `Form2` に SharePoint `Title`（タイトル）のカードがなく、氏名は `NameNormalized`（顧客名(正規化)）にしか保存されない。
- Screen1 の一覧カード `lblCustName`、詳細ヘッダ `lblDetailHeader`、検索 `galCustomers.Items` が `タイトル` のみ参照 → 新規顧客（C2062 / ID 1069）は空表示・氏名検索ヒットなし。
- 既存顧客は `Title` が入っているため影響なし。SharePoint の列定義・既存データは未変更。

## 変更（v40 → v41、差分: `p1_export_v41/p1_canvas_v40_to_v41.patch`）
| 場所 | 変更 |
|---|---|
| Screen1 `lblCustName.Text` | `Coalesce(ThisItem.タイトル, ThisItem.'顧客名(正規化)')` |
| Screen1 `lblDetailHeader.Text` | `Coalesce(タイトル, '顧客名(正規化)', "顧客を選択してください")` |
| Screen1 `galCustomers.Items` | 検索に `StartsWith('顧客名(正規化)', …)` を追加 |
| Screen3 `Form2.OnSuccess` | 保存後 `タイトル` が空かつ `顧客名(正規化)` ありの場合のみ `Patch` で `タイトル` に複写（既存の Title は上書きしない） |

Screen2 / scrPropertyDetail / scrVendorRegister / scrMasterSettings / App は変更なし（PR #296 の点検・アフター、設備・業者変更に非干渉）。

## 公開前チェック
- 公開版 v40（ライブ）= 最新保存版。未公開ドラフト・競合なし。Studio 起動時に復元／ロック警告なし。
- App Checker: エラー 0、警告 5（既存の委任警告のみ: Screen2 1、scrMasterSettings 4。増減なし）。

## 検証（公開版 v41、検証データのみ）
- 2026-12-22 18:21 公開。Play で `C2062` 検索 → 1件、カード氏名「【検証】P1テスト顧客」、選択で詳細ヘッダ同名・「C2062 ｜ 見込み」。
- C2062 のデータは変更していない（表示側フォールバックで解消）。既存顧客は変更なし。
- 未検証: Screen3 の新規保存→`Patch` 補完は新規顧客を作成しない方針のため未実行。表示フォールバックにより未実行でも氏名は表示される。

## ロールバック
バージョン → 「バージョン 40」を復元し公開。SharePoint 側の戻し不要。

## エクスポート
`p1_export_v41/Screen{1,2,3}.fx.yaml`（`pac canvas download` → `unpack`）。
