"""Static analysis, dependencies, architecture, risks and graph: evidence-backed and deterministic."""

import ast
import json
from pathlib import Path

import pytest

from src.project_intel import analyzers, architecture, dependencies, graph, inventory, risks, service

from .fixtures import SAMPLE_REPO, as_entries

ROOT = Path(__file__).resolve().parents[2]
LIM = service.Limits(max_files=500, max_file_bytes=100_000, max_snapshot_bytes=5_000_000)


@pytest.fixture(scope="module")
def analyzed(tmp_path_factory):
    blobs = service.BlobStore(
        "0f0f0f0f-0000-4000-8000-000000000001",
        "0f0f0f0f-0000-4000-8000-000000000002",
        root=tmp_path_factory.mktemp("blobs"),
    )
    files = service.ingest(as_entries(), blobs, LIM).files
    static = service.static_analysis(files, blobs)
    deps = service.dependency_analysis(files, blobs)
    snap = {
        "id": "snap-1",
        "manifest_sha256": service.manifest_sha256(files),
        "repository_url": None,
        "commit_sha": None,
        "analyzer_version": analyzers.ANALYZER_VERSION,
    }
    arch = architecture.build_report(snap, files, static, deps)
    findings = risks.analyze(static, service.text_files(files, blobs), deps, arch, files)
    g = graph.build(snap, files, static, deps, arch, max_nodes=20_000, max_edges=60_000)
    return {
        "files": files,
        "static": {f["path"]: f for f in static},
        "deps": deps,
        "arch": arch,
        "findings": findings,
        "graph": g,
        "snap": snap,
        "blobs": blobs,
    }


def _line(path: str, needle: str) -> int:
    return next(i for i, line in enumerate(SAMPLE_REPO[path].splitlines(), 1) if needle in line)


# ── Inventory ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "path,language",
    [
        ("a.py", "python"),
        ("a.js", "javascript"),
        ("a.ts", "typescript"),
        ("A.java", "java"),
        ("a.c", "c"),
        ("a.cpp", "cpp"),
        ("a.go", "go"),
        ("a.rs", "rust"),
        ("a.php", "php"),
        ("a.rb", "ruby"),
        ("a.cs", "csharp"),
        ("a.kt", "kotlin"),
        ("a.swift", "swift"),
        ("a.sql", "sql"),
        ("a.html", "html"),
        ("a.css", "css"),
        ("a.json", "json"),
        ("a.yml", "yaml"),
        ("a.md", "markdown"),
        ("run.sh", "shell"),
        ("Dockerfile", "dockerfile"),
        ("api.Dockerfile", "dockerfile"),
        ("requirements-dev.txt", "requirements"),
    ],
)
def test_language_detection(path, language):
    assert inventory.detect_language(path) == language


def test_shebang_detection_and_classification():
    assert inventory.detect_language("bin/tool", b"#!/usr/bin/env python3\n") == "python"
    cases = {
        "tests/test_x.py": "test",
        "src/x.test.ts": "test",
        "migrations/versions/1.py": "database",
        "package-lock.json": "dependencies",
        "Dockerfile": "infrastructure",
        ".github/workflows/ci.yml": "infrastructure",
        "docs/intro.md": "documentation",
        "Makefile": "build",
        "config/app.yaml": "configuration",
        "app/x.min.js": "generated",
        "assets/logo.svg": "static_asset",
        "app/main.py": "source",
    }
    for path, category in cases.items():
        assert inventory.classify(path, inventory.detect_language(path)) == category, path


def test_inventory_exclusions_and_content_rules(analyzed):
    files = {f["path"]: f for f in analyzed["files"]}
    assert not any(p.startswith((".git/", "node_modules/")) for p in files)
    assert files[".env"]["content_status"] == "secret_excluded" and files[".env"]["sha256"] is None
    assert files["static/logo.png"]["content_status"] == "binary"
    assert files["app/generated_pb2.py"]["category"] == "generated"
    for name in ("id_rsa", "deploy/key.pem", "creds/service-account-prod.json", ".npmrc", "secrets.yaml"):
        assert inventory.is_secret_bearing(name), name
    assert not inventory.is_secret_bearing(".env.example")
    undecodable = inventory.inspect("x.py", b"\xff\xfe\xfa invalid utf-8")
    assert undecodable.excluded_reason == "undecodable"
    assert inventory.inspect("big.py", None, too_large=True).excluded_reason == "too_large"
    assert inventory.excluded_directory("services/api/.venv/lib/x.py")


# ── Python static analysis ──────────────────────────────────────────────────


def test_python_symbols_imports_and_evidence(analyzed):
    orders = analyzed["static"]["app/api/orders.py"]
    assert orders["support"] == "full" and orders["module"] == "app.api.orders"
    syms = {s["qualname"]: s for s in orders["symbols"]}
    assert syms["index"]["line_start"] == _line("app/api/orders.py", "def index")
    assert syms["create"]["decorators"] == ["router.post"]
    assert {i["module"] for i in orders["imports"]} >= {"fastapi", "app.services.orders", "app.auth"}
    helpers = analyzed["static"]["app/services/helpers.py"]
    assert helpers["imports"][0]["module"] == "app.services"  # absolute 'from app.services import orders'
    rel = analyzers.analyze_file("pkg/sub/mod.py", "python", "from . import a\nfrom ..b import c\n")
    assert [i["module"] for i in rel["imports"]] == ["pkg.sub", "pkg.b"]


def test_routes_resolve_router_prefixes_methods_and_auth(analyzed):
    routes = {(r["method"], r["path"]): r for r in analyzed["static"]["app/api/orders.py"]["routes"]}
    assert set(routes) == {("GET", "/orders/"), ("POST", "/orders/")}
    post = routes[("POST", "/orders/")]
    assert (post["handler"], post["framework"], post["auth"], post["request_model"], post["response_model"]) == (
        "create",
        "fastapi",
        ["get_current_user"],
        "OrderIn",
        "dict",
    )
    assert post["line_start"] == _line("app/api/orders.py", "def create")
    flask = analyzers.analyze_file(
        "app.py",
        "python",
        "from flask import Flask\napp = Flask(__name__)\n\n@app.route('/x', methods=['GET',"
        " 'POST'])\ndef x():\n    return ''\n",
    )
    assert flask["routes"][0]["method"] == "GET|POST" and flask["routes"][0]["framework"] == "flask"


def test_models_foreign_keys_relationships_and_migrations(analyzed):
    models = {m["table"]: m for m in analyzed["static"]["app/db/models.py"]["models"]}
    assert set(models) == {"customers", "orders"}
    fk = models["orders"]["foreign_keys"][0]
    assert (fk["column"], fk["target_table"], fk["target_column"]) == ("customer_id", "customers", "id")
    assert fk["line"] == _line("app/db/models.py", "ForeignKey('customers")
    assert models["orders"]["relationships"][0]["target"] == "Customer"
    assert any(c["name"] == "name" and c["index"] for c in models["customers"]["columns"])
    mig = analyzed["static"]["migrations/versions/0001_init.py"]["migration"]
    assert (mig["revision"], mig["down_revision"]) == ("0001", None)
    assert [c["table"] for c in mig["creates"]] == ["customers", "orders"]


def test_syntax_errors_and_unsupported_languages_are_reported_honestly(analyzed):
    broken = analyzed["static"]["broken.py"]
    assert broken["support"] == "failed" and broken["error"].startswith("syntax_error: line 1")
    java = analyzed["static"]["src/Main.java"]
    assert java["support"] == "inventory_only" and java["symbols"] == []
    unknowns = analyzed["arch"]["unknowns"]
    assert unknowns["inventory_only_languages"] == {"java": 1}
    assert set(unknowns["heuristic_languages"]) == {"sql"}
    assert analyzed["static"]["web/server.js"]["parser"] == "tree_sitter"
    assert {"path": "broken.py", "error": broken["error"]} in unknowns["parse_failures"]


def test_javascript_is_structured_and_sql_ddl_is_extracted(analyzed):
    js = analyzed["static"]["web/server.js"]
    assert js["support"] == "structured" and js["parser_version"] == "0.27.0"
    assert {i["module"] for i in js["imports"]} == {"express", "web/util"}
    assert {(r["method"], r["path"]) for r in js["routes"]} == {("GET", "/health"), ("POST", "/items")}
    routes = {route["path"]: route for route in js["routes"]}
    assert routes["/health"]["support"] == "structured"
    assert routes["/health"]["reachability"] == "declared_only"
    assert routes["/items"]["support"] == "heuristic"
    assert routes["/items"]["reachability"] == "unresolved_receiver"
    sql = analyzed["static"]["db/schema.sql"]["models"][0]
    assert sql["table"] == "invoices" and sql["foreign_keys"][0]["target_table"] == "orders"


def test_analysis_never_executes_code(tmp_path):
    marker = tmp_path / "executed"
    hostile = f"import os\nopen({str(marker)!r}, 'w').write('x')\nos.system('echo pwned')\n"
    result = analyzers.analyze_file("evil.py", "python", hostile)
    assert not marker.exists() and result["signals"][0]["rule"] == "shell_execution"


# ── Dependencies ────────────────────────────────────────────────────────────


def test_python_and_javascript_manifests(analyzed):
    by = {m["manifest"]: m for m in analyzed["deps"]}
    py = {d["name"]: d for d in by["pyproject.toml"]["dependencies"]}
    assert (py["fastapi"]["spec"], py["sqlalchemy"]["pinned"], py["pytest"]["scope"]) == (
        ">=0.100",
        True,
        "optional:dev",
    )
    assert by["pyproject.toml"]["entry_points"] == ["shop = app.main:run"]
    req = {d["name"]: d for d in by["requirements.txt"]["dependencies"]}
    assert (req["fastapi"]["pinned"], req["requests"]["pinned"], req["requests"]["line"]) == (False, True, 2)
    npm = by["package.json"]
    assert {d["name"]: d["scope"] for d in npm["dependencies"]} == {
        "express": "runtime",
        "left-pad": "runtime",
        "jest": "development",
    }
    assert npm["scripts_declared"] == ["postinstall"]  # listed, never executed


@pytest.mark.parametrize(
    "path,text,expected",
    [
        (
            "Cargo.toml",
            '[package]\nname="x"\n[dependencies]\nserde = "1.0"\ntokio = { version = "1", features=["full"] }\n',
            {"serde", "tokio"},
        ),
        (
            "go.mod",
            "module example.com/x\n\nrequire (\n\tgithub.com/gin-gonic/gin v1.9.1\n\tgolang.org/x/net v0.1.0 "
            "// indirect\n)\n",
            {"github.com/gin-gonic/gin", "golang.org/x/net"},
        ),
        (
            "pom.xml",
            "<project><dependencies><dependency><groupId>org.springframework.boot</groupId><artifactId>"
            "spring-boot-starter-web</artifactId><version>3.2.0</version></dependency></dependencies></project>",
            {"org.springframework.boot:spring-boot-starter-web"},
        ),
        (
            "build.gradle",
            "dependencies {\n  implementation 'com.google.guava:guava:32.0.0-jre'\n}\n",
            {"com.google.guava:guava"},
        ),
        (
            "app/App.csproj",
            '<Project><ItemGroup><PackageReference Include="Newtonsoft.Json" Version="13.0.3" /></ItemGroup></Project>',
            {"Newtonsoft.Json"},
        ),
        ("Pipfile", '[packages]\nflask = "*"\n[dev-packages]\npytest = ">=7"\n', {"flask", "pytest"}),
    ],
)
def test_other_ecosystems(path, text, expected):
    result = dependencies.analyze_manifest(path, text)
    assert {d["name"] for d in result["dependencies"]} == expected


def test_unsafe_or_invalid_manifests_are_not_executed_or_trusted():
    xxe = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><project>&e;</project>'
    assert dependencies.analyze_manifest("pom.xml", xxe)["kind"] == "invalid"
    assert dependencies.analyze_manifest("package.json", "{nope")["kind"] == "invalid"
    setup = dependencies.analyze_manifest("setup.py", "import os; os.system('rm -rf /')")
    assert setup["kind"] == "dynamic" and setup["dependencies"] == []


# ── Architecture ────────────────────────────────────────────────────────────


def test_architecture_report_is_evidence_backed(analyzed):
    arch = analyzed["arch"]
    stack = {s["name"]: s for s in arch["technology_stack"]}
    assert {"FastAPI", "SQLAlchemy", "Express", "Alembic"} <= set(stack)
    for entry in stack.values():
        assert entry["evidence"] and all(e["path"] in SAMPLE_REPO for e in entry["evidence"])
    assert arch["coupling"]["cycles"] == [["app/services/helpers.py", "app/services/orders.py"]]
    assert {(e["kind"], e["file"]) for e in arch["entrypoints"]} >= {
        ("asgi_app", "app/main.py"),
        ("main_guard", "app/main.py"),
    }
    assert arch["database"]["migrations"]["heads"] == ["0001"]
    assert {(fk["from_table"], fk["to_table"]) for fk in arch["database"]["foreign_keys"]} == {
        ("orders", "customers"),
        ("invoices", "orders"),
    }
    assert arch["layers"]["basis"].startswith("inferred")


def test_architecture_is_deterministic(analyzed):
    again = architecture.build_report(
        analyzed["snap"], analyzed["files"], list(analyzed["static"].values()), analyzed["deps"]
    )
    assert json.dumps(again, sort_keys=True) == json.dumps(analyzed["arch"], sort_keys=True)


def test_cycle_detection_unit():
    assert architecture.strongly_connected(["a", "b", "c", "d"], [("a", "b"), ("b", "c"), ("c", "a"), ("c", "d")]) == [
        ["a", "b", "c"]
    ]
    assert architecture.strongly_connected(["a", "b"], [("a", "b")]) == []


# ── Risks ───────────────────────────────────────────────────────────────────


def test_findings_have_rules_lines_and_redacted_secrets(analyzed):
    by_rule = {f["rule"]: f for f in analyzed["findings"]}
    secret = by_rule["hardcoded_secret"]
    assert secret["evidence"][0] == {
        "path": "app/services/orders.py",
        "line": _line("app/services/orders.py", "API_KEY"),
        "kind": "aws_access_key",
        "value": "[redacted]",
    }
    assert "AKIAABCDEFGHIJKLMNOP" not in json.dumps(analyzed["findings"])
    assert by_rule["unsafe_deserialization"]["evidence"][0]["line"] == _line("app/services/orders.py", "pickle.loads")
    assert by_rule["sql_string_construction"]["evidence"][0]["line"] == _line("app/services/orders.py", "execute")
    assert by_rule["dynamic_execution"]["evidence"][0] == {"path": "web/server.js", "line": 6}
    assert by_rule["circular_dependency"]["severity"] == "medium"
    assert by_rule["wildcard_dependency"]["evidence"][0]["dependency"] == "left-pad"
    assert by_rule["unpinned_dependency"]["evidence"][0]["dependency"] == "fastapi"
    for f in analyzed["findings"]:
        assert f["static_indicator"] is True and f["severity"] in ("high", "medium", "low", "info")
        assert f["confidence"] in ("high", "medium", "low") and f["recommendation"]
    # README prompt-injection text is data: no finding, no instruction effect.
    assert not any(e.get("path") == "README.md" for f in analyzed["findings"] for e in f["evidence"])


def test_finding_ids_are_stable_and_placeholders_are_ignored(analyzed):
    again = risks.analyze(
        list(analyzed["static"].values()),
        service.text_files(analyzed["files"], analyzed["blobs"]),
        analyzed["deps"],
        analyzed["arch"],
        analyzed["files"],
    )
    assert [f["finding_id"] for f in again] == [f["finding_id"] for f in analyzed["findings"]]
    assert risks.scan_secrets("x.py", "password = 'changeme-example'\napi_key = '${API_KEY}'\n") == []
    assert risks.scan_secrets("x.py", "-----BEGIN RSA PRIVATE KEY-----\n")[0]["evidence"][0]["value"] == "[redacted]"


# ── Graph ───────────────────────────────────────────────────────────────────


def _edges(g, kind):
    names = {n["node_id"]: (n["kind"], n["name"], n["path"]) for n in g["nodes"]}
    return {(names[e["source_id"]], names[e["target_id"]]) for e in g["edges"] if e["kind"] == kind}


def test_graph_relationships_come_from_extracted_facts(analyzed):
    g = analyzed["graph"]
    imports = {(a[2], b[2]) for a, b in _edges(g, "IMPORTS")}
    assert ("app/api/orders.py", "app/services/orders.py") in imports
    assert ("web/server.js", "web/util.js") in imports
    calls = {(a[1], b[1]) for a, b in _edges(g, "CALLS")}
    assert ("index", "list_orders") in calls and ("create", "create_order") in calls
    assert ("run", "print") not in calls  # builtins are not graph nodes: unresolved calls are not drawn
    assert {(a[1], b[1]) for a, b in _edges(g, "REFERENCES")} == {("orders", "customers"), ("invoices", "orders")}
    assert {b[1] for a, b in _edges(g, "EXPOSES")} == {"GET /orders/", "POST /orders/", "GET /health", "POST /items"}
    assert ("Order", "Customer") in {(a[1], b[1]) for a, b in _edges(g, "RELATED_TO")}
    for e in g["edges"]:
        assert e["evidence"]["method"] in (
            "inventory",
            "python_ast",
            "tree_sitter",
            "heuristic_regex",
            "manifest",
            "derived",
        )
        path = e["evidence"]["path"]
        if path:  # a real file, or a directory that contains real files
            assert path in SAMPLE_REPO or any(f.startswith(path + "/") for f in SAMPLE_REPO), path


def test_graph_ids_are_stable_and_output_deterministic(analyzed):
    a = analyzed
    again = graph.build(
        a["snap"], a["files"], list(a["static"].values()), a["deps"], a["arch"], max_nodes=20_000, max_edges=60_000
    )
    assert json.dumps(again, sort_keys=True) == json.dumps(a["graph"], sort_keys=True)
    assert graph.node_id("file", "app/main.py") == next(
        n["node_id"] for n in a["graph"]["nodes"] if n["kind"] == "file" and n["path"] == "app/main.py"
    )


def test_graph_limits_truncate_by_priority(analyzed):
    a = analyzed
    small = graph.build(
        a["snap"], a["files"], list(a["static"].values()), a["deps"], a["arch"], max_nodes=20, max_edges=10
    )
    assert len(small["nodes"]) == 20 and len(small["edges"]) <= 10
    assert small["truncated"]["nodes"] and small["truncated"]["total_nodes"] > 20
    assert {n["kind"] for n in small["nodes"]} <= {"repository", "component", "directory", "file"}


# ── No execution primitives in Project Intelligence ─────────────────────────


def test_project_intelligence_never_executes_or_reaches_arbitrary_networks():
    for path in (ROOT / "src/project_intel").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        mods |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        assert not mods & {
            "subprocess",
            "importlib",
            "pickle",
            "marshal",
            "socket",
            "requests",
            "httpx",
            "runpy",
            "ctypes",
            "multiprocessing",
        }, path
        if path.name != "github.py":
            assert not any(m.startswith("urllib") for m in mods), path  # only the GitHub client may use HTTP
        calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        assert not calls & {"eval", "exec", "compile", "__import__"}, path
        assert "extractall" not in path.read_text(encoding="utf-8").replace("never extractall", ""), path
