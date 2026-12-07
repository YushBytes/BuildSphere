# BuildSphere current-state audit

Audit date: 2026-12-07. Source revision: `8edef64981c8387ba6cec111826f8ce9636c8696` (`main`, synchronized with `origin/main` at audit start). The repository is a multi-system application, not a greenfield project. Phases 0–12 and their implementation evidence are recorded under `docs/phases/`; this audit checked those claims against source locations, test suites, Docker/Compose configuration, and the current GitHub Actions run.

## Repository shape

| Area | Source of truth | Current state |
|---|---|---|
| API and platform | `api.py`, `src/platform/`, `src/config.py` | FastAPI API, service-key boundary, provider-neutral identity, authorization, tenant-scoped services, readiness and operational controls |
| Persistence | `src/platform/models.py`, system `models.py` files, `migrations/` | SQLAlchemy models and linear Alembic history; migration head `f3a4b5c6d7e8`; CI checks PostgreSQL 16 and SQLite |
| Intelligence and orchestration | `src/intelligence/`, `src/boom/`, `src/workflows/`, `src/llm/` | Structured Intelligence contracts and metered provider abstraction; durable task engine and system workflows |
| Engineering systems | `src/agents/`, `src/project_intel/`, `src/sandbox/`, `src/quality/`, `src/recovery/`, `src/delivery/`, `src/bench/` | Implemented with isolated services, APIs, policies and tests; system-specific limitations below |
| Web application | `web/src/`, `web/e2e/` | Next.js standalone output; server-side API proxy and session boundary; redesigned app shell; captured-fixture and live Compose browser suites |
| Operations | `Dockerfile`, `docker-compose.yml`, `scripts/`, `docs/operations/` | Backend image, local development Compose stack, preflight, backups, metrics, health/readiness, performance and operator documentation. There is no production Compose stack or web Dockerfile in this revision. |
| CI | `.github/workflows/ci.yml` | Seven jobs: quality, unit suites, cross-system integration, Bench/operations, real gVisor sandbox, Docker/Compose/live browser, frontend |

## Core systems

| System | Classification | Evidence checked | Verified boundary / remaining work |
|---|---|---|---|
| Intelligence | IMPLEMENTED, EXTERNAL CONFIGURATION REQUIRED | `src/intelligence/`, `src/llm/`, `src/workflows/intelligence.py`, `tests/intelligence/`, `tests/agents/` | Structured outputs, bounded retries/timeouts, usage reservations and budgets are implemented. Configured-mode AI quality is not established by scripted tests; a real provider/key and representative evaluation are prerequisites. |
| Project Intelligence | PARTIALLY COMPLETED | `src/project_intel/`, `web/src/components/xray/`, `tests/project_intel/`, `tests/integration/` | Public GitHub/archive import, immutable snapshots, static analysis and graph stats/search/traversal exist. Private import is deferred; Python analysis is deeper than JS/TS and SQL heuristics; no repository code is executed. |
| Boom Engine | COMPLETED AND VERIFIED for the tested contract | `src/boom/`, `src/workflows/`, `tests/boom/`, `tests/workflows/`, `tests/integration/` | Durable database-backed tasks, leases/fencing, retry/deadline/cancel/resume, reconciliation and SSE are tested. Scale behavior beyond the measured smoke and deployment-specific worker sizing remain operational work. |
| Agent Runtime | IMPLEMENTED, EXTERNAL CONFIGURATION REQUIRED | `src/agents/`, `src/workflows/agents.py`, `tests/agents/`, `tests/security/` | Tools use central policy, bounded/metred executions and exact-operation approvals. Agents cannot execute project code or access the network. Persistent cross-run memory is deferred; real LLM configuration is external. |
| Assembly Sandbox | PARTIALLY COMPLETED | `src/sandbox/`, `tests/sandbox/`, `tests/quality/test_docker_real.py`, `tests/recovery/test_docker_real.py`, `tests/delivery/test_docker_real.py` | Hardened gVisor path and adversarial probes run in CI; production refuses fake/standard profiles. A dedicated host is not provisioned, an independent escape assessment is absent, and network allowlists/previews are deferred. |
| Quality Guardian | PARTIALLY COMPLETED | `src/quality/`, `src/workflows/quality.py`, `tests/quality/`, CI sandbox-real job | Evidence-bound runs, reports, gate and sandbox jobs exist. Execution tools are Python-focused; an absent advisory bundle correctly yields incomplete vulnerability evidence. Curated image/advisory operations remain environment prerequisites. |
| Recovery Engine | COMPLETED AND VERIFIED for the tested lifecycle | `src/recovery/`, `src/workflows/recovery.py`, `tests/recovery/`, `tests/integration/` | Structured hash-bound proposals, risk policy, human approval, sandbox application, independent Quality verification and history-preserving rollback are covered. Broader patch types remain deferred; no autonomous unapproved writes. |
| Delivery Platform | PARTIALLY COMPLETED | `src/delivery/`, `src/workflows/delivery.py`, `tests/delivery/`, CI sandbox-real and Docker jobs | Release artifacts, provenance, hash-bound approvals and provider contracts exist. GitHub App is recording-transport tested but not live-exercised; no live deployment adapter exists. Fake provider behavior is labelled and is not production delivery. |

## Cross-system conclusions

- The documented canonical integration lifecycle covers idea → approved plan → repository analysis → Quality → Recovery → Delivery → release → fake deployment, with exact-hash decisions and tenant isolation. CI runs it on PostgreSQL and SQLite.
- OIDC protocol, Vault KV v2, GitHub App credentials and provider abstractions exist in source. Their external systems are not configured or live-tested.
- Platform authentication still requires an organization-owned OIDC registration before production use; the development identity is not authentication.
- The local `docker-compose.yml` is a development stack, not a production topology. `web/` is currently built separately and lacks a Dockerfile.
- The documented production readiness view is the operational authority. CI success does not convert external configuration or infrastructure checks into production evidence.
- Git status at audit start: only the preserved untracked `tests/test_parser.py` and `web/AGENTS.md`; neither is part of this change set.

## Evidence sources

Source and tests are cross-referenced in `REMAINING_WORK_MATRIX.md`, the system architecture documents, `docs/security/`, `docs/operations/`, and the job-level report in `CI_FAILURE_ANALYSIS.md`. Claims below distinguish local tests, CI tests, external configuration, and live external verification.
