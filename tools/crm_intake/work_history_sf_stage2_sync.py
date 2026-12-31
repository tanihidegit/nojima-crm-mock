"""Salesforce 物件情報の第2弾同期。既定は全入力をローカルだけで照合する。"""
import argparse
from collections import Counter
import csv
from datetime import datetime
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import stat
import sys
import unicodedata
import urllib.parse
import urllib.request

from tools.crm_intake.work_history_handover_sync import (
    HandoverTransport, JST, LIST_IDS as HANDOVER_IDS, ROOT, SANDBOX_SITE,
    csv_bytes, etag, handover_time, item_id, json_bytes, persist, private_directory, valid_id,
)
from tools.customer_import import sp_staged_apply as sp
from tools.customer_import.sp_staged_apply import SafeError
from tools.sandbox_client import operator_lock

WORK, OPP, CUSTOMER = "WorkHistory", "Opportunities", "CustomersV1"
ACT, SUB = "ActivityLogs", "SubcontractAssignments"
LIST_IDS = {
    WORK: HANDOVER_IDS[WORK],
    OPP: "a4717e2c-6ae4-4927-abcb-416e927bc396",
    CUSTOMER: "8cd9e8da-66bb-4d41-b9dd-a24b3779c35a",
    ACT: "4f48832b-dc51-4714-80cd-8520c51c1f35",
    SUB: "d6990040-8a88-45c0-bca2-70cd01689970",
}
PATHS = {WORK: "List1", OPP: OPP, CUSTOMER: "V1", ACT: ACT, SUB: SUB}
COLUMNS = {
    WORK: ("WorkId", "Title", "Source", "WorkStatus", "CustomerCode", "CustomerLookupId",
           "OpportunityCode", "OpportunityLookupId", "CompletedOn", "Amount"),
    OPP: ("OpportunityId", "CustomerCode", "WorkIdLookupId"),
    CUSTOMER: ("CustomerId",),
    ACT: ("WorkIdLookupId",),
    SUB: ("WorkLookupId",),
}
LOOKUPS = {WORK: {"Customer": CUSTOMER, "Opportunity": OPP},
           OPP: {"WorkId": WORK}, ACT: {"WorkId": WORK}, SUB: {"Work": WORK}}
SF_ID, TITLE, STATUS = "物件情報: ID", "物件情報: 物件情報名", "施工ステータス"
COMPLETE, BUILT = "完成年月日(デイレクター記載)", "築年月日"
AMOUNT, MODIFIED, DEAL = "契約金額[税抜]", "物件情報: 最終更新日", "商談名"
SF_COLUMNS = (SF_ID, TITLE, STATUS, COMPLETE, BUILT, AMOUNT, MODIFIED, DEAL, "削除フラグ")
PAST, TRANSFER, DONE = "過去取込", "Opportunity転記", "引き渡し"
ACTIVE = ("図面確定", "上棟", "大工完了")
MAX_UPDATES, MAX_CREATES, MAX_REPOINTS, MAX_RECYCLES = 102, 1, 44, 44
ACTIONS = ("UPDATE_WORK", "CREATE_WORK", "REPOINT_OPP", "RECYCLE_WORK")
EMPTY = (None, "")


def require(ok, code):
    if not ok:
        raise SafeError(code)


def external_path(value, output=False):
    path = Path(value)
    require(path.is_absolute() and ".." not in path.parts and "." not in str(value).replace("\\", "/").split("/")
            and not str(path).startswith(("\\\\", "//")),
            "PATH_INVALID")
    for part in (path, *path.parents):
        require(not part.is_symlink() and not (os.path.lexists(part) and
                getattr(part.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT),
                "PATH_INVALID")
        if os.name == "nt" and part.name:
            require(":" not in part.name and part.name == part.name.rstrip(". "), "PATH_INVALID")
    resolved = path.resolve()
    for part in (resolved, *resolved.parents):
        require(str(part).casefold() != str(ROOT).casefold() and not (part / ".git").exists(),
                "PATH_IN_REPOSITORY")
    if output:
        require(not path.exists() or (path.is_dir() and not any(path.iterdir())), "OUTPUT_NOT_EMPTY")
    else:
        require(path.is_file(), "INPUT_MISSING")
    return path


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=sp._unique_pairs,
                          parse_constant=lambda _: require(False, "INVALID_NUMBER"))
    except ValueError:
        raise SafeError("JSON_INVALID") from None


def read_csv(path, required=()):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        header = reader.fieldnames or []
        require(header and len(set(header)) == len(header) and set(required) <= set(header), "CSV_HEADER")
        rows = list(reader)
        require(all(None not in r and None not in r.values() for r in rows), "CSV_ROW")
        return rows


def shape(obj, keys):
    require(isinstance(obj, dict) and set(obj) == set(keys), "INVALID_SCHEMA")


def lookup_id(value):
    return item_id({"id": value})


def alias(row, *keys):
    values = [row[k] for k in keys if k in row]
    require(values and all(v == values[0] for v in values), "COLUMN_MISSING_OR_CONFLICT")
    return values[0]


def snapshot(name, rows, *, graph=False):
    """Normalize flat REST/CSV exports and Graph list items to the same comparison fields."""
    require(isinstance(rows, list), "EXPECTED_ARRAY")
    result = {}
    for raw in rows:
        require(isinstance(raw, dict), "INVALID_ROW")
        if graph:
            fields, iid = raw.get("fields"), item_id(raw)
            require(isinstance(fields, dict), "INVALID_GRAPH_FIELDS")
        else:
            fields, iid = raw, lookup_id(alias(raw, "Id", "ID", "id"))
        require(iid not in result, "DUPLICATE_ITEM")
        row = {"id": iid}
        for field in COLUMNS[name]:
            if field.endswith("LookupId"):
                base = field.removesuffix("LookupId")
                value = fields.get(field) if graph else alias(fields, field, base + "Id")
                row[field] = None if value in EMPTY else lookup_id(value)
            else:
                value = fields.get(field) if graph else alias(fields, field)
                require(value is None or isinstance(value, str) or
                        (field == "Amount" and type(value) in (int, float)), "INVALID_FIELD")
                row[field] = None if value in EMPTY else value
                if field == "Amount" and value not in EMPTY:
                    require(re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", str(value)), "BAD_EXISTING_AMOUNT")
                    row[field] = float(value)
        result[iid] = row
    return result


def read_snapshots(args):
    result = {}
    for name, value in ((WORK, args.work_history), (OPP, args.opportunities), (CUSTOMER, args.customers)):
        path = external_path(value)
        rows = read_csv(path) if path.suffix.lower() == ".csv" else read_json(path)
        result[name] = snapshot(name, rows)
    meta = read_json(external_path(args.lookups))
    require(isinstance(meta, dict) and isinstance(meta.get("lookupsToList1"), list), "MISSING_LOOKUPS")
    links = meta["lookupsToList1"]
    require(len(links) == 3, "LOOKUP_SCOPE")
    for name, key in ((OPP, None), (ACT, "actLogs"), (SUB, "subAssign")):
        if key:
            result[name] = snapshot(name, meta.get(key))
        entries = [r for r in links if r.get("listId") == LIST_IDS[name]]
        require(len(entries) == 1 and entries[0].get("field") in LOOKUPS[name]
                and entries[0].get("itemCount") == len(result[name]), "LOOKUP_SCOPE")
    return result


def index(rows, key):
    out = {}
    for row in rows:
        value = row[key]
        require(valid_id(value) and value not in out, "INVALID_OR_DUPLICATE_KEY")
        out[value] = row
    return out


def norm(value):
    return "".join(unicodedata.normalize("NFKC", value or "").casefold().split())


def day(raw, today):
    require(re.fullmatch(r"[0-9]{4}/[0-9]{2}/[0-9]{2}", raw), "DATE_INVALID")
    result = handover_time(raw.replace("/", "-"), today)
    require(result, "DATE_INVALID")
    return result


def amount_number(raw):
    require(re.fullmatch(r"-?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?", raw), "SF_AMOUNT_INVALID")
    value = Decimal(raw.replace(",", ""))
    require(abs(value) < 10 ** 15, "SF_AMOUNT_INVALID")
    number = int(value) if value == int(value) else float(value)
    require(Decimal(str(number)) == value, "SF_AMOUNT_INVALID")
    return number


def chosen(sf, decision, today):
    sid = decision["sf_id"]
    require(sid in sf and sf[sid]["削除フラグ"] == "0", "SF_UNAVAILABLE")
    row = sf[sid]
    # The approved mapping must account for every competing record on this deal.
    other = sorted(k for k, r in sf.items() if k != sid and r["削除フラグ"] == "0"
                   and norm(row[DEAL]) and norm(r[DEAL]) == norm(row[DEAL]))
    require(decision.get("supersedes", []) == other, "AMBIGUOUS_SF")
    if other:
        require(row[STATUS] == DONE and all(day(row[MODIFIED], today) > day(sf[k][MODIFIED], today)
                                             for k in other), "SF_NOT_LATEST")
    return row


def update_fields(work, rule, sf, today):
    require(work["CompletedOn"] is None and work["Source"] in (PAST, TRANSFER), "WORK_INELIGIBLE")
    if work["Source"] == PAST:
        require(work["WorkStatus"] == "着工" and not work["OpportunityCode"]
                and not work["OpportunityLookupId"], "PAST_INELIGIBLE")
    else:
        require(work["WorkStatus"] in ("デザイナー打合せ開始", "図面確定", "建築確認申請許可済み", "発注会完了",
                                      "デザイナー打合せ完了", "着工", "上棟", "大工完了"), "TRANSFER_INELIGIBLE")
    if rule["sf_id"] is None:
        require(work["Source"] == PAST and rule["date"] == "unlisted" and rule["status"] == DONE
                and not rule.get("supersedes"), "UNLISTED_INVALID")
        return {"WorkStatus": DONE}
    source = chosen(sf, rule, today)
    status = source[STATUS]
    require(status == rule["status"], "STATUS_MISMATCH")
    fields = {"WorkStatus": status}
    if status == DONE:
        if source[COMPLETE]:
            require(rule["date"] == "completion", "DATE_POLICY")
            fields["CompletedOn"] = day(source[COMPLETE], today)
        elif rule["date"] == "built":
            require(work["Source"] == PAST, "DATE_POLICY")
            fields["CompletedOn"] = day(source[BUILT], today)
        else:
            require(rule["date"] == "blank", "DATE_POLICY")
    else:
        require(work["Source"] == TRANSFER and status in ACTIVE and rule["date"] == "blank", "STATUS_INVALID")
        raw = source[AMOUNT]
        if work["Amount"] is None and raw:
            amount = amount_number(raw)
            if amount > 0:
                fields["Amount"] = amount
    return {k: v for k, v in fields.items() if work[k] != v}


def next_work_id(works, customers, code, customer_id, title):
    require(works and all(re.fullmatch(r"W[0-9]{5}", k) for k in works)
            and customers.get(code, {}).get("id") == customer_id, "CREATE_CONFLICT")
    for w in works.values():
        require(norm(w["Title"]) != norm(title) and w["CustomerCode"] != code
                and w["CustomerLookupId"] != customer_id, "CREATE_ALREADY_EXISTS")
    number = max(int(k[1:]) for k in works) + 1
    require(number <= 99999, "WORK_ID_EXHAUSTED")
    return f"W{number:05d}"


def create_fields(works, customers, rule, sf, today):
    shape(rule, ("sf_id", "customer", "class"))
    row = chosen(sf, rule, today)
    title, code = row[TITLE], rule["customer"]
    require(row[STATUS] == "図面確定" and norm(title) and code in customers
            and rule["class"] in ("通常", "小口"), "CREATE_INVALID")
    customer_id = customers[code]["id"]
    wid = next_work_id(works, customers, code, customer_id, title)
    return {"Title": title, "WorkId": wid, "CustomerCode": code, "CustomerLookupId": customer_id,
            "WorkClass": rule["class"], "WorkStatus": "図面確定", "Source": "システム入力"}


def references(rows, iid):
    return [r["id"] for r in rows[OPP].values() if r["WorkIdLookupId"] == iid]


def check_other_refs(rows, iid):
    for name in (ACT, SUB):
        require(not any(r[COLUMNS[name][0]] == iid for r in rows[name].values()), "OTHER_REFERENCE")


def build_plan(sf, rows, decisions, today):
    """Only the owner's exact mappings are eligible. Never infer pairs from names/addresses."""
    shape(decisions, ("updates", "creates", "pairs", "protected"))
    rules, creates, pairs, protected = (decisions[k] for k in ("updates", "creates", "pairs", "protected"))
    require(isinstance(rules, dict) and all(isinstance(x, list) for x in (creates, pairs, protected)),
            "DECISIONS_INVALID")
    require(len(creates) <= MAX_CREATES and len(pairs) <= min(MAX_REPOINTS, MAX_RECYCLES)
            and len(rules) <= MAX_UPDATES, "COUNT_LIMIT")
    works = index(rows[WORK].values(), "WorkId")
    customers = index(rows[CUSTOMER].values(), "CustomerId")
    opps = index(rows[OPP].values(), "OpportunityId")
    require(works and customers and sf and all(re.fullmatch(r"W[0-9]{5}", k) for k in works), "INVALID_WORK_IDS")
    for w in works.values():
        require(w["CustomerCode"] in customers and customers[w["CustomerCode"]]["id"] == w["CustomerLookupId"],
                "CUSTOMER_MISMATCH")
    require(len(set(protected)) == len(protected) and set(protected) <= rules.keys(), "PROTECTION_REQUIRED")
    updates, additions, repoints, recycles, skipped = [], [], [], [], []
    mapped = {}
    for wid, rule in sorted(rules.items()):
        shape(rule, {"sf_id", "customer", "date", "status"} | ({"supersedes"} if "supersedes" in rule else set()))
        require(wid in works and works[wid]["CustomerCode"] == rule["customer"], "WORK_MISMATCH")
        work = works[wid]
        if wid in protected:
            require(work["Source"] == TRANSFER and rule["status"] == DONE, "PROTECTED_CONTRACT")
        sid = rule["sf_id"]
        if sid is not None:
            require(sid not in mapped, "SF_REUSED")
            mapped[sid] = wid
        fields = update_fields(work, rule, sf, today)
        if fields:
            updates.append(dict(action=ACTIONS[0], WorkId=wid, id=work["id"], fields=fields, before=work, sf_id=sid))
        else:
            skipped.append(dict(WorkId=wid, reason="UNCHANGED"))
    # Reserve planned IDs, titles and customers without changing the snapshot used for pairs and skips.
    reserved = works.copy()
    for rule in creates:
        fields = create_fields(reserved, customers, rule, sf, today)
        require(rule["sf_id"] not in mapped, "SF_REUSED")
        reserved[fields["WorkId"]] = fields
        mapped[rule["sf_id"]] = fields["WorkId"]
        additions.append(dict(action=ACTIONS[1], WorkId=fields["WorkId"], fields=fields, sf_id=rule["sf_id"]))

    used = set()
    for pair in pairs:
        shape(pair, ("dup", "canonical", "opp", "dup_customer", "canonical_customer", "sf_id"))
        dup, canonical, code = pair["dup"], pair["canonical"], pair["opp"]
        require(not {dup, canonical}.intersection(protected), "PROTECTED_CONTRACT")
        require(dup in works and canonical in works and code in opps and dup not in rules
                and not used.intersection((dup, canonical)) and dup != canonical, "PAIR_INVALID")
        used.update((dup, canonical))
        old, keep, opp = works[dup], works[canonical], opps[code]
        require(old["Source"] == TRANSFER and keep["Source"] == PAST and not keep["OpportunityCode"]
                and not keep["OpportunityLookupId"] and old["CompletedOn"] is None
                and old["WorkStatus"] in ("デザイナー打合せ開始", "図面確定", "建築確認申請許可済み", "発注会完了")
                and old["CustomerCode"] == pair["dup_customer"] == opp["CustomerCode"]
                and keep["CustomerCode"] == pair["canonical_customer"], "PAIR_MISMATCH")
        require(old["OpportunityCode"] == code and old["OpportunityLookupId"] == opp["id"]
                and references(rows, old["id"]) == [opp["id"]] and not references(rows, keep["id"]),
                "OPPORTUNITY_REFERENCE")
        check_other_refs(rows, old["id"])
        sid = pair["sf_id"]
        require(chosen(sf, pair, today)[STATUS] == DONE, "PAIR_STATUS")
        if keep["WorkStatus"] == "着工":
            require(mapped.get(sid) == canonical, "CANONICAL_UPDATE_REQUIRED")
        else:
            require(keep["WorkStatus"] == DONE and sid not in mapped, "CANONICAL_INVALID")
            mapped[sid] = canonical
        base = dict(WorkId=dup, canonical=keep, duplicate=old, opportunity=opp, sf_id=sid)
        repoints.append(dict(base, action=ACTIONS[2], id=opp["id"], fields={"WorkIdLookupId": keep["id"]}))
        recycles.append(dict(base, action=ACTIONS[3], id=old["id"], fields={}))

    for wid, w in sorted(works.items()):
        if wid not in rules and wid not in used:
            require(not ((w["Source"] == PAST and w["WorkStatus"] == "着工")
                         or (w["Source"] == TRANSFER and w["WorkStatus"] != DONE)), "DECISION_REQUIRED")
            skipped.append(dict(WorkId=wid, reason="OUT_OF_SCOPE"))
    superseded = {sid for rule in rules.values() for sid in rule.get("supersedes", [])}
    require(not superseded.intersection(mapped), "SF_REUSED")
    for sid, source in sf.items():
        if source["削除フラグ"] == "0" and source[STATUS] in ACTIVE:
            require(sid in mapped or sid in superseded, "ACTIVE_SF_DECISION_REQUIRED")
    plan = updates + additions + sorted(repoints, key=lambda a: a["WorkId"]) + sorted(recycles, key=lambda a: a["WorkId"])
    return plan, skipped


class Transport:
    """Reuse the staged Graph client's guarded reads, creates and patches only."""

    def __init__(self, token, site_id):
        self.graph = HandoverTransport(token, site_id)
        self.graph.list_ids = LIST_IDS.copy()
        self._rest_token = os.environ.get("CRM_SHAREPOINT_TOKEN")

    def disconnect(self):
        self.graph.disconnect()
        self._rest_token = None

    def verify(self):
        site = self.graph.get("https://graph.microsoft.com/v1.0/sites/" + self.graph.site_id + "?$select=id,webUrl")
        require(site.get("id", "").lower() == self.graph.site_id and site.get("webUrl") == SANDBOX_SITE,
                "SITE_PIN_MISMATCH")
        for name, guid in LIST_IDS.items():
            base = self.graph._url(name).rsplit("/items", 1)[0]
            info = self.graph.get(base + "?$select=id,webUrl")
            require(info.get("id", "").lower() == guid and
                    info.get("webUrl", "").rstrip("/") == SANDBOX_SITE + "/Lists/" + PATHS[name], "LIST_PIN_MISMATCH")
            columns = {c["name"]: c for c in self.graph._list_pages(base + "/columns?$select=name,lookup")}
            expected = {c.removesuffix("LookupId") for c in COLUMNS[name]}
            if name == WORK:
                expected.add("WorkClass")
            require(expected <= columns.keys(), "REQUIRED_COLUMN_MISSING")
            for field, target in LOOKUPS.get(name, {}).items():
                lookup = columns[field].get("lookup") or {}
                require(lookup.get("listId", "").strip("{}").lower() == LIST_IDS[target]
                        and lookup.get("allowMultipleValues") is False, "LOOKUP_PIN_MISMATCH")

    def rows(self, name):
        url = self.graph._url(name) + "?$expand=fields($select=" + ",".join(COLUMNS[name]) + ")"
        return snapshot(name, self.graph._list_pages(url), graph=True)

    def get(self, name, iid):
        raw = self.graph.get(self.graph._url(name) + "/" + lookup_id(iid) + "?$expand=fields")
        require(item_id(raw) == iid, "ITEM_PIN_MISMATCH")
        etag(raw)
        return raw

    def patch(self, name, iid, fields, tag):
        status, _, _ = self.graph.patch(name, iid, fields, tag)
        require(status in (200, 204), "ETAG_CONFLICT" if status == 412 else "PATCH_FAILED")
        return {}

    def create(self, fields):
        status, _, data = self.graph.create(WORK, fields)
        require(status == 201, "CREATE_FAILED")
        return {"created_id": item_id(data)}

    def _rest(self, name, suffix, tag=None):
        # Only local constants and validated decimal item IDs form the URL. Never forward Graph credentials.
        url = SANDBOX_SITE + "/_api/web/lists(guid'" + LIST_IDS[name] + "')/items" + suffix
        headers = {"Authorization": "Bearer " + self._rest_token, "Accept": "application/json;odata=verbose"}
        if tag:
            headers["Content-Type"] = "application/json;odata=verbose"
            headers["If-Match"] = etag({"eTag": tag})
        request = urllib.request.Request(url, headers=headers, method="POST" if tag else "GET",
                                         data=b"" if tag else None)
        try:
            # Same bounded watchdog, disabled environment proxies and redirects as the Graph transport.
            status, _, body = self.graph._transport._send(request)
            require(status == 200, "ETAG_CONFLICT" if status == 412 else "SHAREPOINT_FAILED")
            data = json.loads(body, object_pairs_hook=sp._unique_pairs)["d"]
            require(isinstance(data, dict), "SHAREPOINT_INVALID")
            return data
        except SafeError:
            raise
        except Exception:
            raise SafeError("SHAREPOINT_INVALID") from None

    def rest_item(self, work):
        data = self._rest(WORK, "(" + lookup_id(work["id"]) + ")?$select=Id,WorkId,Source")
        require(lookup_id(data["Id"]) == work["id"] and data["WorkId"] == work["WorkId"]
                and data["Source"] == TRANSFER, "RECYCLE_SOURCE")
        return etag(data["__metadata"])

    def no_refs(self, iid, *, before_repoint=False):
        for name in ((ACT, SUB) if before_repoint else (OPP, ACT, SUB)):
            key = next(iter(LOOKUPS[name])) + "Id"
            result = self._rest(name, "?$select=Id&$top=1&$filter=" + key + "%20eq%20" + lookup_id(iid))
            require(result.get("results") == [] and "__next" not in result, "REFERENCE_REMAINS")

    def recycle(self, iid, tag):
        data = self._rest(WORK, "(" + lookup_id(iid) + ")/recycle()", tag)
        guid = data.get("Recycle")
        require(isinstance(guid, str) and sp.GUID.fullmatch(guid) and guid.replace("-", "").strip("0"),
                "RECYCLE_RESULT_INVALID")
        return {"recycle_id": guid}


def current(client, name, expected, saved=None):
    iid = expected["id"]
    raw = client.get(name, iid)
    require(snapshot(name, [raw], graph=True).get(iid) == expected, "ROW_CHANGED")
    if saved:
        require(etag(raw) == etag(saved), "ETAG_CHANGED")
    return raw


def prepare(client, plan):
    before, rest_tags = {}, {}
    for a in plan:
        if a["action"] == ACTIONS[0]:
            targets = [(WORK, a["before"])]
        elif a["action"] == ACTIONS[2]:
            targets = [(WORK, a["canonical"]), (WORK, a["duplicate"]), (OPP, a["opportunity"])]
            client.no_refs(a["duplicate"]["id"], before_repoint=True)
            rest_tags[a["id"]] = client.rest_item(a["duplicate"])
        else:
            continue
        for name, row in targets:
            key = name + "/" + row["id"]
            if key not in before:
                before[key] = current(client, name, row)
    return before, rest_tags


def apply_actions(client, plan, before, rest_tags, out, handles, summary):
    backup = json_bytes({"site": SANDBOX_SITE, "lists": LIST_IDS, "plan_sha256": summary["plan_sha256"],
                         "items": before, "rest_etags_by_opp": rest_tags})
    with sp._exclusive_open(out / "backup.json", True, handles) as stream:
        persist(stream, backup)
    summary["backup_sha256"] = sp.digest(backup)
    changed, moved = {}, {}
    with sp._exclusive_open(out / "results.jsonl", True, handles) as log:
        for seq, action in enumerate(plan, 1):
            kind, fields = action["action"], action["fields"]
            event = dict(sequence=seq, action=kind, WorkId=action["WorkId"], id=action.get("id"))
            if kind == ACTIONS[0]:
                iid = action["id"]
                raw = current(client, WORK, action["before"], before[WORK + "/" + iid])
                persist(log, json_bytes(dict(event, status="PENDING")))
                result = client.patch(WORK, iid, fields, etag(raw))
                changed[iid] = {**action["before"], **fields}
            elif kind == ACTIONS[1]:
                customers = index(client.rows(CUSTOMER).values(), "CustomerId")
                works = index(client.rows(WORK).values(), "WorkId")
                wid = next_work_id(works, customers, fields["CustomerCode"], fields["CustomerLookupId"], fields["Title"])
                require(wid == fields["WorkId"], "CREATE_CONFLICT")
                persist(log, json_bytes(dict(event, status="PENDING")))
                result = client.create(fields)
            else:
                keep, dup, opp = action["canonical"], action["duplicate"], action["opportunity"]
                kid, did, oid = keep["id"], dup["id"], opp["id"]
                expected = changed.get(kid, keep)
                require(expected["Source"] == PAST and expected["WorkStatus"] == DONE, "CANONICAL_NOT_READY")
                current(client, WORK, expected, None if kid in changed else before[WORK + "/" + kid])
                if kind == ACTIONS[2]:
                    current(client, WORK, dup, before[WORK + "/" + did])
                    require(opp["WorkIdLookupId"] == did and fields == {"WorkIdLookupId": kid}, "BAD_REPOINT")
                    raw = current(client, OPP, opp, before[OPP + "/" + oid])
                    persist(log, json_bytes(dict(event, status="PENDING")))
                    result = client.patch(OPP, oid, fields, etag(raw))
                    moved[oid] = kid
                else:
                    require(kind == ACTIONS[3] and moved.get(oid) == kid, "REPOINT_REQUIRED")
                    current(client, OPP, dict(opp, WorkIdLookupId=kid))
                    client.no_refs(did)
                    require(dup["Source"] == TRANSFER, "RECYCLE_SOURCE")
                    rest_tag = client.rest_item(dup)
                    require(rest_tag == rest_tags[oid], "ETAG_CHANGED")
                    current(client, WORK, dup, before[WORK + "/" + did])
                    persist(log, json_bytes(dict(event, status="PENDING")))
                    result = client.recycle(did, rest_tag)
            persist(log, json_bytes(dict(event, status="APPLIED", **result)))
            summary["applied"] += 1


def reports(plan, skipped, raw, summary):
    columns = ("action", "WorkId", "id", "sf_id", "canonical_id", "WorkStatus", "CompletedOn", "Amount")
    records = []
    for a in plan:
        record = {k: a.get(k) for k in columns[:4]}
        record["canonical_id"] = a.get("canonical", {}).get("id")
        record.update({k: a["fields"].get(k) for k in columns[5:]})
        records.append(record)
    return {"plan.json": raw, "plan.sha256": (summary["plan_sha256"] + "\n").encode("ascii"),
            "plan.csv": csv_bytes(columns, records),
            "skipped.csv": csv_bytes(("WorkId", "reason"), skipped), "summary.json": json_bytes(summary)}


def execute(args, factory):
    out = external_path(args.out_dir, output=True)
    today = datetime.now(JST).date()
    decisions = read_json(external_path(args.decisions))
    sf = index(read_csv(external_path(args.sf_csv), SF_COLUMNS), SF_ID)
    plan, skipped = build_plan(sf, read_snapshots(args), decisions, today)
    raw = json_bytes({"decisions_sha256": sp.digest(json_bytes(decisions)), "actions": plan})
    counts = Counter(a["action"] for a in plan)
    summary = dict(mode="apply" if args.apply else "dry-run", plan_sha256=sp.digest(raw),
                   counts={k: counts[k] for k in ACTIONS}, skipped=len(skipped), applied=0)
    if not args.apply:
        out.mkdir(parents=True, exist_ok=True, mode=0o700)
        for name, data in reports(plan, skipped, raw, summary).items():
            with (out / name).open("xb") as stream:
                persist(stream, data)
        return summary

    require(args.flows_off, "FLOWS_OFF_REQUIRED")
    require(plan and args.expected_summary and args.plan_sha256, "APPROVED_PLAN_REQUIRED")
    approved = read_json(external_path(args.expected_summary))
    require(approved == dict(summary, mode="dry-run") and args.plan_sha256.lower() == summary["plan_sha256"],
            "PLAN_OR_COUNT_MISMATCH")
    require(args.pin, "PIN_REQUIRED")
    external_path(args.pin)
    lock, pin = sp.execute_gate(args, expected_lists=LIST_IDS)
    require(pin["url"] == SANDBOX_SITE, "SITE_PIN_MISMATCH")
    if counts["RECYCLE_WORK"]:
        require(os.environ.get("CRM_SHAREPOINT_TOKEN"), "SHAREPOINT_TOKEN_REQUIRED")
    site_id = ",".join((urllib.parse.urlsplit(SANDBOX_SITE).hostname, pin["site_guid"].lower(), pin["web_guid"].lower()))
    with lock:
        client = factory(os.environ["CRM_GRAPH_TOKEN"], site_id)
        try:
            client.verify()
            live = {name: client.rows(name) for name in LIST_IDS}
            require(build_plan(sf, live, decisions, today) == (plan, skipped), "LIVE_PLAN_CHANGED")
            before, rest_tags = prepare(client, plan)
            external_path(args.out_dir, output=True)
            out.mkdir(parents=True, exist_ok=True)
            with private_directory(args.out_dir) as handles:
                apply_actions(client, plan, before, rest_tags, out, handles, summary)
                with sp._exclusive_open(out / "summary.json", True, handles) as stream:
                    persist(stream, json_bytes(summary))
        finally:
            client.disconnect()
    return summary


def main(argv=None, transport_factory=Transport):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("sf-csv", "work-history", "opportunities", "customers", "decisions", "lookups", "out-dir"):
        parser.add_argument("--" + flag, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--flows-off", action="store_true",
                        help="Flow 11・OPP2WORK・旧404・Flow 08 の全停止確認必須。Flow 11 が ON だと"
                             "引き渡し行の空の CompletedOn に当日日付が自動打刻される危険があります。")
    for flag in ("expected-summary", "plan-sha256", "pin", "pin-sha256", "approval"):
        parser.add_argument("--" + flag)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(execute(args, transport_factory), sort_keys=True))
        return 0
    except SafeError as exc:
        code = str(exc)
    except operator_lock.LockCleanupError:
        code = "LOCK_CLEANUP_FAILED_ACTION_MAY_HAVE_COMPLETED"
    except operator_lock.LockError:
        code = "LOCK_REJECTED"
    except (OSError, csv.Error, UnicodeError):
        code = "FILE_OR_IO_ERROR"
    except Exception:
        code = "INVALID_INPUT_OR_RESPONSE"
    print(json.dumps({"status": "failed_closed", "error": code}), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
