"""Offline monthly-closing aggregation and guarded state transitions.

This module is deliberately in-memory and uses only the Python standard library.
Dates without an offset are interpreted as JST wall-clock values, per design.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

JST = timezone(timedelta(hours=9))
STATUSES = ("請求前", "請求中", "入金済", "一部入金", "未入金", "取消")
UNPAID = {"請求中", "未入金", "一部入金"}
SNAPSHOT_FIELDS = ("PaymentId", "WorkCode", "CustomerCode", "Amount", "ReceivedAmount",
                   "PaymentStatus", "DueDate", "InvoiceDate", "ReceivedDate")


def _month(value):
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value + "-01") if len(value) == 7 else date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("対象年月は YYYY-MM または YYYY-MM-DD で指定してください") from exc
    if isinstance(value, datetime):
        value = value.astimezone(JST).date() if value.tzinfo else value.date()
    if not isinstance(value, date):
        raise TypeError("対象年月は date または ISO 文字列で指定してください")
    return date(value.year, value.month, 1)


def _date(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone(JST).date()
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("日付形式が不正です: " + value) from exc
        return parsed.astimezone(JST).date() if parsed.tzinfo else parsed.date()
    raise TypeError("日付は date/datetime/ISO文字列/空欄で指定してください")


def _amount(value):
    if value in (None, ""):
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("金額が数値ではありません") from exc
    if not amount.is_finite() or amount < 0:
        raise ValueError("金額は有限の0以上で指定してください")
    return amount


def _month_end(month):
    month = _month(month)
    return date(month.year + (month.month == 12), month.month % 12 + 1, 1) - timedelta(days=1)


def summarize(payments, closing_month, *, as_of=None):
    """Return monthly totals, exception rows, and immutable end-of-month snapshots.

    Due-month planned totals and ReceivedDate-month receipts are intentionally
    independent. R1 is status-based with no due-date cutoff; R2 is due by month-end.
    """
    month = _month(closing_month)
    end = _month_end(month)
    if as_of == "":
        raise ValueError("as_of に空文字列は指定できません")
    as_of = _date(as_of) if as_of is not None else datetime.now(JST).date()
    due_counts, due_amounts = Counter(), defaultdict(Decimal)
    receipt_counts, receipt_amounts = Counter(), defaultdict(Decimal)
    status_counts, status_amounts = Counter(), defaultdict(Decimal)
    r1 = r2 = Decimal("0")
    overdue = []
    exceptions = []
    snapshots = []
    seen = set()
    for raw in payments:
        row = dict(raw)
        pid = row.get("PaymentId")
        if not isinstance(pid, str) or not pid.strip():
            raise ValueError("PaymentId は必須です")
        if pid in seen:
            raise ValueError("PaymentId が重複しています: " + pid)
        seen.add(pid)
        status = row.get("PaymentStatus")
        if status not in STATUSES:
            raise ValueError("PaymentStatus が schema の選択肢外です: " + str(status))
        due = _date(row.get("DueDate"))
        received_date = _date(row.get("ReceivedDate"))
        amount = _amount(row.get("Amount"))
        received = _amount(row.get("ReceivedAmount"))
        reason = []
        if due is None:
            reason.append("DueDate未入力")
        if amount is None or amount == 0:
            reason.append("Amount未入力または0")
        workcode = row.get("WorkCode")
        if not isinstance(workcode, str) or not workcode.strip():
            reason.append("WorkCode未入力")
        snapshot = {field: row.get(field) for field in SNAPSHOT_FIELDS}
        snapshot["MonthEndSnapshotDate"] = end.isoformat()
        snapshots.append(snapshot)
        if reason and status != "取消":
            exceptions.append({"PaymentId": pid, "reasons": reason})
            continue
        if status == "取消":
            continue
        status_counts[status] += 1
        if amount is not None:
            status_amounts[status] += amount
        if due and due.strftime("%Y-%m") == month.strftime("%Y-%m"):
            due_counts[status] += 1
            if amount is not None:
                due_amounts[status] += amount
        if received_date and received_date.strftime("%Y-%m") == month.strftime("%Y-%m"):
            receipt_counts[status] += 1
            receipt_amounts[status] += received or Decimal("0")
        if amount is not None and status in UNPAID:
            balance = max(amount - (received or Decimal("0")), Decimal("0"))
            if due is not None and due < as_of and balance > 0:
                overdue.append(pid)
            if received is None or received < amount:
                r1 += balance
            if due is not None and due <= end:
                r2 += balance
    return {
        "closing_month": month.strftime("%Y-%m"),
        "month_end": end.isoformat(),
        "status_counts": dict(status_counts),
        "status_amounts": dict(status_amounts),
        "due_month_counts": dict(due_counts),
        "due_month_amounts": dict(due_amounts),
        "received_month_counts": dict(receipt_counts),
        "received_month_amounts": dict(receipt_amounts),
        "kpi_r1_unpaid_balance": r1,
        "kpi_r2_overdue_balance": r2,
        "overdue_payment_ids": overdue,
        "exceptions": exceptions,
        "snapshots": snapshots,
    }


def validate_transition(payment, *, invoice_issued, invoice_date, due_date,
                        workcode_valid=True, duplicate_suspected=False,
                        expected_etag=None):
    """Fail closed and return a safe update patch, or raise ValueError."""
    if not isinstance(payment, dict):
        raise TypeError("payment は dict が必要です")
    if expected_etag is not None and payment.get("ETag") != expected_etag:
        raise ValueError("ETag不一致。再取得して条件を再判定してください")
    if payment.get("PaymentStatus") != "請求前":
        raise ValueError("請求前以外の状態は遷移対象外です")
    if invoice_issued is not True:
        raise ValueError("請求書発行確認がないため状態変更できません")
    received_amount = _amount(payment.get("ReceivedAmount"))
    if payment.get("InvoiceDate") or payment.get("ReceivedDate") or received_amount not in (None, Decimal("0")):
        raise ValueError("請求前なのに請求日または入金情報設定済みの不変条件違反です")
    if not workcode_valid:
        raise ValueError("WorkCode不整合のため要確認です")
    if duplicate_suspected:
        raise ValueError("重複疑いのため要確認です")
    if _amount(payment.get("Amount")) in (None, Decimal("0")):
        raise ValueError("Amount未入力または0のため遷移できません")
    workcode = payment.get("WorkCode")
    if not isinstance(workcode, str) or not workcode.strip():
        raise ValueError("WorkCode未入力のため遷移できません")
    invoice, due = _date(invoice_date), _date(due_date)
    if invoice is None or due is None:
        raise ValueError("InvoiceDate と DueDate が必須です")
    original_due = _date(payment.get("DueDate"))
    if original_due and due != original_due:
        raise ValueError("DueDateの変更は承認済みの確定値として明示してください")
    return {"PaymentStatus": "請求中", "InvoiceDate": invoice.isoformat(),
            "DueDate": due.isoformat()}


class ClosingRun:
    """In-memory ledger with per-row idempotency and resumable partial failure."""
    def __init__(self, payments):
        self.payments = {}
        for row in payments:
            if not isinstance(row, dict):
                raise ValueError("Payments 行は dict が必要です")
            pid = row.get("PaymentId")
            if not isinstance(pid, str) or not pid.strip():
                raise ValueError("PaymentId は空白でない文字列が必要です")
            self.payments[pid] = deepcopy(row)
        if len(self.payments) != len(payments):
            raise ValueError("PaymentId が重複しています")
        self.ledger = {}

    def execute(self, closing_month, run_id, *, issued_ids=(), invoice_date=None,
                due_dates=None, fail_at=None, expected_etags=None,
                workcode_validator=None, duplicate_ids=()):
        month = _month(closing_month).strftime("%Y-%m")
        if not isinstance(run_id, str) or not run_id.strip():
            raise ValueError("run_id は必須です")
        key = (month, run_id)
        entry = self.ledger.setdefault(key, {"completed": set(), "errors": {}, "status": "running"})
        issued, due_dates = set(issued_ids), due_dates or {}
        expected_etags, duplicate_ids = expected_etags or {}, set(duplicate_ids)
        candidates = sorted(self.payments.values(), key=lambda row: row["PaymentId"])
        processed = 0
        for row in candidates:
            pid = row["PaymentId"]
            if pid in entry["completed"]:
                continue
            if pid not in issued or row.get("PaymentStatus") != "請求前":
                # Prior errors are resolved when an operator withdraws the row
                # or it is no longer in a billable state (including cancellation).
                entry["errors"].pop(pid, None)
                continue
            try:
                approved_due = due_dates.get(pid, row.get("DueDate"))
                due = _date(approved_due)
            except (TypeError, ValueError) as exc:
                entry["errors"][pid] = "DueDate parse error: " + str(exc)
                entry["status"] = "partial_failure"
                continue
            if due is None:
                entry["errors"][pid] = "DueDate未入力。確定済み due_dates が必要です"
                entry["status"] = "partial_failure"
                continue
            if due > _month_end(month):
                entry["errors"].pop(pid, None)
                continue
            if fail_at is not None and processed == fail_at:
                entry["status"] = "partial_failure"
                entry["errors"][pid] = "simulated failure"
                return self.result(key)
            try:
                workcode_valid = True
                if workcode_validator is not None:
                    workcode_valid = workcode_validator(row.get("WorkCode")) is True
                patch = validate_transition(row, invoice_issued=True,
                    invoice_date=invoice_date, due_date=approved_due,
                    workcode_valid=workcode_valid, duplicate_suspected=pid in duplicate_ids,
                    expected_etag=expected_etags.get(pid))
            except (TypeError, ValueError) as exc:
                entry["errors"][pid] = str(exc)
                continue
            row.update(patch)
            entry["completed"].add(pid)
            entry["errors"].pop(pid, None)
            processed += 1
        entry["status"] = "completed" if not entry["errors"] else "partial_failure"
        return self.result(key)

    def result(self, key):
        entry = self.ledger[key]
        return {"status": entry["status"], "completed_ids": sorted(entry["completed"]),
                "errors": dict(entry["errors"])}
