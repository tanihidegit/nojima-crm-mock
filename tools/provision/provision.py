#!/usr/bin/env python3
"""Provisioning planner / guard for SharePoint Lists (stdlib only).

This tool NEVER touches the network. It validates a schema file, produces an
ordered, deterministic, idempotent plan as JSON, and implements the same site
guard that Invoke-Provision.ps1 enforces.

Usage:
  python provision.py --schema SCHEMA.json [--out plan.json]
  python provision.py --schema SCHEMA.json --check-site URL --allowlist FILE
        [--execute --approval-ref "PO-APPROVED:#22-issuecomment-123"]
"""
import argparse
import copy
import hashlib
import json
import re
import sys
import urllib.parse

DEMO_SITE_SEGMENT = "nojima-crm-mock"
FIELD_TYPES = {"Text", "Note", "Choice", "MultiChoice", "DateTime", "Number", "Currency",
               "Lookup", "Boolean", "User", "Calculated"}
CALCULATED_OUTPUT_TYPES = {"Text", "Number", "Currency", "DateTime", "Boolean"}
CALCULATED_REFERENCE_TYPES = {"Text", "Note", "Choice", "DateTime", "Number", "Currency", "Boolean"}
BUILTIN_FIELDS = {"Title", "ID", "Created", "Modified", "Author", "Editor",
                  "LinkTitle"}
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,31}$")
APPROVAL_RE = re.compile(r"^PO-APPROVED:[A-Za-z0-9_./#-]*[0-9][A-Za-z0-9_./#-]*$")
HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")
PLAN_ACTIONS = ("create_list", "add_field", "set_index", "create_view")
MAX_INDEXED_COLUMNS = 20          # SharePoint hard limit per list
MAX_VIEW_LOOKUP_PERSON_COLUMNS = 12  # SharePoint lookup/person columns per view
TEXT_MAX_LENGTH = 255             # SharePoint single-line text limit


class GuardError(Exception):
    """Site/approval guard refused the operation."""


class SchemaError(Exception):
    """Schema is invalid."""


# ---------------------------------------------------------------- site guard
def normalize_site_url(url):
    """Return (host, path) canonical form, or raise GuardError."""
    if not isinstance(url, str) or not url.strip():
        raise GuardError("empty site url")
    u = url.strip()
    if not u.lower().startswith("https://"):
        raise GuardError("only https URLs are allowed")
    if re.search(r"[\\\s?#@<>]", u):
        raise GuardError("url contains forbidden characters")
    rest = u[len("https://"):]
    host_port, sep, path = rest.partition("/")
    path = sep + path
    host, _, port = host_port.partition(":")
    if port not in ("", "443"):
        raise GuardError("non-standard port")
    host = host.lower()
    if "%" in host or not HOST_RE.match(host):
        raise GuardError("invalid host")
    for _ in range(6):  # decode until stable (catches double encoding)
        decoded = urllib.parse.unquote(path)
        if decoded == path:
            break
        path = decoded
    else:
        raise GuardError("path is encoded too deeply")
    if "%" in path:
        raise GuardError("path still contains percent escapes")
    if re.search(r"[\\\s?#@<>\x00-\x1f]", path):
        raise GuardError("decoded path contains forbidden characters")
    path = path.lower()
    segs = path.split("/")[1:] if path.startswith("/") else [path]
    if segs and segs[-1] == "":
        segs = segs[:-1]  # a single trailing slash is allowed
    if any(s in ("", ".", "..") for s in segs):
        raise GuardError("path traversal or empty segment")
    return host, ("/" + "/".join(segs)) if segs else "/"


def check_site(url, allowlist_patterns):
    """Return canonical URL if allowed, else raise GuardError."""
    host, path = normalize_site_url(url)
    segs = [s for s in path.split("/") if s]
    if not segs:
        raise GuardError("tenant root is hard-denied")
    if len(segs) >= 2 and segs[0] == "sites" and segs[1] == DEMO_SITE_SEGMENT:
        raise GuardError("demo/production site is hard-denied")
    if segs[0] != "sites" or len(segs) != 2:
        raise GuardError("target must be exactly /sites/<name>")
    canonical = "https://" + host + path
    for pat in allowlist_patterns:
        if _pattern_matches(pat, canonical):
            return canonical
    raise GuardError("site is not in the allowlist")


def _pattern_matches(pat, canonical):
    # exact match only (case-insensitive); wildcards are rejected by the parser
    return pat.lower().rstrip("/") == canonical


SITE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,63}$")


def parse_allowlist(text):
    """Each line must be an exact https://<host>/sites/<name> URL.

    No wildcards. The site name must contain 'sandbox' and must not contain
    'mock' (the demo site name), so broad patterns cannot be expressed.
    """
    pats = []
    for raw in text.splitlines():
        line = raw.strip().lstrip("﻿")
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^https://([^/*]+)/sites/([^/*]+)$", line)
        name = m.group(2).lower() if m else ""
        if (not m or not SITE_NAME_RE.match(name) or "sandbox" not in name
                or "mock" in name):
            raise GuardError("invalid allowlist pattern: %r" % line)
        pats.append(line)
    return pats


def load_allowlist(path):
    try:
        with open(path, encoding="utf-8") as f:  # strict: invalid UTF-8 rejected
            return parse_allowlist(f.read())
    except UnicodeDecodeError:
        raise GuardError("allowlist is not valid UTF-8")


def check_approval(ref):
    if not isinstance(ref, str) or not APPROVAL_RE.match(ref):
        raise GuardError("approval ref must look like 'PO-APPROVED:<issue/comment ref>'")
    return ref


def authorize(site_url, allowlist_patterns, execute=False, approval_ref=None):
    """Mirror of Invoke-Provision.ps1 gating. Returns a mode string."""
    canonical = check_site(site_url, allowlist_patterns)
    if not execute:
        return "dry-run:" + canonical
    check_approval(approval_ref)
    return "execute:" + canonical


# ------------------------------------------------------------------ schema
def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _validate_constraints(n, fn, t, f):
    """min/max (Number/Currency) and maxLength (Text/Note) must be well-formed."""
    for key in ("min", "max"):
        if key in f:
            if t not in ("Number", "Currency"):
                raise SchemaError("%s.%s: %s only valid for Number/Currency" % (n, fn, key))
            if not _is_num(f[key]):
                raise SchemaError("%s.%s: %s must be a number" % (n, fn, key))
    if "min" in f and "max" in f and f["min"] > f["max"]:
        raise SchemaError("%s.%s: min must not exceed max" % (n, fn))
    if "maxLength" in f:
        ml = f["maxLength"]
        if t not in ("Text", "Note"):
            raise SchemaError("%s.%s: maxLength only valid for Text/Note" % (n, fn))
        if not isinstance(ml, int) or isinstance(ml, bool) or ml < 1:
            raise SchemaError("%s.%s: maxLength must be a positive integer" % (n, fn))
        if t == "Text" and ml > TEXT_MAX_LENGTH:
            raise SchemaError("%s.%s: Text maxLength must be <= %d" % (n, fn, TEXT_MAX_LENGTH))


def validate_schema(schema):
    # Validation normalizes Lookup references; keep those edits off caller data.
    schema = copy.deepcopy(schema)
    if not isinstance(schema, dict) or schema.get("schemaVersion") != 1:
        raise SchemaError("schemaVersion must be 1")
    lists = schema.get("lists")
    if not isinstance(lists, list) or not lists:
        raise SchemaError("lists must be a non-empty array")
    by_name = {}
    for l in lists:
        if not isinstance(l, dict):
            raise SchemaError("list entry must be an object")
        n = l.get("internalName")
        if not isinstance(n, str) or not NAME_RE.match(n):
            raise SchemaError("bad list internalName: %r" % (n,))
        if n.lower() in by_name:
            raise SchemaError("duplicate list internalName: " + n)
        if not isinstance(l.get("name"), str) or not l["name"].strip():
            raise SchemaError("list %s needs a name" % n)
        if l.get("template") != "genericList":
            raise SchemaError("list %s: only template genericList is supported" % n)
        by_name[n.lower()] = l
    for l in lists:
        n = l["internalName"]
        fields = l.get("fields", [])
        if not isinstance(fields, list):
            raise SchemaError("%s.fields must be an array" % n)
        seen = set()
        for f in fields:
            if not isinstance(f, dict):
                raise SchemaError("%s: field must be an object" % n)
            fn = f.get("internalName")
            if not isinstance(fn, str) or not NAME_RE.match(fn):
                raise SchemaError("%s: bad field internalName %r" % (n, fn))
            if fn.lower() in seen or fn in BUILTIN_FIELDS:
                raise SchemaError("%s: duplicate/reserved field %s" % (n, fn))
            seen.add(fn.lower())
            if not isinstance(f.get("displayName"), str) or not f["displayName"].strip():
                raise SchemaError("%s.%s needs displayName" % (n, fn))
            t = f.get("type")
            if t not in FIELD_TYPES:
                raise SchemaError("%s.%s: unknown type %r" % (n, fn, t))
            for flag in ("required", "indexed", "unique"):
                if flag in f and not isinstance(f[flag], bool):
                    raise SchemaError("%s.%s.%s must be boolean" % (n, fn, flag))
            if f.get("unique") and not f.get("indexed"):
                raise SchemaError("%s.%s: unique requires indexed" % (n, fn))
            ch = f.get("choices")
            if t in ("Choice", "MultiChoice"):
                if (not isinstance(ch, list) or not ch
                        or not all(isinstance(c, str) and c for c in ch)
                        or len(set(ch)) != len(ch)):
                    raise SchemaError("%s.%s: %s needs unique non-empty choices" % (n, fn, t))
            elif ch:
                raise SchemaError("%s.%s: choices only valid for Choice/MultiChoice" % (n, fn))
            if "default" in f:
                dval = f["default"]
                if t == "Choice":
                    if not isinstance(dval, str) or not dval:
                        raise SchemaError("%s.%s: Choice default must be a non-empty string" % (n, fn))
                    if dval not in ch:
                        raise SchemaError("%s.%s: Choice default %r not in choices" % (n, fn, dval))
                elif t == "DateTime":
                    # SharePoint's supported dynamic default token.  Literal dates are
                    # intentionally not accepted: a schema must not become stale.
                    if dval != "[today]":
                        raise SchemaError("%s.%s: DateTime default must be [today]" % (n, fn))
                else:
                    raise SchemaError("%s.%s: default only valid for Choice or DateTime" % (n, fn))
            if "autoNumber" in f:
                auto = f["autoNumber"]
                if (t != "Text" or not f.get("required") or not f.get("unique")
                        or not f.get("indexed")):
                    raise SchemaError("%s.%s: autoNumber requires required, unique, indexed Text" % (n, fn))
                if not isinstance(auto, dict):
                    raise SchemaError("%s.%s: autoNumber must be an object" % (n, fn))
                prefix, width = auto.get("prefix"), auto.get("width")
                if (not isinstance(prefix, str) or not re.fullmatch(r"[A-Z]+-?", prefix)
                        or not isinstance(width, int) or isinstance(width, bool) or not 4 <= width <= 12):
                    raise SchemaError("%s.%s: invalid autoNumber" % (n, fn))
                if (set(auto) != {"prefix", "width", "mode", "retryLimit"}
                        or auto["mode"] != "tenant-adapter-retry-required"
                        or auto["retryLimit"] != 3):
                    raise SchemaError("%s.%s: autoNumber requires tenant adapter retry contract" % (n, fn))
            _validate_constraints(n, fn, t, f)
            if t == "Lookup":
                tl, tf = f.get("lookupList"), f.get("lookupField")
                if not isinstance(tl, str) or tl.lower() not in by_name:
                    raise SchemaError("%s.%s: lookupList %r not in schema" % (n, fn, tl))
                if not isinstance(tf, str) or not tf:
                    raise SchemaError("%s.%s: lookupField required" % (n, fn))
                target = by_name[tl.lower()]
                canonical_field = next((x["internalName"] for x in target.get("fields", [])
                                        if isinstance(x, dict) and isinstance(x.get("internalName"), str)
                                        and x.get("internalName") and x["internalName"].lower() == tf.lower()
                                        and x.get("type") != "Lookup"), None)
                builtin_field = next((x for x in ("Title", "ID") if x.lower() == tf.lower()), None)
                ok = builtin_field is not None or canonical_field is not None
                if not ok:
                    raise SchemaError("%s.%s: lookupField %r not a plain field of %s" % (n, fn, tf, tl))
                f["lookupList"] = target["internalName"]
                f["lookupField"] = builtin_field or canonical_field
                if f.get("unique"):
                    raise SchemaError("%s.%s: Lookup cannot be unique" % (n, fn))
            elif f.get("lookupList") or f.get("lookupField"):
                raise SchemaError("%s.%s: lookup props only valid for Lookup" % (n, fn))
            if t == "Calculated":
                formula, output_type, field_refs = f.get("formula"), f.get("outputType"), f.get("fieldRef")
                if (not isinstance(formula, str) or not formula.strip()
                        or any(ord(ch) < 32 for ch in formula)):
                    raise SchemaError("%s.%s: Calculated requires a formula" % (n, fn))
                if output_type not in CALCULATED_OUTPUT_TYPES:
                    raise SchemaError("%s.%s: Calculated outputType is invalid" % (n, fn))
                if (not isinstance(field_refs, list) or not field_refs
                        or not all(isinstance(ref, str) and NAME_RE.match(ref) for ref in field_refs)
                        or len({ref.lower() for ref in field_refs}) != len(field_refs)):
                    raise SchemaError("%s.%s: Calculated fieldRef must be unique field internal names" % (n, fn))
                known_fields = {name.lower(): x for x in fields if isinstance(x, dict)
                                for name in (x.get("internalName"),) if isinstance(name, str)}
                if any(ref.lower() not in known_fields for ref in field_refs):
                    raise SchemaError("%s.%s: Calculated fieldRef is not in this list" % (n, fn))
                if any(ref.lower() == fn.lower() for ref in field_refs):
                    raise SchemaError("%s.%s: Calculated cannot reference itself" % (n, fn))
                if any(known_fields[ref.lower()].get("type") not in CALCULATED_REFERENCE_TYPES for ref in field_refs):
                    raise SchemaError("%s.%s: Calculated fieldRef has an unsupported field type" % (n, fn))
                if f.get("required") or f.get("unique") or f.get("indexed"):
                    raise SchemaError("%s.%s: Calculated cannot be required, unique, or indexed" % (n, fn))
            elif any(key in f for key in ("formula", "outputType", "fieldRef")):
                raise SchemaError("%s.%s: calculated props only valid for Calculated" % (n, fn))
        indexed = [f["internalName"] for f in fields if f.get("indexed") or f.get("unique")]
        if len(indexed) > MAX_INDEXED_COLUMNS:
            raise SchemaError("%s: %d indexed columns exceeds the SharePoint limit of %d"
                              % (n, len(indexed), MAX_INDEXED_COLUMNS))
        ftype = {f["internalName"]: f["type"] for f in fields}
        vnames = set()
        known = {f["internalName"] for f in fields} | BUILTIN_FIELDS
        for v in l.get("views", []):
            if not isinstance(v, dict) or not isinstance(v.get("name"), str) or not v["name"].strip():
                raise SchemaError("%s: view needs name" % n)
            if v["name"].lower() in vnames:
                raise SchemaError("%s: duplicate view %s" % (n, v["name"]))
            vnames.add(v["name"].lower())
            if not isinstance(v.get("query", ""), str):
                raise SchemaError("%s.%s: query must be string" % (n, v["name"]))
            rl = v.get("rowLimit", 100)
            if not isinstance(rl, int) or isinstance(rl, bool) or not 1 <= rl <= 5000:
                raise SchemaError("%s.%s: rowLimit must be 1..5000" % (n, v["name"]))
            vf = v.get("fields")
            if not isinstance(vf, list) or not vf:
                raise SchemaError("%s.%s: fields must be non-empty" % (n, v["name"]))
            for x in vf:
                if x not in known:
                    raise SchemaError("%s.%s: unknown view field %r" % (n, v["name"], x))
            lookups = sum(ftype.get(x) in ("Lookup", "User") for x in vf)
            if lookups > MAX_VIEW_LOOKUP_PERSON_COLUMNS:
                raise SchemaError("%s.%s: %d lookup/person columns exceeds the per-view limit of %d"
                                  % (n, v["name"], lookups, MAX_VIEW_LOOKUP_PERSON_COLUMNS))
    return True


# -------------------------------------------------------------------- plan
def _order_lists(lists):
    """Stable dependency order; Lookup fields are emitted only after all plain fields."""
    by = {l["internalName"].lower(): l for l in lists}
    out, state = [], {}

    def visit(l):
        k = l["internalName"].lower()
        if state.get(k) == 1:
            # Cycles are safe under this planner's explicit phases: every list
            # and every non-Lookup field is created before any Lookup field.
            return
        if state.get(k) == 2:
            return
        state[k] = 1
        for f in l.get("fields", []):
            if f["type"] == "Lookup" and f["lookupList"].lower() in by:
                visit(by[f["lookupList"].lower()])
        out.append(l)
        state[k] = 2

    for l in lists:
        visit(l)
    return out


def _field(f):
    d = {"internalName": f["internalName"], "displayName": f["displayName"],
         "type": f["type"], "required": bool(f.get("required", False))}
    if f["type"] in ("Choice", "MultiChoice"):
        d["choices"] = list(f["choices"])
    if "default" in f and f["default"] is not None:
        d["default"] = f["default"]
    if f["type"] == "Lookup":
        d["lookupList"] = f["lookupList"]
        d["lookupField"] = f["lookupField"]
    if f["type"] == "Calculated":
        d["formula"] = f["formula"]
        d["outputType"] = f["outputType"]
        d["fieldRef"] = list(f["fieldRef"])
    # Value constraints the executor can enforce server-side (Number min/max, Text maxLength).
    # Note maxLength stays a client-side contract: SharePoint multi-line text has no length attribute.
    for key in ("min", "max"):
        if key in f:
            d[key] = f[key]
    if f["type"] == "Text" and "maxLength" in f:
        d["maxLength"] = f["maxLength"]
    return d


def build_plan(schema, selected_lists=None):
    """Pure function of the schema: same input -> identical plan."""
    schema = copy.deepcopy(schema)
    validate_schema(schema)
    all_lists = schema["lists"]
    lists_by_name = {l["internalName"].lower(): l for l in all_lists}
    for current in all_lists:
        for field in current.get("fields", []):
            if field.get("type") == "Lookup":
                target = lists_by_name[field["lookupList"].lower()]
                field["lookupList"] = target["internalName"]
                requested = field["lookupField"].lower()
                field["lookupField"] = next((builtin for builtin in ("Title", "ID")
                                              if builtin.lower() == requested), None) or next(
                    candidate["internalName"] for candidate in target.get("fields", [])
                    if candidate["internalName"].lower() == requested and candidate.get("type") != "Lookup")
    if selected_lists is None:
        selected = {l["internalName"].lower() for l in all_lists}
    else:
        if not isinstance(selected_lists, (list, tuple)) or not selected_lists:
            raise SchemaError("--lists must name at least one list")
        names = [x.strip() if isinstance(x, str) else "" for x in selected_lists]
        if any(not NAME_RE.match(x) for x in names) or len({x.lower() for x in names}) != len(names):
            raise SchemaError("--lists contains an invalid or duplicate list name")
        known = {l["internalName"].lower() for l in all_lists}
        unknown = [x for x in names if x.lower() not in known]
        if unknown:
            raise SchemaError("--lists contains unknown list: " + ", ".join(unknown))
        selected = {x.lower() for x in names}
    chosen = [l for l in all_lists if l["internalName"].lower() in selected]
    ordered = _order_lists(chosen)
    # A selected Lookup may target a pre-existing list outside this plan. Mark
    # that dependency explicitly; it is never emitted as a mutation target.
    dependencies = sorted({f["lookupList"] for l in chosen for f in l.get("fields", [])
                           if f["type"] == "Lookup" and f["lookupList"].lower() not in selected}, key=str.lower)
    steps = []

    def add(**kw):
        kw["seq"] = len(steps) + 1
        kw["onExists"] = "skip"
        steps.append(kw)

    for l in ordered:
        add(action="create_list", list=l["internalName"], title=l["name"],
            template="genericList")
    for l in ordered:  # ordinary fields first, so calculated references exist
        for f in l.get("fields", []):
            if f["type"] not in ("Lookup", "Calculated"):
                add(action="add_field", list=l["internalName"], field=_field(f))
    for l in ordered:  # calculated fields only after all referenced ordinary fields
        for f in l.get("fields", []):
            if f["type"] == "Calculated":
                add(action="add_field", list=l["internalName"], field=_field(f))
    for l in ordered:  # lookups once every list and plain field exists
        for f in l.get("fields", []):
            if f["type"] == "Lookup":
                add(action="add_field", list=l["internalName"], field=_field(f))
    for l in ordered:
        for f in l.get("fields", []):
            if f.get("indexed") or f.get("unique"):
                add(action="set_index", list=l["internalName"],
                    field=f["internalName"], unique=bool(f.get("unique")))
    for l in ordered:
        for v in l.get("views", []):
            add(action="create_view", list=l["internalName"], name=v["name"],
                query=v.get("query", ""), fields=list(v["fields"]),
                rowLimit=v.get("rowLimit", 100))
    digest = hashlib.sha256(json.dumps(schema, sort_keys=True, ensure_ascii=False)
                            .encode("utf-8")).hexdigest()
    plan = {"planVersion": 1, "schemaSha256": digest, "dryRun": True,
            "destructive": False, "steps": steps}
    if selected_lists is not None:
        dependency_titles = {l["internalName"]: l["name"] for l in schema["lists"]
                             if l["internalName"].lower() in {x.lower() for x in dependencies}}
        plan["scope"] = {"lists": [l["internalName"] for l in chosen],
                         "dependencyOnlyLists": dependencies,
                         "dependencyListTitles": dependency_titles}
    return plan


def main(argv=None):
    ap = argparse.ArgumentParser(description="Provisioning planner/guard (no network)")
    ap.add_argument("--schema", required=True)
    ap.add_argument("--out")
    ap.add_argument("--check-site")
    ap.add_argument("--allowlist")
    ap.add_argument("--execute", action="store_true",
                    help="only affects the gate check; this tool never executes anything")
    ap.add_argument("--approval-ref")
    ap.add_argument("--lists", help="explicit comma-separated mutation allowlist; omitted means the full schema")
    a = ap.parse_args(argv)
    try:
        with open(a.schema, encoding="utf-8") as f:
            requested = [x.strip() for x in a.lists.split(",")] if a.lists is not None else None
            plan = build_plan(json.load(f), requested)
        if a.check_site:
            if not a.allowlist:
                raise GuardError("--allowlist required with --check-site")
            print("GATE:", authorize(a.check_site, load_allowlist(a.allowlist),
                                     a.execute, a.approval_ref), file=sys.stderr)
    except (GuardError, SchemaError, OSError, ValueError) as e:
        print("REFUSED: %s" % e, file=sys.stderr)
        return 2
    text = json.dumps(plan, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
