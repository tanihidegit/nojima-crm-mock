"""Offline SharePoint formatter/CAML references checked against lists.json."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SYSTEM_FIELDS = {
    "ID", "Title", "Created", "Modified", "Author", "Editor", "FileLeafRef",
    "_ModerationStatus", "Attachments", "ContentType", "ContentTypeId",
    "GUID", "UniqueId", "FSObjType", "FileRef", "FileDirRef", "DocIcon",
}
FORMAT_SCHEMA = re.compile(r"https?://[^\s\"']*/(?:column|view)-formatting(?:\.schema)?\.json", re.I)
FIELD_TOKEN = re.compile(r"\[\$([A-Za-z_][A-Za-z0-9_]*)(?:\.[A-Za-z_][A-Za-z0-9_]*)?\]")
FIELD_REF = re.compile(r"<FieldRef\b[^>]*\bName\s*=\s*(['\"])(.*?)\1", re.I | re.S)
FENCE = re.compile(r"```[^\n]*\n(.*?)```", re.S)


def load_defined_columns(path=None):
    source = Path(path) if path else ROOT / "provisioning/schema/lists.json"
    data = json.loads(source.read_text(encoding="utf-8"))
    return {field["internalName"] for lst in data["lists"] for field in lst["fields"]}


def validate_formatter_json(text, defined_columns, label="<memory>"):
    """Return parse/reference errors for a formatter JSON string."""
    try:
        value = json.loads(text)
    except (json.JSONDecodeError, TypeError) as exc:
        return [f"{label}: invalid JSON: {exc}"]
    if not isinstance(value, dict):
        return [f"{label}: formatter JSON must be an object"]
    refs = {name.split(".", 1)[0] for name in FIELD_TOKEN.findall(text)}
    return [f"{label}: undefined column {name}" for name in sorted(refs - defined_columns - SYSTEM_FIELDS)]


def validate_caml(text, defined_columns, label="<memory>"):
    refs = {match.group(2) for match in FIELD_REF.finditer(text)}
    return [f"{label}: undefined column {name}"
            for name in sorted(refs - defined_columns - SYSTEM_FIELDS)]


def collect_errors(root=ROOT):
    """Return (errors, counts) while checking only local files."""
    root = Path(root)
    lists_path = root / "provisioning/schema/lists.json"
    defined = load_defined_columns(lists_path)
    errors = []
    json_count = 0
    caml_count = 0
    formatter_dir = root / "tools/views/formatters"
    for path in sorted(formatter_dir.rglob("*.json")):
        json_count += 1
        errors.extend(validate_formatter_json(path.read_text(encoding="utf-8"), defined, str(path.relative_to(root))))

    for path in _markdown_files_for_root(root):
        text = path.read_text(encoding="utf-8")
        for index, match in enumerate(FENCE.finditer(text), 1):
            block = match.group(1)
            if FORMAT_SCHEMA.search(block):
                json_count += 1
                errors.extend(validate_formatter_json(block, defined, f"{path.relative_to(root)} code block {index}"))
            fields = {m.group(2) for m in FIELD_REF.finditer(block)}
            if fields:
                caml_count += 1
                errors.extend(validate_caml(block, defined, f"{path.relative_to(root)} code block {index}"))

        # The lookup runbook presents short CAML examples inline as well as in prose.
        if path.name == "lookup_integrity_runbook.md":
            outside_fences = FENCE.sub("", text)
            fields = {m.group(2) for m in FIELD_REF.finditer(outside_fences)}
            if fields:
                caml_count += 1
                errors.extend(validate_caml(outside_fences, defined, f"{path.relative_to(root)} inline CAML"))
    return errors, {"json_files_and_blocks": json_count, "caml_blocks": caml_count}


def _markdown_files_for_root(root):
    for folder in ("dashboard", "karte", "payments"):
        yield from sorted((root / "docs" / folder).rglob("*.md"))
    runbook = root / "docs/architecture/lookup_integrity_runbook.md"
    if runbook.is_file():
        yield runbook
