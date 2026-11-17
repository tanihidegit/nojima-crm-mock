"""Target-site guard for the synthetic seed loader: IMPORTS the provisioning guard (PR #24).

No copy of the allowlist/URL logic is kept here (a copy could drift from, or inherit flaws of, the
original). If tools/provision/provision.py cannot be loaded this module fails closed: every check
raises GuardError. Dependency: PR #24 (and its pending guard-hardening fix PR) must be merged first.

The loader opens no connection, so redirect / final-tenant revalidation does not apply to it, but a
future real client MUST revalidate the canonical site (no redirect following, exact normalized
match) before any write; see docs/loader/LOADER.md.
"""
import importlib.util
from pathlib import Path

PROVISION = Path(__file__).resolve().parents[1] / "provision" / "provision.py"


class GuardError(Exception):
    """Site/approval guard refused the operation (also raised when the guard cannot be loaded)."""


def _load():
    if not PROVISION.is_file():
        raise GuardError("provisioning guard (tools/provision/provision.py) is not available")
    spec = importlib.util.spec_from_file_location("_loader_provision_guard", PROVISION)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _wrap(call):
    mod = _load()
    try:
        return call(mod)
    except mod.GuardError as e:
        raise GuardError(str(e)) from None


def load_allowlist(path):
    return _wrap(lambda m: m.load_allowlist(path))


def parse_allowlist(text):
    return _wrap(lambda m: m.parse_allowlist(text))


def check_site(url, allowlist_patterns):
    """Return the canonical URL if allowed, else raise GuardError."""
    return _wrap(lambda m: m.check_site(url, allowlist_patterns))


def check_approval(ref):
    return _wrap(lambda m: m.check_approval(ref))
