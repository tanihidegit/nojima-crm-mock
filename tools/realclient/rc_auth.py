"""Token providers. Credentials come ONLY from the environment at runtime (see rc_live), are never
written to disk/logs/args, and never appear in repr() or in any error (fixed codes only).

Certificate-based client credentials need RSA signing, which the standard library lacks; P1 therefore
supports (a) a client secret over the stdlib transport and (b) a pre-acquired access token supplied by
the admin. A certificate route would need an approved dependency or an admin-side helper (design doc).
"""
import json
import urllib.parse
from abc import ABC, abstractmethod

from rc_config import GRAPH_HOST, GUID_RE, LOGIN_HOST
from rc_errors import attempt, fail


class TokenProvider(ABC):
    @abstractmethod
    def get_token(self):
        """Return a bearer token string or raise RealClientError('AUTH_FAILED')."""

    def __repr__(self):
        return "<TokenProvider>"


class StaticTokenProvider(TokenProvider):
    def __init__(self, token):
        if type(token) is not str or not token.strip() or "\n" in token or "\r" in token:
            fail("AUTH_FAILED")
        self._token = token.strip()

    def get_token(self):
        return self._token


class ClientSecretProvider(TokenProvider):
    """OAuth2 client-credentials against the tenant-specific authority (fixes the tenant)."""

    def __init__(self, transport, tenant_id, client_id, secret):
        if not (GUID_RE.match(tenant_id or "") and GUID_RE.match(client_id or "")) or type(secret) is not str or not secret:
            fail("AUTH_FAILED")
        self._transport, self._tenant, self._client, self._secret = transport, tenant_id, client_id, secret

    def get_token(self):
        url = "https://%s/%s/oauth2/v2.0/token" % (LOGIN_HOST, self._tenant)
        form = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": self._client,
                                       "client_secret": self._secret,
                                       "scope": "https://%s/.default" % GRAPH_HOST}).encode("ascii")
        ok, resp = attempt(self._transport.request, "POST", url,
                           {"Content-Type": "application/x-www-form-urlencoded"}, form)
        ok2, data = attempt(lambda: json.loads(resp.body.decode("utf-8"))) if ok else (False, None)
        if not ok or not ok2 or resp.status != 200 or type(data) is not dict:
            fail("AUTH_FAILED")
        token = data.get("access_token")
        if type(token) is not str or not token or data.get("token_type", "Bearer").lower() != "bearer":
            fail("AUTH_FAILED")
        return token
