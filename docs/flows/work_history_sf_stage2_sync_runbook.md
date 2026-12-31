# Salesforce 物件情報の同期と重複整理（第2弾）

対象は `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` のみ。今回の PR はツールと手順のレビュー用。**書き込みには、以下の dry-run で確定した計画に対する別途の PO 承認が必要。** 操作担当者と確認者を決める。作業中にエラーや不明な応答が出たらフローを止めたまま §6 へ進む。

## 1. 変更を凍結して全件を取得する

1. Power Automate で環境と各フローの ID を照合し、現在の設定・接続・稼働状態・時刻を記録する。管理者が次の **4本すべてを Off** にし、画面を再読して確認する。各実行履歴で実行中と待機中がともにゼロになるまで待つ。対象が未配備ならその証跡を残す。
   - **Flow 11** が On のままでは、引き渡し行の空の `CompletedOn` に当日日付が自動打刻される危険がある。
   - **OPP2WORK（商談→工事 自動作成）** は商談の再編集による重複起票や Lookup の巻き戻しを防ぐため停止する。
   - 旧404フロー（工事履歴の引き渡し時に完了日を設定する旧処理）は停止を維持する。
   - Flow 08 は引き渡し起点の二重起票・下流処理を防ぐため停止する。
2. 5リストの並行編集、取込、他の自動処理を検証完了まで止める。NTFS ロックは同じパスを使うツール同士の排他であり、他の編集者は止められない。参照検査とごみ箱移動は別リクエスト。書き込み凍結を維持できなければ実行しない。
3. Windows の固定 NTFS 上に操作担当者専用の作業フォルダーとロック用フォルダーを用意する。入力、判断、承認、出力はすべてリポジトリ外の絶対パスを使う。リンク、ジャンクション、UNC、相対パス、親への遡及は不可。出力は毎回別の空または未作成のフォルダーにする。`plan.json` とバックアップには顧客情報が含まれ得る。ログも含めて Git、PR、チャットに添付しない。
4. 同一時点の全件を取得する。ページを最後までたどり、リストの件数と一致することを確認する。ビューの絞り込み・手作業での重複除外は不可。全件可視の権限が必要。UTF-8（BOM 可）、空値は空セルまたは JSON の null とする。

| 引数 | 形式と必須列 |
|---|---|
| `--sf-csv` | Salesforce の CSV。物件情報: ID、物件情報: 物件情報名、商談名、施工ステータス、削除フラグ、契約金額[税抜]、完成年月日(デイレクター記載)、築年月日、物件情報: 最終更新日。日付は yyyy/MM/dd。対象の削除フラグは 0 |
| `--work-history` | JSON 配列または CSV。Id, WorkId, Title, Source, WorkStatus, CustomerCode, CustomerLookupId, OpportunityCode, OpportunityLookupId, CompletedOn, Amount |
| `--opportunities` | JSON 配列または CSV。Id, OpportunityId, CustomerCode, WorkIdLookupId |
| `--customers` | JSON 配列または CSV。Id, CustomerId |
| `--lookups` | 下記の参照状況を収録した JSON。dry-run で参照ゼロを証明するために必要 |
| `--decisions` | §2 の PO 確認済み JSON |

SharePoint は内部列名の平坦な行を使う。Id は ID または id でもよい。Lookup の値は参照先の **SP 項目 ID**。REST の CustomerId、OpportunityId、WorkIdId、WorkId はそれぞれ該当する CustomerLookupId、OpportunityLookupId、WorkIdLookupId、WorkLookupId として読める。空の列も省略しない。

`lookups_meta.json` は次の構造にする。件数は取得した全行数に合わせる。例の ID と件数は架空。別の参照列・リストが見つかった場合は作業を止め、影響を再評価する。

```json
{
  "lookupsToList1": [
    {"listId":"a4717e2c-6ae4-4927-abcb-416e927bc396","field":"WorkId","itemCount":1},
    {"listId":"4f48832b-dc51-4714-80cd-8520c51c1f35","field":"WorkId","itemCount":1},
    {"listId":"d6990040-8a88-45c0-bca2-70cd01689970","field":"Work","itemCount":1}
  ],
  "actLogs":[{"Id":81,"WorkIdId":null}],
  "subAssign":[{"Id":91,"WorkId":null}]
}
```

## 2. 判断ファイルを作成する

次は書式を示す合成例。外部の突合表と全レコードの対応を人が確認し、**過去取込の着工全行と未引き渡しの Opportunity転記全行**を updates または pairs に割り当てる。氏名、住所、同じ顧客だけでの自動統合は行わない。

```json
{
  "updates": {
    "W90001":{"customer":"X1","sf_id":"TEST-A","status":"引き渡し","date":"completion"},
    "W90003":{"customer":"X3","sf_id":"TEST-B","status":"上棟","date":"blank"},
    "W90004":{"customer":"X3","sf_id":"TEST-C","status":"引き渡し","date":"blank"},
    "W90005":{"customer":"X5","sf_id":null,"status":"引き渡し","date":"unlisted"},
    "W90006":{"customer":"X6","sf_id":"TEST-D","status":"引き渡し","date":"built"},
    "W90007":{"customer":"X7","sf_id":"TEST-E","status":"引き渡し","date":"blank","supersedes":["TEST-OLD"]}
  },
  "creates":[{"sf_id":"TEST-F","customer":"X8","class":"通常"}],
  "pairs":[{"dup":"W90002","canonical":"W90001","opp":"TEST-OPP","dup_customer":"X2","canonical_customer":"X1","sf_id":"TEST-A"}],
  "protected":["W90004"]
}
```

- `customer` は CustomersV1.CustomerId、`opp` は Opportunities.OpportunityId、`dup` は転記行、`canonical` は残す過去取込行の WorkId。顧客コードが異なる場合も両方のコードと同一契約の根拠を PO が個別確認する。正行が着工なら同じ SF ID の更新を必ず含める。既引き渡しの正行は変更しない。別年の再契約は2件とも `protected` と `updates` に明記し、ペアに入れない。
- SF ID は大文字小文字を区別する。複数候補は ID を明示して決裁する。空でない商談名が NFKC・空白除去・大文字小文字の正規化後に重なる場合、選んだ最新の引き渡し行以外の ID 全件を `supersedes` に昇順で列挙する。最終更新日の同日・逆転は停止する。
- `completion` は SF 完成年月日、`built` は承認された過去取込1件のみ築年月日を使う。完成日がある場合はそちらを優先する。書込値は暦日を変えず `yyyy-MM-ddT00:00:00Z` とする。`blank` と SF 未掲載の `unlisted` は CompletedOn を送信しない。既存の完成日があれば停止する。
- Amount の補完は **既存の進行中10件**（図面確定・上棟・大工完了）だけ。空かつ SF 税抜金額が正の数値の場合に限る。既存の 0 を含む非空値、単一行の引き渡し、正行、新規作成には金額を書き込まない。数値の変換で精度が落ちる場合は停止する。
- 新規行は SF 物件情報名を Title に使い、WorkClass は明示した「通常」または「小口」、Source は「システム入力」、WorkStatus は「図面確定」。WorkId は全行の最大番号 + 1 を W と5桁で表す。既存の同タイトル・同顧客、直前の採番変動があれば停止。再実行で重ねて作成しない。

## 3. オフライン dry-run と PO 承認

リポジトリのルートから PowerShell で実行する。認証・ネットワークは不要。

```powershell
$dir = 'C:\CRM-Private\stage2'
$inputs = @(
  '--sf-csv', "$dir\report.csv", '--work-history', "$dir\list1.json",
  '--opportunities', "$dir\opportunities.json", '--customers', "$dir\customers_v1.json",
  '--lookups', "$dir\lookups_meta.json", '--decisions', "$dir\decisions.json"
)
python -m tools.crm_intake.work_history_sf_stage2_sync @inputs --dry-run --out-dir "$dir\dry"
if ($LASTEXITCODE -ne 0) { throw '計画を承認できません' }
Get-FileHash -Algorithm SHA256 -LiteralPath "$dir\dry\plan.json", "$dir\pin.json"
```

`pin.json` は §4 の形式で先に用意する。`plan.json` のバイト列の SHA-256 が `plan.sha256`、`summary.json` の plan_sha256 と一致することを確認する。計画には判断 JSON の正規化後のハッシュも入る。`plan.csv` は一覧用。正行・転記行・商談の現在値と SP ID は JSON で確認する。`skipped.csv` で対象外と変更不要を点検する。PO は判断内容、対象 ID、以下の件数、両ハッシュ、実施時間帯を承認記録に固定する。

| 順序 | 今回の想定と上限 | 確認点 |
|---|---:|---|
| UPDATE_WORK | 102 | 引き渡し92件（日付あり78、空14）、図面確定6、上棟3、大工完了1。空14件は日付なし8、複数候補の裁定1、未掲載5 |
| CREATE_WORK | 1 | 顧客 Lookup と新しい WorkId |
| REPOINT_OPP | 44 | 既引き渡し30組、着工からの是正14組。転記行の参照元が指定商談1件のみ |
| RECYCLE_WORK | 44 | 各組の転記行だけ。保護2件と正行は含まない |

想定と異なる件数、欠落、参照残存、曖昧な対応があれば停止する。データを修正したら空の別フォルダーへ dry-run し直し、再承認を受ける。上限は承認の代用にならない。

## 4. ライブ実行

サイト管理者が独立に取得した site GUID と web GUID で次の2か所を置き換え、UTF-8 の `pin.json` として保存する。サイト URL は `allowed_sites.txt` とコードの固定値の両方に一致すること。5リストは GUID、パス（順に List1、Opportunities、V1、ActivityLogs、SubcontractAssignments）、必須列、Lookup の参照先を再確認する。

```json
{
  "url":"https://nojimak.sharepoint.com/sites/nojima-crm-sandbox",
  "site_guid":"<site GUID>",
  "web_guid":"<web GUID>",
  "lists":{
    "WorkHistory":"37f87192-e9ee-43cc-9260-83211c84a63e",
    "Opportunities":"a4717e2c-6ae4-4927-abcb-416e927bc396",
    "CustomersV1":"8cd9e8da-66bb-4d41-b9dd-a24b3779c35a",
    "ActivityLogs":"4f48832b-dc51-4714-80cd-8520c51c1f35",
    "SubcontractAssignments":"d6990040-8a88-45c0-bca2-70cd01689970"
  }
}
```

CI での実行は禁止。承認済みの認証手順でプロセス環境に Graph 用 `CRM_GRAPH_TOKEN` と対象 SharePoint 用 `CRM_SHAREPOINT_TOKEN` を別々に供給する。後者は参照再読・ごみ箱移動用。トークンをコマンド、履歴、ファイルに残さない。全リストの読取と必要な更新・作成・ごみ箱移動だけを許可する。作業枠と有効期限に余裕を持つ。全担当者が他の staged apply と共通のロックパスを使う。4フローの Off と凍結を再確認する。`--flows-off` は担当者による確認を表し、フローを操作しない。

```powershell
$env:CRM_SANDBOX_LIVE = 'I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX'
$env:CRM_SANDBOX_LOCK_PATH = 'C:\CRM-Private\locks\sandbox.lock'
$approval = Read-Host '承認記録の参照 (PO-APPROVED:...)'
$planHash = Read-Host 'PO 承認済みの plan.json SHA-256'
$pinHash = Read-Host 'PO 承認済みの pin.json SHA-256'
$gates = @('--apply', '--flows-off', '--approval', $approval,
           '--expected-summary', "$dir\dry\summary.json", '--plan-sha256', $planHash,
           '--pin', "$dir\pin.json", '--pin-sha256', $pinHash)
try {
  python -m tools.crm_intake.work_history_sf_stage2_sync @inputs @gates --out-dir "$dir\apply"
  if ($LASTEXITCODE -ne 0) { throw '停止。再実行せず記録を照合してください' }
} finally {
  Remove-Item Env:CRM_GRAPH_TOKEN, Env:CRM_SHAREPOINT_TOKEN, Env:CRM_SANDBOX_LIVE -ErrorAction SilentlyContinue
}
```

ロック取得後にサーバー全件から再計画し、承認計画と比較する。書き込み前に `backup.json` へ正行を含む全対象の Graph 現在値・ETag と転記行の REST ETag を保存して fsync する。各操作は `results.jsonl` に PENDING と APPLIED をそれぞれ fsync する。更新直前に再読し、Graph の ETag は `@odata.etag` 優先で弱いタグもそのまま送る。

付け替え完了後、指定商談の参照先、3リストの旧 ID 参照ゼロ、転記行の Source と両 API の版を再確認する。ごみ箱移動は REST の ETag を If-Match に付けた `POST .../items(id)/recycle()` のみ。[Microsoft の ETag 資料](https://learn.microsoft.com/en-us/sharepoint/dev/sp-add-ins/working-with-lists-and-list-items-with-rest) はこのアクションでの原子性を保証していない。凍結を継続する。412、権限不足、通信断、応答異常、ロック解放失敗は自動再試行しない。

## 5. 実行後の検証

- `summary.json` の applied が191、計画ハッシュが承認値、backup_sha256 が実ファイルの SHA-256 と一致し、全 sequence に PENDING と APPLIED が各1回あることを確認する。新規の created_id と各 recycle_id を保管する。
- 5リストを再取得し、WorkHistory が開始時から43件減、WorkId が一意であることを確認する。全更新の値、空の完成日14件、既存金額の維持、保護した別契約2件の独立、新規行の顧客と図面確定を照合する。
- 商談44件の参照先が正行、3リストの旧 ID 参照ゼロ、正行の残存、転記行44件がごみ箱にあることを確認する。件数だけでなく ID を照合する。想定外なら §6、問題がなければ §7 へ進む。

## 6. 途中停止とロールバック

1. フロー停止と編集凍結を維持し、ログ、計画、バックアップ、版履歴を保全する。PENDING のみでも反映済みの可能性がある。新規は WorkId と顧客、転記行は SP ID・時刻・ごみ箱、既存行は現値と版で判定する。結果が不明なら管理者に引き継ぐ。古い計画の再実行やロックの強制解除をしない。
2. PO が戻す行と範囲を承認後、**逆順**で復旧する。サイトの「ごみ箱」で対象のリスト、削除時刻、削除者、項目と recycle_id を照合し、該当する転記行だけを選んで「復元」。見つからなければサイトコレクション管理者が第2段階を確認する。[保持期間は両段階合計で原則93日](https://support.microsoft.com/en-us/sharepoint/admin/restore-items-in-the-recycle-bin-that-were-deleted-from-sharepoint-or-teams)。早期消去もあり得る。復元後に元の SP ID、WorkId、Source、顧客を検証する。別 ID や競合なら停止する。
3. `backup.json` の `items["Opportunities/<SP ID>"].fields.WorkIdLookupId` を使う。商談が今回の正行を指し、後続変更がない場合だけ、再読した現行 ETag を If-Match にして元の転記行へ戻す。商談と復元行を再読して照合する。
4. 新規行を取り消す場合は created_id と計画全列の一致、後続変更なし、3リストの参照ゼロを再確認し、個別承認のもとごみ箱へ移す。物理削除しない。
5. `items["WorkHistory/<SP ID>"].fields` と計画を比較する。今回変更した列だけを、後続変更なし・現値一致を確認して現行 ETag 付きで復元する。取得時に省略されていた空列は null に戻す。バックアップ時の古い ETag やワイルドカードを使わない。競合は停止する。復旧後に全対象と参照を再検証する。

## 7. フロー復旧

[Flow 11 一括移行時の手順](work_status_date_sync_runbook.md#一括移行時) に従い、抑止設定と dryRun で停止中イベントを確認する。意図して空にした完成日への打刻候補が残る間は書込を再開しない。OPP2WORK は停止中の成約・付け替え先と既存工事、Flow 08 は下流の既起票を突合し、重複処理がないことを確認する。管理者が別承認後に元の稼働設定へ一つずつ戻し、履歴と空日付を再確認する。旧404と当初停止中のフローは停止を維持する。確認者が記録を保全して編集凍結を解除する。
