"""
Architecture reconstruction (Phase 5): deterministic, evidence-backed.

Combines the inventory, static analysis and dependency results into one
report. Every claim carries `evidence` (path + line where available) and a
`basis`: "declared" (read directly from source/manifests), "derived"
(computed from declared facts, e.g. a cycle in the import graph) or
"inferred" (a naming convention, e.g. a directory called `api/` is an
interface layer). Nothing is produced by a language model.
"""

import posixpath
import re
from collections import Counter, defaultdict
from typing import Any

from .module_resolution import resolve

FRAMEWORKS = {
    "fastapi": ("FastAPI", "web framework"),
    "flask": ("Flask", "web framework"),
    "django": ("Django", "web framework"),
    "starlette": ("Starlette", "web framework"),
    "sqlalchemy": ("SQLAlchemy", "ORM"),
    "alembic": ("Alembic", "migrations"),
    "pydantic": ("Pydantic", "validation"),
    "celery": ("Celery", "task queue"),
    "torch": ("PyTorch", "machine learning"),
    "tensorflow": ("TensorFlow", "machine learning"),
    "scikit-learn": ("scikit-learn", "machine learning"),
    "sklearn": ("scikit-learn", "machine learning"),
    "transformers": ("Transformers", "model library"),
    "pandas": ("pandas", "data processing"),
    "numpy": ("NumPy", "numerical computing"),
    "sqlite3": ("SQLite", "database client"),
    "pytest": ("pytest", "testing"),
    "express": ("Express", "web framework"),
    "react": ("React", "UI library"),
    "next": ("Next.js", "web framework"),
    "vue": ("Vue", "UI framework"),
    "svelte": ("Svelte", "UI framework"),
    "@nestjs/core": ("NestJS", "web framework"),
    "@sveltejs/kit": ("SvelteKit", "web framework"),
    "vite": ("Vite", "build tool"),
    "tailwindcss": ("Tailwind CSS", "styling"),
    "psycopg2-binary": ("PostgreSQL driver", "database client"),
    "redis": ("Redis client", "database client"),
    "mongoose": ("Mongoose", "ODM"),
    "@angular/core": ("Angular", "UI framework"),
    "jest": ("Jest", "testing"),
    "vitest": ("Vitest", "testing"),
    "typeorm": ("TypeORM", "ORM"),
    "prisma": ("Prisma", "ORM"),
    "sequelize": ("Sequelize", "ORM"),
    "org.springframework.boot:spring-boot-starter-web": ("Spring Boot", "web framework"),
    "gin-gonic/gin": ("Gin", "web framework"),
    "actix-web": ("Actix Web", "web framework"),
    "tokio": ("Tokio", "async runtime"),
    "requests": ("requests", "HTTP client"),
    "httpx": ("HTTPX", "HTTP client"),
}
LAYERS = [
    (
        "interface",
        re.compile(r"(^|/)(api|apis|routes?|routers?|controllers?|views?|handlers?|endpoints?|web|cli)(/|\.|$)"),
    ),
    ("domain", re.compile(r"(^|/)(services?|domain|core|use_?cases|logic|business)(/|\.|$)")),
    ("data", re.compile(r"(^|/)(models?|repositor(y|ies)|db|database|persistence|dao|schemas?|entities)(/|\.|$)")),
    ("infrastructure", re.compile(r"(^|/)(infra|infrastructure|adapters?|clients?|integrations?|providers?)(/|\.|$)")),
    ("configuration", re.compile(r"(^|/)(config|settings|conf)(/|\.|$)")),
    ("tests", re.compile(r"(^|/)(tests?|spec)(/|$)")),
]


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def component_of(path: str) -> str:
    parts = path.split("/")
    if len(parts) == 1:
        return "(root)"
    if parts[0] in ("src", "lib", "app", "packages", "apps", "internal", "pkg", "cmd") and len(parts) > 2:
        return f"{parts[0]}/{parts[1]}"
    return parts[0]


def resolve_internal_imports(static: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Import edges between files of this repository (python modules, JS relative paths)."""
    py_modules = {f["module"]: f["path"] for f in static if f["language"] == "python" and f.get("module")}
    paths = {f["path"] for f in static}
    edges = []
    for f in static:
        for imp in f["imports"]:
            target = None
            if f["language"] == "python":
                mod = imp["module"]
                candidates = [f"{mod}.{n}" for n in imp.get("names", [])] + [mod]
                for c in candidates:
                    # "src.x.y" also matches when imported as "x.y" from a src/ layout
                    for key in (c, f"src.{c}"):
                        if key in py_modules:
                            target = py_modules[key]
                            break
                    if target:
                        break
            elif f["language"] in {"javascript", "typescript"}:
                target, _ = resolve(imp, f, paths)
            if target and target != f["path"]:
                edges.append(
                    {
                        "source": f["path"],
                        "target": target,
                        "line": imp["line"],
                        "specifiers": [imp["module"]],
                        "method": f.get("parser") or ("python_ast" if f["language"] == "python" else "heuristic_regex"),
                    }
                )
    unique: dict[tuple[str, str], dict[str, Any]] = {}
    for edge in sorted(edges, key=lambda e: (e["source"], e["target"], e["line"])):
        key = edge["source"], edge["target"]
        if key in unique:
            unique[key]["specifiers"] = sorted(set(unique[key]["specifiers"] + edge["specifiers"]))
        else:
            unique[key] = edge
    return list(unique.values())


def strongly_connected(nodes: list[str], edges: list[tuple[str, str]]) -> list[list[str]]:
    """Tarjan's algorithm (iterative); returns cycles (components with more than one node), sorted."""
    graph: dict[str, list[str]] = defaultdict(list)
    for a, b in edges:
        graph[a].append(b)
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    result: list[list[str]] = []
    counter = 0
    for root in sorted(nodes):
        if root in index:
            continue
        work = [(root, iter(sorted(graph[root])))]
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        while work:
            node, children = work[-1]
            advanced = False
            for child in children:
                if child not in index:
                    index[child] = low[child] = counter
                    counter += 1
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(sorted(graph[child]))))
                    advanced = True
                    break
                if child in on_stack:
                    low[node] = min(low[node], index[child])
            if advanced:
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[node])
            if low[node] == index[node]:
                comp = []
                while True:
                    item = stack.pop()
                    on_stack.discard(item)
                    comp.append(item)
                    if item == node:
                        break
                if len(comp) > 1:
                    result.append(sorted(comp))
    return sorted(result)


def build_report(
    snapshot: dict[str, Any],
    inventory: list[dict[str, Any]],
    static: list[dict[str, Any]],
    dependencies: list[dict[str, Any]],
) -> dict[str, Any]:
    by_cat = Counter(f["category"] for f in inventory)
    langs = Counter(f["language"] for f in inventory if f["content_status"] == "stored")
    stack: dict[str, dict[str, Any]] = {}
    for manifest in dependencies:
        for d in manifest.get("dependencies", []):
            key = _norm(d["name"])
            for fw_key, (label, role) in FRAMEWORKS.items():
                if key == _norm(fw_key):
                    stack.setdefault(label, {"name": label, "role": role, "basis": "declared", "evidence": []})
                    stack[label]["evidence"].append({"path": d["manifest"], "line": d["line"], "via": "manifest"})
    for f in static:
        for imp in f["imports"]:
            top = imp["module"].split(".")[0] if f["language"] == "python" else imp.get("raw", imp["module"])
            if top in FRAMEWORKS and not imp.get("relative"):
                label, role = FRAMEWORKS[top]
                entry = stack.setdefault(label, {"name": label, "role": role, "basis": "declared", "evidence": []})
                if len(entry["evidence"]) < 5:
                    entry["evidence"].append({"path": f["path"], "line": imp["line"], "via": "import"})
    languages = [{"language": lang, "files": n} for lang, n in sorted(langs.items(), key=lambda x: (-x[1], x[0]))]

    module_edges = resolve_internal_imports(static)
    files = sorted({f["path"] for f in static})
    fan_out = Counter(e["source"] for e in module_edges)
    fan_in = Counter(e["target"] for e in module_edges)
    cycles = strongly_connected(files, [(e["source"], e["target"]) for e in module_edges])

    components: dict[str, dict[str, Any]] = {}
    for f in inventory:
        comp = component_of(f["path"])
        c = components.setdefault(
            comp,
            {"name": comp, "files": 0, "source_files": 0, "categories": Counter(), "layer": None, "layer_basis": None},
        )
        c["files"] += 1
        c["categories"][f["category"]] += 1
        if f["category"] == "source":
            c["source_files"] += 1
    for c in components.values():
        for layer, regex in LAYERS:
            if regex.search(c["name"] + "/"):
                c["layer"], c["layer_basis"] = layer, "inferred (directory naming)"
                break
        c["categories"] = dict(sorted(c["categories"].items()))
    comp_edges = Counter(
        (component_of(e["source"]), component_of(e["target"]))
        for e in module_edges
        if component_of(e["source"]) != component_of(e["target"])
    )

    layer_by_file = {}
    for path in files:
        for layer, regex in LAYERS:
            if regex.search(path):
                layer_by_file[path] = layer
                break
    routes = [{**r, "file": f["path"]} for f in static for r in f["routes"]]
    models = [{**m, "file": f["path"]} for f in static for m in f["models"]]
    migrations = sorted(
        ({**f["migration"], "file": f["path"]} for f in static if f.get("migration")), key=lambda m: m["file"]
    )
    entrypoints = [{**e, "file": f["path"], "basis": "declared"} for f in static for e in f["entrypoints"]]
    for manifest in dependencies:
        entrypoints += [
            {
                "kind": "declared_entry_point",
                "name": ep,
                "file": manifest["manifest"],
                "line": None,
                "basis": "declared (manifest)",
            }
            for ep in manifest.get("entry_points", [])
        ]
    for f in inventory:
        if f["language"] == "dockerfile":
            entrypoints.append(
                {
                    "kind": "container_definition",
                    "name": f["path"],
                    "file": f["path"],
                    "line": None,
                    "basis": "declared (Dockerfile present; never built or run)",
                }
            )

    tables = {m["table"] for m in models}
    fk_edges = [
        {
            "from_table": m["table"],
            "to_table": fk["target_table"],
            "column": fk["column"],
            "file": m["file"],
            "line": fk["line"],
            "basis": "declared",
            "target_known": fk["target_table"] in tables,
        }
        for m in models
        for fk in m["foreign_keys"]
    ]
    revisions = {m["revision"]: m for m in migrations}
    heads = sorted(r for r in revisions if r not in {str(m.get("down_revision")) for m in migrations})

    unsupported = Counter(f["language"] for f in static if f["support"] == "inventory_only")
    failed = [{"path": f["path"], "error": f["error"]} for f in static if f["support"] == "failed"]
    heuristic = sorted({f["language"] for f in static if f["support"] == "heuristic"})
    tests = by_cat.get("test", 0)
    sources = by_cat.get("source", 0)
    resolution_counts: Counter[str] = Counter()
    unresolved: list[dict[str, Any]] = []
    source_paths = {file["path"] for file in static}
    for file in static:
        if file["language"] not in {"javascript", "typescript"}:
            continue
        for imp in file["imports"]:
            _, resolution = resolve(imp, file, source_paths)
            resolution_counts[resolution] += 1
            if resolution != "resolved" and len(unresolved) < 100:
                unresolved.append(
                    {
                        "path": file["path"],
                        "module": imp.get("raw", imp["module"]),
                        "line": imp["line"],
                        "classification": resolution,
                    }
                )

    return {
        "schema": "buildsphere.architecture-report/1",
        "snapshot": snapshot,
        "overview": {
            "files": len(inventory),
            "analyzed_files": sum(file["support"] not in {"failed", "inventory_only"} for file in static),
            "by_category": dict(sorted(by_cat.items())),
            "languages": languages,
            "test_files": tests,
            "source_files": sources,
        },
        "technology_stack": sorted(stack.values(), key=lambda s: s["name"]),
        "directory_map": sorted(components.values(), key=lambda c: c["name"]),
        "layers": {
            "basis": "inferred (directory and module naming)",
            "files_by_layer": dict(sorted(Counter(layer_by_file.values()).items())),
        },
        "components": [
            {"name": c["name"], "layer": c["layer"], "files": c["files"]}
            for c in sorted(components.values(), key=lambda c: (-c["files"], c["name"]))
        ][:50],
        "internal_dependencies": {
            "module_edges": len(module_edges),
            "basis": "derived (resolved imports)",
            "component_edges": [{"from": a, "to": b, "imports": n} for (a, b), n in sorted(comp_edges.items())],
        },
        "api_surface": {
            "endpoints": len(routes),
            "routes": routes[:500],
            "note": "Statically declared routes; runtime behaviour is not verified.",
        },
        "database": {
            "tables": sorted(tables),
            "models": models[:300],
            "foreign_keys": fk_edges,
            "migrations": {"count": len(migrations), "heads": heads, "chain": migrations[:300]},
            "note": "Declared schema from ORM models, SQL DDL and migrations; no database was contacted.",
        },
        "entrypoints": entrypoints[:100],
        "coupling": {
            "basis": "derived (resolved internal imports)",
            "highest_fan_in": [{"path": p, "imported_by": n} for p, n in fan_in.most_common(10)],
            "highest_fan_out": [{"path": p, "imports": n} for p, n in fan_out.most_common(10)],
            "cycles": cycles[:50],
        },
        "unknowns": {
            "inventory_only_languages": dict(sorted(unsupported.items())),
            "heuristic_languages": heuristic,
            "partial_languages": sorted(
                {file["language"] for file in static if file["support"] == "structured_partial"}
            ),
            "parse_failures": failed[:100],
            "not_analyzed": "Runtime behaviour, dynamic imports, reflection, generated code and configuration "
            "loaded at runtime are not analyzed. Nothing was executed.",
        },
        "_module_edges": module_edges,
        "coverage": {
            "by_language": dict(Counter(file["language"] for file in static)),
            "javascript_import_resolution": dict(resolution_counts),
            "unresolved_javascript_imports": unresolved,
            "unresolved_javascript_imports_truncated": sum(
                count for kind, count in resolution_counts.items() if kind != "resolved"
            )
            > len(unresolved),
            "by_support": dict(Counter(file["support"] for file in static)),
            "by_parser": dict(
                Counter(
                    file.get(
                        "parser",
                        "python_ast"
                        if file["language"] == "python"
                        else "heuristic_regex"
                        if file["support"] == "heuristic"
                        else "inventory_only",
                    )
                    for file in static
                )
            ),
            "symbols_extracted": sum(len(file["symbols"]) for file in static),
            "calls_observed": sum(len(file["calls"]) for file in static),
            "diagnostics": [
                {"path": file["path"], "support": file["support"], "error": file["error"]}
                for file in static
                if file["error"]
            ][:100],
            "api_specifications": [
                {"path": file["path"], **file["api_specification"]} for file in static if file.get("api_specification")
            ][:20],
            "public_observations": [
                {"path": file["path"], **file["public_observations"]}
                for file in static
                if file.get("public_observations")
            ][:20],
            "note": "Syntax extraction is not runtime execution, endpoint testing or complete semantic resolution.",
        },
        "configuration": {
            "environment_reads": [
                {"path": file["path"], **read} for file in static for read in file.get("environment_reads", [])
            ][:500],
            "environment_reads_total": sum(len(file.get("environment_reads", [])) for file in static),
            "scope": (
                "Literal conventional environment reads; names only, no default or secret values. Aliases unresolved."
            ),
            "files": [
                file["path"] for file in inventory if file["category"] in {"configuration", "infrastructure", "build"}
            ][:200],
        },
    }


def directory_of(path: str) -> str:
    return posixpath.dirname(path) or "."
