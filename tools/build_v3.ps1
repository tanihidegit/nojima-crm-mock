# Excel v2 の複製から統合ダッシュボード v3 を新規生成・検証するスクリプト（v2 原本は一切変更しない）
# シート「統合ダッシュボード」を追加し、既存5クエリテーブルを数式参照する（SharePoint への書き込みなし）
# モード: build -Src <v2.xlsx> -Dst <v3.xlsx> | test -Dst <v3.xlsx>
param([string]$Mode, [string]$Src, [string]$Dst)
$ErrorActionPreference = 'Stop'
$site = 'https://nojimak.sharepoint.com/sites/nojima-crm-mock'
$S = '統合ダッシュボード'
$yenFmt = "$([char]0x00A5)#,##0"
$script:Fail = $false
. (Join-Path $PSScriptRoot 'refresh_guard.ps1')
function Assert($condition, $message) {
  if ($condition) { "PASS: $message" } else { "FAIL: $message"; $script:Fail = $true }
}

$xl = $null
$wb = $null
try {
  $xl = New-Object -ComObject Excel.Application
  $xl.Visible = $false
  $xl.DisplayAlerts = $false

  if ($Mode -eq 'build') {
    if (Test-Path -LiteralPath $Dst) { throw "Dst exists (no overwrite): $Dst" }
    Copy-Item -LiteralPath $Src -Destination $Dst
    $wb = $xl.Workbooks.Open($Dst)
    $ws = $wb.Worksheets.Add($wb.Worksheets.Item(1))
    $ws.Name = $S
    $ws.Cells.Font.Name = 'Meiryo UI'
    $ws.Cells.Font.Size = 10

    # 配色定義（BGR形式: 紺=実績、橙=施工中、灰=見込）
    $navy = 0x79561F
    $orange = 0x317DED
    $gray = 0x7F7F7F

    function Set-SectionHeader($rowIdx, $text, $color) {
      $cell = $ws.Range("A$rowIdx")
      $cell.Value2 = $text
      $cell.Font.Bold = $true
      $cell.Font.Size = 11
      $cell.Font.Color = $color
    }
    function Set-TableColumns($rowIdx, $names) {
      for ($idx = 0; $idx -lt $names.Count; $idx++) {
        $cell = $ws.Cells.Item($rowIdx, $idx + 1)
        $cell.Value2 = $names[$idx]
        $cell.Font.Bold = $true
        $cell.Interior.Color = 0xF2F2F2
      }
    }

    # 参照範囲の定義（ループ変数との衝突を避けるため明確な英語変数名を使用）
    $projContractAmt = '工事!$K$2:$K$1000'
    $projStatus      = '工事!$F$2:$F$1000'
    $projOwner       = '工事!$G$2:$G$1000'
    $projRevAmt      = '工事!$H$2:$H$1000'
    $projRevDate     = '工事!$I$2:$I$1000'
    $projFiscalYear  = '工事!$J$2:$J$1000'
    $dealPhase       = '商談!$D$2:$D$1000'
    $dealExpectedAmt = '商談!$E$2:$E$1000'
    $dealOwner       = '商談!$F$2:$F$1000'
    $todoStatus      = 'ToDo!$F$2:$F$1000'
    $todoOwner       = 'ToDo!$D$2:$D$1000'

    # タイトル・注記
    $ws.Range('A1').Value2 = '野島建設CRM 統合ダッシュボード（架空データ）'
    $ws.Range('A1').Font.Size = 16
    $ws.Range('A1').Font.Bold = $true
    $ws.Range('A2').Value2 = '■実績売上＝完成引渡済のみ計上。■施工中契約額・商談見込額は未計上（実績に含めない）。会計年度 4/1〜3/31。更新: データ→すべて更新（デスクトップExcel）。'
    $ws.Range('A2').Font.Color = $gray

    # KPI（5項目: 異常値を隠さずデータ不備 E5 として検出する）
    $kpiLabels = '実績売上（計上済）', '施工中契約額（未計上）', '商談見込額（未計上）', '未完了ToDo（件）', 'データ不備（要0）'
    $defectFormula = "=ダッシュボード!B32+COUNTIFS($projStatus,""完成引渡済"",$projFiscalYear,""<2025"")+COUNTIFS($projStatus,""完成引渡済"",$projFiscalYear,"">2027"")+COUNTIFS($projStatus,""完成引渡済"",$projRevDate,""<>"" ,$projRevAmt,""<>"" ,$projFiscalYear,"""")+COUNTIFS($todoOwner,""<>"" ,$todoStatus,"""")+COUNTIFS($todoStatus,""<>"" ,$todoOwner,"""")"
    $kpiFormulas = @(
      '=SUM(B9:B11)',
      "=SUMIFS($projContractAmt,$projStatus,""施工中"")",
      "=SUMIFS($dealExpectedAmt,$dealPhase,""見込"")+SUMIFS($dealExpectedAmt,$dealPhase,""提案"")+SUMIFS($dealExpectedAmt,$dealPhase,""見積"")",
      "=COUNTIFS($todoStatus,""<>完了"",$todoStatus,""<>"")",
      $defectFormula
    )
    $kpiColors = $navy, $orange, $gray, 0x404040, 0x404040
    for ($idx = 0; $idx -lt 5; $idx++) {
      $hdrCell = $ws.Cells.Item(4, $idx + 1)
      $hdrCell.Value2 = $kpiLabels[$idx]
      $hdrCell.Font.Size = 9
      $hdrCell.Font.Color = $kpiColors[$idx]
      $hdrCell.Font.Bold = $true
      $valCell = $ws.Cells.Item(5, $idx + 1)
      $valCell.Formula = $kpiFormulas[$idx]
      $valCell.Font.Size = 14
      $valCell.Font.Bold = $true
      $valCell.Font.Color = $kpiColors[$idx]
      $valCell.NumberFormat = $(if ($idx -le 2) { $yenFmt } else { '0' })
      $valCell.HorizontalAlignment = -4131
      $ws.Range($ws.Cells.Item(4, $idx + 1), $ws.Cells.Item(5, $idx + 1)).Borders.Item(9).Color = $kpiColors[$idx]
    }

    # 年度別実績売上（完成引渡済 かつ 売上計上日あり かつ FY2025〜2027）
    Set-SectionHeader 7 '年度別 実績売上（計上済）' $navy
    Set-TableColumns 8 @('会計年度', '実績売上', '件数')
    foreach ($idx in 0..2) {
      $rowIdx = 9 + $idx
      $ws.Range("A$rowIdx").Formula = "=ダッシュボード!A$(6 + $idx)"
      $ws.Range("A$rowIdx").NumberFormat = '"FY"0'
      $ws.Range("B$rowIdx").Formula = "=SUMIFS($projRevAmt,$projFiscalYear,A$rowIdx,$projStatus,""完成引渡済"",$projRevDate,""<>"")"
      $ws.Range("C$rowIdx").Formula = "=COUNTIFS($projFiscalYear,A$rowIdx,$projStatus,""完成引渡済"",$projRevDate,""<>"")"
    }
    $ws.Range('B9:B11').NumberFormat = $yenFmt

    # 担当者別 売上・仕事量（売上計上日空欄・FY2025〜2027範囲外・状況空欄ToDoを集計ガードで除外）
    Set-SectionHeader 13 '担当者別 売上・仕事量' $navy
    Set-TableColumns 14 @('担当者', '実績売上', '施工中契約額', '見込商談額', '施工中件数', '見込商談件数', '未完了ToDo', '仕事量(件)')
    foreach ($idx in 0..2) {
      $rowIdx = 15 + $idx
      $ws.Range("A$rowIdx").Formula = "=ダッシュボード!A$(13 + $idx)"
      $ws.Range("B$rowIdx").Formula = "=SUMIFS($projRevAmt,$projOwner,`$A$rowIdx,$projStatus,""完成引渡済"",$projRevDate,""<>"" ,$projFiscalYear,"">=2025"",$projFiscalYear,""<=2027"")"
      $ws.Range("C$rowIdx").Formula = "=SUMIFS($projContractAmt,$projOwner,`$A$rowIdx,$projStatus,""施工中"")"
      $ws.Range("D$rowIdx").Formula = "=SUMIFS($dealExpectedAmt,$dealOwner,`$A$rowIdx,$dealPhase,""見込"")+SUMIFS($dealExpectedAmt,$dealOwner,`$A$rowIdx,$dealPhase,""提案"")+SUMIFS($dealExpectedAmt,$dealOwner,`$A$rowIdx,$dealPhase,""見積"")"
      $ws.Range("E$rowIdx").Formula = "=COUNTIFS($projOwner,`$A$rowIdx,$projStatus,""施工中"")"
      $ws.Range("F$rowIdx").Formula = "=COUNTIFS($dealOwner,`$A$rowIdx,$dealPhase,""見込"")+COUNTIFS($dealOwner,`$A$rowIdx,$dealPhase,""提案"")+COUNTIFS($dealOwner,`$A$rowIdx,$dealPhase,""見積"")"
      $ws.Range("G$rowIdx").Formula = "=COUNTIFS($todoOwner,`$A$rowIdx,$todoStatus,""<>完了"",$todoStatus,""<>"")"
      $ws.Range("H$rowIdx").Formula = "=E$rowIdx+F$rowIdx+G$rowIdx"
    }
    $ws.Range('A18').Value2 = '合計'
    foreach ($colChar in 'B','C','D','E','F','G','H') {
      $ws.Range("${colChar}18").Formula = "=SUM(${colChar}15:${colChar}17)"
    }
    $ws.Range('A18:H18').Font.Bold = $true
    $ws.Range('C14:D14').Font.Color = $orange
    $ws.Range('B15:D18').NumberFormat = $yenFmt

    # 工事進捗
    Set-SectionHeader 20 '工事進捗' $navy
    Set-TableColumns 21 @('工事状況', '件数', '契約額')
    $statuses = '計画', '施工中', '完成引渡済'
    foreach ($idx in 0..2) {
      $rowIdx = 22 + $idx
      $ws.Range("A$rowIdx").Value2 = $statuses[$idx]
      $ws.Range("B$rowIdx").Formula = "=COUNTIFS($projStatus,A$rowIdx)"
      $ws.Range("C$rowIdx").Formula = "=SUMIFS($projContractAmt,$projStatus,A$rowIdx)"
    }
    $ws.Range('C22:C24').NumberFormat = $yenFmt
    $ws.Range('A25').Value2 = '※計画・施工中の契約額は未計上。完成引渡済のみ実績売上。'
    $ws.Range('A25').Font.Color = $gray

    # 商談状況
    Set-SectionHeader 27 '商談状況' $navy
    Set-TableColumns 28 @('フェーズ', '件数', '見込金額', '区分')
    $phases = '見込', '提案', '見積', '受注', '失注'
    $categories = '見込（未計上）', '見込（未計上）', '見込（未計上）', '契約化済', '失注'
    foreach ($idx in 0..4) {
      $rowIdx = 29 + $idx
      $ws.Range("A$rowIdx").Value2 = $phases[$idx]
      $ws.Range("B$rowIdx").Formula = "=COUNTIFS($dealPhase,A$rowIdx)"
      $ws.Range("C$rowIdx").Formula = "=SUMIFS($dealExpectedAmt,$dealPhase,A$rowIdx)"
      $ws.Range("D$rowIdx").Value2 = $categories[$idx]
    }
    $ws.Range('C29:C33').NumberFormat = $yenFmt

    # Lists 導線リンク
    $ws.Range('A35').Value2 = '導線:'
    $ws.Range('A35').Font.Bold = $true
    $links = @(@('顧客','Lists/List'), @('商談','Lists/List1'), @('契約','Lists/List2'), @('工事','Lists/List3'), @('ToDo','Lists/ToDo'))
    for ($idx = 0; $idx -lt 5; $idx++) {
      [void]$ws.Hyperlinks.Add($ws.Cells.Item(35, $idx + 2), "$site/$($links[$idx][1])/AllItems.aspx", '', "$($links[$idx][0])を開く", $links[$idx][0])
    }

    # 顧客所在地
    $ws.Range('A37').Value2 = '顧客（架空・所在地）'
    $ws.Range('A37').Font.Bold = $true
    foreach ($idx in 0..4) {
      $rowIdx = 38 + $idx
      $ws.Range("A$rowIdx").Formula = "=顧客!B$(2 + $idx)"
      $ws.Range("B$rowIdx").Formula = "=顧客!E$(2 + $idx)"
    }

    # 列幅設定（B5:C5 の ####### 表示を完全に防止し、1366×768 でも右列グラフが見切れない幅に最適化）
    $ws.Columns.Item(1).ColumnWidth = 23.5
    $ws.Columns.Item(2).ColumnWidth = 21.0
    $ws.Columns.Item(3).ColumnWidth = 19.5
    $ws.Columns.Item(4).ColumnWidth = 13.5
    $ws.Columns.Item(5).ColumnWidth = 13.0
    $ws.Columns.Item(6).ColumnWidth = 11.0
    $ws.Columns.Item(7).ColumnWidth = 10.0
    $ws.Columns.Item(8).ColumnWidth = 9.5
    $ws.Columns.Item(9).ColumnWidth = 1.0

    $xl.CalculateFull()

    # グラフ4点（右側 J列起点: Chart 2 は集合縦棒 51、Chart 4 は横積上棒 58 + Overlap 100 で重なり解消）
    function New-DashboardChart($chartType, $leftPt, $topPt, $title) {
      $shape = $ws.Shapes.AddChart2(-1, $chartType, $leftPt, $topPt, 260, 185)
      $chart = $shape.Chart
      while ($chart.SeriesCollection().Count -gt 0) { $chart.SeriesCollection(1).Delete() | Out-Null }
      $chart.HasTitle = $true
      $chart.ChartTitle.Text = $title
      $chart.ChartTitle.Font.Size = 10
      return $chart
    }
    function Add-ChartSeries($chart, $seriesName, $xRange, $yRange, $color) {
      $series = $chart.SeriesCollection().NewSeries()
      $series.Name = $seriesName
      $series.XValues = $ws.Range($xRange)
      $series.Values = $ws.Range($yRange)
      $series.Format.Fill.ForeColor.RGB = $color
    }

    $leftBase = $ws.Range('J4').Left
    $c1 = New-DashboardChart 51 $leftBase 50 '年度別 実績売上（計上済）'
    Add-ChartSeries $c1 '実績売上' 'A9:A11' 'B9:B11' $navy
    $c1.HasLegend = $false
    $c1.Axes(2).TickLabels.NumberFormat = $yenFmt

    $c2 = New-DashboardChart 51 ($leftBase + 265) 50 '担当者別 売上（実績／施工中／見込）'
    Add-ChartSeries $c2 '実績(計上済)' 'A15:A17' 'B15:B17' $navy
    Add-ChartSeries $c2 '施工中(未計上)' 'A15:A17' 'C15:C17' $orange
    Add-ChartSeries $c2 '見込(未計上)' 'A15:A17' 'D15:D17' 0xBFBFBF
    $c2.ChartType = 51
    $c2.ChartGroups(1).Overlap = 0
    $c2.ChartGroups(1).GapWidth = 150
    $c2.Axes(2).TickLabels.NumberFormat = $yenFmt
    $c2.HasLegend = $true
    $c2.Legend.Position = -4107
    $c2.Legend.Font.Size = 8

    $c3 = New-DashboardChart 51 $leftBase 245 '工事進捗（件数）'
    Add-ChartSeries $c3 '件数' 'A22:A24' 'B22:B24' $orange
    $c3.HasLegend = $false
    $c3.Axes(2).MajorUnit = 1

    $c4 = New-DashboardChart 58 ($leftBase + 265) 245 '担当者別 仕事量（件）'
    Add-ChartSeries $c4 '施工中工事' 'A15:A17' 'E15:E17' $orange
    Add-ChartSeries $c4 '見込商談' 'A15:A17' 'F15:F17' 0xBFBFBF
    Add-ChartSeries $c4 '未完了ToDo' 'A15:A17' 'G15:G17' $navy
    $c4.ChartType = 58
    $c4.ChartGroups(1).Overlap = 100
    $c4.ChartGroups(1).GapWidth = 100
    $c4.Axes(2).MajorUnit = 1
    $c4.HasLegend = $true
    $c4.Legend.Position = -4107
    $c4.Legend.Font.Size = 8

    $ws.Activate()
    $xl.ActiveWindow.DisplayGridlines = $false
    $xl.ActiveWindow.Zoom = 80
    $ws.Range('A1').Select() | Out-Null
    $xl.CalculateFull()
    $wb.Save()
    $wb.Close($true)
    $wb = $null
    "built $Dst"
  }
  elseif ($Mode -eq 'test') {
    $wb = $xl.Workbooks.Open($Dst)
    foreach ($conn in $wb.Connections) {
      try { $conn.OLEDBConnection.BackgroundQuery = $false } catch {}
    }
    # RefreshAll は認証エラーでも例外を出さずキャッシュのまま完走する。センチネルが復元されなければ偽PASSを防ぐため中止する
    $sentinels = Set-RefreshSentinels $wb
    $wb.RefreshAll()
    $xl.CalculateUntilAsyncQueriesDone()
    $xl.CalculateFull()
    $unrefreshed = @(Get-UnrefreshedSheets $wb $sentinels)
    if ($unrefreshed.Count -gt 0) {
      "FAIL: 更新実行確認(センチネル復元) 未更新シート = $($unrefreshed -join ',')"
      throw "REFRESH_NOT_EXECUTED: サーバーからの再取得を確認できません（認証エラー／キャッシュ残存の可能性: $($unrefreshed -join ',')）。以降の検証は無効のため中止（保存なし）"
    }
    "PASS: 更新実行確認(センチネル復元) 5シートすべてサーバーから再取得"
    $ws = $wb.Worksheets.Item($S)

    $expected = [ordered]@{
      A5 = 71800000; B5 = 16500000; C5 = 4200000; D5 = 4; E5 = 0
      B9 = 8800000; B10 = 63000000; B11 = 0; C9 = 1; C10 = 2
      B15 = 8800000; C15 = 16500000; D15 = 0; E15 = 1; F15 = 0; G15 = 2; H15 = 3
      B16 = 23000000; C16 = 0; D16 = 4200000; E16 = 0; F16 = 1; G16 = 2; H16 = 3
      B17 = 40000000; C17 = 0; D17 = 0; E17 = 0; F17 = 0; G17 = 0; H17 = 0
      B18 = 71800000; C18 = 16500000; D18 = 4200000; H18 = 6
      B22 = 0; B23 = 1; C23 = 16500000; B24 = 3; C24 = 71800000
      B29 = 0; B30 = 0; B31 = 1; C31 = 4200000; B32 = 4; C32 = 87000000; B33 = 1; C33 = 6000000
    }
    foreach ($key in $expected.Keys) {
      $val = $ws.Range($key).Value2
      Assert ($val -eq $expected[$key]) "$key = $val (expected $($expected[$key]))"
    }
    Assert ($ws.Range('B18').Value2 -eq $wb.Worksheets.Item('ダッシュボード').Range('B9').Value2) '担当者合計 = ダッシュボード合計売上'
    Assert (($ws.Range('B29').Value2 + $ws.Range('B30').Value2 + $ws.Range('B31').Value2 + $ws.Range('B32').Value2 + $ws.Range('B33').Value2) -eq 6) '商談件数合計 = 6'

    # 表示・グラフ設定の検証（####### 表示や数式エラーが0件であること）
    $hashOrErrorCount = 0
    foreach ($cell in $ws.UsedRange.Cells) {
      if ($cell.Text -match '^#') { $hashOrErrorCount++ }
    }
    Assert ($hashOrErrorCount -eq 0) "表示異常(######)・数式エラー = $hashOrErrorCount (expected 0)"
    $ch2 = $ws.ChartObjects(2).Chart
    $ch4 = $ws.ChartObjects(4).Chart
    Assert ($ch2.ChartType -eq 51 -and $ch2.ChartGroups(1).Overlap -eq 0) 'Chart2 = 集合縦棒(51), Overlap = 0'
    Assert ($ch4.ChartType -eq 58 -and $ch4.ChartGroups(1).Overlap -eq 100) 'Chart4 = 横積上棒(58), Overlap = 100'

    # 正常更新状態を保存
    $wb.Save()

    # 集計ガード・異常値検出テスト（インメモリのみ・保存しない）
    $wsProj = $wb.Worksheets.Item('工事')
    $wsTodo = $wb.Worksheets.Item('ToDo')

    # Guard 1: 売上計上日が空欄の完成引渡済工事（売上計上せず、A5==B18 を維持し、E5 でデータ不備検出）
    $wsProj.Range('F5').Formula = '完成引渡済'
    $wsProj.Range('H5').Formula = '16500000'
    $xl.CalculateFull()
    Assert ($ws.Range('A5').Value2 -eq 71800000 -and $ws.Range('B18').Value2 -eq 71800000 -and $ws.Range('E5').Value2 -eq 1) "Guard1(売上計上日空欄の完成引渡済): A5=$($ws.Range('A5').Value2) B18=$($ws.Range('B18').Value2) E5=$($ws.Range('E5').Value2)"

    # Guard 2: FY2025〜2027範囲外(FY2028)の完成引渡済工事（売上計上せず、A5==B18 を維持し、E5 でデータ不備検出）
    $wsProj.Range('I5').Formula = '=DATE(2028,4,1)'
    $wsProj.Range('J5').Formula = '2028'
    $xl.CalculateFull()
    Assert ($ws.Range('A5').Value2 -eq 71800000 -and $ws.Range('B18').Value2 -eq 71800000 -and $ws.Range('E5').Value2 -eq 1) "Guard2(FY2025-2027範囲外の完成引渡済): A5=$($ws.Range('A5').Value2) B18=$($ws.Range('B18').Value2) E5=$($ws.Range('E5').Value2)"

    # P004 を元の施工中に戻し、Guard 3: 担当者あり・状況空欄の ToDo（未完了ToDoに含めず、D5==G18 を維持し、E5 でデータ不備検出）
    $wsProj.Range('F5').Formula = '施工中'
    $wsProj.Range('H5').ClearContents() | Out-Null
    $wsProj.Range('I5').ClearContents() | Out-Null
    $wsProj.Range('J5').ClearContents() | Out-Null
    $wsTodo.Range('D7').Formula = '佐藤一郎'
    $wsTodo.Range('F7').ClearContents() | Out-Null
    $xl.CalculateFull()
    Assert ($ws.Range('D5').Value2 -eq 4 -and $ws.Range('G18').Value2 -eq 4 -and $ws.Range('E5').Value2 -eq 1) "Guard3(担当者あり・状況空欄ToDo): D5=$($ws.Range('D5').Value2) G18=$($ws.Range('G18').Value2) E5=$($ws.Range('E5').Value2)"

    # 保存せずに閉じる（直前の $wb.Save() の正常状態が保持される）
    $wb.Close($false)
    $wb = $null
  } else {
    throw "unknown mode"
  }
} catch {
  "EXCEPTION: $($_.Exception.Message)"
  $script:Fail = $true
} finally {
  if ($wb) { try { $wb.Close($false) } catch {} }
  if ($xl) {
    $xl.Quit()
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($xl)
  }
}
if ($script:Fail) { exit 1 } else { exit 0 }
