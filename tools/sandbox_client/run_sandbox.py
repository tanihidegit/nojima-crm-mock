"""Operator entry point for the sandbox seed load (synthetic data only).

  discover : READ-ONLY. Resolves the allowlisted site and prints its site-collection/web GUIDs so the
             operator can record them in the pin file (GUIDs are identifiers, not secrets).
  load     : creates the 3 Lists' synthetic rows via loader.execute() + GraphClient. Requires the pin file
             and an approval reference; --dry-run (default) validates only and touches nothing.

The access token comes from the environment variable CRM_GRAPH_TOKEN (obtained by the operator with a
least-privilege account; never pass it on the command line, never commit or log it).
Usage:  python -I tools/sandbox_client/run_sandbox.py discover
        python -I tools/sandbox_client/run_sandbox.py load --pin pin.json --approval PO-APPROVED:#22-issuecomment-<id> [--execute]
"""
import argparse
import json
import os
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "loader"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import graph_client as g  # noqa: E402
import loader  # noqa: E402
import site_guard  # noqa: E402
from client import ClientError  # noqa: E402


def _token():
    t = os.environ.get("CRM_GRAPH_TOKEN", "")
    if not t:
        raise ClientError("AUTH_FAILED")
    return t


def _only_site():
    pats = site_guard.load_allowlist(site_guard.ALLOWLIST_PATH)
    if len(pats) != 1:
        raise ClientError("ALLOWLIST_INVALID")
    return site_guard.check_site(pats[0], pats)


def discover():
    url = _only_site()
    p = urllib.parse.urlsplit(url)
    tok = _token()
    status, _, raw = g.UrllibTransport().request(
        "GET", "%s/sites/%s:%s?$select=id,webUrl" % (g.GRAPH_BASE, p.hostname, urllib.parse.quote(p.path)),
        {"Authorization": "Bearer " + tok, "Accept": "application/json"}, None)
    if status != 200:
        raise ClientError("HTTP_%dXX" % (status // 100))
    site = json.loads(raw.decode("utf-8"))
    if site_guard.check_site(site["webUrl"], [url]) != url:
        raise ClientError("SITE_URL_MISMATCH")
    parts = site["id"].split(",")
    print(json.dumps({"url": url, "site_guid": parts[1], "web_guid": parts[2]}, indent=2))


def load(pin_path, approval, execute):
    pin = json.loads(Path(pin_path).read_text(encoding="utf-8"))
    exp = g.SiteExpectation(pin["url"], pin["site_guid"], pin["web_guid"])
    if not execute:
        rows, manifest = loader.validate()
        print("DRY-RUN OK:", json.dumps(manifest.get("rowCounts", {})))
        return
    schema = loader.load_schema(loader.DEFAULT_SCHEMA)[0]
    client = g.GraphClient(exp, _token, schema)
    print(json.dumps(loader.execute(client, exp.url, approval), indent=2))


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("discover")
    ld = sub.add_parser("load")
    ld.add_argument("--pin", required=True)
    ld.add_argument("--approval", required=True)
    ld.add_argument("--execute", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "discover":
            discover()
        else:
            load(a.pin, a.approval, a.execute)
    except (ClientError, loader.LoaderError, site_guard.GuardError, OSError, ValueError, KeyError) as e:
        print("FAIL: %s" % (e if isinstance(e, (ClientError, loader.LoaderError)) else type(e).__name__))
        for f in getattr(e, "findings", [])[:50]:
            print("  %s %s %s" % f)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
