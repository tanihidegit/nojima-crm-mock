"""Offline, aggregate-only audit of a complete Properties export. No live/write path.

This independently implements PR #340 calendar-year classification. A matching
snapshot cannot prove who migrated it, its previous values, or PO approval.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
AUTO = ("1ヶ月点検", "1年点検", "2年点検", "10年点検", "20年点検", "20年以上")
PROTECTED = ("未実施", "要望なし")
LEGACY = ("築2年未満", "2〜10年", "10〜20年", "平成6年以前")
JST = timezone(timedelta(hours=9))


class AuditError(ValueError):
    """Static error code only; never echo input rows or filenames."""


def read_export(path: Path) -> list[dict]:
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as source:
            return list(csv.DictReader(source))
    content = path.read_text(encoding="utf-8-sig")
    if content.lstrip().startswith("<"):
        document = ET.fromstring(content)
        ns = {"a": "http://www.w3.org/2005/Atom", "m": "http://schemas.microsoft.com/ado/2007/08/dataservices/metadata"}
        if document.tag != "{" + ns["a"] + "}feed":
            raise AuditError("INVALID_EXPORT_SHAPE")
        if any(link.get("rel") == "next" for link in document.findall("a:link", ns)):
            raise AuditError("INCOMPLETE_EXPORT_NEXT_PAGE")
        rows = []
        for entry in document.findall("a:entry", ns):
            properties = entry.find("a:content/m:properties", ns)
            if properties is None:
                raise AuditError("MISSING_REQUIRED_COLUMNS")
            rows.append({node.tag.rsplit("}", 1)[-1]: None if node.get("{" + ns["m"] + "}null") == "true" else node.text for node in properties})
        return rows
    data = json.loads(content)
    if isinstance(data, dict):
        if any(data.get(k) for k in ("@odata.nextLink", "odata.nextLink", "__next")):
            raise AuditError("INCOMPLETE_EXPORT_NEXT_PAGE")
        data = data.get("d", data)
        if any(data.get(k) for k in ("__next", "@odata.nextLink", "odata.nextLink")):
            raise AuditError("INCOMPLETE_EXPORT_NEXT_PAGE")
        data = data.get("results", data.get("value"))
    if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
        raise AuditError("INVALID_EXPORT_SHAPE")
    return data


def _completion(raw: object, as_of: date) -> tuple[date | None, str]:
    if raw is None or raw == "":
        return None, "MISSING_COMPLETION_DATE"
    if not isinstance(raw, str) or not raw.strip():
        return None, "INVALID_COMPLETION_DATE"
    try:
        if len(raw) == 10:
            parsed = date.fromisoformat(raw)
        else:
            stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            parsed = stamp.replace(tzinfo=stamp.tzinfo or timezone.utc).astimezone(JST).date()
    except ValueError:
        return None, "INVALID_COMPLETION_DATE"
    if parsed.year < 1900:
        return None, "INVALID_COMPLETION_DATE"
    if parsed > as_of:
        return None, "FUTURE_COMPLETION_DATE"
    return parsed, "VALID_COMPLETION_DATE"


def audit(rows: list[dict], as_of: date, expected_count: int) -> dict:
    if type(expected_count) is not int or expected_count < 1 or len(rows) != expected_count:
        raise AuditError("SNAPSHOT_COUNT_MISMATCH")
    schema = json.loads((ROOT / "provisioning/schema/lists.json").read_text(encoding="utf-8-sig"))
    props = next(item for item in schema["lists"] if item["internalName"] == "Properties")
    choices = next(item["choices"] for item in props["fields"] if item["internalName"] == "BuiltAgeBand")
    if choices != list(AUTO + PROTECTED):
        raise AuditError("SSOT_CHANGED")
    seen: set[int] = set()
    classifications: Counter = Counter()
    dates: Counter = Counter()
    current: Counter = Counter()
    transitions: Counter = Counter()
    missing_date_with_value = 0
    for row in rows:
        if not {"CompletionDate", "BuiltAgeBand", "Modified"}.issubset(row):
            raise AuditError("MISSING_REQUIRED_COLUMNS")
        item_id = row.get("ID", row.get("Id"))
        if isinstance(item_id, str) and item_id.isascii() and item_id.isdigit():
            item_id = int(item_id)
        if type(item_id) is not int or item_id < 1 or item_id in seen:
            raise AuditError("INVALID_OR_DUPLICATE_ID")
        seen.add(item_id)
        if not isinstance(row["Modified"], str) or not row["Modified"]:
            raise AuditError("MISSING_MODIFIED")
        band = row["BuiltAgeBand"]
        if isinstance(band, dict):
            band = band.get("Value")
        if band is None:
            band = ""
        # Unknown values are counted under a fixed key: do not echo arbitrary data.
        known = band in AUTO + PROTECTED + LEGACY + ("",) if isinstance(band, str) else False
        current[band or "BLANK" if known else "UNKNOWN"] += 1
        completion, status = _completion(row["CompletionDate"], as_of)
        dates[status] += 1
        if status == "MISSING_COMPLETION_DATE" and band != "":
            missing_date_with_value += 1
        if band in PROTECTED:
            reason = "PROTECTED_VALUE"
        elif not known:
            reason = "UNKNOWN_CURRENT_VALUE"
        elif completion is None:
            reason = status
        else:
            years = as_of.year - completion.year
            target = next(label for limit, label in zip((0, 1, 2, 10, 20, 9999), AUTO) if years <= limit)
            if band == target:
                reason = "MATCH"
            else:
                reason = "LEGACY_MISMATCH" if band in LEGACY else "BLANK_MISMATCH" if band == "" else "AUTO_MISMATCH"
                transitions[(band or "BLANK", target)] += 1
        classifications[reason] += 1
    mismatches = sum(classifications[key] for key in ("LEGACY_MISMATCH", "BLANK_MISMATCH", "AUTO_MISMATCH"))
    legacy_total = sum(current[value] for value in LEGACY)
    # A skipped row is not evidence of correct classification. Only blank-with-
    # missing-date is the accepted missing-date state; it still needs PO acceptance.
    issues = {key: count for key, count in {
        "CLASSIFICATION_MISMATCH": mismatches,
        "UNKNOWN_CURRENT_VALUE": classifications["UNKNOWN_CURRENT_VALUE"],
        "LEGACY_VALUE_REMAINS": legacy_total,
        "INVALID_COMPLETION_DATE": dates["INVALID_COMPLETION_DATE"],
        "FUTURE_COMPLETION_DATE": dates["FUTURE_COMPLETION_DATE"],
        "MISSING_DATE_WITH_VALUE": missing_date_with_value,
    }.items() if count}
    return {
        "mode": "offline-read-only-audit", "rule": "PR340-JST-calendar-year-difference",
        "as_of_jst": as_of.isoformat(), "total": len(rows), "unique_ids": len(seen),
        "current_distribution": dict(sorted(current.items())),
        "date_status": dict(sorted(dates.items())),
        "classifications": dict(sorted(classifications.items())),
        "legacy_total": legacy_total,
        "mismatch_total": mismatches,
        "transitions": [{"from": old, "to": new, "count": count} for (old, new), count in sorted(transitions.items())],
        "classification_issues": issues,
        "classification_pass": not issues,
        "migration_attribution_proven": False,
        "restart_authorized": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--expected-count", type=int, required=True, help="Independent live list ItemCount")
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--out", type=Path, help="New aggregate JSON file outside the repository")
    args = parser.parse_args(argv)
    try:
        if args.out and args.out.resolve().is_relative_to(ROOT):
            raise AuditError("OUTPUT_MUST_BE_OUTSIDE_REPOSITORY")
        report = audit(read_export(args.input), args.as_of, args.expected_count)
        report["source_sha256"] = hashlib.sha256(args.input.read_bytes()).hexdigest()
        text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.out:
            with args.out.open("x", encoding="utf-8") as destination:
                destination.write(text)
        sys.stdout.write(text)
        return 0 if report["classification_pass"] else 2
    except AuditError as error:
        sys.stderr.write(str(error) + "\n")
    except (OSError, ValueError, TypeError, AttributeError, ET.ParseError):
        sys.stderr.write("EXPORT_OR_OUTPUT_INVALID\n")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
