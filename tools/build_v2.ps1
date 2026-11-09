# Build / verify Excel v2 (Lists-linked dashboard) via Excel desktop COM.
# Usage:
#   powershell -File tools\build_v2.ps1 -Mode build   -Xlsx <v2.xlsx> -Out <evidence.txt>
#   powershell -File tools\build_v2.ps1 -Mode verify  -Xlsx <v2.xlsx> -Out <evidence.txt>   (RefreshAll + capture, saves)
#   powershell -File tools\build_v2.ps1 -Mode virtual -Xlsx <v2.xlsx> -Out <evidence.txt>   (local P004 completion, NOT saved)
# Reads SharePoint Lists only (SharePoint.Tables). Never writes to SharePoint.
param([string]$Mode, [string]$Xlsx, [string]$Out)
$ErrorActionPreference = 'Stop'
$url = 'https://nojimak.sharepoint.com/sites/nojima-crm-mock'
$log = New-Object System.Collections.ArrayList
function L($s) { [void]$log.Add($s) }

$M = @{}
$helper = '  toD = (v) => if v = null then null else Date.From(DateTime.From(v) + #duration(0, 9, 0, 0)),'
$M['契約'] = @"
let
  Source = SharePoint.Tables("$url", [ApiVersion = 15]),
  L = Source{[Title = "契約"]}[Items],
$helper
  Sel = Table.SelectColumns(L, {"Title","OData_商談ID","OData_顧客ID","OData_契約日","OData_当初契約_x91","OData_変更契約_x98"}, MissingField.Error),
  Ren = Table.RenameColumns(Sel, {{"Title","契約ID"},{"OData_商談ID","商談ID"},{"OData_顧客ID","顧客ID"},{"OData_契約日","契約日"},{"OData_当初契約_x91","当初契約金額"},{"OData_変更契約_x98","変更契約額"}}),
  Typed = Table.TransformColumnTypes(Ren, {{"契約ID", type text},{"商談ID", type text},{"顧客ID", type text},{"当初契約金額", Int64.Type},{"変更契約額", Int64.Type}}),
  D = Table.TransformColumns(Typed, {{"契約日", toD, type date}}),
  Calc = Table.AddColumn(D, "最終契約額", each (if [当初契約金額] = null then 0 else [当初契約金額]) + (if [変更契約額] = null then 0 else [変更契約額]), Int64.Type)
in
  Calc
"@
$M['顧客'] = @"
let
  Source = SharePoint.Tables("$url", [ApiVersion = 15]),
  L = Source{[Title = "顧客"]}[Items],
$helper
  Sel = Table.SelectColumns(L, {"OData_顧客ID","Title","OData_顧客区分","OData_担当営業","OData_所在地","OData_登録日"}, MissingField.Error),
  Ren = Table.RenameColumns(Sel, {{"OData_顧客ID","顧客ID"},{"Title","顧客名"},{"OData_顧客区分","顧客区分"},{"OData_担当営業","担当営業"},{"OData_所在地","所在地"},{"OData_登録日","登録日"}}),
  Typed = Table.TransformColumnTypes(Ren, {{"顧客ID", type text},{"顧客名", type text},{"顧客区分", type text},{"担当営業", type text},{"所在地", type text}}),
  D = Table.TransformColumns(Typed, {{"登録日", toD, type date}})
in
  D
"@
$M['商談'] = @"
let
  Source = SharePoint.Tables("$url", [ApiVersion = 15]),
  L = Source{[Title = "商談"]}[Items],
$helper
  // フェーズは正規列 OData_フェーズ のみ使用（OData_フェーズ0 = 重複列は使わない）
  Sel = Table.SelectColumns(L, {"OData_商談ID","Title","OData_顧客ID","OData_フェーズ","OData_見込金額","OData_担当営業","OData_受注予定_x65"}, MissingField.Error),
  Ren = Table.RenameColumns(Sel, {{"OData_商談ID","商談ID"},{"Title","商談名"},{"OData_顧客ID","顧客ID"},{"OData_フェーズ","フェーズ"},{"OData_見込金額","見込金額"},{"OData_担当営業","担当営業"},{"OData_受注予定_x65","受注予定日"}}),
  Typed = Table.TransformColumnTypes(Ren, {{"商談ID", type text},{"商談名", type text},{"顧客ID", type text},{"フェーズ", type text},{"見込金額", Int64.Type},{"担当営業", type text}}),
  D = Table.TransformColumns(Typed, {{"受注予定日", toD, type date}})
in
  D
"@
$M['工事'] = @"
let
  Source = SharePoint.Tables("$url", [ApiVersion = 15]),
  L = Source{[Title = "工事"]}[Items],
$helper
  Sel = Table.SelectColumns(L, {"OData_工事ID","Title","OData_契約ID","OData_着工日","OData_完成引渡_x65","OData_工事状況","OData_実績担当_x80","OData_最終売上_x8a","OData_売上計上_x65"}, MissingField.Error),
  Ren = Table.RenameColumns(Sel, {{"OData_工事ID","工事ID"},{"Title","工事名"},{"OData_契約ID","契約ID"},{"OData_着工日","着工日"},{"OData_完成引渡_x65","完成引渡日"},{"OData_工事状況","工事状況"},{"OData_実績担当_x80","実績担当者"},{"OData_最終売上_x8a","最終売上計上額"},{"OData_売上計上_x65","売上計上日"}}),
  Typed = Table.TransformColumnTypes(Ren, {{"工事ID", type text},{"工事名", type text},{"契約ID", type text},{"工事状況", type text},{"実績担当者", type text},{"最終売上計上額", Int64.Type}}),
  D = Table.TransformColumns(Typed, {{"着工日", toD, type date},{"完成引渡日", toD, type date},{"売上計上日", toD, type date}}),
  // 会計年度: 4月始まり。売上計上日が空(未引渡し)は null = 集計対象外
  FY = Table.AddColumn(D, "会計年度", each if [売上計上日] = null then null else Date.Year([売上計上日]) - (if Date.Month([売上計上日]) < 4 then 1 else 0), Int64.Type),
  Merged = Table.NestedJoin(FY, {"契約ID"}, #"契約", {"契約ID"}, "c", JoinKind.LeftOuter),
  Out = Table.ExpandTableColumn(Merged, "c", {"最終契約額"}, {"最終契約額"})
in
  Out
"@
$M['ToDo'] = @"
let
  Source = SharePoint.Tables("$url", [ApiVersion = 15]),
  L = Source{[Title = "ToDo"]}[Items],
$helper
  Sel = Table.SelectColumns(L, {"Title","OData_関連種別","OData_関連ID","OData_担当者","OData_期限","OData_状況","OData_優先度"}, MissingField.Error),
  Ren = Table.RenameColumns(Sel, {{"Title","ToDo"},{"OData_関連種別","関連種別"},{"OData_関連ID","関連ID"},{"OData_担当者","担当者"},{"OData_期限","期限"},{"OData_状況","状況"},{"OData_優先度","優先度"}}),
  Typed = Table.TransformColumnTypes(Ren, {{"ToDo", type text},{"関連種別", type text},{"関連ID", type text},{"担当者", type text},{"状況", type text},{"優先度", type text}}),
  D = Table.TransformColumns(Typed, {{"期限", toD, type date}})
in
  D
"@

function Dump($wb, $tag) {
  $xl.CalculateFull()
  $d = $wb.Worksheets.Item('ダッシュボード')
  L "--- [$tag] dashboard values"
  foreach ($a in 'A6:C9','A13:E16','A20:C22','A26:B31') {
    $rng = $d.Range($a)
    for ($r = 1; $r -le $rng.Rows.Count; $r++) {
      $line = @(); for ($c = 1; $c -le $rng.Columns.Count; $c++) { $line += $rng.Cells($r, $c).Text }
      L ($line -join ' | ')
    }
  }
  $errs = 0; $forms = 0
  foreach ($cell in $d.UsedRange.Cells) { if ($cell.HasFormula) { $forms++ }; if ($cell.Text -match '^#') { $errs++ } }
  L "dashboard formulas=$forms error_cells=$errs"
}

$xl = New-Object -ComObject Excel.Application
$xl.Visible = $false; $xl.DisplayAlerts = $false
$wb = $null
try {
  $wb = $xl.Workbooks.Open($Xlsx)
  if ($Mode -eq 'build') {
    foreach ($t in '契約','顧客','商談','工事','ToDo') {
      $wb.Queries.Add($t, $M[$t]) | Out-Null
      $ws = $wb.Worksheets.Item($t)
      $ws.Cells.Clear() | Out-Null          # 静的データ削除（シートは残す＝ダッシュボード数式の参照を維持）
      $conn = "OLEDB;Provider=Microsoft.Mashup.OleDb.1;Data Source=`$Workbook`$;Location=$t;Extended Properties="""""
      $lo = $ws.ListObjects.Add(0, $conn, $true, 1, $ws.Range('A1'))
      $lo.QueryTable.CommandType = 2
      $lo.QueryTable.CommandText = "SELECT * FROM [$t]"
      $lo.QueryTable.BackgroundQuery = $false
      $lo.QueryTable.PreserveColumnInfo = $true
      $lo.QueryTable.Refresh($false) | Out-Null
      $lo.Name = "T_$t"
      $ws.Columns.AutoFit() | Out-Null
      L "loaded $t : table=$($lo.Name) rows=$($lo.ListRows.Count) cols=$($lo.ListColumns.Count)"
    }
    $wb.Save()
    Dump $wb 'build-normal'
  }
  elseif ($Mode -eq 'verify') {
    $wb.RefreshAll()
    $xl.CalculateUntilAsyncQueriesDone()
    L "RefreshAll done at $(Get-Date -Format s)"
    foreach ($t in '契約','顧客','商談','工事','ToDo') {
      $lo = $wb.Worksheets.Item($t).ListObjects.Item(1)
      L "table $t rows=$($lo.ListRows.Count) cols=$($lo.ListColumns.Count) refreshed=$($lo.QueryTable.RefreshDate)"
    }
    $wb.Save()
    Dump $wb 'verify-normal'
  }
  elseif ($Mode -eq 'virtual') {
    $ws = $wb.Worksheets.Item('工事')
    $lo = $ws.ListObjects.Item(1)
    $row = $null
    for ($r = 2; $r -le $lo.ListRows.Count + 1; $r++) { if ($ws.Cells($r, 1).Text -eq 'P004') { $row = $r } }
    if (-not $row) { throw 'P004 row not found' }
    $ws.Cells($row, 6).Value2 = '完成引渡済'
    $ws.Cells($row, 8).Value2 = 16500000
    $ws.Cells($row, 9).Value2 = ([datetime]'2027-01-31').ToOADate()
    $ws.Cells($row, 10).Value2 = 2026
    L "virtual: P004 row=$row set to 完成引渡済 / 16,500,000 / 2027-01-31 / FY2026 (in memory only, not saved)"
    Dump $wb 'virtual-P004-complete'
  }
  elseif ($Mode -eq 'inspect') {
    foreach ($t in '契約','顧客','商談','工事','ToDo') {
      $ws = $wb.Worksheets.Item($t); $rng = $ws.UsedRange
      L "== $t used=$($rng.Address())"
      for ($r = 1; $r -le [Math]::Min($rng.Rows.Count, 8); $r++) {
        $line = @(); for ($c = 1; $c -le $rng.Columns.Count; $c++) { $line += $ws.Cells($r, $c).Text }
        L ($line -join ' | ')
      }
    }
  }
} catch { L "ERR: $($_.Exception.Message)" }
finally {
  if ($wb) { $wb.Close($false) }
  $xl.Quit(); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($xl)
  $log | Out-File -FilePath $Out -Encoding utf8
}
