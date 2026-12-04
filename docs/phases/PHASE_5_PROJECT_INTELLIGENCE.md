# Phase 5: Project Intelligence (completed, with deferred items)

**Goal:** let BuildSphere understand an existing repository's structure, dependencies, APIs, schema, architecture and risks, with evidence, **without executing it**.

Decision: [ADR-014](../decisions/ADR-014-project-intelligence.md). Design: [`project-intelligence.md`](../architecture/project-intelligence.md). API: [`project-intelligence-api.md`](../api/project-intelligence-api.md). Security: [`PROJECT_INTELLIGENCE_SECURITY.md`](../security/PROJECT_INTELLIGENCE_SECURITY.md).

## Starting point (verified)

`main` at `dc76f06` (Phase 4 plus documentation synchronization), CI green. Reused, not duplicated:

- the Boom task engine (durable steps, leases, fencing, retries, cancellation, resume, events);
- the artifact registry (reports, documents, manifests, uploads);
- tenant workspaces and atomic writes;
- the Agent Runtime (tools, policy, metering);
- project authorization and the identity boundary;
- the body-size middleware, extended with per-route overrides.

## Commits

| Commit | Scope |
|---|---|
| `891ba97` | Domain layer: ingestion (GitHub, archives), snapshots, inventory, analyzers, dependencies, architecture, risks, graph, docs; migration `f7a8b9c0d1e2` |
| `5154a2e` | Boom workflow, API, agent tools, `repository_analyst@1`, per-route upload limit, compose integration test |
| (this doc) | Documentation |

## Delivered

| Area | Implementation |
|---|---|
| Public GitHub import | Strict URL and ref validation; `api.github.com` repository endpoints only; anonymous; exact commit SHA recorded; default tarball of that commit via one validated codeload redirect (4 requests); `api` strategy with bounded tree walking; rate-limit, redirect, 404, 5xx and private classification |
| Archive import | Raw `.zip`/`.tar`/`.tar.gz` upload with its own size limit; in-memory reading, no extraction; traversal, link and special-file rejection; entry, size, count and ratio limits on decompressed bytes |
| Private repositories | **Deferred** (501): needs a credentials vault and verified authentication |
| Snapshots | Immutable; content-addressed tenant blob store re-hashed on read; manifest hash identity; identical content reused; history preserved |
| Inventory | 20+ languages; 11 categories; VCS, venv, build and cache exclusion; binary, undecodable and oversized detection; secret-bearing files never read |
| Static analysis | Python AST (symbols, signatures, decorators, imports, calls, routes, models, migrations, signals); JS/TS and SQL heuristic (labelled); other languages inventory-only (reported) |
| Dependencies | Python, JavaScript, Rust, Go, Maven, Gradle (heuristic), .NET; no installation; XML DTDs refused; `setup.py` never run |
| API and database | FastAPI/Flask/Django/Express routes with methods, prefixes, handlers, declared auth, models; SQLAlchemy/Django/SQL tables, foreign keys, relationships, indexes, Alembic chain and heads |
| Architecture | Structured report with declared, derived and inferred labels and evidence; cycles, fan-in/out, entrypoints, unknowns |
| Risks | Rules with stable ids, severity, confidence, evidence lines and recommendations; secrets redacted; static indicators only |
| Knowledge store | `pi_snapshots`, `pi_files`, `pi_analyses`, `pi_nodes`, `pi_edges`, `pi_findings`; artifacts for reports |
| Project X-Ray | Evidence-backed graph; stable ids; limits; filter, search, node and traversal API; no coordinates (client-agnostic contract) |
| Documentation | 10 Markdown documents per analysis, snapshot-stamped, with source references |
| Boom | `repository_analysis@1`, 9 versioned handlers, caching per (snapshot, analyzer version), fenced writes, cancellation, resume |
| Agents | Read-only repository tools; `repository_analyst@1` with exact-evidence checks; metered |

## Acceptance checklist

| Criterion | Status | Evidence |
|---|---|---|
| Public GitHub import works | PASS (fake transport) / NOT VERIFIED against live github.com | `test_default_tarball_import_…`, `test_github_import_records_the_commit_sha`; no live network call was made, by design |
| Safe archive import works | PASS | ingestion tests; compose integration |
| Immutable snapshots | PASS | `test_reimporting_identical_content_reuses_the_snapshot_and_cached_analysis` (old snapshot unchanged) |
| File inventory and language detection | PASS | inventory tests |
| Evidence-backed static analysis | PASS | analyzer tests (exact lines) |
| Dependency analysis for documented ecosystems | PASS | dependency tests |
| API and database extraction for supported patterns | PASS | route, model and migration tests |
| Structured architecture reports | PASS | architecture tests, report endpoint |
| Technical-debt and risk analysis | PASS | risk tests |
| Knowledge tenant-scoped and versioned | PASS | `test_everything_is_tenant_isolated`; analyzer-version keying |
| X-Ray graph from real evidence | PASS | graph tests (relationships, evidence, determinism) |
| Graph search, filtering, traversal | PASS | `test_graph_api_filters_searches_and_traverses` |
| Documentation artifacts | PASS | full-pipeline test (10 documents) |
| Boom owns expensive work | PASS | all analysis is in `repository_analysis@1`; HTTP handlers only validate and store uploads |
| Agent integration within security and metering boundaries | PASS | agent tests (evidence, hallucination rejection, cross-project denial, read-only, ledger rows) |
| No imported code executed | PASS | AST guards, `test_analysis_never_executes_code` |
| Security and archive tests | PASS | `PROJECT_INTELLIGENCE_SECURITY.md` |
| PostgreSQL and SQLite migrations | PASS | round trip with no drift, head `f7a8b9c0d1e2` |
| Docker Compose with fake providers | PASS (local) / CI at delivery | `scripts/compose_project_intel_smoke.py` (archive import path) |
| Private repositories | DEFERRED | needs a credentials vault and verified authentication |
| Deep analysis beyond Python | DEFERRED | JS/TS and SQL heuristic; others inventory-only |
| Vulnerability verdicts, coverage | DEFERRED | Quality Guardian (needs advisory feeds or execution) |
| Visual X-Ray client | DEFERRED | Phase 10; the data contract is ready |

## Test evidence (local, before push)

| Check | Result |
|---|---|
| Suite, SQLite | **625 passed, 2 skipped** (PostgreSQL-only integration tests) |
| Suite, PostgreSQL 16 | **630 passed** |
| Project Intelligence tests | 120: ingestion 56, analysis 48, workflow and API 16 |
| Compose integration (real image, PostgreSQL, API and worker processes, fake LLM) | PASS: archive import, 9 steps, snapshot, stack, routes, findings, graph, search, docs, metered agent; Phase 4 agent smoke still passes |
| Alembic | upgrade → check → downgrade base → upgrade on PostgreSQL 16 and SQLite |
| ruff baseline / strict / format; mypy | pass; no issues in 85 source files |
| Live LLM or GitHub calls | none |
| `tests/test_parser.py` | not run |

Phase 6 (Assembly Sandbox) has **not** been started.
