#!/usr/bin/env python3
"""Migrate Properties.BuiltAgeBand legacy values to the SSOT 8 choices.

Aligns strictly with the repository SSOT in ``provisioning/schema/lists.json``
(list ``Properties``, SharePoint title ``物件``) and Power Automate Flow09/Flow10
(``tools/powerapps/built_age_band_sync.py``):

* Auto-derived 6 choices (PR #340 JST calendar-year difference from ``CompletionDate``):
  ``1ヶ月点検``, ``1年点検``, ``2年点検``, ``10年点検``, ``20年点検``, ``20年以上``
* Protected 2 choices (never auto-derived, never overwritten):
  ``未実施``, ``要望なし``
* Observed legacy values in sandbox (689 items + 2 blank with ``CompletionDate`` = 691+):
  ``築2年未満``, ``2〜10年``, ``10〜20年``, ``平成6年以前``

Default mode is a read-only dry run (zero SharePoint writes) that outputs the
planned changes to CSV and an audit summary to JSON. ``--apply`` is opt-in,
sandbox-guarded by default, performs fresh re-read + ETag/Modified concurrency
checks before every single-column MERGE (``BuiltAgeBand`` only), and enforces a
bounded circuit breaker (``--max-updates``, default 50).

No modification to ``provisioning/schema/lists.json`` is required.
Stdlib only.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMA = ROOT / "provisioning" / "schema" / "lists.json"
ALLOWED_SANDBOX_URL = "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox"
SANDBOX_PROPERTIES_LIST_GUID = "274d16a4-25c7-426c-9df6-236f291cb48e"
DEFAULT_RUN_ID = "BUILTAGE-MIG-001"
RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
GUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
MIN_VALID_YEAR = 1900
JST = timezone(timedelta(hours=9))

AUTO_DERIVED_BANDS: Tuple[str, ...] = (
    "1ヶ月点検",
    "1年点検",
    "2年点検",
    "10年点検",
    "20年点検",
    "20年以上",
)
PROTECTED_BANDS: Tuple[str, ...] = (
    "未実施",
    "要望なし",
)
SSOT_ALL_BANDS: Tuple[str, ...] = AUTO_DERIVED_BANDS + PROTECTED_BANDS

OBSERVED_LEGACY_BANDS: Tuple[str, ...] = (
    "築2年未満",
    "2〜10年",
    "10〜20年",
    "平成6年以前",
)

# Informational mapping table showing how each observed legacy label resolves
# via CompletionDate (PR #340 calendar-year difference) into the SSOT 6 auto-derived bands.
# Static 1:1 string mapping is intentionally NOT used because legacy ranges overlap
# multiple inspection bands; CompletionDate is the authoritative source of truth.
LEGACY_BAND_MAPPING_REFERENCE: Dict[str, Tuple[str, ...]] = OrderedDict([
    ("築2年未満", ("1ヶ月点検", "1年点検", "2年点検")),
    ("2〜10年", ("2年点検", "10年点検")),
    ("10〜20年", ("10年点検", "20年点検")),
    ("平成6年以前", ("20年以上",)),
])

# Retired 4-band labels that must never be written as targets.
FORBIDDEN_RETIRED_LABELS: Tuple[str, ...] = (
    "築5年未満",
    "5〜10年",
)

OUT_PLAN_CSV = "builtageband_migration_plan.csv"
OUT_REPORT_JSON = "builtageband_migration_report.json"
PLAN_CSV_COLUMNS: Tuple[str, ...] = (
    "ItemId",
    "PropertyId",
    "CompletionDate",
    "CurrentBuiltAgeBand",
    "TargetBuiltAgeBand",
    "Action",
    "Reason",
    "Modified",
)

_DATE_YMD_RE = re.compile(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$")


class MigrationError(Exception):
    """Structured fail-closed error with machine-readable code."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class ItemPlan:
    item_id: Optional[int]
    property_id: str
    completion_date: str
    current_band: str
    target_band: str
    action: str  # "UPDATE" | "SKIP"
    reason: str
    modified: str
    etag: str = ""

    def to_csv_row(self) -> Dict[str, Any]:
        return {
            "ItemId": "" if self.item_id is None else str(self.item_id),
            "PropertyId": self.property_id,
            "CompletionDate": self.completion_date,
            "CurrentBuiltAgeBand": self.current_band,
            "TargetBuiltAgeBand": self.target_band,
            "Action": self.action,
            "Reason": self.reason,
            "Modified": self.modified,
        }


def load_properties_schema(schema_path: Path = DEFAULT_SCHEMA) -> Dict[str, Any]:
    """Read and validate Properties.BuiltAgeBand and CompletionDate from lists.json (read-only)."""
    data = json.loads(Path(schema_path).read_text(encoding="utf-8-sig"))
    lists_by_name = {lst["internalName"]: lst for lst in data.get("lists", [])}
    if "Properties" not in lists_by_name:
        raise MigrationError("SCHEMA_LIST_MISSING", "Properties")

    prop_list = lists_by_name["Properties"]
    fields = {f["internalName"]: f for f in prop_list.get("fields", [])}

    band_field = fields.get("BuiltAgeBand")
    if not band_field or band_field.get("type") != "Choice":
        raise MigrationError("SCHEMA_FIELD_INVALID", "Properties.BuiltAgeBand must be Choice")
    choices = tuple(band_field.get("choices", []))
    if choices != SSOT_ALL_BANDS:
        raise MigrationError(
            "SCHEMA_CHOICES_MISMATCH",
            f"lists.json Properties.BuiltAgeBand {choices!r} != expected SSOT {SSOT_ALL_BANDS!r}",
        )

    comp_field = fields.get("CompletionDate")
    if not comp_field or comp_field.get("type") != "DateTime":
        raise MigrationError("SCHEMA_FIELD_INVALID", "Properties.CompletionDate must be DateTime")

    return {
        "list_internal_name": prop_list["internalName"],
        "list_title": prop_list["name"],
        "choices": list(choices),
        "auto_derived_choices": list(AUTO_DERIVED_BANDS),
        "protected_choices": list(PROTECTED_BANDS),
    }


def decode_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp932"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    raise MigrationError("INPUT_ENCODING_UNSUPPORTED")


def read_csv_rows(path: Path) -> List[Dict[str, str]]:
    text = decode_bytes(Path(path).read_bytes())
    reader = csv.DictReader(io.StringIO(text, newline=""))
    return [
        {k.strip(): (v or "").strip() for k, v in row.items() if k is not None}
        for row in reader
    ]


def parse_item_id(item: Mapping[str, Any]) -> Optional[int]:
    """Validate SharePoint list item ID as a positive integer (fail-closed)."""
    raw: Any = None
    for key in ("ID", "Id", "id", "ItemId"):
        if key in item and item[key] not in (None, ""):
            raw = item[key]
            break
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw > 0 else None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        try:
            val = int(text)
        except ValueError:
            return None
        return val if val > 0 else None
    return None


def extract_band_value(item: Mapping[str, Any]) -> str:
    """Extract BuiltAgeBand from SharePoint REST, Power Automate, or CSV shapes."""
    raw: Any = None
    if "BuiltAgeBand/Value" in item:
        raw = item.get("BuiltAgeBand/Value")
    elif "BuiltAgeBand" in item:
        raw = item.get("BuiltAgeBand")
    elif "築年帯" in item:
        raw = item.get("築年帯")
    if isinstance(raw, Mapping):
        raw = raw.get("Value")
    if raw is None:
        return ""
    if not isinstance(raw, str):
        return str(raw).strip()
    return raw.strip()


def extract_completion_date_raw(item: Mapping[str, Any]) -> Any:
    for key in ("CompletionDate", "竣工年月日"):
        if key in item:
            return item.get(key)
    return None


def extract_property_id(item: Mapping[str, Any]) -> str:
    for key in ("PropertyId", "物件ID"):
        val = item.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return ""


def extract_modified(item: Mapping[str, Any]) -> str:
    for key in ("Modified", "更新日時"):
        val = item.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return ""


def extract_etag(item: Mapping[str, Any]) -> str:
    for key in ("odata.etag", "@odata.etag", "etag", "eTag", "ETag"):
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    meta = item.get("__metadata")
    if isinstance(meta, Mapping):
        val = meta.get("etag")
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def parse_completion_date_jst(raw: Any) -> Optional[date]:
    """Parse SharePoint CompletionDate into a JST calendar date (fail-closed)."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, datetime):
        dt = raw if raw.tzinfo is not None else raw.replace(tzinfo=timezone.utc)
        return dt.astimezone(JST).date()
    if isinstance(raw, date):
        return raw
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    m = _DATE_YMD_RE.match(text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    iso = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(JST).date()


def calc_target_built_age_band(completion_date_jst: date, today_jst: date) -> Optional[str]:
    """Compute SSOT 6-band inspection value using PR #340 JST calendar-year difference.

    Matches ``tools/powerapps/built_age_band_sync.py`` and Flow09/Flow10 verbatim:
    * age < 1   -> 1ヶ月点検
    * age < 2   -> 1年点検
    * age < 3   -> 2年点検
    * age <= 10 -> 10年点検
    * age <= 20 -> 20年点検
    * age > 20  -> 20年以上

    Returns None when ``completion_date_jst`` is before 1900 or in the future.
    Never returns protected values (``未実施`` / ``要望なし``).
    """
    if completion_date_jst.year < MIN_VALID_YEAR or completion_date_jst > today_jst:
        return None
    age_years = today_jst.year - completion_date_jst.year
    if age_years < 1:
        return "1ヶ月点検"
    if age_years < 2:
        return "1年点検"
    if age_years < 3:
        return "2年点検"
    if age_years <= 10:
        return "10年点検"
    if age_years <= 20:
        return "20年点検"
    return "20年以上"


def evaluate_property_item(
    item: Mapping[str, Any],
    today_jst: date,
    *,
    legacy_only: bool = False,
) -> ItemPlan:
    """Classify a single Properties item into UPDATE or SKIP (fail-closed)."""
    item_id = parse_item_id(item)
    property_id = extract_property_id(item)
    current_band = extract_band_value(item)
    modified = extract_modified(item)
    etag = extract_etag(item)
    raw_comp = extract_completion_date_raw(item)

    if item_id is None:
        return ItemPlan(
            item_id=None,
            property_id=property_id,
            completion_date="",
            current_band=current_band,
            target_band="",
            action="SKIP",
            reason="INVALID_ITEM_ID",
            modified=modified,
            etag=etag,
        )

    # Protected bands are NEVER overwritten, regardless of CompletionDate or mode.
    if current_band in PROTECTED_BANDS:
        comp_parsed = parse_completion_date_jst(raw_comp)
        return ItemPlan(
            item_id=item_id,
            property_id=property_id,
            completion_date=comp_parsed.isoformat() if comp_parsed else "",
            current_band=current_band,
            target_band="",
            action="SKIP",
            reason="PROTECTED_VALUE",
            modified=modified,
            etag=etag,
        )

    # Validate CompletionDate (never fall back to BuiltYear).
    if raw_comp is None or (isinstance(raw_comp, str) and not raw_comp.strip()):
        return ItemPlan(
            item_id=item_id,
            property_id=property_id,
            completion_date="",
            current_band=current_band,
            target_band="",
            action="SKIP",
            reason="MISSING_COMPLETION_DATE",
            modified=modified,
            etag=etag,
        )

    comp_date = parse_completion_date_jst(raw_comp)
    if comp_date is None or comp_date.year < MIN_VALID_YEAR:
        return ItemPlan(
            item_id=item_id,
            property_id=property_id,
            completion_date="",
            current_band=current_band,
            target_band="",
            action="SKIP",
            reason="INVALID_COMPLETION_DATE",
            modified=modified,
            etag=etag,
        )
    if comp_date > today_jst:
        return ItemPlan(
            item_id=item_id,
            property_id=property_id,
            completion_date=comp_date.isoformat(),
            current_band=current_band,
            target_band="",
            action="SKIP",
            reason="FUTURE_COMPLETION_DATE",
            modified=modified,
            etag=etag,
        )

    comp_iso = comp_date.isoformat()

    # Classify current_band eligibility (fail-closed on unknown strings).
    is_legacy = current_band in OBSERVED_LEGACY_BANDS
    is_blank = current_band == ""
    is_auto_ssot = current_band in AUTO_DERIVED_BANDS

    if not (is_legacy or is_blank or is_auto_ssot):
        return ItemPlan(
            item_id=item_id,
            property_id=property_id,
            completion_date=comp_iso,
            current_band=current_band,
            target_band="",
            action="SKIP",
            reason="UNKNOWN_CURRENT_VALUE",
            modified=modified,
            etag=etag,
        )

    if legacy_only and is_auto_ssot:
        return ItemPlan(
            item_id=item_id,
            property_id=property_id,
            completion_date=comp_iso,
            current_band=current_band,
            target_band="",
            action="SKIP",
            reason="EXISTING_SSOT_SKIPPED_LEGACY_ONLY",
            modified=modified,
            etag=etag,
        )

    target_band = calc_target_built_age_band(comp_date, today_jst)
    if target_band is None or target_band not in AUTO_DERIVED_BANDS or target_band in FORBIDDEN_RETIRED_LABELS:
        return ItemPlan(
            item_id=item_id,
            property_id=property_id,
            completion_date=comp_iso,
            current_band=current_band,
            target_band="",
            action="SKIP",
            reason="INVALID_COMPLETION_DATE",
            modified=modified,
            etag=etag,
        )

    if current_band == target_band:
        return ItemPlan(
            item_id=item_id,
            property_id=property_id,
            completion_date=comp_iso,
            current_band=current_band,
            target_band=target_band,
            action="SKIP",
            reason="ALREADY_MATCHES",
            modified=modified,
            etag=etag,
        )

    if is_legacy:
        reason = "LEGACY_VALUE_MIGRATION"
    elif is_blank:
        reason = "BLANK_BACKFILL"
    else:
        reason = "AUTO_DERIVED_RECLASSIFY"

    return ItemPlan(
        item_id=item_id,
        property_id=property_id,
        completion_date=comp_iso,
        current_band=current_band,
        target_band=target_band,
        action="UPDATE",
        reason=reason,
        modified=modified,
        etag=etag,
    )


def plan_migration(
    property_rows: Iterable[Mapping[str, Any]],
    schema_info: Mapping[str, Any],
    *,
    today_jst: date,
    legacy_only: bool = False,
    run_id: str = DEFAULT_RUN_ID,
) -> Tuple[List[ItemPlan], Dict[str, Any]]:
    """Evaluate all property items and build deterministic plan rows and audit report."""
    if not RUN_ID_RE.match(run_id):
        raise MigrationError("INVALID_RUN_ID", run_id)

    plans: List[ItemPlan] = []
    reason_counts: Counter[str] = Counter()
    current_dist: Counter[str] = Counter()
    target_dist: Counter[str] = Counter()
    transitions: Counter[str] = Counter()
    unknown_values: Counter[str] = Counter()
    seen_ids = set()

    for row in property_rows:
        plan = evaluate_property_item(row, today_jst, legacy_only=legacy_only)
        if plan.item_id is not None:
            if plan.item_id in seen_ids:
                raise MigrationError("DUPLICATE_ITEM_ID", str(plan.item_id))
            seen_ids.add(plan.item_id)
        plans.append(plan)

        reason_counts[plan.reason] += 1
        current_label = plan.current_band if plan.current_band else "(空欄)"
        current_dist[current_label] += 1

        if plan.reason == "UNKNOWN_CURRENT_VALUE":
            unknown_values[plan.current_band] += 1

        if plan.action == "UPDATE":
            target_dist[plan.target_band] += 1
            transitions[f"{current_label} -> {plan.target_band}"] += 1

    # Stable deterministic order: by ItemId ascending (None last), then PropertyId.
    plans.sort(key=lambda p: (p.item_id is None, p.item_id or 0, p.property_id))

    planned_updates = [p for p in plans if p.action == "UPDATE"]
    skipped_items = [p for p in plans if p.action == "SKIP"]

    warnings: List[Dict[str, Any]] = []
    for val, cnt in sorted(unknown_values.items()):
        warnings.append({
            "code": "UNKNOWN_CURRENT_VALUE_SKIPPED",
            "value": val,
            "count": cnt,
        })
    if reason_counts["INVALID_ITEM_ID"]:
        warnings.append({
            "code": "INVALID_ITEM_ID_SKIPPED",
            "count": reason_counts["INVALID_ITEM_ID"],
        })
    if reason_counts["INVALID_COMPLETION_DATE"]:
        warnings.append({
            "code": "INVALID_COMPLETION_DATE_SKIPPED",
            "count": reason_counts["INVALID_COMPLETION_DATE"],
        })
    if reason_counts["FUTURE_COMPLETION_DATE"]:
        warnings.append({
            "code": "FUTURE_COMPLETION_DATE_SKIPPED",
            "count": reason_counts["FUTURE_COMPLETION_DATE"],
        })

    counts = OrderedDict([
        ("total_properties", len(plans)),
        ("planned_updates", len(planned_updates)),
        ("legacy_value_migrations", reason_counts["LEGACY_VALUE_MIGRATION"]),
        ("blank_backfills", reason_counts["BLANK_BACKFILL"]),
        ("auto_derived_reclassifications", reason_counts["AUTO_DERIVED_RECLASSIFY"]),
        ("skipped_total", len(skipped_items)),
        ("skipped_already_matches", reason_counts["ALREADY_MATCHES"]),
        ("skipped_protected", reason_counts["PROTECTED_VALUE"]),
        ("skipped_missing_completion_date", reason_counts["MISSING_COMPLETION_DATE"]),
        ("skipped_invalid_completion_date", reason_counts["INVALID_COMPLETION_DATE"]),
        ("skipped_future_completion_date", reason_counts["FUTURE_COMPLETION_DATE"]),
        ("skipped_unknown_current_value", reason_counts["UNKNOWN_CURRENT_VALUE"]),
        ("skipped_existing_ssot_legacy_only", reason_counts["EXISTING_SSOT_SKIPPED_LEGACY_ONLY"]),
        ("skipped_invalid_item_id", reason_counts["INVALID_ITEM_ID"]),
        ("warnings", len(warnings)),
    ])

    report: Dict[str, Any] = OrderedDict([
        ("tool", "builtageband_migration"),
        ("mode", "dry-run"),
        ("scope", "legacy-only" if legacy_only else "all"),
        ("as_of_jst", today_jst.isoformat()),
        ("run_id", run_id),
        ("schema_change_required", False),
        ("target_list", OrderedDict([
            ("internalName", schema_info["list_internal_name"]),
            ("title", schema_info["list_title"]),
        ])),
        ("ssot_choices", list(schema_info["choices"])),
        ("counts", counts),
        ("current_band_distribution", OrderedDict(sorted(current_dist.items(), key=lambda kv: (-kv[1], kv[0])))),
        ("target_band_distribution", OrderedDict(
            (band, target_dist[band]) for band in AUTO_DERIVED_BANDS if target_dist[band] > 0
        )),
        ("transition_matrix", OrderedDict(sorted(transitions.items(), key=lambda kv: (-kv[1], kv[0])))),
        ("unknown_values", OrderedDict(sorted(unknown_values.items()))),
        ("warnings", warnings),
    ])
    return plans, report


def write_plan_outputs(
    out_dir: Path,
    plans: Sequence[ItemPlan],
    report: Mapping[str, Any],
    *,
    include_skipped: bool = False,
    overwrite: bool = False,
) -> Tuple[Path, Path]:
    """Write dry-run/apply CSV plan and JSON report (no PII fields)."""
    out_dir = Path(out_dir)
    csv_path = out_dir / OUT_PLAN_CSV
    json_path = out_dir / OUT_REPORT_JSON
    existing = [p.name for p in (csv_path, json_path) if p.exists()]
    if existing and not overwrite:
        raise MigrationError("OUTPUT_EXISTS", ",".join(existing))
    out_dir.mkdir(parents=True, exist_ok=True)

    rows_to_write = list(plans) if include_skipped else [p for p in plans if p.action == "UPDATE"]
    with open(csv_path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=PLAN_CSV_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for plan in rows_to_write:
            writer.writerow(plan.to_csv_row())

    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return csv_path, json_path


class SharePointPropertyClient:
    """Minimal REST client restricted to Properties (read + single-column BuiltAgeBand MERGE)."""

    def __init__(
        self,
        site_url: str,
        access_token: str,
        *,
        list_title: str = "物件",
        list_guid: Optional[str] = None,
        allow_non_sandbox: bool = False,
        max_retries: int = 2,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        cleaned = site_url.rstrip("/")
        if not allow_non_sandbox and cleaned.lower() != ALLOWED_SANDBOX_URL.lower():
            raise MigrationError(
                "SITE_URL_NOT_SANDBOX",
                f"Refusing non-sandbox site without --allow-non-sandbox: {cleaned}",
            )
        if not access_token or not access_token.strip():
            raise MigrationError("ACCESS_TOKEN_MISSING", "SharePoint bearer token is required")
        if list_guid is not None:
            cleaned_guid = list_guid.strip().strip("{}")
            if not GUID_RE.match(cleaned_guid):
                raise MigrationError("INVALID_LIST_GUID", list_guid)
            list_guid = cleaned_guid
        self.site_url = cleaned
        self.access_token = access_token.strip()
        self.list_title = list_title
        self.list_guid = list_guid
        self.max_retries = max(0, int(max_retries))
        self._sleep = sleep_fn

    def _list_path(self) -> str:
        if self.list_guid:
            return f"/_api/web/lists(guid'{self.list_guid}')"
        return f"/_api/web/lists/getbytitle('{quote(self.list_title, safe='')}')"

    def _resolve_url(self, url_or_path: str) -> str:
        if url_or_path.startswith("/") and not url_or_path.startswith("//"):
            return self.site_url + url_or_path
        if url_or_path.lower().startswith(self.site_url.lower() + "/"):
            return url_or_path
        raise MigrationError("SHAREPOINT_NEXT_LINK_OUT_OF_SCOPE", url_or_path)

    def _request(
        self,
        method: str,
        relative_or_full_url: str,
        data: Optional[Dict[str, Any]] = None,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> Tuple[int, Dict[str, Any], Dict[str, str]]:
        headers = {
            "Accept": "application/json;odata=minimalmetadata",
            "Authorization": f"Bearer {self.access_token}",
        }
        if extra_headers:
            headers.update(extra_headers)
        payload_bytes: Optional[bytes] = None
        if data is not None:
            headers["Content-Type"] = "application/json;odata=nometadata;charset=utf-8"
            payload_bytes = json.dumps(data, ensure_ascii=False).encode("utf-8")

        url = self._resolve_url(relative_or_full_url)
        attempt = 0
        while True:
            req = Request(url, data=payload_bytes, headers=headers, method=method)
            try:
                with urlopen(req, timeout=30) as resp:
                    status = getattr(resp, "status", 200)
                    raw = resp.read().decode("utf-8").strip()
                    resp_headers = {k.lower(): v for k, v in resp.headers.items()} if resp.headers else {}
                    body = json.loads(raw) if raw else {}
                    return status, body, resp_headers
            except HTTPError as err:
                if err.code in (429, 503) and attempt < self.max_retries:
                    retry_after_raw = err.headers.get("Retry-After") if err.headers else None
                    try:
                        delay = max(1.0, min(60.0, float(retry_after_raw))) if retry_after_raw else float(2 ** (attempt + 1))
                    except ValueError:
                        delay = float(2 ** (attempt + 1))
                    attempt += 1
                    self._sleep(delay)
                    continue
                if err.code == 412:
                    return 412, {}, {}
                detail = ""
                try:
                    detail = err.read().decode("utf-8", errors="replace").strip()[:300]
                except OSError:
                    pass
                raise MigrationError("SHAREPOINT_REQUEST_FAILED", f"{err} {detail}".strip()) from err
            except (URLError, OSError) as err:
                raise MigrationError("SHAREPOINT_REQUEST_FAILED", str(err)) from err

    def list_properties(self, page_size: int = 5000) -> List[Dict[str, Any]]:
        """Read all Properties items (only fields required for BuiltAgeBand migration; no PII)."""
        fields = ("Id", "PropertyId", "CompletionDate", "BuiltAgeBand", "Modified")
        select = quote(",".join(fields), safe=",")
        next_url: Optional[str] = f"{self._list_path()}/items?$select={select}&$top={int(page_size)}"
        items: List[Dict[str, Any]] = []
        while next_url:
            _, payload, _ = self._request("GET", next_url)
            items.extend(payload.get("value", []))
            next_url = payload.get("odata.nextLink") or payload.get("@odata.nextLink")
        return items

    def get_property(self, item_id: int) -> Dict[str, Any]:
        """Fresh re-read of a single Properties item before patching."""
        fields = ("Id", "PropertyId", "CompletionDate", "BuiltAgeBand", "Modified")
        select = quote(",".join(fields), safe=",")
        _, payload, resp_headers = self._request("GET", f"{self._list_path()}/items({int(item_id)})?$select={select}")
        if not extract_etag(payload) and resp_headers.get("etag"):
            payload = dict(payload)
            payload["odata.etag"] = resp_headers["etag"]
        return payload

    def patch_built_age_band(self, item_id: int, target_band: str, etag: str) -> int:
        """Single-column MERGE updating ONLY BuiltAgeBand with strict ETag guard."""
        if target_band not in AUTO_DERIVED_BANDS:
            raise MigrationError("INVALID_TARGET_BAND", target_band)
        if not etag or not etag.strip():
            raise MigrationError("ETAG_REQUIRED", f"ItemId={item_id}")
        status, _, _ = self._request(
            "POST",
            f"{self._list_path()}/items({int(item_id)})",
            {"BuiltAgeBand": target_band},
            extra_headers={
                "X-HTTP-Method": "MERGE",
                "IF-MATCH": etag.strip(),
            },
        )
        return status


def apply_migration(
    client: SharePointPropertyClient,
    plans: Sequence[ItemPlan],
    *,
    today_jst: date,
    legacy_only: bool = False,
    max_updates: int = 50,
    delay_ms: int = 0,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Dict[str, Any]:
    """Apply planned BuiltAgeBand updates safely with re-read, ETag check, and circuit breaker."""
    if max_updates < 0:
        raise MigrationError("INVALID_MAX_UPDATES", str(max_updates))

    update_plans = [p for p in plans if p.action == "UPDATE"]
    applied_items: List[Dict[str, Any]] = []
    already_matched_ids: List[int] = []
    concurrent_skips: List[Dict[str, Any]] = []
    cap_reached_ids: List[int] = []
    errors: List[Dict[str, Any]] = []

    for plan in update_plans:
        if plan.item_id is None:
            errors.append({"ItemId": None, "code": "INVALID_ITEM_ID"})
            continue

        if len(applied_items) >= max_updates:
            cap_reached_ids.append(plan.item_id)
            continue

        # Fresh re-read before patching (Flow09/Flow10 parity).
        try:
            latest = client.get_property(plan.item_id)
        except MigrationError as err:
            errors.append({"ItemId": plan.item_id, "code": err.code, "detail": err.detail})
            continue

        latest_id = parse_item_id(latest)
        if latest_id != plan.item_id:
            concurrent_skips.append({
                "ItemId": plan.item_id,
                "reason": "ID_MISMATCH",
            })
            continue

        latest_mod = extract_modified(latest)
        if plan.modified and latest_mod != plan.modified:
            concurrent_skips.append({
                "ItemId": plan.item_id,
                "reason": "CONCURRENT_MODIFICATION",
            })
            continue

        re_eval = evaluate_property_item(latest, today_jst, legacy_only=legacy_only)
        if re_eval.action != "UPDATE":
            if re_eval.reason == "ALREADY_MATCHES":
                already_matched_ids.append(plan.item_id)
            else:
                concurrent_skips.append({
                    "ItemId": plan.item_id,
                    "reason": re_eval.reason,
                })
            continue

        if re_eval.target_band != plan.target_band:
            concurrent_skips.append({
                "ItemId": plan.item_id,
                "reason": "TARGET_DRIFTED_ON_REREAD",
            })
            continue

        etag = extract_etag(latest)
        if not etag:
            errors.append({"ItemId": plan.item_id, "code": "ETAG_REQUIRED"})
            continue

        try:
            status = client.patch_built_age_band(plan.item_id, re_eval.target_band, etag)
        except MigrationError as err:
            errors.append({"ItemId": plan.item_id, "code": err.code, "detail": err.detail})
            continue

        if status == 412:
            concurrent_skips.append({
                "ItemId": plan.item_id,
                "reason": "ETAG_CONFLICT_412",
            })
            continue
        if status not in (200, 204):
            errors.append({"ItemId": plan.item_id, "code": "PATCH_UNEXPECTED_STATUS", "status": status})
            continue

        applied_items.append({
            "ItemId": plan.item_id,
            "PropertyId": plan.property_id,
            "From": plan.current_band,
            "To": re_eval.target_band,
            "Reason": plan.reason,
        })
        if delay_ms > 0:
            sleep_fn(delay_ms / 1000.0)

    return OrderedDict([
        ("planned_count", len(update_plans)),
        ("applied_count", len(applied_items)),
        ("already_matched_count", len(already_matched_ids)),
        ("concurrent_skip_count", len(concurrent_skips)),
        ("cap_reached_count", len(cap_reached_ids)),
        ("error_count", len(errors)),
        ("circuit_breaker_tripped", len(cap_reached_ids) > 0),
        ("remaining_needs_rerun", len(cap_reached_ids) > 0 or len(concurrent_skips) > 0 or len(errors) > 0),
        ("applied_items", applied_items),
        ("already_matched_ids", already_matched_ids),
        ("concurrent_skips", concurrent_skips),
        ("cap_reached_ids", cap_reached_ids),
        ("errors", errors),
    ])


def _parse_as_of_date(raw: Optional[str]) -> date:
    if not raw:
        return datetime.now(JST).date()
    parsed = parse_completion_date_jst(raw)
    if parsed is None:
        raise MigrationError("INVALID_AS_OF_DATE", raw)
    return parsed


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input-csv", type=Path, help="Local CSV export of Properties (offline dry-run)")
    ap.add_argument("--from-sharepoint", action="store_true", help="Read live Properties items from SharePoint REST API")
    ap.add_argument("--apply", action="store_true", help="Apply BuiltAgeBand updates to SharePoint (opt-in; default is dry-run)")
    ap.add_argument("--legacy-only", action="store_true", help="Target only observed legacy values + blank-with-CompletionDate (skip existing SSOT bands)")
    ap.add_argument("--as-of", dest="as_of", help="Reference JST date YYYY-MM-DD (default: today JST)")
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out-dir", type=Path, help="Directory to write CSV plan and JSON report")
    ap.add_argument("--include-skipped", action="store_true", help="Include SKIP rows in the output CSV plan")
    ap.add_argument("--overwrite", action="store_true", help="Overwrite existing output files in --out-dir")
    ap.add_argument("--run-id", default=DEFAULT_RUN_ID)
    ap.add_argument("--max-updates", type=int, default=50, help="Circuit breaker cap per --apply run (default: 50)")
    ap.add_argument("--delay-ms", type=int, default=100, help="Delay in ms between PATCH requests during --apply (default: 100)")
    ap.add_argument("--site-url", default=ALLOWED_SANDBOX_URL)
    ap.add_argument("--list-title", help="SharePoint list title (default: from lists.json, '物件')")
    ap.add_argument("--list-guid", help="Optional SharePoint list GUID (overrides --list-title)")
    ap.add_argument("--token-env", default="SHAREPOINT_ACCESS_TOKEN")
    ap.add_argument("--allow-non-sandbox", action="store_true")
    ap.add_argument("--json", action="store_true", help="Print JSON report to stdout")
    args = ap.parse_args(argv)

    schema_info = load_properties_schema(args.schema)
    today_jst = _parse_as_of_date(args.as_of)

    client: Optional[SharePointPropertyClient] = None
    if args.from_sharepoint or args.apply:
        token = os.environ.get(args.token_env, "")
        client = SharePointPropertyClient(
            site_url=args.site_url,
            access_token=token,
            list_title=args.list_title or schema_info["list_title"],
            list_guid=args.list_guid,
            allow_non_sandbox=args.allow_non_sandbox,
        )

    if args.input_csv:
        property_rows: List[Mapping[str, Any]] = read_csv_rows(args.input_csv)
    elif client is not None:
        property_rows = client.list_properties()
    else:
        raise MigrationError("INPUT_REQUIRED", "Specify --input-csv or --from-sharepoint")

    plans, report = plan_migration(
        property_rows=property_rows,
        schema_info=schema_info,
        today_jst=today_jst,
        legacy_only=args.legacy_only,
        run_id=args.run_id,
    )

    if args.apply:
        assert client is not None
        report["mode"] = "apply"
        report["apply_result"] = apply_migration(
            client,
            plans,
            today_jst=today_jst,
            legacy_only=args.legacy_only,
            max_updates=args.max_updates,
            delay_ms=args.delay_ms,
        )

    if args.out_dir:
        write_plan_outputs(
            args.out_dir,
            plans,
            report,
            include_skipped=args.include_skipped,
            overwrite=args.overwrite,
        )

    if args.json:
        sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    else:
        c = report["counts"]
        summary = (
            f"[{report['mode']}] scope={report['scope']} as_of={report['as_of_jst']} "
            f"total={c['total_properties']} planned_updates={c['planned_updates']} "
            f"(legacy={c['legacy_value_migrations']}, blank={c['blank_backfills']}, "
            f"reclassify={c['auto_derived_reclassifications']}) "
            f"skipped={c['skipped_total']} warnings={c['warnings']}"
        )
        if "apply_result" in report:
            ar = report["apply_result"]
            summary += (
                f" | applied={ar['applied_count']} already_matched={ar['already_matched_count']} "
                f"concurrent_skip={ar['concurrent_skip_count']} cap_reached={ar['cap_reached_count']} "
                f"errors={ar['error_count']}"
            )
        sys.stdout.write(summary + "\n")

    if "apply_result" in report and report["apply_result"]["error_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
