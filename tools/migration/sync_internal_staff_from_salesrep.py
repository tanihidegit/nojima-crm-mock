#!/usr/bin/env python3
"""Audit CustomersV1.SalesRep against InternalStaffMaster and plan/apply missing staff.

Default mode is an offline, auditable dry run (zero SharePoint writes).
``--apply`` is opt-in, create-only, idempotent, and guarded to sandbox by default.

No schema modification to ``provisioning/schema/lists.json`` (InternalStaffMaster)
is required: this tool only audits and adds missing staff list items.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
from collections import Counter, OrderedDict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMA = ROOT / "provisioning" / "schema" / "lists.json"
ALLOWED_SANDBOX_URL = "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox"
DEFAULT_RUN_ID = "STAFF-SYNC-001"
DEFAULT_ROLE = "営業担当"
RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
OUT_PLAN_CSV = "internal_staff_additions_plan.csv"
OUT_REPORT_JSON = "internal_staff_sync_report.json"
PLAN_COLUMNS = ("Title", "Roles", "IsActive", "SortOrder", "Notes", "SourceSalesRep", "CustomerCount")


class StaffSyncError(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def extract_salesrep_prefix(name: str) -> str:
    """Power Fx equivalent of First(Split(Trim(Substitute(name, '　', ' ')), ' ')).Value."""
    normalized = " ".join((name or "").replace("\u3000", " ").split())
    if not normalized:
        return ""
    return normalized.split(" ", 1)[0]


def matches_salesrep(customer_sales_rep: str, staff_title: str) -> bool:
    """Return True if SharePoint StartsWith(SalesRep, MatchPrefix) matches."""
    prefix = extract_salesrep_prefix(staff_title)
    if not prefix:
        return False
    target = (customer_sales_rep or "").strip()
    if not target:
        return False
    return target.lower().startswith(prefix.lower())


def load_internal_staff_schema(schema_path: Path = DEFAULT_SCHEMA) -> Dict[str, Any]:
    data = json.loads(Path(schema_path).read_text(encoding="utf-8-sig"))
    lists_by_name = {lst["internalName"]: lst for lst in data.get("lists", [])}
    if "InternalStaffMaster" not in lists_by_name:
        raise StaffSyncError("SCHEMA_LIST_MISSING", "InternalStaffMaster")
    if "CustomersV1" not in lists_by_name:
        raise StaffSyncError("SCHEMA_LIST_MISSING", "CustomersV1")

    staff_list = lists_by_name["InternalStaffMaster"]
    staff_fields = {f["internalName"]: f for f in staff_list["fields"]}
    roles_field = staff_fields.get("Roles")
    if not roles_field or roles_field.get("type") != "MultiChoice":
        raise StaffSyncError("SCHEMA_ROLES_INVALID", "InternalStaffMaster.Roles must be MultiChoice")
    role_choices = list(roles_field.get("choices", []))
    if DEFAULT_ROLE not in role_choices:
        raise StaffSyncError("SCHEMA_DEFAULT_ROLE_MISSING", DEFAULT_ROLE)

    cust_fields = {f["internalName"]: f for f in lists_by_name["CustomersV1"]["fields"]}
    sales_rep_field = cust_fields.get("SalesRep")
    if not sales_rep_field or not sales_rep_field.get("indexed"):
        raise StaffSyncError("SCHEMA_SALESREP_NOT_INDEXED", "CustomersV1.SalesRep must be indexed=true")

    return {
        "staff_list_title": staff_list["name"],
        "customers_list_title": lists_by_name["CustomersV1"]["name"],
        "role_choices": role_choices,
    }


def decode_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp932"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    raise StaffSyncError("INPUT_ENCODING_UNSUPPORTED")


def read_csv_rows(path: Path) -> List[Dict[str, str]]:
    text = decode_bytes(Path(path).read_bytes())
    reader = csv.DictReader(io.StringIO(text, newline=""))
    return [
        {k.strip(): (v or "").strip() for k, v in row.items() if k is not None}
        for row in reader
    ]


def parse_bool(value: Any, default: bool = True) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    raw = str(value).strip().lower()
    if raw == "":
        return default
    if raw in ("true", "1", "yes", "y", "はい", "有効"):
        return True
    if raw in ("false", "0", "no", "n", "いいえ", "無効"):
        return False
    raise StaffSyncError("INVALID_BOOLEAN", str(value))


def parse_roles(value: Any, valid_choices: Sequence[str], default_role: str = DEFAULT_ROLE) -> List[str]:
    if isinstance(value, dict) and "results" in value:
        raw_list = value["results"]
    elif isinstance(value, (list, tuple)):
        raw_list = list(value)
    elif value is None or str(value).strip() == "":
        raw_list = [default_role]
    else:
        raw_list = [part.strip() for part in re.split(r"[;,|、・/]+", str(value)) if part.strip()]

    roles: List[str] = []
    seen = set()
    for role in raw_list:
        role_str = str(role).strip()
        if not role_str:
            continue
        if role_str not in valid_choices:
            raise StaffSyncError("INVALID_ROLE_CHOICE", role_str)
        if role_str in seen:
            raise StaffSyncError("DUPLICATE_ROLE_CHOICE", role_str)
        seen.add(role_str)
        roles.append(role_str)
    if not roles:
        raise StaffSyncError("ROLES_REQUIRED", "At least one role is required")
    return roles


def parse_sort_order(value: Any) -> Optional[int]:
    if value is None or str(value).strip() == "":
        return None
    try:
        return int(float(str(value).strip()))
    except ValueError as exc:
        raise StaffSyncError("INVALID_SORT_ORDER", str(value)) from exc


def _normalize_existing_staff(
    rows: Iterable[Dict[str, Any]],
    valid_choices: Sequence[str],
) -> List[Dict[str, Any]]:
    normalized: List[Dict[str, Any]] = []
    for row in rows:
        title = str(row.get("Title") or row.get("担当者名") or "").strip()
        if not title:
            continue
        is_active = parse_bool(row.get("IsActive", row.get("有効")), default=True)
        sort_order = parse_sort_order(row.get("SortOrder", row.get("表示順")))
        raw_roles = row.get("Roles", row.get("役割"))
        roles: List[str] = []
        if raw_roles not in (None, ""):
            try:
                roles = parse_roles(raw_roles, valid_choices)
            except StaffSyncError:
                roles = []
        normalized.append({
            "Title": title,
            "MatchPrefix": extract_salesrep_prefix(title),
            "IsActive": is_active,
            "SortOrder": sort_order,
            "Roles": roles,
            "Notes": str(row.get("Notes") or row.get("備考") or "").strip(),
        })
    return normalized


def _detect_prefix_collisions(active_staff: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    collisions: List[Dict[str, Any]] = []
    by_prefix: Dict[str, List[str]] = {}
    for staff in active_staff:
        prefix = staff["MatchPrefix"]
        if prefix:
            by_prefix.setdefault(prefix.lower(), []).append(staff["Title"])

    for _, titles in sorted(by_prefix.items()):
        if len(titles) > 1:
            collisions.append({
                "type": "SAME_PREFIX",
                "prefix": extract_salesrep_prefix(titles[0]),
                "staff_titles": titles,
            })

    unique_prefixes = sorted(
        {(s["MatchPrefix"].lower(), s["MatchPrefix"]) for s in active_staff if s["MatchPrefix"]},
        key=lambda item: (len(item[0]), item[0]),
    )
    for i, (p_low, p_orig) in enumerate(unique_prefixes):
        for q_low, q_orig in unique_prefixes[i + 1 :]:
            if q_low.startswith(p_low) and q_low != p_low:
                collisions.append({
                    "type": "PREFIX_SHADOW",
                    "shorter_prefix": p_orig,
                    "longer_prefix": q_orig,
                    "shorter_titles": by_prefix[p_low],
                    "longer_titles": by_prefix[q_low],
                })
    return collisions


def plan_staff_sync(
    customer_rows: Iterable[Dict[str, Any]],
    existing_staff_rows: Iterable[Dict[str, Any]],
    schema_info: Dict[str, Any],
    mapping_rows: Optional[Iterable[Dict[str, Any]]] = None,
    run_id: str = DEFAULT_RUN_ID,
    default_role: str = DEFAULT_ROLE,
    min_count: int = 1,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    if not RUN_ID_RE.match(run_id):
        raise StaffSyncError("INVALID_RUN_ID", run_id)
    valid_choices = schema_info["role_choices"]
    if default_role not in valid_choices:
        raise StaffSyncError("INVALID_ROLE_CHOICE", default_role)

    existing_staff = _normalize_existing_staff(existing_staff_rows, valid_choices)
    existing_titles_lower = {s["Title"].lower() for s in existing_staff}
    active_staff = [s for s in existing_staff if s["IsActive"]]
    inactive_staff = [s for s in existing_staff if not s["IsActive"]]

    max_sort = max((s["SortOrder"] for s in existing_staff if s["SortOrder"] is not None), default=0)
    next_sort = ((max_sort // 10) + 1) * 10 if max_sort > 0 else 10

    mapping_by_salesrep: Dict[str, Dict[str, Any]] = {}
    for mrow in mapping_rows or []:
        key = str(mrow.get("SalesRep") or mrow.get("担当営業") or "").strip()
        if not key:
            continue
        if key in mapping_by_salesrep:
            raise StaffSyncError("DUPLICATE_MAPPING_KEY", key)
        mapping_by_salesrep[key] = mrow

    salesrep_counts: Counter[str] = Counter()
    blank_rows = 0
    total_customers = 0
    for crow in customer_rows:
        total_customers += 1
        rep = str(crow.get("SalesRep") or crow.get("担当営業") or "").strip()
        if not rep:
            blank_rows += 1
        else:
            salesrep_counts[rep] += 1

    covered: List[Dict[str, Any]] = []
    inactive_only: List[Dict[str, Any]] = []
    unregistered: List[Dict[str, Any]] = []
    below_min_count: List[Dict[str, Any]] = []
    skipped_by_mapping: List[Dict[str, Any]] = []
    planned_additions: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    planned_titles_lower = set()

    ordered_reps = sorted(salesrep_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    for sales_rep, count in ordered_reps:
        active_matches = [s["Title"] for s in active_staff if matches_salesrep(sales_rep, s["Title"])]
        if active_matches:
            entry = {
                "SalesRep": sales_rep,
                "CustomerCount": count,
                "MatchedStaffTitles": active_matches,
                "ExactMatch": any(t.lower() == sales_rep.lower() for t in active_matches),
            }
            covered.append(entry)
            if len(active_matches) > 1:
                warnings.append({
                    "code": "MULTIPLE_ACTIVE_STAFF_MATCH",
                    "SalesRep": sales_rep,
                    "CustomerCount": count,
                    "MatchedStaffTitles": active_matches,
                })
            continue

        inactive_matches = [s["Title"] for s in inactive_staff if matches_salesrep(sales_rep, s["Title"])]
        mrow = mapping_by_salesrep.get(sales_rep)
        if inactive_matches and not mrow:
            inactive_only.append({
                "SalesRep": sales_rep,
                "CustomerCount": count,
                "MatchedInactiveTitles": inactive_matches,
            })
            warnings.append({
                "code": "MATCHED_INACTIVE_STAFF_ONLY",
                "SalesRep": sales_rep,
                "CustomerCount": count,
                "MatchedInactiveTitles": inactive_matches,
            })
            continue

        unregistered.append({"SalesRep": sales_rep, "CustomerCount": count})
        if count < min_count and not mrow:
            below_min_count.append({"SalesRep": sales_rep, "CustomerCount": count})
            continue

        if mrow and str(mrow.get("Action") or "").strip().lower() == "skip":
            skipped_by_mapping.append({
                "SalesRep": sales_rep,
                "CustomerCount": count,
                "Notes": str(mrow.get("Notes") or "").strip(),
            })
            continue

        target_title = str((mrow or {}).get("Title") or "").strip() or sales_rep
        if not matches_salesrep(sales_rep, target_title):
            raise StaffSyncError(
                "MAPPING_PREFIX_MISMATCH",
                f"Mapped Title '{target_title}' (prefix='{extract_salesrep_prefix(target_title)}') "
                f"does not prefix-match SalesRep '{sales_rep}'",
            )

        if target_title.lower() in existing_titles_lower or target_title.lower() in planned_titles_lower:
            warnings.append({
                "code": "DUPLICATE_TARGET_TITLE_SKIPPED",
                "SalesRep": sales_rep,
                "Title": target_title,
            })
            continue

        roles = parse_roles((mrow or {}).get("Roles"), valid_choices, default_role=default_role)
        is_active = parse_bool((mrow or {}).get("IsActive"), default=True)
        sort_order = parse_sort_order((mrow or {}).get("SortOrder"))
        if sort_order is None:
            sort_order = next_sort
            next_sort += 10
        notes = str((mrow or {}).get("Notes") or "").strip() or (
            f"CustomersV1.SalesRep 未登録者補完 (元値={sales_rep}, 件数={count}, RunId={run_id})"
        )

        planned_titles_lower.add(target_title.lower())
        planned_additions.append(OrderedDict([
            ("Title", target_title),
            ("Roles", roles),
            ("IsActive", is_active),
            ("SortOrder", sort_order),
            ("Notes", notes),
            ("SourceSalesRep", sales_rep),
            ("CustomerCount", count),
        ]))

    collisions = _detect_prefix_collisions(active_staff)
    report: Dict[str, Any] = OrderedDict([
        ("tool", "sync_internal_staff_from_salesrep"),
        ("mode", "dry-run"),
        ("run_id", run_id),
        ("schema_change_required", False),
        ("counts", OrderedDict([
            ("total_customers", total_customers),
            ("blank_salesrep_rows", blank_rows),
            ("distinct_salesrep", len(salesrep_counts)),
            ("existing_staff_total", len(existing_staff)),
            ("existing_staff_active", len(active_staff)),
            ("covered_distinct_salesrep", len(covered)),
            ("covered_customer_rows", sum(x["CustomerCount"] for x in covered)),
            ("inactive_only_distinct_salesrep", len(inactive_only)),
            ("unregistered_distinct_salesrep", len(unregistered)),
            ("unregistered_customer_rows", sum(x["CustomerCount"] for x in unregistered)),
            ("planned_additions", len(planned_additions)),
            ("skipped_by_mapping", len(skipped_by_mapping)),
            ("below_min_count", len(below_min_count)),
            ("prefix_collisions", len(collisions)),
            ("warnings", len(warnings)),
        ])),
        ("covered", covered),
        ("inactive_only", inactive_only),
        ("unregistered", unregistered),
        ("planned_additions", [dict(p) for p in planned_additions]),
        ("skipped_by_mapping", skipped_by_mapping),
        ("below_min_count", below_min_count),
        ("prefix_collisions", collisions),
        ("warnings", warnings),
    ])
    return planned_additions, report


def write_plan_outputs(
    out_dir: Path,
    planned_additions: Sequence[Dict[str, Any]],
    report: Dict[str, Any],
    overwrite: bool = False,
) -> Tuple[Path, Path]:
    out_dir = Path(out_dir)
    csv_path = out_dir / OUT_PLAN_CSV
    json_path = out_dir / OUT_REPORT_JSON
    existing = [p.name for p in (csv_path, json_path) if p.exists()]
    if existing and not overwrite:
        raise StaffSyncError("OUTPUT_EXISTS", ",".join(existing))
    out_dir.mkdir(parents=True, exist_ok=True)

    with open(csv_path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=PLAN_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for item in planned_additions:
            writer.writerow({
                "Title": item["Title"],
                "Roles": ";".join(item["Roles"]),
                "IsActive": "true" if item["IsActive"] else "false",
                "SortOrder": item["SortOrder"],
                "Notes": item["Notes"],
                "SourceSalesRep": item["SourceSalesRep"],
                "CustomerCount": item["CustomerCount"],
            })
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return csv_path, json_path


class SharePointStaffClient:
    """Minimal REST client restricted to CustomersV1 (read) and InternalStaffMaster (read/create)."""

    def __init__(
        self,
        site_url: str,
        access_token: str,
        customers_list_title: str = "顧客V1",
        staff_list_title: str = "社内担当者マスタ",
        allow_non_sandbox: bool = False,
    ) -> None:
        cleaned = site_url.rstrip("/")
        if not allow_non_sandbox and cleaned.lower() != ALLOWED_SANDBOX_URL.lower():
            raise StaffSyncError(
                "SITE_URL_NOT_SANDBOX",
                f"Refusing non-sandbox site without --allow-non-sandbox: {cleaned}",
            )
        if not access_token or not access_token.strip():
            raise StaffSyncError("ACCESS_TOKEN_MISSING", "SharePoint bearer token is required")
        self.site_url = cleaned
        self.access_token = access_token.strip()
        self.list_titles = {
            "CustomersV1": customers_list_title,
            "InternalStaffMaster": staff_list_title,
        }

    def _list_path(self, internal_name: str) -> str:
        title = self.list_titles[internal_name]
        return f"/_api/web/lists/getbytitle('{quote(title, safe='')}')"

    def _resolve_url(self, url_or_path: str) -> str:
        if url_or_path.startswith("/"):
            return self.site_url + url_or_path
        if url_or_path.startswith(self.site_url + "/"):
            return url_or_path
        raise StaffSyncError("SHAREPOINT_NEXT_LINK_OUT_OF_SCOPE", url_or_path)

    def _request(self, method: str, relative_or_full_url: str, data: Optional[dict] = None) -> dict:
        headers = {
            "Accept": "application/json;odata=nometadata",
            "Authorization": f"Bearer {self.access_token}",
        }
        payload_bytes = None
        if data is not None:
            headers["Content-Type"] = "application/json;odata=nometadata;charset=utf-8"
            payload_bytes = json.dumps(data, ensure_ascii=False).encode("utf-8")
        req = Request(self._resolve_url(relative_or_full_url), data=payload_bytes, headers=headers, method=method)
        try:
            with urlopen(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8").strip()
                return json.loads(raw) if raw else {}
        except HTTPError as err:
            detail = ""
            try:
                detail = err.read().decode("utf-8", errors="replace").strip()[:300]
            except OSError:
                pass
            raise StaffSyncError("SHAREPOINT_REQUEST_FAILED", f"{err} {detail}".strip()) from err
        except (URLError, OSError) as err:
            raise StaffSyncError("SHAREPOINT_REQUEST_FAILED", str(err)) from err

    def list_items(self, internal_name: str, fields: Sequence[str], page_size: int = 5000) -> List[Dict[str, Any]]:
        select = quote(",".join(fields), safe=",")
        next_url: Optional[str] = f"{self._list_path(internal_name)}/items?$select={select}&$top={int(page_size)}"
        items: List[Dict[str, Any]] = []
        while next_url:
            payload = self._request("GET", next_url)
            items.extend(payload.get("value", []))
            next_url = payload.get("odata.nextLink") or payload.get("@odata.nextLink")
        return items

    def create_staff(self, item: Dict[str, Any]) -> Dict[str, Any]:
        payload = {
            "Title": item["Title"],
            "Roles": list(item["Roles"]),
            "IsActive": bool(item["IsActive"]),
            "SortOrder": int(item["SortOrder"]),
            "Notes": item["Notes"],
        }
        return self._request("POST", f"{self._list_path('InternalStaffMaster')}/items", payload)


def apply_plan(client: SharePointStaffClient, planned_additions: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Create-only idempotent application against InternalStaffMaster."""
    live_staff = client.list_items("InternalStaffMaster", ("Id", "Title"))
    existing_titles = {str(it.get("Title") or "").strip().lower() for it in live_staff}

    created: List[Dict[str, Any]] = []
    skipped_existing: List[str] = []
    for item in planned_additions:
        title = item["Title"].strip()
        if title.lower() in existing_titles:
            skipped_existing.append(title)
            continue
        resp = client.create_staff(item) or {}
        existing_titles.add(title.lower())
        created.append({
            "Title": title,
            "Id": resp.get("Id"),
            "Roles": list(item["Roles"]),
            "SortOrder": item["SortOrder"],
        })
    return {
        "created_count": len(created),
        "skipped_existing_count": len(skipped_existing),
        "created": created,
        "skipped_existing": skipped_existing,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--customers-csv", type=Path, help="Local CSV export of CustomersV1 (requires SalesRep column)")
    ap.add_argument("--staff-csv", type=Path, help="Local CSV export of InternalStaffMaster (requires Title column)")
    ap.add_argument("--mapping-csv", type=Path, help="Optional operator mapping CSV (SalesRep,Title,Roles,IsActive,SortOrder,Notes,Action)")
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out-dir", type=Path, help="Directory to write dry-run CSV plan and JSON report")
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--run-id", default=DEFAULT_RUN_ID)
    ap.add_argument("--default-role", default=DEFAULT_ROLE)
    ap.add_argument("--min-count", type=int, default=1)
    ap.add_argument("--apply", action="store_true", help="Create missing staff items in SharePoint (opt-in)")
    ap.add_argument("--from-sharepoint", action="store_true", help="Read live CustomersV1 and InternalStaffMaster from SharePoint")
    ap.add_argument("--site-url", default=ALLOWED_SANDBOX_URL)
    ap.add_argument("--customers-list-title", default="顧客V1")
    ap.add_argument("--staff-list-title", default="社内担当者マスタ")
    ap.add_argument("--token-env", default="SHAREPOINT_ACCESS_TOKEN")
    ap.add_argument("--allow-non-sandbox", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    schema_info = load_internal_staff_schema(args.schema)
    mapping_rows = read_csv_rows(args.mapping_csv) if args.mapping_csv else None

    client: Optional[SharePointStaffClient] = None
    if args.from_sharepoint or args.apply:
        token = os.environ.get(args.token_env, "")
        client = SharePointStaffClient(
            site_url=args.site_url,
            access_token=token,
            customers_list_title=args.customers_list_title,
            staff_list_title=args.staff_list_title,
            allow_non_sandbox=args.allow_non_sandbox,
        )

    if args.customers_csv:
        customer_rows = read_csv_rows(args.customers_csv)
    elif client is not None and args.from_sharepoint:
        customer_rows = client.list_items("CustomersV1", ("Id", "CustomerId", "SalesRep"))
    else:
        raise StaffSyncError("INPUT_REQUIRED", "Specify --customers-csv or --from-sharepoint")

    if args.staff_csv:
        staff_rows = read_csv_rows(args.staff_csv)
    elif client is not None and args.from_sharepoint:
        staff_rows = client.list_items("InternalStaffMaster", ("Id", "Title", "Roles", "IsActive", "SortOrder", "Notes"))
    else:
        staff_rows = []

    planned, report = plan_staff_sync(
        customer_rows=customer_rows,
        existing_staff_rows=staff_rows,
        schema_info=schema_info,
        mapping_rows=mapping_rows,
        run_id=args.run_id,
        default_role=args.default_role,
        min_count=args.min_count,
    )

    if args.apply:
        assert client is not None
        report["mode"] = "apply"
        report["apply_result"] = apply_plan(client, planned)

    if args.out_dir:
        write_plan_outputs(args.out_dir, planned, report, overwrite=args.overwrite)

    if args.json:
        sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    else:
        c = report["counts"]
        sys.stdout.write(
            f"[{report['mode']}] customers={c['total_customers']} distinct_salesrep={c['distinct_salesrep']} "
            f"covered={c['covered_distinct_salesrep']} unregistered={c['unregistered_distinct_salesrep']} "
            f"planned_additions={c['planned_additions']} warnings={c['warnings']}\n"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
