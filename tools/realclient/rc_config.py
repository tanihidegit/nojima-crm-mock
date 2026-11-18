"""Immutable site expectation for the real client (host / tenant / path / site-collection + web GUIDs).

The expectation is built ONCE, from a reviewed config file whose SHA-256 the entry point checks against
the approval record, and then frozen. Nothing the client decides later reads module globals, environment
variables, or re-reads this file. The allowlist is re-read fresh at connect time, but only as an extra
check that can make connect FAIL (it can never widen the pin).
"""
import hashlib
import importlib.util
import json
import re
from dataclasses import dataclass
from pathlib import Path

from rc_errors import attempt, fail

GRAPH_HOST = "graph.microsoft.com"
LOGIN_HOST = "login.microsoftonline.com"
GUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_TOOLS = Path(__file__).resolve().parents[1]
DEFAULT_ALLOWLIST = str(_TOOLS / "provision" / "allowed_sites.txt")
DEFAULT_PROVISION = str(_TOOLS / "provision" / "provision.py")
DEFAULT_CONFIG = str(Path(__file__).resolve().parent / "expected_site.json")
CONFIG_KEYS = frozenset({"tenantId", "siteCollectionGuid", "webGuid", "canonicalUrl"})


@dataclass(frozen=True)
class SiteExpectation:
    tenant_id: str
    host: str
    path: str                 # "/sites/<name>" (lower-case, canonical)
    site_collection_guid: str
    web_guid: str
    canonical_url: str        # https://<host><path>
    allowlist_path: str       # frozen at construction; read fresh at every connect (failure-side only)
    provision_path: str       # the #24 guard module (loaded fresh, not cached)

    @property
    def site_id(self):
        return "%s,%s,%s" % (self.host, self.site_collection_guid, self.web_guid)


def _guard(provision_path):
    """Load the #24 guard fresh (no caching in a module global)."""
    spec = importlib.util.spec_from_file_location("_rc_provision_guard", provision_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def allowlisted_canonical(url, allowlist_path, provision_path):
    """Return the canonical URL if `url` is on the freshly loaded allowlist; raise a fixed code if not."""
    def run():
        g = _guard(provision_path)
        return g.check_site(url, g.load_allowlist(allowlist_path))
    ok, value = attempt(run)
    if not ok or type(value) is not str:
        fail("ALLOWLIST_INVALID")
    return value


def _placeholder(guid):
    return len(set(guid.replace("-", ""))) <= 1


def build_expectation(config_path=DEFAULT_CONFIG, expected_sha256=None, allowlist_path=DEFAULT_ALLOWLIST,
                      provision_path=DEFAULT_PROVISION):
    """Read the reviewed config once and return a frozen SiteExpectation, or fail with a fixed code."""
    ok, raw = attempt(lambda: Path(config_path).read_bytes())
    if not ok:
        fail("CONFIG_INVALID")
    if expected_sha256 is not None:
        if type(expected_sha256) is not str or hashlib.sha256(raw).hexdigest() != expected_sha256.lower():
            fail("CONFIG_INVALID")
    ok, cfg = attempt(lambda: json.loads(raw.decode("utf-8")))
    if not ok or type(cfg) is not dict or set(cfg) != CONFIG_KEYS:
        fail("CONFIG_INVALID")
    for key in CONFIG_KEYS:
        if type(cfg[key]) is not str:
            fail("CONFIG_INVALID")
    for key in ("tenantId", "siteCollectionGuid", "webGuid"):
        if not GUID_RE.match(cfg[key]) or _placeholder(cfg[key]):
            fail("CONFIG_INVALID")
    canonical = allowlisted_canonical(cfg["canonicalUrl"], allowlist_path, provision_path)
    host, _, rest = canonical[len("https://"):].partition("/")
    return SiteExpectation(cfg["tenantId"], host, "/" + rest, cfg["siteCollectionGuid"], cfg["webGuid"],
                           canonical, str(allowlist_path), str(provision_path))


def revalidate(exp):
    """Re-check a SiteExpectation's own consistency and the FRESH allowlist (can only fail, never widen)."""
    if type(exp) is not SiteExpectation:
        fail("CONFIG_INVALID")
    for guid in (exp.tenant_id, exp.site_collection_guid, exp.web_guid):
        if type(guid) is not str or not GUID_RE.match(guid) or _placeholder(guid):
            fail("CONFIG_INVALID")
    if exp.canonical_url != "https://" + exp.host + exp.path or not exp.path.startswith("/sites/"):
        fail("CONFIG_INVALID")
    if allowlisted_canonical(exp.canonical_url, exp.allowlist_path, exp.provision_path) != exp.canonical_url:
        fail("SITE_URL_MISMATCH")
    return exp
