# 過去取込の引渡し是正手順（Item 294・第1弾）

対象は `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` のみ。物件の竣工年月日を完成引渡日に使う。Salesforce の突合、重複整理、金額更新は別作業。**この手順書や PR の承認だけでは apply しない。**

| リスト | パス | 固定 GUID | 権限の用途 |
|---|---|---|---|
| 物件（Properties） | Lists/List | `274d16a4-25c7-426c-9df6-236f291cb48e` | 読取 |
| 進行中物件（WorkHistory） | Lists/List1 | `37f87192-e9ee-43cc-9260-83211c84a63e` | 読取と既存行の2列更新 |

## 1. フローと入力の確認

1. 管理者が設定と稼働状態を記録し、CSV 取得前に以下を確認する。
   - **OPP2WORK（商談→工事 自動作成）**、[Flow 11](work_status_date_sync_runbook.md)、旧「工事履歴_引き渡し時_完了日自動設定」がすべて **Off** で待機中・実行中ともにゼロ。更新直前の再読では別 ID の新規工事を検出できない。同一物件の重複作成を防ぐため、CSV 取得から apply 後の検証終了まで停止を維持し、両リストの並行編集・他の取込も止める。
   - Flow 08 等の下流による二重起票を防ぐため、対象除外または承認済みの停止を確認する。
2. 同じ時点の**両リスト全件**を内部列名、UTF-8 CSV（BOM 可）で取得する。ビューによる絞り込みや転記分の事前除去は禁止。所有者専用のローカル領域に入力・出力を置き、リポジトリや PR に添付しない。
   - `Properties.csv` に `PropertyId,CompletionDate` を含める。
   - `WorkHistory.csv` に `WorkId,PropertyCode,WorkStatus,Source,CompletedOn,StartDate,OpportunityCode` を含める。空値は空セルとする。
   - ID は先頭が英数字で、以降は英数字・ピリオド・ハイフン・下線を許容する。日付は `yyyy-MM-dd` または時差付き ISO 日時（JST の暦日に換算）を使う。

## 2. オフライン dry-run

リポジトリのルートで実行する。PowerShell の `$dir` はリポジトリ外の作業ディレクトリ。各出力先には別の空ディレクトリを使う。既定は dry-run で、認証やネットワークは不要。

```powershell
$dir = 'C:\CRM-Private\handover'
$inputs = @('--properties', "$dir\Properties.csv", '--work-history', "$dir\WorkHistory.csv")
python -m tools.crm_intake.work_history_handover_sync @inputs --dry-run --out-dir "$dir\dry"
```

- `plan.csv` の UPDATE は過去取込・着工で CompletedOn、StartDate、OpportunityCode がすべて空の行に限る。WorkId が一意かつ PropertyCode と PropertyId が全件中で1対1の完全一致、竣工年月日が 1900-01-01 から実行日（JST）までであることを確認する。変更は `WorkStatus=引き渡し` と `CompletedOn=yyyy-MM-ddT00:00:00Z` だけ。
- `skipped.csv` と `summary.json` で対象外の理由を照合する。調査時の着工223件中、竣工日あり160件が候補上限。竣工日なし63件と Opportunity転記83件（重複37件・進行中候補46件）は更新しない。転記分を含め同一物件に複数の工事があれば過去取込側も除外する。160件に合わせるために除外を解除しない。

## 3. PO 承認

差異を説明できない場合は停止する。PO が対象 ID、日付、件数（1〜160）、`plan.csv` の SHA-256（`summary.json` の `plan_sha256`）、サイト pin とその SHA-256、実行時間帯を確認し、承認記録に固定する。再取得・再計画時は再承認を得る。

## 4. apply（承認済みの操作者のみ）

CI 外の Windows で [NTFS ロックの設定](../realclient/ACCESS_CHECKLIST.md) に従い、`CRM_SANDBOX_LOCK_PATH` と別の所有者専用出力先を用意する。`CRM_GRAPH_TOKEN` は安全な経路で環境変数にだけ設定する。`pin.json` は `url`、`site_guid`、`web_guid` の3キー。サイトは [allowed_sites.txt](../../tools/provision/allowed_sites.txt) と一致させる。

以下の変数には承認記録の値を設定する。`$approval` は `PO-APPROVED:` に数字を含む承認参照を続ける。`--flows-off` は操作者による停止確認の宣言で、ツールはフローを制御しない。

```powershell
$env:CRM_SANDBOX_LIVE = 'I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX'
try {
  python -m tools.crm_intake.work_history_handover_sync @inputs --apply --flows-off `
    --out-dir "$dir\apply" --expected-count $approvedCount --plan-sha256 $approvedPlanSha `
    --pin "$dir\pin.json" --pin-sha256 $approvedPinSha --approval $approval
  if ($LASTEXITCODE -ne 0) { throw '停止。結果とサーバー履歴を確認すること。' }
} finally {
  Remove-Item Env:CRM_SANDBOX_LIVE, Env:CRM_GRAPH_TOKEN -ErrorAction SilentlyContinue
}
```

CSV から計画を再生成し、承認値と照合する。ロック取得後、サイト・リスト・列を確認し、両リスト全件で再照合する。承認済みで今も該当する行の変更前データを `backup.json` に保存・同期してから、各行の物件と工事を再読する。条件・日付・ETag の変化はスキップ。PATCH は工事の ETag を If-Match に指定し、412 や通信失敗で即停止する。自動再送しない。

## 5. 結果検証と障害時の復旧

- `results.jsonl` を WorkId ごとに確認する。`SKIP_LIVE` は全件再照合時、`SKIP_CHANGED` は更新直前の除外。`PENDING` の後に `APPLIED` がなければ成否不明。異常終了時は `summary.json` がない場合もある。再送せず版履歴と現値を調査する。
- 正常終了時は `summary.json` の `applied + live_skipped = updates`、バックアップの SHA-256 を照合する。全件再出力し、変更行と2列の値、JST 表示日、対象外行・物件側の不変、下流の起票ゼロを確認する。古い引渡済みは全件ビューで確認し、新しい出力先で dry-run を再実行して残件を説明する。
- ロールバックは別途承認を得て、フロー停止中に行う。`results.jsonl` で `APPLIED` のある WorkId に絞る。異常終了で `PENDING` のままの行は、版履歴で今回の更新が反映されたと確認できた場合だけ加える。`backup.json` には未更新行もあるため、一括復元しない。
- 対象ごとにバックアップの ID・WorkId・PropertyCode と版履歴を照合する。後続変更がなく現値が今回の引き渡し・対象日と一致するときだけ、**再取得した現行 ETag** を If-Match に指定し、変更前の2列を PATCH する。着工・完成引渡日空への復元例は `{"WorkStatus": "着工", "CompletedOn": null}`。復元後に再読し、競合・不明点があれば停止する。

## 6. フロー復旧

[一括移行時の手順](work_status_date_sync_runbook.md#一括移行時) に従って Flow 11 の抑止と dry-run で滞留イベントを確認する。OPP2WORK は停止中の成約と既存工事を照合し、同一物件に重複起票されないことを確認する。検証終了後、管理者が OPP2WORK・Flow 11・下流を承認済みの設定に復旧し、実行履歴で再書込・二重起票がないことを確認する。未配備・停止中だったものは勝手に有効化せず、旧404フローは停止を維持する。
