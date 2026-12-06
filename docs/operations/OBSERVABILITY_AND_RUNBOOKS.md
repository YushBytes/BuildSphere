# Observability and runbooks

Implementation: `src/platform/observability.py`, `src/platform/health.py`, `src/platform/readiness.py`. Decision:
ADR-023.

## Health

| Endpoint | Purpose | Checks | Exposes |
|---|---|---|---|
| `GET /health/live` | Liveness (restart if failing) | Nothing external | `{"status": "alive"}` |
| `GET /health/ready` | Readiness (route traffic only when 200) | Database round trip, schema at the migration head, OIDC configured (oidc mode) | State words only (`ok`, `behind`, `error`, `not_configured`). Never URLs, versions or settings |
| `GET /health` | Backwards-compatible summary | LLM key present, database | Booleans and states |
| `GET /platform/readiness` | Production readiness (owners and admins) | 21 configuration and evidence checks | Evidence strings without values |

The container `HEALTHCHECK` uses `/health/live`. Orchestrators should use `/health/ready` for traffic.

## Logs

- `LOG_FORMAT=json` writes one JSON object per line: `ts`, `level`, `logger`, `message`, plus correlation fields.
- Correlation fields: `request_id` (from a safe inbound `X-Request-Id`, or generated; echoed in the response),
  `user_id`, `run_id`, `task_id` (bound for every Boom task), `bench_run_id`, and others when bound
  (`execution_id`, `job_id`, `quality_run_id`, `recovery_case_id`, `delivery_case_id`, `release_id`,
  `deployment_id`, `artifact_id`, `approval_id`, `organization_id`, `project_id`).
- Access log: `METHOD route-template status duration`. Never the concrete path's query, bodies or headers.
- Never logged: passwords, tokens (session, API, provider), secret values, private keys, prompts or source code.
  Exceptions are logged by type in JSON mode; provider error bodies are not propagated.

## Metrics (`GET /metrics`, Prometheus text format)

Protected by `Authorization: Bearer $METRICS_TOKEN` or the service API key. Labels are bounded: HTTP method, route
**template**, status class, and domain states and outcomes. Never ids or user-controlled strings.

| Metric | Type | Meaning |
|---|---|---|
| `buildsphere_http_requests_total{method,route,status}` | counter (per process) | Request volume and error rate |
| `buildsphere_http_request_duration_seconds{method,route}` | histogram (per process) | API latency |
| `buildsphere_rate_limited_total{kind}` | counter (per process) | Throttled requests by limit kind |
| `buildsphere_queue_depth` | gauge (database) | Tasks ready or waiting for retry |
| `buildsphere_workflow_runs{status}`, `buildsphere_tasks{status}` | gauge | Workflow states |
| `buildsphere_task_attempts_total` | gauge | Total attempts (retries) |
| `buildsphere_sandbox_jobs{status}` | gauge | Sandbox capacity and failures |
| `buildsphere_quality_runs{gate_outcome}` | gauge | Quality outcomes |
| `buildsphere_recovery_cases{state}` | gauge | Recovery outcomes |
| `buildsphere_delivery_cases{state}`, `buildsphere_deployments{state}` | gauge | Delivery and deployment outcomes |
| `buildsphere_llm_attempts{outcome}`, `buildsphere_llm_tokens_total{direction}` | gauge | LLM usage, failures, budget exhaustion (outcome `failed` with category in the ledger) |
| `buildsphere_metrics_domain_up` | gauge | 0 if domain metrics could not be read |

Scrape every API process: request series are per process; domain gauges are the same from every process.

## Runbooks

### API returns 503 `rate_limiter_unavailable`
The limiter's database is unreachable, and requests are refused on purpose (fail closed). Check `/health/ready`
(database). Restore database connectivity; do not disable rate limiting in production (startup refuses it).

### Many 429 responses
Check `buildsphere_rate_limited_total{kind}`:
- `ip`: one client is looping, or a proxy hides client addresses. If behind a trusted proxy, set
  `RATE_LIMIT_TRUST_FORWARDED=true`.
- `user` or `write`: an automation is misbehaving.
- `org`: raise `RATE_LIMIT_ORG_PER_MINUTE` deliberately.

### Queue depth grows, runs stay queued
1. Readiness `ops.workers`: are heartbeats recent?
2. Start or scale workers (`python -m src.workflows.worker`).
3. Check worker logs for `Worker iteration failed`.
4. Leases expire and are recovered automatically (Phase 3).

### Sandbox jobs fail with `RUNTIME_UNAVAILABLE`
The worker host lacks Docker or runsc. Run the preflight on the sandbox host; never switch production to
`standard` (startup refuses). Reconcile: `POST /v1/projects/{id}/sandbox/reconcile`.

### LLM calls denied (`NO_BUDGET_CONFIGURED`, budget exhausted)
Check `GET /platform/organizations/{id}/usage` and the budgets. Pending reservations older than
`USAGE_RESERVATION_STALE_SECONDS` are settled by housekeeping, or now with `python scripts/ops.py reconcile-usage`.

### Users cannot sign in
1. `/health/ready` reports `authentication`.
2. `GET /auth/config` shows `oidc_configured`.
3. API logs show `OIDC login rejected: <code>` (codes only).
   - `issuer_mismatch`: the discovery document's issuer differs from `OIDC_ISSUER`.
   - `audience_mismatch`: wrong `OIDC_CLIENT_ID`.
   - `unknown_signing_key`: key rotation at the provider; refreshed automatically within a minute.
   - `token_expired`: clock skew beyond `OIDC_CLOCK_SKEW_SECONDS`.
   - `identity_not_linked`: link the identity with `scripts/ops.py link-identity`, or enable auto-provisioning.

### Suspected credential compromise
Revoke the user's sessions (`scripts/ops.py revoke-sessions`). Rotate or revoke affected secrets
(`/v1/projects/{id}/secrets/{sid}/rotate|revoke`). Rotate `API_KEY` and `METRICS_TOKEN`. Review audit logs (`auth.*`,
`secret.accessed`).

### A deployment or release fails `ARTIFACT_INTEGRITY_FAILED`
The stored artifact no longer matches its hash. Nothing was deployed. Restore the blob from a backup (see
BACKUP_AND_DISASTER_RECOVERY.md) or rebuild the release.

### After a restore or crash
Run the domain reconcile endpoints and `scripts/ops.py reconcile-usage`. Check readiness.

## Performance and concurrency (measured)

`scripts/perf_smoke.py` runs the real API in process with one ASGI client per thread, and real Boom worker threads,
against a disposable database. It measures; it asserts nothing about speed. **These numbers describe the machine
they ran on, not production capacity.** No production-scale target is claimed.

### Local: Windows 11, 12 CPUs, Python 3.12.10, SQLite (`performance/2026-12-06-local-windows-sqlite.json`)

| Workload | Requests | Errors | p50 ms | p95 ms | p99 ms | Throughput |
|---|---|---|---|---|---|---|
| Authenticated reads, 8 threads | 400 | 0 | 42.5 | 91.6 | 177.8 | 157.6 req/s |
| The same with database rate limiting | 400 | 0 | 33.7 | 465.1 | 2473.0 | 48.4 req/s |
| Idea upsert and overview, 4 threads | 100 | 0 (1 expected 409 version conflict) | 29.5 | 40.4 | n/a (< 200 samples) | 139.2 req/s |
| 12 repository imports, 4 workers, end to end | 12 runs | 0 | 4444.7 (run completion) | 4546.1 | n/a | 2.5 runs/s |
| 80 concurrent LLM reservations against a limit of 50 | 80 | 0 | 4.6 | 400.0 | n/a | 50 granted, 30 denied; limit held exactly |

Findings and fixes from these measurements:

- **Concurrent identical imports failed on Windows** (8 of 12 at first): content-addressed blob publishing raced.
  Fixed (`write_content_addressed`) with a regression test; now 12 of 12.
- **The rate limiter's tail latency on SQLite** comes from SQLite's single writer. The limiter was reduced to one
  transaction per request and one `UPDATE … RETURNING` per key. Production requires PostgreSQL (row-level locking);
  CI records the PostgreSQL numbers (`bench-and-performance` artifact, `perf-postgresql.json`).

### CI (GitHub Actions ubuntu-latest, PostgreSQL 16)

Recorded per commit in the `bench-and-performance` artifact. Run 47629772432 (`bde30b4`): Linux, 2 CPUs, Python
3.12.16, PostgreSQL 16 (`performance/2026-12-06-ci-linux-postgresql16.json`):

| Workload | Requests | Errors | p50 ms | p95 ms | p99 ms | Throughput |
|---|---|---|---|---|---|---|
| Authenticated reads, 8 threads | 400 | 0 | 52.3 | 82.1 | 231.1 | 135.7 req/s |
| The same with database rate limiting | 400 | 0 | 92.4 | 209.4 | 292.6 | 75.5 req/s |
| Idea upsert and overview, 4 threads | 100 | 0 (1 expected 409) | 40.5 | 54.4 | n/a | 95.6 req/s |
| 12 repository imports, 4 workers, end to end | 12 runs | 0 | 3366.4 | 3470.0 | n/a | 3.4 runs/s |
| 80 concurrent LLM reservations against a limit of 50 | 80 | 0 | 20.4 | 67.0 | n/a | 50 granted, 30 denied; limit held exactly |

On PostgreSQL the limiter's tail stays bounded: p99 293 ms, against 2.5 s on SQLite. It costs about 40 ms at the
median on this 2-CPU runner. The import workload failed in an earlier CI run (an artifact version race) and was
fixed before this run.

### Not measured in this phase

Event-stream fan-out at scale, sandbox start latency under gVisor at concurrency, frontend page-load timing under
load, database connection exhaustion beyond pool limits. These need a dedicated environment.
