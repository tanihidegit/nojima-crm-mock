"""Static verifier for the Power Apps scrPropertyDetail inspection / after-service read-only tab.

Checks `docs/powerapps/scrPropertyDetail_inspection_tab.pa.yaml` (or an unpacked
`Src/scrPropertyDetail.pa.yaml` that contains the same controls) against
`provisioning/schema/lists.json`:
  - the 8 inspection types shown in the app equal the PropertyInspection.InspectionType choices
  - every SharePoint column display name used in Power Fx exists in 点検記録 / アフター管理
  - the tab is read-only (no Patch / SubmitForm / Remove / UpdateIf / Collect into the data sources)
  - the required controls exist

Stdlib only, offline. Safe to run in CI.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "provisioning" / "schema" / "lists.json"
DEFAULT_YAML = ROOT / "docs" / "powerapps" / "scrPropertyDetail_inspection_tab.pa.yaml"

REQUIRED_CONTROLS = (
    "btnTabInspection", "lblInspSummary", "galPropInspection", "lblInspType", "lblInspStatus",
    "lblInspDates", "galPropAfter", "lblAfterTitle", "lblAfterSummary", "lblAfterResult", "lblInspEmpty",
)
WRITE_FUNCS = ("Patch(", "SubmitForm(", "Remove(", "RemoveIf(", "UpdateIf(", "Update(")
DATA_SOURCES = {"点検記録": "PropertyInspection", "アフター管理": "AfterService"}
# colPropInspections / colPropAfter から参照する列（表示名）。
INSPECTION_COLUMNS = ("物件ID(文字列)", "点検種別", "実施状況", "予定日", "実施日", "点検担当", "点検結果メモ")
AFTER_COLUMNS = ("物件ID(文字列)", "受付日", "種別", "対応状況", "対応要約", "対応予定日", "完了日", "対応結果メモ")


def _list(schema: dict, name: str) -> dict:
    return next(x for x in schema["lists"] if x["internalName"] == name)


def _display_names(lst: dict) -> set:
    return {f["displayName"] for f in lst["fields"]} | {"タイトル"}


def check(yaml_text: str, schema: dict) -> List[Dict[str, str]]:
    violations: List[Dict[str, str]] = []

    def fail(code: str, message: str) -> None:
        violations.append({"code": code, "message": message})

    # 1. required controls
    for ctrl in REQUIRED_CONTROLS:
        if not re.search(r"^\s*- %s:\s*$" % re.escape(ctrl), yaml_text, re.M):
            fail("MISSING_CONTROL", f"control {ctrl} not found")

    # 2. read-only
    for fn in WRITE_FUNCS:
        if fn in yaml_text:
            fail("NOT_READ_ONLY", f"write function {fn} must not appear in the read-only inspection tab")
    for ds in DATA_SOURCES:
        if re.search(r"Collect\(\s*%s\b" % re.escape(ds), yaml_text):
            fail("NOT_READ_ONLY", f"Collect into data source {ds} is forbidden")

    # 3. data sources and filter by property
    for ds, coll in (("点検記録", "colPropInspections"), ("アフター管理", "colPropAfter")):
        m = re.search(r"ClearCollect\(\s*%s,\s*Filter\(\s*%s,\s*'物件ID\(文字列\)'\s*=" % (coll, ds), yaml_text)
        if not m:
            fail("MISSING_PROPERTY_FILTER", f"{coll} must be loaded with Filter({ds}, '物件ID(文字列)' = ...)")

    # 4. inspection types equal schema choices
    choices = _list(schema, "PropertyInspection") and next(
        f for f in _list(schema, "PropertyInspection")["fields"] if f["internalName"] == "InspectionType")["choices"]
    shown = re.findall(r'InspType:\s*"([^"]+)"', yaml_text)
    if shown != choices:
        fail("INSPECTION_TYPE_MISMATCH", f"colInspectionTypes {shown} != schema InspectionType choices {choices}")

    # 5. column display names exist in schema
    insp_names = _display_names(_list(schema, "PropertyInspection"))
    after_names = _display_names(_list(schema, "AfterService"))
    for col in INSPECTION_COLUMNS:
        if col not in insp_names:
            fail("UNKNOWN_COLUMN", f"点検記録 has no column displayName {col}")
        if col not in yaml_text:
            fail("COLUMN_UNUSED", f"column {col} (点検記録) is not referenced in the YAML")
    for col in AFTER_COLUMNS:
        if col not in after_names:
            fail("UNKNOWN_COLUMN", f"アフター管理 has no column displayName {col}")
        if col not in yaml_text:
            fail("COLUMN_UNUSED", f"column {col} (アフター管理) is not referenced in the YAML")

    # 6. status values used in Power Fx exist in schema choices
    insp_status = next(f for f in _list(schema, "PropertyInspection")["fields"] if f["internalName"] == "InspectionStatus")["choices"]
    for v in re.findall(r'実施状況\.Value\s*=\s*"([^"]+)"', yaml_text):
        if v not in insp_status:
            fail("UNKNOWN_CHOICE", f"実施状況 value {v} is not in schema {insp_status}")
    after_status = next(f for f in _list(schema, "AfterService")["fields"] if f["internalName"] == "Status")["choices"]
    for v in re.findall(r'対応状況\.Value\s*(?:=|<>)\s*"([^"]+)"', yaml_text):
        if v not in after_status:
            fail("UNKNOWN_CHOICE", f"対応状況 value {v} is not in schema {after_status}")

    # 7. tab switch + visibility
    if 'Set(varDetailTab, "点検・アフター")' not in yaml_text:
        fail("TAB_SWITCH_MISSING", 'btnTabInspection must Set(varDetailTab, "点検・アフター")')
    if yaml_text.count('Visible: =varDetailTab = "点検・アフター"') < 5:
        fail("TAB_VISIBILITY_MISSING", "tab body controls must be visible only on the 点検・アフター tab")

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
        sys.stdout.write(json.dumps({"status": "ok" if not violations else "failed", "violations": violations},
                                    ensure_ascii=False, indent=2) + "\n")
    elif not violations:
        sys.stdout.write("OK: scrPropertyDetail inspection tab checks passed.\n")
    else:
        for v in violations:
            sys.stdout.write(f"FAIL [{v['code']}]: {v['message']}\n")
    return 0 if not violations else 1


if __name__ == "__main__":
    raise SystemExit(main())
