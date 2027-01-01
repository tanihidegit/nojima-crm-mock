# Flow 11　進行中物件の着工日・完成引渡日連動

Item #294 案Bの検証用定義。対象は `nojima-crm-sandbox` の `Lists/List1`（進行中物件、WorkHistory）。**未配備、初期 Off、合成データ限定**。このPRにはソリューションZIP、テナントへの適用、既存データ補正を含めない。配備と書き込みテストは独立レビューと別途承認の後に管理者が行う。

- [Flow 11 定義](../notifications/flows/flow11_work_status_date_sync.json)
- [検証環境の接続・パラメータ対応](../notifications/flows/work_status_date_sync_sandbox.binding.json)
- [工事進捗の運用](workhistory_runbook.md)と[商談からの起票](opportunity_to_work_transition.md)

## 何が変わるか

旧フロー「工事履歴_引き渡し時_完了日自動設定」は旧表示名「工事履歴」でリストを検索しており、改名後の更新が 404 になる。Flow 11 はこれを置き換える。**旧・新を同時に動かさない**。成約時の作成は既存の「商談→工事 自動作成（OPP2WORK）」だけが行い、初期値は `デザイナー打合せ開始`。Flow 11 は新規工事を作成しない。

作成・更新イベントの現在値から次の順で一つだけ実行する。日付は**実績専用**。予定日を入れると未来日でも進む。既存の予定日、過去取込の推定日、日付欠損が残る行は先に照合し、対象に含めない。列の変更履歴を条件にしないため、他列を編集した際にも日付との不一致があれば対象になる。

| 入力と現在の工程 | 変更する項目 |
|---|---|
| 完成引渡日あり、引き渡し以外 | `WorkStatus` を `引き渡し` にする。着工日もある場合はこちらを優先 |
| 引き渡し、完成引渡日空 | `CompletedOn` に日本時間の当日を記録。REST では `yyyy-MM-ddT00:00:00Z` で送信 |
| 完成引渡日空、着工日あり、デザイナー打合せ開始・図面確定・建築確認申請許可済み・デザイナー打合せ完了・発注会完了 | `WorkStatus` を `着工` にする |
| その他 | 更新しない。着工・上棟・大工完了・引き渡しから着工へ戻さない |

`stamp` の場合、`Effective_date` が実行時刻を日本時間に変換して暦日を決め、`Changed_field` が `T00:00:00Z` を付ける。SharePoint REST の `Edm.DateTime` 用に ISO 8601 の UTC 日時で送る。例えば UTC の `2026-12-31T15:01:00Z` に実行した場合、送信値は `2027-01-01T00:00:00Z`（日本時間 2027年1月1日 09時）となる。これは引渡日の記録で、実際の引渡時刻を表さない。

中間工程は手動で移動する。過去の引渡しは先に正しい日付を入力する。引き渡しのまま完成引渡日を消すと当日が再設定される。前段階に戻す必要があれば日付も含めて担当者が訂正方針を確認する。売上計上日、竣工年度（計算列）、物件の竣工年月日は書き換えない。

## 配備前の確認

1. 旧フロー定義・オンオフ状態・接続参照・実行履歴、対象列・ビュー・書式を退避する。旧フローを停止して処理中の実行がないことを確認する。既存 OPP2WORK は複製しない。Flow 08 等の下流によるアフター二重起票がないように、検証行を対象外とするか承認された手順で一時停止する。
2. [正本](../../provisioning/schema/lists.json)と実機の9選択肢・順序、内部名、日付型、サイトの日本時間設定を照合する。既存列を作り直さない。トリガーと GetItem が ID・Title・Source・WorkStatus・StartDate・CompletedOn を列制限なしで返すこと、Choice の Value と両方の `@odata.etag` を確認する。欠落・不一致なら有効化を中止する。
3. [生成済みビュー](../../provisioning/views/views.json)と実機の ViewQuery を照合する。既存列・ビューは通常のプロビジョニングでスキップされ、生成定義の変更だけでは実機に反映されない。進捗管理ボードの Item #297 は Kanban 用に CAML の GroupBy を含めず、Where（8つの進行中 WorkStatus 値 OR CompletedOn >= Today-730）と OrderBy（StartDate 昇順）でカードを返す。引渡しは CompletedOn が設定済みかつ今日から730日以内の行だけ表示する（空日付と731日前以前は除外）。読み取り専用の RenderListDataAsStream では GroupBy 付きクエリが折りたたみ済み4グループだけを返し、同じ Where+OrderBy で GroupBy なしなら期待どおり42カード（完成日あり引渡し31件＋進行中11件）を返した。実機ViewQueryを更新する場合は、PRマージ後にPOの別途明示承認を得てから、[ボードビュー適用手順](../dashboard/SP_BOARD_VIEW_APPLY_PROCEDURE_PO_APPROVAL.md)の2-Aに従い対象ビューIDと既存ViewQuery/ETagを退避し、対象ViewQueryだけを更新・再読込検証する。PR未マージまたは承認前に実機変更しない。「進行中の工事」は未引渡8値のみ。古い完成引渡日のある開始行の表示検証は **Flow 11 停止中** に行う。
4. 管理者が検証用ソリューションで SharePoint 標準接続参照だけを割り当て、binding の `environmentVariables` と同じ型で定義パラメータをバインドする。JSON は参照定義であり、環境変数への接続はパッケージ化時に行う。保存・検証後に Off でインポートし、再エクスポートで値と動作定義を比較する。サイトURLは `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`、リストGUIDは `37f87192-e9ee-43cc-9260-83211c84a63e` に固定し、別サイト・別GUIDはトリガーで拒否する。
5. `dryRun=true`、`syntheticOnly=true`、`suspended=false` を確認する。パラメータの切替は停止中に行い、反映値を再確認する。実データ対象への拡張はこの手順の範囲外。接続の権限変更や外部サービスへの送信は不要。

## 検証と停止条件

1. ローカルで以下を実行する。ビューの正本入力はこのブランチでは fixture spec を使う。

   ```sh
   python -I tools/contract/contract.py --check
   python -I tools/views_gen/generate.py --spec-dir tools/views_gen/fixtures/spec --check
   python -I tools/powerapps/tests/test_work_status_date_sync.py
   python -I tools/ci/run_all_tests.py
   ```

2. 承認された時間帯に検証用フローをオンにし、Title が `[WORK-SYNC-TEST]` で始まる合成工事だけで表の全ケースを確認する。実行間隔5分、同時実行数1。各回 GetItem で再読し、ID・ETag がトリガーと同一で、最新値も更新対象の場合だけ Plan と Changed_field が出る。dryRun では MERGE が実行されず、バージョンが変わらないことを確認する。対象外タイトル・廃棄・未知工程・両日空の開始行は起動しない。
3. 書き込み承認後に停止して `dryRun=false` のみ切り替え、合成行で再検証する。更新は SharePoint コネクタの「SharePoint に HTTP 要求を送信します」で `_api/web/lists(guid'<GUID>')/items(<ID>)` へ POST + MERGE。GetItem の ETag を IF-MATCH に指定し、対象1列だけを送る。手動で上棟・大工完了にした行に着工日を追加しても戻らず、完成引渡日は上書きされず、JST の午前0時前後で送信値が当日の `T00:00:00Z` 形式になり、HTTP 400 が発生せず保存後の表示日も一致することを確認する。2回以上のポーリング後も追加更新ゼロを確認する。
4. イベント後の編集で ETag が変われば更新を見送る。再読後に競合すると 412 で失敗し、自動再送しない。404・412・429・日付変換失敗・想定外更新・連続再発火があれば停止する。対象ID・実行ID・変更列・時刻・応答コードを記録し、権限・GUID・最新値・実行履歴を照合する。IF-MATCH にワイルドカードを使わない。
5. 検証後は Off、dryRun 有効に戻す。異常時は前後の版を比較し、検証による対象列の差分だけを、後続編集がない場合に限り承認の上で復旧する。旧404フローは停止のまま維持し、修正確認まで担当者が実日付を記録する。

## 一括移行時

移行開始前に Flow 11 を Off にし、実行中・待機中の処理がゼロになったことを確認する。再開前に `suspended=true` を反映し、書き込みなしで移行イベントが処理対象に残らないことを検証する。停止中の変更が再取得される可能性を考慮し、`dryRun=true` のまま抑止を解除して履歴を確認する。移行行の候補、日付の推定値や予定日、過去の引き渡しで完成引渡日が空の行が残る場合は書き込みを再開しない。検証済み設定への復帰は別承認後に行う。
