#!/usr/bin/env python3
"""Cross-check docs/impl/views/*.json against provisioning/schema/lists.json (PR #25).

Checks:
 1. every JSON file parses.
 2. every referenced field internalName exists in the list it is scoped to
    (keys: field, groupBy, fields[]; text patterns: [$X], FilterFieldN=X, FieldRef Name="X").
 3. every "list" value exists in lists.json.
 4. view design rules: first filter column is indexed and not a Neq/Contains/IsNull op; rowLimit <= 5000.
 5. link_patterns: filterField is a field of the pattern's list.
Usage: python -I tools/specs/test_views_spec.py [path/to/lists.json]
Without an argument, lists.json is read via `git show` from origin/impl/data-decisions-20261117
(PR #25). If that branch is unavailable the test SKIPS (exit 0) with a clear message.
No network, no tenant access. Offline only.
"""
import glob
import json
import os
import re
import subprocess
import sys

BRANCH = "origin/impl/data-decisions-20261117"
SCHEMA_PATH = "provisioning/schema/lists.json"
BUILTIN = {"Title", "ID", "Created", "Modified", "Author", "Editor", "LinkTitle", "Attachments"}
NON_INDEXABLE_OPS = {"Neq", "Contains", "IsNull", "IsNotNull"}
SKIP_KEYS = {"$comment", "$schema"}
RX = [
    re.compile(r"\[\$([A-Za-z_][A-Za-z0-9_]*)"),
    re.compile(r"FilterField\d+=([A-Za-z_][A-Za-z0-9_]*)"),
    re.compile(r'FieldRef Name=\\?"([A-Za-z_][A-Za-z0-9_]*)'),
]
LIST_URL = re.compile(r"/Lists/([A-Za-z0-9_]+)/")


def repo_root():
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def load_schema(argv):
    if len(argv) > 1:
        with open(argv[1], encoding="utf-8") as f:
            return json.load(f)
    try:
        out = subprocess.run(
            ["git", "show", BRANCH + ":" + SCHEMA_PATH],
            cwd=repo_root(), check=True, capture_output=True,
        ).stdout.decode("utf-8")
        return json.loads(out)
    except Exception as e:  # branch/ref unavailable
        print("SKIP: cannot read %s:%s (%s). Run `git fetch origin` or pass a lists.json path." % (BRANCH, SCHEMA_PATH, type(e).__name__))
        return None


def main(argv):
    schema = load_schema(argv)
    if schema is None:
        return 0
    lists = {l["internalName"]: l for l in schema["lists"]}
    fields = {n: {f["internalName"]: f for f in l["fields"]} for n, l in lists.items()}
    errors, refs = [], 0

    def check(name, lst, where):
        nonlocal refs
        refs += 1
        if lst not in fields:
            errors.append("%s: unknown list %r" % (where, lst))
        elif name not in fields[lst] and name not in BUILTIN:
            errors.append("%s: field %r not in list %s" % (where, name, lst))

    def walk(node, ctx, where):
        if isinstance(node, dict):
            if isinstance(node.get("list"), str):
                ctx = node["list"]
                if ctx not in lists:
                    errors.append("%s: unknown list %r" % (where, ctx))
            for k, v in node.items():
                if k in SKIP_KEYS:
                    continue
                if k in ("field", "groupBy") and isinstance(v, str):
                    check(v, ctx, where + "." + k)
                elif k == "fields" and isinstance(v, list) and all(isinstance(x, str) for x in v):
                    for x in v:
                        check(x, ctx, where + ".fields")
                elif k == "filterField" and isinstance(v, str):
                    check(v, ctx, where + ".filterField")
                else:
                    walk(v, ctx, where + "." + k)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, ctx, "%s[%d]" % (where, i))
        elif isinstance(node, str):
            m = LIST_URL.search(node)
            tgt = m.group(1) if m and m.group(1) in lists else ctx
            # [$X] refers to the host list (ctx); FilterFieldN/FieldRef refer to the URL's target list
            for i, rx in enumerate(RX):
                for name in rx.findall(node):
                    check(name, ctx if i == 0 else tgt, where + " text")

    def view_rules(doc, fn):
        for v in doc.get("views", []):
            lst = doc["list"]
            flt = v.get("filters", [])
            if flt:
                first = flt[0]
                f = fields[lst].get(first["field"])
                if f is None or not f.get("indexed"):
                    errors.append("%s view %s: first filter %s is not an indexed column" % (fn, v["name"], first["field"]))
                if first["op"] in NON_INDEXABLE_OPS:
                    errors.append("%s view %s: first filter op %s not index-friendly" % (fn, v["name"], first["op"]))
            if v.get("rowLimit", 0) > 5000:
                errors.append("%s view %s: rowLimit > 5000" % (fn, v["name"]))

    files = sorted(glob.glob(os.path.join(repo_root(), "docs", "impl", "views", "*.json")))
    if not files:
        print("FAIL: no docs/impl/views/*.json")
        return 1
    fmt_list = {}
    mp = os.path.join(repo_root(), "docs", "impl", "views", "format_targets.json")
    if os.path.exists(mp):
        with open(mp, encoding="utf-8") as f:
            fmt_list = {e["file"]: e["list"] for e in json.load(f)["formats"]}
    for p in files:
        fn = os.path.basename(p)
        try:
            with open(p, encoding="utf-8") as f:
                doc = json.load(f)
        except Exception as e:
            errors.append("%s: invalid JSON (%s)" % (fn, e))
            continue
        before = len(errors)
        ctx0 = fmt_list.get(fn)
        if fn.startswith(("column_format_", "form_format_")):
            if ctx0 is None:
                errors.append("%s: not listed in format_targets.json" % fn)
            for bad in ("list", "$comment"):
                if bad in doc:
                    errors.append("%s: non-schema key %r must live in format_targets.json" % (fn, bad))
        walk(doc, ctx0, fn)
        if isinstance(doc, dict) and "views" in doc:
            view_rules(doc, fn)
        print("%s %s" % ("OK  " if len(errors) == before else "FAIL", fn))

    # self-test: the checker must detect a bogus field
    probe = []
    saved = list(errors)
    check("NoSuchField", "CustomersV1", "selftest")
    detected = len(errors) > len(saved)
    del errors[len(saved):]
    if not detected:
        errors.append("selftest: bogus field not detected")
    print("self-test (bogus field is detected): %s" % ("OK" if detected else "FAIL"))

    print("files=%d references_checked=%d lists=%s" % (len(files), refs, ",".join(sorted(lists))))
    for e in errors:
        print("ERROR:", e)
    print("RESULT:", "PASS" if not errors else "FAIL")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
