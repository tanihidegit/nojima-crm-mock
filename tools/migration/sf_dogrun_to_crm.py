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
DATE_RE = re.compile(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[T ].*)?$")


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


def split_pets(raw):
    return [part.strip() for part in (raw or "").split(";") if part.strip()]


def _pet_field(row, *names):
    return split_pets(value(row, *names))


def parse_pets(row):
    """Parse both supported export shapes.

    Either use semicolon-delimited parallel columns (``PetName``,
    ``PetBreedName`` ...), or ``PetInfo`` where each pet is a
    ``name|size|breed|gender|birth|rabies|mixed`` segment.  Empty values are
    retained in parallel columns so later fields stay aligned.
    """
    compact = value(row, "PetInfo", "PetInfo__c", "ペット情報")
    if compact:
        pets = []
        for segment in split_pets(compact):
            parts = [part.strip() for part in segment.split("|")]
            parts += [""] * (7 - len(parts))
            pets.append(dict(zip(("PetName", "BreedCategory", "BreedName", "Gender", "BirthDate",
                                  "RabiesVaccinationDate", "MixedVaccinationDate"), parts[:7])))
        return pets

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


def _division(existing):
    division = (existing.get("BusinessDivision") or "").strip()
    return "建設・ドッグラン" if division == "建設" else "ドッグラン" if not division else division


def convert(rows, schema, existing_customers=None, existing_pets=None, run_id="SF-DOGRUN-001"):
    """Convert rows without network or filesystem side effects.

    Existing customer rows are keyed by SalesforceId.  An existing construction
    customer is updated to ``建設・ドッグラン``; any already dog-run customer is
    skipped, making a repeated import safe at the customer level.
    """
    if not RUN_ID_RE.match(run_id):
        raise MigrationError("RUN_ID_INVALID")
    existing_customers = existing_customers or []
    existing_pets = existing_pets or []
    existing_by_sf = {str(item.get("SalesforceId", "")).upper(): item
                      for item in existing_customers if item.get("SalesforceId")}
    next_customer, customer_width = next_number((x.get("CustomerId", "") for x in existing_customers), "C", 4)
    next_pet, pet_width = next_number((x.get("PetId", "") for x in existing_pets), "PET-", 4)
    customers, pets, updates, issues = [], [], [], []
    counts = Counter(input_rows=len(rows))
    seen_sf = set()

    def issue(row_number, code, field="", kind="warning", ref=""):
        issues.append(OrderedDict(row=row_number, code=code, field=field, kind=kind, ref=ref))

    for row_number, row in enumerate(rows, start=2):
        sfid = value(row, "SalesforceId", "ExternalId", "Account.ExternalId__c", "Account.WellnessId__c",
                     "Account.Id", "外部ID").upper()
        title = value(row, "Account.Name", "Name", "取引先名")
        wellness = value(row, "CustomerType", "CustomerType__c", "Account.CustomerType__c")
        if not sfid:
            issue(row_number, "SALESFORCE_ID_MISSING", "SalesforceId", "error")
            counts["rejected_rows"] += 1
            continue
        if not SF_ID_RE.match(sfid):
            issue(row_number, "SALESFORCE_ID_INVALID", "SalesforceId", "error", sfid)
            counts["rejected_rows"] += 1
            continue
        if wellness.upper() != "W":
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
        if existing and (existing.get("BusinessDivision") or "") in ("ドッグラン", "建設・ドッグラン"):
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
                                 BusinessDivision=_division(existing))
            if existing.get("Id") is not None:
                update["Id"] = existing["Id"]
            updates.append(update)
            counts["merged_construction_customers"] += 1
        else:
            customer_id = f"C{next_customer:0{customer_width}d}"
            next_customer += 1
            customer = OrderedDict((column, "") for column in schema["CustomersV1"]["columns"])
            customer.update(Title=title, CustomerId=customer_id, CustomerType=customer_type(row),
                            SalesforceId=sfid, BusinessDivision="ドッグラン", RunId=run_id)
            customers.append(customer)
            counts["new_customers"] += 1

        for parsed in parse_pets(row):
            if not parsed["PetName"]:
                issue(row_number, "PET_NAME_MISSING", "PetName", "warning", sfid)
                continue
            pet = OrderedDict((column, "") for column in schema["PetInfo"]["columns"])
            pet.update(Title=parsed["PetName"], PetId=f"PET-{next_pet:0{pet_width}d}", Customer=customer_id,
                       CustomerCode=customer_id, PetName=parsed["PetName"], BreedCategory=parsed["BreedCategory"],
                       BreedName=parsed["BreedName"], Gender=parsed["Gender"], SalesforceId=sfid, RunId=run_id)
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
        client.update("CustomersV1", update["Id"], {"BusinessDivision": update["BusinessDivision"]})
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
            existing = client.list_items("CustomersV1", ["Id", "CustomerId", "SalesforceId", "BusinessDivision"])
            existing_pets = client.list_items("PetInfo", ["PetId"])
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
