#!/usr/bin/env python3
"""Offline, deterministic generator for SharePoint STANDARD-feature views and column formatting.

Inputs : provisioning/schema/lists.json (PR #25) and the views spec docs/impl/views/*_views.json
         + link_patterns.json (PR #26).
Outputs: provisioning/views/views.json and provisioning/views/column_formatting/*.json.

No network, no SharePoint/M365 access, and NO apply/execute code: the outputs are files for a human
(or a later, separately approved PR) to review. Every SharePoint behaviour is marked "unverified".
Stdlib only. Same inputs always give byte-identical outputs.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMA = ROOT / "provisioning" / "schema" / "lists.json"
DEFAULT_SPEC = ROOT / "docs" / "impl" / "views"
DEFAULT_OUT = ROOT / "provisioning" / "views"
SPEC_FILES = ("customers_views.json", "properties_views.json", "workhistory_views.json", "opportunities_views.json", "afterservice_views.json", "payments_views.json", "vendors_views.json", "subcontractassignments_views.json", "propertyequipment_views.json", "propertyinspection_views.json")
LIST_ORDER = ("CustomersV1", "Properties", "WorkHistory", "Opportunities", "AfterService", "Payments", "Vendors", "SubcontractAssignments", "PropertyEquipment", "PropertyInspection")
SCHEMA_URL = "https://developer.microsoft.com/json-schemas/sp/v2/column-formatting.schema.json"
BOARD_SCHEMA_URL = "https://developer.microsoft.com/json-schemas/sp/v2/board-formatting.schema.json"
BUILTIN = ("Title", "ID", "Created", "Modified", "Author", "Editor", "LinkTitle", "Attachments")
OPS = ("Eq", "Neq", "Geq", "Leq", "Gt", "Lt", "BeginsWith", "Contains", "IsNull", "IsNotNull")
NON_INDEXABLE_FIRST = ("Neq", "Contains", "IsNull", "IsNotNull")
UNVERIFIED = "unverified: not applied to or checked against any SharePoint tenant"
LOOKUP_LIMIT = 12  # lookup/person columns per view (author's understanding; unverified)


class GenError(Exception):
    """Invalid input or pattern. Messages carry names/codes only, never data values."""


def _sha(data):
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------------- inputs
def load_inputs(schema_path=DEFAULT_SCHEMA, spec_dir=DEFAULT_SPEC):
    try:
        schema_raw = Path(schema_path).read_bytes()
        schema = json.loads(schema_raw.decode("utf-8"))
        lists = {l["internalName"]: l for l in schema["lists"]}
        spec_docs, spec_raw = {}, b""
        for name in SPEC_FILES:
            raw = (Path(spec_dir) / name).read_bytes()
            spec_raw += raw
            doc = json.loads(raw.decode("utf-8-sig"))
            spec_docs[doc["list"]] = doc
        links = json.loads((Path(spec_dir) / "link_patterns.json").read_bytes().decode("utf-8-sig"))
        spec_raw += (Path(spec_dir) / "link_patterns.json").read_bytes()
    except (OSError, ValueError, KeyError, TypeError):
        raise GenError("schema or spec input is missing or not parseable")
    return {"lists": lists, "specs": spec_docs, "links": links,
            "schemaSha": _sha(schema_raw.replace(b"\r\n", b"\n")), "specSha": _sha(spec_raw.replace(b"\r\n", b"\n"))}


# --------------------------------------------------------------------- views
def _field_map(lst):
    return {f["internalName"]: f for f in lst["fields"]}


def _value_xml(field, value):
    if isinstance(value, dict) and "today_offset_days" in value:
        return '<Value Type="DateTime"><Today OffsetDays="%d"/></Value>' % int(value["today_offset_days"])
    ftype = field["type"] if field else "Text"
    vtype = {"DateTime": "DateTime", "Number": "Number", "Currency": "Currency"}.get(ftype, "Text")
    return '<Value Type="%s">%s</Value>' % (vtype, escape(str(value)))


def build_caml(view, fields):
    """Where + GroupBy + OrderBy for one view (element order/validity unverified in a tenant)."""
    if "caml" in view:
        return view["caml"]
    where = ""
    for i, flt in enumerate(view.get("filters", [])):
        op, name = flt["op"], flt["field"]
        if op not in OPS:
            raise GenError("unsupported filter op")
        if op in ("IsNull", "IsNotNull"):
            node = "<%s><FieldRef Name=%s/></%s>" % (op, quoteattr(name), op)
        else:
            node = "<%s><FieldRef Name=%s/>%s</%s>" % (op, quoteattr(name), _value_xml(fields.get(name), flt["value"]), op)
        where = node if i == 0 else "<%s>%s%s</%s>" % (flt.get("join", "And"), where, node, flt.get("join", "And"))
    parts = []
    if where:
        parts.append("<Where>%s</Where>" % where)
    if view.get("groupBy"):
        parts.append('<GroupBy Collapse="TRUE" GroupLimit="30"><FieldRef Name=%s/></GroupBy>' % quoteattr(view["groupBy"]))
    order = "".join('<FieldRef Name=%s%s/>' % (quoteattr(o["field"]), "" if o.get("ascending", True) else ' Ascending="FALSE"')
                    for o in view.get("orderBy", []))
    if order:
        parts.append("<OrderBy>%s</OrderBy>" % order)
    return "".join(parts)


def _safety(view, fields):
    """Index/threshold annotations. Counts and names only; all unverified."""
    def idx(name):
        f = fields.get(name)
        return bool(f and f.get("indexed"))
    flt = view.get("filters", [])
    first = flt[0] if flt else None
    notes = []
    order_idx = {o["field"]: idx(o["field"]) for o in view.get("orderBy", [])}
    for n, ok in order_idx.items():
        if not ok:
            notes.append("orderBy %s is not indexed: sorting may fail above the list view threshold (unverified)" % n)
    if view.get("groupBy") and not idx(view["groupBy"]):
        notes.append("groupBy %s is not indexed (unverified)" % view["groupBy"])
    if not flt:
        notes.append("no static filter: opening this view unfiltered relies on the row limit; above the list view "
                     "threshold it must be narrowed by a URL filter on an indexed column (unverified)")
    if first and first.get("op") == "IsNotNull":
        notes.append("IsNotNull may not use an index in SharePoint even when the field is indexed; threshold behaviour is unverified")
    if len([f for f in flt if f.get("join") == "Or"]):
        notes.append("Or filter: index use for Or queries is unverified")
    lookups = [n for n in view["fields"] if fields.get(n, {}).get("type") in ("Lookup", "User")]
    return {
        "firstFilterField": first["field"] if first else None,
        "firstFilterIndexed": idx(first["field"]) if first else None,
        "firstFilterOpIndexable": (first["op"] not in NON_INDEXABLE_FIRST) if first else None,
        "orderByIndexed": order_idx,
        "groupByIndexed": idx(view["groupBy"]) if view.get("groupBy") else None,
        "lookupColumnsInView": len(lookups),
        "lookupColumnLimit": LOOKUP_LIMIT,
        "notes": notes,
        "threshold": "unverified",
    }


def build_views(inputs, view_format_files=None):
    vfmt_map = view_format_files or {}
    out = []
    for lname in sorted(inputs["specs"], key=lambda n: LIST_ORDER.index(n)
                        if n in LIST_ORDER else 99):
        spec = inputs["specs"][lname]
        if lname not in inputs["lists"]:
            raise GenError("spec list %s is not in the schema" % lname)
        fields = _field_map(inputs["lists"][lname])
        views = []
        for i, v in enumerate(spec["views"]):
            entry = {
                "name": v["name"],
                "isDefaultCandidate": i == 0,
                "fields": list(v["fields"]),
                "filters": [dict(f) for f in v.get("filters", [])],
                "groupBy": v.get("groupBy"),
                "orderBy": [dict(o) for o in v.get("orderBy", [])],
                "rowLimit": v.get("rowLimit", 100),
                "caml": build_caml(v, fields),
                "specStatus": v.get("status", ""),
                "safety": _safety(v, fields),
                "status": UNVERIFIED,
            }
            if "viewType" in v:
                entry["viewType"] = v["viewType"]
            if "isPublic" in v:
                entry["isPublic"] = bool(v["isPublic"])
            if (lname, v["name"]) in vfmt_map:
                entry["viewFormatting"] = vfmt_map[(lname, v["name"])]
            views.append(entry)
        out.append({"list": lname, "views": views})
    return out


# ---------------------------------------------------------------- formatting
DEFAULT_PATTERNS = {
    "customer_karte": "{web}/Lists/CustomersV1/DispForm.aspx?ID={ItemId}",
    "customer_lookup_karte": "{web}/Lists/CustomersV1/DispForm.aspx?ID={CustomerLookupId}",
    "customer_code_fallback": "{web}/Lists/CustomersV1/AllItems.aspx?FilterField1=CustomerId&FilterValue1={CurrentField}&FilterType1=Text",
    "customer_id_to_properties": "{web}/Lists/Properties/AllItems.aspx?FilterField1=CustomerCode&FilterValue1={CurrentField}&FilterType1=Text",
    "customer_id_to_work": "{web}/Lists/WorkHistory/AllItems.aspx?FilterField1=CustomerCode&FilterValue1={CurrentField}&FilterType1=Text",
    "customer_id_to_opportunities": "{web}/Lists/Opportunities/AllItems.aspx?FilterField1=CustomerCode&FilterValue1={CurrentField}&FilterType1=Text",
    "customer_id_to_after_service": "{web}/Lists/AfterService/AllItems.aspx?FilterField1=CustomerCode&FilterValue1={CurrentField}&FilterType1=Text",
    "property_detail": "{web}/Lists/Properties/DispForm.aspx?ID={ItemId}",
    "property_id_to_work": "{web}/Lists/WorkHistory/AllItems.aspx?FilterField1=PropertyCode&FilterValue1={CurrentField}&FilterType1=Text",
    "property_id_to_after_service": "{web}/Lists/AfterService/AllItems.aspx?FilterField1=PropertyCode&FilterValue1={CurrentField}&FilterType1=Text",
    "property_lookup_detail": "{web}/Lists/Properties/DispForm.aspx?ID={PropertyLookupId}",
    "property_code_fallback": "{web}/Lists/Properties/AllItems.aspx?FilterField1=PropertyId&FilterValue1={CurrentField}&FilterType1=Text",
    "opportunity_detail": "{web}/Lists/Opportunities/DispForm.aspx?ID={ItemId}",
    "opportunity_customer_lookup": "{web}/Lists/CustomersV1/DispForm.aspx?ID={OppCustomerLookupId}",
    "after_service_detail": "{web}/Lists/AfterService/DispForm.aspx?ID={ItemId}",
}
# pattern name -> (link_patterns.json id used as default, list whose columns the placeholders refer to)
SPEC_PATTERN_IDS = {"customer_to_work": "L1", "customer_to_properties": "L2", "property_to_work": "L3"}
CONTEXT = {"customer_karte": "CustomersV1", "customer_to_work": "CustomersV1",
           "customer_to_properties": "CustomersV1", "customer_lookup_karte": None,
           "customer_code_fallback": None, "customer_id_to_properties": "CustomersV1",
           "customer_id_to_work": "CustomersV1", "customer_id_to_opportunities": "CustomersV1",
           "customer_id_to_after_service": "CustomersV1", "property_detail": "Properties",
           "property_id_to_work": "Properties", "property_id_to_after_service": "Properties",
           "property_lookup_detail": None, "property_code_fallback": None,
           "property_to_work": "Properties", "opportunity_detail": "Opportunities",
           "opportunity_customer_lookup": "Opportunities", "after_service_detail": "AfterService"}
PLACEHOLDERS = {  # name -> (expression, (list, field) it requires or None)
    "web": ("@currentWeb", None),
    "ItemId": ("[$ID]", None),
    "Title": ("[$Title]", None),
    "CustomerId": ("[$CustomerId]", ("CustomersV1", "CustomerId")),
    "PropertyId": ("[$PropertyId]", ("Properties", "PropertyId")),
    "OpportunityId": ("[$OpportunityId]", ("Opportunities", "OpportunityId")),
    "CustomerLookupId": ("[$Customer.lookupId]", None),
    "PropertyLookupId": ("[$Property.lookupId]", None),
    "OppCustomerLookupId": ("[$CustomerId.lookupId]", ("Opportunities", "CustomerId")),
    "CurrentField": ("@currentField", None),
}
GUARDED_PLACEHOLDERS = ("CurrentField", "Title", "CustomerId", "PropertyId", "OpportunityId")
PATTERN_RE = re.compile(r"\{([A-Za-z]+)\}")
# URL/query metacharacters that must not appear in interpolated text codes inside a query parameter
UNSAFE_QUERY_CHARS = ("&", "#", "?", "%", "=", "+", "/", "\\", " ")


def _lit(text):
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _value_safe_guard(value_expr="@currentField"):
    """SP v2 expression (indexOf) ensuring value_expr is non-empty and free of URL/query metacharacters."""
    checks = ["%s != ''" % value_expr]
    for ch in UNSAFE_QUERY_CHARS:
        checks.append("indexOf(%s, %s) == -1" % (value_expr, _lit(ch)))
    return " && ".join(checks)


def _current_field_safe_guard():
    """SP v2 expression (indexOf) ensuring @currentField is non-empty and free of URL/query metacharacters."""
    return _value_safe_guard("@currentField")


def resolve_patterns(inputs, overrides=None):
    pats = dict(DEFAULT_PATTERNS)
    by_id = {p["id"]: p["template"] for p in inputs["links"]["patterns"]}
    for name, pid in SPEC_PATTERN_IDS.items():
        if pid not in by_id:
            raise GenError("spec link pattern %s is missing" % pid)
        pats[name] = by_id[pid]
    for name, tpl in (overrides or {}).items():
        if name not in CONTEXT:
            raise GenError("unknown pattern name %s" % name)
        pats[name] = tpl
    for name, tpl in pats.items():
        check_template(name, tpl)
    return pats


def check_template(name, tpl):
    """A pattern is a site-relative template: must start with {web}/ and hold no absolute URL."""
    if not isinstance(tpl, str) or not tpl.startswith("{web}/"):
        raise GenError("pattern %s must start with {web}/ (no hard-coded tenant URL)" % name)
    if re.search(r"://|javascript:|[<>\s\x00-\x1f\\]|\.sharepoint\.com", tpl, re.I):
        raise GenError("pattern %s contains a forbidden sequence" % name)
    for ph in PATTERN_RE.findall(tpl):
        if ph not in PLACEHOLDERS:
            raise GenError("pattern %s uses unknown placeholder %s" % (name, ph))
    if re.sub(r"\{[A-Za-z]+\}", "", tpl).count("{") or re.sub(r"\{[A-Za-z]+\}", "", tpl).count("}"):
        raise GenError("pattern %s has unbalanced braces" % name)


def _to_expr(name, tpl, lists, context_list, current_field_expr="@currentField"):
    """Convert a template fragment into a formatting concatenation expression (without leading '=')."""
    chunks, pos = [], 0
    for m in PATTERN_RE.finditer(tpl):
        if m.start() > pos:
            chunks.append(("lit", tpl[pos:m.start()]))
        ph = m.group(1)
        expr, need = PLACEHOLDERS[ph]
        if ph == "CurrentField":
            expr = current_field_expr
        if need and (need[0] not in lists or need[1] not in _field_map(lists[need[0]])
                     or (context_list and context_list != need[0])):
            raise GenError("pattern %s placeholder %s needs column %s.%s" % (name, ph, need[0], need[1]))
        chunks.append(("expr", expr))
        pos = m.end()
    if pos < len(tpl):
        chunks.append(("lit", tpl[pos:]))
    out = []
    for kind, text in chunks:
        out.append(_lit(text) if kind == "lit" else text)
    return " + ".join(out) if out else "''"


def to_formula(name, tpl, lists, context_list):
    """Convert {web}/...{CustomerId} into a column-formatting expression: =@currentWeb + '...' + [$X]."""
    return "=" + _to_expr(name, tpl, lists, context_list)


def _code_lookup_href(lookup_field, lookup_name, lookup_tpl, fallback_name, fallback_tpl, lists,
                      value_expr="@currentField"):
    """Build a site-relative conditional href for denormalized text code columns.

    Lookup match -> DispForm; otherwise filtered AllItems when value_expr passes the
    SP v2 indexOf safety guard, else the unfiltered safe list URL from fallback_tpl.
    """
    a, b = lookup_tpl[len("{web}"):], fallback_tpl[len("{web}"):]
    prefix = "/"
    i = 0
    limit = min(len(a), len(b))
    while i < limit and a[i] == b[i] and a[i] != "{":
        if a[i] == "/":
            prefix = a[:i + 1]
        i += 1
    lit_prefix = _lit(prefix)
    true_branch = _to_expr(lookup_name, a[len(prefix):], lists, None, value_expr)
    filtered_branch = _to_expr(fallback_name, b[len(prefix):], lists, None, value_expr)
    if "{CurrentField}" in b:
        safe_b = b.split("?", 1)[0]
        if "{" in safe_b:
            cut = safe_b.rfind("/", 0, safe_b.index("{"))
            safe_b = safe_b[:cut + 1] if cut >= 0 else "/"
        safe_rel = safe_b[len(prefix):] if safe_b.startswith(prefix) else ""
        safe_branch = _to_expr(fallback_name, safe_rel, lists, None, value_expr)
        false_branch = "if(%s, %s, %s)" % (_value_safe_guard(value_expr), filtered_branch, safe_branch)
    else:
        false_branch = filtered_branch
    return (
        "=@currentWeb + %s + if([$%s.lookupId] > 0 && [$%s.lookupValue] == %s, %s, %s)"
        % (lit_prefix, lookup_field, lookup_field, value_expr, true_branch, false_branch)
    )


def _customer_code_href(lookup_tpl, fallback_tpl, lists):
    """Build a site-relative conditional href for CustomerCode columns."""
    return _code_lookup_href(
        "Customer", "customer_lookup_karte", lookup_tpl,
        "customer_code_fallback", fallback_tpl, lists, "@currentField",
    )


def _guarded_filter_href(name, tpl, lists, context_list):
    """Build a site-relative href with SP v2 indexOf safety guards for interpolated text placeholders.

    If tpl contains any guarded placeholder ({CurrentField}, {Title}, {CustomerId}, {PropertyId}),
    evaluates the filtered URL only when every such value is non-empty and free of UNSAFE_QUERY_CHARS;
    otherwise falls back to the unfiltered safe list URL derived from tpl.
    """
    guarded_exprs = []
    for ph in PATTERN_RE.findall(tpl):
        if ph in GUARDED_PLACEHOLDERS:
            expr = PLACEHOLDERS[ph][0]
            if expr not in guarded_exprs:
                guarded_exprs.append(expr)
    if not guarded_exprs:
        return to_formula(name, tpl, lists, context_list)
    rel = tpl[len("{web}"):]
    safe_rel_full = rel.split("?", 1)[0]
    if "{" in safe_rel_full:
        cut = safe_rel_full.rfind("/", 0, safe_rel_full.index("{"))
        safe_rel_full = safe_rel_full[:cut + 1] if cut >= 0 else "/"
    prefix_cut = safe_rel_full.rfind("/")
    prefix = safe_rel_full[:prefix_cut + 1] if prefix_cut >= 0 else "/"
    lit_prefix = _lit(prefix)
    filtered_branch = _to_expr(name, rel[len(prefix):], lists, context_list)
    safe_branch = _to_expr(name, safe_rel_full[len(prefix):], lists, context_list)
    guard = " && ".join(_value_safe_guard(expr) for expr in guarded_exprs)
    return "=@currentWeb + %s + if(%s, %s, %s)" % (lit_prefix, guard, filtered_branch, safe_branch)


def _link(text, formula):
    return {"elmType": "a", "txtContent": text, "attributes": {"target": "_self", "href": formula}}


def _quick_link(text, formula):
    return {
        "elmType": "a",
        "txtContent": text,
        "attributes": {
            "target": "_blank",
            "rel": "noopener noreferrer",
            "class": "ms-fontColor-themePrimary",
            "href": formula,
        },
        "style": {
            "text-decoration": "none",
            "font-size": "11px",
            "padding": "1px 6px",
            "border": "1px solid",
            "border-radius": "10px",
            "white-space": "nowrap",
        },
    }


def _customer_code_link(formula):
    return {
        "elmType": "a",
        "txtContent": "@currentField",
        "attributes": {
            "target": "_blank",
            "class": "ms-fontColor-themePrimary",
            "href": formula,
        },
        "style": {
            "text-decoration": "underline",
        },
    }


def _code_link(formula, text="@currentField", hide_when_empty=False, extra_style=None):
    style = {"text-decoration": "underline"}
    if hide_when_empty:
        style["display"] = "=if(%s == '', 'none', 'inline')" % text
    if extra_style:
        style.update(extra_style)
    return {
        "elmType": "a",
        "txtContent": text,
        "attributes": {
            "target": "_blank",
            "rel": "noopener noreferrer",
            "class": "ms-fontColor-themePrimary",
            "href": formula,
        },
        "style": style,
    }


def _board_link_row(label, field_ref, href):
    return {
        "elmType": "div",
        "style": {"display": "flex", "align-items": "center", "gap": "6px"},
        "children": [
            {"elmType": "span", "txtContent": label, "attributes": {"class": "ms-fontColor-neutralSecondary"}},
            _code_link(href, text=field_ref, hide_when_empty=True,
                       extra_style={"position": "relative", "z-index": "2"}),
            {
                "elmType": "span",
                "txtContent": "–",
                "attributes": {"class": "ms-fontColor-neutralSecondary"},
                "style": {"display": "=if(%s == '', 'inline', 'none')" % field_ref},
            },
        ],
    }


def _board_default_click_button():
    return {
        "elmType": "button",
        "customRowAction": {"action": "defaultClick"},
        "attributes": {"class": "sp-card-defaultClickButton"},
    }


def _board_title_row():
    return {
        "elmType": "p",
        "txtContent": "=if([$Title] == '', '–', [$Title])",
        "attributes": {
            "title": "[$Title]",
            "class": "ms-fontColor-neutralPrimary sp-card-content sp-card-highlightedContent",
        },
        "style": {"margin": "0", "font-weight": "600"},
    }


def _board_card_body(children):
    return {
        "elmType": "div",
        "attributes": {
            "class": (
                "ms-bgColor-white sp-css-borderColor-neutralLight "
                "sp-card-borderHighlight sp-card-subContainer sp-card-subContainer-borderRadius"
            ),
        },
        "style": {
            "padding": "12px",
            "display": "flex",
            "flex-direction": "column",
            "gap": "6px",
        },
        "children": children,
    }


def _board_meta_row(prefix, field_ref, is_date=False):
    empty_cond = "toString(%s) == ''" % field_ref if is_date else "%s == ''" % field_ref
    val_expr = "toLocaleDateString(%s)" % field_ref if is_date else field_ref
    return {
        "elmType": "div",
        "txtContent": "=if(%s, '', %s + %s)" % (empty_cond, _lit(prefix), val_expr),
        "attributes": {"class": "ms-fontColor-neutralSecondary"},
        "style": {"display": "=if(%s, 'none', 'block')" % empty_cond},
    }


def build_formats(inputs, overrides=None):
    lists = inputs["lists"]
    pats = resolve_patterns(inputs, overrides)
    f = {n: to_formula(n, pats[n], lists, CONTEXT[n]) for n in pats}
    code_href = _customer_code_href(pats["customer_lookup_karte"], pats["customer_code_fallback"], lists)
    prop_col_href = _code_lookup_href(
        "Property", "property_lookup_detail", pats["property_lookup_detail"],
        "property_code_fallback", pats["property_code_fallback"], lists, "@currentField",
    )
    cust_id_prop_href = _guarded_filter_href(
        "customer_id_to_properties", pats["customer_id_to_properties"], lists, "CustomersV1",
    )
    cust_id_work_href = _guarded_filter_href(
        "customer_id_to_work", pats["customer_id_to_work"], lists, "CustomersV1",
    )
    cust_id_opp_href = _guarded_filter_href(
        "customer_id_to_opportunities", pats["customer_id_to_opportunities"], lists, "CustomersV1",
    )
    cust_id_after_href = _guarded_filter_href(
        "customer_id_to_after_service", pats["customer_id_to_after_service"], lists, "CustomersV1",
    )
    prop_detail_href = _guarded_filter_href(
        "property_detail", pats["property_detail"], lists, "Properties",
    )
    prop_id_work_href = _guarded_filter_href(
        "property_id_to_work", pats["property_id_to_work"], lists, "Properties",
    )
    prop_id_after_href = _guarded_filter_href(
        "property_id_to_after_service", pats["property_id_to_after_service"], lists, "Properties",
    )
    opp_detail_href = _guarded_filter_href(
        "opportunity_detail", pats["opportunity_detail"], lists, "Opportunities",
    )
    after_service_detail_href = _guarded_filter_href(
        "after_service_detail", pats["after_service_detail"], lists, "AfterService",
    ) if "AfterService" in lists else None
    note = "generated by tools/views_gen; " + UNVERIFIED
    flex = {"display": "flex", "flex-wrap": "nowrap", "align-items": "center", "gap": "8px"}
    pill_row_style = {
        "display": "=if(@currentField == '', 'none', 'flex')",
        "flex-wrap": "nowrap",
        "align-items": "center",
        "gap": "6px",
    }
    docs = {
        "CustomersV1.CustomerId.column.json": {
            "$schema": SCHEMA_URL,
            "elmType": "div",
            "style": dict(pill_row_style),
            "children": [
                _code_link(f["customer_karte"], text="@currentField", extra_style={"font-weight": "600"}),
                _quick_link("物件", cust_id_prop_href),
                _quick_link("工事", cust_id_work_href),
                _quick_link("商談", cust_id_opp_href),
                _quick_link("ｱﾌﾀｰ", cust_id_after_href),
            ],
        },
        "CustomersV1.Title.column.json": {
            "$schema": SCHEMA_URL, "elmType": "div", "style": dict(flex),
            "children": [_link("[$Title]", f["customer_karte"]),
                         _link("工事履歴", f["customer_to_work"]),
                         _link("物件", f["customer_to_properties"])]},
        "Opportunities.OpportunityId.column.json": {
            "$schema": SCHEMA_URL,
            **_code_link(opp_detail_href, text="@currentField", hide_when_empty=True,
                         extra_style={"font-weight": "600"}),
        },
        "Properties.Customer.column.json": {"$schema": SCHEMA_URL, **_link("[$Customer.lookupValue]", f["customer_lookup_karte"])},
        "Properties.CustomerCode.column.json": {"$schema": SCHEMA_URL, **_customer_code_link(code_href)},
        "Properties.PropertyId.column.json": {
            "$schema": SCHEMA_URL,
            "elmType": "div",
            "style": dict(pill_row_style),
            "children": [
                _code_link(prop_detail_href, text="@currentField", extra_style={"font-weight": "600"}),
                _quick_link("工事", prop_id_work_href),
                _quick_link("ｱﾌﾀｰ", prop_id_after_href),
            ],
        },
        "WorkHistory.Customer.column.json": {"$schema": SCHEMA_URL, **_link("[$Customer.lookupValue]", f["customer_lookup_karte"])},
        "WorkHistory.CustomerCode.column.json": {"$schema": SCHEMA_URL, **_customer_code_link(code_href)},
        "WorkHistory.PropertyCode.column.json": {
            "$schema": SCHEMA_URL,
            **_code_link(prop_col_href, text="@currentField", hide_when_empty=True),
        },
    }
    if after_service_detail_href:
        docs["AfterService.AfterServiceId.column.json"] = {
            "$schema": SCHEMA_URL,
            **_code_link(after_service_detail_href, text="@currentField", hide_when_empty=True,
                         extra_style={"font-weight": "600"}),
        }
    meta = {
        "CustomersV1.CustomerId.column.json": ("CustomersV1", "CustomerId"),
        "CustomersV1.Title.column.json": ("CustomersV1", "Title"),
        "Opportunities.OpportunityId.column.json": ("Opportunities", "OpportunityId"),
        "Properties.Customer.column.json": ("Properties", "Customer"),
        "Properties.CustomerCode.column.json": ("Properties", "CustomerCode"),
        "Properties.PropertyId.column.json": ("Properties", "PropertyId"),
        "WorkHistory.Customer.column.json": ("WorkHistory", "Customer"),
        "WorkHistory.CustomerCode.column.json": ("WorkHistory", "CustomerCode"),
        "WorkHistory.PropertyCode.column.json": ("WorkHistory", "PropertyCode"),
    }
    if after_service_detail_href:
        meta["AfterService.AfterServiceId.column.json"] = ("AfterService", "AfterServiceId")
    return docs, meta, note


def build_view_formats(inputs, overrides=None):
    """Build SharePoint v2 board-formatting JSON documents for board views."""
    lists = inputs["lists"]
    pats = resolve_patterns(inputs, overrides)
    docs, meta = {}, {}

    cust_spec = inputs["specs"].get("CustomersV1", {})
    cust_boards = {v["name"] for v in cust_spec.get("views", []) if v.get("viewType") == "board"}
    if "CustomersV1" in lists and "顧客ステータス別ボード" in cust_boards:
        cust_karte_href = to_formula("customer_karte", pats["customer_karte"], lists, "CustomersV1")
        docs["CustomersV1.StatusBoard.board.json"] = {
            "$schema": BOARD_SCHEMA_URL,
            "hideSelection": False,
            "formatter": {
                "elmType": "div",
                "attributes": {"class": "sp-card-container"},
                "children": [
                    _board_default_click_button(),
                    _board_card_body([
                        _board_title_row(),
                        _board_link_row("顧客ID:", "[$CustomerId]", cust_karte_href),
                        _board_meta_row("担当営業: ", "[$SalesRep]"),
                        _board_meta_row("所在地: ", "[$Area]"),
                        _board_meta_row("最終接点: ", "[$LastContactOn]", is_date=True),
                    ]),
                ],
            },
        }
        meta["CustomersV1.StatusBoard.board.json"] = ("CustomersV1", "顧客ステータス別ボード", "board")

    opp_spec = inputs["specs"].get("Opportunities", {})
    opp_boards = {v["name"] for v in opp_spec.get("views", []) if v.get("viewType") == "board"}
    if "Opportunities" in lists and "営業フェーズ別ボード" in opp_boards:
        opp_detail_href = _guarded_filter_href(
            "opportunity_detail", pats["opportunity_detail"], lists, "Opportunities",
        )
        opp_cust_board_href = _code_lookup_href(
            "CustomerId", "opportunity_customer_lookup", pats["opportunity_customer_lookup"],
            "customer_code_fallback", pats["customer_code_fallback"], lists, "[$CustomerCode]",
        )
        docs["Opportunities.SalesPhaseBoard.board.json"] = {
            "$schema": BOARD_SCHEMA_URL,
            "hideSelection": False,
            "formatter": {
                "elmType": "div",
                "attributes": {"class": "sp-card-container"},
                "children": [
                    _board_default_click_button(),
                    _board_card_body([
                        _board_title_row(),
                        _board_link_row("商談ID:", "[$OpportunityId]", opp_detail_href),
                        _board_link_row("顧客ID:", "[$CustomerCode]", opp_cust_board_href),
                        _board_meta_row("工事区分: ", "[$WorkCategory]"),
                        _board_meta_row("担当: ", "[$SalesOwner]"),
                        _board_meta_row("ヨミ: ", "[$YomiRank]"),
                        _board_meta_row("完了予定: ", "[$ExpectedCloseOn]", is_date=True),
                    ]),
                ],
            },
        }
        meta["Opportunities.SalesPhaseBoard.board.json"] = ("Opportunities", "営業フェーズ別ボード", "board")

    wh_spec = inputs["specs"].get("WorkHistory", {})
    wh_boards = {v["name"] for v in wh_spec.get("views", []) if v.get("viewType") == "board"}
    if "WorkHistory" in lists and "進捗管理ボード" in wh_boards:
        prop_board_href = _code_lookup_href(
            "Property", "property_lookup_detail", pats["property_lookup_detail"],
            "property_code_fallback", pats["property_code_fallback"], lists, "[$PropertyCode]",
        )
        cust_board_href = _code_lookup_href(
            "Customer", "customer_lookup_karte", pats["customer_lookup_karte"],
            "customer_code_fallback", pats["customer_code_fallback"], lists, "[$CustomerCode]",
        )
        docs["WorkHistory.ProgressBoard.board.json"] = {
            "$schema": BOARD_SCHEMA_URL,
            "hideSelection": False,
            "formatter": {
                "elmType": "div",
                "attributes": {"class": "sp-card-container"},
                "children": [
                    _board_card_body([
                        _board_title_row(),
                        _board_link_row("物件ID:", "[$PropertyCode]", prop_board_href),
                        _board_link_row("顧客ID:", "[$CustomerCode]", cust_board_href),
                        _board_meta_row("顧客: ", "[$Customer.lookupValue]"),
                        _board_meta_row("工種: ", "[$WorkType]"),
                        _board_meta_row("売上計上額: ", "[$Amount]"),
                        _board_meta_row("担当: ", "[$AssignedTo]"),
                        _board_meta_row("着工: ", "[$StartDate]", is_date=True),
                        _board_meta_row("完成: ", "[$CompletedOn]", is_date=True),
                    ]),
                ],
            },
        }
        meta["WorkHistory.ProgressBoard.board.json"] = ("WorkHistory", "進捗管理ボード", "board")

    after_spec = inputs["specs"].get("AfterService", {})
    after_boards = {v["name"] for v in after_spec.get("views", []) if v.get("viewType") == "board"}
    if "AfterService" in lists and "対応状況別ボード" in after_boards:
        after_href = _guarded_filter_href(
            "after_service_detail", pats["after_service_detail"], lists, "AfterService",
        )
        docs["AfterService.StatusBoard.board.json"] = {
            "$schema": BOARD_SCHEMA_URL,
            "hideSelection": False,
            "formatter": {
                "elmType": "div",
                "attributes": {"class": "sp-card-container"},
                "children": [
                    _board_default_click_button(),
                    _board_card_body([
                        _board_link_row("アフターID:", "[$AfterServiceId]", after_href),
                        _board_title_row(),
                        _board_meta_row("対応状況: ", "[$Status]"),
                        _board_meta_row("種別: ", "[$Category]"),
                        _board_meta_row("担当: ", "[$AssignedTo]"),
                        _board_meta_row("対応予定: ", "[$ScheduledOn]", is_date=True),
                    ]),
                ],
            },
        }
        meta["AfterService.StatusBoard.board.json"] = ("AfterService", "対応状況別ボード", "board")

    if "AfterService" in lists and "点検予定ボード" in after_boards:
        docs["AfterService.InspectionBoard.board.json"] = {
            "$schema": BOARD_SCHEMA_URL,
            "hideSelection": False,
            "formatter": {
                "elmType": "div",
                "attributes": {"class": "sp-card-container"},
                "children": [
                    _board_default_click_button(),
                    _board_card_body([
                        _board_title_row(),
                        _board_meta_row("顧客ID: ", "[$CustomerCode]"),
                        _board_meta_row("物件ID: ", "[$PropertyCode]"),
                        _board_meta_row("対応予定: ", "[$ScheduledOn]", is_date=True),
                        _board_meta_row("対応状況: ", "[$Status]"),
                    ]),
                ],
            },
        }
        meta["AfterService.InspectionBoard.board.json"] = ("AfterService", "点検予定ボード", "board")

    insp_spec = inputs["specs"].get("PropertyInspection", {})
    insp_boards = {v["name"] for v in insp_spec.get("views", []) if v.get("viewType") == "board"}
    if "PropertyInspection" in lists and "点検予定ボード" in insp_boards:
        docs["PropertyInspection.InspectionBoard.board.json"] = {
            "$schema": BOARD_SCHEMA_URL,
            "hideSelection": False,
            "formatter": {
                "elmType": "div",
                "attributes": {"class": "sp-card-container"},
                "children": [
                    _board_default_click_button(),
                    _board_card_body([
                        _board_title_row(),
                        _board_meta_row("点検ID: ", "[$InspectionId]"),
                        _board_meta_row("物件ID: ", "[$PropertyCode]"),
                        _board_meta_row("顧客ID: ", "[$CustomerCode]"),
                        _board_meta_row("予定日: ", "[$ScheduledOn]", is_date=True),
                        _board_meta_row("実施状況: ", "[$InspectionStatus]"),
                        _board_meta_row("点検担当: ", "[$Inspector]"),
                    ]),
                ],
            },
        }
        meta["PropertyInspection.InspectionBoard.board.json"] = ("PropertyInspection", "点検予定ボード", "board")
    return docs, meta


# --------------------------------------------------------------------- output
def _dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def generate(inputs, overrides=None):
    """Return {relative_path: text} for every output file (deterministic)."""
    formats, meta, note = build_formats(inputs, overrides)
    view_formats, view_meta = build_view_formats(inputs, overrides)
    files = {"column_formatting/" + n: _dump(d) for n, d in formats.items()}
    for n, d in view_formats.items():
        files["view_formatting/" + n] = _dump(d)
    index = [{"file": "column_formatting/" + n, "list": meta[n][0], "appliesToColumn": meta[n][1],
              "kind": "column", "status": UNVERIFIED} for n in sorted(formats)]
    v_index = [{"file": "view_formatting/" + n, "list": view_meta[n][0], "appliesToView": view_meta[n][1],
                "kind": view_meta[n][2], "status": UNVERIFIED} for n in sorted(view_formats)]
    vfmt_map = {(view_meta[n][0], view_meta[n][1]): "view_formatting/" + n for n in sorted(view_formats)}
    files["views.json"] = _dump({
        "generator": "tools/views_gen/generate.py",
        "status": UNVERIFIED,
        "schemaSha256": inputs["schemaSha"],
        "specSha256": inputs["specSha"],
        "lists": build_views(inputs, vfmt_map),
        "columnFormatting": index,
        "viewFormatting": v_index,
        "note": note,
    })
    return files


def write_outputs(files, out_dir):
    out_dir = Path(out_dir)
    for rel, text in files.items():
        p = out_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")


def check_outputs(files, out_dir):
    """Return relative paths whose committed content differs from regeneration (or is missing)."""
    out_dir = Path(out_dir)
    diff = []
    for rel, text in files.items():
        p = out_dir / rel
        if not p.is_file() or p.read_bytes().decode("utf-8").replace("\r\n", "\n") != text:
            diff.append(rel)
    return sorted(diff)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Generate view definitions and column formatting (offline)")
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--spec-dir", type=Path, default=DEFAULT_SPEC)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--pattern", action="append", default=[], metavar="NAME=TEMPLATE",
                    help="override a link pattern (site-relative, starts with {web}/)")
    ap.add_argument("--check", action="store_true", help="do not write; exit 1 if outputs differ")
    args = ap.parse_args(argv)
    try:
        overrides = dict(p.split("=", 1) for p in args.pattern)
        files = generate(load_inputs(args.schema, args.spec_dir), overrides)
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import validate
        errors = validate.validate_generated(files, load_inputs(args.schema, args.spec_dir)["lists"])
    except (GenError, ValueError) as e:
        print("FAIL: %s" % e)
        return 1
    if errors:
        print("FAIL: generated output does not validate")
        for e in errors[:50]:
            print("  " + e)
        return 1
    if args.check:
        diff = check_outputs(files, args.out)
        print("check: %d files, %d differ" % (len(files), len(diff)))
        for d in diff:
            print("  DIFF " + d)
        return 1 if diff else 0
    write_outputs(files, args.out)
    print("generated %d files in %s" % (len(files), args.out.name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
