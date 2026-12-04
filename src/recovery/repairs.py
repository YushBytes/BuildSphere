"""
Deterministic repair generators (Phase 8): mechanical fixes that need no
model because the tool states exactly what is wrong. Each returns raw edits
(validated later like any other proposal) or None when it cannot be sure.

- ruff F401 (unused import) on a single-line import statement.
"""

import re
from typing import Any

_UNUSED = re.compile(r"`([A-Za-z_][\w.]*)` imported but unused")
_IMPORT = re.compile(r"^(?P<indent>\s*)import\s+(?P<names>[^#()]+?)\s*(?P<comment>#.*)?$")
_FROM = re.compile(r"^(?P<indent>\s*)from\s+(?P<module>[\w.]+)\s+import\s+(?P<names>[^#()\\]+?)\s*(?P<comment>#.*)?$")


def _split_names(names: str) -> list[str]:
    return [n.strip() for n in names.split(",") if n.strip()]


def _bound(item: str) -> str:
    parts = item.split()
    return parts[-1] if len(parts) == 3 and parts[1] == "as" else parts[0]


def unused_import(finding: dict[str, Any], text: str) -> list[dict[str, Any]] | None:
    m = _UNUSED.search(finding.get("title", "") + " " + finding.get("description", ""))
    line_no = finding.get("line_start")
    if not m or not line_no:
        return None
    lines = text.split("\r\n" if "\r\n" in text else "\n")
    if line_no > len(lines):
        return None
    original = lines[line_no - 1]
    unused = m.group(1)
    fm, im = _FROM.match(original), _IMPORT.match(original)
    if fm:
        items = _split_names(fm.group("names"))
        target = unused.split(".")[-1] if unused.startswith(fm.group("module") + ".") else unused
        keep = [i for i in items if _bound(i) != target and i.split()[0] != target]
        if len(keep) == len(items):
            return None
        new = (
            []
            if not keep
            else [
                f"{fm.group('indent')}from {fm.group('module')} import {', '.join(keep)}"
                + (f"  {fm.group('comment')}" if fm.group("comment") else "")
            ]
        )
    elif im:
        items = _split_names(im.group("names"))
        keep = [i for i in items if _bound(i) != unused and i.split()[0] != unused]
        if len(keep) == len(items):
            return None
        new = (
            []
            if not keep
            else [
                f"{im.group('indent')}import {', '.join(keep)}"
                + (f"  {im.group('comment')}" if im.group("comment") else "")
            ]
        )
    else:
        return None
    return [
        {
            "path": finding["path"],
            "op": "modify",
            "hunks": [{"start_line": line_no, "old_lines": [original], "new_lines": new}],
            "reason": f"Remove the unused import `{unused}` reported by ruff F401 (finding {finding['id']}).",
        }
    ]


def generate(targets: list[dict[str, Any]], read_text: Any) -> tuple[list[dict[str, Any]], str] | None:
    """Edits for the whole case when every target has a deterministic fix; otherwise None (planner needed)."""
    if not targets or not all(t.get("rule") == "ruff.F401" and t.get("path") for t in targets):
        return None
    by_file: dict[str, list[dict[str, Any]]] = {}
    for t in sorted(targets, key=lambda t: (t["path"], t["line_start"] or 0)):
        edits = unused_import(t, read_text(t["path"]))
        if edits is None:
            return None
        by_file.setdefault(t["path"], []).extend(edits[0]["hunks"])
    if any(len({h["start_line"] for h in hs}) != len(hs) for hs in by_file.values()):
        return None  # two unused names on one line: leave it to the planner (or a person)
    return [
        {"path": p, "op": "modify", "hunks": hs, "reason": "Remove unused imports reported by ruff F401."}
        for p, hs in by_file.items()
    ], "deterministic:ruff.F401"
