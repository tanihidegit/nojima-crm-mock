# Issue #57: 応答期限ヘッダの調査記録

2026-12-14 に `tools/sandbox_client/graph_client.py` と
`tools/sandbox_client/tests/test_watchdog.py` を確認した。

## 結論

今回の RunLock 修正では応答期限のコード変更は行わない。接続後は watchdog が
socket を保持し、期限到達時に shutdown する。したがって、ヘッダを少量ずつ返す
場合を含め、1 回の `open()` が多数の生 read を発生させても、応答読取りを期限後に
継続させる設計ではない。本文は `read1()` のたびにも期限を確認し、5 MB のサイズ
上限も適用される。

## 残る限定事項

DNS 解決は watchdog の対象外であり、TLS handshake 中は socket 登録前である。
接続操作には残り期限以下の per-operation timeout が渡されるが、これは DNS/TLS
を含む厳密な wall-clock 上限ではない。この制約は
`docs/readiness/CLIENT_RECONCILIATION.md` と整合しており、実ソケットを用いる
総期限の拡張は別 HIGH レビュー対象として扱う。
