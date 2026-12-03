"""
Deterministic engineering plan from an accepted specification (Boom-owned).

The same approved snapshot always yields byte-identical plan content: no
LLM, no clock, no randomness. Ordering follows the architecture's component
dependencies (topological, ties broken by id); every requirement appears in
the plan exactly once, either under the components that implement it or in
`unassigned_requirements`, so gaps are explicit rather than hidden.

This module imports only the public contract package.
"""

from typing import Any

from src.intelligence.contracts import CANONICALIZATION, ProjectSpecification, sha256_hex

PLAN_SCHEMA = "buildsphere.engineering-plan/1"
_PRIORITY_ORDER = {"must": 0, "should": 1, "could": 2, "wont": 3}


def _component_order(spec: ProjectSpecification) -> list[str]:
    assert spec.architecture is not None
    components = {c.id: c for c in spec.architecture.components}
    remaining = {cid: {d for d in c.depends_on if d in components} for cid, c in components.items()}
    order: list[str] = []
    while remaining:
        ready = sorted(cid for cid, deps in remaining.items() if not deps)
        if not ready:  # defensive: contracts reject cycles, but never loop forever
            ready = sorted(remaining)
        for cid in ready:
            order.append(cid)
            remaining.pop(cid)
        for deps in remaining.values():
            deps.difference_update(ready)
    return order


def build_plan(spec: ProjectSpecification, *, snapshot_version: int, snapshot_sha256: str) -> dict[str, Any]:
    if spec.requirements is None or spec.architecture is None:
        raise ValueError("an accepted specification has requirements and architecture")
    requirements = {r.id: r for r in spec.requirements.requirements}
    components = {c.id: c for c in spec.architecture.components}
    assigned: set[str] = set()
    workstreams = []
    for index, cid in enumerate(_component_order(spec), 1):
        component = components[cid]
        req_ids = sorted(r for r in component.requirement_ids if r in requirements)
        assigned.update(req_ids)
        workstreams.append(
            {
                "id": f"WS-{index:03d}",
                "component_id": cid,
                "name": component.name,
                "kind": component.kind,
                "depends_on_components": sorted(d for d in component.depends_on if d in components),
                "technologies": sorted(component.technologies),
                "requirements": [
                    {"id": r, "title": requirements[r].title, "priority": requirements[r].priority}
                    for r in sorted(req_ids, key=lambda r: (_PRIORITY_ORDER.get(requirements[r].priority, 9), r))
                ],
            }
        )
    unassigned = sorted(set(requirements) - assigned)
    plan: dict[str, Any] = {
        "schema": PLAN_SCHEMA,
        "project_id": spec.project.project_id,
        "specification": {"version": snapshot_version, "sha256": snapshot_sha256, "canonicalization": CANONICALIZATION},
        "architecture_style": spec.architecture.style,
        "workstreams": workstreams,
        "unassigned_requirements": unassigned,
        "summary": {
            "workstreams": len(workstreams),
            "requirements": len(requirements),
            "must_requirements": sum(1 for r in requirements.values() if r.priority == "must"),
            "unassigned": len(unassigned),
        },
    }
    plan["plan_sha256"] = sha256_hex(plan)
    return plan
