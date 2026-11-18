"""HTTP transport abstraction. This is the ONLY module that may import network libraries.

* `Transport` is the interface the Graph client uses; tests use offline fakes/recorded fixtures.
* `UrllibTransport` (stdlib urllib) is the only real implementation. It cannot be constructed without an
  `Armed` token from `arm()`, which requires the explicit live env gate and refuses in CI.
* Hosts are fixed constants; https only; no userinfo; no redirects (a 3xx is RETURNED, never followed);
  no proxies; bounded body size; every failure is a fixed code, never the text of the underlying error.
"""
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod

from rc_config import GRAPH_HOST, LOGIN_HOST
from rc_errors import attempt, fail

ALLOWED_HOSTS = frozenset({GRAPH_HOST, LOGIN_HOST})
MAX_BODY = 5 * 1024 * 1024
LIVE_ENV_NAME = "CRM_REALCLIENT_LIVE"
LIVE_ENV_VALUE = "I_UNDERSTAND_THIS_WRITES_TO_THE_SANDBOX"
CI_ENV_NAMES = ("CI", "GITHUB_ACTIONS", "TF_BUILD", "JENKINS_URL", "BUILDKITE")


class Response:
    __slots__ = ("status", "headers", "body")

    def __init__(self, status, headers, body):
        self.status, self.headers, self.body = status, headers, body


class Transport(ABC):
    @abstractmethod
    def request(self, method, url, headers=None, body=None, timeout=30.0):
        """Return a Response. A 3xx is returned as-is. Raise RealClientError('TRANSPORT_ERROR') on failure."""


def check_url(url):
    """https, fixed host, default port, no userinfo/fragment. Returns the URL or fails with a fixed code."""
    ok, parts = attempt(urllib.parse.urlsplit, url)
    if (not ok or type(url) is not str or parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS
            or parts.username is not None or parts.password is not None or parts.fragment
            or parts.port not in (None, 443) or "\\" in url or " " in url):
        fail("TRANSPORT_ERROR")
    return url


class Armed:
    """Proof that the live gate was satisfied (see `arm`). Without it UrllibTransport cannot be built."""
    __slots__ = ()


_ARMED_SINGLETON = Armed()


def arm(environ):
    """Return an Armed token only if the explicit live env gate is set and this is not a CI environment."""
    if not hasattr(environ, "get") or environ.get(LIVE_ENV_NAME) != LIVE_ENV_VALUE:
        fail("NOT_ARMED")
    if any(environ.get(name) for name in CI_ENV_NAMES):
        fail("NOT_ARMED")
    return _ARMED_SINGLETON


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: returning None makes urllib raise HTTPError, which we turn into a Response."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def build_default_opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)


class UrllibTransport(Transport):
    def __init__(self, armed, opener=None):
        if armed is not _ARMED_SINGLETON:
            fail("NOT_ARMED")
        self._opener = opener if opener is not None else build_default_opener()

    def request(self, method, url, headers=None, body=None, timeout=30.0):
        check_url(url)
        if method not in ("GET", "POST"):
            fail("TRANSPORT_ERROR")
        if body is not None and type(body) is not bytes:
            fail("TRANSPORT_ERROR")
        req = urllib.request.Request(url, data=body, method=method, headers=dict(headers or {}))

        def run():
            try:
                resp = self._opener.open(req, timeout=timeout)
            except urllib.error.HTTPError as e:  # 3xx/4xx/5xx arrive here: return them, do not follow
                resp = e
            data = resp.read(MAX_BODY + 1)
            hdrs = {str(k).lower(): str(v) for k, v in resp.headers.items()}
            status = resp.status if hasattr(resp, "status") else resp.getcode()
            return status, hdrs, data
        ok, out = attempt(run)
        if not ok or type(out[0]) is not int or len(out[2]) > MAX_BODY:
            fail("TRANSPORT_ERROR")
        return Response(out[0], out[1], out[2])
