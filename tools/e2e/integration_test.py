#!/usr/bin/env python3
"""tools群のE2E統合テスト(全dry-run・ローカル完結・実通信なし)。

ステップ: S1 contract hash / S2 SF→新schema変換 / S3 loader形式検証 / S4 schema_diff差分0 /
         S5 views formatters適合 / S6 sanity preflight_1130。
既存tools・schemaは読み取り専用で参照するだけ。出力は一時ディレクトリ(または --work-dir)のみ。
"""
import argparse
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ("new_customers_v1.csv", "new_properties.csv", "new_work_history.csv")
LIST_OF = {"new_customers_v1.csv": ("CustomersV1", "CustomerId"),
           "new_properties.csv": ("Properties", "PropertyId"),
           "new_work_history.csv": ("WorkHistory", "WorkId")}
# 移行ツールが仕様上(PO承認待ち)空欄で出す列。必須でも空欄を許容する。
PENDING_BLANK = {"CustomerStatus"}


def _mod(root, rel, name):
    spec = importlib.util.spec_from_file_location(name, Path(root) / rel)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m  # dataclass等がモジュールを参照するため
    spec.loader.exec_module(m)
    return m


def _lists_path(root):
    return Path(root) / "provisioning" / "schema" / "lists.json"


def step_contract_hash(root, ctx):
    pf = _mod(root, "tools/sanity/preflight_1130.py", "_e2e_preflight")
    ctx["preflight"] = pf
    h1, h2 = pf.contract_hash(Path(root)), pf.contract_hash(Path(root))
    if h1 != h2:
        return "FAIL", "hashが非決定的"
    n = len(json.loads(_lists_path(root).read_text(encoding="utf-8"))["lists"])
    if h1 != pf.EXPECTED_CONTRACT_HASH:
        return "FAIL", f"lists={n} sha256={h1[:12]} 期待={pf.EXPECTED_CONTRACT_HASH[:12]}"
    return "PASS", f"lists={n} sha256={h1[:12]}… 基準一致"


def step_migration(root, ctx):
    mig = _mod(root, "tools/migration/sf_to_crm.py", "_e2e_sf_to_crm")
    out = Path(ctx["work"]) / "migration"
    sample = Path(root) / "tools" / "migration" / "samples"
    with contextlib.redirect_stdout(io.StringIO()):
        rc = mig.main(["--input", str(sample / "dummy_sf_export.csv"), "--out-dir", str(out),
                   "--value-map", str(sample / "sample_value_map.json"), "--overwrite"])
    if rc != 0:
        return "FAIL", f"sf_to_crm exit={rc}"
    missing = [n for n in SAMPLES + (mig.OUT_REPORT,) if not (out / n).is_file()]
    if missing:
        return "FAIL", "出力欠落: " + ",".join(missing)
    ctx["mig_out"] = out
    c = json.loads((out / mig.OUT_REPORT).read_text(encoding="utf-8"))["counts"]
    return "PASS", f"customers={c['customers']} properties={c['properties']} work_history={c['work_history']}"


def step_loader_format(root, ctx):
    if "mig_out" not in ctx:
        return "FAIL", "S2の出力が無い"
    loader = _mod(root, "tools/loader/loader.py", "_e2e_loader")
    lists, _ = loader.load_schema(_lists_path(root))
    problems, counts = [], {}
    for fn, (lname, key) in LIST_OF.items():
        header, rows, _ = loader.read_csv(ctx["mig_out"] / fn)
        fields = lists[lname]["fields"]
        writable_fields = [f for f in fields if f["type"] != "Calculated"]
        if header != ["Title"] + [f["internalName"] for f in writable_fields]:
            problems.append(f"{lname}: ヘッダ不一致")
            continue
        counts[lname] = len(rows)
        if not rows:
            problems.append(f"{lname}: 0件")
        seen = set()
        for i, row in enumerate(rows, 2):
            k = row.get(key) or ""
            if not k or k in seen:
                problems.append(f"{lname} row#{i}: {key}が空または重複")
            seen.add(k)
            if not (row.get("Title") or "").strip():
                problems.append(f"{lname} row#{i}: Title空")
            for f in writable_fields:
                v = (row.get(f["internalName"]) or "").strip()
                if not v:
                    if f["required"] and f["internalName"] not in PENDING_BLANK:
                        problems.append(f"{lname} row#{i}: 必須{f['internalName']}が空")
                elif f["type"] != "Lookup":
                    try:
                        loader._convert(f, v)
                    except Exception:
                        problems.append(f"{lname} row#{i}: {f['internalName']}の型/選択肢不正")
    if problems:
        return "FAIL", f"{len(problems)}件: " + "; ".join(problems[:5])
    return "PASS", "型・必須・一意OK " + " ".join(f"{k}={v}" for k, v in counts.items())


def simple_snapshot(lists_json):
    """provisioning/lists.json → schema_diff 'simple' 形式スナップショット(現状=期待の写像)。"""
    out = []
    for l in lists_json["lists"]:
        cols = []
        for f in l["fields"]:
            c = {"internalName": f["internalName"], "displayName": f.get("displayName"), "type": f["type"],
                 "required": bool(f.get("required")), "indexed": bool(f.get("indexed")), "unique": bool(f.get("unique"))}
            if f["type"] in ("Choice", "MultiChoice"):
                c["choices"] = list(f.get("choices") or [])
            for k in ("default", "lookupList", "lookupField"):
                if f.get(k) is not None:
                    c[k] = f[k]
            if f["type"] == "Calculated":
                c["formula"] = f["formula"]
                c["outputType"] = f["outputType"]
                c["fieldRef"] = list(f["fieldRef"])
            cols.append(c)
        out.append({"internalName": l["internalName"], "columns": cols})
    return {"format": "simple", "lists": out}


def step_schema_diff(root, ctx):
    sd = _mod(root, "tools/schema_diff/schema_diff.py", "_e2e_schema_diff")
    data = json.loads(_lists_path(root).read_text(encoding="utf-8"))
    work = Path(ctx["work"])
    snap = work / "snapshot_current.json"
    snap.write_text(json.dumps(simple_snapshot(data), ensure_ascii=False), encoding="utf-8")
    code, lines = sd.run(["--snapshot", str(snap), "--schema", str(_lists_path(root))])
    if code != sd.EXIT_OK:
        return "FAIL", f"差分あり exit={code}: " + (lines[-1] if lines else "")
    # 負の対照: 列を1つ欠けさせたら差分が検出されること(検出器が生きている確認)
    bad = simple_snapshot(data)
    bad["lists"][0]["columns"].pop()
    badp = work / "snapshot_broken.json"
    badp.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    bcode, _ = sd.run(["--snapshot", str(badp), "--schema", str(_lists_path(root))])
    if bcode != sd.EXIT_DIFF:
        return "FAIL", f"差分検出の負の対照が不発 exit={bcode}"
    return "PASS", "期待vs現状 差分0・欠落列は検出(負の対照OK)"


def step_formatters(root, ctx):
    tf = _mod(root, "tools/views/tests/test_formatters.py", "_e2e_test_formatters")
    fdir = Path(root) / "tools" / "views" / "formatters"
    files = sorted(p for p in fdir.glob("*.json") if not p.name.endswith(".schema.json"))
    if not files:
        return "FAIL", "列書式JSONが0本"
    bad = []
    for p in files:
        errs = tf.check(tf.SCHEMA, json.loads(p.read_text(encoding="utf-8")))
        if errs:
            bad.append(f"{p.name}: {errs[0]}")
    for t in tf.TARGETS:
        if not (fdir / t).is_file():
            bad.append(f"{t}: 無し")
    if bad:
        return "FAIL", "; ".join(bad)
    return "PASS", f"{len(files)}本 スキーマ適合"


def step_preflight(root, ctx):
    pf = ctx.get("preflight") or _mod(root, "tools/sanity/preflight_1130.py", "_e2e_preflight")
    results = pf.run_all(Path(root))
    s = pf.summarize(results)
    fails = [r for r in results if r.status == "FAIL"]
    head = f"PASS={s['pass']} FAIL={s['fail']} SKIP={s['skip']}"
    if not fails:
        return "PASS", head
    ids = ",".join(f"{r.id}({r.category})" for r in fails)
    # 即対応のみ全体FAIL。事前対応/承認待ちは運用上の未了事項として警告に留める(--strictで失敗扱い)。
    if any(r.category == pf.IMMEDIATE for r in fails):
        return "FAIL", f"{head} 失敗:{ids}"
    return "WARN", f"{head} 未了(非即対応):{ids}"


STEPS = (
    ("S1", "schema/lists.json contract hash", step_contract_hash),
    ("S2", "SF→新schema 変換(migration)", step_migration),
    ("S3", "変換結果のloader形式検証", step_loader_format),
    ("S4", "schema_diff 期待vs現状 差分0", step_schema_diff),
    ("S5", "views formatters schema適合", step_formatters),
    ("S6", "sanity preflight_1130", step_preflight),
)


def run_all(root=ROOT, work_dir=None):
    root = Path(root)
    tmp = None
    if work_dir is None:
        tmp = tempfile.TemporaryDirectory(prefix="e2e_")
        work_dir = tmp.name
    Path(work_dir).mkdir(parents=True, exist_ok=True)
    ctx, results = {"work": str(work_dir)}, []
    try:
        for sid, name, fn in STEPS:
            try:
                status, detail = fn(root, ctx)
            except Exception as e:  # 1ステップの異常で全体を止めない
                status, detail = "FAIL", f"{type(e).__name__}: {e}"
            results.append({"id": sid, "name": name, "status": status, "detail": detail})
    finally:
        if tmp:
            tmp.cleanup()
    return results


def summarize(results):
    p = sum(r["status"] == "PASS" for r in results)
    f = sum(r["status"] == "FAIL" for r in results)
    w = sum(r["status"] == "WARN" for r in results)
    return {"pass": p, "warn": w, "fail": f, "total": len(results),
            "verdict": "FAIL" if f else ("PASS(警告あり)" if w else "PASS")}


def render_text(results):
    lines = ["E2E統合テスト(dry-run・ローカルのみ)", ""]
    for r in results:
        lines.append(f"[{r['status']}] {r['id']} {r['name']}\n        {r['detail']}")
    s = summarize(results)
    lines += ["", f"PASS={s['pass']} WARN={s['warn']} FAIL={s['fail']} / {s['total']} -> {s['verdict']}"]
    return "\n".join(lines)


def render_md(results):
    s = summarize(results)
    lines = ["# E2E統合テスト結果", "", f"- 結果: **{s['verdict']}** (PASS {s['pass']} / WARN {s['warn']} / FAIL {s['fail']} / 全{s['total']})",
             "- 範囲: ローカルdry-runのみ。実通信・SharePoint変更なし。", "",
             "| ID | ステップ | 結果 | 詳細 |", "|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['id']} | {r['name']} | {r['status']} | {r['detail'].replace('|', '/')} |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true", help="機械可読(JSON)で出力")
    ap.add_argument("--md", metavar="PATH", help="Markdownレポートを書く")
    ap.add_argument("--strict", action="store_true", help="WARNも失敗として終了コード1にする")
    ap.add_argument("--root", default=str(ROOT), help="リポジトリルート")
    ap.add_argument("--work-dir", help="中間ファイルの置き場(省略時は一時ディレクトリ)")
    args = ap.parse_args(argv)
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    results = run_all(args.root, args.work_dir)
    if args.md:
        Path(args.md).write_text(render_md(results), encoding="utf-8")
    if args.json:
        print(json.dumps({"summary": summarize(results), "results": results}, ensure_ascii=False, indent=2))
    else:
        print(render_text(results))
    sm = summarize(results)
    return 1 if sm["fail"] or (args.strict and sm["warn"]) else 0


if __name__ == "__main__":
    sys.exit(main())
