# 旧デモ（nojima-crm-mock）基準値記録（2026-11-25）

- **目的**: [DRYRUN_REPORT_1125](DRYRUN_REPORT_1125.md) §2 (2)「旧環境保全」の UNVERIFIED（基準値の記録なし）に対し、**既存 docs から復元できる範囲**の基準値を 1 か所にまとめる。
- **性格**: 復元記録。**新たな実機読取りはしていない**（実通信なし。AI は旧デモに触れない）。
- **対象サイト**: `https://nojimak.sharepoint.com/sites/nojima-crm-mock`（READ-ONLY。`tools/sandbox_client/` の allowlist が旧デモを拒否）。
- **ルール**: 復元できないものは「記録なし」と書く。推測しない。

## 1. 基準値（復元できた範囲）

| 項目 | 値 | 出典・時点 | 備考 |
|---|---|---|---|
| Lists 件数 | **顧客 5／商談 6／契約 4／工事 4／ToDo 5** | [CRM_HOME_RECORD.md](../CRM_HOME_RECORD.md)「不変確認」（2026-11-10。「Listsへの書込なし」） | GO_NOGO §2.1 の期待値 5/6/4/4/5 と一致 |
| 件数の裏付け（元 seed） | customers 5・deals 6・contracts 4・projects 4・todos 5 行 | `data/*.csv`（現 main の行数） | seed CSV の行数。サイト実機の件数ではない（実機値は上の行） |
| Lists の URL | 顧客 `/Lists/List`・商談 `/Lists/List1`・契約 `/Lists/List2`・工事 `/Lists/List3`・ToDo `/Lists/ToDo` | CRM_HOME_RECORD「6リンクの検証」（GET 全て 200） | 5 Lists = 顧客・商談・契約・工事・ToDo |
| 列構成（seed 上） | 顧客: 顧客ID/顧客名/顧客区分/担当営業/所在地/登録日。商談: 商談ID/商談名/顧客ID/フェーズ/見込金額/担当営業/受注予定日。契約: 契約ID/商談ID/顧客ID/契約日/当初契約金額/変更契約額。工事: 工事ID/工事名/契約ID/着工日/完成引渡日/工事状況/実績担当者/最終売上計上額/売上計上日。ToDo: ToDo/関連種別/関連ID/担当者/期限/状況/優先度 | `data/*.csv` の見出し行 | サイト実機のスキーマ（内部名 `OData_...` 等）の記録は見つからない |
| Excel（Shared Documents） | モック版 40,342B・2026-11-06T05:40:38Z／v2 56,727B・2026-11-10T00:26:51Z | CRM_HOME_RECORD「不変確認」 | v2 = 野島建設CRM_売上ダッシュボード_v2.xlsx。2026-11-10 時点の値。現在値の再確認は記録なし |
| ダッシュボード集計値 | FY2025 8.8M／FY2026 63M | [LEGACY_TO_V1_MAPPING.md](../mapping/LEGACY_TO_V1_MAPPING.md)（不変性を担保する旨の記述） | 売上は完成引渡済のみ・FY4月始まり（CRM_HOME_RECORD 注意書き） |
| 権限（2026-11-10 時点） | 所有者=フルコントロール／メンバー=編集／閲覧者=閲覧（メンバー0） | CRM_HOME_RECORD「変更前」 | 公開前後で同一を確認した旨の記録 |
| ホームページ | CollabHome.aspx を 2026-11-10 に公開 2.0 へ更新（CTO承認の作業）。変更前 1.1 は復元可能 | CRM_HOME_RECORD | Lists へは書込みなし |

### 記録が見つからないもの（PASS にしない）

| 項目 | 状態 |
|---|---|
| 各 List の**更新日時**の基準値 | 記録なし（Excel 2 点の更新日時のみ 2026-11-10 の値がある） |
| 実機スキーマ（列の内部名・型）の基準スナップショット | 記録なし。EVIDENCE_MATRIX §2「スキーマ整合」は管理者の手動取得待ち |
| 11/10 以降（11/25 時点）の件数の再確認 | 記録なし。**5/6/4/4/5 は 2026-11-10 の値**。「現在も不変」の確認は、管理者の READ-ONLY 確認と Issue #60 への記録が必要（CRITICAL_PATH P5） |

## 2. 既知の課題と制約（既存 docs の記述）

- **無変更の主張は自己申告**: コード上は書込み経路なし（`tools/sandbox_client/` の allowlist が旧デモを拒否）。ただし件数・更新日時の事前/事後の記録が揃わず UNVERIFIED（EVIDENCE_MATRIX §1 の DoD 4、FINAL_SUMMARY §3-2）。
- **基準値の記録は管理者の作業**: テナントを変更する前に、管理者が READ-ONLY で件数・更新日時を記録する（GO_NOGO §2.1、JUDGMENT_PACKET §4「HIGH」リスク）。11/26 の最終確認で不変であること。
- **運用上の制約**: 旧デモは指名利用者の閲覧のみ・READ-ONLY（PO決定 #7）。権限の実設定は承認後で、現時点は未実施（FAQ Q11）。
- **商談・契約・ToDo の扱い**: Phase 1（〜11/30）は旧5 Lists の READ-ONLY 連携（方式A）。新3 Lists へは移行しない（MIGRATION_SEED_SPEC）。Salesforce 廃止方針（2026-11-23）により商談・契約等の新 Lists 化は 11/30 後（Issue #95）。
- **ブラウザ版 Excel**: 更新・URL クリック時の挙動は未確認（CRM_HOME_RECORD「未確認・残課題」）。
- **幹部デモ READY の判定は CTO**（同上）。

## 3. 現在の MVP（sandbox）との比較

| 観点 | 旧デモ `nojima-crm-mock` | MVP `nojima-crm-sandbox` |
|---|---|---|
| 位置づけ | 幹部デモ正本。READ-ONLY・無変更を維持 | 11/30 限定利用の対象（合成データのみ） |
| Lists | 5（顧客・商談・契約・工事・ToDo） | 3（CustomersV1・Properties・WorkHistory）。`provisioning/schema/lists.json` は 43 列（HIGH_INVENTORY_1125 §1。追加列は実機未適用） |
| 件数 | 5/6/4/4/5（2026-11-10 時点） | 各 30 件（実機投入済み・Lookup 解決 30/30。EVIDENCE_MATRIX §0-A V1。2026-11-25） |
| 商談・契約・ToDo | 旧 Lists が正本 | 11/30 時点は対象外（旧 Lists を READ-ONLY 参照） |
| 画面 | 標準リスト＋Excel v2 売上ダッシュボード | 標準Webパーツ版カルテ・ボードビュー2本・ダッシュボード下書き v0.1（未公開） |
| 書込み | しない（allowlist で拒否） | 承認済み sandbox のみ（`allowed_sites.txt` は sandbox 1 行） |
| 検証状況 | 件数の再確認・更新日時・スキーマの基準値が未完（UNVERIFIED） | E2E 4/4（C1003・READ ONLY）、ボード 2 本 30 件 PASS |

## 4. 11/27 までに必要な作業（GO 必須(2)の充足）

1. 管理者が旧デモの件数・更新日時・スキーマを **READ-ONLY** で確認し、基準値を Issue #60 に記録する（本書 §1 を土台に、2026-11-10 値との差も記す）。
2. 11/26 の最終確認で基準値と不変であることを記録する。
3. 不一致・想定外の表示があれば作業を止め、画面を保存して Issue #60 に記録する（FAQ）。

本書は既存 docs を変更しない。(2) の判定が変わるのは、上記が Issue #60 に記録された時点。

## 5. 追記（2026-11-25 READ-ONLY 確認）

Issue #60 に記録された 11/25 17:51 JST の READ-ONLY 確認（顧客 15（期待値 5 から +10）・他 4 リストは一致）は [OLD_DEMO_P5_READONLY_EVIDENCE_1125](OLD_DEMO_P5_READONLY_EVIDENCE_1125.md) に記録した。顧客差異と追加分の由来は PO／管理者のブロッカーで、11/26 再確認は別レーンで未実施。上記 §1・§4 の記述は 11/10 時点の復元記録として変更していない。
