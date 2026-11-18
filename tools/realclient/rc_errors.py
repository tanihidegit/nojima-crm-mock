"""Fixed, value-free error codes for the real SharePoint client (no raw exception text, ever).

Every failure the client reports is a RealClientError whose message IS the code. Codes never carry
URLs, hosts, paths, headers, tokens, row values or the text of an underlying exception. Call sites
raise OUTSIDE any `except` block (see `attempt`), so `__cause__` and `__context__` are both None.
"""
import sys
from pathlib import Path

_LOADER = Path(__file__).resolve().parents[1] / "loader"
if str(_LOADER) not in sys.path:
    sys.path.insert(0, str(_LOADER))
from client import Client, ClientError  # noqa: E402,F401  (the loader's abstract client + base error)

CODES = frozenset({
    "CONFIG_INVALID", "ALLOWLIST_INVALID", "SITE_URL_MISMATCH", "SITE_HOST_MISMATCH", "SITE_GUID_MISMATCH",
    "TENANT_MISMATCH", "REDIRECT_REFUSED", "AUTH_FAILED", "PERMISSION_DENIED", "NOT_CONNECTED",
    "TRANSPORT_ERROR", "THROTTLE_BUDGET_EXHAUSTED", "REQUEST_REJECTED", "SERVER_ERROR", "RESPONSE_INVALID",
    "LIST_NOT_FOUND", "LIST_OUTSIDE_SITE", "DUPLICATE_KEYS", "ALREADY_EXISTS", "PARENT_MISSING",
    "INPUT_INVALID", "NOT_ARMED", "UNEXPECTED",
})


class RealClientError(ClientError):
    """The message is exactly one of CODES."""

    def __init__(self, code):
        if code not in CODES:
            code = "UNEXPECTED"
        super().__init__(code)
        self.code = code

    def __repr__(self):
        return "RealClientError(%s)" % self.code


def fail(code):
    raise RealClientError(code)


def attempt(fn, *args, **kwargs):
    """Call fn; return (True, value) or (False, None). The exception is swallowed here (its text may
    hold URLs, tokens or values) and the caller raises a fixed code AFTER this returns, so nothing is
    chained."""
    try:
        return True, fn(*args, **kwargs)
    except Exception:  # noqa: BLE001 - deliberate: every failure becomes a fixed code
        return False, None


def code_of(exc):
    return exc.code if isinstance(exc, RealClientError) else "UNEXPECTED"
