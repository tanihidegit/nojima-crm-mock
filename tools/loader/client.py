"""Abstract write client + in-memory fake. NO network/SharePoint implementation exists.

A real client is explicitly out of scope: it needs the PO approval gates (G1-G9, A9, A11) and an
independent review. Only the fake below ships, for tests.
"""
from abc import ABC, abstractmethod


class ClientError(Exception):
    """Raised by a client for any failed operation (message must not contain row values)."""


class Client(ABC):
    @abstractmethod
    def get_row_hash(self, list_name, key):
        """Return the stored row hash for the natural key, or None if the item does not exist."""

    @abstractmethod
    def create_item(self, list_name, key, fields, lookups, row_hash):
        """Create one item. `lookups` maps field -> (parent_list, parent_key) business IDs;
        the client resolves its own item IDs. Must raise ClientError if the key exists."""


class FakeClient(Client):
    """In-memory stand-in used by tests. Mimics: unique natural key, parent must exist."""

    def __init__(self, fail_on=None):
        self.items = {}      # (list, key) -> row_hash
        self.calls = []      # ("get"|"create", list, key)
        self.fail_on = fail_on  # (list, key) that raises on create

    def get_row_hash(self, list_name, key):
        self.calls.append(("get", list_name, key))
        return self.items.get((list_name, key))

    def create_item(self, list_name, key, fields, lookups, row_hash):
        self.calls.append(("create", list_name, key))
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
