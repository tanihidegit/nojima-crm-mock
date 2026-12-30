"""Key consistency, contract alignment, CAML view evaluation, and log hygiene verifier.

Validates Stage 1 acceptance criteria from docs/customer_data/CUSTOMER_IMPLEMENTATION_ROADMAP.md
and docs/flows/opportunity_to_work_transition.md strictly offline on SandboxStore.
"""

from __future__ import annotations

import importlib.util
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from .store import (
    JST,
    KEY_FIELDS,
    KEY_PATTERNS,
    ROOT,
    SandboxStore,
    has_pii_like_pattern,
)
from .transition import is_abandoned_work

# Spec-defined CAML views referenced in docs/ui/opportunity_work_linkage.md §2 and §8.1
WON_WITHOUT_WORK_VIEW_CAML = (
    "<Where><And>"
    "<And>"
    '<Eq><FieldRef Name="Phase"/><Value Type="Choice">7.契約</Value></Eq>'
    '<Eq><FieldRef Name="Outcome"/><Value Type="Choice">成約</Value></Eq>'
    "</And>"
    '<IsNull><FieldRef Name="WorkId"/></IsNull>'
    "</And></Where>"
    '<OrderBy><FieldRef Name="ExpectedCloseOn"/></OrderBy>'
)

PROPERTY_NOT_FOUND_VIEW_CAML = (
    "<Where>"
    '<Eq><FieldRef Name="ErrorCode"/><Value Type="Choice">PROPERTY_NOT_FOUND</Value></Eq>'
    "</Where>"
    '<OrderBy><FieldRef Name="ActivityDateTime" Ascending="FALSE"/></OrderBy>'
)


@dataclass(frozen=True)
class IntegrityFinding:
    code: str
    list_name: str
    record_id: str
    detail: str = ""


def _load_contract_module():
    mod_name = "_opp_to_work_contract"
    if mod_name in sys.modules:
        return sys.modules[mod_name]
    contract_path = ROOT / "tools" / "contract" / "contract.py"
    spec = importlib.util.spec_from_file_location(mod_name, contract_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


def verify_store_integrity(store: SandboxStore) -> List[IntegrityFinding]:
    """Run full cross-list referential, mirror-key, lifecycle, and log-hygiene checks."""
    findings: List[IntegrityFinding] = []

    customers = {c["Id"]: c for c in store.list_items("CustomersV1")}
    properties = {p["Id"]: p for p in store.list_items("Properties")}
    works = {w["Id"]: w for w in store.list_items("WorkHistory")}
    opps = {o["Id"]: o for o in store.list_items("Opportunities")}
    activities = store.list_items("ActivityLogs")

    # 1. Business ID uniqueness & format
    for lname, rows in (
        ("CustomersV1", customers.values()),
        ("Properties", properties.values()),
        ("WorkHistory", works.values()),
        ("Opportunities", opps.values()),
    ):
        key_col = KEY_FIELDS[lname]
        pat = KEY_PATTERNS[lname]
        seen: Set[str] = set()
        for row in rows:
            val = row.get(key_col) or ""
            if not pat.fullmatch(val):
                findings.append(IntegrityFinding("KEY_FORMAT_INVALID", lname, f"#{row['Id']}"))
            elif val in seen:
                findings.append(IntegrityFinding("DUPLICATE_BUSINESS_KEY", lname, val))
            seen.add(val)

    # 2. Properties: Customer lookup + CustomerCode mirror
    for prop in properties.values():
        pid = prop.get("PropertyId") or f"#{prop['Id']}"
        cust_id = prop.get("Customer")
        cust = customers.get(cust_id)
        if cust is None:
            findings.append(IntegrityFinding("ORPHAN_CUSTOMER_LOOKUP", "Properties", pid))
        elif prop.get("CustomerCode") != cust["CustomerId"]:
            findings.append(IntegrityFinding("CUSTOMER_CODE_MIRROR_MISMATCH", "Properties", pid))

    # 3. WorkHistory: Customer, Property, Opportunity lookups + mirrors + Source='Opportunity転記'
    for work in works.values():
        wid = work.get("WorkId") or f"#{work['Id']}"
        cust = customers.get(work.get("Customer"))
        if cust is None:
            findings.append(IntegrityFinding("ORPHAN_CUSTOMER_LOOKUP", "WorkHistory", wid))
        elif work.get("CustomerCode") != cust["CustomerId"]:
            findings.append(IntegrityFinding("CUSTOMER_CODE_MIRROR_MISMATCH", "WorkHistory", wid))

        prop_id = work.get("Property")
        prop_code = work.get("PropertyCode") or ""
        if prop_id is not None:
            prop = properties.get(prop_id)
            if prop is None:
                findings.append(IntegrityFinding("ORPHAN_PROPERTY_LOOKUP", "WorkHistory", wid))
            else:
                if prop_code != prop["PropertyId"]:
                    findings.append(IntegrityFinding("PROPERTY_CODE_MIRROR_MISMATCH", "WorkHistory", wid))
                if cust is not None and prop.get("Customer") != cust["Id"]:
                    findings.append(IntegrityFinding("PROPERTY_CUSTOMER_MISMATCH", "WorkHistory", wid))
        elif prop_code:
            findings.append(IntegrityFinding("PROPERTY_CODE_WITHOUT_LOOKUP", "WorkHistory", wid))

        opp_id = work.get("Opportunity")
        opp_code = work.get("OpportunityCode") or ""
        if opp_id is not None:
            opp = opps.get(opp_id)
            if opp is None:
                findings.append(IntegrityFinding("ORPHAN_OPPORTUNITY_LOOKUP", "WorkHistory", wid))
            else:
                if opp_code != opp["OpportunityId"]:
                    findings.append(IntegrityFinding("OPPORTUNITY_CODE_MIRROR_MISMATCH", "WorkHistory", wid))
                if cust is not None and opp.get("CustomerId") != cust["Id"]:
                    findings.append(IntegrityFinding("OPPORTUNITY_CUSTOMER_MISMATCH", "WorkHistory", wid))
        elif opp_code:
            findings.append(IntegrityFinding("OPPORTUNITY_CODE_WITHOUT_LOOKUP", "WorkHistory", wid))

        if work.get("Source") == "Opportunity転記" and not is_abandoned_work(work):
            if not opp_code or opp_id is None:
                findings.append(IntegrityFinding("TRANSCRIBED_WORK_MISSING_OPPORTUNITY", "WorkHistory", wid))

    # 4. Opportunities: Customer, Property, WorkId bidirectional link + Outcome/Phase invariants
    for opp in opps.values():
        oid = opp.get("OpportunityId") or f"#{opp['Id']}"
        cust = customers.get(opp.get("CustomerId"))
        if cust is None:
            findings.append(IntegrityFinding("ORPHAN_CUSTOMER_LOOKUP", "Opportunities", oid))
        elif opp.get("CustomerCode") != cust["CustomerId"]:
            findings.append(IntegrityFinding("CUSTOMER_CODE_MIRROR_MISMATCH", "Opportunities", oid))

        prop_id = opp.get("Property")
        prop_code = opp.get("PropertyCode") or ""
        if prop_id is not None:
            prop = properties.get(prop_id)
            if prop is None:
                findings.append(IntegrityFinding("ORPHAN_PROPERTY_LOOKUP", "Opportunities", oid))
            else:
                if prop_code != prop["PropertyId"]:
                    findings.append(IntegrityFinding("PROPERTY_CODE_MIRROR_MISMATCH", "Opportunities", oid))
                if cust is not None and prop.get("Customer") != cust["Id"]:
                    findings.append(IntegrityFinding("PROPERTY_CUSTOMER_MISMATCH", "Opportunities", oid))
        elif prop_code:
            findings.append(IntegrityFinding("PROPERTY_CODE_WITHOUT_LOOKUP", "Opportunities", oid))

        work_id = opp.get("WorkId")
        if work_id is not None:
            work = works.get(work_id)
            if work is None:
                findings.append(IntegrityFinding("ORPHAN_WORK_LOOKUP", "Opportunities", oid))
            else:
                if is_abandoned_work(work):
                    findings.append(IntegrityFinding("ABANDONED_WORKID_REFERENCE", "Opportunities", oid))
                if work.get("Opportunity") != opp["Id"] or work.get("OpportunityCode") != oid:
                    findings.append(IntegrityFinding("BIDIRECTIONAL_LINK_MISMATCH", "Opportunities", oid))
                if work.get("Customer") != opp.get("CustomerId") or work.get("CustomerCode") != opp.get("CustomerCode"):
                    findings.append(IntegrityFinding("LINKED_WORK_CUSTOMER_MISMATCH", "Opportunities", oid))
                if opp.get("Outcome") == "成約" and opp.get("Phase") != "7.契約":
                    findings.append(IntegrityFinding("WON_PHASE_MISMATCH", "Opportunities", oid))

        # Outcome / Phase / LostReason invariants
        outcome = opp.get("Outcome")
        phase = opp.get("Phase")
        lost_reason = opp.get("LostReason")
        if outcome == "失注":
            if not phase:
                findings.append(IntegrityFinding("LOST_MISSING_PHASE", "Opportunities", oid))
            if not lost_reason:
                findings.append(IntegrityFinding("LOST_MISSING_REASON", "Opportunities", oid))
        else:
            if lost_reason:
                findings.append(IntegrityFinding("NON_LOST_HAS_REASON", "Opportunities", oid))

    # 5. ActivityLogs: Customer/Work references + §9 PII/name/amount log hygiene for [OPP2WORK] logs
    customer_titles = {c["Title"] for c in customers.values() if c.get("Title")}
    for act in activities:
        aid = f"ACT-{act['Id']}"
        cust = customers.get(act.get("CustomerId"))
        if cust is None:
            findings.append(IntegrityFinding("ORPHAN_CUSTOMER_LOOKUP", "ActivityLogs", aid))
        work_id = act.get("WorkId")
        if work_id is not None:
            work = works.get(work_id)
            if work is None:
                findings.append(IntegrityFinding("ORPHAN_WORK_LOOKUP", "ActivityLogs", aid))
            elif cust is not None and work.get("Customer") != cust["Id"]:
                findings.append(IntegrityFinding("ACTIVITY_WORK_CUSTOMER_MISMATCH", "ActivityLogs", aid))

        summary = act.get("Summary") or ""
        title = act.get("Title") or ""
        if summary.startswith("[OPP2WORK]"):
            if has_pii_like_pattern(summary) or has_pii_like_pattern(title):
                findings.append(IntegrityFinding("LOG_PII_LEAK", "ActivityLogs", aid))
            for cname in customer_titles:
                if cname in summary or cname in title:
                    findings.append(IntegrityFinding("LOG_CUSTOMER_NAME_LEAK", "ActivityLogs", aid))
                    break

    return findings


def validate_store_against_contract(store: SandboxStore) -> List[IntegrityFinding]:
    """Validate every item in a current-schema SandboxStore with tools/contract/contract.py."""
    if store.schema_mode != "current":
        raise ValueError("contract validation applies strictly to schema_mode='current'")
    contract = _load_contract_module()
    findings: List[IntegrityFinding] = []
    for lname in ("CustomersV1", "Properties", "WorkHistory", "ActivityLogs", "Opportunities"):
        key_col = KEY_FIELDS[lname]
        for item in store.list_items(lname):
            rid = item.get(key_col) if key_col else f"ACT-{item['Id']}"
            rest_item = store.to_rest_item(lname, item)
            try:
                contract.validate_item(lname, rest_item, strict_choices=True)
            except contract.ContractError as exc:
                findings.append(IntegrityFinding(f"CONTRACT_{exc}", lname, str(rid)))
    return findings


# --------------------------------------------------------- CAML view evaluator
def _field_value_for_caml(store: SandboxStore, list_name: str, item: Dict[str, Any], field_name: str, lookup_id: bool = False) -> Any:
    if field_name in ("Id", "ID", "Title"):
        return item.get("Id" if field_name in ("Id", "ID") else "Title")
    fdef = store.fields_by_list[list_name].get(field_name)
    val = item.get(field_name)
    if val is None or fdef is None:
        return val
    if fdef["type"] == "Lookup":
        if lookup_id:
            return val
        target = store.get_item(fdef["lookupList"], val)
        return target.get(fdef["lookupField"]) if target is not None else None
    if fdef["type"] == "User":
        return val.get("Id") if lookup_id else val.get("Title")
    return val


def _eval_caml_node(store: SandboxStore, list_name: str, item: Dict[str, Any], node: ET.Element) -> bool:
    tag = node.tag
    if tag == "And":
        children = list(node)
        return all(_eval_caml_node(store, list_name, item, ch) for ch in children)
    if tag == "Or":
        children = list(node)
        return any(_eval_caml_node(store, list_name, item, ch) for ch in children)
    if tag == "Eq":
        fref = node.find("FieldRef")
        val_el = node.find("Value")
        assert fref is not None and val_el is not None
        lookup_id = (fref.get("LookupId") or "").upper() == "TRUE"
        got = _field_value_for_caml(store, list_name, item, fref.get("Name", ""), lookup_id=lookup_id)
        want: Any = val_el.text or ""
        if lookup_id or val_el.get("Type") in ("Integer", "Number"):
            try:
                want = int(want)
            except ValueError:
                pass
        return got == want
    if tag == "Geq" and node.find("Value[@Type='DateTime']/Today") is not None:
        # WorkHistory uses a date-only site-local cutoff (#341).
        value = item.get(node.find("FieldRef").get("Name"))
        if not value:
            return False
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        actual = dt.astimezone(JST).date() if dt.tzinfo else dt.date()
        offset = int(node.find("Value/Today").get("OffsetDays", "0"))
        return actual >= store.now().astimezone(JST).date() + timedelta(days=offset)
    if tag == "IsNull":
        fref = node.find("FieldRef")
        assert fref is not None
        val = item.get(fref.get("Name", ""))
        return val is None or val == ""
    raise ValueError(f"Unsupported CAML tag: {tag}")


def evaluate_caml_view(
    store: SandboxStore,
    list_name: str,
    query_xml: str,
    fields: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """Evaluate a SharePoint CAML view query against the in-memory SandboxStore."""
    root = ET.fromstring(f"<Query>{query_xml}</Query>")
    where = root.find("Where")
    items = store.list_items(list_name)

    if where is not None:
        children = list(where)
        if len(children) != 1:
            raise ValueError("CAML <Where> must have exactly 1 root predicate")
        pred = children[0]
        items = [it for it in items if _eval_caml_node(store, list_name, it, pred)]

    order_by = root.find("OrderBy")
    if order_by is not None:
        # Apply stable sorts from least-significant key to most-significant key.
        refs = list(order_by.findall("FieldRef"))
        for fref in reversed(refs):
            fname = fref.get("Name", "")
            descending = (fref.get("Ascending") or "TRUE").upper() == "FALSE"
            if descending:
                items.sort(
                    key=lambda it, fn=fname: (
                        _field_value_for_caml(store, list_name, it, fn) is not None,
                        str(_field_value_for_caml(store, list_name, it, fn) or ""),
                    ),
                    reverse=True,
                )
            else:
                items.sort(
                    key=lambda it, fn=fname: (
                        _field_value_for_caml(store, list_name, it, fn) is None,
                        str(_field_value_for_caml(store, list_name, it, fn) or ""),
                    )
                )

    if fields is None:
        return items
    projected: List[Dict[str, Any]] = []
    for it in items:
        row: Dict[str, Any] = {"Id": it["Id"]}
        for fname in fields:
            row[fname] = _field_value_for_caml(store, list_name, it, fname)
        projected.append(row)
    return projected


def run_named_schema_view(store: SandboxStore, list_name: str, view_name: str) -> List[Dict[str, Any]]:
    """Run a committed view defined in provisioning/schema/lists.json against SandboxStore."""
    views = store.lists_schema[list_name].get("views", [])
    view = next((v for v in views if v["name"] == view_name), None)
    if view is None:
        raise KeyError(f"View {view_name!r} not found in {list_name}")
    return evaluate_caml_view(store, list_name, view["query"], fields=view["fields"])
