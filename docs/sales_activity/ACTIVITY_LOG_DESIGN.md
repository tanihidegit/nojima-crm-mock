# 営業活動ログ入力 UI 設計案 (提案のみ・Issue #95 / #60 / #22 関連)

- **状態**: 提案。SharePoint・Power Apps・実機へは**接続も適用もしない**。既存スキーマ (`provisioning/schema/lists.json`) は**変更しない**。本書の List 定義は将来 Issue 化するための案。
- 成果物: 入力モック [mocks/activity_log.html](mocks/activity_log.html) / レポートモック [mocks/activity_report.html](mocks/activity_report.html) / [screenshots/](screenshots/)
- 前提: Issue #95 で WorkHistory に商談・契約・アフター列 (OpportunityPhase / ContractStatus / AfterServiceStatus 等) が追加される。11/30 MVP は Excel 手入力で、本書は「その次」の営業入力 UI の下書き。
- データはすべて架空 (`provisioning/sample` と同一の 30 顧客・30 工事)。外部 CDN・通信なし、vanilla JS 単一ファイル。

## 1. 情報設計

営業の 1 回の行動 (訪問・電話・メール・商談・契約) を **1 件 = 1 行** で記録し、顧客のタイムラインと営業別レポートの共通ソースにする。

| 入力項目 | 型 (将来 List 列) | 必須 | モックでの扱い |
|---|---|---|---|
| 顧客 | Lookup → CustomersV1.CustomerId | ○ | プルダウン (30 件)。`?customer=C1003` で初期選択 |
| 活動タイプ | Choice: 訪問 / 電話 / メール / 商談 / 契約 | ○ | ラジオ (ピル型) |
| 日時 | DateTime | ○ | datetime-local。既定は現在 |
| 所要時間 (分) | Number (1〜600) | ○ | 既定 30 |
| 相手 (先方担当) | Text (40) | — | 自由入力 |
| 担当営業 | Person (モックは顧客の SalesRep を既定) | ○ | プルダウン |
| 概要 | Note (500) | ○ | テキストエリア |
| 次アクション日 / 内容 | DateTime(日付のみ) / Text (100) | 片方入れたら両方必須 | 活動日以降のみ許可 |

入力検証 (モック実装済み): 日時必須、所要時間 1〜600、概要必須、次アクションは日付と内容のペア必須、次アクション日 ≥ 活動日。表示は `textContent` のみ (HTML 注入なし)。

### 画面構成
1. **入力画面** (左: フォーム / 右: 選択顧客の活動タイムライン)。保存すると即タイムラインへ「今回入力」として反映。
2. **レポート画面** (週次/月次切替・営業別表・積み上げ棒 SVG・成約率推移 SVG)。モックの数値は固定シードのダミー。

### タイムラインの出典 (モックで統合表示)
| 出典 | 表示 | 備考 |
|---|---|---|
| 今回入力 (localStorage) | 実線の緑点 | 将来は ActivityLogs |
| WorkHistory (StartDate / CompletedOn) | グレー点 | 既存列のみ |
| CustomersV1.LastContactOn / LastContactNote | 破線点 | LastContactNote は #95 の列 (未適用=破線) |
| OpportunityPhase / ContractStatus | 破線点 | #95 の列 (未適用=破線) |

## 2. 提案 List: ActivityLogs (新規・提案のみ)

内部名は既存規約 (`CustomerId` 形式の業務キー + 非正規化 `CustomerCode`) に合わせる。**既存 List は変更しない。**

| 列 (internalName) | 型 | 必須 | Idx | 備考 |
|---|---|---|---|---|
| Title | Text | ○ | — | 自動生成 `ACT-yyyymmdd-nnn` 等 (SharePoint 必須列対応) |
| ActivityId | Text (一意) | ○ | ○ | 形式案 `^A[0-9]{6,}$` |
| Customer | Lookup → CustomersV1.CustomerId | ○ | ○ | 既存 WorkHistory と同方式 |
| CustomerCode | Text | ○ | ○ | 非正規化 (Lookup 落とし穴回避。検索・絞り込みはこちら) |
| ActivityType | Choice (訪問/電話/メール/商談/契約) | ○ | ○ | |
| ActivityDateTime | DateTime | ○ | ○ | レポートの期間集計キー |
| DurationMin | Number | — | — | |
| Counterpart | Text | — | — | 先方担当。個人名の扱いは運用ルールで別途 |
| AssignedTo | Person | ○ | ○ | 既存 WorkHistory.AssignedTo は Text。揃えるか Person にするかは要判断 (§6) |
| Summary | Note | ○ | — | |
| NextActionDate | DateTime | — | ○ | 「期限切れ次アクション」ビュー用 |
| NextActionNote | Text | — | — | |
| WorkId (任意) | Text | — | ○ | 紐づく工事/案件がある場合 (WorkHistory.WorkId) |

- 閾値 5,000 件対策: 営業 6 名 × 1 日数件 ≒ 年 5,000〜10,000 件の見込み。**フィルタ・並べ替え列はすべてインデックス済みにする** (契約書 §2 と同じ方針)。年次アーカイブ List への分割を前提に設計。
- 閲覧の既定ビュー: 顧客別 (`CustomerCode eq` + `ActivityDateTime desc`)、担当者別、次アクション期限切れ。

## 3. 既存 List への追加 or 新 List か

| 案 | 内容 | 利点 | 欠点 |
|---|---|---|---|
| A. 新 List `ActivityLogs` (推奨) | 活動 1 件 = 1 行 | 1 顧客 N 活動が自然。WorkHistory の 5,000 件閾値・列肥大を避けられる。権限を独立に設定可 | List が 1 つ増える。Lookup 先の整合管理が増える |
| B. WorkHistory に活動列を追加 | 工事行に最終活動等を持たせる | 追加 List 不要 | 工事に紐づかない活動 (見込み客への電話等) を表現できない。1 行 1 活動が崩れる |
| C. CustomersV1 に活動列を追加 | LastContactOn / Note を拡張 | 実装が最小 | 履歴が残らない (上書き)。集計不可 |

**推奨は A**。CustomersV1.LastContactOn / LastContactNote は「最新の 1 件の要約」として残し、将来は ActivityLogs の最新行から更新する (更新方法は Power Automate 等を別途検討)。

## 4. 現状の WorkHistory との差別化

| 観点 | WorkHistory (既存) | ActivityLogs (提案) |
|---|---|---|
| 1 行の意味 | 工事 (案件) 1 件 | 営業行動 1 回 |
| 粒度 | 数ヶ月〜年単位の状態遷移 | 分〜時間単位のイベント |
| 主な列 | 工事種別・着工/完了・金額・状態・(#95)商談/契約/アフター | 活動種別・日時・所要・相手・概要・次アクション |
| 1 顧客あたり件数 | 数件 | 数十件〜 |
| レポート用途 | 工事実績・売上・アフター | 活動量・商談→契約の成約率・フォロー漏れ |
| 関係 | `WorkId` で ActivityLogs から任意参照可 | |

商談・契約 (#95) は WorkHistory 上では「現在の状態」、ActivityLogs では「状態が動いた行動の履歴」。成約率は ActivityLogs の `商談` 件数と `契約` 件数から算出する (定義は運用側で確定が必要。§6)。

## 5. 週次・月次レポートの集計案

- 営業別 × 活動タイプ別の件数 = `AssignedTo` と `ActivityType` の groupby (期間は `ActivityDateTime` 範囲)。
- 成約率 = 契約件数 ÷ 商談件数 (モックの暫定定義。案件単位で見るなら WorkHistory.ContractStatus との突合が必要)。
- 実装: Excel (Power Query 取込) / Power BI / Power Apps のいずれでも可。5,000 件閾値のためビュー側で期間 + インデックス列フィルタを必ずかける。

## 6. Power Apps / SPFx での実装可能性

| 方式 | 入力フォーム | レポート | 所感 |
|---|---|---|---|
| Power Apps (キャンバス) | ○ 標準フォーム + Lookup/Choice/Person がそのまま使える。モバイル (外出先入力) が強い | △ グラフは簡易。凝るなら Power BI | 営業の入力用途に最適。ライセンス・委任の制限 (Lookup 絞り込みの委任) に注意 |
| Power Apps (モデル駆動) | — | — | Dataverse 前提のため今回は対象外 |
| SPFx Web パーツ | ○ モックをほぼ流用可能 (vanilla/React)。REST は既存 contract のクエリ規約に準拠 | ○ SVG をそのまま流用可 | 開発・配布の手間は大きいが、デザイン自由度と既存 UI との統一性が高い |
| SharePoint 標準フォーム (List) | △ 最低限 | — | 11/30 MVP の暫定手入力はこれで十分 |

**推奨順**: ① 11/30 は Excel/標準フォーム手入力 → ② 入力は Power Apps (モバイル重視) → ③ レポートは Power BI または SPFx。モック (HTML) は要件確認・営業へのデモ用であり、そのまま本番にはしない。

### 要判断事項 (PO 確認用)
1. `AssignedTo` を Person にするか、既存 WorkHistory と同じ Text (氏名) にするか。
2. 成約率の定義 (活動件数ベース / 案件ベース)。
3. 相手 (先方担当) など個人情報を含む列の扱いと閲覧権限。
4. 永続化・権限・アーカイブ方針 (本書の範囲外・後続 Issue)。
5. ActivityLogs List 作成は schema 変更を伴うため、別 Issue で HIGH 扱いとして実施。

## 7. 本モックの限界 (明示)
- 保存先は localStorage のみ (ブラウザ・端末ごと、他の営業と共有されない。private 窓等で使えない場合はメモリのみ)。
- レポートの数値は固定シードのダミーで、入力した活動は反映しない。
- 実 SharePoint・Power Apps・認証・権限には一切触れていない。
