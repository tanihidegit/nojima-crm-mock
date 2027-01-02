# Item305: 2027-01-05 Flow09/10 再開レビュー資料

2027-01-02 JST 作成。**現在の結論は NO-GO / 両フロー停止維持**。Item305 e5275 のPO決定「両方を今すぐ停止」を上書きしない。本PRはコード・オフライン検証・再開案だけで、インポート、公開、ON、データ更新、接続/権限変更、マージを実施していない。既存の移行/インポート手順書より本書の停止ゲートを優先する。

## 監査と証拠の限界

基準 main は `feef5e62e6d5a0639ca0c0c1c128ccdbc5fb26df`（PR #374）。そのCIは [success](https://github.com/tanihidegit/nojima-crm-mock/actions/runs/53224519442)。GitHub PR #305 は別件であり、ここでいうItem305はOrcaの運用Item。関連実装はPR #340 / #360 / #365 / #373。

認証済み既存Chromeの公式画面/SharePoint REST GETと、既存認証の `pac env fetch` を使用。Cookie/token抽出、XHR横取り、ブラウザ強制終了は実施していない。生のエクスポート・版履歴・定義・transcriptはリポジトリ外の承認済みchat-scratchに置き、ここには集計のみ記す。

| 2027-01-02 10:58 JST以降の読取結果 | 根拠/限界 |
|---|---|
| Properties 1,027件、ID一意1,027件 | GUID `274d16a4-25c7-426c-9df6-236f291cb48e`。独立 `ItemCount=1027` と全件GETを照合、ページ継続なし |
| 有効CompletionDate 963件、全件分類一致 | PR #340のJST暦年差。独立監査実装と既存migration planner/Flow10参照モデルの両方で差分0 |
| CompletionDate欠損64件、BuiltAgeBandも空欄64件 | BuiltYearから推測しない。欠損の扱いはPOが受容/決定する必要あり |
| 分布 | `10年点検`295 / `20年点検`324 / `20年以上`342 / `2年点検`2 / 空欄64。その他現行選択肢0 |
| 旧4値0、未知値0、不正/未来日0、保護値0 | 旧4値0だけを移行完了や再開承認の証拠にはしない |
| 1/5への同一snapshot投影も差分0 | 将来の現況保証ではない。1/5当日に再取得が必要 |
| 1/2更新691件 | 過去の旧値689+日付あり空欄2と件数は整合するが、変更前後全行・実行者・Run ID・適用ログがないため移行実績691件とは断定しない |
| Flow09/10ともUIオフ、Dataverse Draft | 保存定義は両方 `dryRun=false` / `allowLegacyValueMigration=false`、10は上限50。停止中でも保存定義は書込可能な値なので無条件ON禁止 |
| Flow09実行履歴なし、Flow10成功1件表示 | 直前監査e5281のFlow10はdryRun=true、更新0。今回表示も1件、08:17開始・15分56秒。UI実行名 `08584027614327390320614886254CU46`。別識別子との対応は運用証跡で保持し推測しない |
| Flow09/10 Checker エラー0、警告1 | 「このフローはオフです」「オンにするまでトリガーされません。」。Checker合格は実行経路やデータ更新安全性の実証ではない |
| 保存定義の実差分 | 両方PatchItemに `City` / `Customer` / `CustomerCode` / `PropertyId` の追加送信あり。再読取後競合の原子的保護なし。10の実行単位concurrencyなし |

Properties全件snapshot SHA-256: `1c025914f5d5fa96adfafdd4c1b8667fe98f1aad2a39e4795b797c531accdfe1`。`LastItemModifiedDate=2027-01-02T01:12:51Z`。現在のsnapshotは過去の移行前バックアップにはならない。

### item37の履歴調査

リストは版履歴有効・保持上限50。対象既存行の直近5版を読取り、533.0（2026-12-24）で旧値、534.0（2027-01-02 00:38:31、サービス返却時刻）で現行分類へ変更、535.0（01:12:51）で分類を保持したままPropertyNotesが空欄からE2Eテストマーカーになったことを確認した。旧worker transcriptのMERGE成功時刻と一致する。535.0と534.0のNotes差分により直前値が空欄だったことは確認できたが、**個別の復元承認は未確認のため変更していない**。生の版履歴と原文はrepo外。1行の履歴から全691件の変更内容や実行者を外挿しない。

Flow09が無履歴だった理由も断定しない。旧workerは既に分類一致の行をNotes変更で触っており、差分トリガー条件が成立しなければ実行されない設計なので、この操作は分類変更のE2E成功証拠にならない。既存行を再びテストに使わない。

## 修正パッケージ

`dist/flows/NojimaBuiltAgeBandRemediation_1_0_0_3.zip` / unmanaged `NojimaBuiltAgeBandRemediation` v1.0.0.3。

SHA-256: `4cd2b618368c1504fd0bff2fe8556b0d09e23fca138cbbf3c65b0bb00eae323f`。

- 両方Draft/Off、`dryRun=true`、legacy移行false、10上限50、既存sandboxバインドと8区分SSOTを維持。
- PatchItemをSharePoint `HttpRequest`のPOST/MERGEへ置換。bodyはBuiltAgeBandだけ。必要列を同時送信して検証を回避しない。
- 最新GetItemの`@odata.etag`をIF-MATCHに指定し、空/ワイルドカードETagを拒否。Modified一致は追加のイベント鮮度検査として維持。再読取後の競合もサーバーで拒否する。
- 書込retryはnone。412/429/503/timeout等を自動再送しない。応答不明時は独立readbackが先。読み取りの有界retryは維持。
- Flow10はループ内直列に加え、トリガー/実行単位も`concurrency.runs=1`。
- Flow09の安全ゲート拒否時は`Compose_Sync_Skip_Summary`で`action=SKIP`・固定`reason`・`dryRun`だけを記録。`MISSING_ETAG`（null/空文字）、`INVALID_ETAG`（非文字列/空白のみ/ワイルドカード）、`DRY_RUN`、`OTHER_SAFETY_GATE`を区別する。複数条件が重なる場合ETag診断を優先し、レコードID/値/ETag原文は含めない。GetItemが有効ETagを返さない場合はno-op成功を稼働成功と見なさず停止。

旧v1.0.0.1と初回レビュー版v1.0.0.2は非推奨・配備禁止として無変更で保持。今回の内容は同version差し替えを避けてv1.0.0.3とした。[配備対象一覧](../../dist/flows/BUILT_AGE_BAND_DEPLOYMENT.md)と`--verify-deployment`で最新の1ファイルだけを選ぶ。ファイル名/内部version/現在のソース全パーツ一致を確認し、旧ZIP改名や同version別内容も拒否する。

[MicrosoftのREST仕様](https://learn.microsoft.com/en-us/sharepoint/dev/sp-add-ins/working-with-lists-and-list-items-with-rest)のMERGE/IF-MATCHを使用。[SharePointコネクタ仕様](https://learn.microsoft.com/en-us/connectors/sharepoint/#send-an-http-request-to-sharepoint)に合わせbodyはJSON文字列を返すWDL式で渡す。実機でのGetItem ETag形式、HttpRequest接続互換性、保存/公開、実行時応答は未検証。オフライン検証のみで利用可能とは判定しない。

solution component IDと実行時IDを取り違えない。

| Flow | solution workflowid（固定） | 実行時Flow ID（今回UI照合） |
|---|---|---|
| 09 | `a7c1d2e3-0901-4b5a-9c11-6f0a5d3e0901` | `9358040f-e4b8-b478-e3c7-1d4cd00982fd` |
| 10 | `a7c1d2e3-1001-4b5a-9c11-6f0a5d3e1001` | `0c1bb706-161a-9313-eb91-f4dc431f861a` |

既存solutionは存在する。削除/別名コピー/二重importは行わず、承認後に管理者が同一solutionの更新として対応関係を照合する。Default環境を分離Sandboxと見なさない。運用先URLにsandboxという文字があっても本番利用開始の承認を代替しない。

## 1/5の操作順（未承認の実行計画）

| 順 | 担当と具体的操作 | 成功条件 / 停止点 |
|---|---|---|
| 0 | POが本PRの独立HIGHレビュー結果・HEAD/CI/ZIP SHA、暦年差ルール、欠損64件保持、変更前バックアップ欠落の処置、item37個別復元の要否、担当管理者/停止責任者/時刻帯を記録 | 一つでも未決なら両方Offで終了。一般の「修正続行」はONや実データ更新の承認にしない |
| 1 | 管理者がDefault環境ID、site/list、既存solution/Flow ID、既存接続所有者/Connectedを読取照合。旧3本もIDでOff確認 | 接続/権限変更が必要なら停止し別承認。旧3本の直前記録だけで当日の停止を代替しない |
| 2 | 全件の最小列＋Modified/ETag・Flow定義/実行履歴を日付別のrepo外ディレクトリへexport。独立ItemCount・一意ID数・nextLinkを確認 | 取得前後のModified/件数差、欠落ページ、重複ID、unknown、予定外差分があれば停止。現在の行を過去状態に戻す用途にしない |
| 3 | 下記読取専用監査を同じsnapshotで2回。別担当が既存plannerと照合 | 現snapshotなら全1027・一致963・欠損64・planned0。1/5に件数が変われば新manifestを確認し古い1027に合わせない。691件を再移行しない |
| 4 | **別途import/公開手順承認後のみ**管理者がv1.0.0.3を既存solutionへOffのまま更新。公開による自動ONの有無を事前確認 | Off/dryRun=true/legacy=false/cap50・単一列MERGE・接続先を保存後再読取。状態を保証できなければ実行しない |
| 5 | **合成レコード作成とテスト時のONを明示承認後のみ**、隔離した合成専用データで09差分/保護/欠損/未来日/冪等・競合/ETag欠損を検証。10もdry-runを単発検証 | 承認された合成行だけ。正常は期待1回、再保存は追加更新0、保護/欠損/未来日0書込。GetItemの実ETagとMERGEの単一列bodyを確認。既存item37を使わない |
| 6 | dryRun=falseへの切替・書込pilotの対象IDs/件数/他Flow副作用をPOが個別承認した場合だけ、両方Offで定義を変更して再読取 | 現在planned0なので実物件のbulk migration/pilotは不要。書込経路は合成専用行で1件、独立readbackと他列不変を確認。承認不明なら停止 |
| 7 | 管理者がFlow09のみ公開/ONの承認を確認し実施、少なくとも2poll（30分）監視。Flow10は引き続きOff | 過剰実行、自己再起動、予期しない書込、通知失敗、下流06等の連鎖があれば09/10 Offと履歴保全 |
| 8 | Flow10の公開/ONを別に承認。年次scheduleの次回時刻/タイムゾーンと過去startTimeの挙動を管理者が確認し、予定外即時起動を防ぐ | 手動再実行は別操作。単発dry-run summaryと独立全件監査が0差分であること。予定が不明なら10 Off維持。1/5に年次runが自動で来るとは仮定しない |
| 9 | 最終状態/定義/接続/Run ID/summary・全件監査を保存しPOがGO記録 | 10のplanned/updated/capReached/concurrentSkip各0、unknown0、保護/欠損期待どおり、unexpected他列変更0。テスト実行と本番稼働の証拠を分ける |

### 読取監査の再現

ブラウザ公式REST GETは最小列 `Id,CompletionDate,BuiltAgeBand,Modified` を選ぶ。`$top=5000`が全件取得保証ではないのでItemCount/nextLinkを必ず照合。ネイティブChromeでは`$format=json`でもAtom XMLが返ったため、ツールはJSON/CSV/Atom XMLを受け付ける。rawはrepo外。

```powershell
python -X utf8 tools/migration/builtageband_audit.py --input <repo外のexport.xml> --expected-count <独立ItemCount> --as-of 2027-01-05 --out <repo外の新規report.json>
python -X utf8 tools/powerapps/built_age_band_sync.py
python -X utf8 tools/powerapps/built_age_band_package.py --verify-deployment dist/flows/NojimaBuiltAgeBandRemediation_1_0_0_3.zip
python -I tools/ci/run_all_tests.py
```

監査exit 0は分類整合、2は不一致/unknown/旧値残存/不正日/未来日/日付欠損なのに値あり、1は入力/完全性エラー。`classification_issues`に原因別件数を出し、日付欠損かつ空欄64件は従来どおり許容する。この厳格化は保護値を含む実データを変更する指示ではない。0でも再開承認・過去の移行証跡・バックアップを証明しない。出力は集計とsource SHAのみ、既存出力を上書きしない。レコード別ログや個人データをrepoに追加しない。

## 停止と復旧

判断不能・競合・ETag欠損・412・応答不明・上限到達・planned差分・unknown・他列変化・失敗通知/権限問題で停止。Flow10の412は成功更新にもconcurrentSkipにも数えず実行失敗になるため、summaryが無い/実行Failedも停止条件であり、数値0だけを成功としない。Foreach内の1件失敗が残り全件の処理停止を保証するとは仮定しない。権限保有者が両FlowをOffにし、進行中runの終了/取消と後続書込停止を確認する。

再読取後の値・版・Run IDを保全し、曖昧な書込を再試行しない。復旧対象と直前値が証拠で特定でき、POが個別承認した場合だけ現在ETagを照合し対象列のみ復元。全件の過去バックアップや復元台帳は確認できていないため、691件一括ロールバック案は提示しない。旧3本再ONも別承認。

**残承認:** 独立HIGHレビュー、本PR/パッケージ採用、算定/欠損/過去証跡不足の処置、item37個別処置、import/公開、合成作成/テストON、write-pathテスト、Flow09 ON、Flow10 ONとschedule。全て未取得として扱う。本書を読んだことやCI成功は承認ではない。

## オフライン検証証跡

- Flow参照/静的/変異テスト37件、package24件、全件監査13件がPASS。初回レビューMINORの再現（旧値/自動算定値と欠損/不正/未来日の組合せ）、欠損空欄64件の維持、ETagスキップ可視化と個人情報非出力、旧ZIP/改名/同version別内容の配備拒否を回帰テストに含む。
- `python -I tools/ci/run_all_tests.py`: `72/77 suites passed, 4 with skips, 0 known-fail (xfail), 0 failed`。skipは未検証として残し、実機検証の代替にしない。
- 最終ZIPは.NET `System.IO.Packaging`で4パーツ読取可、PAC公式CLIでunpack→pack→再verify成功。import/実行は未実施。
- 生のaudit/版履歴/保存定義はrepo外。Gitに含めるのは合成テスト、コード、package、集計と操作計画だけ。
