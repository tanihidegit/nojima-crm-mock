"""docs/**/*.html の相対リンク(href/src)整合性チェッカー(オフライン・標準ライブラリのみ)。

  * エラー  : 相対リンクの先のファイル/ディレクトリが存在しない、または #fragment の id が無い
  * 警告    : どの HTML からも参照されていない HTML(孤立モック)
  * 対象外  : http(s)/mailto/tel/data/javascript 等のスキーム付き、'/' 始まりの絶対パス、JS 連結で組み立てるリンク

実通信なし。HTML は読み取りのみで一切書き換えない。

Run:
  python -I tools/mock_nav/validate_links.py                 # 検証(エラーがあれば exit 1)
  python -I tools/mock_nav/validate_links.py --strict        # 警告も exit 1 にする
  python -I tools/mock_nav/validate_links.py --write-docs    # docs/mock_nav/ の2文書を再生成
"""
import argparse
from html.parser import HTMLParser
from pathlib import Path
import re
import sys
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "tools" / "mock_nav" / "known_broken.txt"
HOME_ENTRY = "docs/home/mocks/home_v2.html"

# タグ -> リンクを持つ属性
LINK_ATTRS = {
    "a": ("href",), "area": ("href",), "link": ("href",), "script": ("src",),
    "img": ("src",), "iframe": ("src",), "source": ("src",), "video": ("src", "poster"),
    "audio": ("src",), "embed": ("src",), "track": ("src",),
}
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]*:")


class Report:
    def __init__(self):
        self.html_files: List[str] = []
        self.edges: Dict[str, Set[str]] = {}       # HTML -> 参照先 HTML(実在のみ)
        self.errors: List[str] = []
        self.warnings: List[str] = []
        self.known: List[str] = []                 # baseline 登録済みの既知リンク切れ(失敗扱いにしない)
        self.checked = 0                           # 検証した相対リンク数
        self.skipped = 0                           # 対象外リンク数

    @property
    def ok(self) -> bool:
        return not self.errors


class _Collector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links: List[Tuple[str, int]] = []
        self.ids: Set[str] = set()

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        for k in ("id", "name"):
            if d.get(k):
                self.ids.add(d[k])
        for attr in LINK_ATTRS.get(tag, ()):
            v = d.get(attr)
            if v is not None:
                self.links.append((v.strip(), self.getpos()[0]))

    handle_startendtag = handle_starttag


def parse_html(text: str) -> Tuple[List[Tuple[str, int]], Set[str]]:
    c = _Collector()
    c.feed(text)
    c.close()
    return c.links, c.ids


def classify(raw: str) -> str:
    """'relative' | 'fragment' | 'skip'。"""
    if not raw or raw.startswith("/") or _SCHEME.match(raw):
        return "skip"
    if "' +" in raw or "+ '" in raw or '" +' in raw or "{{" in raw or "${" in raw:
        return "skip"                       # JS/テンプレートで組み立てるリンク
    if raw.startswith("#"):
        return "fragment" if len(raw) > 1 else "skip"
    return "relative"


def _rel(root: Path, p: Path) -> str:
    return Path(p).resolve().relative_to(Path(root).resolve()).as_posix()


def load_baseline(path: Optional[Path]) -> Set[Tuple[str, str]]:
    """known_broken.txt: 1行 '<リンク元ROOT相対パス> <TAB> <href/src の生値>'。# 始まりはコメント。"""
    out: Set[Tuple[str, str]] = set()
    if path and Path(path).exists():
        for ln in Path(path).read_text(encoding="utf-8").splitlines():
            if ln.strip() and not ln.startswith("#"):
                src, _, raw = ln.partition("	")
                out.add((src.strip(), raw.strip()))
    return out


def scan(root: Path = ROOT, docs: str = "docs", baseline: Optional[Set[Tuple[str, str]]] = None) -> Report:
    root = Path(root)
    baseline = baseline or set()
    seen_broken: Set[Tuple[str, str]] = set()
    rep = Report()
    files = sorted((root / docs).rglob("*.html"))
    parsed: Dict[str, Tuple[List[Tuple[str, int]], Set[str]]] = {}
    for f in files:
        rel = _rel(root, f)
        rep.html_files.append(rel)
        rep.edges[rel] = set()
        parsed[rel] = parse_html(f.read_text(encoding="utf-8", errors="replace"))

    referenced: Set[str] = set()
    for src, (links, ids) in parsed.items():
        for raw, line in links:
            kind = classify(raw)
            if kind == "skip":
                rep.skipped += 1
                continue
            rep.checked += 1
            if kind == "fragment":
                if unquote(raw[1:]) not in ids and raw[1:].lower() != "top":
                    rep.errors.append(f"{src}:{line}: 同一ファイル内アンカー切れ {raw}")
                continue
            sp = urlsplit(raw)
            target = (root / src).parent / unquote(sp.path)
            try:
                tgt_rel = _rel(root, target)
            except ValueError:
                rep.errors.append(f"{src}:{line}: リポジトリ外を指すリンク {raw}")
                continue
            if not target.exists():
                msg = f"{src}:{line}: リンク切れ {raw} -> {tgt_rel}"
                if (src, raw) in baseline:
                    seen_broken.add((src, raw))
                    rep.known.append(msg)
                else:
                    rep.errors.append(msg)
                continue
            if tgt_rel in parsed:
                if tgt_rel != src:
                    rep.edges[src].add(tgt_rel)
                    referenced.add(tgt_rel)
                if sp.fragment and unquote(sp.fragment) not in parsed[tgt_rel][1]:
                    rep.errors.append(f"{src}:{line}: アンカー切れ {raw} (#{sp.fragment} が {tgt_rel} に無い)")

    for src, raw in sorted(baseline - seen_broken):
        rep.errors.append(f"{src}: baseline に残っているが既に解消済み/存在しない {raw} (known_broken.txt から削除してください)")
    for rel in rep.html_files:
        if rel not in referenced:
            rep.warnings.append(f"{rel}: どの HTML からも参照されていない(孤立)")
    return rep


# ---- 自動生成ドキュメント --------------------------------------------------

def _mermaid_id(path: str) -> str:
    return "n_" + re.sub(r"[^0-9A-Za-z]", "_", path)


def _short(path: str) -> str:
    return path[len("docs/"):] if path.startswith("docs/") else path


def _inbound(rep: Report) -> Dict[str, int]:
    inbound = {p: 0 for p in rep.html_files}
    for outs in rep.edges.values():
        for t in outs:
            inbound[t] += 1
    return inbound


def render_inventory(rep: Report) -> str:
    inbound = _inbound(rep)
    n_edges = sum(len(v) for v in rep.edges.values())
    out = [
        "# モック HTML インベントリ(自動生成スナップショット)", "",
        "> `python -I tools/mock_nav/validate_links.py --write-docs` で再生成。手編集しない。",
        "> 実通信なし・架空データのモック群の相互リンク一覧(HTML→HTML の相対リンクのみ)。", "",
        f"- HTML ファイル数: {len(rep.html_files)}",
        f"- HTML→HTML リンク(重複除く): {n_edges}",
        f"- 検証した相対リンク: {rep.checked} / 対象外(外部・絶対・動的): {rep.skipped}",
        f"- エラー: {len(rep.errors)} / 既知リンク切れ(baseline): {len(rep.known)} / 警告(未参照): {len(rep.warnings)}", "",
        "## 一覧", "",
        "| ファイル | 被リンク数 | 発リンク数 | 発リンク先 |",
        "|---|---:|---:|---|",
    ]
    for p in rep.html_files:
        outs = sorted(rep.edges[p])
        dests = "<br>".join(f"`{_short(t)}`" for t in outs) or "—"
        out.append(f"| `{_short(p)}` | {inbound[p]} | {len(outs)} | {dests} |")
    out += ["", "## 未参照(孤立)HTML", ""]
    orphans = [p for p in rep.html_files if inbound[p] == 0]
    out += [f"- `{_short(p)}`" for p in orphans] or ["- なし"]
    out += ["", "## リンク切れ(新規エラー)", ""]
    out += [f"- {e}" for e in rep.errors] or ["- なし"]
    out += ["", "## 既知のリンク切れ(baseline・既存モックは無変更のため別 Issue で修正)", ""]
    out += [f"- {e}" for e in rep.known] or ["- なし"]
    return "\n".join(out) + "\n"


def _levels(rep: Report, entry: str) -> Dict[str, int]:
    dist = {entry: 0}
    queue = [entry]
    while queue:
        cur = queue.pop(0)
        for nxt in sorted(rep.edges.get(cur, ())):
            if nxt not in dist:
                dist[nxt] = dist[cur] + 1
                queue.append(nxt)
    return dist


def render_map(rep: Report, entry: str = HOME_ENTRY) -> str:
    dist = _levels(rep, entry) if entry in rep.edges else {}
    layers: Dict[int, List[str]] = {}
    for p, d in dist.items():
        layers.setdefault(d, []).append(p)
    unreachable = [p for p in rep.html_files if p not in dist]
    labels = {0: "ホーム", 1: "ランディング/一次遷移", 2: "詳細/二次遷移"}
    out = [
        "# モック遷移マップ(自動生成スナップショット)", "",
        "> `python -I tools/mock_nav/validate_links.py --write-docs` で再生成。手編集しない。",
        f"> 起点: `{_short(entry)}`。起点からの最短ホップ数で階層化(HTML→HTML の相対リンクのみ)。", "",
        "## 階層(テキスト)", "",
    ]
    for d in sorted(layers):
        out.append(f"### {labels.get(d, f'{d}次遷移')}(ホップ {d})")
        out.append("")
        for p in sorted(layers[d]):
            outs = sorted(rep.edges[p])
            out.append(f"- `{_short(p)}`" + (" → " + ", ".join(f"`{_short(t)}`" for t in outs) if outs else ""))
        out.append("")
    out += ["### 起点から到達できないモック", ""]
    out += [f"- `{_short(p)}`" for p in unreachable] or ["- なし"]
    out += ["", "## 遷移図(mermaid / GitHub 上でレンダリング。外部 CDN 不使用)", "",
            "```mermaid", "graph LR"]
    for p in rep.html_files:
        out.append(f'  {_mermaid_id(p)}["{_short(p)}"]')
    for p in rep.html_files:
        for t in sorted(rep.edges[p]):
            out.append(f"  {_mermaid_id(p)} --> {_mermaid_id(t)}")
    out += ["```", ""]
    return "\n".join(out)


def write_docs(rep: Report, root: Path = ROOT) -> List[Path]:
    d = Path(root) / "docs" / "mock_nav"
    d.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, text in (("MOCK_INVENTORY.md", render_inventory(rep)), ("NAVIGATION_MAP.md", render_map(rep))):
        p = d / name
        p.write_text(text, encoding="utf-8", newline="\n")
        paths.append(p)
    return paths


def main(argv: Optional[List[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=str(ROOT), help="リポジトリルート(既定: 本リポジトリ)")
    ap.add_argument("--baseline", default=str(BASELINE), help="既知リンク切れ一覧(既定: tools/mock_nav/known_broken.txt)")
    ap.add_argument("--strict", action="store_true", help="警告(孤立 HTML)も失敗扱いにする")
    ap.add_argument("--write-docs", action="store_true", help="docs/mock_nav/ の2文書を再生成")
    a = ap.parse_args(argv)
    root = Path(a.root)
    rep = scan(root, baseline=load_baseline(Path(a.baseline)))
    for k in rep.known:
        print(f"KNOWN: {k}")
    for e in rep.errors:
        print(f"ERROR: {e}")
    for w in rep.warnings:
        print(f"WARN: {w}")
    print(f"SUMMARY: html={len(rep.html_files)} checked={rep.checked} skipped={rep.skipped} "
          f"errors={len(rep.errors)} known={len(rep.known)} warnings={len(rep.warnings)}")
    if a.write_docs:
        for p in write_docs(rep, root):
            print(f"wrote {_rel(root, p)}")
    if rep.errors or (a.strict and rep.warnings):
        return 1
    print("OK: mock_nav links valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
