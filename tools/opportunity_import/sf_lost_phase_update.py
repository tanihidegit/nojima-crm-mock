"""失注商談の Phase を「失注直前 Phase」へ補正する（既定は OFFLINE dry-run）。

SF 商談履歴レポート CSV（商談ID, 失注直前Phase, ...）の直前 Phase を、SharePoint 商談リスト
(Opportunities) の Phase に反映する。Outcome（失注）は変更しない。PATCH するのは Phase のみ。
SF 商談ID → OpportunityId は外部台帳 CSV（sf_opportunity_id,opportunity_id）で対応付ける
（Opportunities に SalesforceId 列は無い。docs/mapping/SALESFORCE_TO_CRM_MAPPING.md）。

  --dry-run (既定): --opportunities（Opportunities の export CSV: OpportunityId,Phase,Outcome）と突合し
                    report.csv / summary.json を --out-dir（リポジトリ外必須）へ出力。ネットワークなし。
  --apply         : sp_staged_apply と同じ live ゲート（CRM_SANDBOX_LIVE・承認・ピン・ロック）を通過後、
                    現在の SharePoint を読み直して再計画し、更新対象のみ ETag 付き PATCH する。

安全方針（fail-closed）: 現 Outcome が失注以外 / 現 Phase が既定「1.資料請求/問い合わせ」でも目標でもない行 /
重複 / 未突合 / UNKNOWN・未知 Phase は保留し書き込まない。レポートに氏名・商談名は出さない。
"""
import argparse
import csv
import json
import os
import re
import sys
import urllib.parse
from collections import Counter
from pathlib import Path

PHASES = ("1.資料請求/問い合わせ", "2.初回接客", "3.資金計画", "4.土地提案/決定",
          "5.プラン申込/概算見積り", "6.プラン修正/本見積り", "7.契約")
DEFAULT_PHASE = PHASES[0]
# SF 側の表記ゆれ → CRM7段階。03.受注 / 07.工事完了 は契約以降のため 7.契約。
EXTRA = {"03.受注": PHASES[6], "07.工事完了": PHASES[6]}
LOST = "失注"
SF_ID = re.compile(r"^[0-9A-Za-z]{15,18}$")
OPP_ID = re.compile(r"^OPP-\d{5,}$")
REPORT_FIELDS = ("line", "sf_opportunity_id", "opportunity_id", "prior_phase_source", "current_phase", "target_phase",
                 "action", "reason")


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def map_phase(src):
    s = (src or "").strip()
    if s in PHASES:
        return s
    return EXTRA.get(s)


def _fields(item):
    return item.get("fields", item)


def _etag(item):
    return item.get("etag") or item.get("eTag") or item.get("@odata.etag")


def build_plan(csv_rows, ledger, opps):
    """csv_rows: CSV 行。ledger: {sf_id: opportunity_id}。opps: SharePoint 商談 items（fields 入り/平坦どちらも可）。
    戻り値: レポート行のリスト（action ∈ update/skip/hold）。"""
    by_opp, dup_opp = {}, set()
    for it in opps:
        oid = (_fields(it).get("OpportunityId") or "").strip()
        if oid in by_opp:
            dup_opp.add(oid)
        by_opp[oid] = it
    sf_count = Counter((r.get("商談ID") or "").strip() for r in csv_rows)
    target_count = Counter(ledger.get(k) for k in sf_count if k in ledger)
    out = []
    for i, r in enumerate(csv_rows, 2):
        sfid = (r.get("商談ID") or "").strip()
        src = (r.get("失注直前Phase") or "").strip()
        rec = {"line": i, "sf_opportunity_id": sfid, "opportunity_id": "", "prior_phase_source": src,
               "current_phase": "", "target_phase": "", "action": "hold", "reason": "", "_item": None}
        out.append(rec)
        if not SF_ID.match(sfid):
            rec["reason"] = "BAD_SF_OPP_ID"
            continue
        if sf_count[sfid] > 1:
            rec["reason"] = "DUP_IN_FILE"
            continue
        target = map_phase(src)
        if not target:
            rec["reason"] = "PRIOR_PHASE_UNKNOWN" if src.upper() == "UNKNOWN" else "PRIOR_PHASE_UNMAPPED"
            continue
        rec["target_phase"] = target
        oid = ledger.get(sfid)
        if not oid:
            rec["reason"] = "NOT_IN_LEDGER"
            continue
        rec["opportunity_id"] = oid
        if target_count[oid] > 1:
            rec["reason"] = "DUP_LEDGER_TARGET"
            continue
        if oid in dup_opp:
            rec["reason"] = "DUP_IN_SHAREPOINT"
            continue
        item = by_opp.get(oid)
        if item is None:
            rec["reason"] = "SP_NOT_FOUND"
            continue
        f = _fields(item)
        cur, outcome = (f.get("Phase") or "").strip(), (f.get("Outcome") or "").strip()
        rec["current_phase"] = cur
        if outcome != LOST:
            rec["reason"] = "OUTCOME_NOT_LOST"
        elif cur == target:
            rec["action"], rec["reason"] = "skip", "ALREADY_SET"
        elif cur != DEFAULT_PHASE:
            rec["reason"] = "PHASE_CONFLICT(既定以外の値は上書きしない)"
        else:
            rec["action"], rec["_item"] = "update", item
    return out


def summarize(report):
    return {"input_rows": len(report), "actions": dict(Counter(r["action"] for r in report)),
            "hold_reasons": dict(Counter(r["reason"].split("(")[0] for r in report if r["action"] == "hold")),
            "update_target_phase": dict(Counter(r["target_phase"] for r in report if r["action"] == "update")),
            "outcome_changed": 0}


def apply_updates(transport, report):
    """update 行のみ Phase を PATCH（Outcome 等は送らない）。失敗したら即停止。"""
    done = 0
    for r in report:
        if r["action"] != "update":
            continue
        item = r["_item"]
        etag = _etag(item)
        if not isinstance(etag, str) or not etag.strip():
            raise SafeError("ETAG_REQUIRED")
        status, _, _ = transport.patch("Opportunities", item.get("id"), {"Phase": r["target_phase"]}, etag)
        if status not in (200, 204):
            raise SafeError("PATCH_FAILED")
        r["action"] = "applied"
        done += 1
    return done


from tools.customer_import import sp_staged_apply as _sp  # noqa: E402

SafeError = _sp.SafeError


class OpportunitiesTransport(_sp.UrllibGraphTransport):
    """Opportunities 1 リストにピン留めした live transport（読取・PATCH のみ使う）。"""

    def __init__(self, token, site_id, opp_list_id):
        if os.environ.get("CRM_SANDBOX_LIVE") != _sp.LIVE or any(os.environ.get(n) for n in _sp.CI_ENV_NAMES):
            raise SafeError("LIVE_GATE_REJECTED")
        parts = site_id.split(",") if isinstance(site_id, str) else []
        if (not token or len(parts) != 3 or not _sp.GUID.fullmatch(parts[1]) or not _sp.GUID.fullmatch(parts[2])
                or not isinstance(opp_list_id, str) or not _sp.GUID.fullmatch(opp_list_id)):
            raise SafeError("PIN_INVALID")
        from tools.sandbox_client import graph_client
        import urllib.request
        self._token, self.site_id, self.list_ids = token, site_id, {"Opportunities": opp_list_id}
        self._transport = graph_client.UrllibTransport(timeout=30, armed=graph_client._ARMED)
        self._transport._opener = urllib.request.build_opener(
            _sp._NoProxyHandler(), self._transport._NoRedirect,
            graph_client._WatchedHTTPSHandler(lambda: self._transport._watchdog))


def repo_root():
    import subprocess
    return Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip()).resolve()


def write_report(out, report):
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "report.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=REPORT_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(report)
    summary = summarize(report)
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return summary


def main(argv=None, transport_factory=OpportunitiesTransport):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", required=True)
    ap.add_argument("--opp-ledger", required=True, help="sf_opportunity_id,opportunity_id 台帳 CSV")
    ap.add_argument("--opportunities", help="dry-run 用: Opportunities export CSV（OpportunityId,Phase,Outcome）")
    ap.add_argument("--out-dir", required=True)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="既定。書き込みなし")
    mode.add_argument("--apply", action="store_true")
    ap.add_argument("--pin")
    ap.add_argument("--pin-sha256")
    ap.add_argument("--approval")
    ap.add_argument("--opportunities-list-id")
    a = ap.parse_args(argv)
    out = Path(a.out_dir).resolve()
    try:
        out.relative_to(repo_root())
        print("REFUSED: --out-dir はリポジトリ外にしてください（実データ混入防止）", file=sys.stderr)
        return 2
    except ValueError:
        pass
    rows = read_csv(a.csv)
    ledger = {r["sf_opportunity_id"].strip(): r["opportunity_id"].strip()
              for r in read_csv(a.opp_ledger) if (r.get("sf_opportunity_id") or "").strip()}
    transport = None
    try:
        if a.apply:
            lock, pin = _sp.execute_gate(a)
            with lock:
                ps = urllib.parse.urlsplit(pin["url"])
                site_id = "%s,%s,%s" % (ps.hostname, pin["site_guid"], pin["web_guid"])
                transport = transport_factory(os.environ["CRM_GRAPH_TOKEN"], site_id, a.opportunities_list_id)
                opps = transport.list_all("Opportunities")
                report = build_plan(rows, ledger, opps)
                done = apply_updates(transport, report)
        else:
            if not a.opportunities:
                print("--opportunities が必要です（dry-run）", file=sys.stderr)
                return 2
            report = build_plan(rows, ledger, read_csv(a.opportunities))
            done = 0
    except SafeError as exc:
        print(json.dumps({"status": "failed_closed", "error": str(exc)}))
        return 2
    finally:
        if transport is not None and hasattr(transport, "disconnect"):
            transport.disconnect()
    summary = write_report(out, report)
    summary["mode"] = "apply" if a.apply else "dry-run"
    summary["applied"] = done
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
