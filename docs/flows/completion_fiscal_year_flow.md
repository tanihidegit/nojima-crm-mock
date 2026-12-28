# 竣工年度自動設定フロー

対象リスト: `WorkHistory`（工事履歴）  
更新列: `CompletedOn`（完成引渡日）、`CompletionFiscalYear`（竣工年度）

## 目的

完成引渡日の変更に合わせて、竣工年度を `YYYY年度` 形式で自動更新する。年度は 4 月 1 日から翌年 3 月 31 日までとし、たとえば 2027-01-15 は `2026年度`、2027-04-01 は `2027年度` とする。

## Power Automate の構成

1. SharePoint のトリガー **項目が作成または変更されたとき** を使用する。サイト、リスト名 `WorkHistory` を指定する。
2. **項目またはファイルの変更を取得する (プロパティのみ)** を追加し、ID はトリガーの `ID`、Since はトリガーの `Trigger Window Start Token` を指定する。
3. 条件 **Has Column Changed: CompletedOn** が `true` の場合だけ後続処理を実行する。これにより `CompletionFiscalYear` 自身の更新で再実行しない。
4. `CompletedOn` が空の場合は、**項目の更新** で `CompletionFiscalYear` を空文字列にする。
5. `CompletedOn` がある場合は、次の式を Compose（または項目の更新の `CompletionFiscalYear`）に設定する。`CompletedOn` は日本時間で判定する。

   ```text
   if(
     greaterOrEquals(
       int(formatDateTime(convertTimeZone(triggerBody()?['CompletedOn'], 'UTC', 'Tokyo Standard Time'), 'MM')),
       4
     ),
     concat(formatDateTime(convertTimeZone(triggerBody()?['CompletedOn'], 'UTC', 'Tokyo Standard Time'), 'yyyy'), '年度'),
     concat(
       string(sub(int(formatDateTime(convertTimeZone(triggerBody()?['CompletedOn'], 'UTC', 'Tokyo Standard Time'), 'yyyy')), 1)),
       '年度'
     )
   )
   ```

6. **項目の更新** で同じ ID の `CompletionFiscalYear` に Compose の出力を設定する。必須列があるテナントでは、それらの既存値も更新アクションへ渡す。

## 確認項目

| CompletedOn | 期待する CompletionFiscalYear |
| --- | --- |
| 空欄 | 空欄 |
| 2026-03-31 | 2025年度 |
| 2026-04-01 | 2026年度 |
| 2027-01-15 | 2026年度 |
| 2027-04-01 | 2027年度 |

フローを保存後、上記の 5 ケースを別レコードまたは検証用レコードで確認する。`CompletionFiscalYear` のみを手動更新した場合に年度計算が再実行されないことも確認する。
