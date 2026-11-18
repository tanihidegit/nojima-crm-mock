# 【11/27 PO最終GO/NO-GO判定基準書】11/30限定利用MVP判定条件・移行検証ロードマップ

- **文書ID**: DOC-GO-NOGO-1127
- **対象課題**: Master Issue #22 / Issue #60
- **作成日**: 2026-11-18
- **対象読者**: プロダクトオーナー（PO）、技術リード、テナント管理者
- **対象環境**:
  - 検証環境: `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`（新3 Lists、合成データのみ）
  - 旧デモ環境: `https://nojimak.sharepoint.com/sites/nojima-crm-mock`（READ-ONLY、無変更保全）
- **判定期日**: **2026-11-27（PO最終GO/NO-GO判定）**
- **限定実利用開始目標**: **2026-11-30（Limited-Use MVP）**

---

## 1. Issue #60 DoD（完了定義）検証済みステータス表

GitHub `origin/main` ブランチ（Commit: `ed73346` / `7f352fc`）および open PR の実態に基づく客観的進捗ステータスです（`git ls-tree origin/main` にて存在確認済み）。

| DoD 項目 (Issue #60) | 現状の到達ステータス | 根拠ファイル / 実装所在 (main vs PR) | 残課題・GO前提条件 |
|---|:---:|---|---|
| **1. 実Lists E2E<br>(検索→カルテ→物件→工事履歴)** | **DONE-offline-in-open-PR**<br>*(実機: UNVERIFIED)* | 【main】`mock/customer_karte/` (#55), `provisioning/views/` (#55), `docs/verify/` (#63)<br>【open PR】SharePoint REST DataSource (#64 / Lane B置換中), E2E Plan (#58) | ローカルUI/モック・検証計画・ビュー定義はmain済。REST DataSourceのPRマージおよび実機SharePointへのシード投入・実機E2E（V1〜V24）の実施待ち。 |
| **2. 旧CRMマッピング＋統合計画<br>(旧5 Lists × 新3 Lists)** | **DONE-in-main** | 【main】`docs/mapping/` (#62), `tools/mapping/` (#62) | 列単位マッピング、採番規則、オフライン変換検証ツール（20テストPASS）はmainマージ済。PO確認事項（6件）の承認待ち。 |
| **3. 旧CRM READ-ONLY連携<br>(商談/契約/ToDo/ダッシュボード)** | **DONE-in-main** | 【main】`docs/legacy_link/` (#65), `tools/legacy_link/` (#65) | 方式B+インラインREAD-ONLYパネル設計、DTO構築ツール（16テストPASS）はmainマージ済。二重登録・破壊防止策確立。PO決定（3件）の承認待ち。 |
| **4. デモ環境（nojima-crm-mock）の無変更保全** | **DONE-in-main**<br>*(実機: UNVERIFIED)* | 【main】`POWERQUERY_SETUP_v2.md`, `tools/sandbox_client/` (#56) | コード上で旧サイトへの書き込みAPIは完全排除されmain済。実機テナントで旧Listsが未変更であることの目視確認待ち。 |
| **5. 実顧客データの未投入<br>(合成データ限定・安全境界遵守)** | **DONE-in-main**<br>*(一部ツール: PR)* | 【main】`data/*.csv` (架空データ), `tools/mapping/` (#62)<br>【open PR】`tools/dq/` (#36) | 全ツールで個人情報パターン検知・合成データ確認フラグを実装。実データは0件。`tools/dq` はPR #36にありmain未マージ（retarget要）。実データ投入計画は未承認。 |
| **6. 未検証項目とGO条件の明確化** | **DONE-in-main**<br>*(PR提出)* | 【main/PR】`docs/go_nogo/` (PR #66) | 11/27判定に向けた客観的しきい値、PO決定事項11件、3大人間依存を明文化。 |

> **【ステータス凡例】**:
> - `DONE-in-main`: GitHub `origin/main` ブランチにマージ・実装・テスト完了（git ls-tree で存在確認済み）。
> - `DONE-offline-in-open-PR`: open PR 上でオフライン実装・テスト完了、`origin/main` には未マージ。
> - `DONE-offline-only`: オフライン環境での設計・実装・テストは完了、実機未接続。
> - `UNVERIFIED`: テナント資格情報不在のため実機未検証（CTO/管理者による実機確認待ち）。
> - `BLOCKED-needs-credentials`: 資格情報・外部依存の提供待ちでブロック中。
> - `NOT-STARTED`: 未着手。

---

### 1.1 11/27までに main へのマージ（Land）が必須となる open PR 一覧とゲート状態

11/27のPO最終判定までに `origin/main` へ統合完了していなければならない未マージPRの追跡リストです：

| PR番号 | ブランチ名 | 対象パス・機能概要 | ゲート状態・マージ前提条件 |
|:---:|---|---|---|
| **#59** | `schema-diff` | `tools/schema_diff/`, `docs/schema_diff/`<br>オフラインSharePointスキーマ差分検証ツール (MEDIUM) | **レビュー待ち**。実機スナップショットと `lists.json` の差分0件判定に必須。 |
| **#58** | `tanihidegit/real-e2e-plan` | `docs/e2e/REAL_E2E_PLAN.md`, `blank_results.json`<br>実SharePoint Lists E2Eテスト計画・手順書 | **レビュー待ち**。実機E2E検証手順の公式ドキュメント。 |
| **#36** | `tanihidegit/laneB-dq` | `tools/dq/`, `docs/dq/`<br>合成シードデータ品質検証ゲート（個人情報検知・型チェック） | **ブランチリターゲット要**。ベースブランチが `impl/seed-v2-20261117` のため、最新 `origin/main` への rebase/retarget が必要。 |
| **#46** | `tanihidegit/migrate-excel-v2` | `tools/migrate/`, `docs/migrate/`<br>Excel v2 CSVから新3 Lists seed形式へのオフライン移行ツール | **レビュー待ち**。合成データ移行パイプラインの構成要素。 |
| **#61** | `laneA-contract` | `contract_tests/` 等<br>CRMデータ契約・スキーマバリデーション契約テスト | **レビュー待ち**。Lane Aによるデータ整合性契約テスト。 |
| **#64** | `feat/sp-rest-karte` | `mock/customer_karte/` 実機SharePoint REST DataSource接続 | **Lane B新PRへ置換中**。最新 main（#55, #62, #63, #65）ベースで作成される新PRへの移行待ち。 |
| **#35** | `tanihidegit/laneA-ci-pr` | `tools/ci/`, `.github/workflows/`<br>オフラインCIテストランナー ＋ PR自動テストワークフロー | **CI環境整備待ち**。GitHub Actionsワークフローの公式有効化。 |
| **#66** | `tanihidegit/go-nogo-1127` | `docs/go_nogo/`<br>11/27 PO最終GO/NO-GO判定基準書（本ドキュメント） | **レビュー・マージ待ち**（本PR）。 |

---

## 2. 11/27 PO 最終 GO / NO-GO 判定基準（客観的しきい値）

11/27にPOが「GO（11/30限定実利用開始）」を判断するための定量的・客観的基準です。1項目でも未達の場合は自動的に「NO-GO（延期・フォールバック）」となります。

### 2.1 客観的合否判定マトリクス

| 判定領域 | 検証項目 | 客観的合格しきい値 (Threshold) | 検証ツール / 証跡 |
|---|---|---|---|
| **E2E シナリオ** | 実機E2Eテスト項目 (V1〜V24) | **24項目中 20項目以上 PASS** (必須核項目 V1〜V14 は 100% PASS) | `tools/e2e_record/record.py validate docs/verify/blank_results.json` |
| **データ保全性** | 一意制約 (UNIQUE) 動作確認 | `CustomerId`, `PropertyId`, `WorkId` の**重複登録拒否が 100% PASS** | サンドボックス実機での重複登録エラー画面キャプチャ |
| **アクセス制御** | サイト権限グループ分離 | Owner(設定可), Staff(投稿可/設定不可), ReadOnly(閲覧のみ) が **全PASS** | 3アカウントによる実機アクセス証跡、外部共有リンク無効確認 |
| **バックアップ** | アイテム復元ドリル | 誤削除アイテムの**ごみ箱からの復元成功率 100%** | サンドボックスごみ箱復元ログ |
| **監査ログ** | ライブ実行監査ログのバリューフリー検証 | `tools/verify/audit_verifier.py` 判定: **exit 0 (PASS)**<br>(値混入 0件、シークレット 0件、URLクエリ 0件) | 実機シード実行ログ（JSONL）に対する検証結果出力 |
| **スキーマ整合性** | 実機Listsと設計スキーマの突合せ | `tools/schema_diff/schema_diff.py` (PR #59) 判定: **exit 0**<br>(重大差分 `LIST_MISSING`, `COLUMN_MISSING`, `TYPE_MISMATCH` が 0件) | 実機スナップショットとの差分レポート |
| **脆弱性・リスク** | オープンな HIGH 指摘 | **未解決の HIGH 指摘 = 0件** | GitHub Issues / PR レビュー上の未解決指摘 |
| **旧環境保全** | 旧幹部デモサイト不可侵確認 | `nojima-crm-mock` のアイテム件数（5/6/4/4/5）およびスキーマが**完全不変** | 管理者による旧デモサイト件数・更新日時確認記録 |
| **PO決定事項** | 未決事項のクローズ | **全11項目のPO判断がクローズ (承認完了)** | 下記 2.2 の決定事項一覧 |

---

### 2.2 11/27までにクローズすべき PO 決定事項（全11項目）

| 分類 | No | 決定論点 | 推奨案 | 状態 |
|---|:---:|---|---|:---:|
| **マッピング (#62)** | 1 | 物件（Properties）の初期生成ルール | 顧客ごとに代表物件1件（`B0001`〜）を自動生成 | [ ] 未承認 |
| | 2 | 商談・契約のPhase 1（11/30）の扱い | 新Listsへは追加せず、旧ListsのREAD-ONLY参照とする | [ ] 未承認 |
| | 3 | 工事履歴IDの採番体系 | `W` + 5桁連番（`W00001`）へ標準化 | [ ] 未承認 |
| | 4 | 工事区分（通常/小口）・工種の初期値 | 旧データ移行分は一律「通常」、工事名から工種推定 | [ ] 未承認 |
| | 5 | 顧客ステータスの算出ルール | 完了工事あり→`OB`、商談中あり→`商談中`、他→`見込み` | [ ] 未承認 |
| | 6 | 売上計上日とCompletedOnの同期 | 同期扱い（引渡＝売上計上）とする | [ ] 未承認 |
| **旧連携 (#65)** | 7 | 旧デモサイト閲覧権限の全社付与 | 新カルテ利用スタッフに旧デモサイト「閲覧」権限を付与 | [ ] 未承認 |
| | 8 | 商談・契約のPhase 2（12月以降）移行方針 | 11/30の実利用評価後に新Lists拡張か別CRM移行かを判定 | [ ] 未承認 |
| | 9 | 旧工事と新工事履歴の重複表示 | 工事は新Listsに一本化し、旧パネルには商談/契約/ToDoのみ表示 | [ ] 未承認 |
| **スキーマ (#63)** | 10 | 障害リカバリ用 `RunId` 列の追加 | 各Listに `RunId` (Text, indexed) 列を追加（部分ロールバック用） | [ ] 未承認 |
| **UI・ビュー (#45)** | 11 | 顧客検索ビューの名寄せフィルタ | `DedupState != '統合済'` を既定ビューに適用 | [ ] 未承認 |

---

### 2.3 11/30 限定実利用（LIMITED-USE）の運用スコープ

11/27にGO判定が出た場合に実施する、11/30限定実利用の具体的な適用範囲です。

- **利用対象者（Who）**: 事前に指名された社内検証スタッフおよび営業担当（3〜5名程度に限定）。一般顧客や外部への公開は厳禁。
- **利用対象機能（What）**:
  - 顧客検索 → 顧客カルテ表示 → 物件一覧 → 工事履歴表示（新3 Lists、ブラウザ表示）
  - 新規顧客・物件・工事の限定的な登録・編集テスト
  - 旧CRM過去履歴パネル（商談・契約・ToDo）の **READ-ONLY閲覧**（編集・追加は不可）
  - 売上ダッシュボード（`野島建設CRM_売上ダッシュボード_v2.xlsx`）による集計閲覧
- **利用データ（Which Data）**:
  - **サンドボックスサイト上の合成データ（架空データ）のみを使用**。
- **実顧客データ移行計画（Real-Customer Data Plan）**:
  - **現時点では NOT APPROVED（未承認・投入禁止）**。
  - 実データ投入の前提条件:
    1. `docs/mapping/LEGACY_TO_V1_MAPPING.md` 第10章（出所確認、名寄せ、個人情報取扱同意、文字コード、孤児排除）のチェックリスト全項目PASS。
    2. 11/30限定実利用の運用結果を踏まえた、POの明示的な「実データ移行GO」の取得。
- **NO-GO 時のフォールバック方針（切り戻し計画）**:
  - 11/27にNO-GO判定となった場合、新カルテの利用開始を12月中旬以降へ延期。
  - サンドボックス新3 Listsのデータをパージ（Lists本体は削除しない）。
  - 現行の「旧Lists ＋ Excel v2売上ダッシュボード」運用を完全無変更で継続（**既存業務・売上管理への影響ゼロ**）。

---

## 3. 11/18〜11/30 日程別実施計画（Day-by-Day Plan）

### 3.1 実施スケジュールと担当レーン

```mermaid
flowchart TD
    subgraph S1["11/18〜11/20: 事前準備・依存解決"]
        D18["11/18: ドキュメント・ツール整備 (Lane C完了)"] --> D19["11/19: 【人間依存1】実機スナップショット取得 (管理者)"]
        D19 --> D20["11/20: 【人間依存2】Sites.Selectedトークン・pin.json (管理者/PO)"]
    end

    subgraph S2["11/21〜11/25: 実機結合・テスト"]
        D20 --> D21["11/21: PR統合・マージ (Lane A)"]
        D21 --> D22["11/22: schema_diff 実行・整合性検証 (Lane A/C)"]
        D22 --> D24["11/24: 【人間依存3】初回実機シード投入 GO承認 (PO)"]
        D24 --> D25["11/25: 実機E2E検証 (V1〜V24) 実施 (オペレーター/Lane B)"]
    end

    subgraph S3["11/26〜11/30: 判定・限定利用"]
        D25 --> D26["11/26: 判定パケットとりまとめ・PO決定確認"]
        D26 --> D27{"11/27: PO最終 GO / NO-GO 判定"}
        D27 -- GO --> D30["11/30: 限定実利用 (MVP) 開始"]
        D27 -- NO-GO --> D_Roll["現行Excel v2運用継続 (フォールバック)"]
    end
```

| 日程 | 主なタスク内容 | 担当オーナー | 前提条件 / アウトプット |
|---|---|---|---|
| **11/18 (水)** | ・移行マッピング・統合計画完了 (#62, #65)<br>・検証計画・監査ツール完了 (#63)<br>・GO/NO-GO計画策定 | Lane C | `docs/go_nogo/` コミット、PR作成 |
| **11/19 (木)** | **【人間依存 1】読み取り専用スキーマ・スナップショット取得**<br>・Graph Explorer または REST による実機Listsメタデータ抽出 | テナント管理者<br>(協力: PO) | `evidence/snapshots/actual_schema.json`<br>(PR #59 手順準拠) |
| **11/20 (金)** | **【人間依存 2】Sites.Selected トークン ＋ pin.json 作成**<br>・最小権限アプリ登録、URL/GUID pinファイル作成、SHA-256承認 | テナント管理者<br>PO | `docs/realclient/ACCESS_CHECKLIST.md` 完了<br>Issue #22 に承認コメント記録 |
| **11/21 (土)** | ・残オープンPR（#58, #59, #61, #64）のレビュー・順次マージ<br>・CIテストオールグリーン確認 | Lane A / B | origin/main 最新化 |
| **11/22 (日)** | ・実機スナップショットと設計スキーマの差分検証実行<br>`tools/schema_diff/schema_diff.py` 判定 | Lane C | 差分 0件 (exit 0) の確認証跡 |
| **11/23 (祝)** | ・予備日（ブロッカー解消、PO決定事項11件の事前確認） | PO / 全レーン | PO決定事項の合意形成 |
| **11/24 (火)** | **【人間依存 3】初回実機シード投入 GO 承認（First-live GO）**<br>・`run_sandbox.py load --execute` による合成データ（53行）投入 | PO (承認)<br>オペレーター | 初回シード投入成功、監査ログ抽出<br>`tools/verify` でバリューフリー検証PASS |
| **11/25 (水)** | ・サンドボックス実機E2E検証（V1〜V24）の実施<br>・一意制約、権限（Owner/Staff/ReadOnly）、ごみ箱復元検証 | ブラウザ操作者<br>Lane B / C | `docs/verify/blank_results.json` 記入<br>`tools/e2e_record` による検証OK |
| **11/26 (木)** | ・PO最終判定パケットのとりまとめ<br>・旧デモサイト（`nojima-crm-mock`）の不変性最終確認 | Lane C / PO | 判定パケット完成、未解決HIGH指摘0件 |
| **11/27 (金)** | **【マイルストーン】PO 最終 GO / NO-GO 判定会議** | **PO (主宰)** | **GO判定** または **NO-GO（フォールバック）** |
| **11/28-29** | ・利用開始前オリエンテーション、スタッフ手順書配布 | PO / 推進担当 | 操作マニュアル配布 |
| **11/30 (月)** | **【マイルストーン】11/30 限定実利用（Limited-Use MVP）開始** | 検証スタッフ | サンドボックス上での顧客カルテ限定実利用 |

---

### 3.2 3大「人間依存（Human Dependencies）」の詳細

本プロジェクトにおいて、開発エージェントが自走できず、人間の管理者・POのアクションが必須となる3つのクリティカルパスです。

```text
[人間依存 1: 管理者] (11/19)
  実機からメタデータスナップショット取得 (Graph/REST GETのみ)
       │
       ▼
[人間依存 2: 管理者 & PO] (11/20)
  Sites.Selected 最小権限付与 ＋ pin.json 作成 ＋ SHA-256 承認記録
       │
       ▼
[人間依存 3: PO] (11/24)
  スナップショット整合・ドライラン確認後の「初回実機投入 GO (First-live GO)」承認
```

1. **依存 1: 読み取り専用スキーマ・スナップショット取得（期日: 11/19）**:
   - **内容**: ブラウザエージェントが作成した実機Lists（`CustomersV1`, `Properties`, `WorkHistory`）がリポジトリの定義と一致しているか、認証なしには検証できない。
   - **アクション**: 管理者が PR #59 `docs/schema_diff/README.md` に従い、Graph Explorer で `GET /sites/{site-id}/lists?$expand=columns` を実行し、JSONを保存してリポジトリに提供する。
2. **依存 2: Sites.Selected トークン ＋ pin.json 作成（期日: 11/20）**:
   - **内容**: 実機への安全なシード投入には、サンドボックスサイトのみに制限されたアクセス権限とURL/GUIDの固定（pin）が必要。
   - **アクション**: 管理者が `docs/realclient/ACCESS_CHECKLIST.md` に従い、Entraアプリを作成してサンドボックス1件のみに `write` 権限を付与。GUIDを取得して `pin.json` を作成し、POがSHA-256をIssue #22に承認コメントする。
3. **依存 3: 初回実機シード投入 GO 承認（期日: 11/24）**:
   - **内容**: 実際にSharePointテナントへデータを書き込む操作は、POの明示的な許可なく実行してはならない。
   - **アクション**: POが、差分検証結果およびドライラン出力を確認した上で、「`load --execute` を実行してよい」旨の承認を発行する。
