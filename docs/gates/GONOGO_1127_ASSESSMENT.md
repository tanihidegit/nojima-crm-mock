# GO/NO-GO 技術審査 2026-11-27

- 対象: Issue #60「11/30限定利用MVP」
- 判定基準: GitHub `main` SHA `fed26a9abb724cd2c2177f85ff97e85af42f7fab`（2026-11-27 17:37 JST、PR #147 merge後）
- 方法: GitHub上のIssue/PRと`main`のファイルをREAD-ONLYで確認。SharePointへの接続、実通信、設定変更は行っていない。

## 判定: NO-GO（未解決ゲートあり。PO判断後に再判定）

P5の顧客件数差異が残り、必須QA A〜Fの記録にも未確認項目があります。HIGH領域はコード上の構造レビューでは重大な定義不整合を検出しませんでしたが、ActivityLogsは実機適用・実機E2E未確認です。POが残余リスクを許容する場合も、必須QAと限定利用範囲を明示して判定を記録してください。

## ゲート確認結果

| ゲート | 状態 | 証跡 | 備考 |
|---|---|---|---|
| HIGH領域スキーマ整合 | PASS（コードレビュー範囲） | `provisioning/schema/lists.json`、PR #143 | CustomersV1・Properties・WorkHistoryの既存Lookup参照先とキー列は定義と整合。ActivityLogsのLookupは下記参照。実機スキーマとの一致は未確認。 |
| ActivityLogs定義 | PASS（定義のみ） | PR #143、`provisioning/schema/lists.json` | CustomerId→CustomersV1.CustomerId、WorkId→WorkHistory.WorkId。両方索引付き。SharePointが顧客と工事の同一性まで自動保証するわけではなく、同一顧客整合性の実機確認も未実施。 |
| 合成データE2E | 要確認（限定PASSあり） | `docs/go-nogo/EVIDENCE_MATRIX.md` §0-A、PR #114 | 11/25にC1003 READ-ONLY 実機E2E 4/4、3 List各30件・Lookup 30/30の記録あり。PR #114はローカル全dry-run統合テストで、実機E2E証跡ではない。ActivityLogsを含む実機E2Eは未確認。 |
| 権限設定 | 要確認／未達 | PR #40、`docs/go-nogo/QA_A_TO_F_RECORD.md`、`tools/provision/` | PR #40はOPENのローカルUI QA。E1（閲覧者で編集不可）・F（共有制御）は未確認。プロビジョニングはリスト/列/索引/ビューの計画・作成を扱い、POのみ管理者・全員読み書き等の役割割当処理を確認できない。`allowed_sites.txt`はサンドボックスURLの許可リストで、ユーザー権限設定ではない。 |
| P5顧客件数不一致 | UNRESOLVED（GOブロッカー） | Issue #60 2026-11-25/26コメント、`docs/go-nogo/OLD_DEMO_P5_READONLY_EVIDENCE_1125.md` | 旧デモ顧客15件 vs 期待5件（+10）。PO/管理者が由来・正しい基準値を判断する必要あり。 |
| 11/30限定利用スコープ | 要確認 | PR #149、#150、`docs/go-nogo/FINAL_SUMMARY_1127.md` | PR #143〜#150はすべてmerge済み。各PRはActivityLogs定義/ローカルプロトタイプ・文書・ダッシュボード案等で、実機の権限QA完了を示すものではない。 |

## HIGH領域の独立レビュー結果

- `ActivityLogs`は新規Listとして追加され、必須/任意、Choice、索引、数値範囲・Note長の宣言を確認。`CustomerId`は`CustomersV1.CustomerId`、`WorkId`は`WorkHistory.WorkId`を参照しており、参照先リストとキー列名は一致する。
- 既存`Properties.Customer`→`CustomersV1.CustomerId`、`WorkHistory.Customer`→`CustomersV1.CustomerId`、`WorkHistory.Property`→`Properties.PropertyId`も整合。ActivityLogsにはPropertiesへのLookupはなく、物件との関連は工事を介する設計。
- プロビジョニングの許可先は`https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`に限定され、旧デモ`nojima-crm-mock`はコードで拒否される。実行には明示的な承認参照が必要。ただし、このガードは対象サイトを制限するもので、役割/ユーザーへの権限付与を行わない。
- `tools/sandbox_client/graph_client.py`の書込キーはCustomersV1/Properties/WorkHistoryの3 Listのみ。ActivityLogsはクライアント書込対象ではなく、PR #143でもloaderは計画・検証のみ。ActivityLogsの実機投入・E2Eは未実施。
- 結論: 定義上の参照先不整合は見つからず。HIGH PR #143の独立レビュー完了やテナント上のスキーマ/権限の保証とは区別する。

## GOブロッカー（POの判断が必要）

- **P5**: 顧客15件と期待5件の差分+10の由来、期待値の妥当性、旧デモを無変更とみなせるか。行データや個人情報を開かず、PO/管理者が判断をIssue #60へ記録する。
- **QA必須ゲート**: QA A〜FのIssue記録が未完。特にE1（閲覧者アカウントの編集不可）とF（外部共有/権限確認）が未確認。QA記録書はPO申告を含むが、原記録・端末・確認日時が不足。
- **権限分離**: POのみ管理者、スタッフの閲覧/編集範囲が実機で意図どおりか未確認。プロビジョニングスクリプトの記述だけでは権限ゲートをPASSにできない。
- **ActivityLogs**: PR #143はschema/ツール定義の変更。実機適用・閲覧/入力の受入確認はなく、11/30にActivityLogsを使うなら別途POが範囲と承認を明示する。
- **HIGHレビュー記録**: 今回は独立コードレビュー所見をこの文書に記録した。Issue #60/PR #143上でPOがレビュー結果と残余リスクを受理した記録は別途必要。

POが「顧客15件を許容」とする場合も、期待値を更新する根拠とデータ由来の説明をIssue #60に記録してください。差異を解消または許容記録できない場合はNO-GOを維持します。

## 条件付きGOの場合の条件

- PO/管理者がP5の差異を調査し、期待値または許容判断・根拠をIssue #60に記録する。
- QA A〜Fの必須項目とE1/Fの権限確認を実施し、日時・実施者・証跡をIssue #60に記録する。未確認をPASSに数えない。
- POが限定利用対象者、閲覧/編集権限、公開対象を明記する。確認が済むまでは幹部公開を行わない。
- ActivityLogsを対象外とするか、対象に含める場合は実機適用・権限・E2Eの追加ゲートを定義する。
- 旧デモは引き続きREAD-ONLY。実データ投入、権限変更、実機適用は既存の個別承認手続きに従う。

## 11/30限定利用の範囲（動作確認記録のある機能）

- サンドボックスのCustomersV1 / Properties / WorkHistoryに合成データ各30件、Lookup解決30/30（11/25記録）。
- C1003を対象にした検索→詳細→工事履歴→物件のREAD-ONLY実機E2E 4/4（記録範囲限定）。
- 顧客ステータス別・工事状況別ボードビューの表示確認（11/25記録。各30件カード）。
- 上記以外の顧客検索条件、閲覧者権限での編集不可、ActivityLogs実機連携、Excel配置/公開は確認済み扱いにしない。

## 11/30時点で未実装・未公開の機能

- PR #146のホームv2、PR #148のダッシュボード、PR #149のExcel雛形、PR #150のActivityLogs統合タイムラインはGitHub上の成果物/ローカル案であり、SharePoint実機に適用・公開済みとは確認できない。
- PR #143のActivityLogsリストはschema定義のみ。sandboxへの実機適用・書込クライアント対応・実機受入試験は未実施。
- 商談/契約/設計担当/アフター/粗利の本格CRM機能、Power BI、全V1〜V24、実データ移行などは11/30後または別承認対象（`docs/go-nogo/FINAL_SUMMARY_1127.md`参照）。

## 11/27 mainに入ったPR #143〜#150

| PR | 内容 |
|---|---|
| #143 | ActivityLogsスキーマ・契約/seed/loader等の拡張（HIGH、独立レビュー対象）。実機適用なし。 |
| #144 | カルテv2ローカルタイムライン試作。 |
| #145 | 架空ActivityLogsによる活動分析ダッシュボード案。 |
| #146 | ホームv2の顧客検索/最近の活動案。 |
| #147 | 顧客データ管理の設計決定記録。 |
| #148 | 架空Propertiesによる物件分析ダッシュボード案。 |
| #149 | ActivityLogs/活動サマリーのExcel雛形。 |
| #150 | カルテv2ローカル試作に工事+活動タイムラインを統合。 |
