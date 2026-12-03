# System design

## Processes

| Process | Command | Role |
|---|---|---|
| API | `python api.py` / `uvicorn api:app` | Serves every HTTP API |
| Boom worker | `python -m src.workflows.worker` | Claims and executes Boom tasks (Intelligence generation, planning); run one or more |
| Migrations | `alembic upgrade head` | Schema changes; one-shot (`migrate` service in docker-compose) |

All three use the same codebase and container image, and share one PostgreSQL database.

## Package boundaries

```
src/
  config.py          single source of environment configuration
  auth.py            service-level API key (X-API-Key)
  security.py        filesystem containment (validate_relative_path, contained_path, safe_join)
  llm/               provider-independent LLM interface + Gemini adapter
  intelligence/      BuildSphere Intelligence (Phase 2)
    contracts/       versioned public schemas; Boom imports only this
  platform/          users, organizations, projects, plugins, jobs, audit log
    api/ services/ repositories/ models/ schemas/ database/ registry/
  boom/              orchestration engine (runs, stages, events, queue, workers)
  intent_parser/ figma_classifier/ advisor/ code_generator/ self_healer/   original AI modules
```

Rules:

- **Routes stay thin.** Business logic lives in services, and SQL lives in repositories.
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
  `e90bd74c3729` (platform) → `c4f2a8d91b3e` (Boom) → `5b8e1d2f9a40` (Boom fix) → `7c3d9e4a1f20` (Intelligence).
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
