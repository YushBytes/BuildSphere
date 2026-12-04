"""
Static accessibility checks (Phase 7). HTML is parsed with the standard
library parser; JSX/TSX/Vue templates use pattern heuristics. No browser runs
(no safe browser runtime exists in the sandbox yet), so dynamic content,
colour contrast, focus order and ARIA semantics at runtime are NOT checked.
Passing these checks is not an accessibility compliance assessment.
"""

import re
from html.parser import HTMLParser
from typing import Any

from .contracts import finding

CHECK = "accessibility"
_MARKUP_EXT = (".html", ".htm")
_TEMPLATE_EXT = (".jsx", ".tsx", ".vue", ".svelte")
_LABELLED = ("aria-label", "aria-labelledby", "title")
_JSX_IMG = re.compile(r"<img\b(?![^>]*\balt\s*=)[^>]*>", re.I)
_JSX_INPUT = re.compile(
    r"<input\b(?![^>]*\b(?:aria-label|aria-labelledby|id|type\s*=\s*['\"](?:hidden|submit|"
    r"button)['\"])\b)[^>]*>",
    re.I,
)


class _Html(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.issues: list[tuple[str, int, str]] = []
        self.label_for: set[str] = set()
        self.controls: list[tuple[str, int, dict[str, str | None]]] = []
        self.headings: list[tuple[int, int]] = []
        self.html_lang: bool | None = None
        self.has_title = False
        self.open_label = 0
        self._text_stack: list[tuple[str, int, dict[str, str | None], list[str]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        line = self.getpos()[0]
        if tag == "html":
            self.html_lang = bool(a.get("lang"))
        elif tag == "title":
            self.has_title = True
        elif tag == "img" and "alt" not in a and a.get("role") != "presentation":
            self.issues.append(("img_missing_alt", line, "<img> without an alt attribute"))
        elif tag == "label":
            self.open_label += 1
            if a.get("for"):
                self.label_for.add(str(a["for"]))
        elif tag in ("input", "select", "textarea"):
            if a.get("type") not in ("hidden", "submit", "button", "reset", "image") and not self.open_label:
                self.controls.append((tag, line, a))
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.headings.append((int(tag[1]), line))
        if tag in ("button", "a"):
            for t in self._text_stack:
                t[3].append("[nested]")
            self._text_stack.append((tag, line, a, []))
        elif tag == "img" and self._text_stack and a.get("alt"):
            self._text_stack[-1][3].append(str(a.get("alt")))

    def handle_endtag(self, tag: str) -> None:
        if tag == "label":
            self.open_label = max(0, self.open_label - 1)
        if tag in ("button", "a") and self._text_stack and self._text_stack[-1][0] == tag:
            name, line, a, texts = self._text_stack.pop()
            if not "".join(texts).strip() and not any(a.get(k) for k in _LABELLED):
                rule = "button_missing_name" if name == "button" else "link_missing_name"
                self.issues.append((rule, line, f"<{name}> without text or an accessible name"))

    def handle_data(self, data: str) -> None:
        if self._text_stack:
            self._text_stack[-1][3].append(data)


_RULES = {
    "img_missing_alt": ("medium", "Image without alternative text", 'Add alt text (alt="" for decorative images).'),
    "control_missing_label": ("medium", "Form control without a label", "Associate a <label> or aria-label."),
    "button_missing_name": ("medium", "Button without an accessible name", "Give the button text or aria-label."),
    "link_missing_name": ("low", "Link without an accessible name", "Give the link text or aria-label."),
    "html_missing_lang": ("low", "Document language not declared", "Add a lang attribute to <html>."),
    "heading_level_skipped": ("low", "Heading level skipped", "Keep heading levels sequential."),
    "document_missing_title": ("low", "Document without a <title>", "Add a descriptive <title>."),
}


def scan(view: Any) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    html_files = template_files = 0

    def add(path: str, rule: str, line: int | None, detail: str, kind: str) -> None:
        severity, title, rec = _RULES[rule]
        findings.append(
            finding(
                check_id=CHECK,
                rule=f"a11y.{rule}",
                category="accessibility",
                severity=severity,
                confidence="high" if kind == "static_indicator" else "low",
                kind=kind,
                title=title,
                description=detail,
                path=path,
                line_start=line,
                recommendation=rec,
                evidence={"method": "html_parser" if kind == "static_indicator" else "pattern"},
                extra=detail[:60],
            )
        )

    for path, text in sorted(view.texts.items()):
        lower = path.lower()
        if lower.endswith(_MARKUP_EXT):
            html_files += 1
            parser = _Html()
            try:
                parser.feed(text)
                parser.close()
            except Exception:  # noqa: BLE001 — malformed markup: skip the file, never fail the check
                continue
            for rule, line, detail in parser.issues:
                add(path, rule, line, detail, "static_indicator")
            for tag, line, a in parser.controls:
                if not (a.get("id") and str(a["id"]) in parser.label_for) and not any(a.get(k) for k in _LABELLED):
                    add(path, "control_missing_label", line, f"<{tag}> without an associated label", "static_indicator")
            full_document = "<html" in text.lower()
            if full_document and parser.html_lang is False:
                add(path, "html_missing_lang", 1, "<html> without lang", "static_indicator")
            if full_document and not parser.has_title:
                add(path, "document_missing_title", 1, "no <title> element", "static_indicator")
            previous = 0
            for level, line in parser.headings:
                if previous and level > previous + 1:
                    add(path, "heading_level_skipped", line, f"h{previous} followed by h{level}", "static_indicator")
                previous = level
        elif lower.endswith(_TEMPLATE_EXT):
            template_files += 1
            for m in _JSX_IMG.finditer(text):
                add(
                    path,
                    "img_missing_alt",
                    text.count("\n", 0, m.start()) + 1,
                    "<img> without alt (pattern)",
                    "heuristic",
                )
            for m in _JSX_INPUT.finditer(text):
                add(
                    path,
                    "control_missing_label",
                    text.count("\n", 0, m.start()) + 1,
                    "<input> without id/aria-label (pattern; a wrapping <label> is not detected)",
                    "heuristic",
                )
    if not html_files and not template_files:
        return {"status": "not_applicable", "findings": [], "details": {"reason": "no markup or UI templates"}}
    return {
        "status": "completed",
        "findings": findings,
        "details": {
            "html_files": html_files,
            "template_files": template_files,
            "not_checked": "colour contrast, focus order, keyboard operation, runtime ARIA, dynamic "
            "content (no browser runtime)",
            "compliance_claim": None,
        },
    }
