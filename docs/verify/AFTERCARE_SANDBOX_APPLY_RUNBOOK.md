# Aftercare sandbox 段階適用ランブック

- 対象: `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` のみ
- 対象リスト: `Opportunities`, `Properties`, `WorkHistory`, `AfterService`, `ActivityLogs`, `Vendors`, `SubcontractAssignments`
- データ: 合成データのみ。実顧客データ、個人情報、実在する業者・社員情報を使用しない
- 実施責任: SharePoint 上の作業と承認は PO/サイト所有者が行う。本書の作成者は接続・変更・エクスポート・権限/Secrets 操作を行っていない
- 適用状態: 計画書。実サイト適用済みを示すものではない

## 1. 適用前提と境界

この手順は `docs/verify/SANDBOX_VERIFICATION_PLAN.md` の合成データ限定、サイト境界、Lists 削除禁止と、`docs/impl/PROVISIONING_RUNBOOK.md` の追加専用 provisioner の制約を引き継ぐ。実行対象URLをブラウザと各承認済みコマンドで確認し、`/sites/nojima-crm-mock`、テナントルート、別サイトに遷移した場合は直ちに停止する。サイトURLのリダイレクト/テナント認証が未検証のままなら実適用しない。

PO は適用前に、対象サイト、対象7リスト、変更計画、バックアップ保管場所とアクセス範囲、復旧担当、実施日時を記録し、適用を承認する。プロビジョニング実行には `PO-APPROVED:<issue/comment ref>` が必要とされる。これを得ることは、エクスポートや権限変更、追加スキーマ変更の包括承認を意味しない。バックアップを外部/別ライブラリへ出す場合は、その持ち出し先と権限について別途PO判断を得る。

**承認前に人が行うこと:** PO/サイト所有者がサイトURLと所有者アクセスを確認し、現行列・ビュー・リストGUID等の記録方法、バックアップ方法/保管先、復元責任者を決定する。必要な権限・認証の準備は承認済み管理者が行う。本書では権限、アプリ登録、同意、Secretsを変更しない。

## 2. 実行可能性と制約

- `tools/provision/provision.py` はローカルでスキーマ検証と順序付き計画を作るだけで、ネットワーク通信しない。現行実装は `CustomersV1` を含む全schemaを計画し、stage/list filterを提供しない。`tools/provision/Invoke-Provision.ps1` はdry-run既定で、実行時は承認refと許可サイトを要求するが、stage/list filterを持たず、追加操作（リスト作成、列追加、index、view）を実行する。このため本書の対象7リストだけの段階適用に現行provisionerを使用できない。
- provisioner は既存オブジェクトの列定義/ビューとの相違を照合・修正せず、既存オブジェクトを `skipped-exists` とする。Index は同じ実行で作成したフィールドにしか適用されない。既存の対象リストがある場合、この計画だけでスキーマの一致や修復を保証できない。
- `tools/backup/export_lists_dryrun.py` はローカルの `provisioning/sample` CSVを読むドライランであり、SharePointからのバックアップではない。現状のリポジトリに実サイトのリストをエクスポート/インポートする実装は確認できない。よって以下の実データ退避と復旧は、人が承認済みのSharePoint標準UIで実施する運用案であり、画面表示名・機能可否は実機確認が必要。確認できなければ適用停止とする。
- `docs/verify/SANDBOX_VERIFICATION_PLAN.md` のバックアップ節にCSV/テンプレート保存のクリック手順はあるが、`docs/ops/BACKUP_STRATEGY.md` はそれを未採用の選択肢とし、画面操作を「想定」、エクスポートはPO手動と記載する。テンプレート保存の可否や再適用方法も保証されない。CSVは列型/lookup/添付ファイルを完全に保全しないため、スキーマ復元の代替ではない。
- 2026-12-02にAfterServiceを対象とした読み取り専用のUI監査証跡が `evidence/sharepoint-schema-audit-20261202.md` に存在する。この証跡はAfterServiceの一部項目だけを記録したもので、対象7リスト全体や他リストの監査完了を示さない。証跡にない値や未確認事項を補完・推定せず、現状スキーマ全体を確認済みと扱わない。

## 3. 対象スキーマの参照

正とするローカル設計定義は `provisioning/schema/lists.json`。対象7リストの定義数とLookup先は次の通り。列名/型/必須/一意/index/選択肢/ビューの完全な期待値はこのJSONを直接参照し、ここへ転記した一覧を別の正本にしない。

| Internal name | 表示名 | 列数 | ビュー数 | Lookup先 (internalName.field) |
|---|---|---:|---:|---|
| Opportunities | 商談 | 22 | 4 | CustomersV1.CustomerId, WorkHistory.WorkId, Properties.PropertyId |
| Properties | 物件 | 12 | 1 | CustomersV1.CustomerId |
| WorkHistory | 工事履歴 | 29 | 2 | CustomersV1.CustomerId, Properties.PropertyId, Opportunities.OpportunityId |
| AfterService | アフター管理 | 19 | 3 | CustomersV1.CustomerId, Properties.PropertyId, WorkHistory.WorkId |
| ActivityLogs | 活動履歴 | 11 | 0 | CustomersV1.CustomerId, WorkHistory.WorkId |
| Vendors | 業者マスタ | 5 | 0 | なし |
| SubcontractAssignments | 協力業者割当 | 10 | 0 | Properties.PropertyId, WorkHistory.WorkId, Vendors.VendorId |

CustomersV1 は対象リストの指定に含まれないが複数Lookupの参照先である。現サイトに存在し、Lookup列の参照キーが解決可能かを確認する。新規作成/変更の要否があればこのランブックの範囲外として停止し、別途承認する。ローカル定義の列数は実サイトの実測件数ではない。現行provisionerの全体計画にはCustomersV1が含まれ得るため、7リスト限定の承認を全体計画に流用しない。

## 4. 適用前スナップショットとバックアップ

1. PO承認後、サイト所有者が正しい sandbox URL と各対象リストの存在を確認する。URL違い、対象不明、別サイトへのリダイレクト、実データ/個人情報の発見で停止する。
2. 各リストについて、実施日時、表示名/internal name、アイテム件数、列（表示名・内部名・型・必須・一意・index・選択肢・既定値）、Lookup先/参照列、ビュー名/表示列/フィルター/ソート/上限、リストURL/GUIDをサイト所有者が記録する。GUIDや設定をUIから確認できない場合は「未確認」と記録し、推定しない。
3. POが承認した方法で、合成データだけを含む対象リストのアイテムバックアップを取得し、復元に使える場所に保存する。現行ドキュメント上で確実な実サイトエクスポート手順は確立していない。UIでCSV/Excel出力が利用でき、POが保存を承認した場合のみ人が実施する。列欠落、lookup値の変換、添付ファイル、型情報の欠落がないか可能な範囲で記録する。取得不可/不完全ならデータ変更を伴う適用は開始しない。
4. バックアップファイル名、対象リスト、取得時刻、件数、列ヘッダー、保管場所、取得者、保管先アクセス範囲を記録し、対象件数/列と照合する。ファイル自体に実データが混入していないことも人が確認する。ここでは実データの読み出し・保存は実施しない。
5. アイテム変更ではないスキーマ適用であっても、設定の復旧元が `provisioning/schema/lists.json` と適用前記録だけで十分かをPOが判断する。CSVやSharePointのごみ箱から列/ビュー定義を戻せるとは扱わない。

## 5. 将来の段階設計・手動レビュー用チェックリスト

以下の表は依存関係を人が将来レビューするための設計案であり、現在実行可能な段階や適用手順ではない。現行の `provision.py` は `CustomersV1` を含む全schemaの計画を作り、executorにもstage/list filterがないため、この表に対応する7リスト限定のsubset planを生成・実行できない。

| 将来の設計段階 | 対象 | 手動で確認する依存/完了条件 |
|---|---|---|
| A | Opportunities, Properties | Properties を先に確認。Opportunities の顧客・工事・物件Lookup先が解決できること。 |
| B | WorkHistory | 顧客・物件・商談の参照先を確認。Opportunity→WorkHistory の相互依存が解決するかレビューし、解決できなければ停止する。 |
| C | Vendors, SubcontractAssignments | Vendors を先に確認し、Assignment の物件・工事・業者Lookup先が存在すること。 |
| D | AfterService, ActivityLogs | 顧客・物件・工事のLookup先を確認する。 |

**実適用禁止:** stage-scoped plan生成とstage/list filter付きexecutorが実装され、その生成planが対象7リストのみを示すことを確認できるまで、provisionerを使った実適用を行わない。全体planやdry-runの出力を段階ごとに読み替えたり、手作業でsubset planとみなしたりしない。新機能が追加された場合も、planに7リスト以外（例: `CustomersV1`）が含まれる、依存が解決しない、または予期しないactionがあるときは実行を停止する。未実装actionやsubset planの作り方を推測してはならない。

この設計案の段階でPOまたは指定サイト所有者が依存とレビュー条件を確認することはできるが、それはprovisioner実行承認ではない。実適用を再検討する際は、`docs/impl/PROVISIONING_RUNBOOK.md` の承認ref・許可サイト等の条件に加え、上記のstage-scoped plan/executor条件が満たされたことを確認する。管理者同意や新規Secretsが要求された場合は中断し、管理者へ別途エスカレーションする。`allowed_sites.txt` の編集、認証設定などは本書で行わない。
## 6. 適用後検証と記録

将来stage-scoped plan/executorが実装された後に限り、各承認済み段階の完了ごとに、同じ担当者が適用前記録と比較して次を確認・記録する。現時点では段階実適用を行わず、未確認項目をPASSにしない。

- **件数:** 7リスト各々のアイテム数が前後で同じであること（新規の合成テストデータを別途PO承認した場合は、その予定数との差分を明示）。スキーマ専用適用で予期しない件数差があれば停止。
- **リスト同一性:** 表示名、URL、GUIDが前後一致。異なれば停止。Lists本体の削除・再作成は禁止。
- **列:** `lists.json` と照合し、内部名・表示名・型・必須・一意・index・選択肢・既定値を比較。既存列の差異があっても provisioner が修正しないことに留意し、差異はそのまま記録して停止判断を仰ぐ。
- **Lookup:** Lookup列がJSON記載の対象リスト・キー列を参照し、既存の合成テストレコードで表示/値が一致すること。参照先が見つからない、無効な参照、文字列IDとの不一致があれば停止する。テスト用レコードの作成・変更はこの検証の前提に含めず、別途PO承認が必要。
- **ビュー:** 名前、表示列、フィルター、ソート、グループ、行上限を `lists.json` と比較。既存ビューの上書き/修正はprovisionerの機能として確認されていないため、自動修正しない。実際の行結果は合成データだけで評価する。
- **変更ログ:** `provision-changelog-*.jsonl` の各操作をレビュー。予定外・失敗・未完了があれば停止。ログや記録に個人情報、トークン、秘密値を含めない。

スキーマ計画が `skipped-exists` を返してもスキーマ一致の証明にはならない。全項目を照合した担当者、日時、結果、差異、証跡参照を `docs/verify/blank_results.json` 等の既存承認済み記録先またはIssueに残す。証跡保存先へのデータ配置はPO承認を得る。

## 7. 失敗時停止・復旧

次のいずれかで適用・再試行を停止し、POとサイト所有者へ報告する: サイトURL/リスト同一性不一致、実データの検出、件数予期差、バックアップ未取得/復元性不明、Lookup未解決、列/ビュー差異、変更ログに予定外操作、タイムアウト/接続断後の成否不明、権限拡大/外部共有/Admin Consent要求。処理の成否が不明なとき、再実行による重複・追加変更を避け、まずログと現況を人が確認する。

- **アイテム誤削除:** `docs/verify/SANDBOX_VERIFICATION_PLAN.md` はサイトごみ箱から復元する手順を記載する。対象アイテムを一件ずつ照合して、PO/サイト所有者が復元し、元リスト・ID・値を確認する。実UI/保持期間が未確認なら機能を保証しない。`docs/ops/BACKUP_STRATEGY.md` は保持期間をテナント実機で確認するよう求める。
- **誤更新:** アイテムのバージョン履歴が有効で、目的の版が残っていることを人が確認してから、所有者が個別に復元する。版履歴で列/ビュー定義を戻せるとはみなさない。
- **一括/シード失敗:** 既存計画に `RunId` 列はなく、現在のスキーマではバッチ単位の安全な抽出を保証しない。ローカル作成キー一覧/監査ログを根拠にした個別削除案は既存計画に書かれているが、必要なローダー/ログが現行ツリーで確認できず、この文書だけでは実行可能と確認できない。POが対象アイテム・削除操作・復旧元を確認し、別途承認するまで削除しない。
- **列/ビュー/リスト構造の誤変更:** CSV/アイテム版履歴で構造復元できる根拠はない。Lists削除・再作成は禁止。追加専用provisionerの自動rollbackもない。変更ログと事前記録をもとにサイト所有者/POが個別に復旧案を決定し、承認を得るまで追加操作を行わない。
- **リスト削除/サイト削除:** 実行しない。もし起きた場合は再作成で隠さず、直ちにサイト所有者/POへ連絡し、承認済みのMicrosoft 365管理者復旧手順に委ねる。管理者復旧可否・申請先は現行資料で未確認。

## 8. 既存文書との相違・未解決事項

1. `SANDBOX_VERIFICATION_PLAN.md` はCSVエクスポートとリストテンプレート保存を実施手順の形で記す一方、`BACKUP_STRATEGY.md` はCSVを未採用の選択肢、画面操作を未確認の想定とし、ローカルdry-runは実バックアップの代替ではないと明記する。本書では人による承認済みエクスポートの確認ゲートに留めた。
2. 既存検証計画のV22はごみ箱復元を検証する想定だが、同文書の検証例に削除操作が含まれる。リスト本体削除禁止は明確だが、合成テストアイテム削除の事前承認境界は文書間で明確でない。復元試験用アイテムの削除はPOの個別承認なしに行わない。
3. Verification Planの中心はCustomersV1/Properties/WorkHistoryの3リストであり、本書対象7リストの実機検証・バックアップ/復旧実績を示さない。
4. `evidence/sharepoint-schema-audit-20261202.md` は2026-12-02実施のAfterService限定の読み取り専用監査記録である。AfterServiceのUI列一覧に `RelatedWork` (Lookup → `WorkHistory.WorkId`) と `AssignedToPerson` (User) が見当たらず、`Status` の選択肢は設計定義と一致した。リストGUIDは `6d279634-c169-4acd-9e54-212dd861bd5a`。これはAfterServiceの部分監査であり、他リストの監査完了を意味しない。
5. `Category`、`Priority`、`WarrantyType`、`IsBillable` のchoice値、その他Lookup列の参照先、リスト件数は今回未確認。ユーザーデータは記録していない。CSV/Excel exportのUI可否、完全なデータ復元、添付ファイル、lookup ID保持、テンプレートの再適用、保持期間、バージョン設定、サイト復元担当、認証/リダイレクト動作も実機未確認。
6. `provisioning/schema/lists.json` は設計SSOTであり、対象7リストの現行実サイト状態との一致は未確認。現行 `provision.py` は `CustomersV1` を含む全schemaの計画を作成し、executorにstage/list filterがないため、本書の段階表どおりの7リストsubset plan/実行はできない。stage-scoped plan/executorが実装され、出力planが7リストだけを示すまでprovisionerによる実適用は禁止する。列/ビュー差分の自動修復、トランザクションrollback、7リスト向け実データbackup/restore機能は資料から確認できない。

これらが解消されるまで、本書は段階適用の準備・レビュー用であり、実適用の成功や復元可能性を保証しない。
