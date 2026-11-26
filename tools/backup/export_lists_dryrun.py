"""SharePoint リストのバックアップ(JSON ダンプ)ドライラン。

完全オフライン・標準ライブラリのみ。SharePoint / M365 への通信は一切行わない。
モック CSV(provisioning/sample 形式)を読み、リストごとの JSON ダンプを作る。
--out-dir を省略すると何も書かず、件数サマリのみ表示する(dry-run)。

ソース配置:
  --sites 指定あり: <source-dir>/<site>/<list>.csv
  --sites 指定なし: <source-dir>/<list>.csv   (サイト名は "mock")

Run: python -I tools/backup/export_lists_dryrun.py --lists customers,properties [--out-dir DIR]
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = ROOT / "provisioning" / "sample"
DEFAULT_SITE = "mock"
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


class ExportError(Exception):
    pass


def split_names(value):
    """カンマ区切りを重複排除・空除去して返す。"""
    seen = []
    for part in (value or "").split(","):
        part = part.strip()
        if part and part not in seen:
            seen.append(part)
    return seen


def validate_name(name, kind):
    """パストラバーサル防止: 英数字・_ . - のみ許可。"""
    if not _NAME_RE.match(name) or ".." in name:
        raise ExportError(f"invalid {kind} name: {name!r}")
    return name


def read_csv_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [dict(r) for r in csv.DictReader(f)]


def discover_lists(directory):
    return sorted(p.stem for p in Path(directory).glob("*.csv"))


def export_list(source_dir, site, list_name, with_sites):
    base = Path(source_dir) / site if with_sites else Path(source_dir)
    path = base / f"{list_name}.csv"
    if not path.is_file():
        raise ExportError(f"source not found: {site}/{list_name} ({path})")
    rows = read_csv_rows(path)
    return {
        "site": site,
        "list": list_name,
        "source": "mock-csv",
        "count": len(rows),
        "columns": list(rows[0].keys()) if rows else [],
        "items": rows,
    }


def run(source_dir, sites, lists, out_dir=None):
    """ダンプ dict のリストを返す。out_dir 指定時のみ JSON を書く。"""
    source_dir = Path(source_dir)
    if not source_dir.is_dir():
        raise ExportError(f"source dir not found: {source_dir}")
    with_sites = bool(sites)
    site_names = [validate_name(s, "site") for s in sites] if with_sites else [DEFAULT_SITE]
    dumps = []
    for site in site_names:
        base = source_dir / site if with_sites else source_dir
        if not base.is_dir():
            raise ExportError(f"site dir not found: {site} ({base})")
        names = [validate_name(n, "list") for n in lists] if lists else discover_lists(base)
        if not names:
            raise ExportError(f"no lists found for site: {site}")
        for name in names:
            dumps.append(export_list(source_dir, site, name, with_sites))
    if out_dir is not None:
        out = Path(out_dir)
        for d in dumps:
            target = out / d["site"]
            target.mkdir(parents=True, exist_ok=True)
            (target / f"{d['list']}.json").write_text(
                json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return dumps


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sites", default="", help="対象サイト(カンマ区切り)。省略時はフラット配置")
    ap.add_argument("--lists", default="", help="対象リスト(カンマ区切り)。省略時は全 CSV")
    ap.add_argument("--source-dir", default=str(DEFAULT_SOURCE), help="モック CSV のルート")
    ap.add_argument("--out-dir", default=None, help="指定時のみ JSON を書き出す(省略=dry-run)")
    args = ap.parse_args(argv)
    try:
        dumps = run(args.source_dir, split_names(args.sites), split_names(args.lists), args.out_dir)
    except ExportError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    mode = f"write -> {args.out_dir}" if args.out_dir else "dry-run (no files written)"
    print(f"[backup-export] mode: {mode}")
    for d in dumps:
        print(f"  {d['site']}/{d['list']}: {d['count']} items, {len(d['columns'])} columns")
    print(f"[backup-export] total lists: {len(dumps)}, items: {sum(d['count'] for d in dumps)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
