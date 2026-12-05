# System design

## Processes

| Process | Command | Role |
|---|---|---|
| API | `python api.py` / `uvicorn api:app` | Serves every HTTP API |
| Boom worker | `python -m src.workflows.worker` | Claims and executes Boom tasks (Intelligence generation, planning, agents, repository analysis); run one or more |
| Migrations | `alembic upgrade head` | Schema changes; one-shot (`migrate` service in docker-compose) |

All three use the same codebase and container image, and share one PostgreSQL database.

## Package boundaries

```
src/
  config.py          single source of environment configuration
  auth.py            service-level API key (X-API-Key)
  security.py        filesystem containment (validate_relative_path, contained_path, safe_join)
  llm/               provider-independent LLM interface, metering, Gemini and fake adapters
  intelligence/      BuildSphere Intelligence (Phases 2-3)
    contracts/       versioned public schemas; Boom imports only this
  platform/          users, organizations, projects, identity, usage ledger, artifacts, workspaces, audit log
  boom/              task engine (engine/), planning, specification intake, sandbox contract (Phase 3)
  agents/            Agent Runtime (Phase 4)
  project_intel/     Project Intelligence domain: ingestion, analysis, knowledge graph (Phase 5)
  sandbox/           Assembly Sandbox: workspaces, policy, runtime backends (Docker, fake), reconciliation (Phase 6)
  quality/           Quality Guardian: profiles, planning, harnesses, static checks, result parsing, gate, reports (Phase 7)
  recovery/          Recovery Engine: cases, classification, diagnosis, patches, risk, comparison, reports (Phase 8)
  delivery/          Delivery Platform: eligibility, change sets, providers (GitHub, fakes), credential boundary,
                     releases, build harness, SSRF-guarded health (Phase 9)
  workflows/         composition: Boom workflows, handlers, async APIs, agent tools, worker CLI
web/                 the web application (Phase 10): Next.js App Router, server-side API proxy, identity adapter
```

Rules:

- **Routes stay thin.** Business logic lives in services, and SQL lives in repositories.
- **Composition happens only in `src/workflows/`.** Boom, Intelligence, the Agent Runtime, Project Intelligence, the Assembly Sandbox and Quality Guardian do not import each other's internals (Quality Guardian's domain package reuses Project Intelligence analyzers and sandbox workspaces; it reaches execution only through `src/workflows/sandbox.create_execution`).
- **Boom run-finished hooks** (`Registry.add_run_finished_hook`, ADR-016) let a workflow schedule post-commit work when another run ends; hooks never write inside the engine transaction.
- **Only `contracts/` crosses the Intelligence → Boom boundary.** Intelligence never imports Boom, and contracts import neither persistence nor services. Enforced by tests.
- **Providers only through `src/llm`.** No business module imports an SDK.

## Tenancy and authorization

- Every tenant-owned row hangs off `platform_projects` → `platform_organizations` (FK `CASCADE`).
- Each request passes three checks:
  1. `X-API-Key`: may this caller use the service at all?
  2. `X-User-Id`: which user is calling? This is a **development stub**, honored only when `ALLOW_DEV_IDENTITY_HEADER` is true (the default is false in production).
  3. `get_authorized_project`: the user must be a member of the project's organization; otherwise 403, or 404 if the project doesn't exist.
- Administrative project actions (update, archive, plugins) additionally require the `owner` or `admin` role.
- Intelligence routes use the same dependencies. Cross-organization access is tested to return 403 with no content.

See [`../security/SECURITY_OVERVIEW.md`](../security/SECURITY_OVERVIEW.md) for the full security model and its limitations.

## Persistence

- PostgreSQL 16 in production and CI; SQLite for the default local test run.
- Alembic migrations, linear history:
  `e90bd74c3729` (platform) → `c4f2a8d91b3e` (legacy Boom) → `5b8e1d2f9a40` (Boom fix) → `7c3d9e4a1f20`
  (Intelligence) → `9b2e5d7c3a10` (trust/approvals) → `b3c4d5e6f7a8` (task engine) → `c4d5e6f7a8b9` (usage
  ledger) → `d5e6f7a8b9c0` (artifacts) → `e6f7a8b9c0d1` (Agent Runtime) → `f7a8b9c0d1e2` (Project Intelligence) → `a8b9c0d1e2f3`
  (Assembly Sandbox) → `b9c0d1e2f3a4` (Quality Guardian) → `c0d1e2f3a4b5` (Recovery Engine) → `d1e2f3a4b5c6`
  (Delivery Platform).
- Every revision is verified with upgrade → `alembic check` (no drift) → downgrade → upgrade. A dedicated test builds the schema **with Alembic** and round-trips every enum and Intelligence table through the ORM.

## Reliability properties

| Concern | Mechanism |
|---|---|
| LLM latency | Per-request timeout (`LLM_REQUEST_TIMEOUT_SECONDS`); the DB transaction is closed before each provider call |
| Transient provider failures | Bounded exponential retry (`LLM_MAX_ATTEMPTS`), retryable errors only |
| Invalid model output | Schema + domain validation, one repair attempt, then a hard failure; nothing is persisted |
| Concurrent artifact versions | `UNIQUE(project, kind, version)` → 409, and the client retries |
| LLM cost | Per-attempt reservation against configurable budgets in the usage ledger; fail closed (ADR-008) |
| Boom duplicate execution | Task-level leases with heartbeats and fencing tokens; idempotent handlers (see `boom-engine.md`) |
