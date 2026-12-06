# Phase 12 API: authentication, secrets, readiness, operations and BuildSphere Bench

Every route needs the service `X-API-Key`. User-scoped routes need an identity: `Authorization: Bearer <session>` in
`oidc` mode, or `X-User-Id` in development mode only. Errors are `{"code", "detail"}` and never contain tokens,
secret values or provider responses.

## Authentication (`/auth`; called by the web server)

| Method | Path | Notes |
|---|---|---|
| `GET` | `/auth/config` | `{mode, oidc_configured, auto_provision, session_ttl_seconds, session_idle_seconds}` |
| `POST` | `/auth/oidc/login` | `{binding (32–256 chars), return_to?}` → `{authorization_url}`. `404 oidc_not_enabled` in development mode; `503 identity_provider_unavailable` |
| `POST` | `/auth/oidc/callback` | `{code, state, binding}` → `{session_token, session_id, expires_at, return_to, user}`. `401 login_rejected` (any verification failure), `login_state_already_used`, `login_state_expired`, `login_state_not_bound_to_this_browser`, `invalid_login_state`. `403 identity_not_linked`, `verified_email_required`, `user_disabled` |
| `POST` | `/auth/logout` | Bearer session → `{revoked, end_session_url}` |
| `GET` | `/auth/sessions` | The caller's active sessions (ids and timestamps, never tokens); `current` marks this one |
| `DELETE` | `/auth/sessions/{id}` | Revoke one of the caller's sessions |
| `POST` | `/auth/sessions/revoke-all` | Revoke every session of the caller |

Rate limit: `RATE_LIMIT_AUTH_PER_MINUTE` per client address on `/auth/*`.

## Secrets (owner or admin)

| Method | Path | Notes |
|---|---|---|
| `GET` | `/v1/secrets/provider` | `{provider, production_grade, configured}` |
| `GET` | `/v1/projects/{id}/secrets` | Metadata only: `reference` (`secret:<id>`), name, purpose, provider, version, state, access count, timestamps |
| `POST` | `/v1/projects/{id}/secrets` | `{name (UPPER_SNAKE), purpose: repository\|deployment\|provider\|other, value, environment_id?}` → 201. The value is write-only. `409 secret_exists`, `503 secret_provider_unavailable` |
| `POST` | `/v1/projects/{id}/secrets/{sid}/rotate` | `{value}` → new version; the previous version is destroyed in the store |
| `POST` | `/v1/projects/{id}/secrets/{sid}/revoke` | `{reason}` → never resolvable again |
| `DELETE` | `/v1/projects/{id}/secrets/{sid}` | 204; the store forgets it; metadata is kept for audit |

Delivery secret references accept `provider: "managed"` with `locator: "secret:<id>"`. The reference is checked
against organization, project, environment, purpose and state when created, and again at deploy time.

## Readiness, usage, health, metrics

| Method | Path | Notes |
|---|---|---|
| `GET` | `/platform/readiness` | Owners and admins of any organization. `{evaluated_at, environment, summary (counts per status), critical_blockers, production_ready (false or null, never true), statement, checks[{id, title, category, status, severity, verification, evidence, explanation, remediation, verified_at}]}` |
| `GET` | `/platform/organizations/{id}/usage` | Owner or admin. Attempts, tokens, known cost, estimated-usage and unknown-cost counts, pending reservations, per project |
| `GET` | `/health/live` | Liveness |
| `GET` | `/health/ready` | Readiness; 503 when not ready |
| `GET` | `/metrics` | Prometheus text; `Authorization: Bearer $METRICS_TOKEN` or `X-API-Key` |

Every response carries `X-Request-Id`. A 429 carries `Retry-After` and `{"code": "rate_limited"}`.

## Changed in Phase 12

- `POST /v1/projects/{id}/runs/{run}/cancel|resume`, and Quality, Sandbox, import and Recovery cancel, need the member
  who started the work or an owner or admin (`403` otherwise).
- Bench runs are owned by Bench (`managed_by: "bench"`): the generic run controls answer `409 managed_by_domain`.

## BuildSphere Bench

| Method | Path | Notes |
|---|---|---|
| `GET` | `/v1/bench/suites` | Built-in suites (all versions): dataset version and hash, evaluator version, scoring and hash, task count |
| `GET` | `/v1/bench/suites/{key}/{version}` | Plus task counts per category |
| `GET` | `/v1/bench/suites/{key}/{version}/tasks` | Task key, category, difficulty, kind, method, control flag, content hash, expectations |
| `GET` | `/v1/projects/{id}/bench/overview` | Counts, latest run, latest completed run |
| `POST` | `/v1/projects/{id}/bench/runs` | Owner or admin; `Idempotency-Key` supported (`202`, or `200` on replay). `{suite_key, suite_version, task_keys?, provider_mode: scripted\|configured, label?, max_tokens?, time_limit_seconds (30–14400)}`. Errors: `suite_not_found`, `unknown_tasks`, `invalid_task_count`, `evaluator_version_mismatch` (409), `dataset_tampered` (409) |
| `GET` | `/v1/projects/{id}/bench/runs` | History |
| `GET` | `/v1/projects/{id}/bench/runs/{run}` | Pinned configuration, progress, budget, totals, report hash |
| `POST` | `/v1/projects/{id}/bench/runs/{run}/cancel` | The member who started it, or an owner or admin; `409 already_finished` |
| `GET` | `/v1/projects/{id}/bench/runs/{run}/results` | `?status=&category=`: per-task score, metrics, evidence, failed assertions, task hash, duration, tokens |
| `GET` | `/v1/projects/{id}/bench/runs/{run}/report` | `?format=json\|markdown`: the stored artifact, re-verified (`X-Artifact-Sha256`). `409 report_not_ready`, `409 artifact_integrity_failed` |
| `GET` | `/v1/projects/{id}/bench/compare` | `?baseline=&candidate=`. Incompatible runs: `{compatible: false, reasons}` and no deltas. Otherwise regressions, safety regressions, improvements, score changes, pillar and overall deltas, efficiency, reproducibility, configuration changes |
| `GET` | `/v1/projects/{id}/bench/regressions` | Latest completed run compared with the previous compatible run |
