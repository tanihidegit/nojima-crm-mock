"""商談 → 物件 紐づけ台帳 CSV を生成する（OFFLINE・ネットワークなし・SharePoint 非更新）。

Flow 07（契約済→成約同期）は Opportunities.PropertyCode と Contracts の物件ID の一致を要求するが、
系統A（商談起点）の成約商談には PropertyCode が無い。顧客＋成約工事から物件を照合し、
Opportunities.PropertyCode / Property(Lookup) を後続の別承認ステップで埋めるための台帳を作る。

入力（いずれも SharePoint export CSV）:
  --opportunities  OpportunityId, CustomerCode, Outcome, PropertyCode(任意)
  --properties     PropertyId, CustomerCode
  --works          WorkId, CustomerCode, PropertyCode, OpportunityCode(任意)
出力（--out-dir・リポジトリ外必須）: opp_property_ledger.csv（確定のみ）, unmatched.csv（保留・理由付き）, summary.json。

安全方針（fail-closed）。対象は Outcome=成約 の商談のみ。確定の根拠は強い順に
  1. WORK_OPPORTUNITY_CODE : WorkHistory.OpportunityCode が当該商談を指す工事の物件が 1 つに定まる
  2. WORK_CUSTOMER         : 同一顧客の工事（他商談に紐づくものを除く）の物件が 1 つに定まる
  3. CUSTOMER_SINGLE_PROPERTY : 顧客の物件が 1 件のみ
2・3 は顧客の成約商談が 1 件のみの場合に限る。物件の CustomerCode が商談と不一致、複数候補、
既存 PropertyCode と矛盾するものは台帳に出さず unmatched.csv に保留する。自動推測はしない。
"""
import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

try:
    from tools.opportunity_import.build_opp_ledger import read_csv, write, repo_root
except ImportError:  # スクリプト直接実行
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from tools.opportunity_import.build_opp_ledger import read_csv, write, repo_root

OPP_ID = re.compile(r"^OPP-\d{5,}$")
WON = "成約"
LEDGER_FIELDS = ("opportunity_id", "customer_code", "property_code", "basis")
UNMATCHED_FIELDS = ("opportunity_id", "reason", "candidates")


def s(row, key):
    return (row.get(key) or "").strip()


def build_property_ledger(opps, props, works):
    """戻り値 (ledger[{opportunity_id,customer_code,property_code,basis}], unmatched, stats)。"""
    prop_cust = {s(p, "PropertyId"): s(p, "CustomerCode") for p in props if s(p, "PropertyId")}
    props_by_cust = defaultdict(set)
    for pid, c in prop_cust.items():
        props_by_cust[c].add(pid)
    won = [o for o in opps if s(o, "Outcome") == WON]
    won_count = Counter(s(o, "CustomerCode") for o in won)
    ledger, unmatched, stats = [], [], Counter()

    def hold(oid, reason, cands=()):
        unmatched.append({"opportunity_id": oid, "reason": reason, "candidates": ";".join(sorted(cands))})

    for o in won:
        oid, cust, cur = s(o, "OpportunityId"), s(o, "CustomerCode"), s(o, "PropertyCode")
        if not OPP_ID.match(oid):
            hold(oid, "BAD_OPPORTUNITY_ID")
            continue
        if not cust:
            hold(oid, "NO_CUSTOMER_CODE")
            continue
        if cur:
            if prop_cust.get(cur) == cust:
                stats["already_linked"] += 1
            else:
                hold(oid, "EXISTING_PROPERTY_CONFLICT", [cur])
            continue
        direct = {s(w, "PropertyCode") for w in works if s(w, "OpportunityCode") == oid} - {""}
        if direct:
            cands, basis = direct, "WORK_OPPORTUNITY_CODE"
        else:
            if won_count[cust] > 1:
                hold(oid, "MULTIPLE_WON_OPPS_NO_DIRECT_LINK")
                continue
            by_work = {s(w, "PropertyCode") for w in works
                       if s(w, "CustomerCode") == cust and s(w, "OpportunityCode") in ("", oid)} - {""}
            if by_work:
                cands, basis = by_work, "WORK_CUSTOMER"
            else:
                cands, basis = props_by_cust.get(cust, set()), "CUSTOMER_SINGLE_PROPERTY"
        if not cands:
            hold(oid, "NO_PROPERTY")
        elif len(cands) > 1:
            hold(oid, "AMBIGUOUS_PROPERTY", cands)
        else:
            pid = next(iter(cands))
            if prop_cust.get(pid) != cust:
                hold(oid, "PROPERTY_CUSTOMER_MISMATCH", [pid])
            else:
                ledger.append({"opportunity_id": oid, "customer_code": cust, "property_code": pid, "basis": basis})
    stats["won_opportunities"] = len(won)
    return ledger, unmatched, stats


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--opportunities", required=True)
    ap.add_argument("--properties", required=True)
    ap.add_argument("--works", required=True)
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args(argv)
    out = Path(a.out_dir).resolve()
    try:
        out.relative_to(repo_root())
        print("REFUSED: --out-dir はリポジトリ外にしてください（実データ・PII 混入防止）", file=sys.stderr)
        return 2
    except ValueError:
        pass
    ledger, unmatched, stats = build_property_ledger(
        read_csv(a.opportunities), read_csv(a.properties), read_csv(a.works))
    out.mkdir(parents=True, exist_ok=True)
    write(out / "opp_property_ledger.csv", ledger, LEDGER_FIELDS)
    write(out / "unmatched.csv", unmatched, UNMATCHED_FIELDS)
    summary = {"won_opportunities": stats["won_opportunities"], "already_linked": stats["already_linked"],
               "ledger_rows": len(ledger), "ledger_basis": dict(Counter(r["basis"] for r in ledger)),
               "unmatched": len(unmatched), "unmatched_reasons": dict(Counter(u["reason"] for u in unmatched))}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
