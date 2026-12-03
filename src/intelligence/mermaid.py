"""
Mermaid diagrams derived deterministically from a validated ArchitectureSpec.

Labels come from model output, so they are sanitized: no quotes, brackets,
pipes, angle brackets, semicolons or newlines that could break or inject
diagram syntax. Node identifiers are derived from validated component ids.
"""

import re

from .contracts.v1 import ArchitectureSpec

_UNSAFE = re.compile(r"[\"'`<>\[\]{}()|;#&\\]")


def _label(text: str, limit: int = 60) -> str:
    cleaned = _UNSAFE.sub(" ", " ".join(str(text).split()))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return (cleaned[: limit - 1] + "…") if len(cleaned) > limit else (cleaned or "-")


def _node(component_id: str) -> str:
    return component_id.replace("-", "_")


def component_diagram(spec: ArchitectureSpec) -> str:
    lines = ["flowchart LR"]
    for c in spec.components:
        lines.append(f'    {_node(c.id)}["{_label(c.name)}<br/>{c.kind}"]')
    drawn = set()
    for f in spec.data_flows:
        lines.append(f'    {_node(f.source)} -->|"{_label(f.data, 40)}"| {_node(f.target)}')
        drawn.add((f.source, f.target))
    for c in spec.components:
        for dep in c.depends_on:
            if (c.id, dep) not in drawn:
                lines.append(f"    {_node(c.id)} -.-> {_node(dep)}")
    return "\n".join(lines) + "\n"
