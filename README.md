# BuildSphere

**BuildSphere is an AI-powered software engineering and delivery platform** (formerly *LaunchPad AI*). Its long-term goal is to understand, plan, build, validate, repair and deliver software through controlled, observable engineering workflows. It is not meant to be another prompt-to-code generator.

> **Status: foundation, Intelligence, Boom orchestration, Agent Runtime, Project Intelligence, Assembly Sandbox, Quality Guardian, Recovery Engine, Delivery Platform, the web application, end-to-end integration, production hardening and BuildSphere Bench.** Phases 0–12 of the [roadmap](docs/roadmap/ROADMAP.md) are complete. BuildSphere is **not production-ready**: OIDC authentication, a secret-store adapter and live-provider adapters are implemented and tested, but production identity and secret-store integrations still need configuration. The v2 review separately exercised two explicitly authorized live Gemini requests (see [readiness](docs/phases/PHASE_12_PRODUCTION_READINESS_AUDIT.md) and [Security](docs/security/SECURITY_OVERVIEW.md)).

## BuildSphere 2.0 review branch

The `feature/buildsphere-v2` branch adds the goal-first experience, contextual Copilot, six repository-derived X-Ray views, code/learning workspaces, shared engineering decisions and supported review composition. See the [implementation and limitations report](docs/buildsphere-v2/FINAL_COMPLETION_REPORT.md), [comparison with main](docs/buildsphere-v2/MAIN_COMPARISON.md) and [current progress](docs/buildsphere-v2/DEVELOPMENT_PROGRESS.md). These are separate from the original backend roadmap phases above.

For this Windows checkout, build `web` and run the [local review launcher](scripts/start_buildsphere_v2_review.ps1) from PowerShell 7 on the feature branch. The website is http://127.0.0.1:3022 and API health is http://127.0.0.1:8022/health. See the [startup guide](docs/buildsphere-v2/LOCAL_STARTUP_GUIDE.md) for safe restart commands. The review provider is disabled after two explicitly authorized Gemini checks; saved genuine answers remain available. No deployment or merge is performed.

## What it does today

| Capability | Status |
|---|---|
| **Engineering Brief (Track 1):** idea → requirements → clarifications → SRS → feasibility → technology → architecture → hashed snapshot → **human approval** → deterministic engineering plan, run asynchronously by Boom | ✅ Implemented ([architecture](docs/architecture/intelligence-architecture.md), [Intelligence API](docs/api/intelligence-api.md), [workflows API](docs/api/workflows-api.md)) |
| **Platform:** users, organizations, roles, projects, plugin registry, jobs, audit log | ✅ Implemented (identity is a development stub) |
| **Boom Engine:** generic durable task orchestration: DAG dependencies, task leases with fencing, bounded retries with jitter, deadlines, cooperative cancellation, resume, ordered resumable SSE | ✅ Implemented ([design](docs/architecture/boom-engine.md)) |
| **LLM usage ledger:** every provider attempt reserved and settled; configurable budgets (org/project/member/run/task) | ✅ Implemented ([ADR-008](docs/decisions/ADR-008-llm-usage-ledger.md)) |
| **Artifact registry:** content-addressed, hash-verified, tenant-scoped | ✅ Implemented |
| **Agent Runtime:** versioned agents and tools; tool permissions enforced in code by one central policy; sensitive tool calls wait for **human approval bound to the exact operation and input**; bounded (steps, time, tokens) and metered execution inside Boom tasks | ✅ Implemented ([design](docs/architecture/agent-runtime.md), [API](docs/api/agent-runtime-api.md), [security](docs/security/AGENT_RUNTIME_SECURITY.md)). Agents cannot run code, use the network or modify files |
| **Built-in agents:** Requirements Analyst, Architecture Analyst, Engineering Planner, Repository Analyst, Quality Analyst, Root-Cause Analyst, Repair Planner, Release Analyst (analysis and proposals only; the Quality Analyst explains deterministic results and cannot change them; recovery agents only propose, through read-only tools; the planner's change proposals need approval and never modify the deterministic plan; the Release Analyst is advisory and cannot approve) | ✅ Implemented |
| **Fake-provider integration testing:** deterministic offline LLM provider (`LLM_PROVIDER=fake`, refused in production) used by the test suite and a Docker Compose integration test run in CI | ✅ Implemented ([how to run](docs/architecture/agent-runtime.md#running-tests-with-the-fake-provider)) |
| Original LaunchPad AI endpoints and pipeline | ⛔ Retired in Phase 3; routes return `410` ([ADR-010](docs/decisions/ADR-010-legacy-pipeline-retirement.md)) |
| **Project Intelligence:** import a public GitHub repository (exact commit) or upload an archive; immutable snapshots; inventory, static analysis (Python AST; JS/TS and SQL heuristic), dependencies, API and database maps, architecture reconstruction, static risk indicators, generated docs and the **Project X-Ray** knowledge graph (search and traversal API), all through Boom and without executing repository code | ✅ Implemented ([design](docs/architecture/project-intelligence.md), [API](docs/api/project-intelligence-api.md), [security](docs/security/PROJECT_INTELLIGENCE_SECURITY.md)). Private repositories deferred |
| **Assembly Sandbox:** workspaces copied from snapshots; builds, tests and commands run as argv in isolated containers (gVisor `runsc` required in production; runc `standard` profile for development) with no network, read-only root, dropped capabilities, non-root user and CPU/memory/pids/disk/time limits; every execution approved per exact operation (spec hash) and driven by Boom; outputs collected as hashed artifacts; orphan reconciliation; agent tools `workspace.*` and `sandbox.*` | ✅ Implemented ([design](docs/architecture/assembly-sandbox.md), [API](docs/api/assembly-sandbox-api.md), [security](docs/security/ASSEMBLY_SANDBOX_SECURITY.md)). Disabled unless configured; network allowlists and previews deferred |
| **Quality Guardian:** evidence-driven verification of a frozen snapshot or workspace revision with versioned profiles (quick, standard, comprehensive); build, tests (pytest/unittest), lint, formatting, type checking and Alembic migrations run as Assembly Sandbox jobs approved per plan hash; static secret detection (redacted), static security indicators, dependency vulnerabilities from an offline advisory bundle, API contract, migration graph, architecture policy and accessibility checks; deterministic gate where missing evidence never passes; audited waivers; JSON/Markdown reports; read-only Quality Analyst agent | ✅ Implemented ([design](docs/architecture/quality-guardian.md), [API](docs/api/quality-guardian-api.md), [security](docs/security/QUALITY_GUARDIAN_SECURITY.md)). Execution checks for Python only; other ecosystems reported as not supported |
| **Recovery Engine:** recovery cases from Quality Guardian findings (or manual reports) on an immutable baseline; deterministic failure classification (environment failures never get a source patch); diagnosis that separates verified observations from AI hypotheses; minimal structured patches bound to content hashes; deterministic risk (PROHIBITED never approvable, HIGH needs acknowledgement); exact owner/admin approval of the proposal hash; application in the Assembly Sandbox as a new revision; independent Quality Guardian verification with line-mapped regression comparison; rollback that preserves history | ✅ Implemented ([design](docs/architecture/recovery-engine.md), [API](docs/api/recovery-engine-api.md), [security](docs/security/RECOVERY_ENGINE_SECURITY.md)). Every repair needs a human approval; verified repairs are delivered through the Delivery Platform |
| **Delivery Platform:** delivery cases bound to a Quality Guardian gate on the exact revision (and a VERIFIED recovery case for repairs); deterministic eligibility (failing gates block delivery; audited admin waivers only under policy); hash-bound change sets with diffs, conflict, stale-target, path, symlink, binary, secret and deletion checks; approved commits on dedicated branches, verified object by object, never force-pushed; GitHub adapter and deterministic fake providers; releases; Python source-archive builds in the Assembly Sandbox with verified provenance; environments and deployments (fake provider only; production needs an approved release and an explicit plan approval); SSRF-guarded health checks; verified rollback; fail-closed credential boundary | ✅ Implemented ([design](docs/architecture/delivery-platform.md), [API](docs/api/delivery-platform-api.md), [security](docs/security/DELIVERY_PLATFORM_SECURITY.md)). No live deployment provider and no secrets vault: live repository writes and secret-using deployments are unavailable in production |
| **Web application (User Experience Platform):** Next.js frontend in `web/` for every system above (dashboard, projects, Intelligence, Project Intelligence, Project X-Ray, workflows, agents, sandbox, quality, recovery, delivery, releases, deployments, approvals, activity, settings); real data only; exact-hash approvals with confirmation; fake providers labelled; API key held server-side behind an allow-listed proxy | ✅ Implemented ([architecture](docs/architecture/user-experience-platform.md), [frontend docs](docs/frontend/)). Development identity only: no authentication provider is selected |

**Not operationally verified (do not assume otherwise):** no production OIDC issuer is configured (the relying-party protocol is implemented and tested); `X-User-Id` remains an **unverified development identity stub**. The Vault KV v2 secret-store adapter is implemented but no Vault is configured, so secret-using operations fail closed. No live deployment provider exists (only the deterministic fake provider); private repository import, sandbox network access and preview servers are deferred; project code only runs inside the Assembly Sandbox; every repair and delivery needs exact human approval. The sandbox has not been independently security-assessed. BuildSphere is **not production-ready**.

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
python -m src.workflows.worker                           # Boom worker (separate terminal)
```

### Configuration

All settings come from the environment (`src/config.py`); `.env.example` lists them with safe placeholders. The most important:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Platform database (`postgresql+psycopg2://...`) |
| `API_KEY` | Service key required on every non-public endpoint (`X-API-Key`) |
| `ENVIRONMENT` | `development` or `production` |
| `AUTH_MODE` | `dev_header` (unverified development stub) or provider-neutral `oidc`; production refuses the dev stub ([ADR-019](docs/decisions/ADR-019-production-authentication.md)) |
| `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_REDIRECT_URI` | Required OIDC provider registration values; optional client secret and scopes are also supported |
| `ALLOW_DEV_IDENTITY_HEADER` | Development only; production refuses the unverified `X-User-Id` identity |
| `SECRET_PROVIDER`, `VAULT_ADDR`, `VAULT_TOKEN` | Optional managed secrets using Vault KV v2; without Vault, secret operations fail closed ([ADR-020](docs/decisions/ADR-020-secret-provider.md)) |
| `GEMINI_API_KEY`, `GEMINI_MODEL`, `LLM_PROVIDER` | LLM provider (only `gemini` has an adapter) |
| `LLM_REQUEST_TIMEOUT_SECONDS`, `LLM_MAX_ATTEMPTS` | Provider timeout and bounded retries |
| `LLM_BUDGET_POLICY` | `enforce` (default; required in production): generation needs an organization budget (`PUT /platform/organizations/{id}/budgets`). `unrestricted`: development only |
| `LLM_PRICING`, `LLM_TASK_MAX_TOKENS`, `LLM_RUN_MAX_TOKENS` | Optional model pricing (needed for cost budgets) and per-task/run token caps |
| `MAX_REQUEST_BYTES` | Request body limit (default 1 MiB) |
| `AGENT_APPROVAL_TTL_SECONDS` | How long an agent tool-approval request stays decidable (default 86400) |
| `PI_MAX_*`, `PI_GITHUB_STRATEGY`, `PI_GITHUB_MAX_REQUESTS` | Project Intelligence limits (files, sizes, archives, graph, traversal depth, reports) and GitHub import strategy |
| `SANDBOX_BACKEND`, `SANDBOX_ISOLATION`, `SANDBOX_OCI_RUNTIME`, `SANDBOX_IMAGES`, `SANDBOX_MAX_*`, `SANDBOX_WORKSPACE_TTL_HOURS`, `SANDBOX_TMP_MIB` | Assembly Sandbox: `disabled` (default) / `fake` (refused in production) / `docker`; `hardened` (gVisor, required in production) or `standard`; digest-pinned images; concurrency, log, artifact and TTL limits ([`.env.example`](.env.example)) |
| `QUALITY_BASE_IMAGE`, `QUALITY_TOOL_IMAGE`, `QUALITY_ADVISORY_DB`, `QUALITY_MAX_FINDINGS` | Quality Guardian: names (from `SANDBOX_IMAGES`) of the base and curated tool images (built from [`docker/quality-tools`](docker/quality-tools/Dockerfile), pinned by digest); offline OSV-format advisory bundle (empty: dependency scans are incomplete); findings cap |
| `LLM_PROVIDER=fake`, `FAKE_LLM_SCRIPT` | Deterministic offline provider for development/tests; refused in production |
| `WORKSPACE_ROOT` | Where generated projects are written (contained) |

### Migrations

```bash
alembic upgrade head      # apply
alembic downgrade -1      # roll back one revision
alembic check             # verify models and migrations agree
```

History (linear; head `f3a4b5c6d7e8`):

| Revision | Parent | Phase | Purpose |
|---|---|---|---|
| `e90bd74c3729` | — | 1 | Platform schema |
| `c4f2a8d91b3e` | `e90bd74c3729` | 1 | Legacy Boom runs/stages/events (now read-only history) |
| `5b8e1d2f9a40` | `c4f2a8d91b3e` | 1 | Boom fix (drop `boom_events.updated_at`) |
| `7c3d9e4a1f20` | `5b8e1d2f9a40` | 2 | BuildSphere Intelligence |
| `9b2e5d7c3a10` | `7c3d9e4a1f20` | 3 | Intelligence trust and specification approvals |
| `b3c4d5e6f7a8` | `9b2e5d7c3a10` | 3 | Boom task engine |
| `c4d5e6f7a8b9` | `b3c4d5e6f7a8` | 3 | LLM usage ledger and budgets |
| `d5e6f7a8b9c0` | `c4d5e6f7a8b9` | 3 | Artifact registry |
| `e6f7a8b9c0d1` | `d5e6f7a8b9c0` | 4 | Agent Runtime (executions, actions, approvals) |
| `f7a8b9c0d1e2` | `e6f7a8b9c0d1` | 5 | Project Intelligence (snapshots, inventory, analyses, graph, findings) |
| `a8b9c0d1e2f3` | `f7a8b9c0d1e2` | 6 | Assembly Sandbox (workspaces, workspace files, jobs, concurrency slots) |
| `b9c0d1e2f3a4` | `a8b9c0d1e2f3` | 7 | Quality Guardian (runs, checks, findings, finding states, evidence, gate decisions, reports, policies) |
| `c0d1e2f3a4b5` | `b9c0d1e2f3a4` | 8 | Recovery Engine (cases, events, proposals, approvals, attempts, links, reports, policies; quality plan-approval delegation columns) |
| `d1e2f3a4b5c6` | `c0d1e2f3a4b5` | 9 | Delivery Platform (repositories, cases, events, approvals, releases, targets, environments, secret references, deployments, links, reports, policies; no secret values) |
| `e2f3a4b5c6d7` | `d1e2f3a4b5c6` | 12 | Production hardening (OIDC identities, login states, sessions, rate-limit windows, secret metadata and versions, worker heartbeats; hashes and references only) |
| `f3a4b5c6d7e8` | `e2f3a4b5c6d7` | 12 | BuildSphere Bench (suites, tasks, pinned runs, insert-only results) |

### Using the API

Every request needs `X-API-Key`. Platform, Intelligence and workflow requests also need `X-User-Id`, an **unverified development identity stub**, not authentication (ADR-012):

```bash
curl -X POST localhost:8000/platform/users -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
     -d '{"email":"you@example.com","name":"You"}'
# create an organization and a project under /platform/..., then use Intelligence:
curl -X PUT localhost:8000/v1/projects/$PROJECT_ID/intelligence/idea \
     -H "X-API-Key: $API_KEY" -H "X-User-Id: $USER_ID" -H "Content-Type: application/json" \
     -d '{"title":"FitSlot","description":"Gym members book classes and pay monthly online."}'
```

Then, with a worker running (`python -m src.workflows.worker` or the compose `worker` service) and an organization
budget configured (required unless `LLM_BUDGET_POLICY=unrestricted` in development):

```bash
curl -X PUT localhost:8000/platform/organizations/$ORG_ID/budgets -H "X-API-Key: $API_KEY" -H "X-User-Id: $USER_ID" \
     -H "Content-Type: application/json" -d '{"scope_type":"organization","period":"month","limit_tokens":2000000}'
curl -X POST localhost:8000/v1/projects/$PROJECT_ID/intelligence/brief-runs -H "X-API-Key: $API_KEY" -H "X-User-Id: $USER_ID"
```

The full flow (clarifications, approval, planning) is in [`docs/api/intelligence-api.md`](docs/api/intelligence-api.md) and [`docs/api/workflows-api.md`](docs/api/workflows-api.md).

## Web application

The frontend lives in `web/` (Next.js 16, TypeScript strict, Tailwind 4). See the [development guide](docs/frontend/DEVELOPMENT_GUIDE.md):

```bash
cd web && cp .env.example .env.local   # set BUILDSPHERE_API_URL and BUILDSPHERE_API_KEY (server-side only)
npm ci && npm run dev                   # http://localhost:3000
npm run lint && npm run typecheck && npm test && npm run build && npm run e2e
```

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
| Architecture | [`overview`](docs/architecture/overview.md), [`Boom Engine`](docs/architecture/boom-engine.md), [`Agent Runtime`](docs/architecture/agent-runtime.md), [`Project Intelligence`](docs/architecture/project-intelligence.md), [`Assembly Sandbox`](docs/architecture/assembly-sandbox.md), [`Quality Guardian`](docs/architecture/quality-guardian.md), [`Recovery Engine`](docs/architecture/recovery-engine.md), [`Delivery Platform`](docs/architecture/delivery-platform.md), [`Intelligence`](docs/architecture/intelligence-architecture.md), [`end-to-end integration`](docs/architecture/END_TO_END_INTEGRATION.md), [`production security`](docs/architecture/PRODUCTION_SECURITY_ARCHITECTURE.md), [`BuildSphere Bench`](docs/architecture/BUILDSPHERE_BENCH.md), [all](docs/architecture/) |
| API | [`Intelligence`](docs/api/intelligence-api.md), [`workflows, runs, usage, artifacts`](docs/api/workflows-api.md), [`Agent Runtime`](docs/api/agent-runtime-api.md), [`Project Intelligence`](docs/api/project-intelligence-api.md), [`Assembly Sandbox`](docs/api/assembly-sandbox-api.md), [`Quality Guardian`](docs/api/quality-guardian-api.md), [`Recovery Engine`](docs/api/recovery-engine-api.md), [`Delivery Platform`](docs/api/delivery-platform-api.md), OpenAPI at `/docs` |
| Decisions | [`docs/decisions/`](docs/decisions/) (ADR-001 to ADR-017) |
| Security | [`SECURITY_OVERVIEW.md`](docs/security/SECURITY_OVERVIEW.md), [`AGENT_RUNTIME_SECURITY.md`](docs/security/AGENT_RUNTIME_SECURITY.md), [`PROJECT_INTELLIGENCE_SECURITY.md`](docs/security/PROJECT_INTELLIGENCE_SECURITY.md), [`ASSEMBLY_SANDBOX_SECURITY.md`](docs/security/ASSEMBLY_SANDBOX_SECURITY.md), [`QUALITY_GUARDIAN_SECURITY.md`](docs/security/QUALITY_GUARDIAN_SECURITY.md), [`RECOVERY_ENGINE_SECURITY.md`](docs/security/RECOVERY_ENGINE_SECURITY.md), [`DELIVERY_PLATFORM_SECURITY.md`](docs/security/DELIVERY_PLATFORM_SECURITY.md) |
| Phase acceptance evidence | [`Phase 3`](docs/phases/PHASE_3_BOOM_ENGINE_ORCHESTRATION.md), [`Phase 4`](docs/phases/PHASE_4_AGENT_RUNTIME.md), [`Phase 5`](docs/phases/PHASE_5_PROJECT_INTELLIGENCE.md), [`Phase 6`](docs/phases/PHASE_6_ASSEMBLY_SANDBOX.md), [`Phase 7`](docs/phases/PHASE_7_QUALITY_GUARDIAN.md), [`Phase 8`](docs/phases/PHASE_8_RECOVERY_ENGINE.md), [`Phase 9`](docs/phases/PHASE_9_DELIVERY_PLATFORM.md), [`Phase 10`](docs/phases/PHASE_10_USER_EXPERIENCE_PLATFORM.md), [`Phase 11`](docs/phases/PHASE_11_END_TO_END_INTEGRATION.md), [`Phase 12`](docs/phases/PHASE_12_PRODUCTION_HARDENING_AND_BENCH.md), [all phases](docs/phases/) |
| Testing | [`INTEGRATION_TEST_STRATEGY.md`](docs/testing/INTEGRATION_TEST_STRATEGY.md) (layers, determinism, failure-scenario coverage), [`BUILDSHERE_BENCH_EVALUATION.md`](docs/testing/BUILDSHERE_BENCH_EVALUATION.md) (Bench metrics and results) |
| Operations | [`BACKUP_AND_DISASTER_RECOVERY.md`](docs/operations/BACKUP_AND_DISASTER_RECOVERY.md), [`OBSERVABILITY_AND_RUNBOOKS.md`](docs/operations/OBSERVABILITY_AND_RUNBOOKS.md) (health, logs, metrics, runbooks, measured performance) |
| Roadmap and status | [`ROADMAP.md`](docs/roadmap/ROADMAP.md) (plan), [`PHASE_STATUS.md`](docs/roadmap/PHASE_STATUS.md) (detailed, evidence-backed status) |
| Published contracts | [`packages/contracts/`](packages/contracts/) |

## Roadmap

Summary; the detailed, evidence-backed status (including all deferred items) is [`docs/roadmap/PHASE_STATUS.md`](docs/roadmap/PHASE_STATUS.md).

| Phase | Name | Status |
|---|---|---|
| 0 | Repository Audit | ✅ Complete |
| 1 | Platform Foundation, Security Hardening and initial Boom integration | ✅ Complete, with deferred items (real auth, credentials vault, member management) |
| 2 | BuildSphere Intelligence | ✅ Complete |
| 3 | Boom Engine Hardening and Orchestration | ✅ Complete, with deferred items ([evidence](docs/phases/PHASE_3_BOOM_ENGINE_ORCHESTRATION.md)) |
| 4 | Agent Runtime | ✅ Complete, with deferred items ([evidence](docs/phases/PHASE_4_AGENT_RUNTIME.md)) |
| 5 | Project Intelligence | ✅ Complete, with deferred items ([evidence](docs/phases/PHASE_5_PROJECT_INTELLIGENCE.md)) |
| 6 | Assembly Sandbox | ✅ Complete, with deferred items ([evidence](docs/phases/PHASE_6_ASSEMBLY_SANDBOX.md)) |
| 7 | Quality Guardian | ✅ Complete, with deferred items ([evidence](docs/phases/PHASE_7_QUALITY_GUARDIAN.md)) |
| 8 | Recovery Engine | ✅ Complete, with deferred items ([evidence](docs/phases/PHASE_8_RECOVERY_ENGINE.md)) |
| 9 | Delivery Platform | ✅ Complete, with deferred items ([evidence](docs/phases/PHASE_9_DELIVERY_PLATFORM.md)) |
| 10 | User Experience Platform | ✅ Complete, with deferred items ([evidence](docs/phases/PHASE_10_USER_EXPERIENCE_PLATFORM.md)) |
| 11 | End-to-End Integration | ✅ Complete, with deferred items ([evidence](docs/phases/PHASE_11_END_TO_END_INTEGRATION.md)) |
| 12 | Production Hardening and BuildSphere Bench | ✅ Complete, with external blockers ([evidence](docs/phases/PHASE_12_PRODUCTION_HARDENING_AND_BENCH.md)) |

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md). Development happens directly on `main`, with Conventional Commits, and the full checks run before every push.

No license file has been chosen yet; the repository is private.
