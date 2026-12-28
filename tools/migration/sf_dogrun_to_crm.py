#!/usr/bin/env python3
"""Salesforce Wellness (dog-run) export -> CustomersV1 / PetInfo migration.

The default is a local, auditable dry run.  ``--apply`` is deliberately
opt-in and uses a caller supplied Microsoft Entra bearer token to access the
SharePoint REST API; no credentials are stored by this tool.
"""

import argparse
import csv
import io
import json
import os
import re
import sys
import unicodedata
from collections import Counter, OrderedDict
from datetime import date
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMA = ROOT / "provisioning" / "schema" / "lists.json"
OUT_CUSTOMERS = "dogrun_customers_v1.csv"
OUT_PETS = "dogrun_pet_info.csv"
OUT_REPORT = "dogrun_migration_report.json"
RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
SF_ID_RE = re.compile(r"^NA\d{5}$", re.IGNORECASE)
DATE_RE = re.compile(r"^(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?(?:[T ].*)?$")
EMBEDDED_DATE_RE = re.compile(r"(?<!\d)(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?(?!\d)")
VALID_BREED_CATEGORIES = ("超小型犬", "小型犬", "中型犬", "大型犬", "超大型犬")
BREED_CATEGORY_ALIASES = {
    "超小型犬": "超小型犬", "超小型": "超小型犬",
    "小型犬": "小型犬", "小型": "小型犬",
    "中型犬": "中型犬", "中型": "中型犬",
    "大型犬": "大型犬", "大型": "大型犬",
    "超大型犬": "超大型犬", "超大型": "超大型犬",
}
GENDER_ALIASES = {
    "オス": "オス", "おす": "オス", "男の子": "オス", "男": "オス", "♂": "オス", "male": "オス", "m": "オス",
    "メス": "メス", "めす": "メス", "女の子": "メス", "女": "メス", "♀": "メス", "female": "メス", "f": "メス",
}
PET_BLOCK_HEADER_RE = re.compile(r"^\s*[＜<〈(（【]\s*ペット[^\n＞>〉)）】]*[＞>〉)）】]\s*$", re.MULTILINE)
PET_INLINE_HEADER_RE = re.compile(r"[＜<〈(（【]\s*ペット[^＞>〉)）】\n]*[＞>〉)）】]")
VACCINE_LINE_RE = re.compile(r"^(?:[※＊*・\s]*)(狂犬病|混合|ワクチン)")
NAME_LINE_RE = re.compile(r"^(?:お?名前|ペット名)\s*[：:]\s*(.*)$")
BIRTH_LINE_RE = re.compile(r"^(?:生年月日|誕生日)\s*[：:]\s*(.*)$")
GENDER_LINE_RE = re.compile(r"^性(?:別)?\s*[：:]\s*(.*)$")
BREED_LINE_RE = re.compile(r"^犬種(?:名)?\s*[：:]\s*(.*)$")
BREED_CAT_LINE_RE = re.compile(r"^(?:(.*?)\s*)?犬種の種別\s*[：:]?\s*(.*)$")
PAREN_BREED_RE = re.compile(r"^(.*?)\s*[（(]([^（）()]+)[）)]\s*(.*)$")


class MigrationError(Exception):
    def __init__(self, code, detail=""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


def load_schema(schema_path=DEFAULT_SCHEMA):
    data = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    result = {}
    for item in data["lists"]:
        fields = {field["internalName"]: field for field in item["fields"]}
        result[item["internalName"]] = {
            "columns": ["Title"] + [name for name, field in fields.items()
                                      if field["type"] != "Calculated"],
            "fields": fields,
        }
    for required in ("CustomersV1", "PetInfo"):
        if required not in result:
            raise MigrationError("SCHEMA_LIST_MISSING", required)
    return result


def decode_bytes(raw):
    for encoding in ("utf-8-sig", "cp932"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            pass
    raise MigrationError("INPUT_ENCODING_UNSUPPORTED")


def read_input(path):
    reader = csv.DictReader(io.StringIO(decode_bytes(Path(path).read_bytes()), newline=""))
    rows = [{key: (value or "").strip() for key, value in row.items() if key is not None}
            for row in reader]
    return reader.fieldnames or [], rows


def read_existing_customers(path):
    """Read an export of existing CustomersV1 rows (only needed columns)."""
    _, rows = read_input(path)
    return rows


def value(row, *names):
    """Return the first nonempty CSV value among documented SF column aliases."""
    for name in names:
        if row.get(name, "").strip():
            return row[name].strip()
    return ""


def normalize_name(raw):
    text = unicodedata.normalize("NFKC", raw or "").lower()
    return re.sub(r"[\s　・\-_]+", "", text)


def parse_date(raw):
    if not raw:
        return "", None
    match = DATE_RE.match(raw.strip())
    if not match:
        return "", "INVALID_DATE"
    try:
        return date(*(int(group) for group in match.groups())).isoformat(), None
    except ValueError:
        return "", "INVALID_DATE"


def extract_date_and_note(raw):
    """Extract a valid calendar date from free-form Japanese vaccine/birth text."""
    text = (raw or "").strip()
    if not text:
        return "", "", None
    # Reject obvious 5-digit year typos like 20234/07/06 before embedded search.
    if re.search(r"\d{5}[-/.年]", text):
        return "", text, "INVALID_DATE"
    match = EMBEDDED_DATE_RE.search(text)
    if not match:
        return "", text, None
    try:
        iso = date(*(int(group) for group in match.groups())).isoformat()
    except ValueError:
        return "", text, "INVALID_DATE"
    remainder = (text[:match.start()] + " " + text[match.end():]).strip()
    remainder = re.sub(r"^[：:\s　※＊*]+", "", remainder).strip()
    return iso, remainder, None


def normalize_gender(raw):
    text = unicodedata.normalize("NFKC", raw or "").strip()
    if not text:
        return ""
    low = text.lower()
    if low in GENDER_ALIASES:
        return GENDER_ALIASES[low]
    for token, canonical in GENDER_ALIASES.items():
        if token in ("m", "f"):
            continue
        if token in low:
            return canonical
    return ""


def normalize_breed_category_and_name(category_raw, breed_raw):
    """Normalize BreedCategory to valid SharePoint choices without losing breed names."""
    cat = unicodedata.normalize("NFKC", category_raw or "").strip()
    breed = unicodedata.normalize("NFKC", breed_raw or "").strip()
    resolved_cat = BREED_CATEGORY_ALIASES.get(cat, "")
    if cat and not resolved_cat:
        # Check if cat starts with a valid category + parenthesized breed, e.g. 小型犬(パピヨン)
        for alias in sorted(BREED_CATEGORY_ALIASES, key=len, reverse=True):
            if cat.startswith(alias):
                resolved_cat = BREED_CATEGORY_ALIASES[alias]
                rest = cat[len(alias):].strip(" 　:：/｜|()（）")
                if rest and not breed:
                    breed = rest
                break
        if not resolved_cat and not breed:
            breed = cat
    if breed and not resolved_cat:
        if breed in BREED_CATEGORY_ALIASES:
            resolved_cat = BREED_CATEGORY_ALIASES[breed]
            breed = ""
        else:
            for alias in sorted(BREED_CATEGORY_ALIASES, key=len, reverse=True):
                if breed.startswith(alias):
                    rest = breed[len(alias):].strip(" 　:：/｜|()（）")
                    if rest:
                        resolved_cat = BREED_CATEGORY_ALIASES[alias]
                        breed = rest
                        break
                if breed.endswith(alias) and len(breed) > len(alias):
                    prefix = breed[:-len(alias)].strip(" 　:：/｜|()（）")
                    if prefix:
                        resolved_cat = BREED_CATEGORY_ALIASES[alias]
                        breed = prefix
                        break
    return resolved_cat, breed


def split_pets(raw):
    return [part.strip() for part in (raw or "").split(";") if part.strip()]


def _pet_field(row, *names):
    return split_pets(value(row, *names))


def _parse_name_token(raw_name):
    """Parse one or more pet names with optional inline breed/category/date."""
    text = (raw_name or "").strip()
    if not text:
        return []
    text = re.sub(r"^[・•\-]\s*", "", text).strip()
    cat_prefix = ""
    for alias in sorted(BREED_CATEGORY_ALIASES, key=len, reverse=True):
        m_pref = re.match(rf"^{re.escape(alias)}\s*[：:]\s*(.+)$", text)
        if m_pref:
            cat_prefix = BREED_CATEGORY_ALIASES[alias]
            text = m_pref.group(1).strip()
            break

    # Handle comma/読点 separated pets like:
    # "モフちゃん（トイプードル）、みるくちゃん（トイプー×ビションフリーゼ）"
    # or "クッキーくん、ココアくん(ヨークシャーテリア)"
    parts = [p.strip() for p in re.split(r"[、,]", text) if p.strip()]
    entries = []
    shared_breed = ""
    shared_cat = cat_prefix
    for part in parts:
        inline_date = ""
        m_date = EMBEDDED_DATE_RE.search(part)
        if m_date:
            iso, _, err = extract_date_and_note(m_date.group(0))
            if not err and iso:
                inline_date = iso
                part = (part[:m_date.start()] + " " + part[m_date.end():]).strip()
        breed = ""
        cat = cat_prefix
        m_paren = PAREN_BREED_RE.match(part)
        if m_paren:
            name_part, inside, tail = m_paren.group(1).strip(), m_paren.group(2).strip(), m_paren.group(3).strip()
            part = name_part
            breed = inside
            if tail:
                t_cat, t_breed = normalize_breed_category_and_name(tail, "")
                if t_cat:
                    cat = t_cat
                elif t_breed and not breed:
                    breed = t_breed
        elif "/" in part:
            left, right = part.split("/", 1)
            if left.strip() and right.strip():
                part, breed = left.strip(), right.strip()
        cat, breed = normalize_breed_category_and_name(cat, breed)
        if breed:
            shared_breed = breed
        if cat:
            shared_cat = cat
        if part:
            entries.append({
                "PetName": part, "BreedCategory": cat, "BreedName": breed,
                "InlineDate": inline_date,
            })
    # Backfill shared breed/category when written only on the last name in "A、B(breed)".
    if len(entries) > 1 and shared_breed and not entries[0]["BreedName"]:
        for entry in entries:
            if not entry["BreedName"]:
                entry["BreedName"] = shared_breed
            if not entry["BreedCategory"] and shared_cat:
                entry["BreedCategory"] = shared_cat
    return entries


def _split_sf_pet_blocks(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []
    if PET_INLINE_HEADER_RE.search(text):
        chunks = PET_INLINE_HEADER_RE.split(text)
        return [chunk.strip() for chunk in chunks if chunk.strip()]
    # Split on blank lines first; then within each chunk split if a new pet starts after vaccines.
    raw_chunks = [c.strip() for c in re.split(r"\n\s*\n+", text) if c.strip()]
    blocks = []
    for chunk in raw_chunks:
        lines = [ln.strip() for ln in chunk.splitlines() if ln.strip()]
        current = []
        seen_vaccine = False
        for ln in lines:
            is_vac = bool(VACCINE_LINE_RE.match(ln))
            is_meta = bool(BIRTH_LINE_RE.match(ln) or GENDER_LINE_RE.match(ln)
                           or BREED_LINE_RE.match(ln) or BREED_CAT_LINE_RE.match(ln))
            is_note = ln.startswith(("※", "＊", "*")) or bool(re.match(r"^\d{4}[./-]\d{1,2}[./-]\d{1,2}\s*更新", ln))
            if seen_vaccine and not is_vac and not is_meta and not is_note:
                if current:
                    blocks.append("\n".join(current))
                current = [ln]
                seen_vaccine = False
            else:
                current.append(ln)
                if is_vac:
                    seen_vaccine = True
        if current:
            blocks.append("\n".join(current))
    return blocks


def parse_sf_pet_text(text):
    """Parse Salesforce Japanese free-text / template Pet__c into PetInfo dicts."""
    blocks = _split_sf_pet_blocks(text)
    pets = []
    # Merge standalone trailing note blocks (e.g. "※興奮して...", "2026.6.7更新") into previous pet(s).
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        # Special case: block starts with "混合ワクチン接種日" followed by pet lines with dates + shared rabies line.
        if lines[0] in ("混合ワクチン接種日", "狂犬病ワクチン接種日"):
            date_kind = "MixedVaccinationDate" if "混合" in lines[0] else "RabiesVaccinationDate"
            shared_rabies, shared_mixed, extra_notes = "", "", []
            inline_entries = []
            for ln in lines[1:]:
                if "狂犬病" in ln:
                    iso, rem, _ = extract_date_and_note(ln)
                    if iso:
                        shared_rabies = iso
                    elif rem:
                        extra_notes.append(ln)
                elif "混合" in ln:
                    iso, rem, _ = extract_date_and_note(ln)
                    if iso:
                        shared_mixed = iso
                    elif rem:
                        extra_notes.append(ln)
                else:
                    inline_entries.extend(_parse_name_token(ln))
            for entry in inline_entries:
                rec = {
                    "PetName": entry["PetName"],
                    "BreedCategory": entry["BreedCategory"],
                    "BreedName": entry["BreedName"],
                    "Gender": "",
                    "BirthDate": "",
                    "RabiesVaccinationDate": shared_rabies,
                    "MixedVaccinationDate": shared_mixed,
                    "Notes": " / ".join(extra_notes),
                }
                if entry["InlineDate"]:
                    rec[date_kind] = entry["InlineDate"]
                pets.append(rec)
            continue

        # Check if this whole block is just a note/update stamp for previous pets.
        if pets and (
            lines[0].startswith(("※", "＊", "*", "⇒", "→"))
            or re.match(r"^\d{4}[./-]\d{1,2}[./-]\d{1,2}\s*更新", lines[0])
        ):
            note_text = " ".join(lines)
            for prev in pets:
                prev["Notes"] = f"{prev['Notes']} / {note_text}".strip(" /") if prev.get("Notes") else note_text
            continue

        name_entries = []
        raw_name_lines = []
        birth_raw = ""
        gender_raw = ""
        breed_raw = ""
        breed_cat_raw = ""
        rabies_raw = ""
        mixed_raw = ""
        notes = []
        seen_label = False

        for ln in lines:
            # Handle inline multi-label lines like "犬種：トイプードル｜犬種の種別：小型犬"
            if "｜" in ln or "|" in ln:
                subparts = [p.strip() for p in re.split(r"[｜|]", ln) if p.strip()]
            else:
                subparts = [ln]
            for part in subparts:
                m_name = NAME_LINE_RE.match(part)
                if m_name:
                    seen_label = True
                    val = m_name.group(1).strip()
                    if val:
                        raw_name_lines.append(val)
                        name_entries.extend(_parse_name_token(val))
                    continue
                m_birth = BIRTH_LINE_RE.match(part)
                if m_birth:
                    seen_label = True
                    birth_raw = m_birth.group(1).strip()
                    continue
                m_gender = GENDER_LINE_RE.match(part)
                if m_gender:
                    seen_label = True
                    gender_raw = m_gender.group(1).strip()
                    continue
                m_cat = BREED_CAT_LINE_RE.match(part)
                if m_cat:
                    seen_label = True
                    prefix = (m_cat.group(1) or "").strip()
                    tail = (m_cat.group(2) or "").strip()
                    if prefix and not breed_raw:
                        breed_raw = prefix
                    if "：" in tail or ":" in tail:
                        left, right = re.split(r"[：:]", tail, maxsplit=1)
                        if left.strip() and not breed_raw:
                            breed_raw = left.strip()
                        breed_cat_raw = right.strip()
                    else:
                        breed_cat_raw = tail
                    continue
                m_breed = BREED_LINE_RE.match(part)
                if m_breed:
                    seen_label = True
                    val = m_breed.group(1).strip()
                    if val:
                        breed_raw = val
                    continue
                if re.match(r"^[※＊*・\s]*狂犬病", part):
                    seen_label = True
                    after = re.sub(r"^[※＊*・\s]*狂犬病(?:ワクチン(?:の)?(?:接種日)?)?\s*[：:　\s]*", "", part).strip()
                    rabies_raw = after
                    continue
                if re.match(r"^[※＊*・\s]*(?:混合|ワクチン)", part):
                    seen_label = True
                    after = re.sub(r"^[※＊*・\s]*(?:混合)?(?:ワクチン(?:の)?(?:接種日)?)?\s*[：:　\s]*", "", part).strip()
                    mixed_raw = after
                    continue
                if part.startswith(("※", "＊", "*", "⇒", "→")) or re.match(r"^\d{4}[./-]\d{1,2}[./-]\d{1,2}\s*更新", part):
                    notes.append(part)
                    continue
                # Bare pet header line (no label prefix) only before any labeled field or vaccine
                if not seen_label and not rabies_raw and not mixed_raw and not birth_raw:
                    name_entries.extend(_parse_name_token(part))
                else:
                    notes.append(part)

        if not name_entries:
            # Blank template block (e.g. DogRunWellness仮 placeholder) -> emit nothing.
            continue

        birth_iso, birth_rem, birth_err = extract_date_and_note(birth_raw)
        if birth_rem:
            notes.append(f"生年月日:{birth_rem}" if not birth_iso else birth_rem)
        rabies_iso, rabies_rem, rabies_err = extract_date_and_note(rabies_raw)
        if rabies_rem:
            notes.append(f"狂犬病:{rabies_rem}")
        mixed_iso, mixed_rem, mixed_err = extract_date_and_note(mixed_raw)
        if mixed_rem:
            notes.append(f"混合:{mixed_rem}")

        gender_norm = normalize_gender(gender_raw)
        if gender_raw and not gender_norm:
            notes.append(f"性別:{gender_raw}")

        cat_block, breed_block = normalize_breed_category_and_name(breed_cat_raw, breed_raw)
        note_str = " / ".join(dict.fromkeys(n for n in notes if n))

        for idx, entry in enumerate(name_entries):
            pet_name = entry["PetName"]
            # If an explicit 犬種： line exists and name had parenthesized furigana like 大和(やまと), keep full name.
            if breed_block and len(name_entries) == 1 and len(raw_name_lines) == 1 and entry["BreedName"]:
                pet_name = raw_name_lines[0]
                pet_breed = breed_block
            else:
                pet_breed = breed_block or entry["BreedName"]
            pet_cat = cat_block or entry["BreedCategory"]
            pet_cat, pet_breed = normalize_breed_category_and_name(pet_cat, pet_breed)
            pets.append({
                "PetName": pet_name,
                "BreedCategory": pet_cat,
                "BreedName": pet_breed,
                "Gender": gender_norm,
                "BirthDate": birth_iso if not birth_err else birth_raw,
                "RabiesVaccinationDate": rabies_iso if not rabies_err else rabies_raw,
                "MixedVaccinationDate": mixed_iso if not mixed_err else mixed_raw,
                "Notes": note_str,
            })
    return pets


def parse_pets(row):
    """Parse all supported export shapes.

    Supports:
    1. Compact pipe-delimited ``PetInfo`` (``name|size|breed|gender|birth|rabies|mixed``),
    2. Salesforce Japanese free-text / template ``ペット情報`` (``＜ペット①＞...``),
    3. Semicolon-delimited parallel columns (``PetName``, ``BreedName`` ...).
    """
    compact = value(row, "PetInfo", "PetInfo__c", "ペット情報")
    if compact:
        looks_japanese_text = bool(
            PET_INLINE_HEADER_RE.search(compact)
            or "\n" in compact
            or any(token in compact for token in ("名前：", "名前:", "狂犬病", "混合", "犬種：", "犬種:"))
        )
        if "|" in compact and not looks_japanese_text:
            pets = []
            for segment in split_pets(compact):
                parts = [part.strip() for part in segment.split("|")]
                parts += [""] * (7 - len(parts))
                pets.append(dict(zip(("PetName", "BreedCategory", "BreedName", "Gender", "BirthDate",
                                      "RabiesVaccinationDate", "MixedVaccinationDate"), parts[:7])))
            return pets
        return parse_sf_pet_text(compact)

    columns = {
        "PetName": _pet_field(row, "PetName", "Pet_Name__c", "ペット名"),
        "BreedCategory": _pet_field(row, "BreedCategory", "Pet_Breed_Category__c", "犬種の種別"),
        "BreedName": _pet_field(row, "BreedName", "Pet_Breed__c", "犬種名"),
        "Gender": _pet_field(row, "Gender", "Pet_Gender__c", "ペット性別"),
        "BirthDate": _pet_field(row, "BirthDate", "Pet_BirthDate__c", "ペット生年月日"),
        "RabiesVaccinationDate": _pet_field(row, "RabiesVaccinationDate", "Rabies_Vaccination_Date__c"),
        "MixedVaccinationDate": _pet_field(row, "MixedVaccinationDate", "Mixed_Vaccination_Date__c"),
    }
    count = len(columns["PetName"])
    return [{key: values[index] if index < len(values) else "" for key, values in columns.items()}
            for index in range(count)]


def customer_type(row):
    personal = value(row, "Account.IsPersonAccount", "IsPersonAccount", "個人取引先")
    if personal.lower() in ("true", "1", "yes", "個人"):
        return "個人"
    raw = value(row, "Account.Type", "AccountType", "取引先種別").lower()
    if raw in ("individual", "personal", "person", "個人", "個人取引先"):
        return "個人"
    if raw in ("corporate", "business", "company", "法人", "法人取引先"):
        return "法人"
    return ""


def next_number(values, prefix, width):
    numbers = []
    pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$")
    for raw in values:
        match = pattern.match((raw or "").strip())
        if match:
            numbers.append(int(match.group(1)))
    return max(numbers, default=0) + 1, width


def _division(existing, wellness_code="W"):
    division = (existing.get("BusinessDivision") or "").strip()
    if (wellness_code or "").upper() == "NW":
        return "建設・ドッグラン"
    return "建設・ドッグラン" if division == "建設" else "ドッグラン" if not division else division


def convert(rows, schema, existing_customers=None, existing_pets=None, run_id="SF-DOGRUN-001"):
    """Convert rows without network or filesystem side effects.

    Existing customer rows are matched by SalesforceId first, and when
    SalesforceId is not yet populated on existing SharePoint rows, by
    normalized customer name.  An existing construction customer or ``NW``
    customer is updated to ``建設・ドッグラン``; already dog-run customers with
    matching metadata are skipped, making a repeated import safe.
    """
    if not RUN_ID_RE.match(run_id):
        raise MigrationError("RUN_ID_INVALID")
    existing_customers = existing_customers or []
    existing_pets = existing_pets or []
    existing_by_sf = {str(item.get("SalesforceId", "")).upper(): item
                      for item in existing_customers if item.get("SalesforceId")}
    existing_by_name = {}
    for item in existing_customers:
        if item.get("SalesforceId"):
            continue
        key = normalize_name(item.get("Title") or item.get("NameNormalized") or "")
        if key:
            existing_by_name.setdefault(key, []).append(item)
    existing_pet_keys = {
        (str(item.get("SalesforceId", "")).upper(), (item.get("PetName") or "").strip())
        for item in existing_pets
        if item.get("SalesforceId") and item.get("PetName")
    }
    next_customer, customer_width = next_number((x.get("CustomerId", "") for x in existing_customers), "C", 4)
    next_pet, pet_width = next_number((x.get("PetId", "") for x in existing_pets), "PET-", 4)
    customers, pets, updates, issues = [], [], [], []
    counts = Counter(input_rows=len(rows))
    seen_sf = set()

    def issue(row_number, code, field="", kind="warning", ref=""):
        issues.append(OrderedDict(row=row_number, code=code, field=field, kind=kind, ref=ref))

    for row_number, row in enumerate(rows, start=2):
        sfid = value(row, "SalesforceId", "ExternalId", "Account.ExternalId__c", "Account.WellnessId__c",
                     "Account.ExternalID_Account__c", "Account.Id", "外部ID", "外部ID（取引先/個人取引先）").upper()
        title = value(row, "Account.Name", "Name", "取引先名")
        wellness = value(row, "CustomerType", "CustomerType__c", "Account.CustomerType__c",
                         "顧客分類", "個人取引先: 顧客分類", "Contact.LeadType__c").upper()
        email = value(row, "Email", "PC_EMAIL", "メール", "個人取引先: メール")
        if not sfid:
            issue(row_number, "SALESFORCE_ID_MISSING", "SalesforceId", "error")
            counts["rejected_rows"] += 1
            continue
        if not SF_ID_RE.match(sfid):
            issue(row_number, "SALESFORCE_ID_INVALID", "SalesforceId", "error", sfid)
            counts["rejected_rows"] += 1
            continue
        if wellness not in ("W", "NW"):
            issue(row_number, "NOT_WELLNESS_CUSTOMER", "CustomerType", "warning", sfid)
            counts["skipped_not_wellness"] += 1
            continue
        if not title:
            issue(row_number, "CUSTOMER_TITLE_MISSING", "Title", "error", sfid)
            counts["rejected_rows"] += 1
            continue
        if sfid in seen_sf:
            issue(row_number, "DUPLICATE_SALESFORCE_ID_INPUT", "SalesforceId", "warning", sfid)
            counts["skipped_duplicate_input"] += 1
            continue
        seen_sf.add(sfid)

        existing = existing_by_sf.get(sfid)
        if existing is None:
            candidates = existing_by_name.get(normalize_name(title), [])
            if candidates:
                existing = candidates.pop(0)

        target_division = _division(existing or {}, wellness)
        if existing and (existing.get("BusinessDivision") or "") in ("ドッグラン", "建設・ドッグラン"):
            already_has_sfid = bool((existing.get("SalesforceId") or "").strip())
            already_has_email = (not email) or bool((existing.get("Email") or "").strip())
            if already_has_sfid and already_has_email and (existing.get("BusinessDivision") or "") == target_division:
                issue(row_number, "ALREADY_IMPORTED", "SalesforceId", "warning", sfid)
                counts["skipped_existing"] += 1
                continue
        if existing:
            customer_id = existing.get("CustomerId", "")
            if not customer_id:
                issue(row_number, "EXISTING_CUSTOMER_ID_MISSING", "CustomerId", "error", sfid)
                counts["rejected_rows"] += 1
                continue
            update = OrderedDict(CustomerId=customer_id, SalesforceId=sfid,
                                 BusinessDivision=target_division)
            if email and not (existing.get("Email") or "").strip():
                update["Email"] = email
            if existing.get("Id") is not None:
                update["Id"] = existing["Id"]
            updates.append(update)
            if target_division == "建設・ドッグラン":
                counts["merged_construction_customers"] += 1
            else:
                counts["updated_existing_customers"] += 1
        else:
            customer_id = f"C{next_customer:0{customer_width}d}"
            next_customer += 1
            customer = OrderedDict((column, "") for column in schema["CustomersV1"]["columns"])
            customer.update(Title=title, CustomerId=customer_id, CustomerType=customer_type(row),
                            SalesforceId=sfid, Email=email, BusinessDivision=target_division, RunId=run_id)
            customers.append(customer)
            counts["new_customers"] += 1

        for parsed in parse_pets(row):
            if not parsed["PetName"]:
                issue(row_number, "PET_NAME_MISSING", "PetName", "warning", sfid)
                continue
            if (sfid, parsed["PetName"]) in existing_pet_keys:
                counts["skipped_existing_pets"] += 1
                continue
            existing_pet_keys.add((sfid, parsed["PetName"]))
            pet = OrderedDict((column, "") for column in schema["PetInfo"]["columns"])
            pet.update(Title=parsed["PetName"], PetId=f"PET-{next_pet:0{pet_width}d}", Customer=customer_id,
                       CustomerCode=customer_id, PetName=parsed["PetName"], BreedCategory=parsed["BreedCategory"],
                       BreedName=parsed["BreedName"], Gender=parsed["Gender"], Notes=parsed.get("Notes", ""),
                       SalesforceId=sfid, RunId=run_id)
            for field in ("BirthDate", "RabiesVaccinationDate", "MixedVaccinationDate"):
                pet[field], error = parse_date(parsed[field])
                if error:
                    issue(row_number, error, field, "warning", sfid)
            pets.append(pet)
            next_pet += 1

    for list_name, list_rows in (("CustomersV1", customers), ("PetInfo", pets)):
        expected = schema[list_name]["columns"]
        if any(list(item.keys()) != expected for item in list_rows):
            raise MigrationError("OUTPUT_COLUMNS_MISMATCH", list_name)
    counts["customers"] = len(customers)
    counts["pets"] = len(pets)
    report = OrderedDict(tool="sf_dogrun_to_crm", mode="dry-run", run_id=run_id,
                         counts=OrderedDict(sorted(counts.items())), issues=issues,
                         updates=updates)
    return {"CustomersV1": customers, "PetInfo": pets}, report


def write_csv(path, columns, rows):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_outputs(out_dir, outputs, report, schema, overwrite=False):
    out_dir = Path(out_dir)
    names = (OUT_CUSTOMERS, OUT_PETS, OUT_REPORT)
    existing = [name for name in names if (out_dir / name).exists()]
    if existing and not overwrite:
        raise MigrationError("OUTPUT_EXISTS", ",".join(existing))
    out_dir.mkdir(parents=True, exist_ok=True)
    write_csv(out_dir / OUT_CUSTOMERS, schema["CustomersV1"]["columns"], outputs["CustomersV1"])
    write_csv(out_dir / OUT_PETS, schema["PetInfo"]["columns"], outputs["PetInfo"])
    (out_dir / OUT_REPORT).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _nonempty_payload(item):
    """Omit blank strings and None so SharePoint REST accepts typed fields."""
    return {key: val for key, val in item.items() if val not in ("", None)}


class SharePointClient:
    """Small REST client, intentionally restricted to the two target lists."""
    def __init__(self, site_url, access_token, list_titles=None):
        self.site_url = site_url.rstrip("/")
        self.access_token = access_token
        # CLI callers use schema internal names; REST GetByTitle needs the
        # actual SharePoint list title on the target site.
        self.list_titles = dict(list_titles or {"CustomersV1": "顧客V1", "PetInfo": "ペット情報"})

    def _list_path(self, list_name):
        title = self.list_titles.get(list_name, list_name)
        return f"/_api/web/lists/getbytitle('{quote(title, safe='')}')"

    def _resolve_url(self, url_or_path):
        if url_or_path.startswith("/"):
            return self.site_url + url_or_path
        if url_or_path.startswith(self.site_url + "/"):
            return url_or_path
        raise MigrationError("SHAREPOINT_NEXT_LINK_OUT_OF_SCOPE", url_or_path)

    def _request(self, method, relative_or_full_url, data=None, extra_headers=None):
        headers = {"Accept": "application/json;odata=nometadata", "Authorization": f"Bearer {self.access_token}"}
        if extra_headers:
            headers.update(extra_headers)
        if data is not None:
            headers["Content-Type"] = "application/json; charset=utf-8"
            data = json.dumps(data, ensure_ascii=False).encode("utf-8")
        request = Request(self._resolve_url(relative_or_full_url), data=data, headers=headers, method=method)
        try:
            with urlopen(request, timeout=30) as response:
                raw = response.read().decode("utf-8").strip()
                return json.loads(raw) if raw else {}
        except HTTPError as error:
            detail = ""
            try:
                detail = error.read().decode("utf-8", errors="replace").strip()[:300]
            except OSError:
                pass
            raise MigrationError("SHAREPOINT_REQUEST_FAILED", f"{error} {detail}".strip()) from error
        except (URLError, OSError) as error:
            raise MigrationError("SHAREPOINT_REQUEST_FAILED", str(error)) from error

    def list_items(self, list_name, fields, page_size=5000):
        query = quote(",".join(fields), safe=",")
        next_url = f"{self._list_path(list_name)}/items?$select={query}&$top={int(page_size)}"
        items = []
        while next_url:
            payload = self._request("GET", next_url)
            items.extend(payload.get("value", []))
            next_url = payload.get("odata.nextLink") or payload.get("@odata.nextLink")
        return items

    def create(self, list_name, item):
        return self._request("POST", f"{self._list_path(list_name)}/items", _nonempty_payload(item))

    def update(self, list_name, item_id, item):
        self._request(
            "PATCH",
            f"{self._list_path(list_name)}/items({item_id})",
            _nonempty_payload(item),
            extra_headers={"IF-MATCH": "*"},
        )


def apply(client, outputs, report):
    """Write converted rows, then merge only the known construction customers.

    CSV output keeps ``Customer`` as the business key for auditability.  REST
    writes must instead use ``CustomerId`` (the numeric SharePoint lookup ID),
    so newly created customer responses are used to resolve each PetInfo row.
    """
    lookup_ids = {update["CustomerId"]: update["Id"] for update in report["updates"]
                  if update.get("Id") is not None}
    for customer in outputs["CustomersV1"]:
        created = client.create("CustomersV1", _nonempty_payload(customer)) or {}
        if created.get("Id") is None:
            raise MigrationError("SHAREPOINT_CREATED_CUSTOMER_ID_MISSING", customer["CustomerId"])
        lookup_ids[customer["CustomerId"]] = created["Id"]
    for update in report["updates"]:
        if "Id" not in update:
            raise MigrationError("EXISTING_SHAREPOINT_ITEM_ID_MISSING", update["CustomerId"])
        patch = {"BusinessDivision": update["BusinessDivision"]}
        if update.get("SalesforceId"):
            patch["SalesforceId"] = update["SalesforceId"]
        if update.get("Email"):
            patch["Email"] = update["Email"]
        client.update("CustomersV1", update["Id"], patch)
    for pet in outputs["PetInfo"]:
        lookup_id = lookup_ids.get(pet["CustomerCode"])
        if lookup_id is None:
            raise MigrationError("PET_CUSTOMER_LOOKUP_UNRESOLVED", pet["CustomerCode"])
        payload = _nonempty_payload(pet)
        payload.pop("Customer", None)
        payload["CustomerId"] = lookup_id
        client.create("PetInfo", payload)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Salesforce Wellness顧客・ペットをCRMへ移行")
    parser.add_argument("--input", required=True, help="Salesforce Wellness CSV")
    parser.add_argument("--out-dir", required=True, help="変換CSVとレポートの出力先")
    parser.add_argument("--existing-customers", help="既存CustomersV1のCSVエクスポート（dry-run用）")
    parser.add_argument("--existing-pets", help="既存PetInfoのCSVエクスポート（dry-run用）")
    parser.add_argument("--run-id", default="SF-DOGRUN-001")
    parser.add_argument("--schema", default=str(DEFAULT_SCHEMA))
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--apply", action="store_true", help="SharePoint REST APIへ書き込む")
    parser.add_argument("--site-url", help="SharePoint site URL（--apply時必須）")
    parser.add_argument("--access-token", help="Microsoft Entra bearer token（未指定時 SP_ACCESS_TOKEN）")
    args = parser.parse_args(argv)
    try:
        schema = load_schema(args.schema)
        _, rows = read_input(args.input)
        existing = read_existing_customers(args.existing_customers) if args.existing_customers else []
        existing_pets = read_existing_customers(args.existing_pets) if args.existing_pets else []
        client = None
        if args.apply:
            token = args.access_token or os.environ.get("SP_ACCESS_TOKEN")
            if not args.site_url or not token:
                raise MigrationError("APPLY_CREDENTIALS_REQUIRED", "--site-url and --access-token or SP_ACCESS_TOKEN")
            client = SharePointClient(args.site_url, token)
            existing = client.list_items(
                "CustomersV1",
                ["Id", "CustomerId", "Title", "NameNormalized", "SalesforceId", "Email", "BusinessDivision"],
            )
            existing_pets = client.list_items("PetInfo", ["PetId", "SalesforceId", "PetName"])
        outputs, report = convert(rows, schema, existing, existing_pets, args.run_id)
        if client:
            apply(client, outputs, report)
            report["mode"] = "apply"
        write_outputs(args.out_dir, outputs, report, schema, args.overwrite)
    except MigrationError as error:
        print(f"ERROR {error}", file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError) as error:
        print(f"ERROR {type(error).__name__}", file=sys.stderr)
        return 2
    print(f"{'apply' if args.apply else 'dry-run'} OK: customers={len(outputs['CustomersV1'])} pets={len(outputs['PetInfo'])} issues={len(report['issues'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
