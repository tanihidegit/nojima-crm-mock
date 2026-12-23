"""Load WorkHistory import CSV(s) into SharePoint through the guarded sandbox Graph client.

Usage (dry-run is the default and never touches the network or needs a token):
    python -I -m tools.crm_intake.work_history_graph_import \
        --csv work_history_import.csv --properties properties.csv [--existing work_history.csv] \
        --pin pin.json --approval PO-APPROVED:#<ref>
    # live (all gates of tools/sandbox_client/run_sandbox.py apply):
    ... --execute --pin-sha256 <sha256 of pin.json>

Live gates (reused, not re-implemented): CRM_SANDBOX_LIVE env gate and not-CI, external operator lock
(CRM_SANDBOX_LOCK_PATH), pin file SHA-256 from the approval record, approval reference, allowlisted site
(tools/provision/allowed_sites.txt) and GraphClient's own URL+GUID pin; token only from CRM_GRAPH_TOKEN.
Rows are validated with work_history_bulk_loader first; Customer/Property lookups are resolved by the client
from CustomersV1/Properties business keys (a missing parent aborts that row: PARENT_MISSING).
Flow mirrors loader.execute(): preflight read of every key -> any same-key/different-hash CONFLICT aborts
before the first write -> identical rows are skipped (re-run creates 0) -> create-only in WorkId order.
Output holds counts and business IDs only, never field values.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.crm_intake import work_history_bulk_loader as bl  # noqa: E402

# internalName -> lookup target list; payload fields written as plain values (everything else non-empty)
LOOKUPS = {"Customer": ("CustomersV1", "CustomerCode"), "Property": ("Properties", "PropertyCode")}


def build_items(rows: List[Dict[str, str]], row_hash) -> List[dict]:
    """rows -> [{key, fields, lookups, hash}] in the shape GraphClient.create_item expects."""
    items = []
    for r in rows:
        fields, lookups = {}, {}
        for name, value in r.items():
            v = (value or "").strip()
            if not v:
                continue
            if name in LOOKUPS:
                lookups[name] = (LOOKUPS[name][0], v)
            else:
                fields[name] = v
        items.append({"key": fields["WorkId"], "fields": fields, "lookups": lookups,
                      "hash": row_hash(fields, lookups)})
    return items


def run_load(client, items: List[dict]) -> Dict[str, int]:
    """Preflight -> conflict abort -> create-only. Raises RuntimeError(code) with ids only."""
    summary = {"attempted": 0, "created": 0, "skippedIdentical": 0, "conflicts": 0}
    todo, conflicts = [], []
    for it in items:
        existing = client.get_row_hash("WorkHistory", it["key"])
        if existing is None:
            todo.append(it)
        elif existing == it["hash"]:
            summary["skippedIdentical"] += 1
        else:
            summary["conflicts"] += 1
            conflicts.append(it["key"])
    if conflicts:
        raise RuntimeError("CONFLICT: nothing written; ids=%s" % conflicts[:20])
    for it in todo:
        summary["attempted"] += 1
        try:
            client.create_item("WorkHistory", it["key"], it["fields"], it["lookups"], it["hash"])
        except Exception as e:  # noqa: BLE001 - ClientError codes carry no row values
            raise RuntimeError("WRITE_FAILED id=%s code=%s; later items not attempted" % (it["key"], e)) from None
        summary["created"] += 1
    return summary


def _execute(items, pin_path, pin_sha256, approval, environ) -> Dict[str, int]:
    sc = ROOT / "tools" / "sandbox_client"
    sys.path[:0] = [str(sc), str(ROOT / "tools" / "loader")]
    import graph_client as g  # noqa: E402
    import loader  # noqa: E402
    import run_sandbox as rs  # noqa: E402
    import site_guard  # noqa: E402
    from client import ClientError  # noqa: E402
    try:
        armed = g.arm(environ)
        pin = rs.read_pin(pin_path, pin_sha256)
        exp = g.SiteExpectation(pin["url"], pin["site_guid"], pin["web_guid"])
        site_guard.check_approval(approval)
        lock = rs._require_lock_path(environ.get(rs.LOCK_ENV))
        schema = loader.load_schema(loader.DEFAULT_SCHEMA)[0]
        with rs.RunLock(lock):
            client = g.GraphClient(exp, rs._token, schema, transport=g.UrllibTransport(armed=armed))
            client.connect(exp.url)
            try:
                if site_guard.check_site(client.connected_site_url(),
                                         site_guard.load_allowlist(site_guard.ALLOWLIST_PATH)) != exp.url:
                    raise ClientError("SITE_URL_MISMATCH")
                return run_load(client, items)
            finally:
                client.disconnect()
    except (ClientError, site_guard.GuardError, rs.operator_lock.LockError) as e:
        raise RuntimeError("REFUSED: %s" % (str(e) or type(e).__name__)) from None


def main(argv: Optional[List[str]] = None, environ=None) -> int:
    environ = dict(os.environ) if environ is None else environ
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--csv", required=True)
    ap.add_argument("--properties", required=True)
    ap.add_argument("--existing")
    ap.add_argument("--pin", required=True)
    ap.add_argument("--approval", required=True)
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--pin-sha256")
    a = ap.parse_args(argv)
    try:
        fields = bl.load_fields()
        header, rows = bl._header(a.csv), bl.read_csv(a.csv)
        props = {(p.get("PropertyId") or "").strip() for p in bl.read_csv(a.properties)} - {""}
        existing = bl.read_csv(a.existing) if a.existing else None
        errs = bl.validate(rows, header, fields, props, existing)
    except (OSError, ValueError, KeyError, UnicodeDecodeError, json.JSONDecodeError) as e:
        print("ERROR: %s" % type(e).__name__, file=sys.stderr)
        return 2
    if errs:
        for e in errs[:50]:
            print(e, file=sys.stderr)
        print("FAILED: %d validation error(s); nothing sent" % len(errs), file=sys.stderr)
        return 1
    sys.path.insert(0, str(ROOT / "tools" / "loader"))
    import loader  # noqa: E402
    items = build_items(rows, loader.row_hash)
    if not a.execute:
        print("DRY-RUN OK: %s" % json.dumps({"WorkHistory": {"wouldCreate": len(items),
              "firstId": items[0]["key"], "lastId": items[-1]["key"]}}))
        return 0
    if not a.pin_sha256:
        print("FAIL: --pin-sha256 required with --execute", file=sys.stderr)
        return 1
    try:
        print(json.dumps(_execute(items, a.pin, a.pin_sha256, a.approval, environ), indent=2))
    except RuntimeError as e:
        print("FAIL: %s" % e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
