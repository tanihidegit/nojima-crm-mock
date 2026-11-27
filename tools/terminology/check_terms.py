"""Check docs for non-canonical terminology listed in CANONICAL_TERMS.md."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from html import unescape
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
TERMS_FILE = ROOT / "docs/glossary/CANONICAL_TERMS.md"


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    term: str
    canonical: str
    excerpt: str


def load_terms(path: Path = TERMS_FILE) -> list[tuple[str, str]]:
    """Return (forbidden alias, preferred term) pairs from the canonical table."""
    pairs: list[tuple[str, str]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[0] in ("公式用語", "---") or set(cells[0]) == {"-"}:
            continue
        official, aliases = cells[0], cells[1]
        for alias in re.split(r"[,、;；]|<br\s*/?>", aliases, flags=re.IGNORECASE):
            alias = alias.strip().strip("`*_ ")
            if alias and alias not in ("—", "-") and alias != official:
                pairs.append((alias, official))
    return pairs


def _pattern(term: str) -> re.Pattern[str]:
    escaped = re.escape(term)
    # English acronyms/words must not match as a substring of a longer identifier.
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]*", term):
        return re.compile(rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])", re.IGNORECASE)
    return re.compile(escaped, re.IGNORECASE)


def scan(root: Path = ROOT, terms_file: Path = TERMS_FILE) -> list[Finding]:
    pairs = [(alias, official, _pattern(alias)) for alias, official in load_terms(terms_file)]
    findings: list[Finding] = []
    excluded = {terms_file.resolve(), (root / "docs/glossary/TERM_AUDIT_1127.md").resolve()}
    docs = root / "docs"
    if not docs.exists():
        return findings
    for path in sorted(p for p in docs.rglob("*") if p.is_file() and p.suffix.lower() in {".md", ".html"}):
        if path.resolve() in excluded:
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError):
            continue
        for number, line in enumerate(lines, 1):
            visible = unescape(re.sub(r"<[^>]*>", " ", line)) if path.suffix.lower() == ".html" else line
            for alias, official, pattern in pairs:
                if pattern.search(visible):
                    findings.append(Finding(path.relative_to(root).as_posix(), number, alias, official, visible.strip()[:180]))
    return findings


def render_report(findings: list[Finding]) -> str:
    counts: dict[str, int] = {}
    for finding in findings:
        counts[finding.path] = counts.get(finding.path, 0) + 1
    lines = ["# 用語統一チェック結果", "", f"違反件数: **{len(findings)}**", "", "## ファイル別件数", ""]
    if counts:
        lines += ["| ファイル | 件数 |", "|---|---:|"]
        lines += [f"| `{path}` | {count} |" for path, count in sorted(counts.items())]
    else:
        lines.append("違反はありません。")
    lines += ["", "## 違反箇所", ""]
    lines += [f"- `{f.path}:{f.line}`: 「{f.term}」→「{f.canonical}」 — {f.excerpt}" for f in findings]
    return "\n".join(lines) + "\n"


def render_summary(findings: list[Finding]) -> str:
    counts: dict[str, int] = {}
    for finding in findings:
        counts[finding.path] = counts.get(finding.path, 0) + 1
    lines = ["# 用語違反監査サマリー（2026-11-27）", "", "基準: 最新 main `fed26a9`。対象は既存 `docs/**/*.md` / `docs/**/*.html`。用語表とこの監査ファイルは除外。既存文書は変更していない。", "", f"違反箇所合計: **{len(findings)}**（一致単位。文脈確認前の候補）", "", "| ファイル | 件数 |", "|---|---:|"]
    lines.extend(f"| `{path}` | {count} |" for path, count in sorted(counts.items()))
    lines += ["", "## 補足", "", "一致数は行ごとのNG語出現数で、同じ行に複数の語があれば複数件です。引用・歴史的記述・例示も一致するため、個々の修正は文脈を確認して別PRで行います。詳細な行別結果は `python tools/terminology/check_terms.py` で出力できます。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true", help="違反があれば終了コード1")
    parser.add_argument("--output", type=Path, help="Markdownレポートの保存先（省略時は標準出力）")
    parser.add_argument("--summary-only", action="store_true", help="ファイル別件数だけを出力")
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    parser.add_argument("--terms", type=Path, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    terms_file = args.terms or args.root / "docs/glossary/CANONICAL_TERMS.md"
    findings = scan(args.root, terms_file)
    report = render_summary(findings) if args.summary_only else render_report(findings)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report, encoding="utf-8")
        print(f"用語チェック: {len(findings)}件。レポート: {args.output}")
    else:
        print(report, end="")
    return 1 if args.strict and findings else 0


if __name__ == "__main__":
    sys.exit(main())
