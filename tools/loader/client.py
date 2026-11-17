"""Abstract write client + in-memory fake. NO network/SharePoint implementation exists.

A real client is explicitly out of scope: it needs the PO approval gates (G1-G9, A9, A11) and an
independent review. Only the fake below ships, for tests.

Contract that `loader.execute()` enforces on ANY client (so a future real client cannot skip it):
  1. connect(canonical_site)        - open the session for the verified site only
  2. connected_site_url()           - the site the session ACTUALLY ended up on (post-connect, after
                                      any redirect); execute() compares it with the verified site and,
                                      on any mismatch or error, calls disconnect() and stops BEFORE the
                                      first read or write (same idea as PR #42's Get-PnPWeb.Url check)
  3. get_row_hash / create_item     - only reachable after step 2 succeeded
  4. disconnect()                   - always called at the end
"""
from abc import ABC, abstractmethod


class ClientError(Exception):
    """Raised by a client for any failed operation (message must not contain row values)."""


class Client(ABC):
    @abstractmethod
    def connect(self, canonical_site):
        """Open a session to `canonical_site` (already allowlist-verified by the loader)."""

    @abstractmethod
    def connected_site_url(self):
        """Return the URL of the site the open session is really connected to."""

    @abstractmethod
    def disconnect(self):
        """Close the session. Must be safe to call more than once."""

    @abstractmethod
    def get_row_hash(self, list_name, key):
        """Return the stored row hash for the natural key, or None if the item does not exist."""

    @abstractmethod
    def create_item(self, list_name, key, fields, lookups, row_hash):
        """Create one item. `lookups` maps field -> (parent_list, parent_key) business IDs;
        the client resolves its own item IDs. Must raise ClientError if the key exists."""


class FakeClient(Client):
    """In-memory stand-in used by tests. Mimics: unique natural key, parent must exist, and refuses
    reads/writes unless connected (so skipping the loader's connect/verify steps is detectable)."""

    def __init__(self, fail_on=None, connected_url=None):
        self.items = {}          # (list, key) -> row_hash
        self.calls = []          # (verb, list, key); connection verbs use "-" for list/key
        self.fail_on = fail_on   # (list, key) that raises on create
        self.connected_url = connected_url  # simulated post-connect URL (None = the requested site)
        self.connected = False
        self._requested = None

    def connect(self, canonical_site):
        self.calls.append(("connect", "-", "-"))
        self._requested = canonical_site
        self.connected = True

    def connected_site_url(self):
        self.calls.append(("verify", "-", "-"))
        if not self.connected:
            raise ClientError("not connected")
        return self.connected_url if self.connected_url is not None else self._requested

    def disconnect(self):
        self.calls.append(("disconnect", "-", "-"))
        self.connected = False

    def get_row_hash(self, list_name, key):
        self.calls.append(("get", list_name, key))
        if not self.connected:
            raise ClientError("not connected")
        return self.items.get((list_name, key))

    def create_item(self, list_name, key, fields, lookups, row_hash):
        self.calls.append(("create", list_name, key))
        if not self.connected:
            raise ClientError("not connected")
        if self.fail_on == (list_name, key):
            raise ClientError("injected failure")
        if (list_name, key) in self.items:
            raise ClientError("duplicate natural key")
        for parent in lookups.values():
            if parent not in self.items:
                raise ClientError("parent item missing")
        self.items[(list_name, key)] = row_hash

    def writes(self):
        return sum(1 for c in self.calls if c[0] == "create")

    def reads_or_writes(self):
        return sum(1 for c in self.calls if c[0] in ("get", "create"))
