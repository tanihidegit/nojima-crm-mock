"""Offline, PII-minimizing preview of the legacy customer workbook.

Only aggregate counts and allow-listed municipality names are ever serialized.
Raw workbook values remain in memory and are never included in errors or logs.
"""
import argparse
import hashlib
import json
import re
import sys
import unicodedata
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

SHEET = "令和5年度"
IMPORT_VERSION = 1
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "p": "http://schemas.openxmlformats.org/package/2006/relationships"}
FIELDS = ("CustomerId", "Title", "NameNormalized", "CustomerType", "CustomerStatus",
          "SalesRep", "Area", "RegisteredOn", "LastContactOn", "DedupState",
          "MergedIntoId", "RunId", "LastContactNote", "ImportVersion")
MUNICIPALITIES = tuple(sorted(("富山市", "滑川市", "魚津市", "黒部市", "砺波市", "小矢部市",
    "南砺市", "射水市", "氷見市", "高岡市", "中新川郡上市町", "中新川郡立山町",
    "中新川郡舟橋村", "下新川郡入善町", "下新川郡朝日町"), key=len, reverse=True))
MUNICIPALITY_ALIASES = {
    "上市町": "中新川郡上市町", "立山町": "中新川郡立山町",
    "舟橋村": "中新川郡舟橋村", "入善町": "下新川郡入善町",
    "朝日町": "下新川郡朝日町",
}
CORPORATE = re.compile(r"(株式会社|有限会社|合同会社|合名会社|合資会社|医療法人|社会福祉法人|学校法人|宗教法人|\(株\)|㈱|（株）)")


class WorkbookError(ValueError):
    """Safe, non-data-bearing workbook error."""


def _col_index(ref):
    letters = re.match(r"[A-Z]+", ref or "")
    if not letters:
        return 0
    out = 0
    for ch in letters.group(0):
        out = out * 26 + ord(ch) - 64
    return out - 1


def _text(cell, shared):
    typ = cell.get("t")
    if typ == "inlineStr":
        return "".join(t.text or "" for t in cell.findall(".//m:t", NS))
    value = cell.find("m:v", NS)
    if value is None or value.text is None:
        return ""
    if typ == "s":
        try:
            return shared[int(value.text)]
        except (ValueError, IndexError):
            raise WorkbookError("INVALID_SHARED_STRING")
    return value.text


def _sheet_path(zf):
    try:
        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    except (KeyError, ET.ParseError):
        raise WorkbookError("INVALID_WORKBOOK")
    target_id = None
    for sheet in wb.findall("m:sheets/m:sheet", NS):
        if sheet.get("name") == SHEET:
            target_id = sheet.get("{" + NS["r"] + "}id")
            break
    if target_id is None:
        raise WorkbookError("SHEET_MISSING")
    for rel in rels.findall("p:Relationship", NS):
        if rel.get("Id") == target_id:
            target = rel.get("Target", "")
            if target.startswith("/") or ".." in Path(target).parts:
                raise WorkbookError("INVALID_SHEET_PATH")
            return "xl/" + target.lstrip("/") if not target.startswith("xl/") else target
    raise WorkbookError("INVALID_SHEET_PATH")


def _read_rows(path):
    try:
        with zipfile.ZipFile(path, "r") as zf:
            shared = []
            if "xl/sharedStrings.xml" in zf.namelist():
                root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                shared = ["".join(t.text or "" for t in si.findall(".//m:t", NS))
                          for si in root.findall("m:si", NS)]
            root = ET.fromstring(zf.read(_sheet_path(zf)))
            rows = []
            for row in root.findall(".//m:sheetData/m:row", NS):
                vals = {}
                for cell in row.findall("m:c", NS):
                    vals[_col_index(cell.get("r"))] = _text(cell, shared)
                rows.append((int(row.get("r", "0")), vals))
            return rows
    except WorkbookError:
        raise
    except (OSError, zipfile.BadZipFile, ET.ParseError, KeyError, ValueError):
        raise WorkbookError("INVALID_WORKBOOK")


def _headers(rows):
    by_num = dict(rows)
    if 2 not in by_num or 3 not in by_num:
        raise WorkbookError("HEADER_ROWS_MISSING")
    labels = by_num[3]
    normalized = {i: unicodedata.normalize("NFKC", v).strip() for i, v in labels.items()}
    required = ("氏名", "住所", "営業")
    found = {}
    for name in required:
        positions = [i for i, val in normalized.items() if val == name]
        if len(positions) != 1:
            raise WorkbookError("HEADER_REQUIRED_MISSING" if not positions else "HEADER_DUPLICATE")
        found[name] = positions[0]
    completion_positions = [i for i, val in normalized.items() if val == "完成年月日"]
    if len(completion_positions) > 1:
        raise WorkbookError("HEADER_DUPLICATE")
    found["完成年月日"] = completion_positions[0] if completion_positions else None
    return found


def _area(address):
    value = unicodedata.normalize("NFKC", address)
    for municipality in MUNICIPALITIES:
        if municipality in value:
            return municipality
    for alias, canonical in MUNICIPALITY_ALIASES.items():
        if alias in value:
            return canonical
    return ""


def _convert_row(vals, columns):
    """Build an in-memory candidate record; callers must never serialize it."""
    name = unicodedata.normalize("NFKC", vals.get(columns["氏名"], "")).strip()
    normalized = " ".join(name.split()).casefold()
    # This provisional source key is stable across row reordering, but identical
    # source rows collide; production IDs require an owner-approved source key.
    source_digest = hashlib.sha256(
        json.dumps(sorted(vals.items()), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:20].upper()
    area = _area(vals.get(columns["住所"], ""))
    rep = unicodedata.normalize("NFKC", vals.get(columns["営業"], "")).strip()
    corporate = bool(CORPORATE.search(name))
    return {"SourceRowKey": "XW1-" + source_digest,
            "CustomerId": "XW1-" + source_digest,
            "Title": name, "NameNormalized": normalized,
            "CustomerType": "法人候補・要確認" if corporate else "未確定",
            "CustomerStatus": None, "SalesRep": rep or None, "Area": area or None,
            "RegisteredOn": None, "LastContactOn": None,
            "DedupState": "通常" if normalized else None, "MergedIntoId": None,
            "RunId": None, "LastContactNote": None, "ImportVersion": IMPORT_VERSION}


def transform(path):
    rows = _read_rows(path)
    columns = _headers(rows)
    counts = Counter()
    areas = Counter()
    seen = set()
    row_count = 0
    for rownum, vals in rows:
        if rownum <= 3 or not any(v.strip() for v in vals.values()):
            continue
        row_count += 1
        record = _convert_row(vals, columns)
        name = record["Title"]
        addr = vals.get(columns["住所"], "").strip()
        rep = unicodedata.normalize("NFKC", vals.get(columns["営業"], "")).strip()
        completion_col = columns["完成年月日"]
        completion = vals.get(completion_col, "").strip() if completion_col is not None else ""
        needs_review = False
        if name:
            counts["name_present"] += 1
            key = record["NameNormalized"]
            duplicate = key in seen
            counts["duplicate_candidates"] += duplicate
            seen.add(key)
            corporate = bool(CORPORATE.search(name))
            counts["corporate_candidates"] += corporate
            needs_review = duplicate or corporate
        else:
            counts["quarantined"] += 1
            counts["error:NAME_EMPTY"] += 1
        area = record["Area"] or ""
        if area:
            areas[area] += 1
        elif not addr:
            counts["area_blank"] += 1
            counts["error:AREA_EMPTY"] += 1
        else:
            counts["area_unextractable"] += 1
            counts["error:AREA_UNEXTRACTABLE"] += 1
            needs_review = True
        if name:
            if needs_review:
                counts["needs_review"] += 1
            else:
                counts["convertible"] += 1
        counts["salesrep_present"] += bool(rep)
        counts["salesrep_blank"] += not bool(rep)
        counts["completion_present"] += bool(completion)
        counts["completion_blank"] += not bool(completion)
    return {"sheet": SHEET, "fields_checked": list(FIELDS), "rows": row_count,
            "convertible": counts["convertible"], "needs_review": counts["needs_review"],
            "quarantined": counts["quarantined"],
            "duplicate_candidates": counts["duplicate_candidates"],
            "municipality_counts": dict(sorted(areas.items())),
            "area_unextractable": counts["area_unextractable"],
            "area_blank": counts["area_blank"],
            "corporate_candidates": counts["corporate_candidates"],
            "salesrep_filled": counts["salesrep_present"], "salesrep_blank": counts["salesrep_blank"],
            "completion_filled": counts["completion_present"], "completion_blank": counts["completion_blank"],
            "error_codes": sorted(k[6:] for k, v in counts.items() if k.startswith("error:") and v),
            "owner_decisions": ["法人候補の扱い", "市区町村抽出不能行", "CustomerStatus初期値",
                                "IDプレフィックスと安定キー", "営業担当表記ゆれ"]}


def render(report, fmt):
    # Serialize only an explicit aggregate allow-list; never serialize source values.
    if fmt == "json":
        return json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2)
    return ("# Excel dry-run summary\n\n" + "\n".join(
        f"- {key}: {json.dumps(value, ensure_ascii=False, sort_keys=True)}"
        for key, value in report.items()))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    args = parser.parse_args(argv)
    try:
        output = render(transform(args.workbook), args.format)
    except WorkbookError as exc:
        # Exception messages are fixed codes and never contain workbook data.
        output = json.dumps({"status": "failed_closed", "error_codes": [str(exc)]}, ensure_ascii=False)
        sys.stdout.write(output + "\n")
        return 2
    sys.stdout.write(output + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
