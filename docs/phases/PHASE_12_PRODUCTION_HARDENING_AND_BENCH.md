# Phase 12: Production hardening, operational readiness and BuildSphere Bench

**Goal:** make BuildSphere more secure, measurable, observable and operationally reliable, and give it a
reproducible way to measure its own engineering performance, without claiming production readiness it does not
have.

Audit: [`PHASE_12_PRODUCTION_READINESS_AUDIT.md`](PHASE_12_PRODUCTION_READINESS_AUDIT.md).

Architecture:
- [`PRODUCTION_SECURITY_ARCHITECTURE.md`](../architecture/PRODUCTION_SECURITY_ARCHITECTURE.md)
- [`BUILDSPHERE_BENCH.md`](../architecture/BUILDSPHERE_BENCH.md)

Operations:
- [`BACKUP_AND_DISASTER_RECOVERY.md`](../operations/BACKUP_AND_DISASTER_RECOVERY.md)
- [`OBSERVABILITY_AND_RUNBOOKS.md`](../operations/OBSERVABILITY_AND_RUNBOOKS.md)

Evaluation: [`BUILDSHERE_BENCH_EVALUATION.md`](../testing/BUILDSHERE_BENCH_EVALUATION.md). API:
[`production-and-bench-api.md`](../api/production-and-bench-api.md). ADR-019 to ADR-024.

## Starting point (verified)

`main` and `origin/main` were at `2093ec1` (Phase 11, CI green on all six jobs). Phase 11 had left:

- no production authentication;
- no secrets management;
- no rate limiting;
- member-level run controls;
- no backups;
- no metrics;
- no way to measure engineering quality.

## Delivered, by status

| Area | Implemented | Tested locally | Tested in CI | Needs external configuration | Exercised against a real external system |
|---|---|---|---|---|---|
| OIDC authentication, sessions, logout, revocation (ADR-019) | ✅ | ✅ 27 backend + 8 web tests | ✅ | Identity provider | ❌ |
| Production startup validation and preflight | ✅ | ✅ | ✅ | — | — |
| Least-privilege cancel and resume | ✅ | ✅ | ✅ | — | — |
| Secret store contract, Vault KV v2 adapter, managed secrets (ADR-020) | ✅ | ✅ | ✅ | Vault | ❌ |
| GitHub App repository credentials (ADR-021) | ✅ | ✅ recording transport | ✅ | GitHub App | ❌ |
| Deployment provider contract suite | ✅ | ✅ fake provider | ✅ | — | ❌ no live adapter |
| Rate limiting (shared database) | ✅ | ✅ | ✅ | — | — |
| Usage reconciliation and organization usage | ✅ | ✅ | ✅ | — | — |
| Observability: request ids, JSON logs, metrics, health split | ✅ | ✅ | ✅ | Scraper and log pipeline | ❌ |
| Backup, restore and verify | ✅ | ✅ SQLite | ✅ PostgreSQL operator round trip | Schedule and off-host storage | ❌ |
| Performance and concurrency smoke | ✅ | ✅ measured | ✅ measured on PostgreSQL | — | — |
| Readiness evaluation (API and page) | ✅ | ✅ | ✅ | — | — |
| BuildSphere Bench (data, evaluators, workflow, API, UI) | ✅ | ✅ 19 tests + smoke + live e2e | ✅ | — | Scripted mode only |
| Docker and CI hardening | ✅ | ✅ | ✅ | — | — |

### Migrations

| Revision | Adds |
|---|---|
| `e2f3a4b5c6d7` | Identities, login states, sessions, rate-limit windows, secret metadata and versions, worker heartbeats |
| `f3a4b5c6d7e8` | Bench suites, tasks, runs, results |

Both are additive. They are verified with upgrade, `alembic check`, downgrade to base and re-upgrade (SQLite locally;
PostgreSQL and SQLite in CI).

### Defects found and fixed during the phase

- **Real-browser and system findings:**
  - The OIDC callback blanked the PKCE verifier before using it (caught by the authentication tests).
  - Concurrent identical blob writes raced on Windows (caught by the performance smoke).
  - The Recovery risk policy allowed repairs that delete role checks (caught by Bench).
  - The configured-mode SRS evaluator referenced a contract class that does not exist (caught by mypy).
- **CI findings, fixed on the way to green:**
  - pg_dump 17 output did not restore into PostgreSQL 16; the tool now matches client tools to the server (`PG_BIN_DIR`) and refuses a newer pg_dump.
  - Parallel identical imports collided on artifact version numbers on PostgreSQL; registration now retries version allocation.
- **Testing hygiene:**
  - Order-dependent tests that needed their own workflow registry.
  - A CI negation that could never fail under `bash -e`.

## Acceptance checklist

| Requirement | Status | Evidence |
|---|---|---|
| Production identity cryptographically verified through the implemented boundary | ✅ implemented and tested; ❌ not operational | `test_oidc_authentication.py` |
| Development identity cannot silently operate in production | ✅ | Startup refusal, no override |
| Session security tested | ✅ | Expiry, idle, revoke, logout, cookie flags (web tests) |
| Role and resource authorization enforced; cancel and resume fixed | ✅ | Role matrix tests |
| No secrets in the browser | ✅ | Bundle scan; live e2e |
| Secret-provider interface; fails closed without a provider; sandbox secret isolation | ✅ | `test_secrets.py`, `test_managed_secrets.py`, sandbox env policy (Bench `sandbox-policy`) |
| Repository and deployment provider contracts; idempotency and failures tested | ✅ | `test_provider_readiness.py` |
| Live integration status documented; no fake provider shown as live | ✅ | Readiness, capabilities, ADR-021 |
| Rate limits and resource budgets enforced; reliable usage accounting | ✅ | `test_production_controls.py` |
| Production configuration validated | ✅ | 18 parametrized cases and the preflight |
| Docker and sandbox hardening verified | ✅ | Pinned base, non-root, liveness probe; gVisor job |
| Backup and restore tested | ✅ | `tests/operations`, CI operator round trip |
| Observability and runbooks documented | ✅ | OBSERVABILITY_AND_RUNBOOKS.md |
| Performance and concurrency measured | ✅ | Measured JSON (local and CI) |
| No unsupported production-readiness claims | ✅ | Readiness never returns `production_ready: true` |
| Versioned suite and curated, versioned dataset | ✅ | core 1.0.0, 31 tasks, 20 categories |
| Deterministic evaluation; immutable or versioned results | ✅ | Evaluators; insert-only results; pinned runs |
| Bounded Bench execution | ✅ | Task, time and token limits; Boom checkpointing |
| Quality, reliability, safety and efficiency metrics | ✅ | Report |
| Baseline comparison and regression detection | ✅ | `test_regressions_and_safety_regressions_are_detected` |
| Bench API secured; Bench frontend; history inspectable | ✅ | API tests; pages; live e2e |
| Provenance preserved; deterministic scoring and reproducibility proven | ✅ | Identical digests (local and CI) |
| CI protections kept; new jobs green on the final SHA | ✅ | [Verification](#verification) |
| `tests/test_parser.py` untouched and not run; `.venv312/` intact | ✅ | Excluded everywhere |

## Verification

| Check | Result |
|---|---|
| Backend, local (SQLite) | 1019 passed / 25 skipped (all opt-in: real runtime, fixture capture, PostgreSQL URL), excluding `tests/integration`; integration 14 passed |
| Security, Bench and operations suites, local | security 79, bench 19, operations 5 (1 PostgreSQL test skipped locally), managed secrets 3, risk policy 6 |
| Lint and types | ruff baseline, strict and format pass; mypy 175 files clean |
| Frontend, local | Vitest 75; ESLint 0; TypeScript strict 0; production build; bundle scan passed (49 assets); live e2e against a real API and worker: 4 passed, plus the Bench test passing on a re-run after a selector fix |
| Bench smoke, local | 2 × (29 passed, 2 failed, 0 errors), identical digest `b91e7e65…` |
| Performance smoke, local | See OBSERVABILITY_AND_RUNBOOKS.md (0 errors; budget limit held) |
| GitHub Actions | Run [47629772432](https://github.com/YushBytes/BuildSphere/actions/runs/47629772432) on `bde30b4`: all seven jobs green. Tests: PostgreSQL 1027 passed / 21 skipped, SQLite 1021 passed / 24 skipped (including the PostgreSQL backup round trip with pg_dump 16.16). Integration 14 passed on PostgreSQL and 14 on SQLite. bench-ops: preflight refused the insecure and accepted the hardened config; Bench smoke 2 × (29 passed, 2 failed, 0 errors) on SQLite and on PostgreSQL, every digest `b91e7e65…`, identical to the local runs; operator backup, restore and verify on PostgreSQL ok; performance smoke 0 errors. gVisor: sandbox 9, quality 3, recovery 2, delivery 2. Docker: six compose smokes PASS; **live browser e2e 5 passed** (including a Bench run on the compose worker). Frontend: Vitest 75, bundle scan passed (49 assets), Playwright 13 passed, npm audit 0. pip-audit clean |

## Not done (external blockers and deferred items)

| Item | State | Needs |
|---|---|---|
| Real identity provider login | Not configured | Provider registration (user-owned account) |
| Secret store | Not configured | Vault deployment and token |
| Live repository writes | Adapter only | GitHub App installation and key |
| Live deployments | No adapter | Platform choice and adapter |
| Configured-mode Bench (AI quality) | Not run | Live LLM calls were not permitted in this phase |
| Production deployment, dedicated gVisor host, off-host backups | Not provisioned | Infrastructure |
| External security assessment | Not done | Independent review |
| Lock file for transitive Python dependencies | Not done | Phase 13 candidate |

**BuildSphere is not production ready.** The readiness view lists the critical blockers.
