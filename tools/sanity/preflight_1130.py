#!/usr/bin/env python3
"""11/30 ロールアウト直前サニティチェック (11/29 夜〜11/30 朝に実行)。

リポジトリ内のローカルファイル(契約・スキーマ・サンプル・docs・列書式)が期待状態かだけを確認する。
実通信なし・書込みなし(--md 指定時のレポート出力を除く)・標準ライブラリのみ。

  python tools/sanity/preflight_1130.py            # 人間可読
  python tools/sanity/preflight_1130.py --json     # 機械可読
  python tools/sanity/preflight_1130.py --md out.md

終了コード: FAIL が 1 件でもあれば 1、なければ 0 (SKIP は 0 を妨げない)。
"""
import argparse
import csv
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# provisioning/schema/lists.json を canonical JSON (sort_keys・区切り最小・ensure_ascii=False) にした sha256。
# 改行コード差(CRLF/LF)を吸収するためファイルバイトではなく内容で固定する。
# スキーマを意図して変更したら、独立レビューのうえここを更新する。基準: main 7d4ef23 + Opportunity→WorkHistory Power Automate Flow 最小列/選択肢同期 (Opportunities.WorkCreationLock/LockToken, WorkHistory.Source 廃棄値, ActivityLogs.ActivityType PropertyIssue・ErrorCode)。
EXPECTED_CONTRACT_HASH = "526187c420f19ff37a8ab2048d4dbf8899390fab965f631c5c776fb31ef2c704"
SAMPLE_FILES = ("customers.csv", "properties.csv", "work_history.csv")
DEFAULT_SAMPLE_ROWS = 30
REQUIRED_DOCS = (
    "docs/ops/ROLE_USAGE_GUIDE.md",
    "docs/go-nogo/ROLLOUT_CHECKLIST_1130.md",
    "docs/ops/QUICKSTART_FOR_PO.md",
)
# PR #101 (HIGH) で追加した9列: (リスト, 列, 型, indexed, 選択肢)
PR101_COLUMNS = (
    ("WorkHistory", "OpportunityPhase", "Choice", False, ("1.資料請求/問い合わせ", "2.初回接客", "3.資金計画", "4.土地提案/決定", "5.プラン申込/概算見積り", "6.プラン修正/本見積り", "7.契約")),
    ("WorkHistory", "OpportunityExpectedCloseOn", "DateTime", True, ()),
    ("WorkHistory", "ContractStatus", "Choice", False, ("未契約", "仮契約", "本契約", "完了", "解約")),
    ("WorkHistory", "ContractSignedOn", "DateTime", True, ()),
    ("WorkHistory", "PlannerName", "Text", True, ()),
    ("WorkHistory", "DesignerName", "Text", True, ()),
    ("WorkHistory", "AfterServiceStatus", "Choice", False, ("対応不要", "対応中", "完了", "再訪予定")),
    ("WorkHistory", "AfterCompletedOn", "DateTime", False, ()),
    ("CustomersV1", "LastContactNote", "Note", False, ()),
)
# 失敗の分類
IMMEDIATE, PRE, PENDING = "即対応", "事前対応", "承認待ち"
CATEGORIES = (IMMEDIATE, PRE, PENDING)
SECRET_NAME = re.compile(
    r"(^|/)(\.env(\..+)?|credentials?(\..+)?|client_secret.*|secrets?\.(json|ya?ml)|local\.settings\.json"
    r"|.+\.(pfx|pem|p12|key))$", re.I)
SECRET_OK = re.compile(r"\.(example|sample|template)$", re.I)


class Result:
    def __init__(self, cid, name, status, detail="", category=""):
        self.id, self.name, self.status, self.detail, self.category = cid, name, status, detail, category

    def as_dict(self):
        return {"id": self.id, "name": self.name, "status": self.status,
                "detail": self.detail, "category": self.category}


def _load_lists(root):
    return json.loads((root / "provisioning" / "schema" / "lists.json").read_text(encoding="utf-8"))


def _find_field(lists, lname, col):
    for l in lists["lists"]:
        if l.get("internalName") == lname:
            for f in l["fields"]:
                if f["internalName"] == col:
                    return f
    return None


def contract_hash(root):
    d = _load_lists(root)
    return hashlib.sha256(json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def check_contract_hash(root, expected=EXPECTED_CONTRACT_HASH):
    try:
        got = contract_hash(root)
    except (OSError, ValueError) as e:
        return "FAIL", f"lists.json を読めない: {type(e).__name__}", IMMEDIATE
    if got != expected:
        return "FAIL", f"Contract hash 不一致 期待={expected[:12]} 実際={got[:12]} (スキーマが基準から変わっている)", IMMEDIATE
    return "PASS", f"sha256={got[:12]}… 一致", ""


def count_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.reader(f) if any(c.strip() for c in r)]
    return max(len(rows) - 1, 0)


def check_sample_rows(root, expect=DEFAULT_SAMPLE_ROWS):
    d = root / "provisioning" / "sample"
    if not d.is_dir():
        return "SKIP", "provisioning/sample が無い", ""
    bad, ok = [], []
    for name in SAMPLE_FILES:
        p = d / name
        if not p.is_file():
            bad.append(f"{name}: 無し")
            continue
        n = count_rows(p)
        (ok if n == expect else bad).append(f"{name}: {n}件" + ("" if n == expect else f" (期待{expect})"))
    if bad:
        return "FAIL", "; ".join(bad), PRE
    return "PASS", "; ".join(ok), ""


def check_evidence_0a(root):
    p = root / "docs" / "go-nogo" / "EVIDENCE_MATRIX.md"
    if not p.is_file():
        return "FAIL", "EVIDENCE_MATRIX.md が無い", PRE
    text = p.read_text(encoding="utf-8")
    m = re.search(r"^## 0-A\..*$", text, re.M)
    if not m:
        return "FAIL", "§0-A 見出しが無い", PRE
    rest = text[m.end():]
    nxt = re.search(r"^## ", rest, re.M)
    sec = rest[:nxt.start()] if nxt else rest
    problems = []
    if "2026-11-25" not in m.group(0) + sec:
        problems.append("11/25 の日付が無い")
    for rid, words in (("V1", ("PASS", "30")), ("V2", ("PASS", "4/4")), ("V3", ("PASS", "30"))):
        row = re.search(rf"^\|\s*{rid}\s*\|.*$", sec, re.M)
        if not row:
            problems.append(f"{rid} 行が無い")
        else:
            miss = [w for w in words if w not in row.group(0)]
            if miss:
                problems.append(f"{rid} に {','.join(miss)} が無い")
    if re.search(r"TBD|未記入|<記入>|TODO", sec):
        problems.append("未記入プレースホルダが残っている")
    if problems:
        return "FAIL", "§0-A: " + "; ".join(problems), PRE
    return "PASS", "§0-A に 11/25 実機結果 V1〜V3 (30件・E2E 4/4・ボード30件) あり", ""


def check_docs_exist(root):
    missing = [d for d in REQUIRED_DOCS if not (root / d).is_file()]
    if missing:
        return "FAIL", "無い: " + ", ".join(missing), IMMEDIATE
    return "PASS", f"{len(REQUIRED_DOCS)}件 存在", ""


def apply_procedures(root):
    # docs/<領域>/ 直下の同名規約の手順書 (dashboard・home・qa)
    return sorted((root / "docs").glob("*/*APPLY_PROCEDURE_PO_APPROVAL.md"))


def check_apply_procedures(root):
    files = apply_procedures(root)
    if not files:
        return "SKIP", "APPLY_PROCEDURE_PO_APPROVAL.md が無い", ""
    no_approval, no_rollback = [], []
    for p in files:
        heads = re.findall(r"^#{1,4} .*$", p.read_text(encoding="utf-8"), re.M)
        if not any("承認" in h for h in heads):
            no_approval.append(p.name)
        if not any("ロールバック" in h for h in heads):
            no_rollback.append(p.name)
    if not (no_approval or no_rollback):
        return "PASS", f"{len(files)}本すべてに 承認・ロールバック 見出しあり", ""
    parts = []
    if no_approval:
        parts.append("承認セクション無し: " + ", ".join(no_approval))
    if no_rollback:
        parts.append("ロールバック無し: " + ", ".join(no_rollback))
    # 承認ゲートが無い手順は承認を取れない=承認待ち。ロールバック欠落は事前対応。
    return "FAIL", "; ".join(parts), (PENDING if no_approval else PRE)


def _load_formatter_tests(root):
    p = root / "tools" / "views" / "tests" / "test_formatters.py"
    if not p.is_file():
        return None
    spec = importlib.util.spec_from_file_location("_sanity_test_formatters", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check_formatters(root):
    fdir = root / "tools" / "views" / "formatters"
    if not fdir.is_dir():
        return "SKIP", "tools/views/formatters が無い", ""
    try:
        tf = _load_formatter_tests(root)
    except Exception as e:  # 既存テストモジュールが読めない=基盤異常
        return "FAIL", f"test_formatters を読めない: {type(e).__name__}", PRE
    if tf is None:
        return "SKIP", "tools/views/tests/test_formatters.py が無い", ""
    files = sorted(p for p in fdir.glob("*.json") if not p.name.endswith(".schema.json"))
    if not files:
        return "FAIL", "列書式JSONが0本", PRE
    problems = []
    for p in files:
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            problems.append(f"{p.name}: JSONとして不正")
            continue
        errs = tf.check(tf.SCHEMA, doc)
        if errs:
            problems.append(f"{p.name}: {errs[0]}" + (f" 他{len(errs) - 1}件" if len(errs) > 1 else ""))
        tgt = tf.TARGETS.get(p.name)
        if tgt and not errs:
            try:
                bg, fg, _, _ = tf.palette(doc)
                want = sorted(tf.choices(*tgt))
                if sorted(bg) != want or sorted(fg) != want:
                    problems.append(f"{p.name}: 選択肢がスキーマと不一致")
            except Exception:
                problems.append(f"{p.name}: 配色を解析できない")
    names = {p.name for p in files}
    for t in tf.TARGETS:
        if t not in names:
            problems.append(f"{t}: 無し")
    if problems:
        return "FAIL", "; ".join(problems), PRE
    return "PASS", f"{len(files)}本 スキーマ適合・選択肢一致", ""


def _repo_files(root):
    """追跡中+未追跡(ignore除く)のファイル相対パス。git が無ければ .git 等を除いて走査する。"""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard"],
            capture_output=True, text=True, encoding="utf-8", timeout=60)
        if out.returncode == 0:
            return [l for l in out.stdout.splitlines() if l]
    except (OSError, subprocess.SubprocessError):
        pass
    skip = {".git", "node_modules", ".venv", "__pycache__"}
    return [p.relative_to(root).as_posix() for p in root.rglob("*")
            if p.is_file() and not (set(p.relative_to(root).parts) & skip)]


def check_no_secrets(root):
    hits = [f for f in _repo_files(root) if SECRET_NAME.search(f) and not SECRET_OK.search(f)]
    if hits:
        return "FAIL", "実通信用の設定/資格情報らしきファイル: " + ", ".join(hits[:10]), IMMEDIATE
    return "PASS", ".env・credentials・鍵ファイルなし", ""


def check_pr_columns(root):
    try:
        lists = _load_lists(root)
    except (OSError, ValueError):
        return "FAIL", "lists.json を読めない", IMMEDIATE
    problems = []
    for lname, col, typ, idx, choices in PR101_COLUMNS:
        f = _find_field(lists, lname, col)
        if f is None:
            problems.append(f"{lname}.{col}: 無し")
            continue
        if f["type"] != typ:
            problems.append(f"{lname}.{col}: 型 {f['type']}≠{typ}")
        if bool(f.get("indexed")) != idx:
            problems.append(f"{lname}.{col}: indexed 不一致")
        if f.get("required"):
            problems.append(f"{lname}.{col}: 任意のはずが required")
        if tuple(f.get("choices") or ()) != choices:
            problems.append(f"{lname}.{col}: 選択肢不一致")
    if problems:
        return "FAIL", "#101/#106: " + "; ".join(problems), IMMEDIATE
    return "PASS", f"#101 の{len(PR101_COLUMNS)}列が定義どおり(#106 の列書式対象列を含む)", ""


CHECKS = (
    ("C1", "契約(lists.json) Contract hash が基準と一致", check_contract_hash),
    ("C2", f"provisioning/sample/*.csv が各{DEFAULT_SAMPLE_ROWS}件", check_sample_rows),
    ("C3", "EVIDENCE_MATRIX §0-A が 11/25 実機結果で記入済み", check_evidence_0a),
    ("C4", "ROLE_USAGE_GUIDE / ROLLOUT_CHECKLIST_1130 / QUICKSTART_FOR_PO が存在", check_docs_exist),
    ("C5", "適用手順書(APPLY_PROCEDURE_PO_APPROVAL)に 承認・ロールバック 節", check_apply_procedures),
    ("C6", "列書式JSON(tools/views/formatters)がスキーマに適合", check_formatters),
    ("C7", "実通信用の設定(.env・credentials)がリポジトリに無い", check_no_secrets),
    ("C8", "PR #101/#106 の列定義が一致", check_pr_columns),
)


def run_all(root=ROOT, expected_hash=EXPECTED_CONTRACT_HASH, sample_rows=DEFAULT_SAMPLE_ROWS):
    root = Path(root)
    results = []
    for cid, name, fn in CHECKS:
        if fn is check_contract_hash:
            r = fn(root, expected_hash)
        elif fn is check_sample_rows:
            r = fn(root, sample_rows)
        else:
            r = fn(root)
        results.append(Result(cid, name, *r))
    return results


def summarize(results):
    return {
        "pass": sum(r.status == "PASS" for r in results),
        "fail": sum(r.status == "FAIL" for r in results),
        "skip": sum(r.status == "SKIP" for r in results),
        "verdict": "サニティ上は問題なし" if not any(r.status == "FAIL" for r in results) else "要対処",
        "failures": {c: [f"{r.id} {r.name}" for r in results if r.status == "FAIL" and r.category == c]
                     for c in CATEGORIES},
    }


def render_text(results):
    lines = ["11/30 直前サニティチェック(ローカルのみ・実通信なし)", ""]
    for r in results:
        lines.append(f"[{r.status}] {r.id} {r.name}" + (f"\n        {r.detail}" if r.detail else ""))
    s = summarize(results)
    lines += ["", f"PASS={s['pass']} FAIL={s['fail']} SKIP={s['skip']} → {s['verdict']}"]
    for c in CATEGORIES:
        if s["failures"][c]:
            lines.append(f"  {c}: " + " / ".join(s["failures"][c]))
    return "\n".join(lines)


def render_md(results):
    s = summarize(results)
    lines = ["# 11/30 直前サニティチェック結果", "",
             f"- 結果: **{s['verdict']}** (PASS {s['pass']} / FAIL {s['fail']} / SKIP {s['skip']})",
             "- 範囲: ローカルファイルのみ。実通信・SharePoint 変更なし。", "",
             "| ID | 項目 | 結果 | 詳細 | 分類 |", "|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r.id} | {r.name} | {r.status} | {r.detail.replace('|', '/')} | {r.category} |")
    if s["fail"]:
        lines += ["", "## 失敗の分類"]
        for c in CATEGORIES:
            lines.append(f"- **{c}**: " + (" / ".join(s["failures"][c]) or "なし"))
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true", help="機械可読(JSON)で出力")
    ap.add_argument("--md", metavar="PATH", help="Markdown レポートを PATH に書く")
    ap.add_argument("--root", default=str(ROOT), help="検査対象のリポジトリルート")
    ap.add_argument("--sample-rows", type=int, default=DEFAULT_SAMPLE_ROWS, help="サンプルCSVの期待件数")
    args = ap.parse_args(argv)
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    results = run_all(args.root, sample_rows=args.sample_rows)
    if args.md:
        Path(args.md).write_text(render_md(results), encoding="utf-8")
    if args.json:
        print(json.dumps({"summary": summarize(results), "results": [r.as_dict() for r in results]},
                         ensure_ascii=False, indent=2))
    else:
        print(render_text(results))
    return 1 if any(r.status == "FAIL" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
