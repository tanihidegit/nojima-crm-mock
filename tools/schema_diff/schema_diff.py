#!/usr/bin/env python3
"""Offline schema diff: ACTUAL SharePoint Lists/columns (a JSON snapshot) vs provisioning/schema/lists.json.

Read-only and offline: it reads two local files and (optionally) writes a report / fix plan that YOU name.
No network, no SharePoint/Graph calls, no subprocess. It never suggests deleting or recreating a list or a column
(a fix plan contains only additive or settings changes, and `manual` items for anything risky).

Accepted snapshot formats (see docs/schema_diff/README.md for how to produce each one read-only):
  graph           Microsoft Graph  GET /sites/{id}/lists?$expand=columns   (the response JSON as is)
  sharepoint-rest {"format": "sharepoint-rest", "lists": [{"internalName", "id"?, "fields": <GET .../fields JSON>}]}
  simple          {"format": "simple", "lists": [{"internalName", "columns": [{...}]}]}   (PnP / UI export)

Exit codes: 0 = match (informational notes allowed), 1 = differences (or unverifiable required properties),
            2 = invalid input (nothing was compared).
Output is value-free: list/column names, types, flags and schema vocabulary (choice option names) only.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMA = ROOT / "provisioning" / "schema" / "lists.json"
MAX_BYTES = 5 * 1024 * 1024
MAX_DEPTH = 24
MAX_LISTS, MAX_COLUMNS, MAX_STR, MAX_CHOICES = 200, 1000, 2000, 1000
MAX_INDEXED_COLUMNS, MAX_VIEW_LOOKUP_PERSON_COLUMNS = 20, 12
EXIT_OK, EXIT_DIFF, EXIT_INVALID = 0, 1, 2
TYPES = {"Text", "Note", "Choice", "MultiChoice", "DateTime", "Number", "Currency", "Lookup", "Boolean", "User", "Calculated"}
BUILTIN = {"Title", "ID", "Created", "Modified", "Author", "Editor", "ContentType", "ContentTypeId", "Attachments", "LinkTitle",
           "LinkTitleNoMenu", "Edit", "DocIcon", "ItemChildCount", "FolderChildCount", "AppAuthor", "AppEditor", "ComplianceAssetId",
           "_UIVersionString", "_ColorTag", "_ComplianceFlags", "_ComplianceTag", "_ComplianceTagWrittenTime", "_ComplianceTagUserId",
           "_IsRecord", "_CommentCount", "_LikeCount", "Order", "GUID"}
FORBIDDEN_ACTION_WORDS = ("delete", "remove", "drop", "recreate", "destroy", "purge", "truncate", "rename_list")
ENCODED = re.compile(r"_x([0-9a-fA-F]{4})_")


class InputError(Exception):
    """Invalid input. The message is a fixed code (never a value from the file)."""


# ------------------------------------------------------------------ loading (hostile input safe)
def _no_dupes(pairs):
    keys = [k for k, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate key")
    return dict(pairs)


def _depth_ok(obj):
    stack = [(obj, 1)]
    while stack:
        node, d = stack.pop()
        if d > MAX_DEPTH:
            return False
        kids = node.values() if isinstance(node, dict) else node if isinstance(node, list) else ()
        for k in kids:
            if isinstance(k, (dict, list)):
                stack.append((k, d + 1))
    return True


def load_json(path):
    """Strict JSON: size cap, UTF-8 (a BOM is accepted), no duplicate keys, no NaN/Infinity, bounded depth."""
    raw, bad = b"", False
    try:
        with open(path, "rb") as f:
            raw = f.read(MAX_BYTES + 1)
    except OSError:
        bad = True
    if bad:
        raise InputError("INPUT_UNREADABLE")
    if len(raw) > MAX_BYTES:
        raise InputError("INPUT_TOO_LARGE")
    text = None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = None
    if text is None:
        raise InputError("INPUT_NOT_UTF8")
    data, code = None, None
    try:
        data = json.loads(text, object_pairs_hook=_no_dupes,
                          parse_constant=lambda c: (_ for _ in ()).throw(ValueError("constant")))
    except RecursionError:
        code = "INPUT_TOO_DEEP"
    except Exception:  # noqa: BLE001
        code = "INPUT_NOT_JSON"
    if code:
        raise InputError(code)
    if not _depth_ok(data):
        raise InputError("INPUT_TOO_DEEP")
    return data


def _s(v, allow_none=False):
    if v is None and allow_none:
        return None
    if type(v) is not str or len(v) > MAX_STR:
        raise InputError("INPUT_INVALID_FIELD")
    return v


def _b(v):
    if v is None or type(v) is bool:
        return v
    raise InputError("INPUT_INVALID_FIELD")


def _list(v, limit):
    if type(v) is not list or len(v) > limit:
        raise InputError("INPUT_INVALID_FIELD")
    return v


# ------------------------------------------------------------------ normalized model
def _col(internal, display, ctype, required=None, indexed=None, unique=None, choices=None, default=None,
         lookup_list=None, lookup_field=None, hidden=False, lookup_names=None, formula=None, output_type=None, field_ref=None):
    return {"internal": internal, "display": display, "type": ctype, "required": required, "indexed": indexed, "unique": unique,
            "choices": choices, "default": default, "lookup_list": lookup_list, "lookup_field": lookup_field, "hidden": hidden,
            "lookup_names": lookup_names, "formula": formula, "output_type": output_type, "field_ref": field_ref}


def _field_refs(value):
    if value is None:
        return None
    if type(value) is dict:
        value = value.get("results")
    return [_s(x) for x in _list(value, MAX_COLUMNS)]


def parse_simple(data):
    out = []
    for item in _list(data.get("lists"), MAX_LISTS):
        if type(item) is not dict:
            raise InputError("INPUT_INVALID_FIELD")
        cols = []
        for c in _list(item.get("columns"), MAX_COLUMNS):
            if type(c) is not dict:
                raise InputError("INPUT_INVALID_FIELD")
            ch = c.get("choices")
            cols.append(_col(_s(c.get("internalName")), _s(c.get("displayName"), True), _s(c.get("type")), _b(c.get("required")),
                             _b(c.get("indexed")), _b(c.get("unique")),
                             None if ch is None else [_s(x) for x in _list(ch, MAX_CHOICES)],
                             _s(c.get("default"), True), _s(c.get("lookupList"), True), _s(c.get("lookupField"), True),
                             _b(c.get("hidden")) or False, None, _s(c.get("formula"), True),
                             _s(c.get("outputType"), True), _field_refs(c.get("fieldRef"))))
        views = None
        if "views" in item:
            views = []
            for v in _list(item["views"], MAX_COLUMNS):
                if type(v) is not dict:
                    raise InputError("INPUT_INVALID_FIELD")
                views.append({"name": _s(v.get("name")), "query": _s(v.get("query", ""))})
        out.append({"names": [_s(item.get("internalName"))], "id": _s(item.get("id"), True), "columns": cols, "views": views})
    return out


def parse_rest(data):
    lists = []
    for item in _list(data.get("lists"), MAX_LISTS):
        if type(item) is not dict:
            raise InputError("INPUT_INVALID_FIELD")
        fields = item.get("fields")
        if type(fields) is dict:
            fields = fields.get("value", fields.get("d", {}).get("results") if type(fields.get("d")) is dict else None)
        lists.append((item, _list(fields, MAX_COLUMNS)))
    ids = {_s(i.get("id"), True).strip("{}").lower(): _s(i.get("internalName")) for i, _ in lists if i.get("id")}
    out = []
    for item, fields in lists:
        cols = []
        for f in fields:
            if type(f) is not dict:
                raise InputError("INPUT_INVALID_FIELD")
            ch = f.get("Choices")
            if type(ch) is dict:
                ch = ch.get("results")
            lookup = _s(f.get("LookupList"), True)
            target = ids.get(lookup.strip("{}").lower(), "unresolved") if lookup else None
            ftype = _s(f.get("TypeAsString"))
            cols.append(_col(_s(f.get("InternalName")), _s(f.get("Title"), True), ftype, _b(f.get("Required")), _b(f.get("Indexed")),
                             _b(f.get("EnforceUniqueValues")),
                             None if ch is None else [_s(x) for x in _list(ch, MAX_CHOICES)] if ftype in ("Choice", "MultiChoice") else None,
                             _s(f.get("DefaultValue"), True) or None, target, _s(f.get("LookupField"), True) or None,
                             bool(_b(f.get("Hidden")) or _b(f.get("ReadOnlyField"))), None,
                             _s(f.get("Formula"), True), _s(f.get("OutputType"), True), _field_refs(f.get("FieldRefs"))))
        out.append({"names": [_s(item.get("internalName"))], "id": None, "columns": cols, "views": None})
    return out


def _graph_type(c):
    ch = c.get("choice")
    if type(ch) is dict:
        return "MultiChoice" if ch.get("displayAs") == "checkBoxes" else "Choice"
    for facet, name in (("dateTime", "DateTime"), ("number", "Number"), ("currency", "Currency"),
                        ("lookup", "Lookup"), ("boolean", "Boolean"), ("personOrGroup", "User")):
        if type(c.get(facet)) is dict:
            return name
    t = c.get("text")
    if type(t) is dict:
        return "Note" if t.get("allowMultipleLines") is True else "Text"
    if type(c.get("calculated")) is dict:
        return "Calculated"
    for facet in ("hyperlinkOrPicture", "thumbnail", "term", "geolocation", "contentApprovalStatus"):
        if type(c.get(facet)) is dict:
            return "Other:" + facet
    return "Other:unknown"


def _graph_names(it):
    """The names a Graph list answers to: its `name` and the URL name in its webUrl (the internal name)."""
    names = []
    if it.get("name") is not None:
        names.append(_s(it["name"]))
    web = it.get("webUrl")
    m = re.search(r"/lists/([^/?#]+)", web, re.I) if type(web) is str and len(web) <= MAX_STR else None
    if m:
        names.append(m.group(1))
    return names


def parse_graph(data):
    items = _list(data.get("value"), MAX_LISTS)
    ids = {}
    for it in items:
        if type(it) is dict and type(it.get("id")) is str:
            ids[it["id"].strip("{}").lower()] = _graph_names(it)
    out = []
    for it in items:
        if type(it) is not dict:
            raise InputError("INPUT_INVALID_FIELD")
        names = _graph_names(it)
        cols = []
        for c in _list(it.get("columns", []), MAX_COLUMNS):
            if type(c) is not dict:
                raise InputError("INPUT_INVALID_FIELD")
            ctype = _graph_type(c)
            choices = default = lk_list = lk_field = lk_names = None
            formula = output_type = field_ref = None
            if ctype in ("Choice", "MultiChoice"):
                choices = [_s(x) for x in _list(c["choice"].get("choices", []), MAX_CHOICES)]
            if ctype == "Lookup":
                lk = c["lookup"]
                lk_field = _s(lk.get("columnName"), True)
                gid = _s(lk.get("listId"), True)
                lk_names = ids.get(gid.strip("{}").lower()) if gid else None
                lk_list = lk_names[0] if lk_names else "unresolved"
            if ctype == "Calculated":
                calculated = c["calculated"]
                formula = _s(calculated.get("formula"), True)
                output_type = _s(calculated.get("outputType"), True)
                field_ref = _field_refs(calculated.get("fieldRef"))
            dv = c.get("defaultValue")
            if type(dv) is dict and dv.get("value") not in (None, ""):
                default = _s(dv["value"])
            cols.append(_col(_s(c.get("name")), _s(c.get("displayName"), True), ctype, _b(c.get("required")), _b(c.get("indexed")),
                             _b(c.get("enforceUniqueValues")), choices, default, lk_list, lk_field,
                             bool(_b(c.get("hidden")) or _b(c.get("readOnly"))), lk_names,
                             formula, output_type, field_ref))
        out.append({"names": names, "id": None, "columns": cols, "views": None})
    return out


def parse_snapshot(data):
    if type(data) is not dict:
        raise InputError("INPUT_UNRECOGNIZED_FORMAT")
    fmt = data.get("format")
    if fmt == "simple":
        return "simple", parse_simple(data)
    if fmt == "sharepoint-rest":
        return "sharepoint-rest", parse_rest(data)
    if fmt is None and type(data.get("value")) is list:
        return "graph", parse_graph(data)
    raise InputError("INPUT_UNRECOGNIZED_FORMAT")


def load_expected(path):
    data = load_json(path)
    try:
        lists = []
        for l in _list(data.get("lists"), MAX_LISTS):
            cols = []
            for f in _list(l.get("fields"), MAX_COLUMNS):
                cols.append(_col(_s(f["internalName"]), _s(f.get("displayName"), True), _s(f["type"]), bool(_b(f.get("required"))),
                                 bool(_b(f.get("indexed"))), bool(_b(f.get("unique"))),
                                 [_s(x) for x in _list(f.get("choices") or [], MAX_CHOICES)] if f["type"] in ("Choice", "MultiChoice") else None,
                                 _s(f.get("default"), True), _s(f.get("lookupList"), True), _s(f.get("lookupField"), True), False, None,
                                 _s(f.get("formula"), True), _s(f.get("outputType"), True), _field_refs(f.get("fieldRef"))))
            views = _list(l.get("views", []), MAX_COLUMNS)
            parsed_views = []
            for v in views:
                if type(v) is not dict:
                    raise InputError("INPUT_INVALID_FIELD")
                parsed_views.append({"name": _s(v.get("name")), "query": _s(v.get("query", "")),
                                    "fields": [_s(x) for x in _list(v.get("fields", []), MAX_COLUMNS)]})
            lists.append({"internal": _s(l["internalName"]), "columns": cols, "views": parsed_views})
    except (KeyError, AttributeError, TypeError):
        raise InputError("INPUT_INVALID_FIELD") from None
    return lists


# ------------------------------------------------------------------ comparison
def decode_internal(name):
    """SharePoint encodes characters outside [A-Za-z0-9] in an internal name as _xNNNN_ (UTF-16 code unit in hex)."""
    return ENCODED.sub(lambda m: chr(int(m.group(1), 16)), name)


def _d(sev, code, lst, col=None, **detail):
    return {"severity": sev, "code": code, "list": lst, "column": col, "detail": detail}


def compare(expected, actual_lists, allow_unknown=False):
    diffs = []
    expected_names = {l["internal"] for l in expected}
    for exp in expected:
        indexed = [c["internal"] for c in exp["columns"] if c["indexed"]]
        if len(indexed) > MAX_INDEXED_COLUMNS:
            diffs.append(_d("diff", "INDEX_LIMIT_EXCEEDED", exp["internal"], count=len(indexed), limit=MAX_INDEXED_COLUMNS))
        by_name = {c["internal"]: c for c in exp["columns"]}
        for view in exp.get("views", []):
            if re.search(r"<\s*Neq\b", view["query"], re.I):
                diffs.append(_d("diff", "VIEW_NEQ_FORBIDDEN", exp["internal"], view["name"]))
            count = sum(by_name.get(name, {}).get("type") in ("Lookup", "User") for name in view["fields"])
            if count > MAX_VIEW_LOOKUP_PERSON_COLUMNS:
                diffs.append(_d("diff", "VIEW_LOOKUP_PERSON_LIMIT_EXCEEDED", exp["internal"], view["name"],
                                count=count, limit=MAX_VIEW_LOOKUP_PERSON_COLUMNS))
        act = next((a for a in actual_lists if exp["internal"] in a["names"]), None)
        if act is None:
            diffs.append(_d("diff", "LIST_MISSING", exp["internal"]))
            continue
        actual_indexed = [c["internal"] for c in act["columns"] if c["indexed"] is True]
        if len(actual_indexed) > MAX_INDEXED_COLUMNS:
            diffs.append(_d("diff", "INDEX_LIMIT_EXCEEDED", exp["internal"], count=len(actual_indexed),
                            limit=MAX_INDEXED_COLUMNS, source="snapshot"))
        if act.get("views") is not None:
            expected_views = {v["name"]: v["query"] for v in exp.get("views", [])}
            actual_views = {v["name"]: v["query"] for v in act["views"]}
            for name, query in expected_views.items():
                if name not in actual_views:
                    diffs.append(_d("diff", "VIEW_MISSING", exp["internal"], name))
                elif actual_views[name] != query:
                    diffs.append(_d("diff", "VIEW_QUERY_MISMATCH", exp["internal"], name))
            for name, query in actual_views.items():
                if name not in expected_views:
                    diffs.append(_d("diff", "VIEW_EXTRA", exp["internal"], name))
                if re.search(r"<\s*Neq\b", query, re.I):
                    diffs.append(_d("diff", "VIEW_NEQ_FORBIDDEN", exp["internal"], name))
        by_internal = {c["internal"]: c for c in act["columns"]}
        claimed = set()
        for ec in exp["columns"]:
            ac = by_internal.get(ec["internal"])
            if ac is None:
                cands = [c for c in act["columns"] if c["internal"] not in {x["internal"] for x in exp["columns"]}
                         and c["internal"] not in claimed
                         and ((ec["display"] and c["display"] == ec["display"]) or (ec["display"] and decode_internal(c["internal"]) == ec["display"]))]
                if len(cands) == 1:
                    claimed.add(cands[0]["internal"])
                    diffs.append(_d("diff", "INTERNAL_NAME_MISMATCH", exp["internal"], ec["internal"], actual=cands[0]["internal"],
                                    type=ec["type"]))
                else:
                    diffs.append(_d("diff", "COLUMN_MISSING", exp["internal"], ec["internal"], type=ec["type"],
                                    ambiguous=len(cands) > 1))
                continue
            _compare_column(diffs, exp["internal"], ec, ac, expected_names, allow_unknown)
        known = {c["internal"] for c in exp["columns"]}
        for c in act["columns"]:
            if c["internal"] not in known and c["internal"] not in claimed and not c["hidden"] and c["internal"] not in BUILTIN:
                diffs.append(_d("diff", "COLUMN_EXTRA", exp["internal"], c["internal"], type=c["type"]))
    for a in actual_lists:
        if not any(e["internal"] in a["names"] for e in expected):
            diffs.append(_d("info", "LIST_EXTRA", (a["names"] or ["?"])[0]))
    return diffs


def _compare_column(diffs, lst, ec, ac, list_names, allow_unknown):
    col = ec["internal"]
    if ec["type"] != ac["type"]:
        diffs.append(_d("diff", "TYPE_MISMATCH", lst, col, expected=ec["type"], actual=ac["type"]))
        return                                    # the other checks are meaningless for a different type
    unknown = "info" if allow_unknown else "unverifiable"
    for prop, code_diff, code_extra in (("indexed", "INDEXED_DIFF", "INDEXED_EXTRA"),):
        if ec[prop] is True and ac[prop] is False:
            diffs.append(_d("diff", code_diff, lst, col))
        elif ec[prop] is True and ac[prop] is None:
            diffs.append(_d(unknown, "INDEXED_UNVERIFIABLE", lst, col))
        elif ec[prop] is False and ac[prop] is True:
            diffs.append(_d("diff", code_extra, lst, col))
    if ec["unique"] is True and ac["unique"] is False:
        diffs.append(_d("diff", "UNIQUE_DIFF", lst, col))
    elif ec["unique"] is True and ac["unique"] is None:
        diffs.append(_d(unknown, "UNIQUE_UNVERIFIABLE", lst, col))
    elif ec["unique"] is False and ac["unique"] is True:
        diffs.append(_d("diff", "UNIQUE_UNEXPECTED", lst, col))
    if ac["required"] is None:
        diffs.append(_d(unknown, "REQUIRED_UNVERIFIABLE", lst, col))
    elif ec["required"] is True and ac["required"] is False:
        diffs.append(_d("diff", "REQUIRED_DIFF", lst, col))
    elif ec["required"] is False and ac["required"] is True:
        diffs.append(_d("diff", "REQUIRED_UNEXPECTED", lst, col))
    if ec["type"] in ("Choice", "MultiChoice"):
        if ac["choices"] is None:
            diffs.append(_d(unknown, "CHOICES_UNVERIFIABLE", lst, col))
        else:
            missing = [x for x in ec["choices"] if x not in ac["choices"]]
            extra = [x for x in ac["choices"] if x not in ec["choices"]]
            if missing:
                diffs.append(_d("diff", "CHOICE_MISSING", lst, col, values=missing))
            if extra:
                diffs.append(_d("diff", "CHOICE_EXTRA", lst, col, values=extra))
    if ec["default"] is not None and ac["default"] != ec["default"]:
        diffs.append(_d("diff", "DEFAULT_DIFF", lst, col, expected=ec["default"], has_default=ac["default"] is not None))
    elif ec["default"] is None and ac["default"] is not None:
        diffs.append(_d("info", "DEFAULT_EXTRA", lst, col))
    if ec["type"] == "Lookup":
        if ac["lookup_list"] == "unresolved" or ac["lookup_list"] is None:
            diffs.append(_d("diff", "LOOKUP_TARGET_UNRESOLVED", lst, col, expected_list=ec["lookup_list"], expected_field=ec["lookup_field"]))
        elif (ec["lookup_list"] not in (ac["lookup_names"] or [ac["lookup_list"]])) or ac["lookup_field"] != ec["lookup_field"]:
            diffs.append(_d("diff", "LOOKUP_TARGET_MISMATCH", lst, col, expected_list=ec["lookup_list"], expected_field=ec["lookup_field"],
                            actual_list=ac["lookup_list"], actual_field=ac["lookup_field"]))
    if ec["type"] == "Calculated":
        for prop, code in (("formula", "CALCULATED_FORMULA_MISMATCH"),
                           ("output_type", "CALCULATED_OUTPUT_TYPE_MISMATCH"),
                           ("field_ref", "CALCULATED_FIELD_REF_MISMATCH")):
            if ac[prop] is None:
                diffs.append(_d(unknown, code.replace("_MISMATCH", "_UNVERIFIABLE"), lst, col))
            elif ac[prop] != ec[prop]:
                diffs.append(_d("diff", code, lst, col, expected=ec[prop], actual=ac[prop]))


# ------------------------------------------------------------------ fix plan (additive / settings only)
def _spec(ec):
    return {"type": ec["type"], "required": ec["required"], "indexed": ec["indexed"], "unique": ec["unique"],
            "choices": ec["choices"], "default": ec["default"], "lookupList": ec["lookup_list"], "lookupField": ec["lookup_field"],
            "formula": ec["formula"], "outputType": ec["output_type"], "fieldRef": ec["field_ref"]}


def build_fix_plan(expected, diffs, meta):
    cols = {(l["internal"], c["internal"]): c for l in expected for c in l["columns"]}
    actions, manual = [], []

    def act(action, d, **detail):
        actions.append({"action": action, "list": d["list"], "column": d["column"], "detail": detail, "destructive": False})

    for d in diffs:
        code, ec = d["code"], cols.get((d["list"], d["column"]))
        if code == "LIST_MISSING":
            act("create_list", d, note="create only through the approved provisioning path; existing lists are never recreated")
            for c in next((l["columns"] for l in expected if l["internal"] == d["list"]), []):   # a new list arrives with its columns
                actions.append({"action": "add_column", "list": d["list"], "column": c["internal"], "detail": {"spec": _spec(c)},
                                "destructive": False})
        elif code == "COLUMN_MISSING":
            act("add_column", d, spec=_spec(ec))
        elif code == "INTERNAL_NAME_MISMATCH":
            act("add_column_with_ascii_internal_name", d, spec=_spec(ec), existing_internal_name=d["detail"]["actual"],
                note="create the new column with an ASCII name first, then set the display name; the existing column is NOT deleted; "
                     "migrate data manually; retire the old column only with PO approval")
        elif code == "CHOICE_MISSING":
            act("add_choices", d, values=d["detail"]["values"])
        elif code == "INDEXED_DIFF":
            act("set_indexed", d, value=True)
        elif code == "UNIQUE_DIFF":
            act("set_unique", d, value=True, precondition="indexed first; check the column holds no duplicate values")
        elif code == "UNIQUE_UNEXPECTED":
            act("set_unique", d, value=False)
        elif code == "REQUIRED_DIFF":
            act("set_required", d, value=True, precondition="existing rows must all have a value")
        elif code == "REQUIRED_UNEXPECTED":
            act("set_required", d, value=False)
        elif code == "DEFAULT_DIFF":
            act("set_default", d, value=d["detail"]["expected"])
        elif code in ("TYPE_MISMATCH", "LOOKUP_TARGET_MISMATCH", "LOOKUP_TARGET_UNRESOLVED"):
            manual.append({"list": d["list"], "column": d["column"], "issue": code,
                           "advice": "cannot be fixed in place without data risk: add a NEW column with an ASCII internal name, migrate, "
                                     "retire the old one only with PO approval (never delete a column that holds data)"})
        elif d["severity"] == "unverifiable":
            manual.append({"list": d["list"], "column": d["column"], "issue": code,
                           "advice": "the snapshot does not state this property: read it in the list settings (read-only) and re-run"})
    order = {"create_list": 0, "add_column": 1, "add_column_with_ascii_internal_name": 1, "add_choices": 2, "set_indexed": 3,
             "set_unique": 4, "set_required": 5, "set_default": 6}
    actions.sort(key=lambda a: (order.get(a["action"], 9), a["list"], a["column"] or "", a["detail"].get("spec", {}).get("type") == "Lookup"))
    plan = {"planVersion": 1, "destructive": False, "neverDelete": True, "source": meta, "actions": actions, "manual": manual}
    assert_non_destructive(plan)
    return plan


def assert_non_destructive(plan):
    """A fix plan must never contain a delete/remove/recreate style action (raises if it does)."""
    for a in plan["actions"]:
        low = a["action"].lower()
        if a.get("destructive") or any(w in low for w in FORBIDDEN_ACTION_WORDS):
            raise AssertionError("destructive action in fix plan")


# ------------------------------------------------------------------ CLI
def _fmt(d):
    where = d["list"] + ("." + d["column"] if d["column"] else "")
    det = " ".join("%s=%s" % (k, ",".join(v) if isinstance(v, list) else v) for k, v in sorted(d["detail"].items()))
    return "%-12s %-26s %s%s" % (d["severity"].upper(), d["code"], where, (" " + det) if det else "")


def run(argv):
    ap = argparse.ArgumentParser(description="Offline SharePoint schema diff (read-only)")
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--schema", default=str(DEFAULT_SCHEMA))
    ap.add_argument("--fix-plan")
    ap.add_argument("--json-report")
    ap.add_argument("--allow-unknown", action="store_true", help="treat unverifiable properties as informational")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return EXIT_INVALID, ["INVALID INPUT_BAD_ARGUMENTS"]
    for out in (a.fix_plan, a.json_report):
        if out and Path(out).resolve() in (Path(a.snapshot).resolve(), Path(a.schema).resolve()):
            return EXIT_INVALID, ["INVALID OUTPUT_WOULD_OVERWRITE_INPUT"]
    try:
        expected = load_expected(a.schema)
        raw_snapshot = Path(a.snapshot).read_bytes() if Path(a.snapshot).is_file() and Path(a.snapshot).stat().st_size <= MAX_BYTES else b""
        fmt, actual = parse_snapshot(load_json(a.snapshot))
    except InputError as e:
        return EXIT_INVALID, ["INVALID %s" % e]
    diffs = compare(expected, actual, a.allow_unknown)
    meta = {"format": fmt, "schemaPath": "provisioning/schema/lists.json" if Path(a.schema).resolve() == DEFAULT_SCHEMA.resolve() else "custom",
            "snapshotSha256": hashlib.sha256(raw_snapshot).hexdigest()}
    n_diff = sum(d["severity"] in ("diff", "unverifiable") for d in diffs)
    lines = ["format=%s lists_expected=%d lists_in_snapshot=%d" % (fmt, len(expected), len(actual))]
    lines += [_fmt(d) for d in diffs]
    lines.append("RESULT: %s (%d differences, %d informational)" % ("MATCH" if not n_diff else "DIFFERENCES", n_diff,
                                                                  sum(d["severity"] == "info" for d in diffs)))
    plan = build_fix_plan(expected, diffs, meta)
    try:
        if a.fix_plan:
            Path(a.fix_plan).write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        if a.json_report:
            Path(a.json_report).write_text(json.dumps({"source": meta, "differences": diffs}, ensure_ascii=False, indent=2) + "\n",
                                           encoding="utf-8", newline="\n")
    except OSError:
        return EXIT_INVALID, ["INVALID OUTPUT_NOT_WRITABLE"]
    return (EXIT_DIFF if n_diff else EXIT_OK), lines


def main(argv=None):
    code, lines = run(sys.argv[1:] if argv is None else argv)
    for line in lines:
        print(line)
    return code


if __name__ == "__main__":
    sys.exit(main())
