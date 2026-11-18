# tools/realclient — real SharePoint client (Microsoft Graph, stdlib only) — P1, HIGH risk

Implements the `Client` interface of the loader (`tools/loader`) for the sandbox site. Design:
`docs/realclient/REAL_CLIENT_DESIGN.md`. Credentials checklist: `docs/realclient/CREDENTIALS_CHECKLIST.md`.

- `rc_config.py`  frozen `SiteExpectation` (host/tenant/path/site-collection GUID/web GUID), built once from a reviewed config
- `rc_graph.py`   `GraphClient`: own post-connect self-check, bounded throttling, read-back idempotency, fixed error codes
- `rc_transport.py` the ONLY network module (`UrllibTransport`: fixed hosts, https, no redirects, no proxies; needs `arm()`)
- `rc_auth.py`    token providers (client secret over the stdlib transport, or a pre-acquired token)
- `rc_live.py`    entry point: dry-run by default; `--live` needs the env gate + credentials + approval + config SHA + allowlist + self-check
- `tests/`        offline only (sockets blocked): recorded-fixture contract tests, a stateful fake Graph, mutant tests

Run the tests: `python -I tools/realclient/tests/test_realclient.py`. Nothing here is verified against a real tenant.
