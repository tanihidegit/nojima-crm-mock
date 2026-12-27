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
BOARD_SCHEMA_URL = "https://developer.microsoft.com/json-schemas/sp/v2/board-formatting.schema.json"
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
CUSTOM_ROW_ACTIONS = {"defaultClick", "editProps", "share", "delete", "executeFlow"}
GUARDED_HREF_TARGETS = {
    ("at", "@currentField"),
    ("field", "[$PropertyCode]"),
    ("field", "[$CustomerCode]"),
    ("field", "[$Title]"),
    ("field", "[$PropertyId]"),
    ("field", "[$OpportunityId]"),
}
REF_RE = re.compile(r"\[\$([A-Za-z_][A-Za-z0-9_]*)(?:\.([A-Za-z]+))?\]")
ROW_LIMIT_MAX = 5000
LOOKUP_LIMIT = 12
MAX_DEPTH, MAX_NODES = 10, 200  # sanity bounds chosen here, not documented limits
MAX_EXPR_DEPTH = 64  # max nesting depth for SharePoint column-formatting expressions
MAX_JSON_DEPTH, MAX_JSON_NODES = 64, 10000  # sanity bounds for iterative JSON scan
FORBIDDEN_URL_RE = re.compile(r"https?://|\.sharepoint\.com|javascript:", re.I)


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
                if ftype in ("Choice", "MultiChoice") and f["op"] in ("Eq", "Neq") and val not in fields[f["field"]].get("choices", []):
                    errs.append(where + ": filter %d value is not one of the column's choices" % (i + 1))
                if f["op"] in ("IsNull", "IsNotNull") and "value" in f:
                    errs.append(where + ": filter %d op %s must omit value" % (i + 1, f["op"]))
                if f["op"] not in ("IsNull", "IsNotNull") and val is None:
                    errs.append(where + ": filter %d has no value" % (i + 1))
                if i > 0 and f.get("join", "And") not in ("And", "Or"):
                    errs.append(where + ": filter %d join must be And/Or" % (i + 1))
            if flts and isinstance(flts[0], dict) and flts[0].get("field") in known:
                first = flts[0]
                if not fields.get(first["field"], {}).get("indexed"):
                    errs.append(where + ": first filter column %s is not indexed" % first["field"])
                if first.get("op") in NON_INDEXABLE_FIRST and first.get("op") != "IsNotNull":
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
            if "viewFormatting" in v and (not isinstance(v["viewFormatting"], str)
                                          or not v["viewFormatting"].startswith("view_formatting/")):
                errs.append(where + ": viewFormatting must be a view_formatting/ relative path")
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
    depth, max_depth, quote, i = 0, 0, None, 0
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
            if depth > max_depth:
                max_depth = depth
        elif c == ")":
            depth -= 1
            if depth < 0:
                break
        i += 1
    if quote or depth != 0:
        errs.append(where + ": expression has unbalanced quotes or parentheses")
    if max_depth > MAX_EXPR_DEPTH:
        errs.append(where + ": expression nesting exceeds max depth %d" % MAX_EXPR_DEPTH)
    outside = re.sub(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"", "", text)
    for tok in re.findall(r"@[A-Za-z][A-Za-z0-9.]*", outside):
        if tok not in AT_TOKENS:
            errs.append(where + ": unknown token %s" % tok)
    for fn in re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(", outside):
        if fn not in EXPR_FUNCS:
            errs.append(where + ": unsupported expression function %s" % fn)


class _ExprParseError(ValueError):
    """Syntax error while parsing a SharePoint column-formatting expression."""


def _tokenize_expr(expr):
    if not expr.startswith("="):
        raise _ExprParseError("expression must start with '='")
    s, i, n = expr[1:], 0, len(expr) - 1
    tokens = []
    while i < n:
        c = s[i]
        if c.isspace():
            i += 1
        elif c in "'\"":
            quote = c
            i += 1
            buf = []
            while i < n and s[i] != quote:
                if s[i] == "\\":
                    i += 1
                    if i >= n:
                        raise _ExprParseError("unterminated escape")
                    if s[i] in ("\\", quote):
                        buf.append(s[i])
                    else:
                        buf.append("\\" + s[i])
                else:
                    buf.append(s[i])
                i += 1
            if i >= n or s[i] != quote:
                raise _ExprParseError("unterminated string literal")
            i += 1
            tokens.append(("STR", "".join(buf)))
        elif s[i:i + 2] in ("&&", "||", "==", "!=", ">=", "<="):
            tokens.append(("OP", s[i:i + 2]))
            i += 2
        elif c in "+-*/%><!(),?:":
            tokens.append(("OP", c))
            i += 1
        elif c.isdigit():
            m = re.match(r"[0-9]+(?:\.[0-9]+)?", s[i:])
            tokens.append(("NUM", m.group(0)))
            i += len(m.group(0))
        elif c == "@":
            m = re.match(r"@[A-Za-z][A-Za-z0-9.]*", s[i:])
            if not m:
                raise _ExprParseError("malformed @ token")
            tokens.append(("AT", m.group(0)))
            i += len(m.group(0))
        elif s[i:i + 2] == "[$":
            m = re.match(r"\[\$[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z]+)?\]", s[i:])
            if not m:
                raise _ExprParseError("malformed [$Field] token")
            tokens.append(("FIELD", m.group(0)))
            i += len(m.group(0))
        elif c.isalpha() or c == "_":
            m = re.match(r"[A-Za-z_][A-Za-z0-9_]*", s[i:])
            tokens.append(("ID", m.group(0)))
            i += len(m.group(0))
        else:
            raise _ExprParseError("unexpected character")
    return tokens


_BIN_PREC = {
    "||": 1,
    "&&": 2,
    "==": 3, "!=": 3, ">": 3, "<": 3, ">=": 3, "<=": 3,
    "+": 4, "-": 4,
    "*": 5, "/": 5, "%": 5,
}


def _parse_expr(expr, max_depth=MAX_EXPR_DEPTH):
    """Parse a SharePoint v2 expression into a lightweight AST for structural checks."""
    tokens = _tokenize_expr(expr)
    pos = [0]
    depth = [0]

    def peek():
        return tokens[pos[0]] if pos[0] < len(tokens) else (None, None)

    def eat(kind=None, val=None):
        tok = peek()
        if kind is not None and tok[0] != kind:
            raise _ExprParseError("unexpected token kind")
        if val is not None and tok[1] != val:
            raise _ExprParseError("unexpected token value")
        pos[0] += 1
        return tok

    def parse_ternary():
        depth[0] += 1
        if depth[0] > max_depth:
            raise _ExprParseError("expression nesting exceeds max depth %d" % max_depth)
        try:
            node = parse_bin(1)
            if peek() == ("OP", "?"):
                eat("OP", "?")
                then_expr = parse_ternary()
                eat("OP", ":")
                else_expr = parse_ternary()
                return ("if", node, then_expr, else_expr)
            return node
        finally:
            depth[0] -= 1

    def parse_bin(min_prec):
        node = parse_unary()
        while peek()[0] == "OP" and peek()[1] in _BIN_PREC and _BIN_PREC[peek()[1]] >= min_prec:
            op = eat("OP")[1]
            rhs = parse_bin(_BIN_PREC[op] + 1)
            node = ("bin", op, node, rhs)
        return node

    def parse_unary():
        ops = []
        while peek()[0] == "OP" and peek()[1] in ("!", "-", "+"):
            if depth[0] + len(ops) >= max_depth:
                raise _ExprParseError("expression nesting exceeds max depth %d" % max_depth)
            ops.append(eat("OP")[1])
        node = parse_primary()
        for op in reversed(ops):
            node = ("unary", op, node)
        return node

    def parse_primary():
        kind, val = peek()
        if kind == "STR":
            eat()
            return ("str", val)
        if kind == "NUM":
            eat()
            return ("num", val)
        if kind == "AT":
            eat()
            return ("at", val)
        if kind == "FIELD":
            eat()
            return ("field", val)
        if kind == "ID":
            eat()
            if peek() == ("OP", "("):
                eat("OP", "(")
                args = []
                if peek() != ("OP", ")"):
                    args.append(parse_ternary())
                    while peek() == ("OP", ","):
                        eat("OP", ",")
                        args.append(parse_ternary())
                eat("OP", ")")
                if val == "if":
                    if len(args) != 3:
                        raise _ExprParseError("if() requires 3 arguments")
                    return ("if", args[0], args[1], args[2])
                return ("call", val, tuple(args))
            return ("id", val)
        if (kind, val) == ("OP", "("):
            eat("OP", "(")
            node = parse_ternary()
            eat("OP", ")")
            return node
        raise _ExprParseError("expected primary expression")

    ast = parse_ternary()
    if pos[0] != len(tokens):
        raise _ExprParseError("trailing tokens")
    return ast


def _conjuncts(node):
    """Split top-level && chain into conjunct AST nodes (never splits || or !)."""
    out = []
    stack = [node]
    while stack:
        cur = stack.pop()
        if cur[0] == "bin" and cur[1] == "&&":
            stack.append(cur[3])
            stack.append(cur[2])
        else:
            out.append(cur)
    return out


def _is_neg_one(node):
    return node == ("unary", "-", ("num", "1"))


def _is_zero(node):
    return node == ("num", "0")


def _indexof_target_char(node):
    """If node is indexOf(<target>, '<ch>'), return (<target>, <ch>), else None."""
    if (node[0] == "call" and node[1] == "indexOf" and len(node[2]) == 2
            and node[2][0][0] in ("at", "field") and node[2][0] in GUARDED_HREF_TARGETS
            and node[2][1][0] == "str"):
        return node[2][0], node[2][1][1]
    return None


def _fully_guarded_targets(cond_ast):
    """Return frozenset of GUARDED_HREF_TARGETS fully guarded by &&-conjunction in cond_ast."""
    non_empty = set()
    guarded_chars = {}
    for c in _conjuncts(cond_ast):
        if c[0] != "bin":
            continue
        op, lhs, rhs = c[1], c[2], c[3]
        if op == "!=":
            if lhs[0] in ("at", "field") and lhs in GUARDED_HREF_TARGETS and rhs == ("str", ""):
                non_empty.add(lhs)
                continue
            if rhs[0] in ("at", "field") and rhs in GUARDED_HREF_TARGETS and lhs == ("str", ""):
                non_empty.add(rhs)
                continue
        if op == "==":
            hit = _indexof_target_char(lhs)
            if hit is not None and _is_neg_one(rhs):
                guarded_chars.setdefault(hit[0], set()).add(hit[1])
                continue
            hit = _indexof_target_char(rhs)
            if hit is not None and _is_neg_one(lhs):
                guarded_chars.setdefault(hit[0], set()).add(hit[1])
                continue
        if op == "<":
            hit = _indexof_target_char(lhs)
            if hit is not None and _is_zero(rhs):
                guarded_chars.setdefault(hit[0], set()).add(hit[1])
                continue
        if op == ">":
            hit = _indexof_target_char(rhs)
            if hit is not None and _is_zero(lhs):
                guarded_chars.setdefault(hit[0], set()).add(hit[1])
                continue
    return frozenset(
        t for t in non_empty
        if all(ch in guarded_chars.get(t, ()) for ch in UNSAFE_QUERY_CHARS)
    )


def _ast_has_unguarded_target(node, guarded=frozenset()):
    """Return True if any GUARDED_HREF_TARGETS node appears in a URL-value position without a full indexOf guard."""
    stack = [(node, guarded)]
    while stack:
        cur, is_guarded = stack.pop()
        kind = cur[0]
        if kind in ("at", "field") and cur in GUARDED_HREF_TARGETS:
            if cur not in is_guarded:
                return True
        elif kind == "if":
            cond, then_expr, else_expr = cur[1], cur[2], cur[3]
            then_guarded = is_guarded | _fully_guarded_targets(cond)
            stack.append((else_expr, is_guarded))
            stack.append((then_expr, then_guarded))
        elif kind == "bin":
            stack.append((cur[3], is_guarded))
            stack.append((cur[2], is_guarded))
        elif kind == "unary":
            stack.append((cur[2], is_guarded))
        elif kind == "call":
            for arg in reversed(cur[2]):
                stack.append((arg, is_guarded))
    return False


def _has_unguarded_current_field_in_href(expr):
    """Structurally verify that guarded field tokens in href are dominated by full indexOf guards."""
    if not re.search(r"@currentField(?![A-Za-z0-9_.])|\[\$(?:PropertyCode|CustomerCode|Title|PropertyId|OpportunityId)\]", expr):
        return False
    try:
        ast = _parse_expr(expr)
        return _ast_has_unguarded_target(ast, frozenset())
    except (_ExprParseError, RecursionError):
        return True  # fail closed if an href referencing a guarded value cannot be parsed or exceeds depth limit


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
        if _has_unguarded_current_field_in_href(h):
            errs.append(where + ": href uses guarded value outside a full indexOf guard then-branch")
    if "customRowAction" in node:
        cra = node["customRowAction"]
        if not isinstance(cra, dict):
            errs.append(where + ": customRowAction must be an object")
        elif "action" in cra and cra["action"] not in CUSTOM_ROW_ACTIONS:
            errs.append(where + ": unsupported customRowAction action %s" % cra["action"])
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


def _scan_doc_strings(doc, collect_refs=False):
    """Iteratively scan doc (excluding top-level $schema) for forbidden URLs, depth/size bounds, and optional [$Field] refs."""
    has_forbidden_url = False
    too_deep_or_large = False
    refs = set()
    visited = 0
    stack = []
    for k, v in doc.items():
        if k == "$schema":
            continue
        if isinstance(k, str) and FORBIDDEN_URL_RE.search(k):
            has_forbidden_url = True
        stack.append((v, 1))
    while stack:
        val, depth = stack.pop()
        visited += 1
        if visited > MAX_JSON_NODES:
            too_deep_or_large = True
            break
        if isinstance(val, str):
            if FORBIDDEN_URL_RE.search(val):
                has_forbidden_url = True
            if collect_refs and "[$" in val:
                for m in REF_RE.finditer(val):
                    refs.add(m.group(1))
        elif isinstance(val, dict):
            if depth > MAX_JSON_DEPTH:
                too_deep_or_large = True
                continue
            for k, v in val.items():
                if isinstance(k, str) and FORBIDDEN_URL_RE.search(k):
                    has_forbidden_url = True
                stack.append((v, depth + 1))
        elif isinstance(val, (list, tuple)):
            if depth > MAX_JSON_DEPTH:
                too_deep_or_large = True
                continue
            for item in val:
                stack.append((item, depth + 1))
    if collect_refs:
        return has_forbidden_url, too_deep_or_large, refs
    return has_forbidden_url, too_deep_or_large


def validate_format(name, doc, lists, target_list):
    errs = []
    if not isinstance(doc, dict):
        return [name + ": not an object"]
    if doc.get("$schema") != SCHEMA_URL:
        errs.append(name + ": $schema must be the documented column-formatting schema URL")
    if target_list not in lists:
        return errs + [name + ": unknown list %s" % target_list]
    known = set(_fields(lists[target_list])) | BUILTIN
    try:
        _check_node(name, doc, known, errs, 0, [0])
        has_forbidden_url, too_deep_or_large = _scan_doc_strings(doc)
    except RecursionError:
        errs.append(name + ": expression or element nesting exceeds recursion limit")
        return errs
    if too_deep_or_large and not any("too large or too deep" in e for e in errs):
        errs.append(name + ": element tree too large or too deep")
    if has_forbidden_url:
        errs.append(name + ": contains an absolute URL or tenant host (patterns must be site-relative)")
    return errs


def validate_board_format(name, doc, lists, target_list, view_fields=None):
    errs = []
    if not isinstance(doc, dict):
        return [name + ": not an object"]
    if doc.get("$schema") != BOARD_SCHEMA_URL:
        errs.append(name + ": $schema must be the documented board-formatting schema URL")
    for key in doc:
        if key not in ("$schema", "hideSelection", "formatter", "debugMode"):
            errs.append(name + ": unsupported board property %s" % key)
    if "hideSelection" in doc and not isinstance(doc["hideSelection"], bool):
        errs.append(name + ": hideSelection must be a boolean")
    if "debugMode" in doc and not isinstance(doc["debugMode"], bool):
        errs.append(name + ": debugMode must be a boolean")
    if not isinstance(doc.get("formatter"), dict):
        errs.append(name + ": formatter must be an object")
        return errs
    if target_list not in lists:
        return errs + [name + ": unknown list %s" % target_list]
    known = set(_fields(lists[target_list])) | BUILTIN
    allowed = (set(view_fields) | BUILTIN) if view_fields is not None else known
    try:
        _check_node(name, doc["formatter"], known, errs, 0, [0])
        has_forbidden_url, too_deep_or_large, refs = _scan_doc_strings(doc, collect_refs=True)
    except RecursionError:
        errs.append(name + ": expression or element nesting exceeds recursion limit")
        return errs
    if too_deep_or_large and not any("too large or too deep" in e for e in errs):
        errs.append(name + ": element tree too large or too deep")
    if view_fields is not None:
        for col in sorted(refs):
            if col not in allowed:
                errs.append(name + ": references column %s not present in target view fields" % col)
    if has_forbidden_url:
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
    indexed = {}
    for e in index:
        if not isinstance(e, dict) or not isinstance(e.get("file"), str):
            errs.append("views.json columnFormatting: entry missing string file path")
            continue
        indexed[e["file"]] = e
    for rel in sorted(indexed):
        if rel not in files:
            errs.append(rel + ": listed in views.json columnFormatting but missing")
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
    view_map = {}
    for lentry in views.get("lists", []) if isinstance(views, dict) else []:
        if isinstance(lentry, dict) and isinstance(lentry.get("views"), list):
            for v in lentry["views"]:
                if isinstance(v, dict) and v.get("name"):
                    view_map[(lentry.get("list"), v["name"])] = v
    v_index = views.get("viewFormatting", []) if isinstance(views, dict) else []
    v_indexed = {}
    for e in v_index:
        if not isinstance(e, dict) or not isinstance(e.get("file"), str):
            errs.append("views.json viewFormatting: entry missing string file path")
            continue
        v_indexed[e["file"]] = e
    for rel in sorted(v_indexed):
        if rel not in files:
            errs.append(rel + ": listed in views.json viewFormatting but missing")
    for (lname, vname), v in sorted(view_map.items()):
        vf = v.get("viewFormatting")
        if vf is not None:
            if vf not in v_indexed:
                errs.append("views %s/%s: viewFormatting %s not listed in views.json viewFormatting" % (lname, vname, vf))
            elif (v_indexed[vf].get("list"), v_indexed[vf].get("appliesToView")) != (lname, vname):
                errs.append("views %s/%s: viewFormatting %s targets a different view" % (lname, vname, vf))
    for rel, text in sorted(files.items()):
        if not rel.startswith("view_formatting/"):
            continue
        entry = v_indexed.get(rel)
        if not entry:
            errs.append(rel + ": not listed in views.json viewFormatting")
            continue
        try:
            doc = json.loads(text)
        except ValueError:
            errs.append(rel + ": not valid JSON")
            continue
        v = view_map.get((entry.get("list"), entry.get("appliesToView")))
        if not v:
            errs.append(rel + ": appliesToView %s not found in list %s" % (entry.get("appliesToView"), entry.get("list")))
            view_fields = None
        else:
            if entry.get("kind") == "board" and v.get("viewType") != "board":
                errs.append(rel + ": appliesToView %s is not a board view" % entry.get("appliesToView"))
            view_fields = v.get("fields")
        errs.extend(validate_board_format(rel, doc, lists, entry.get("list"), view_fields=view_fields))
    return errs


def validate_dir(out_dir, lists):
    out_dir = Path(out_dir)
    files = {}
    try:
        files["views.json"] = (out_dir / "views.json").read_bytes().decode("utf-8")
        for p in sorted((out_dir / "column_formatting").glob("*.json")):
            files["column_formatting/" + p.name] = p.read_bytes().decode("utf-8")
        vdir = out_dir / "view_formatting"
        if vdir.is_dir():
            for p in sorted(vdir.glob("*.json")):
                files["view_formatting/" + p.name] = p.read_bytes().decode("utf-8")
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
