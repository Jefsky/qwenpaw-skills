# -*- coding: utf-8 -*-
"""Static audit of a single HTML page: document basics, semantics, accessible names,
generic copy, interaction and layout risks. Stdlib only, no network access.

Usage:
    python scripts/audit_page.py page.html
    python scripts/audit_page.py page.html --json
    python scripts/audit_page.py page.html --out report.md

Findings are hints for a human/agent review, not a substitute for looking at the page.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
TEXT_INPUT_TYPES = {"", "text", "email", "search", "password", "tel", "url", "number"}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
FIXES = {
    "doc.doctype": "Start the file with <!DOCTYPE html>.",
    "doc.lang": "Add lang=\"en\" (or the real language) to <html>.",
    "doc.title_missing": "Add a <title> that names the page and what it is for.",
    "doc.title_length": "Keep the title between 10 and 65 characters and specific to the page.",
    "doc.viewport": "Add <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">.",
    "doc.meta_description": "Add a one-sentence <meta name=\"description\">.",
    "heading.h1_count": "Use exactly one <h1> that states what the page helps the visitor do.",
    "heading.skip": "Do not skip heading levels; go h1 -> h2 -> h3 in order.",
    "landmark.main_missing": "Wrap the primary content in <main>.",
    "img.alt_missing": "Give every content image a short alt text (alt=\"\" if purely decorative).",
    "control.name_missing": "Give the button/link an accessible name: visible text, alt text or aria-label.",
    "input.label_missing": "Connect each field to a <label for=...>, wrap it in <label>, or add aria-label.",
    "id.duplicate": "Make every id unique; reference the right element from labels/anchors.",
    "link.placeholder_href": "Point the link at the real destination or render a <button> instead.",
    "button.no_type": "Set type=\"button\" or type=\"submit\" explicitly on buttons inside a form.",
    "a.blank_no_rel": "Add rel=\"noopener noreferrer\" to target=\"_blank\" links.",
    "script.head_blocking": "Add defer (or type=\"module\") / move the script before </body>.",
    "img.no_dimensions": "Set width and height attributes to reserve space and avoid layout shift.",
    "style.fixed_width": "Replace fixed pixel widths over 600px with max-width + width: 100%.",
    "style.tiny_font": "Keep body copy at 16px or larger (12px absolute minimum).",
    "copy.generic": "Replace generic copy with the concrete outcome, audience and next step.",
    "copy.placeholder": "Remove placeholder text before shipping.",
}

GENERIC_COPY = [
    ("copy.placeholder", r"\blorem ipsum\b", "Latin placeholder text", "high"),
    ("copy.placeholder", r"\byour (?:tagline|headline|slogan)\b", "placeholder headline", "high"),
    ("copy.placeholder", r"\binsert [a-z ]{0,24}here\b", "placeholder instruction", "high"),
    ("copy.placeholder", r"\[(?:insert|add|your)[^\]]{0,30}\]", "bracketed placeholder", "high"),
    ("copy.placeholder", r"\b(?:tbd|to be determined|coming soon|under construction)\b", "unfinished-copy marker", "medium"),
    ("copy.placeholder", r"\bcopyright\s+(?:©\s*)?(?:20xx|xxxx|year|\[year\])\b", "placeholder year", "low"),
    ("copy.generic", r"\bwelcome to (?:our|my) (?:website|site|page|homepage)\b", "generic welcome line", "medium"),
    ("copy.generic", r"\bfeature (?:one|two|three|four|1|2|3|4)\b", "numbered placeholder feature", "medium"),
    ("copy.generic", r"\b(?:we are|is) (?:a|the) leading\b|\bleading provider of\b", "unsupported superlative", "medium"),
    ("copy.generic", r"\bclick here\b", "non-descriptive link text", "medium"),
    ("copy.generic", r"\blearn more\b", "vague call to action without an outcome", "low"),
    ("copy.generic", r"\bget started\b", "generic call to action (say what starts)", "low"),
    ("copy.generic", r"\bsubscribe to our newsletter\b", "generic CTA copy", "low"),
    ("copy.generic", r"\bsubmit\b", "generic button label (name the action)", "low"),
]

WIDTH_RE = re.compile(r"(?<![a-z-])width\s*:\s*(\d{3,})\s*px", re.IGNORECASE)
FONT_RE = re.compile(r"font-size\s*:\s*(\d+(?:\.\d+)?)\s*px", re.IGNORECASE)


class Auditor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.findings: list[dict] = []
        self.declared_doctype = False
        self.html_lang = None
        self.title_parts: list[str] = []
        self.in_title = False
        self.has_viewport = False
        self.has_description = False
        self.has_main = False
        self.headings: list[dict] = []
        self.heading_stack: list[dict] = []
        self.controls: list[dict] = []       # open button/a records collecting text
        self.closed_controls: list[dict] = []
        self.inputs: list[dict] = []
        self.label_fors: set[str] = set()
        self.label_depth = 0
        self.collectors: list[dict] = []     # generic text collectors (headings, controls)
        self.ids: dict[str, list[tuple[int, int]]] = {}
        self.tag_stack: list[str] = []
        self.in_head = False
        self.in_style = False
        self.in_script = False
        self.style_buffer: list[str] = []
        self.script_buffer: list[str] = []
        self.style_pos: tuple[int, int] = (1, 0)
        self.reported_style_keys: set[str] = set()

    # ------------------------------------------------------------------ helpers
    def add(self, severity: str, code: str, line: int, message: str) -> None:
        self.findings.append({
            "severity": severity,
            "code": code,
            "line": line,
            "message": message,
            "fix": FIXES.get(code, ""),
        })

    def _scan_style_text(self, text: str, base_line: int) -> None:
        for match in WIDTH_RE.finditer(text):
            width = int(match.group(1))
            if width > 600:
                key = f"w:{width}:{base_line}"
                if key not in self.reported_style_keys:
                    self.reported_style_keys.add(key)
                    self.add("medium", "style.fixed_width", base_line,
                             f"fixed width {width}px (over 600px) can overflow small screens")
        for match in FONT_RE.finditer(text):
            size = float(match.group(1))
            if size < 12:
                key = f"f:{size}:{base_line}"
                if key not in self.reported_style_keys:
                    self.reported_style_keys.add(key)
                    self.add("medium", "style.tiny_font", base_line, f"font-size {size:g}px is below 12px")

    # ------------------------------------------------------------------ parser events
    def handle_decl(self, decl: str) -> None:
        if decl.strip().lower().startswith("doctype html"):
            self.declared_doctype = True

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attr = {name.lower(): (value if value is not None else "") for name, value in attrs}
        line = self.getpos()[0]
        self.tag_stack.append(tag)

        if tag == "html":
            self.html_lang = (attr.get("lang") or "").strip() or None
        elif tag == "head":
            self.in_head = True
        elif tag == "title":
            self.in_title = True
        elif tag == "main" or attr.get("role") == "main":
            self.has_main = True
        elif tag == "meta":
            name = attr.get("name", "").lower()
            if name == "viewport":
                self.has_viewport = True
            elif name == "description":
                self.has_description = bool(attr.get("content", "").strip())
        elif tag == "img":
            alt = attr.get("alt")
            if alt is None:
                self.add("high", "img.alt_missing", line, "<img> has no alt attribute (use alt=\"\" if decorative)")
            if "width" not in attr or "height" not in attr:
                self.add("low", "img.no_dimensions", line,
                         f"<img src=\"{attr.get('src', '?')[:40]}\"> has no width/height attributes")
            for collector in self.collectors:
                if collector["kind"] == "control" and attr.get("alt"):
                    collector["parts"].append(attr["alt"])
        elif tag == "label":
            if attr.get("for"):
                self.label_fors.add(attr["for"])
            self.label_depth += 1
        elif tag == "style":
            self.in_style = True
            self.style_buffer = []
            self.style_pos = self.getpos()
        elif tag == "script":
            self.in_script = True
            self.script_buffer = []
            if self.in_head and "src" in attr and "defer" not in attr and "async" not in attr \
                    and attr.get("type", "").lower() != "module":
                self.add("medium", "script.head_blocking", line,
                         f"blocking script in <head>: {attr.get('src', '')[:50] or 'inline script'}")
        elif tag == "a":
            if "href" not in attr or attr.get("href", "").strip() in ("", "#"):
                self.add("medium", "link.placeholder_href", line, "<a> without a real destination")
            if attr.get("target", "").lower() == "_blank":
                rel = attr.get("rel", "").lower()
                if "noopener" not in rel and "noreferrer" not in rel:
                    self.add("low", "a.blank_no_rel", line, "target=\"_blank\" without rel=\"noopener\"")
            self._open_control("a", attr, line)
        elif tag == "button":
            if "type" not in attr and "form" in self.tag_stack[:-1]:
                self.add("low", "button.no_type", line, "<button> inside a <form> without type attribute")
            self._open_control("button", attr, line)
        elif tag in ("input", "textarea", "select"):
            if tag == "input":
                kind = attr.get("type", "").lower()
                if kind in ("hidden", "submit", "button", "reset", "image"):
                    return
            self.inputs.append({"line": line, "id": attr.get("id", ""), "attrs": attr,
                                "in_label": self.label_depth > 0, "tag": tag})
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            record = {"level": int(tag[1]), "line": line, "parts": [], "kind": "heading", "has_name": True}
            self.headings.append(record)
            self.heading_stack.append(record)
            self.collectors.append(record)

        if "id" in attr and attr["id"].strip():
            self.ids.setdefault(attr["id"].strip(), []).append((line, self.getpos()[1]))
        if "style" in attr and attr["style"]:
            self._scan_style_text(attr["style"], line)

    def _open_control(self, tag: str, attr: dict, line: int) -> None:
        has_name = bool(attr.get("aria-label", "").strip() or attr.get("aria-labelledby", "").strip()
                        or attr.get("title", "").strip())
        record = {"kind": "control", "tag": tag, "line": line, "parts": [], "has_name": has_name,
                  "depth": sum(1 for t in self.tag_stack if t in ("a", "button"))}
        self.controls.append(record)
        self.collectors.append(record)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "head":
            self.in_head = False
        elif tag == "title":
            self.in_title = False
        elif tag == "style":
            self.in_style = False
            text = "".join(self.style_buffer)
            self._scan_style_text(text, self.style_pos[0])
        elif tag == "script":
            self.in_script = False
            self.script_buffer = []
        elif tag == "label":
            self.label_depth = max(0, self.label_depth - 1)
        elif tag in ("a", "button"):
            for index in range(len(self.controls) - 1, -1, -1):
                record = self.controls[index]
                if record["tag"] == tag:
                    self.controls.pop(index)
                    if record in self.collectors:
                        self.collectors.remove(record)
                    self.closed_controls.append(record)
                    break
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6") and self.heading_stack:
            record = self.heading_stack.pop()
            if record in self.collectors:
                self.collectors.remove(record)
        if tag in self.tag_stack:
            for index in range(len(self.tag_stack) - 1, -1, -1):
                if self.tag_stack[index] == tag:
                    del self.tag_stack[index]
                    break

    def handle_data(self, data: str) -> None:
        if self.in_style:
            self.style_buffer.append(data)
            return
        if self.in_script:
            self.script_buffer.append(data)
            return
        if self.in_title:
            self.title_parts.append(data)
            return
        if not data.strip():
            return
        for record in self.collectors:
            record["parts"].append(data)
        self._check_copy(data)

    def _check_copy(self, text: str) -> None:
        lowered = re.sub(r"\s+", " ", text.lower())
        line = self.getpos()[0]
        for code, pattern, label, severity in GENERIC_COPY:
            for match in re.finditer(pattern, lowered):
                self.add(severity, code, line, f"\"{match.group(0)}\": {label}")

    # ------------------------------------------------------------------ wrap up
    def finish(self) -> list[dict]:
        if not self.declared_doctype:
            self.add("medium", "doc.doctype", 1, "missing <!DOCTYPE html>")
        if not self.html_lang:
            self.add("medium", "doc.lang", 1, "<html> has no lang attribute")
        title = re.sub(r"\s+", " ", "".join(self.title_parts)).strip()
        if not title:
            self.add("high", "doc.title_missing", 1, "no <title> text")
        elif not (10 <= len(title) <= 65):
            self.add("low", "doc.title_length", 1, f"<title> is {len(title)} characters (aim for 10-65): \"{title[:70]}\"")
        if not self.has_viewport:
            self.add("high", "doc.viewport", 1, "no viewport meta tag; phones will render the desktop layout zoomed out")
        if not self.has_description:
            self.add("low", "doc.meta_description", 1, "no meta description")
        if not self.has_main:
            self.add("medium", "landmark.main_missing", 1, "no <main> landmark")

        h1_count = sum(1 for item in self.headings if item["level"] == 1)
        if h1_count == 0:
            self.add("high", "heading.h1_count", 1, "no <h1> on the page")
        elif h1_count > 1:
            for item in [h for h in self.headings if h["level"] == 1][1:]:
                self.add("medium", "heading.h1_count", item["line"], "more than one <h1>")
        previous = 0
        for item in self.headings:
            if previous and item["level"] > previous + 1:
                self.add("low", "heading.skip", item["line"],
                         f"heading jumps from h{previous} to h{item['level']}")
            previous = item["level"]

        for control in self.closed_controls:
            name = " ".join("".join(control["parts"]).split())
            if not name and not control["has_name"]:
                self.add("high", "control.name_missing", control["line"],
                         f"<{control['tag']}> has no visible text, alt or aria-label")
            elif name and re.fullmatch(r"(?i)(click here|learn more|get started|submit|read more|more|here|>|×|x|\+|-|←|→)", name):
                self.add("low", "copy.generic", control["line"],
                         f"<{control['tag']}> text \"{name}\" does not say what will happen")

        for item in self.inputs:
            attrs = item["attrs"]
            labelled = (item["id"] and item["id"] in self.label_fors) or item["in_label"] \
                or attrs.get("aria-label", "").strip() or attrs.get("aria-labelledby", "").strip() \
                or attrs.get("title", "").strip() or attrs.get("placeholder", "").strip()
            if not labelled:
                self.add("high", "input.label_missing", item["line"], f"<{item['tag']}> field has no label")

        for element_id, places in self.ids.items():
            if len(places) > 1:
                self.add("medium", "id.duplicate", places[1][0],
                         f"id \"{element_id}\" is used {len(places)} times (lines {', '.join(str(p[0]) for p in places)})")

        self.findings.sort(key=lambda item: (SEVERITY_ORDER[item["severity"]], item["line"], item["code"]))
        return self.findings


def audit_html(html: str) -> list[dict]:
    auditor = Auditor()
    auditor.feed(html)
    auditor.close()
    return auditor.finish()


def format_markdown(page: str, findings: list[dict]) -> str:
    counts = Counter(item["severity"] for item in findings)
    codes = Counter(item["code"] for item in findings)
    lines = [f"# Frontend audit: {page}", ""]
    lines.append(f"Findings: {len(findings)} (high {counts.get('high', 0)}, medium {counts.get('medium', 0)}, low {counts.get('low', 0)})")
    if codes:
        lines.append("")
        lines.append("By check: " + ", ".join(f"{code} x{count}" for code, count in sorted(codes.items())))
    for severity in ("high", "medium", "low"):
        group = [item for item in findings if item["severity"] == severity]
        if not group:
            continue
        lines.append("")
        lines.append(f"## {severity.capitalize()}")
        for item in group:
            lines.append(f"- [{item['code']}] line {item['line']}: {item['message']}")
            if item["fix"]:
                lines.append(f"  - fix: {item['fix']}")
    if not findings:
        lines.append("")
        lines.append("No findings. Still review copy and the primary task by reading the page.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit one HTML page and report findings.")
    parser.add_argument("page", help="Path to the HTML file")
    parser.add_argument("--json", action="store_true", help="Print findings as JSON instead of Markdown")
    parser.add_argument("--out", help="Also write the report to this file")
    args = parser.parse_args(argv)
    try:
        html = Path(args.page).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"error: cannot read {args.page}: {exc}")
        return 2
    findings = audit_html(html)
    if args.json:
        report = json.dumps({"page": args.page, "count": len(findings),
                             "by_severity": dict(Counter(item["severity"] for item in findings)),
                             "findings": findings}, ensure_ascii=False, indent=2) + "\n"
    else:
        report = format_markdown(args.page, findings)
    if args.out:
        try:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(report, encoding="utf-8")
        except OSError as exc:
            print(f"error: cannot write {args.out}: {exc}")
            return 2
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
