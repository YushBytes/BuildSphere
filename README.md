# BuildSphere

BuildSphere is an AI-powered software engineering and delivery platform
(formerly *LaunchPad AI*). This repository currently contains its
**foundation**, not the finished product. The long-term architecture and
phase plan are in [`docs/ROADMAP.md`](docs/ROADMAP.md).

Three components live here today (the first two share one FastAPI
process; the third runs as separate worker processes):

1. **AI services** — intent parser, Figma tag classifier, template-based
   code generator, self-healer, business advisor (`src/`, outside
   `src/platform/`).
2. **The platform foundation** — the database and API layer (users,
   organizations, projects, plugins, jobs, audit logs) that later systems
   build on (`src/platform/`).
3. **The Boom Engine** — durable orchestration of runs through
   Intent → Figma → Generate → Validate (stub) stages, executed by
   database-backed workers (`src/boom/`). Full design: [`docs/boom.md`](docs/boom.md).

The AI services do not depend on the platform; the platform's intent
integration (`POST /platform/projects/{id}/intent`) calls into the AI
services, not the other way around.

> **Not production-ready.** There is no real end-user authentication and no
> secrets vault yet — see [Section 7](#7-authentication-and-authorization)
> and [Section 11](#11-current-status-implemented--partial--stub--missing).

## 1. Architecture

```
                    BuildSphere UI (future phase)
                              |
                    this FastAPI process (api.py)
                              |
        +---------------------+---------------------+
        |                                             |
  AI endpoints                             /platform/* endpoints
  (/parse-intent, /classify-tag,           (users, organizations,
   /generate-project, /heal-project, ...)   projects, plugins, jobs,
        |                                    audit-logs)
        |                                             |
  LLM via src/llm/ (Gemini)                src/platform/services/
                                                       |
                                            src/platform/repositories/
                                                       |
                                              PostgreSQL (platform DB)
```

Both surfaces sit behind the same service-level `X-API-Key` header — see
Section 7. Everything under `src/platform/` follows a layered structure:

```
src/platform/
    api/            FastAPI routers — request/response only, no SQL
    schemas/        Pydantic request/response models
    services/       business logic, authorization, audit logging
    repositories/   SQLAlchemy queries — the only layer that touches Session
    models/         SQLAlchemy ORM models (the platform schema)
    registry/       converts existing PLUGIN_BLUEPRINTS into Plugin rows
    database/       engine/session/declarative base
    seed.py         idempotent plugin-registry seed command
```

## 2. Platform vs AI service — the important distinction

**Two separate databases exist in this system, and they must never be
confused:**

- **The platform database** stores BuildSphere's own users, organizations,
  projects, plugins, jobs, and audit logs. SQLAlchemy + Alembic,
  PostgreSQL, configured via `DATABASE_URL`.
- **A generated application's Prisma schema** (`src/code_generator/`) is
  scaffolding for the app BuildSphere builds *for a customer*. It has
  nothing to do with the platform database and is never read from or
  written to by anything under `src/platform/`.

## 3. PostgreSQL setup

```bash
# Local Postgres via Docker, for example:
docker run -d --name buildsphere-pg -e POSTGRES_PASSWORD=postgres \
    -e POSTGRES_DB=buildsphere -p 5432:5432 postgres:16

# .env
DATABASE_URL=postgresql+psycopg2://postgres:postgres@localhost:5432/buildsphere
```

Then create the schema:

```bash
alembic upgrade head
```

Verified against PostgreSQL 16: `alembic upgrade head` → `alembic check` →
`alembic downgrade base` → `alembic upgrade head`, plus the full test suite
and an ORM round trip on the migrated schema (Section 9). CI repeats this on
every pull request.

## 4. Environment variables

See `.env.example` for the full, current list with placeholders. Notable
ones:

```
DATABASE_URL=postgresql+psycopg2://user:password@localhost:5432/buildsphere
API_KEY=...                       # service-level key for every endpoint
ALLOW_DEV_IDENTITY_HEADER=        # X-User-Id stub; default true outside production, false in production
```

Never put a real value in `.env.example` — copy it to `.env` and fill that in.

## 5. Alembic migration commands

```bash
alembic upgrade head        # apply all migrations
alembic downgrade base      # roll back to an empty schema
alembic downgrade -1        # roll back one revision
alembic current             # show the currently applied revision
alembic revision -m "..."   # create a new empty migration to fill in by hand
```

Migrations are hand-written and mirror the models in `src/platform/models/`.
`alembic check` does **not** compare enum labels, so
`tests/platform/test_migrated_schema.py` builds the schema with Alembic and
round-trips every enum column through the ORM.

## 6. Seed command

```bash
python -m src.platform.seed
```

Upserts the plugin registry from the existing `PLUGIN_BLUEPRINTS` product
knowledge (`src/intent_parser/blueprints.py`) into `platform_plugins`. Safe
to run repeatedly — it updates by slug rather than duplicating rows. Never
seeds users, passwords, or credentials.

## 7. Authentication and authorization

- **`X-API-Key`** — service-level gate in front of *every* endpoint, AI and
  platform alike ("is this caller allowed to talk to this service at
  all?"). Compared in constant time; if `API_KEY` is unset, protected
  endpoints return 503.
- **`X-User-Id`** — a **development identity stub, not authentication.**
  It names an existing platform `User` row and is trusted as-is: no login,
  no password, no OAuth. Anyone holding the API key can act as any user.
  It is honored only when `ALLOW_DEV_IDENTITY_HEADER` is true — the default
  outside production. With `ENVIRONMENT=production` it defaults to false
  and user-scoped platform endpoints return **503** rather than trust the
  header. When real authentication arrives, only
  `src/platform/services/auth.py::get_current_user()` needs to change.
- **Organization / project access** (`src/platform/services/authorization.py`):
  a user must be a member of the project's organization (404 if the
  resource doesn't exist, 403 if not a member).
- **Roles** — `owner` / `admin` / `member`:

  | Action | member | admin | owner |
  |---|---|---|---|
  | Read org, members, projects, plugins, jobs, audit logs | ✅ | ✅ | ✅ |
  | Create projects, jobs, intent parses | ✅ | ✅ | ✅ |
  | Update project (name, description, status), archive | ❌ 403 | ✅ | ✅ |
  | Enable / disable project plugins | ❌ 403 | ✅ | ✅ |

  There is no endpoint yet to invite members or change roles.

Development example:

```bash
curl -X POST localhost:8000/platform/users \
  -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
  -d '{"email": "you@example.com", "name": "You"}'

curl localhost:8000/platform/users/me \
  -H "X-API-Key: $API_KEY" -H "X-User-Id: <id from above>"
```

## 7a. Filesystem containment

Generated and healed project files are written only through
`src/security.py`:

- `validate_relative_path()` rejects, regardless of host OS: absolute
  paths, drive letters and UNC paths, `..`, `.` and empty segments, `\`
  used as a separator, `:` (including NTFS alternate data streams), NUL
  bytes, Windows reserved device names (`nul`, `com1`, …) and trailing
  dots/spaces.
- `contained_path()` resolves the target (following symlinks/junctions)
  and rejects anything outside the project directory.

**Code generator** (`src/code_generator/`): manifest values that become
paths or code — `api_routes`, `ui_components`, `db_tables`, `env_vars`, and
Figma tag `props`/`api_route` — must be plain identifiers or
`/segment/...` routes. Anything else is **skipped and listed in the
summary's `skipped_unsafe`**, not used. `write_project()` then validates
every path before writing anything (all-or-nothing), requires the project
directory to be inside `WORKSPACE_ROOT`, re-checks containment after
creating directories, and refuses to write through a symlink.
`generate_project(..., output_name=...)` gives multi-tenant callers an
isolated directory; without it the directory is the business-name slug
(two projects with the same business name share one directory).

**Self-healer** (`POST /heal-project`): `project_dir` must match
`PROJECT_SLUG_RE` and is resolved with `safe_join()` under
`WORKSPACE_ROOT`; each fix is written through `contained_path()` with the
same symlink refusal.

Regression tests (`tests/test_generator_containment.py`) check the
filesystem afterwards — including real symlink/junction escape attempts.

Remaining limits: a symlink swapped in concurrently between the check and
the write (a TOCTOU race) is not fully prevented; and generated code is
**not executed or sandboxed** by this service — that is the future
Assembly Sandbox's job.

## 8. Running the API and the Boom worker

```bash
python api.py                         # API
python -m src.boom.workers.worker     # Boom worker (separate process; run one or more)
```

Boom runs are created with `POST /platform/projects/{id}/runs` and
executed by workers; progress streams from
`GET /platform/projects/{id}/runs/{run_id}/events` (SSE; resume with
`?after=<seq>` or `Last-Event-ID`). Worker tuning:
`BOOM_WORKER_POLL_INTERVAL_SECONDS`, `BOOM_WORKER_STALE_LOCK_SECONDS`;
`LLM_REQUEST_TIMEOUT_SECONDS` bounds every LLM call.

`ENVIRONMENT=production` disables `--reload`. `GET /health` is public and
reports only what it actually checks: whether an LLM API key is configured
(no provider call) and whether the platform database answers `SELECT 1`
(`not_configured` / `ok` / `error`). Its `status` is `degraded` when the key
is missing or a configured database is unreachable.

## 9. Running tests

```bash
pytest                      # SQLite, no network LLM calls
```

- The suite never inherits a real `DATABASE_URL`, `GEMINI_API_KEY`,
  `WORKSPACE_ROOT` or `ENVIRONMENT` from your shell or `.env`
  (`tests/conftest.py` forces test values). LLM calls use a fake client.
- The platform `db` fixture **drops and recreates all tables** for every
  test. To run the whole suite on PostgreSQL, point it at a **disposable**
  database — never a real one:

  ```bash
  BUILDSPHERE_TEST_DATABASE_URL=postgresql+psycopg2://postgres:postgres@localhost:5432/bs_suite \
  TEST_DATABASE_URL=postgresql+psycopg2://postgres:postgres@localhost:5432/bs_integration \
  pytest -rs
  ```

  `TEST_DATABASE_URL` enables `tests/platform/test_postgres_integration.py`
  and the PostgreSQL leg of `test_migrated_schema.py`; without it those are
  skipped (and say so).
- `tests/test_prisma_cli_validation.py` downloads `prisma@5` via `npx` (free,
  needs network and Node); it is skipped when `npx` is unavailable.
- `tests/test_parser.py`, if present locally, is a manual script that makes
  **live, billed Gemini calls at import time**. It is excluded via
  `pyproject.toml` (`--ignore`) and must not be run casually.
- CI (`.github/workflows/ci.yml`) runs the Alembic round trip and the full
  suite on PostgreSQL 16, then the suite on SQLite, for every pull request.

## 10. Docker

```bash
docker build -t buildsphere .
docker run --rm -p 8000:8000 --env-file .env buildsphere
```

The image runs as a non-root user with `ENVIRONMENT=production`, so the
`X-User-Id` stub is refused unless `ALLOW_DEV_IDENTITY_HEADER=true` is set.
Verified: the image builds and serves `/`, `/health`, and the platform API
against a migrated PostgreSQL 16 database. There is no docker-compose file
yet; the same image can run a worker with
`docker run ... buildsphere python -m src.boom.workers.worker`.

## 11. Current status (implemented / partial / stub / missing)

| Area | Status |
|---|---|
| Platform models, migrations, services, API | Implemented; verified on SQLite and PostgreSQL 16 |
| Org/project access checks, admin-role enforcement | Implemented |
| Audit logging | Implemented (forbidden-key guard on top-level metadata keys only) |
| Plugin registry | Implemented (seeded from `PLUGIN_BLUEPRINTS`) |
| Intent parsing / Figma tag classification / advisor | Implemented against a single provider (Gemini, `google-generativeai`, which has reached end of support) |
| Code generator | Template-based scaffolding; paths contained (Section 7a) |
| Self-healer | Prototype: five hard-coded file-restore patterns over a simulated build (existence checks, not a real build) |
| `X-User-Id` identity | **Stub** — not authentication |
| Boom Engine | Implemented linear pipeline: run/stage state machine, DB queue, workers with renewed and fenced leases, bounded retries, crash recovery bounded by `max_attempts`, idempotent creation, cooperative cancellation, persisted events with resumable SSE, per-run output directories. Verified on SQLite and PostgreSQL 16 with stubbed AI stages |
| Boom validate stage | **Stub** — no build or sandbox |
| Boom planning | Fixed four-stage sequence; plugin dependency/incompatibility checks exist but the registry never populates them |
| Jobs | Boom runs are mirrored as jobs; `POST .../jobs` still accepts any type, and such jobs are never processed |
| Credentials | **Schema only** — no service, API, encryption or vault. The unique constraint includes nullable `project_id`, so PostgreSQL accepts duplicate org-wide rows (verified); to be fixed with the vault |
| Real authentication, member management, secrets vault | Missing |
| Rate limiting, request-size limits | Missing |
| Agent runtime, sandbox, quality, recovery, delivery | Missing — see `docs/ROADMAP.md` |
