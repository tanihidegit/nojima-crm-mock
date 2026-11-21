"""Operator entry point for the sandbox seed load (synthetic data only).

  discover : READ-ONLY. Resolves the allowlisted site and prints its site-collection/web GUIDs for an
             INDEPENDENT comparison (admin center). It is not a trust anchor: the pin file must come from a
             reviewed commit whose SHA-256 is in the approval record (trust-on-first-use is not accepted).
  load     : creates the 3 Lists' synthetic rows via loader.execute() + GraphClient. Requires the pin file
             and an approval reference; --dry-run (default) validates only and touches nothing.

The access token comes from the environment variable CRM_GRAPH_TOKEN (obtained by the operator with a
least-privilege account; never pass it on the command line, never commit or log it).

Anything that contacts the service (`discover`, `load --execute`) is refused unless ALL of these hold:
  * the env gate CRM_SANDBOX_LIVE=I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX and NOT a CI environment;
  * for `load --execute`: --pin-sha256 equal to the SHA-256 of the pin file (recorded in the approval),
    a pin file with exactly the keys url/site_guid/web_guid, and an approval reference;
  * the site is on the committed allowlist and the client's own self-check (URL + GUID pin) passes.
`load` without --execute is a dry-run: no transport object is created, nothing is sent.
Usage:  python -I tools/sandbox_client/run_sandbox.py discover
        python -I tools/sandbox_client/run_sandbox.py load --pin pin.json --approval PO-APPROVED:#22-issuecomment-<id> [--execute --pin-sha256 <sha256>]
"""
import argparse
import hashlib
import json
import os
import stat
import sys
import time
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


PIN_KEYS = frozenset({"url", "site_guid", "web_guid"})
LOCK_PATH = Path(__file__).resolve().parent / ".sandbox_run.lock"


def _no_duplicate_keys(pairs):
    keys = [k for k, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate key")        # the last-one-wins reading of a JSON file is refused
    return dict(pairs)


def _link_like(path):
    """True for a symlink or a Windows reparse point (junction/symlink) at `path`, without following it."""
    st = os.lstat(str(path))
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & 0x400)


class RunLock:
    """One live run at a time. The lock is an exclusively-created REGULAR file next to this script (operator-owned,
    git-ignored) holding the PID and the UTC start time. Fails CLOSED (RUN_LOCKED) when ANY entry already exists at
    the path (including a dangling symlink, which O_EXCL alone would follow on Windows), when the exclusive create
    fails, or when the created path turns out not to be a plain file. Released on every normal exit; after a hard
    kill the operator deletes it only after the checks printed by RUN_LOCKED_HINT."""

    def __init__(self, path):
        self.path = path
        self._token = None

    def __enter__(self):
        fd, bad = None, False
        try:
            if os.path.lexists(str(self.path)):                 # existing file, directory, or (dangling) link
                bad = True
            else:
                fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0), 0o600)
        except OSError:
            bad = True
        if bad:
            raise ClientError("RUN_LOCKED")
        linked = True
        try:
            linked = _link_like(self.path) or not stat.S_ISREG(os.lstat(str(self.path)).st_mode)
        except OSError:
            linked = True
        if linked:                                              # never write through or delete a link
            os.close(fd)
            raise ClientError("RUN_LOCKED")
        self._token = ("%d\n%s\n%s\n" % (os.getpid(), time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                         os.urandom(16).hex())).encode("ascii")     # PID, start time, nonce
        try:
            os.write(fd, self._token)
        finally:
            os.close(fd)
        return self

    def __exit__(self, *exc):
        # Ownership and removal must be ONE atomic step: check-then-unlink lets a replacement lock created in between
        # be deleted. So rename the entry at the path to a private name first (atomic; from then on nobody else can
        # reach it), and only then judge it. Ours -> delete the private name. Anything else -> put it back without
        # clobbering (os.link fails if the path is taken again) and never delete it.
        mine = "%s.rel.%s" % (self.path, os.urandom(8).hex())
        try:
            os.rename(str(self.path), mine)
        except OSError:
            return False
        try:
            if not _link_like(mine) and Path(mine).read_bytes() == self._token:
                os.unlink(mine)
                return False
        except OSError:
            pass
        try:
            if not _link_like(mine):
                os.link(mine, str(self.path))
                os.unlink(mine)
        except OSError:
            pass                                    # path re-taken or link unsupported: leave the moved entry, never delete it
        return False


RUN_LOCKED_HINT = (".sandbox_run.lock exists: another live run holds it, or it is left over from a crash. "
                   "The file holds the PID and the UTC start time. Delete it ONLY if no process with that PID is running "
                   "(Windows: tasklist /FI \"PID eq <pid>\"; POSIX: ps -p <pid>) and no other operator is running a seed. "
                   "See docs/realclient/ACCESS_CHECKLIST.md.")


def read_pin(pin_path, expected_sha256):
    """Strict pin file: exact keys, and (when a SHA-256 is given) the bytes must match the approval record."""
    raw, bad = b"", False
    try:
        raw = Path(pin_path).read_bytes()
    except OSError:
        bad = True
    if bad:
        raise ClientError("CONFIG_INVALID")
    if expected_sha256 is not None and (type(expected_sha256) is not str
                                        or hashlib.sha256(raw).hexdigest() != expected_sha256.strip().lower()):
        raise ClientError("CONFIG_INVALID")
    pin = None
    try:
        pin = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicate_keys)
    except Exception:  # noqa: BLE001
        pin = None
    if type(pin) is not dict or set(pin) != PIN_KEYS or any(type(pin[k]) is not str for k in PIN_KEYS):
        raise ClientError("CONFIG_INVALID")
    return pin


def _only_site():
    pats = site_guard.load_allowlist(site_guard.ALLOWLIST_PATH)
    if len(pats) != 1:
        raise ClientError("ALLOWLIST_INVALID")
    return site_guard.check_site(pats[0], pats)


def discover(armed):
    url = _only_site()
    p = urllib.parse.urlsplit(url)
    tok = _token()
    status, _, raw = g.UrllibTransport(armed=armed).request(
        "GET", "%s/sites/%s:%s?$select=id,webUrl" % (g.GRAPH_BASE, p.hostname, urllib.parse.quote(p.path)),
        {"Authorization": "Bearer " + tok, "Accept": "application/json"}, None)
    if status != 200:
        raise ClientError("HTTP_%dXX" % (status // 100))
    site, bad = None, False
    try:
        site = json.loads(raw.decode("utf-8"))
    except Exception:  # noqa: BLE001
        bad = True
    if bad or type(site) is not dict or type(site.get("webUrl")) is not str or type(site.get("id")) is not str:
        raise ClientError("RESPONSE_INVALID")
    if site_guard.check_site(site["webUrl"], [url]) != url:
        raise ClientError("SITE_URL_MISMATCH")
    parts = site["id"].split(",")
    if len(parts) != 3:
        raise ClientError("RESPONSE_INVALID")
    print(json.dumps({"url": url, "site_guid": parts[1], "web_guid": parts[2]}, indent=2))
    print("NOTE: first-contact values. Do NOT pin them without an independent check: the admin compares the GUIDs "
          "in the admin center, and the reviewed pin file's SHA-256 goes into the approval record.", file=sys.stderr)


def load(pin_path, approval, execute, pin_sha256=None, armed=None, lock_path=None):
    pin = read_pin(pin_path, pin_sha256 if execute else None)
    exp = g.SiteExpectation(pin["url"], pin["site_guid"], pin["web_guid"])
    if not execute:
        rows, manifest = loader.validate()
        print("DRY-RUN OK:", json.dumps(manifest.get("rowCounts", {})))
        return
    schema = loader.load_schema(loader.DEFAULT_SCHEMA)[0]
    with RunLock(lock_path or LOCK_PATH):            # no two live runs at once (fails closed)
        client = g.GraphClient(exp, _token, schema, transport=g.UrllibTransport(armed=armed))
        print(json.dumps(loader.execute(client, exp.url, approval), indent=2))


def main(argv=None, environ=None, lock_path=None):
    environ = dict(os.environ) if environ is None else environ

    class _Quiet(argparse.ArgumentParser):
        def error(self, message):              # never echo the offending argument text
            raise SystemExit(2)

    ap = _Quiet()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("discover")
    ld = sub.add_parser("load")
    ld.add_argument("--pin", required=True)
    ld.add_argument("--approval", required=True)
    ld.add_argument("--execute", action="store_true")
    ld.add_argument("--pin-sha256")
    a = ap.parse_args(argv)
    code, findings = None, []
    try:
        if a.cmd == "discover":
            discover(g.arm(environ))
        elif a.execute:
            if not a.pin_sha256:
                raise ClientError("CONFIG_INVALID")
            load(a.pin, a.approval, True, a.pin_sha256, g.arm(environ), lock_path)
        else:
            load(a.pin, a.approval, False)
    except (ClientError, loader.LoaderError) as e:
        code = str(e)
        findings = getattr(e, "findings", [])[:50]
    except TimeoutError:
        code = "TRANSPORT_ERROR"                 # a connection problem is not a configuration problem
    except (site_guard.GuardError, OSError, ValueError, KeyError):
        code = "CONFIG_INVALID"
    except Exception:  # noqa: BLE001 - never print a traceback
        code = "UNEXPECTED"
    if code is not None:
        print("FAIL: %s" % code)
        if code == "RUN_LOCKED":
            print("HINT: " + RUN_LOCKED_HINT, file=sys.stderr)
        for f in findings:
            print("  %s %s %s" % f)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
