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
    except mod.GuardError:
        # the imported guard's text may echo input (e.g. a raw allowlist line): never propagate it
        raise GuardError("guard refused the input") from None


def load_allowlist(path):
    return _wrap(lambda m: m.load_allowlist(path))


def parse_allowlist(text):
    return _wrap(lambda m: m.parse_allowlist(text))


def check_site(url, allowlist_patterns):
    """Return the canonical URL if allowed, else raise GuardError."""
    return _wrap(lambda m: m.check_site(url, allowlist_patterns))


def check_approval(ref):
    return _wrap(lambda m: m.check_approval(ref))


_TOKEN = object()


class VerifiedSite:
    """Capability: proof that `canonical` passed the allowlist/demo/root guard.

    Only `verify_site()` can mint one (constructing directly with the wrong token raises), and
    `loader.execute()` accepts nothing else. It carries the allowlist patterns so execute() can
    re-check the site and the post-connect URL with the same guard.
    """

    __slots__ = ("canonical", "patterns")

    def __init__(self, canonical, patterns, _token=None):
        if _token is not _TOKEN:
            raise GuardError("VerifiedSite can only be created by verify_site()")
        object.__setattr__(self, "canonical", canonical)
        object.__setattr__(self, "patterns", tuple(patterns))

    def __setattr__(self, name, value):
        raise AttributeError("VerifiedSite is immutable")


def verify_site(url, allowlist_path):
    patterns = load_allowlist(allowlist_path)
    return VerifiedSite(check_site(url, patterns), patterns, _token=_TOKEN)


def recheck(site):
    """Re-run the guard on a capability (defence in depth inside execute())."""
    if not isinstance(site, VerifiedSite):
        raise GuardError("a VerifiedSite is required")
    canonical, patterns = getattr(site, "canonical", None), getattr(site, "patterns", None)
    if not isinstance(canonical, str) or not isinstance(patterns, tuple) or not patterns:
        raise GuardError("verified site is incomplete")
    if check_site(canonical, list(patterns)) != canonical:
        raise GuardError("site no longer verifies")
    return site
