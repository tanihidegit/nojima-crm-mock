# Build integrated dashboard v3 as a NEW file from a copy of v2 (v2 is never modified). Excel desktop COM.
# Adds sheet 統合ダッシュボード (formulas only, reads existing 5 query tables). No SharePoint writes.
# Modes: build -Src <v2.xlsx> -Dst <v3.xlsx> | test -Dst <v3.xlsx> (RefreshAll on the file then assert; saves)
param([string]$Mode, [string]$Src, [string]$Dst)
$ErrorActionPreference = 'Stop'
$site = 'https://nojimak.sharepoint.com/sites/nojima-crm-mock'
$S = '統合ダッシュボード'
$script:Fail = $false
function Assert($c, $m) { if ($c) { "PASS: $m" } else { "FAIL: $m"; $script:Fail = $true } }
$xl = $null
try {
  $xl = New-Object -ComObject Excel.Application; $xl.Visible = $false; $xl.DisplayAlerts = $false
  if ($Mode -eq 'build') {
    if (Test-Path -LiteralPath $Dst) { throw "Dst exists (no overwrite): $Dst" }
    Copy-Item -LiteralPath $Src -Destination $Dst
    $wb = $xl.Workbooks.Open($Dst)
    $ws = $wb.Worksheets.Add($wb.Worksheets.Item(1)); $ws.Name = $S
    $ws.Cells.Font.Name = 'Meiryo UI'; $ws.Cells.Font.Size = 10
    $navy = 0x79561F; $orange = 0x317DED; $gray = 0x7F7F7F   # BGR
    function Hdr($r, $text, $color) { $c = $ws.Range("A$r"); $c.Value2 = $text; $c.Font.Bold = $true; $c.Font.Size = 11; $c.Font.Color = $color }
    function Cols($r, $names) { for ($i = 0; $i -lt $names.Count; $i++) { $c = $ws.Cells.Item($r, $i + 1); $c.Value2 = $names[$i]; $c.Font.Bold = $true; $c.Interior.Color = 0xF2F2F2 } }
    $K = '工事!$K$2:$K$1000'; $F = '工事!$F$2:$F$1000'; $G = '工事!$G$2:$G$1000'; $H = '工事!$H$2:$H$1000'
    $DF = '商談!$D$2:$D$1000'; $DE = '商談!$E$2:$E$1000'; $DP = '商談!$F$2:$F$1000'
    $TF = 'ToDo!$F$2:$F$1000'; $TD = 'ToDo!$D$2:$D$1000'
    $ws.Range('A1').Value2 = '野島建設CRM 統合ダッシュボード（架空データ）'; $ws.Range('A1').Font.Size = 16; $ws.Range('A1').Font.Bold = $true
    $ws.Range('A2').Value2 = '■実績売上＝完成引渡済のみ計上。■施工中契約額・商談見込額は未計上（実績に含めない）。会計年度 4/1〜3/31。更新: データ→すべて更新（デスクトップExcel）。'
    $ws.Range('A2').Font.Color = $gray
    # KPI
    $lab = '実績売上（計上済）', '施工中契約額（未計上）', '商談見込額（未計上）', '未完了ToDo（件）', 'データ不備（要0）'
    $frm = '=ダッシュボード!B9', "=SUMIFS($K,$F,""施工中"")", "=SUMIFS($DE,$DF,""見込"")+SUMIFS($DE,$DF,""提案"")+SUMIFS($DE,$DF,""見積"")", "=COUNTIFS($TF,""<>完了"",$TF,""<>"")", '=ダッシュボード!B32'
    $col = $navy, $orange, $gray, 0x404040, 0x404040
    for ($i = 0; $i -lt 5; $i++) {
      $a = $ws.Cells.Item(4, $i + 1); $a.Value2 = $lab[$i]; $a.Font.Size = 9; $a.Font.Color = $col[$i]; $a.Font.Bold = $true
      $v = $ws.Cells.Item(5, $i + 1); $v.Formula = $frm[$i]; $v.Font.Size = 14; $v.Font.Bold = $true; $v.Font.Color = $col[$i]
      $v.NumberFormat = $(if ($i -le 2) { '¥#,##0' } else { '0' }); $v.HorizontalAlignment = -4131
      $ws.Range($ws.Cells.Item(4, $i + 1), $ws.Cells.Item(5, $i + 1)).Borders.Item(9).Color = $col[$i]
    }
    # 年度別実績売上
    Hdr 7 '年度別 実績売上（計上済）' $navy; Cols 8 @('会計年度', '実績売上', '件数')
    foreach ($i in 0..2) { $r = 9 + $i; $ws.Range("A$r").Formula = "=ダッシュボード!A$(6 + $i)"; $ws.Range("A$r").NumberFormat = '"FY"0'; $ws.Range("B$r").Formula = "=ダッシュボード!B$(6 + $i)"; $ws.Range("C$r").Formula = "=ダッシュボード!C$(6 + $i)" }
    $ws.Range('B9:B11').NumberFormat = '¥#,##0'
    # 担当者別
    Hdr 13 '担当者別 売上・仕事量' $navy; Cols 14 @('担当者', '実績売上', '施工中契約額', '見込商談額', '施工中件数', '見込商談件数', '未完了ToDo', '仕事量(件)')
    foreach ($i in 0..2) { $r = 15 + $i
      $ws.Range("A$r").Formula = "=ダッシュボード!A$(13 + $i)"
      $ws.Range("B$r").Formula = "=SUMIFS($H,$G,`$A$r,$F,""完成引渡済"")"
      $ws.Range("C$r").Formula = "=SUMIFS($K,$G,`$A$r,$F,""施工中"")"
      $ws.Range("D$r").Formula = "=SUMIFS($DE,$DP,`$A$r,$DF,""見込"")+SUMIFS($DE,$DP,`$A$r,$DF,""提案"")+SUMIFS($DE,$DP,`$A$r,$DF,""見積"")"
      $ws.Range("E$r").Formula = "=COUNTIFS($G,`$A$r,$F,""施工中"")"
      $ws.Range("F$r").Formula = "=COUNTIFS($DP,`$A$r,$DF,""見込"")+COUNTIFS($DP,`$A$r,$DF,""提案"")+COUNTIFS($DP,`$A$r,$DF,""見積"")"
      $ws.Range("G$r").Formula = "=COUNTIFS($TD,`$A$r,$TF,""<>完了"")"
      $ws.Range("H$r").Formula = "=E$r+F$r+G$r" }
    $ws.Range('A18').Value2 = '合計'; foreach ($c in 'B','C','D','E','F','G','H') { $ws.Range("${c}18").Formula = "=SUM(${c}15:${c}17)" }; $ws.Range('A18:H18').Font.Bold = $true
    $ws.Range('C14:D14').Font.Color = $orange; $ws.Range('B15:D18').NumberFormat = '¥#,##0'
    # 工事進捗
    Hdr 20 '工事進捗' $navy; Cols 21 @('工事状況', '件数', '契約額')
    $st = '計画', '施工中', '完成引渡済'
    foreach ($i in 0..2) { $r = 22 + $i; $ws.Range("A$r").Value2 = $st[$i]; $ws.Range("B$r").Formula = "=COUNTIFS($F,A$r)"; $ws.Range("C$r").Formula = "=SUMIFS($K,$F,A$r)" }
    $ws.Range('C22:C24').NumberFormat = '¥#,##0'; $ws.Range('A25').Value2 = '※計画・施工中の契約額は未計上。完成引渡済のみ実績売上。'; $ws.Range('A25').Font.Color = $gray
    # 商談状況
    Hdr 27 '商談状況' $navy; Cols 28 @('フェーズ', '件数', '見込金額', '区分')
    $ph = '見込', '提案', '見積', '受注', '失注'; $kb = '見込（未計上）', '見込（未計上）', '見込（未計上）', '契約化済', '失注'
    foreach ($i in 0..4) { $r = 29 + $i; $ws.Range("A$r").Value2 = $ph[$i]; $ws.Range("B$r").Formula = "=COUNTIFS($DF,A$r)"; $ws.Range("C$r").Formula = "=SUMIFS($DE,$DF,A$r)"; $ws.Range("D$r").Value2 = $kb[$i] }
    $ws.Range('C29:C33').NumberFormat = '¥#,##0'
    # 導線
    $ws.Range('A35').Value2 = '導線:'; $ws.Range('A35').Font.Bold = $true
    $lk = @(@('顧客','Lists/List'), @('商談','Lists/List1'), @('契約','Lists/List2'), @('工事','Lists/List3'), @('ToDo','Lists/ToDo'))
    for ($i = 0; $i -lt 5; $i++) { [void]$ws.Hyperlinks.Add($ws.Cells.Item(35, $i + 2), "$site/$($lk[$i][1])/AllItems.aspx", '', "$($lk[$i][0])を開く", $lk[$i][0]) }
    # 顧客所在地（富山県東部）
    $ws.Range('A37').Value2 = '顧客（架空・所在地）'; $ws.Range('A37').Font.Bold = $true
    foreach ($i in 0..4) { $r = 38 + $i; $ws.Range("A$r").Formula = "=顧客!B$(2 + $i)"; $ws.Range("B$r").Formula = "=顧客!E$(2 + $i)" }
    $ws.Columns.Item(1).ColumnWidth = 22; foreach ($c in 2..8) { $ws.Columns.Item($c).ColumnWidth = 14 }; $ws.Columns.Item(9).ColumnWidth = 3
    # charts (right side, column J)
    function MkChart($type, $l, $t, $title) { $sh = $ws.Shapes.AddChart2(201, $type, $l, $t, 300, 190); $ch = $sh.Chart
      while ($ch.SeriesCollection().Count -gt 0) { $ch.SeriesCollection(1).Delete() | Out-Null }
      $ch.HasTitle = $true; $ch.ChartTitle.Text = $title; $ch.ChartTitle.Font.Size = 10; return $ch }
    function AddSer($ch, $name, $xr, $yr, $color) { $s = $ch.SeriesCollection().NewSeries(); $s.Name = $name; $s.XValues = $ws.Range($xr); $s.Values = $ws.Range($yr); $s.Format.Fill.ForeColor.RGB = $color }
    $L = $ws.Range('J4').Left
    $c1 = MkChart 51 $L 50 '年度別 実績売上（計上済）'; AddSer $c1 '実績売上' 'A9:A11' 'B9:B11' $navy; $c1.HasLegend = $false
    $c2 = MkChart 52 ($L + 310) 50 '担当者別 売上（実績／施工中／見込）'; AddSer $c2 '実績売上（計上済）' 'A15:A17' 'B15:B17' $navy; AddSer $c2 '施工中契約額（未計上）' 'A15:A17' 'C15:C17' $orange; AddSer $c2 '見込商談額（未計上）' 'A15:A17' 'D15:D17' 0xBFBFBF; $c2.HasLegend = $true; $c2.Legend.Position = -4107; $c2.Legend.Font.Size = 8
    $c3 = MkChart 51 $L 250 '工事進捗（件数）'; AddSer $c3 '件数' 'A22:A24' 'B22:B24' $orange; $c3.HasLegend = $false
    $c4 = MkChart 58 ($L + 310) 250 '担当者別 仕事量（件）'; AddSer $c4 '施工中工事' 'A15:A17' 'E15:E17' $orange; AddSer $c4 '見込商談' 'A15:A17' 'F15:F17' 0xBFBFBF; AddSer $c4 '未完了ToDo' 'A15:A17' 'G15:G17' $navy; $c4.HasLegend = $true; $c4.Legend.Position = -4107; $c4.Legend.Font.Size = 8
    $ws.Activate(); $xl.ActiveWindow.DisplayGridlines = $false; $xl.ActiveWindow.Zoom = 80
    $ws.Range('A1').Select() | Out-Null
    $xl.CalculateFull(); $wb.Save(); $wb.Close($true); "built $Dst"
  }
  elseif ($Mode -eq 'test') {
    $wb = $xl.Workbooks.Open($Dst); $wb.RefreshAll(); $xl.CalculateUntilAsyncQueriesDone(); $xl.CalculateFull()
    $ws = $wb.Worksheets.Item($S)
    $exp = [ordered]@{ A5 = 71800000; B5 = 16500000; C5 = 4200000; D5 = 4; E5 = 0
      B9 = 8800000; B10 = 63000000; B11 = 0; C9 = 1; C10 = 2
      B15 = 8800000; C15 = 16500000; D15 = 0; E15 = 1; F15 = 0; G15 = 2; H15 = 3
      B16 = 23000000; C16 = 0; D16 = 4200000; E16 = 0; F16 = 1; G16 = 2; H16 = 3
      B17 = 40000000; C17 = 0; D17 = 0; E17 = 0; F17 = 0; G17 = 0; H17 = 0
      B18 = 71800000; C18 = 16500000; D18 = 4200000; H18 = 6
      B22 = 0; B23 = 1; C23 = 16500000; B24 = 3; C24 = 71800000
      B29 = 0; B30 = 0; B31 = 1; C31 = 4200000; B32 = 4; C32 = 87000000; B33 = 1; C33 = 6000000 }
    foreach ($k in $exp.Keys) { $v = $ws.Range($k).Value2; Assert ($v -eq $exp[$k]) "$k = $v (expected $($exp[$k]))" }
    Assert ($ws.Range('B18').Value2 -eq $wb.Worksheets.Item('ダッシュボード').Range('B9').Value2) '担当者合計 = ダッシュボード合計売上'
    Assert (($ws.Range('B29').Value2 + $ws.Range('B30').Value2 + $ws.Range('B31').Value2 + $ws.Range('B32').Value2 + $ws.Range('B33').Value2) -eq 6) '商談件数合計 = 6'
    $wb.Save(); $wb.Close($true)
  } else { throw "unknown mode" }
} catch { "EXCEPTION: $($_.Exception.Message)"; $script:Fail = $true }
finally { if ($xl) { $xl.Quit() } }
if ($script:Fail) { exit 1 } else { exit 0 }
