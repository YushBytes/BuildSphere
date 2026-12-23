"""
Project X-Ray knowledge graph (Phase 5).

Built ONLY from extracted facts: every node is a file, directory, module,
symbol, endpoint, table, dependency or component that analysis found, and
every edge carries evidence (path, line, extraction method). No edge is
added to make the graph look richer: unresolved calls/imports are simply
not drawn.

Ids are content-derived (sha256 of kind + stable key), so the same snapshot
and analyzer version always yield byte-identical graphs. No layout
coordinates are stored: positions are a presentation concern for any 2D/3D
client.
"""

import hashlib
import posixpath
from collections import deque
from dataclasses import dataclass, field
from time import monotonic
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .models import GraphEdge, GraphNode

NODE_KINDS = (
    "repository",
    "directory",
    "file",
    "module",
    "class",
    "function",
    "endpoint",
    "table",
    "dependency",
    "component",
    "interface",
    "enum",
    "constant",
    "variable",
    "type",
)
EDGE_KINDS = (
    "CONTAINS",
    "IMPORTS",
    "CALLS",
    "DEPENDS_ON",
    "EXPOSES",
    "READS_FROM",
    "WRITES_TO",
    "REFERENCES",
    "IMPLEMENTS",
    "RELATED_TO",
)
# Kept first when the graph must be truncated to its limits.
_PRIORITY = {
    "repository": 0,
    "component": 1,
    "directory": 2,
    "file": 3,
    "endpoint": 4,
    "table": 5,
    "dependency": 6,
    "module": 7,
    "class": 8,
    "function": 9,
    "interface": 8,
    "enum": 8,
    "constant": 9,
    "variable": 9,
    "type": 9,
}


def node_id(kind: str, key: str) -> str:
    return hashlib.sha256(f"{kind}\x00{key}".encode()).hexdigest()[:24]


def edge_id(kind: str, source: str, target: str) -> str:
    return hashlib.sha256(f"{kind}\x00{source}\x00{target}".encode()).hexdigest()[:24]


@dataclass
class Graph:
    nodes: dict[str, dict[str, Any]] = field(default_factory=dict)
    edges: dict[str, dict[str, Any]] = field(default_factory=dict)

    def node(
        self,
        kind: str,
        key: str,
        name: str,
        path: str | None = None,
        line_start: int | None = None,
        line_end: int | None = None,
        **attrs: Any,
    ) -> str:
        nid = node_id(kind, key)
        if nid not in self.nodes:
            self.nodes[nid] = {
                "node_id": nid,
                "kind": kind,
                "name": name[:300],
                "path": path,
                "line_start": line_start,
                "line_end": line_end,
                "attrs": {"key": key, **attrs},
            }
        return nid

    def edge(
        self, kind: str, source: str, target: str, *, path: str | None, line: int | None, method: str, **extra: Any
    ) -> None:
        if source == target or source not in self.nodes or target not in self.nodes:
            return
        eid = edge_id(kind, source, target)
        if eid not in self.edges:
            self.edges[eid] = {
                "edge_id": eid,
                "kind": kind,
                "source_id": source,
                "target_id": target,
                "evidence": {"path": path, "line": line, "method": method, **extra},
            }


def build(
    snapshot: dict[str, Any],
    inventory: list[dict[str, Any]],
    static: list[dict[str, Any]],
    dependencies: list[dict[str, Any]],
    architecture: dict[str, Any],
    *,
    max_nodes: int,
    max_edges: int,
) -> dict[str, Any]:
    from .architecture import component_of

    g = Graph()
    repo = g.node(
        "repository",
        snapshot["id"],
        snapshot.get("repository_url") or "repository",
        commit_sha=snapshot.get("commit_sha"),
        manifest_sha256=snapshot["manifest_sha256"],
    )
    dirs: dict[str, str] = {"": repo}

    def directory(path: str) -> str:
        if path in dirs:
            return dirs[path]
        parent = directory(posixpath.dirname(path))
        nid = g.node("directory", path, posixpath.basename(path) or path, path=path)
        g.edge("CONTAINS", parent, nid, path=path, line=None, method="inventory")
        dirs[path] = nid
        return nid

    file_ids: dict[str, str] = {}
    for f in inventory:
        fid = g.node(
            "file",
            f["path"],
            posixpath.basename(f["path"]),
            path=f["path"],
            language=f["language"],
            category=f["category"],
            size=f["size_bytes"],
            content_status=f["content_status"],
        )
        file_ids[f["path"]] = fid
        g.edge("CONTAINS", directory(posixpath.dirname(f["path"])), fid, path=f["path"], line=None, method="inventory")

    components: dict[str, str] = {}
    for c in architecture["directory_map"]:
        cid = g.node(
            "component", c["name"], c["name"], layer=c["layer"], layer_basis=c["layer_basis"], files=c["files"]
        )
        components[c["name"]] = cid
        g.edge("CONTAINS", repo, cid, path=None, line=None, method="derived")

    symbols: dict[tuple[str, str], str] = {}
    modules: dict[str, str] = {}
    for f in static:
        file_node = file_ids.get(f["path"])
        if file_node is None:
            continue
        if f.get("module") and f["language"] == "python":
            mid = g.node(
                "module",
                f["module"],
                f["module"],
                path=f["path"],
                line_start=1,
                line_end=f["lines"],
                support=f["support"],
            )
            modules[f["module"]] = mid
            g.edge("IMPLEMENTS", file_node, mid, path=f["path"], line=1, method="python_ast")
            g.edge("CONTAINS", components[component_of(f["path"])], mid, path=f["path"], line=None, method="derived")
        method = f.get("parser") or ("python_ast" if f["language"] == "python" else "heuristic_regex")
        for sym in f["symbols"]:
            kind = sym["kind"] if sym["kind"] in NODE_KINDS else "function"
            sid = g.node(
                kind,
                f"{f['path']}::{sym['qualname']}",
                sym["qualname"],
                path=f["path"],
                line_start=sym["line_start"],
                line_end=sym["line_end"],
                symbol_kind=sym["kind"],
                signature=sym.get("signature"),
                teaching_signals=sym.get("teaching_signals", {}),
                decorators=sym.get("decorators", []),
                support=f["support"],
            )
            symbols[(f["path"], sym["qualname"])] = sid
            owner = symbols.get((f["path"], sym["qualname"].rsplit(".", 1)[0])) if "." in sym["qualname"] else None
            g.edge("CONTAINS", owner or file_node, sid, path=f["path"], line=sym["line_start"], method=method)

    for e in architecture["_module_edges"]:
        g.edge(
            "IMPORTS",
            file_ids[e["source"]],
            file_ids[e["target"]],
            path=e["source"],
            line=e["line"],
            method=e["method"],
        )

    # CALLS: only when the callee resolves unambiguously to a symbol in the same file or an explicitly imported one.
    py_by_module = {f["module"]: f for f in static if f["language"] == "python" and f.get("module")}
    for f in static:
        if f["language"] != "python":
            continue
        local = {s["qualname"] for s in f["symbols"]}
        imported: dict[str, tuple[str, str]] = {}
        for imp in f["imports"]:
            for name in imp.get("names", []):
                for key in (imp["module"], f"src.{imp['module']}"):
                    target = py_by_module.get(key)
                    if target and any(s["qualname"] == name for s in target["symbols"]):
                        imported[name] = (target["path"], name)
        for call in f["calls"]:
            caller = symbols.get((f["path"], call["caller"]))
            callee_name = call["callee"]
            target_key = None
            if callee_name in local:
                target_key = (f["path"], callee_name)
            elif callee_name.startswith("self.") and "." in call["caller"]:
                candidate = f"{call['caller'].rsplit('.', 1)[0]}.{callee_name[5:]}"
                if candidate in local:
                    target_key = (f["path"], candidate)
            elif callee_name in imported:
                target_key = imported[callee_name]
            callee = symbols.get(target_key) if target_key else None
            if caller and callee:
                g.edge(
                    "CALLS", caller, callee, path=f["path"], line=call["line"], method="python_ast", support="resolved"
                )

    from .javascript import relationships

    for relation in relationships(static, architecture["_module_edges"]):
        source_node = symbols.get(relation["source"])
        target_node = symbols.get(relation["target"])
        if source_node and target_node:
            g.edge(
                relation["kind"],
                source_node,
                target_node,
                path=relation["source"][0],
                line=relation["line"],
                method="tree_sitter",
                basis=relation["basis"],
            )

    for f in static:
        for r in f["routes"]:
            eid = g.node(
                "endpoint",
                f"{r['method']} {r['path']} @ {f['path']}:{r['line_start']}",
                f"{r['method']} {r['path']}",
                path=f["path"],
                line_start=r["line_start"],
                line_end=r["line_end"],
                method=r["method"],
                route=r["path"],
                framework=r["framework"],
                auth=r["auth"],
                support=r["support"],
                request_model=r["request_model"],
                response_model=r["response_model"],
            )
            g.edge(
                "EXPOSES",
                file_ids[f["path"]],
                eid,
                path=f["path"],
                line=r["line_start"],
                method=f.get("parser") or ("python_ast" if f["language"] == "python" else "heuristic_regex"),
            )
            handler = symbols.get((f["path"], r["handler"])) if r.get("handler") else None
            if handler:
                g.edge(
                    "IMPLEMENTS",
                    handler,
                    eid,
                    path=f["path"],
                    line=r["line_start"],
                    method=f.get("parser") or "python_ast",
                )

    table_ids: dict[str, str] = {}
    for f in static:
        for m in f["models"]:
            tid = g.node(
                "table",
                m["table"],
                m["table"],
                path=f["path"],
                line_start=m["line_start"],
                line_end=m["line_end"],
                orm=m["orm"],
                columns=[c["name"] for c in m["columns"]][:100],
                support=m["support"],
            )
            table_ids[m["table"]] = tid
            cls = symbols.get((f["path"], m["class"])) if m.get("class") else None
            if cls:
                g.edge("IMPLEMENTS", cls, tid, path=f["path"], line=m["line_start"], method="python_ast")
            else:
                g.edge(
                    "CONTAINS", file_ids[f["path"]], tid, path=f["path"], line=m["line_start"], method="heuristic_regex"
                )
    for f in static:
        for m in f["models"]:
            for fk in m["foreign_keys"]:
                fk_target = table_ids.get(fk["target_table"])
                if fk_target:
                    g.edge(
                        "REFERENCES",
                        table_ids[m["table"]],
                        fk_target,
                        path=f["path"],
                        line=fk["line"],
                        method="python_ast" if m["orm"] != "sql" else "heuristic_regex",
                        column=fk["column"],
                        basis="declared foreign key",
                    )
            for rel in m["relationships"]:
                target_cls = next((s for (p, q), s in symbols.items() if q == rel.get("target")), None)
                source_cls = symbols.get((f["path"], m["class"])) if m.get("class") else None
                if target_cls and source_cls:
                    g.edge(
                        "RELATED_TO",
                        source_cls,
                        target_cls,
                        path=f["path"],
                        line=rel["line"],
                        method="python_ast",
                        basis="declared ORM relationship",
                    )
        mig = f.get("migration")
        if mig:
            for op in mig["creates"] + mig["alters"]:
                mig_target = table_ids.get(op["table"]) or g.node(
                    "table",
                    op["table"],
                    op["table"],
                    path=f["path"],
                    line_start=op["line"],
                    line_end=op["line"],
                    orm="migration",
                    support="full",
                    columns=[],
                )
                table_ids.setdefault(op["table"], mig_target)
                g.edge(
                    "WRITES_TO",
                    file_ids[f["path"]],
                    mig_target,
                    path=f["path"],
                    line=op["line"],
                    method="python_ast",
                    basis="migration DDL",
                )

    for manifest in dependencies:
        mfile = file_ids.get(manifest["manifest"])
        for d in manifest.get("dependencies", []):
            did = g.node(
                "dependency",
                f"{d['ecosystem']}:{d['name'].lower()}",
                d["name"],
                ecosystem=d["ecosystem"],
                spec=d["spec"],
                scope=d["scope"],
                pinned=d["pinned"],
            )
            if mfile:
                g.edge(
                    "DEPENDS_ON",
                    mfile,
                    did,
                    path=manifest["manifest"],
                    line=d["line"],
                    method="manifest",
                    scope=d["scope"],
                )
    for e in architecture["internal_dependencies"]["component_edges"]:
        a, b = components.get(e["from"]), components.get(e["to"])
        if a and b:
            g.edge("DEPENDS_ON", a, b, path=None, line=None, method="derived", imports=e["imports"])

    nodes = sorted(g.nodes.values(), key=lambda n: (_PRIORITY[n["kind"]], n["path"] or "", n["node_id"]))
    truncated_nodes = len(nodes) > max_nodes
    kept = {n["node_id"] for n in nodes[:max_nodes]}
    edges = sorted(
        (e for e in g.edges.values() if e["source_id"] in kept and e["target_id"] in kept),
        key=lambda e: (EDGE_KINDS.index(e["kind"]), e["edge_id"]),
    )
    truncated_edges = len(edges) > max_edges
    return {
        "nodes": [n for n in nodes if n["node_id"] in kept],
        "edges": edges[:max_edges],
        "truncated": {
            "nodes": truncated_nodes,
            "edges": truncated_edges,
            "total_nodes": len(g.nodes),
            "total_edges": len(g.edges),
        },
    }


def statistics(graph: dict[str, Any]) -> dict[str, Any]:
    from collections import Counter

    return {
        "nodes": len(graph["nodes"]),
        "edges": len(graph["edges"]),
        "nodes_by_kind": dict(sorted(Counter(n["kind"] for n in graph["nodes"]).items())),
        "edges_by_kind": dict(sorted(Counter(e["kind"] for e in graph["edges"]).items())),
        "truncated": graph["truncated"],
    }


# ── persistence and queries ─────────────────────────────────────────────────


def store(db: Session, analysis_id: str, graph: dict[str, Any]) -> None:
    db.query(GraphEdge).filter(GraphEdge.analysis_id == analysis_id).delete()
    db.query(GraphNode).filter(GraphNode.analysis_id == analysis_id).delete()
    db.bulk_insert_mappings(GraphNode.__mapper__, [{**n, "analysis_id": analysis_id} for n in graph["nodes"]])
    db.bulk_insert_mappings(GraphEdge.__mapper__, [{**e, "analysis_id": analysis_id} for e in graph["edges"]])


def node_view(n: GraphNode) -> dict[str, Any]:
    return {
        "id": n.node_id,
        "kind": n.kind,
        "name": n.name,
        "path": n.path,
        "line_start": n.line_start,
        "line_end": n.line_end,
        "attrs": {k: v for k, v in (n.attrs or {}).items() if k != "key"},
    }


def edge_view(e: GraphEdge) -> dict[str, Any]:
    return {"id": e.edge_id, "kind": e.kind, "source": e.source_id, "target": e.target_id, "evidence": e.evidence}


def query_nodes(
    db: Session,
    analysis_id: str,
    *,
    kinds: list[str] | None,
    search: str | None,
    limit: int,
    offset: int,
    path_prefix: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    from sqlalchemy import func

    stmt = select(GraphNode).where(GraphNode.analysis_id == analysis_id)
    if kinds:
        stmt = stmt.where(GraphNode.kind.in_(kinds))
    if path_prefix:
        stmt = stmt.where(GraphNode.path.startswith(path_prefix, autoescape=True))
    if search:
        stmt = stmt.where(
            or_(
                func.lower(GraphNode.name).contains(search.lower(), autoescape=True),
                func.lower(GraphNode.path).contains(search.lower(), autoescape=True),
            )
        )
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(GraphNode.kind, GraphNode.path, GraphNode.name, GraphNode.node_id).limit(limit).offset(offset)
    ).scalars()
    return [node_view(n) for n in rows], int(total)


def query_edges(
    db: Session, analysis_id: str, *, kinds: list[str] | None, node_ids: set[str] | None, limit: int, offset: int
) -> list[dict[str, Any]]:
    stmt = select(GraphEdge).where(GraphEdge.analysis_id == analysis_id)
    if kinds:
        stmt = stmt.where(GraphEdge.kind.in_(kinds))
    if node_ids is not None:
        stmt = stmt.where(GraphEdge.source_id.in_(node_ids), GraphEdge.target_id.in_(node_ids))
    rows = db.execute(stmt.order_by(GraphEdge.kind, GraphEdge.edge_id).limit(limit).offset(offset)).scalars()
    return [edge_view(e) for e in rows]


def traverse(
    db: Session,
    analysis_id: str,
    start: str,
    *,
    depth: int,
    edge_kinds: list[str] | None,
    direction: str,
    max_nodes: int,
) -> dict[str, Any] | None:
    root = db.get(GraphNode, (analysis_id, start))
    if root is None:
        return None
    seen = {start: 0}
    edges: dict[str, GraphEdge] = {}
    frontier = [start]
    truncated = False
    edge_limit = 10000
    deadline = monotonic() + 2.0
    limits_reached: set[str] = set()
    while frontier:
        next_frontier = []
        level = seen[frontier[0]]
        if level >= depth:
            break
        for offset in range(0, len(frontier), 200):
            if monotonic() >= deadline:
                limits_reached.add("time")
                break
            batch = set(frontier[offset : offset + 200])
            conditions = []
            if direction in ("out", "both"):
                conditions.append(GraphEdge.source_id.in_(batch))
            if direction in ("in", "both"):
                conditions.append(GraphEdge.target_id.in_(batch))
            stmt = select(GraphEdge).where(GraphEdge.analysis_id == analysis_id, or_(*conditions))
            if edge_kinds:
                stmt = stmt.where(GraphEdge.kind.in_(edge_kinds))
            remaining = edge_limit - len(edges)
            edge_rows = list(db.scalars(stmt.order_by(GraphEdge.edge_id).limit(remaining + 1)))
            if len(edge_rows) > remaining:
                limits_reached.add("edges")
            for e in edge_rows[:remaining]:
                if e.edge_id in edges:
                    continue
                endpoints = []
                if direction in ("out", "both") and e.source_id in batch:
                    endpoints.append(e.target_id)
                if direction in ("in", "both") and e.target_id in batch:
                    endpoints.append(e.source_id)
                for other in endpoints:
                    if other not in seen:
                        if len(seen) >= max_nodes:
                            limits_reached.add("nodes")
                            continue
                        seen[other] = level + 1
                        next_frontier.append(other)
                if e.source_id in seen and e.target_id in seen:
                    edges[e.edge_id] = e
            if "edges" in limits_reached:
                break
        if limits_reached & {"time", "edges"}:
            break
        frontier = next_frontier
    truncated = bool(limits_reached)
    rows = db.execute(
        select(GraphNode).where(GraphNode.analysis_id == analysis_id, GraphNode.node_id.in_(list(seen)))
    ).scalars()
    nodes = sorted((node_view(n) | {"depth": seen[n.node_id]} for n in rows), key=lambda n: (n["depth"], n["id"]))
    kept = set(seen)
    return {
        "root": start,
        "depth": depth,
        "direction": direction,
        "truncated": truncated,
        "limits_reached": sorted(limits_reached),
        "limits": {"nodes": max_nodes, "edges": edge_limit, "seconds": 2.0, "batch_size": 200},
        "nodes": nodes,
        "edges": [
            edge_view(e)
            for e in sorted(edges.values(), key=lambda e: e.edge_id)
            if e.source_id in kept and e.target_id in kept
        ],
    }


def find_path(
    db: Session,
    analysis_id: str,
    start: str,
    target: str,
    *,
    depth: int,
    edge_kinds: list[str] | None,
    direction: str,
    max_nodes: int,
) -> dict[str, Any] | None:
    """Shortest path in the bounded returned graph, never an execution trace."""
    if db.get(GraphNode, (analysis_id, target)) is None:
        return None
    scope = traverse(
        db, analysis_id, start, depth=depth, edge_kinds=edge_kinds, direction=direction, max_nodes=max_nodes
    )
    if scope is None:
        return None
    adjacency: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for edge in scope["edges"]:
        if direction in ("out", "both"):
            adjacency.setdefault(edge["source"], []).append((edge["target"], edge))
        if direction in ("in", "both"):
            adjacency.setdefault(edge["target"], []).append((edge["source"], edge))
    queue = deque([start])
    parents: dict[str, tuple[str, dict[str, Any]] | None] = {start: None}
    while queue and target not in parents:
        current = queue.popleft()
        for other, edge in adjacency.get(current, []):
            if other not in parents:
                parents[other] = (current, edge)
                queue.append(other)
    path_ids, path_edges = [], []
    if target in parents:
        current = target
        while True:
            path_ids.append(current)
            parent = parents[current]
            if parent is None:
                break
            current, edge = parent
            path_edges.append(edge)
        path_ids.reverse()
        path_edges.reverse()
    indexed = {node["id"]: node for node in scope["nodes"]}
    return {
        "status": "found" if path_ids else "limit_reached" if scope["truncated"] else "no_path_within_depth",
        "source": start,
        "target": target,
        "direction": direction,
        "depth": depth,
        "nodes": [indexed[nid] for nid in path_ids],
        "edges": path_edges,
        "visited_nodes": len(scope["nodes"]),
        "truncated": scope["truncated"],
        "limits_reached": scope["limits_reached"],
        "limits": scope["limits"],
        "semantics": "Shortest path in the returned bounded static graph; not an execution trace.",
    }
