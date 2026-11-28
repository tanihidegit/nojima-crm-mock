"""CRM 利用 KPI の集計(ローカル・dry-run 専用)。標準ライブラリのみ。

SharePoint / M365 への通信は一切しない。入力はローカル CSV(provisioning/sample 形式)だけ。
  * 利用度 KPI: アクセスイベント CSV(--events。Purview 監査ログ等のエクスポート想定)から算出
  * 業務 KPI  : customers / work_history / activity_logs の CSV から算出

Run:
  python -I tools/kpi/compute_kpi.py --from 2026-04-01 --to 2026-07-31 --json out.json --md out.md
"""
import argparse
import csv
from collections import Counter, defaultdict
from datetime import date, timedelta
import json
from pathlib import Path
import sys
from typing import Dict, Iterable, List, Optional

ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = ROOT / "provisioning" / "sample"

EVENT_SEARCH = "customer_search"
EVENT_CARD_UPDATE = "card_update"


def read_csv(path: Path) -> List[Dict[str, str]]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def parse_date(value: str) -> Optional[date]:
    """'YYYY-MM-DD' または 'YYYY-MM-DDTHH:MM:SS' を date に。空・不正は None。"""
    value = (value or "").strip()
    if len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def in_period(d: Optional[date], start: date, end: date) -> bool:
    return d is not None and start <= d <= end


def pct(num: int, den: int) -> Optional[float]:
    return round(num * 100.0 / den, 1) if den else None


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def usage_kpis(events: Iterable[Dict[str, str]], start: date, end: date) -> dict:
    """events 列: Timestamp, User, EventType(view/customer_search/card_update)。"""
    rows = []
    for e in events:
        d = parse_date(e.get("Timestamp", ""))
        user = (e.get("User") or "").strip()
        if in_period(d, start, end) and user:
            rows.append((d, user, (e.get("EventType") or "").strip()))
    days = (end - start).days + 1
    by_day_users: Dict[date, set] = defaultdict(set)
    for d, u, _ in rows:
        by_day_users[d].add(u)
    wau = {u for d, u, _ in rows if d > end - timedelta(days=7)}
    mau = {u for d, u, _ in rows if d > end - timedelta(days=30)}
    active_days_by_user: Counter = Counter()
    for users in by_day_users.values():
        for u in users:
            active_days_by_user[u] += 1
    searches = sum(1 for _, _, t in rows if t == EVENT_SEARCH)
    updates = sum(1 for _, _, t in rows if t == EVENT_CARD_UPDATE)
    return {
        "dau_last_day": len(by_day_users.get(end, set())),
        "dau_avg": round(sum(len(v) for v in by_day_users.values()) / days, 2),
        "wau": len(wau),
        "mau": len(mau),
        "active_users_in_period": len({u for _, u, _ in rows}),
        "active_days_by_user": dict(sorted(active_days_by_user.items())),
        "customer_search_total": searches,
        "customer_search_per_day": round(searches / days, 2),
        "card_update_total": updates,
        "card_update_per_day": round(updates / days, 2),
    }


def activity_kpis(activities: List[Dict[str, str]], start: date, end: date) -> dict:
    rows = [a for a in activities if in_period(parse_date(a.get("ActivityDateTime", "")), start, end)]
    per_week: Counter = Counter()
    for a in rows:
        per_week[week_start(parse_date(a["ActivityDateTime"])).isoformat()] += 1
    weeks = max(1, ((end - start).days + 1 + 6) // 7)
    per_customer = Counter(a.get("CustomerId", "") for a in rows if a.get("CustomerId"))
    return {
        "activity_total": len(rows),
        "activity_per_week_avg": round(len(rows) / weeks, 2),
        "activity_by_week": dict(sorted(per_week.items())),
        "activity_density_by_customer": dict(sorted(per_customer.items(), key=lambda kv: (-kv[1], kv[0]))),
        "activity_by_type": dict(sorted(Counter(a.get("ActivityType", "") for a in rows).items())),
    }


def business_kpis(customers, work, activities, start: date, end: date) -> dict:
    """契約転換率 = 期間内に商談または契約した顧客のうち、期間内に契約(契約活動 or ContractSignedOn)した顧客の割合。"""
    acts = [a for a in activities if in_period(parse_date(a.get("ActivityDateTime", "")), start, end)]
    negotiated = {a["CustomerId"] for a in acts if a.get("ActivityType") == "商談" and a.get("CustomerId")}
    contracted = {a["CustomerId"] for a in acts if a.get("ActivityType") == "契約" and a.get("CustomerId")}
    for w in work:
        if in_period(parse_date(w.get("ContractSignedOn", "")), start, end) and w.get("Customer"):
            contracted.add(w["Customer"])
    # 商談記録なしで契約だけ記録された顧客も分母に含め、転換率が 100% を超えないようにする
    funnel = negotiated | contracted

    durations = []
    for w in work:
        s, c = parse_date(w.get("StartDate", "")), parse_date(w.get("CompletedOn", ""))
        if s and c and c >= s and in_period(c, start, end):
            durations.append((c - s).days)

    rep_stats: Dict[str, dict] = {}

    def rep_row(name: str) -> dict:
        return rep_stats.setdefault(name, {"works_completed": 0, "amount_completed": 0, "activities": 0})

    for w in work:
        rep = (w.get("AssignedTo") or "").strip()
        if rep and in_period(parse_date(w.get("CompletedOn", "")), start, end):
            r = rep_row(rep)
            r["works_completed"] += 1
            try:
                r["amount_completed"] += int(float(w.get("Amount") or 0))
            except ValueError:
                pass
    for a in acts:
        rep = (a.get("AssignedTo") or "").strip()
        if rep:
            rep_row(rep)["activities"] += 1

    return {
        "negotiation_customers": len(negotiated),
        "contract_customers": len(contracted),
        "contract_conversion_pct": pct(len(contracted), len(funnel)),
        "completed_works": len(durations),
        "avg_duration_days": round(sum(durations) / len(durations), 1) if durations else None,
        "customer_status_counts": dict(sorted(Counter(c.get("CustomerStatus", "") for c in customers).items())),
        "rep_performance": dict(sorted(rep_stats.items())),
    }


def compute(start: date, end: date, sample_dir: Path = SAMPLE_DIR, events_path: Optional[Path] = None) -> dict:
    if end < start:
        raise ValueError("--to は --from 以降の日付にしてください")
    customers = read_csv(sample_dir / "customers.csv")
    work = read_csv(sample_dir / "work_history.csv")
    activities = read_csv(sample_dir / "activity_logs.csv")
    result = {
        "meta": {"period_from": start.isoformat(), "period_to": end.isoformat(), "dry_run": True,
                 "source_dir": sample_dir.name, "note": "ローカルCSVのみ。SharePoint/M365へは通信しない"},
        "business": business_kpis(customers, work, activities, start, end),
        "activity": activity_kpis(activities, start, end),
        "usage": None,
    }
    if events_path is not None:
        result["usage"] = usage_kpis(read_csv(events_path), start, end)
    return result


def _fmt(v, unit: str) -> str:
    return "—(データなし)" if v is None else f"{v}{unit}"


def render_markdown(r: dict) -> str:
    m, b, a, u = r["meta"], r["business"], r["activity"], r["usage"]
    L = [f"# CRM 利用 KPI レポート({m['period_from']} 〜 {m['period_to']})", "",
         "> dry-run: ローカル CSV のみから集計。実機(SharePoint/M365)には接続していません。", "",
         "## 利用度 KPI", ""]
    if u is None:
        L.append("アクセスイベント CSV 未指定のため未計測(`--events` で指定)。")
    else:
        L += ["| 指標 | 値 |", "|---|---|",
              f"| DAU(最終日) | {u['dau_last_day']} |", f"| DAU(期間平均) | {u['dau_avg']} |",
              f"| WAU | {u['wau']} |", f"| MAU | {u['mau']} |",
              f"| 顧客検索回数/日 | {u['customer_search_per_day']} |",
              f"| カード更新回数/日 | {u['card_update_per_day']} |"]
    L += ["", "## 活動ログ", "", f"- 登録件数: {a['activity_total']} 件(週平均 {a['activity_per_week_avg']} 件)", "",
          "| 週(月曜起点) | 件数 |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in a["activity_by_week"].items()]
    L += ["", "## 業務 KPI", "", "| 指標 | 値 |", "|---|---|",
          f"| 商談した顧客数 | {b['negotiation_customers']} |", f"| 契約した顧客数 | {b['contract_customers']} |",
          f"| 契約転換率 | {_fmt(b['contract_conversion_pct'], '%')} |",
          f"| 完成引渡済の工事数 | {b['completed_works']} |", f"| 平均工期 | {_fmt(b['avg_duration_days'], '日')} |",
          "", "### 担当営業別", "", "| 担当営業 | 完成工事 | 完成金額 | 活動件数 |", "|---|---|---|---|"]
    for rep, s in b["rep_performance"].items():
        L.append(f"| {rep} | {s['works_completed']} | {s['amount_completed']:,} | {s['activities']} |")
    L += ["", "### 顧客別活動密度(上位10)", "", "| 顧客ID | 活動件数 |", "|---|---|"]
    for cid, n in list(a["activity_density_by_customer"].items())[:10]:
        L.append(f"| {cid} | {n} |")
    return "\n".join(L) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="CRM 利用 KPI 集計(ローカル dry-run)")
    p.add_argument("--from", dest="start", required=True, help="期間開始 YYYY-MM-DD")
    p.add_argument("--to", dest="end", required=True, help="期間終了 YYYY-MM-DD")
    p.add_argument("--sample-dir", type=Path, default=SAMPLE_DIR, help="customers/work_history/activity_logs の CSV 置き場")
    p.add_argument("--events", type=Path, default=None, help="アクセスイベント CSV(Timestamp,User,EventType)")
    p.add_argument("--json", type=Path, default=None, help="JSON 出力先")
    p.add_argument("--md", type=Path, default=None, help="Markdown 出力先")
    args = p.parse_args(argv)
    try:
        start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
        result = compute(start, end, args.sample_dir, args.events)
    except (ValueError, FileNotFoundError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if args.json:
        args.json.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.md:
        args.md.write_text(render_markdown(result), encoding="utf-8")
    if args.json or args.md:
        print(f"OK: KPI computed ({start}..{end}) dry-run")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
