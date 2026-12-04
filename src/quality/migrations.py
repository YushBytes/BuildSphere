"""
Migration verification, static part (Phase 7): the migration graph read from
source files (nothing is imported or executed).

Supported graphs: Alembic (revision / down_revision, including merge
revisions), Django (Migration.dependencies within an app) and Flyway (SQL
version numbering). Other frameworks are detected and reported as not
supported. The runtime part (upgrade/downgrade against a disposable database)
runs only inside the Assembly Sandbox; see harness.py.
"""

import ast
import posixpath
import re
from typing import Any

from .contracts import finding

CHECK = "migrations_static"
_FLYWAY = re.compile(r"(^|/)V(\d+(?:[._]\d+)*)__[^/]+\.sql$")
_DJANGO = re.compile(r"(^|/)([^/]+)/migrations/(\d{4}_[^/]+)\.py$")
_OTHER = {"prisma/migrations": "prisma", "db/migrate": "rails", "liquibase": "liquibase", "knexfile": "knex"}


def _literal(node: ast.AST | None) -> Any:
    try:
        return ast.literal_eval(node) if node is not None else None
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None


def alembic_revisions(texts: dict[str, str]) -> list[dict[str, Any]]:
    out = []
    for path, text in sorted(texts.items()):
        if not path.endswith(".py") or "revision" not in text:
            continue
        try:
            tree = ast.parse(text, filename=path)
        except (SyntaxError, ValueError):
            continue
        values: dict[str, Any] = {}
        for node in tree.body:
            value: ast.expr | None
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                target, value = node.targets[0], node.value
            elif isinstance(node, ast.AnnAssign):
                target, value = node.target, node.value
            else:
                continue
            if isinstance(target, ast.Name) and target.id in ("revision", "down_revision", "branch_labels"):
                values[target.id] = _literal(value)
                values[f"{target.id}_line"] = node.lineno
        if isinstance(values.get("revision"), str) and "down_revision" in values:
            down = values["down_revision"]
            parents = [down] if isinstance(down, str) else [d for d in (down or []) if isinstance(d, str)]
            out.append(
                {
                    "file": path,
                    "revision": values["revision"],
                    "parents": parents,
                    "line": values.get("revision_line"),
                    "branch_labels": values.get("branch_labels"),
                }
            )
    return out


def _cycles(nodes: dict[str, list[str]]) -> list[list[str]]:
    state: dict[str, int] = {}
    found: list[list[str]] = []
    stack: list[str] = []

    def visit(n: str) -> None:
        state[n] = 1
        stack.append(n)
        for p in nodes.get(n, []):
            if p not in nodes:
                continue
            if state.get(p) == 1:
                found.append(stack[stack.index(p) :] + [p])
            elif p not in state:
                visit(p)
        stack.pop()
        state[n] = 2

    for n in sorted(nodes):
        if n not in state:
            visit(n)
    return found[:20]


def scan(view: Any) -> dict[str, Any]:
    texts: dict[str, str] = view.texts
    paths = [f.path for f in view.files]
    findings: list[dict[str, Any]] = []
    frameworks: dict[str, Any] = {}

    revs = alembic_revisions(texts)
    alembic_ini = any(posixpath.basename(p) == "alembic.ini" for p in paths)
    if revs:
        by_id: dict[str, dict[str, Any]] = {}
        for r in revs:
            if r["revision"] in by_id:
                findings.append(
                    finding(
                        check_id=CHECK,
                        rule="migrations.duplicate_revision",
                        category="migrations",
                        severity="high",
                        confidence="high",
                        kind="policy_violation",
                        title=f"Duplicate Alembic revision {r['revision']}",
                        description=f"Also defined in {by_id[r['revision']]['file']}.",
                        path=r["file"],
                        line_start=r["line"],
                        recommendation="Give every revision a unique id.",
                        extra=r["revision"],
                    )
                )
            by_id.setdefault(r["revision"], r)
        children = {p for r in revs for p in r["parents"]}
        for r in revs:
            for p in r["parents"]:
                if p not in by_id:
                    findings.append(
                        finding(
                            check_id=CHECK,
                            rule="migrations.missing_parent",
                            category="migrations",
                            severity="high",
                            confidence="high",
                            kind="policy_violation",
                            title=f"Revision {r['revision']} has a missing parent {p}",
                            description="down_revision references a revision that does not exist.",
                            path=r["file"],
                            line_start=r["line"],
                            recommendation="Restore the parent migration or fix down_revision.",
                            extra=p,
                        )
                    )
        heads = sorted(r for r in by_id if r not in children)
        roots = sorted(r for r, v in by_id.items() if not v["parents"])
        labelled = all(by_id[h].get("branch_labels") for h in heads)
        if len(heads) > 1:
            findings.append(
                finding(
                    check_id=CHECK,
                    rule="migrations.multiple_heads",
                    category="migrations",
                    severity="medium" if labelled else "high",
                    confidence="high",
                    kind="policy_violation",
                    title=f"{len(heads)} Alembic heads",
                    description="Heads: "
                    + ", ".join(heads[:10])
                    + (
                        " (all labelled branches)"
                        if labelled
                        else ". `alembic upgrade head` is ambiguous until they are merged."
                    ),
                    path=by_id[heads[0]]["file"],
                    line_start=by_id[heads[0]]["line"],
                    recommendation="Create a merge revision (alembic merge heads).",
                    evidence={"heads": heads[:20]},
                    extra="|".join(heads),
                )
            )
        if len(roots) > 1:
            findings.append(
                finding(
                    check_id=CHECK,
                    rule="migrations.multiple_roots",
                    category="migrations",
                    severity="high",
                    confidence="high",
                    kind="policy_violation",
                    title=f"{len(roots)} Alembic base revisions",
                    description="Roots: " + ", ".join(roots[:10]),
                    path=by_id[roots[0]]["file"],
                    recommendation="A single base revision is expected unless branches are intentional.",
                    evidence={"roots": roots[:20]},
                    extra="|".join(roots),
                )
            )
        for cycle in _cycles({r: v["parents"] for r, v in by_id.items()}):
            findings.append(
                finding(
                    check_id=CHECK,
                    rule="migrations.cycle",
                    category="migrations",
                    severity="high",
                    confidence="high",
                    kind="policy_violation",
                    title="Cycle in the migration graph",
                    description=" -> ".join(cycle),
                    path=by_id[cycle[0]]["file"],
                    recommendation="Fix the down_revision chain.",
                    extra="|".join(sorted(cycle)),
                )
            )
        frameworks["alembic"] = {
            "revisions": len(revs),
            "heads": heads,
            "roots": roots,
            "alembic_ini": alembic_ini,
            "chain": [{"revision": r["revision"], "parents": r["parents"], "file": r["file"]} for r in revs][:500],
        }

    django: dict[str, dict[str, list[tuple[str, str]]]] = {}
    for path, text in sorted(texts.items()):
        m = _DJANGO.search(path)
        if not m or "Migration" not in text:
            continue
        app, name = m.group(2), m.group(3)
        deps: list[tuple[str, str]] = []
        try:
            tree = ast.parse(text, filename=path)
        except (SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "dependencies" for t in node.targets
            ):
                value = _literal(node.value) or []
                deps = [(str(d[0]), str(d[1])) for d in value if isinstance(d, (list, tuple)) and len(d) == 2]
        django.setdefault(app, {})[name] = deps
    for app, migs in sorted(django.items()):
        local_children = {d[1] for deps in migs.values() for d in deps if d[0] == app}
        leaves = sorted(n for n in migs if n not in local_children)
        for name, deps in migs.items():
            for dep_app, dep in deps:
                if dep_app == app and dep not in migs and dep != "__first__":
                    findings.append(
                        finding(
                            check_id=CHECK,
                            rule="migrations.missing_parent",
                            category="migrations",
                            severity="high",
                            confidence="high",
                            kind="policy_violation",
                            title=f"{app}.{name} depends on missing {dep}",
                            description="The dependency migration does not exist in this app.",
                            path=f"{app}/migrations/{name}.py",
                            recommendation="Restore the migration or fix dependencies.",
                            extra=dep,
                        )
                    )
        if len(leaves) > 1:
            findings.append(
                finding(
                    check_id=CHECK,
                    rule="migrations.multiple_heads",
                    category="migrations",
                    severity="high",
                    confidence="high",
                    kind="policy_violation",
                    title=f"Conflicting Django migrations in {app}",
                    description="Leaf migrations: " + ", ".join(leaves[:10]),
                    path=f"{app}/migrations",
                    recommendation="Create a merge migration.",
                    extra=f"{app}|{'|'.join(leaves)}",
                )
            )
        frameworks.setdefault("django", {})[app] = {"migrations": len(migs), "leaves": leaves}

    flyway: dict[str, list[str]] = {}
    for p in paths:
        m = _FLYWAY.search(p)
        if m:
            flyway.setdefault(m.group(2).replace("_", "."), []).append(p)
    for version, files in sorted(flyway.items()):
        if len(files) > 1:
            findings.append(
                finding(
                    check_id=CHECK,
                    rule="migrations.duplicate_revision",
                    category="migrations",
                    severity="high",
                    confidence="high",
                    kind="policy_violation",
                    title=f"Duplicate Flyway version V{version}",
                    description=", ".join(files),
                    path=files[0],
                    recommendation="Give each migration a unique version.",
                    extra=version,
                )
            )
    if flyway:
        frameworks["flyway"] = {"versions": len(flyway)}

    unsupported = sorted({fw for p in paths for marker, fw in _OTHER.items() if marker in p.lower()})
    if not frameworks:
        status = "not_supported" if unsupported else "not_applicable"
        return {
            "status": status,
            "reason_code": "FRAMEWORK_NOT_SUPPORTED" if unsupported else None,
            "findings": [],
            "details": {"frameworks": {}, "unsupported": unsupported},
        }
    return {
        "status": "completed",
        "reason_code": None,
        "findings": findings,
        "details": {
            "frameworks": frameworks,
            "unsupported": unsupported,
            "runtime_supported": bool(revs and alembic_ini),
        },
    }
