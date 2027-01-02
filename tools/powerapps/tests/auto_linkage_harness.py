"""Small, strict offline interpreter for the WDL used in the actual Flow07/08 JSON.

This is a test fake, not a Power Automate validator or deployment client. Unknown
functions/actions fail tests. `and`/`or` evaluate all operands to catch unsafe
first()/date operations; only `if` evaluates its selected branch lazily.
"""
import calendar
import copy
from datetime import datetime, timedelta
import json
import re


TOKEN = re.compile(r"\s*('(?:[^']|'')*'|-?\d+|[A-Za-z_$][A-Za-z0-9_$]*|[?(),\[\]])")


def parse(expression):
    source = expression.removeprefix("@")
    tokens, pos = [], 0
    while pos < len(source):
        match = TOKEN.match(source, pos)
        if not match:
            raise AssertionError("Unsupported WDL syntax: " + source[pos:pos + 30])
        tokens.append(match[1])
        pos = match.end()
    cursor = 0

    def value():
        nonlocal cursor
        token = tokens[cursor]
        cursor += 1
        if token.startswith("'"):
            node = ("literal", token[1:-1].replace("''", "'"))
        elif token in ("true", "false", "null"):
            node = ("literal", {"true": True, "false": False, "null": None}[token])
        elif re.fullmatch(r"-?\d+", token):
            node = ("literal", int(token))
        else:
            assert tokens[cursor] == "(", token
            cursor += 1
            args = []
            while tokens[cursor] != ")":
                args.append(value())
                if tokens[cursor] == ",":
                    cursor += 1
                else:
                    assert tokens[cursor] == ")"
            cursor += 1
            node = ("call", token, args)
        while cursor < len(tokens) and tokens[cursor] in ("?", "["):
            if tokens[cursor] == "?":
                cursor += 1
            assert tokens[cursor] == "["
            cursor += 1
            key = value()
            assert tokens[cursor] == "]"
            cursor += 1
            node = ("get", node, key)
        return node

    node = value()
    assert cursor == len(tokens), tokens[cursor:]
    return node


def wdl_string(value):
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value)


def as_date(value):
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def add_month(value, count, unit):
    assert unit == "Month"
    d = as_date(value)
    month = d.month - 1 + count
    year, month = d.year + month // 12, month % 12 + 1
    return d.replace(year=year, month=month, day=min(d.day, calendar.monthrange(year, month)[1])).isoformat()


def eval_ast(node, ctx):
    kind = node[0]
    if kind == "literal":
        return node[1]
    if kind == "get":
        obj, key = eval_ast(node[1], ctx), eval_ast(node[2], ctx)
        if obj is None:
            return None
        if not isinstance(obj, dict):
            raise AssertionError("Property access on a scalar")
        return obj.get(key)
    _, name, ast_args = node
    if name == "if":
        return eval_ast(ast_args[1] if eval_ast(ast_args[0], ctx) else ast_args[2], ctx)
    args = [eval_ast(x, ctx) for x in ast_args]
    funcs = {
        "parameters": lambda k: ctx["parameters"][k],
        "triggerBody": lambda: ctx["trigger"],
        "body": lambda k: ctx["bodies"][k],
        "outputs": lambda k: ctx["bodies"][k],
        "item": lambda: ctx["item"],
        "and": lambda *v: all(v), "or": lambda *v: any(v), "not": lambda v: not v,
        "equals": lambda a, b: a == b, "empty": lambda v: v in (None, "", [], {}),
        "coalesce": lambda *v: next((x for x in v if x is not None), None),
        "trim": lambda v: v.strip(), "string": wdl_string, "length": len,
        "startsWith": lambda a, b: a.startswith(b), "contains": lambda a, b: b in a,
        "replace": lambda a, b, c: a.replace(b, c), "concat": lambda *v: "".join(v),
        "json": json.loads, "createArray": lambda *v: list(v),
        "first": lambda v: v[0],  # deliberately strict for cardinality regression
        "less": lambda a, b: a < b, "greater": lambda a, b: a > b,
        "lessOrEquals": lambda a, b: a <= b,
        "int": int, "isInt": lambda v: bool(re.fullmatch(r"[+-]?\d+", str(v))) and -(2**63) <= int(v) < 2**63,
        "substring": lambda v, start: v[start:] if start <= len(v) else (_ for _ in ()).throw(IndexError()),
        "max": max, "add": lambda a, b: a + b,
        "union": lambda a, b: list(dict.fromkeys(a + b)),
        "formatNumber": lambda n, fmt: str(n).zfill(len(fmt)),
        "utcNow": lambda: "2027-01-02T01:00:00Z",
        "convertTimeZone": lambda d, source, dest: (as_date(d) + timedelta(hours=9)).isoformat(),
        "formatDateTime": lambda d, fmt: as_date(d).strftime({"yyyy-MM-dd": "%Y-%m-%d"}[fmt]),
        "addToTime": add_month,
    }
    assert name in funcs, name
    return funcs[name](*args)


def evaluate(value, ctx):
    if isinstance(value, str) and value.startswith("@"):
        return eval_ast(parse(value), ctx)
    if isinstance(value, dict):
        return {k: evaluate(v, ctx) for k, v in value.items()}
    if isinstance(value, list):
        return [evaluate(v, ctx) for v in value]
    return value


class Conflict(RuntimeError):
    pass


class Workflow:
    def __init__(self, flow, db, trigger, parameters=None, hook=None):
        self.definition = flow["properties"]["definition"]
        self.db, self.hook = db, hook
        self.ctx = {"parameters": {k: v["defaultValue"] for k, v in self.definition["parameters"].items()},
                    "trigger": copy.deepcopy(trigger), "bodies": {}}
        self.ctx["parameters"].update(parameters or {})
        self.reads, self.writes, self.visited = [], [], []

    def run(self):
        trigger = next(iter(self.definition["triggers"].values()))
        if all(evaluate(c["expression"], self.ctx) for c in trigger["conditions"]):
            self.actions(self.definition["actions"])
        return self

    def actions(self, actions):
        for name, action in actions.items():
            self.visited.append(name)
            if self.hook:
                self.hook(name, self)
            kind = action["type"]
            for dependency in action.get("runAfter", {}):
                assert dependency in self.ctx["bodies"], dependency
            if kind == "If":
                branch = action["actions"] if evaluate(action["expression"], self.ctx) else action["else"]["actions"]
                self.actions(branch)
                result = None
            elif kind == "OpenApiConnection":
                result = self.api(action)
            elif kind == "Compose":
                result = evaluate(action["inputs"], self.ctx)
            elif kind in ("Query", "Select"):
                result = []
                for item in evaluate(action["inputs"]["from"], self.ctx):
                    self.ctx["item"] = item
                    if kind == "Select":
                        result.append(evaluate(action["inputs"]["select"], self.ctx))
                    elif evaluate(action["inputs"]["where"], self.ctx):
                        result.append(item)
            else:
                raise AssertionError(kind)
            self.ctx["bodies"][name] = result

    def api(self, action):
        from tools.powerapps.auto_linkage_release import LISTS
        operation = action["inputs"]["host"]["operationId"]
        params = evaluate(action["inputs"]["parameters"], self.ctx)
        if operation == "HttpRequest":
            if params["parameters/method"] == "GET":
                field = re.search(r"getbyinternalnameortitle\('([^']+)'\)", params["parameters/uri"])[1]
                self.reads.append(("AfterServiceSchema", operation))
                return copy.deepcopy(self.db.get("__schema", {}).get(field, {"EnforceUniqueValues": True, "Indexed": True, "TypeAsString": "Text"}))
            table = "Opportunities"
            item_id = int(re.search(r"/items\((\d+)\)", params["parameters/uri"])[1])
            target = next(r for r in self.db[table] if r["ID"] == item_id)
            if params["parameters/headers"]["IF-MATCH"] != target["@odata.etag"]:
                raise Conflict("412")
            update = json.loads(params["parameters/body"])
            assert set(update) == {"Phase", "Outcome"}
            target.update({k: {"Value": v} for k, v in update.items()})
            target["@odata.etag"] = '"next"'
            self.writes.append((table, operation, update))
            return {}
        table = next(k for k, v in LISTS.items() if v == params["table"])
        if operation == "GetItem":
            self.reads.append((table, operation))
            return copy.deepcopy(next(r for r in self.db[table] if r["ID"] == params["id"]))
        if operation == "GetItems":
            self.reads.append((table, operation))
            rows = self.db[table]
            if "$filter" in params:
                match = re.fullmatch(r"(\w+) eq '((?:[^']|'')*)'", params["$filter"])
                assert match, params["$filter"]
                key, value = match[1], match[2].replace("''", "'")
                rows = [r for r in rows if r.get(key) == value]
            limit = 100000 if "pagination" in action.get("runtimeConfiguration", {}) else params.get("$top", 5000)
            return {"value": copy.deepcopy(rows[:limit])}
        assert operation == "PostItem", operation
        row = {k[5:].split("/")[0]: v for k, v in params.items() if k.startswith("item/")}
        if any(r.get("AfterServiceId") == row["AfterServiceId"] or r.get("HandoverRequestKey") == row["HandoverRequestKey"] for r in self.db[table]):
            raise Conflict("UNIQUE_CONSTRAINT")
        row["ID"] = len(self.db[table]) + 1
        self.db[table].append(row)
        self.writes.append((table, operation, copy.deepcopy(row)))
        return row
