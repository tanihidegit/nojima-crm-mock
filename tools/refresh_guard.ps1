# 更新実行ガード（dot-source して使う）。RefreshAll は認証エラー等でも例外を投げずキャッシュのまま完走するため、
# 「更新したつもり」の偽PASSを防ぐ。更新前に各クエリ表へセンチネル文字列を書き込み、更新後に残っていれば未更新と判定する。
# 対象はブックの一時複製のみ（呼び出し側で保存しないこと）。
$script:GuardSheets = @('顧客', '商談', '契約', '工事', 'ToDo')   # 各シート: 1行目=見出し、2行目2列目=テキスト列のデータセル

function Set-RefreshSentinels($wb) {
  $map = [ordered]@{}
  foreach ($name in $script:GuardSheets) {
    $cell = $wb.Worksheets.Item($name).Cells.Item(2, 2)
    $map[$name] = "__REFRESH_SENTINEL_${name}__"
    $cell.Value2 = $map[$name]
  }
  return $map
}

# センチネルが残っている（＝サーバーから再取得されていない）シート名の配列を返す
function Get-UnrefreshedSheets($wb, $map) {
  $bad = @()
  foreach ($name in $map.Keys) {
    if ($wb.Worksheets.Item($name).Cells.Item(2, 2).Value2 -eq $map[$name]) { $bad += $name }
  }
  return $bad
}
