# BuildSphere

**BuildSphere is an AI-powered software engineering and delivery platform** (formerly *LaunchPad AI*). Its long-term goal is to understand, plan, build, validate, repair and deliver software through controlled, observable engineering workflows. It is not meant to be another prompt-to-code generator.

> **Status: foundation + BuildSphere Intelligence.** Phases 0–2 of the [roadmap](docs/roadmap/ROADMAP.md) are complete; Phase 3 onward has not started. BuildSphere is **not production-ready**: there is no real end-user authentication and no secrets vault yet (see [Security](docs/security/SECURITY_OVERVIEW.md)).

## What it does today

| Capability | Status |
|---|---|
| **BuildSphere Intelligence:** idea → requirements → clarifications → SRS → feasibility → technology stack → architecture → validated project specification for Boom | ✅ Implemented ([architecture](docs/architecture/intelligence-architecture.md), [API](docs/api/intelligence-api.md)) |
| **Platform:** users, organizations, roles, projects, plugin registry, jobs, audit log | ✅ Implemented (identity is a development stub) |
| **Boom Engine:** durable runs/stages/events, DB queue, workers with leases, retries, cancellation, resumable SSE | ✅ Linear pipeline ([design](docs/architecture/boom-engine.md)); the validate stage is a stub; planning from specifications is Phase 3 |
| Original AI endpoints: intent parsing, Figma tag classification, template code generation, self-healer, advisor | ✅ Available (prototype quality; generated code is never executed) |
| Project Intelligence, Agent Runtime, Assembly Sandbox, Quality Guardian, Recovery Engine, Delivery Platform | ⏳ Not started |
| Frontend / UI | ⏳ None. BuildSphere is API-only today |

Architecture overview: [`docs/architecture/overview.md`](docs/architecture/overview.md).

## Technology stack

Python 3.12 · FastAPI · Pydantic 2 · SQLAlchemy 2 + Alembic · PostgreSQL 16 · Google Gemini via `google-genai` (behind a provider-independent interface) · pytest · ruff · mypy · Docker / docker-compose · GitHub Actions. Details: [`docs/architecture/technology-stack.md`](docs/architecture/technology-stack.md).

## Quick start (Docker)

Prerequisite: Docker with Compose.

```bash
cp .env.example .env          # set API_KEY; set GEMINI_API_KEY to use AI features
docker compose up --build     # PostgreSQL + migrations + API + Boom worker
curl http://localhost:8000/health
```

> Compose reads `.env` automatically. If `GEMINI_API_KEY` is set there, AI endpoints make **real, billed** provider calls.

## Local development

Prerequisites: Python 3.12; PostgreSQL 16 (or use the compose `postgres` service).

```bash
python -m venv .venv312 && .venv312/Scripts/activate     # macOS/Linux: source .venv312/bin/activate
pip install -e ".[dev]"
cp .env.example .env                                     # DATABASE_URL, API_KEY, GEMINI_API_KEY, ...
alembic upgrade head                                     # create/upgrade the schema
python -m src.platform.seed                              # optional: seed the plugin registry
python api.py                                            # API on http://localhost:8000 (OpenAPI: /docs)
python -m src.boom.workers.worker                        # Boom worker (separate terminal)
```

### Configuration

All settings come from the environment (`src/config.py`); `.env.example` lists them with safe placeholders. The most important:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Platform database (`postgresql+psycopg2://...`) |
| `API_KEY` | Service key required on every non-public endpoint (`X-API-Key`) |
| `ENVIRONMENT` | `development` or `production` |
| `ALLOW_DEV_IDENTITY_HEADER` | Honor the `X-User-Id` development stub; defaults to `false` in production |
| `GEMINI_API_KEY`, `GEMINI_MODEL`, `LLM_PROVIDER` | LLM provider (only `gemini` has an adapter) |
| `LLM_REQUEST_TIMEOUT_SECONDS`, `LLM_MAX_ATTEMPTS` | Provider timeout and bounded retries |
| `INTELLIGENCE_MAX_GENERATIONS_PER_HOUR` | Per-project AI generation budget |
| `WORKSPACE_ROOT` | Where generated projects are written (contained) |

### Migrations

```bash
alembic upgrade head      # apply
alembic downgrade -1      # roll back one revision
alembic check             # verify models and migrations agree
```

History: `e90bd74c3729` platform → `c4f2a8d91b3e` Boom → `5b8e1d2f9a40` Boom fix → `7c3d9e4a1f20` Intelligence.

### Using the API

Every request needs `X-API-Key`. Platform and Intelligence requests also need `X-User-Id`, a **development identity stub**, not authentication:

```bash
curl -X POST localhost:8000/platform/users -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
     -d '{"email":"you@example.com","name":"You"}'
# create an organization and a project under /platform/..., then use Intelligence:
curl -X PUT localhost:8000/v1/projects/$PROJECT_ID/intelligence/idea \
     -H "X-API-Key: $API_KEY" -H "X-User-Id: $USER_ID" -H "Content-Type: application/json" \
     -d '{"title":"FitSlot","description":"Gym members book classes and pay monthly online."}'
```

The full Intelligence workflow is in [`docs/api/intelligence-api.md`](docs/api/intelligence-api.md).

## Testing

```bash
pytest -q -rs     # full suite on SQLite; no LLM key or database server needed
```

- LLM calls use deterministic doubles, and the suite forces a fake key. It also never inherits a real `DATABASE_URL` or workspace.
- PostgreSQL: set `BUILDSPHERE_TEST_DATABASE_URL` (full suite) and `TEST_DATABASE_URL` (integration and migrated-schema tests) to **disposable** databases. The fixtures drop all tables.
- Quality gates (`ruff`, strict profile, formatter, `mypy`) and the PostgreSQL commands are in [`CONTRIBUTING.md`](CONTRIBUTING.md).
- A local `tests/test_parser.py`, if present, makes **live, billed** Gemini calls at import time. It is excluded from collection; don't run it casually.

Latest results: [`docs/roadmap/PHASE_STATUS.md`](docs/roadmap/PHASE_STATUS.md).

## Documentation

| Topic | Location |
|---|---|
| Architecture (overview, system design, data flow, stack, Intelligence, Boom) | [`docs/architecture/`](docs/architecture/) |
| API | [`docs/api/intelligence-api.md`](docs/api/intelligence-api.md), OpenAPI at `/docs` |
| Decisions | [`docs/decisions/`](docs/decisions/) |
| Security | [`docs/security/SECURITY_OVERVIEW.md`](docs/security/SECURITY_OVERVIEW.md) |
| Roadmap and status | [`docs/roadmap/`](docs/roadmap/), [`docs/phases/`](docs/phases/) |
| Published contracts | [`packages/contracts/`](packages/contracts/) |

## Roadmap

| Phase | Name | Status |
|---|---|---|
| 0 | Repository Audit | ✅ |
| 1 | Platform Foundation, Security Hardening, initial Boom integration | ✅ (deferred: real auth, credentials vault, member management) |
| 2 | BuildSphere Intelligence | ✅ |
| 3–12 | Boom orchestration, Agent Runtime, Project Intelligence, Assembly Sandbox, Quality Guardian, Recovery Engine, Delivery Platform, UX, E2E integration, production hardening | Not started |

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md). Development happens directly on `main`, with Conventional Commits, and the full checks run before every push.

No license file has been chosen yet; the repository is private.
