# Excel v3 設計: Power Query で SharePoint Lists と自動連動（コスト0）

> [!NOTE]
> 状態: **雛形のみ（接続先はプレースホルダー・実機未検証）**。生成物は `dist/dashboard/CRM_役割別ダッシュボードv3_連動.xlsx`。実環境URLへの書換えと初回取り込みは PO 作業（[EXCEL_V3_SETUP_PROCEDURE.md](EXCEL_V3_SETUP_PROCEDURE.md)）。Refs #60 #95

## 1. 目的
PO要望「SharePoint Lists に新規顧客を追加したら、Excel ダッシュボードに自動反映」を、**M365 標準機能の Power Query だけ**で実現する。追加ライセンス・外部サービス・Power BI は使わない（Power BI は [POWER_BI_EVAL_NOTE.md](POWER_BI_EVAL_NOTE.md) 参照）。

## 2. v1 / v2 / v3 の違い

| 項目 | v1 | v2 | v3（本書） |
|---|---|---|---|
| ファイル | `CRM_役割別ダッシュボードv1_架空.xlsx` | `…v2_架空.xlsx` | `CRM_役割別ダッシュボードv3_連動.xlsx` |
| タブ | 営業/工事/設計/データ | v1 + ActivityLogs/活動サマリー | v1と同じ4タブ |
| データ源 | 架空30件を貼付け（静的） | 同左＋活動30件（静的） | **SharePoint Lists を Power Query で取得** |
| 新規顧客の反映 | 手作業 | 手作業 | **更新で自動反映**（起動時/手動/定期） |
| 集計数式 | COUNTIFS/SUMIFS 191件 | v1と同一＋新シート | v1と同構造（参照範囲の終端を35→1005行へ拡張のみ） |
| 算出列（会計年度・築年数等） | 生成時に固定値 | 同左 | **Power Query の列**（M コードで算出） |
| 接続先 | なし | なし | プレースホルダーURL→PO が書換え |
| 状態 | 作成済 | 作成済 | 雛形のみ・実機未検証 |
| ActivityLogs | なし | あり | **対象外**（v3は顧客/物件/工事の3リスト。必要なら同手順で追加可） |

v1/v2 は無変更で保持する（v3は別ファイル）。

## 3. 仕組み（M365 内で完結）

```
SharePoint Lists（CustomersV1 / Properties / WorkHistory）
   │  SharePoint.Tables(サイトURL)   ← Power Query（Excel標準・M365 Apps）
   ▼
Excel『データ』タブ（テーブル3つ: A5 / I5 / P5）
   │  COUNTIFS / SUMIFS（v1と同じ数式）
   ▼
営業 / 工事 / 設計 タブの集計表・グラフ
```

- 通信は Excel ↔ SharePoint Online（同一テナント）のみ。外部サービス・ゲートウェイ不要。
- コスト0: Power Query は M365 Apps（デスクトップ版 Excel）に含まれる。SharePoint Lists も既存ライセンス内。
- クエリは3つ: `CustomersV1` / `Properties` / `WorkHistory`。`WorkHistory` は `Properties` を `CustomerCode` で結合し、会計年度（4月始まり）・築年数・築年数区分・建物種別を M で算出（v1で固定値だった列の置換）。
- M コードは xlsx 内（customXml）と『データ』タブ AE 列の両方に同梱。AE列は**詳細エディターへ貼り付ける予備**。
- 築年数は「実行年 − BuiltYear」（v1は2026固定）。年が変われば値も変わる。

### 3.1 数式の参照範囲を延長した理由
v1 の数式は `データ!$C$6:$C$35`（30件）固定。リスト増加に追従しないため、v3 は終端を `$1005` に延長（約1,000件まで）。空白行は COUNTIFS/SUMIFS/COUNTA/AVERAGE の対象外のため既存の数式結果は変わらない（サンプル30件で v1 と一致を確認）。**1,000件を超える場合は終端の再延長が必要**（[TROUBLESHOOT](EXCEL_V3_TROUBLESHOOT.md) §3）。

### 3.2 既知の制約
- 「最終接点が古い顧客」「進行中の工事」の一覧表は v1 同様、生成時点の行を参照する固定表（データ更新で並びは追従しない）。実運用は Power Query 側で並べ替え・抽出するか、後続改善とする。
- 担当者列（SalesRep/AssignedTo）がユーザー列（Person）の場合は M の列展開が必要（[TROUBLESHOOT](EXCEL_V3_TROUBLESHOOT.md) §3）。
- ブラウザ版 Excel では Power Query の更新ができない。**デスクトップ版 Excel で更新**する。

## 4. 初回の認証（Entra ID SSO）
- 初回の更新時に Excel が「SharePoint への接続」ダイアログを表示 → **組織アカウント（Entra ID）でサインイン**。M365 にサインイン済みの Excel なら多くの場合シングルサインオンで自動通過。
- 資格情報は Excel の「データ ソースの設定」に PC 単位で保存。サイトURL単位で1回。他のユーザーは各自の権限で取得（**見える行はそのユーザーの閲覧権限に従う**）。
- 権限の変更は行わない。閲覧権限のあるメンバーだけが取得できる。

## 5. 更新頻度

| 方式 | 設定 | 向き |
|---|---|---|
| ファイルを開くとき | 接続のプロパティ→「ファイルを開くときにデータを更新する」（v3は既定で ON 定義済み・読込後に要確認） | 基本。朝イチ閲覧向け |
| 手動 | データ→「すべて更新」/ `Ctrl+Alt+F5`（全更新）/ `Alt+F5`（選択中のみ） | 開きっぱなしで最新化したい時 |
| 定期 | 接続のプロパティ→「n分ごとに更新」（Excelを開いている間のみ動作） | 常時表示の端末のみ。10分以上を推奨 |

- Excel を閉じている間は更新されない（サーバー側スケジュールは本構成の対象外。必要なら Power Automate/Power BI を別途検討・要承認）。
- 保存済みの値は最後に更新した時点のスナップショット。

## 6. 検証状況と限界
- ローカル検証（`check_role_xlsx_v3.py`）: 構造・数式再計算（サンプル30件）・接続定義の存在。
- **未検証**: 実機 Excel での Power Query 認識、SharePoint 実接続、更新動作。DataMashup は MS-QDEFF 仕様に沿った最小定義で、Excel が認識しない／修復を求める場合は AE 列の M コードを手貼りする（[SETUP](EXCEL_V3_SETUP_PROCEDURE.md) Step 3 代替）。
- 適用は [EXCEL_V3_APPLY_PROCEDURE_PO_APPROVAL.md](EXCEL_V3_APPLY_PROCEDURE_PO_APPROVAL.md)（要PO承認・未実行）。
