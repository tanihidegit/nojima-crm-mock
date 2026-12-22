"""Static verifier for Power Apps scrPropertyDetail equipment manufacturer vs supplier separation.

Checks an unpacked Canvas App `Src/scrPropertyDetail.pa.yaml` file against the
owner-confirmed rule:
  - Manufacturer (`メーカー` / `Manufacturer`) = product manufacturer (e.g. タカラスタンダード, TOTO, LIXIL)
  - Supplier (`仕入先` / SharePoint `Vendor` Lookup displayed as `メーカーマスタ` + `VendorCode`) = sales/supply vendor (e.g. アリタ, ヤマイチ)

Stdlib only. Safe to run in CI and offline verification.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple


REQUIRED_MANUFACTURERS = (
    "LIXIL",
    "TOTO",
    "パナソニック",
    "タカラスタンダード",
)

FORBIDDEN_MIXED_STRINGS = (
    ("FORBIDDEN_LABEL_SHIIRE_MASTER_SLASH", "仕入先/マスタ"),
    ("FORBIDDEN_LABEL_SHIIRE_MAKER_MASTER", "仕入先・メーカーマスタ"),
    ("FORBIDDEN_PLACEHOLDER_SHIIRE_MASTER", "仕入先・マスタ未選択"),
)


def extract_control_blocks(yaml_text: str) -> Dict[str, str]:
    """Extract top-level Screen OnVisible and named child control blocks from Power Apps YAML."""
    blocks: Dict[str, str] = {}
    lines = yaml_text.splitlines()

    # Screen-level properties (before Children:)
    screen_props: List[str] = []
    for line in lines:
        if re.match(r"^    Children:\s*$", line):
            break
        screen_props.append(line)
    blocks["__SCREEN__"] = "\n".join(screen_props)

    # Control blocks: `- <ControlName>:` at any indentation level
    ctrl_starts: List[Tuple[int, int, str]] = []
    ctrl_re = re.compile(r"^(\s*)- ([A-Za-z_][A-Za-z0-9_]*):\s*$")
    for idx, line in enumerate(lines):
        m = ctrl_re.match(line)
        if m:
            ctrl_starts.append((idx, len(m.group(1)), m.group(2)))

    for pos, (start_idx, indent, name) in enumerate(ctrl_starts):
        end_idx = len(lines)
        for next_idx, next_indent, _ in ctrl_starts[pos + 1 :]:
            if next_indent <= indent:
                end_idx = next_idx
                break
        blocks[name] = "\n".join(lines[start_idx:end_idx])

    return blocks


def check_scr_property_detail(yaml_text: str) -> List[Dict[str, str]]:
    """Return a list of violation dicts ({code, control, message}). Empty list means PASS."""
    violations: List[Dict[str, str]] = []

    def fail(code: str, control: str, message: str) -> None:
        violations.append({"code": code, "control": control, "message": message})

    blocks = extract_control_blocks(yaml_text)

    # 1. No forbidden mixed labels anywhere in scrPropertyDetail
    for code, token in FORBIDDEN_MIXED_STRINGS:
        if token in yaml_text:
            fail(code, "scrPropertyDetail", f"Confusing mixed label/placeholder found: {token}")

    # 2. Screen OnVisible: colMakerOptions must NOT ingest raw ThisRecord.メーカー from 設備メーカー仕様
    screen_block = blocks.get("__SCREEN__", "")
    if "ClearCollect(colMakerOptions" not in screen_block:
        fail("MISSING_MAKER_OPTIONS", "__SCREEN__", "OnVisible must initialize colMakerOptions")
    else:
        maker_section_match = re.search(
            r"ClearCollect\(colMakerOptions.*?(?:Collect\(colMakerOptions,\s*\{\s*Value:\s*\"その他（手入力）\"\s*\}\))",
            screen_block,
            re.DOTALL,
        )
        if not maker_section_match:
            fail(
                "MAKER_OPTIONS_INCOMPLETE",
                "__SCREEN__",
                "colMakerOptions must include 'その他（手入力）' option",
            )
        else:
            maker_section = maker_section_match.group(0)
            if "Filter(設備メーカー仕様" in maker_section or "ThisRecord.メーカー" in maker_section:
                fail(
                    "MAKER_OPTIONS_POLLUTED_FROM_RECORDS",
                    "__SCREEN__",
                    "colMakerOptions must not auto-ingest arbitrary ThisRecord.メーカー values from 設備メーカー仕様 (causes supplier names like アリタ to pollute manufacturer choices)",
                )
            for req in REQUIRED_MANUFACTURERS:
                if f'"{req}"' not in maker_section:
                    fail(
                        "MAKER_OPTIONS_MISSING_STANDARD",
                        "__SCREEN__",
                        f"colMakerOptions is missing standard manufacturer: {req}",
                    )

    if "（仕入先未選択）" not in screen_block:
        fail(
            "MISSING_SUPPLIER_PLACEHOLDER_ONVISIBLE",
            "__SCREEN__",
            "OnVisible colEquipVendorOptions must use '（仕入先未選択）' placeholder",
        )

    # 3. Form labels & hints
    lbl_maker = blocks.get("lblEquipMaker", "")
    if "製造元" not in lbl_maker:
        fail(
            "MAKER_LABEL_NOT_EXPLICIT",
            "lblEquipMaker",
            "lblEquipMaker must explicitly state 製造元 to distinguish from 仕入先",
        )

    lbl_vendor = blocks.get("lblEquipVendor", "")
    if "仕入先" not in lbl_vendor:
        fail("SUPPLIER_LABEL_MISSING", "lblEquipVendor", "lblEquipVendor must clearly label 仕入先")
    if "メーカーマスタ" in lbl_vendor:
        fail(
            "SUPPLIER_LABEL_CONTAINS_MAKER_MASTER",
            "lblEquipVendor",
            "lblEquipVendor must not include confusing 'メーカーマスタ'",
        )

    # 4. List card labels
    lbl_maker_line = blocks.get("lblEquipMakerLine", "")
    if "メーカー" not in lbl_maker_line:
        fail("CARD_MAKER_LINE_MISSING", "lblEquipMakerLine", "lblEquipMakerLine must display メーカー")

    lbl_vendor_line = blocks.get("lblEquipVendorLine", "")
    if '"仕入先: "' not in lbl_vendor_line:
        fail(
            "CARD_SUPPLIER_LINE_LABEL",
            "lblEquipVendorLine",
            "lblEquipVendorLine must display '仕入先: ' clearly",
        )

    # 5. Add & Edit modal initializers use consistent placeholder
    for ctrl in ("btnAddEquip", "btnEditEquip"):
        blk = blocks.get(ctrl, "")
        if "（仕入先未選択）" not in blk:
            fail(
                "INCONSISTENT_SUPPLIER_PLACEHOLDER",
                ctrl,
                f"{ctrl} must use '（仕入先未選択）' consistently with colEquipVendorOptions",
            )

    # 6. Save preview shows BOTH manufacturer and supplier
    lbl_preview = blocks.get("lblEquipPreview", "")
    if "メーカー" not in lbl_preview:
        fail("PREVIEW_MISSING_MAKER", "lblEquipPreview", "lblEquipPreview must show メーカー")
    if "仕入先" not in lbl_preview or "ddEquipVendor.Selected" not in lbl_preview:
        fail(
            "PREVIEW_MISSING_SUPPLIER",
            "lblEquipPreview",
            "lblEquipPreview must display the selected 仕入先 (ddEquipVendor.Selected)",
        )

    # 7. Save button guards against entering a supplier name in Manufacturer and patches both cleanly
    btn_save = blocks.get("btnEquipSave", "")
    if "Patch(" not in btn_save or "設備メーカー仕様" not in btn_save:
        fail("SAVE_PATCH_MISSING", "btnEquipSave", "btnEquipSave must Patch 設備メーカー仕様")
    if "メーカーマスタ:" not in btn_save or "'業者ID(文字列)':" not in btn_save:
        fail(
            "SAVE_SUPPLIER_FIELDS_MISSING",
            "btnEquipSave",
            "btnEquipSave must patch both メーカーマスタ (Vendor lookup) and '業者ID(文字列)' (VendorCode)",
        )
    if "仕入先" not in btn_save or "colActiveVendors" not in btn_save:
        fail(
            "SAVE_MISSING_SUPPLIER_IN_MAKER_GUARD",
            "btnEquipSave",
            "btnEquipSave must guard against saving a supplier/vendor name from colActiveVendors into メーカー",
        )

    return violations


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("yaml_path", type=Path, help="Path to unpacked Src/scrPropertyDetail.pa.yaml")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args(argv)

    text = args.yaml_path.read_text(encoding="utf-8")
    violations = check_scr_property_detail(text)
    result = {
        "status": "ok" if not violations else "failed",
        "path": str(args.yaml_path),
        "violation_count": len(violations),
        "violations": violations,
    }
    if args.json:
        sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    else:
        if not violations:
            sys.stdout.write("OK: scrPropertyDetail equipment manufacturer/supplier separation checks passed.\n")
        else:
            for v in violations:
                sys.stdout.write(f"FAIL [{v['code']}] ({v['control']}): {v['message']}\n")
    return 0 if not violations else 1


if __name__ == "__main__":
    raise SystemExit(main())
