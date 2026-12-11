"""Static public-markup observations. Client HTML cannot reveal private server implementation."""

from html.parser import HTMLParser
from typing import Any

from .display import safe_display


class _Markup(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.generators: list[dict[str, Any]] = []
        self.scripts = 0
        self.title = ""
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "title":
            self.in_title = True
        if tag == "script":
            self.scripts += 1
        if tag == "meta" and str(values.get("name", "")).lower() == "generator" and len(self.generators) < 10:
            self.generators.append(
                {
                    "declaration": str(values.get("content") or "")[:100],
                    "line": self.getpos()[0],
                    "basis": "declared HTML generator metadata, not verified runtime",
                }
            )

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title = (self.title + data)[:200]


def analyze(text: str, out: dict[str, Any]) -> dict[str, Any]:
    parser = _Markup()
    parser.feed(text)
    out.update(
        parser="html_parser",
        support="structured_partial",
        public_observations={
            "title": parser.title,
            "script_declarations": parser.scripts,
            "generators": parser.generators,
            "limitations": [
                "Static client markup only",
                "No scripts or linked assets executed or fetched",
                "Private backend implementation unavailable",
            ],
        },
    )
    out["public_observations"] = safe_display(out["public_observations"])
    return out
