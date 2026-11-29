"""#95 列(OpportunityPhase / ContractStatus / AfterServiceStatus 等)をダミー値で埋めた拡張プロトを生成する。

- 入力: data/work_history.json(provisioning/sample の変換結果=SSOT由来)。provisioning/sample は変更しない。
- 出力: data/work_history_with_95.json と dash_live_{opportunity,contract,after}.html。
- ダミー値は WorkStatus と行順から決定的に決める(再生成しても同じ)。実機 schema・実データとは無関係。
  本物の値は Issue #11 承認後に実機から流れる想定。ローカルのみ・通信なし。
実行: python -I docs/dashboard/live/build95.py [--check]
"""
import datetime as dt
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402

LIVE = build.LIVE
DATA = build.DATA
REF_DATE = "2026-11-26"  # 経過日数の基準日(決定的な表示のため固定)
PAGES95 = {
    "opportunity.html": "dash_live_opportunity.html",
    "contract.html": "dash_live_contract.html",
    "after.html": "dash_live_after.html",
}
NAV95 = [("dash_live_company.html", "会社全体"), ("dash_live_sales.html", "営業"), ("dash_live_work.html", "工事"),
         ("dash_live_opportunity.html", "商談(#95)"), ("dash_live_contract.html", "契約(#95)"),
         ("dash_live_after.html", "アフター(#95)")]
# schema(provisioning/schema/lists.json)の Choice 値に合わせる
PHASES = ["1.資料請求/問い合わせ", "2.初回接客", "3.資金計画", "4.土地提案/決定", "5.プラン申込/概算見積り", "6.プラン修正/本見積り", "7.契約"]
CONTRACTS = ["未契約", "仮契約", "本契約", "完了", "解約"]
AFTERS = ["対応不要", "対応中", "完了", "再訪予定"]
# WorkStatus 8フェーズ(provisioning/schema/lists.json)のうち 着工前4 / 施工中3
PRE_PHASES = ["図面確定", "建築確認申請許可済み", "デザイナー打合せ完了", "発注会完了"]
BUILD_PHASES = ["着工", "上棟", "大工完了"]
# 着工前(未着工)工事の商談状況ダミー: (OpportunityPhase, ContractStatus)
PLAN_CYCLE = [("1.資料請求/問い合わせ", "未契約"), ("5.プラン申込/概算見積り", "未契約"), ("6.プラン修正/本見積り", "仮契約"), ("4.土地提案/決定", "解約")]
AFTER_CYCLE = ["完了", "完了", "対応中", "再訪予定", "対応不要", "完了"]
AMOUNT_BASE = {"水回り": 1_200_000, "増改築": 4_800_000, "設備": 650_000}


def _d(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def amount_for(work_type: str, i: int) -> int:
    base = AMOUNT_BASE.get(work_type, 900_000)
    return base + (i * 37 % 11) * 50_000


def dummy_rows(rows=None) -> list:
    """work_history の各行に #95 列ダミーを埋めて返す(元の行は変更しない)。"""
    rows = rows if rows is not None else json.loads((DATA / "work_history.json").read_text(encoding="utf-8"))
    out, plan_i, done_i = [], 0, 0
    for i, w in enumerate(rows):
        r = dict(w)
        r.update({"OpportunityExpectedCloseOn": "", "ContractSignedOn": "", "Amount": "", "AfterCompletedOn": ""})
        if w["WorkStatus"] in PRE_PHASES:
            phase, contract = PLAN_CYCLE[plan_i % len(PLAN_CYCLE)]
            plan_i += 1
            r["OpportunityPhase"], r["ContractStatus"], r["AfterServiceStatus"] = phase, contract, ""
            r["OpportunityExpectedCloseOn"] = (_d(w["StartDate"]) - dt.timedelta(days=21)).isoformat()
            if contract == "仮契約":
                r["Amount"] = amount_for(w["WorkType"], i)
        else:
            r["OpportunityPhase"] = "7.契約"
            r["ContractSignedOn"] = (_d(w["StartDate"]) - dt.timedelta(days=14 + i % 5)).isoformat()
            r["Amount"] = amount_for(w["WorkType"], i)
            if w["WorkStatus"] in BUILD_PHASES:
                r["ContractStatus"], r["AfterServiceStatus"] = "本契約", "対応不要"
            else:
                r["ContractStatus"] = "完了"
                after = AFTER_CYCLE[done_i % len(AFTER_CYCLE)]
                done_i += 1
                r["AfterServiceStatus"] = after
                if after == "完了":
                    r["AfterCompletedOn"] = (_d(w["CompletedOn"]) + dt.timedelta(days=3 + i % 9)).isoformat()
        out.append(r)
    return out


def json_text95() -> str:
    return build.json_text(dummy_rows())


def embedded95() -> str:
    d = build.convert()
    d["work_history"] = dummy_rows(d["work_history"])
    d["ref_date"] = REF_DATE
    return json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def render95(src_name: str, out_name: str) -> str:
    html = (LIVE / "src" / src_name).read_text(encoding="utf-8")
    links = []
    for href, text in NAV95:
        cls = ' class="on"' if href == out_name else ""
        links.append(f'<a href="{href}"{cls}>{text}</a>')
    html = html.replace(f"<!--@NAV:{out_name}@-->", "<nav>" + "".join(links) + "</nav>")
    html = html.replace("/*@STYLE@*/", (LIVE / "src" / "style.css").read_text(encoding="utf-8"))
    html = html.replace("/*@COMMON@*/", (LIVE / "src" / "common.js").read_text(encoding="utf-8"))
    html = html.replace("/*@COMMON95@*/", (LIVE / "src" / "common95.js").read_text(encoding="utf-8"))
    return html.replace("/*@DATA@*/", embedded95())


def main() -> int:
    check, bad = "--check" in sys.argv, 0
    targets = [(DATA / "work_history_with_95.json", json_text95())]
    targets += [(LIVE / out, render95(src, out)) for src, out in PAGES95.items()]
    for path, text in targets:
        if check:
            if not path.exists() or path.read_text(encoding="utf-8").replace("\r\n", "\n") != text:
                print(f"STALE {path.name}")
                bad = 1
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {path.name}")
    return bad


if __name__ == "__main__":
    sys.exit(main())
