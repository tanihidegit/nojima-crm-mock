# Issue #1 検証証跡（会社PC、Excel desktop COM、2026-11-10）
00_exit_codes.txt : tools/run_tests.ps1 の終了コード一覧（異常系は1が期待値）
01_build.txt : v1コピーからの構築ログ
02_verify_refresh.txt : すべて更新（開始/終了時刻、センチネル復元、5テーブルの列・件数・型・キー、集計値）
03_downstream_formula_test.txt : 出力セルをメモリ編集した数式テスト（完成/矛盾/金額欠落）。Power Query再取得の証明ではない
04_fixture_query_transform.txt : 実クエリMをローカル表で実行（JST境界・年度境界・計上条件）
05_negative_bad_list.txt / 06_negative_bad_path.txt : 異常系（非ゼロ終了）
07_static_checks.txt : 数式数・参照先・#REF・データソースURL・テーブル
接続先は https://nojimak.sharepoint.com/sites/nojima-crm-mock のみ。SharePointへの書き込みなし。
