# Build / verify Excel v2 (Lists-linked dashboard) via Excel desktop COM.
# Reads SharePoint Lists only (SharePoint.Tables). Never writes to SharePoint.
# Exit code: 0 = all checks PASS, 1 = any failure / exception / timeout (never swallowed).
#
# Modes:
#   build       -Xlsx <copy of v1>  : register 5 queries, load into existing sheets, patch dashboard guards, save, assert
#   verify      -Xlsx <v2.xlsx>     : RefreshAll (sentinel proves real re-fetch), per-query status/schema/rows/types, aggregates; saves
#   downstream  -Xlsx <v2.xlsx>     : edit OUTPUT cells in memory (NOT a Power Query refresh test): completion + contradiction; not saved
#   fixture     -Xlsx <v2.xlsx>     : run the real 契約/工事 query transformation on a local literal table in a scratch copy (UTC+9, FY boundary, status guard)
#   negative    -Xlsx <v2.xlsx>     : scratch copy + query on a non-existent List => MUST exit 1 (error-propagation test)
param([string]$Mode, [string]$Xlsx, [string]$Out)
$ErrorActionPreference = 'Stop'
$url = 'https://nojimak.sharepoint.com/sites/nojima-crm-mock'
$script:Fail = $false
$log = New-Object System.Collections.ArrayList
function L($s) { [void]$log.Add($s) }
function Assert($cond, $msg) { if ($cond) { L "PASS: $msg" } else { L "FAIL: $msg"; $script:Fail = $true } }

# ---------------- M code (shared by real queries and local fixtures) ----------------
# toD: SharePoint date-only fields arrive as `datetime` holding UTC wall-clock (JST 00:00 = previous day 15:00).
#  datetime -> +9h then Date.From ; datetimezone -> SwitchZone(+9) ; date -> unchanged (never shifted twice) ; text -> parsed as zoned
$toD = @"
  toD = (v) => if v = null then null
    else if Value.Is(v, type date) then v
    else if Value.Is(v, type datetimezone) then Date.From(DateTimeZone.SwitchZone(v, 9))
    else if Value.Is(v, type datetime) then Date.From(v + #duration(0, 9, 0, 0))
    else if Value.Is(v, type text) then Date.From(DateTimeZone.SwitchZone(DateTimeZone.FromText(v), 9))
    else error "toD: unsupported date type",
"@
function RealSrc($list) { "  Source = SharePoint.Tables(""$url"", [ApiVersion = 15]),`n  L = Source{[Title = ""$list""]}[Items]," }
function Mk契約($src) { @"
let
$src
$toD
  Sel = Table.SelectColumns(L, {"Title","OData_商談ID","OData_顧客ID","OData_契約日","OData_当初契約_x91","OData_変更契約_x98"}, MissingField.Error),
  Ren = Table.RenameColumns(Sel, {{"Title","契約ID"},{"OData_商談ID","商談ID"},{"OData_顧客ID","顧客ID"},{"OData_契約日","契約日"},{"OData_当初契約_x91","当初契約金額"},{"OData_変更契約_x98","変更契約額"}}),
  Typed = Table.TransformColumnTypes(Ren, {{"契約ID", type text},{"商談ID", type text},{"顧客ID", type text},{"当初契約金額", Int64.Type},{"変更契約額", Int64.Type}}),
  D = Table.TransformColumns(Typed, {{"契約日", toD, type date}}),
  Calc = Table.AddColumn(D, "最終契約額", each (if [当初契約金額] = null then 0 else [当初契約金額]) + (if [変更契約額] = null then 0 else [変更契約額]), Int64.Type)
in
  Calc
"@ }
function Mk工事($src, $contractQ) { @"
let
$src
$toD
  Sel = Table.SelectColumns(L, {"OData_工事ID","Title","OData_契約ID","OData_着工日","OData_完成引渡_x65","OData_工事状況","OData_実績担当_x80","OData_最終売上_x8a","OData_売上計上_x65"}, MissingField.Error),
  Ren = Table.RenameColumns(Sel, {{"OData_工事ID","工事ID"},{"Title","工事名"},{"OData_契約ID","契約ID"},{"OData_着工日","着工日"},{"OData_完成引渡_x65","完成引渡日"},{"OData_工事状況","工事状況"},{"OData_実績担当_x80","実績担当者"},{"OData_最終売上_x8a","最終売上計上額"},{"OData_売上計上_x65","売上計上日"}}),
  Typed = Table.TransformColumnTypes(Ren, {{"工事ID", type text},{"工事名", type text},{"契約ID", type text},{"工事状況", type text},{"実績担当者", type text},{"最終売上計上額", Int64.Type}}),
  D = Table.TransformColumns(Typed, {{"着工日", toD, type date},{"完成引渡日", toD, type date},{"売上計上日", toD, type date}}),
  // 売上計上条件: 工事状況=完成引渡済 かつ 売上計上日・最終売上計上額が両方あること。満たさない行は会計年度=null（集計対象外）
  FY = Table.AddColumn(D, "会計年度", each if [工事状況] = "完成引渡済" and [売上計上日] <> null and [最終売上計上額] <> null then Date.Year([売上計上日]) - (if Date.Month([売上計上日]) < 4 then 1 else 0) else null, Int64.Type),
  Merged = Table.NestedJoin(FY, {"契約ID"}, #"$contractQ", {"契約ID"}, "c", JoinKind.LeftOuter),
  Out = Table.ExpandTableColumn(Merged, "c", {"最終契約額"}, {"最終契約額"})
in
  Out
"@ }
$M = @{}
$M['契約'] = Mk契約 (RealSrc '契約')
$M['工事'] = Mk工事 (RealSrc '工事') '契約'
$M['顧客'] = @"
let
$(RealSrc '顧客')
$toD
  Sel = Table.SelectColumns(L, {"OData_顧客ID","Title","OData_顧客区分","OData_担当営業","OData_所在地","OData_登録日"}, MissingField.Error),
  Ren = Table.RenameColumns(Sel, {{"OData_顧客ID","顧客ID"},{"Title","顧客名"},{"OData_顧客区分","顧客区分"},{"OData_担当営業","担当営業"},{"OData_所在地","所在地"},{"OData_登録日","登録日"}}),
  Typed = Table.TransformColumnTypes(Ren, {{"顧客ID", type text},{"顧客名", type text},{"顧客区分", type text},{"担当営業", type text},{"所在地", type text}}),
  D = Table.TransformColumns(Typed, {{"登録日", toD, type date}})
in
  D
"@
$M['商談'] = @"
let
$(RealSrc '商談')
$toD
  // フェーズは正規列 OData_フェーズ のみ使用（OData_フェーズ0 = 重複列は使わない）
  Sel = Table.SelectColumns(L, {"OData_商談ID","Title","OData_顧客ID","OData_フェーズ","OData_見込金額","OData_担当営業","OData_受注予定_x65"}, MissingField.Error),
  Ren = Table.RenameColumns(Sel, {{"OData_商談ID","商談ID"},{"Title","商談名"},{"OData_顧客ID","顧客ID"},{"OData_フェーズ","フェーズ"},{"OData_見込金額","見込金額"},{"OData_担当営業","担当営業"},{"OData_受注予定_x65","受注予定日"}}),
  Typed = Table.TransformColumnTypes(Ren, {{"商談ID", type text},{"商談名", type text},{"顧客ID", type text},{"フェーズ", type text},{"見込金額", Int64.Type},{"担当営業", type text}}),
  D = Table.TransformColumns(Typed, {{"受注予定日", toD, type date}})
in
  D
"@
$M['ToDo'] = @"
let
$(RealSrc 'ToDo')
$toD
  Sel = Table.SelectColumns(L, {"Title","OData_関連種別","OData_関連ID","OData_担当者","OData_期限","OData_状況","OData_優先度"}, MissingField.Error),
  Ren = Table.RenameColumns(Sel, {{"Title","ToDo"},{"OData_関連種別","関連種別"},{"OData_関連ID","関連ID"},{"OData_担当者","担当者"},{"OData_期限","期限"},{"OData_状況","状況"},{"OData_優先度","優先度"}}),
  Typed = Table.TransformColumnTypes(Ren, {{"ToDo", type text},{"関連種別", type text},{"関連ID", type text},{"担当者", type text},{"状況", type text},{"優先度", type text}}),
  D = Table.TransformColumns(Typed, {{"期限", toD, type date}})
in
  D
"@

# expected structure of the mock (fixed 5 Lists). Row counts are the mock's fictional data; change here if the Lists legitimately change.
$Expect = [ordered]@{
  '契約' = @{ rows = 4; hdr = '契約ID,商談ID,顧客ID,契約日,当初契約金額,変更契約額,最終契約額'; num = @(5,6,7); date = @(4) }
  '顧客' = @{ rows = 5; hdr = '顧客ID,顧客名,顧客区分,担当営業,所在地,登録日'; num = @(); date = @(6) }
  '商談' = @{ rows = 6; hdr = '商談ID,商談名,顧客ID,フェーズ,見込金額,担当営業,受注予定日'; num = @(5); date = @(7) }
  '工事' = @{ rows = 4; hdr = '工事ID,工事名,契約ID,着工日,完成引渡日,工事状況,実績担当者,最終売上計上額,売上計上日,会計年度,最終契約額'; num = @(8,10,11); date = @(4,5,9) }
  'ToDo' = @{ rows = 5; hdr = 'ToDo,関連種別,関連ID,担当者,期限,状況,優先度'; num = @(); date = @(5) }
}
$Normal = [ordered]@{ B6=8800000; B7=63000000; B8=0; B9=71800000; C6=1; C7=2; C8=0; C9=3
  B13=8800000; C14=23000000; C15=40000000; E16=71800000; B20=1; C20=16500000; B26=3; B27=1; B28=1; B29=5; B30='OK'; B31='OK'; B32=0 }

function AssertCells($d, $exp, $tag) {
  foreach ($k in $exp.Keys) { $v = $d.Range($k).Value2; Assert ("$v" -eq "$($exp[$k])") "[$tag] dashboard $k = $v (expected $($exp[$k]))" }
}
function DashStats($d) {
  $errs = 0; $forms = 0; $refs = 0
  foreach ($cell in $d.UsedRange.Cells) {
    if ($cell.HasFormula) { $forms++; if ($cell.Formula -match '#REF') { $refs++ } }
    if ($cell.Text -match '^#') { $errs++ }
  }
  L "dashboard formulas=$forms error_cells=$errs ref_errors=$refs"
  Assert ($errs -eq 0 -and $refs -eq 0) 'dashboard has no error cells / #REF'
  return $forms
}
function Dump($d, $tag) {
  L "--- [$tag] dashboard values"
  foreach ($a in 'A6:C9','A13:E16','A20:C22','A26:B32') {
    $rng = $d.Range($a)
    for ($r = 1; $r -le $rng.Rows.Count; $r++) { $line = @(); for ($c = 1; $c -le $rng.Columns.Count; $c++) { $line += $rng.Cells($r, $c).Text }; L ($line -join ' | ') }
  }
}
function LoadQuery($wb, $name, $m, $ws, $tableName) {
  $wb.Queries.Add($name, $m) | Out-Null
  $conn = "OLEDB;Provider=Microsoft.Mashup.OleDb.1;Data Source=`$Workbook`$;Location=$name;Extended Properties="""""
  $lo = $ws.ListObjects.Add(0, $conn, $true, 1, $ws.Range('A1'))
  $lo.QueryTable.CommandType = 2
  $lo.QueryTable.CommandText = "SELECT * FROM [$name]"
  $lo.QueryTable.BackgroundQuery = $false
  $lo.QueryTable.PreserveColumnInfo = $true
  $ok = $lo.QueryTable.Refresh($false)
  Assert ($ok -ne $false) "query '$name' initial refresh returned success"
  $lo.Name = $tableName
  return $lo
}
function CheckTable($wb, $t) {
  $ws = $wb.Worksheets.Item($t); $lo = $ws.ListObjects.Item(1); $e = $Expect[$t]
  $hdr = @(); foreach ($c in $lo.HeaderRowRange.Cells) { $hdr += $c.Text }
  Assert (($hdr -join ',') -eq $e.hdr) "[$t] columns = $($hdr -join ',')"
  Assert ($lo.ListRows.Count -eq $e.rows) "[$t] rows = $($lo.ListRows.Count) (expected $($e.rows))"
  $bad = 0; $keys = @{}; $dup = 0
  foreach ($r in 1..$lo.ListRows.Count) {
    foreach ($c in 1..$lo.ListColumns.Count) {
      $cell = $lo.DataBodyRange.Cells($r, $c); if ($cell.Text -match '^#') { $bad++ }
      if ($c -in $e.num -and $cell.Value2 -ne $null -and -not ($cell.Value2 -is [double])) { $bad++ }
      if ($c -in $e.date -and $cell.Value2 -ne $null -and -not ($cell.Value2 -is [double] -and $cell.Value2 -gt 40000 -and $cell.Value2 -lt 60000)) { $bad++ }
    }
    $k = $lo.DataBodyRange.Cells($r, 1).Text; if ($keys.ContainsKey($k)) { $dup++ } else { $keys[$k] = 1 }
  }
  Assert ($bad -eq 0) "[$t] no error cells; numeric/date columns hold numbers/dates"
  Assert ($dup -eq 0) "[$t] first-column key unique"
  if ($t -eq '工事') {
    $k = 0; foreach ($r in 1..$lo.ListRows.Count) { if ($lo.DataBodyRange.Cells($r, 11).Value2 -eq $null) { $k++ } }
    Assert ($k -eq 0) '[工事] join to 契約 found a 最終契約額 for every row (no unmatched / no row multiplication)'
  }
}

$xl = $null; $wb = $null; $tmp = $null
try {
  if (-not (Test-Path -LiteralPath $Xlsx)) { throw "Xlsx not found: $Xlsx" }
  L "mode=$Mode started=$(Get-Date -Format s) xlsx_sha256=$((Get-FileHash -LiteralPath $Xlsx -Algorithm SHA256).Hash)"
  $xl = New-Object -ComObject Excel.Application
  $xl.Visible = $false; $xl.DisplayAlerts = $false
  if ($Mode -in 'fixture', 'negative') {
    $tmp = Join-Path $env:TEMP ("v2scratch_" + [guid]::NewGuid().ToString('N') + '.xlsx')
    Copy-Item -LiteralPath $Xlsx -Destination $tmp; $wb = $xl.Workbooks.Open($tmp)
  } else { $wb = $xl.Workbooks.Open($Xlsx) }

  switch ($Mode) {
    'build' {
      foreach ($t in '契約','顧客','商談','工事','ToDo') {
        $ws = $wb.Worksheets.Item($t)
        $ws.Cells.Clear() | Out-Null      # 静的データ削除（シートは残す＝ダッシュボード数式の参照を維持）
        $lo = LoadQuery $wb $t $M[$t] $ws "T_$t"
        $ws.Columns.AutoFit() | Out-Null
        L "loaded $t : table=$($lo.Name) rows=$($lo.ListRows.Count) cols=$($lo.ListColumns.Count)"
      }
      # dashboard guards: revenue counts only when 工事状況=完成引渡済 (in addition to the query-side 会計年度 guard)
      $d = $wb.Worksheets.Item('ダッシュボード')
      $yr = @{ 6 = 2025; 7 = 2026; 8 = 2027 }
      foreach ($r in 6..8) {
        $d.Range("B$r").Formula = "=SUMIFS(工事!`$H:`$H,工事!`$J:`$J,A$r,工事!`$F:`$F,""完成引渡済"")"
        $d.Range("C$r").Formula = "=COUNTIFS(工事!`$J:`$J,A$r,工事!`$F:`$F,""完成引渡済"")"
      }
      foreach ($r in 13..15) { foreach ($pair in @(@('B', 2025), @('C', 2026), @('D', 2027))) {
        $d.Range("$($pair[0])$r").Formula = "=SUMIFS(工事!`$H:`$H,工事!`$G:`$G,`$A$r,工事!`$J:`$J,$($pair[1]),工事!`$F:`$F,""完成引渡済"")" } }
      $d.Range('A32').Value2 = '売上計上データ不備（項目数・要0）'
      $F = '工事!$F$2:$F$1000'; $H = '工事!$H$2:$H$1000'; $I = '工事!$I$2:$I$1000'
      $d.Range('B32').Formula = "=COUNTIFS($F,""完成引渡済"",$I,"""")+COUNTIFS($F,""完成引渡済"",$H,"""")+COUNTIFS($F,""<>完成引渡済"",$F,""<>"",$I,""<>"")+COUNTIFS($F,""<>完成引渡済"",$F,""<>"",$H,""<>"")"
      $d.Range('A3').Value2 = '※売上計上は 工事状況=完成引渡済 かつ 売上計上日・最終売上計上額あり の行のみ。集計軸は FY2025〜2027・実績担当者3名で固定（追加時は行/列を足す）。'
      $xl.CalculateFull()
      $wb.Save()
      AssertCells $d $Normal 'build-normal'
      [void](DashStats $d); Dump $d 'build-normal'
      foreach ($t in $Expect.Keys) { CheckTable $wb $t }
    }
    'verify' {
      $ws工事 = $wb.Worksheets.Item('工事'); $ws顧客 = $wb.Worksheets.Item('顧客')
      Assert ($wb.Queries.Count -eq 5) "workbook has 5 queries (found $($wb.Queries.Count))"
      # sentinel: overwrite 2 loaded cells; a genuine Power Query re-fetch from the Lists must restore them
      $orig1 = $ws工事.Range('F5').Value2; $orig2 = $ws顧客.Range('B2').Value2
      $ws工事.Range('F5').Value2 = 'SENTINEL-STATUS'; $ws顧客.Range('B2').Value2 = 'SENTINEL-NAME'
      foreach ($c in $wb.Connections) { try { $c.OLEDBConnection.BackgroundQuery = $false } catch {} }
      $t0 = Get-Date; L "RefreshAll start $($t0.ToString('s'))"
      $wb.RefreshAll()
      $deadline = $t0.AddSeconds(180); $busy = $true
      while ($busy -and (Get-Date) -lt $deadline) {
        $busy = $false; foreach ($c in $wb.Connections) { try { if ($c.OLEDBConnection.Refreshing) { $busy = $true } } catch {} }
        if ($xl.CalculationState -ne 0) { $busy = $true }
        if ($busy) { Start-Sleep -Milliseconds 500 }
      }
      $t1 = Get-Date; L "RefreshAll end $($t1.ToString('s')) elapsed=$([int]($t1 - $t0).TotalSeconds)s"
      Assert (-not $busy) 'RefreshAll finished within 180s (no timeout)'
      foreach ($c in $wb.Connections) { try { Assert (-not $c.OLEDBConnection.Refreshing) "connection '$($c.Name)' not refreshing" } catch { L "connection $($c.Name): status unavailable" } }
      Assert ($ws工事.Range('F5').Value2 -eq $orig1 -and $orig1 -eq '施工中') "sentinel restored by re-fetch: 工事!F5 = $($ws工事.Range('F5').Value2)"
      Assert ($ws顧客.Range('B2').Value2 -eq $orig2) "sentinel restored by re-fetch: 顧客!B2 = $($ws顧客.Range('B2').Value2)"
      foreach ($t in $Expect.Keys) {
        $qt = $wb.Worksheets.Item($t).ListObjects.Item(1).QueryTable
        Assert ($qt.Connection -match "Location=$t") "[$t] table bound to query '$t'"
        CheckTable $wb $t
      }
      $xl.CalculateFull(); $d = $wb.Worksheets.Item('ダッシュボード')
      AssertCells $d $Normal 'verify-normal'
      [void](DashStats $d); Dump $d 'verify-normal'
      if (-not $script:Fail) { $wb.Save(); L 'saved (normal state restored by refresh)' }
    }
    'downstream' {
      # NOTE: edits query OUTPUT cells in memory. This tests dashboard formulas only, NOT Power Query re-fetch. Not saved.
      $d = $wb.Worksheets.Item('ダッシュボード'); $ws = $wb.Worksheets.Item('工事')
      Assert ($ws.Range('A5').Value2 -eq 'P004') 'row 5 is P004'
      $save = @{ F = $ws.Range('F5').Value2; H = $ws.Range('H5').Value2; I = $ws.Range('I5').Value2; J = $ws.Range('J5').Value2 }
      $oa = ([datetime]'2027-01-31').ToOADate()
      # A: genuine completion (all fields consistent)
      $ws.Range('F5').Value2 = '完成引渡済'; $ws.Range('H5').Value2 = 16500000; $ws.Range('I5').Value2 = $oa; $ws.Range('J5').Value2 = 2026
      $xl.CalculateFull()
      AssertCells $d @{ B6=8800000; B7=79500000; B9=88300000; C7=3; C9=4; C13=16500000; E13=25300000; E16=88300000; B20=0; C20=0; B32=0; B31='OK' } 'downstream-A completion'
      Dump $d 'downstream-A completion'
      # B: contradiction - status stays 施工中 but date/amount/FY are present: must NOT be recognised
      $ws.Range('F5').Value2 = '施工中'
      $xl.CalculateFull()
      AssertCells $d @{ B7=63000000; B9=71800000; C7=2; C9=3; B20=1; C20=16500000; B32=2; B31='OK' } 'downstream-B contradiction(施工中 + date + amount)'
      Dump $d 'downstream-B contradiction'
      # C: status 完成引渡済 but amount blank: not recognised, flagged
      $ws.Range('F5').Value2 = '完成引渡済'; $ws.Range('H5').ClearContents() | Out-Null
      $xl.CalculateFull()
      AssertCells $d @{ B7=63000000; B32=1 } 'downstream-C 完成引渡済 without amount (amount must not be invented)'
      [void](DashStats $d)
    }
    'fixture' {
      # Runs the real 契約/工事 query transformation (same M text) on a local literal table: no SharePoint access for these two queries.
      $cSrc = '  L = #table({"Title","OData_商談ID","OData_顧客ID","OData_契約日","OData_当初契約_x91","OData_変更契約_x98"}, {{"KX1","D","C",#datetime(2026,3,30,15,0,0),1000000,0},{"KX2","D","C",#datetime(2026,3,31,15,0,0),2000000,0}}),'
      $rows = @(
        '{"PX1","完成引渡済(FY2025境界 3/31)","KX1",#datetime(2026,1,1,15,0,0),#datetime(2026,3,30,15,0,0),"完成引渡済","A",1000000,#datetime(2026,3,30,15,0,0)}',
        '{"PX2","完成引渡済(FY2026境界 4/1 = 3/31 15:00Z)","KX2",#datetime(2026,1,1,15,0,0),#datetime(2026,3,31,15,0,0),"完成引渡済","A",2000000,#datetime(2026,3,31,15,0,0)}',
        '{"PX3","完成引渡済(UTC 0:00 = 4/1)","KX2",null,null,"完成引渡済","A",3000000,#datetime(2026,4,1,0,0,0)}',
        '{"PX4","矛盾: 施工中なのに日付・金額あり","KX2",null,null,"施工中","A",4000000,#datetime(2026,6,30,15,0,0)}',
        '{"PX5","完成引渡済だが日付なし","KX2",null,null,"完成引渡済","A",5000000,null}',
        '{"PX6","完成引渡済だが金額なし","KX2",null,null,"完成引渡済","A",null,#datetime(2026,6,30,15,0,0)}',
        '{"PX7","完成引渡済(12/31 15:00Z = 翌年1/1)","KX2",null,null,"完成引渡済","A",7000000,#datetime(2026,12,31,15,0,0)}',
        '{"PX8","完成引渡済(FY2027境界 2027/4/1)","KX2",null,null,"完成引渡済","A",8000000,#datetime(2027,3,31,15,0,0)}',
        '{"PX9","date型は二重にずらさない","KX2",null,null,"完成引渡済","A",9000000,#date(2026,4,1)}')
      $kSrc = '  L = #table({"OData_工事ID","Title","OData_契約ID","OData_着工日","OData_完成引渡_x65","OData_工事状況","OData_実績担当_x80","OData_最終売上_x8a","OData_売上計上_x65"}, {' + ($rows -join ',') + '}),'
      $wsC = $wb.Worksheets.Add(); $wsK = $wb.Worksheets.Add()
      [void](LoadQuery $wb 'fx契約' (Mk契約 $cSrc) $wsC 'T_fxC')
      $loK = LoadQuery $wb 'fx工事' (Mk工事 $kSrc 'fx契約') $wsK 'T_fxK'
      Assert ($loK.ListRows.Count -eq 9) "fixture 工事 rows = $($loK.ListRows.Count) (expected 9, join does not multiply rows)"
      $exp = @{ 1 = @('2026/03/30', 2025); 2 = @('2026/03/31', 2026); 3 = @('2026/04/01', 2026); 4 = @('2026/07/01', $null); 5 = @($null, $null); 6 = @('2026/07/01', $null); 7 = @('2027/01/01', 2026); 8 = @('2027/04/01', 2027); 9 = @('2026/04/01', 2026) }
      # PX1 売上計上日 raw 2026-03-30 15:00Z => JST 3/31 ; PX2 3/31 15:00Z => 4/1 (rows below are checked on the shifted value)
      $exp[1][0] = '2026/03/31'; $exp[2][0] = '2026/04/01'
      foreach ($i in 1..9) {
        $dt = $loK.DataBodyRange.Cells($i, 9).Value2; $fy = $loK.DataBodyRange.Cells($i, 10).Value2
        $dtTxt = if ($dt -ne $null) { [datetime]::FromOADate($dt).ToString('yyyy/MM/dd') } else { $null }
        $e = $exp[$i]
        Assert ("$dtTxt" -eq "$($e[0])") "fixture PX$i 売上計上日(JST) = $dtTxt (expected $($e[0]))"
        Assert ("$fy" -eq "$($e[1])") "fixture PX$i 会計年度 = '$fy' (expected '$($e[1])')"
      }
      $sum = @{}; foreach ($i in 1..9) { $fy = $loK.DataBodyRange.Cells($i, 10).Value2; if ($fy -ne $null) { $sum["$fy"] += $loK.DataBodyRange.Cells($i, 8).Value2 } }
      Assert ($sum['2025'] -eq 1000000) "fixture FY2025 revenue = $($sum['2025']) (expected 1,000,000)"
      Assert ($sum['2026'] -eq 21000000) "fixture FY2026 revenue = $($sum['2026']) (expected 2M+3M+7M+9M = 21,000,000)"
      Assert ($sum['2027'] -eq 8000000) "fixture FY2027 revenue = $($sum['2027']) (expected 8,000,000)"
    }
    'negative' {
      $ws = $wb.Worksheets.Add()
      $bad = "let`n  Source = SharePoint.Tables(""$url"", [ApiVersion = 15]),`n  L = Source{[Title = ""存在しないList""]}[Items]`nin`n  L"
      [void](LoadQuery $wb 'neg' $bad $ws 'T_neg')     # must throw => caught below => exit 1
      L 'negative test: query on a non-existent List did NOT fail (unexpected)'; $script:Fail = $true
    }
    default { throw "unknown mode '$Mode'" }
  }
}
catch { L "ERR: $($_.Exception.Message)"; $script:Fail = $true }
finally {
  try { if ($wb) { $wb.Close($false) } } catch { L "cleanup: $($_.Exception.Message)" }
  try { if ($xl) { $xl.Quit(); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($xl) } } catch {}
  if ($tmp -and (Test-Path -LiteralPath $tmp)) { Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue }
  L "result=$(if ($script:Fail) { 'FAIL' } else { 'PASS' }) ended=$(Get-Date -Format s)"
  if ($Out) { $log | Out-File -FilePath $Out -Encoding utf8 }
}
if ($script:Fail) { exit 1 } else { exit 0 }
