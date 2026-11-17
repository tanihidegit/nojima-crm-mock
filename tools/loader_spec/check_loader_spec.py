#!/usr/bin/env python3
"""Offline consistency checks for the seed-loader design; performs no network or tenant action."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "impl" / "SEED_LOADER_DESIGN.md"
# Upstream files the design relies on, as repo-relative paths. They are read from a source
# root (the working tree by default, or tools/loader_spec/fixtures); no git refs are used.
SOURCES = (
    "docs/impl/ENV_PLAN.md",
    "tools/provision/allowed_sites.txt",
    "provisioning/schema/lists.json",
    "docs/impl/STANDARD_SP_SPEC.md",
    "docs/impl/E2E_SANDBOX_TEST_PLAN.md",
    "docs/impl/DEPENDENCY_AND_CONSENT_MAP.md",
)
FIXTURES = Path(__file__).resolve().parent / "fixtures"
REQUIRED = (
    "IMPLEMENTATION_PROHIBITED",
    "--dry-run",
    "完全一致",
    "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox",
    "noijma-crm-sandbox",
    "nojima-crm-mock",
    "SKIPPED_IDENTICAL",
    "CONFLICT",
    "rollback candidate",
    "targetUrlFingerprint",
    "redaction",
    "A0〜A18",
    "EG1〜EG12",
)


def validate_text(text: str) -> list[str]:
    errors = ["missing required control: " + item for item in REQUIRED if item not in text]
    if "## 11. V1〜V24 実機検証への対応表" not in text:
        return errors + ["missing V1-V24 mapping heading"]
    section = text.split("## 11. V1〜V24 実機検証への対応表", 1)[1].split("## 12.", 1)[0]
    ids = re.findall(r"^\|\s*(V\d+)\s*\|", section, flags=re.MULTILINE)
    expected = ["V%d" % n for n in range(1, 25)]
    if ids != expected:
        errors.append("V mapping must contain V1 through V24 exactly once and in order: %r" % ids)
    rows = re.findall(r"^\|\s*V\d+\s*\|.*$", section, flags=re.MULTILINE)
    if len(rows) != 24 or any("要検証" not in row for row in rows):
        errors.append("every V mapping row must be marked 要検証")
    audit = text.split("## 6. 監査ログと秘匿化", 1)[1].split("## 7.", 1)[0] if "## 6. 監査ログと秘匿化" in text else ""
    for field in ("eventVersion", "eventType", "eventAtUtc", "runId", "approvalRef", "targetUrlFingerprint", "schemaSha256", "manifestSha256", "rollbackInventoryRef"):
        if field not in audit:
            errors.append("audit schema misses " + field)
    for forbidden in ("access token", "client secret", "SharePoint item ID"):
        if forbidden not in audit:
            errors.append("audit redaction rule misses " + forbidden)
    return errors


def source_exists(path: str, root: Path = ROOT) -> bool:
    return (root / path).is_file()


def read_source(path: str, root: Path = ROOT) -> str:
    return (root / path).read_text(encoding="utf-8")


def validate_source_contracts(texts: dict[str, str]) -> list[str]:
    """Check the facts this design relies on, without pinning a historic SHA."""
    errors = []
    env = texts["docs/impl/ENV_PLAN.md"]
    if "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox" not in env or "G1" not in env:
        errors.append("#23 environment contract no longer supplies sandbox URL/G1 gate")
    allow = texts["tools/provision/allowed_sites.txt"]
    if "PLACEHOLDER ONLY" not in allow or "no wildcards" not in allow:
        errors.append("#24 allowlist contract no longer has placeholder/exact-match guard")
    schema_text = texts["provisioning/schema/lists.json"]
    try:
        schema = json.loads(schema_text)
        lists = {item["internalName"]: {field["internalName"] for field in item["fields"]}
                 for item in schema["lists"]}
        expected = {
            "CustomersV1": {"CustomerId", "DedupState"},
            "Properties": {"PropertyId", "Customer", "CustomerCode"},
            "WorkHistory": {"WorkId", "Customer", "CustomerCode", "Property", "PropertyCode"},
        }
        if any(not fields <= lists.get(name, set()) for name, fields in expected.items()):
            errors.append("#25 schema no longer has the loader natural-key/parent fields")
    except (KeyError, TypeError, json.JSONDecodeError):
        errors.append("#25 schema is no longer parseable in the expected shape")
    views = texts["docs/impl/STANDARD_SP_SPEC.md"]
    view_ids = re.findall(r"^\|\s*(V\d+)\s*\|", views, flags=re.MULTILINE)
    if view_ids != ["V%d" % number for number in range(1, 25)]:
        errors.append("#26 view specification no longer defines V1-V24")
    e2e = texts["docs/impl/E2E_SANDBOX_TEST_PLAN.md"]
    dependency = texts["docs/impl/DEPENDENCY_AND_CONSENT_MAP.md"]
    if "EG12" not in e2e or "A0" not in dependency or "A18" not in dependency:
        errors.append("#27 gate/consent contract no longer defines EG12 and A0-A18")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--doc", type=Path, default=DOC)
    parser.add_argument("--skip-source-refs", action="store_true")
    parser.add_argument("--source-root", type=Path, default=ROOT,
                        help="directory holding the upstream files (default: repo root; use fixtures/ for a standalone check)")
    args = parser.parse_args()
    errors = validate_text(args.doc.read_text(encoding="utf-8"))
    if not args.skip_source_refs:
        texts = {}
        for path in SOURCES:
            if not source_exists(path, args.source_root):
                errors.append("missing referenced source: %s" % path)
            else:
                texts[path] = read_source(path, args.source_root)
        if len(texts) == len(SOURCES):
            errors.extend(validate_source_contracts(texts))
    if errors:
        for error in errors:
            print("FAIL", error)
        return 1
    print("OK loader design controls=13 mappings=24 source_refs=%d" % (0 if args.skip_source_refs else len(SOURCES)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
