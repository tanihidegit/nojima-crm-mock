#!/usr/bin/env python3
"""Offline validator for generated views.json and column-formatting JSON.

Checks (names/codes only in messages, never data values):
  views     - every referenced column exists in the schema; ops valid; first filter column is indexed
              and uses an indexable op; rowLimit 1..5000; filter values fit the column type (Choice in
              choices); lookup/person columns per view <= 12; CAML parses and references real columns.
  formatting- structural check against the DOCUMENTED column-formatting format (a subset: $schema URL,
              elmType, style/attributes/children shapes, expression syntax, @-tokens, [$Field] refs).
              Full JSON-schema validation is UNVERIFIED (the schema is not vendored; no network).
              No hard-coded tenant URL anywhere; no event-handler attributes; links are site-relative.
Usage: python -I tools/views_gen/validate.py [--schema lists.json] [--dir provisioning/views]
"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_URL = "https://developer.microsoft.com/json-schemas/sp/v2/column-formatting.schema.json"
BUILTIN = {"Title", "ID", "Created", "Modified", "Author", "Editor", "LinkTitle", "Attachments"}
OPS = {"Eq", "Neq", "Geq", "Leq", "Gt", "Lt", "BeginsWith", "Contains", "IsNull", "IsNotNull"}
NON_INDEXABLE_FIRST = {"Neq", "Contains", "IsNull", "IsNotNull"}
ELM_TYPES = {"div", "span", "a", "img", "svg", "path", "button", "p", "ul", "ol", "li", "table", "thead",
             "tbody", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "filepreview"}
ATTR_NAMES = {"class", "href", "target", "rel", "title", "role", "src", "alt", "iconName", "d", "viewBox",
              "width", "height", "fill", "aria-label", "aria-hidden", "tabindex"}
FIELD_PROPS = {"lookupId", "lookupValue", "email", "title", "id", "sip", "picture", "isSelected"}
AT_TOKENS = {"@currentWeb", "@me", "@now", "@currentField", "@rowIndex", "@window.innerWidth",
             "@window.innerHeight", "@currentFieldDisplayValue"}
EXPR_FUNCS = {
    "if", "indexOf", "replace", "replaceAll", "toString", "toLowerCase", "toUpperCase",
    "substring", "split", "join", "length", "startsWith", "endsWith", "trim",
    "padStart", "padEnd", "floor", "ceiling", "Number", "Date", "abs", "cos", "sin", "pow",
    "toLocaleString", "toLocaleDateString", "toLocaleTimeString",
    "getYear", "getMonth", "getDate", "addDays", "addMinutes",
    "appendTo", "removeFrom", "loopIndex", "getUserImage",
}
UNSAFE_QUERY_CHARS = ("&", "#", "?", "%", "=", "+", "/", "\\", " ")
REF_RE = re.compile(r"\[\$([A-Za-z_][A-Za-z0-9_]*)(?:\.([A-Za-z]+))?\]")
ROW_LIMIT_MAX = 5000
LOOKUP_LIMIT = 12
MAX_DEPTH, MAX_NODES = 10, 200  # sanity bounds chosen here, not documented limits


def _fields(lst):
    return {f["internalName"]: f for f in lst["fields"]}


# --------------------------------------------------------------------- views
def validate_views(doc, lists):
    errs = []
    if not isinstance(doc, dict) or not isinstance(doc.get("lists"), list) or not doc["lists"]:
        return ["views: document has no lists"]
    seen = set()
    for entry in doc["lists"]:
        lname = entry.get("list") if isinstance(entry, dict) else None
        if lname not in lists:
            errs.append("views: unknown list %s" % lname)
            continue
        if lname in seen:
            errs.append("views: list %s appears twice" % lname)
        seen.add(lname)
        fields = _fields(lists[lname])
        known = set(fields) | BUILTIN
        names = set()
        views = entry.get("views")
        if not isinstance(views, list) or not views:
            errs.append("views %s: no views" % lname)
            continue
        for v in views:
            vn = v.get("name", "<unnamed>") if isinstance(v, dict) else "<invalid>"
            where = "views %s/%s" % (lname, "#%d" % (views.index(v) + 1))
            if not isinstance(v, dict):
                errs.append(where + ": view is not an object")
                continue
            if not v.get("name") or v["name"] in names:
                errs.append(where + ": missing or duplicate name")
            names.add(v.get("name"))
            vf = v.get("fields")
            if not isinstance(vf, list) or not vf:
                errs.append(where + ": fields must be a non-empty array")
                vf = []
            for n in vf:
                if n not in known:
                    errs.append(where + ": unknown column %s" % n)
            lookups = [n for n in vf if fields.get(n, {}).get("type") in ("Lookup", "User")]
            if len(lookups) > LOOKUP_LIMIT:
                errs.append(where + ": %d lookup/person columns exceed %d" % (len(lookups), LOOKUP_LIMIT))
            rl = v.get("rowLimit")
            if not isinstance(rl, int) or isinstance(rl, bool) or not 1 <= rl <= ROW_LIMIT_MAX:
                errs.append(where + ": rowLimit must be an integer 1..%d" % ROW_LIMIT_MAX)
            flts = v.get("filters", [])
            if not isinstance(flts, list):
                errs.append(where + ": filters must be an array")
                flts = []
            for i, f in enumerate(flts):
                if not isinstance(f, dict) or f.get("field") not in known:
                    errs.append(where + ": filter %d uses an unknown column" % (i + 1))
                    continue
                if f.get("op") not in OPS:
                    errs.append(where + ": filter %d has an unsupported op" % (i + 1))
                    continue
                ftype = fields.get(f["field"], {}).get("type")
                val = f.get("value")
                if ftype == "Choice" and f["op"] in ("Eq", "Neq") and val not in fields[f["field"]].get("choices", []):
                    errs.append(where + ": filter %d value is not one of the column's choices" % (i + 1))
                if f["op"] not in ("IsNull", "IsNotNull") and val is None:
                    errs.append(where + ": filter %d has no value" % (i + 1))
                if i > 0 and f.get("join", "And") not in ("And", "Or"):
                    errs.append(where + ": filter %d join must be And/Or" % (i + 1))
            if flts and isinstance(flts[0], dict) and flts[0].get("field") in known:
                first = flts[0]
                if not fields.get(first["field"], {}).get("indexed"):
                    errs.append(where + ": first filter column %s is not indexed" % first["field"])
                if first.get("op") in NON_INDEXABLE_FIRST:
                    errs.append(where + ": first filter op %s cannot use an index" % first["op"])
            for o in v.get("orderBy", []) or []:
                if not isinstance(o, dict) or o.get("field") not in known:
                    errs.append(where + ": orderBy uses an unknown column")
            if v.get("groupBy") is not None and v["groupBy"] not in known:
                errs.append(where + ": groupBy uses an unknown column")
            if "viewType" in v and v["viewType"] not in ("list", "board"):
                errs.append(where + ": viewType must be list or board")
            if "isPublic" in v and not isinstance(v["isPublic"], bool):
                errs.append(where + ": isPublic must be a boolean")
            errs.extend(_check_caml(where, v.get("caml"), known))
            if v.get("status") != "unverified: not applied to or checked against any SharePoint tenant":
                errs.append(where + ": status must declare the view unverified")
    return errs


def _check_caml(where, caml, known):
    if not isinstance(caml, str):
        return [where + ": caml missing"]
    try:
        root = ET.fromstring("<Query>%s</Query>" % caml)
    except ET.ParseError:
        return [where + ": caml is not well-formed XML"]
    return [where + ": caml references unknown column %s" % el.get("Name")
            for el in root.iter("FieldRef") if el.get("Name") not in known]


# ---------------------------------------------------------------- formatting
def _check_expression(where, text, known, errs):
    if "[$" in text:
        for m in REF_RE.finditer(text):
            if m.group(1) not in known:
                errs.append("%s: references unknown column %s" % (where, m.group(1)))
            if m.group(2) and m.group(2) not in FIELD_PROPS:
                errs.append("%s: unsupported field property .%s" % (where, m.group(2)))
        if text.count("[$") != len(REF_RE.findall(text)):
            errs.append(where + ": malformed [$Field] reference")
    if not text.startswith("="):
        return
    depth, quote, i = 0, None, 0
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth < 0:
                break
        i += 1
    if quote or depth != 0:
        errs.append(where + ": expression has unbalanced quotes or parentheses")
    outside = re.sub(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"", "", text)
    for tok in re.findall(r"@[A-Za-z][A-Za-z0-9.]*", outside):
        if tok not in AT_TOKENS:
            errs.append(where + ": unknown token %s" % tok)
    for fn in re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(", outside):
        if fn not in EXPR_FUNCS:
            errs.append(where + ": unsupported expression function %s" % fn)


def _missing_current_field_query_guards(expr):
    """When href concatenates @currentField, require SP v2 indexOf guards for URL/query metacharacters."""
    if not re.search(r"(?:\+\s*@currentField(?![A-Za-z0-9_.])|@currentField(?![A-Za-z0-9_.])\s*\+)", expr):
        return []
    missing = []
    for ch in UNSAFE_QUERY_CHARS:
        lit = "'" + ch.replace("\\", "\\\\").replace("'", "\\'") + "'"
        pat = r"indexOf\(\s*@currentField\s*,\s*" + re.escape(lit) + r"\s*\)\s*(?:==\s*-1|<\s*0)"
        if not re.search(pat, expr):
            missing.append(ch)
    return missing


def _check_node(where, node, known, errs, depth, counter):
    counter[0] += 1
    if counter[0] > MAX_NODES or depth > MAX_DEPTH:
        errs.append(where + ": element tree too large or too deep")
        return
    if not isinstance(node, dict):
        errs.append(where + ": element is not an object")
        return
    elm = node.get("elmType")
    if elm not in ELM_TYPES:
        errs.append(where + ": unsupported elmType %s" % elm)
    for key in node:
        if key not in ("elmType", "style", "attributes", "children", "txtContent", "customRowAction",
                       "iconName", "$schema", "debugMode", "forEach", "rowFormatter", "inlineEditStyle"):
            errs.append(where + ": unsupported property %s" % key)
    style = node.get("style", {})
    if not isinstance(style, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in style.items()):
        errs.append(where + ": style must be an object of strings")
    else:
        for v in style.values():
            _check_expression(where + " style", v, known, errs)
    attrs = node.get("attributes", {})
    if not isinstance(attrs, dict):
        errs.append(where + ": attributes must be an object")
        attrs = {}
    for k, v in attrs.items():
        if k not in ATTR_NAMES or k.lower().startswith("on"):
            errs.append(where + ": attribute %s is not allowed" % k)
        if not isinstance(v, str):
            errs.append(where + ": attribute %s must be a string" % k)
            continue
        _check_expression(where + " @" + k, v, known, errs)
    if elm == "a" and "href" in attrs:
        h = attrs["href"] if isinstance(attrs["href"], str) else ""
        if not h.startswith("=@currentWeb + '/"):
            errs.append(where + ": href must be a site-relative expression starting with =@currentWeb + '/")
        if attrs.get("target") not in (None, "_self", "_blank"):
            errs.append(where + ": target must be _self or _blank")
        if _missing_current_field_query_guards(h):
            errs.append(where + ": href concatenates @currentField without indexOf guard for unsafe URL characters")
    if "txtContent" in node:
        if not isinstance(node["txtContent"], str):
            errs.append(where + ": txtContent must be a string")
        else:
            _check_expression(where + " txtContent", node["txtContent"], known, errs)
    if "children" in node:
        if not isinstance(node["children"], list) or not node["children"]:
            errs.append(where + ": children must be a non-empty array")
        else:
            for ch in node["children"]:
                _check_node(where, ch, known, errs, depth + 1, counter)


def validate_format(name, doc, lists, target_list):
    errs = []
    if not isinstance(doc, dict):
        return [name + ": not an object"]
    if doc.get("$schema") != SCHEMA_URL:
        errs.append(name + ": $schema must be the documented column-formatting schema URL")
    if target_list not in lists:
        return errs + [name + ": unknown list %s" % target_list]
    known = set(_fields(lists[target_list])) | BUILTIN
    _check_node(name, doc, known, errs, 0, [0])
    blob = json.dumps({k: v for k, v in doc.items() if k != "$schema"}, ensure_ascii=False)
    if re.search(r"https?://|\.sharepoint\.com|javascript:", blob, re.I):
        errs.append(name + ": contains an absolute URL or tenant host (patterns must be site-relative)")
    return errs


def validate_generated(files, lists):
    """Validate an in-memory {relative_path: text} result of generate()."""
    errs = []
    try:
        views = json.loads(files["views.json"])
    except (KeyError, ValueError):
        return ["views.json missing or not valid JSON"]
    errs.extend(validate_views(views, lists))
    index = views.get("columnFormatting", []) if isinstance(views, dict) else []
    indexed = {e.get("file"): e for e in index if isinstance(e, dict)}
    for rel, text in sorted(files.items()):
        if not rel.startswith("column_formatting/"):
            continue
        entry = indexed.get(rel)
        if not entry:
            errs.append(rel + ": not listed in views.json columnFormatting")
            continue
        try:
            doc = json.loads(text)
        except ValueError:
            errs.append(rel + ": not valid JSON")
            continue
        errs.extend(validate_format(rel, doc, lists, entry.get("list")))
        col = entry.get("appliesToColumn")
        if col not in (set(_fields(lists[entry["list"]])) | BUILTIN if entry.get("list") in lists else set()):
            errs.append(rel + ": appliesToColumn %s is not a column of %s" % (col, entry.get("list")))
    return errs


def validate_dir(out_dir, lists):
    out_dir = Path(out_dir)
    files = {}
    try:
        files["views.json"] = (out_dir / "views.json").read_bytes().decode("utf-8")
        for p in sorted((out_dir / "column_formatting").glob("*.json")):
            files["column_formatting/" + p.name] = p.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return ["output directory is missing or unreadable"]
    return validate_generated(files, lists)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--schema", type=Path, default=ROOT / "provisioning" / "schema" / "lists.json")
    ap.add_argument("--dir", type=Path, default=ROOT / "provisioning" / "views")
    args = ap.parse_args(argv)
    try:
        lists = {l["internalName"]: l for l in json.loads(args.schema.read_bytes().decode("utf-8"))["lists"]}
    except (OSError, ValueError, KeyError, TypeError):
        print("FAIL: schema unreadable")
        return 1
    errs = validate_dir(args.dir, lists)
    if errs:
        print("FAIL: %d problem(s)" % len(errs))
        for e in errs[:100]:
            print("  " + e)
        return 1
    print("OK views and column formatting validate (structural; full format schema unverified)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
