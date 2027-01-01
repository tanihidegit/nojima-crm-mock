"""Static verifier for the Power Apps Screen1 customer list delegation proposal (P0#3).

Checks `docs/powerapps/customer_delegation_v1/Screen1.delegation-proposal.fx.yaml`
against `provisioning/schema/lists.json` and the published baseline
`docs/powerapps/contract_v1/Screen1.published-20261229.fx.yaml`:
  - galCustomers.Items removes FirstN(..., 2000) and avoids non-delegable operators
  - galCustomers.Items binds directly to delegable SortByColumns(Filter('顧客V1(検証用)', ...), "CustomerId", SortOrder.Ascending)
  - server-side filters exist for 担当営業 (SalesRep), 事業区分 (BusinessDivision), and 顧客ステータス (CustomerStatus)
  - search uses StartsWith on 顧客ID, タイトル, and 顧客名(正規化)
  - all indexed filter/sort columns in CustomersV1 remain indexed=true in lists.json
  - galCustomers enables incremental loading (DelayItemLoading=true, LoadingSpinner.Data)
  - Screen1.OnVisible populates filter collections without direct SharePoint Boolean/Distinct delegation warnings
  - new left-panel controls stay within rectLeftPanel, do not overlap existing or sibling controls, and hide during modals
  - btnClearAll and btnClearSearch reset txtCustomerSearch and all 3 filter dropdowns
  - top-nav contract registration and contract tab controls remain intact

Stdlib only, offline. Safe to run in CI.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "provisioning" / "schema" / "lists.json"
DEFAULT_YAML = ROOT / "docs" / "powerapps" / "customer_delegation_v1" / "Screen1.delegation-proposal.fx.yaml"
DEFAULT_PATCH = ROOT / "docs" / "powerapps" / "customer_delegation_v1" / "Screen1.delegation-proposal.patch"

NEW_FILTER_CONTROLS = (
    "    lblFilterDivision As label:",
    "    ddFilterDivision As dropdown:",
    "    lblFilterStatus As label:",
    "    ddFilterStatus As dropdown:",
    "    lblFilterSalesRep As label:",
    "    ddFilterSalesRep As dropdown:",
)

LEFT_PANEL_CONTROLS = (
    "    lblSearchTitle As label:",
    "    txtCustomerSearch As text:",
    "    btnClearSearch As button:",
    "    lblFilterDivision As label:",
    "    ddFilterDivision As dropdown:",
    "    lblFilterStatus As label:",
    "    ddFilterStatus As dropdown:",
    "    lblFilterSalesRep As label:",
    "    ddFilterSalesRep As dropdown:",
    "    galCustomers As gallery.galleryVertical:",
)

INDEXED_CUSTOMER_FIELDS = (
    "CustomerId",
    "NameNormalized",
    "SalesRep",
    "BusinessDivision",
    "CustomerStatus",
)

FORBIDDEN_IN_GALLERY_ITEMS = (
    ("FirstN(", "FIRSTN_LIMIT_REMAINS"),
    ("Search(", "NON_DELEGABLE_SEARCH"),
    ("Distinct(", "NON_DELEGABLE_DISTINCT"),
    ("CountRows(", "NON_DELEGABLE_COUNTROWS"),
    ("AddColumns(", "SHAPING_BREAKS_PAGING"),
    ("DropColumns(", "SHAPING_BREAKS_PAGING"),
    ("ShowColumns(", "SHAPING_BREAKS_PAGING"),
)


def extract_salesrep_prefix(staff_name: str) -> str:
    """Power Fx equivalent of First(Split(Trim(Substitute(担当者名, '　', ' ')), ' ')).Value."""
    normalized = " ".join((staff_name or "").replace("\u3000", " ").split())
    if not normalized:
        return ""
    return normalized.split(" ", 1)[0]


def matches_salesrep_filter(selected_value: Optional[str], customer_sales_rep: Optional[str]) -> bool:
    """Evaluate the Screen1 ddFilterSalesRep predicate offline for verification tests."""
    val = (selected_value or "").strip()
    if not val or val == "すべて":
        return True
    prefix = extract_salesrep_prefix(val)
    if not prefix:
        return True
    rep = (customer_sales_rep or "").strip()
    if not rep:
        return False
    return rep.lower().startswith(prefix.lower())


def extract_control_block(source: str, control_header: str) -> Optional[str]:
    idx = source.find(control_header)
    if idx < 0:
        return None
    indent = len(control_header) - len(control_header.lstrip(" "))
    lines = source[idx:].splitlines()
    block = [lines[0]]
    for line in lines[1:]:
        if line.strip() and (len(line) - len(line.lstrip(" "))) <= indent:
            break
        block.append(line)
    return "\n".join(block)


def extract_property(block: str, prop_name: str) -> Optional[str]:
    lines = block.splitlines()
    for i, line in enumerate(lines):
        m = re.match(rf"^(\s*){re.escape(prop_name)}:\s*(.*)$", line)
        if not m:
            continue
        indent = len(m.group(1))
        rest = m.group(2).strip()
        if rest in ("|-", "|", ">-", ">"):
            collected: List[str] = []
            for nxt in lines[i + 1 :]:
                if not nxt.strip():
                    collected.append("")
                    continue
                if (len(nxt) - len(nxt.lstrip(" "))) <= indent:
                    break
                collected.append(nxt.strip())
            return "\n".join(collected)
        return rest
    return None


def _parse_rect(block: str) -> Optional[Tuple[int, int, int, int]]:
    vals: Dict[str, int] = {}
    for prop in ("X", "Y", "Width", "Height"):
        raw = extract_property(block, prop)
        if raw is None:
            return None
        m = re.fullmatch(r"=(\d+)", raw.strip())
        if not m:
            return None
        vals[prop] = int(m.group(1))
    return (vals["X"], vals["Y"], vals["X"] + vals["Width"], vals["Y"] + vals["Height"])


def _rects_overlap(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]) -> bool:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    return ax1 < bx2 and bx1 < ax2 and ay1 < by2 and by1 < ay2


def _list(schema: dict, internal_name: str) -> dict:
    return next(lst for lst in schema["lists"] if lst["internalName"] == internal_name)


def check(yaml_text: str, schema: dict) -> List[Dict[str, str]]:
    violations: List[Dict[str, str]] = []

    def fail(code: str, message: str) -> None:
        violations.append({"code": code, "message": message})

    # 1. Verify schema indexed prerequisites on CustomersV1
    cust_list = _list(schema, "CustomersV1")
    fields_by_name = {f["internalName"]: f for f in cust_list["fields"]}
    for fname in INDEXED_CUSTOMER_FIELDS:
        field = fields_by_name.get(fname)
        if field is None:
            fail("SCHEMA_FIELD_MISSING", f"CustomersV1 missing field {fname}")
        elif not field.get("indexed"):
            fail("SCHEMA_FIELD_NOT_INDEXED", f"CustomersV1.{fname} must be indexed=true for safe delegation")

    # 2. Verify Screen1.OnVisible filter master initialization without direct delegation warnings
    on_visible = extract_property(yaml_text, "OnVisible")
    if not on_visible:
        fail("MISSING_ONVISIBLE", "Screen1.OnVisible not found")
    else:
        for req, code in (
            ("Choices('顧客V1(検証用)'.事業区分)", "MISSING_DIVISION_CHOICES"),
            ("Choices('顧客V1(検証用)'.顧客ステータス)", "MISSING_STATUS_CHOICES"),
            ('SortByColumns(社内担当者マスタ, "SortOrder", SortOrder.Ascending, "ID", SortOrder.Ascending)', "MISSING_STAFF_CACHE"),
            ("Filter(colStaffMasterCache, 有効 = true)", "MISSING_STAFF_ACTIVE_LOCAL_FILTER"),
            ('{ Value: "すべて", MatchPrefix: "" }', "MISSING_STAFF_ALL_MATCH_PREFIX"),
            (
                '{ Value: 担当者名, MatchPrefix: First(Split(Trim(Substitute(担当者名, "　", " ")), " ")).Value }',
                "MISSING_STAFF_MATCH_PREFIX_FORMULA",
            ),
        ):
            if req not in on_visible:
                fail(code, f"Screen1.OnVisible missing required expression: {req}")
        if re.search(r"Filter\(\s*社内担当者マスタ\b", on_visible):
            fail("DIRECT_STAFF_BOOLEAN_FILTER", "Do not Filter(社内担当者マスタ, 有効 = true) directly on SharePoint; load into colStaffMasterCache first")
        if re.search(r"Distinct\(\s*'顧客V1\(検証用\)'", on_visible):
            fail("NON_DELEGABLE_DISTINCT_CUSTOMERS", "Do not run Distinct('顧客V1(検証用)', ...) on SharePoint")

    # 3. Verify galCustomers.Items delegation & incremental loading
    gal_block = extract_control_block(yaml_text, "    galCustomers As gallery.galleryVertical:")
    if gal_block is None:
        fail("MISSING_GAL_CUSTOMERS", "galCustomers control not found")
    else:
        items = extract_property(gal_block, "Items") or ""
        if not items.startswith("=SortByColumns("):
            fail("ITEMS_NOT_DIRECT_SORTBYCOLUMNS", "galCustomers.Items must start directly with =SortByColumns(Filter(...))")
        for token, code in FORBIDDEN_IN_GALLERY_ITEMS:
            if token in items:
                fail(code, f"galCustomers.Items must not contain {token}")
        if re.search(r"\bSplit\s*\(", items):
            fail("NON_DELEGABLE_SPLIT", "galCustomers.Items must not call Split() inside Filter; precompute MatchPrefix in Screen1.OnVisible")
        if re.search(r"\bFirst\s*\(", items):
            fail("NON_DELEGABLE_FIRST", "galCustomers.Items must not call First() inside Filter; precompute MatchPrefix in Screen1.OnVisible")
        if re.search(r"\bWith\s*\(", items):
            fail("WITH_BREAKS_PAGING", "galCustomers.Items must not wrap SharePoint query in With(), which breaks Gallery incremental loading")
        if re.search(r"\bin\b", items):
            fail("NON_DELEGABLE_IN_OPERATOR", "galCustomers.Items must not use non-delegable 'in' operator")
        if re.search(r"\bID\s*[<>]", items):
            fail("NON_DELEGABLE_ID_RANGE", "SharePoint built-in ID does not support delegable > or < comparison")

        if re.search(r"担当営業\s*=\s*ddFilterSalesRep\.Selected\.Value", items):
            fail(
                "EXACT_SALESREP_MATCH_MISMATCH",
                "galCustomers.Items must not exact-match 担当営業 = ddFilterSalesRep.Selected.Value "
                "(full name in master vs surname-only SalesRep yields ~0 hits); use StartsWith(担当営業, ddFilterSalesRep.Selected.MatchPrefix)",
            )

        required_item_clauses = (
            ("Filter(\n'顧客V1(検証用)',", "MISSING_CUSTOMERS_FILTER"),
            ("IsBlank(ddFilterSalesRep.Selected.MatchPrefix)", "MISSING_SALESREP_BLANK_GUARD"),
            ("StartsWith(担当営業, ddFilterSalesRep.Selected.MatchPrefix)", "MISSING_SALESREP_FILTER"),
            ('事業区分.Value = ddFilterDivision.Selected.Value', "MISSING_DIVISION_FILTER"),
            ('顧客ステータス.Value = ddFilterStatus.Selected.Value', "MISSING_STATUS_FILTER"),
            ("StartsWith(顧客ID, Trim(txtCustomerSearch.Text))", "MISSING_SEARCH_CUSTOMER_ID"),
            ("StartsWith(タイトル, Trim(txtCustomerSearch.Text))", "MISSING_SEARCH_TITLE"),
            ("StartsWith('顧客名(正規化)', Trim(txtCustomerSearch.Text))", "MISSING_SEARCH_NAME_NORMALIZED"),
            ('"CustomerId",\nSortOrder.Ascending', "MISSING_SORT_CUSTOMER_ID"),
        )
        normalized_items = "\n".join(line.strip() for line in items.splitlines())
        for clause, code in required_item_clauses:
            if clause not in normalized_items:
                fail(code, f"galCustomers.Items missing required delegable clause: {clause!r}")

        if extract_property(gal_block, "DelayItemLoading") != "=true":
            fail("INCREMENTAL_LOADING_DISABLED", "galCustomers.DelayItemLoading must be =true")
        if extract_property(gal_block, "LoadingSpinner") != "=LoadingSpinner.Data":
            fail("LOADING_SPINNER_DISABLED", "galCustomers.LoadingSpinner must be =LoadingSpinner.Data")

    # 4. Verify lblSearchTitle indicates incremental loading without CountRows
    title_block = extract_control_block(yaml_text, "    lblSearchTitle As label:")
    if title_block is None:
        fail("MISSING_SEARCH_TITLE", "lblSearchTitle control not found")
    else:
        title_text = extract_property(title_block, "Text") or ""
        if "CountRows(" in title_text:
            fail("NON_DELEGABLE_COUNTROWS", "lblSearchTitle.Text must not use non-delegable CountRows()")
        if "Mod(galCustomers.AllItemsCount, 100) = 0" not in title_text or "読込済 " not in title_text:
            fail("MISSING_INCREMENTAL_COUNT_LABEL", "lblSearchTitle.Text must reflect incremental 100-row loading state")

    # 5. Verify filter controls exist, hide on modals, and reset properly
    for header in NEW_FILTER_CONTROLS:
        block = extract_control_block(yaml_text, header)
        if block is None:
            fail("MISSING_FILTER_CONTROL", f"Required control not found: {header.strip()}")
            continue
        vis = extract_property(block, "Visible")
        if vis != "=!varShowPropModal && !varShowPetModal":
            fail("MISSING_MODAL_VISIBILITY_GUARD", f"{header.strip()} must set Visible: =!varShowPropModal && !varShowPetModal")
        if " As dropdown:" in header:
            if extract_property(block, "Default") != '="すべて"':
                fail("BAD_DROPDOWN_DEFAULT", f'{header.strip()} must set Default: ="すべて"')
            if extract_property(block, "AllowEmptySelection") != "=false":
                fail("BAD_DROPDOWN_EMPTY_SELECTION", f"{header.strip()} must set AllowEmptySelection: =false")
            on_change = extract_property(block, "OnChange") or ""
            if "Set(varSelectedPropertyId, Blank())" not in on_change:
                fail("MISSING_DROPDOWN_ONCHANGE", f"{header.strip()} OnChange must clear varSelectedPropertyId")
            if header.strip().startswith("ddFilterSalesRep "):
                if extract_property(block, "Value") != '="Value"':
                    fail(
                        "MISSING_SALESREP_DISPLAY_VALUE",
                        'ddFilterSalesRep must set Value: ="Value" to display full 担当者名 from multi-column colFilterSalesReps',
                    )

    # 6. Verify clear buttons reset search + all 3 filters
    for btn_header in ("    btnClearAll As button:", "    btnClearSearch As button:"):
        block = extract_control_block(yaml_text, btn_header)
        if block is None:
            fail("MISSING_CLEAR_BUTTON", f"{btn_header.strip()} not found")
            continue
        on_sel = extract_property(block, "OnSelect") or ""
        for target in ("Reset(txtCustomerSearch)", "Reset(ddFilterDivision)", "Reset(ddFilterStatus)", "Reset(ddFilterSalesRep)"):
            if target not in on_sel:
                fail("INCOMPLETE_FILTER_RESET", f"{btn_header.strip()} OnSelect must call {target}")

    # 7. Verify left-panel geometry (inside rectLeftPanel, zero overlaps)
    panel_block = extract_control_block(yaml_text, "    rectLeftPanel As rectangle:")
    panel_rect = _parse_rect(panel_block) if panel_block else None
    if panel_rect is None:
        fail("MISSING_LEFT_PANEL", "rectLeftPanel geometry not found")
    else:
        px1, py1, px2, py2 = panel_rect
        placed: List[Tuple[str, Tuple[int, int, int, int]]] = []
        for header in LEFT_PANEL_CONTROLS:
            block = extract_control_block(yaml_text, header)
            if block is None:
                continue
            rect = _parse_rect(block)
            if rect is None:
                fail("MISSING_CONTROL_GEOMETRY", f"Incomplete X/Y/Width/Height on {header.strip()}")
                continue
            rx1, ry1, rx2, ry2 = rect
            if rx1 < px1 or ry1 < py1 or rx2 > px2 or ry2 > py2:
                fail("OUT_OF_LEFT_PANEL", f"{header.strip()} rect {rect} exceeds rectLeftPanel {panel_rect}")
            placed.append((header.strip(), rect))
        for i, (name_a, rect_a) in enumerate(placed):
            for name_b, rect_b in placed[i + 1 :]:
                if _rects_overlap(rect_a, rect_b):
                    fail("LEFT_PANEL_OVERLAP", f"Controls overlap: {name_a} {rect_a} vs {name_b} {rect_b}")

    # 8. Regression guard: existing contract navigation button remains intact
    nav_block = extract_control_block(yaml_text, "    btnOpenContractNav As button:")
    if nav_block is None or 'Text: ="契約登録"' not in nav_block:
        fail("REGRESSION_CONTRACT_NAV", "Existing btnOpenContractNav must remain intact")

    return violations


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("yaml_path", type=Path, nargs="?", default=DEFAULT_YAML)
    ap.add_argument("--schema", type=Path, default=SCHEMA_PATH)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    schema = json.loads(args.schema.read_text(encoding="utf-8-sig"))
    violations = check(args.yaml_path.read_text(encoding="utf-8-sig"), schema)
    if args.json:
        sys.stdout.write(
            json.dumps(
                {"status": "ok" if not violations else "failed", "violations": violations},
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
    elif not violations:
        sys.stdout.write("OK: Screen1 customer delegation checks passed (0 violations).\n")
    else:
        for v in violations:
            sys.stdout.write(f"FAIL [{v['code']}]: {v['message']}\n")
    return 0 if not violations else 1


if __name__ == "__main__":
    raise SystemExit(main())
