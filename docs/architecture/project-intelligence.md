# Project Intelligence

Project Intelligence lets BuildSphere understand an existing repository **without executing it**. It produces structured, evidence-backed knowledge:

- an immutable snapshot and its file inventory;
- symbols, imports and calls;
- dependencies;
- the API and database map;
- an architecture reconstruction;
- static risk findings;
- the Project X-Ray knowledge graph;
- generated documentation.

Decision: [ADR-014](../decisions/ADR-014-project-intelligence.md). API: [`project-intelligence-api.md`](../api/project-intelligence-api.md). Security: [`PROJECT_INTELLIGENCE_SECURITY.md`](../security/PROJECT_INTELLIGENCE_SECURITY.md).

## Packages

| Path | Responsibility |
|---|---|
| `src/project_intel/github.py` | Public GitHub client: URL/ref validation, `api.github.com` repository endpoints only, single validated codeload redirect for tarballs, budgets, error classification |
| `src/project_intel/archive.py` | Safe in-memory reading of `.zip`/`.tar`/`.tar.gz` (no extraction) |
| `src/project_intel/inventory.py` | Exclusions, language detection, classification, binary/encoding/secret-file rules |
| `src/project_intel/analyzers.py` | Python AST analyzer; heuristic JS/TS and SQL DDL analyzers (`ANALYZER_VERSION`) |
| `src/project_intel/dependencies.py` | Manifest and lockfile parsing (no installation) |
| `src/project_intel/architecture.py` | Architecture report, internal import resolution, cycle detection |
| `src/project_intel/risks.py` | Static technical-debt and security indicators with stable ids |
| `src/project_intel/graph.py` | Project X-Ray graph build, storage and queries |
| `src/project_intel/docs.py` | Markdown documentation generation |
| `src/project_intel/service.py` | Ingestion into snapshots, blob store, analysis step functions |
| `src/project_intel/models.py` | `pi_snapshots`, `pi_files`, `pi_analyses`, `pi_nodes`, `pi_edges`, `pi_findings` (migration `f7a8b9c0d1e2`) |
| `src/workflows/project_intel.py` | `repository_analysis@1` Boom workflow and step handlers |
| `src/workflows/project_intel_api.py` | HTTP API |
| `src/workflows/agent_tools.py` | Read-only repository tools for agents; `repository_analyst@1` lives in `src/agents/builtin.py` |

## Workflow (`repository_analysis@1`)

```
import ─> inventory ─┬─> static ─> api_db ──┐
                     └─> dependencies ──────┴─> architecture ─> risks ─┬─> report
                                                 └─────────────> graph ┘
```

| Step | Output (artifact type) | Notes |
|---|---|---|
| `import` | snapshot rows + `repository_manifest` | GitHub (tarball of the exact commit, or the `api` strategy) or uploaded archive. Identical content reuses the existing snapshot |
| `inventory` | `repository_inventory` | Files with language, category, size, lines, content status |
| `static` | `repository_static` (gzip) | Per-file analysis results |
| `dependencies` | `repository_dependencies` | Parsed manifests |
| `api_db` | `repository_api_db` | Routes, models, migrations |
| `architecture` | `repository_architecture` | The architecture report |
| `risks` | `repository_risks` + `pi_findings` | Findings |
| `graph` | `repository_graph` (statistics) + `pi_nodes`/`pi_edges` | Project X-Ray |
| `report` | 10 × `repository_doc` (Markdown) | Overview, technology stack, structure, architecture, modules, API, database, dependencies, risks, onboarding |

- Each step is cached by `(snapshot, analyzer_version)` in `pi_analyses.steps`. Re-runs, retries, resume and duplicate imports reuse earlier outputs.
- Every write takes the Boom run lock and verifies the fencing token in the same transaction.
- Cancellation is checked per file during ingestion and between steps.
- No step calls an LLM. The usage ledger stays empty for analysis runs.

## Snapshots

- The blob store is `orgs/<org>/projects/<project>/repository-blobs/<sha[:2]>/<sha256>`, written atomically and re-hashed on every read.
- The manifest is the canonical JSON of `(path, sha256, size, status)` for every inventoried file, and the snapshot id is unique per `(project, manifest_sha256)`.
- Metadata recorded per snapshot:
  - source type, repository URL, default branch, ref and **exact commit SHA** (GitHub);
  - archive hash (uploads);
  - file count, stored bytes, language distribution;
  - skipped-file counts by reason;
  - the import run.

## Supported languages and formats

| Support | Languages / formats |
|---|---|
| **Full (AST)** | Python: modules, classes, functions, methods, signatures, decorators, absolute/relative imports, resolvable calls, FastAPI/Flask routes (router prefixes, methods, declared auth via `Depends`/`dependencies=`, request/response models), Django `urls.py` (partial), SQLAlchemy models (tables, columns, indexes, `ForeignKey`, `relationship`), Django models (partial), Alembic revisions and DDL operations, risk signals |
| **Heuristic (regex)** | JavaScript/TypeScript (imports, `require`, functions, classes, Express-style routes, `eval`), SQL DDL (`CREATE TABLE`, `REFERENCES`) |
| **Inventory only** | Java, C, C++, Go, Rust, PHP, Ruby, C#, Kotlin, Swift, shell, HTML, CSS (detected, counted, reported under `unknowns`) |
| **Detected for classification** | JSON, YAML, TOML, XML, Markdown, Dockerfiles, Makefiles, lockfiles, Go modules |
| **Dependency manifests** | `pyproject.toml` (PEP 621, Poetry), `requirements*.txt`, `Pipfile`, `package.json`, `package-lock.json`, `poetry.lock`, `Cargo.toml`, `Cargo.lock`, `go.mod`, `pom.xml`, `build.gradle(.kts)` (heuristic), `*.csproj`. `setup.py` is reported as a dynamic manifest and not analyzed |

## Architecture report

The report contains:

- overview;
- technology stack, each entry with manifest or import evidence;
- directory and component map;
- layers (*inferred* from naming);
- components;
- internal dependencies (*derived* from resolved imports);
- API surface;
- database: tables, foreign keys, migration chain and heads;
- entrypoints: ASGI/WSGI apps, `__main__` guards, declared scripts, Dockerfiles (never built);
- coupling: fan-in, fan-out and cycles;
- unknowns: inventory-only and heuristic languages, parse failures, and what is not analyzed.

## Risk analysis

Rules cover:

- secret-like values (redacted);
- `eval`/`exec`;
- unsafe deserialization;
- shell execution;
- SQL built by string formatting;
- disabled TLS verification;
- debug flags;
- swallowed or bare exceptions;
- large functions and modules;
- import cycles;
- high fan-in and fan-out;
- duplicate function bodies;
- sparse tests;
- unpinned, wildcard and URL dependencies;
- dynamic or invalid manifests;
- scattered environment reads.

Each finding has a stable id (`sha256(rule|path|line|extra)`), a category, severity, confidence, line evidence and a recommendation. Findings are **static indicators**: not confirmed vulnerabilities and not a security audit.

## Project X-Ray graph contract

- **Node kinds:** `repository`, `directory`, `file`, `module`, `class`, `function`, `endpoint`, `table`, `dependency`, `component`.
- **Edge kinds:** `CONTAINS`, `IMPORTS`, `CALLS`, `DEPENDS_ON`, `EXPOSES`, `WRITES_TO`, `REFERENCES`, `IMPLEMENTS`, `RELATED_TO`. `READS_FROM` is reserved: reads are not reliably detectable statically, so it is never emitted.
- **Node:** `{id, kind, name, path, line_start, line_end, attrs}`.
- **Edge:** `{id, kind, source, target, evidence: {path, line, method, ...}}`.
- **Ids** are `sha256(kind + key)` and `sha256(kind + source + target)`, so they are stable for a given snapshot and analyzer version.
- **Edges come only from extracted facts.** For example, `CALLS` appears only when the callee resolves to a symbol in the same file or one explicitly imported.
- **Limits** (`PI_MAX_GRAPH_NODES`, `PI_MAX_GRAPH_EDGES`) keep repository, components, directories, files, endpoints, tables and dependencies before symbols, and report `truncated`.
- **No coordinates** are stored; layout belongs to clients (2D or 3D).

## Agent integration

Read-only tools (`repository.metadata.read`) return structured data only:

- `repository.get_architecture@1`;
- `repository.list_findings@1`;
- `repository.search_graph@1`.

`repository_analyst@1` turns the analysis into onboarding guidance and investigation priorities.

- Every evidence entry must be an exact path or id present in a tool result.
- The output is labelled `kind: analysis` with `verified: false`.
- Execution is metered and budgeted (ADR-008, ADR-013).

## Resource limits (configurable)

| Setting | Default |
|---|---|
| `PI_MAX_FILES` | 5000 |
| `PI_MAX_FILE_BYTES` | 512 KiB |
| `PI_MAX_SNAPSHOT_BYTES` | 50 MiB |
| `PI_MAX_ARCHIVE_BYTES` | 10 MiB |
| `PI_MAX_ARCHIVE_ENTRIES` | 10000 |
| `PI_MAX_UNCOMPRESSED_BYTES` | 100 MiB |
| `PI_MAX_COMPRESSION_RATIO` | 100 |
| `PI_MAX_GRAPH_NODES` | 20000 |
| `PI_MAX_GRAPH_EDGES` | 60000 |
| `PI_MAX_TRAVERSAL_DEPTH` | 4 |
| `PI_MAX_REPORT_BYTES` | 5 MiB |
| `PI_GITHUB_MAX_REQUESTS` | 300 |
| `PI_GITHUB_TIMEOUT_SECONDS` | 20 |
| `PI_GITHUB_STRATEGY` | `tarball` |
| Step time | Boom attempt timeouts of 600–900 s, total deadlines up to 3600 s |
| LLM | Agent token budgets and the usage ledger |

## Running the tests offline

```bash
pytest -q tests/project_intel        # synthetic repositories; GitHub via a fake transport; no network, no LLM
: > /tmp/empty.env                   # full stack with the fake LLM provider (archive import path)
docker compose -f docker-compose.agent-smoke.yml -p bs-agent-smoke --env-file /tmp/empty.env up -d --build
python scripts/compose_project_intel_smoke.py --base-url http://127.0.0.1:18000
docker compose -f docker-compose.agent-smoke.yml -p bs-agent-smoke --env-file /tmp/empty.env down -v
```

## Deferred

- Private repositories (credentials vault and verified authentication).
- Deep analysis for languages other than Python.
- Vulnerability verdicts and coverage, which need advisory feeds or execution (Quality Guardian).
- A visual X-Ray client (Phase 10).
