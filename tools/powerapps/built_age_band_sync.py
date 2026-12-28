"""Offline reference evaluator and static verifier for Properties.BuiltAgeBand flows.

Aligns strictly with the SSOT in `provisioning/schema/lists.json` (8 choices:
6 auto-derived inspection bands + 2 protected manual/workflow bands) and PR #340
(`tools/seed/gen_seed.py`). Never guesses unconfirmed mappings, never falls back
to BuiltYear when CompletionDate is missing, and never writes to live SharePoint
or Power Automate.

Stdlib only, offline. Safe to run in CI.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "provisioning" / "schema" / "lists.json"
FLOWS_DIR = ROOT / "docs" / "notifications" / "flows"
FLOW09_PATH = FLOWS_DIR / "flow09_property_built_age_band_sync.json"
FLOW10_PATH = FLOWS_DIR / "flow10_property_built_age_band_annual_sweep.json"
BINDING_PATH = FLOWS_DIR / "built_age_band_sandbox.binding.json"
RUNBOOK_PATH = ROOT / "docs" / "flows" / "built_age_band_flow_remediation_runbook.md"

SANDBOX_SITE = "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox"
PROPERTIES_LIST_GUID = "274d16a4-25c7-426c-9df6-236f291cb48e"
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
# Retired 4-band labels that must never appear inside flow09/flow10 definitions.
FORBIDDEN_RETIRED_LABELS: Tuple[str, ...] = (
    "築5年未満",
    "5〜10年",
)

_DATE_ONLY_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


@dataclass(frozen=True)
class Decision:
    action: str  # "PATCH" | "DRY_RUN_WOULD_PATCH" | "SKIP"
    reason: str
    current_band: str
    target_band: Optional[str]
    patch_payload: Optional[Dict[str, str]] = None


@dataclass
class SweepResult:
    items: List[Dict[str, Any]]
    planned_updates: int
    applied_updates: int
    skipped: int
    circuit_breaker_tripped: bool
    reasons: Dict[str, int] = field(default_factory=dict)


def load_ssot_built_age_band_choices(schema_path: Path = SCHEMA_PATH) -> Tuple[str, ...]:
    """Read Properties.BuiltAgeBand choices from provisioning/schema/lists.json."""
    schema = json.loads(schema_path.read_text(encoding="utf-8-sig"))
    prop_list = next(lst for lst in schema["lists"] if lst["internalName"] == "Properties")
    band_field = next(f for f in prop_list["fields"] if f["internalName"] == "BuiltAgeBand")
    return tuple(band_field["choices"])


def extract_band_value(item: Mapping[str, Any]) -> str:
    """Extract SharePoint Choice value from either flattened or nested connector shape."""
    if "BuiltAgeBand/Value" in item:
        raw = item.get("BuiltAgeBand/Value")
    else:
        raw = item.get("BuiltAgeBand")
        if isinstance(raw, Mapping):
            raw = raw.get("Value")
    if raw is None:
        return ""
    if not isinstance(raw, str):
        return str(raw)
    return raw


def parse_completion_date_jst(raw: Any) -> Optional[date]:
    """Parse SharePoint CompletionDate into a JST calendar date, fail-closed on invalid input."""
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
    m = _DATE_ONLY_RE.match(text)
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
    """Compute SSOT 6-band inspection value using PR #340 year-difference rules.

    Returns None if completion_date_jst is before MIN_VALID_YEAR or in the future.
    Never returns protected values ('未実施' / '要望なし').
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


def _classify_current_band(current_band: str, allow_legacy_migration: bool) -> Optional[str]:
    """Return a skip reason if current_band is ineligible for auto-update, else None."""
    if current_band in PROTECTED_BANDS:
        return "PROTECTED_VALUE"
    if current_band == "" or current_band in AUTO_DERIVED_BANDS:
        return None
    if current_band in OBSERVED_LEGACY_BANDS:
        if allow_legacy_migration:
            return None
        return "LEGACY_VALUE_LOCKED"
    return "UNKNOWN_CURRENT_VALUE"


def _validate_completion_date(item: Mapping[str, Any], today_jst: date) -> Tuple[Optional[date], Optional[str]]:
    raw = item.get("CompletionDate")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None, "MISSING_COMPLETION_DATE"
    parsed = parse_completion_date_jst(raw)
    if parsed is None or parsed.year < MIN_VALID_YEAR:
        return None, "INVALID_COMPLETION_DATE"
    if parsed > today_jst:
        return None, "FUTURE_COMPLETION_DATE"
    return parsed, None


def should_trigger_sync(
    item: Mapping[str, Any],
    today_jst: date,
    *,
    allow_legacy_migration: bool = False,
) -> Tuple[bool, str]:
    """Evaluate flow09 trigger conditions. Returns (should_fire, reason)."""
    comp_date, err = _validate_completion_date(item, today_jst)
    if err is not None:
        return False, f"TRIGGER_SKIP_{err}"

    current_band = extract_band_value(item)
    band_err = _classify_current_band(current_band, allow_legacy_migration)
    if band_err is not None:
        return False, f"TRIGGER_SKIP_{band_err}"

    assert comp_date is not None
    target_band = calc_target_built_age_band(comp_date, today_jst)
    if target_band is None:
        return False, "TRIGGER_SKIP_INVALID_COMPLETION_DATE"
    if current_band == target_band:
        return False, "TRIGGER_SKIP_ALREADY_MATCHES"
    return True, "TRIGGER_FIRE"


def evaluate_property_update(
    trigger_item: Mapping[str, Any],
    latest_item: Optional[Mapping[str, Any]],
    today_jst: date,
    *,
    dry_run: bool = True,
    allow_legacy_migration: bool = False,
) -> Decision:
    """Evaluate flow09 Scope_Main with fresh re-read and concurrent-update protection.

    Never falls back to BuiltYear when CompletionDate is missing or invalid.
    Produces a minimal partial patch containing ONLY item/BuiltAgeBand/Value.
    """
    if latest_item is None or latest_item.get("ID") in (None, ""):
        return Decision("SKIP", "MISSING_LATEST_ITEM", extract_band_value(trigger_item), None)

    latest_band = extract_band_value(latest_item)
    trig_mod = str(trigger_item.get("Modified") or "")
    latest_mod = str(latest_item.get("Modified") or "")
    if trig_mod != latest_mod:
        return Decision("SKIP", "CONCURRENT_MODIFICATION", latest_band, None)

    comp_date, err = _validate_completion_date(latest_item, today_jst)
    if err is not None:
        return Decision("SKIP", err, latest_band, None)

    band_err = _classify_current_band(latest_band, allow_legacy_migration)
    if band_err is not None:
        return Decision("SKIP", band_err, latest_band, None)

    assert comp_date is not None
    target_band = calc_target_built_age_band(comp_date, today_jst)
    if target_band is None:
        return Decision("SKIP", "INVALID_COMPLETION_DATE", latest_band, None)

    if latest_band == target_band:
        return Decision("SKIP", "ALREADY_MATCHES", latest_band, target_band)

    patch_payload = {"item/BuiltAgeBand/Value": target_band}
    if dry_run:
        return Decision("DRY_RUN_WOULD_PATCH", "DRY_RUN", latest_band, target_band, patch_payload)
    return Decision("PATCH", "DIFF_UPDATE", latest_band, target_band, patch_payload)


def simulate_annual_sweep(
    items: Sequence[Mapping[str, Any]],
    today_jst: date,
    *,
    dry_run: bool = True,
    allow_legacy_migration: bool = False,
    max_updates_per_run: int = 50,
    latest_by_id: Optional[Mapping[Any, Mapping[str, Any]]] = None,
) -> SweepResult:
    """Simulate flow10 sequential diff-only sweep with circuit breaker and concurrent guard."""
    if max_updates_per_run < 0:
        raise ValueError("max_updates_per_run must be >= 0")

    updated_items: List[Dict[str, Any]] = [dict(row) for row in items]
    planned = 0
    applied = 0
    skipped = 0
    breaker_tripped = False
    reasons: Dict[str, int] = {}

    def _bump(reason: str) -> None:
        reasons[reason] = reasons.get(reason, 0) + 1

    for idx, row in enumerate(updated_items):
        comp_date, err = _validate_completion_date(row, today_jst)
        if err is not None:
            skipped += 1
            _bump(err)
            continue
        current_band = extract_band_value(row)
        band_err = _classify_current_band(current_band, allow_legacy_migration)
        if band_err is not None:
            skipped += 1
            _bump(band_err)
            continue
        assert comp_date is not None
        target_band = calc_target_built_age_band(comp_date, today_jst)
        if target_band is None:
            skipped += 1
            _bump("INVALID_COMPLETION_DATE")
            continue
        if current_band == target_band:
            skipped += 1
            _bump("ALREADY_MATCHES")
            continue

        planned += 1
        if dry_run:
            skipped += 1
            _bump("DRY_RUN")
            continue
        if applied >= max_updates_per_run:
            breaker_tripped = True
            skipped += 1
            _bump("CIRCUIT_BREAKER_CAP")
            continue

        item_id = row.get("ID")
        latest = latest_by_id.get(item_id) if latest_by_id is not None else row
        decision = evaluate_property_update(
            row,
            latest,
            today_jst,
            dry_run=False,
            allow_legacy_migration=allow_legacy_migration,
        )
        if decision.action == "PATCH" and decision.patch_payload is not None:
            new_row = dict(row)
            if "BuiltAgeBand/Value" in new_row or "BuiltAgeBand" not in new_row:
                new_row["BuiltAgeBand/Value"] = decision.patch_payload["item/BuiltAgeBand/Value"]
            if "BuiltAgeBand" in new_row:
                if isinstance(new_row["BuiltAgeBand"], Mapping):
                    new_row["BuiltAgeBand"] = {"Value": decision.patch_payload["item/BuiltAgeBand/Value"]}
                else:
                    new_row["BuiltAgeBand"] = decision.patch_payload["item/BuiltAgeBand/Value"]
            updated_items[idx] = new_row
            applied += 1
            _bump("PATCHED")
        else:
            skipped += 1
            _bump(decision.reason)

    return SweepResult(
        items=updated_items,
        planned_updates=planned,
        applied_updates=applied,
        skipped=skipped,
        circuit_breaker_tripped=breaker_tripped,
        reasons=reasons,
    )


def check_wdl_expression(expr: str) -> Optional[str]:
    """Return an error message if a Power Automate WDL expression is malformed, else None."""
    if not isinstance(expr, str) or not expr:
        return "expression must be a non-empty string"
    if expr != expr.strip():
        return "expression has leading or trailing whitespace"
    if not expr.startswith("@"):
        return "expression must start with '@'"
    depth = 0
    in_str = False
    i = 0
    while i < len(expr):
        ch = expr[i]
        if ch == "'":
            if in_str and i + 1 < len(expr) and expr[i + 1] == "'":
                i += 2
                continue
            in_str = not in_str
        elif not in_str:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth < 0:
                    return "unmatched closing parenthesis"
        i += 1
    if in_str:
        return "unterminated single-quoted string"
    if depth != 0:
        return f"unbalanced parentheses (depth={depth})"
    return None


def _collect_wdl_expressions(obj: Any, prefix: str = "") -> List[Tuple[str, str]]:
    found: List[Tuple[str, str]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            path = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, str) and v.startswith("@"):
                found.append((path, v))
            else:
                found.extend(_collect_wdl_expressions(v, path))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            found.extend(_collect_wdl_expressions(item, f"{prefix}[{idx}]"))
    return found


def _find_actions_by_operation(actions: Mapping[str, Any], op_id: str) -> List[Tuple[str, Dict[str, Any]]]:
    matches: List[Tuple[str, Dict[str, Any]]] = []
    for name, action in actions.items():
        if not isinstance(action, Mapping):
            continue
        host = action.get("inputs", {}).get("host", {}) if isinstance(action.get("inputs"), Mapping) else {}
        if host.get("operationId") == op_id:
            matches.append((name, dict(action)))
        for branch_key in ("actions",):
            sub = action.get(branch_key)
            if isinstance(sub, Mapping):
                matches.extend(_find_actions_by_operation(sub, op_id))
        else_block = action.get("else")
        if isinstance(else_block, Mapping) and isinstance(else_block.get("actions"), Mapping):
            matches.extend(_find_actions_by_operation(else_block["actions"], op_id))
    return matches


def verify_flow09(flow: Mapping[str, Any], ssot_choices: Tuple[str, ...]) -> List[Dict[str, str]]:
    """Statically verify flow09_property_built_age_band_sync.json safety invariants."""
    violations: List[Dict[str, str]] = []

    def fail(code: str, msg: str) -> None:
        violations.append({"code": code, "message": msg})

    serialized = json.dumps(flow, ensure_ascii=False)
    for forbidden in ("<placeholder>", "PostItem", "DeleteItem", "addMonths(", *FORBIDDEN_RETIRED_LABELS):
        if forbidden in serialized:
            fail("FLOW09_FORBIDDEN_TOKEN", f"forbidden token found in flow09: {forbidden}")
    if "production" in serialized.lower():
        fail("FLOW09_PRODUCTION_REF", "production reference found in flow09")

    defn = flow["properties"]["definition"]
    params = defn.get("parameters", {})
    if params.get("dryRun", {}).get("defaultValue") is not True:
        fail("FLOW09_DRYRUN_DEFAULT", "flow09 parameter dryRun must default to true")
    if params.get("allowLegacyValueMigration", {}).get("defaultValue") is not False:
        fail("FLOW09_LEGACY_DEFAULT", "flow09 parameter allowLegacyValueMigration must default to false")

    trigger = defn["triggers"].get("When_property_created_or_modified")
    if not trigger:
        fail("FLOW09_MISSING_TRIGGER", "missing When_property_created_or_modified trigger")
        return violations

    tparams = trigger["inputs"]["parameters"]
    if tparams.get("dataset") != SANDBOX_SITE:
        fail("FLOW09_DATASET", f"dataset must be {SANDBOX_SITE}")
    if tparams.get("table") != PROPERTIES_LIST_GUID:
        fail("FLOW09_TABLE", f"table must be {PROPERTIES_LIST_GUID}")
    if trigger.get("splitOn") != "@triggerOutputs()?['body/value']":
        fail("FLOW09_SPLITON", "trigger must specify splitOn @triggerOutputs()?['body/value']")
    interval = trigger.get("recurrence", {}).get("interval", 0)
    if trigger.get("recurrence", {}).get("frequency") != "Minute" or interval < 15:
        fail("FLOW09_POLL_INTERVAL", f"trigger polling interval must be >= 15 minutes (got {interval})")
    runs = trigger.get("runtimeConfiguration", {}).get("concurrency", {}).get("runs")
    if runs != 1:
        fail("FLOW09_CONCURRENCY", f"trigger concurrency.runs must be 1 (got {runs})")

    conds = [c.get("expression", "") for c in trigger.get("conditions", [])]
    if len(conds) < 5:
        fail("FLOW09_TRIGGER_CONDITIONS_COUNT", f"expected >= 5 trigger conditions, got {len(conds)}")
    joined_conds = " ".join(conds)
    for token in (
        "body/CompletionDate",
        "1900",
        "Tokyo Standard Time",
        "未実施",
        "要望なし",
        "allowLegacyValueMigration",
        "not(equals(coalesce(triggerOutputs()?['body/BuiltAgeBand/Value'],''),if(less(sub(",
    ):
        if token not in joined_conds:
            fail("FLOW09_TRIGGER_CONDITION_MISSING", f"trigger conditions missing required guard: {token}")
    for choice in ssot_choices:
        if choice not in joined_conds:
            fail("FLOW09_SSOT_CHOICE_MISSING", f"SSOT choice {choice} missing from flow09 trigger conditions")

    actions = defn.get("actions", {})
    if "Scope_Main" not in actions or "Condition_FailureOrErrors" not in actions:
        fail("FLOW09_ERROR_STRUCTURE", "flow09 must wrap work in Scope_Main with Condition_FailureOrErrors")

    get_items = _find_actions_by_operation(actions, "GetItem")
    if len(get_items) != 1:
        fail("FLOW09_REREAD_MISSING", f"flow09 must re-read latest item with exactly 1 GetItem (found {len(get_items)})")
    patches = _find_actions_by_operation(actions, "PatchItem")
    if len(patches) != 1:
        fail("FLOW09_PATCH_COUNT", f"flow09 must have exactly 1 PatchItem (found {len(patches)})")
    else:
        _, patch_action = patches[0]
        patch_params = patch_action["inputs"]["parameters"]
        item_keys = sorted(k for k in patch_params if k.startswith("item/"))
        if item_keys != ["item/BuiltAgeBand/Value"]:
            fail("FLOW09_PARTIAL_PATCH_ONLY", f"PatchItem must only write item/BuiltAgeBand/Value (got {item_keys})")
        rp = patch_action["inputs"].get("retryPolicy", {})
        if rp.get("type") != "exponential" or not (1 <= int(rp.get("count", 0)) <= 3):
            fail("FLOW09_RETRY_POLICY", f"PatchItem must set bounded exponential retryPolicy (got {rp})")

    scope_str = json.dumps(actions.get("Scope_Main", {}), ensure_ascii=False)
    for token in ("body('Get_Property_Latest')?['Modified']", "triggerOutputs()?['body/Modified']", "parameters('dryRun')"):
        if token not in scope_str:
            fail("FLOW09_SCOPE_GUARD_MISSING", f"Scope_Main missing required guard: {token}")

    for path, expr in _collect_wdl_expressions(defn):
        err = check_wdl_expression(expr)
        if err:
            fail("FLOW09_WDL_SYNTAX", f"{path}: {err}")

    return violations


def verify_flow10(flow: Mapping[str, Any], ssot_choices: Tuple[str, ...]) -> List[Dict[str, str]]:
    """Statically verify flow10_property_built_age_band_annual_sweep.json safety invariants."""
    violations: List[Dict[str, str]] = []

    def fail(code: str, msg: str) -> None:
        violations.append({"code": code, "message": msg})

    serialized = json.dumps(flow, ensure_ascii=False)
    for forbidden in ("<placeholder>", "PostItem", "DeleteItem", "addMonths(", *FORBIDDEN_RETIRED_LABELS):
        if forbidden in serialized:
            fail("FLOW10_FORBIDDEN_TOKEN", f"forbidden token found in flow10: {forbidden}")
    if "production" in serialized.lower():
        fail("FLOW10_PRODUCTION_REF", "production reference found in flow10")

    defn = flow["properties"]["definition"]
    params = defn.get("parameters", {})
    if params.get("dryRun", {}).get("defaultValue") is not True:
        fail("FLOW10_DRYRUN_DEFAULT", "flow10 parameter dryRun must default to true")
    if params.get("allowLegacyValueMigration", {}).get("defaultValue") is not False:
        fail("FLOW10_LEGACY_DEFAULT", "flow10 parameter allowLegacyValueMigration must default to false")
    cap = params.get("maxUpdatesPerRun", {}).get("defaultValue")
    if not isinstance(cap, int) or isinstance(cap, bool) or not (1 <= cap <= 100):
        fail("FLOW10_CIRCUIT_BREAKER_CAP", f"flow10 maxUpdatesPerRun must default to 1..100 (got {cap})")

    trigger = defn["triggers"].get("Recurrence_Annual_BuiltAgeBand_Sweep")
    if not trigger or trigger.get("type") != "Recurrence":
        fail("FLOW10_TRIGGER", "flow10 must use Recurrence trigger")
    elif trigger.get("recurrence", {}).get("timeZone") != "Tokyo Standard Time":
        fail("FLOW10_TIMEZONE", "flow10 trigger must use Tokyo Standard Time")

    actions = defn.get("actions", {})
    scope = actions.get("Scope_Main", {}).get("actions", {})
    get_items_list = _find_actions_by_operation(actions, "GetItems")
    if len(get_items_list) != 1:
        fail("FLOW10_GETITEMS", f"flow10 must have 1 GetItems query (found {len(get_items_list)})")
    else:
        gparams = get_items_list[0][1]["inputs"]["parameters"]
        if gparams.get("dataset") != SANDBOX_SITE or gparams.get("table") != PROPERTIES_LIST_GUID:
            fail("FLOW10_GETITEMS_TARGET", "flow10 GetItems must target sandbox Properties list")
        if gparams.get("$filter") != "CompletionDate ne null":
            fail("FLOW10_GETITEMS_FILTER", "flow10 GetItems must filter CompletionDate ne null")

    loop = scope.get("Apply_to_each_Property", {})
    if loop.get("runtimeConfiguration", {}).get("concurrency", {}).get("repetitions") != 1:
        fail("FLOW10_LOOP_CONCURRENCY", "flow10 Apply_to_each_Property must have concurrency.repetitions == 1")

    patches = _find_actions_by_operation(actions, "PatchItem")
    if len(patches) != 1:
        fail("FLOW10_PATCH_COUNT", f"flow10 must have exactly 1 PatchItem (found {len(patches)})")
    else:
        patch_params = patches[0][1]["inputs"]["parameters"]
        item_keys = sorted(k for k in patch_params if k.startswith("item/"))
        if item_keys != ["item/BuiltAgeBand/Value"]:
            fail("FLOW10_PARTIAL_PATCH_ONLY", f"flow10 PatchItem must only write item/BuiltAgeBand/Value (got {item_keys})")

    rereads = _find_actions_by_operation(actions, "GetItem")
    if len(rereads) != 1:
        fail("FLOW10_REREAD_MISSING", f"flow10 must re-read latest item with 1 GetItem before PatchItem (found {len(rereads)})")

    for choice in ssot_choices:
        if choice not in serialized:
            fail("FLOW10_SSOT_CHOICE_MISSING", f"SSOT choice {choice} missing from flow10")

    for path, expr in _collect_wdl_expressions(defn):
        err = check_wdl_expression(expr)
        if err:
            fail("FLOW10_WDL_SYNTAX", f"{path}: {err}")

    return violations


def verify_binding(binding: Mapping[str, Any], ssot_choices: Tuple[str, ...]) -> List[Dict[str, str]]:
    """Statically verify built_age_band_sandbox.binding.json."""
    violations: List[Dict[str, str]] = []

    def fail(code: str, msg: str) -> None:
        violations.append({"code": code, "message": msg})

    env = binding.get("environment", {})
    if env.get("kind") != "sandbox-only" or env.get("sharePointSite") != SANDBOX_SITE:
        fail("BINDING_ENV", "binding must target sandbox-only site")
    if env.get("productionAllowed") is not False or env.get("realCustomerDataAllowed") is not False:
        fail("BINDING_SAFETY_FLAGS", "productionAllowed and realCustomerDataAllowed must be false")
    if binding.get("lists", {}).get("Properties") != PROPERTIES_LIST_GUID:
        fail("BINDING_LIST_GUID", "binding Properties GUID mismatch")

    legacy_names = {f.get("displayName") for f in binding.get("legacyTenantFlowsToDisableFirst", [])}
    expected_legacy = {"物件 築年帯自動振り分け", "物件_築年帯自動設定", "物件 築年帯年次更新"}
    if legacy_names != expected_legacy:
        fail("BINDING_LEGACY_FLOWS", f"expected legacy flows {sorted(expected_legacy)}, got {sorted(legacy_names)}")

    for f in binding.get("flows", []):
        if f.get("initialState") != "Off":
            fail("BINDING_INITIAL_STATE", f"{f.get('file')} must have initialState=Off")
        if f.get("defaultDryRun") is not True:
            fail("BINDING_DRYRUN", f"{f.get('file')} must have defaultDryRun=true")
        if f.get("defaultAllowLegacyValueMigration") is not False:
            fail("BINDING_LEGACY_OPTIN", f"{f.get('file')} must have defaultAllowLegacyValueMigration=false")

    ssot_block = binding.get("schemaSsot", {})
    combined = tuple(ssot_block.get("autoDerivedChoices", ())) + tuple(ssot_block.get("protectedChoices", ()))
    if combined != ssot_choices:
        fail("BINDING_SSOT_MISMATCH", f"binding choices {combined} != lists.json {ssot_choices}")

    return violations


def verify_artifacts(root: Path = ROOT) -> List[Dict[str, str]]:
    """Run all static checks across lists.json, flow09, flow10, binding, and runbook."""
    violations: List[Dict[str, str]] = []
    ssot_choices = load_ssot_built_age_band_choices(root / "provisioning" / "schema" / "lists.json")
    if ssot_choices != SSOT_ALL_BANDS:
        violations.append({
            "code": "SSOT_DRIFT",
            "message": f"lists.json Properties.BuiltAgeBand {ssot_choices} != expected {SSOT_ALL_BANDS}",
        })

    flow09 = json.loads((root / "docs" / "notifications" / "flows" / "flow09_property_built_age_band_sync.json").read_text(encoding="utf-8"))
    flow10 = json.loads((root / "docs" / "notifications" / "flows" / "flow10_property_built_age_band_annual_sweep.json").read_text(encoding="utf-8"))
    binding = json.loads((root / "docs" / "notifications" / "flows" / "built_age_band_sandbox.binding.json").read_text(encoding="utf-8"))
    runbook_path = root / "docs" / "flows" / "built_age_band_flow_remediation_runbook.md"

    violations.extend(verify_flow09(flow09, ssot_choices))
    violations.extend(verify_flow10(flow10, ssot_choices))
    violations.extend(verify_binding(binding, ssot_choices))

    if not runbook_path.is_file():
        violations.append({"code": "RUNBOOK_MISSING", "message": f"missing {runbook_path}"})
    else:
        rb = runbook_path.read_text(encoding="utf-8")
        for token in (
            "物件 築年帯自動振り分け",
            "物件_築年帯自動設定",
            "物件 築年帯年次更新",
            "2027-01-01",
            "Phase 0",
            "B1",
            "B2",
            "B3",
            "B4",
            "B5",
            "未実施",
            "要望なし",
            "lists.json",
            "実機変更",
        ):
            if token not in rb:
                violations.append({"code": "RUNBOOK_MISSING_TOKEN", "message": f"runbook missing required section/token: {token}"})

    return violations


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    violations = verify_artifacts(args.root)
    if args.json:
        sys.stdout.write(json.dumps({"status": "ok" if not violations else "failed", "violations": violations}, ensure_ascii=False, indent=2) + "\n")
    elif not violations:
        sys.stdout.write("OK: BuiltAgeBand flow09/flow10/binding/runbook checks passed.\n")
    else:
        for v in violations:
            sys.stdout.write(f"FAIL [{v['code']}]: {v['message']}\n")
    return 0 if not violations else 1


if __name__ == "__main__":
    raise SystemExit(main())
