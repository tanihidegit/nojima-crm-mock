"""Local in-memory SharePoint-like sandbox store bound to provisioning/schema/lists.json.

Strictly offline and synthetic-only:
- Reads provisioning/schema/lists.json and synthetic CSV fixtures read-only.
- Never contacts SharePoint, Graph, or any network endpoint; never reads credentials.
- Enforces schema fields, required flags, Choice values, numeric bounds, unique keys,
  Lookup references, ETag/If-Match optimistic concurrency (HTTP 412), and soft-delete
  recycle bin semantics.

Two schema modes:
- "current" (default): uses provisioning/schema/lists.json verbatim (including the Flow
  columns/choices once synced: Opportunities.WorkCreationLock/LockToken,
  WorkHistory.Source='Opportunity転記(廃棄)', ActivityLogs.ErrorCode,
  ActivityLogs.ActivityType='PropertyIssue').
- "lock_preview": backwards-compatible mode that ensures those columns/choices exist on
  an in-memory schema copy even when loading an older pre-sync lists.json. Never modifies
  lists.json on disk.
"""

from __future__ import annotations

import copy
import csv
import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMA_PATH = ROOT / "provisioning" / "schema" / "lists.json"
DEFAULT_SAMPLE_DIR = ROOT / "provisioning" / "sample"
JST = timezone(timedelta(hours=9))

KEY_FIELDS = {
    "CustomersV1": "CustomerId",
    "Properties": "PropertyId",
    "WorkHistory": "WorkId",
    "AfterService": "AfterServiceId",
    "ActivityLogs": None,
    "Opportunities": "OpportunityId",
    "Vendors": "VendorId",
    "SubcontractAssignments": "AssignmentId",
    "Payments": "PaymentId",
    "PropertyEquipment": "EquipmentId",
    "PropertyInspection": "InspectionId",
}

KEY_PATTERNS = {
    "CustomersV1": re.compile(r"^C[0-9]{4,}$"),
    "Properties": re.compile(r"^B[0-9]{4,}$"),
    "WorkHistory": re.compile(r"^W[0-9]{4,}$"),
    "AfterService": re.compile(r"^AS-[0-9]{4,}$"),
    "Opportunities": re.compile(r"^OPP-[0-9]{4,}$"),
    "Vendors": re.compile(r"^V[0-9]{4,}$"),
    "SubcontractAssignments": re.compile(r"^SA-[0-9]{4,}$"),
    "Payments": re.compile(r"^PAY-[0-9]{4,}$"),
    "PropertyEquipment": re.compile(r"^EQ-[0-9]{4,}$"),
    "PropertyInspection": re.compile(r"^IN-[0-9]{4,}$"),
}

SAMPLE_CSVS = (
    ("CustomersV1", "customers.csv"),
    ("Properties", "properties.csv"),
    ("WorkHistory", "work_history.csv"),
    ("Opportunities", "opportunities.csv"),
    ("AfterService", "after_service.csv"),
    ("ActivityLogs", "activity_logs.csv"),
)

# Synthetic-only / PII guard patterns (aligned with tools/loader/loader.py & tools/dq/validate_seed.py).
PHONE_RE = re.compile(
    r"(?<![0-9０-９])0[0-9０-９]{1,4}[-－ー−][0-9０-９]{1,4}[-－ー−][0-9０-９]{3,4}(?![0-9０-９])"
    r"|(?<![0-9０-９])0[789]0[0-9]{8}(?![0-9０-９])"
)
POSTCODE_RE = re.compile(
    r"(?:〒\s*[0-9０-９]{3}[-－ー−]?[0-9０-９]{4}|(?<![0-9０-９])[0-9０-９]{3}[-－ー−][0-9０-９]{4}(?![0-9０-９]))"
)
EMAIL_RE = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.I)
STREET_RE = re.compile(r"(?:都|道|府|県).{0,24}(?:市|区|町|村).{0,24}(?:丁目|番地|号)")

# ErrorCode choices aligned with provisioning/schema/lists.json (property gate + legacy code included).
LOCK_PREVIEW_ERROR_CODES = (
    "CUSTOMER_MISSING",
    "PROPERTY_CUSTOMER_MISMATCH",
    "CREATE_FAILED",
    "WRITEBACK_FAILED",
    "DUPLICATE_WORKID",
    "PROPERTY_REQUIRED",
    "PROPERTY_EMPTY",
    "PROPERTY_NOT_FOUND",
    "LOCK_FENCED",
    "WRITE_OBSOLETE",
    "SWEEP_REF_NONZERO",
)

SERVICE_ACTOR_NAME = "システム連携アカウント(架空)"


class StoreOperationError(Exception):
    """Base error for simulated SharePoint store operations."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


class PreconditionFailedError(StoreOperationError):
    """Simulated HTTP 412 Precondition Failed on ETag/If-Match mismatch."""

    def __init__(self, list_name: str, item_id: int, expected_etag: str, actual_etag: str):
        super().__init__(
            "HTTP_412",
            f"412 Precondition Failed on {list_name}#{item_id}: expected {expected_etag}, actual {actual_etag}",
        )
        self.status_code = 412
        self.list_name = list_name
        self.item_id = item_id
        self.expected_etag = expected_etag
        self.actual_etag = actual_etag


class SchemaViolationError(StoreOperationError):
    """Raised when a write violates provisioning/schema/lists.json constraints."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(code, f"{code}: {detail}" if detail else code)


class SyntheticDataGuardError(StoreOperationError):
    """Raised if PII-like content is detected in sandbox fixture data."""

    def __init__(self, detail: str = ""):
        super().__init__("PII_GUARD_BLOCKED", detail or "PII-like pattern blocked")


def has_pii_like_pattern(text: str) -> bool:
    return any(p.search(text) for p in (PHONE_RE, POSTCODE_RE, EMAIL_RE, STREET_RE))


def _apply_lock_preview_extensions(schema_doc: Dict[str, Any]) -> Dict[str, Any]:
    """Extend an IN-MEMORY copy of lists.json with §7.1 / §8.1 preview definitions."""
    doc = copy.deepcopy(schema_doc)
    by_name = {lst["internalName"]: lst for lst in doc["lists"]}

    opp_fields = by_name["Opportunities"]["fields"]
    opp_names = {f["internalName"] for f in opp_fields}
    if "WorkCreationLock" not in opp_names:
        opp_fields.append(
            {
                "internalName": "WorkCreationLock",
                "displayName": "工事作成ロック",
                "type": "Text",
                "required": False,
                "indexed": False,
                "unique": False,
                "choices": [],
                "lookupList": None,
                "lookupField": None,
            }
        )
    if "LockToken" not in opp_names:
        opp_fields.append(
            {
                "internalName": "LockToken",
                "displayName": "ロック世代トークン",
                "type": "Number",
                "required": False,
                "indexed": False,
                "unique": False,
                "choices": [],
                "lookupList": None,
                "lookupField": None,
                "min": 0,
            }
        )

    wh_source = next(f for f in by_name["WorkHistory"]["fields"] if f["internalName"] == "Source")
    if "Opportunity転記(廃棄)" not in wh_source["choices"]:
        wh_source["choices"].append("Opportunity転記(廃棄)")

    act_fields = by_name["ActivityLogs"]["fields"]
    act_type = next(f for f in act_fields if f["internalName"] == "ActivityType")
    if "PropertyIssue" not in act_type["choices"]:
        act_type["choices"].append("PropertyIssue")
    if not any(f["internalName"] == "ErrorCode" for f in act_fields):
        act_fields.append(
            {
                "internalName": "ErrorCode",
                "displayName": "エラーコード",
                "type": "Choice",
                "required": False,
                "indexed": True,
                "unique": False,
                "choices": list(LOCK_PREVIEW_ERROR_CODES),
                "lookupList": None,
                "lookupField": None,
            }
        )
    return doc


def _parse_number(raw: Any) -> Any:
    if isinstance(raw, bool):
        raise ValueError("bool is not numeric")
    if isinstance(raw, (int, float)):
        return raw
    if isinstance(raw, str):
        d = Decimal(raw.strip())
        if not d.is_finite():
            raise ValueError("non-finite")
        return int(d) if d == d.to_integral_value() else float(d)
    raise ValueError("invalid number")


class SandboxStore:
    """In-memory SharePoint list store for offline synthetic verification."""

    def __init__(
        self,
        schema_path: Path = DEFAULT_SCHEMA_PATH,
        *,
        schema_mode: str = "current",
        clock: Optional[Callable[[], datetime]] = None,
    ):
        if schema_mode not in ("current", "lock_preview"):
            raise ValueError(f"unsupported schema_mode: {schema_mode!r}")
        self.schema_path = Path(schema_path)
        self.schema_mode = schema_mode
        self._raw_schema = json.loads(self.schema_path.read_text(encoding="utf-8-sig"))
        self.schema_doc = (
            _apply_lock_preview_extensions(self._raw_schema)
            if schema_mode == "lock_preview"
            else copy.deepcopy(self._raw_schema)
        )
        self.lists_schema: Dict[str, Dict[str, Any]] = {
            lst["internalName"]: lst for lst in self.schema_doc["lists"]
        }
        self.fields_by_list: Dict[str, Dict[str, Dict[str, Any]]] = {
            lname: {f["internalName"]: f for f in lst["fields"]}
            for lname, lst in self.lists_schema.items()
        }
        self._clock = clock or (lambda: datetime(2026, 12, 2, 9, 0, 0, tzinfo=JST))

        self._items: Dict[str, Dict[int, Dict[str, Any]]] = {
            lname: {} for lname in self.lists_schema
        }
        self._next_id: Dict[str, int] = {lname: 1 for lname in self.lists_schema}
        self._recycle_bin: Dict[str, Dict[int, Dict[str, Any]]] = {
            lname: {} for lname in self.lists_schema
        }
        self._users: Dict[str, int] = {SERVICE_ACTOR_NAME: 9001}
        self._next_user_id = 9002

        # Structured, PII-free audit log (useful when ActivityLogs cannot be written, e.g. CUSTOMER_MISSING).
        self.audit_events: List[Dict[str, Any]] = []

        # Deterministic fault/race injection hooks for offline tests.
        self._create_faults: Dict[str, List[Exception]] = {}
        self._update_faults: Dict[str, List[Exception]] = {}
        self._before_update_hooks: Dict[str, List[Callable[[int, Dict[str, Any]], None]]] = {}
        self._after_create_hooks: Dict[str, List[Callable[[Dict[str, Any]], None]]] = {}

    def now(self) -> datetime:
        dt = self._clock()
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=JST)

    def set_clock(self, clock: Callable[[], datetime]) -> None:
        self._clock = clock

    @property
    def has_lock_columns(self) -> bool:
        opp_fields = self.fields_by_list.get("Opportunities", {})
        return "WorkCreationLock" in opp_fields and "LockToken" in opp_fields

    @property
    def has_abandoned_source(self) -> bool:
        src = self.fields_by_list.get("WorkHistory", {}).get("Source", {})
        return "Opportunity転記(廃棄)" in src.get("choices", [])

    @property
    def has_property_issue_activity_type(self) -> bool:
        atype = self.fields_by_list.get("ActivityLogs", {}).get("ActivityType", {})
        return "PropertyIssue" in atype.get("choices", [])

    @property
    def error_code_choices(self) -> Tuple[str, ...]:
        ec = self.fields_by_list.get("ActivityLogs", {}).get("ErrorCode")
        if not ec:
            return ()
        return tuple(ec.get("choices", []))

    def ensure_user(self, title: str) -> Dict[str, Any]:
        clean = (title or "").strip() or SERVICE_ACTOR_NAME
        if has_pii_like_pattern(clean):
            raise SyntheticDataGuardError("PII-like pattern in user title")
        uid = self._users.get(clean)
        if uid is None:
            uid = self._next_user_id
            self._next_user_id += 1
            self._users[clean] = uid
        return {"Id": uid, "Title": clean}

    # --------------------------------------------------------- fault/race hooks
    def inject_create_fault(self, list_name: str, exc: Exception) -> None:
        self._create_faults.setdefault(list_name, []).append(exc)

    def inject_update_fault(self, list_name: str, exc: Exception) -> None:
        self._update_faults.setdefault(list_name, []).append(exc)

    def add_before_update_hook(
        self, list_name: str, hook: Callable[[int, Dict[str, Any]], None]
    ) -> None:
        self._before_update_hooks.setdefault(list_name, []).append(hook)

    def add_after_create_hook(self, list_name: str, hook: Callable[[Dict[str, Any]], None]) -> None:
        self._after_create_hooks.setdefault(list_name, []).append(hook)

    # --------------------------------------------------------- fixture loading
    @classmethod
    def from_sample_csvs(
        cls,
        sample_dir: Path = DEFAULT_SAMPLE_DIR,
        schema_path: Path = DEFAULT_SCHEMA_PATH,
        *,
        schema_mode: str = "current",
        clock: Optional[Callable[[], datetime]] = None,
    ) -> "SandboxStore":
        """Load committed synthetic CSV fixtures into an isolated in-memory store."""
        store = cls(schema_path=schema_path, schema_mode=schema_mode, clock=clock)
        sample_dir = Path(sample_dir)

        raw_rows: Dict[str, List[Dict[str, str]]] = {}
        for lname, filename in SAMPLE_CSVS:
            csv_path = sample_dir / filename
            if not csv_path.is_file():
                raw_rows[lname] = []
                continue
            with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
                raw_rows[lname] = list(csv.DictReader(fh))

        # Pass 1: Insert all lists without circular Lookup links (WorkHistory.Opportunity, Opportunities.WorkId).
        deferred_links: List[Tuple[str, int, str, str]] = []
        id_maps: Dict[str, Dict[str, int]] = {lname: {} for lname in store.lists_schema}

        for lname in ("CustomersV1", "Properties", "WorkHistory", "Opportunities", "AfterService", "ActivityLogs"):
            fields = store.fields_by_list[lname]
            key_col = KEY_FIELDS[lname]
            for row in raw_rows.get(lname, []):
                payload: Dict[str, Any] = {"Title": row.get("Title", "")}
                pending_for_row: List[Tuple[str, str]] = []
                for fname, fdef in fields.items():
                    val = (row.get(fname) or "").strip()
                    if not val:
                        continue
                    ftype = fdef["type"]
                    if ftype == "Lookup":
                        target_list = fdef["lookupList"]
                        if (lname == "WorkHistory" and fname == "Opportunity") or (
                            lname == "Opportunities" and fname == "WorkId"
                        ):
                            pending_for_row.append((fname, val))
                            continue
                        target_id = id_maps[target_list].get(val)
                        if target_id is None:
                            raise SchemaViolationError(
                                "ORPHAN_LOOKUP_IN_FIXTURE",
                                f"{lname}.{fname}={val} -> {target_list}",
                            )
                        payload[fname] = target_id
                    elif ftype == "User":
                        payload[fname] = store.ensure_user(val)
                    elif ftype in ("Number", "Currency"):
                        payload[fname] = _parse_number(val)
                    else:
                        payload[fname] = val
                created = store.create_item(lname, payload)
                if key_col and created.get(key_col):
                    id_maps[lname][created[key_col]] = created["Id"]
                for fname, key_val in pending_for_row:
                    deferred_links.append((lname, created["Id"], fname, key_val))

        # Pass 2: Patch circular Opportunity <-> WorkHistory lookups.
        for lname, item_id, fname, target_key in deferred_links:
            target_list = store.fields_by_list[lname][fname]["lookupList"]
            target_id = id_maps[target_list].get(target_key)
            if target_id is None:
                raise SchemaViolationError(
                    "ORPHAN_LOOKUP_IN_FIXTURE", f"{lname}#{item_id}.{fname}={target_key}"
                )
            store.update_item(lname, item_id, {fname: target_id})

        return store

    # --------------------------------------------------------- validation
    def _refresh_calculated_fields(self, list_name: str, item: Dict[str, Any]) -> None:
        """Emulate the configured SharePoint calculated field for offline acceptance tests."""
        for fname, fdef in self.fields_by_list[list_name].items():
            if fdef["type"] != "Calculated":
                continue
            if (list_name, fname, fdef.get("formula"), fdef.get("outputType"), fdef.get("fieldRef")) != (
                "WorkHistory", "CompletionFiscalYear",
                '=IF(完成引渡日="","",YEAR(完成引渡日)-IF(MONTH(完成引渡日)<4,1,0))', "Number", ["CompletedOn"],
            ):
                raise SchemaViolationError("CALCULATED_DEFINITION_UNSUPPORTED", f"{list_name}.{fname}")
            completed_on = item.get("CompletedOn")
            if not completed_on:
                item[fname] = None
                continue
            try:
                completed = datetime.fromisoformat(str(completed_on).replace("Z", "+00:00")) if "T" in str(completed_on) else datetime.strptime(str(completed_on), "%Y-%m-%d")
            except ValueError as exc:
                raise SchemaViolationError("FIELD_TYPE", f"{list_name}.CompletedOn") from exc
            item[fname] = completed.year - (1 if completed.month < 4 else 0)

    def _validate_item_payload(
        self,
        list_name: str,
        item: Dict[str, Any],
        *,
        existing_id: Optional[int] = None,
        allow_dangling_lookup: bool = False,
    ) -> None:
        if list_name not in self.lists_schema:
            raise SchemaViolationError("LIST_UNKNOWN", list_name)
        fields = self.fields_by_list[list_name]

        title = item.get("Title")
        if not isinstance(title, str) or not title.strip():
            raise SchemaViolationError("REQUIRED_MISSING", f"{list_name}.Title")
        if has_pii_like_pattern(title):
            raise SyntheticDataGuardError(f"{list_name}.Title contains PII-like pattern")

        allowed_keys = {
            "Id",
            "Title",
            "_etag",
            "_created",
            "_modified",
            "_initial_values",
        } | set(fields)
        unknown = set(item) - allowed_keys
        if unknown:
            raise SchemaViolationError("FIELD_UNKNOWN", f"{list_name}: {sorted(unknown)}")

        for fname, fdef in fields.items():
            val = item.get(fname)
            if val is None or val == "":
                if fdef["required"]:
                    raise SchemaViolationError("REQUIRED_MISSING", f"{list_name}.{fname}")
                continue
            ftype = fdef["type"]
            if ftype == "Choice":
                if not isinstance(val, str) or val not in fdef["choices"]:
                    raise SchemaViolationError("CHOICE_INVALID", f"{list_name}.{fname}")
            elif ftype in ("Text", "Note"):
                if not isinstance(val, str):
                    raise SchemaViolationError("FIELD_TYPE", f"{list_name}.{fname}")
                max_len = fdef.get("maxLength")
                if max_len is not None and len(val) > max_len:
                    raise SchemaViolationError("FIELD_LENGTH", f"{list_name}.{fname}")
                if has_pii_like_pattern(val):
                    raise SyntheticDataGuardError(f"{list_name}.{fname} contains PII-like pattern")
            elif ftype == "DateTime":
                if not isinstance(val, str):
                    raise SchemaViolationError("FIELD_TYPE", f"{list_name}.{fname}")
                try:
                    if "T" in val:
                        datetime.fromisoformat(val.replace("Z", "+00:00"))
                    else:
                        datetime.strptime(val, "%Y-%m-%d")
                except ValueError as exc:
                    raise SchemaViolationError("FIELD_TYPE", f"{list_name}.{fname}") from exc
            elif ftype in ("Number", "Currency") or (ftype == "Calculated" and fdef.get("outputType") in ("Number", "Currency")):
                try:
                    num = _parse_number(val)
                except (ValueError, InvalidOperation) as exc:
                    raise SchemaViolationError("FIELD_TYPE", f"{list_name}.{fname}") from exc
                if "min" in fdef and num < fdef["min"]:
                    raise SchemaViolationError("FIELD_RANGE", f"{list_name}.{fname}")
                if "max" in fdef and num > fdef["max"]:
                    raise SchemaViolationError("FIELD_RANGE", f"{list_name}.{fname}")
            elif ftype == "Lookup":
                if not isinstance(val, int) or isinstance(val, bool) or val < 1:
                    raise SchemaViolationError("LOOKUP_TYPE", f"{list_name}.{fname}")
                if not allow_dangling_lookup and val not in self._items[fdef["lookupList"]]:
                    raise SchemaViolationError(
                        "LOOKUP_TARGET_MISSING",
                        f"{list_name}.{fname} -> {fdef['lookupList']}#{val}",
                    )
            elif ftype == "User":
                if (
                    not isinstance(val, dict)
                    or not isinstance(val.get("Id"), int)
                    or val["Id"] < 1
                    or not isinstance(val.get("Title"), str)
                    or not val["Title"]
                ):
                    raise SchemaViolationError("USER_SHAPE", f"{list_name}.{fname}")
                if has_pii_like_pattern(val["Title"]):
                    raise SyntheticDataGuardError(f"{list_name}.{fname} contains PII-like pattern")

            if fdef.get("unique"):
                for other_id, other in self._items[list_name].items():
                    if other_id != existing_id and other.get(fname) == val:
                        raise SchemaViolationError("UNIQUE_VIOLATION", f"{list_name}.{fname}={val}")

        key_col = KEY_FIELDS[list_name]
        if key_col is not None:
            key_val = item.get(key_col)
            pat = KEY_PATTERNS[list_name]
            if not isinstance(key_val, str) or not pat.fullmatch(key_val):
                raise SchemaViolationError("KEY_FORMAT", f"{list_name}.{key_col}")

    # --------------------------------------------------------- CRUD & ETag
    def get_item(self, list_name: str, item_id: int) -> Optional[Dict[str, Any]]:
        raw = self._items[list_name].get(item_id)
        return copy.deepcopy(raw) if raw is not None else None

    def get_by_key(self, list_name: str, key_value: str) -> Optional[Dict[str, Any]]:
        key_col = KEY_FIELDS[list_name]
        if key_col is None:
            raise ValueError(f"{list_name} has no business key")
        for item in self._items[list_name].values():
            if item.get(key_col) == key_value:
                return copy.deepcopy(item)
        return None

    def list_items(
        self, list_name: str, predicate: Optional[Callable[[Dict[str, Any]], bool]] = None
    ) -> List[Dict[str, Any]]:
        items = [
            copy.deepcopy(item)
            for _, item in sorted(self._items[list_name].items(), key=lambda kv: kv[0])
            if predicate is None or predicate(item)
        ]
        return items

    def list_recycle_bin(self, list_name: str) -> List[Dict[str, Any]]:
        return [
            copy.deepcopy(item)
            for _, item in sorted(self._recycle_bin[list_name].items(), key=lambda kv: kv[0])
        ]

    def create_item(
        self,
        list_name: str,
        fields: Dict[str, Any],
        *,
        allow_dangling_lookup: bool = False,
        created_at: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        faults = self._create_faults.get(list_name)
        if faults:
            raise faults.pop(0)

        item_id = self._next_id[list_name]
        ts = (created_at or self.now()).isoformat()
        record: Dict[str, Any] = {
            "Id": item_id,
            "Title": fields.get("Title", ""),
            "_etag": '"1"',
            "_created": ts,
            "_modified": ts,
        }
        for fname, fdef in self.fields_by_list[list_name].items():
            if fname in fields:
                if fdef["type"] == "Calculated":
                    continue  # Existing DTO clones may contain it; SharePoint ignores calculated writes.
                val = fields[fname]
                if fdef["type"] in ("Number", "Currency") and val not in (None, ""):
                    val = _parse_number(val)
                record[fname] = copy.deepcopy(val) if val != "" else None
            elif "default" in fdef:
                default = fdef["default"]
                record[fname] = (self.now().astimezone(JST).strftime("%Y-%m-%d")
                                 if fdef["type"] == "DateTime" and default == "[today]" else default)
            else:
                record[fname] = None

        self._refresh_calculated_fields(list_name, record)

        # Check for unknown keys passed by caller.
        extra = set(fields) - ({"Title"} | set(self.fields_by_list[list_name]))
        if extra:
            raise SchemaViolationError("FIELD_UNKNOWN", f"{list_name}: {sorted(extra)}")

        self._validate_item_payload(
            list_name, record, existing_id=None, allow_dangling_lookup=allow_dangling_lookup
        )
        # Preserve version 1.0 snapshot (SharePoint version history equivalent) for rollback audit:
        # dynamically snapshot Amount, WorkStatus, and every DateTime column declared in schema.
        record["_initial_values"] = {
            fname: copy.deepcopy(record.get(fname))
            for fname, fdef in self.fields_by_list[list_name].items()
            if fname in ("Amount", "WorkStatus") or fdef.get("type") == "DateTime"
        }
        self._items[list_name][item_id] = record
        self._next_id[list_name] = item_id + 1

        snapshot = copy.deepcopy(record)
        hooks = self._after_create_hooks.get(list_name)
        if hooks:
            hook = hooks.pop(0)
            hook(copy.deepcopy(snapshot))
        return snapshot

    def update_item(
        self,
        list_name: str,
        item_id: int,
        patch: Dict[str, Any],
        *,
        if_match: Optional[str] = None,
        allow_dangling_lookup: bool = False,
    ) -> Dict[str, Any]:
        hooks = self._before_update_hooks.get(list_name)
        if hooks:
            hook = hooks.pop(0)
            hook(item_id, copy.deepcopy(patch))

        faults = self._update_faults.get(list_name)
        if faults:
            raise faults.pop(0)

        current = self._items[list_name].get(item_id)
        if current is None:
            raise StoreOperationError("ITEM_NOT_FOUND", f"{list_name}#{item_id}")

        if if_match is not None and if_match != "*" and current["_etag"] != if_match:
            raise PreconditionFailedError(list_name, item_id, if_match, current["_etag"])

        extra = set(patch) - ({"Title"} | set(self.fields_by_list[list_name]))
        if extra:
            raise SchemaViolationError("FIELD_UNKNOWN", f"{list_name}: {sorted(extra)}")
        for fname in patch:
            if fname != "Title" and self.fields_by_list[list_name][fname]["type"] == "Calculated":
                raise SchemaViolationError("FIELD_READ_ONLY", f"{list_name}.{fname}")

        candidate = copy.deepcopy(current)
        for k, v in patch.items():
            if k == "Title":
                candidate["Title"] = v
            else:
                fdef = self.fields_by_list[list_name][k]
                if fdef["type"] in ("Number", "Currency") and v not in (None, ""):
                    v = _parse_number(v)
                candidate[k] = copy.deepcopy(v) if v != "" else None

        self._refresh_calculated_fields(list_name, candidate)

        etag_num = int(current["_etag"].strip('"')) + 1
        candidate["_etag"] = f'"{etag_num}"'
        candidate["_modified"] = self.now().isoformat()

        self._validate_item_payload(
            list_name, candidate, existing_id=item_id, allow_dangling_lookup=allow_dangling_lookup
        )
        self._items[list_name][item_id] = candidate
        return copy.deepcopy(candidate)

    def soft_delete_item(self, list_name: str, item_id: int) -> Dict[str, Any]:
        """Move item to the recycle bin (simulates SharePoint recycle bin, never hard-deletes)."""
        current = self._items[list_name].pop(item_id, None)
        if current is None:
            raise StoreOperationError("ITEM_NOT_FOUND", f"{list_name}#{item_id}")
        current["_deleted_at"] = self.now().isoformat()
        self._recycle_bin[list_name][item_id] = current
        return copy.deepcopy(current)

    def restore_item(
        self, list_name: str, original_id: int, *, assign_new_id: bool = False
    ) -> Dict[str, Any]:
        """Restore an item from the recycle bin (optionally with a new SharePoint ID per Rollback §3)."""
        rec = self._recycle_bin[list_name].pop(original_id, None)
        if rec is None:
            raise StoreOperationError("RECYCLE_ITEM_NOT_FOUND", f"{list_name}#{original_id}")
        rec = copy.deepcopy(rec)
        rec.pop("_deleted_at", None)
        if assign_new_id or original_id in self._items[list_name]:
            new_id = self._next_id[list_name]
            self._next_id[list_name] = new_id + 1
            rec["Id"] = new_id
        etag_num = int(rec["_etag"].strip('"')) + 1
        rec["_etag"] = f'"{etag_num}"'
        rec["_modified"] = self.now().isoformat()
        self._validate_item_payload(list_name, rec, existing_id=rec["Id"], allow_dangling_lookup=True)
        self._items[list_name][rec["Id"]] = rec
        return copy.deepcopy(rec)

    def next_work_id(self) -> str:
        """Allocate next W + 5-digit WorkId (max existing across active + recycle bin + 1)."""
        max_num = 0
        for bucket in (self._items["WorkHistory"].values(), self._recycle_bin["WorkHistory"].values()):
            for item in bucket:
                wid = item.get("WorkId") or ""
                m = re.fullmatch(r"W(\d+)", wid)
                if m:
                    max_num = max(max_num, int(m.group(1)))
        return f"W{max_num + 1:05d}"

    def to_rest_item(self, list_name: str, item: Dict[str, Any]) -> Dict[str, Any]:
        """Serialize an item into SharePoint REST expanded shape for contract.validate_item."""
        fields = self.fields_by_list[list_name]
        out: Dict[str, Any] = {"Id": item["Id"], "Title": item["Title"]}
        for fname, fdef in fields.items():
            val = item.get(fname)
            if val is None:
                out[fname] = None
                continue
            if fdef["type"] == "Lookup":
                target = self._items[fdef["lookupList"]].get(val)
                if target is None:
                    out[fname] = {"Id": val, fdef["lookupField"]: None}
                else:
                    out[fname] = {"Id": val, fdef["lookupField"]: target.get(fdef["lookupField"])}
            else:
                out[fname] = copy.deepcopy(val)
        return out

    def record_audit_event(
        self,
        *,
        event: str,
        opportunity_id: str,
        error_code: Optional[str] = None,
        work_id: Optional[str] = None,
        run_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Append a PII-free structured audit record (IDs + codes only, per §9)."""
        entry = {
            "timestamp": self.now().isoformat(),
            "event": event,
            "opportunityId": opportunity_id,
            "workId": work_id,
            "runId": run_id,
            "errorCode": error_code,
        }
        self.audit_events.append(entry)
        return entry
