"""過去取込の着工行に物件の竣工年月日を反映する。既定は CSV だけのオフライン照合。"""
import argparse
import csv
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import urllib.parse
import urllib.request

from tools.customer_import import sp_staged_apply as sp
from tools.customer_import.sp_staged_apply import SafeError
from tools.powerapps.built_age_band_sync import JST, PROPERTIES_LIST_GUID, SANDBOX_SITE, parse_completion_date_jst
from tools.sandbox_client import operator_lock

ROOT = Path(__file__).resolve().parents[2]
MAX_UPDATES = 160
LIST_IDS = {"Properties": PROPERTIES_LIST_GUID, "WorkHistory": "37f87192-e9ee-43cc-9260-83211c84a63e"}
PATHS = {"Properties": "List", "WorkHistory": "List1"}
COLUMNS = {
    "Properties": ("PropertyId", "CompletionDate"),
    "WorkHistory": ("WorkId", "PropertyCode", "WorkStatus", "Source", "CompletedOn", "StartDate", "OpportunityCode"),
}
PLAN_FIELDS = ("action", "WorkId", "PropertyCode", "WorkStatus", "CompletedOn")
SKIP_FIELDS = ("action", "WorkId", "PropertyCode", "reason")
ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|[+-](?:0[0-9]|1[0-3]):[0-5][0-9]|[+-]14:00))?")


def read_export(path, name):
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        header = reader.fieldnames or []
        if len(set(header)) != len(header) or not set(COLUMNS[name]).issubset(header):
            raise SafeError("CSV_HEADER_INVALID")
        rows = []
        for row in reader:
            if None in row or None in row.values():
                raise SafeError("CSV_ROW_INVALID")
            rows.append({key: row[key] for key in COLUMNS[name]})
        return rows


def handover_time(raw, today):
    if not isinstance(raw, str) or not ISO_DATE.fullmatch(raw):
        return None
    try:
        day = parse_completion_date_jst(raw)
    except OverflowError:
        return None
    if day and date(1900, 1, 1) <= day <= today:
        return day.isoformat() + "T00:00:00Z"
    return None


def key(value):
    # Count ambiguous keys conservatively, but only join exact, unpadded IDs.
    return value.strip().casefold() if isinstance(value, str) else ""


def valid_id(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value)


def ineligible(work):
    if work.get("Source") != "過去取込":
        return "SOURCE"
    if work.get("WorkStatus") != "着工":
        return "STATUS"
    for field in ("CompletedOn", "StartDate", "OpportunityCode"):
        if work.get(field) not in (None, ""):
            return field + "_SET"
    return ""


def build_plan(properties, works, today):
    """Match across both complete exports, including protected rows in duplicate counts."""
    prop_counts = Counter(key(p.get("PropertyId")) for p in properties)
    work_counts = Counter(key(w.get("PropertyCode")) for w in works)
    work_ids = Counter(key(w.get("WorkId")) for w in works)
    by_id = {p["PropertyId"]: p for p in properties if valid_id(p.get("PropertyId"))}
    updates, skipped = [], []
    for work in works:
        wid, code = work.get("WorkId"), work.get("PropertyCode")
        reason = ineligible(work)
        if not reason:
            if not valid_id(wid) or work_ids[key(wid)] != 1:
                reason = "INVALID_OR_DUPLICATE_WORK_ID"
            elif not valid_id(code) or code not in by_id:
                reason = "NO_PROPERTY"
            elif prop_counts[key(code)] != 1 or work_counts[key(code)] != 1:
                reason = "NOT_ONE_TO_ONE"
            else:
                raw = by_id[code].get("CompletionDate")
                target = handover_time(raw, today)
                if not target:
                    reason = "NO_COMPLETION_DATE" if raw in (None, "") else "INVALID_COMPLETION_DATE"
        if reason:
            skipped.append({"action": "SKIP", "WorkId": wid if valid_id(wid) else "",
                            "PropertyCode": code if valid_id(code) else "", "reason": reason})
        else:
            updates.append({"action": "UPDATE", "WorkId": wid, "PropertyCode": code,
                            "WorkStatus": "引き渡し", "CompletedOn": target})
    return sorted(updates, key=lambda row: row["WorkId"]), skipped


def csv_bytes(columns, rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8-sig")


def output_directory(path, *, apply=False):
    out = Path(path).resolve()
    if ROOT in (out, *out.parents) or any((p / ".git").exists() for p in (out, *out.parents)):
        raise SafeError("OUTPUT_IN_REPOSITORY")
    if out.exists() and any(out.iterdir()):
        raise SafeError("OUTPUT_NOT_EMPTY")
    if apply:
        # Do not create a directory through a link before the NTFS handle checks.
        original = Path(path)
        if ".." in original.parts:
            raise SafeError("OUTPUT_PATH_INVALID")
        for part in (original, *original.parents):
            if part.is_symlink() or (part.exists() and
                    getattr(part.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise SafeError("OUTPUT_PATH_INVALID")
    return out


@contextmanager
def private_directory(path):
    """Hold operator-only NTFS directory handles throughout apply (same policy as staged backup)."""
    handles = []
    try:
        if os.name == "nt":
            _, _, handles = operator_lock._validate_parent(os.path.join(path, "backup.json"))
            operator_lock._security(handles[-1])
        yield handles
    finally:
        for handle in reversed(handles):
            operator_lock.k32.CloseHandle(handle)


def persist(stream, raw):
    stream.write(raw)
    stream.flush()
    os.fsync(stream.fileno())


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")


class HandoverTransport(sp.UrllibGraphTransport):
    """Use staged-apply Graph URL, paging, timeout, no-proxy and no-redirect guards for two lists."""

    def __init__(self, token, site_id):
        if (os.environ.get("CRM_SANDBOX_LIVE") != sp.LIVE or any(os.environ.get(n) for n in sp.CI_ENV_NAMES)
                or not token):
            raise SafeError("LIVE_GATE_REJECTED")
        parts = site_id.split(",")
        if (len(parts) != 3 or parts[0] != urllib.parse.urlsplit(SANDBOX_SITE).hostname
                or not all(sp.GUID.fullmatch(v) for v in parts[1:])):
            raise SafeError("SITE_PIN_INVALID")
        from tools.sandbox_client import graph_client
        self._token, self.site_id, self.list_ids = token, site_id, LIST_IDS.copy()
        self._transport = graph_client.UrllibTransport(timeout=30, armed=graph_client._ARMED)
        self._transport._opener = urllib.request.build_opener(
            sp._NoProxyHandler(), self._transport._NoRedirect,
            graph_client._WatchedHTTPSHandler(lambda: self._transport._watchdog))

    def get(self, url):
        status, _, obj = self.request("GET", url)
        if status != 200:
            raise SafeError("READ_FAILED")
        return obj

    def verify_site_and_lists(self, expected_url):
        site = self.get("https://graph.microsoft.com/v1.0/sites/" + self.site_id + "?$select=id,webUrl")
        if site.get("id", "").casefold() != self.site_id.casefold() or site.get("webUrl") != expected_url:
            raise SafeError("SITE_PIN_MISMATCH")
        for name, guid in self.list_ids.items():
            base = self._url(name).rsplit("/items", 1)[0]
            info = self.get(base + "?$select=id,webUrl")
            if (info.get("id", "").casefold() != guid or
                    info.get("webUrl", "").rstrip("/") != expected_url + "/Lists/" + PATHS[name]):
                raise SafeError("LIST_PIN_MISMATCH")
            # Graph omits null fields. Confirm all columns exist before accepting an omitted value.
            if not set(COLUMNS[name]).issubset({c.get("name") for c in self.list_columns(name)}):
                raise SafeError("REQUIRED_COLUMN_MISSING")

    def get_item(self, name, item_id):
        return self.get(self._url(name) + "/" + item_id + "?$expand=fields($select=" + ",".join(COLUMNS[name]) + ")")


def item_id(item):
    value = str(item.get("id", ""))
    if not re.fullmatch("[1-9][0-9]*", value):
        raise SafeError("ITEM_ID_INVALID")
    return value


def etag(item):
    # An invalid annotation must never be masked by another version field.
    tag = item["@odata.etag"] if "@odata.etag" in item else item.get("etag") or item.get("eTag")
    if not isinstance(tag, str) or not re.fullmatch(r'(?:W/)?"(?!\*")[\x21\x23-\x7e]+"', tag):
        raise SafeError("ETAG_INVALID")
    return tag


def live_rows(transport, name):
    items = transport.list_all(name)
    if len({item_id(i) for i in items}) != len(items) or not all(isinstance(i.get("fields"), dict) for i in items):
        raise SafeError("INVALID_LIST_RESPONSE")
    return items


def prepare(transport, plan, today):
    props = live_rows(transport, "Properties")
    works = live_rows(transport, "WorkHistory")
    live, _ = build_plan([i["fields"] for i in props], [i["fields"] for i in works], today)
    candidates = {r["WorkId"]: r for r in live}
    by_work = {i["fields"]["WorkId"]: i for i in works if valid_id(i["fields"].get("WorkId"))}
    by_prop = {i["fields"]["PropertyId"]: i for i in props if valid_id(i["fields"].get("PropertyId"))}
    before, skipped = [], []
    for row in plan:
        wid, code = row["WorkId"], row["PropertyCode"]
        if candidates.get(wid) != row:
            skipped.append(wid)
            continue
        work = by_work[wid]
        before.append({"ID": item_id(work), "WorkId": wid, "PropertyCode": code,
                       "WorkStatus": work["fields"]["WorkStatus"], "CompletedOn": work["fields"].get("CompletedOn"),
                       "ETag": etag(work), "PropertyItemId": item_id(by_prop[code]), "target": row["CompletedOn"]})
    return before, skipped


def still_eligible(transport, old, today):
    prop = transport.get_item("Properties", old["PropertyItemId"])
    work = transport.get_item("WorkHistory", old["ID"])
    if item_id(prop) != old["PropertyItemId"] or item_id(work) != old["ID"]:
        raise SafeError("ITEM_PIN_MISMATCH")
    p, w = prop["fields"], work["fields"]
    return (not ineligible(w) and w.get("WorkId") == old["WorkId"]
            and w.get("PropertyCode") == p.get("PropertyId") == old["PropertyCode"]
            and handover_time(p.get("CompletionDate"), today) == old["target"]
            and etag(work) == old["ETag"])


def apply_updates(transport, plan, today, out, handles, summary):
    before, skipped = prepare(transport, plan, today)
    backup = json_bytes({"site": SANDBOX_SITE, "lists": LIST_IDS, "plan_sha256": summary["plan_sha256"],
                         "items": before})
    with sp._exclusive_open(out / "backup.json", True, handles) as stream:
        persist(stream, backup)
    summary["backup_sha256"] = sp.digest(backup)
    with sp._exclusive_open(out / "results.jsonl", True, handles) as log:
        def record(wid, action):
            persist(log, json_bytes({"WorkId": wid, "action": action}))

        for wid in skipped:
            record(wid, "SKIP_LIVE")
        for old in before:
            wid = old["WorkId"]
            if not still_eligible(transport, old, today):
                record(wid, "SKIP_CHANGED")
                continue
            record(wid, "PENDING")
            status, _, _ = transport.patch("WorkHistory", old["ID"],
                                           {"WorkStatus": "引き渡し", "CompletedOn": old["target"]}, old["ETag"])
            if status not in (200, 204):
                raise SafeError("ETAG_CONFLICT" if status == 412 else "PATCH_FAILED")
            record(wid, "APPLIED")
            summary["applied"] += 1
    summary["live_skipped"] = len(plan) - summary["applied"]


def execute(args, transport_factory):
    out = output_directory(args.out_dir, apply=args.apply)
    today = datetime.now(JST).date()
    plan, skipped = build_plan(read_export(args.properties, "Properties"),
                               read_export(args.work_history, "WorkHistory"), today)
    raw = csv_bytes(PLAN_FIELDS, plan)
    summary = {"mode": "apply" if args.apply else "dry-run", "date_jst": today.isoformat(),
               "updates": len(plan), "skipped": len(skipped), "applied": 0, "plan_sha256": sp.digest(raw),
               "skip_reasons": dict(Counter(row["reason"] for row in skipped))}
    if not args.apply:
        out.mkdir(parents=True, exist_ok=True, mode=0o700)
        for name, data in (("plan.csv", raw), ("skipped.csv", csv_bytes(SKIP_FIELDS, skipped)),
                           ("summary.json", json_bytes(summary))):
            with (out / name).open("xb") as stream:
                stream.write(data)
        return summary

    if not args.flows_off:
        raise SafeError("FLOWS_OFF_CONFIRMATION_REQUIRED")
    if args.expected_count != len(plan) or not 1 <= len(plan) <= MAX_UPDATES:
        raise SafeError("COUNT_MISMATCH_OR_LIMIT")
    if (args.plan_sha256 or "").lower() != summary["plan_sha256"]:
        raise SafeError("PLAN_MISMATCH")
    lock, pin = sp.execute_gate(args)
    if pin["url"] != SANDBOX_SITE:
        raise SafeError("SITE_PIN_MISMATCH")
    site_id = ",".join((urllib.parse.urlsplit(pin["url"]).hostname, pin["site_guid"].lower(), pin["web_guid"].lower()))
    with lock:
        transport = transport_factory(os.environ["CRM_GRAPH_TOKEN"], site_id)
        try:
            transport.verify_site_and_lists(pin["url"])
            # Inherit the operator-only Windows DACL, then verify the original path and its ACL.
            out.mkdir(parents=True, exist_ok=True)
            with private_directory(args.out_dir) as handles:
                apply_updates(transport, plan, today, out, handles, summary)
                with sp._exclusive_open(out / "summary.json", True, handles) as stream:
                    persist(stream, json_bytes(summary))
        finally:
            transport.disconnect()
    return summary


def main(argv=None, transport_factory=HandoverTransport):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--properties", required=True)
    parser.add_argument("--work-history", required=True)
    parser.add_argument("--out-dir", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--flows-off", action="store_true",
                        help="旧404・Flow 11・OPP2WORK（商談→工事 自動作成）の停止と下流フローの停止または対象除外を確認済み")
    parser.add_argument("--expected-count", type=int)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--pin")
    parser.add_argument("--pin-sha256")
    parser.add_argument("--approval")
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
        code = "UNEXPECTED"
    print(json.dumps({"status": "failed_closed", "error": code}), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
