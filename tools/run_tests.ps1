# Runs all v2 tests against the built workbook and records exit codes. Exit 0 only if every expectation holds.
param([string]$Xlsx = (Join-Path $PSScriptRoot '..\野島建設CRM_売上ダッシュボード_v2.xlsx'), [string]$EvDir = (Join-Path $PSScriptRoot '..\evidence'))
$f = Join-Path $PSScriptRoot 'build_v2.ps1'; $bad = 0; $res = @()
$tests = @(@('verify','02_verify_refresh.txt',0), @('downstream','03_downstream_formula_test.txt',0), @('fixture','04_fixture_query_transform.txt',0), @('negative','05_negative_bad_list.txt',1))
foreach ($t in $tests) {
  & powershell -NoProfile -ExecutionPolicy Bypass -File $f -Mode $t[0] -Xlsx $Xlsx -Out (Join-Path $EvDir $t[1]) | Out-Null; $ec = $LASTEXITCODE
  $ok = ($ec -eq $t[2]); if (-not $ok) { $bad++ }; $res += "$($t[0]): exit=$ec expected=$($t[2]) -> $(if ($ok) {'OK'} else {'UNEXPECTED'})"
}
& powershell -NoProfile -ExecutionPolicy Bypass -File $f -Mode verify -Xlsx (Join-Path $EvDir 'no_such_file.xlsx') -Out (Join-Path $EvDir '06_negative_bad_path.txt') | Out-Null; $ec = $LASTEXITCODE
$ok = ($ec -eq 1); if (-not $ok) { $bad++ }; $res += "bad-path: exit=$ec expected=1 -> $(if ($ok) {'OK'} else {'UNEXPECTED'})"
$res += "workbook sha256 after tests: $((Get-FileHash -LiteralPath $Xlsx -Algorithm SHA256).Hash)"
$res | Out-File (Join-Path $EvDir '00_exit_codes.txt') -Encoding utf8; $res
if ($bad) { exit 1 } else { exit 0 }