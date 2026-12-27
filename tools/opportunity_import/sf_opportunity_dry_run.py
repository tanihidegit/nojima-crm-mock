"""Salesforce 商談エクスポート → 商談(Opportunities) 取込の OFFLINE dry-run。

ネットワーク接続なし・SharePoint へは書き込まない。出力は --out-dir（リポジトリ外必須）に置く。
Salesforce ID は lists.json に列を作らず、外部台帳（CSV）で OpportunityId と対応付ける
（docs/mapping/SALESFORCE_TO_CRM_MAPPING.md）。

入力:
  --csv          SF 商談レポート CSV（16列）
  --account-map  SF取引先ID → CRM CustomerId の台帳 CSV（列: sf_account_id,customer_id）。顧客取込ワーカーの成果物。
  --opp-ledger   既存の SF商談ID → OpportunityId 台帳 CSV（列: sf_opportunity_id,opportunity_id）。省略可。
出力: plan.csv（投入可）, review.csv（手動確認・保留。理由付き）, ledger_pending.csv, summary.json（PII なし）。
自動上書きはしない。曖昧一致は review.csv に出すだけ。
"""
import argparse
import csv
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

PHASES = ("1.資料請求/問い合わせ", "2.初回接客", "3.資金計画", "4.土地提案/決定",
          "5.プラン申込/概算見積り", "6.プラン修正/本見積り", "7.契約")
# Phase は SF 準拠 1〜7 のみ（schema 変更なし）。終端状態は Outcome で表す（独立レビュー指摘1）。
# SF の「失注」は直前フェーズが CSV に無い（既存契約: 失注時は直前 Phase を保持）。推測で Phase を埋めず
# review.csv（reason=LOST_PRIOR_PHASE_UNKNOWN）に保留し、人の確認なしには投入しない。
# 「08.清算完了」は契約後の清算完了＝ Phase 7.契約 / Outcome 成約。
TERMINAL = {"08.清算完了": (PHASES[6], "成約"), "失注": ("", "失注")}
WORK_CATEGORY = {"新築工事": "新築工事", "リフォーム工事": "リフォーム工事(100万円以上)", "小口工事": "小口工事(100万円未満)", "増改築工事": "増改築工事",
                 "大規模リノベーション": "大規模リノベーション"}
COLS = {"owner": "商談 所有者", "account": "取引先名", "name": "商談名", "phase": "フェーズ", "prob": "確度 (%)",
        "close": "完了予定日", "created": "作成日", "next": "次のステップ", "lead": "リードソース",
        "oid": "商談 ID", "aid": "取引先 ID", "amount": "金額"}
PLAN_FIELDS = ("warn", "sf_opportunity_id", "Title", "CustomerCode", "Phase", "Outcome", "WorkCategory", "SalesOwner",
               "Probability", "ExpectedCloseOn", "EstimatedAmount", "NextActionNote")
SF_ID = re.compile(r"^[0-9A-Za-z]{15,18}$")


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def read_map(path, key, val):
    if not path:
        return {}
    return {r[key].strip(): r[val].strip() for r in read_csv(path) if r.get(key, "").strip()}


def date(s):
    m = re.fullmatch(r"(\d{4})/(\d{1,2})/(\d{1,2})", (s or "").strip())
    return "%s-%02d-%02d" % (m[1], int(m[2]), int(m[3])) if m else None


def convert(row):
    """1行を変換。戻り値 (record, reasons)。reasons が空なら投入可。"""
    why = []
    g = lambda k: (row.get(COLS[k]) or "").strip()
    rec = {"warn": "", "sf_opportunity_id": g("oid"), "Title": g("name"), "SalesOwner": g("owner")}
    if not SF_ID.match(rec["sf_opportunity_id"]):
        why.append("BAD_SF_OPP_ID")
    if not rec["Title"]:
        why.append("TITLE_EMPTY")
    sp = g("phase")
    if sp in TERMINAL:
        rec["Phase"], rec["Outcome"] = TERMINAL[sp]
        if sp == "失注":
            why.append("LOST_PRIOR_PHASE_UNKNOWN(失注前のPhaseがSFエクスポートに無い・要確認)")
    elif sp in PHASES:
        rec["Phase"] = sp
        rec["Outcome"] = "成約" if sp == PHASES[6] else "進行中"
    else:
        rec["Phase"] = rec["Outcome"] = ""
        why.append("PHASE_UNMAPPED(%s)" % sp)
    try:
        p = float(g("prob"))
        rec["Probability"] = int(p) if 0 <= p <= 100 else ""
        if rec["Probability"] == "":
            why.append("PROB_OUT_OF_RANGE")
    except ValueError:
        rec["Probability"] = ""
    if sp == PHASES[6] and rec["Probability"] != 100:
        rec["warn"] = (rec["warn"] + ";" if rec["warn"] else "") + "CONTRACT_PROB_NOT_100(SF値のまま投入)"
    if sp == "失注" and rec["Probability"] not in (0, ""):
        rec["warn"] = (rec["warn"] + ";" if rec["warn"] else "") + "LOST_PROB_NOT_0(SF値のまま投入)"
    rec["ExpectedCloseOn"] = date(g("close")) or ""
    if g("close") and not rec["ExpectedCloseOn"]:
        why.append("CLOSE_DATE_BAD")
    m = re.match(r"【([^】]+)】", rec["Title"])
    rec["WorkCategory"] = WORK_CATEGORY.get(m[1], "") if m else ""
    if m and m[1] not in WORK_CATEGORY:
        why.append("WORKCATEGORY_UNKNOWN(%s)" % m[1])
    if m and m[1] == "リフォーム工事":
        rec["warn"] = (rec["warn"] + ";" if rec["warn"] else "") + "REFORM_NORMALIZED_TO_100MAN_PLUS(金額不明・100万円境界は要確認)"
    amt = g("amount").replace(",", "").replace("¥", "").replace("￥", "")
    rec["EstimatedAmount"] = ""
    if amt:
        if re.fullmatch(r"\d+(\.\d+)?", amt):
            rec["EstimatedAmount"] = amt
        else:
            why.append("AMOUNT_INVALID")
    rec["NextActionNote"] = g("next")
    return rec, why


def run(csv_path, account_map, opp_ledger, existing=()):
    rows = read_csv(csv_path)
    plan, review, seen = [], [], set()
    existing_keys = {(e.get("CustomerCode"), e.get("ExpectedCloseOn")) for e in existing}
    for i, row in enumerate(rows, 2):
        rec, why = convert(row)
        sfid, aid = rec["sf_opportunity_id"], (row.get(COLS["aid"]) or "").strip()
        if sfid in seen:
            why.append("DUP_IN_FILE")
        seen.add(sfid)
        if sfid in opp_ledger:
            review.append(dict(rec, line=i, reason="ALREADY_IMPORTED(%s)・上書きしない" % opp_ledger[sfid]))
            continue
        cust = account_map.get(aid)
        if not cust:
            why.append("CUSTOMER_UNRESOLVED(取引先ID未対応・孤児参照になるため投入不可)")
        rec["CustomerCode"] = cust or ""
        if cust and (cust, rec["ExpectedCloseOn"]) in existing_keys:
            why.append("POSSIBLE_DUP_BY_CUSTOMER_AND_CLOSEDATE(曖昧一致・手動確認)")
        (review if why else plan).append(dict(rec, line=i, reason=";".join(why)))
    return rows, plan, review


def write(path, rows, fields):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def repo_root():
    return Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip()).resolve()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", required=True)
    ap.add_argument("--account-map")
    ap.add_argument("--opp-ledger")
    ap.add_argument("--existing-opps", help="既存商談の export CSV（CustomerCode,ExpectedCloseOn）。曖昧一致検出用")
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args(argv)
    out = Path(a.out_dir).resolve()
    try:
        out.relative_to(repo_root())
        print("REFUSED: --out-dir はリポジトリ外にしてください（実データ・PII 混入防止）", file=sys.stderr)
        return 2
    except ValueError:
        pass
    out.mkdir(parents=True, exist_ok=True)
    existing = read_csv(a.existing_opps) if a.existing_opps else []
    rows, plan, review = run(a.csv, read_map(a.account_map, "sf_account_id", "customer_id"),
                             read_map(a.opp_ledger, "sf_opportunity_id", "opportunity_id"), existing)
    write(out / "plan.csv", plan, ("line",) + PLAN_FIELDS)
    write(out / "review.csv", review, ("line", "reason") + PLAN_FIELDS)
    write(out / "ledger_pending.csv", [{"sf_opportunity_id": p["sf_opportunity_id"], "opportunity_id": ""} for p in plan],
          ("sf_opportunity_id", "opportunity_id"))
    reasons = Counter(r.split("(")[0] for x in review for r in x["reason"].split(";"))
    summary = {"input_rows": len(rows), "insertable": len(plan), "warnings": dict(Counter(p["warn"].split("(")[0] for p in plan if p["warn"])), "held_for_review": len(review),
               "hold_reasons": dict(reasons), "plan_phase": dict(Counter(p["Phase"] for p in plan)),
               "plan_outcome": dict(Counter(p["Outcome"] for p in plan)),
               "not_mapped_columns": ["作成日", "所有者ロール", "会計期間", "商談日数", "リードソース(全件空)", "種別(全件空)"]}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
