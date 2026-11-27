"""Small dependency-free static accessibility audit for docs HTML mocks.

This is a triage tool, not a WCAG conformance evaluator. It checks HTML and
inline styles only; external CSS, computed styles, and runtime behavior are out
of scope.
"""
from __future__ import annotations

import argparse
from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


def parse_color(value: str):
    value = value.strip().lower()
    if value.startswith("#"):
        raw = value[1:]
        if len(raw) == 3:
            raw = "".join(ch * 2 for ch in raw)
        if len(raw) == 6 and re.fullmatch(r"[0-9a-f]{6}", raw):
            return tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))
    m = re.fullmatch(r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*[\d.]+)?\s*\)", value)
    if m:
        rgb = tuple(int(x) for x in m.groups())
        if all(x <= 255 for x in rgb):
            return rgb
    return None


def contrast_ratio(foreground, background):
    def luminance(rgb):
        channels = []
        for channel in rgb:
            c = channel / 255
            channels.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
        return sum(c * w for c, w in zip(channels, (0.2126, 0.7152, 0.0722)))
    a, b = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (a + 0.05) / (b + 0.05)


class AuditParser(HTMLParser):
    def __init__(self, path: str):
        super().__init__(convert_charrefs=True)
        self.path = path
        self.violations: list[dict[str, Any]] = []
        self.heading_level = 0
        self.landmarks = set()
        self.elements = []

    def add(self, code, severity, message, line=None, **extra):
        row = {"file": self.path, "line": line or self.getpos()[0], "code": code,
               "severity": severity, "message": message}
        row.update(extra)
        self.violations.append(row)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        line = self.getpos()[0]
        self.elements.append(tag)
        if tag in {"nav", "main", "header", "footer"}:
            self.landmarks.add(tag)
        if tag == "img" and "alt" not in attrs:
            self.add("img-alt-missing", "high", "img 要素に alt 属性がありません。", line)
        if tag == "button" and not attrs.get("aria-label", "").strip():
            self.add("button-aria-label-missing", "medium", "button に aria-label がありません。テキストだけで名前が伝わるか確認してください。", line)
        if re.fullmatch(r"h[1-6]", tag):
            level = int(tag[1])
            if self.heading_level and level > self.heading_level + 1:
                self.add("heading-level-skip", "medium", f"見出しが h{self.heading_level} から h{level} に飛んでいます。", line)
            self.heading_level = level
        if "tabindex" in attrs:
            try:
                tabindex = int(attrs["tabindex"])
            except (TypeError, ValueError):
                tabindex = None
            if tabindex is not None and tabindex > 0:
                self.add("positive-tabindex", "medium", f"tabindex={tabindex} は自然なフォーカス順を崩す可能性があります。", line)
        if "onclick" in attrs and tag not in {"a", "button", "input", "select", "textarea"}:
            keyboard_handler = any(k in attrs for k in ("onkeydown", "onkeyup", "onkeypress"))
            if not keyboard_handler:
                self.add("click-without-keyboard", "high", f"{tag} に click イベントがありますが、キーボードイベントがありません。", line)
        style = attrs.get("style", "")
        declarations = {}
        for item in style.split(";"):
            if ":" in item:
                key, value = item.split(":", 1)
                declarations[key.strip().lower()] = value.strip()
        fg = parse_color(declarations.get("color", ""))
        bg = parse_color(declarations.get("background-color", ""))
        if fg and bg:
            ratio = contrast_ratio(fg, bg)
            if ratio < 4.5:
                self.add("inline-contrast-low", "high", f"インライン色のコントラスト比が {ratio:.2f}:1 です（通常文字の目安 4.5:1）。", line, ratio=round(ratio, 2))

    def close(self):
        super().close()
        for landmark in ("nav", "main", "header", "footer"):
            if landmark not in self.landmarks:
                self.add("landmark-missing", "low", f"{landmark} ランドマーク要素が見つかりません。", 1, landmark=landmark)


def scan_html(root: Path):
    files = sorted((p for p in (root / "docs").rglob("*.html") if p.is_file()), key=lambda p: p.as_posix().lower())
    violations = []
    for path in files:
        parser = AuditParser(path.relative_to(root).as_posix())
        try:
            parser.feed(path.read_text(encoding="utf-8", errors="replace"))
            parser.close()
        except Exception as exc:  # malformed HTML should not abort the repository audit
            parser.add("html-parse-error", "low", f"HTML の解析中にエラー: {exc}")
        violations.extend(parser.violations)
    return files, violations


def markdown_report(files, violations):
    by_severity = Counter(v["severity"] for v in violations)
    by_file = Counter(v["file"] for v in violations)
    lines = ["# HTML アクセシビリティ簡易監査", "", f"- 対象 HTML: {len(files)} ファイル", f"- 検出項目: {len(violations)} 件", "", "## 重要度別", "", "| 重要度 | 件数 |", "|---|---:|"]
    for sev in SEVERITY_ORDER:
        lines.append(f"| {sev} | {by_severity[sev]} |")
    lines += ["", "## ファイル別", "", "| ファイル | 件数 |", "|---|---:|"]
    for name, count in sorted(by_file.items(), key=lambda item: (-item[1], item[0])):
        lines.append(f"| `{name}` | {count} |")
    lines += ["", "## 検出一覧", "", "| 重要度 | ファイル:行 | 項目 | 内容 |", "|---|---|---|---|"]
    for v in sorted(violations, key=lambda x: (SEVERITY_ORDER[x["severity"]], x["file"], x["line"], x["code"])):
        message = v["message"].replace("|", "\\|")
        lines.append(f"| {v['severity']} | `{v['file']}:{v['line']}` | `{v['code']}` | {message} |")
    lines += ["", "> このツールは HTML とインライン style の静的簡易チェックです。外部 CSS の計算済み色、動的 UI、実際のキーボード操作、スクリーンリーダーでの検証は含みません。WCAG 2.2 AA 適合を保証するものではなく、検出結果は人手で確認してください。", ""]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=ROOT, help="リポジトリのルート")
    ap.add_argument("--json-output", type=Path, help="違反 JSON の出力先（省略時は標準出力）")
    ap.add_argument("--markdown-output", type=Path, help="Markdown レポート出力先")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    files, violations = scan_html(root)
    payload = {"root": str(root), "html_files_scanned": len(files), "violation_count": len(violations), "counts_by_severity": dict(Counter(v["severity"] for v in violations)), "violations": violations}
    rendered = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.json_output:
        args.json_output.parent.mkdir(parents=True, exist_ok=True)
        args.json_output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    if args.markdown_output:
        args.markdown_output.parent.mkdir(parents=True, exist_ok=True)
        args.markdown_output.write_text(markdown_report(files, violations), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
