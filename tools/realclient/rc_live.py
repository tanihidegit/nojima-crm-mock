#!/usr/bin/env python3
"""Entry point for seeding the sandbox through the real Graph client. DEFAULT = dry-run (no network).

A live run is refused unless ALL of these hold (each is checked here, before any network object exists):
  1. the explicit `--live` flag;
  2. the env gate CRM_REALCLIENT_LIVE=I_UNDERSTAND_THIS_WRITES_TO_THE_SANDBOX and NOT a CI environment;
  3. credentials present in the environment (never in arguments/files/repo/logs);
  4. a reviewed expected-site config whose SHA-256 equals --expected-config-sha256 (from the approval record);
  5. a valid approval reference (PO-APPROVED:...);
  6. the site is on the committed allowlist (re-checked by the loader's execute()) AND the client's own
     post-connect self-check (host + GUIDs + webUrl) passes.
Output is counts/fixed codes only: no values, URLs, paths, tokens or tracebacks.

Credential environment variables (runtime only):
  CRM_GRAPH_ACCESS_TOKEN                                  (a pre-acquired bearer token), or
  CRM_GRAPH_TENANT_ID + CRM_GRAPH_CLIENT_ID + CRM_GRAPH_CLIENT_SECRET   (client credentials)
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rc_auth  # noqa: E402
import rc_config  # noqa: E402
import rc_graph  # noqa: E402
import rc_transport  # noqa: E402
from rc_errors import RealClientError, attempt, code_of  # noqa: E402
import loader  # noqa: E402  (tools/loader via rc_errors' sys.path entry)
import site_guard  # noqa: E402

UrllibTransport = rc_transport.UrllibTransport


def _providers(environ, transport):
    token = environ.get("CRM_GRAPH_ACCESS_TOKEN")
    if token:
        return rc_auth.StaticTokenProvider(token)
    tenant, cid, secret = (environ.get(k) for k in ("CRM_GRAPH_TENANT_ID", "CRM_GRAPH_CLIENT_ID", "CRM_GRAPH_CLIENT_SECRET"))
    if tenant and cid and secret:
        return rc_auth.ClientSecretProvider(transport, tenant, cid, secret)
    raise RealClientError("AUTH_FAILED")


def run(argv, environ):
    """Return (exit_code, lines). Raises nothing: every failure is a fixed code."""
    class _Quiet(argparse.ArgumentParser):
        def error(self, message):            # argparse would echo the offending argument text: never do that
            raise SystemExit(2)

    ap = _Quiet(description="Seed the sandbox through Microsoft Graph (dry-run by default)")
    ap.add_argument("--site", required=True)
    ap.add_argument("--approval-ref", default="")
    ap.add_argument("--live", action="store_true", help="really write to the sandbox (needs the env gate and credentials)")
    ap.add_argument("--expected-config", default=rc_config.DEFAULT_CONFIG)
    ap.add_argument("--expected-config-sha256", default="")
    try:
        args = ap.parse_args(argv)
    except SystemExit:
        return 2, ["FAIL INPUT_INVALID"]

    if not args.live:                                   # ---- dry-run: validate + plan, NO network object
        ok, planned = attempt(lambda: loader.validate(loader.DEFAULT_SCHEMA, loader.DEFAULT_SAMPLE))
        if not ok:
            return 1, ["FAIL INPUT_INVALID"]
        rows, manifest = planned
        ok, canon = attempt(rc_config.allowlisted_canonical, args.site, rc_config.DEFAULT_ALLOWLIST, rc_config.DEFAULT_PROVISION)
        if not ok:
            return 1, ["FAIL SITE_URL_MISMATCH"]
        plan = loader.build_plan(rows, manifest, canon)
        lines = ["dry-run: nothing was sent", json.dumps({k: plan[k] for k in ("mode", "runId")})]
        lines += ["%s rows=%d" % (l["list"], l["rows"]) for l in plan["lists"]]
        has_cfg = attempt(lambda: Path(args.expected_config).is_file())[1]
        lines.append("expected-site config: %s (required for --live)" % ("present" if has_cfg else "absent"))
        return 0, lines

    code = None                                         # ---- live: every gate before any network object
    try:
        armed = rc_transport.arm(environ)               # env gate + not CI (fixed code NOT_ARMED)
        if not site_guard_approval_ok(args.approval_ref):
            raise RealClientError("INPUT_INVALID")
        exp = rc_config.build_expectation(args.expected_config, args.expected_config_sha256 or None)
        if not args.expected_config_sha256:
            raise RealClientError("CONFIG_INVALID")     # the approval-recorded SHA-256 is mandatory for live
        transport = UrllibTransport(armed)
        provider = _providers(environ, transport)
        schema_lists, _ = loader.load_schema(loader.DEFAULT_SCHEMA)
        client = rc_graph.GraphClient(exp, transport, provider, schema_lists)
        summary = loader.execute(client, args.site, args.approval_ref)
    except RealClientError as e:
        code = e.code
    except loader.LoaderError as e:
        code = "LOADER_" + (e.findings[0][0] if e.findings else "REFUSED")
    except Exception:  # noqa: BLE001
        code = "UNEXPECTED"
    if code is not None:
        return 1, ["FAIL " + code]
    return 0, ["live run finished"] + ["%s created=%d skipped=%d" % (n, v["created"], v["skippedIdentical"]) for n, v in summary.items()]


def site_guard_approval_ok(ref):
    ok, _ = attempt(site_guard.check_approval, ref)
    return ok


def main(argv=None):
    code, lines = run(sys.argv[1:] if argv is None else argv, dict(os.environ))
    for line in lines:
        print(line)
    return code


if __name__ == "__main__":
    sys.exit(main())
