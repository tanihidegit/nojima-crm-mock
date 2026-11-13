# refresh_guard.ps1 と build_v3.ps1 test の「偽PASS防止」を検証する。原本は変更せず、一時複製のみ使用（Exit 0 = 全期待どおり）
# 1-3: 更新を模擬する決定的テスト（認証不要）／ 4: この環境の実挙動（認証OKならexit 0、認証NGならREFRESH_NOT_EXECUTEDでexit 1 となる整合性）
param([string]$Src = (Join-Path $PSScriptRoot '..\野島建設CRM_統合ダッシュボード_v3.xlsx'))
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'refresh_guard.ps1')
$Src = (Resolve-Path -LiteralPath $Src).Path
$srcHash = (Get-FileHash -LiteralPath $Src -Algorithm SHA256).Hash
$tmp = Join-Path $env:TEMP ("refresh_guard_test_" + (Get-Date -Format 'HHmmss'))
New-Item -ItemType Directory $tmp | Out-Null
$script:Bad = 0
function Check($ok, $msg) { if ($ok) { "PASS: $msg" } else { "FAIL: $msg"; $script:Bad++ } }

$xl = $null; $wb = $null
try {
  $xl = New-Object -ComObject Excel.Application
  $xl.Visible = $false; $xl.DisplayAlerts = $false
  $copy = Join-Path $tmp 'case123.xlsx'
  Copy-Item -LiteralPath $Src $copy
  $wb = $xl.Workbooks.Open($copy)

  # 1. 失敗系: 更新が走らない（認証エラー握りつぶし・キャッシュ残存）→ 5シートすべて未更新と判定
  $names = @('顧客', '商談', '契約', '工事', 'ToDo')
  $orig = @{}; foreach ($n in $names) { $orig[$n] = $wb.Worksheets.Item($n).Cells.Item(2, 2).Value2 }
  $map = Set-RefreshSentinels $wb
  $bad = @(Get-UnrefreshedSheets $wb $map)
  Check ($bad.Count -eq 5) "失敗系: 更新なし → 未更新5シート検出 (検出=$($bad -join ','))"

  # 2. 部分失敗: 1シートだけ未更新（工事）→ 工事のみ検出
  foreach ($n in $names | Where-Object { $_ -ne '工事' }) { $wb.Worksheets.Item($n).Cells.Item(2, 2).Value2 = $orig[$n] }
  $bad = @(Get-UnrefreshedSheets $wb $map)
  Check ($bad.Count -eq 1 -and $bad[0] -eq '工事') "部分失敗: 工事のみ未更新を検出 (検出=$($bad -join ','))"

  # 3. 正常系: 全シートがサーバー値で上書きされた状態を模擬 → 未更新なし
  $wb.Worksheets.Item('工事').Cells.Item(2, 2).Value2 = $orig['工事']
  $bad = @(Get-UnrefreshedSheets $wb $map)
  Check ($bad.Count -eq 0) "正常系: 全シート上書き → 未更新なし"
  $wb.Close($false); $wb = $null
} catch { "EXCEPTION: $($_.Exception.Message)"; $script:Bad++ }
finally {
  if ($wb) { try { $wb.Close($false) } catch {} }
  if ($xl) { $xl.Quit(); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($xl) }
}

# 4. 実環境: build_v3.ps1 -Mode test を一時複製に対して実行し、結果の整合性を確認
$copy4 = Join-Path $tmp 'case4.xlsx'
Copy-Item -LiteralPath $Src $copy4
$out = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'build_v3.ps1') -Mode test -Dst $copy4 2>&1
$ec = $LASTEXITCODE
$text = $out -join "`n"
$notExec = $text -match 'REFRESH_NOT_EXECUTED'
$pass = @($out | Where-Object { $_ -match '^PASS' }).Count
$fail = @($out | Where-Object { $_ -match '^FAIL' }).Count
if ($ec -eq 0) {
  Check ($pass -ge 57 -and $fail -eq 0 -and -not $notExec) "実環境: 認証OK → exit 0, PASS=$pass (センチネル確認含む57), FAIL=0"
} else {
  Check ($notExec -and $fail -ge 1) "実環境: 更新未実行 → exit $ec, REFRESH_NOT_EXECUTED で中止（偽PASSなし, FAIL=$fail）"
  "INFO: 実環境は更新未実行（認証エラー／キャッシュ残存）。Lists最新値での検証は資格情報が有効な端末で再実施が必要"
}

# 原本不変
Check ((Get-FileHash -LiteralPath $Src -Algorithm SHA256).Hash -eq $srcHash) "原本SHA256不変 ($($srcHash.Substring(0,8))…)"
"tmp=$tmp"
if ($script:Bad -gt 0) { exit 1 } else { exit 0 }
