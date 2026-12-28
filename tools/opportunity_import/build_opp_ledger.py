"""SF商談ID → CRM OpportunityId の外部台帳 CSV を生成する（OFFLINE・ネットワークなし）。

Opportunities に SalesforceId 列は無いため、商談名（Title）と取引先名の突合で対応付ける。
sf_lost_phase_update.py の --opp-ledger 入力（sf_opportunity_id,opportunity_id）を作るヘルパー。

入力:
  --history        SF 商談履歴レポート CSV（商談名, 商談 ID, 取引先名 列）。同一商談の複数行は 1 件に集約。
  --opportunities  SharePoint Opportunities の export CSV（OpportunityId, Title, CustomerCode 列）。
  --customers      任意。顧客 export CSV（CustomerId, Title 列）。同名商談の取引先名による絞り込み用。
  --prior-phase    任意。商談ID 列を持つ CSV（lost_opportunity_prior_phase.csv）。指定時はその SF ID のみ対象。
出力（--out-dir・リポジトリ外必須）: opp_ledger.csv（確定のみ）, unmatched.csv（保留・理由付き。氏名/商談名なし）, summary.json。

安全方針（fail-closed）: 商談名の正規化後キーが SF 側・CRM 側ともちょうど 1 件の場合のみ確定。
複数候補は取引先名（--customers 必須）で 1 件に絞れた場合のみ確定。曖昧・未突合・既に別 SF ID に使用済みの
OpportunityId は台帳に出さず unmatched.csv に保留する。自動推測はしない。
"""
import argparse
import csv
import json
import re
import subprocess
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

SF_ID = re.compile(r"^[0-9A-Za-z]{15,18}$")
OPP_ID = re.compile(r"^OPP-\d{5,}$")
SUFFIX = re.compile(r"\s*/\s*[^/]*$")      # 末尾の「 / 7.契約」「 / 失注」等のフェーズ表記（SF 側は時点で変わる）
LEDGER_FIELDS = ("sf_opportunity_id", "opportunity_id")
UNMATCHED_FIELDS = ("sf_opportunity_id", "reason", "candidates")


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def norm(s):
    """NFKC・空白/中点除去・小文字化。"""
    s = unicodedata.normalize("NFKC", s or "")
    return re.sub(r"[\s　・･·,，、.．]", "", s).lower()


def title_key(title):
    t = unicodedata.normalize("NFKC", title or "").strip()
    return norm(SUFFIX.sub("", t, count=1))


def collect_sf(history, only_ids=None):
    """履歴 CSV を SF 商談ID 単位に集約。戻り値 {sf_id: {"key","account","conflict"}}（出現順）。"""
    out = {}
    for r in history:
        sf = (r.get("商談 ID") or r.get("商談ID") or "").strip()
        if not sf or (only_ids is not None and sf not in only_ids):
            continue
        key, acct = title_key(r.get("商談名")), norm(r.get("取引先名"))
        cur = out.setdefault(sf, {"key": key, "account": acct, "conflict": False})
        if cur["key"] != key:
            cur["conflict"] = True     # 同一 SF ID で名前が食い違う（改名等）。名前突合不能のため保留
    return out


def build_ledger(sf_map, opps, cust_names=None, only_ids=None):
    """戻り値 (ledger{sf:opp}, unmatched[{sf_opportunity_id,reason,candidates}])。"""
    by_key, bad_opp = defaultdict(list), 0
    for o in opps:
        oid = (o.get("OpportunityId") or "").strip()
        if not OPP_ID.match(oid):
            bad_opp += 1
            continue
        by_key[title_key(o.get("Title"))].append(o)
    sf_key_count = Counter(v["key"] for v in sf_map.values())
    ledger, unmatched = {}, []

    def hold(sf, reason, cands=()):
        unmatched.append({"sf_opportunity_id": sf, "reason": reason, "candidates": ";".join(sorted(cands))})

    for sf, v in sf_map.items():
        if not SF_ID.match(sf):
            hold(sf, "BAD_SF_OPP_ID")
            continue
        if v["conflict"] or not v["key"]:
            hold(sf, "SF_NAME_CONFLICT_OR_EMPTY")
            continue
        cands = by_key.get(v["key"], [])
        if not cands:
            hold(sf, "NO_MATCH")
            continue
        if len(cands) > 1 or sf_key_count[v["key"]] > 1:
            # 同名が複数: 取引先名で絞り込む（顧客名が分かる場合のみ）
            pick = [o for o in cands if cust_names and v["account"]
                    and cust_names.get((o.get("CustomerCode") or "").strip()) == v["account"]]
            if len(pick) == 1 and not any(w["account"] == v["account"] and s != sf
                                          for s, w in sf_map.items() if w["key"] == v["key"]):
                cands = pick
            else:
                hold(sf, "AMBIGUOUS_NAME", [(o.get("OpportunityId") or "").strip() for o in cands])
                continue
        ledger[sf] = cands[0]["OpportunityId"].strip()
    used = Counter(ledger.values())
    for sf in [s for s, o in ledger.items() if used[o] > 1]:   # 1 OpportunityId に複数 SF ID は全て保留
        hold(sf, "OPP_CLAIMED_BY_MULTIPLE_SF", [ledger.pop(sf)])
    return ledger, unmatched, bad_opp


def repo_root():
    return Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip()).resolve()


def write(path, rows, fields):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--history", required=True)
    ap.add_argument("--opportunities", required=True)
    ap.add_argument("--customers")
    ap.add_argument("--prior-phase")
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args(argv)
    out = Path(a.out_dir).resolve()
    try:
        out.relative_to(repo_root())
        print("REFUSED: --out-dir はリポジトリ外にしてください（実データ・PII 混入防止）", file=sys.stderr)
        return 2
    except ValueError:
        pass
    only = None
    if a.prior_phase:
        only = {(r.get("商談ID") or "").strip() for r in read_csv(a.prior_phase)} - {""}
    cust = None
    if a.customers:
        cust = {(r.get("CustomerId") or "").strip(): norm(r.get("Title") or r.get("NameNormalized"))
                for r in read_csv(a.customers)}
    sf_map = collect_sf(read_csv(a.history), only)
    ledger, unmatched, bad_opp = build_ledger(sf_map, read_csv(a.opportunities), cust, only)
    missing = len(only - set(sf_map)) if only is not None else 0
    out.mkdir(parents=True, exist_ok=True)
    write(out / "opp_ledger.csv", [{"sf_opportunity_id": k, "opportunity_id": v} for k, v in ledger.items()], LEDGER_FIELDS)
    write(out / "unmatched.csv", unmatched, UNMATCHED_FIELDS)
    summary = {"sf_opportunities": len(sf_map), "ledger_rows": len(ledger), "unmatched": len(unmatched),
               "unmatched_reasons": dict(Counter(u["reason"] for u in unmatched)),
               "prior_phase_ids_not_in_history": missing, "bad_opportunity_rows": bad_opp}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
